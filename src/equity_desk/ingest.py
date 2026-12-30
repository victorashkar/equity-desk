"""Polite HTTP client for public data sources.

Every response is written to an on-disk cache together with a small provenance
record (source URL, retrieval time, HTTP status), so that any number shown later
can be traced back to the exact download it came from.

The client limits itself to a maximum request rate (SEC fair-access policy:
at most 10 requests per second) and retries transient failures with a growing
pause between attempts.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urlsplit


class _Response(Protocol):
    status_code: int
    content: bytes


class _Session(Protocol):
    def get(self, url: str, headers: dict, timeout: float) -> _Response: ...


RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Fetched:
    """A downloaded document and where it came from."""

    url: str
    retrieved_at: str  # ISO 8601 UTC timestamp
    body: bytes
    from_cache: bool

    def json(self):
        return json.loads(self.body)

    def text(self) -> str:
        return self.body.decode("utf-8")


class FetchError(RuntimeError):
    pass


def _why(resp: _Response) -> str:
    """The status and, from an HTML error page, its title. SEC answers 403 both
    to a missing contact and to an address over its rate limit; only the page
    says which."""
    m = re.search(rb"<title[^>]*>(.*?)</title>", resp.content or b"", re.I | re.S)
    title = " ".join(m.group(1).decode("utf-8", "replace").split())[:120] if m else ""
    return f"HTTP {resp.status_code}" + (f" ({title})" if title else "")


class PoliteClient:
    """Rate-limited, retrying, caching GET client.

    `session` only needs a `get(url, headers=..., timeout=...)` method, so tests
    can pass a fake one and never touch the network.
    """

    def __init__(
        self,
        cache_dir: Path,
        user_agent: str,
        max_per_second: float = 8.0,
        retries: int = 3,
        backoff_seconds: float = 1.0,
        session: _Session | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_per_second <= 0:
            raise ValueError("max_per_second must be positive")
        self.cache_dir = Path(cache_dir)
        self.user_agent = user_agent
        self.min_interval = 1.0 / max_per_second
        self.retries = retries
        self.backoff_seconds = backoff_seconds
        if session is None:
            import requests

            session = requests.Session()
        self.session = session
        self._clock = clock
        self._sleep = sleep
        self._last_request: float | None = None
        self.network_calls = 0
        self.request_times: list[float] = []   # clock time of every network request sent
        # Per host: requests sent (every try counts), those of them that did
        # not answer 200, and documents read from the cache instead.
        self.by_host: dict[str, dict[str, int]] = {}
        self._downloaded: set[str] = set()     # what this client has fetched itself

    def _count(self, url: str, what: str) -> None:
        host = self.by_host.setdefault(urlsplit(url).netloc,
                                       {"network": 0, "failed": 0, "cached": 0})
        host[what] += 1

    # -- cache -----------------------------------------------------------
    def _cache_paths(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        return self.cache_dir / f"{key}.body", self.cache_dir / f"{key}.meta.json"

    def _read_cache(self, url: str) -> Fetched | None:
        body_path, meta_path = self._cache_paths(url)
        if not (body_path.exists() and meta_path.exists()):
            return None
        meta = json.loads(meta_path.read_text())
        return Fetched(url=meta["url"], retrieved_at=meta["retrieved_at"],
                       body=body_path.read_bytes(), from_cache=True)

    def _write_cache(self, fetched: Fetched, status: int) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        body_path, meta_path = self._cache_paths(fetched.url)
        body_path.write_bytes(fetched.body)
        meta_path.write_text(json.dumps(
            {"url": fetched.url, "retrieved_at": fetched.retrieved_at, "status": status},
            indent=2,
        ))

    # -- network ---------------------------------------------------------
    def _wait_for_slot(self) -> None:
        now = self._clock()
        if self._last_request is not None:
            wait = self.min_interval - (now - self._last_request)
            if wait > 0:
                self._sleep(wait)
                now = now + wait
        self._last_request = now
        self.request_times.append(now)

    def max_requests_in_any_second(self) -> int:
        """Largest number of requests sent inside any one-second window.

        This is the figure the SEC fair-access limit (10 per second) is about."""
        times = sorted(self.request_times)
        best = start = 0
        for end, t in enumerate(times):
            while t - times[start] >= 1.0:
                start += 1
            best = max(best, end - start + 1)
        return best

    def get(self, url: str, use_cache: bool = True) -> Fetched:
        """The document at `url`. With `use_cache` false the cache is not
        trusted, but a document this client has downloaded itself is not asked
        for a second time: several steps of one refresh read the same list."""
        if use_cache or url in self._downloaded:
            cached = self._read_cache(url)
            if cached is not None:
                self._count(url, "cached")
                return cached

        headers = {"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate"}
        last_error = ""
        for attempt in range(self.retries + 1):
            self._wait_for_slot()
            self.network_calls += 1
            self._count(url, "network")
            try:
                resp = self.session.get(url, headers=headers, timeout=30)
            except Exception as exc:  # connection reset, timeout, DNS
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if resp.status_code == 200:
                    fetched = Fetched(
                        url=url,
                        retrieved_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        body=resp.content,
                        from_cache=False,
                    )
                    self._write_cache(fetched, resp.status_code)
                    self._downloaded.add(url)
                    return fetched
                last_error = _why(resp)
                if resp.status_code not in RETRYABLE_STATUS:
                    self._count(url, "failed")
                    break
            self._count(url, "failed")
            if attempt < self.retries:
                self._sleep(self.backoff_seconds * (2 ** attempt))
        raise FetchError(f"GET {url} failed: {last_error}")
