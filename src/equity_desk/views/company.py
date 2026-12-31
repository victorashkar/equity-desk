"""Company view: statements, ratios, valuation snapshot, trends and the revenue
to free cash flow bridge, nearest peers, the price chart with indicators and
the DCF card (residual income card for finance filers)."""

from __future__ import annotations

from pathlib import Path

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html
from plotly.subplots import make_subplots

from .. import compare as cmp
from .. import indicators as ind
from .. import peers as pr
from .. import percentiles as pct
from .. import queries
from .. import working_capital as wc
from ..queries import fmt
from ..watchlist import Change
from . import theme
from .common import (FIN_TABLE, company_options, definition_list, empty_state, field_label, none_figure,
                     signed_pct, tab_bar)
from .chart_data import graph_with_data
from .dcf import dcf_card
from .dupont import dupont_card
from .quality import quality_card
from .working_capital import working_capital_card
from .capital_allocation import capital_allocation_card
from .economic_profit import economic_profit_card
from .history import history_card
from .projection import projection_card
from .learn import EXPLAIN_HINT, explain_result
from .overview import overview_section
from .residual import ri_card
from .rules_backtest import rule_test_section
from .segments import segment_card
from .revisions import revision_detail, revision_marker
from .trends import trends_card


YEAR_CHOICES = (3, 5, 10)
STATEMENTS = [("income", "Income statement"), ("balance", "Balance sheet"),
              ("cashflow", "Cash flow"), ("per_share", "Per share")]


def explain_button(kind: str, key: str) -> html.Button:
    """The 'explain' action on a statement line or ratio (learn.explain)."""
    return html.Button("explain", id={"type": "explain", "kind": kind, "key": key},
                       n_clicks=0, className="explain-btn", title="Explain this figure, with sources")


NO_TTM = "No TTM figure for this line: quarterly figures are loaded for revenue, costs, " \
         "operating and net income, tax, cash flow, capex and the balance sheet lines ratios use."


def _ttm_cell(value: str | None, source: str | None) -> html.Td:
    """The TTM column's cell: the figure with its quarters as the tooltip,
    'not available' with the reason, or empty for a line with no TTM version."""
    if value is None:
        return html.Td("", title=NO_TTM, className="text-end ttm-col")
    missing = value == queries.NOT_AVAILABLE
    return html.Td(value, title=source or "", className="text-end ttm-col"
                   + (" na-value" if missing else ""))


def _ttm_th(header: str) -> html.Th:
    """'TTM to 2026-10-02' as 'TTM' over 'to 2026-10-02', so the column stays narrow."""
    head, _, date = header.rpartition(" ")
    return html.Th([head, html.Br(), html.Span(date, className="text-nowrap")] if head else header, className="text-end ttm-col")


def statement_table(lines: list[queries.Line], years: list[int],
                    revised: dict[tuple[str, int], dict] | None = None,
                    ttm_header: str | None = None) -> dbc.Table:
    """The statement's lines by fiscal year. A figure a later 10-K changed
    (queries.revisions) gets a marker that opens its revision history. With
    `ttm_header`, a last column holds each line's trailing twelve months (or,
    on the balance sheet, its value at the latest quarter end)."""
    revised = revised or {}
    header = html.Thead(html.Tr([html.Th("Line item")] + [html.Th(f"FY{y}", className="text-end")
                                                           for y in years]
                                + ([_ttm_th(ttm_header)] if ttm_header else [])))
    body = []
    for line in lines:
        cells = [html.Td([html.Span(line.label, title=line.explain, className="explain"),
                          explain_button("concept", line.concept)])]
        for y in years:
            missing = line.values[y] == queries.NOT_AVAILABLE
            rev = revised.get((line.concept, y))
            content = [line.values[y], revision_marker(rev)] if rev else line.values[y]
            cells.append(html.Td(content, title=f"Source: {line.sources[y]}",
                                 className="text-end" + (" na-value" if missing else "")))
        if ttm_header:
            cells.append(_ttm_cell(line.ttm, line.ttm_source))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], **FIN_TABLE)


def ratio_table(rows: list[dict], years: list[int], ttm_header: str | None = None,
                strips: dict[str, pct.Strip] | None = None, name: str = "",
                days_rows: list[dict] | None = None) -> dbc.Table:
    """Ratios by fiscal year; with `ttm_header`, a last column of TTM ratios
    (balance sheet inputs at the latest quarter end), empty for a ratio with no
    TTM version; with `strips`, a column placing the company among its SIC
    division (percentiles.strips), empty for a ratio no company of the
    division has; `days_rows`, the working capital cycle's rows under the
    ratios (fiscal years only, not ranked)."""
    header = html.Thead(html.Tr([html.Th("Ratio")] + [html.Th(f"FY{y}", className="text-end")
                                                       for y in years]
                                + ([_ttm_th(ttm_header)] if ttm_header else [])
                                + ([html.Th("In its industry", className="strip-col")]
                                   if strips is not None else [])))
    body = [html.Tr([html.Td([html.Span(r["label"], title=r["formula"], className="explain"),
                              explain_button("ratio", r["ratio"])])] +
                    [_value_cell(r["values"].get(y, queries.NOT_AVAILABLE)) for y in years] +
                    ([_ttm_cell(r.get("ttm"), r.get("ttm_formula") or
                                "No TTM version of this ratio")] if ttm_header else []) +
                    ([strip_cell(strips.get(r["ratio"]), name)] if strips is not None else []))
            for r in rows]
    body += [working_capital_row(r, years, bool(ttm_header), strips is not None)
             for r in (days_rows or [])]
    return dbc.Table([header, html.Tbody(body)], **FIN_TABLE)


WC_NO_TTM = ("No TTM version: the working capital cycle is measured on fiscal-year balances "
             "averaged over two year ends")
WC_NOT_RANKED = "Not ranked in the industry strip"


def working_capital_row(r: dict, years: list[int], ttm: bool, strip: bool) -> html.Tr:
    """A days row of the ratio table (working_capital.table_rows): each cell
    with its formula and 10-K sources, or the reason it is not available, as
    its title."""
    cells = [html.Td(html.Span(r["label"], title=r["formula"], className="explain"))]
    for y in years:
        text, title = r["values"][y]
        cells.append(html.Td(text, title=title, className="text-end" + (
            " na-value" if text == queries.NOT_AVAILABLE else "")))
    if ttm:
        cells.append(html.Td("", title=WC_NO_TTM, className="text-end ttm-col"))
    if strip:
        cells.append(html.Td("", title=WC_NOT_RANKED, className="strip-col"))
    return html.Tr(cells, className="wc-row")


def ratios_panel(con, ticker: str, years: list[int], name: str, basis: str = "fy") -> dbc.Table:
    """The Company view's ratio table: the fiscal years, the latest TTM and a
    strip per ratio ranking the latest fiscal year (basis "fy") or TTM, then
    the working capital cycle's days (working_capital.py) by fiscal year."""
    ttm = queries.latest_ttm(con, ticker)
    return ratio_table(queries.ratios(con, ticker, years, ttm), years,
                       ttm.header("ratios") if ttm else None, pct.strips(con, ticker, basis), name,
                       wc.table_rows(con, ticker, years))


def strip_cell(strip: pct.Strip | None, name: str = "") -> html.Td:
    """A strip chart in a table cell: every ranked company of the division as
    a dot placed by its value (lowest left, highest right; a value beyond
    1.5 interquartile ranges from the middle half is a ring at the end), the
    median as a tick, this company as a larger accent dot, and its percentile
    as text.
    Each dot names its company and value on hover. Colours come from the
    design tokens through style.css, so the strip follows the theme switch."""
    if strip is None:
        return html.Td("", className="strip-col",
                       title="No company in this division reports this ratio")
    dots = [html.Span(className="strip-dot" + (" strip-beyond" if strip.beyond(v) else ""),
                      title=f"{t} {fmt(v, strip.kind)}"
                      + (" (beyond the strip's end)" if strip.beyond(v) else ""),
                      style={"left": f"{strip.position(v):.1f}%"})
            for t, v in strip.others if t != strip.ticker]
    marks = [html.Span(className="strip-median",
                       title=f"Median {fmt(strip.median, strip.kind)}",
                       style={"left": f"{strip.position(strip.median):.1f}%"})] + dots
    if strip.reason is None:
        marks.append(html.Span(className="strip-dot strip-self",
                               title=f"{strip.ticker} {fmt(strip.value, strip.kind)}",
                               style={"left": f"{strip.position(strip.value):.1f}%"}))
    return html.Td([html.Div(marks, className="strip", role="img",
                             **{"aria-label": strip.sentence(name or strip.ticker)}),
                    html.Div(strip.summary(), className="strip-text"
                             + (" na-value" if strip.reason or strip.percentile is None else ""))],
                   className="strip-col", title=strip.sentence(name or strip.ticker))


RANK_BASES = [{"label": "rank the latest fiscal year", "value": "fy"},
              {"label": "rank the TTM", "value": "ttm"}]


def _value_cell(value: str) -> html.Td:
    return html.Td(value, className="text-end" + (" na-value" if value == queries.NOT_AVAILABLE
                                                  else ""))


_SIC_RELATION_TEXT = {"sic4": "same SIC code", "sic2": "same SIC major group", None: "different"}


def company_meta(company: dict, years: list[int]) -> str:
    """The line under the ticker dropdown: name, SIC and the years shown."""
    return (f"{company['name']} | SIC {company['sic']} {company['sic_description']} | "
            f"fiscal years {years[0]}-{years[-1]} shown")


def filing_links(filings: list[dict]) -> list[html.Li]:
    """The Recent filings list, each linking to the filing on EDGAR."""
    return [html.Li(html.A(f"{f['form']} filed {f['filing_date']} ({f['accession']})",
                           href=f["url"], target="_blank"))
            for f in filings]


def peers_card(model: pr.PeerModel, ticker: str) -> dbc.Card:
    """The nearest peers by cosine similarity of standardised ratios (peers.py),
    each with its score, shared SIC and the ratios that make the two alike."""
    header = dbc.CardHeader(["Nearest peers by financial profile ", html.Span(
        f"(cosine similarity of {len(model.scales)} standardised ratios, latest fiscal year; "
        f"hover a row for the full reason)", className="small text-muted")])
    rows = pr.peer_table(model, ticker)
    if not rows:
        n = len(model.z.get(ticker, {}))
        return dbc.Card([header, dbc.CardBody(empty_state(
            f"No peers: the filings give {n} of the {len(model.scales)} ratios for this company's "
            f"latest fiscal year, and a comparison needs at least {model.min_shared} that both "
            "companies report. Missing ratios are not filled in.",
            "its statements and the ratios its 10-Ks do give, above."))])
    head = html.Thead(html.Tr([html.Th(h) for h in
                               ("#", "Peer", "Industry (SIC)", "SIC", "Similarity", "Most alike on")]))
    body = [html.Tr([html.Td(r["rank"]),
                     html.Td(dcc.Link(f"{r['ticker']} {r['name']}", href=f"/?ticker={r['ticker']}")),
                     html.Td(f"{r['industry']} ({r['sic']})"),
                     html.Td(_SIC_RELATION_TEXT[r["sic_relation"]]),
                     html.Td(f"{r['similarity']:.2f}", className="text-end"),
                     html.Td(", ".join(r["top_ratios"]))], title=r["reason"])
            for r in rows]
    # Opens the Compare tab with this company and its nearest peers (four in all).
    link = dcc.Link(f"Compare {ticker} with {', '.join(r['ticker'] for r in rows[:cmp.MAX_COMPANIES - 1])}",
                    href=cmp.peers_link(ticker, [r["ticker"] for r in rows]),
                    id="peers-compare-link", className="small")
    return dbc.Card([header, dbc.CardBody([
        dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "className": "fin-table mb-2"}),
        link])])


def snapshot_card(snap: dict | None, cov: queries.Coverage | None = None,
                  year: Change | None = None) -> dbc.Card:
    """The multiples at the latest close; `year` is the close's change over
    one year (watchlist.quote), the figure the overview prints."""
    if snap is None:
        text = "No price for this company in the stored data, so its close, market cap, P/E, " \
               "EV/EBIT and free cash flow yield are not available."
        if cov is not None:
            text += " " + cov.price_sentence()
        return dbc.Card([dbc.CardHeader("Valuation snapshot"),
                         dbc.CardBody(empty_state(text, "XBRL fundamentals: the statements and ratios.",
                                                  "snapshot-none"))])
    shares = f"{fmt(snap['shares'], 'shares')} (cover page, {snap['shares_as_of']})"
    if snap.get("shares_split_factor", 1.0) != 1.0:
        shares += f", x {snap['shares_split_factor']:.4g} for the splits since"
    eps = f"FY{snap['fiscal_year']} diluted EPS"
    if snap.get("eps_split_factor", 1.0) != 1.0:
        eps += f" / {snap['eps_split_factor']:.4g} for the splits since the 10-K"
    items = [
        ("Close", f"${snap['price']:,.2f} on {snap['price_date']}"),
        ("Change in 1 year", f"{signed_pct(year.pct)} from ${year.base_close:,.2f} on {year.base_date}"
         if year else queries.NOT_AVAILABLE),
        ("Shares outstanding", shares),
        ("Market cap", fmt(snap["market_cap"], "usd")),
        ("Enterprise value", fmt(snap["enterprise_value"], "usd")),
        (f"P/E ({eps})", fmt(snap["pe"], "x")),
        (f"EV / EBIT (FY{snap['fiscal_year']})", fmt(snap["ev_ebit"], "x")),
        ("Free cash flow yield", fmt(snap["fcf_yield"], "pct")),
    ]
    return dbc.Card([
        dbc.CardHeader("Valuation snapshot"),
        dbc.CardBody(definition_list(items, "snapshot mb-0")),
    ])


INDICATOR_OPTIONS = [
    {"label": f"{ind.SMA_OVERLAY}-day SMA", "value": "sma"},
    {"label": f"Bollinger bands ({ind.BOLLINGER_PERIOD}, {ind.BOLLINGER_K:g} sigma)", "value": "bollinger"},
    {"label": f"RSI ({ind.RSI_PERIOD}, Wilder)", "value": "rsi"},
    {"label": f"MACD ({ind.MACD_FAST}, {ind.MACD_SLOW}, {ind.MACD_SIGNAL})", "value": "macd"},
]
DEFAULT_INDICATORS = ["sma", "rsi", "macd"]
PRICE_HEIGHT, PANEL_HEIGHT = 420, 160


def company_data_line(ticker: str, cov: queries.Coverage, text_filings: int) -> str:
    """What is stored for one company. Every company has XBRL fundamentals;
    prices and filing text exist only for some, and the line says which."""
    price = ("daily prices stored" if ticker in cov.priced else
             f"no stored prices ({len(cov.priced)} of the {cov.companies} companies have them), "
             "so the chart, valuation snapshot and price in the DCF "
             "are not available")
    text = (f"filing text of {text_filings} filing{'s' if text_filings != 1 else ''} in the Library"
            if text_filings else "no filing text loaded, so the Library and Ask tab have no "
            "passages for it")
    return f"Stored for {ticker}: XBRL fundamentals; {price}; {text}."


def no_price_figure(ticker: str, cov: queries.Coverage, dark: bool = True) -> go.Figure:
    """An empty chart that says why, instead of keeping another symbol's prices."""
    fig = none_figure(dark)
    fig.update_layout(height=160, annotations=[dict(
        text=f"No stored price for {ticker}.<br>" + cov.price_sentence().replace(" and for ", "<br>and for "),
        xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False, font_size=13)])
    return fig


def price_figure(rows: list[tuple], symbol: str, dark: bool = True,
                 show: list[str] | tuple[str, ...] = tuple(DEFAULT_INDICATORS)) -> go.Figure:
    """Candlestick chart with optional overlays (SMA, Bollinger) on the price
    panel and one panel each below it for RSI and MACD."""
    show = set(show or ())
    t = theme.theme_tokens(theme.figure_theme(dark))
    panels = [p for p in ("rsi", "macd") if p in show]
    n_rows = 1 + len(panels)
    height = PRICE_HEIGHT + PANEL_HEIGHT * len(panels)
    fig = make_subplots(rows=n_rows, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                        row_heights=[PRICE_HEIGHT] + [PANEL_HEIGHT] * len(panels),
                        subplot_titles=[f"{symbol} daily"] + [
                            {"rsi": f"RSI ({ind.RSI_PERIOD})",
                             "macd": f"MACD ({ind.MACD_FAST}, {ind.MACD_SLOW}, {ind.MACD_SIGNAL})"}[p]
                            for p in panels])
    if rows:
        d, o, h, lo, c, _ = zip(*rows)
        fig.add_trace(go.Candlestick(x=d, open=o, high=h, low=lo, close=c, name=symbol), row=1, col=1)
        if "bollinger" in show:
            b = ind.bollinger(c)
            band = dict(color=t["chart-band"], width=1)
            fig.add_trace(go.Scatter(x=d, y=b.upper, name="Upper band", line=band), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.lower, name="Lower band", line=band, fill="tonexty",
                                     fillcolor=theme.rgba(t["chart-band"], 0.12)), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.middle, name=f"SMA {ind.BOLLINGER_PERIOD}",
                                     line=dict(color=t["chart-band"], width=1, dash="dot")),
                          row=1, col=1)
        if "sma" in show:
            fig.add_trace(go.Scatter(x=d, y=ind.sma(c, ind.SMA_OVERLAY), name=f"SMA {ind.SMA_OVERLAY}",
                                     line=dict(color=t["chart-1"], width=1.5)), row=1, col=1)
        for r, panel in enumerate(panels, start=2):
            if panel == "rsi":
                fig.add_trace(go.Scatter(x=d, y=ind.rsi(c), name=f"RSI {ind.RSI_PERIOD}",
                                         line=dict(color=t["chart-2"], width=1.5)), row=r, col=1)
                for level in (ind.RSI_OVERSOLD, ind.RSI_OVERBOUGHT):
                    fig.add_hline(y=level, line=dict(color=t["chart-band"], width=1, dash="dash"), row=r, col=1)
                fig.update_yaxes(range=[0, 100], tickvals=[ind.RSI_OVERSOLD, 50, ind.RSI_OVERBOUGHT],
                                 row=r, col=1)
            else:
                m = ind.macd(c)
                colors = [t["positive"] if v is not None and v >= 0 else t["negative"] for v in m.histogram]
                fig.add_trace(go.Bar(x=d, y=m.histogram, name="Histogram", marker_color=colors),
                              row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.macd, name="MACD",
                                         line=dict(color=t["chart-3"], width=1.5)), row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.signal, name="Signal",
                                         line=dict(color=t["chart-4"], width=1.5)), row=r, col=1)
    fig.update_xaxes(rangeslider_visible=False)
    fig.update_layout(
        template=theme.plotly_template(theme.figure_theme(dark)),
        margin=dict(l=40, r=10, t=30, b=30), height=height, showlegend=False,
        hovermode="x unified",
    )
    fig.update_annotations(x=0.01, xanchor="left", font_size=theme.px(t["text-sm"]),
                           font_color=t["muted"])
    return fig


# The Company view's sections, in page order: the id of the element each link
# of the section menu moves to, and the link's text. The residual income card
# replaces the DCF and Projection cards for a finance filer; assets/sections.js
# hides the links of whichever is not shown.
SECTIONS = [("overview", "Overview"), ("statements-section", "Statements"), ("price-section", "Price"),
            ("rule-test", "Rule test"),
            ("seg-card", "Segments"), ("dupont-card", "DuPont"), ("quality-card", "Quality"),
            ("wc-card", "Working capital"), ("ca-card", "Capital allocation"),
            ("ep-card", "Return on capital"),
            ("trends-card", "Trends"),
            ("history-card", "Valuation history"), ("peers", "Peers"), ("dcf-card", "DCF"),
            ("projection-card", "Projection"), ("ri-card", "Residual income")]


def section_menu() -> html.Nav:
    """The sticky menu of jump links to each section. assets/sections.js moves
    the focus to the section a link names, scrolls to it (smoothly unless the
    user asks for reduced motion) and marks the section in view with
    aria-current as the page scrolls."""
    return html.Nav(html.Ul([html.Li(html.A(label, href=f"#{target}", className="ed-sections-link",
                                            **{"data-target": target}))
                             for target, label in SECTIONS], className="ed-sections-list"),
                    id="company-sections", className="ed-sections",
                    **{"aria-label": "Sections of the Company view"})


def card_heights() -> str:
    """The height of every section for every company at 375, 768 and 1280 px
    (scripts/measure_heights.py), for the skeletons of assets/loading.js."""
    path = Path(__file__).with_name("card_heights.json")
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def company_view(companies: list[dict], symbol_options: list[dict]) -> html.Div:
    """The Company tab: the overview (views/overview.py), then statements and ratios on the left,
    the price chart and valuation snapshot on the right, the rule test under them, then the DuPont parts of ROE, the earnings quality and
    distress scores, the working capital cycle, the capital allocation, the trends and bridge, the
    valuation history, the nearest peers and the DCF card, under a sticky menu
    of jump links to each of them."""
    return html.Div(id="company-view", className="ed-view", **{"data-heights": card_heights()}, children=[
        dbc.Row([
            dbc.Col([field_label("Company", "ticker"),
                     dcc.Dropdown(id="ticker", clearable=False, value=companies[0]["ticker"],
                                  options=company_options(companies))], md=4),
            dbc.Col([html.Div(id="company-meta", className="small text-muted pt-2"),
                     html.Div(id="company-data", className="small text-muted"),
                     # The printable one-page summary; its href follows the
                     # ticker and the theme (app._summary_link).
                     html.A("Printable one-page summary", id="summary-link", href="/summary/",
                            target="_blank", className="small"),
                     # What the address asked for and did not get (address.py).
                     html.Div(id="address-note", role="status", **{"aria-live": "polite"})], md=8),
        ], className="mb-3"),
        section_menu(),
        overview_section(),
        html.P(id="company-loading", role="status", className="visually-hidden",
               **{"aria-live": "polite"}),
        dbc.Row(className="mt-3", children=[
            dbc.Col([
                tab_bar(STATEMENTS, "statement-tab", "income"),
                # Later 10-Ks mostly revise older years, so more years show more
                # revision markers.
                dbc.RadioItems(id="statement-years", value=3, inline=True,
                               className="small mt-2", options=[
                                   {"label": f"last {n} years", "value": n} for n in YEAR_CHOICES]),
                html.Div(id="statement", className="mt-2"),
                dcc.Store(id="revision-open"),
                html.Div(revision_detail(None, []), id="revision-detail", className="mt-2"),
                html.Div(id="ratios-section", children=[
                    html.H6("Ratios (hover a name for its formula)", className="mt-3"),
                    dbc.RadioItems(id="ratio-rank-basis", value="fy", inline=True,
                                   className="small", options=RANK_BASES),
                    html.P("Each strip is the company's SIC division: one dot per company, "
                           "lowest value left, highest right (a ring at an end is a value far "
                           "beyond the rest), the tick the median, this company the larger dot. "
                           "The percentile is where its value sits (0 lowest, 100 highest), not "
                           "whether it is good.", className="small text-muted mb-1"),
                    html.Div(id="ratios"),
                ]),
                html.Div(explain_result(None, EXPLAIN_HINT), id="explain-result",
                         className="mt-2"),
            ], lg=5, xl=6, id="statements-section", className="ed-section"),
            dbc.Col([
                field_label("Symbol on the price chart", "symbol"),
                dcc.Dropdown(id="symbol", options=symbol_options, clearable=False,
                             value=symbol_options[0]["value"]),
                field_label("Indicators", "indicators"),
                dbc.Checklist(id="indicators", options=INDICATOR_OPTIONS,
                              value=DEFAULT_INDICATORS, inline=True, className="small mt-2"),
                graph_with_data("chart", {"displaylogo": False}),
                dbc.Row([
                    dbc.Col(html.Div(id="snapshot"), md=6),
                    dbc.Col([html.H6("Recent filings"),
                             html.Ul(id="filings", className="small")], md=6),
                ], className="mt-2"),
            ], lg=7, xl=6, id="price-section", className="ed-section"),
        ]),
        # Under the price chart and across the page: its ledger needs the width.
        rule_test_section(),
        # One column below 1200 px, two from there, the wide cards across both
        # (style.css .ed-cards).
        html.Div(className="ed-cards", children=[
            # What the company sells and where comes first, across both columns.
            html.Div(segment_card(), className="ed-wide"),
            dupont_card(),
            quality_card(),
            working_capital_card(),
            capital_allocation_card(),
            economic_profit_card(),
            # The Trends, DCF and residual income cards take both columns
            # (.ed-wide): their charts and tables need the width.
            html.Div(trends_card(), className="ed-wide"),
            history_card(),
            html.Div(id="peers", className="mt-3"),
            # A finance filer (SIC 60 to 67) gets the residual income card instead
            # of the DCF card (views/residual.card_styles).
            html.Div([dcf_card(), projection_card()], id="dcf-card-box", className="ed-wide"),
            html.Div(ri_card(), id="ri-card-box", className="ed-wide", style={"display": "none"}),
        ]),
    ])
