"""Quarterly figures and trailing twelve-month (TTM) ratios.

Apple's TTM figures are worked by hand from the 10-Q and 10-K figures in the
committed extract (data/extract/sec/companyfacts_AAPL.json), each with its
accession number, and compared with mart.ttm and mart.ratios_ttm. A quarter
taken out of the extract must give "not available", never a sum of three.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from equity_desk import config, queries
from equity_desk import screener as scr
from equity_desk.bench import python_ttm_ratios
from equity_desk.quarterly import calendar, normalise_quarters
from equity_desk.views.company import ratio_table, statement_table
from equity_desk.views.screener import screener_result
from equity_desk.warehouse import build

FIXED_TODAY = date(2026, 12, 22)
M = 1e6


def ttm_row(con, ticker: str, period_end: str) -> dict:
    cur = con.execute("SELECT * FROM mart.ttm WHERE ticker=? AND period_end=?", [ticker, period_end])
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


def ttm_ratio(con, ticker: str, period_end: str, ratio: str) -> float | None:
    return con.execute("SELECT value FROM mart.ratios_ttm WHERE ticker=? AND period_end=? AND ratio=?",
                       [ticker, period_end, ratio]).fetchone()[0]


# --------------------------------------------------------------- Apple by hand
def test_apple_ttm_revenue_to_june_2026_worked_by_hand(wh):
    # Apple's fiscal year ends on the last Saturday of September. The twelve
    # months to 27 June 2026 are Q4 of FY2025 and Q1 to Q3 of FY2026.
    #
    # Q4 FY2025 has no 10-Q; it is the year minus the first three quarters
    # (RevenueFromContractWithCustomerExcludingAssessedTax, $m):
    #   FY2025 (year to 27 Sep 2025), 10-K 0000320193-26-000026 (also first
    #   filed in 0000320193-25-000079)                        416,161
    #   - Q1 FY2025 (to 28 Dec 2024), 10-Q 0000320193-26-000006  124,300
    #   - Q2 FY2025 (to 29 Mar 2025), 10-Q 0000320193-26-000013   95,359
    #   - Q3 FY2025 (to 28 Jun 2025), 10-Q 0000320193-26-000020   94,036
    #   = 416,161 - 313,695                                     = 102,466
    # (each FY2025 quarter is taken from the latest 10-Q that reports it, the
    # comparative column of the FY2026 10-Q; the first filing had the same value).
    # The three FY2026 quarters, each the 10-Q's three-month column:
    #   Q1 FY2026 (to 27 Dec 2025), 10-Q 0000320193-26-000006   143,756
    #   Q2 FY2026 (to 28 Mar 2026), 10-Q 0000320193-26-000013   111,184
    #   Q3 FY2026 (to 27 Jun 2026), 10-Q 0000320193-26-000020   109,417
    # TTM revenue = 102,466 + 143,756 + 111,184 + 109,417     = 466,823
    # Cross-check: FY2025 + nine months FY2026 - nine months FY2025
    #            = 416,161 + 364,357 - 313,695                  = 466,823
    t = ttm_row(wh, "AAPL", "2026-06-27")
    assert t["contiguous"] and t["window_days"] == 364
    assert str(t["window_start"]) == "2025-06-29"
    assert t["revenue"] == 466_823 * M
    assert ttm_ratio(wh, "AAPL", "2026-06-27", "revenue") == 466_823 * M

    q4 = wh.execute("SELECT value, derived, accession, formula FROM staging.quarterly_fundamentals "
                    "WHERE ticker='AAPL' AND concept='revenue' AND fiscal_year=2025 "
                    "AND fiscal_quarter=4").fetchone()
    assert q4[0] == 102_466 * M and q4[1] is True
    assert q4[2] == "0000320193-26-000026"          # the 10-K that closes the year
    for acc in ("0000320193-26-000026", "0000320193-26-000006", "0000320193-26-000013",
                "0000320193-26-000020"):
        assert acc in q4[3]


def test_apple_ttm_free_cash_flow_and_roe_worked_by_hand(wh):
    # Apple's 10-Qs give the cash flow statement only as the year to date, so
    # Q2 and Q3 are differences of two year-to-date figures. Over a TTM window
    # this comes to FY2025 + nine months FY2026 - nine months FY2025 ($m):
    #   operating cash flow  111,482 (10-K 0000320193-26-000026)
    #                      + 116,996 (10-Q 0000320193-26-000020, nine months FY2026)
    #                      -  81,754 (10-Q 0000320193-26-000020, nine months FY2025) = 146,724
    #   capital expenditure   12,715 +   6,799 -   9,473                          =  10,041
    #   free cash flow = 146,724 - 10,041                                         = 136,683
    #   net income     = 112,010 + 101,464 - 84,544                               = 128,930
    # ROE uses equity at the latest quarter end, 27 June 2026: 107,520
    # (10-Q 0000320193-26-000020): 128,930 / 107,520 = 1.19912 (119.9%).
    assert ttm_ratio(wh, "AAPL", "2026-06-27", "free_cash_flow") == 136_683 * M
    assert ttm_ratio(wh, "AAPL", "2026-06-27", "net_income") == 128_930 * M
    assert ttm_ratio(wh, "AAPL", "2026-06-27", "roe") == pytest.approx(128_930 / 107_520, abs=1e-12)
    q2 = wh.execute("SELECT value, derived, formula FROM staging.quarterly_fundamentals "
                    "WHERE ticker='AAPL' AND concept='operating_cash_flow' AND fiscal_year=2026 "
                    "AND fiscal_quarter=2").fetchone()
    # six months 82,627 (0000320193-26-000013) - three months 53,925 (0000320193-26-000006)
    assert q2[0] == (82_627 - 53_925) * M and q2[1] is True
    assert q2[2] == ("6 months to date (0000320193-26-000013) - 3 months to date "
                     "(0000320193-26-000006)")


def test_apple_latest_ttm_is_fiscal_2026_and_the_company_view_shows_it(wh):
    # Apple's latest quarter is its fiscal year end, so the TTM to 26 September
    # 2026 is the four quarters of FY2026 and adds up to the 10-K's
    # 478,834 (0000320193-26-000026).
    ttm = queries.latest_ttm(wh, "AAPL")
    assert ttm.period_end == "2026-09-26" and ttm.contiguous
    assert ttm.values["revenue"] == 478_834 * M
    fy = wh.execute("SELECT revenue FROM mart.fundamentals_wide WHERE ticker='AAPL' "
                    "AND fiscal_year=2026").fetchone()[0]
    assert ttm.values["revenue"] == fy
    assert "FY2026 Q4 derived: fiscal year (0000320193-26-000026)" in ttm.sources["revenue"]

    years = queries.fiscal_years(wh, "AAPL")
    lines = queries.statement(wh, "AAPL", "income", years, ttm)
    revenue = next(line for line in lines if line.concept == "revenue")
    assert revenue.ttm == "$478,834m"
    rnd = next(line for line in lines if line.concept == "rnd")
    assert rnd.ttm is None                       # no quarterly figure for R&D
    table = str(statement_table(lines, years, None, ttm.header("income")))
    head = "'TTM to', Br(None), Span(children='2026-09-26', className='text-nowrap')"
    assert head in table and "$478,834m" in table
    balance = queries.statement(wh, "AAPL", "balance", years, ttm)
    equity = next(line for line in balance if line.concept == "equity")
    assert equity.ttm == "$112,093m" and ttm.header("balance") == "At 2026-09-26"
    rows = queries.ratios(wh, "AAPL", years, ttm)
    cagr = next(r for r in rows if r["ratio"] == "revenue_cagr_3y")
    assert cagr["ttm"] is None                   # no TTM version
    assert head in str(ratio_table(rows, years, ttm.header("ratios")))


def test_ttm_puts_the_screen_on_a_common_recent_window(wh):
    fy = scr.universe(wh, "fy")
    ttm = scr.universe(wh, "ttm")
    assert [r["ticker"] for r in fy] == [r["ticker"] for r in ttm]
    aapl = next(r for r in ttm if r["ticker"] == "AAPL")
    assert str(aapl["ttm_end"]) == "2026-09-26" and aapl["revenue_cagr_3y"] is None
    ko = next(r for r in ttm if r["ticker"] == "KO")
    ko_fy = next(r for r in fy if r["ticker"] == "KO")
    # Coca-Cola: fiscal 2025 (to 31 Dec 2025) against the TTM to 2 Oct 2026.
    assert ko_fy["fiscal_year"] == 2025 and str(ko["ttm_end"]) == "2026-10-02"
    assert ko["pe"] is not None and ko["pe"] != ko_fy["pe"]
    rows, summary = screener_result(wh, [None] * len(scr.METRICS), [None] * len(scr.METRICS),
                                    [], None, "ttm")
    assert "trailing twelve months to each company's latest quarter end" in summary
    assert next(r for r in rows if r["name"] == ko["name"])["fiscal_year"] == "TTM to 2026-10-02"
    with pytest.raises(ValueError):
        scr.universe(wh, "quarter")


# --------------------------------------------------------- a missing quarter
def _drop(extract_dir, ticker: str, accession: str, tags: set[str] | None = None) -> None:
    path = extract_dir / "sec" / f"companyfacts_{ticker}.json"
    facts = json.loads(path.read_text())
    for tag, body in facts["facts"]["us-gaap"].items():
        if tags is not None and tag not in tags:
            continue
        for unit, rows in body["units"].items():
            body["units"][unit] = [r for r in rows if r.get("accn") != accession]
    path.write_text(json.dumps(facts))


def test_a_missing_10q_gives_not_available_not_a_sum_of_three(extract_copy):
    # Take Apple's Q2 FY2026 10-Q (0000320193-26-000013) out of the extract.
    # The quarter to 28 March 2026 then leaves the calendar, so no window that
    # would contain it is contiguous, and the fourth quarter cannot be derived.
    _drop(extract_copy, "AAPL", "0000320193-26-000013")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    try:
        quarters = [r[0] for r in con.execute(
            "SELECT CAST(period_end AS VARCHAR) FROM mart.fundamentals_quarterly "
            "WHERE ticker='AAPL' AND fiscal_year=2026 ORDER BY 1").fetchall()]
        assert quarters == ["2025-12-27", "2026-06-27", "2026-09-26"]
        for end in ("2026-06-27", "2026-09-26"):
            t = ttm_row(con, "AAPL", end)
            assert t["contiguous"] is False and t["revenue"] is None and t["net_income"] is None
        ttm = queries.latest_ttm(con, "AAPL")
        assert ttm.values["revenue"] is None
        assert ttm.sources["revenue"].startswith("not available")
        years = queries.fiscal_years(con, "AAPL")
        revenue = next(line for line in queries.statement(con, "AAPL", "income", years, ttm)
                       if line.concept == "revenue")
        assert revenue.ttm == queries.NOT_AVAILABLE
        margin = next(r for r in queries.ratios(con, "AAPL", years, ttm)
                      if r["ratio"] == "operating_margin")
        assert margin["ttm"] == queries.NOT_AVAILABLE
        rows, _ = screener_result(con, [None] * len(scr.METRICS), [None] * len(scr.METRICS),
                                  [], None, "ttm")
        aapl = next(r for r in rows if r["ticker"].startswith("[AAPL]"))
        assert aapl["net_margin"] == queries.NOT_AVAILABLE
        assert aapl["revenue_growth"] == queries.NOT_AVAILABLE
        # The fiscal-year figures are untouched.
        assert con.execute("SELECT revenue FROM mart.fundamentals_wide WHERE ticker='AAPL' "
                           "AND fiscal_year=2026").fetchone()[0] == 478_834 * M
    finally:
        con.close()


def test_a_quarter_that_lacks_one_line_leaves_only_that_line_not_available(extract_copy):
    # Only the revenue facts of that 10-Q removed: the quarter stays in the
    # calendar, so net income still has four quarters, but revenue has three.
    _drop(extract_copy, "AAPL", "0000320193-26-000013",
          {"RevenueFromContractWithCustomerExcludingAssessedTax"})
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    try:
        t = ttm_row(con, "AAPL", "2026-06-27")
        assert t["contiguous"] is True
        assert t["revenue"] is None
        assert t["net_income"] == 128_930 * M
        assert ttm_ratio(con, "AAPL", "2026-06-27", "net_margin") is None
        assert ttm_ratio(con, "AAPL", "2026-06-27", "roe") is not None
    finally:
        con.close()


# ------------------------------------------- the rules on a hand-made company
# A made-up company (not SEC data): fiscal year = calendar year. Its 10-Qs give
# revenue for each quarter and operating cash flow only as the year to date.
def _row(start, end, val, accn, form, filed):
    return {"start": start, "end": end, "val": val, "accn": accn, "form": form, "filed": filed}


TOY = {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [
        _row("2025-01-01", "2025-03-31", 100, "q1", "10-Q", "2025-04-30"),
        _row("2025-04-01", "2025-06-30", 110, "q2", "10-Q", "2025-07-30"),
        _row("2025-01-01", "2025-06-30", 210, "q2", "10-Q", "2025-07-30"),
        _row("2025-07-01", "2025-09-30", 120, "q3", "10-Q", "2025-10-30"),
        _row("2025-01-01", "2025-12-31", 460, "k", "10-K", "2026-02-20"),
        # restated in next year's Q1 10-Q as a comparative: the later filing wins
        _row("2025-01-01", "2025-03-31", 101, "q1b", "10-Q", "2026-04-30"),
        _row("2026-01-01", "2026-03-31", 140, "q1b", "10-Q", "2026-04-30"),
        # a twelve-month figure in a 10-Q (as Amazon gives): starts no fiscal year
        _row("2025-04-01", "2026-03-31", 999, "q1b", "10-Q", "2026-04-30"),
    ]}},
    "SalesRevenueNet": {"units": {"USD": [   # lower in the priority order
        _row("2025-01-01", "2025-03-31", 5, "q1", "10-Q", "2025-04-30")]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
        _row("2025-01-01", "2025-03-31", 30, "q1", "10-Q", "2025-04-30"),
        _row("2025-01-01", "2025-06-30", 70, "q2", "10-Q", "2025-07-30"),
        _row("2025-01-01", "2025-09-30", 100, "q3", "10-Q", "2025-10-30"),
        _row("2025-01-01", "2025-12-31", 150, "k", "10-K", "2026-02-20")]}},
    "StockholdersEquity": {"units": {"USD": [
        {"end": "2025-09-30", "val": 500, "accn": "q3", "form": "10-Q", "filed": "2025-10-30"}]}},
}}}


def test_quarterly_rules_on_a_hand_made_company():
    n = normalise_quarters(TOY, "TOY")
    cal = [(q.fiscal_year, q.fiscal_quarter, q.period_start, q.period_end) for q in n.quarters]
    assert cal == [(2025, 1, "2025-01-01", "2025-03-31"), (2025, 2, "2025-04-01", "2025-06-30"),
                   (2025, 3, "2025-07-01", "2025-09-30"), (2025, 4, "2025-10-01", "2025-12-31"),
                   (2026, 1, "2026-01-01", "2026-03-31")]
    rev = {(f.fiscal_year, f.fiscal_quarter): f for f in n.chosen if f.concept == "revenue"}
    assert rev[(2025, 1)].value == 101 and rev[(2025, 1)].accession == "q1b"   # latest filing
    assert rev[(2025, 1)].tag == "Revenues"                                    # tag priority
    # Q4 = year - Q1 - Q2 - Q3 = 460 - 101 - 110 - 120 = 129, cited to the 10-K
    q4 = rev[(2025, 4)]
    assert (q4.value, q4.derived, q4.accession) == (129, True, "k")
    assert q4.formula == "fiscal year (k) - Q1 - Q2 - Q3 (q1b, q2, q3)"
    cash = {(f.fiscal_year, f.fiscal_quarter): f.value for f in n.chosen
            if f.concept == "operating_cash_flow"}
    # year to date differences: Q2 = 70 - 30, Q3 = 100 - 70, Q4 = 150 - (30 + 40 + 30)
    assert cash == {(2025, 1): 30, (2025, 2): 40, (2025, 3): 30, (2025, 4): 50}
    assert ("operating_cash_flow", 2026, 1) in n.missing     # nothing to derive it from
    assert n.value("equity", 2025, 3) == 500


def test_python_ttm_needs_four_contiguous_quarters():
    # Hand-made calendar: four quarters adding to 100 + 110 + 120 + 130 = 460.
    cal = [(2025, 1, "2025-01-01", "2025-03-31"), (2025, 2, "2025-04-01", "2025-06-30"),
           (2025, 3, "2025-07-01", "2025-09-30"), (2025, 4, "2025-10-01", "2025-12-31")]
    vals = {(2025, k): {"revenue": v, "net_income": v / 10}
            for k, v in zip((1, 2, 3, 4), (100, 110, 120, 130))}
    got = python_ttm_ratios(cal, vals)
    assert got[(2025, 4, "revenue")] == 460 and got[(2025, 3, "revenue")] is None
    assert got[(2025, 4, "net_margin")] == pytest.approx(46 / 460)
    # a day missing between Q2 and Q3: not contiguous
    gap = cal[:2] + [(2025, 3, "2025-07-02", "2025-09-30")] + cal[3:]
    assert python_ttm_ratios(gap, vals)[(2025, 4, "revenue")] is None
    # Q3 not stored at all
    assert python_ttm_ratios([cal[0], cal[1], cal[3]], vals)[(2025, 4, "revenue")] is None
    # Q3 stored without revenue
    assert python_ttm_ratios(cal, {**vals, (2025, 3): {}})[(2025, 4, "revenue")] is None


def test_calendar_handles_a_costco_style_16_week_fourth_quarter(wh):
    # Costco's year is 12, 12, 12 and 16 weeks: the derived fourth quarter
    # covers 112 days and the window still adds up to one fiscal year.
    t = ttm_row(wh, "COST", "2026-08-30")
    assert t["contiguous"] and t["window_days"] == 364
    fy = wh.execute("SELECT revenue FROM mart.fundamentals_wide WHERE ticker='COST' "
                    "AND fiscal_year=2026").fetchone()[0]
    assert t["revenue"] == fy


def test_calendar_ignores_twelve_month_figures_in_a_10q(wh):
    # Amazon's 10-Qs also report trailing twelve-month cash flows; they must
    # not start a fiscal year of their own.
    rows = wh.execute("SELECT fiscal_year, fiscal_quarter, CAST(period_end AS VARCHAR) "
                      "FROM staging.fiscal_quarters WHERE ticker='AMZN' ORDER BY period_end").fetchall()
    assert all(1 <= q <= 4 for _, q, _ in rows)
    assert len({(y, q) for y, q, _ in rows}) == len(rows)
    facts = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_AMZN.json").read_text())
    assert len(calendar(facts["facts"], "AMZN")) == len(rows)


# ---------------------------------------------------- the evaluation catches it
def test_evaluation_flags_a_changed_quarter_and_a_changed_ttm_ratio():
    from equity_desk import evaluation as E
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    try:
        con.execute("UPDATE staging.quarterly_fundamentals SET value = value + 1e6 "
                    "WHERE ticker='KO' AND concept='revenue' AND fiscal_year=2026 AND fiscal_quarter=1")
        con.execute("UPDATE mart.ratios_ttm SET value = value + 0.01 "
                    "WHERE ticker='MSFT' AND ratio='net_margin' AND value IS NOT NULL")
        raw = E.load_raw()
        fam, values = E.quarter_checks(con, raw)
        assert fam.checked - fam.passed == 1
        assert fam.failures[0]["ticker"] == "KO" and "raw gives" in fam.failures[0]["problem"]
        ttm = E.ttm_ratio_checks(con, values)
        bad = {(f["ticker"], f["ratio"]) for f in ttm.failures}
        assert bad == {("MSFT", "net_margin")}
    finally:
        con.close()
