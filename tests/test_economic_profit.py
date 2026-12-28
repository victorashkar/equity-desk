"""Return on capital against the cost of capital (economic_profit.py,
mart.economic_profit) and the DCF card's growth check.

Coca-Cola's fiscal 2025 is worked by hand from its 10-K (accession
0001628280-26-010047; the FY2024 balance sheet from the same 10-K's
comparative column), the Treasury's par yield curve of 2025-12-31, the
Yahoo close of 2025-12-31 and the cover-page count of the 10-Q filed
2025-10-23 (accession 0001628280-25-046054), the last filed by the year end.
"""

import csv
import statistics
from dataclasses import replace

import pytest

from equity_desk import config
from equity_desk import economic_profit as ep
from equity_desk import evaluation as E
from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk.views import economic_profit as epv

M = 1e6


def _row(wh, ticker, year):
    return next(r for r in ep.rows(wh, ticker) if r["fiscal_year"] == year)


# ---------------------------------------------------------------- Coca-Cola FY2025 by hand
def test_coca_cola_fy2025_roic_by_hand(wh):
    r = _row(wh, "KO", 2025)
    # NOPAT = operating income x (1 - income tax / income before tax)
    #       = 13,762 x (1 - 2,861 / 15,998) = 13,762 x 0.821165 = $11,300.87m
    assert r["operating_income"] == 13_762 * M
    assert r["income_tax"] == 2_861 * M and r["pretax_income"] == 15_998 * M
    assert r["nopat"] == pytest.approx(11_300.874734 * M, abs=1)
    # Invested capital = equity + long-term debt + short-term debt - cash
    #   FY2025: 32,169 + 42,119 + 3,373 - 10,270 = $67,391m
    #   FY2024: 24,856 + 42,375 + 2,147 - 10,828 = $58,550m
    #   average = (67,391 + 58,550) / 2 = $62,970.5m
    assert r["invested_capital"] == 67_391 * M
    assert r["invested_capital_prev"] == 58_550 * M
    assert r["average_invested_capital"] == 62_970.5 * M
    # ROIC = 11,300.87 / 62,970.5 = 17.946%
    assert r["roic"] == pytest.approx(0.179463, abs=5e-7)
    # The same NOPAT over the year-end capital is mart.ratios' ROIC:
    # 11,300.87 / 67,391 = 16.769%.
    ratio = wh.execute("SELECT value FROM mart.ratios WHERE ticker = 'KO' AND fiscal_year = 2025 "
                       "AND ratio = 'roic'").fetchone()[0]
    assert ratio == pytest.approx(r["nopat"] / r["invested_capital"], rel=1e-12)
    assert ratio == pytest.approx(0.167691, abs=5e-7)


def _raw_beta_ko_2025() -> float:
    """60 monthly returns of KO on SPY to December 2025, from the raw files:
    last close of each month, January 2021 to December 2025 over December
    2020 to November 2025."""
    def month_ends(sym):
        with (config.EXTRACT_DIR / "prices" / f"{sym}.csv").open() as fh:
            rows = sorted((r["date"], float(r["close"])) for r in csv.DictReader(fh) if r["close"])
        out = {}
        for d, c in rows:
            if d <= "2025-12-31":
                out[d[:7]] = c
        return out
    s, m = month_ends("KO"), month_ends("SPY")
    months = [f"{y}-{mo:02d}" for y in range(2020, 2026) for mo in range(1, 13)][11:]
    assert months[0] == "2020-12" and months[-1] == "2025-12" and len(months) == 61
    ks = [s[b] / s[a] - 1 for a, b in zip(months, months[1:])]
    ms = [m[b] / m[a] - 1 for a, b in zip(months, months[1:])]
    return statistics.covariance(ks, ms) / statistics.variance(ms)


def test_coca_cola_fy2025_wacc_by_hand(wh):
    r = _row(wh, "KO", 2025)
    # Risk-free: the 10-year par yield of 2025-12-31, 4.18% (raw Treasury file).
    assert (r["risk_free"], str(r["risk_free_date"])) == (pytest.approx(0.0418), "2025-12-31")
    # Beta: 60 monthly returns to December 2025, 0.3877 (the raw closes,
    # covariance / variance, computed again above).
    assert r["beta_source"] == "regression" and r["beta_months"] == 60
    assert (r["beta_first_month"], r["beta_last_month"]) == ("2021-01", "2025-12")
    assert r["beta"] == pytest.approx(_raw_beta_ko_2025(), rel=1e-12)
    assert r["beta"] == pytest.approx(0.387705, abs=5e-7)
    # Cost of equity = 4.18% + 0.387705 x 5% = 6.1185%
    assert r["cost_of_equity"] == pytest.approx(0.0418 + 0.387704932682714 * 0.05, rel=1e-12)
    assert r["cost_of_equity"] == pytest.approx(0.061185, abs=5e-7)
    # Cost of debt = interest 1,654 / average debt ((45,492 + 44,522) / 2 =
    # 45,007) = 3.6750%; tax = 2,861 / 15,998 = 17.883%;
    # after tax 3.6750% x (1 - 17.883%) = 3.0178%.
    assert r["interest_expense"] == 1_654 * M and r["average_debt"] == 45_007 * M
    assert r["cost_of_debt"] == pytest.approx(1_654 / 45_007, rel=1e-12)
    assert r["tax_rate"] == pytest.approx(2_861 / 15_998, rel=1e-12)
    assert r["after_tax_cost_of_debt"] == pytest.approx(0.030178, abs=5e-7)
    # Market value of equity: close $69.91 on 2025-12-31 x 4,301,608,845
    # shares (cover page of the 10-Q filed 2025-10-23) = $300,725m.
    assert (str(r["close_date"]), str(r["shares_filed"])) == ("2025-12-31", "2025-10-23")
    assert r["shares"] == 4_301_608_845 and r["split_factor"] == 1.0
    assert r["shares_accession"] == "0001628280-25-046054"
    assert r["market_equity"] == pytest.approx(69.91 * 4_301_608_845, rel=1e-7)
    # Debt weight = 45,492 / (45,492 + 300,725) = 13.140%
    assert r["debt_weight"] == pytest.approx(45_492 * M / (45_492 * M + r["market_equity"]), rel=1e-12)
    assert r["debt_weight"] == pytest.approx(0.131397, abs=5e-7)
    # WACC = 86.860% x 6.1185% + 13.140% x 3.0178% = 5.3145% + 0.3965% = 5.711%
    assert r["wacc"] == pytest.approx(0.868603 * 0.061185 + 0.131397 * 0.030178, abs=1e-6)
    assert r["wacc"] == pytest.approx(0.057111, abs=5e-7)


def test_coca_cola_fy2025_economic_profit_by_hand(wh):
    r = _row(wh, "KO", 2025)
    # Economic profit = (17.946% - 5.711%) x 62,970.5 = 12.235% x 62,970.5
    #                 = NOPAT 11,300.87 - 5.711% x 62,970.5 (3,596.30) = $7,704.57m
    assert r["spread"] == pytest.approx(0.122352, abs=5e-7)
    assert r["economic_profit"] == pytest.approx(7_704.57 * M, abs=0.005 * M)
    assert r["economic_profit"] == pytest.approx(r["nopat"] - r["wacc"] * r["average_invested_capital"],
                                                 abs=1)


def test_coca_cola_fy2017_tax_reform_year_made_an_economic_loss(wh):
    # FY2017's tax charge was 81% of pre-tax income (the one-off US tax
    # reform charge): NOPAT 7,755 x (1 - 5,607 / 6,890) = $1,444m, ROIC 2.44%
    # under a WACC of 6.17% (beta 1: only 12 monthly returns were stored by
    # then; the WACC's tax rate is kept within the DCF's 0 to 40%).
    r = _row(wh, "KO", 2017)
    assert r["roic"] == pytest.approx(0.024387, abs=5e-7)
    assert (r["beta"], r["beta_source"], r["beta_months"]) == (1.0, "fallback", 12)
    assert r["tax_rate"] == 0.40
    assert r["wacc"] == pytest.approx(0.061705, abs=5e-7)
    assert r["economic_profit"] < 0


# ---------------------------------------------------------------- the DCF's rules, no look-ahead
def test_every_wacc_is_the_one_the_dcf_would_have_used_at_the_year_end(wh):
    """valuation.defaults_from_filings on the rows up to the year and the
    yield, closes, count and beta regression cut at the year end gives the
    mart's WACC, for every non-finance company and year (765)."""
    rows = wh.execute("SELECT ticker, fiscal_year, wacc FROM mart.economic_profit "
                      "WHERE excluded_reason IS NULL").fetchall()
    assert len(rows) == 765
    for t, y, w in rows:
        d = ep.dcf_wacc_at(wh, t, y)
        assert (d is None) == (w is None), (t, y)
        if w is not None:
            assert d == pytest.approx(w, rel=1e-12, abs=1e-15), (t, y)


def test_no_wacc_input_is_dated_after_the_year_end(wh):
    late = wh.execute("""
        SELECT count(*) FROM mart.economic_profit
        WHERE risk_free_date > period_end OR close_date > period_end OR shares_filed > period_end
           OR beta_last_close > period_end""").fetchone()[0]
    assert late == 0
    # And the cut matters: Coca-Cola's FY2021 beta from the closes to
    # 2021-12-31 (0.7049) is not the DCF card's beta today, from the 60
    # months to December 2026 (0.2380), and the FY2021 yield is
    # 2021-12-31's, not today's.
    r = _row(wh, "KO", 2021)
    assert r["beta"] == pytest.approx(0.704928, abs=5e-7)
    full = val.estimate_beta(val.stored_closes(wh, "KO"), val.stored_closes(wh, "SPY")).value
    assert full == pytest.approx(0.238025, abs=5e-7)
    assert str(r["risk_free_date"]) == "2021-12-31" and r["risk_free"] == pytest.approx(0.0152)


def test_finance_filers_and_missing_inputs_say_why(wh):
    jpm = ep.rows(wh, "JPM")
    assert jpm and all(r["roic"] is None and r["wacc"] is None and r["economic_profit"] is None
                       and r["excluded_reason"].startswith("SIC 6021") for r in jpm)
    first = _row(wh, "KO", 2016)
    assert first["roic_reason"] == "no invested capital at the end of FY2015 to average with"
    assert first["wacc_reason"] == "no 10-year Treasury yield stored on or before 2016-12-31"


# ---------------------------------------------------------------- the implied return on new capital
def _a(g, margin=0.20, tax=0.25, rr=0.0, w=0.0) -> val.Assumptions:
    return val.Assumptions(revenue_growth=g, operating_margin=margin, tax_rate=tax,
                           reinvestment_rate=rr, risk_free=0.04, equity_risk_premium=0.05,
                           terminal_growth=0.02, working_capital_rate=w)


BASE = val.Base(revenue=1_000.0, total_debt=0.0, cash=0.0, shares=10.0)


def test_implied_return_hand_built_case():
    # Margin 20%, tax 25%: NOPAT margin 15%. Growth 10%, reinvestment rate
    # 5%, working capital 33% of revenue.
    #   working capital share = 0.33 x 0.10 / (1.10 x 0.15) = 0.033 / 0.165 = 20%
    #   R = 5% + 20% = 25%;  return on new capital = 10% / 25% = 40%
    n = ep.implied_return(_a(0.10, rr=0.05, w=0.33))
    assert n.nopat_margin == pytest.approx(0.15)
    assert n.working_capital_share == pytest.approx(0.20)
    assert n.reinvestment_share == pytest.approx(0.25)
    assert n.value == pytest.approx(0.40)
    # Year by year in a full DCF run: revenue 1,100, 1,210, ...; NOPAT 165,
    # 181.5; reinvestment in year 1 = 5% x 165 + 0.33 x 100 = 8.25 + 33 =
    # 41.25; NOPAT rises by 16.5 in year 2: 16.5 / 41.25 = 40%, every year.
    assert ep.year_by_year(BASE, _a(0.10, rr=0.05, w=0.33)) == pytest.approx([0.40] * 4)
    # The identity: growth = reinvestment share x return on new capital.
    assert n.reinvestment_share * n.value == pytest.approx(0.10)


def test_implied_return_without_working_capital():
    # 6% growth on 30% of NOPAT reinvested: 6 / 30 = 20%.
    n = ep.implied_return(_a(0.06, rr=0.30))
    assert (n.working_capital_share, n.reinvestment_share, n.value) == (0.0, 0.30, pytest.approx(0.20))
    assert ep.year_by_year(BASE, _a(0.06, rr=0.30)) == pytest.approx([0.20] * 4)


def test_zero_reinvestment():
    # Growth with nothing reinvested: no finite return, flagged against any
    # positive ROIC.
    n = ep.implied_return(_a(0.05))
    assert n.value is None and n.unbounded and n.reinvestment_share == 0.0
    assert "unbounded" in n.reason
    chk = ep.Check(n, ep.Record(0.12, (2024, 2025), 0.12, 2025))
    assert chk.flagged
    # g = R x return, so at 12% the 5% growth needs 5 / 12 = 41.7% reinvested.
    assert chk.needed_reinvestment() == pytest.approx(0.05 / 0.12)
    assert "41.7% of NOPAT reinvested" in chk.sentence()
    # No growth and nothing reinvested: nothing to judge, no flag.
    z = ep.implied_return(_a(0.0))
    assert z.value is None and not z.unbounded and "no new capital" in z.reason
    assert not ep.Check(z, ep.Record(0.12, (2025,), 0.12, 2025)).flagged


def test_negative_growth():
    # Shrinking 5% a year while reinvesting 25% of NOPAT: each reinvested
    # dollar comes with 20 cents less NOPAT a year, -5% / 25% = -20%.
    n = ep.implied_return(_a(-0.05, rr=0.25))
    assert n.value == pytest.approx(-0.20)
    assert ep.year_by_year(BASE, _a(-0.05, rr=0.25)) == pytest.approx([-0.20] * 4)
    chk = ep.Check(n, ep.Record(0.12, (2025,), 0.12, 2025))
    assert chk.flagged and "loses money" in chk.sentence()
    # With working capital 30% of revenue, shrinking releases it:
    #   share = 0.30 x -0.05 / (0.95 x 0.15) = -0.015 / 0.1425 = -10.526%
    #   R = 25% - 10.526% = 14.474%;  -5% / 14.474% = -34.545%
    n = ep.implied_return(_a(-0.05, rr=0.25, w=0.30))
    assert n.working_capital_share == pytest.approx(-0.015 / 0.1425)
    assert n.value == pytest.approx(-0.05 / (0.25 - 0.015 / 0.1425))
    assert n.value == pytest.approx(-0.345454, abs=1e-6)
    assert ep.year_by_year(BASE, _a(-0.05, rr=0.25, w=0.30)) == pytest.approx([n.value] * 4)
    # Shrinking with only working capital released: NOPAT falls 5% for
    # 10.526% of NOPAT taken out, 47.5 cents of NOPAT lost per dollar released.
    n = ep.implied_return(_a(-0.05, w=0.30))
    assert n.value == pytest.approx(0.475)
    # Growth while capital is taken out has no finite return.
    n = ep.implied_return(_a(0.05, w=-0.30))
    assert n.value is None and n.unbounded


def test_no_return_without_a_positive_after_tax_margin():
    n = ep.implied_return(_a(0.05, margin=-0.02, rr=0.2))
    assert n.value is None and "not positive" in n.reason


@pytest.mark.parametrize("implied,flag,words", [
    (0.60, True, "5.0 times the median, more than 2"),     # 60% vs 12%
    (0.241, True, "2.0 times the median, more than 2"),    # just over twice
    (0.20, False, "1.67 times the median, within 0.5 to 2"),
    (0.059, True, "0.49 times the median, less than 0.5"),
])
def test_the_flag_is_twice_or_half_the_median_roic(implied, flag, words):
    # Growth 6%; R chosen so that 6% / R is the implied return.
    n = ep.implied_return(_a(0.06, rr=0.06 / implied))
    chk = ep.Check(n, ep.Record(0.12, (2021, 2022, 2023, 2024, 2025), 0.13, 2025))
    assert n.value == pytest.approx(implied)
    assert chk.flagged is flag
    assert words in chk.sentence()
    # At 12% the reinvestment funds R x 12% growth; 6% needs 6 / 12 = 50%.
    assert chk.funded_growth() == pytest.approx(0.06 / implied * 0.12)
    assert chk.needed_reinvestment() == pytest.approx(0.5)


def test_the_record_is_the_median_of_the_stored_roic(wh):
    rows = ep.rows(wh, "KO")
    rec = ep.record(rows)
    roics = [r["roic"] for r in rows if r["roic"] is not None]
    assert rec.years == tuple(range(2017, 2026)) and len(roics) == 9
    assert rec.median == statistics.median(roics) == pytest.approx(0.146060, abs=5e-7)
    assert (rec.latest, rec.latest_year) == (pytest.approx(0.179463, abs=5e-7), 2025)


def test_coca_colas_default_dcf_asks_more_than_its_returns(wh):
    # The default sliders: 3.7% growth on 9.1% of NOPAT reinvested (9.6%
    # capex beyond depreciation, -0.6% working capital) imply 40.7% on new
    # capital, 2.79 times the 14.6% median ROIC: flagged.
    inputs = val.company_inputs(wh, "KO")
    chk = ep.check(inputs.assumptions({}), ep.rows(wh, "KO"))
    assert chk.implied.value == pytest.approx(0.407, abs=5e-4)
    assert chk.ratio == pytest.approx(2.79, abs=5e-3) and chk.flagged
    # Half the growth on the same reinvestment is within the band.
    a = inputs.assumptions({})
    half = replace(a, revenue_growth=a.revenue_growth / 2)
    assert not ep.check(half, ep.rows(wh, "KO")).flagged


# ---------------------------------------------------------------- the card
def test_shading_splits_where_the_lines_cross():
    # FY1 ROIC 10% WACC 8%, FY2 ROIC 6% WACC 8%: the spread goes from +2 to
    # -2 points, so the lines cross half way, at (1.5, 8).
    rows = [{"fiscal_year": 1, "roic": 0.10, "wacc": 0.08},
            {"fiscal_year": 2, "roic": 0.06, "wacc": 0.08},
            {"fiscal_year": 3, "roic": 0.05, "wacc": None},
            {"fiscal_year": 4, "roic": 0.09, "wacc": 0.07},
            {"fiscal_year": 6, "roic": 0.09, "wacc": 0.07}]
    (ux, uy), (dx, dy) = epv.shading(rows)
    assert ux == [1, 1.5, 1, 1, None]
    assert uy[:4] == pytest.approx([10, 8, 8, 10]) and uy[4] is None
    assert dx == [1.5, 2, 2, 1.5, None]
    assert dy[:4] == pytest.approx([8, 6, 8, 8])
    # FY3 has no WACC and FY5 is not stored: no band touches FY3, FY4-FY6.


def test_card_text_for_coca_cola(wh):
    fig, box = epv.economic_profit_panel(wh, "KO", True)
    assert epv.summary(ep.rows(wh, "KO")) == (
        "FY2025: ROIC 17.9% against a WACC of 5.7%, 12.2 points above, so the capital the "
        "business uses earned more than investors ask for it, an economic profit of $7,705m on "
        "$62,970m of average invested capital. ROIC was above the WACC in 8 of the 9 fiscal "
        "years with both.")
    names = [t.name for t in fig.data]
    assert names == [epv.ABOVE, epv.BELOW, epv.ROIC_TRACE, epv.WACC_TRACE]
    # The one crossing: FY2017 below, FY2018 above.
    below = fig.data[1]
    assert [x for x in below.x if x is not None and not float(x).is_integer()] != []
    assert "WACC 5.71%" in box[1].children and "2025-12-31" in box[1].children


def test_view_trace_catches_a_wrong_point(wh):
    ctx = vt.context(wh)
    fig, box = epv.economic_profit_panel(wh, "KO", True)
    ledger = vt.Ledger()
    vt.check_economic_profit(vt.Card(ledger, "KO", "economic profit"), ctx.sources("KO"), fig, box)
    assert ledger.failures == [] and ledger.checked > 150
    roic = next(t for t in fig.data if t.name == epv.ROIC_TRACE)
    roic.y = [*roic.y[:-1], roic.y[-1] + 0.01]
    ledger = vt.Ledger()
    vt.check_economic_profit(vt.Card(ledger, "KO", "economic profit"), ctx.sources("KO"), fig, box)
    assert [f["where"] for f in ledger.failures] == ["ep roic FY2025"]


# ---------------------------------------------------------------- the evaluation family
def test_evaluation_recomputes_every_row_from_raw(wh):
    raw = E.load_raw()
    facts = E._facts(wh)
    values = E.traced_values(facts, raw)
    fam = E.economic_profit_checks(wh, values, facts)
    rows = wh.execute("SELECT count(*) FROM mart.economic_profit").fetchone()[0]
    assert rows == 999
    assert fam.checked == rows * len(E.ECONOMIC_PROFIT_MEASURES) == 13_986
    assert fam.passed == fam.checked, fam.failures[:5]


def test_evaluation_fails_a_changed_wacc():
    from equity_desk.warehouse import build
    from conftest import FIXED_TODAY
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    con.execute("UPDATE mart.economic_profit SET wacc = wacc + 0.0001 "
                "WHERE ticker = 'KO' AND fiscal_year = 2025")
    raw = E.load_raw()
    facts = E._facts(con)
    fam = E.economic_profit_checks(con, E.traced_values(facts, raw), facts)
    assert [(f["ticker"], f["fiscal_year"], f["measure"]) for f in fam.failures] == \
        [("KO", 2025, "wacc")]
    con.close()
