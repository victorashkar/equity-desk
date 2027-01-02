"""The navbar's company search: a text box that lists the companies matching
what is typed (company_search.py ranks them), at most eight, each with its
ticker, name, SIC division and latest close, and the crypto pairs with them.

The markup follows the ARIA combobox pattern with a list popup: the box is
labelled, controls the listbox (#nav-search-list) and says whether it is
open; each match is an option; a status region outside the popup announces
the count, or that nothing matched. assets/company_search.js gives the box
its combobox attributes (dcc.Input takes no ARIA props), opens and closes
the popup, and handles the keys: '/' anywhere focuses the box, the up and
down arrows move the active option (aria-activedescendant), Enter opens the
active option (the first if none is active) and Escape closes the popup.

Picking a company (Enter or a click) stores it in #nav-pick; the address
callback (views/navigation.py) opens it in the Company view (a crypto pair in
the Crypto tab) and writes ?ticker=<T> (?crypto=<T>) into the address, a new browser history entry, so Back returns
to the company before it. A crypto pair's button in the Watchlist is the same
pick.
"""

from __future__ import annotations

from dash import ALL, Input, Output, State, ctx, dcc, html
from dash.exceptions import PreventUpdate

from ..company_search import CRYPTO, CompanyFinder, Result
from .common import per_share

BOX_ID, PANEL_ID, LIST_ID, STATUS_ID, PICK_ID = (
    "nav-search", "nav-search-panel", "nav-search-list", "nav-search-status", "nav-pick")
OPTION = "nav-option"
LABEL = "Find a company by ticker, name or business line, or a crypto pair"


def search_box() -> html.Div:
    """The label, the box, its popup and the live region, for the navbar."""
    return html.Div([
        html.Label(LABEL, htmlFor=BOX_ID, className="visually-hidden"),
        dcc.Input(id=BOX_ID, type="text", value="", debounce=False, autoComplete="off",
                  spellCheck=False, placeholder="Search companies",
                  className="form-control form-control-sm ed-search-input"),
        html.Kbd("/", className="ed-search-key", title="Press / to search", **{"aria-hidden": "true"}),
        html.Div(id=PANEL_ID, className="ed-search-panel", children=panel_children(None)),
        html.Div(id=STATUS_ID, role="status", className="visually-hidden"),
        dcc.Store(id=PICK_ID, data=None),
    ], className="ed-search", id="nav-search-box")


def option(m, i: int) -> html.Li:
    # A pair is quoted in USDT, a company in dollars.
    text = f"{m.close:,.2f} USDT" if m.kind == CRYPTO and m.close is not None else per_share(m.close)
    close = (html.Span(text, className="ed-search-close",
                       title=f"Latest stored close, {m.close_date}")
             if m.close is not None else html.Span("no stored price", className="ed-search-close text-na"))
    return html.Li([
        html.Span([html.Span(m.ticker, className="ed-search-ticker"),
                   html.Span(m.name, className="ed-search-name")], className="ed-search-line"),
        html.Span([html.Span(m.division or "SIC division not available"),
                   html.Span(", ", className="visually-hidden"), close],
                  className="ed-search-line ed-search-meta"),
    ], id={"type": OPTION, "ticker": m.ticker}, role="option", className="ed-search-option",
       n_clicks=0, title=m.business_line or None, **{"aria-selected": "false", "data-index": str(i)})


def panel_children(result: Result | None) -> list:
    """What the popup holds: the count, the options and, for no match, the
    message. data-state on the first child ('idle', 'matches' or 'none')
    tells the script whether there is anything to open."""
    state = "idle" if result is None or not result.query.strip() else (
        "matches" if result.matches else "none")
    matches = result.matches if result and state == "matches" else []
    shown = (f"{len(matches)} of {result.total}" if result and result.total > len(matches)
             else str(len(matches)))
    return [
        html.Div(f"{shown} {'match' if result and result.total == 1 else 'matches'}"
                 if state == "matches" else "", className="ed-search-count",
                 **{"data-state": state, "aria-hidden": "true"}),
        html.Ul([option(m, i) for i, m in enumerate(matches)], id=LIST_ID, role="listbox",
                className="ed-search-list", hidden=state != "matches",
                **{"aria-label": "Matching companies and crypto pairs"}),
        html.P(result.message if state == "none" else "", className="ed-search-empty",
               hidden=state != "none"),
    ]


def search_update(finder: CompanyFinder, query: str | None) -> tuple[list, str]:
    """(popup children, live region text) for the text in the box."""
    result = finder.search(query)
    return panel_children(result), result.message


def pick(trigger, triggered: list[dict], last: dict | None) -> tuple[dict, str]:
    """(#nav-pick, the box's new text) for a click on an option, or on a crypto
    pair in the Watchlist. A redrawn
    list brings new options with n_clicks 0, which is not a pick. The counter
    makes picking the same company twice a change."""
    if not isinstance(trigger, dict) or not any(t["value"] for t in triggered):
        raise PreventUpdate
    return {"ticker": trigger.get("ticker") or trigger["symbol"], "n": (last or {}).get("n", 0) + 1}, ""


def register(app, finder: CompanyFinder) -> None:
    @app.callback(Output(PANEL_ID, "children"), Output(STATUS_ID, "children"),
                  Input(BOX_ID, "value"))
    def _search(query):
        return search_update(finder, query)

    @app.callback(Output(PICK_ID, "data"), Output(BOX_ID, "value"),
                  Input({"type": OPTION, "ticker": ALL}, "n_clicks"),
                  Input({"type": "wl-open", "symbol": ALL}, "n_clicks"), State(PICK_ID, "data"),
                  prevent_initial_call=True)
    def _pick(_, __, last):
        return pick(ctx.triggered_id, ctx.triggered, last)
