"""DCF, sensitivity grid and peer check, on toy companies worked out by hand and
on the committed extract."""

import pytest

from equity_desk import valuation as val


def toy(growth=0.10, margin=0.20, tax=0.25, reinvest=0.40, rf=0.04, erp=0.06, tg=0.02):
    return val.Assumptions(revenue_growth=growth, operating_margin=margin, tax_rate=tax,
                           reinvestment_rate=reinvest, risk_free=rf, equity_risk_premium=erp,
                           terminal_growth=tg)


TOY_BASE = val.Base(revenue=1000.0, total_debt=300.0, cash=100.0, shares=10.0)


def test_toy_company_growing_at_the_discount_rate():
    # Revenue 1000 grows 10% a year and the discount rate is 4% + 6% = 10%, so
    # every year's free cash flow is worth the same today:
    #   year 1: revenue 1100, NOPAT 1100 x 20% x (1 - 25%) = 165, FCF 165 x 60% = 99,
    #           PV 99 / 1.1 = 90; years 2-5 grow 10% and are discounted 10%: PV 90 each.
    #   PV of years 1-5 = 5 x 90 = 450.
    #   FCF year 5 = 99 x 1.1^4 = 144.9459; terminal value = 144.9459 x 1.02 / (10% - 2%)
    #           = 1848.060225; today 1848.060225 / 1.1^5 = 90 x 1.02 / 0.08 = 1147.5.
    #   EV = 450 + 1147.5 = 1597.5; equity = 1597.5 - 300 + 100 = 1397.5; per share 139.75.
    r = val.dcf(TOY_BASE, toy())
    assert [y.fcf for y in r.years] == pytest.approx([99, 108.9, 119.79, 131.769, 144.9459], rel=1e-12)
    assert [y.pv for y in r.years] == pytest.approx([90.0] * 5, rel=1e-12)
    assert r.discount_rate == pytest.approx(0.10)
    assert r.pv_fcf == pytest.approx(450.0, rel=1e-12)
    assert r.terminal_value == pytest.approx(1848.060225, rel=1e-12)
    assert r.pv_terminal == pytest.approx(1147.5, rel=1e-12)
    assert r.enterprise_value == pytest.approx(1597.5, rel=1e-12)
    assert r.equity_value == pytest.approx(1397.5, rel=1e-12)
    assert r.per_share == pytest.approx(139.75, rel=1e-12)
    assert r.terminal_share == pytest.approx(1147.5 / 1597.5, rel=1e-12)


def test_constant_growth_collapses_to_the_gordon_formula():
    # Growth 5% in years 1-5 and 5% forever after is one growing perpetuity:
    # EV = FCF_1 / (r - g) with FCF_1 = 1000 x 1.05 x 20% x 75% x (1 - 0) = 157.5
    # and r = 10%: 157.5 / 0.05 = 3150.
    r = val.dcf(TOY_BASE, toy(growth=0.05, reinvest=0.0, tg=0.05))
    assert r.enterprise_value == pytest.approx(3150.0, rel=1e-12)


def test_no_growth_is_a_flat_perpetuity():
    # No growth at all: FCF = 1000 x 20% x 75% x 50% = 75 every year forever,
    # EV = 75 / 10% = 750, equity = 750 - 300 + 100 = 550, per share 55.
    r = val.dcf(TOY_BASE, toy(growth=0.0, reinvest=0.5, tg=0.0))
    assert r.enterprise_value == pytest.approx(750.0, rel=1e-12)
    assert r.per_share == pytest.approx(55.0, rel=1e-12)


def toy_wacc(growth=0.04, tg=0.04, w=0.15):
    # Cost of equity 4% + 1.2 x 5% = 10%; cost of debt 8% x (1 - 25%) = 6% after tax;
    # WACC = 75% x 10% + 25% x 6% = 7.5% + 1.5% = 9%.
    return val.Assumptions(revenue_growth=growth, operating_margin=0.20, tax_rate=0.25,
                           reinvestment_rate=0.25, risk_free=0.04, equity_risk_premium=0.05,
                           terminal_growth=tg, beta=1.2, cost_of_debt=0.08, debt_weight=0.25,
                           working_capital_rate=w)


def test_toy_wacc_by_hand():
    a = toy_wacc()
    assert a.cost_of_equity == pytest.approx(0.10, abs=1e-15)
    assert a.after_tax_cost_of_debt == pytest.approx(0.06, abs=1e-15)
    assert a.wacc == pytest.approx(0.09, abs=1e-15) and a.discount_rate == a.wacc


def test_toy_firm_with_working_capital_is_a_growing_perpetuity_at_the_wacc():
    # Revenue 1000 grows 4% a year in years 1-5 and 4% for ever after, so the
    # whole firm is one growing perpetuity discounted at the 9% WACC:
    #   year 1: revenue 1040, NOPAT 1040 x 20% x (1 - 25%) = 156,
    #           capex beyond depreciation 156 x 25% = 39,
    #           more working capital 15% x (1040 - 1000) = 6,
    #           FCF = 156 - 39 - 6 = 111.
    #   Every line is a fixed share of revenue or of its increase, so FCF grows 4% a year;
    #   year 6 is NOPAT_5 x 1.04 x 75% - 15% x revenue_5 x 4% = FCF_5 x 1.04.
    #   EV = 111 / (9% - 4%) = 2220; equity = 2220 - 300 + 100 = 2020; per share 202.
    r = val.dcf(TOY_BASE, toy_wacc())
    assert r.discount_rate == pytest.approx(0.09, abs=1e-15)
    y1 = r.years[0]
    assert (y1.revenue, y1.nopat, y1.capital, y1.working_capital, y1.fcf) == pytest.approx(
        (1040, 156, 39, 6, 111), rel=1e-12)
    assert y1.reinvestment == pytest.approx(45, rel=1e-12)
    assert [y.fcf for y in r.years] == pytest.approx([111 * 1.04 ** t for t in range(5)], rel=1e-12)
    assert r.terminal_value == pytest.approx(111 * 1.04 ** 5 / 0.05, rel=1e-12)
    assert r.enterprise_value == pytest.approx(2220.0, rel=1e-12)
    assert r.per_share == pytest.approx(202.0, rel=1e-12)


def test_working_capital_enters_the_terminal_year_at_terminal_growth():
    # No growth in years 1-5, so no working capital: FCF = 1000 x 20% x 75% x 75% = 112.5.
    # Year 6 at 2% terminal growth: NOPAT_5 150 x 1.02 x 75% - 15% x 1000 x 2%
    #   = 114.75 - 3 = 111.75, terminal value 111.75 / (9% - 2%) = 1596.43.
    r = val.dcf(TOY_BASE, toy_wacc(growth=0.0, tg=0.02))
    assert [y.working_capital for y in r.years] == [0.0] * 5
    assert [y.fcf for y in r.years] == pytest.approx([112.5] * 5, rel=1e-12)
    assert r.terminal_cash == pytest.approx(112.5) and r.terminal_wc == pytest.approx(150.0)
    assert r.terminal_value == pytest.approx(111.75 / 0.07, rel=1e-12)
    # A negative share releases cash instead: 112.5 x 1.02 + 3 = 117.75.
    r = val.dcf(TOY_BASE, toy_wacc(growth=0.0, tg=0.02, w=-0.15))
    assert r.terminal_value == pytest.approx(117.75 / 0.07, rel=1e-12)


def test_new_inputs_default_to_the_old_all_equity_beta_one_dcf():
    # beta 1, no debt weight and no working capital: WACC = Treasury + premium.
    a = toy()
    assert (a.beta, a.debt_weight, a.cost_of_debt, a.working_capital_rate) == (1.0, 0.0, 0.0, 0.0)
    assert a.wacc == a.cost_of_equity == pytest.approx(0.10)


def test_wacc_grid_is_centred_on_the_wacc():
    a = toy_wacc(growth=0.05, tg=0.02)
    grid = val.sensitivity(TOY_BASE, a)
    assert grid.rates == pytest.approx([0.08, 0.085, 0.09, 0.095, 0.10])
    assert grid.centre == val.dcf(TOY_BASE, a).per_share
    assert grid.values[0][2] == val.dcf(TOY_BASE, a, discount_rate=0.09 - 0.01).per_share


def test_rate_must_exceed_terminal_growth():
    with pytest.raises(ValueError, match="must be above terminal growth"):
        val.dcf(TOY_BASE, toy(rf=0.01, erp=0.01, tg=0.02))


def test_grid_centre_is_the_base_case_and_moves_the_right_way():
    a = toy()
    grid = val.sensitivity(TOY_BASE, a)
    assert grid.rates == pytest.approx([0.09, 0.095, 0.10, 0.105, 0.11])
    assert grid.growths == pytest.approx([0.01, 0.015, 0.02, 0.025, 0.03])
    assert grid.centre == val.dcf(TOY_BASE, a).per_share == pytest.approx(139.75, rel=1e-12)
    for row in grid.values:                       # higher terminal growth, higher value
        assert row == sorted(row)
    for j in range(len(grid.growths)):            # higher discount rate, lower value
        col = [grid.values[i][j] for i in range(len(grid.rates))]
        assert col == sorted(col, reverse=True)


def test_grid_cell_is_empty_where_rate_does_not_exceed_growth():
    # Discount rate 3%, terminal growth 2%: the 2% rate row meets the 2%, 2.5%
    # and 3% growth columns, and the 2.5% row the 2.5% and 3% columns.
    grid = val.sensitivity(TOY_BASE, toy(rf=0.01, erp=0.02, tg=0.02))
    assert [v is None for v in grid.values[0]] == [False, False, True, True, True]
    assert [v is None for v in grid.values[1]] == [False, False, False, True, True]
    assert grid.centre is not None


def _rows():
    # Three made-up fiscal years (USD), oldest first.
    base = dict(cost_of_revenue=None, gross_profit=None)
    return [
        dict(base, fiscal_year=2022, revenue=800.0, operating_income=100.0, income_tax=20.0,
             pretax_income=100.0, capex=60.0, depreciation=40.0, operating_cash_flow=90.0),
        dict(base, fiscal_year=2023, revenue=900.0, operating_income=120.0, income_tax=30.0,
             pretax_income=120.0, capex=70.0, depreciation=45.0, operating_cash_flow=110.0),
        dict(base, fiscal_year=2024, revenue=1000.0, operating_income=180.0, income_tax=40.0,
             pretax_income=160.0, capex=80.0, depreciation=50.0, operating_cash_flow=150.0,
             revenue_growth=1000 / 900 - 1, revenue_cagr_3y=0.08),
    ]


def test_defaults_from_hand_made_filings():
    d = val.defaults_from_filings(_rows())
    assert d["revenue_growth"].value == 0.08                 # the 3-year CAGR
    # Operating margin over three years: (100 + 120 + 180) / (800 + 900 + 1000) = 400 / 2700.
    assert d["operating_margin"].value == pytest.approx(400 / 2700)
    assert "FY2022-FY2024" in d["operating_margin"].how
    assert d["tax_rate"].value == pytest.approx(0.25)        # 40 / 160, latest year
    # NOPAT: 100 x (1 - 0.2) = 80, 120 x (1 - 0.25) = 90, 180 x (1 - 0.25) = 135, total 305.
    # Capex - depreciation: 20 + 25 + 30 = 75. Reinvestment rate 75 / 305.
    assert d["reinvestment_rate"].value == pytest.approx(75 / 305)
    assert d["equity_risk_premium"].value == 0.05 and d["terminal_growth"].value == 0.025


def test_default_fallbacks_and_missing():
    rows = _rows()
    for r in rows:
        r["depreciation"] = None
    rows[-1].update(revenue_cagr_3y=None, pretax_income=-10.0)
    d = val.defaults_from_filings(rows)
    # No 3-year growth: last year's growth 1000 / 900 - 1 = 11.1%.
    assert d["revenue_growth"].value == pytest.approx(1 / 9)
    assert "three-year history not available" in d["revenue_growth"].how
    # A pre-tax loss gives no effective rate: 21% federal rate.
    assert d["tax_rate"].value == 0.21 and "21%" in d["tax_rate"].how
    # No depreciation: 1 - FCF / NOPAT over the years with a pre-tax profit
    # (2024's loss leaves it out): FCF (90 - 60) + (110 - 70) = 70, NOPAT 80 + 90 = 170.
    assert d["reinvestment_rate"].value == pytest.approx(1 - 70 / 170)
    assert "FY2022-FY2023" in d["reinvestment_rate"].how
    assert d["reinvestment_rate"].how.startswith("depreciation not tagged")
    # Rule 2 already counts working capital, so its own default is 0% and says why.
    assert d["working_capital_rate"].value == 0.0
    assert "already includes working capital" in d["working_capital_rate"].how
    for r in rows:
        r["operating_income"] = None
    d = val.defaults_from_filings(rows)
    assert d["operating_margin"].value is None and d["reinvestment_rate"].value is None
    assert d["operating_margin"].how.startswith("not available")


def test_slider_range_clips_the_default_and_says_so():
    rows = _rows()
    rows[-1]["revenue_cagr_3y"] = 0.40
    d = val.defaults_from_filings(rows)
    assert d["revenue_growth"].value == 0.25 and "40.0% kept within the slider range" in d["revenue_growth"].how


# ---------------------------------------------------------------- committed extract

def test_apple_inputs_from_the_filings(wh):
    i = val.company_inputs(wh, "AAPL")
    # 10-year Treasury par yield on 21 December 2026: 5.02%.
    assert i.risk_free == pytest.approx(0.0502) and i.risk_free_date == "2026-12-21"
    assert i.fiscal_year == 2026
    # FY2026: revenue $478,834m; debt 68,208 long-term + 9,906 term debt due within a year
    # + 1,997 commercial paper = $80,111m; cash $36,305m; cover-page shares 14,532,182,000.
    assert i.base == val.Base(478_834e6, 80_111e6, 36_305e6, 14_532_182_000.0)
    # Operating margin FY2024-FY2026: $414,329m / $1,286,030m = 32.2%.
    assert i.defaults["operating_margin"].value == pytest.approx(414_329 / 1_286_030)
    # Tax FY2026: $27,062m / $159,237m = 17.0%.
    assert i.defaults["tax_rate"].value == pytest.approx(27_062 / 159_237)
    # Depreciation exceeded capex by $5,363m over three years: -1.6%, shown as 0%.
    assert i.defaults["reinvestment_rate"].value == 0.0
    assert "-1.6% kept within the slider range" in i.defaults["reinvestment_rate"].how
    # Working capital FY2024-FY2026: $-86,208m / revenue $1,286,030m = -6.70%:
    # suppliers finance more than Apple's stock and receivables tie up.
    assert i.defaults["working_capital_rate"].value == pytest.approx(-86_208e6 / 1_286_030e6, rel=1e-5)
    # Apple's FY2026 10-K tags no InterestExpense, so the Treasury + 1.5 points fallback.
    assert i.defaults["cost_of_debt"].value == pytest.approx(0.0502 + 0.015)
    assert i.defaults["cost_of_debt"].how.startswith("interest expense not tagged in FY2026")
    # Market weights: debt 80,111 / (80,111 + 14,532,182,000 x $342.01 = 4,970,152m) = 1.59%.
    assert i.defaults["debt_weight"].value == pytest.approx(80_111e6 / (80_111e6 + 14_532_182_000 * i.price))
    assert i.defaults["beta"].how.startswith("60 monthly returns of AAPL on SPY, 2022-01 to 2026-12")
    a = i.assumptions()
    assert a.wacc == pytest.approx((1 - a.debt_weight) * (0.0502 + a.beta * 0.05)
                                   + a.debt_weight * 0.0652 * (1 - 27_062 / 159_237), rel=1e-12)
    grid = val.sensitivity(i.base, a)
    assert grid.centre == val.dcf(i.base, a).per_share


def test_missing_operating_income_gives_no_default_until_the_user_sets_one(wh):
    i = val.company_inputs(wh, "JNJ")       # J&J has no operating income line
    assert i.defaults["operating_margin"].value is None
    assert i.assumptions() is None
    a = i.assumptions({"operating_margin": 0.25, "reinvestment_rate": 0.2})
    assert a is not None and a.operating_margin == 0.25
    assert val.dcf(i.base, a).per_share > 0


def test_financial_companies_are_flagged(wh):
    assert val.company_inputs(wh, "JPM").is_financial
    assert not val.company_inputs(wh, "AAPL").is_financial


def test_peer_check_uses_the_same_industry_group_when_priced(wh):
    # Alphabet (SIC 7370) and Microsoft (7372) share group 73; Microsoft is the
    # only priced company there, so its multiples are the medians.
    i = val.company_inputs(wh, "GOOGL")
    pc = val.peer_check(wh, i)
    assert [p["ticker"] for p in pc.peers] == ["MSFT"] and "same industry group" in pc.basis
    msft = wh.execute("SELECT pe, ev_ebit FROM mart.valuation_snapshot WHERE ticker='MSFT'").fetchone()
    eps = wh.execute("SELECT eps_diluted FROM mart.fundamentals_wide WHERE ticker='GOOGL' "
                     "ORDER BY fiscal_year DESC LIMIT 1").fetchone()[0]
    assert pc.median_pe == msft[0] and pc.value_from_pe == pytest.approx(msft[0] * eps)


def test_peer_check_falls_back_to_all_priced_companies_and_says_so(wh):
    i = val.company_inputs(wh, "AAPL")
    pc = val.peer_check(wh, i)
    assert [p["ticker"] for p in pc.peers] == ["JNJ", "KO", "MSFT", "WMT"]
    assert "not industry peers" in pc.basis
    # Median of four P/Es is the mean of the middle two.
    pes = sorted(p["pe"] for p in pc.peers)
    assert pc.median_pe == pytest.approx((pes[1] + pes[2]) / 2)
    # J&J has no operating income, so no EV/EBIT: median of the other three.
    evs = sorted(p["ev_ebit"] for p in pc.peers if p["ev_ebit"] is not None)
    assert len(evs) == 3 and pc.median_ev_ebit == evs[1]
    b = i.base
    ebit = wh.execute("SELECT operating_income FROM mart.fundamentals_wide WHERE ticker='AAPL' "
                      "AND fiscal_year=2026").fetchone()[0]
    assert pc.value_from_ev_ebit == pytest.approx((evs[1] * ebit - b.total_debt + b.cash) / b.shares)
