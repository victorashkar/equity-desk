"""The 'Show data' table under every chart holds exactly what the chart draws.

Each figure is built as the app builds it, sent through JSON as Dash sends it
to the browser and back, turned into its tables by views/chart_data.py, and
the tables are read back with an HTML parser written here. Every value of
every trace must then be found in its place in a table, and the tables must
hold no number the traces do not.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import pytest
from dash import dcc, html

from equity_desk import peers as pr
from equity_desk import queries
from equity_desk import screener as scr
from equity_desk import valuation as val
from equity_desk.app import create_app
from equity_desk.views import chart_data as cd
from equity_desk.views.company import price_figure
from equity_desk.views.compare import COMPARE_FIGURES, compare_panel
from equity_desk.views.attribution import dcf_attribution, ri_attribution
from equity_desk.views.dcf import dcf_surface, slider_state
from equity_desk.views.residual import ri_slider_state
from equity_desk.views.history import history_panel
from equity_desk.views.scatter import scatter_panel
from equity_desk.views.football import football
from equity_desk.views.scenarios import dcf_scenarios
from equity_desk.views.trends import QUARTER_FIGURES, TREND_FIGURES, quarter_panel, trends_panel


# ------------------------------------------------------------------ reading the HTML back

class Tables(HTMLParser):
    """Each <table> as {caption, heads, rows}; a cell is (text, data-value),
    data-value None when the cell has none (a text or row-header cell)."""

    def __init__(self, text: str):
        super().__init__()
        self.tables, self._cell, self._row, self._in = [], None, None, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.tables.append({"caption": "", "heads": [], "rows": []})
        elif tag == "caption":
            self._in = "caption"
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = ["", a.get("data-value"), tag, a.get("scope")]

    def handle_endtag(self, tag):
        t = self.tables[-1] if self.tables else None
        if tag == "caption":
            self._in = None
        elif tag in ("td", "th"):
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr":
            if all(c[3] == "col" for c in self._row):
                t["heads"] = [c[0] for c in self._row]
            else:
                t["rows"].append([(c[0], c[1]) for c in self._row])
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[0] += data
        elif self._in == "caption":
            self.tables[-1]["caption"] += data


def read(figure: dict, spec: cd.ChartSpec) -> list[dict]:
    return Tables("".join(cd.figure_tables(figure, spec))).tables


def value(cell) -> float | None:
    """A numeric cell's exact value; None for 'not available'."""
    text, dv = cell
    assert dv is not None, cell
    if dv == "":
        assert text == queries.NOT_AVAILABLE
        return None
    return float(dv)


def plotted(v) -> float | None:
    return float(v) if cd.is_number(v) else None


def column(table: dict, head: str) -> list:
    i = table["heads"].index(head)
    return [r[i] for r in table["rows"]]


# ------------------------------------------------------------------ the check

def check(figure: dict, spec: cd.ChartSpec) -> int:
    """Every plotted value of every shown trace is in the tables, in place,
    shown rounded to the chart's decimals; returns how many were checked."""
    tables = read(figure, spec)
    numbers_in_tables = sum(1 for t in tables for r in t["rows"] for c in r if c[1] is not None)
    checked, scene = 0, figure["layout"].get("scene", {})
    if spec.points:
        return check_points(figure, spec, tables, numbers_in_tables)
    for i, t in enumerate(figure["data"]):
        if t.get("hoverinfo") == "skip":
            continue
        name = t.get("name") or f"Series {i + 1}"
        kind = t.get("type", "scatter")
        if kind == "heatmap":
            # The WACC by exit multiple grid: rows and columns headed by the
            # category labels the axes print.
            tab = next(x for x in tables if x["caption"].endswith(f": {name}, {spec.unit}"))
            assert tab["heads"][1:] == list(t["x"])
            assert [r[0][0] for r in tab["rows"]] == list(t["y"])
            for row, zrow in zip(tab["rows"], t["z"]):
                assert [value(c) for c in row[1:]] == [plotted(z) for z in zrow]
                checked += len(zrow)
        elif kind == "surface":
            tab = next(x for x in tables if x["caption"].endswith(f": {name}, {spec.unit}"))
            assert tab["heads"][1:] == [f"{x:,.2f}" for x in t["x"]]
            assert [r[0][0] for r in tab["rows"]] == [f"{y:,.2f}" for y in t["y"]]
            for row, zrow in zip(tab["rows"], t["z"]):
                assert [value(c) for c in row[1:]] == [plotted(z) for z in zrow]
                checked += len(zrow)
        elif kind == "scatter3d":
            tab = next(x for x in tables if x["caption"].endswith(f": {name}"))
            assert [[value(c) for c in r] for r in tab["rows"]] == \
                [[plotted(v) for v in p] for p in zip(t["x"], t["y"], t["z"])]
            checked += 3 * len(t["x"])
        elif spec.stacked:
            # One row per bar, a column per part; a missing part reads "not available".
            assert [r[0][0] for r in tables[0]["rows"]] == list(t["y"])
            cells = column(tables[0], f"{name} ({spec.unit})")
            assert [value(c) for c in cells] == [plotted(v) for v in t["x"]]
            assert all((c[0] == "not available") == (v is None) for c, v in zip(cells, t["x"]))
            checked += len(cells)
        elif t.get("orientation") == "h" or (kind == "scatter" and isinstance(t["y"][0], str)
                                             and not isinstance(t["x"][0], str)):
            tab = next(x for x in tables if x["heads"][:2] == ["Series", spec.category])
            rows = [r for r in tab["rows"] if r[0][0] == name]
            # An axis label's line break reads as a space.
            assert [r[1][0] for r in rows] == [re.sub(r"<br\s*/?>", " ", y) for y in t["y"]]
            base = t.get("base")
            for k, r in enumerate(rows):
                if kind == "bar":
                    b = base[k] if isinstance(base, list) else base
                    assert value(r[2]) == plotted(b) and value(r[3]) == plotted(t["x"][k])
                    checked += 2
                else:
                    assert value(r[2]) == plotted(t["x"][k]) and r[3] == ("", None)
                    checked += 1
                for (idx, _), c in zip(spec.extras, r[4:]):     # hover fields
                    point = (t.get("customdata") or [[]] * len(rows))[k]
                    want = point[idx] if idx < len(point) else None
                    if cd.is_number(want):
                        assert value(c) == want
                        checked += 1
        else:
            tab = next(x for x in tables if x["heads"][0] == spec.category and any(
                h.startswith(f"{name} ") for h in x["heads"]))
            assert [r[0][0] for r in tab["rows"]] == [str(x) for x in t["x"]]
            unit = cd._unit(spec, name)
            fields = (["open", "high", "low", "close"] if kind == "candlestick" else ["y"])
            for f in fields:
                head = f"{name} {f} ({unit})" if kind == "candlestick" else f"{name} ({unit})"
                cells = column(tab, head)
                assert [value(c) for c in cells] == [plotted(v) for v in t[f]], (name, f)
                for c in cells:
                    if c[1]:
                        assert c[0] == f"{float(c[1]):,.{spec.decimals}f}"
                checked += len(cells)
    # Nothing extra: every number in the tables was matched above (hover
    # fields included), or is a 3D grid label.
    assert checked == numbers_in_tables, (checked, numbers_in_tables)
    return checked


def check_points(figure: dict, spec: cd.ChartSpec, tables: list[dict], numbers: int) -> int:
    """A scatter of labelled points (the Screener's): one table, a row per
    point of every trace in trace order, x and y headed by the axis titles."""
    (tab,) = tables
    lay = figure["layout"]
    assert tab["heads"][:4] == ["Series", spec.category, lay["xaxis"]["title"]["text"],
                                lay["yaxis"]["title"]["text"]]
    # A point without a label (a median line's end) is headed by its trace's
    # name, so no row header is empty (axe-core's empty-table-header).
    # A trace with no customdata (the beta panel's fitted line and band) is
    # headed by its name on every row.
    want = [(t["name"], (c[spec.label_index] if c else "") or t["name"], x, y)
            for t in figure["data"]
            for x, y, c in zip(t["x"], t["y"], t.get("customdata") or [None] * len(t["x"]))]
    got = [(r[0][0], r[1][0], value(r[2]), value(r[3])) for r in tab["rows"]]
    assert got == [(n, label, plotted(x), plotted(y)) for n, label, x, y in want]
    for r in tab["rows"]:
        for c in r[2:4]:
            assert c[0] == f"{float(c[1]):,.{spec.decimals}f}"
    checked = 2 * len(got)
    assert checked == numbers, (checked, numbers)
    return checked


def as_browser(fig) -> dict:
    """The figure as Dash hands it back from the browser: through JSON."""
    return json.loads(fig.to_json())


def moved_dcf_sliders(inputs) -> list:
    """Coca-Cola's sliders with revenue growth at 6%, the margin at 30% and
    terminal growth at 3%; the rest at their defaults."""
    values = slider_state(inputs)[0]
    for key, v in (("revenue_growth", 6.0), ("operating_margin", 30.0), ("terminal_growth", 3.0)):
        values[[s.key for s in val.SPECS].index(key)] = v
    return values


def moved_ri_sliders(inputs) -> list:
    """JPMorgan's sliders with ROE at 15% and the cost of equity at 10%."""
    values = ri_slider_state(inputs)[0]
    values[0], values[2] = 15.0, 10.0
    return values


@pytest.fixture(scope="module")
def figures(wh) -> dict:
    """Every chart that has a data table, for companies that exercise its
    cases: KO (a TTM point, a full DCF, peers), JNJ (operating income not
    tagged: gaps in the trends and the bridge), AAPL's price chart with all
    four indicators."""
    out = {}
    out["chart"] = price_figure(queries.price_history(wh, "AAPL"), "AAPL", dark=True,
                                show=["sma", "bollinger", "rsi", "macd"])
    for ticker in ("KO", "JNJ"):
        tp = trends_panel(wh, ticker, None, True, True)
        for gid, fig in zip(TREND_FIGURES, tp):
            out[f"{gid} {ticker}"] = fig
        out[f"bridge {ticker}"] = tp[-2]
    # The income flow: Coca-Cola's FY2025 Sankey (links and nodes).
    from equity_desk.views.income_flow import flow_panel
    out["income-flow KO"] = flow_panel(wh, "KO", None, True)[0]
    # The quarter mode: Walmart (every quarter from FY2022 Q1) and Apple (FY2021
    # Q4 a gap: its Q1 is not stored, so no fourth quarter can be derived).
    for ticker in ("WMT", "AAPL"):
        for gid, fig in zip(QUARTER_FIGURES, quarter_panel(wh, ticker, ticker == "WMT")):
            out[f"{gid} {ticker}"] = fig
    inputs = val.company_inputs(wh, "KO")
    peers = [p.ticker for p in pr.load(wh).peers.get("KO", [])]
    out["dcf-football"] = football(wh, inputs, {}, peers, dark=True)[0]
    out["dcf-tornado"] = dcf_scenarios(inputs, {}, dark=True)[1]
    from equity_desk.views.simulation import dcf_simulation
    _, out["dcf-sim-hist"], out["dcf-sim-contrib"], _ = dcf_simulation(inputs, {}, dark=True)
    # The waterfall with three sliders and the mid-year switch moved, and
    # JPMorgan's residual income waterfall with two sliders moved.
    out["dcf-attribution"] = dcf_attribution(inputs, moved_dcf_sliders(inputs), True, True)[0]
    jpm = val.company_inputs(wh, "JPM")
    out["ri-attribution"] = ri_attribution(jpm, moved_ri_sliders(jpm))[0]
    for view in ("rate_growth", "growth_margin"):
        out[f"dcf-surface {view}"] = dcf_surface(inputs, {}, view, dark=True)[0]
    from equity_desk.views.beta import beta_block
    out["dcf-beta"] = beta_block(inputs, {}, False, dark=True)[1]
    # Rates: Coca-Cola's three curves and month ends (13 of whose values are
    # gaps: the WACC is not above terminal growth), and Apple's with the
    # earlier curve five years back (2021, before the 1.5-month and 4-month
    # columns, so the curves have different maturities).
    from equity_desk.views.rates import rates_block
    from equity_desk.views.countries import block as countries_block
    _, out["countries-chart"] = countries_block(wh)
    # Currencies: December 2026 (the pound has no carry) and the yen's history
    # (months without a score are gaps).
    from equity_desk.views import currencies as cur_view
    out["cur-heat"], out["cur-rank"], _ = cur_view.month_panel(wh, "2026-12-31", "JPY", dark=True)
    out["cur-history"] = cur_view.currency_panel(wh, "2026-12-31", "JPY", dark=False)[0]
    # The score test before its sealed months.
    from equity_desk.views import currency_backtest as ct_view
    (out["ct-equity"], out["ct-drawdown"], out["ct-split"], out["ct-chance"]) = ct_view.test_panel(wh)[2:]
    _, out["rates-curve KO"], out["rates-history KO"] = rates_block(wh, inputs, {}, 1, dark=True)
    _, out["rates-curve AAPL"], out["rates-history AAPL"] = rates_block(
        wh, val.company_inputs(wh, "AAPL"), {}, 5, dark=False)
    from equity_desk.views.terminal import terminal_block
    out["dcf-exit-grid"] = terminal_block(wh, inputs, {}, peers, dark=True)[1]
    from equity_desk import projection as pj
    from equity_desk.views.projection import projection_outputs
    out["projection-chart"] = projection_outputs(inputs, pj.company_rows(wh, "KO"), {}, dark=True)[1]
    # Valuation history: Coca-Cola's P/E, and Intel's, whose latest months
    # are losses (gaps, 'not available' in the table, no latest marker).
    out["history-chart KO"] = history_panel(wh, "KO", "pe", True)[0]
    out["history-chart INTC"] = history_panel(wh, "INTC", "pe", False)[0]
    # DuPont: Coca-Cola (all five parts), JPMorgan (no operating income:
    # the five-step panels empty) and McDonald's (negative average equity).
    from equity_desk.views.dupont import dupont_panel
    for ticker in ("KO", "JPM", "MCD"):
        out[f"dupont-chart {ticker}"] = dupont_panel(wh, ticker, ticker != "JPM")[0]
    panel = compare_panel(wh, ["KO", "PM", "MRK", "JNJ"], {}, dark=True)
    out.update(zip(COMPARE_FIGURES, panel[-len(COMPARE_FIGURES):]))
    # Working capital: Walmart (a gap in its first year) and JPMorgan (a
    # finance filer: every value missing).
    from equity_desk.views.working_capital import working_capital_panel
    for ticker in ("WMT", "JPM"):
        out[f"wc-chart {ticker}"] = working_capital_panel(wh, ticker, ticker != "JPM")[0]
    # Capital allocation: Coca-Cola (sources below zero, an untagged line)
    # and JPMorgan (a bank: no split, yields only).
    from equity_desk.views.capital_allocation import capital_allocation_panel
    for ticker in ("KO", "JPM"):
        split, totals, yields = capital_allocation_panel(wh, ticker, ticker != "JPM")[:3]
        out[f"ca-chart {ticker}"], out[f"ca-totals {ticker}"], out[f"ca-yield {ticker}"] = \
            split, totals, yields
    # Segments: Apple's five product lines (every part drawn, no gap line)
    # and Caterpillar's business segments (eliminations below zero, corporate
    # hatched, a gap line).
    from equity_desk.views.segments import segment_panel
    out["seg-chart AAPL"] = segment_panel(wh, "AAPL", "product", True)[0]
    out["seg-chart CAT"] = segment_panel(wh, "CAT", "segment", False)[0]
    # Segment profit: Apple (six lines of margin with the whole company) and
    # Meta (a margin off the drawn axis, a negative share of profit).
    from equity_desk.views.segments import profit_panel
    for ticker in ("AAPL", "META"):
        got = profit_panel(wh, ticker, ticker == "AAPL")
        out[f"seg-margin {ticker}"], out[f"seg-mix {ticker}"] = got[0], got[2]
    # The exchange rate block: Amazon (three countries) and Southern Copper
    # (ten, with a restated year before from another 10-K in some years).
    from equity_desk.views.segments import fx_panel
    for ticker in ("AMZN", "SCCO"):
        out[f"seg-fx {ticker}"] = fx_panel(wh, ticker, "geography", None, ticker == "AMZN")[4]
    # Credit: Coca-Cola (every coverage inside the axis) and Nvidia (coverage
    # above 12x drawn at the edge, its own value in the Coverage column).
    from equity_desk.views.credit import credit_block
    for ticker in ("KO", "NVDA"):
        out[f"credit-chart {ticker}"] = credit_block(wh, val.company_inputs(wh, ticker))[1]
    # Return on capital: Coca-Cola (ROIC below the WACC in FY2017 only, so the
    # shading crosses once) and Salesforce (below in eight years, above in
    # FY2026).
    from equity_desk.views.economic_profit import economic_profit_panel
    for ticker in ("KO", "CRM"):
        out[f"ep-chart {ticker}"] = economic_profit_panel(wh, ticker, ticker == "KO")[0]
    # The Screener's scatter on its defaults (ROIC against EV/EBIT) with no
    # filter: every division with its points and median lines.
    n = len(scr.METRICS)
    out["scr-scatter"] = scatter_panel(wh, None, None, [], True, False, [None] * n, [None] * n,
                                       [])[0]
    # The Watchlist's Risk card: the correlation heatmap of a list mixing
    # stocks, ETFs and crypto, and JPMorgan's drawdown over a year (not
    # recovered) and Coca-Cola's over every stored close (recovered).
    from equity_desk.views.risk import risk_block
    mixed = ["KO", "JPM", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"]
    risk_1y = risk_block(wh, mixed, "1y", "JPM", dark=True)
    out["wl-corr"], out["wl-drawdown JPM"] = risk_1y[1], risk_1y[4]
    out["wl-drawdown KO"] = risk_block(wh, mixed, "all", "KO", dark=False)[4]
    # The rule test: Coca-Cola on the default rule and Bitcoin on MACD, the
    # drawdown limit reached (a tight 5%) so the rule's curve goes flat.
    from equity_desk.rules_backtest import Settings
    from equity_desk.views.rules_backtest import rule_test_panel
    out["rb-equity KO"], out["rb-drawdown KO"] = rule_test_panel(wh, "KO")[2:4]
    out["rb-equity BTC"], out["rb-drawdown BTC"] = rule_test_panel(
        wh, "BTCUSDT", "macd", Settings(drawdown_pct=5), dark=False)[2:4]
    from equity_desk.views.chance import chance_panel
    out["rb-chance KO"] = chance_panel(wh, "KO")[2]
    from equity_desk.views.screen_backtest import screen_panel
    out["sb-values pe"], out["sb-gap pe"] = screen_panel(wh)[2:4]
    out["sb-values yearly"], out["sb-gap yearly"] = screen_panel(wh, "ev_ebit", "yearly", 25, dark=False)[2:4]
    return {k: as_browser(f) for k, f in out.items()}


def test_every_chart_with_a_toggle_is_checked(figures):
    assert {k.split(" ")[0] for k in figures} == set(cd.CHARTS)


@pytest.mark.parametrize("key", ["chart", "trend-revenue KO", "trend-operating_income JNJ",
                                 "trend-free_cash_flow KO", "trend-margins KO", "trend-margins JNJ",
                                 "bridge KO", "bridge JNJ",
                                 *(f"{g} {t}" for g in QUARTER_FIGURES for t in ("WMT", "AAPL")),
                                 "dcf-football", "dcf-tornado", "dcf-sim-hist", "dcf-sim-contrib",
                                 "dcf-attribution", "ri-attribution",
                                 "dcf-surface rate_growth", "dcf-surface growth_margin",
                                 "dcf-exit-grid", "dcf-beta", "rates-curve KO", "rates-curve AAPL", "countries-chart",
                                 "cur-heat", "cur-rank", "cur-history", "ct-chance", "ct-drawdown", "ct-equity", "ct-split", "credit-chart KO", "credit-chart NVDA",
                                 "ep-chart KO", "ep-chart CRM",
                                 "rates-history KO", "rates-history AAPL", "history-chart KO", "history-chart INTC",
                                 "dupont-chart KO", "dupont-chart JPM", "dupont-chart MCD",
                                 *COMPARE_FIGURES,
                                 "rb-chance KO", "scr-scatter", "sb-values pe", "sb-gap pe",
                                 "sb-values yearly", "sb-gap yearly", "wl-corr", "wl-drawdown JPM", "wl-drawdown KO"])
def test_data_table_equals_the_traces_value_for_value(figures, key):
    fig = figures[key]
    n = check(fig, cd.CHARTS[key.split(" ")[0]])
    assert n > 0


def test_counts_on_the_price_chart(figures):
    # 2,510 trading days of AAPL, each with open, high, low, close and eight
    # indicator values (two bands, SMA 20 and 50, RSI, histogram, MACD, signal).
    fig = figures["chart"]
    days = len(fig["data"][0]["x"])
    assert days == 2510
    assert check(fig, cd.CHARTS["chart"]) == days * 12
    (table,) = read(fig, cd.CHARTS["chart"])
    assert table["heads"][:6] == ["Date", "AAPL open (US$)", "AAPL high (US$)", "AAPL low (US$)",
                                  "AAPL close (US$)", "Upper band (US$)"]
    assert "RSI 14 (0 to 100)" in table["heads"]
    # The first 19 days have no 20-day band: 'not available', never zero.
    assert column(table, "Upper band (US$)")[0] == (queries.NOT_AVAILABLE, "")


def test_hand_checked_rows(figures):
    # Coca-Cola's FY2016 revenue bar, $41,863m from Revenues in accession
    # 0000021344-19-000014 (the hover text of the same bar).
    (rev,) = read(figures["trend-revenue KO"], cd.CHARTS["trend-revenue"])
    first = rev["rows"][0]
    assert first[0][0] == "FY2016"
    assert first[1] == ("41,863", "41863.0")
    assert first[2][0] == ("XBRL tag: Revenues; Accession: 0000021344-19-000014; "
                           "Derived: no, as filed")
    # The tornado's beta bar: base case $58.35, low end beta 0.04 gives
    # $82.33 (base + change 23.98), as docs/HOW_IT_WORKS.md states.
    (tor,) = read(figures["dcf-tornado"], cd.CHARTS["dcf-tornado"])
    beta = next(r for r in tor["rows"] if r[0][0] == "Input at the low end"
                and r[1][0].startswith("Beta"))
    assert [c[0] for c in beta[2:]] == ["58.35", "23.98", "0.04", "82.33"]
    assert float(beta[2][1]) + float(beta[3][1]) == pytest.approx(float(beta[5][1]), abs=1e-9)


def test_valuation_history_table(figures):
    # Coca-Cola's P/E at 30 May 2025 is 28.7776 (worked by hand in
    # tests/test_multiples_history.py); December 2016 and January 2017 come
    # before the first stored 10-K was filed, so they read 'not available'.
    spec = cd.CHARTS["history-chart"]
    main, latest = read(figures["history-chart KO"], spec)
    assert main["heads"] == ["Month end", "25th percentile (times)", "75th percentile (times)",
                             "Median (times)", "P/E (times)", "P/E: Period of the figures",
                             "P/E: Note"]
    may = next(r for r in main["rows"] if r[0][0] == "2025-05-30")
    assert value(may[4]) == pytest.approx(28.7776, abs=5e-5)
    assert may[5][0] == "TTM to 2025-03-28"
    assert may[6][0] == "figures filed by 2025-05-01; shares as of 2025-04-29"
    assert [value(r[4]) for r in main["rows"][:2]] == [None, None]
    assert latest["heads"][:2] == ["Month end", "Latest (times)"] and len(latest["rows"]) == 1
    # Intel's latest month is a loss: no latest marker, a gap with its reason.
    (intc,) = read(figures["history-chart INTC"], spec)
    assert intc["rows"][-1][4] == (queries.NOT_AVAILABLE, "")
    assert intc["rows"][-1][6][0] == "not available (loss: net income not positive)"


def test_missing_figures_read_not_available(figures):
    # J&J tags no operating income: its operating income bars are gaps in the
    # chart and 'not available' in the table, never zero.
    (t,) = read(figures["trend-operating_income JNJ"], cd.CHARTS["trend-operating_income"])
    values = [r[1] for r in t["rows"]]
    assert values and all(v == (queries.NOT_AVAILABLE, "") for v in values)


def test_skipped_traces_are_layout_only(figures):
    # The traces left out repeat the bars (the waterfall's value labels) or
    # only place rows on the axis (the football field's invisible markers).
    fig = figures["bridge KO"]
    skipped = [t for t in fig["data"] if t.get("hoverinfo") == "skip"]
    assert [t.get("mode") for t in skipped] == ["text", "markers"]
    labels = skipped[0]["text"]
    bars = [b for t in fig["data"] if t["type"] == "bar" for b in t["customdata"]]
    assert {b[1] for b in bars} <= set(labels)


def test_parser_on_a_small_table():
    text = ('<table><caption>C</caption><thead><tr><th scope="col">Date</th>'
            '<th scope="col">A (US$)</th></tr></thead><tbody><tr><th scope="row">d1</th>'
            '<td data-value="1.5">1.50</td></tr><tr><th scope="row">d2</th>'
            f'<td data-value="">{queries.NOT_AVAILABLE}</td></tr></tbody></table>')
    (t,) = Tables(text).tables
    assert t == {"caption": "C", "heads": ["Date", "A (US$)"],
                 "rows": [[("d1", None), ("1.50", "1.5")],
                          [("d2", None), (queries.NOT_AVAILABLE, "")]]}


def test_text_is_escaped():
    fig = {"data": [{"type": "bar", "x": ["<b>&</b>"], "y": [1.0], "name": "A<script>"}],
           "layout": {}}
    out = "".join(cd.figure_tables(fig, cd.CHARTS["trend-revenue"]))
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert Tables(out).tables[0]["rows"][0][0] == ("&", None)   # tags in labels dropped


# ------------------------------------------------------------------ the toggles in the app

def _walk(c):
    yield c
    kids = getattr(c, "children", None)
    for k in (kids if isinstance(kids, (list, tuple)) else [kids]):
        if hasattr(k, "to_plotly_json"):
            yield from _walk(k)


def test_every_graph_in_the_layout_has_a_show_data_toggle(wh):
    app = create_app(wh, llm=None)
    nodes = list(_walk(app.layout))
    graphs = [n.id for n in nodes if isinstance(n, dcc.Graph)]
    assert sorted(graphs) == sorted(cd.CHARTS)
    details = {n.id: n for n in nodes if isinstance(n, html.Details)}
    for g in graphs:
        d = details[f"{g}-details"]
        assert d.className == "chart-data" and d.open is False
        assert d.children[0].children[0] == "Show data"
        # Each callback rebuilds the table from the figure and the open state.
        key = f"{g}-data.children"
        assert key in app.callback_map
        assert [(i["id"], i["property"]) for i in app.callback_map[key]["inputs"]] == \
            [(g, "figure"), (f"{g}-summary", "n_clicks")]
        assert d.children[0].id == f"{g}-summary" and d.children[0].n_clicks == 0


def test_a_closed_toggle_builds_nothing(figures):
    spec = cd.CHARTS["dcf-tornado"]
    # Clicks on the summary: 0 and 2 closed, 1 and 3 open.
    for clicks in (None, 0, 2):
        assert cd.toggle_content(figures["dcf-tornado"], clicks, spec) is None
    assert cd.toggle_content(figures["dcf-tornado"], 3, spec) is not None
    md, source = cd.toggle_content(figures["dcf-tornado"], 1, spec)
    assert md.dangerously_allow_html is True and md.children.startswith("<table")
    assert source.children == ["Source: ", spec.source]
    assert cd.data_panel(None, spec).children == "This chart has no data to show."


def test_dupont_table(figures):
    # Coca-Cola's FY2025 row: ROE 45.969%, the equity multiplier 3.601x and
    # the tax burden 0.819 (worked by hand in tests/test_dupont.py); FY2016
    # has no FY2015 balance sheet, so ROE reads 'not available' with why.
    spec = cd.CHARTS["dupont-chart"]
    (t,) = read(figures["dupont-chart KO"], spec)
    assert t["heads"][:4] == ["Period", "Return on equity (%)", "Return on equity: Note",
                              "Net margin (%)"]
    fy25 = next(r for r in t["rows"] if r[0][0] == "FY2025")
    assert value(fy25[1]) == pytest.approx(45.9693, abs=5e-5)
    assert value(column_of(t, "Equity multiplier (times)", "FY2025")) == pytest.approx(3.6013, abs=5e-5)
    assert value(column_of(t, "Tax burden (ratio)", "FY2025")) == pytest.approx(0.8193, abs=5e-5)
    fy16 = t["rows"][0]
    assert fy16[0][0] == "FY2016" and fy16[1] == (queries.NOT_AVAILABLE, "")
    assert fy16[2][0] == "not available: no FY2015 balance sheet stored for the opening balance"
    assert t["rows"][-1][0][0] == "TTM"
    # JPMorgan tags no operating income: both five-step panels are gaps.
    (j,) = read(figures["dupont-chart JPM"], spec)
    assert all(r[t["heads"].index("Interest burden (ratio)")] == (queries.NOT_AVAILABLE, "")
               for r in j["rows"])


def column_of(table: dict, head: str, row: str):
    i = table["heads"].index(head)
    return next(r[i] for r in table["rows"] if r[0][0] == row)
