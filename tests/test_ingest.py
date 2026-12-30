import pytest

from equity_desk.ingest import FetchError, PoliteClient


class FakeResponse:
    def __init__(self, status_code, content=b"{}"):
        self.status_code = status_code
        self.content = content


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers, timeout):
        self.calls.append((url, headers))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClock:
    """A clock that only moves when the client sleeps."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 6))
        self.now += seconds


def make_client(tmp_path, responses, **kw):
    clk = FakeClock()
    session = FakeSession(responses)
    client = PoliteClient(tmp_path, "test-agent test@example.com", session=session,
                          clock=clk.clock, sleep=clk.sleep, **kw)
    return client, session, clk


def test_sends_user_agent_and_caches_with_provenance(tmp_path):
    client, session, _ = make_client(tmp_path, [FakeResponse(200, b'{"a": 1}')])
    first = client.get("https://example.org/x.json")
    assert first.json() == {"a": 1}
    assert not first.from_cache
    assert session.calls[0][1]["User-Agent"] == "test-agent test@example.com"
    assert first.retrieved_at.endswith("Z")

    second = client.get("https://example.org/x.json")
    assert second.from_cache
    assert second.retrieved_at == first.retrieved_at  # date of the original download
    assert len(session.calls) == 1


def test_rate_limit_spaces_requests(tmp_path):
    # 4 requests per second -> at least 0.25 s between requests.
    client, _, clk = make_client(
        tmp_path, [FakeResponse(200), FakeResponse(200), FakeResponse(200)], max_per_second=4
    )
    for i in range(3):
        client.get(f"https://example.org/{i}", use_cache=False)
    assert clk.sleeps == [0.25, 0.25]


def test_retries_transient_errors_with_backoff(tmp_path):
    client, session, clk = make_client(
        tmp_path,
        [FakeResponse(503), ConnectionError("reset"), FakeResponse(200, b"ok")],
        max_per_second=1000, backoff_seconds=1.0,
    )
    got = client.get("https://example.org/flaky")
    assert got.body == b"ok"
    assert len(session.calls) == 3
    # Backoff of 1 s then 2 s; the rate-limit waits are negligible here.
    assert [s for s in clk.sleeps if s >= 0.5] == [1.0, 2.0]


def test_client_errors_are_not_retried(tmp_path):
    client, session, _ = make_client(tmp_path, [FakeResponse(404)])
    with pytest.raises(FetchError, match="HTTP 404"):
        client.get("https://example.org/missing")
    assert len(session.calls) == 1


def test_gives_up_after_retries(tmp_path):
    client, session, _ = make_client(tmp_path, [FakeResponse(500)] * 3, retries=2)
    with pytest.raises(FetchError, match="HTTP 500"):
        client.get("https://example.org/down")
    assert len(session.calls) == 3


def test_full_universe_fetch_stays_under_the_sec_limit(tmp_path):
    # The universe fetch is 1 ticker map + 100 x (company facts + submissions) = 201
    # documents. At the configured 8 per second no one-second window may hold more
    # than 8 requests (SEC allows 10), so 201 requests take at least 200 / 8 = 25 s.
    client, session, clk = make_client(tmp_path, [FakeResponse(200)] * 201, max_per_second=8)
    start = clk.now
    for i in range(201):
        client.get(f"https://example.org/{i}.json")
    assert len(session.calls) == 201
    assert client.max_requests_in_any_second() == 8
    assert clk.now - start == pytest.approx(200 / 8)


def test_max_requests_in_any_second_counts_a_sliding_window(tmp_path):
    client, _, _ = make_client(tmp_path, [])
    client.request_times = [0.0, 0.1, 0.2, 0.95, 1.0, 1.05, 3.0]
    # [0.1, 1.05] holds 0.1, 0.2, 0.95, 1.0, 1.05 -> 5 requests within one second
    assert client.max_requests_in_any_second() == 5


def test_counts_requests_failures_and_cache_reads_per_host(tmp_path):
    """Two tries for a.org (503, then 200), one read of it from the cache, and
    a 404 at b.org, which is not tried again."""
    client, _, _ = make_client(tmp_path, [FakeResponse(503), FakeResponse(200), FakeResponse(404)])
    client.get("https://a.org/x")
    client.get("https://a.org/x")
    with pytest.raises(FetchError):
        client.get("https://b.org/y")
    assert client.by_host == {"a.org": {"network": 2, "failed": 1, "cached": 1},
                              "b.org": {"network": 1, "failed": 1, "cached": 0}}
    assert client.network_calls == 3


def test_a_refusal_carries_the_title_of_the_error_page(tmp_path):
    """The page SEC answered the scheduled run of 2026-12-27 with (its title)."""
    page = b"<html><head><title>SEC.gov | Request Rate\n Threshold Exceeded</title></head></html>"
    client, session, _ = make_client(tmp_path, [FakeResponse(403, page)])
    with pytest.raises(FetchError) as e:
        client.get("https://www.sec.gov/files/company_tickers.json")
    assert str(e.value) == ("GET https://www.sec.gov/files/company_tickers.json failed: "
                            "HTTP 403 (SEC.gov | Request Rate Threshold Exceeded)")
    assert len(session.calls) == 1        # refused: not tried again within the task
