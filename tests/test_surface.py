"""3D valuation surfaces: the same numbers as the sensitivity grid and the DCF,
and the price crossings worked out by hand on the toy company of
test_valuation.py."""

from dataclasses import replace

import pytest

from equity_desk import surface as sf
from equity_desk import valuation as val


def toy(growth=0.10, margin=0.20, tax=0.25, reinvest=0.40, rf=0.04, erp=0.06, tg=0.02):
    return val.Assumptions(revenue_growth=growth, operating_margin=margin, tax_rate=tax,
                           reinvestment_rate=reinvest, risk_free=rf, equity_risk_premium=erp,
                           terminal_growth=tg)


TOY_BASE = val.Base(revenue=1000.0, total_debt=300.0, cash=100.0, shares=10.0)


def _cell(s: sf.Surface, x: float, y: float):
    i = min(range(len(s.xs)), key=lambda k: abs(s.xs[k] - x))
    j = min(range(len(s.ys)), key=lambda k: abs(s.ys[k] - y))
    assert s.xs[i] == pytest.approx(x, abs=1e-12) and s.ys[j] == pytest.approx(y, abs=1e-12)
    return s.values[i][j]


def _assert_grid_inside(s: sf.Surface, grid: val.Grid):
    """Every one of the grid's 25 cells is a point of the surface with the same value."""
    for i, r in enumerate(grid.rates):
        for j, g in enumerate(grid.growths):
            assert _cell(s, r, g) == grid.values[i][j]


def test_rate_growth_surface_contains_the_sensitivity_grid_toy():
    a = toy()
    s = sf.rate_growth(TOY_BASE, a)
    # 17 discount rates from 8% to 12% and 13 terminal growths from 0.5% to 3.5%.
    assert len(s.xs) == 17 and s.xs[0] == pytest.approx(0.08) and s.xs[-1] == pytest.approx(0.12)
    assert len(s.ys) == 13 and s.ys[0] == pytest.approx(0.005) and s.ys[-1] == pytest.approx(0.035)
    _assert_grid_inside(s, val.sensitivity(TOY_BASE, a))
    assert s.base_value == pytest.approx(139.75, rel=1e-12)      # the hand-worked toy value
    assert _cell(s, 0.10, 0.02) == s.base_value


def test_rate_growth_surface_contains_the_sensitivity_grid_on_every_full_dcf(wh):
    # Every company in the extract whose filings give every default.
    checked = 0
    for (ticker,) in wh.execute("SELECT ticker FROM raw.companies ORDER BY ticker").fetchall():
        i = val.company_inputs(wh, ticker)
        a = i.assumptions()
        if i.base is None or a is None:
            continue
        s = sf.rate_growth(i.base, a, i.price)
        _assert_grid_inside(s, val.sensitivity(i.base, a))
        assert s.base_value == val.dcf(i.base, a).per_share
        checked += 1
    # 55: Philip Morris and Southern tag no stock-based compensation, but their
    # operating margins already hold the expense, so with the switch on their
    # DCF no longer waits for that slider (48 under the double count); Alphabet,
    # Visa, Mastercard, Comcast and UPS have a cover-page count since their
    # classes are summed (share_classes.py).
    assert checked == 55


def test_empty_cells_where_rate_does_not_exceed_growth():
    # Discount rate 3%, terminal growth 2%: the surface's lowest rate is 1%, and
    # its terminal growths run 0.5%, 0.75%, 1%, ... so the 1% row has a value only
    # in the first two columns.
    s = sf.rate_growth(TOY_BASE, toy(rf=0.01, erp=0.02, tg=0.02))
    row_1 = s.values[0]
    assert s.xs[0] == pytest.approx(0.01)
    assert [v is None for v in row_1] == [False, False] + [True] * 11
    _assert_grid_inside(s, val.sensitivity(TOY_BASE, toy(rf=0.01, erp=0.02, tg=0.02)))


def test_growth_margin_surface_equals_the_dcf_at_each_point():
    a = toy()
    s = sf.growth_margin(TOY_BASE, a)
    # Growth 0% to 20%, margin 10% to 30%, one point apart: 21 x 21.
    assert (len(s.xs), len(s.ys)) == (21, 21)
    assert s.xs[0] == pytest.approx(0.0) and s.ys[0] == pytest.approx(0.10)
    for i, g in enumerate(s.xs):
        for j, m in enumerate(s.ys):
            assert s.values[i][j] == val.dcf(TOY_BASE, replace(a, revenue_growth=g,
                                                               operating_margin=m)).per_share
    assert _cell(s, 0.10, 0.20) == pytest.approx(139.75, rel=1e-12)
    # By hand, growth 0%, margin 20%: FCF = 1000 x 20% x 75% x 60% = 90 every year.
    # Years 1-5: 90 x (1 - 1.1^-5) / 0.1; terminal value 90 x 1.02 / 0.08 = 1147.5
    # discounted five years; less debt 300 plus cash 100, over 10 shares.
    ev = 90 * (1 - 1.1 ** -5) / 0.1 + 1147.5 / 1.1 ** 5
    assert _cell(s, 0.0, 0.20) == pytest.approx((ev - 200) / 10, rel=1e-12)


def test_growth_margin_axes_stay_inside_the_sliders():
    # Growth 22% and margin 65%: the sliders stop at 25% and 70%.
    s = sf.growth_margin(TOY_BASE, toy(growth=0.22, margin=0.65))
    assert s.xs[-1] == pytest.approx(0.25) and len(s.xs) == 14      # 12% .. 25%
    assert s.ys[-1] == pytest.approx(0.70) and len(s.ys) == 16      # 55% .. 70%


def test_implied_terminal_growth_by_hand():
    # At the toy's own value, $139.75, the price implies the base terminal growth, 2%.
    s = sf.rate_growth(TOY_BASE, toy(), price=139.75)
    i = s.xs.index(0.10)
    assert s.implied[i] == pytest.approx(0.02, abs=1e-12)
    # At $200 the equity is 2,000, so the firm must be worth 2,000 + 300 - 100 = 2,200.
    # Years 1-5 are worth 450 today, so the terminal value must be worth 1,750
    # today. The year-5 cash flow is worth 90 today, so
    #   1,750 = 90 x (1 + g) / (0.10 - g)  ->  g = (1,750 x 0.10 - 90) / (1,750 + 90) = 85 / 1,840.
    s = sf.rate_growth(TOY_BASE, toy(), price=200.0)
    assert s.implied[i] == pytest.approx(85 / 1840, rel=1e-12)
    assert val.dcf(TOY_BASE, toy(tg=85 / 1840)).per_share == pytest.approx(200.0, rel=1e-12)
    # A higher discount rate needs a higher terminal growth to reach the same price.
    got = [g for g in s.implied if g is not None]
    assert got == sorted(got) and len(got) == len(s.xs)


def test_implied_terminal_growth_none_when_the_price_is_below_five_years_and_net_debt():
    # $10 a share is equity of 100, a firm worth 300, less than years 1-5 alone (450).
    s = sf.rate_growth(TOY_BASE, toy(), price=10.0)
    assert s.implied[s.xs.index(0.10)] is None


def test_implied_margin_by_hand():
    # Value is proportional to the margin: at 20% the firm is worth 1,597.5, so
    # at 100% it is worth 7,987.5. At $200 the firm must be worth 2,200, so the
    # margin is 2,200 / 7,987.5 = 27.54%.
    a = toy()
    assert sf.implied_margin(TOY_BASE, a, 139.75) == pytest.approx(0.20, rel=1e-12)
    m = sf.implied_margin(TOY_BASE, a, 200.0)
    assert m == pytest.approx(2200 / 7987.5, rel=1e-12)
    assert val.dcf(TOY_BASE, replace(a, operating_margin=m)).per_share == pytest.approx(200.0)
    s = sf.growth_margin(TOY_BASE, a, price=200.0)
    assert s.implied[s.xs.index(0.10)] == pytest.approx(m, rel=1e-12)
    # Faster growth needs a lower margin for the same price.
    assert s.implied == sorted(s.implied, reverse=True)


def test_implied_margin_with_working_capital_is_a_straight_line():
    # toy_wacc (test_valuation.py): growth 4% for ever, WACC 9%, working capital 15%.
    # At a 0% margin the only cash flow is the working capital, -6 in year 1 growing 4%:
    #   EV_0 = -6 / (9% - 4%) = -120.
    # At 100%: FCF_1 = 1040 x 100% x 75% x 75% - 6 = 579, EV_1 = 579 / 5% = 11,580.
    # At $202 a share the firm is worth 2,220 (test_valuation.py); the margin:
    #   (2,220 + 120) / (11,580 + 120) = 2,340 / 11,700 = 20%, the toy's own margin.
    from test_valuation import toy_wacc
    a = toy_wacc()
    assert val.dcf(TOY_BASE, replace(a, operating_margin=0.0)).enterprise_value == pytest.approx(-120.0)
    assert val.dcf(TOY_BASE, replace(a, operating_margin=1.0)).enterprise_value == pytest.approx(11_580.0)
    assert sf.implied_margin(TOY_BASE, a, 202.0) == pytest.approx(0.20, rel=1e-12)
    m = sf.implied_margin(TOY_BASE, a, 300.0)      # (3,000 + 300 - 100 + 120) / 11,700
    assert m == pytest.approx(3_320 / 11_700, rel=1e-12)
    assert val.dcf(TOY_BASE, replace(a, operating_margin=m)).per_share == pytest.approx(300.0, rel=1e-12)


def test_share_of_surface_at_or_above_the_price():
    s = sf.growth_margin(TOY_BASE, toy(), price=139.75)
    cells = s.cells()
    assert s.share_above_price == sum(v >= 139.75 for v in cells) / len(cells)
    assert 0 < s.share_above_price < 1
    assert sf.growth_margin(TOY_BASE, toy()).share_above_price is None


def test_apple_defaults_on_the_extract(wh):
    i = val.company_inputs(wh, "AAPL")
    a = i.assumptions()
    s = sf.rate_growth(i.base, a, i.price)
    assert round(s.base_value, 2) == 122.72 and round(i.price, 2) == 342.01
    # The price lies above every point of the surface: no pair of WACC
    # (8.24% to 12.24%) and terminal growth (1% to 4%) reaches it.
    assert s.share_above_price == 0.0
    # At the base WACC of 10.24% RONIC equals the WACC, so no terminal growth
    # reaches the price.
    assert s.implied[s.xs.index(a.discount_rate)] is None
    # By hand (USD m): the price needs a firm worth 342.01 x 14,532m shares + debt
    # 80,111 - cash 36,305 - current marketable securities 20,417 = 4,993,541
    # (the lease liability is not deducted). Working capital (-6.70% of each extra
    # dollar of revenue) does not depend on the margin, and stock pay (2.98% of
    # revenue) is already inside it, counted once, and the year-6 NOPAT behind the
    # terminal value is proportional to it, so the firm's value is a straight line
    # in the margin: 10,707 at a 0% margin (the cash suppliers finance as revenue
    # grows over the five years) and 5,585,694 at 100%. The margin the price
    # needs is (4,993,541 - 10,707) / (5,585,694 - 10,707) = 89.4%, beyond the
    # 70% top of the margin slider.
    assert (4_993_541 - 10_707) / (5_585_694 - 10_707) == pytest.approx(0.8938, abs=5e-5)
    m = sf.implied_margin(i.base, a, i.price)
    assert round(m, 4) == 0.8938
    assert val.dcf(i.base, replace(a, operating_margin=m)).per_share == pytest.approx(i.price)


def test_unknown_view():
    with pytest.raises(ValueError, match="unknown view"):
        sf.build("price_volume", TOY_BASE, toy())
