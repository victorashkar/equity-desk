"""The cover-page count of a company with more than one class of common stock.

The SEC company facts drop every dimensioned fact, so a company that files
its cover-page count per class (StatementClassOfStockAxis) has none there.
share_classes.py reads each class from the filing's own XBRL instance and adds
the classes on the company's stated basis. Alphabet's, Berkshire Hathaway's
and Visa's latest 10-K counts are worked by hand below from the cover page
printed in the 10-K (data/library) and checked against the instance rows in
the extract; a toy two-class filing checks the conversion rule.
"""

import gzip
import json

import pytest

from equity_desk import config, share_classes as sc
from equity_desk import multiples_history as mh
from equity_desk import valuation as val


def tenk_filing(ticker: str, accession: str) -> dict:
    doc = sc.load(config.EXTRACT_DIR, ticker)
    return next(f for f in doc["filings"] if f["accession"] == accession)


def summed(ticker: str, accession: str) -> dict:
    return next(r for r in sc.summed_rows(ticker, sc.load(config.EXTRACT_DIR, ticker))
                if r["accn"] == accession)


def cover_text(ticker: str, accession: str) -> str:
    """The cover section of a 10-K in the committed filing library."""
    path = config.ROOT / "data" / "library" / f"{ticker}_10-K_{accession}.jsonl.gz"
    rows = [json.loads(line) for line in gzip.open(path)]
    return " ".join(r["text"] for r in rows if r.get("section") == "cover")


def classes_by_label(f: dict) -> dict[str, float]:
    return {c["share_class"]: c["shares"] for c in f["classes"]}


# ------------------------------------------------------------ hand checks
def test_alphabet_fy2025_10k_cover_count_by_hand():
    acc = "0001652044-26-000018"
    # The 10-K cover page: "As of January 28, 2026, there were 5,822 million
    # shares of Alphabet's Class A stock outstanding, 837 million shares of
    # Alphabet's Class B stock outstanding, and 5,438 million shares of the
    # Alphabet's Class C stock outstanding."
    text = cover_text("GOOGL", acc)
    assert "As of January 28, 2026, there were 5,822 million shares of Alphabet" in text
    assert "837 million shares of Alphabet" in text and "5,438 million shares" in text
    f = tenk_filing("GOOGL", acc)
    assert f["source_url"].endswith("/000165204426000018/goog-20251231_htm.xml")
    assert classes_by_label(f) == {"A": 5_822_000_000, "B": 837_000_000, "C": 5_438_000_000}
    assert {c["member"] for c in f["classes"]} == {
        "us-gaap:CommonClassAMember", "us-gaap:CommonClassBMember", "goog:CapitalClassCMember"}
    # Equal dividend and liquidation rights, so the shares add as filed:
    # 5,822 + 837 + 5,438 = 12,097 million.
    r = summed("GOOGL", acc)
    assert r["val"] == 12_097_000_000 and r["end"] == "2026-01-28"
    assert {c["factor"] for c in r["classes"]} == {1.0}


def test_berkshire_fy2025_10k_cover_count_in_class_b_shares_by_hand():
    acc = "0001193125-26-083899"
    # Cover page: "January 31, 2026—Class A common stock, $5 par value
    # 511,820 shares / January 31, 2026—Class B common stock ... 1,389,605,139 shares".
    text = cover_text("BRK-B", acc)
    assert "511,820 shares" in text and "1,389,605,139" in text
    f = tenk_filing("BRK-B", acc)
    assert classes_by_label(f) == {"A": 511_820, "B": 1_389_605_139}
    # A class A share converts into 1,500 class B shares (Note 22), and the
    # stored close is class B's: 511,820 x 1,500 = 767,730,000, plus
    # 1,389,605,139 = 2,157,335,139 class B equivalents.
    r = summed("BRK-B", acc)
    assert 511_820 * 1_500 == 767_730_000
    assert r["val"] == 767_730_000 + 1_389_605_139 == 2_157_335_139
    assert r["end"] == "2026-01-31"


def test_visa_fy2026_10k_cover_count_as_converted_by_hand():
    acc = "0001403161-26-000134"
    text = cover_text("V", acc)
    assert "As of October 29, 2026, the registrant’s shares of common stock outstanding" in text
    for printed in ("1,724,473,215", "2,180,148", "486,669", "60,589,871", "9,080,220"):
        assert printed in text
    f = tenk_filing("V", acc)
    assert classes_by_label(f) == {"A": 1_724_473_215, "B-1": 2_180_148, "B-2": 486_669,
                                   "B-3": 60_589_871, "C": 9_080_220}
    # The conversion rates into class A at 30 September 2026, tagged
    # v:CommonStockConversionRate in the same filing and printed in its equity
    # note (B-1 1.5400, B-2 1.4924, B-3 1.4773, C 4.0000).
    rates = {r["share_class"]: r["rate"] for r in f["rates"] if r["date"] == "2026-09-30"}
    assert {k: rates[k] for k in ("B-1", "B-2", "B-3", "C")} == {
        "B-1": 1.54, "B-2": 1.4924, "B-3": 1.4773, "C": 4.0}
    # By hand:
    #   class A        1,724,473,215
    #   B-1  2,180,148 x 1.5400 =      3,357,427.92
    #   B-2    486,669 x 1.4924 =        726,304.82
    #   B-3 60,589,871 x 1.4773 =     89,509,416.42
    #   C    9,080,220 x 4.0000 =     36,320,880.00
    #   total                     1,854,387,244.16 -> 1,854,387,244
    r = summed("V", acc)
    assert r["val"] == 1_854_387_244 and r["end"] == "2026-10-29"
    by = {c["share_class"]: c for c in r["classes"]}
    assert by["B-3"]["factor"] == 1.4773 and "at 2026-09-30" in by["B-3"]["factor_basis"]


def test_the_warehouse_divides_by_the_summed_count(wh):
    got = dict(wh.execute("SELECT ticker, shares FROM raw.shares_outstanding "
                          "WHERE ticker IN ('GOOGL', 'BRK-B', 'V')").fetchall())
    # The latest filings are 10-Qs after the 10-Ks above; each is the same sum.
    assert got == {"GOOGL": 12_294_000_000, "BRK-B": 2_124_519_594, "V": 1_854_387_244}
    stg = wh.execute("SELECT shares, classes, basis FROM staging.stg_cover_shares "
                     "WHERE accession = '0001403161-26-000134'").fetchone()
    assert stg == (1_854_387_244, 5, "as converted")
    cap, price, shares = wh.execute("SELECT market_cap, price, shares FROM mart.valuation_snapshot "
                                    "WHERE ticker = 'BRK-B'").fetchone()
    assert shares == 2_124_519_594 and cap == pytest.approx(price * shares)


def test_the_dcf_card_lists_each_class(wh):
    inp = val.company_inputs(wh, "V")
    assert [c.share_class for c in inp.share_classes] == ["A", "B-1", "B-2", "B-3", "C"]
    note = val.share_class_note(inp.share_classes, inp.shares_split_factor)
    assert "class B-3 60,589,871 x 1.4773" in note and "= 1,854,387,244" in note
    assert "0001403161-26-000134" in note
    assert val.company_inputs(wh, "KO").share_classes == ()


def test_carvana_class_b_counts_zero():
    r = sc.summed_rows("CVNA", sc.load(config.EXTRACT_DIR, "CVNA"))[-1]
    a = next(c for c in r["classes"] if c["share_class"] == "A")
    b = next(c for c in r["classes"] if c["share_class"] == "B")
    assert b["factor"] == 0.0 and b["shares"] > 0 and r["val"] == a["shares"]


def test_valuation_history_uses_only_counts_filed_by_the_month_end(wh):
    rows = {r["month_end"].isoformat(): r for r in mh.history(wh, "V")}
    # Visa's FY2026 10-K was filed on 2026-11-05: October's month end still
    # uses the 10-Q filed on 2026-07-29, November's the 10-K.
    assert rows["2026-10-30"]["shares"] == 1_867_047_260
    assert rows["2026-10-30"]["shares_accession"] == "0001403161-26-000104"
    assert rows["2026-11-30"]["shares"] == 1_854_387_244
    assert rows["2026-11-30"]["pe"] is not None and rows["2026-11-30"]["ev_ebit"] is not None


# ------------------------------------------------------------ toy filing
TOY = b"""<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
            xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
            xmlns:dei="http://xbrl.sec.gov/dei/2024"
            xmlns:toy="http://toy.example/2026"
            xmlns:us-gaap="http://fasb.org/us-gaap/2024">
  <xbrli:context id="a">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">us-gaap:CommonClassAMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="b">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">toy:CommonClassBMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="b_qe">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">toy:CommonClassBMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="b_old">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">toy:CommonClassBMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2025-09-30</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="b_later">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">toy:CommonClassBMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-12-31</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="b_by_exchange">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000042</xbrli:identifier>
      <xbrli:segment>
        <xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">toy:CommonClassBMember</xbrldi:explicitMember>
        <xbrldi:explicitMember dimension="dei:EntityListingsExchangeAxis">exch:XNYS</xbrldi:explicitMember>
      </xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="other_filer">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000043</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">us-gaap:CommonClassAMember</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
  <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
  <dei:EntityCommonStockSharesOutstanding contextRef="a" unitRef="shares" decimals="INF">1000</dei:EntityCommonStockSharesOutstanding>
  <dei:EntityCommonStockSharesOutstanding contextRef="b" unitRef="shares" decimals="INF">200</dei:EntityCommonStockSharesOutstanding>
  <dei:EntityCommonStockSharesOutstanding contextRef="b_by_exchange" unitRef="shares" decimals="INF">7</dei:EntityCommonStockSharesOutstanding>
  <dei:EntityCommonStockSharesOutstanding contextRef="other_filer" unitRef="shares" decimals="INF">9</dei:EntityCommonStockSharesOutstanding>
  <toy:CommonStockConversionRate contextRef="b_old" unitRef="pure" decimals="4">1.6000</toy:CommonStockConversionRate>
  <toy:CommonStockConversionRate contextRef="b_qe" unitRef="pure" decimals="4">1.5000</toy:CommonStockConversionRate>
  <toy:CommonStockConversionRate contextRef="b_later" unitRef="pure" decimals="4">1.2000</toy:CommonStockConversionRate>
</xbrli:xbrl>
"""


def toy_doc(parsed: dict) -> dict:
    return {"filings": [{"accession": "acc-toy", "form": "10-Q", "filed": "2026-10-28",
                         "source_url": "https://www.sec.gov/Archives/edgar/data/42/acctoy/toy_htm.xml",
                         **parsed}]}


def test_toy_two_class_filing_conversion_rule(monkeypatch):
    parsed = sc.parse_classes(TOY, 42)
    # Two classes: the registrant's own, one StatementClassOfStockAxis member
    # each; the count split by exchange (two dimensions) and another CIK's are left out.
    assert [(c["share_class"], c["shares"], c["as_of"]) for c in parsed["classes"]] == [
        ("A", 1000.0, "2026-10-20"), ("B", 200.0, "2026-10-20")]
    assert [r["rate"] for r in parsed["rates"]] == [1.6, 1.5, 1.2]

    # Tagged rate: class B converts at the filing's latest rate on or before
    # the cover date, 1.5000 at 2026-09-30 (not the year-earlier 1.6000 nor
    # the 1.2000 dated after the cover): 1,000 + 200 x 1.5 = 1,300 class A shares.
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as converted", "class A shares",
                                                 {"A": 1, "B": "tagged"}))
    (row,) = sc.summed_rows("TOY", toy_doc(parsed))
    assert row["val"] == 1300 and row["end"] == "2026-10-20" and row["accn"] == "acc-toy"
    assert row["src"].endswith("toy_htm.xml")

    # A fixed charter ratio instead (one class A share = 1,500 class B, the
    # count in class B shares): 1,000 x 1,500 + 200 = 1,500,200.
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as converted", "class B shares", {"A": 1500, "B": 1}))
    assert sc.summed_rows("TOY", toy_doc(parsed))[0]["val"] == 1_500_200

    # Equal rights: as filed, 1,200. An excluded class: 1,000.
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as filed", "shares", {}, 1))
    assert sc.summed_rows("TOY", toy_doc(parsed))[0]["val"] == 1200
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as filed", "class A", {"A": 1, "B": "excluded"}))
    assert sc.summed_rows("TOY", toy_doc(parsed))[0]["val"] == 1000

    # Missing stays missing: no rate on or before the cover date, or a class
    # the rule does not name, gives no count for the filing.
    no_rate = {**parsed, "rates": [r for r in parsed["rates"] if r["date"] > "2026-10-20"]}
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as converted", "class A", {"A": 1, "B": "tagged"}))
    assert sc.summed_rows("TOY", toy_doc(no_rate)) == []
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as converted", "class A", {"A": 1}))
    assert sc.summed_rows("TOY", toy_doc(parsed)) == []
    rows = sc.class_rows("TOY", toy_doc(parsed))
    assert [r["factor"] for r in rows] == [1.0, None]


def test_merge_adds_the_sum_as_a_dei_row_only_for_accessions_not_held(monkeypatch):
    monkeypatch.setitem(sc.RULES, "TOY", sc.Rule("as filed", "shares", {}, 1))
    doc = toy_doc(sc.parse_classes(TOY, 42))
    facts = {"cik": 42, "facts": {"us-gaap": {}}}
    got = sc.merge(facts, "TOY", doc)
    (row,) = got["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
    assert row["val"] == 1200 and row["accn"] == "acc-toy" and len(row["classes"]) == 2
    assert "dei" not in facts["facts"]                # the input is not changed
    held = {"cik": 42, "facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2026-10-20", "val": 5, "accn": "acc-toy", "form": "10-Q", "filed": "2026-10-28"}]}}}}}
    rows = sc.merge(held, "TOY", doc)["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
    assert [r["val"] for r in rows] == [5]


def test_class_labels_and_instance_names():
    assert sc.class_label("us-gaap:CommonClassAMember") == "A"
    assert sc.class_label("goog:CapitalClassCMember") == "C"
    assert sc.class_label("v:CommonClassB1Member") == "B-1"
    assert sc.class_label("cme:ClassBCommonStockClassB3Member") == "B-3"
    assert sc.class_label("us-gaap:CommonStockMember") is None
    # Inline XBRL: the extracted _htm.xml; before 2019, the one instance .xml.
    idx = {"directory": {"item": [{"name": n} for n in (
        "v-20160930.xml", "v-20160930_cal.xml", "v-20160930_def.xml", "v-20160930_lab.xml",
        "v-20160930_pre.xml", "v-20160930.xsd", "FilingSummary.xml", "Financial_Report.xlsx")]}}
    assert sc.instance_name(idx, "v-20160930x10k.htm") == "v-20160930.xml"
    idx = {"directory": {"item": [{"name": "goog-20251231.htm"}, {"name": "goog-20251231_htm.xml"}]}}
    assert sc.instance_name(idx, "goog-20251231.htm") == "goog-20251231_htm.xml"


def test_every_rule_company_has_a_count_and_a_quoted_source():
    for t, rule in sc.RULES.items():
        assert t in config.COMPANIES and rule.source.startswith("10-K 0")
        doc = sc.load(config.EXTRACT_DIR, t)
        rows = sc.summed_rows(t, doc)
        assert rows, t
        # every filing in the file is a 10-K or 10-Q filed from 2016
        assert all(f["form"] in sc.FORMS and f["filed"] >= sc.FIRST_FILED for f in doc["filings"])


def test_the_workbook_sources_sheet_lists_each_class(wh):
    import io

    import openpyxl

    from equity_desk import workbook as xw
    wb = openpyxl.load_workbook(io.BytesIO(xw.company_dcf_xlsx(wh, "V", {})))
    rows = [[c.value for c in r] for r in wb["Sources"].iter_rows()]
    classes = [r for r in rows if isinstance(r[0], str) and r[0].strip().startswith("Class ")]
    assert [r[0].strip() for r in classes] == [f"Class {c} (cover page, as converted)"
                                              for c in ("A", "B-1", "B-2", "B-3", "C")]
    b3 = classes[3]
    assert b3[2] == 60_589_871 and b3[4] == "0001403161-26-000134"
    assert "v:CommonClassB3Member" in b3[3] and "x 1.4773" in b3[3]
    assert b3[7].endswith("/000140316126000134/v-20260930_htm.xml")
    # A finance filer's residual income workbook lists them too (Berkshire).
    wb = openpyxl.load_workbook(io.BytesIO(xw.company_ri_xlsx(wh, "BRK-B", {"payout_ratio": 0.0})))
    text = [str(c.value) for r in wb["Sources"].iter_rows() for c in r if c.value]
    assert any("us-gaap:CommonClassAMember] x 1500" in t for t in text)
