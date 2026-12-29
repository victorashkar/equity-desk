"""The beta regression behind the WACC and its uncertainty
(valuation.estimate_beta, regress, beta_range; views/beta.py; the workbook's
Beta sheet).

A five-month toy series is worked by hand below; Coca-Cola's 60 months are
held to numpy's least squares and to the workbook's own SLOPE, INTERCEPT,
RSQ and STEYX formulas recalculated by the `formulas` package; the value at
each end of the beta interval is held to a DCF run with the beta slider set
there; Constellation Energy, with 59 months, shows the reason and no chart."""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk import workbook as xw
from equity_desk.views import beta as bv
from equity_desk.views import chart_data as cd
from equity_desk.views import dcf as dv

from test_workbook import evaluated_without_error, no_typed_results, recalc


def _series(returns: list[float], start: float = 100.0) -> list[tuple[str, float]]:
    """One close on the 28th of each month from December 2020, compounding `returns`."""
    closes, c, d = [("2020-12-28", start)], start, date(2020, 12, 28)
    for r in returns:
        d = (d.replace(day=1) + timedelta(days=32)).replace(day=28)
        c *= 1 + r
        closes.append((d.isoformat(), c))
    return closes


# ---------------------------------------------------------------- the toy, by hand

# Five months. Market (x) and stock (y) returns, in percent:
#   x = 1, 2, 3, 4, 5        y = 1, 2, 4, 3, 5
# Means: x 3%, y 3%. Deviations (points): x -2, -1, 0, 1, 2; y -2, -1, 1, 0, 2.
#   Sxx = 4 + 1 + 0 + 1 + 4 = 10 points^2   = 0.0010
#   Syy = 4 + 1 + 1 + 0 + 4 = 10 points^2   = 0.0010
#   Sxy = 4 + 1 + 0 + 0 + 4 = 9 points^2    = 0.0009
#   slope b     = Sxy / Sxx = 0.9
#   intercept a = 3% - 0.9 x 3% = 0.3%
#   R-squared   = Sxy^2 / (Sxx x Syy) = 81 / 100 = 0.81
# Fitted a + b x: 1.2, 2.1, 3.0, 3.9, 4.8%; residuals -0.2, -0.1, 1.0, -0.9, 0.2 points.
#   sum of squared residuals = 0.04 + 0.01 + 1 + 0.81 + 0.04 = 1.9 points^2 = 0.00019
#   s     = sqrt(0.00019 / (5 - 2)) = sqrt(0.0000633...) = 0.0079582
#   SE(b) = s / sqrt(Sxx) = sqrt(0.0000633... / 0.001) = sqrt(0.0633...) = 0.251661
#   t(0.975, 3 degrees of freedom) = 3.182446 (any t table)
#   interval = 0.9 +- 3.182446 x 0.251661 (= 0.754983 + 0.045915) = 0.9 +- 0.800898 = 0.099102 to 1.700898
# Blume-adjusted: 0.67 x 0.9 + 0.33 = 0.933.
TOY_X = [0.01, 0.02, 0.03, 0.04, 0.05]
TOY_Y = [0.01, 0.02, 0.04, 0.03, 0.05]


def test_toy_regression_worked_by_hand():
    r = val.regress(TOY_Y, TOY_X)
    assert r["value"] == pytest.approx(0.9, abs=1e-12)
    assert r["intercept"] == pytest.approx(0.003, abs=1e-12)
    assert r["r_squared"] == pytest.approx(0.81, abs=1e-12)
    assert r["residual_std"] == pytest.approx(math.sqrt(0.00019 / 3), abs=1e-12)
    assert round(r["residual_std"], 7) == 0.0079582
    assert r["std_error"] == pytest.approx(math.sqrt(0.19 / 3), abs=1e-12)
    assert round(r["std_error"], 6) == 0.251661
    assert round(r["t_critical"], 6) == 3.182446
    assert round(r["t_critical"] * r["std_error"], 6) == 0.800898
    assert (round(r["low"], 6), round(r["high"], 6)) == (0.099102, 1.700898)
    # the covariance / variance of the existing beta: 0.0009 / 4 over 0.0010 / 4
    assert r["covariance"] == pytest.approx(0.0009 / 4) and r["variance"] == pytest.approx(0.001 / 4)
    assert val.blume(0.9) == pytest.approx(0.933, abs=1e-12)
    assert val.blume(1.0) == pytest.approx(1.0, abs=1e-12)     # a beta of 1 stays at 1


def test_toy_regression_from_closes_matches_the_hand_working():
    # The same five months as month-end closes: estimate_beta turns them back
    # into returns and fits the same line.
    b = val.estimate_beta(_series(TOY_Y), _series(TOY_X), months=5)
    assert b.months == ["2021-01", "2021-02", "2021-03", "2021-04", "2021-05"]
    assert b.value == pytest.approx(0.9, abs=1e-12)
    assert b.intercept == pytest.approx(0.003, abs=1e-12)
    assert b.r_squared == pytest.approx(0.81, abs=1e-12)
    assert (round(b.std_error, 6), round(b.low, 6), round(b.high, 6)) == (0.251661, 0.099102, 1.700898)
    # each return's two closes are kept for the workbook
    assert b.stock_closes[0] == pytest.approx((100.0, 101.0))
    assert b.market_closes[2] == pytest.approx((100 * 1.01 * 1.02, 100 * 1.01 * 1.02 * 1.03))
    # The band of the fitted line at the mean market return (3%) is
    # +- t x s x sqrt(1/5) = 3.182446 x 0.0079582 = 0.025327, / 2.236068 = 0.011326;
    # at 5%, two points from the mean: 0.025327 x sqrt(1/5 + 4/10) = 0.025327 x 0.774597
    # = 0.019618, wider away from the mean.
    lo, hi = b.band(0.03)
    assert (round((hi - lo) / 2, 6), round(b.fitted(0.03), 6)) == (0.011326, 0.03)
    lo, hi = b.band(0.05)
    assert round((hi - lo) / 2, 6) == 0.019618


def test_t_critical_values_from_a_t_table():
    assert round(val.t_critical(3), 4) == 3.1824
    assert round(val.t_critical(58), 4) == 2.0017      # 60 months
    assert round(val.t_critical(10 ** 6), 3) == 1.960   # the normal distribution's


def test_a_market_that_never_moves_gives_no_beta_and_says_why():
    b = val.estimate_beta(_series([0.01, 0.02, 0.0]), _series([0.0, 0.0, 0.0]), months=3)
    assert b.value is None and b.reason("TOY").startswith("the SPY returns do not vary")


# ---------------------------------------------------------------- Coca-Cola

def test_coca_cola_statistics_match_numpy_least_squares(wh):
    fit = val.company_inputs(wh, "KO").beta_fit
    x, y = np.array(fit.market_returns), np.array(fit.stock_returns)
    design = np.column_stack([np.ones_like(x), x])
    (a, b), sse, *_ = np.linalg.lstsq(design, y, rcond=None)
    n = len(x)
    s2 = sse[0] / (n - 2)
    cov = s2 * np.linalg.inv(design.T @ design)      # covariance matrix of (a, b)
    se = math.sqrt(cov[1, 1])
    r2 = 1 - sse[0] / ((y - y.mean()) ** 2).sum()
    assert n == 60 and fit.months[0] == "2022-01" and fit.months[-1] == "2026-12"
    for got, want in ((fit.value, b), (fit.intercept, a), (fit.r_squared, r2),
                      (fit.residual_std, math.sqrt(s2)), (fit.std_error, se),
                      (fit.low, b - fit.t_critical * se), (fit.high, b + fit.t_critical * se)):
        assert got == pytest.approx(want, abs=1e-9)
    # As printed on the card: 0.24, standard error 0.128, interval -0.02 to 0.49, R-squared 0.057.
    assert (round(fit.value, 2), round(fit.std_error, 3), round(fit.r_squared, 3)) == (0.24, 0.128, 0.057)
    assert (round(fit.low, 2), round(fit.high, 2)) == (-0.02, 0.49)


def test_coca_cola_workbook_beta_sheet_formulas_match_the_app(wh, tmp_path):
    inputs = val.company_inputs(wh, "KO")
    fit = inputs.beta_fit
    for blume in (False, True):
        values, _ = dv.slider_state(inputs, blume)
        ov = dv.overrides_from_sliders(values, inputs=inputs)
        data = xw.company_dcf_xlsx(wh, "KO", ov)
        calc = recalc(data, tmp_path, f"ko-{blume}.xlsx")
        evaluated_without_error(calc)
        no_typed_results(calc)
        assert "Beta" in calc.wb.sheetnames
        assert calc.get("BetaMonths") == 60
        for name, want in (("BetaRegression", fit.value), ("BetaIntercept", fit.intercept),
                           ("BetaRSquared", fit.r_squared), ("BetaSTEYX", fit.residual_std),
                           ("BetaSE", fit.std_error), ("BetaT", fit.t_critical),
                           ("BetaLow", fit.low), ("BetaHigh", fit.high),
                           ("BetaBlume", val.blume(fit.value))):
            assert calc.get(name) == pytest.approx(want, abs=1e-9), name
        # the returns the formulas compute from the stored closes are the app's
        assert calc.get("StockReturns") == pytest.approx(fit.stock_returns, abs=1e-12)
        assert calc.get("MarketReturns") == pytest.approx(fit.market_returns, abs=1e-12)
        # the Inputs sheet's beta is a formula into the Beta sheet, and the value follows it
        beta_cell = calc.cells("Beta")[0]
        formula = calc.wb[beta_cell[0]][beta_cell[1]].value
        assert formula == ("=BetaBlume" if blume else "=BetaRegression")
        a = inputs.assumptions(ov)
        assert a.beta == pytest.approx(val.blume(fit.value) if blume else fit.value, abs=1e-15)
        assert calc.get("Beta") == pytest.approx(a.beta, abs=1e-9)
        assert calc.get("ValuePerShare") == pytest.approx(val.dcf(inputs.base, a).per_share, abs=0.005)


def test_a_beta_slider_moved_off_the_regression_is_typed_into_the_workbook(wh, tmp_path):
    inputs = val.company_inputs(wh, "KO")
    values, _ = dv.slider_state(inputs)
    values[[s.key for s in val.SPECS].index("beta")] = 0.8
    ov = dv.overrides_from_sliders(values, inputs=inputs)
    calc = recalc(xw.company_dcf_xlsx(wh, "KO", ov), tmp_path)
    cell = calc.cells("Beta")[0]
    assert calc.wb[cell[0]][cell[1]].value == 0.8
    assert calc.get("BetaRegression") == pytest.approx(inputs.beta_fit.value, abs=1e-9)


def test_value_at_each_end_of_the_interval_equals_the_dcf_with_the_slider_there(wh):
    inputs = val.company_inputs(wh, "KO")
    fit = inputs.beta_fit
    values, _ = dv.slider_state(inputs)
    k = [s.key for s in val.SPECS].index("beta")
    for adjusted in (False, True):
        ov = dv.overrides_from_sliders(values, inputs=inputs)
        box, fig, style = bv.beta_block(inputs, ov, adjusted)
        ends = val.beta_range(inputs.base, inputs.assumptions(ov), fit, adjusted)
        _, body = vt.rows_of(next(t for t in vt.tables(box) if t.id == "dcf-beta-range"))
        for end, beta, row in zip(ends, (fit.low, fit.value, fit.high), body):
            beta = val.blume(beta) if adjusted else beta
            # the DCF card itself, with the beta slider moved to that beta
            moved = list(values)
            moved[k] = beta
            a = inputs.assumptions(dv.overrides_from_sliders(moved, inputs=inputs))
            r = val.dcf(inputs.base, a)
            assert end.beta == pytest.approx(beta, abs=1e-15)
            assert end.per_share == pytest.approx(r.per_share, abs=1e-9)
            assert end.cost_of_equity == pytest.approx(a.cost_of_equity, abs=1e-15)
            assert end.wacc == pytest.approx(a.wacc, abs=1e-15)
            assert vt.text_of(row[4]) == f"${r.per_share:,.2f}"
            assert dv.dcf_live_text(inputs, dv.overrides_from_sliders(moved, inputs=inputs)) \
                .startswith(f"DCF value ${r.per_share:,.2f} per share")
    # KO: from beta -0.02 to 0.49 the value runs from $59.99 to $27.21 a share,
    # RONIC held at the 5.88% WACC of the point estimate.
    ov = dv.overrides_from_sliders(values, inputs=inputs)
    lo, mid, hi = val.beta_range(inputs.base, inputs.assumptions(ov), fit)
    assert (f"{lo.per_share:,.2f}", f"{mid.per_share:,.2f}", f"{hi.per_share:,.2f}") == \
        ("59.99", "38.08", "27.21")


def test_the_blume_switch_moves_only_the_beta_slider(wh):
    inputs = val.company_inputs(wh, "KO")
    raw, raw_how = dv.slider_state(inputs)
    adj, adj_how = dv.slider_state(inputs, blume=True)
    k = [s.key for s in val.SPECS].index("beta")
    assert [v for i, v in enumerate(raw) if i != k] == [v for i, v in enumerate(adj) if i != k]
    # 0.67 x 0.238025 + 0.33 = 0.489477
    assert adj[k] == 0.4895 and raw[k] == round(inputs.beta_fit.value, 4)
    assert adj_how[k] == ("Default 0.49: Blume-adjusted: 0.67 x regression beta 0.24 + 0.33 = 0.49 "
                          "(the regression: 60 monthly returns of KO on SPY, 2022-01 to 2026-12)")
    # the slider at the rounded Blume default is that default to full precision
    ov = dv.overrides_from_sliders(adj, inputs=inputs)
    assert ov["beta"] == val.blume(inputs.beta_fit.value)


def test_constellation_energy_59_months_shows_the_reason_instead_of_a_chart(wh):
    inputs = val.company_inputs(wh, "CEG")
    fit = inputs.beta_fit
    assert fit.n == 59 and fit.value is None and fit.std_error is None
    values, _ = dv.slider_state(inputs)
    box, fig, style = bv.beta_block(inputs, dv.overrides_from_sliders(values, inputs=inputs))
    assert style == {"display": "none"} and not fig.data
    assert vt.text_of(box) == ("No beta regression: only 59 monthly returns of CEG and SPY are "
                               "stored, 60 are needed. The beta slider starts at 1, average market "
                               "risk, so there is no interval to show.")
    # the Blume switch leaves the default of 1 at 1
    assert val.blume_default(inputs).value == 1.0
    assert "Beta" not in xw.sheet_names(xw.company_dcf_xlsx(wh, "CEG", None))


def test_the_chart_draws_every_month_with_hover_and_a_show_data_table(wh):
    inputs = val.company_inputs(wh, "KO")
    fit = inputs.beta_fit
    for dark in (True, False):
        fig = bv.beta_figure(fit, "KO", dark)
        pts = next(t for t in fig.data if t.name == "Monthly returns")
        assert list(pts.x) == pytest.approx([x * 100 for x in fit.market_returns])
        assert list(pts.y) == pytest.approx([y * 100 for y in fit.stock_returns])
        assert [c[0] for c in pts.customdata] == fit.months
        assert "%{customdata[0]}" in pts.hovertemplate and "KO %{y:.2f}%" in pts.hovertemplate \
            and "SPY %{x:.2f}%" in pts.hovertemplate
        line = next(t for t in fig.data if t.name == "Fitted line")
        assert line.y[0] == pytest.approx(100 * (fit.intercept + fit.value * min(fit.market_returns)))
        upper = next(t for t in fig.data if t.name == "95% band, upper edge")
        lower = next(t for t in fig.data if t.name == "95% band, lower edge")
        assert all(lo < f < hi for lo, f, hi in zip(lower.y, line.y, upper.y))
    html_tables = cd.figure_tables(fig.to_plotly_json(), cd.CHARTS["dcf-beta"])
    assert len(html_tables) == 1
    table = html_tables[0]
    assert table.count("<tr>") == 1 + 60 + 3 * bv.BAND_POINTS
    first = fit.months[0]
    assert f'<th scope="row">{first}</th>' in table
    assert f'data-value="{fit.market_returns[0] * 100!r}"' in table


def test_the_view_trace_covers_the_panel_and_catches_a_moved_point(wh):
    from equity_desk.view_trace import context
    ctx = context(wh)
    inputs = val.company_inputs(wh, "KO")
    values, hows = dv.slider_state(inputs)
    ov = dv.overrides_from_sliders(values, inputs=inputs)
    ledger = vt.Ledger()
    pool = vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov,
                        *dv.dcf_outputs(inputs, ov), hows)
    box, fig, style = bv.beta_block(inputs, ov)
    vt.check_beta(vt.Card(ledger, "KO", "beta"), ctx.sources("KO"), inputs, ov, False, box, fig,
                  style, pool)
    assert ledger.failures == [] and ledger.by_card["beta"][0] > 300
    pts = next(t for t in fig.data if t.name == "Monthly returns")
    ys = list(pts.y)
    ys[7] += 0.01
    pts.y = ys
    ledger = vt.Ledger()
    vt.check_beta(vt.Card(ledger, "KO", "beta"), ctx.sources("KO"), inputs, ov, False, box, fig,
                  style, pool)
    assert [f["where"] for f in ledger.failures] == ["beta point 7 y"]
    # a chart drawn where there is no regression fails
    ceg = val.company_inputs(wh, "CEG")
    ledger = vt.Ledger()
    vt.check_beta(vt.Card(ledger, "CEG", "beta"), ctx.sources("CEG"), ceg, {}, False, [], fig, {},
                  vt.Pool())
    assert [f["where"] for f in ledger.failures] == ["beta chart"]


def test_beta_range_with_a_wacc_below_terminal_growth_says_not_computed():
    base = val.Base(revenue=1000.0, total_debt=0.0, cash=0.0, shares=100.0)
    a = val.Assumptions(revenue_growth=0.05, operating_margin=0.2, tax_rate=0.25,
                        reinvestment_rate=0.2, risk_free=0.02, equity_risk_premium=0.05,
                        terminal_growth=0.025)
    b = val.estimate_beta(_series(TOY_Y), _series(TOY_X), months=5)
    lo, mid, hi = val.beta_range(base, a, b)
    # low end 0.099102: cost of equity 2% + 0.099102 x 5% = 2.4955%, below 2.5% growth
    assert lo.per_share is None and lo.reason.startswith("discount rate 2.50% must be above")
    assert mid.per_share == pytest.approx(val.dcf(base, replace(a, beta=0.9)).per_share)
    text = bv.spread_sentence([lo, mid, hi], False)
    assert "the spread is not computed" in text
