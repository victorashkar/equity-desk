"""Dash app: the Screener tab (range filters over the latest fiscal year of every
company) and the Company view (statements, ratios, valuation snapshot, chart with
indicators).

Run:  python -m equity_desk.app   then open http://127.0.0.1:8050
"""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import duckdb
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import ALL, Dash, Input, Output, dash_table, dcc, html, no_update

from . import config, queries
from . import screener as scr
from . import indicators as ind
from .queries import fmt

NOTICE = ("Research and education only. Not investment advice. Figures come from SEC filings "
          "and public price feeds as of the retrieval dates below; missing figures are shown as "
          "missing, never estimated.")

STATEMENTS = [("income", "Income statement"), ("balance", "Balance sheet"),
              ("cashflow", "Cash flow"), ("per_share", "Per share")]


def statement_table(lines: list[queries.Line], years: list[int]) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Line item")] + [html.Th(f"FY{y}", className="text-end")
                                                           for y in years]))
    body = []
    for line in lines:
        cells = [html.Td(html.Span(line.label, title=line.explain, className="explain"))]
        for y in years:
            missing = line.values[y] == queries.NOT_AVAILABLE
            cells.append(html.Td(line.values[y], title=f"Source: {line.sources[y]}",
                                 className="text-end" + (" text-muted fst-italic" if missing else "")))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], size="sm", hover=True, className="fin-table")


def ratio_table(rows: list[dict], years: list[int]) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Ratio")] + [html.Th(f"FY{y}", className="text-end")
                                                       for y in years]))
    body = [html.Tr([html.Td(html.Span(r["label"], title=r["formula"], className="explain"))] +
                    [html.Td(r["values"].get(y, queries.NOT_AVAILABLE), className="text-end")
                     for y in years]) for r in rows]
    return dbc.Table([header, html.Tbody(body)], size="sm", hover=True, className="fin-table")


def snapshot_card(snap: dict | None) -> dbc.Card:
    if snap is None:
        return dbc.Card(dbc.CardBody("No price for this company in the stored data."))
    items = [
        ("Close", f"${snap['price']:.2f} on {snap['price_date']}"),
        ("Shares outstanding", f"{fmt(snap['shares'], 'shares')} (cover page, {snap['shares_as_of']})"),
        ("Market cap", fmt(snap["market_cap"], "usd")),
        ("Enterprise value", fmt(snap["enterprise_value"], "usd")),
        (f"P/E (FY{snap['fiscal_year']} diluted EPS)", fmt(snap["pe"], "x")),
        (f"EV / EBIT (FY{snap['fiscal_year']})", fmt(snap["ev_ebit"], "x")),
        ("Free cash flow yield", fmt(snap["fcf_yield"], "pct")),
    ]
    return dbc.Card([
        dbc.CardHeader("Valuation snapshot"),
        dbc.CardBody(html.Dl([x for k, v in items for x in (html.Dt(k), html.Dd(v))],
                             className="snapshot mb-0")),
    ])


INDICATOR_OPTIONS = [
    {"label": f"{ind.SMA_OVERLAY}-day SMA", "value": "sma"},
    {"label": f"Bollinger bands ({ind.BOLLINGER_PERIOD}, {ind.BOLLINGER_K:g} sigma)", "value": "bollinger"},
    {"label": f"RSI ({ind.RSI_PERIOD}, Wilder)", "value": "rsi"},
    {"label": f"MACD ({ind.MACD_FAST}, {ind.MACD_SLOW}, {ind.MACD_SIGNAL})", "value": "macd"},
]
DEFAULT_INDICATORS = ["sma", "rsi", "macd"]
PRICE_HEIGHT, PANEL_HEIGHT = 420, 160


def price_figure(rows: list[tuple], symbol: str, dark: bool = True,
                 show: list[str] | tuple[str, ...] = tuple(DEFAULT_INDICATORS)) -> go.Figure:
    """Candlestick chart with optional overlays (SMA, Bollinger) on the price
    panel and one panel each below it for RSI and MACD."""
    show = set(show or ())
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
            band = dict(color="rgba(150,150,150,0.8)", width=1)
            fig.add_trace(go.Scatter(x=d, y=b.upper, name="Upper band", line=band), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.lower, name="Lower band", line=band, fill="tonexty",
                                     fillcolor="rgba(150,150,150,0.10)"), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.middle, name=f"SMA {ind.BOLLINGER_PERIOD}",
                                     line=dict(color="rgba(150,150,150,0.8)", width=1, dash="dot")),
                          row=1, col=1)
        if "sma" in show:
            fig.add_trace(go.Scatter(x=d, y=ind.sma(c, ind.SMA_OVERLAY), name=f"SMA {ind.SMA_OVERLAY}",
                                     line=dict(color="#f0a202", width=1.5)), row=1, col=1)
        for r, panel in enumerate(panels, start=2):
            if panel == "rsi":
                fig.add_trace(go.Scatter(x=d, y=ind.rsi(c), name=f"RSI {ind.RSI_PERIOD}",
                                         line=dict(color="#7e57c2", width=1.5)), row=r, col=1)
                for level in (ind.RSI_OVERSOLD, ind.RSI_OVERBOUGHT):
                    fig.add_hline(y=level, line=dict(color="gray", width=1, dash="dash"), row=r, col=1)
                fig.update_yaxes(range=[0, 100], tickvals=[ind.RSI_OVERSOLD, 50, ind.RSI_OVERBOUGHT],
                                 row=r, col=1)
            else:
                m = ind.macd(c)
                colors = ["#26a69a" if v is not None and v >= 0 else "#ef5350" for v in m.histogram]
                fig.add_trace(go.Bar(x=d, y=m.histogram, name="Histogram", marker_color=colors),
                              row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.macd, name="MACD",
                                         line=dict(color="#2962ff", width=1.5)), row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.signal, name="Signal",
                                         line=dict(color="#ff6d00", width=1.5)), row=r, col=1)
    fig.update_xaxes(rangeslider_visible=False)
    fig.update_layout(
        template="plotly_dark" if dark else "plotly_white",
        margin=dict(l=40, r=10, t=30, b=30), height=height, showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", hovermode="x unified",
    )
    fig.update_annotations(x=0.01, xanchor="left", font_size=13)
    return fig


UNIT_HINT = {"pct": "%", "x": "x"}


def screener_filters() -> html.Div:
    """One min/max pair per metric, grouped as growth, profitability, leverage
    and valuation. Percent metrics are typed in percent (15 = 15%)."""
    groups: dict[str, list] = {}
    for m in scr.METRICS:
        groups.setdefault(m.group, []).append(dbc.Row([
            dbc.Col(html.Label(m.label, className="small"), width=5),
            dbc.Col(dcc.Input(id={"type": "scr-min", "metric": m.key}, type="number", debounce=True,
                              placeholder="min", className="form-control form-control-sm"), width=3),
            dbc.Col(dcc.Input(id={"type": "scr-max", "metric": m.key}, type="number", debounce=True,
                              placeholder="max", className="form-control form-control-sm"), width=3),
            dbc.Col(html.Span(UNIT_HINT[m.kind], className="small text-muted"), width=1),
        ], className="g-1 mb-1 align-items-center"))
    blocks = [html.Div([html.H6(g, className="mt-2 mb-1")] + rows) for g, rows in groups.items()]
    return html.Div(blocks + [
        dcc.Checklist(id="scr-exclude-missing", inputClassName="me-1", className="small mt-2",
                      options=[{"label": "Drop companies whose value is not available for a "
                                         "filtered metric", "value": "exclude"}], value=[]),
        html.P("Otherwise a missing value never fails a filter: the company stays in the list "
               "and the cell reads 'not available'.", className="small text-muted mt-1"),
    ])


SCREENER_COLUMNS = (
    [{"name": "Ticker", "id": "ticker", "presentation": "markdown"},
     {"name": "Company", "id": "name"}, {"name": "Industry (SIC)", "id": "industry"},
     {"name": "Year", "id": "fiscal_year"}]
    + [{"name": m.label, "id": m.key} for m in scr.METRICS])


def screener_table() -> dash_table.DataTable:
    """Results table. Sorting is done on the server (sort_action='custom') so
    the numbers, not their formatted text, are compared and 'not available'
    always goes last."""
    missing_style = [{"if": {"filter_query": f'{{{m.key}}} = "{queries.NOT_AVAILABLE}"',
                             "column_id": m.key},
                      "fontStyle": "italic", "color": "#8b9bab"} for m in scr.METRICS]
    return dash_table.DataTable(
        id="scr-table", columns=SCREENER_COLUMNS, data=[], sort_action="custom", sort_mode="single",
        sort_by=[], page_size=25, markdown_options={"link_target": "_self"},
        style_table={"overflowX": "auto"},
        style_header={"backgroundColor": "#131a21", "color": "#d6dde6", "fontWeight": "600",
                      "whiteSpace": "normal", "height": "auto"},
        style_cell={"backgroundColor": "#151d25", "color": "#d6dde6", "border": "1px solid #243140",
                    "fontSize": "0.8rem", "padding": "0.2rem 0.4rem", "textAlign": "right",
                    "fontVariantNumeric": "tabular-nums"},
        style_cell_conditional=[{"if": {"column_id": c}, "textAlign": "left"}
                                for c in ("ticker", "name", "industry")]
        + [{"if": {"column_id": "name"}, "maxWidth": "180px", "overflow": "hidden",
            "textOverflow": "ellipsis"},
           {"if": {"column_id": "industry"}, "maxWidth": "160px", "overflow": "hidden",
            "textOverflow": "ellipsis"}],
        style_data_conditional=missing_style,
    )


def screener_result(con, mins: list, maxs: list, exclude: list | None,
                    sort_by: list | None) -> tuple[list[dict], str]:
    """Body of the screener callback: bounds as typed (in the order of
    scr.METRICS), the drop-missing checkbox and the table's sort_by."""
    filters = [scr.Filter(m.key, scr.parse_bound(lo, m.kind), scr.parse_bound(hi, m.kind))
               for m, lo, hi in zip(scr.METRICS, mins, maxs)]
    key, desc = "ticker", False
    if sort_by:
        key, desc = sort_by[0]["column_id"], sort_by[0]["direction"] == "desc"
    all_rows = scr.universe(con)
    rows = scr.sort_rows(scr.apply_filters(all_rows, filters, bool(exclude)), key, desc)
    active = [f for f in filters if f.active]
    with_gap = sum(any(r.get(f.metric) is None for f in active) for r in rows)
    summary = f"{len(rows)} of {len(all_rows)} companies"
    if active:
        summary += (f" pass {len(active)} filter{'s' if len(active) > 1 else ''}; "
                    f"{with_gap} of them lack a value for a filtered metric")
    return scr.display_rows(rows), summary + ". Click a ticker for its Company view."


def footer(con) -> html.Footer:
    fresh = queries.freshness(con)
    parts = [f"{t}: {n:,} rows, retrieved {r[:10]} ({a} days old)" for t, n, r, a in fresh]
    return html.Footer([html.Div(NOTICE, className="fw-semibold"),
                        html.Div(" | ".join(parts), className="small text-muted")],
                       className="mt-4 pt-3 border-top")


def create_app(db: duckdb.DuckDBPyConnection) -> Dash:
    """Build the app. Callbacks run on server threads, so each one opens its own
    DuckDB cursor (a connection refuses concurrent calls)."""
    con = db.cursor()
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
               assets_folder=str(Path(__file__).parent / "assets"), title="equity-desk")
    companies = queries.companies(con)
    symbol_options = [{"label": f"{s} ({cls})", "value": s} for s, cls in queries.symbols(con)]

    app.layout = html.Div([
        dbc.Navbar(dbc.Container([
            dbc.NavbarBrand("equity-desk", className="fw-bold"),
            html.Span("research terminal over SEC filings", className="text-muted small"),
        ], fluid=True), color="dark", dark=True, className="mb-3 border-bottom"),
        dcc.Location(id="url", refresh=False),
        dbc.Container([
            dbc.Tabs([dbc.Tab(label="Screener", tab_id="screener"),
                      dbc.Tab(label="Company", tab_id="company")],
                     id="main-tab", active_tab="screener", className="mb-3"),
            html.Div(id="screener-view", children=dbc.Row([
                dbc.Col([html.H6("Filters (latest fiscal year)"), screener_filters()], lg=3),
                dbc.Col([html.Div(id="scr-count", className="small text-muted mb-2"),
                         screener_table()], lg=9),
            ])),
            html.Div(id="company-view", children=[
                dbc.Row([
                    dbc.Col(dcc.Dropdown(
                        id="ticker", clearable=False, value=companies[0]["ticker"],
                        options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                                 for c in companies]), md=4),
                    dbc.Col(html.Div(id="company-meta", className="small text-muted pt-2"), md=8),
                ], className="mb-3"),
                dbc.Row([
                    dbc.Col([
                        dbc.Tabs([dbc.Tab(label=label, tab_id=key) for key, label in STATEMENTS],
                                 id="statement-tab", active_tab="income"),
                        html.Div(id="statement", className="mt-2"),
                        html.H6("Ratios (hover a name for its formula)", className="mt-3"),
                        html.Div(id="ratios"),
                    ], lg=5),
                    dbc.Col([
                        dcc.Dropdown(id="symbol", options=symbol_options, clearable=False,
                                     value=symbol_options[0]["value"]),
                        dcc.Checklist(id="indicators", options=INDICATOR_OPTIONS,
                                      value=DEFAULT_INDICATORS, inline=True,
                                      className="small mt-2", inputClassName="me-1",
                                      labelClassName="me-3"),
                        dcc.Graph(id="chart", config={"displaylogo": False}),
                        dbc.Row([
                            dbc.Col(html.Div(id="snapshot"), md=6),
                            dbc.Col([html.H6("Recent filings"),
                                     html.Ul(id="filings", className="small")], md=6),
                        ], className="mt-2"),
                    ], lg=7),
                ]),
            ]),
            footer(con),
        ], fluid=True),
    ], **{"data-bs-theme": "dark"}, className="min-vh-100")

    priced = {o["value"] for o in symbol_options}
    known = {c["ticker"] for c in companies}

    @app.callback(Output("ticker", "value"), Output("main-tab", "active_tab"),
                  Input("url", "search"))
    def _open_from_link(search):
        # Screener links are /?ticker=XYZ: open that company in the Company tab.
        ticker = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
        return (ticker, "company") if ticker in known else (no_update, no_update)

    @app.callback(Output("screener-view", "style"), Output("company-view", "style"),
                  Input("main-tab", "active_tab"))
    def _switch_view(tab):
        hidden = {"display": "none"}
        return (None, hidden) if tab == "screener" else (hidden, None)

    @app.callback(Output("scr-table", "data"), Output("scr-count", "children"),
                  Input({"type": "scr-min", "metric": ALL}, "value"),
                  Input({"type": "scr-max", "metric": ALL}, "value"),
                  Input("scr-exclude-missing", "value"), Input("scr-table", "sort_by"))
    def _screen(mins, maxs, exclude, sort_by):
        return screener_result(db.cursor(), mins, maxs, exclude, sort_by)

    @app.callback(Output("symbol", "value"), Input("ticker", "value"))
    def _follow_ticker(ticker):
        # Prices are stored for the five fixture companies only; for the others
        # the chart keeps the symbol it shows and the snapshot says no price.
        return ticker if ticker in priced else no_update

    @app.callback(Output("company-meta", "children"), Output("snapshot", "children"),
                  Output("ratios", "children"), Output("filings", "children"),
                  Input("ticker", "value"))
    def _company(ticker):
        con = db.cursor()
        c = next(c for c in companies if c["ticker"] == ticker)
        years = queries.fiscal_years(con, ticker)
        meta = f"{c['name']} | SIC {c['sic']} {c['sic_description']} | fiscal years {years[0]}-{years[-1]} shown"
        links = [html.Li(html.A(f"{f['form']} filed {f['filing_date']} ({f['accession']})",
                                href=f["url"], target="_blank"))
                 for f in queries.filings(con, ticker)]
        return (meta, snapshot_card(queries.valuation_snapshot(con, ticker)),
                ratio_table(queries.ratios(con, ticker, years), years), links)

    @app.callback(Output("statement", "children"), Input("ticker", "value"),
                  Input("statement-tab", "active_tab"))
    def _statement(ticker, tab):
        con = db.cursor()
        years = queries.fiscal_years(con, ticker)
        return statement_table(queries.statement(con, ticker, tab, years), years)

    @app.callback(Output("chart", "figure"), Input("symbol", "value"),
                  Input("indicators", "value"))
    def _chart(symbol, shown):
        return price_figure(queries.price_history(db.cursor(), symbol), symbol, show=shown)

    return app


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run the equity-desk web app")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--rebuild", action="store_true", help="rebuild the warehouse from the extract")
    args = ap.parse_args(argv)
    if args.rebuild or not config.DB_PATH.exists():
        from .warehouse import build
        build().close()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    create_app(con).run(port=args.port, debug=False)


if __name__ == "__main__":
    main()
