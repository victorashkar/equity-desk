"""Polite HTTP client for public data sources.

Every response is written to an on-disk cache together with a small provenance
record (source URL, retrieval time, HTTP status), so that any number shown later
can be traced back to the exact download it came from.

The client limits itself to a maximum request rate (SEC fair-access policy:
at most 10 requests per second) and retries transient failures with a growing
pause between attempts.

A source that takes its key in the address (FRED) gets it through
`secret_query`: the key is added to the address only in the moment the request
is sent. The address the caller, the cache, the manifest and every error
message see is the one without it, and any text that could repeat the key (an
exception of the HTTP library, a log line of urllib3, a response body) is
scrubbed first. A source that takes its key in a request header (CoinGecko)
gets it through `secret_headers`, scrubbed the same way; such a request does
not follow a redirect, which could carry the header to another host.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import quote, quote_plus, urlencode, urlsplit


class _Response(Protocol):
    status_code: int
    content: bytes


class _Session(Protocol):
    def get(self, url: str, headers: dict, timeout: float, **options) -> _Response: ...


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


def _why(resp: _Response, scrub: Callable[[str], str] = str) -> str:
    """The status and, from an HTML error page, its title. SEC answers 403 both
    to a missing contact and to an address over its rate limit; only the page
    says which. `scrub` runs before the title is cut, so that no part of a
    secret is left at the cut."""
    m = re.search(rb"<title[^>]*>(.*?)</title>", resp.content or b"", re.I | re.S)
    title = scrub(" ".join(m.group(1).decode("utf-8", "replace").split()))[:120] if m else ""
    return f"HTTP {resp.status_code}" + (f" ({title})" if title else "")


class _ScrubLog(logging.Filter):
    """urllib3 logs the path of every request at DEBUG, query included."""

    def __init__(self, scrub: Callable[[str], str]) -> None:
        super().__init__()
        self._scrub = scrub

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        clean = self._scrub(text)
        if clean != text:
            record.msg, record.args = clean, ()
        return True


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
        secret_query: dict[str, str] | None = None,
        secret_headers: dict[str, str] | None = None,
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
        # Query parameters sent with every request and written nowhere.
        self._secret_query = dict(secret_query or {})
        # Request headers sent with every request and written nowhere.
        self._secret_headers = dict(secret_headers or {})
        if self._secret_query or self._secret_headers:
            logging.getLogger("urllib3.connectionpool").addFilter(_ScrubLog(self.scrub))

    # -- secrets ---------------------------------------------------------
    def scrub(self, text: str) -> str:
        """`text` with every secret value, as given or percent-encoded, replaced."""
        for form, instead in self._secret_forms():
            text = text.replace(form, instead)
        return text

    def _secret_forms(self) -> list[tuple[str, str]]:
        # repr: requests quotes a header it refuses (a line break in the key) that way.
        return [(form, f"[{name} removed]")
                for name, value in {**self._secret_query, **self._secret_headers}.items()
                for form in sorted({value, quote(value, safe=""), quote_plus(value),
                                    repr(value)[1:-1]}) if form]

    def _address(self, url: str) -> str:
        """The address as sent: `url` plus the secret parameters."""
        if not self._secret_query:
            return url
        return f"{url}{'&' if urlsplit(url).query else '?'}{urlencode(self._secret_query)}"

    def _scrub_body(self, body: bytes) -> bytes:
        for form, instead in self._secret_forms():
            body = body.replace(form.encode(), instead.encode())
        return body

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
        if self.scrub(url) != url:
            raise ValueError("the address already holds a secret; pass it without the key")
        if use_cache or url in self._downloaded:
            cached = self._read_cache(url)
            if cached is not None:
                self._count(url, "cached")
                return cached

        headers = {"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate",
                   **self._secret_headers}
        options = {"allow_redirects": False} if self._secret_headers else {}
        last_error = ""
        for attempt in range(self.retries + 1):
            self._wait_for_slot()
            self.network_calls += 1
            self._count(url, "network")
            try:
                resp = self.session.get(self._address(url), headers=headers, timeout=30,
                                        **options)
            except Exception as exc:  # connection reset, timeout, DNS
                last_error = self.scrub(f"{type(exc).__name__}: {exc}")
            else:
                if resp.status_code == 200:
                    fetched = Fetched(
                        url=url,
                        retrieved_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        body=self._scrub_body(resp.content),
                        from_cache=False,
                    )
                    self._write_cache(fetched, resp.status_code)
                    self._downloaded.add(url)
                    return fetched
                last_error = _why(resp, self.scrub)
                if resp.status_code not in RETRYABLE_STATUS:
                    self._count(url, "failed")
                    break
            self._count(url, "failed")
            if attempt < self.retries:
                self._sleep(self.backoff_seconds * (2 ** attempt))
        raise FetchError(f"GET {url} failed: {last_error}")
