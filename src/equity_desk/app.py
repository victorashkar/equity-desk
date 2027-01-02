"""Dash app: lays out the tabs and wires their callbacks; views/ builds each tab's parts:

- Screener: range filters over every company and a scatter of the ones that pass, by SIC division;
  a test of the screen on past prices (cheapest, middle and most expensive third by a multiple).
- Company: statements, ratios, snapshot, price chart, a costed test of an indicator rule on past prices, ROE split into its DuPont parts, quality scores, the working capital cycle, where the cash went, ROIC against the WACC, trends and a revenue to free cash flow
  bridge, each multiple against its own month-end history, peers with reasons, and a DCF with
  sliders, the return on new capital they imply, the Treasury yield curve behind its rate, its beta regression, a waterfall of what moved the value, grid, football field, exit-multiple check, scenarios,
  tornado, a Monte Carlo of the value, 3D view, the credit rating behind its cost of debt, the statements projected behind it (finance filers: residual income); print: /summary/<T>.
- Crypto: a Binance pair's price chart, and the coin's supply, dilution and market value
  from CoinGecko once the user has fetched them with their own key (views/crypto.py).
- Compare: two to four companies side by side, the selection in the URL.
- Revisions: the largest changes between a figure's first and latest 10-K,
  splits apart; each revised figure in the Company view opens its history.
- Watchlist: stocks, ETFs and crypto with their changes and a sparkline, and a risk card
  (volatility, drawdown, beta to SPY and a correlation heatmap); from there to the
  weekly research reports, printable pages at /weekly/<week> (views/weekly.py).
- Library: 10-K and 10-Q filings and a TF-IDF search over their passages.
- Ask: the cited assistant (assistant.py).
- Learn: six lessons worked on the stored data and checked against the app
  (learn.py), and an 'explain' action on every statement line and ratio.
- A navbar search on every tab that opens a company by ticker, name or
  business line from the keyboard ('/' focuses it), the company in the URL.
- A dark/light theme switch the browser remembers; a first visit follows the
  system's light or dark setting.

Run:  python -m equity_desk.app   then open http://127.0.0.1:8050
"""

from __future__ import annotations

import argparse
from pathlib import Path

import dash_bootstrap_components as dbc
import duckdb
from dash import ALL, Dash, Input, Output, State, clientside_callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

from . import assistant as asst, compare as cmp, config, holdout, learn, queries
from . import peers as pr, search as srch, valuation as val, watchlist as wl
from . import company_search as finder_mod
from .views import company_search as search_view, risk as risk_view, simulation as sim_view, theme as theme_view
from .views import income_flow as flow_view
from .views import address as address_view, crypto as crypto_view
from .views import attribution as attribution_view, beta as beta_view, chart_data, countries as countries_view, download, dupont as dupont_view, history as history_view, projection as projection_view, quality as quality_view, rates as rates_view, scatter as scatter_view, summary as summary_view, terminal as terminal_view, working_capital as wc_view, capital_allocation as ca_view, credit as credit_view, economic_profit as ep_view, segments as seg_view, rules_backtest as rules_view, screen_backtest as screen_view, weekly as weekly_view
from .views.ask import ask_controls, ask_result
from .views.common import controls_and_result, page, tab_bar
from .views.compare import COMPARE_FIGURES, COMPARE_OUTPUTS, compare_panel, compare_view
from .views.theme import theme_name, theme_switch
from .views.company import (company_data_line, company_meta, company_view, filing_links,
                            no_price_figure, peers_card, price_figure, ratios_panel, snapshot_card,
                            statement_table)
from .views.football import football
from .views.dcf import DCF_IN, dcf_outputs, dcf_surface, overrides_from_sliders
from .views.learn import EXPLAIN_HINT, explain_result, learn_content, learn_controls
from .views.library import library_controls, library_filing_list, library_results
from .views.revisions import revision_detail, revisions_result, revisions_summary, revisions_view
from .views.residual import overrides_from_ri_sliders, ri_outputs
from .views.scenarios import dcf_scenarios
from .views.screener import screener_result, screener_view
from .views.navigation import open_from_link, trigger_of
from .views.trends import TREND_FIGURES, register_quarter_mode, trends_panel
from .views.watchlist import watchlist_action, watchlist_controls, watchlist_table, watchlist_view

NOTICE = ("Research and education only. Not investment advice. Figures come from SEC filings "
          "and public price feeds as of the retrieval dates below; missing figures are shown as "
          "missing, never estimated.")


def footer(con) -> html.Footer:
    fresh = queries.freshness(con)
    parts = [f"{t}: {n:,} rows, retrieved {r[:10]} ({a} days old)" for t, n, r, a in fresh]
    return html.Footer([html.Div(NOTICE, className="fw-semibold"),
                        html.Div(" | ".join(parts), className="small text-muted")],
                       className="mt-4 pt-3 border-top")


VIEWPORT = {"name": "viewport", "content": "width=device-width, initial-scale=1"}

# Tab id and label, in the order of the tab bar.
TABS = [("screener", "Screener"), ("company", "Company"), ("crypto", "Crypto"),
        ("compare", "Compare"), ("revisions", "Revisions"), ("watchlist", "Watchlist"),
        ("library", "Library"), ("ask", "Ask"), ("learn", "Learn")]


def layout(con, companies: list[dict], cov: queries.Coverage, symbol_options: list[dict],
           ask_mode: str, compare_default: list[str]) -> html.Div:
    """A skip link, the navbar with the theme switch and the company search,
    the tab bar, one view per tab (only the active one is shown) and the
    footer."""
    return page([
        # The navbar takes its colours from the design tokens (style.css), so
        # it follows the theme without a colour prop of its own.
        dbc.Navbar(dbc.Container([
            html.Div([dbc.NavbarBrand(html.H1("equity-desk"), className="fw-bold"),
                      html.Span("research terminal over SEC filings",
                                className="text-muted small d-none d-sm-inline")],
                     className="d-flex align-items-center ed-brand"),
            html.Div(theme_switch(), className="ed-theme"),
            # After the switch in the page order, so on a phone, where it
            # takes its own row below them, Tab still moves down the page.
            search_view.search_box(),
        ], fluid=True), id="navbar", color=None, className="mb-3 border-bottom ed-navbar"),
        dcc.Store(id="wl-version", data={"n": 0, "show": None}),
        dcc.Location(id="url", refresh=False),
        # The sliders' address on its way in and out (views/address.py).
        dcc.Store(id="valuation-address"),
        dcc.Store(id="valuation-query"),
        dcc.Store(id="valuation-own"),
    ], [
        tab_bar(TABS, "main-tab", "screener", className="mb-3"),
        screener_view(cov, queries.calendar_year(con)),
        revisions_view(),
        watchlist_view(symbol_options),
        controls_and_result("library-view", library_controls(companies), "lib-results", 4),
        controls_and_result("ask-view", ask_controls(companies, ask_mode), "ask-result", 4),
        controls_and_result("learn-view", learn_controls(companies), "learn-content", 3),
        company_view(companies, symbol_options, ask_mode != "extractive"),
        crypto_view.crypto_view(),
        compare_view(companies, compare_default),
        footer(con),
    ], [key for key, _ in TABS])


def create_app(db: duckdb.DuckDBPyConnection, watchlists: wl.WatchlistStore | None = None,
               llm="auto", rule_log: holdout.RuleLog | None = None) -> Dash:
    """Build the app. Callbacks run on server threads, so each one opens its own
    DuckDB cursor (a connection refuses concurrent calls). Watchlists are kept
    in `watchlists`, by default the SQLite file at config.WATCHLIST_DB, and
    the rule settings tried and holdouts opened in `rule_log` (config.RULE_LOG_DB). The Ask tab uses a
    local Ollama model when one is running (llm="auto"), else none."""
    con = db.cursor()
    # The viewport tag makes a phone lay the page out at its own width (375 px)
    # instead of shrinking a desktop-width page.
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
               assets_folder=str(Path(__file__).parent / "assets"), title="equity-desk",
               meta_tags=[VIEWPORT])
    # The theme is on <html> before the stylesheets load (views/theme.py).
    app.index_string = theme_view.index_string(app.index_string)
    companies = queries.companies(con)
    cov = queries.coverage(con)
    symbol_options = [{"label": f"{s} ({cls})", "value": s} for s, cls in queries.symbols(con)]
    store = watchlists or wl.WatchlistStore(config.WATCHLIST_DB, [o["value"] for o in symbol_options])
    # Peers are fitted once: the warehouse is read-only while the app runs.
    peer_model = pr.load(con)
    # The search index is built once, from every passage in the warehouse.
    passage_index = srch.PassageIndex.from_warehouse(con)
    assistant = asst.Assistant(con, passage_index,
                               llm=asst.detect_ollama() if llm == "auto" else llm)

    first = companies[0]["ticker"]
    default = [first, *[p.ticker for p in peer_model.peers.get(first, [])]][:cmp.MAX_COMPANIES]
    app.layout = layout(con, companies, cov, symbol_options, assistant.mode, default)
    chart_data.register(app)
    address_view.register(app, db)
    for view in (projection_view, history_view, scatter_view, attribution_view, sim_view, dupont_view, quality_view, wc_view, ca_view, beta_view, rates_view, countries_view, credit_view, ep_view, flow_view, seg_view, screen_view, crypto_view):
        view.register(app, db)
    for view in (download, summary_view, terminal_view):      # these also need each company's peers
        view.register(app, db, lambda t: [p.ticker for p in peer_model.peers.get(t, [])])
    weekly_view.register(app)
    rules_view.register(app, db, rule_log or holdout.RuleLog(config.RULE_LOG_DB),
                        assistant.llm)
    search_view.register(app, finder_mod.CompanyFinder(companies, queries.latest_closes(con), finder_mod.crypto_pairs()))
    _navigation_callbacks(app, {c["ticker"] for c in companies})
    _compare_callbacks(app, db, {c["ticker"]: c["name"] for c in companies})
    _watchlist_callbacks(app, db, store, {c["ticker"]: c["name"] for c in companies})
    risk_view.register(app, db, store)
    _library_and_ask_callbacks(app, db, passage_index, assistant)
    _screener_callbacks(app, db)
    _revisions_callbacks(app, db)
    _company_callbacks(app, db, companies, cov, peer_model, {o["value"] for o in symbol_options},
                       assistant)
    _learn_callbacks(app, db, assistant)
    return app


def _navigation_callbacks(app: Dash, known: set[str]) -> None:
    """Links into the Company and Compare tabs, the navbar search's pick, the
    tab switch and the theme switch."""
    @app.callback(Output("ticker", "value"), Output("main-tab", "active_tab"),
                  Output("compare-select", "value"), Output("url", "search"),
                  Output("trends-mode", "value"),
                  Input("url", "search"), Input("compare-select", "value"),
                  Input("trends-mode", "value"), Input("ticker", "value"),
                  Input("nav-pick", "data"), State("valuation-own", "data"))
    def _open_from_link(search, chosen, mode, ticker, picked, own=None):
        return open_from_link(trigger_of(ctx.triggered), search, chosen, mode, ticker, known, picked, own)

    views = [key for key, _ in TABS]

    @app.callback(*[Output(f"{v}-view", "style") for v in views], Input("main-tab", "active_tab"))
    def _switch_view(tab):
        return tuple(None if v == tab else {"display": "none"} for v in views)

    theme_view.register(app)     # the switch and data-bs-theme on <html>, in the browser


def _compare_callbacks(app: Dash, db, names: dict[str, str]) -> None:
    @app.callback(*[Output(i, "children") for i in COMPARE_OUTPUTS],
                  *[Output(i, "figure") for i in COMPARE_FIGURES],
                  Input("compare-select", "value"), Input("theme-light", "value"),
                  Input("reduced-motion", "data"))
    def _compare(tickers, light, reduced):
        return compare_panel(db.cursor(), tickers, names, theme_name(light) == "dark", bool(reduced))

    # The browser says whether the user asked for reduced motion; the charts'
    # transition is then zero (the CSS animations stop by media query).
    clientside_callback(
        """function(_) {
            return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        }""", Output("reduced-motion", "data"), Input("url", "pathname"))


def _watchlist_callbacks(app: Dash, db, store: wl.WatchlistStore, company_names: dict) -> None:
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


def _library_and_ask_callbacks(app: Dash, db, passage_index: srch.PassageIndex,
                               assistant: asst.Assistant) -> None:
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


def _screener_callbacks(app: Dash, db) -> None:
    @app.callback(Output("scr-table", "data"), Output("scr-count", "children"),
                  Input({"type": "scr-min", "metric": ALL}, "value"),
                  Input({"type": "scr-max", "metric": ALL}, "value"),
                  Input("scr-exclude-missing", "value"), Input("scr-table", "sort_by"),
                  Input("scr-period", "value"),
                  *(Input(f"scr-pct-{k}", "value") for k in ("ratio", "scope", "min", "max")))
    def _screen(mins, maxs, exclude, sort_by, period, *percentile):
        return screener_result(db.cursor(), mins, maxs, exclude, sort_by, period, *percentile)


def _revisions_callbacks(app: Dash, db) -> None:
    summary = revisions_summary(queries.revision_counts(db.cursor()))

    @app.callback(Output("rev-table", "data"), Output("rev-count", "children"),
                  Output("rev-summary", "children"), Input("rev-kind", "value"))
    def _revisions(kind):
        rows, count = revisions_result(db.cursor(), kind)
        return rows, count, summary


def _company_callbacks(app: Dash, db, companies: list[dict], cov: queries.Coverage,
                       peer_model: pr.PeerModel, priced: set[str],
                       assistant: asst.Assistant) -> None:
    """Everything that follows the Company tab's ticker: statements, ratios,
    snapshot, peers, the chart, the 'explain' panel and the DCF card."""
    by_ticker = {c["ticker"]: c for c in companies}

    @app.callback(Output("symbol", "value"), Input("ticker", "value"))
    def _follow_ticker(ticker):
        # A company without a stored price clears the dropdown and the chart
        # says so, rather than keep showing the previous symbol.
        return ticker if ticker in priced else None

    @app.callback(Output("company-data", "children"), Input("ticker", "value"))
    def _company_data(ticker):
        return company_data_line(ticker, cov, queries.has_filing_text(db.cursor(), ticker))

    @app.callback(Output("snapshot", "children"), Output("filings", "children"),
                  Output("peers", "children"), Input("ticker", "value"))
    def _company(ticker):
        con = db.cursor()
        return (snapshot_card(queries.valuation_snapshot(con, ticker), cov),
                filing_links(queries.filings(con, ticker)),
                peers_card(peer_model, ticker))

    @app.callback(Output("company-meta", "children"), Output("ratios", "children"),
                  Input("ticker", "value"), Input("statement-years", "value"),
                  Input("ratio-rank-basis", "value"))
    def _company_years(ticker, last, basis):
        con = db.cursor()
        years = queries.fiscal_years(con, ticker, last or 3)
        return (company_meta(by_ticker[ticker], years),
                ratios_panel(con, ticker, years, by_ticker[ticker]["name"], basis or "fy"))

    @app.callback(Output("dcf-result", "children"), Output("dcf-live", "children"),
                  Input("ticker", "value"), *DCF_IN)
    def _dcf(ticker, values, mid, sbc, synth):
        return dcf_outputs((i := val.company_inputs(db.cursor(), ticker)), overrides_from_sliders(values, mid, sbc, i, synth))

    @app.callback(Output("ri-result", "children"), Output("ri-live", "children"),
                  Input("ticker", "value"), Input({"type": "ri", "key": ALL}, "value"))
    def _ri(ticker, values):
        inputs = val.company_inputs(db.cursor(), ticker)
        return ri_outputs(inputs, overrides_from_ri_sliders(values, inputs))

    @app.callback(Output("dcf-football", "figure"), Output("dcf-football-detail", "children"),
                  Input("ticker", "value"), *DCF_IN,
                  Input("theme-light", "value"))
    def _dcf_football(ticker, values, mid, sbc, synth, light):
        con = db.cursor()
        return football(con, (i := val.company_inputs(con, ticker)), overrides_from_sliders(values, mid, sbc, i, synth),
                        [p.ticker for p in peer_model.peers.get(ticker, [])],
                        dark=theme_name(light) == "dark")

    @app.callback(Output("dcf-scenarios-box", "children"), Output("dcf-tornado", "figure"),
                  Output("dcf-tornado-note", "children"), Input("ticker", "value"),
                  *DCF_IN, Input("theme-light", "value"))
    def _dcf_scenarios(ticker, values, mid, sbc, synth, light):
        return dcf_scenarios((i := val.company_inputs(db.cursor(), ticker)), overrides_from_sliders(values, mid, sbc, i, synth),
                             dark=theme_name(light) == "dark")

    @app.callback(Output("dcf-surface", "figure"), Output("dcf-surface-note", "children"),
                  Input("ticker", "value"), *DCF_IN,
                  Input("dcf-surface-view", "value"), Input("theme-light", "value"))
    def _dcf_surface(ticker, values, mid, sbc, synth, view, light):
        return dcf_surface((i := val.company_inputs(db.cursor(), ticker)), overrides_from_sliders(values, mid, sbc, i, synth),
                           view, dark=theme_name(light) == "dark")

    @app.callback(Output("statement", "children"), Input("ticker", "value"),
                  Input("statement-tab", "active_tab"), Input("statement-years", "value"))
    def _statement(ticker, tab, last):
        con = db.cursor()
        years = queries.fiscal_years(con, ticker, last or 3)
        ttm = queries.latest_ttm(con, ticker) if tab != "per_share" else None
        return statement_table(queries.statement(con, ticker, tab, years, ttm), years,
                               queries.revisions(con, ticker, years),
                               ttm.header(tab) if ttm else None)

    @app.callback(Output("revision-detail", "children"), Output("revision-open", "data"),
                  Input({"type": "revision", "concept": ALL, "year": ALL}, "n_clicks"),
                  Input("ticker", "value"), Input("theme-light", "value"),
                  State("revision-open", "data"), prevent_initial_call=True)
    def _revision(clicks, ticker, light, opened):
        # As with explain: a new company clears the panel and a redrawn table's
        # markers (n_clicks 0) do nothing; a click opens that figure's history,
        # and the theme switch redraws an open one in the new colours.
        prop = [t["prop_id"] for t in ctx.triggered]
        if "ticker.value" in prop:
            return revision_detail(None, []), None
        trig = ctx.triggered_id
        if isinstance(trig, dict) and any(t["value"] for t in ctx.triggered):
            opened = {"concept": trig["concept"], "year": trig["year"]}
        elif not ("theme-light.value" in prop and opened):
            raise PreventUpdate
        con = db.cursor()
        row = queries.revision(con, ticker, opened["concept"], opened["year"])
        filings = queries.revision_filings(con, ticker, opened["concept"], opened["year"],
                                           row["tag"])
        return revision_detail(row, filings, dark=theme_name(light) == "dark"), opened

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

    @app.callback(*[Output(i, "figure") for i in TREND_FIGURES], Output("trends-note", "children"),
                  Output("bridge-period", "options"), Output("bridge-period", "value"),
                  Output("bridge", "figure"), Output("bridge-check", "children"), Input("ticker", "value"),
                  Input("theme-light", "value"), Input("bridge-period", "value"))
    def _trends(ticker, light, period):
        return trends_panel(db.cursor(), ticker, period, theme_name(light) == "dark",
                            ctx.triggered_id == "ticker")

    register_quarter_mode(app, db)

    @app.callback(Output("chart", "figure"), Input("symbol", "value"),
                  Input("indicators", "value"), Input("theme-light", "value"), Input("ticker", "value"))
    def _chart(symbol, shown, light, ticker):
        dark = theme_name(light) == "dark"
        if not symbol:
            return no_price_figure(ticker, cov, dark=dark)
        return price_figure(queries.price_history(db.cursor(), symbol), symbol, dark=dark, show=shown)


def _learn_callbacks(app: Dash, db, assistant: asst.Assistant) -> None:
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


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run the equity-desk web app")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--rebuild", action="store_true", help="rebuild the warehouse from the extract")
    args = ap.parse_args(argv)
    if args.rebuild or not config.DB_PATH.exists():
        from .warehouse import build
        build(library_dir=config.LIBRARY_DIR, local_dir=config.LOCAL_DIR).close()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    create_app(con).run(port=args.port, debug=False)


if __name__ == "__main__":
    main()
