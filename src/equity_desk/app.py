"""Dash app: lays out the tabs and wires their callbacks. The parts of each
tab are built in views/ (one module per tab, see views/__init__.py):

- Screener: range filters over the latest fiscal year of every company.
- Company: statements, ratios, valuation snapshot, chart with indicators, the
  nearest peers by financial profile with the reason for each, and a DCF with
  assumption sliders, sensitivity grid, peer check and a 3D value surface with
  the price drawn as a plane (surface.py).
- Watchlist: named lists of stocks, ETFs and crypto with their changes and a
  sparkline.
- Library: 10-K and 10-Q filings with their dates and links, and a TF-IDF
  search over their passages.
- Ask: the cited assistant (assistant.py).
- Learn: six short lessons whose worked examples are computed from the stored
  data and checked against the app's own figures (learn.py), with an 'explain'
  action on every statement line and ratio that answers in the assistant's
  cited mode.
- A dark/light theme switch the browser remembers.

Run:  python -m equity_desk.app   then open http://127.0.0.1:8050
"""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import duckdb
from dash import ALL, Dash, Input, Output, State, clientside_callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

from . import assistant as asst
from . import config, learn, queries
from . import peers as pr
from . import search as srch
from . import valuation as val
from . import watchlist as wl
from .views.ask import ask_controls, ask_result
from .views.common import DEFAULT_THEME, THEMES, theme_name, theme_switch
from .views.company import (DEFAULT_INDICATORS, INDICATOR_OPTIONS, STATEMENTS, company_data_line,
                            no_price_figure, peers_card, price_figure, ratio_table, snapshot_card,
                            statement_table)
from .views.dcf import SURFACE_VIEWS, dcf_panel, dcf_sliders, dcf_surface, slider_state
from .views.learn import EXPLAIN_HINT, explain_result, learn_content, learn_controls
from .views.library import library_controls, library_filing_list, library_results
from .views.screener import screener_filters, screener_result, screener_table
from .views.watchlist import watchlist_action, watchlist_controls, watchlist_table

NOTICE = ("Research and education only. Not investment advice. Figures come from SEC filings "
          "and public price feeds as of the retrieval dates below; missing figures are shown as "
          "missing, never estimated.")


def footer(con) -> html.Footer:
    fresh = queries.freshness(con)
    parts = [f"{t}: {n:,} rows, retrieved {r[:10]} ({a} days old)" for t, n, r, a in fresh]
    return html.Footer([html.Div(NOTICE, className="fw-semibold"),
                        html.Div(" | ".join(parts), className="small text-muted")],
                       className="mt-4 pt-3 border-top")


def create_app(db: duckdb.DuckDBPyConnection, watchlists: wl.WatchlistStore | None = None,
               llm="auto") -> Dash:
    """Build the app. Callbacks run on server threads, so each one opens its own
    DuckDB cursor (a connection refuses concurrent calls). Watchlists are kept
    in `watchlists`, by default the SQLite file at config.WATCHLIST_DB. The Ask tab uses a
    local Ollama model when one is running (llm="auto"), else none."""
    con = db.cursor()
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
               assets_folder=str(Path(__file__).parent / "assets"), title="equity-desk")
    # Start in the default theme before the switch's remembered value is read,
    # so a dark-theme user does not see a white flash on load.
    app.index_string = app.index_string.replace(
        "<html>", f'<html data-bs-theme="{THEMES[DEFAULT_THEME]["bootstrap"]}">')
    companies = queries.companies(con)
    cov = queries.coverage(con)
    symbol_options = [{"label": f"{s} ({cls})", "value": s} for s, cls in queries.symbols(con)]
    store = watchlists or wl.WatchlistStore(config.WATCHLIST_DB, [o["value"] for o in symbol_options])
    company_names = {c["ticker"]: c["name"] for c in companies}
    # Peers are fitted once: the warehouse is read-only while the app runs.
    peer_model = pr.load(con)
    # The search index is built once, from every passage in the warehouse.
    passage_index = srch.PassageIndex.from_warehouse(con)
    assistant = asst.Assistant(con, passage_index,
                               llm=asst.detect_ollama() if llm == "auto" else llm)

    app.layout = html.Div([
        dbc.Navbar(dbc.Container([
            html.Div([dbc.NavbarBrand("equity-desk", className="fw-bold"),
                      html.Span("research terminal over SEC filings", className="text-muted small")],
                     className="d-flex align-items-center"),
            theme_switch(),
        ], fluid=True), id="navbar", color=THEMES[DEFAULT_THEME]["navbar"][0],
            dark=THEMES[DEFAULT_THEME]["navbar"][1], className="mb-3 border-bottom"),
        dcc.Store(id="wl-version", data={"n": 0, "show": None}),
        dcc.Location(id="url", refresh=False),
        dbc.Container([
            dbc.Tabs([dbc.Tab(label="Screener", tab_id="screener"),
                      dbc.Tab(label="Company", tab_id="company"),
                      dbc.Tab(label="Watchlist", tab_id="watchlist"),
                      dbc.Tab(label="Library", tab_id="library"),
                      dbc.Tab(label="Ask", tab_id="ask"),
                      dbc.Tab(label="Learn", tab_id="learn")],
                     id="main-tab", active_tab="screener", className="mb-3"),
            html.Div(id="screener-view", children=dbc.Row([
                dbc.Col([html.H6("Filters (latest fiscal year)"), screener_filters()], lg=3),
                dbc.Col([html.Div(id="scr-count", className="small text-muted mb-2"),
                         screener_table(),
                         html.P("P/E, EV/EBIT and free cash flow yield need a price. "
                                + cov.price_sentence() + " For the other "
                                f"{cov.companies - len(cov.priced)} companies these three "
                                "columns read 'not available'.",
                                className="small text-muted mt-2", id="scr-price-note")], lg=9),
            ])),
            html.Div(id="watchlist-view", children=dbc.Row([
                dbc.Col(watchlist_controls(symbol_options), lg=3),
                dbc.Col(html.Div(id="wl-table"), lg=9),
            ])),
            html.Div(id="library-view", children=dbc.Row([
                dbc.Col(library_controls(companies), lg=4),
                dbc.Col(html.Div(id="lib-results"), lg=8),
            ])),
            html.Div(id="ask-view", children=dbc.Row([
                dbc.Col(ask_controls(companies, assistant.mode), lg=4),
                dbc.Col(html.Div(id="ask-result"), lg=8),
            ])),
            html.Div(id="learn-view", children=dbc.Row([
                dbc.Col(learn_controls(companies), lg=3),
                dbc.Col(html.Div(id="learn-content"), lg=9),
            ])),
            html.Div(id="company-view", children=[
                dbc.Row([
                    dbc.Col(dcc.Dropdown(
                        id="ticker", clearable=False, value=companies[0]["ticker"],
                        options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                                 for c in companies]), md=4),
                    dbc.Col([html.Div(id="company-meta", className="small text-muted pt-2"),
                             html.Div(id="company-data", className="small text-muted")], md=8),
                ], className="mb-3"),
                dbc.Row([
                    dbc.Col([
                        dbc.Tabs([dbc.Tab(label=label, tab_id=key) for key, label in STATEMENTS],
                                 id="statement-tab", active_tab="income"),
                        html.Div(id="statement", className="mt-2"),
                        html.H6("Ratios (hover a name for its formula)", className="mt-3"),
                        html.Div(id="ratios"),
                        html.Div(explain_result(None, EXPLAIN_HINT), id="explain-result",
                                 className="mt-2"),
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
                html.Div(id="peers", className="mt-3"),
                dbc.Card([
                    dbc.CardHeader(["DCF valuation ", html.Span(
                        "(five years of free cash flow plus a terminal value; hover an "
                        "assumption for its meaning)", className="small text-muted")]),
                    dbc.CardBody([dbc.Row([
                        dbc.Col(dcf_sliders(), lg=4),
                        dbc.Col(html.Div(id="dcf-result"), lg=8),
                    ]), dbc.Row(dbc.Col([
                        html.H6("3D view: value per share against the price", className="mt-3"),
                        dbc.RadioItems(id="dcf-surface-view", options=SURFACE_VIEWS,
                                       value="rate_growth", inline=True, className="small"),
                        dcc.Graph(id="dcf-surface", config={"displaylogo": False}),
                        html.P(id="dcf-surface-note", className="small"),
                    ]))]),
                ], className="mt-3"),
            ]),
            footer(con),
        ], fluid=True),
    ], className="min-vh-100")

    priced = {o["value"] for o in symbol_options}
    known = {c["ticker"] for c in companies}

    @app.callback(Output("ticker", "value"), Output("main-tab", "active_tab"),
                  Input("url", "search"))
    def _open_from_link(search):
        # Screener links are /?ticker=XYZ: open that company in the Company tab.
        ticker = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
        return (ticker, "company") if ticker in known else (no_update, no_update)

    views = ("screener", "company", "watchlist", "library", "ask", "learn")

    @app.callback(*[Output(f"{v}-view", "style") for v in views], Input("main-tab", "active_tab"))
    def _switch_view(tab):
        return tuple(None if v == tab else {"display": "none"} for v in views)

    # Bootstrap colour mode on <html>; runs in the browser, so no round trip.
    clientside_callback(
        """function(light) {
            document.documentElement.setAttribute('data-bs-theme', light ? 'light' : 'dark');
            return window.dash_clientside.no_update;
        }""",
        Output("theme-light", "id"), Input("theme-light", "value"))

    @app.callback(Output("navbar", "color"), Output("navbar", "dark"), Input("theme-light", "value"))
    def _navbar(light):
        return THEMES[theme_name(light)]["navbar"]

    @app.callback(Output("wl-version", "data"), Output("wl-message", "children"),
                  Input("wl-create", "n_clicks"), Input("wl-rename", "n_clicks"),
                  Input("wl-delete", "n_clicks"), Input("wl-add", "n_clicks"),
                  Input({"type": "wl-remove", "symbol": ALL}, "n_clicks"),
                  State("wl-select", "value"), State("wl-name", "value"),
                  State("wl-symbol", "value"), State("wl-version", "data"),
                  prevent_initial_call=True)
    def _watchlist_action(*args):
        selected, name, symbol, version = args[-4:]
        # Redrawing the table creates new Remove buttons, which fire this
        # callback with no click; only a real click changes anything.
        if not ctx.triggered or not ctx.triggered[0]["value"]:
            raise PreventUpdate
        shown, message = watchlist_action(store, ctx.triggered_id, selected, name, symbol)
        return {"n": (version or {}).get("n", 0) + 1, "show": shown}, message

    @app.callback(Output("wl-select", "options"), Output("wl-select", "value"),
                  Output("wl-table", "children"),
                  Input("wl-version", "data"), Input("wl-select", "value"),
                  Input("theme-light", "value"))
    def _watchlist_table(version, selected, light):
        # After a button press show the list the action names (a new or renamed
        # list); otherwise the one picked in the dropdown, or the first list.
        if ctx.triggered_id == "wl-version":
            selected = (version or {}).get("show")
        names = store.names()
        if selected not in names:
            selected = names[0] if names else None
        return (names, selected,
                watchlist_table(db.cursor(), store, selected, theme_name(light), company_names))

    @app.callback(Output("lib-filings", "children"), Input("lib-ticker", "value"))
    def _library_filings(ticker):
        return library_filing_list(queries.library_filings(db.cursor(), ticker))

    @app.callback(Output("lib-results", "children"), Input("lib-go", "n_clicks"),
                  Input("lib-query", "value"), Input("lib-ticker", "value"),
                  Input("lib-form", "value"), Input("lib-section", "value"))
    def _library_search(_, query, ticker, form, group):
        return library_results(passage_index, query, ticker, form, group)

    @app.callback(Output("ask-result", "children"), Input("ask-go", "n_clicks"),
                  State("ask-query", "value"), State("ask-ticker", "value"))
    def _ask(_, question, ticker):
        return ask_result(assistant.ask(question or "", ticker, con=db.cursor()))

    @app.callback(Output("scr-table", "data"), Output("scr-count", "children"),
                  Input({"type": "scr-min", "metric": ALL}, "value"),
                  Input({"type": "scr-max", "metric": ALL}, "value"),
                  Input("scr-exclude-missing", "value"), Input("scr-table", "sort_by"))
    def _screen(mins, maxs, exclude, sort_by):
        return screener_result(db.cursor(), mins, maxs, exclude, sort_by)

    @app.callback(Output("symbol", "value"), Input("ticker", "value"))
    def _follow_ticker(ticker):
        # Prices are stored for a few companies only; for the others the
        # dropdown is cleared and the chart says there is no stored price,
        # rather than keep showing the previous symbol.
        return ticker if ticker in priced else None

    @app.callback(Output("company-data", "children"), Input("ticker", "value"))
    def _company_data(ticker):
        return company_data_line(ticker, cov, queries.has_filing_text(db.cursor(), ticker))

    @app.callback(Output("company-meta", "children"), Output("snapshot", "children"),
                  Output("ratios", "children"), Output("filings", "children"),
                  Output("peers", "children"), Input("ticker", "value"))
    def _company(ticker):
        con = db.cursor()
        c = next(c for c in companies if c["ticker"] == ticker)
        years = queries.fiscal_years(con, ticker)
        meta = f"{c['name']} | SIC {c['sic']} {c['sic_description']} | fiscal years {years[0]}-{years[-1]} shown"
        links = [html.Li(html.A(f"{f['form']} filed {f['filing_date']} ({f['accession']})",
                                href=f["url"], target="_blank"))
                 for f in queries.filings(con, ticker)]
        return (meta, snapshot_card(queries.valuation_snapshot(con, ticker), cov),
                ratio_table(queries.ratios(con, ticker, years), years), links,
                peers_card(peer_model, ticker))

    @app.callback(Output({"type": "dcf", "key": ALL}, "value"),
                  Output({"type": "dcf-how", "key": ALL}, "children"),
                  Input("ticker", "value"))
    def _dcf_defaults(ticker):
        # A new company resets every slider to that company's defaults.
        return slider_state(val.company_inputs(db.cursor(), ticker))

    @app.callback(Output("dcf-result", "children"), Input("ticker", "value"),
                  Input({"type": "dcf", "key": ALL}, "value"))
    def _dcf(ticker, values):
        con = db.cursor()
        overrides = {s.key: (None if v is None else v / 100) for s, v in zip(val.SPECS, values)}
        return dcf_panel(val.company_inputs(con, ticker), overrides, con)

    @app.callback(Output("dcf-surface", "figure"), Output("dcf-surface-note", "children"),
                  Input("ticker", "value"), Input({"type": "dcf", "key": ALL}, "value"),
                  Input("dcf-surface-view", "value"), Input("theme-light", "value"))
    def _dcf_surface(ticker, values, view, light):
        overrides = {s.key: (None if v is None else v / 100) for s, v in zip(val.SPECS, values)}
        return dcf_surface(val.company_inputs(db.cursor(), ticker), overrides, view,
                           dark=theme_name(light) == "dark")

    @app.callback(Output("statement", "children"), Input("ticker", "value"),
                  Input("statement-tab", "active_tab"))
    def _statement(ticker, tab):
        con = db.cursor()
        years = queries.fiscal_years(con, ticker)
        return statement_table(queries.statement(con, ticker, tab, years), years)

    @app.callback(Output("learn-content", "children"), Input("learn-lesson", "value"),
                  Input("learn-ticker", "value"))
    def _learn(key, ticker):
        return learn_content(learn.lesson(db.cursor(), key, ticker))

    @app.callback(Output("learn-explain-result", "children"), Input("learn-explain-go", "n_clicks"),
                  State("learn-explain-key", "value"), State("learn-ticker", "value"),
                  prevent_initial_call=True)
    def _learn_explain(_, which, ticker):
        kind, key = which.split(":", 1)
        return explain_result(learn.explain(db.cursor(), assistant, kind, key, ticker))

    @app.callback(Output("explain-result", "children"),
                  Input({"type": "explain", "kind": ALL, "key": ALL}, "n_clicks"),
                  Input("ticker", "value"), prevent_initial_call=True)
    def _explain(clicks, ticker):
        # Re-drawn tables bring new buttons with n_clicks 0; only a real click explains.
        # A new company clears the panel.
        if any(t["prop_id"] == "ticker.value" for t in ctx.triggered):
            return explain_result(None, EXPLAIN_HINT)
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not any(t["value"] for t in ctx.triggered):
            raise PreventUpdate
        return explain_result(learn.explain(db.cursor(), assistant, trig["kind"], trig["key"], ticker))

    @app.callback(Output("chart", "figure"), Input("symbol", "value"),
                  Input("indicators", "value"), Input("theme-light", "value"), Input("ticker", "value"))
    def _chart(symbol, shown, light, ticker):
        if not symbol:
            return no_price_figure(ticker, cov, dark=theme_name(light) == "dark")
        return price_figure(queries.price_history(db.cursor(), symbol), symbol,
                            dark=theme_name(light) == "dark", show=shown)

    return app


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run the equity-desk web app")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--rebuild", action="store_true", help="rebuild the warehouse from the extract")
    args = ap.parse_args(argv)
    if args.rebuild or not config.DB_PATH.exists():
        from .warehouse import build
        build(library_dir=config.LIBRARY_DIR).close()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    create_app(con).run(port=args.port, debug=False)


if __name__ == "__main__":
    main()
