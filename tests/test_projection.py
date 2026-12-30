"""The three statements projected behind the DCF (projection.py).

A toy company is worked by hand below, both projected years line by line, then
again with interest on its cash, other income and buybacks; Apple's first
projected year is worked from its 10-Ks here and Coca-Cola's in
docs/WORKED_EXAMPLE.md, step 13, checked at the end. Every company with a
complete default DCF must balance, link its cash and give the DCF's free cash
flow exactly.
"""

from dataclasses import replace

import pytest

from equity_desk import config
from equity_desk import projection as pj
from equity_desk import valuation as val

M = 1e6

# The toy company, FY2025 (dollars):
#   revenue 1,000, operating income 200, depreciation 50, net income 120,
#   dividends paid 60
#   cash 150, current assets 400, current liabilities 250 (100 of it short-term
#   debt), long-term debt 300, net PP&E 300, equity 500
TOY = {"fiscal_year": 2025, "revenue": 1000.0, "operating_income": 200.0, "depreciation": 50.0,
       "net_income": 120.0, "dividends_paid": 60.0, "cash": 150.0, "current_assets": 400.0,
       "current_liabilities": 250.0, "short_term_debt": 100.0, "long_term_debt": 300.0,
       "ppe_net": 300.0, "equity": 500.0}
TOY_BASE = val.Base(revenue=1000.0, total_debt=400.0, cash=150.0, shares=100.0)
TOY_A = val.Assumptions(revenue_growth=0.10, operating_margin=0.20, tax_rate=0.25,
                        reinvestment_rate=0.20, risk_free=0.04, equity_risk_premium=0.05,
                        terminal_growth=0.02, beta=1.0, cost_of_debt=0.05, debt_weight=0.0,
                        working_capital_rate=0.10, sbc_rate=0.01)


def test_toy_rules_and_year_zero():
    # Rule 1: D&A share = 50 / 1,000 = 5%.   Rule 2: payout = 60 / 120 = 50%.
    # Rule 3: debt to revenue = (300 + 100) / 1,000 = 40%.
    # Working capital = (400 - 150) - (250 - 100) = 250 - 150 = 100.
    # Other net assets = equity 500 + debt 400 - cash 150 - WC 100 - PP&E 300 = 350.
    # Rules 4 to 6 find no line to read here and give 0 (worked further down).
    p = pj.project([TOY], TOY_BASE, TOY_A)
    assert p.available
    d = {x.key: x.value for x in p.drivers}
    assert d == pytest.approx({"depreciation_rate": 0.05, "payout_ratio": 0.5,
                               "debt_to_revenue": 0.4, "other_net_assets": 350.0,
                               "interest_rate": 0, "other_income_rate": 0, "buyback_ratio": 0})
    y0 = p.columns[0]
    assert (y0.filed, y0.label, y0.working_capital, y0.other_net_assets) == (True, "FY2025", 100.0, 350.0)
    # Year 0 balances by construction: 150 + 100 + 300 + 350 = 900 = 400 + 500.
    assert y0.total_assets == y0.total_debt_and_equity == 900.0


def test_toy_first_two_years_worked_by_hand():
    p = pj.project([TOY], TOY_BASE, TOY_A)
    y1, y2 = p.columns[1], p.columns[2]
    # Depreciation is tagged, so the reinvestment rate is capex - depreciation
    # (rule 1) and the 20% margin is already after the 1% stock pay expense:
    # with the switch on stock pay is counted once, inside operating income,
    # and there is no stock pay line.
    # Year 1 (FY2026P)
    #   revenue = 1,000 x 1.10 = 1,100;  operating income = 1,100 x 20% = 220
    #   interest = 5% x opening debt 400 = 20;  pre-tax 200;  tax 25% = 50;  net income 150
    #   NOPAT = 220 x 0.75 = 165;  capex beyond depreciation = 20% x 165 = 33
    #   depreciation = 5% x 1,100 = 55;  capex = 55 + 33 = 88
    #   change in working capital = 10% x (1,100 - 1,000) = 10
    #   operating cash = 150 + 55 - 10 = 195;  investing = -88
    #   debt = 40% x 1,100 = 440, new debt 40;  dividends = 50% x 150 = 75
    #   financing = 40 - 75 = -35;  change in cash = 195 - 88 - 35 = 72
    #   cash = 150 + 72 = 222;  WC = 110;  PP&E = 300 + 88 - 55 = 333;  other 350
    #   assets = 222 + 110 + 333 + 350 = 1,015
    #   equity = 500 + 150 - 75 = 575;  debt + equity = 440 + 575 = 1,015
    #   unlevered FCF = 165 + 55 - 88 - 10 = 122
    #   check: 122 - 20 x (1 - 25%) + 40 - 75 = 72, the change in cash
    #   ROE = 150 / 500 = 30%
    want1 = dict(revenue=1100, operating_income=220, interest=20, pretax_income=200,
                 income_tax=50, net_income=150, nopat=165, net_capex=33, depreciation=55,
                 capex=88, change_wc=10, sbc_addback=0, buyback=0, operating_cash_flow=195,
                 investing_cash_flow=-88, new_debt=40, dividends=75, financing_cash_flow=-35,
                 change_in_cash=72, cash=222, working_capital=110, ppe=333, total_assets=1015,
                 debt=440, equity=575, total_debt_and_equity=1015, unlevered_fcf=122, roe=0.30)
    assert {k: getattr(y1, k) for k in want1} == pytest.approx(want1)
    # Year 2 (FY2027P)
    #   revenue 1,210;  operating income 242;  interest 5% x 440 = 22;  pre-tax 220;
    #   tax 55;  net income 165;  NOPAT 181.5;  capex beyond depreciation 36.3;
    #   depreciation 60.5;  capex 96.8;  change in WC 11
    #   debt 484, new debt 44;  dividends 82.5;  operating cash 165 + 60.5 - 11 = 214.5
    #   financing 44 - 82.5 = -38.5;  change in cash 214.5 - 96.8 - 38.5 = 79.2
    #   cash 301.2;  WC 121;  PP&E 369.3;  assets 301.2 + 121 + 369.3 + 350 = 1,141.5
    #   equity 575 + 165 - 82.5 = 657.5;  debt + equity 484 + 657.5 = 1,141.5
    #   unlevered FCF 181.5 - 36.3 - 11 = 134.2;  ROE 165 / 575 = 28.70%
    want2 = dict(revenue=1210, interest=22, net_income=165, capex=96.8, change_in_cash=79.2,
                 cash=301.2, ppe=369.3, total_assets=1141.5, equity=657.5,
                 unlevered_fcf=134.2, roe=165 / 575)
    assert {k: getattr(y2, k) for k in want2} == pytest.approx(want2)


def test_toy_switch_off_adds_stock_pay_back_and_rule_2_buys_it_back():
    # Switch off: the 1% x 1,100 = 11 of stock pay expense inside operating
    # income is added back as non-cash. Year 1: operating cash 195 + 11 = 206,
    # change in cash 72 + 11 = 83, cash 233; equity 575 + 11 (the shares given
    # to staff) = 586; assets 233 + 110 + 333 + 350 = 1,026 = 440 + 586.
    # Unlevered FCF 122 + 11 = 133, the DCF's with stock pay added back.
    off = pj.project([TOY], TOY_BASE, replace(TOY_A, count_sbc=False))
    y1 = off.columns[1]
    want = dict(sbc_addback=11, buyback=0, operating_cash_flow=206, change_in_cash=83, cash=233,
                equity=586, total_assets=1026, unlevered_fcf=133, stock_pay=-11)
    assert {k: getattr(y1, k) for k in want} == pytest.approx(want)
    assert off.balances and off.fcf_matches_dcf
    # Rule 2 (reinvestment from reported free cash flow, which adds stock pay
    # back), switch on: the 11 is bought back in financing. Financing
    # 40 - 75 - 11 = -46, change in cash 195 - 88 - 46 = 61, cash 211; equity
    # 575 - 11 = 564; assets 211 + 110 + 333 + 350 = 1,004 = 440 + 564;
    # unlevered FCF 122 - 11 = 111.
    r2 = pj.project([TOY], TOY_BASE, replace(TOY_A, sbc_in_margin=False))
    y1 = r2.columns[1]
    want = dict(sbc_addback=0, buyback=11, financing_cash_flow=-46, change_in_cash=61, cash=211,
                equity=564, total_assets=1004, unlevered_fcf=111, stock_pay=11)
    assert {k: getattr(y1, k) for k in want} == pytest.approx(want)
    assert r2.balances and r2.fcf_matches_dcf


def test_toy_links_and_matches_the_dcf_exactly():
    p = pj.project([TOY], TOY_BASE, TOY_A)
    r = val.dcf(TOY_BASE, TOY_A)
    assert [c.label for c in p.columns] == ["FY2025", "FY2026P", "FY2027P", "FY2028P",
                                            "FY2029P", "FY2030P"]
    assert [c.unlevered_fcf for c in p.projected] == [y.fcf for y in r.years]   # exactly
    assert p.balances and p.cash_links and p.fcf_matches_dcf
    for c in p.projected:
        # Unlevered FCF from the statement lines, and the bridge to the change in cash.
        assert c.nopat + c.depreciation + c.sbc_addback - c.capex - c.change_wc - c.buyback == \
            pytest.approx(c.unlevered_fcf, abs=1e-9)
        assert c.unlevered_fcf + (c.interest_income + c.other_income - c.interest) \
            * (1 - TOY_A.tax_rate) + c.new_debt - c.dividends - c.repurchases \
            - c.change_in_cash == pytest.approx(0, abs=1e-9)
        assert c.operating_cash_flow + c.investing_cash_flow + c.financing_cash_flow == \
            pytest.approx(c.change_in_cash)


def test_switch_on_projects_no_stock_pay_line_and_a_loss_year_pays_no_dividend():
    on = pj.project([TOY], TOY_BASE, TOY_A)
    assert all(c.buyback == 0 and c.sbc_addback == 0 for c in on.projected)
    assert on.balances and on.fcf_matches_dcf
    # A -5% margin: operating income -55, interest 20, pre-tax -75, a tax credit
    # of 18.75, net income -56.25; no dividend, and the books still balance.
    loss = pj.project([TOY], TOY_BASE, replace(TOY_A, operating_margin=-0.05))
    y1 = loss.columns[1]
    assert (y1.income_tax, y1.net_income, y1.dividends) == pytest.approx((-18.75, -56.25, 0.0))
    assert loss.balances and loss.fcf_matches_dcf


def test_missing_lines_are_said_not_filled():
    # No depreciation: capex and depreciation are not split, PP&E still moves
    # by the DCF's capex beyond depreciation (33 in year 1).
    no_dep = pj.project([{**TOY, "depreciation": None}], TOY_BASE, TOY_A)
    assert not no_dep.depreciation_split
    y1 = no_dep.columns[1]
    assert (y1.depreciation, y1.capex, y1.operating_cash_flow, y1.investing_cash_flow) == (None,) * 4
    assert y1.ppe == pytest.approx(333) and no_dep.balances
    assert "not tagged" in no_dep.drivers[0].how
    # No dividends tagged: payout 0, and the reason given.
    no_div = pj.project([{**TOY, "dividends_paid": None}], TOY_BASE, TOY_A)
    assert no_div.drivers[1].value == 0.0 and "no dividends paid are tagged" in no_div.drivers[1].how
    # Net income not tagged: derived from pre-tax income - tax for the payout.
    derived = pj.payout_rule([{**TOY, "net_income": None, "pretax_income": 160.0, "income_tax": 40.0}])
    assert derived.value == pytest.approx(0.5) and "not tagged" in derived.how
    # Net PP&E not tagged: year 0 shows none, other net assets hold it, and the
    # line shows only the capex beyond depreciation added since.
    no_ppe = pj.project([{**TOY, "ppe_net": None}], TOY_BASE, TOY_A)
    assert not no_ppe.ppe_tagged and no_ppe.columns[0].ppe is None
    assert no_ppe.drivers[3].value == 650.0 and no_ppe.columns[1].ppe == pytest.approx(33)
    assert no_ppe.balances
    # No equity line: the balance sheet cannot start.
    assert not pj.project([{**TOY, "equity": None}], TOY_BASE, TOY_A).available
    assert not pj.project([TOY], TOY_BASE, None).available


def test_every_company_with_a_default_dcf_balances_and_matches_its_dcf(wh):
    done, years, worst = [], 0, 0.0
    for t in config.COMPANIES:
        i = val.company_inputs(wh, t)
        # Philip Morris and Southern tag no stock pay but need no share: the
        # margin already holds it with the switch on.
        if i.missing_base or i.missing_assumptions() or i.assumptions() is None:
            continue
        p = pj.company_projection(wh, t, i)
        assert p.available, t
        r = val.dcf(i.base, i.assumptions())
        assert [c.unlevered_fcf for c in p.projected] == [y.fcf for y in r.years], t
        for c in p.projected:
            assert abs(c.balance_gap) <= 1.0, (t, c.label, c.balance_gap)      # $1, far inside $0.5m
            assert c.eps is not None and c.value_per_share is not None, t
        assert p.cash_links, t
        done.append(t)
        years += len(p.projected)
        worst = max(worst, max(abs(c.balance_gap) for c in p.projected))
    assert len(done) == 55 and {"PM", "SO"} <= set(done)
    assert years == 275 and worst < 0.001   # HOW_IT_WORKS: 275 company-years


# ------------------------------------------------------------ interest on cash, other income, buybacks
#
# The toy company again, with the lines rules 4 to 6 read (issue 178):
#   FY2024: cash 130, short-term investments 20
#   FY2025: cash 150, short-term investments 50 (inside the 400 of current
#           assets), interest income 7, interest expense 20, income before tax
#           197, shares bought back 48; the share closes at $20
RICH = {**TOY, "short_term_investments": 50.0, "interest_income": 7.0, "interest_expense": 20.0,
        "pretax_income": 197.0, "income_tax": 49.25, "buybacks": 48.0, "eps_diluted": 1.18}
BEFORE = {"fiscal_year": 2024, "cash": 130.0, "short_term_investments": 20.0}
RICH_BASE = replace(TOY_BASE, short_term_investments=50.0)
TERMS = pj.Terms(bill_yield=0.03, bill_date="2026-12-01", price=20.0, price_date="2026-12-01")


def rich(a=TOY_A, terms=TERMS, **changes) -> pj.Projection:
    return pj.project([BEFORE, {**RICH, **changes}], RICH_BASE, a, terms)


def test_toy_interest_other_income_and_buyback_rules():
    # Rule 4: 7 / average of (130 + 20) and (150 + 50) = 7 / 175 = 4%.
    # Rule 5: (197 - 200 + 20 - 7) / 1,000 = 10 / 1,000 = 1%.
    # Rule 6: 48 / 120 = 40%.
    p = rich()
    assert p.driver("interest_rate").value == pytest.approx(0.04)
    assert p.driver("other_income_rate").value == pytest.approx(0.01)
    assert p.driver("buyback_ratio").value == pytest.approx(0.40)
    y0 = p.columns[0]
    # The filed year foots: 200 + 7 - 20 + 10 = 197.
    assert y0.operating_income + y0.interest_income - y0.interest + y0.other_income == y0.pretax_income
    assert (y0.repurchases, y0.buyback, y0.shares, y0.eps, y0.price) == (48.0, None, 100.0, 1.18, 20.0)
    assert y0.value_per_share == val.dcf(RICH_BASE, TOY_A).per_share


def test_toy_first_year_with_interest_buybacks_and_per_share_by_hand():
    # Year 1. Operating income 220, interest on debt 20, as before.
    #   interest income = 4% x (150 + 50) = 8;  other income = 1% x 1,100 = 11
    #   pre-tax = 220 + 8 - 20 + 11 = 219;  tax 54.75;  net income 164.25
    #   dividends = 50% x 164.25 = 82.125
    #   buybacks = 40% x 164.25 = 65.7, of which 1% x 1,100 = 11 covers the
    #   stock pay the margin already charges: 54.7 more cash
    #   financing = 40 - 82.125 - 54.7 = -96.825
    #   operating cash = 164.25 + 55 - 10 = 209.25;  capex 88
    #   change in cash = 209.25 - 88 - 96.825 = 24.425;  cash 174.425
    #   assets = 174.425 + 110 + 333 + 350 = 967.425
    #   equity = 500 + 164.25 - 82.125 - 54.7 = 527.425;  + debt 440 = 967.425
    #   dividend a share = 82.125 / 100 = 0.82125
    #   price = 20 x 1.09 - 0.82125 = 20.97875   (cost of equity 4% + 1 x 5%)
    #   shares = 100 - 54.7 / 20.97875 = 97.39260
    #   EPS = 164.25 / ((100 + 97.39260) / 2) = 1.66420
    #   free cash flow 122, the DCF's, as without the new lines
    p = rich()
    y1 = p.columns[1]
    want = dict(interest_income=8, interest=20, other_income=11, pretax_income=219, income_tax=54.75,
                net_income=164.25, dividends=82.125, buyback=0, repurchases=54.7,
                financing_cash_flow=-96.825, operating_cash_flow=209.25, change_in_cash=24.425,
                cash=174.425, equity=527.425, total_assets=967.425, dividend_per_share=0.82125,
                price=20.97875, unlevered_fcf=122)
    assert {k: getattr(y1, k) for k in want} == pytest.approx(want)
    assert y1.shares == pytest.approx(97.39260, abs=5e-6) and y1.eps == pytest.approx(1.66420, abs=5e-6)
    # Value: enterprise value grows at the 9% WACC and pays out the 122; less
    # debt 440, plus cash 174.425 and investments 50.
    ev0 = val.dcf(RICH_BASE, TOY_A).enterprise_value
    assert y1.enterprise_value == pytest.approx(ev0 * 1.09 - 122)
    assert y1.value_per_share == pytest.approx((ev0 * 1.09 - 122 - 440 + 224.425) / y1.shares)
    # Year 2 earns on what year 1 closed with: 4% x (174.425 + 50) = 8.977.
    assert p.columns[2].interest_income == pytest.approx(8.977)
    assert p.balances and p.cash_links and p.fcf_matches_dcf


def test_toy_free_cash_flow_does_not_move_with_the_new_lines():
    plain = pj.project([TOY], TOY_BASE, TOY_A)
    for p in (rich(), rich(terms=replace(TERMS, other_income=False)), rich(buybacks=480.0)):
        assert [c.unlevered_fcf for c in p.projected] == [c.unlevered_fcf for c in plain.projected]
        assert p.balances and p.cash_links and p.fcf_matches_dcf


def test_toy_other_income_switch_holds_it_at_zero():
    # Year 1 without the 11: pre-tax 208, net income 156.
    off = rich(terms=replace(TERMS, other_income=False))
    assert [c.other_income for c in off.projected] == [0.0] * 5
    assert off.columns[1].net_income == pytest.approx(156)
    assert off.columns[0].other_income == 10.0                 # the filed year stays as filed
    assert "switch is off; the filings give 1.00%" in off.driver("other_income_rate").how


def test_toy_stock_pay_switch_moves_the_line_but_not_the_count_or_the_cash():
    # Switch off: 11 of stock pay added back and 11 of new shares to staff;
    # the whole 65.7 is spent. Cash 24.425 + 11 - 11 and the count
    # 100 - 65.7 / p + 11 / p = 100 - 54.7 / p are the same as with it on.
    on, off = rich().columns[1], rich(a=replace(TOY_A, count_sbc=False)).columns[1]
    assert off.repurchases == pytest.approx(65.7) and off.sbc_addback == pytest.approx(11)
    for k in ("cash", "equity", "price", "shares", "eps"):
        assert getattr(off, k) == pytest.approx(getattr(on, k)), k
    # Where the stock pay is more than the buybacks, the count is flat with
    # the switch on and rises with it off.
    small = dict(buybacks=0.0)
    assert rich(**small).columns[1].shares == 100.0
    y1 = rich(a=replace(TOY_A, count_sbc=False), **small).columns[1]
    assert y1.shares == pytest.approx(100 + 11 / y1.price)


def test_toy_buybacks_stop_at_the_cash_there_is():
    # 480 / 120 = 400% of net income: 657 - 11 = 646 asked for, against opening
    # cash 150 + 164.25 - 33 - 10 + 40 - 82.125 = 229.125.
    y1 = rich(buybacks=480.0).columns[1]
    assert y1.repurchases == pytest.approx(229.125) and y1.cash == pytest.approx(0)
    assert y1.cash_limited and not rich().columns[1].cash_limited
    # A loss year buys back nothing.
    loss = rich(a=replace(TOY_A, operating_margin=-0.05)).columns[1]
    assert loss.net_income < 0 and loss.repurchases == 0


def test_toy_rules_say_why_when_a_line_is_missing():
    # No interest income: the bill yield, and no other income, since what is
    # left after interest is not known.
    p = rich(interest_income=None)
    assert p.driver("interest_rate").value == 0.03
    assert "not tagged in FY2024-FY2025, so the 3-month Treasury bill yield of 2026-12-01" in \
        p.driver("interest_rate").how
    assert p.driver("other_income_rate").value == 0.0 and p.columns[0].other_income is None
    # Short-term investments tagged at one end only: that year gives no rate.
    assert rich(short_term_investments=None).driver("interest_rate").value == 0.03
    # A median, not a mean: rates of 4%, 6% and 65% give 6%.
    years = [{"fiscal_year": y, "cash": 100.0, "interest_income": i}
             for y, i in ((2022, None), (2023, 4.0), (2024, 65.0), (2025, 6.0))]
    assert pj.interest_rate_rule(years, years[1:], TERMS).value == pytest.approx(0.06)
    # An insurer's investment income is in revenue: no interest line, and
    # nothing taken out of the rest: 197 - 200 + 20 = 17, 1.7% of revenue.
    p = rich(terms=replace(TERMS, income_in_revenue=True))
    assert p.driver("interest_rate").value == 0.0
    assert p.driver("other_income_rate").value == pytest.approx(0.017)
    # Interest expense tagged as a negative number counts by its size.
    assert rich(interest_expense=-20.0).driver("other_income_rate").value == pytest.approx(0.01)
    # Net income above a taxed income before tax: that tag is a part of it.
    assert rich(net_income=250.0).columns[0].other_income is None
    # No repurchases tagged; no close, so no per-share lines.
    assert rich(buybacks=None).driver("buyback_ratio").value == 0.0
    y1 = rich(terms=pj.Terms()).columns[1]
    assert (y1.shares, y1.eps, y1.price, y1.value_per_share) == (None,) * 4


def test_apple_first_projected_year_worked_by_hand(wh):
    """Apple's FY2027 from its FY2024 to FY2026 10-Ks, in US$ millions."""
    rows = {r["fiscal_year"]: r for r in pj.company_rows(wh, "AAPL")}
    filed = {   # net income, dividends paid, shares repurchased
        2024: (93_736, 15_234, 94_949), 2025: (112_010, 15_421, 90_711), 2026: (132_175, 15_721, 86_390)}
    for y, (ni, div, bb) in filed.items():
        r = rows[y]
        assert (r["net_income"], r["dividends_paid"], r["buybacks"]) == (ni * M, div * M, bb * M)
        assert r["interest_income"] is None and r["interest_expense"] is None
    r = rows[2026]
    assert [r[k] / M for k in ("revenue", "cash", "short_term_investments", "short_term_debt",
                               "long_term_debt", "equity")] == [478_834, 36_305, 20_417, 11_903,
                                                                68_208, 112_093]
    # Apple stopped tagging interest income after FY2023, so its cash earns the
    # 3-month Treasury bill: 4.45% on 21 December 2026. With no interest
    # expense tagged either, other income is not known and is 0.
    #   buyback share = (94,949 + 90,711 + 86,390) / (93,736 + 112,010 + 132,175)
    #                 = 272,050 / 337,921 = 80.507%;  payout 46,376 / 337,921 = 13.724%
    #   revenue            478,834 x 1.0770133                      = 515,710.6
    #   operating income   515,710.6 x 32.21768%                    = 166,150.0
    #   interest income    4.45% x (36,305 + 20,417 = 56,722)       =   2,524.1
    #   interest           6.52% x (11,903 + 68,208 = 80,111)       =   5,223.2
    #   income before tax  166,150.0 + 2,524.1 - 5,223.2            = 163,450.9
    #   income tax         16.99479%                                =  27,778.1
    #   net income                                                  = 135,672.7
    #   dividends          13.72392% x 135,672.7                    =  18,619.6
    #   buybacks           80.50698% x 135,672.7 = 109,226.0, less stock pay
    #                      2.981268% x 515,710.6 = 15,374.7         =  93,851.3
    #   working capital    -6.703421% x (515,710.6 - 478,834)       =  -2,472.0
    #   new debt           16.73043% x 515,710.6 - 80,111           =   6,169.6
    #   change in cash     135,672.7 + 2,472.0 + 6,169.6 - 18,619.6 - 93,851.3 = 31,843.4
    #                      (capex equals depreciation: the reinvestment rate is 0%)
    #   cash               36,305 + 31,843.4                        =  68,148.4
    #   equity             112,093 + 135,672.7 - 18,619.6 - 93,851.3 = 135,294.8
    p = pj.company_projection(wh, "AAPL")
    y1 = p.columns[1]
    want = dict(revenue=515_710.6, operating_income=166_150.0, interest_income=2_524.1,
                interest=5_223.2, other_income=0, pretax_income=163_450.9, income_tax=27_778.1,
                net_income=135_672.7, dividends=18_619.6, repurchases=93_851.3, change_wc=-2_472.0,
                new_debt=6_169.6, change_in_cash=31_843.4, cash=68_148.4, equity=135_294.8)
    assert {k: getattr(y1, k) / M for k in want} == pytest.approx(want, abs=0.06)
    #   dividend a share   18,619.6 / 14,532.182                    = $1.2813
    #   price              342.01 x 1.1031750 - 1.2813              = $376.02
    #   shares             14,532.182 - 93,851.3 / 376.02           = 14,282.6m
    #   EPS                135,672.7 / 14,407.4 (the average)       = $9.42, from $8.98 filed
    assert (round(y1.dividend_per_share, 4), round(y1.price, 2), round(y1.shares / M, 1),
            round(y1.eps, 2), p.columns[0].eps) == (1.2813, 376.02, 14_282.6, 9.42, 8.98)
    #   enterprise value   2,126,687.9 x 1.1023968 - 140,385.1      = 2,204,068.8
    #   equity value       2,204,068.8 - 86,280.6 + 68,148.4 + 20,417 = 2,206,353.6
    #   value per share    / 14,282.6                               = $154.48, from $144.73
    assert y1.equity_value / M == pytest.approx(2_206_353.6, abs=0.5)
    assert (round(y1.value_per_share, 2), round(p.columns[0].value_per_share, 2)) == (154.48, 144.73)


def test_alphabet_and_the_insurers_read_their_own_lines(wh):
    # Alphabet FY2025: 4,337 / average of (23,466 + 72,191) and (30,708 +
    # 96,135) = 4,337 / 111,250 = 3.90%; over cash alone it would be 16%.
    d = pj.company_projection(wh, "GOOGL").driver("interest_rate")
    assert "FY2025 $4,337m / $111,250m = 3.90%" in d.how and d.value == pytest.approx(0.039, abs=5e-4)
    for t in pj.INCOME_IN_REVENUE:
        p = pj.company_projection(wh, t)
        assert p.driver("interest_rate").value == 0 and "in revenue" in p.driver("interest_rate").how
        assert all(c.interest_income == 0 for c in p.projected)
    # The bill yield is the last 3-month yield of the Treasury's own file.
    import csv
    path = config.EXTRACT_DIR / "treasury"
    last = max((r for f in path.glob("*2026*.csv") for r in csv.DictReader(f.open())),
               key=lambda r: r["Date"][6:] + r["Date"][:5])
    i = val.company_inputs(wh, "AAPL")
    assert i.bill_yield == pytest.approx(float(last["3 Mo"]) / 100) and i.bill_date == "2026-12-21"


def test_enterprise_value_rolls_to_the_terminal_value_and_sliders_never_break_the_count(wh):
    for t in ("AAPL", "KO", "CVS", "MCK"):
        i, rows = val.company_inputs(wh, t), pj.company_rows(wh, t)
        for ov in ({}, {val.MID_YEAR: True}, {"operating_margin": 0.60}, {"operating_margin": -0.10}):
            p, r = pj.for_inputs(i, rows, ov), val.dcf(i.base, i.assumptions(ov))
            half = 0.5 if ov.get(val.MID_YEAR) else 0
            # After year 5 only the terminal value is left.
            assert p.columns[5].enterprise_value == pytest.approx(
                r.terminal_value * (1 + r.discount_rate) ** half, rel=1e-9)
            assert p.balances and p.cash_links and p.fcf_matches_dcf
            assert all(c.shares is None or (c.shares > 0 and c.price > 0) for c in p.projected)
    # McKesson at a 60% margin earns more a year than its market value: the
    # per-share lines stop, the statements go on.
    assert pj.for_inputs(i, rows, {"operating_margin": 0.60}).columns[5].shares is None


def test_card_shows_the_new_lines_their_sources_and_the_switch(wh):
    from equity_desk.views.projection import projection_outputs
    inputs, rows = val.company_inputs(wh, "KO"), pj.company_rows(wh, "KO")
    text = _text(projection_outputs(inputs, rows, {})[0])
    for part in ("Interest income on opening cash", "Other non-operating income",
                 "Shares bought back (beyond stock pay)", "Earnings per share $3.04 $2.87",
                 "median of 3 years of interest income / average cash and short-term investments",
                 "share repurchases $4,830m / net income $34,452m, FY2023-FY2025",
                 "a circular reference", "not a forecast"):
        assert part in text, part
    off = _text(projection_outputs(inputs, rows, {val.OTHER_INCOME: False})[0])
    assert "the switch is off; the filings give 6.48%" in off
    # Philip Morris's 14.8% is flagged: the income also comes from elsewhere.
    pm = _text(projection_outputs(val.company_inputs(wh, "PM"), pj.company_rows(wh, "PM"), {})[0])
    assert "more than twice the Treasury bill yield" in pm and "more than twice" not in text
    # Lowe's runs out of cash to buy back shares with; Duke Energy's cash turns negative.
    low = _text(projection_outputs(val.company_inputs(wh, "LOW"), pj.company_rows(wh, "LOW"), {})[0])
    assert "Buybacks are cut" in low
    duk = _text(projection_outputs(val.company_inputs(wh, "DUK"), pj.company_rows(wh, "DUK"), {})[0])
    assert "Cash turns negative" in duk


# ------------------------------------------------------------ the Projection card
def _text(component) -> str:
    """Every string inside a Dash component tree."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return str(component)
    if isinstance(component, (list, tuple)):
        return " ".join(t for t in (_text(c) for c in component) if t)
    return _text(getattr(component, "children", None))


def test_card_shows_the_filed_year_beside_five_projected_years_with_sources(wh):
    from equity_desk.views.projection import projection_outputs
    inputs = val.company_inputs(wh, "KO")
    body, fig = projection_outputs(inputs, pj.company_rows(wh, "KO"), {}, dark=True)
    text = _text(body)
    assert "FY2025 filed" in text and "FY2030P projected" in text
    assert "equals the DCF's free cash flow exactly in all five years" in text
    # Each assumption names its source: the DCF slider's default rule or a projection rule.
    assert "DCF slider; default: operating income" in text
    assert "dividends paid $25,090m / net income $34,452m, FY2023-FY2025" in text
    assert "depreciation and amortisation $3,253m / revenue $140,756m, FY2023-FY2025" in text
    # Coca-Cola tags depreciation, so stock pay is counted once inside operating
    # income: no separate line, and the note says so; the double count is gone.
    assert "Stock pay is a cost counted once, inside operating income" in text
    assert "second time" not in text
    assert "not a separate line: the operating margin is already after the stock pay" in text
    # Switch off: the expense is added back in operating cash flow.
    off, _ = projection_outputs(inputs, pj.company_rows(wh, "KO"), {val.COUNT_SBC: False})
    assert "Stock pay added back: the switch is off" in _text(off)
    assert [t.name for t in fig.data] == ["Cash", "Debt", "Shareholders' equity"]
    assert list(fig.data[0].x) == ["FY2025", "FY2026P", "FY2027P", "FY2028P", "FY2029P", "FY2030P"]
    assert fig.data[0].y[0] == pytest.approx(10_270)       # $10,270m cash, FY2025 10-K
    # A slider move reaches the card: a 10% margin lowers every projected year's cash.
    _, low = projection_outputs(inputs, pj.company_rows(wh, "KO"), {"operating_margin": 0.10})
    assert all(a < b for a, b in zip(low.data[0].y[1:], fig.data[0].y[1:]))


def test_card_says_why_when_there_is_no_projection(wh):
    from equity_desk.views.projection import projection_outputs
    # Johnson & Johnson does not tag operating income, so its DCF waits for a margin.
    body, fig = projection_outputs(val.company_inputs(wh, "JNJ"), pj.company_rows(wh, "JNJ"), {})
    assert "Projection not available: the DCF has no value yet" in _text(body) and fig.data == ()
    body, _ = projection_outputs(val.company_inputs(wh, "JPM"), pj.company_rows(wh, "JPM"), {})
    assert "residual income card" in _text(body)


def test_card_is_in_the_company_view_under_the_dcf(wh):
    from equity_desk.app import create_app
    app = create_app(wh, llm=None)
    assert any("projection-result.children" in k and "projection-chart.figure" in k
               for k in app.callback_map)


# ------------------------------------------------------------ docs/WORKED_EXAMPLE.md, step 13
def test_worked_example_step_13_is_the_apps_first_projected_year(wh):
    """Every figure step 13 prints for Coca-Cola's FY2026 column is the app's,
    rounded to the US$ million as printed, and its inputs are the stored facts."""
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "WORKED_EXAMPLE.md").read_text()
    step = doc[doc.index("## Step 13."):doc.index("## Where to see")]
    rows = {r["fiscal_year"]: r for r in pj.company_rows(wh, "KO")}
    for fy, ni, div in ((2023, 10_714, 7_952), (2024, 10_631, 8_359), (2025, 13_107, 8_779)):
        assert (rows[fy]["net_income"], rows[fy]["dividends_paid"]) == (ni * M, div * M)
    assert rows[2025]["ppe_net"] == 9_613 * M
    p = pj.company_projection(wh, "KO")
    d = {x.key: x.value for x in p.drivers}
    assert (round(d["depreciation_rate"] * 100, 2), round(d["payout_ratio"] * 100, 2),
            round(d["debt_to_revenue"] * 100, 2), d["other_net_assets"]) == (2.31, 72.83, 94.89, 54_912 * M)
    # Rules 4 to 6, worked from the filed lines: interest over the average of
    # opening and closing cash and short-term investments, the middle of three
    # years; what is left below operating income; repurchases over net income.
    liquid = {2022: 9_519 + 1_043, 2023: 9_366 + 2_997, 2024: 10_828 + 2_020, 2025: 10_270 + 3_602}
    lines = {   # interest income, income before tax, operating income, interest expense, repurchases
        2023: (907, 12_952, 11_311, 1_527, 2_289), 2024: (988, 13_086, 9_992, 1_656, 1_795),
        2025: (786, 15_998, 13_762, 1_654, 746)}
    for fy, want in lines.items():
        assert tuple(rows[fy][k] / M for k in ("interest_income", "pretax_income", "operating_income",
                                               "interest_expense", "buybacks")) == want
    for fy, want in liquid.items():
        assert (rows[fy]["cash"] + rows[fy]["short_term_investments"]) / M == want
    rates = sorted(v[0] / ((liquid[fy - 1] + liquid[fy]) / 2) for fy, v in lines.items())
    assert [round(x * 100, 2) for x in rates] == [5.88, 7.84, 7.91]
    assert d["interest_rate"] == pytest.approx(rates[1], rel=1e-12)
    assert d["other_income_rate"] == pytest.approx((2_261 + 3_762 + 3_104) / 140_756, rel=1e-12)
    assert d["buyback_ratio"] == pytest.approx(4_830 / 34_452, rel=1e-12)
    for text in ("7.91%", "7.84%", "5.88%", "9,127 / 140,756", "6.48%", "14.02%"):
        assert text in step, text
    y0, y1 = p.columns[0], p.columns[1]
    assert y0.working_capital == 2_866 * M
    printed = {
        "revenue": "49,710", "operating_income": "12,384", "interest_income": "1,087",
        "interest": "1,672", "other_income": "3,223",
        "pretax_income": "15,022", "income_tax": "2,687", "net_income": "12,336",
        "depreciation": "1,149", "capex": "2,129", "operating_cash_flow": "13,544",
        "new_debt": "1,678", "dividends": "8,984", "repurchases": "1,440",
        "financing_cash_flow": "-8,746", "change_in_cash": "2,669", "cash": "12,939",
        "working_capital": "2,806", "ppe": "10,594", "total_assets": "81,251", "debt": "47,170",
        "equity": "34,081", "total_debt_and_equity": "81,251", "nopat": "10,169",
        "unlevered_fcf": "9,248", "enterprise_value": "292,243", "equity_value": "259,509"}
    for attr, text in printed.items():
        assert f"{getattr(y1, attr) / M:,.0f}" == text, attr
        assert text in step, attr
    assert round(y1.change_wc / M) == -60 and round(y1.roe * 100, 1) == 38.3 and "38.3%" in step
    # Stock pay is counted once inside operating income: no line with the
    # switch on; with it off 0.58% x 49,710 = 289 is added back.
    assert y1.buyback == 0 and y1.sbc_addback == 0
    off = pj.company_projection(wh, "KO", overrides={val.COUNT_SBC: False}).columns[1]
    assert round(off.sbc_addback / M) == 289 and off.buyback == 0 and "289" in step
    assert (off.cash, off.shares) == pytest.approx((y1.cash, y1.shares))     # step 13's last sentence
    # Per share, to the cent as printed.
    for v, text in ((y1.dividend_per_share, "2.09"), (y1.price, "96.45"), (y1.eps, "2.87"),
                    (y0.eps, "3.04"), (y1.value_per_share, "60.53"), (y0.value_per_share, "58.35")):
        assert f"{v:.2f}" == text and "$" + text in step, text
    assert f"{y1.shares / M:,.1f}" == "4,287.0" and "4,287.0" in step
    y5 = p.columns[5]
    assert f"{y5.cash / M:,.0f}" == "24,830" and round(y5.cash_to_revenue * 100, 1) == 43.2
    assert "24,830" in step and "43.2%" in step and "21.4%" in step
    how = " ".join((config.ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    assert round(y5.roe * 100, 1) == 36.8 and "drifts to 36.8% by FY2030" in how and "to 43.2%" in how
    assert abs(y1.balance_gap) < 0.01
