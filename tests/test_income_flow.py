"""The income statement as a flow from revenue to net income (income_flow.py,
views/income_flow.py).

Apple's and Coca-Cola's fiscal 2025 flows are worked by hand from the lines
of their 10-Ks as stored (each figure's tag and accession is asserted), every
company's latest fiscal year is checked to balance (each node's inflows equal
its outflows within $1m), a removed R&D tag is seen folded into 'other' with
its note, and the lines that do not add up, a loss, a bank, a tax benefit and
the TTM are each shown to take their rule.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from equity_desk import income_flow as inf
from equity_desk import trends as tr
from equity_desk.views import chart_data as cd
from equity_desk.views import income_flow as fv
from equity_desk.views import theme
from equity_desk.warehouse import build

from conftest import FIXED_TODAY
from test_chart_data import Tables
from test_missing_data import drop_tag

M = 1e6


def amounts(flow: inf.Flow) -> dict[str, float]:
    """Each node's signed figure in $m."""
    return {n.key: round(n.signed / M, 3) for n in flow.nodes}


def links(flow: inf.Flow) -> list[tuple[str, str, float]]:
    return [(lk.source, lk.target, round(lk.value / M, 3)) for lk in flow.links]


# ---------------------------------------------------------------- worked by hand

def test_apple_fiscal_2025_by_hand(wh):
    f = inf.income_flow(wh, "AAPL", "FY2025")
    assert f.drawn and not f.bank
    # Apple's income statement for fiscal 2025 (year to 27 September 2025),
    # in $m: net sales 416,161; cost of sales 220,960; gross margin 195,201;
    # R&D 34,550; SG&A 27,601; operating income 133,050; provision for income
    # taxes 20,719; net income 112,010.
    #   revenue:      220,960 + 195,201 = 416,161, so the first step adds up
    #   gross profit: 195,201 - 34,550 - 27,601 = 133,050 = operating income,
    #                 so there is no 'other operating costs' node
    #   operating income: 133,050 - 20,719 - 112,010 = 321 left over: the
    #                 10-K's "other income/(expense), net" of (321); Apple tags
    #                 no interest expense, so it is folded in there and named
    assert amounts(f) == {"revenue": 416_161, "cost_of_revenue": 220_960,
                          "gross_profit": 195_201, "rnd": 34_550, "sga": 27_601,
                          "operating_income": 133_050, "income_tax": 20_719,
                          "other_operating_income_net_income": 321, "net_income": 112_010}
    assert links(f) == [
        ("revenue", "cost_of_revenue", 220_960), ("revenue", "gross_profit", 195_201),
        ("gross_profit", "rnd", 34_550), ("gross_profit", "sga", 27_601),
        ("gross_profit", "operating_income", 133_050),
        ("operating_income", "income_tax", 20_719),
        ("operating_income", "other_operating_income_net_income", 321),
        ("operating_income", "net_income", 112_010)]
    # Each stored node carries its tag and the accession it was read from
    # (the fiscal 2026 10-K, whose comparative column holds fiscal 2025).
    tags = {n.key: n.point.tag for n in f.nodes if not n.derived}
    assert tags == {"revenue": "RevenueFromContractWithCustomerExcludingAssessedTax",
                    "cost_of_revenue": "CostOfGoodsAndServicesSold",
                    "gross_profit": "GrossProfit",
                    "rnd": "ResearchAndDevelopmentExpense",
                    "sga": "SellingGeneralAndAdministrativeExpense",
                    "operating_income": "OperatingIncomeLoss",
                    "income_tax": "IncomeTaxExpenseBenefit", "net_income": "NetIncomeLoss"}
    assert {n.point.accession for n in f.nodes} == {"0000320193-26-000026"}
    other = f.node("other_operating_income_net_income")
    assert other.derived and other.label == "Other expense, net" and other.role == "cost"
    assert ("Operating income - Income tax - Net income = $133,050m - $20,719m - $112,010m"
            in other.point.note)
    assert "includes Interest expense (not tagged)" in other.point.note
    assert f.notes == ["Interest expense is not tagged (no matching XBRL tag in the 10-K), so it "
                       "is folded into the 'other' node between operating income and net income."]


def test_coca_cola_fiscal_2025_by_hand(wh):
    f = inf.income_flow(wh, "KO", "FY2025")
    assert f.drawn and not f.bank
    # Coca-Cola's consolidated statement of income for 2025, in $m: net
    # operating revenues 47,941; cost of goods sold 18,397; gross profit
    # 29,544; SG&A 14,521; operating income 13,762; interest expense 1,654;
    # income taxes 2,861; net income attributable to shareowners 13,107.
    #   revenue:      18,397 + 29,544 = 47,941
    #   gross profit: 29,544 - 14,521 - 13,762 = 1,261 of other operating
    #                 costs (no R&D line is tagged; it is named as folded)
    #   operating income: 13,762 - 1,654 - 2,861 - 13,107 = -3,860, a net
    #                 gain (interest income, equity income and other income
    #                 less the noncontrolling interests), so an inflow of
    #                 3,860 into net income; operating income sends
    #                 13,762 - 1,654 - 2,861 = 9,247 on, and 9,247 + 3,860 = 13,107
    assert amounts(f) == {"revenue": 47_941, "cost_of_revenue": 18_397, "gross_profit": 29_544,
                          "sga": 14_521, "other_gross_profit_operating_income": 1_261,
                          "operating_income": 13_762, "interest_expense": 1_654,
                          "income_tax": 2_861, "other_operating_income_net_income": -3_860,
                          "net_income": 13_107}
    assert links(f) == [
        ("revenue", "cost_of_revenue", 18_397), ("revenue", "gross_profit", 29_544),
        ("gross_profit", "sga", 14_521),
        ("gross_profit", "other_gross_profit_operating_income", 1_261),
        ("gross_profit", "operating_income", 13_762),
        ("operating_income", "interest_expense", 1_654), ("operating_income", "income_tax", 2_861),
        ("operating_income", "net_income", 9_247),
        ("other_operating_income_net_income", "net_income", 3_860)]
    gain = f.node("other_operating_income_net_income")
    assert (gain.role, gain.label, gain.value) == ("inflow", "Other income, net", 3_860 * M)
    costs = f.node("other_gross_profit_operating_income")
    assert costs.label == "Other operating costs" and "includes R&D (not tagged)" in costs.point.note
    assert {n.point.accession for n in f.nodes} == {"0001628280-26-010047"}
    assert f.node("interest_expense").point.tag == "InterestExpense"


# ---------------------------------------------------------------- every company balances

def latest_year(wh, ticker: str) -> str:
    return next(p for p in tr.bridge_periods(wh, ticker) if p != "TTM")


def test_every_node_balances_on_all_100_companies_latest_year(wh):
    tickers = [r[0] for r in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall()]
    assert len(tickers) == 100
    stored = {(t, c): v for t, c, v in wh.execute(
        "SELECT f.ticker, f.concept, f.value FROM staging.fundamentals f JOIN (SELECT ticker, "
        "max(fiscal_year) AS y FROM staging.fundamentals GROUP BY 1) m ON f.ticker = m.ticker "
        "AND f.fiscal_year = m.y").fetchall()}
    reasons = {}
    for t in tickers:
        f = inf.income_flow(wh, t, latest_year(wh, t))
        if not f.drawn:
            reasons[t] = f.reason
            continue
        assert f.imbalance() <= inf.TOLERANCE, (t, f.imbalance())
        keys = {n.key for n in f.nodes}
        assert all(lk.value >= inf.ZERO for lk in f.links), t
        assert {lk.source for lk in f.links} | {lk.target for lk in f.links} == keys, t
        for n in f.nodes:
            if n.parts:
                # An 'other' node is its formula worked again from the stored lines.
                assert n.derived and n.point.note, (t, n.key)
                assert n.signed == pytest.approx(
                    sum(s * stored[(t, c)] for c, s in n.parts), abs=1), (t, n.key)
            else:
                # A stored figure (SG&A may itself be stored by its stated rule,
                # selling and marketing plus G&A, and says so).
                assert n.signed == stored[(t, n.key)], (t, n.key)
                assert n.point.tag and n.point.accession, (t, n.key)
        # Revenue in, net income out: the two ends are the stored figures.
        assert f.outflow("revenue") == pytest.approx(stored[(t, "revenue")], abs=inf.TOLERANCE)
        assert f.inflow("net_income") == pytest.approx(stored[(t, "net_income")], abs=1)
    # Five companies get a reason instead of a chart: Booking tags no net
    # income for fiscal 2025, and four have an operating loss.
    assert sorted(reasons) == ["BKNG", "CRWD", "INTC", "NET", "SNOW"]
    assert reasons["BKNG"].startswith("Net income is not tagged for FY2025")
    assert reasons["CRWD"].startswith("Operating income is a loss of $293m in FY2026")


def test_a_removed_rnd_tag_is_folded_into_other_with_its_note(extract_copy):
    drop_tag(extract_copy, "AAPL", "ResearchAndDevelopmentExpense")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    f = inf.income_flow(con, "AAPL", "FY2025")
    assert f.drawn and "rnd" not in {n.key for n in f.nodes}
    # With R&D gone, the 34,550 it held is what gross profit less SG&A and
    # operating income leaves: 195,201 - 27,601 - 133,050 = 34,550.
    other = f.node("other_gross_profit_operating_income")
    assert other.value == 34_550 * M and other.derived and other.role == "cost"
    assert "includes R&D (not tagged)" in other.point.note
    assert ("R&D is not tagged (no matching XBRL tag in the 10-K), so it is folded into the "
            "'other' node between gross profit and operating income.") in f.notes
    assert f.imbalance() == 0
    assert "R&D is not tagged" in fv.flow_note(f)


# ---------------------------------------------------------------- the rules

def _points(wh, ticker: str, period: str) -> dict[str, tr.Point]:
    return inf.points(wh, ticker, period)


def test_lines_that_do_not_add_up_within_1m_get_the_reason(wh):
    pts = _points(wh, "KO", "FY2025")
    gp = pts["gross_profit"]
    off = dict(pts, gross_profit=replace(gp, value=gp.value + 5 * M))
    f = inf.build("KO", "FY2025", off, False)
    assert not f.drawn and f.nodes == [] and f.links == []
    assert f.reason == ("The lines do not add up: cost of revenue $18,397m plus gross profit "
                        "$29,549m is $47,946m, against revenue $47,941m as tagged, more than $1m "
                        "apart, so the flow is not drawn.")
    # $1m apart is within the tolerance, and is drawn.
    near = dict(pts, gross_profit=replace(gp, value=gp.value + 1 * M))
    assert inf.build("KO", "FY2025", near, False).drawn


def test_a_loss_gets_the_reason_instead_of_a_chart(wh):
    f = inf.income_flow(wh, "CRWD", "FY2026")
    assert not f.drawn and "a loss leaves nothing to split" in f.reason
    panel = fv.flow_panel(wh, "CRWD", "FY2026", True)
    assert panel[1] == {"display": "none"} and panel[2] == f.reason


def test_a_bank_is_net_interest_income_plus_noninterest_income_with_the_provision(wh):
    f = inf.income_flow(wh, "JPM", "FY2025")
    assert f.bank and f.drawn
    # JPMorgan 2025, $m: total net revenue 182,447 of which net interest
    # income 95,443, so noninterest income 182,447 - 95,443 = 87,004; the
    # provision for credit losses 14,212; income before tax 72,595, so
    # noninterest expense and the rest 182,447 - 14,212 - 72,595 = 95,640;
    # income tax 15,547; net income 57,048 (72,595 - 15,547 = 57,048).
    assert amounts(f) == {"net_interest_income": 95_443, "noninterest_income": 87_004,
                          "revenue": 182_447, "provision_for_credit_losses": 14_212,
                          "other_revenue_pretax_income": 95_640, "pretax_income": 72_595,
                          "income_tax": 15_547, "net_income": 57_048}
    assert f.node("noninterest_income").derived and f.node("noninterest_income").role == "income"
    assert f.node("provision_for_credit_losses").point.tag == "ProvisionForLoanLeaseAndOtherLosses"
    assert links(f)[:3] == [("net_interest_income", "revenue", 95_443),
                            ("noninterest_income", "revenue", 87_004),
                            ("revenue", "provision_for_credit_losses", 14_212)]
    # Not a bank: a finance filer without net interest income, and an
    # industrial that tags it (AMD).
    assert not inf.is_bank(wh, "BLK") and not inf.is_bank(wh, "AMD")


def test_a_tax_benefit_and_a_reserve_release_are_inflows(wh):
    cvna = inf.income_flow(wh, "CVNA", "FY2025")
    tax = cvna.node("income_tax")
    assert (tax.role, tax.label, tax.signed) == ("inflow", "Income tax benefit", -2_785 * M)
    assert "Income tax is filed as -$2,785m, so it is drawn as an inflow." in cvna.notes
    # The inflow sits in the column of the total it joins, never left of it.
    assert tax.column == cvna.node("operating_income").column
    assert cvna.imbalance() <= 0.5
    bny = inf.income_flow(wh, "BNY", "FY2025")
    release = bny.node("provision_for_credit_losses")
    assert (release.role, release.label, release.signed) == (
        "inflow", "Credit loss reserve release", -32 * M)
    assert ("provision_for_credit_losses", "pretax_income", 32) in links(bny)


def test_the_ttm_folds_the_lines_10qs_do_not_load(wh):
    f = inf.income_flow(wh, "KO", "TTM")
    assert f.drawn and f.period == "TTM"
    assert {"rnd", "sga", "interest_expense"}.isdisjoint(n.key for n in f.nodes)
    assert sum("quarterly figures are not loaded for this line" in n for n in f.notes) == 3
    assert f.imbalance() == 0


def test_northwest_corner_rule():
    out = inf.northwest([("a", 10 * M), ("g", 4 * M)], [("x", 3 * M), ("y", 9 * M), ("z", 2 * M)])
    assert [(lk.source, lk.target, lk.value / M) for lk in out] == [
        ("a", "x", 3), ("a", "y", 7), ("g", "y", 2), ("g", "z", 2)]


# ---------------------------------------------------------------- the chart

def test_the_figure_draws_every_node_and_link_with_its_tokens(wh):
    f = inf.income_flow(wh, "KO", "FY2025")
    for dark in (True, False):
        t = theme.theme_tokens(theme.figure_theme(dark))
        fig = fv.flow_figure(f, dark)
        s = fig.data[0]
        assert s.type == "sankey" and len(s.node.label) == len(f.nodes) == 10
        assert list(s.node.color) == [t[fv.ROLE_TOKEN[n.role]] for n in f.nodes]
        assert s.node.label[0] == "Revenue<br>$47,941m"
        assert s.node.label[4] == "Other operating costs<br>$1,261m derived"
        assert list(s.link.value) == [lk.value / M for lk in f.links]
        assert s.node.customdata[4][2].startswith("XBRL tag:")
        assert "Derived: yes, Gross profit - SG&A - Operating income" in s.node.customdata[4][2]
        assert s.link.customdata[-1][2] == "$3,860m"
    assert fv.flow_figure(f, True, reduced=True).layout.transition.duration == 0
    assert fv.flow_figure(f, True).layout.transition.duration == 200


def test_show_data_holds_every_link_and_node(wh):
    f = inf.income_flow(wh, "KO", "FY2025")
    fig = json.loads(json.dumps(fv.flow_figure(f, True).to_plotly_json(), default=list))
    tables = Tables("".join(cd.figure_tables(fig, cd.CHARTS["income-flow"]))).tables
    assert [t["caption"] for t in tables] == ["Income flow from revenue to net income: links",
                                              "Income flow from revenue to net income: nodes"]
    link_rows, node_rows = tables[0]["rows"], tables[1]["rows"]
    assert len(link_rows) == len(f.links) and len(node_rows) == len(f.nodes)
    for row, lk in zip(link_rows, f.links):
        assert row[0][0] == f.node(lk.source).label and row[1][0] == f.node(lk.target).label
        assert float(row[2][1]) == lk.value / M
    for row, n in zip(node_rows, f.nodes):
        assert row[0][0] == n.label and float(row[1][1]) == n.value / M
    assert node_rows[8][2][0] == "-$3,860m"           # the gain as derived, signed


def test_the_panel_follows_the_waterfall_period(wh):
    fig, style, note, title = fv.flow_panel(wh, "KO", None, True)
    assert style == {} and title == "Where the revenue went, USD millions, for FY2025"
    assert note.startswith("Revenue $47,941m less costs $38,694m plus inflows $3,860m leaves net "
                           "income $13,107m (27.3% of revenue).")
    _, _, _, title = fv.flow_panel(wh, "KO", "TTM", True)
    assert title == "Where the revenue went, USD millions, for the trailing twelve months to 2026-10-02"
    # A period the company does not have opens on its latest fiscal year.
    assert fv.flow_panel(wh, "AAPL", "FY1999", True)[3].endswith("for FY2026")


def test_the_card_holds_the_flow_under_the_waterfall(wh):
    from equity_desk.views.trends import trends_card

    def ids(c):
        out = [getattr(c, "id", None)]
        kids = getattr(c, "children", None)
        for k in (kids if isinstance(kids, (list, tuple)) else [kids]):
            if hasattr(k, "to_plotly_json"):
                out += ids(k)
        return out
    got = ids(trends_card())
    assert got.index("bridge") < got.index("income-flow") < got.index("trends-q-pane")
    assert "income-flow-details" in got        # the 'Show data' toggle
