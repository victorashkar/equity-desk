"""The terminal value tied to a return on new capital (RONIC) and the fade
over years 6 to 10 (issue 173), on a toy company worked by hand, through the
grid, tornado, attribution, simulation, projection, backtest, workbook and
the closed-form implied terminal growth."""

from dataclasses import replace

import numpy as np
import pytest

from equity_desk import backtest as bt
from equity_desk import projection as pj
from equity_desk import valuation as val
from equity_desk import workbook as xw
from equity_desk.views.dcf import dcf_panel, overrides_from_sliders

from test_workbook import recalc, evaluated_without_error, no_typed_results

# The toy company: revenue 1,000 growing 10% a year, operating margin 20%,
# tax 25%, half of after-tax operating profit reinvested, no working capital,
# no debt and no cash, 100 shares. WACC = 4% + 1 x 6% = 10%; terminal growth 2%.
BASE = val.Base(revenue=1000.0, total_debt=0.0, cash=0.0, shares=100.0)


def toy(**kw) -> val.Assumptions:
    a = val.Assumptions(revenue_growth=0.10, operating_margin=0.20, tax_rate=0.25,
                        reinvestment_rate=0.50, risk_free=0.04, equity_risk_premium=0.06,
                        terminal_growth=0.02, ronic_rule=True)
    return replace(a, **kw)


# Years 1-5 by hand. Revenue 1,100, 1,210, 1,331, 1,464.1, 1,610.51; NOPAT =
# revenue x 20% x 75% = 165, 181.5, 199.65, 219.615, 241.5765; free cash flow
# is half of it, 82.5 ... 120.78825 = 75 x 1.1^t, so each is worth 75 today
# at 10%: the present value of years 1-5 is 5 x 75 = 375.
PV_YEARS = 375.0


def test_ronic_equal_to_the_wacc_by_hand():
    # NOPAT_6 = revenue_5 x 1.1 x 20% x 75% = 1,771.561 x 0.15 = 265.73415
    # (year 6 is one more year at the forecast growth, paid for by year 5's
    # reinvestment). RONIC = WACC = 10%: FCF_6 = 265.73415 x (1 - 2% / 10%)
    # = 212.58732; terminal value = 212.58732 / (10% - 2%) = 2,657.3415 =
    # NOPAT_6 / 10%; today 2,657.3415 / 1.1^5 = 1,650 (= 1,000 x 1.1 x 0.15 / 0.1).
    # Enterprise value 375 + 1,650 = 2,025, $20.25 a share.
    r = val.dcf(BASE, toy())
    assert r.pv_fcf == pytest.approx(PV_YEARS, rel=1e-12)
    assert r.terminal_nopat == pytest.approx(265.73415, rel=1e-12)
    assert r.terminal_reinvestment == pytest.approx(265.73415 * 0.2, rel=1e-12)
    assert r.terminal_fcf == pytest.approx(212.58732, rel=1e-12)
    assert r.terminal_value == pytest.approx(2657.3415, rel=1e-12)
    assert r.pv_terminal == pytest.approx(1650.0, rel=1e-12)
    assert r.per_share == pytest.approx(20.25, rel=1e-12)
    assert r.ronic == pytest.approx(0.10, abs=1e-15)


def test_ronic_above_the_wacc_by_hand():
    # RONIC 20%: reinvest 2% / 20% = 10% of NOPAT_6, FCF_6 = 265.73415 x 0.9 =
    # 239.160735; terminal value 239.160735 / 8% = 2,989.5091875; today
    # 1,650 x 0.9 / 0.8 = 1,856.25. Enterprise value 2,231.25, $22.3125 a share:
    # growth on capital earning twice its cost adds $2.0625 a share.
    r = val.dcf(BASE, toy(ronic=0.20))
    assert r.terminal_fcf == pytest.approx(239.160735, rel=1e-12)
    assert r.terminal_value == pytest.approx(2989.5091875, rel=1e-12)
    assert r.pv_terminal == pytest.approx(1856.25, rel=1e-12)
    assert r.per_share == pytest.approx(22.3125, rel=1e-12)
    # Below the WACC growth destroys value: RONIC 5% reinvests 40%,
    # 1,650 x 0.6 / 0.8 = 1,237.5 today, $16.125 a share.
    assert val.dcf(BASE, toy(ronic=0.05)).per_share == pytest.approx(16.125, rel=1e-12)


def test_the_rule_before_issue_173_by_hand():
    # Switch off: the year-5 reinvestment rate of 50% kept for ever.
    # FCF_6 = 120.78825 x 1.02 = 123.204015; terminal value / 8% = 1,540.0501875;
    # today 75 x 1.02 / 0.08 = 956.25; 375 + 956.25 = 1,331.25, $13.3125. The
    # old rule keeps reinvesting half of NOPAT for 2% growth, a return on new
    # capital of 2% / 50% = 4%, below the 10% WACC, so this toy is worth less
    # under it.
    r = val.dcf(BASE, toy(ronic_rule=False))
    assert r.terminal_fcf == pytest.approx(123.204015, rel=1e-12)
    assert r.pv_terminal == pytest.approx(956.25, rel=1e-12)
    assert r.per_share == pytest.approx(13.3125, rel=1e-12)
    # A bare Assumptions keeps the old rule.
    assert val.dcf(BASE, replace(toy(), ronic_rule=False)).per_share == \
        val.dcf(BASE, val.Assumptions(**{k: getattr(toy(), k) for k in (
            "revenue_growth", "operating_margin", "tax_rate", "reinvestment_rate", "risk_free",
            "equity_risk_premium", "terminal_growth")})).per_share


def test_five_year_fade_by_hand():
    # Fade on, terminal margin 15%: years 6-10 move growth from 10% to 2% and
    # the margin from 20% to 15% in five equal steps (k = 1..5):
    #   year  growth  margin  revenue        NOPAT        FCF (half)    PV at 10%
    #    6    8.4%    19%     1,745.792840   248.775480   124.387740    70.213636
    #    7    6.8%    18%     1,864.506753   251.708412   125.854206    64.583107
    #    8    5.2%    17%     1,961.461104   250.086291   125.043145    58.333550
    #    9    3.6%    16%     2,032.073704   243.848844   121.924422    51.707857
    #   10    2.0%    15%     2,072.715178   233.180458   116.590229    44.950580
    # PV of years 1-10 = 375 + 289.788731 = 664.788731.
    # Year 11: revenue 2,072.715178 x 1.02 = 2,114.169482, NOPAT x 15% x 75% =
    # 237.844067. RONIC = WACC: terminal value 237.844067 / 10% = 2,378.440667,
    # today / 1.1^10 = 916.991838; EV 1,581.780570, $15.817806 a share.
    a = toy(fade=True, terminal_margin=0.15)
    r = val.dcf(BASE, a)
    assert [y.t for y in r.years] == list(range(1, 11)) and r.last_year == 10
    assert [y.growth for y in r.years[5:]] == pytest.approx([0.084, 0.068, 0.052, 0.036, 0.02],
                                                            abs=1e-15)
    assert [y.margin for y in r.years[5:]] == pytest.approx([0.19, 0.18, 0.17, 0.16, 0.15], abs=1e-15)
    assert [y.revenue for y in r.years[5:]] == pytest.approx(
        [1745.79284, 1864.506753, 1961.461104, 2032.073704, 2072.715178], abs=1e-6)
    assert [y.pv for y in r.years[5:]] == pytest.approx(
        [70.213636, 64.583107, 58.333550, 51.707857, 44.950580], abs=1e-6)
    assert r.pv_fcf == pytest.approx(664.788731, abs=1e-6)
    assert r.terminal_nopat == pytest.approx(237.844067, abs=1e-6)
    assert r.terminal_value == pytest.approx(2378.440667, abs=1e-6)
    assert r.terminal_discount == pytest.approx(1 / 1.1 ** 10, rel=1e-15)
    assert r.pv_terminal == pytest.approx(916.991838, abs=1e-6)
    assert r.per_share == pytest.approx(15.817806, abs=1e-6)
    # RONIC 20% with the same fade: FCF_11 = 237.844067 x 0.9, today
    # 916.991838 x 0.9 / 0.8 = 1,031.615818; $16.964045 a share.
    assert val.dcf(BASE, replace(a, ronic=0.20)).per_share == pytest.approx(16.964045, abs=1e-6)


@pytest.mark.parametrize("mid_year", [False, True])
def test_at_ronic_equal_to_the_wacc_terminal_growth_does_not_move_the_value(mid_year):
    # With working capital and the stock pay counted inside the margin (no
    # line), NOPAT_6 does not depend on g_T and TV = NOPAT_6 / r for every g_T.
    a = toy(working_capital_rate=0.15, mid_year=mid_year, ronic=None)
    values = [val.dcf(BASE, replace(a, terminal_growth=g)).per_share
              for g in (-0.01, 0.0, 0.01, 0.02, 0.03, 0.05, 0.08)]
    assert max(values) - min(values) < 1e-9
    # Every row of the sensitivity grid is flat when RONIC follows its WACC.
    grid = val.sensitivity(BASE, a)
    for row in grid.values:
        assert max(row) - min(row) < 1e-9
    # A fixed RONIC above the WACC: growth adds value, and the grid's centre
    # row rises with g_T.
    up = val.sensitivity(BASE, replace(a, ronic=0.20)).values[2]
    assert all(b > x for x, b in zip(up, up[1:]))


def test_implied_terminal_growth_closed_form_fed_back():
    # RONIC 20%: P = NOPAT_6 = 265.73415, Q = -NOPAT_6 / 20% = -1,328.67075.
    a = toy(ronic=0.20)
    r = val.dcf(BASE, a)
    assert (r.terminal_base, r.terminal_slope) == pytest.approx((265.73415, -1328.67075), rel=1e-12)
    for price in (19.0, 21.0, 22.3125, 23.5):
        g = bt.implied_terminal_growth(r, BASE, price)
        assert g is not None and g < r.discount_rate
        back = val.dcf(BASE, replace(a, terminal_growth=g)).per_share
        assert back == pytest.approx(price, abs=1e-9)
    # At the toy's own value the growth is the slider's 2%.
    assert bt.implied_terminal_growth(r, BASE, r.per_share) == pytest.approx(0.02, abs=1e-12)
    # At RONIC = WACC no growth moves the value, so none reaches another price.
    flat = val.dcf(BASE, toy())
    assert bt.implied_terminal_growth(flat, BASE, 25.0) is None
    assert bt.implied_terminal_growth(flat, BASE, 18.0) is None
    # The exit multiple's growth uses the same closed form.
    tv = 3000.0
    g = r.growth_for(tv)
    assert val.dcf(BASE, replace(a, terminal_growth=g)).terminal_value == pytest.approx(tv, rel=1e-12)


def test_simulation_runs_follow_ronic_and_the_fade():
    for a in (toy(ronic=0.15, working_capital_rate=0.1), toy(fade=True, terminal_margin=0.15),
              toy(fade=True, terminal_margin=0.25, ronic=None, mid_year=True)):
        one = val.dcf_values(BASE, a, [a.revenue_growth], [a.operating_margin],
                             [a.reinvestment_rate], [a.wacc], [a.terminal_growth])
        assert one[0] == val.dcf(BASE, a).per_share
        # Moved inputs: each run equals a full dcf() at those inputs.
        g, m, rho, w, gt = 0.06, 0.18, 0.4, 0.095, 0.015
        arr = val.dcf_values(BASE, a, [g], [m], [rho], [w], [gt])
        moved = replace(a, revenue_growth=g, operating_margin=m, reinvestment_rate=rho)
        assert arr[0] == pytest.approx(val.dcf(BASE, moved, w, gt).per_share, rel=1e-12)
    # Exact over many WACCs, not only 10%: numpy's own power would miss the
    # last digit of some of these on some processors.
    a = toy(fade=True, terminal_margin=0.25, mid_year=True)
    rates = [0.05 + i / 20000 for i in range(2001)]
    n = len(rates)
    many = val.dcf_values(BASE, a, [a.revenue_growth] * n, [a.operating_margin] * n,
                          [a.reinvestment_rate] * n, rates, [a.terminal_growth] * n)
    assert many.tolist() == [val.dcf(BASE, a, w).per_share for w in rates]
    sim = val.simulate(BASE, toy(fade=True, terminal_margin=0.15), runs=200)
    assert np.isfinite(sim.values).all()


def test_tornado_and_attribution_carry_ronic_and_the_fade():
    a = toy(ronic=0.10, terminal_margin=0.20)
    bars = {b.key: b for b in val.tornado(BASE, a).bars}
    # RONIC +-2 points: 8% and 12%, keeping 1 - 2%/8% = 0.75 and 1 - 2%/12% =
    # 5/6 of NOPAT_6. The terminal value today is NOPAT_6 / 1.1^5 = 165 times
    # that share over 8%: 1,546.875 and 1,718.75; with the 375 of years 1-5,
    # $19.21875 and $20.9375 a share.
    r = bars["ronic"]
    assert (r.low_input, r.high_input) == pytest.approx((0.08, 0.12), abs=1e-15)
    assert (r.low_value, r.high_value) == pytest.approx((19.21875, 20.9375), rel=1e-12)
    assert bars["terminal_margin"].swing == 0 and "fade switch is off" in bars["terminal_margin"].reason
    off = {b.key: b for b in val.tornado(BASE, replace(a, ronic_rule=False)).bars}
    assert off["ronic"].swing == 0 and "RONIC switch is off" in off["ronic"].reason
    # Attribution from the old rule to RONIC 20% with the fade: the parts add up.
    start = replace(a, ronic_rule=False)
    end = replace(a, ronic=0.20, fade=True, terminal_margin=0.15)
    att = val.attribution(BASE, start, end)
    assert att.available
    assert {p.key for p in att.parts} == {"ronic", "terminal_margin", val.RONIC_RULE, val.FADE}
    assert sum(p.effect for p in att.parts) == pytest.approx(att.total, abs=1e-12)
    assert att.start == pytest.approx(13.3125, rel=1e-12)
    # RONIC alone, rule off: it changes nothing, so its effect is exactly 0.
    alone = val.attribution(BASE, start, replace(start, ronic=0.20))
    assert alone.parts[0].effect == 0


def test_projection_runs_ten_years_with_the_fade_and_balances():
    row = {"fiscal_year": 2025, "revenue": 1000.0, "operating_income": 200.0, "depreciation": 50.0,
           "net_income": 120.0, "dividends_paid": 60.0, "cash": 150.0, "current_assets": 400.0,
           "current_liabilities": 250.0, "short_term_debt": 100.0, "long_term_debt": 300.0,
           "ppe_net": 300.0, "equity": 500.0}
    base = val.Base(revenue=1000.0, total_debt=400.0, cash=150.0, shares=100.0)
    a = toy(fade=True, terminal_margin=0.15, working_capital_rate=0.1, cost_of_debt=0.05)
    p = pj.project([row], base, a)
    assert len(p.projected) == 10 and p.balances and p.cash_links and p.fcf_matches_dcf
    # Year 6's operating income is its faded margin: 1,745.79284 x 19%.
    assert p.projected[5].operating_income == pytest.approx(1745.79284 * 0.19, abs=1e-6)


# ---------------------------------------------------------------- the workbook to 1e-9

def toy_inputs():
    from test_workbook import toy_inputs as ti
    return ti()


def _row():
    from test_workbook import TOY
    return [TOY]


@pytest.mark.parametrize("over", [
    {},                                                   # RONIC = WACC (follows the default)
    {"ronic": 0.15},
    {val.RONIC_RULE: False},
    {val.FADE: True, "terminal_margin": 0.15},
    {val.FADE: True, "terminal_margin": 0.25, "ronic": 0.07, val.MID_YEAR: True},
    {val.FADE: True, val.RONIC_RULE: False, val.COUNT_SBC: False},
])
def test_recalculated_workbook_equals_python_to_1e_9(tmp_path, over):
    inputs = toy_inputs()
    a = inputs.assumptions(over)
    calc = recalc(xw.dcf_workbook(inputs, over, _row()), tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    r = val.dcf(inputs.base, a)
    assert calc.get("ValuePerShare") == pytest.approx(r.per_share, rel=1e-9)
    assert calc.get("TerminalValue") == pytest.approx(r.terminal_value, rel=1e-9)
    assert calc.get("TerminalFCF") == pytest.approx(r.terminal_fcf, rel=1e-9)
    assert calc.get("DCF_FCF") == pytest.approx([y.fcf for y in r.years], rel=1e-9)
    assert calc.get("P_growth") == pytest.approx([y.growth for y in r.years], abs=1e-15)
    assert calc.get("P_margin") == pytest.approx([y.margin for y in r.years], abs=1e-15)
    assert calc.get("RONIC") == pytest.approx(a.ronic, abs=1e-15)
    assert calc.get("RONICRule") == (1 if a.ronic_rule else 0)
    assert calc.get("Fade") == (1 if a.fade else 0)
    grid = val.sensitivity(inputs.base, a)
    for got, want in zip(calc.get("SensitivityGrid"), [v for row in grid.values for v in row]):
        assert got == ("rate <= growth" if want is None else pytest.approx(want, rel=1e-9))
    # Every projected line of the three statements over five or ten years.
    p = pj.project(_row(), inputs.base, a)
    for key in ("revenue", "operating_income", "net_income", "cash", "equity", "balance_gap"):
        want = [getattr(c, key) for c in p.projected]
        assert calc.get(f"P_{key}") == pytest.approx(want, rel=1e-9, abs=1e-9), key


def test_typing_ronic_and_the_rule_into_the_workbook_follows_the_app(tmp_path):
    from test_workbook import set_input
    inputs = toy_inputs()
    data = xw.dcf_workbook(inputs, {}, _row())
    for name, value, over in (("RONIC", 0.15, {"ronic": 0.15}),
                              ("RONICRule", 0, {val.RONIC_RULE: False})):
        calc = recalc(set_input(data, name, value), tmp_path, f"{name}.xlsx")
        want = val.dcf(inputs.base, inputs.assumptions(over)).per_share
        assert calc.get("ValuePerShare") == pytest.approx(want, rel=1e-9), name


def test_card_shows_the_terminal_cash_flow_and_the_fade_rows():
    inputs = toy_inputs()
    values = [None] * len(val.SPECS)
    text = str(dcf_panel(inputs, overrides_from_sliders(values)))
    assert "Terminal cash flow (year 6)" in text
    assert "RONIC equals the WACC, so terminal growth adds no value" in text
    text = str(dcf_panel(inputs, overrides_from_sliders(values, fade=True)))
    assert "Year 10" in text and "Terminal cash flow (year 11)" in text and "Revenue growth" in text
    text = str(dcf_panel(inputs, overrides_from_sliders(values, ronic=False)))
    assert "switch off" in text and "kept for ever" in text
