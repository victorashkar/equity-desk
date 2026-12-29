"""The reverse DCF: the five-year revenue growth and the operating margin at
which the DCF value per share equals the close, the other assumptions held.

The toy company below has a closed form. With no tax, no reinvestment, no
working capital, no stock pay line, no debt or cash and terminal growth 0:

    FCF_t  = R_0 x m x (1 + g)^t
    PV_t   = R_0 x m x ((1 + g) / (1 + r))^t
    TV     = FCF_5 / r                        (FCF_6 = FCF_5 when g_T = 0)
    PV(TV) = R_0 x m x (1 + g)^5 / (1 + r)^5 / r

At g = r every ratio (1 + g) / (1 + r) is 1, so

    EV = R_0 x m x (5 + 1 / r)

and a close of R_0 x m x (5 + 1 / r) / shares implies growth of exactly r.
With R_0 = 1,000, m = 20%, r = 3% + 1 x 4.73% = 7.73% and 100 shares:
EV = 200 x (5 + 12.936611) = 3,587.322122, a close of $35.873221.
"""

from dataclasses import replace

import pytest

from equity_desk import config
from equity_desk import valuation as val

R0, SHARES = 1_000.0, 100.0
RATE = 0.0773


def toy(growth=0.05, margin=0.20) -> tuple[val.Base, val.Assumptions]:
    base = val.Base(revenue=R0, total_debt=0.0, cash=0.0, shares=SHARES)
    a = val.Assumptions(revenue_growth=growth, operating_margin=margin, tax_rate=0.0,
                        reinvestment_rate=0.0, risk_free=0.03, equity_risk_premium=0.0473,
                        terminal_growth=0.0)
    return base, a


def closed_form_price(margin: float) -> float:
    return R0 * margin * (5 + 1 / RATE) / SHARES


def test_toy_closed_form_by_hand():
    base, a = toy(growth=RATE)
    assert a.discount_rate == pytest.approx(RATE, abs=1e-15)
    assert closed_form_price(0.20) == pytest.approx(35.873221, abs=1e-6)
    assert val.dcf(base, a).per_share == pytest.approx(closed_form_price(0.20), abs=1e-9)


def test_toy_recovers_the_implied_growth_to_1e_6():
    base, a = toy(growth=0.05)               # the slider's growth is not the answer
    im = val.solve_implied(base, a, "revenue_growth", closed_form_price(0.20))
    assert im.solved and im.crossings == 1
    assert abs(im.value - RATE) < 1e-6
    # The bracket is halved until narrower than the tolerance: 1-point scan
    # steps need about log2(0.01 / 1e-10) = 26.6, so 27 halvings.
    assert abs(im.value - RATE) < val.REVERSE_TOLERANCE
    assert im.steps == 27


def test_toy_recovers_the_implied_margin_to_1e_6():
    # At g = r the value is a straight line through zero in the margin:
    # a close of $41.98 implies m = 41.98 x 100 / (1,000 x 17.936611) = 23.405...%.
    base, a = toy(growth=RATE, margin=0.10)
    price = 41.98
    want = price * SHARES / (R0 * (5 + 1 / RATE))
    assert want == pytest.approx(0.234046, abs=1e-6)
    im = val.solve_implied(base, a, "operating_margin", price)
    assert im.solved and abs(im.value - want) < 1e-6


def test_a_close_out_of_reach_has_no_solution_in_range():
    # At +100% growth for five years the toy is worth
    # 200 x (sum of (2 / 1.0773)^t for t = 1..5 + (2 / 1.0773)^5 / 0.0775): far below $10,000.
    base, a = toy()
    im = val.solve_implied(base, a, "revenue_growth", 10_000.0)
    assert not im.solved and im.value is None and im.crossings == 0
    k = 2 / 1.0773
    top = 200 * (sum(k ** t for t in range(1, 6)) + k ** 5 / RATE) / SHARES
    assert im.value_at_high == pytest.approx(top, rel=1e-12)
    assert im.reason == (f"no solution in range: from -50.0% to 100.0% the value runs from "
                         f"${im.value_at_low:,.2f} to ${top:,.2f} a share, always below the close "
                         "of $10,000.00")
    # And from the other side: a close below the value at -50% a year.
    low = val.solve_implied(base, a, "revenue_growth", 0.01)
    assert not low.solved and "always above the close of $0.01" in low.reason
    # Margin cannot exceed 100% of revenue, so a high enough close is out of reach too.
    m = val.solve_implied(base, a, "operating_margin", 10_000.0)
    assert not m.solved and m.reason.startswith("no solution in range: from -100.0% to 100.0%")


def test_no_rate_above_terminal_growth_and_no_close():
    base, a = toy()
    a = replace(a, terminal_growth=0.08)
    im = val.solve_implied(base, a, "revenue_growth", 30.0)
    assert not im.solved and im.reason == "the WACC 7.73% is not above terminal growth 8.00%"
    rv = val.reverse_dcf(base, toy()[1], None)
    assert rv.growth is None and rv.growth_sentence().startswith("Not available: no stored close")


def test_three_year_record_by_hand():
    rows = [{"fiscal_year": 2021, "revenue": 100.0, "operating_income": 50.0},
            {"fiscal_year": 2022, "revenue": 110.0, "operating_income": 11.0},
            {"fiscal_year": 2023, "revenue": 120.0, "operating_income": 18.0},
            {"fiscal_year": 2024, "revenue": 133.1, "operating_income": 13.31,
             "revenue_cagr_3y": 0.10}]
    rec = val.three_year_record(rows)
    # Margin over FY2022-FY2024: (11 + 18 + 13.31) / (110 + 120 + 133.1) = 42.31 / 363.1.
    assert rec.margin == pytest.approx(42.31 / 363.1, abs=1e-15)
    assert rec.growth == 0.10 and rec.growth_how == "revenue growth per year over FY2021-FY2024"
    rows[2]["operating_income"] = None
    assert val.three_year_record(rows).margin is None
    rows[-1]["revenue_cagr_3y"] = None
    assert val.three_year_record(rows).growth is None


def test_sentences_read_as_the_issue_asks():
    base, a = toy(growth=0.05)
    rec = val.Record(0.051, "revenue growth per year over FY2022-FY2025",
                     0.18, "operating income / revenue over FY2023-FY2025")
    rv = val.reverse_dcf(base, a, closed_form_price(0.20), rec)
    assert rv.growth_sentence() == ("The price implies 7.7% revenue growth a year for five years; "
                                    "the company grew 5.1% a year over three years (FY2022-FY2025).")
    assert rv.margin_sentence().endswith("the company earned 18.0% over three years (FY2023-FY2025).")


def _priced_full_defaults(con):
    for t in config.COMPANIES:
        i = val.company_inputs(con, t)
        a = i.assumptions({})
        if i.base is None or a is None or i.price is None or a.discount_rate <= a.terminal_growth:
            continue
        yield t, i, a


def test_every_solved_value_plugged_back_returns_the_close_within_a_cent(wh):
    companies = solved = 0
    for t, i, a in _priced_full_defaults(wh):
        companies += 1
        rv = val.reverse_dcf(i.base, a, i.price, i.record)
        for im in (rv.growth, rv.margin):
            if im.solved:
                solved += 1
                back = val.dcf(i.base, replace(a, **{im.key: im.value})).per_share
                assert abs(back - i.price) < 0.01, (t, im.key, back, i.price)
            else:
                # Out of reach: the value at both ends of the range is on one side of the close.
                assert (im.value_at_low < i.price) == (im.value_at_high < i.price), (t, im.key)
    # On the committed extract: 55 priced companies with every default, 100 of
    # their 110 implied values solved (52 growths, 48 margins).
    assert companies == 55 and solved == 100


def test_coca_cola_record_against_the_mart(wh):
    rev = dict(wh.execute("SELECT fiscal_year, revenue FROM mart.fundamentals_wide "
                          "WHERE ticker = 'KO'").fetchall())
    fy = max(rev)
    i = val.company_inputs(wh, "KO")
    assert i.record.growth == pytest.approx((rev[fy] / rev[fy - 3]) ** (1 / 3) - 1, abs=1e-12)
    rv = val.reverse_dcf(i.base, i.assumptions({}), i.price, i.record)
    assert rv.growth.solved and rv.growth.value > i.record.growth


def _find(component, cid):
    if getattr(component, "id", None) == cid:
        return component
    children = getattr(component, "children", None)
    if children is None:
        return None
    for c in children if isinstance(children, (list, tuple)) else [children]:
        hit = _find(c, cid)
        if hit is not None:
            return hit
    return None


def test_dcf_card_shows_the_reverse_dcf_and_follows_the_sliders(wh):
    from equity_desk.views.dcf import dcf_panel
    i = val.company_inputs(wh, "KO")
    panel = dcf_panel(i, {})
    block = _find(panel, "dcf-reverse")
    assert block is not None
    rv = val.reverse_dcf(i.base, i.assumptions({}), i.price, i.record)
    text = str(block)
    assert rv.growth_sentence() in text and rv.margin_sentence() in text
    assert f"{rv.growth.value * 100:.1f}%" in str(_find(block, "dcf-reverse-table"))
    # A higher margin on the slider leaves less growth for the price to need.
    moved = val.reverse_dcf(i.base, i.assumptions({"operating_margin": 0.30}), i.price, i.record)
    assert moved.growth.value < rv.growth.value
    assert moved.growth_sentence() in str(_find(dcf_panel(i, {"operating_margin": 0.30}),
                                                "dcf-reverse"))


def test_dcf_card_without_a_close_says_why(wh_unpriced):
    from equity_desk.views.dcf import dcf_panel
    i = val.company_inputs(wh_unpriced, "NVDA")
    if i.base is None or i.assumptions({}) is None:
        pytest.skip("NVDA has no full default without its price")
    block = _find(dcf_panel(i, {}), "dcf-reverse")
    assert "Not available: no stored close" in str(block)
