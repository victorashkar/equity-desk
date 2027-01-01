"""The figures of the Company view (view_trace.py), and of the Screener, its
scatter and the Compare tab (screener_trace.py), traced to their source.

The reader of printed numbers is checked by hand on each format, then the
checks are shown to fail: a statement cell one unit of rounding off, a
'not available' where the 10-K has the figure, a number with no source in
the DCF card and a valuation history point moved are each reported with the
company, card and printed value. Last, the whole Company view of all 100
companies is rendered and every figure on it must trace. The Screener's and
Compare's checks are shown to fail the same way: a cell $1m off, a wrong 'not
available', a mis-sorted row, a moved scatter point and a wrong median line.
"""

from __future__ import annotations

import json

import pytest
from dash import html

from equity_desk import evaluation as E
from equity_desk import queries
from equity_desk import screener as scr
from equity_desk import screener_trace as st
from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk.views import company as cv
from equity_desk.views import dcf as dv
from equity_desk.views import history as hv
from equity_desk.views.compare import compare_panel
from equity_desk.views.scatter import scatter_panel
from equity_desk.views.screener import screener_result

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
                                 "income flow", "segments", "exchange rate", "rule test",
                                 "chance test", "currency risk"}
    # The count frozen in results/eval_scores.json, which CI's --check gates.
    frozen = json.loads(E.SCORES_FILE.read_text())
    assert s["checked"] == frozen["counts"]["company_view_figures"] == 1_966_303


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


def test_segment_profit_traces_and_a_moved_margin_share_or_cell_fails(wh, ctx):
    from equity_desk.views import segments as sgv

    def failures(panel):
        ledger = vt.Ledger()
        vt.check_segment_profit(vt.Card(ledger, "AAPL", "segments"), ctx.sources("AAPL"), *panel)
        assert ledger.checked > 200
        return [f["where"] for f in ledger.failures]
    panel = list(sgv.profit_panel(wh, "AAPL", True))
    assert failures(panel) == []
    # A tenth of a point on one margin, and a share given to another region.
    line = next(t for t in panel[0].data if t.name == "Japan")
    line.y = [y + 0.1 if x == "FY2025" else y for x, y in zip(line.x, line.y)]
    shares = next(t for t in panel[2].data if t.name == sgv.PROFIT_SHARE)
    shares.x = tuple(reversed(shares.x))
    got = failures(panel)
    assert got[0] == "segment margin Japan FY2025"
    assert len(got) > 1 and all(w.startswith("Share of profit") for w in got[1:])
    # Corporate costs printed a million dollars out.
    panel = list(sgv.profit_panel(wh, "AAPL", True))
    panel[6].children[1].children[5].children[1].children = "-$54,404m"
    assert failures(panel) == ["segment profit table Corporate non-segment profit"]


def test_a_flow_not_drawn_gives_its_reason_and_no_chart(wh, ctx):
    from equity_desk.views import income_flow as ifv
    fig, style, note, _ = ifv.flow_panel(wh, "CRWD", None, True)
    assert style == {"display": "none"}
    ledger = vt.Ledger()
    vt.check_income_flow(vt.Card(ledger, "CRWD", "income flow"), ctx.sources("CRWD"), "FY2026",
                         None, note)
    assert ledger.failures == [] and ledger.checked == 3     # no chart, $293m, FY2026


# ---------------------------------------------------------------- the Screener, its scatter and Compare
# Every screen of both tabs is traced by the evaluation suite (family
# screener_view, run in test_evaluation.py); here single screens are shown to
# pass, then to fail when one thing on them is wrong.
@pytest.fixture(scope="module")
def marts(wh, ctx):
    return st.read_marts(wh, ctx.values)


def _table(wh, marts, screen, change=None) -> st.Trace:
    """The trace of one screen, its rows first passed through `change`."""
    lows, highs, drop = screen.controls()
    sort = [] if screen.sort == "ticker" else [
        {"column_id": screen.sort, "direction": "desc" if screen.descending else "asc"}]
    rows, line = screener_result(wh, lows, highs, drop, sort, screen.period, *screen.percentile())
    tr = st.Trace(marts)
    st.check_table(tr, screen, change(rows) if change else rows, line)
    return tr


def _failed(tr) -> list[tuple[str, str, str]]:
    return [(f["ticker"], f["where"], f["printed"]) for f in tr.ledger.failures]


def _put(ticker: str, column: str, text: str):
    def change(rows):
        next(r for r in rows if r["ticker"].startswith(f"[{ticker}]"))[column] = text
        return rows
    return change


def test_a_screener_cell_1m_off_or_a_wrong_not_available_fails(wh, marts):
    screen = st.Screen("fy")
    tr = _table(wh, marts, screen)
    # 100 rows x (order, company, period, 21 metrics, percentile), the row
    # count, and the two numbers of the line above and how many they are.
    assert _failed(tr) == [] and tr.ledger.checked == 100 * 25 + 1 + 3
    # Equinix FY2025: operating income $1,848m on revenue of $9,217m is
    # 20.0499%, printed 20.0%. $1m more would be 20.0608%, printed 20.1%.
    assert f"{1848 / 9217:.1%}" == "20.0%" and f"{1849 / 9217:.1%}" == "20.1%"
    assert marts.lines["fy"]["EQIX"]["operating_income"] == 1848 * M
    tr = _table(wh, marts, screen, _put("EQIX", "operating_margin", "20.1%"))
    assert _failed(tr) == [("EQIX", "fy: operating_margin", "20.1%")]
    # 'Not available' where the 10-K has both lines, and a figure where it lacks one.
    tr = _table(wh, marts, screen, _put("EQIX", "operating_margin", "not available"))
    assert _failed(tr) == [("EQIX", "fy: operating_margin", "not available")]
    assert marts.value("fy", "JNJ", "operating_margin") is None
    tr = _table(wh, marts, screen, _put("JNJ", "operating_margin", "0.0%"))
    assert _failed(tr) == [("JNJ", "fy: operating_margin", "0.0%")]
    # The words beside a score are read too: Coca-Cola's Z of 5.00 is safe.
    tr = _table(wh, marts, screen, _put("KO", "z_score", "5.00 grey, Z"))
    assert _failed(tr) == [("KO", "fy: z_score", "5.00 grey, Z")]


def test_a_missing_value_needs_a_missing_input(wh, ctx):
    marts = st.read_marts(wh, ctx.values)
    # Johnson & Johnson tags no operating income line in its 10-K.
    assert marts.reason("fy", "JNJ", "operating_margin") == "operating income not tagged in the 10-K"
    assert marts.reason("fy", "KO", "operating_margin") is None
    assert marts.reason("ttm", "KO", "revenue_cagr_3y") == "fiscal-year measure, no version on this period"
    assert marts.reason("cal", "KO", "pe") == "a multiple of the latest close, no calendar-year version"
    # Palo Alto Networks reports interest expense of zero, so no interest cover.
    assert marts.lines["fy"]["PANW"]["interest_expense"] == 0
    assert marts.reason("fy", "PANW", "interest_cover") == "interest expense is zero"
    # A mart that drops a value whose inputs are all filed is caught, though
    # the page then agrees with the mart.
    formula = marts.formula("fy", "KO", "operating_margin")
    marts.ratios["fy", "KO", "operating_margin"] = (None, formula)
    tr = _table(wh, marts, st.Screen("fy"), _put("KO", "operating_margin", "not available"))
    assert ("KO", "fy: operating_margin", "not available") in _failed(tr)
    assert "no missing input is found" in tr.ledger.failures[0]["reason"]


def test_a_mis_sorted_or_missing_row_and_a_wrong_count_fail(wh, marts):
    screen = st.Screen("ttm", "roic", low=15, sort="roic", descending=True)
    tr = _table(wh, marts, screen)
    assert _failed(tr) == [] and tr.ledger.checked > 1000

    def swap(rows):
        rows[2], rows[3] = rows[3], rows[2]
        return rows
    assert [w for _, w, _ in _failed(_table(wh, marts, screen, swap))] == [
        "ttm, roic >= 15: row 3", "ttm, roic >= 15: row 4"]
    # The last row left out: a company that passes is not on the screen.
    assert [w for _, w, _ in _failed(_table(wh, marts, screen, lambda rows: rows[:-1]))] == [
        "ttm, roic >= 15: rows"]
    rows, line = screener_result(wh, *screen.controls(),
                                 [{"column_id": "roic", "direction": "desc"}], "ttm")
    n = len(rows)
    tr = st.Trace(marts)
    st.check_table(tr, screen, rows, line.replace(f"{n} of 100", f"{n - 1} of 100"))
    assert [w for _, w, _ in _failed(tr)] == ["ttm, roic >= 15: line above the table: number 1"]


def _scatter(wh, marts, screen=st.Screen("fy"), x="ev_ebit", y="roic", log=False, change=None):
    lows, highs, drop = screen.controls()
    fig, text, _ = scatter_panel(wh, x, y, ["log"] if log else [], True, False, lows, highs, drop,
                                 screen.period, *screen.percentile())
    if change:
        text = change({t.uid: t for t in fig.data}, text) or text
    tr = st.Trace(marts)
    st.check_scatter(tr, screen, x, y, log, fig, text)
    return tr


def test_a_moved_scatter_point_or_hover_fails(wh, marts):
    assert _failed(_scatter(wh, marts)) == []
    assert _failed(_scatter(wh, marts, x="pe", y="ev_ebit", log=True)) == []

    def move(traces, _):
        t = traces["pts-D"]
        i = [c[0] for c in t.customdata].index("KO")
        t.x = tuple(v + 0.01 if k == i else v for k, v in enumerate(t.x))
    assert [(t, w) for t, w, _ in _failed(_scatter(wh, marts, change=move))] == [
        ("KO", "fy: roic against ev_ebit: point x")]

    def hover(traces, _):
        t = traces["pts-D"]
        t.customdata = tuple([*c[:2], "31.00x", *c[3:]] if c[0] == "KO" else c for c in t.customdata)
    assert _failed(_scatter(wh, marts, change=hover)) == [
        ("KO", "fy: roic against ev_ebit: point hover x", "31.00x")]


def test_a_wrong_median_or_regression_line_fails(wh, marts):
    def median(traces, _):
        t = traces["median-D-y"]                     # the horizontal line at the median ROIC
        t.y = tuple(v + 0.1 for v in t.y)
    # Both ends of the line are off the median of division D's points.
    assert [w for _, w, _ in _failed(_scatter(wh, marts, change=median))] == [
        "fy: roic against ev_ebit: median ROIC of division D"] * 2

    def band(traces, _):
        t = traces["fit-upper"]
        t.y = tuple(v + 0.1 if k == 24 else v for k, v in enumerate(t.y))
    fit = [w for _, w, _ in _failed(_scatter(wh, marts, x="roic", y="ev_ebit", change=band))]
    assert fit == ["fy: ev_ebit against roic: fit-upper multiple"]

    def sentence(_, text):
        return text.replace("58 companies plotted", "59 companies plotted")
    assert _failed(_scatter(wh, marts, change=sentence)) == [
        ("*", "fy: roic against ev_ebit: sentence: number 1", "59")]


def _compare(wh, ctx, marts, pair, change=None) -> st.Trace:
    panel = compare_panel(wh, list(pair), {t: c["name"] for t, c in marts.companies.items()})
    if change:
        change(panel)
    tr = st.Trace(marts)
    st.check_compare(tr, {t: val.company_inputs(wh, t) for t in pair}, ctx.extract_dir, pair, panel)
    return tr


def test_compare_traces_and_a_wrong_figure_mark_or_point_fails(wh, ctx, marts):
    # The tab takes up to four companies; McDonald's equity is negative, so
    # its returns on equity are shown, not ranked, and left out of the chart.
    assert _failed(_compare(wh, ctx, marts, ("KO", "PM", "MCD", "JPM"))) == []
    who = "KO / PM"

    def revenue(panel):                              # $47,941m in the FY2025 10-K
        line = panel[7].data[0]
        assert line.customdata[-1][0] == "$47,941m"
        line.customdata = (*line.customdata[:-1], ["$47,942m"])
    assert _failed(_compare(wh, ctx, marts, ("KO", "PM"), revenue)) == [
        ("KO", f"{who}: revenue hover FY2025", "$47,942m")]

    def margin(panel):                               # the first row: gross margin, latest year
        cell = vt.rows_of(panel[1])[1][0][2]
        cell.children[0].children = "not available"
    assert _failed(_compare(wh, ctx, marts, ("KO", "PM"), margin)) == [
        ("KO", f"{who}: gross_margin fy", "not available")]

    def badge(panel):
        cell = vt.rows_of(panel[1])[1][0][2]
        mark = next(c for c in cell.children if type(c).__name__ == "Badge")
        mark.children = "best" if mark.children == "worst" else "worst"
    assert [w for _, w, _ in _failed(_compare(wh, ctx, marts, ("KO", "PM"), badge))] == [
        f"{who}: gross_margin fy mark"]

    def point(panel):
        line = panel[8].data[1]                      # Philip Morris's gross margin
        line.y = (line.y[0] + 0.1, *line.y[1:])
    first = min(marts.years["PM"])
    assert [(t, w) for t, w, _ in _failed(_compare(wh, ctx, marts, ("KO", "PM"), point))] == [
        ("PM", f"{who}: gross_margin FY{first}")]

def test_the_screens_traced_cover_every_period_metric_and_company(wh, marts):
    tr = st.Trace(marts)
    st.check_price_note(tr)                          # the year in the switch, the note's counts
    assert _failed(tr) == [] and tr.ledger.checked == 3
    screens = st.screens(marts)
    for period in ("fy", "ttm", "cal"):
        assert st.Screen(period) in screens
        assert {s.metric for s in screens if s.period == period} - {None} == {m.key for m in scr.METRICS}
    assert marts.year == 2025
    assert {t for p in st.compare_pairs(marts) for t in p} == set(marts.companies)
    # What the frozen run read, gated by CI's --check.
    frozen = json.loads(E.SCORES_FILE.read_text())
    s = frozen["checks"]["screener_view"]
    assert s["failures"] == [] and s["companies"] == 100
    assert s["checked"] == s["passed"] == frozen["counts"]["screener_view_figures"]
    assert set(s["by_card"]) == {"screener table", "scatter", "compare ratios", "compare charts",
                                 "compare dcf"}
    assert s["screens"] == {"screener table": len(screens),
                            "scatter": sum(len(st.plots(x)) for x in screens),
                            "compare": len(st.compare_pairs(marts))}
    missing = s["not_available"]
    assert missing["cells"] == sum(n for by in missing["by_figure"].values() for n in by.values())
