"""Calendar-year figures (mart.fundamentals_calendar, mart.ratios_calendar).

Calendar year Y of a company is its four contiguous fiscal quarters whose
last one ends within 46 days of 31 December Y (the nearer one if two do).
Apple's and Walmart's calendar 2025 revenue are worked by hand from the 10-Q
and 10-K figures in the committed extract, each with its accession number.
The rule's edges (46 days either side, a tie, a missing quarter, quarters
that do not join) are checked on a made-up company with the Python
recomputation, and the SQL mart is checked against that recomputation on all
100 companies.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from equity_desk import bench, config, queries
from equity_desk import compare as cmp
from equity_desk import screener as scr
from equity_desk.views.compare import ratio_table
from equity_desk.views.screener import period_choice, screener_result
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

M = 1e6


def cal_row(con, ticker: str, year: int) -> dict:
    cur = con.execute("SELECT * FROM mart.fundamentals_calendar WHERE ticker=? AND calendar_year=?",
                      [ticker, year])
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


def cal_ratio(con, ticker: str, year: int, ratio: str) -> float | None:
    return con.execute("SELECT value FROM mart.ratios_calendar WHERE ticker=? AND calendar_year=? "
                       "AND ratio=?", [ticker, year, ratio]).fetchone()[0]


# ------------------------------------------------------------ worked by hand
def test_apple_calendar_2025_revenue_worked_by_hand(wh):
    # Apple's fiscal year ends on the last Saturday of September, so its
    # fiscal years run October to September. The quarter end nearest
    # 31 December 2025 is 27 December 2025 (4 days before, within 46), the end
    # of Q1 of fiscal 2026. Calendar 2025 is that quarter and the three before
    # it: Q2, Q3 and Q4 of fiscal 2025, 29 December 2024 to 27 December 2025.
    #
    # RevenueFromContractWithCustomerExcludingAssessedTax, $m:
    #   Q2 FY2025 (to 29 Mar 2025), 10-Q 0000320193-26-000013    95,359
    #   Q3 FY2025 (to 28 Jun 2025), 10-Q 0000320193-26-000020    94,036
    #   Q4 FY2025 (to 27 Sep 2025): no 10-Q; the 10-K year minus three quarters
    #     FY2025, 10-K 0000320193-26-000026                     416,161
    #     - Q1 FY2025 (to 28 Dec 2024), 10-Q 0000320193-26-000006  124,300
    #     - Q2 - Q3 as above                         - 95,359 - 94,036
    #     = 102,466
    #   Q1 FY2026 (to 27 Dec 2025), 10-Q 0000320193-26-000006   143,756
    # Calendar 2025 = 95,359 + 94,036 + 102,466 + 143,756       = 435,617
    # Cross-check: FY2025 10-K - Q1 FY2025 + Q1 FY2026
    #            = 416,161 - 124,300 + 143,756                  = 435,617
    # The fiscal 2025 figures are stored from the latest filing that reports
    # them, the comparative columns of the fiscal 2026 10-Qs and 10-K; the
    # first filings give the same values: Q1 0000320193-25-000008, Q2
    # 0000320193-25-000057, Q3 0000320193-25-000073, the year 0000320193-25-000079.
    assert 95_359 + 94_036 + (416_161 - 124_300 - 95_359 - 94_036) + 143_756 == 435_617
    r = cal_row(wh, "AAPL", 2025)
    assert r["quarters_used"] == "FY2025 Q2, FY2025 Q3, FY2025 Q4, FY2026 Q1"
    assert (r["fiscal_year"], r["fiscal_quarter"]) == (2026, 1)
    assert (r["first_fiscal_year"], r["first_fiscal_quarter"]) == (2025, 2)
    assert str(r["window_start"]) == "2024-12-29" and str(r["period_end"]) == "2025-12-27"
    assert r["days_from_year_end"] == -4 and r["window_days"] == 364
    assert r["contiguous"] is True and r["refusal_reason"] is None
    assert r["revenue"] == 435_617 * M
    assert cal_ratio(wh, "AAPL", 2025, "revenue") == 435_617 * M
    # Apple's fiscal 2025 revenue is a different twelve months.
    fy = wh.execute("SELECT revenue FROM mart.fundamentals_wide WHERE ticker='AAPL' "
                    "AND fiscal_year=2025").fetchone()[0]
    assert fy == 416_161 * M
    # The figures behind the sum, as stored with their accessions.
    got = dict(wh.execute(
        "SELECT fiscal_year * 10 + fiscal_quarter, accession FROM staging.quarterly_fundamentals "
        "WHERE ticker='AAPL' AND concept='revenue' AND period_end BETWEEN '2025-01-01' "
        "AND '2025-12-31'").fetchall())
    assert got == {20252: "0000320193-26-000013", 20253: "0000320193-26-000020",
                   20254: "0000320193-26-000026", 20261: "0000320193-26-000006"}


def test_walmart_calendar_2025_revenue_worked_by_hand(wh):
    # Walmart's fiscal year ends on 31 January: fiscal 2026 runs 1 February
    # 2025 to 31 January 2026. 31 January 2026 is 31 days after 31 December
    # 2025 (within 46), and the quarter before it ends 31 October 2025, 61 days
    # before, so calendar 2025 is fiscal 2026, all four quarters.
    #
    # Revenues, $m:
    #   Q1 FY2026 (to 30 Apr 2025), 10-Q 0000104169-26-000102   165,609
    #   Q2 FY2026 (to 31 Jul 2025), 10-Q 0000104169-26-000154   177,402
    #   Q3 FY2026 (to 31 Oct 2025), 10-Q 0000104169-26-000174   179,496
    #   Q4 FY2026 (to 31 Jan 2026) = the 10-K year minus the three quarters
    #     FY2026, 10-K 0000104169-26-000055                     713,163
    #     - 165,609 - 177,402 - 179,496                       = 190,656
    # Calendar 2025 = 165,609 + 177,402 + 179,496 + 190,656     = 713,163,
    # the fiscal 2026 total revenues printed in the 10-K. The three quarters
    # are stored from the latest 10-Q that reports them (the fiscal 2027 10-Qs'
    # comparative columns); the first 10-Qs, 0000104169-25-000090, -000137 and
    # -000191, give the same values.
    assert 165_609 + 177_402 + 179_496 + (713_163 - 165_609 - 177_402 - 179_496) == 713_163
    r = cal_row(wh, "WMT", 2025)
    assert r["quarters_used"] == "FY2026 Q1, FY2026 Q2, FY2026 Q3, FY2026 Q4"
    assert str(r["window_start"]) == "2025-02-01" and str(r["period_end"]) == "2026-01-31"
    assert r["days_from_year_end"] == 31 and r["window_days"] == 365
    assert r["revenue"] == 713_163 * M
    fy = wh.execute("SELECT value, accession FROM staging.fundamentals WHERE ticker='WMT' "
                    "AND fiscal_year=2026 AND concept='revenue'").fetchone()
    assert fy == (713_163 * M, "0000104169-26-000055")
    # Calendar 2024 is fiscal 2025 (to 31 January 2025): $680,985m in the same 10-K.
    assert cal_row(wh, "WMT", 2024)["revenue"] == 680_985 * M
    # Growth 713,163 / 680,985 - 1 = 4.725%.
    assert cal_ratio(wh, "WMT", 2025, "revenue_growth") == pytest.approx(713_163 / 680_985 - 1,
                                                                          abs=1e-12)
    assert round(cal_ratio(wh, "WMT", 2025, "revenue_growth") * 100, 3) == 4.725


def test_costco_has_two_quarter_ends_within_46_days_and_takes_the_nearer(wh):
    # Costco's first fiscal quarter is 12 weeks to late November and its second
    # 12 weeks to mid-February. For 2025 both are within 46 days of
    # 31 December: 23 November 2025 (38 days before) and 15 February 2026
    # (46 days after). The nearer one closes calendar 2025.
    ends = [str(e) for (e,) in wh.execute(
        "SELECT period_end FROM mart.fundamentals_quarterly WHERE ticker='COST' "
        "AND abs(period_end - DATE '2025-12-31') <= 46 ORDER BY 1").fetchall()]
    assert ends == ["2025-11-23", "2026-02-15"]
    r = cal_row(wh, "COST", 2025)
    assert str(r["period_end"]) == "2025-11-23" and r["days_from_year_end"] == -38
    assert r["quarters_used"] == "FY2025 Q2, FY2025 Q3, FY2025 Q4, FY2026 Q1"
    # The 15 February 2026 quarter closes no calendar year.
    assert wh.execute("SELECT count(*) FROM mart.fundamentals_calendar WHERE ticker='COST' "
                      "AND period_end = DATE '2026-02-15'").fetchone()[0] == 0


def test_calendar_flows_equal_the_ttm_at_the_closing_quarter(wh):
    # The same four quarters: every contiguous calendar year equals mart.ttm
    # at its closing quarter (also a dbt schema test).
    diff = wh.execute(
        "SELECT count(*) FROM mart.fundamentals_calendar c JOIN mart.ttm t "
        "USING (ticker, quarter_index) WHERE c.contiguous AND (c.revenue IS DISTINCT FROM t.revenue "
        "OR c.net_income IS DISTINCT FROM t.net_income OR c.capex IS DISTINCT FROM t.capex)"
    ).fetchone()[0]
    assert diff == 0


def test_how_many_companies_have_a_calendar_2025(wh):
    assert queries.calendar_year(wh) == 2025
    n, contiguous, revenue = wh.execute(
        "SELECT count(*), count(*) FILTER (WHERE contiguous), count(revenue) "
        "FROM mart.fundamentals_calendar WHERE calendar_year = 2025").fetchone()
    assert (n, contiguous, revenue) == (100, 100, 99)
    # BNY reports no revenue line in its 10-Qs, so its calendar revenue is not available.
    assert wh.execute("SELECT ticker FROM mart.fundamentals_calendar WHERE calendar_year = 2025 "
                      "AND revenue IS NULL").fetchall() == [("BNY",)]


# -------------------------------------------------------- a missing quarter
def _drop_quarter(extract_dir, ticker: str, end: str) -> None:
    """Remove every fact ending on `end` (the quarter's own figures, the year
    to date and the balance sheet at that date) from the company facts."""
    path = extract_dir / "sec" / f"companyfacts_{ticker}.json"
    facts = json.loads(path.read_text())
    for body in facts["facts"]["us-gaap"].values():
        for unit, rows in body["units"].items():
            body["units"][unit] = [r for r in rows if r.get("end") != end]
    path.write_text(json.dumps(facts))


def test_a_missing_quarter_refuses_the_calendar_year(extract_copy):
    # Take Walmart's second quarter of fiscal 2026 (to 31 July 2025) out of
    # the extract: both 10-Qs that report it (0000104169-25-000137 and the
    # comparative column of 0000104169-26-000154). The quarter leaves the
    # calendar, so calendar 2025 has three quarters: refused, every flow and
    # ratio not available, never a sum of three. Calendar 2024 is untouched.
    _drop_quarter(extract_copy, "WMT", "2025-07-31")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    try:
        r = cal_row(con, "WMT", 2025)
        assert r["contiguous"] is False
        assert r["refusal_reason"] == "a fiscal quarter is missing"
        assert r["revenue"] is None and r["net_income"] is None and r["free_cash_flow"] is None
        assert cal_ratio(con, "WMT", 2025, "operating_margin") is None
        assert cal_ratio(con, "WMT", 2025, "revenue_growth") is None
        assert cal_row(con, "WMT", 2024)["revenue"] == 680_985 * M
        rows, summary = screener_result(con, [None] * len(scr.METRICS), [None] * len(scr.METRICS),
                                        [], None, "cal")
        wmt = next(r for r in rows if r["ticker"].startswith("[WMT]"))
        assert wmt["fiscal_year"] == "CY2025: not available (a fiscal quarter is missing)"
        assert wmt["operating_margin"] == queries.NOT_AVAILABLE
        assert "calendar 2025: 99 of 100 companies have its four quarters" in summary
    finally:
        con.close()


# ------------------------------------------- the rule on a made-up company
def _quarters(first_end: date, n: int, step_days: int = 91):
    """A made-up company's calendar of n back-to-back quarters (not SEC data),
    the first ending on first_end, with revenue 100, 101, ... per quarter."""
    cal, values = [], {}
    end = first_end
    for i in range(n):
        start = end - timedelta(days=step_days - 1)
        fy, fq = 2023 + i // 4, i % 4 + 1
        cal.append((fy, fq, start.isoformat(), end.isoformat()))
        values[(fy, fq)] = {"revenue": 100.0 + i, "net_income": 10.0, "operating_income": 20.0,
                            "operating_cash_flow": 30.0, "capex": 5.0}
        end = end + timedelta(days=step_days)
    return cal, values


@pytest.mark.parametrize("days, closes", [(-47, False), (-46, True), (0, True), (46, True),
                                          (47, False)])
def test_the_46_day_rule_both_ways(days, closes):
    # A quarter ending `days` from 31 December 2024 closes calendar 2024 when
    # |days| <= 46, before or after. The made-up quarters are 100 days apart,
    # so no other quarter end is within 46 days of that 31 December.
    last_end = date(2024, 12, 31) + timedelta(days=days)
    cal, values = _quarters(last_end - timedelta(days=100 * 7), 8, step_days=100)
    rows = bench.python_calendar(cal, values)
    if closes:
        r = rows[2024]
        assert r["period_end"] == last_end.isoformat() and r["days_from_year_end"] == days
        assert r["contiguous"] and r["revenue"] == 104 + 105 + 106 + 107
    else:
        assert 2024 not in rows


def test_two_quarter_ends_within_46_days_take_the_nearer_and_a_tie_the_earlier():
    # 12-week quarters: ends 84 days apart can both fall within 46 days.
    cal, values = _quarters(date(2024, 12, 31) - timedelta(days=84 * 5 + 40), 8, step_days=84)
    ends = [date.fromisoformat(q[3]) for q in cal]
    near = [(e - date(2024, 12, 31)).days for e in ends if abs((e - date(2024, 12, 31)).days) <= 46]
    assert near == [-40, 44]
    assert bench.python_calendar(cal, values)[2024]["days_from_year_end"] == -40
    # A tie: 42 days before and 42 after.
    cal, values = _quarters(date(2024, 12, 31) - timedelta(days=84 * 5 + 42), 8, step_days=84)
    assert bench.python_calendar(cal, values)[2024]["days_from_year_end"] == -42


def test_a_missing_quarter_or_quarters_that_do_not_join_refuse_the_year():
    # Quarters 91 days apart ending 31 March 2023 ... 27 December 2024: the
    # eighth (index 7) closes calendar 2024, the fourth (29 December 2023) 2023.
    cal, values = _quarters(date(2023, 3, 31), 8)
    closing = 7
    ok = bench.python_calendar(cal, values)
    assert ok[2024]["period_end"] == "2024-12-27" and ok[2023]["period_end"] == "2023-12-29"
    assert ok[2024]["contiguous"] and ok[2024]["revenue"] is not None
    # A quarter taken out of the calendar: three quarters and a gap.
    gap = cal[:closing - 1] + cal[closing:]
    r = bench.python_calendar(gap, values)[2024]
    assert r["refusal_reason"] == bench.CALENDAR_MISSING and r["revenue"] is None
    # A quarter that starts two days after the previous one ends.
    late = list(cal)
    fy, fq, start, end = late[closing - 1]
    late[closing - 1] = (fy, fq, (date.fromisoformat(start) + timedelta(days=1)).isoformat(), end)
    r = bench.python_calendar(late, values)[2024]
    assert r["refusal_reason"] == bench.CALENDAR_NO_JOIN and r["ratios"]["net_margin"] is None
    # One quarter without revenue: revenue not available, net income still summed.
    partial = {k: dict(v) for k, v in values.items()}
    del partial[(cal[closing][0], cal[closing][1])]["revenue"]
    r = bench.python_calendar(cal, partial)[2024]
    assert r["contiguous"] and r["revenue"] is None and r["net_income"] == 40.0
    # Growth needs the year before; the first year has none.
    assert ok[2024]["ratios"]["revenue_growth"] == pytest.approx(
        sum(100 + i for i in range(4, 8)) / sum(100 + i for i in range(0, 4)) - 1)
    assert ok[2023]["ratios"]["revenue_growth"] is None


def test_the_sql_mart_matches_the_python_recomputation_on_every_company(wh):
    rec = bench.reconcile_calendar(wh, config.EXTRACT_DIR)
    assert rec["mismatch_count"] == 0 and rec["checked"] == rec["matched"]
    assert rec["checked"] == 18_252


def test_the_recomputation_catches_a_changed_value():
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    try:
        con.execute("UPDATE mart.fundamentals_calendar SET revenue = revenue + 2 "
                    "WHERE ticker='KO' AND calendar_year=2025")
        con.execute("UPDATE mart.ratios_calendar SET value = value + 0.01 "
                    "WHERE ticker='MSFT' AND calendar_year=2024 AND ratio='net_margin'")
        rec = bench.reconcile_calendar(con, config.EXTRACT_DIR)
        assert rec["mismatch_count"] == 2
        assert {(m["ticker"], m["column"]) for m in rec["mismatches"]} == {
            ("KO", "revenue"), ("MSFT", "net_margin")}
    finally:
        con.close()


def test_evaluation_traces_every_calendar_value_to_the_raw_rows():
    from equity_desk import evaluation as E
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    try:
        raw = E.load_raw()
        _, values = E.quarter_checks(con, raw)
        fam = E.calendar_checks(con, values)
        assert fam.checked == 18_252 and fam.passed == fam.checked
        con.execute("UPDATE mart.fundamentals_calendar SET quarters_used = 'FY2025 Q1' "
                    "WHERE ticker='AAPL' AND calendar_year=2025")
        fam = E.calendar_checks(con, values)
        assert [(f["ticker"], f["column"]) for f in fam.failures] == [("AAPL", "quarters_used")]
    finally:
        con.close()


# --------------------------------------------------- screener and Compare tab
def test_screener_calendar_period_puts_every_company_on_calendar_2025(wh):
    rows = scr.universe(wh, "cal")
    assert len(rows) == 100
    by = {r["ticker"]: r for r in rows}
    assert scr.period_text(by["AAPL"]) == "CY2025: FY2025 Q2 to FY2026 Q1"
    assert scr.period_text(by["WMT"]) == "CY2025: FY2026 Q1 to FY2026 Q4"
    assert scr.period_text(by["KO"]) == "CY2025: FY2025 Q1 to FY2025 Q4"
    assert by["WMT"]["revenue_growth"] == pytest.approx(713_163 / 680_985 - 1, abs=1e-12)
    # The two growth columns that have no fiscal-year version say which periods they have.
    assert scr.BY_KEY["operating_income_growth"].label == "Operating income growth (TTM, CY)"
    for r in rows:   # no calendar version: never a fiscal-year or TTM figure instead
        assert r["pe"] is None and r["ev_ebit"] is None and r["revenue_cagr_3y"] is None
    rows, summary = screener_result(wh, [None] * len(scr.METRICS), [None] * len(scr.METRICS), [],
                                    None, "cal", "operating_margin")
    assert "calendar 2025: 100 of 100 companies have its four quarters" in summary
    assert "the percentile ranks only the latest fiscal year and TTM" in summary
    assert all(r[scr.PERCENTILE] == queries.NOT_AVAILABLE for r in rows)


def test_the_calendar_period_label_carries_the_rule_in_its_tooltip():
    text = str(period_choice(2025))
    assert "Calendar 2025" in text
    assert queries.CALENDAR_RULE in text and "46 days of 31 December" in queries.CALENDAR_RULE
    assert "Tooltip" in text and "scr-period-cal-label" in text


def test_compare_shows_a_calendar_2025_line_with_the_rule(wh):
    rows = cmp.ratio_rows(wh, ["AAPL", "WMT"])
    gross = [r for r in rows if r.ratio == "gross_margin"]
    assert [r.period for r in gross] == ["fy", "ttm", "cal"]
    cal = gross[2]
    assert cal.heading == "Calendar 2025"
    assert cal.cells["AAPL"].period == "CY2025: FY2025 Q2 to FY2026 Q1"
    assert cal.cells["WMT"].period == "CY2025: FY2026 Q1 to FY2026 Q4"
    assert cal.cells["AAPL"].value == cal_ratio(wh, "AAPL", 2025, "gross_margin")
    assert cal.cells["AAPL"].mark == "best" and cal.cells["WMT"].mark == "worst"
    assert not any(r.period == "cal" for r in rows if r.ratio == "interest_cover")
    table = str(ratio_table(rows, ["AAPL", "WMT"], {}))
    assert "Calendar 2025" in table and queries.CALENDAR_RULE in table


def test_the_scatter_plots_calendar_2025_with_its_formulas(wh):
    from equity_desk.views.scatter import scatter_panel
    n = len(scr.METRICS)
    _, text, plot = scatter_panel(wh, "revenue_growth", "operating_margin", [], True, False,
                                  [None] * n, [None] * n, [], "cal")
    aapl = next(p for p in plot.points if p.ticker == "AAPL")
    assert aapl.x == cal_ratio(wh, "AAPL", 2025, "revenue_growth")
    assert aapl.y == cal_ratio(wh, "AAPL", 2025, "operating_margin")
    assert aapl.y_formula == "Calendar-year OperatingIncomeLoss / calendar-year Revenue"
    assert aapl.x_formula.startswith("Calendar-year Revenue / the previous calendar year's - 1")
    # A multiple on the calendar period: nothing plotted, every company counted.
    _, _, plot = scatter_panel(wh, "pe", "operating_margin", [], True, False,
                               [None] * n, [None] * n, [], "cal")
    assert plot.points == [] and len(plot.not_plotted) == 100
