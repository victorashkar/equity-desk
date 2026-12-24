"""Trimming keeps annual facts for dictionary tags, recent 10-Q facts for the
quarterly concepts, and parses price feeds."""

from equity_desk.fetch import binance_rows, trim_company_facts, trim_submissions, yahoo_rows


def test_trim_keeps_annual_dictionary_facts_only():
    raw = {
        "cik": 1, "entityName": "Toy Co",
        "facts": {
            "us-gaap": {
                # Research and development is not a quarterly concept, so its
                # 10-Q facts are dropped.
                "ResearchAndDevelopmentExpense": {"label": "R&D", "units": {"USD": [
                    {"end": "2024-12-31", "val": 10, "form": "10-K"},
                    {"end": "2024-09-30", "val": 7, "form": "10-Q"},
                ]}},
                "SomeObscureTag": {"units": {"USD": [{"val": 1, "form": "10-K"}]}},
                "GrossProfit": {"units": {"USD": [{"val": 1, "form": "8-K"}]}},
            },
            "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
                {"end": "2025-01-31", "val": 99, "form": "10-Q"}]}}},
        },
    }
    out = trim_company_facts(raw)
    gaap = out["facts"]["us-gaap"]
    assert list(gaap) == ["ResearchAndDevelopmentExpense"]   # obscure tag dropped, 8-K-only tag dropped
    assert gaap["ResearchAndDevelopmentExpense"]["units"]["USD"] == [
        {"end": "2024-12-31", "val": 10, "form": "10-K"}]
    # Cover-page share counts are kept from any form
    assert out["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"][0]["val"] == 99


def test_trim_keeps_recent_10q_facts_of_the_quarterly_concepts():
    """10-Q facts are kept for the tags the TTM figures need (revenue here, and
    a short-term debt derivation input), for quarters ending from 2021 on;
    older ones are dropped."""
    raw = {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            {"start": "2024-07-01", "end": "2024-09-30", "val": 7, "accn": "q3", "form": "10-Q",
             "filed": "2024-11-01", "fp": "Q3"},
            {"start": "2021-01-01", "end": "2021-03-31", "val": 5, "accn": "q1-21", "form": "10-Q",
             "filed": "2021-05-01"},
            {"start": "2020-07-01", "end": "2020-09-30", "val": 6, "accn": "q3-20", "form": "10-Q",
             "filed": "2020-11-01"},
            {"start": "2024-07-01", "end": "2024-09-30", "val": 7, "accn": "8k", "form": "8-K",
             "filed": "2024-10-20"}]}},
        "CommercialPaper": {"units": {"USD": [
            {"end": "2024-09-30", "val": 3, "accn": "q3", "form": "10-Q", "filed": "2024-11-01"}]}},
    }}}
    gaap = trim_company_facts(raw)["facts"]["us-gaap"]
    assert gaap["Revenues"]["units"]["USD"] == [
        {"start": "2024-07-01", "end": "2024-09-30", "val": 7, "accn": "q3", "form": "10-Q",
         "filed": "2024-11-01"},
        {"start": "2021-01-01", "end": "2021-03-31", "val": 5, "accn": "q1-21", "form": "10-Q",
         "filed": "2021-05-01"}]
    assert gaap["CommercialPaper"]["units"]["USD"][0]["accn"] == "q3"


def test_trim_drops_unused_fields_and_old_periods_and_keeps_derivation_inputs():
    raw = {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": {
        # Not a concept itself, but the total liabilities derivation reads it.
        "LiabilitiesAndStockholdersEquity": {"label": "L&E", "units": {"USD": [
            {"end": "2024-12-31", "val": 500, "accn": "a", "fy": 2024, "fp": "FY",
             "form": "10-K", "filed": "2025-02-01", "frame": "CY2024Q4I"},
            {"end": "2015-12-31", "val": 400, "accn": "b", "fy": 2015, "fp": "FY",
             "form": "10-K", "filed": "2016-02-01"},     # before 2016: dropped
        ]}},
        "CommercialPaper": {"units": {"USD": [
            {"end": "2024-12-31", "val": 20, "accn": "a", "form": "10-K", "filed": "2025-02-01"}]}},
    }}}
    gaap = trim_company_facts(raw)["facts"]["us-gaap"]
    assert gaap["LiabilitiesAndStockholdersEquity"]["units"]["USD"] == [
        {"end": "2024-12-31", "val": 500, "accn": "a", "form": "10-K", "filed": "2025-02-01"}]
    assert "CommercialPaper" in gaap


def test_trim_submissions_keeps_periodic_reports():
    raw = {"cik": "1", "name": "Toy Co", "sic": "2080", "sicDescription": "Beverages",
           "fiscalYearEnd": "1231", "tickers": ["TOY"],
           "filings": {"recent": {
               "form": ["8-K", "10-K", "10-Q"],
               "accessionNumber": ["a", "b", "c"],
               "filingDate": ["2025-03-01", "2025-02-20", "2024-11-01"],
               "reportDate": ["", "2024-12-31", "2024-09-30"],
               "primaryDocument": ["x.htm", "toy-10k.htm", "toy-10q.htm"]}}}
    out = trim_submissions(raw)
    assert [f["accessionNumber"] for f in out["filings"]] == ["b", "c"]
    assert out["sic"] == "2080"


def test_yahoo_rows_skip_holes_and_read_splits():
    raw = {"chart": {"result": [{
        "timestamp": [1704205800, 1704292200],
        "indicators": {"quote": [{"open": [1, None], "high": [2, None], "low": [0.5, None],
                                  "close": [1.5, None], "volume": [100, None]}],
                       "adjclose": [{"adjclose": [1.4, None]}]},
        "events": {"splits": {"1": {"date": 1708957800, "numerator": 3, "denominator": 1}}},
    }]}}
    rows, splits = yahoo_rows(raw)
    assert rows == [{"date": "2024-01-02", "open": 1, "high": 2, "low": 0.5, "close": 1.5,
                     "adj_close": 1.4, "volume": 100}]
    assert splits == [{"date": "2024-02-26", "numerator": 3, "denominator": 1}]


def test_binance_rows_parse_strings():
    raw = [[1704067200000, "42283.58", "44184.10", "42180.77", "44179.55", "27174.29", 1704153599999],
           [1704153600000, "44179.55", "45000.00", "44000.00", "44900.00", "100.0", 1704239999999]]
    # "now" is inside the second day, so its candle is still open and dropped.
    assert binance_rows(raw, now_ms=1704200000000) == [{"date": "2024-01-01", "open": 42283.58, "high": 44184.10,
                                  "low": 42180.77, "close": 44179.55, "adj_close": 44179.55,
                                  "volume": 27174.29}]


def test_fetch_treasury_updates_only_treasury_entries_of_the_manifest(tmp_path):
    """A made-up two-line yield curve is written as published and its manifest
    entry added, while an existing SEC entry stays exactly as it was."""
    import json

    from equity_desk.fetch import TREASURY, fetch_treasury
    from equity_desk.ingest import PoliteClient

    class Resp:
        status_code = 200
        content = b"Date,10 Yr\r\n10/28/2022,4.01\r\n"

    class Session:
        def __init__(self):
            self.urls = []

        def get(self, url, headers, timeout):
            self.urls.append(url)
            return Resp()

    extract = tmp_path / "extract"
    extract.mkdir()
    sec_entry = {"file": "sec/companyfacts_AAPL.json", "url": "u", "retrieved_at": "t", "licence": "l"}
    (extract / "manifest.json").write_text(json.dumps({"generated_at": "g", "files": [sec_entry]}))
    session = Session()
    client = PoliteClient(tmp_path / "raw", "test", session=session, sleep=lambda s: None)
    m = fetch_treasury((2022,), extract_dir=extract, client=client)

    assert session.urls == [TREASURY.format(year=2022)]
    assert (extract / "treasury" / "yield_curve_2022.csv").read_text().splitlines() == [
        "Date,10 Yr", "10/28/2022,4.01"]
    files = {f["file"]: f for f in m["files"]}
    assert files["sec/companyfacts_AAPL.json"] == sec_entry
    assert files["treasury/yield_curve_2022.csv"]["url"] == TREASURY.format(year=2022)
    assert m["generated_at"] == "g"


def test_retrim_reads_only_the_cache_and_keeps_the_new_bank_tags(tmp_path, monkeypatch):
    """`python -m equity_desk.fetch --retrim` rewrites the company facts from
    data/raw with the current dictionary and never touches the network: a
    company missing from the cache is an error, not a download."""
    import json

    import pytest

    from equity_desk import config
    from equity_desk.fetch import SEC_FACTS, retrim_company_facts
    from equity_desk.ingest import Fetched, PoliteClient

    raw = {"cik": 7, "entityName": "Toy Bank", "facts": {"us-gaap": {
        "RevenuesNetOfInterestExpense": {"label": "Net revenue", "units": {"USD": [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "A1", "form": "10-K",
             "filed": "2026-02-01", "fy": 2025, "fp": "FY", "frame": "CY2025"}]}},
        "InterestIncomeExpenseNet": {"label": "NII", "units": {"USD": [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 60, "accn": "A1", "form": "10-K",
             "filed": "2026-02-01"}]}},
        "InterestIncomeExpenseNonoperatingNet": {"units": {"USD": [
            {"start": "2025-01-01", "end": "2025-12-31", "val": -1, "accn": "A1", "form": "10-K",
             "filed": "2026-02-01"}]}},
    }}}
    cache = PoliteClient(tmp_path / "raw" / "sec", "test")
    cache._write_cache(Fetched(SEC_FACTS.format(cik=7), "2026-12-22T00:00:00Z",
                               json.dumps(raw).encode(), False), 200)
    monkeypatch.setattr(config, "COMPANIES", {"TOYB": 7})
    assert retrim_company_facts(tmp_path / "extract", tmp_path / "raw") == ["TOYB"]
    out = json.loads((tmp_path / "extract" / "sec" / "companyfacts_TOYB.json").read_text())
    gaap = out["facts"]["us-gaap"]
    # The two bank tags are kept, fy/fp/frame dropped; the non-operating
    # interest line is not a dictionary tag and is dropped.
    assert sorted(gaap) == ["InterestIncomeExpenseNet", "RevenuesNetOfInterestExpense"]
    assert gaap["RevenuesNetOfInterestExpense"]["units"]["USD"] == [
        {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "A1", "form": "10-K",
         "filed": "2026-02-01"}]

    monkeypatch.setattr(config, "COMPANIES", {"TOYB": 7, "NOPE": 8})
    with pytest.raises(Exception, match="not in the data/raw cache"):
        retrim_company_facts(tmp_path / "extract", tmp_path / "raw")
