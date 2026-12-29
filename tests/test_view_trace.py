"""The Company view's figures traced to their source (view_trace.py).

The reader of printed numbers is checked by hand on each format, then the
checks are shown to fail: a statement cell one unit of rounding off, a
'not available' where the 10-K has the figure, a number with no source in
the DCF card and a valuation history point moved are each reported with the
company, card and printed value. Last, the whole Company view of all 100
companies is rendered and every figure on it must trace.
"""

from __future__ import annotations

import json

import pytest
from dash import html

from equity_desk import evaluation as E
from equity_desk import queries
from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk.views import company as cv
from equity_desk.views import dcf as dv
from equity_desk.views import history as hv

M = 1e6


# ---------------------------------------------------------------- reading numbers back
def one(text: str) -> vt.Token:
    ts = vt.tokens(text)
    assert len(ts) == 1, ts
    return ts[0]


def test_each_printed_format_is_read_with_its_rounding():
    t = one("$47,941m")
    assert (t.kind, t.value, t.tol) == ("usd_m", 47_941 * M, 0.5 * M)
    assert one("-$1,234m").value == -1_234 * M
    assert one("$-4,755m").value == -4_755 * M          # valuation.py's _m of a negative
    t = one("$58.35")
    assert (t.kind, t.value) == ("usd", 58.35) and t.tol == pytest.approx(0.005)
    t = one("61.6%")
    assert t.kind == "pct" and t.value == pytest.approx(0.616) and t.tol == pytest.approx(0.0005)
    assert one("5.02%").tol == pytest.approx(0.00005)
    t = one("1.41x")
    assert (t.kind, t.value) == ("x", 1.41) and t.tol == pytest.approx(0.005)
    assert one("x0.8870").value == pytest.approx(0.887)
    t = one("4,301.9m")
    assert t.kind == "shares" and t.value == pytest.approx(4_301.9 * M) and t.tol == pytest.approx(0.05 * M)
    assert one("-4,728m").value == -4_728 * M             # the projection's financing cash flow
    assert (one("38th").kind, one("38th").value) == ("ordinal", 38)
    assert one("2026-10-02").value == "2026-10-02"
    assert one("Feb 2017").value == "2017-02"
    assert one("2022-01").value == "2022-01"
    assert (one("FY2026P").kind, one("FY2026P").value) == ("fy", 2026)
    assert one("0000021344-19-000014").kind == "accession"
    assert one("10-for-1").value == 10 and one("1-for-8").value == 0.125
    assert one("1e-10").value == 1e-10
    # Fixed wording with digits is not a figure.
    assert vt.tokens("the 10-K and 10-Qs, the 52-week range, (1 + WACC)^t, years 1-5") == []


def test_a_figure_passes_within_half_its_last_digit_and_not_beyond():
    t = one("61.6%")
    assert vt.close_to(t.value, 0.6164, t.tol) and vt.close_to(t.value, 0.6155, t.tol)
    assert not vt.close_to(t.value, 0.6166, t.tol)
    t = one("$47,941m")
    assert vt.close_to(t.value, 47_941.4 * M, t.tol)
    assert not vt.close_to(t.value, 47_941.6 * M, t.tol)


def test_cell_and_prose_rules():
    ledger = vt.Ledger()
    card = vt.Card(ledger, "TOY", "statements")
    card.cell("$100m", 100 * M, "toy revenue", "revenue FY2025", "usd_m")       # passes
    card.cell("not available", 100 * M, "toy revenue", "revenue FY2024")       # source has a value
    card.cell("$100m", None, "no toy cost", "cost FY2025")                     # source has none
    card.cell("$100m $5m", 100 * M, "toy revenue", "revenue FY2023")           # a stray second number
    pool = vt.Pool()
    pool.add("pct", 0.25, "toy margin")
    card.prose("Margin 25.0%, growth 3.1%.", pool, "note")                     # 3.1% has no source
    assert (ledger.checked, ledger.passed) == (7, 3)
    assert [(f["where"], f["printed"]) for f in ledger.failures] == [
        ("revenue FY2024", "not available"), ("cost FY2025", "$100m"),
        ("revenue FY2023", "$5m"), ("note", "3.1%")]
    assert all(f["ticker"] == "TOY" and f["card"] == "statements" for f in ledger.failures)


# ---------------------------------------------------------------- the checks fail when the page is wrong
@pytest.fixture(scope="module")
def ctx(wh):
    return vt.context(wh)


def _income(wh, ticker: str):
    years = queries.fiscal_years(wh, ticker, 20)
    ttm = queries.latest_ttm(wh, ticker)
    table = cv.statement_table(queries.statement(wh, ticker, "income", years, ttm), years,
                               queries.revisions(wh, ticker, years), ttm.header("income"))
    return table, years, ttm


def _cell(table, label: str, column: int):
    _, body = vt.rows_of(table)
    row = next(r for r in body if vt.text_of(r[0]).startswith(label))
    return row[column]


def _check_income(wh, ctx, table, years) -> vt.Ledger:
    ledger = vt.Ledger()
    vt.check_statements(vt.Card(ledger, "KO", "statements"), ctx.sources("KO"), "income", table,
                        years, vt.latest_ttm_row(wh, "KO"), queries.revisions(wh, "KO", years))
    return ledger


def test_a_statement_cell_off_by_one_unit_or_not_available_fails(wh, ctx):
    table, years, _ = _income(wh, "KO")
    assert _check_income(wh, ctx, table, years).failures == []
    # Coca-Cola's FY2025 revenue: $47,941m in its 10-K (0001628280-26-010047).
    fy = years.index(2025) + 1
    cell = _cell(table, "Revenue", fy)
    assert cell.children == "$47,941m"
    cell.children = "$47,942m"
    ledger = _check_income(wh, ctx, table, years)
    assert [(f["ticker"], f["card"], f["where"], f["printed"]) for f in ledger.failures] == [
        ("KO", "statements", "income: Revenue FY2025", "$47,942m")]
    assert "raw 10-K revenue FY2025" in ledger.failures[0]["reason"]
    cell.children = queries.NOT_AVAILABLE
    ledger = _check_income(wh, ctx, table, years)
    assert [(f["where"], f["printed"]) for f in ledger.failures] == [
        ("income: Revenue FY2025", "not available")]


def test_a_number_with_no_source_in_the_dcf_card_fails(wh, ctx):
    inputs = val.company_inputs(wh, "KO")
    values, hows = dv.slider_state(inputs)
    ov = dv.overrides_from_sliders(values)
    panel, live = dv.dcf_outputs(inputs, ov)
    ledger = vt.Ledger()
    vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
    assert ledger.failures == [] and ledger.checked > 100
    panel.children.append(html.P("Analysts expect 12.34% growth."))
    ledger = vt.Ledger()
    vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
    assert [(f["ticker"], f["card"], f["printed"]) for f in ledger.failures] == [("KO", "dcf", "12.34%")]
    assert ledger.failures[0]["reason"].startswith("no source for 12.34%")


@pytest.mark.parametrize("ronic,fade", [(True, True), (False, True), (False, False)])
def test_the_ronic_and_fade_rows_trace_and_a_moved_one_fails(wh, ctx, ronic, fade):
    # The default card traces its RONIC line in the full run; here the other
    # switch positions: the fade's ten columns with their growth and margin
    # rows, and the old rule's terminal line.
    inputs = val.company_inputs(wh, "KO")
    values, hows = dv.slider_state(inputs)
    ov = dv.overrides_from_sliders(values, inputs=inputs, ronic=ronic, fade=fade)
    panel, live = dv.dcf_outputs(inputs, ov)
    text = str(panel)
    assert ("Year 10" in text) == fade
    assert ("kept for ever" in text) == (not ronic)
    ledger = vt.Ledger()
    vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
    assert ledger.failures == [] and ledger.checked > 100
    if fade:
        # Year 8's growth printed a point higher fails.
        table = next(t for t in vt.tables(panel) if vt.text_of(vt.rows_of(t)[0][0]) == "USD m")
        cell = vt.rows_of(table)[1][0][8]
        cell.children = f"{float(cell.children.rstrip('%')) + 1:.2f}%"
        ledger = vt.Ledger()
        vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
        assert [f["where"] for f in ledger.failures] == ["dcf table: Revenue growth year 8"]


def test_a_moved_point_of_the_valuation_history_fails(wh, ctx):
    fig, text = hv.history_panel(wh, "KO", "pe", True)
    ledger = vt.Ledger()
    vt.check_history(vt.Card(ledger, "KO", "valuation history"), ctx.sources("KO"), "pe", fig, text)
    assert ledger.failures == [] and ledger.checked > 100
    line = next(t for t in fig.data if t.name == "P/E")
    ys = list(line.y)
    i = next(k for k, y in enumerate(ys) if y is not None)
    ys[i] += 0.01
    line.y = ys
    ledger = vt.Ledger()
    vt.check_history(vt.Card(ledger, "KO", "valuation history"), ctx.sources("KO"), "pe", fig, text)
    assert len(ledger.failures) == 1 and ledger.failures[0]["where"] == f"history pe {line.x[i]}"


# ---------------------------------------------------------------- every company
def test_every_figure_of_the_company_view_traces_for_all_100_companies(wh, ctx):
    ledger = vt.Ledger()
    tickers = [r[0] for r in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall()]
    for t in tickers:
        vt.check_company(ledger, ctx, t)
    s = ledger.summary()
    assert s["companies"] == 100
    assert s["failures"] == [], vt.report(s)
    # Every card named in the issue is checked on some company.
    assert set(s["by_card"]) == {"statements", "ratios", "percentiles", "snapshot", "dcf",
                                 "scenarios", "football field", "dcf 3d view", "projection",
                                 "valuation history", "residual income", "terminal value",
                                 "waterfall", "dupont", "quality", "beta", "quarterly trends",
                                 "working capital", "capital allocation", "credit",
                                 "economic profit", "growth check", "simulation",
                                 "income flow", "segments"}
    # The count frozen in results/eval_scores.json, which CI's --check gates.
    frozen = json.loads(E.SCORES_FILE.read_text())
    assert s["checked"] == frozen["counts"]["company_view_figures"] == 879_681


def test_the_waterfall_traces_with_sliders_moved_and_a_moved_bar_fails(wh, ctx):
    from equity_desk.views import attribution as av
    inputs = val.company_inputs(wh, "KO")
    values, hows = dv.slider_state(inputs)
    values[0], values[1] = 6.0, 30.0
    ov = dv.overrides_from_sliders(values, inputs=inputs)
    panel, live = dv.dcf_outputs(inputs, ov)
    ledger = vt.Ledger()
    pool = vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
    att = val.attribution(inputs.base, inputs.assumptions({}), inputs.assumptions(ov))
    fig, note = av.dcf_attribution(inputs, values, False, True)
    vt.check_attribution(vt.Card(ledger, "KO", "waterfall"), ctx.sources("KO"), att, fig, note, pool)
    assert ledger.failures == [] and len(att.parts) == 2
    # The operating margin's bar drawn a cent longer no longer ends where
    # the margin's Shapley value puts it.
    step = next(t for t in fig.data if t.name == "Raises the value")
    i = [c[3] for c in step.customdata].index("operating_margin")
    step.x = tuple(x + 0.01 if k == i else x for k, x in enumerate(step.x))
    ledger = vt.Ledger()
    vt.check_attribution(vt.Card(ledger, "KO", "waterfall"), ctx.sources("KO"), att, fig, note, pool)
    assert [f["where"] for f in ledger.failures] == ["waterfall operating_margin end"]


def test_the_monte_carlo_traces_and_a_moved_bar_or_percentile_fails(wh, ctx):
    from equity_desk.views import simulation as simv
    inputs = val.company_inputs(wh, "KO")
    values, hows = dv.slider_state(inputs)
    ov = dv.overrides_from_sliders(values, inputs=inputs)
    panel, live = dv.dcf_outputs(inputs, ov)
    ledger = vt.Ledger()
    pool = vt.check_dcf(vt.Card(ledger, "KO", "dcf"), ctx.sources("KO"), inputs, ov, panel, live, hows)
    box, hist, contrib, note = simv.dcf_simulation(inputs, ov)
    card = vt.Card(ledger, "KO", "simulation")
    vt.check_simulation(card, ctx.sources("KO"), inputs, ov, box, hist, contrib, note, pool)
    assert ledger.failures == [] and ledger.by_card["simulation"][0] > 100
    # One bin drawn 0.1 point taller, and the note's 90th percentile a cent
    # off: both fail, nothing else does.
    hist.data[0].y = tuple(y + 0.1 if k == 7 else y for k, y in enumerate(hist.data[0].y))
    p90 = val.simulate(inputs.base, inputs.assumptions(ov), inputs.history, inputs.price).percentile(0.9)
    note = note.replace(f"${p90:,.2f}", f"${p90 + 0.01:,.2f}")
    ledger = vt.Ledger()
    vt.check_simulation(vt.Card(ledger, "KO", "simulation"), ctx.sources("KO"), inputs, ov, box,
                        hist, contrib, note, pool)
    assert sorted(f["where"] for f in ledger.failures) == ["bin 7", "simulation note"]


def test_the_income_flow_traces_and_a_moved_link_or_node_fails(wh, ctx):
    from equity_desk.views import income_flow as ifv
    fig, style, note, _ = ifv.flow_panel(wh, "KO", None, True)
    ledger = vt.Ledger()
    vt.check_income_flow(vt.Card(ledger, "KO", "income flow"), ctx.sources("KO"), "FY2025", fig, note)
    # 94 figures: the counts, each of the 10 nodes' size, amount, label and
    # hover, each of the 9 links' sign, hover and ends, each node's balance
    # and the sentence.
    assert ledger.failures == [] and ledger.by_card["income flow"][0] == 94
    # The link from operating income to net income drawn $2m wider, and
    # Coca-Cola's SG&A node $1m bigger: the link's hover, the two balances it
    # touches and the SG&A node (its size, and gross profit's balance) fail.
    s = fig.data[0]
    i = next(k for k, (a, b) in enumerate(zip(s.link.source, s.link.target))
             if s.node.customdata[a][4] == "operating_income" and s.node.customdata[b][4] == "net_income")
    s.link.value = tuple(v + 2 if k == i else v for k, v in enumerate(s.link.value))
    j = next(k for k, c in enumerate(s.node.customdata) if c[4] == "sga")
    s.node.customdata = tuple([*c[:1], c[1] + 1, *c[2:]] if k == j else c
                              for k, c in enumerate(s.node.customdata))
    ledger = vt.Ledger()
    vt.check_income_flow(vt.Card(ledger, "KO", "income flow"), ctx.sources("KO"), "FY2025", fig, note)
    assert sorted(f["where"] for f in ledger.failures) == [
        "income flow balance net_income to its amount", "income flow balance operating_income",
        "income flow link operating_income to net_income hover", "income flow node sga"]


def test_a_flow_not_drawn_gives_its_reason_and_no_chart(wh, ctx):
    from equity_desk.views import income_flow as ifv
    fig, style, note, _ = ifv.flow_panel(wh, "CRWD", None, True)
    assert style == {"display": "none"}
    ledger = vt.Ledger()
    vt.check_income_flow(vt.Card(ledger, "CRWD", "income flow"), ctx.sources("CRWD"), "FY2026",
                         None, note)
    assert ledger.failures == [] and ledger.checked == 3     # no chart, $293m, FY2026
