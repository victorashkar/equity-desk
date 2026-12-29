"""Bear, base and bull scenarios and the tornado, on toy companies whose values
have a closed form, and in the DCF card. Coca-Cola's scenarios are worked by
hand from the filings in test_worked_example.py."""

from dataclasses import replace

import pytest

from equity_desk import valuation as val

# ---------------------------------------------------------------- percentile and history


def test_percentile_is_the_straight_line_one():
    # Sorted 1, 2, 4, 8, 16 (n = 5): position (5 - 1) x p.
    #   p = 0.25 -> position 1 -> 2;  p = 0.5 -> 2 -> 4;  p = 0.75 -> 3 -> 8.
    xs = [8.0, 1.0, 16.0, 4.0, 2.0]
    assert [val.percentile(xs, p) for p in (0.25, 0.5, 0.75)] == [2.0, 4.0, 8.0]
    # Sorted 1, 2, 4, 8 (n = 4): p = 0.25 -> position 0.75 -> 1 + 0.75 x (2 - 1) = 1.75;
    # p = 0.5 -> 1.5 -> 2 + 0.5 x 2 = 3;  p = 0.75 -> 2.25 -> 4 + 0.25 x 4 = 5.
    assert [val.percentile([1.0, 2.0, 4.0, 8.0], p) for p in (0.25, 0.5, 0.75)] == [1.75, 3.0, 5.0]
    assert val.percentile([3.0], 0.75) == 3.0


def row(fy, revenue, oi):
    return {"fiscal_year": fy, "revenue": revenue, "operating_income": oi}


def test_history_skips_gaps_and_missing_lines():
    rows = [row(2018, 100.0, 10.0), row(2019, 110.0, None), row(2021, 121.0, 12.1),
            row(2022, None, 5.0), row(2023, 150.0, 30.0)]
    h = val.filed_history(rows)
    # 2019/2018 = +10%; 2021 has no 2020, 2022 no revenue, 2023 no 2022 revenue.
    assert h.growth == [(2019, pytest.approx(0.10))]
    # margins where operating income and revenue are both stored
    assert h.margin == [(2018, 0.10), (2021, pytest.approx(0.10)), (2023, 0.20)]


# ---------------------------------------------------------------- scenarios on a toy company

TOY_BASE = val.Base(revenue=1000.0, total_debt=0.0, cash=0.0, shares=100.0)


def toy(**kw):
    """Revenue 1,000, margin 20%, tax 25%, nothing reinvested, no growth and an
    all-equity WACC of 4% + 1 x 5% = 9%: FCF 150 a year forever, EV 150 / 9% =
    1,666.67, $16.67 a share."""
    a = val.Assumptions(revenue_growth=0.0, operating_margin=0.20, tax_rate=0.25,
                        reinvestment_rate=0.0, risk_free=0.04, equity_risk_premium=0.05,
                        terminal_growth=0.0, beta=1.0, cost_of_debt=0.06, debt_weight=0.0,
                        working_capital_rate=0.0)
    return replace(a, **kw)


def closed_form(g=0.0, m=0.20, tax=0.25, rho=0.0, r=0.09, gt=0.0):
    """Value per share of the toy with w = 0 and no debt or cash:
    FCF_t = C (1 + g)^t with C = 1000 m (1 - tax)(1 - rho); with q = (1 + g) / (1 + r)
    PV of years 1-5 = C q (1 - q^5) / (1 - q)  (5 C when q = 1), and the terminal
    value C (1 + g)^5 (1 + gt) / (r - gt), discounted by (1 + r)^5."""
    c = 1000 * m * (1 - tax) * (1 - rho)
    q = (1 + g) / (1 + r)
    pv = 5 * c if q == 1 else c * q * (1 - q ** 5) / (1 - q)
    tv = c * (1 + g) ** 5 * (1 + gt) / (r - gt) / (1 + r) ** 5
    return (pv + tv) / 100


def test_closed_form_matches_the_flat_perpetuity():
    assert closed_form() == pytest.approx(150 / 0.09 / 100, rel=1e-12)
    assert val.dcf(TOY_BASE, toy()).per_share == pytest.approx(16.666666666666668, rel=1e-12)


def history(growth, margin, first=2016):
    return val.History([(first + 1 + i, g) for i, g in enumerate(growth)],
                       [(first + i, m) for i, m in enumerate(margin)])


def test_scenarios_take_the_quartiles_of_the_toy_history():
    # Growth -4%, 0%, 2%, 4%, 10% -> 25th 0%, median 2%, 75th 4% (positions 1, 2, 3).
    # Margins 10%, 15%, 20%, 25%, 30%, 40% (n = 6): positions 1.25, 2.5, 3.75 ->
    #   15% + 0.25 x 5% = 16.25%, 20% + 0.5 x 5% = 22.5%, 25% + 0.75 x 5% = 28.75%.
    h = history([0.10, -0.04, 0.02, 0.04, 0.0], [0.30, 0.10, 0.25, 0.15, 0.40, 0.20])
    s = val.scenarios(h, TOY_BASE, toy(), price=20.0)
    assert s.available and [r.name for r in s.rows] == ["Bear", "Base", "Bull"]
    assert [r.revenue_growth for r in s.rows] == pytest.approx([0.0, 0.02, 0.04], abs=1e-15)
    assert [r.operating_margin for r in s.rows] == pytest.approx([0.1625, 0.225, 0.2875], abs=1e-15)
    # Bear: no growth, so the flat perpetuity at a 16.25% margin: 1000 x 16.25% x 75% / 9% / 100.
    bear, base, bull = s.rows
    assert bear.per_share == pytest.approx(1000 * 0.1625 * 0.75 / 0.09 / 100, rel=1e-12)
    assert base.per_share == pytest.approx(closed_form(g=0.02, m=0.225), rel=1e-12)
    assert bull.per_share == pytest.approx(closed_form(g=0.04, m=0.2875), rel=1e-12)
    # Gap to the $20 close: value / 20 - 1.
    assert bear.gap == pytest.approx(bear.per_share / 20 - 1, rel=1e-12)
    assert "25th, 50th and 75th percentile of 5 yearly revenue growth rates (FY2017-FY2021) " \
           "and 6 operating margins (FY2016-FY2021)" in s.reason


def test_too_few_years_is_not_available_and_says_why():
    h = history([0.1, 0.2, 0.3, 0.4], [0.1, 0.2, 0.3, 0.4, 0.5])
    s = val.scenarios(h, TOY_BASE, toy(), price=20.0)
    assert not s.available and s.rows == []
    assert s.reason == ("not available: 4 yearly growth rates and 5 operating margins are "
                        "stored, at least 5 of each are needed")
    assert not val.scenarios(None, TOY_BASE, toy()).available


def test_no_close_gives_no_gap():
    h = history([0.0] * 5, [0.2] * 5)
    s = val.scenarios(h, TOY_BASE, toy(), price=None)
    assert [r.gap for r in s.rows] == [None] * 3
    assert {round(r.per_share, 10) for r in s.rows} == {round(16.666666666666668, 10)}


# ---------------------------------------------------------------- tornado on the toy company

# Each bar: (low input, high input, low value, high value), worked from the closed form.
#   margin 18% / 22%:            135 / 9% / 100 = 15.00,  165 / 9% / 100 = 18.33
#   tax 23% / 27%:               154 / 9% / 100 = 17.11,  146 / 9% / 100 = 16.22
#   reinvestment 0% (slider floor) / 5%:  16.67,  142.5 / 9% / 100 = 15.83
#   beta 0.8 / 1.2:   WACC 8% / 10%:  150 / 8% / 100 = 18.75,  150 / 10% / 100 = 15.00
#   ERP 4% / 6%:      the same WACCs as beta, 18.75 and 15.00
#   debt weight 0% (floor) / 5%: WACC 95% x 9% + 5% x 6% x 75% = 8.775%: 150 / 8.775% / 100 = 17.09
#   cost of debt 5% / 7% and working capital -2% / 2%: no debt and no growth, so no effect
#   terminal growth 0% (floor) / 0.5%; revenue growth -2% / 2%: the closed form above
#   stock-based compensation 0% (floor) / 1%: no effect, as the 20% margin is already after
#   the stock pay expense and the switch is on, so it is counted once there (issue 113)
#   RONIC 7% / 11% (the 9% WACC +-2) and terminal margin 18% / 22%: no effect, as this bare
#   Assumptions keeps the rule before issue 173 and has no fade
EXPECTED = {
    "revenue_growth": (-0.02, 0.02, closed_form(g=-0.02), closed_form(g=0.02)),
    "operating_margin": (0.18, 0.22, 15.0, 165 / 0.09 / 100),
    "tax_rate": (0.23, 0.27, 154 / 0.09 / 100, 146 / 0.09 / 100),
    "reinvestment_rate": (0.0, 0.05, 150 / 0.09 / 100, 142.5 / 0.09 / 100),
    "working_capital_rate": (-0.02, 0.02, 150 / 0.09 / 100, 150 / 0.09 / 100),
    "beta": (0.8, 1.2, 18.75, 15.0),
    "equity_risk_premium": (0.04, 0.06, 18.75, 15.0),
    "cost_of_debt": (0.05, 0.07, 150 / 0.09 / 100, 150 / 0.09 / 100),
    "debt_weight": (0.0, 0.05, 150 / 0.09 / 100, 150 / 0.08775 / 100),
    "terminal_growth": (0.0, 0.005, 150 / 0.09 / 100, closed_form(gt=0.005)),
    "sbc_rate": (0.0, 0.01, 150 / 0.09 / 100, 150 / 0.09 / 100),
    "ronic": (0.07, 0.11, 150 / 0.09 / 100, 150 / 0.09 / 100),
    "terminal_margin": (0.18, 0.22, 150 / 0.09 / 100, 150 / 0.09 / 100),
}


def test_every_tornado_bar_equals_the_closed_form():
    t = val.tornado(TOY_BASE, toy())
    assert t.base_value == pytest.approx(150 / 0.09 / 100, rel=1e-12)
    assert sorted(b.key for b in t.bars) == sorted(s.key for s in val.SPECS)
    for b in t.bars:
        lo_in, hi_in, lo_v, hi_v = EXPECTED[b.key]
        assert (b.low_input, b.high_input) == pytest.approx((lo_in, hi_in), abs=1e-15), b.key
        assert b.low_value == pytest.approx(lo_v, rel=1e-12), b.key
        assert b.high_value == pytest.approx(hi_v, rel=1e-12), b.key
        assert (b.reason == "") == (b.key not in ("sbc_rate", "ronic", "terminal_margin")), b.key
    # With the margin before stock pay (reinvestment from reported free cash
    # flow) the line is subtracted: 1% of revenue 1000 gives FCF 140,
    # 140 / 9% / 100 = 15.56.
    t2 = val.tornado(TOY_BASE, replace(toy(), sbc_in_margin=False))
    bar = next(b for b in t2.bars if b.key == "sbc_rate")
    assert bar.high_value == pytest.approx(140 / 0.09 / 100, rel=1e-12) and bar.reason == ""


def test_tornado_bars_sorted_by_swing_and_centred_on_the_base_dcf():
    a = toy()
    t = val.tornado(TOY_BASE, a)
    swings = [b.swing for b in t.bars]
    assert swings == sorted(swings, reverse=True)
    # Beta and the premium both swing 18.75 - 15.00 = 3.75, the most; margin 3.33 next.
    assert {b.key for b in t.bars[:2]} == {"beta", "equity_risk_premium"}
    assert t.bars[2].key == "operating_margin"
    assert t.bars[2].swing == pytest.approx(10 / 3, rel=1e-12)
    # Inputs without effect come last, with no swing.
    assert {b.key for b in t.bars[-5:]} == {"working_capital_rate", "cost_of_debt", "sbc_rate",
                                            "ronic", "terminal_margin"}
    assert t.bars[-1].swing == pytest.approx(0.0, abs=1e-12)
    # The base every bar starts from is the base DCF.
    assert t.base_value == val.dcf(TOY_BASE, a).per_share


def test_tornado_bar_on_a_real_company_centres_on_its_dcf(wh):
    inputs = val.company_inputs(wh, "KO")
    a = inputs.assumptions()
    t = val.tornado(inputs.base, a)
    assert t.base_value == val.dcf(inputs.base, a).per_share
    for b in t.bars:
        assert b.low_value == val.dcf(inputs.base, replace(a, **{b.key: b.low_input})).per_share
        assert min(b.low_value, b.high_value) <= t.base_value <= max(b.low_value, b.high_value)


def test_tornado_reports_an_end_where_the_wacc_is_not_above_growth():
    # WACC 2% + 1 x 2% = 4% against terminal growth 3.5%. Its high end, 3.5% + 0.5
    # point, is the slider's top of 4%: equal to the WACC, so that end has no value.
    a = toy(equity_risk_premium=0.02, risk_free=0.02, terminal_growth=0.035)
    t = val.tornado(TOY_BASE, a)
    tg = next(b for b in t.bars if b.key == "terminal_growth")
    assert tg.high_input == pytest.approx(0.04) and tg.high_value is None and tg.swing is None
    assert "at the high end the WACC 4.00% is not above terminal growth 4.00%" in tg.reason
    assert t.bars[-1].key == "terminal_growth"


# ---------------------------------------------------------------- in the DCF card


def _find(component, cid):
    """The component with this id anywhere under `component`, or None."""
    if getattr(component, "id", None) == cid:
        return component
    children = getattr(component, "children", None)
    for c in children if isinstance(children, (list, tuple)) else [children]:
        if c is not None and not isinstance(c, (str, int, float)):
            found = _find(c, cid)
            if found is not None:
                return found
    return None


def test_scenarios_and_tornado_are_in_the_dcf_card_and_follow_the_sliders(wh):
    from equity_desk.app import create_app
    from equity_desk.views.scenarios import dcf_scenarios
    layout = create_app(wh).layout
    for cid in ("dcf-scenarios-box", "dcf-tornado", "dcf-tornado-note"):
        assert _find(layout, cid) is not None, cid
    inputs = val.company_inputs(wh, "KO")
    box, fig, note = dcf_scenarios(inputs, {})
    table = _find(box[0], "dcf-scenarios")
    text = str(table)
    s = val.scenarios(inputs.history, inputs.base, inputs.assumptions(), inputs.price)
    for r in s.rows:
        assert f"${r.per_share:,.2f}" in text and f"{r.gap * 100:.1f}%" in text
    # Largest swing at the top: beta, from $29.07 to $53.54 around the $38.08 base.
    t = val.tornado(inputs.base, inputs.assumptions())
    assert fig.layout.yaxis.categoryarray[0].startswith("Beta (0.04 to 0.44)")
    assert [d.name for d in fig.data] == ["Input at the low end", "Input at the high end"]
    assert note.startswith("Beta moves the value most: from $29.07 to $53.54")
    assert "against a base of $38.08" in note and round(t.base_value, 2) == 38.08
    # The bars start at the base DCF and end at each value.
    low = fig.data[0]
    assert set(low.base) == {t.base_value}
    assert [b + x for b, x in zip(low.base, low.x)] == pytest.approx([b.low_value for b in t.bars])
    # A slider move redraws both. The scenarios set their own margin, so a 30% margin
    # moves only the tornado; a 25% tax rate moves the scenarios too.
    box2, fig2, _ = dcf_scenarios(inputs, {"operating_margin": 0.30})
    assert str(_find(box2[0], "dcf-scenarios")) == text
    moved = val.dcf(inputs.base, inputs.assumptions({"operating_margin": 0.30})).per_share
    assert set(fig2.data[0].base) == {moved}
    box3, _, _ = dcf_scenarios(inputs, {"tax_rate": 0.25})
    assert str(_find(box3[0], "dcf-scenarios")) != text


def test_a_company_with_too_few_years_shows_why(wh):
    from equity_desk.views.scenarios import dcf_scenarios
    inputs = val.company_inputs(wh, "KO")
    h = inputs.history
    inputs.history = val.History(h.growth[-4:], h.margin[-4:])
    box, fig, note = dcf_scenarios(inputs, {})
    assert box[0].id == "dcf-scenarios-na"
    assert box[0].children == ("Scenarios not available: 4 yearly growth rates and 4 operating "
                               "margins are stored, at least 5 of each are needed.")
    assert len(fig.data) == 2     # the tornado does not need the history
    # BlackRock really has four stored fiscal years: three growth rates.
    blk = val.company_inputs(wh, "BLK").history
    assert (len(blk.growth), len(blk.margin)) == (3, 4)


def test_without_a_dcf_there_is_nothing_to_draw(wh):
    from equity_desk.views.scenarios import dcf_scenarios
    box, fig, note = dcf_scenarios(val.company_inputs(wh, "JNJ"), {})
    assert "appear once the DCF above can run" in str(box) and note == ""
    box, _, _ = dcf_scenarios(val.company_inputs(wh, "KO"), {"debt_weight": 0.9,
                                                             "cost_of_debt": 0.0})
    assert "WACC must be above terminal growth" in str(box)
