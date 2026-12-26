"""The change from the default value to the value at the sliders, split among
the moved assumptions by Shapley values (valuation.attribution), and the
waterfall that draws it on the DCF and residual income cards."""

from __future__ import annotations

import itertools
import json
import math
import random
from dataclasses import replace

import pytest

from equity_desk import valuation as val
from equity_desk.views import attribution as av
from equity_desk.views import chart_data as cd
from equity_desk.views.dcf import overrides_from_sliders, slider_state
from equity_desk.views.residual import overrides_from_ri_sliders, ri_slider_state

KEYS = [s.key for s in val.SPECS]


# ------------------------------------------------------------------ a toy company worked by hand
#
# Revenue 1,000, no growth, no reinvestment or working capital, no debt or
# cash, one share, terminal growth 0, and a WACC of 5% + 1 x 5% = 10%. Every
# year's free cash flow is NOPAT = 1,000 x m x (1 - t), the terminal value
# NOPAT / 10%, so the five discounted years plus the discounted terminal value
# are exactly the perpetuity NOPAT / 0.10:
#
#     value(m, t) = 1,000 x m x (1 - t) / 0.10 = 10,000 x m x (1 - t)
#
# Defaults m = 20%, t = 25%: 10,000 x 0.20 x 0.75 = 1,500.
# Sliders  m = 30%, t = 20%: 10,000 x 0.30 x 0.80 = 2,400; change 900.
#     margin alone: 10,000 x 0.30 x 0.75 = 2,250  (+750)
#     tax alone:    10,000 x 0.20 x 0.80 = 1,600  (+100)
#     cross term:   900 - 750 - 100 = 50, i.e. 10,000 x (+0.10) x (+0.05)
# Shapley: margin 750 + 50 / 2 = 775, tax 100 + 50 / 2 = 125 (775 + 125 = 900).
# Margin first then tax would give 750 and 150; tax first, 800 and 100; the
# Shapley value is the average of the two orders.

TOY = val.Base(revenue=1000.0, total_debt=0.0, cash=0.0, shares=1.0)
TOY_DEFAULT = val.Assumptions(revenue_growth=0.0, operating_margin=0.20, tax_rate=0.25,
                              reinvestment_rate=0.0, risk_free=0.05, equity_risk_premium=0.05,
                              terminal_growth=0.0)


def test_toy_value_is_the_perpetuity():
    assert val.dcf(TOY, TOY_DEFAULT).per_share == pytest.approx(1500.0, abs=1e-9)


def test_two_interacting_sliders_split_their_cross_term_equally():
    moved = replace(TOY_DEFAULT, operating_margin=0.30, tax_rate=0.20)
    a = val.attribution(TOY, TOY_DEFAULT, moved)
    assert a.start == pytest.approx(1500.0, abs=1e-9) and a.end == pytest.approx(2400.0, abs=1e-9)
    assert [p.key for p in a.parts] == ["operating_margin", "tax_rate"]
    margin, tax = (p.effect for p in a.parts)
    assert margin == pytest.approx(775.0, abs=1e-9)
    assert tax == pytest.approx(125.0, abs=1e-9)
    # The cross term 50 is shared 25 and 25 over the two orders.
    assert margin - 750.0 == pytest.approx(tax - 100.0, abs=1e-9) == pytest.approx(25.0)
    assert (a.parts[0].old, a.parts[0].new) == (0.20, 0.30)


def test_one_moved_slider_gets_the_whole_change():
    moved = replace(TOY_DEFAULT, operating_margin=0.30)
    a = val.attribution(TOY, TOY_DEFAULT, moved)
    (p,) = a.parts
    assert p.key == "operating_margin" and p.effect == a.end - a.start
    assert p.effect == pytest.approx(750.0, abs=1e-9)


def test_nothing_moved_has_no_parts():
    a = val.attribution(TOY, TOY_DEFAULT, TOY_DEFAULT)
    assert a.available and a.parts == [] and a.total == 0


def test_shapley_is_the_average_over_every_order():
    # Three players with every kind of interaction: the exact Shapley value
    # equals the average marginal effect over all 3! = 6 orders.
    worth = {0: 0.0, 1: 3.0, 2: 5.0, 4: -1.0, 3: 10.0, 5: 4.0, 6: 1.0, 7: 12.0}
    phi, start, end = val.shapley(3, worth.__getitem__)
    by_order = [0.0, 0.0, 0.0]
    for order in itertools.permutations(range(3)):
        mask = 0
        for i in order:
            by_order[i] += (worth[mask | 1 << i] - worth[mask]) / 6
            mask |= 1 << i
    assert phi == pytest.approx(by_order, abs=1e-12)
    assert sum(phi) == pytest.approx(end - start, abs=1e-12)


def test_an_assumption_with_no_effect_gets_zero():
    # Stock pay counted inside the margin: its share changes nothing.
    moved = replace(TOY_DEFAULT, sbc_rate=0.05, operating_margin=0.25)
    a = val.attribution(TOY, TOY_DEFAULT, moved)
    sbc = next(p for p in a.parts if p.key == "sbc_rate")
    assert sbc.effect == 0.0


def test_a_combination_with_no_value_is_said_not_drawn():
    # Terminal growth 11% is fine at the sliders, where a 9% premium makes
    # the WACC 14%, but not with terminal growth moved alone (WACC 10%).
    moved = replace(TOY_DEFAULT, terminal_growth=0.11, equity_risk_premium=0.09)
    a = val.attribution(TOY, TOY_DEFAULT, moved)
    assert not a.available and "terminal growth moved" in a.reason
    assert "WACC 10.00% is not above terminal growth 11.00%" in a.reason


def test_switches_are_parts_too():
    moved = replace(TOY_DEFAULT, mid_year=True, count_sbc=False, sbc_rate=0.01)
    a = val.attribution(TOY, TOY_DEFAULT, moved)
    assert [p.key for p in a.parts] == ["sbc_rate", val.MID_YEAR, val.COUNT_SBC]
    assert sum(p.effect for p in a.parts) == pytest.approx(a.total, abs=1e-9)
    # Mid-year alone multiplies the toy value by 1.1^0.5.
    alone = val.attribution(TOY, TOY_DEFAULT, replace(TOY_DEFAULT, mid_year=True))
    assert alone.parts[0].effect == pytest.approx(1500.0 * (1.1 ** 0.5 - 1), abs=1e-9)


# ------------------------------------------------------------------ every company

def full_default(wh) -> dict:
    out = {}
    for (t,) in wh.execute("SELECT DISTINCT ticker FROM mart.fundamentals_wide ORDER BY 1").fetchall():
        inputs = val.company_inputs(wh, t)
        if inputs.base is not None and inputs.assumptions({}) is not None:
            out[t] = inputs
    return out


def random_sliders(rng: random.Random, inputs: val.Inputs) -> tuple[list, bool, bool]:
    """Every slider at a random step of its range (the rest at the default
    where a slider has none), and the two switches at random."""
    values = slider_state(inputs)[0]
    for i, s in enumerate(val.SPECS):
        if rng.random() < 0.7 or values[i] is None:
            steps = round((s.high - s.low) / s.step)
            values[i] = round((s.low + s.step * rng.randint(0, steps)) * s.scale, 4)
    return values, rng.random() < 0.5, rng.random() < 0.5


def test_parts_add_up_on_every_company_with_a_full_default_dcf(wh):
    companies = full_default(wh)
    # 55 companies have every default (the README's count); the issue says
    # 50, the count before the share classes of issue #126 were summed.
    assert len(companies) == 55
    rng = random.Random(128)
    done, players = 0, 0
    for ticker, inputs in companies.items():
        for _ in range(2):
            for _try in range(50):
                values, mid, sbc = random_sliders(rng, inputs)
                current = inputs.assumptions(overrides_from_sliders(values, mid, sbc, inputs))
                a = val.attribution(inputs.base, inputs.assumptions({}), current)
                if a.available:
                    break
            assert a.available, ticker
            assert a.start == val.dcf(inputs.base, inputs.assumptions({})).per_share
            assert a.end == val.dcf(inputs.base, current).per_share
            assert abs(sum(p.effect for p in a.parts) - a.total) < 1e-9, ticker
            done += 1
            players += len(a.parts)
    assert done == 110 and players > 110 * 6


def test_residual_income_parts_add_up_and_one_slider_takes_all(wh):
    jpm = val.company_inputs(wh, "JPM")
    default = jpm.ri_assumptions({})
    a = val.ri_attribution(jpm.book_equity, jpm.shares, default, replace(default, roe=0.15))
    (p,) = a.parts
    assert a.start == pytest.approx(179.34, abs=0.005)
    assert p.effect == a.total
    rng = random.Random(1)
    banks = [t for t in ("JPM", "BAC", "C", "WFC", "GS", "MS")
             if val.company_inputs(wh, t).ri_assumptions({}) is not None]
    for t in banks:
        inputs = val.company_inputs(wh, t)
        d = inputs.ri_assumptions({})
        cur = replace(d, roe=d.roe + rng.uniform(-0.03, 0.03), payout_ratio=rng.uniform(0, 1),
                      cost_of_equity=d.cost_of_equity + 0.01, fade=rng.uniform(0, 0.6))
        a = val.ri_attribution(inputs.book_equity, inputs.shares, d, cur)
        assert len(a.parts) == 4 and abs(sum(p.effect for p in a.parts) - a.total) < 1e-9


# ------------------------------------------------------------------ the view

def test_untouched_sliders_are_the_exact_default(wh):
    ko = val.company_inputs(wh, "KO")
    values = slider_state(ko)[0]
    over = overrides_from_sliders(values, False, True, ko)
    assert all(over[k] is None for k in KEYS)
    fig, note = av.dcf_attribution(ko, values, False, True)
    assert note.startswith("No assumption has moved from its default") and "$58.35" in note
    # One slider moved: one bar, and the end is the card's value.
    values[0] = 6.0
    fig, note = av.dcf_attribution(ko, values, False, True)
    end = val.dcf(ko.base, ko.assumptions(overrides_from_sliders(values, False, True, ko))).per_share
    bars = [t for t in fig.data if t.type == "bar" and t.name != "Default and slider values"]
    assert sum(len(t.y) for t in bars) == 1
    assert "the 1 moved assumption adds up" in note and f"${end:,.2f} at the sliders" in note


def test_waterfall_bars_run_from_default_to_sliders(wh):
    ko = val.company_inputs(wh, "KO")
    values = slider_state(ko)[0]
    values[0], values[1], values[9] = 6.0, 30.0, 3.0
    fig, note = av.dcf_attribution(ko, values, True, True, dark=False, reduced=True)
    fig = json.loads(fig.to_json())
    over = overrides_from_sliders(values, True, True, ko)
    a = val.attribution(ko.base, ko.assumptions({}), ko.assumptions(over))
    totals, up, down = fig["data"][:3]
    assert totals["y"] == [av.START_LABEL, av.END_LABEL]
    assert totals["x"] == [a.start, a.end] and totals["base"] == [0, 0]
    # The steps in slider order, each starting where the one before ended.
    steps = sorted([(y, b, x) for t in (up, down) for y, b, x in zip(t["y"], t["base"], t["x"])],
                   key=lambda r: fig["layout"]["yaxis"]["categoryarray"].index(r[0]))
    run = a.start
    for (y, b, x), p in zip(steps, a.parts):
        assert y.replace("<br>", " ") == p.label and b == pytest.approx(run) and x == p.effect
        run += x
    assert run == pytest.approx(a.end, abs=1e-9)
    assert [p.key for p in a.parts] == ["revenue_growth", "operating_margin", "terminal_growth",
                                        val.MID_YEAR]
    # Colours from the design tokens; reduced motion: no transition.
    from equity_desk.views import theme
    tok = theme.theme_tokens("light")
    assert (totals["marker"]["color"], up["marker"]["color"], down["marker"]["color"]) == \
        (tok["accent"], tok["positive"], tok["negative"])
    assert fig["layout"]["transition"]["duration"] == 0
    moving = av.dcf_attribution(ko, values, True, True, dark=True, reduced=False)[0]
    assert moving.layout.transition.duration == int(theme.tokens()["root"]["duration"][:-2])
    # The hover names the assumption's default and slider value.
    margin = next(c for t in (up, down) for c in t["customdata"] if c[3] == "operating_margin")
    assert margin[1] == "30.00%" and margin[0] == av.input_text("%", ko.assumptions({}).operating_margin)


def test_show_data_table_matches_the_waterfall(wh):
    ko = val.company_inputs(wh, "KO")
    values = slider_state(ko)[0]
    values[0], values[1] = 6.0, 30.0
    fig = json.loads(av.dcf_attribution(ko, values, False, True)[0].to_json())
    html = "".join(cd.figure_tables(fig, cd.CHARTS["dcf-attribution"]))
    a = val.attribution(ko.base, ko.assumptions({}),
                        ko.assumptions(overrides_from_sliders(values, False, True, ko)))
    for p in a.parts:
        assert f'data-value="{p.effect!r}"' in html
    for v in (a.start, a.end):
        assert f'data-value="{v!r}"' in html
    assert "Value after this step" in html and "At the slider" in html


def test_residual_income_card_gets_the_same(wh):
    jpm = val.company_inputs(wh, "JPM")
    values = ri_slider_state(jpm)[0]
    fig, note = av.ri_attribution(jpm, values)
    assert note.startswith("No assumption has moved") and "$179.34" in note
    values[0], values[2] = 15.0, 10.0
    fig, note = av.ri_attribution(jpm, values)
    a = val.ri_attribution(jpm.book_equity, jpm.shares, jpm.ri_assumptions({}),
                           jpm.ri_assumptions(overrides_from_ri_sliders(values, jpm)))
    assert [p.key for p in a.parts] == ["roe", "cost_of_equity"]
    assert "the 2 moved assumptions add up" in note and "ROE with the cost of equity" in note
    assert math.isclose(sum(p.effect for p in a.parts), a.total, abs_tol=1e-9)
    # A company with a DCF gets an empty residual income waterfall.
    assert av.ri_attribution(val.company_inputs(wh, "KO"), values)[1] == ""


def test_card_layouts_hold_the_waterfalls(wh):
    from equity_desk.views.dcf import dcf_card
    from equity_desk.views.residual import ri_card
    for card, prefix in ((dcf_card(), "dcf"), (ri_card(), "ri")):
        text = str(card.to_plotly_json())
        assert f"'{prefix}-attribution'" in text and f"'{prefix}-attribution-note'" in text
        assert f"'{prefix}-attribution-summary'" in text


def test_transition_only_while_the_rows_stay_the_same(wh):
    # Plotly leaves a new category row undrawn under a transition, so a
    # slider leaving its default redraws at once; a further move animates.
    ko = val.company_inputs(wh, "KO")
    values = slider_state(ko)[0]
    values[0] = 6.0
    first = av.dcf_attribution(ko, values, False, True)[0]
    assert av.keep_rows_still(first, None).layout.transition.duration is None
    values[0] = 6.5
    again = av.dcf_attribution(ko, values, False, True)[0]
    kept = av.keep_rows_still(again, json.loads(first.to_json()))
    assert kept.layout.transition.duration > 0
    values[1] = 30.0
    more = av.dcf_attribution(ko, values, False, True)[0]
    assert av.keep_rows_still(more, json.loads(again.to_json())).layout.transition.duration is None
