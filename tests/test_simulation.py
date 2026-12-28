"""The Monte Carlo of the DCF card (valuation.simulate), checked by hand.

1. With every range of zero width every run is the card's DCF, to the bit.
2. A toy company whose value is a straight line in its operating margin:
   the mean and variance of the value worked by hand from the triangle's
   formulas, matched within three standard errors.
3. The same seed gives the same percentiles; another seed other ones.
4. The copula's rank correlation of growth and margin is within 0.02 of the
   setting, for several settings.
5. Terminal growth is always below the WACC; the redraws are counted.
6. Each run equals dcf() on its own inputs.
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from equity_desk import valuation as val

# The toy company of the linear test: revenue 100, no debt or cash, one
# share, no growth, no tax, nothing reinvested, no working capital, a 10%
# WACC (risk-free 10%, beta 0) and no terminal growth. Free cash flow is then
# 100 x margin every year for ever, and the DCF is a perpetuity:
#
#     value = 100 x margin / 10% = 1,000 x margin
#
# (years 1-5 and the terminal value add up to exactly the perpetuity).
TOY_BASE = val.Base(revenue=100.0, total_debt=0.0, cash=0.0, shares=1.0)
TOY = val.Assumptions(revenue_growth=0.0, operating_margin=0.20, tax_rate=0.0,
                      reinvestment_rate=0.0, risk_free=0.10, equity_risk_premium=0.05,
                      terminal_growth=0.0, beta=0.0)


def fixed(key: str, x: float) -> val.SimRange:
    return val.SimRange(key, key, x, x, x, "fixed")


def toy_ranges(low: float, mode: float, high: float) -> tuple:
    return (fixed("revenue_growth", 0.0), val.SimRange("operating_margin", "m", low, mode, high, "toy"),
            fixed("reinvestment_rate", 0.0), fixed("wacc", 0.10), fixed("terminal_growth", 0.0))


def test_toy_value_is_a_thousand_times_the_margin():
    assert val.dcf(TOY_BASE, TOY).per_share == pytest.approx(200.0, abs=1e-9)
    assert val.dcf(TOY_BASE, replace(TOY, operating_margin=0.36)).per_share == pytest.approx(360.0)


def test_toy_mean_and_variance_worked_by_hand():
    # Margin triangular with low 10%, mode 20%, high 36%:
    #   mean     = (0.10 + 0.20 + 0.36) / 3 = 0.22            -> value mean 220
    #   variance = (0.01 + 0.04 + 0.1296 - 0.02 - 0.036 - 0.072) / 18
    #            = 0.0516 / 18 = 0.00286667                     -> value variance
    #              1,000^2 x 0.00286667 = 2,866.67, sd 53.54
    # Sampling error of the mean with 10,000 runs: 53.54 / 100 = 0.535.
    # Sampling error of the variance: sqrt((mu4 - sigma^4) / n); for a
    # triangle mu4 = 12 sigma^4 / 5 (its kurtosis is 2.4), so it is
    # sigma^2 x sqrt(1.4 / n) = 2,866.67 x 0.01183 = 33.9.
    s = val.simulate(TOY_BASE, TOY, ranges=toy_ranges(0.10, 0.20, 0.36))
    assert (0.10 + 0.20 + 0.36) / 3 == pytest.approx(0.22)
    rg = s.ranges[1]
    assert rg.mean == pytest.approx(0.22)
    assert rg.variance == pytest.approx(0.0516 / 18)
    mean, var = 220.0, 1e6 * 0.0516 / 18
    assert var == pytest.approx(2866.6667, abs=1e-3)
    se_mean = math.sqrt(var) / math.sqrt(s.runs)
    se_var = var * math.sqrt(1.4 / s.runs)
    assert se_mean == pytest.approx(0.5354, abs=1e-4)
    assert s.std_error == pytest.approx(s.std / 100)
    assert abs(s.mean - mean) < 3 * se_mean, (s.mean, mean)
    assert abs(s.std ** 2 - var) < 3 * se_var, (s.std ** 2, var)
    # Every run is exactly on the line, and the line's ends bound the runs.
    assert np.allclose(s.values, 1000 * s.draws["operating_margin"], rtol=1e-12)
    assert s.values.min() >= 100.0 - 1e-9 and s.values.max() <= 360.0 + 1e-9
    # Only the margin moves, so only the margin follows the value.
    c = {x.key: x for x in s.contributions}
    assert c["operating_margin"].rank_corr == pytest.approx(1.0)
    assert all(c[k].rank_corr is None and c[k].reason for k in c if k != "operating_margin")
    assert s.redraws == 0


def test_every_range_of_zero_width_gives_the_base_case_exactly():
    for base, a in ((TOY_BASE, TOY),
                    (val.Base(1000.0, 400.0, 150.0, 100.0, short_term_investments=20.0),
                     val.Assumptions(0.07, 0.18, 0.25, 0.30, 0.04, 0.05, 0.025, beta=1.1,
                                     cost_of_debt=0.05, debt_weight=0.2,
                                     working_capital_rate=0.08, sbc_rate=0.02,
                                     count_sbc=False, mid_year=True))):
        zero = tuple(fixed(k, a.wacc if k == "wacc" else getattr(a, k)) for k in val.SIM_KEYS)
        s = val.simulate(base, a, ranges=zero)
        want = val.dcf(base, a).per_share
        assert s.base_value == want
        assert np.all(s.values == want)        # exactly, not approximately
        assert s.std < 1e-9 * abs(want) and s.redraws == 0   # numpy's mean of equal floats is off by an ulp
        assert all(s.percentile(p) == want for p in val.SIM_PERCENTILES)


def test_same_seed_gives_the_same_percentiles():
    a = replace(TOY, revenue_growth=0.03, reinvestment_rate=0.2, terminal_growth=0.02)
    ranges = val.simulation_ranges(TOY_BASE, a, None)
    one = val.simulate(TOY_BASE, a, ranges=ranges)
    two = val.simulate(TOY_BASE, a, ranges=ranges)
    other = val.simulate(TOY_BASE, a, ranges=ranges, seed=val.SIM_SEED + 1)
    assert one.percentiles == two.percentiles
    assert np.array_equal(one.values, two.values)
    assert one.percentiles != other.percentiles


@pytest.mark.parametrize("setting", [0.0, 0.3, 0.5, 0.8, -0.4])
def test_copula_rank_correlation_is_within_two_hundredths_of_the_setting(setting):
    a = replace(TOY, revenue_growth=0.04, reinvestment_rate=0.2, terminal_growth=0.02)
    s = val.simulate(TOY_BASE, a, rank_corr=setting)
    assert abs(s.achieved_rank_corr - setting) <= 0.02, s.achieved_rank_corr
    # Skewed triangles do not change it: ranks survive the inverse CDF.
    skew = (val.SimRange("revenue_growth", "g", -0.10, 0.08, 0.10, "toy"),
            val.SimRange("operating_margin", "m", 0.05, 0.06, 0.40, "toy"),
            fixed("reinvestment_rate", 0.2), fixed("wacc", 0.10), fixed("terminal_growth", 0.02))
    s = val.simulate(TOY_BASE, a, rank_corr=setting, ranges=skew)
    assert abs(s.achieved_rank_corr - setting) <= 0.02, s.achieved_rank_corr


def test_copula_correlation_formula():
    # rho = 2 sin(pi r_s / 6): 0 -> 0, 1 -> 1, 0.5 -> 2 sin(pi / 12) = 0.5176.
    assert val.copula_correlation(0.0) == 0.0
    assert val.copula_correlation(1.0) == pytest.approx(1.0)
    assert val.copula_correlation(0.5) == pytest.approx(0.517638, abs=1e-6)


def test_terminal_growth_is_always_below_the_wacc_and_redraws_are_counted():
    # WACC 3% +- 1 point against terminal growth 2.5% +- 1 point: some
    # draws cross and are drawn again.
    a = replace(TOY, risk_free=0.03, terminal_growth=0.025, revenue_growth=0.02)
    ranges = (fixed("revenue_growth", 0.02), fixed("operating_margin", 0.20),
              fixed("reinvestment_rate", 0.0), val.SimRange("wacc", "WACC", 0.02, 0.03, 0.04, "toy"),
              val.SimRange("terminal_growth", "g", 0.015, 0.025, 0.035, "toy"))
    s = val.simulate(TOY_BASE, a, ranges=ranges)
    assert np.all(s.draws["terminal_growth"] < s.draws["wacc"])
    assert s.redraws > 0
    assert np.all(np.isfinite(s.values))
    assert s.runs == len(s.values) == 10_000
    # The count is the seeded generator's: the same every time.
    assert val.simulate(TOY_BASE, a, ranges=ranges).redraws == s.redraws


def test_triangular_inverse_ends_and_mode():
    u = np.array([0.0, 0.25, 1.0])
    x = val.triangular_inverse(u, 0.10, 0.20, 0.36)
    assert x[0] == pytest.approx(0.10) and x[-1] == pytest.approx(0.36)
    # The CDF at the mode is (mode - low) / (high - low) = 0.10 / 0.26.
    assert val.triangular_inverse(np.array([0.10 / 0.26]), 0.10, 0.20, 0.36)[0] == pytest.approx(0.20)
    assert np.all(val.triangular_inverse(u, 0.3, 0.3, 0.3) == 0.3)


def test_each_run_equals_the_card_dcf_on_its_inputs():
    base = val.Base(1000.0, 400.0, 150.0, 100.0)
    a = val.Assumptions(0.06, 0.20, 0.25, 0.25, 0.04, 0.05, 0.025, beta=1.0,
                        working_capital_rate=0.05)
    hist = val.History([(2015 + k, 0.02 + 0.01 * k) for k in range(8)],
                       [(2015 + k, 0.15 + 0.01 * k) for k in range(8)])
    s = val.simulate(base, a, hist, price=30.0)
    for k in range(0, s.runs, 997):
        moved = replace(a, revenue_growth=float(s.draws["revenue_growth"][k]),
                        operating_margin=float(s.draws["operating_margin"][k]),
                        reinvestment_rate=float(s.draws["reinvestment_rate"][k]))
        v = val.dcf(base, moved, float(s.draws["wacc"][k]),
                    float(s.draws["terminal_growth"][k])).per_share
        assert v == pytest.approx(float(s.values[k]), rel=1e-12)
    assert s.share_above_close == pytest.approx(float(np.mean(s.values > 30.0)))


def test_ranges_follow_the_scenarios_and_the_grid():
    base = val.Base(1000.0, 400.0, 150.0, 100.0)
    a = val.Assumptions(0.06, 0.20, 0.25, 0.25, 0.04, 0.05, 0.025)
    hist = val.History([(2015 + k, 0.02 + 0.01 * k) for k in range(8)],
                       [(2015 + k, 0.15 + 0.01 * k) for k in range(8)])
    r = {x.key: x for x in val.simulation_ranges(base, a, hist)}
    sc = val.scenarios(hist, base, a)
    # Growth: bear 25th percentile of 2%..9% = 3.75%, bull 7.25%; slider 6%.
    assert r["revenue_growth"].low == pytest.approx(sc.rows[0].revenue_growth) == pytest.approx(0.0375)
    assert r["revenue_growth"].high == pytest.approx(0.0725)
    assert r["revenue_growth"].mode == 0.06
    # Margin: bear 16.75%, bull 20.25%, slider 20% inside.
    assert (r["operating_margin"].low, r["operating_margin"].high) == pytest.approx((0.1675, 0.2025))
    # A slider outside the scenarios widens the range to take it in.
    wide = {x.key: x for x in val.simulation_ranges(base, replace(a, operating_margin=0.30), hist)}
    assert wide["operating_margin"].high == 0.30 and "widened" in wide["operating_margin"].source
    assert r["reinvestment_rate"].low == pytest.approx(0.20) and r["reinvestment_rate"].high == pytest.approx(0.30)
    assert r["wacc"].low == pytest.approx(a.wacc - 0.01) and r["wacc"].high == pytest.approx(a.wacc + 0.01)
    assert (r["terminal_growth"].low, r["terminal_growth"].high) == pytest.approx((0.015, 0.035))
    # Without five filed years: the tornado's +-2 points.
    short = {x.key: x for x in val.simulation_ranges(base, a, None)}
    assert (short["revenue_growth"].low, short["revenue_growth"].high) == pytest.approx((0.04, 0.08))
    assert "tornado" in short["revenue_growth"].source


def test_coca_cola_simulation_on_the_stored_data(wh):
    i = val.company_inputs(wh, "KO")
    a = i.assumptions()
    s = val.simulate(i.base, a, i.history, i.price)
    assert s.base_value == val.dcf(i.base, a).per_share
    p = s.percentiles
    assert p[0.10] < p[0.50] < p[0.90]
    assert abs(s.achieved_rank_corr - val.SIM_RANK_CORRELATION) <= 0.02
    assert s.share_above_close == pytest.approx(float(np.mean(s.values > i.price)))
    edges, counts = s.histogram()
    assert len(edges) == val.SIM_BINS + 1
    # The histogram leaves off at most the 1% at each end.
    assert counts.sum() >= 0.98 * s.runs


# ---------------------------------------------------------------- the panel

def test_panel_draws_coca_colas_runs_in_both_themes_and_without_motion(wh):
    from equity_desk.views import simulation as sv
    from equity_desk.views.chart_data import CHARTS, figure_tables
    i = val.company_inputs(wh, "KO")
    box, hist, contrib, note = sv.dcf_simulation(i, {}, dark=True)
    s = val.simulate(i.base, i.assumptions({}), i.history, i.price)
    bars, cum = hist.data
    edges, counts = s.histogram()
    assert list(bars.y) == pytest.approx([100 * c / s.runs for c in counts])
    assert cum.y[-1] == pytest.approx(100 * float(np.mean(s.values <= edges[-1])))
    # Five markers named at the top, each a line through both panels.
    assert sorted(a.text for a in hist.layout.annotations) == ["Base case", "Close", "P10", "P50", "P90"]
    assert len(hist.layout.shapes) == 10
    assert hist.layout.transition.duration > 0
    assert sv.dcf_simulation(i, {}, reduced=True)[1].layout.transition.duration == 0
    light = sv.dcf_simulation(i, {}, dark=False)[1]
    assert light.layout.template.layout.paper_bgcolor != hist.layout.template.layout.paper_bgcolor
    # The contribution bars: one per input with a range, largest first.
    assert list(contrib.data[0].x) == pytest.approx([c.rank_corr for c in s.contributions])
    assert "Show data" not in note and "$" in note
    # The 'Show data' table of the histogram has a row per bin.
    (table,) = figure_tables(hist.to_plotly_json(), CHARTS["dcf-sim-hist"])
    assert table.count("<tr>") == val.SIM_BINS + 1


def test_panel_without_a_dcf_says_why(wh):
    from equity_desk.views import simulation as sv
    jpm = val.company_inputs(wh, "JPM")
    box, *_ = sv.dcf_simulation(jpm, {})
    from equity_desk.view_trace import text_of
    assert "appears once the DCF above can run" in text_of(box) or "Not computed" in text_of(box)


def test_label_rows_keep_close_markers_apart():
    from equity_desk.views.simulation import label_levels
    # 54.36 and 58.35 are 4% of a 30-to-100 axis apart: different rows.
    assert label_levels([92.78, 58.35, 38.75, 54.36, 76.12], 30, 100) == [0, 1, 0, 0, 0]
