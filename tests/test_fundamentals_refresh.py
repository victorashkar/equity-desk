"""A weekly refresh asks the SEC again only for what can have changed.

Preparing the scheduled run with real downloads (docs/AIRFLOW.md) showed the
weekly fetch asking for every filed document again. The toy company below has
one 10-K in range, so the counts can be made by hand.
"""

import json
from types import SimpleNamespace

from equity_desk import config, fetch, nport, share_classes
from equity_desk.ingest import PoliteClient
from test_nport import Edgar as _Funds
from test_segments import CIK, _Edgar

FOLDER = f"https://www.sec.gov/Archives/edgar/data/{CIK}/000000099926000001/"
LISTS = [fetch.SEC_TICKERS, fetch.SEC_FACTS.format(cik=CIK), fetch.SEC_SUBMISSIONS.format(cik=CIK),
         fetch.SEC_SUBMISSIONS_PAGE.format(name="older.json"),
         # The filing lists of the two funds (test_nport.py's, a report each).
         *(fetch.SEC_SUBMISSIONS.format(cik=c) for c in _Funds.FUNDS.values())]


class _Sec(_Edgar):
    """_Edgar with the ticker map, the company facts and an older page of the
    filing list (empty)."""

    def get(self, url, headers=None, timeout=None):
        if any(f"/data/{c}/" in url or f"CIK{c:010d}" in url for c in _Funds.FUNDS.values()):
            self.urls.append(url)
            return _Funds().get(url)
        r = super().get(url, headers, timeout)
        if url == fetch.SEC_TICKERS:
            r.content = json.dumps({"0": {"ticker": "TOY", "cik_str": CIK, "title": "Toy"}}).encode()
        elif "companyfacts" in url:
            # Holds a fact filed after the 10-Q, so no 10-Q instance is read.
            r.content = json.dumps({"cik": CIK, "entityName": "Toy", "facts": {"us-gaap": {
                "Assets": {"label": "Assets", "units": {"USD": [
                    {"end": "2026-03-31", "val": 1, "accn": "a", "form": "10-Q",
                     "filed": "2026-05-01"}]}}}}}).encode()
        elif url.endswith("older.json"):
            r.content = json.dumps({k: [] for k in ("accessionNumber", "filingDate", "reportDate",
                                                    "primaryDocument", "form")}).encode()
        elif "submissions" in url:
            doc = json.loads(r.content)
            doc.update(cik=CIK, name="Toy", sic="3711")
            doc["filings"]["files"] = [{"name": "older.json"}]
            r.content = json.dumps(doc).encode()
        return r


def _run(tmp_path):
    edgar = _Sec()
    client = PoliteClient(tmp_path / "raw" / "sec", "test", max_per_second=1000, session=edgar)
    fetch.fetch_fundamentals(tmp_path / "extract", tmp_path / "raw", refresh=True, sec=client)
    return edgar.urls, client


def test_a_second_refresh_reads_filed_documents_from_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "COMPANIES", {"TOY": CIK})
    monkeypatch.setattr(nport, "FUNDS", _Funds.FUNDS)
    # With a share-class rule the filing list is read by three parts of the
    # run: the submissions file, the cover-page counts and the segments.
    monkeypatch.setattr(share_classes, "RULES", {"TOY": SimpleNamespace(basis="test")})

    first, _ = _run(tmp_path)
    assert [u for u in first if not u.startswith("https://www.sec.gov/Archives")] == LISTS
    assert FOLDER + "toy-20251231_htm.xml" in first
    assert len(first) == len(set(first)), "a document was asked for twice in one run"

    second, client = _run(tmp_path)
    assert second == LISTS                       # what can change, once each, and nothing filed
    assert client.by_host["www.sec.gov"]["network"] == 1      # the ticker map
    assert client.by_host["data.sec.gov"]["network"] == 5     # facts, filing list, older page, the two funds' lists


def test_a_new_run_does_not_trust_an_older_run_s_copy(tmp_path):
    """Only what the same client downloaded is reused; a new client asks again."""
    for _ in range(2):
        edgar = _Sec()
        client = PoliteClient(tmp_path, "test", max_per_second=1000, session=edgar)
        client.get(LISTS[2], use_cache=False)
        client.get(LISTS[2], use_cache=False)
        assert edgar.urls == [LISTS[2]]
