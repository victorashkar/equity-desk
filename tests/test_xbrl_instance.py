"""The 10-Q XBRL instance fallback (xbrl_instance.py).

Duke Energy's SEC company facts, retrieved 2026-12-22, stop at its 10-Q for
the quarter to 31 March 2026 (0001326160-26-000026), although EDGAR holds its
10-Qs for June (0001326160-26-000040) and September 2026
(0001326160-26-000051). Read from those filings' own XBRL instances, its
trailing twelve months reach 30 September 2026, like the other companies'.
"""

from __future__ import annotations

import json

import pytest

from equity_desk import config, xbrl_instance
from equity_desk.concepts import QUARTERLY_TAGS
from equity_desk.evaluation import RawFacts, fallback_problem
from equity_desk.fetch import EARLIEST_QUARTER_END, _fetch_instances
from equity_desk.ingest import PoliteClient
from equity_desk.quarterly import normalise_quarters

M = 1e6
SEC = config.EXTRACT_DIR / "sec"
DUK_Q2 = "0001326160-26-000040"
DUK_Q3 = "0001326160-26-000051"
DUK_Q3_URL = ("https://www.sec.gov/Archives/edgar/data/1326160/000132616026000051/"
              "duk-20260930_htm.xml")


def _json(name: str) -> dict:
    return json.loads((SEC / name).read_text())


# ------------------------------------------------------------ Duke Energy
def test_duke_reaches_its_latest_10q_through_the_fallback(wh):
    facts = _json("companyfacts_DUK.json")
    subs = _json("submissions_DUK.json")
    # Rule 1: the company facts' latest filing is the March 2026 10-Q, so the
    # two later 10-Qs of the submissions list are read from their instances.
    assert xbrl_instance.last_filed(facts) == "2026-05-05"
    assert [f["accessionNumber"] for f in xbrl_instance.missing_10qs(
        facts, subs, EARLIEST_QUARTER_END)] == [DUK_Q2, DUK_Q3]

    # Without the instances the latest quarter is March 2026, 92 days or more
    # behind the companies whose quarters reach September.
    alone = normalise_quarters(facts, "DUK")
    assert max(q.period_end for q in alone.quarters) == "2026-03-31"
    merged = normalise_quarters(xbrl_instance.load_company_facts(config.EXTRACT_DIR, "DUK"), "DUK")
    assert max(q.period_end for q in merged.quarters) == "2026-09-30"

    # Q3 2026 revenue (RevenueFromContractWithCustomerIncludingAssessedTax,
    # three months to 30 Sep 2026) is $9,101m in the instance of 10-Q
    # 0001326160-26-000051, and the stored value names that file.
    q3 = wh.execute("SELECT value, accession, source_url, retrieved_at FROM "
                    "staging.quarterly_fundamentals WHERE ticker='DUK' AND concept='revenue' "
                    "AND period_end='2026-09-30'").fetchone()
    assert q3[:3] == (9_101 * M, DUK_Q3, DUK_Q3_URL)
    manifest = {f["file"]: f for f in json.loads(
        (config.EXTRACT_DIR / "manifest.json").read_text())["files"]}
    assert manifest[f"sec/xbrl10q_DUK_{DUK_Q3}.json"]["url"] == DUK_Q3_URL
    assert q3[3] == manifest[f"sec/xbrl10q_DUK_{DUK_Q3}.json"]["retrieved_at"]

    # TTM revenue to 30 Sep 2026, $m:
    #   Q4 2025 = FY2025 (10-K 0001326160-26-000014) 31,741
    #             - Q1 2025 8,218 (10-Q 0001326160-26-000026, comparative column)
    #             - Q2 2025 7,373 (instance 0001326160-26-000040, comparative)
    #             - Q3 2025 8,377 (instance 0001326160-26-000051, comparative)
    #           = 31,741 - 23,968                                   =  7,773
    #   Q1 2026, 10-Q 0001326160-26-000026 (company facts)          =  8,995
    #   Q2 2026, instance of 10-Q 0001326160-26-000040              =  7,428
    #   Q3 2026, instance of 10-Q 0001326160-26-000051              =  9,101
    #   TTM = 7,773 + 8,995 + 7,428 + 9,101                         = 33,297
    t = wh.execute("SELECT CAST(period_end AS VARCHAR), CAST(window_start AS VARCHAR), "
                   "contiguous, revenue FROM mart.ttm WHERE ticker='DUK' AND is_latest").fetchone()
    assert t == ("2026-09-30", "2025-10-01", True, 33_297 * M)
    q4 = wh.execute("SELECT value, accession, formula FROM staging.quarterly_fundamentals "
                    "WHERE ticker='DUK' AND concept='revenue' AND period_end='2025-12-31'").fetchone()
    assert q4 == (7_773 * M, "0001326160-26-000014",
                  "fiscal year (0001326160-26-000014) - Q1 - Q2 - Q3 (0001326160-26-000026, "
                  f"{DUK_Q2}, {DUK_Q3})")


def test_every_lagging_company_now_ends_with_the_latest_quarter(wh):
    lagging = ("C", "DUK", "NEE", "PLD", "SO", "CEG", "WMB")
    ends = dict(wh.execute("SELECT ticker, CAST(period_end AS VARCHAR) FROM mart.ttm "
                           "WHERE is_latest AND revenue IS NOT NULL").fetchall())
    assert {t: ends.get(t) for t in lagging} == {t: "2026-09-30" for t in lagging}
    files = sorted(p.name for p in SEC.glob("xbrl10q_*.json"))
    assert len(files) == 13 and {f.split("_")[1] for f in files} == set(lagging)


def test_companies_whose_facts_are_complete_need_no_instance():
    for t in ("AAPL", "KO", "MSFT"):
        assert xbrl_instance.missing_10qs(_json(f"companyfacts_{t}.json"),
                                          _json(f"submissions_{t}.json"), EARLIEST_QUARTER_END) == []


# ------------------------------------------------- the parser on a made-up file
INSTANCE = b"""<?xml version="1.0" encoding="utf-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
    xmlns:us-gaap="http://fasb.org/us-gaap/2025"
    xmlns:dei="http://xbrl.sec.gov/dei/2025"
    xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <xbrli:context id="q3">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:context id="end">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="q3_utility">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="dei:LegalEntityAxis">x:UtilityMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:context id="q3_other_filer">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000043</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
  <xbrli:unit id="eur"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
  <us-gaap:Revenues contextRef="q3" unitRef="usd" decimals="-6">9101000000</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="q3" unitRef="usd" decimals="-6">9101000000</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="q3_utility" unitRef="usd" decimals="-6">7000000000</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="q3_other_filer" unitRef="usd" decimals="-6">1</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="q3" unitRef="eur" decimals="-6">2</us-gaap:Revenues>
  <us-gaap:NetIncomeLoss contextRef="q3" unitRef="usd" xsi:nil="true"/>
  <us-gaap:StockholdersEquity contextRef="end" unitRef="usd" decimals="-6">55377000000</us-gaap:StockholdersEquity>
  <us-gaap:GoodwillImpairmentLoss contextRef="q3" unitRef="usd" decimals="-6">5</us-gaap:GoodwillImpairmentLoss>
  <dei:EntityCommonStockSharesOutstanding contextRef="end" unitRef="usd">3</dei:EntityCommonStockSharesOutstanding>
</xbrli:xbrl>
"""


def test_parser_keeps_only_the_registrants_own_dollar_facts():
    got = xbrl_instance.parse_instance(INSTANCE, 42, QUARTERLY_TAGS, "acc-1", "10-Q", "2026-11-05")
    # One revenue row: the repeated fact once; the utility subsidiary (a
    # LegalEntityAxis segment), another CIK and the euro unit left out; the
    # nil net income, an untracked us-gaap tag and the dei tag dropped.
    assert got == {
        "Revenues": {"USD": [{"start": "2026-07-01", "end": "2026-09-30", "val": 9101000000,
                              "accn": "acc-1", "form": "10-Q", "filed": "2026-11-05"}]},
        "StockholdersEquity": {"USD": [{"end": "2026-09-30", "val": 55377000000, "accn": "acc-1",
                                        "form": "10-Q", "filed": "2026-11-05"}]},
    }


def test_instance_name_is_the_primary_documents_extracted_instance():
    index = {"directory": {"item": [{"name": n} for n in (
        "duk-20260930.htm", "duk-20260930_cal.xml", "duk-20260930_htm.xml", "FilingSummary.xml")]}}
    assert xbrl_instance.instance_name(index, "duk-20260930.htm") == "duk-20260930_htm.xml"
    assert xbrl_instance.instance_name({"directory": {"item": [{"name": "a.htm"}]}}, "a.htm") is None


def test_merge_adds_rows_with_their_url_only_for_accessions_not_held():
    # A made-up company: its 10-K year ends 31 Dec 2025, so 2026 starts on 1 Jan.
    facts = {"cik": 42, "entityName": "Toy", "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2025-01-01", "end": "2025-12-31", "val": 30, "accn": "k", "form": "10-K",
         "filed": "2026-02-01"},
        {"start": "2026-01-01", "end": "2026-03-31", "val": 8, "accn": "q1", "form": "10-Q",
         "filed": "2026-05-01"}]}}}}}
    new = {"accession": "q2", "source_url": "u2", "facts": {"Revenues": {"USD": [
        {"start": "2026-04-01", "end": "2026-06-30", "val": 9, "accn": "q2", "form": "10-Q",
         "filed": "2026-08-01"}]}}}
    held = {"accession": "q1", "source_url": "u1", "facts": {"Revenues": {"USD": [
        {"start": "2026-01-01", "end": "2026-03-31", "val": 99, "accn": "q1", "form": "10-Q",
         "filed": "2026-05-01"}]}}}
    out = xbrl_instance.merge(facts, [new, held])
    rows = out["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    assert [(r["accn"], r["val"], r.get("src")) for r in rows] == [
        ("k", 30, None), ("q1", 8, None), ("q2", 9, "u2")]
    assert len(facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"]) == 2   # input unchanged
    n = normalise_quarters(out, "TOY")
    q2 = next(f for f in n.chosen if f.concept == "revenue" and f.fiscal_quarter == 2)
    assert (q2.value, q2.accession, q2.source_url) == (9, "q2", "u2")


class _Archive:
    """A fake EDGAR: the filing folder's index.json and the instance."""

    def __init__(self):
        self.urls = []

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)

        class R:
            status_code = 200
            content = (json.dumps({"directory": {"item": [{"name": "toy-20260930_htm.xml"}]}}).encode()
                       if url.endswith("index.json") else INSTANCE)
        return R()


def test_fetch_reads_only_the_10qs_after_the_company_facts(tmp_path, monkeypatch):
    sec = tmp_path / "sec"
    sec.mkdir()
    (sec / "companyfacts_TOY.json").write_text(json.dumps({"cik": 42, "entityName": "Toy", "facts": {
        "us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2026-01-01", "end": "2026-03-31", "val": 8, "accn": "0000000042-26-000001",
             "form": "10-Q", "filed": "2026-05-01"}]}}}}}))
    (sec / "submissions_TOY.json").write_text(json.dumps({"filings": [
        {"accessionNumber": "0000000042-26-000003", "form": "10-Q", "filingDate": "2026-11-05",
         "reportDate": "2026-09-30", "primaryDocument": "toy-20260930.htm"},
        {"accessionNumber": "0000000042-26-000001", "form": "10-Q", "filingDate": "2026-05-01",
         "reportDate": "2026-03-31", "primaryDocument": "toy-20260331.htm"}]}))
    (sec / "xbrl10q_TOY_0000000042-25-000009.json").write_text("{}")    # no longer needed
    monkeypatch.setattr(config, "COMPANIES", {"TOY": 42})
    archive = _Archive()
    client = PoliteClient(tmp_path / "raw", "test", max_per_second=1000, session=archive)
    entries, stats = _fetch_instances(client, tmp_path, use_cache=True)
    base = "https://www.sec.gov/Archives/edgar/data/42/000000004226000003/"
    assert archive.urls == [base + "index.json", base + "toy-20260930_htm.xml"]
    assert stats == {"filings": ["TOY 0000000042-26-000003 (2026-09-30)"]}
    assert [e["file"] for e in entries] == ["sec/xbrl10q_TOY_0000000042-26-000003.json"]
    assert [p.name for p in sec.glob("xbrl10q_*")] == ["xbrl10q_TOY_0000000042-26-000003.json"]
    written = json.loads((sec / "xbrl10q_TOY_0000000042-26-000003.json").read_text())
    assert written["source_url"] == base + "toy-20260930_htm.xml"
    assert written["facts"]["Revenues"]["USD"][0]["val"] == 9101000000


# ---------------------------------------------------- the evaluation's check
def test_evaluation_flags_a_fallback_file_the_rules_would_not_read():
    facts, subs = _json("companyfacts_DUK.json"), _json("submissions_DUK.json")
    inst = _json(f"xbrl10q_DUK_{DUK_Q3}.json")
    raw = RawFacts(facts, [inst])
    assert fallback_problem(inst, raw, subs) is None
    assert "differs" in fallback_problem({**inst, "filed": "2026-05-05"}, raw, subs)
    early = RawFacts({**facts, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"start": "2026-07-01", "end": "2026-09-30", "val": 1, "accn": "x", "form": "10-Q",
         "filed": "2026-12-01"}]}}}}})
    assert "not after" in fallback_problem(inst, early, subs)
    wrong_url = {**inst, "source_url": inst["source_url"].replace("_htm.xml", ".htm")}
    assert "not the XBRL instance" in fallback_problem(wrong_url, raw, subs)
    assert fallback_problem({**inst, "accession": "0001326160-26-000099"}, raw, subs) == \
        "not a 10-Q in the submissions list"


@pytest.mark.parametrize("ticker", ["C", "NEE", "PLD", "SO", "CEG", "WMB"])
def test_each_fallback_file_passes_the_evaluation_rule(ticker):
    raw = RawFacts(_json(f"companyfacts_{ticker}.json"))
    subs = _json(f"submissions_{ticker}.json")
    for p in xbrl_instance.instance_files(config.EXTRACT_DIR, ticker):
        assert fallback_problem(json.loads(p.read_text()), raw, subs) is None, p.name
