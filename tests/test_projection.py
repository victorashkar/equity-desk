"""The three statements projected behind the DCF (projection.py).

A toy company is worked by hand below, both projected years line by line; then
every company with a complete default DCF must balance, link its cash and give
the DCF's free cash flow exactly.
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
    p = pj.project([TOY], TOY_BASE, TOY_A)
    assert p.available
    d = {x.key: x.value for x in p.drivers}
    assert d == pytest.approx({"depreciation_rate": 0.05, "payout_ratio": 0.5,
                               "debt_to_revenue": 0.4, "other_net_assets": 350.0})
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
        assert c.unlevered_fcf - c.interest * (1 - TOY_A.tax_rate) + c.new_debt - c.dividends \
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
            assert abs(c.balance_gap) <= 1.0, (t, c.label, c.balance_gap)
        assert p.cash_links, t
        done.append(t)
        years += len(p.projected)
        worst = max(worst, max(abs(c.balance_gap) for c in p.projected))
    assert len(done) == 50 and {"PM", "SO"} <= set(done)
    assert years == 250 and worst < 0.001   # HOW_IT_WORKS: 250 company-years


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
    y0, y1 = p.columns[0], p.columns[1]
    assert y0.working_capital == 2_866 * M
    printed = {
        "revenue": "49,710", "operating_income": "12,384", "interest": "1,672",
        "pretax_income": "10,712", "income_tax": "1,916", "net_income": "8,796",
        "depreciation": "1,149", "capex": "2,129", "operating_cash_flow": "10,005",
        "new_debt": "1,678", "dividends": "6,406",
        "financing_cash_flow": "-4,728", "change_in_cash": "3,148", "cash": "13,418",
        "working_capital": "2,806", "ppe": "10,594", "total_assets": "81,729", "debt": "47,170",
        "equity": "34,559", "total_debt_and_equity": "81,729", "nopat": "10,169",
        "unlevered_fcf": "9,248"}
    for attr, text in printed.items():
        assert f"{getattr(y1, attr) / M:,.0f}" == text, attr
        assert text in step, attr
    assert round(y1.change_wc / M) == -60 and round(y1.roe * 100, 1) == 27.3 and "27.3%" in step
    # Stock pay is counted once inside operating income: no line with the
    # switch on; with it off 0.58% x 49,710 = 289 is added back.
    assert y1.buyback == 0 and y1.sbc_addback == 0
    off = pj.company_projection(wh, "KO", overrides={val.COUNT_SBC: False}).columns[1]
    assert round(off.sbc_addback / M) == 289 and off.buyback == 0 and "289" in step
    y5 = p.columns[5]
    assert f"{y5.cash / M:,.0f}" == "27,213" and round(y5.cash_to_revenue * 100, 1) == 47.4
    assert "27,213" in step and "47.4%" in step and "21.4%" in step
    how = " ".join((config.ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    assert round(y5.roe * 100, 1) == 24.1 and "drifts to 24.1% by FY2030" in how and "to 47.4%" in how
    assert abs(y1.balance_gap) < 0.01
