"""Removing a tag from the filings must give 'not available', never zero or a guess."""

import json

from equity_desk.warehouse import build

from conftest import FIXED_TODAY


def drop_tag(extract_dir, ticker, tag):
    p = extract_dir / "sec" / f"companyfacts_{ticker}.json"
    data = json.loads(p.read_text())
    del data["facts"]["us-gaap"][tag]
    p.write_text(json.dumps(data))


def test_removed_operating_income_gives_null_ratios(extract_copy):
    drop_tag(extract_copy, "AAPL", "OperatingIncomeLoss")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    row = con.execute("SELECT operating_income FROM mart.fundamentals_wide "
                      "WHERE ticker='AAPL' AND fiscal_year=2024").fetchone()
    assert row == (None,)
    for name in ("operating_margin", "roic", "interest_cover"):
        value = con.execute("SELECT value FROM mart.ratios WHERE ticker='AAPL' AND fiscal_year=2024 "
                            "AND ratio=?", [name]).fetchone()[0]
        assert value is None, name
    assert con.execute("SELECT ev_ebit FROM mart.valuation_snapshot WHERE ticker='AAPL'").fetchone() == (None,)
    # Other ratios are unaffected.
    gm = con.execute("SELECT value FROM mart.ratios WHERE ticker='AAPL' AND fiscal_year=2024 "
                     "AND ratio='gross_margin'").fetchone()[0]
    assert round(gm, 5) == 0.46206


def test_removed_gross_profit_is_derived_and_labelled(extract_copy):
    drop_tag(extract_copy, "AAPL", "GrossProfit")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    value, formula = con.execute("SELECT value, formula FROM mart.ratios WHERE ticker='AAPL' "
                                 "AND fiscal_year=2024 AND ratio='gross_margin'").fetchone()
    # (391,035 - 210,352) / 391,035 = 180,683 / 391,035: same figure, but the formula says how.
    assert round(value, 5) == 0.46206
    assert "not tagged" in formula


def test_freshness_reports_age_in_days(wh):
    ages = dict(wh.execute("SELECT table_name, age_days FROM mart.freshness").fetchall())
    assert ages == {"raw.xbrl_facts": 0, "raw.companies": 0, "raw.prices": 0,
                    "raw.treasury_yields": 0, "raw.filing_passages": 0}


def test_removed_tag_reads_not_available_in_the_screener(extract_copy):
    from equity_desk import screener as scr
    from equity_desk.views.screener import screener_result

    drop_tag(extract_copy, "AAPL", "OperatingIncomeLoss")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    aapl = next(r for r in scr.universe(con) if r["ticker"] == "AAPL")
    assert aapl["operating_margin"] is None and aapl["roic"] is None and aapl["ev_ebit"] is None
    shown = scr.display_rows([aapl])[0]
    for key in ("operating_margin", "roic", "ev_ebit"):
        assert shown[key] == "not available", key
    # Unaffected figures still show: FY2026 gross margin and P/E.
    assert shown["gross_margin"] == "48.8%" and shown["pe"] == "38.09x"

    # Operating margin between -1% and +1%: a missing value read as zero would
    # pass. Kept as 'not available' by default, dropped only when asked.
    n = len(scr.METRICS)
    i = [m.key for m in scr.METRICS].index("operating_margin")
    mins, maxs = [None] * n, [None] * n
    mins[i], maxs[i] = -1, 1
    kept, _ = screener_result(con, mins, maxs, [], None)
    row = next(d for d in kept if d["ticker"] == "[AAPL](/?ticker=AAPL)")
    assert row["operating_margin"] == "not available"
    assert row["operating_margin"] != "0.0%"
    dropped, _ = screener_result(con, mins, maxs, ["exclude"], None)
    assert all("AAPL" not in d["ticker"] for d in dropped)
    # Sorted by operating margin, AAPL goes after every company with a figure.
    ordered, _ = screener_result(con, [None] * n, [None] * n, [],
                                 [{"column_id": "operating_margin", "direction": "desc"}])
    pos = [d["ticker"] for d in ordered].index("[AAPL](/?ticker=AAPL)")
    assert all(d["operating_margin"] != "not available" for d in ordered[:pos])
