"""Year-over-year TTM growth and the TTM margin history (mart.ttm_growth).

Coca-Cola's growth to its 10-Q for the quarter to 2 October 2026 is worked by
hand from eight quarters of 10-Q and 10-K figures in the committed extract
(data/extract/sec/companyfacts_KO.json), each with its accession number.
A quarter taken out of the eight must give "not available".
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from equity_desk import queries
from equity_desk import screener as scr
from equity_desk.bench import python_ttm_growth, python_ttm_ratios
from equity_desk.views.screener import screener_result
from equity_desk.warehouse import build

FIXED_TODAY = date(2026, 12, 22)
M = 1e6


def growth_row(con, ticker: str, period_end: str) -> dict:
    cur = con.execute("SELECT * FROM mart.ttm_growth WHERE ticker=? AND period_end=?",
                      [ticker, period_end])
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


# ------------------------------------------------------------ Coca-Cola by hand
def test_coca_cola_ttm_growth_to_october_2026_worked_by_hand(wh):
    # Coca-Cola's fiscal year is the calendar year; its quarters end on Fridays.
    # TTM to 2 Oct 2026 = Q4 2025 + Q1 to Q3 2026; the TTM a year earlier,
    # to 26 Sep 2025, = Q4 2024 + Q1 to Q3 2025. Eight quarters, $m:
    #
    #                                         revenue  operating inc  net income
    # Q4 2024 (to 31 Dec 2024), derived:       11,544         2,709        2,195
    #   FY2024, 10-K 0001628280-26-010047      47,061         9,992       10,631
    #   - Q1 2024, 10-Q 0000021344-25-000029   11,300         2,141        3,177
    #   - Q2 2024, 10-Q 0000021344-25-000061   12,363         2,632        2,411
    #   - Q3 2024, 10-Q 0001628280-25-046054   11,854         2,510        2,848
    #   (FY2024 as restated in the FY2025 10-K's comparative column, the latest
    #   filing; the FY2024 10-K 0000021344-25-000011 gave the same values)
    # Q1 2025 (to 28 Mar), 10-Q 0001628280-26-028802   11,129   3,659   3,330
    # Q2 2025 (to 27 Jun), 10-Q 0001628280-26-050503   12,535   4,280   3,810
    # Q3 2025 (to 26 Sep), 10-Q 0001628280-26-067844   12,455   3,982   3,696
    #   (each 2025 quarter from the comparative column of the 2026 10-Q)
    # TTM to 26 Sep 2025                       47,663        14,630       13,031
    #
    # Q4 2025 (to 31 Dec 2025), derived:       11,822         1,841        2,271
    #   FY2025, 10-K 0001628280-26-010047      47,941        13,762       13,107
    #   - Q1 to Q3 2025 above                  36,119        11,921       10,836
    # Q1 2026 (to 3 Apr), 10-Q 0001628280-26-028802    12,472   4,359   3,924
    # Q2 2026 (to 3 Jul), 10-Q 0001628280-26-050503    13,380   4,672   4,425
    # Q3 2026 (to 2 Oct), 10-Q 0001628280-26-067844    13,380   4,465   4,009
    # TTM to 2 Oct 2026                        51,054        15,337       14,629
    #
    # Growth = TTM / TTM a year earlier - 1:
    #   revenue           51,054 / 47,663 - 1 = 3,391 / 47,663 = 7.1145%
    #   operating income  15,337 / 14,630 - 1 =   707 / 14,630 = 4.8325%
    #   net income        14,629 / 13,031 - 1 = 1,598 / 13,031 = 12.2631%
    # Margins: operating 15,337 / 51,054 = 30.04% (30.69% a year earlier,
    # 14,630 / 47,663); net 14,629 / 51,054 = 28.65% (27.34%, 13,031 / 47,663).
    # The eight quarters run from 28 Sep 2024 to 2 Oct 2026: 735 days.
    g = growth_row(wh, "KO", "2026-10-02")
    assert g["eight_contiguous"] is True
    assert (str(g["eight_quarters_start"]), g["eight_quarters_days"]) == ("2024-09-28", 735)
    assert str(g["period_end_year_before"]) == "2025-09-26"
    assert g["quarter_index"] - g["quarter_index_year_before"] == 4
    assert (g["revenue"], g["revenue_year_before"]) == (51_054 * M, 47_663 * M)
    assert (g["operating_income"], g["operating_income_year_before"]) == (15_337 * M, 14_630 * M)
    assert (g["net_income"], g["net_income_year_before"]) == (14_629 * M, 13_031 * M)
    assert g["revenue_growth"] == pytest.approx(3_391 / 47_663, abs=1e-12)
    assert g["revenue_growth"] == pytest.approx(0.071145, abs=5e-7)
    assert g["operating_income_growth"] == pytest.approx(707 / 14_630, abs=1e-12)
    assert g["net_income_growth"] == pytest.approx(1_598 / 13_031, abs=1e-12)
    assert g["operating_margin"] == pytest.approx(15_337 / 51_054, abs=1e-12)
    assert g["operating_margin_year_before"] == pytest.approx(14_630 / 47_663, abs=1e-12)
    assert g["net_margin"] == pytest.approx(14_629 / 51_054, abs=1e-12)
    assert g["net_margin_year_before"] == pytest.approx(13_031 / 47_663, abs=1e-12)

    # The two derived fourth quarters cite the 10-K and name every input.
    q4 = dict(wh.execute(
        "SELECT fiscal_year, formula FROM staging.quarterly_fundamentals WHERE ticker='KO' "
        "AND concept='revenue' AND fiscal_quarter=4 AND fiscal_year IN (2024, 2025)").fetchall())
    assert q4[2024] == ("fiscal year (0001628280-26-010047) - Q1 - Q2 - Q3 (0000021344-25-000029, "
                        "0000021344-25-000061, 0001628280-25-046054)")
    assert q4[2025] == ("fiscal year (0001628280-26-010047) - Q1 - Q2 - Q3 (0001628280-26-028802, "
                        "0001628280-26-050503, 0001628280-26-067844)")

    # The same growth in mart.ratios_ttm, with its formula, and in the screener.
    ratios = dict(wh.execute("SELECT ratio, value FROM mart.ratios_ttm WHERE ticker='KO' "
                             "AND period_end='2026-10-02'").fetchall())
    assert ratios["revenue_growth"] == g["revenue_growth"]
    assert ratios["operating_income_growth"] == g["operating_income_growth"]
    assert ratios["net_income_growth"] == g["net_income_growth"]
    ko = next(r for r in scr.universe(wh, "ttm") if r["ticker"] == "KO")
    assert (ko["revenue_growth"], ko["operating_income_growth"], ko["net_income_growth"]) == (
        g["revenue_growth"], g["operating_income_growth"], g["net_income_growth"])
    shown = next(r for r in scr.display_rows([ko]))
    assert (shown["revenue_growth"], shown["operating_income_growth"],
            shown["net_income_growth"]) == ("7.1%", "4.8%", "12.3%")


def test_coca_cola_margin_history_runs_three_years_back(wh):
    # Quarters are kept from 2021, so the first TTM window is calendar 2021
    # (its fourth quarter derived from the FY2021 10-K) and the first growth
    # is at the end of 2022: three years of growth history to October 2026.
    rows = wh.execute("SELECT CAST(period_end AS VARCHAR), revenue_growth, operating_margin "
                      "FROM mart.ttm_growth WHERE ticker='KO' ORDER BY period_end").fetchall()
    with_margin = [e for e, _, m in rows if m is not None]
    with_growth = [e for e, g, _ in rows if g is not None]
    assert with_margin[0] == "2021-12-31"
    assert with_growth[0] == "2022-12-31"
    assert len(with_growth) == 16 and with_growth[-1] == "2026-10-02"
    # FY2022 at the year end: TTM = the 10-K year, so growth = FY2022 / FY2021 - 1.
    fy = dict(wh.execute("SELECT fiscal_year, revenue FROM mart.fundamentals_wide WHERE ticker='KO' "
                         "AND fiscal_year IN (2021, 2022)").fetchall())
    g = growth_row(wh, "KO", "2022-12-31")
    assert (g["revenue"], g["revenue_year_before"]) == (fy[2022], fy[2021])
    assert g["revenue_growth"] == pytest.approx(fy[2022] / fy[2021] - 1, abs=1e-12)


# ------------------------------------------------- refusing a missing quarter
def _drop(extract_dir, ticker: str, accession: str) -> None:
    path = extract_dir / "sec" / f"companyfacts_{ticker}.json"
    facts = json.loads(path.read_text())
    for body in facts["facts"]["us-gaap"].values():
        for unit, rows in body["units"].items():
            body["units"][unit] = [r for r in rows if r.get("accn") != accession]
    path.write_text(json.dumps(facts))


def test_a_missing_quarter_in_the_year_earlier_window_refuses_growth(extract_copy):
    # Take Coca-Cola's 10-Q for the quarter to 29 Mar 2024 out (it is also the
    # comparative column of 0000021344-25-000029, so both go). Q1 2024 leaves
    # the calendar, so Q4 2024 (FY2024 minus Q1 to Q3) cannot be derived. The
    # calendar from Q4 2024 on is still unbroken (Q4 2024 is the 10-K's year
    # end), but the TTM to 26 Sep 2025 now has three of its four quarters, so
    # it is not available and the growth to 2 Oct 2026 is refused; the TTM to
    # 2 Oct 2026 itself still stands.
    for acc in ("0000021344-24-000017", "0000021344-25-000029"):
        _drop(extract_copy, "KO", acc)
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    try:
        assert con.execute("SELECT count(*) FROM mart.fundamentals_quarterly WHERE ticker='KO' "
                           "AND period_end='2024-03-29'").fetchone()[0] == 0
        assert con.execute("SELECT revenue FROM mart.fundamentals_quarterly WHERE ticker='KO' "
                           "AND period_end='2024-12-31'").fetchone()[0] is None
        g = growth_row(con, "KO", "2026-10-02")
        assert g["revenue"] == 51_054 * M
        assert g["revenue_year_before"] is None and g["revenue_growth"] is None
        assert g["operating_income_growth"] is None and g["net_income_growth"] is None
        assert g["operating_margin"] == pytest.approx(15_337 / 51_054)
        ko = next(r for r in scr.universe(con, "ttm") if r["ticker"] == "KO")
        assert ko["revenue_growth"] is None and ko["net_margin"] is not None
    finally:
        con.close()


# ------------------------------------------------ the rule on a hand-made company
def _cal(n: int, gap_after: int | None = None):
    """n calendar quarters from Q1 2024 (not SEC data); with gap_after, the
    quarter after that index starts a day late."""
    ends = ["03-31", "06-30", "09-30", "12-31"]
    starts = ["01-01", "04-01", "07-01", "10-01"]
    out = []
    for i in range(n):
        y, k = 2024 + i // 4, i % 4
        start = f"{y}-{starts[k]}"
        if gap_after is not None and i == gap_after + 1:
            start = f"{y}-{starts[k][:3]}02"
        out.append((y, k + 1, start, f"{y}-{ends[k]}"))
    return out


def test_python_growth_needs_eight_contiguous_quarters_and_a_positive_base():
    # Revenue 100 a quarter in 2024 and 110 in 2025: TTM 400 then 440, +10%.
    # Net income -5 a quarter in 2024 (a loss), 5 in 2025: growth refused.
    cal = _cal(8)
    vals = {(y, q): {"revenue": 100 if y == 2024 else 110,
                     "operating_income": 20 if y == 2024 else 30,
                     "net_income": -5 if y == 2024 else 5} for y, q, _, _ in cal}
    g = python_ttm_growth(cal, vals)
    assert g[(2025, 4)]["eight_contiguous"] is True
    assert g[(2025, 4)]["revenue_growth"] == pytest.approx(440 / 400 - 1)
    assert g[(2025, 4)]["operating_income_growth"] == pytest.approx(120 / 80 - 1)
    assert g[(2025, 4)]["net_income_year_before"] == -20
    assert g[(2025, 4)]["net_income_growth"] is None
    assert g[(2025, 3)]["eight_contiguous"] is False          # only seven quarters
    assert python_ttm_ratios(cal, vals)[(2025, 4, "revenue_growth")] == pytest.approx(0.1)
    # a day missing between the two windows (Q4 2024 to Q1 2025)
    gap = _cal(8, gap_after=3)
    assert python_ttm_growth(gap, vals)[(2025, 4)]["eight_contiguous"] is False
    # Q2 2024 not stored: the year-earlier window does not count
    assert python_ttm_growth(cal[:1] + cal[2:], vals)[(2025, 4)]["revenue_growth"] is None


def test_screener_ttm_period_shows_growth_and_the_fiscal_year_says_not_available(wh):
    nones = [None] * len(scr.METRICS)
    fy, _ = screener_result(wh, nones, nones, [], None, "fy")
    ttm, _ = screener_result(wh, nones, nones, [], None, "ttm")
    ko_fy = next(r for r in fy if r["ticker"].startswith("[KO]"))
    ko_ttm = next(r for r in ttm if r["ticker"].startswith("[KO]"))
    assert ko_fy["operating_income_growth"] == queries.NOT_AVAILABLE
    assert ko_ttm["operating_income_growth"] == "4.8%"
    # a filter on TTM net income growth of at least 12% keeps Coca-Cola (12.3%)
    mins = [12 if m.key == "net_income_growth" else None for m in scr.METRICS]
    rows, summary = screener_result(wh, mins, nones, ["exclude"], None, "ttm")
    assert any(r["ticker"].startswith("[KO]") for r in rows)
    assert all(r["net_income_growth"] != queries.NOT_AVAILABLE for r in rows)
