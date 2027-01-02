"""Watchlist tab: list controls, the table of changes and sparklines, and the
effect of each button."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import coingecko, queries
from .. import watchlist as wl
from . import theme as th
from .common import FIN_TABLE, field_label
from .theme import DEFAULT_THEME


def _signed_pct(x: float) -> str:
    return f"{x * 100:+.2f}%"


def _close_text(close: float, asset_class: str) -> str:
    # Crypto pairs are quoted in USDT (a dollar stablecoin), stocks and ETFs in dollars.
    return f"{close:,.2f} USDT" if asset_class == "crypto" else f"${close:,.2f}"


def sparkline(q: wl.Quote, theme: str = DEFAULT_THEME) -> go.Figure:
    """One year of closes as a small line, green when the year is up and red
    when it is down (the signed 1-year change next to it says the same in text)."""
    ch = q.changes["1y"]
    first = ch.base_close if ch else q.spark_closes[0]
    # The positive and negative tokens, as the candlesticks of the main chart.
    colour = th.colour(theme, "positive" if q.last_close >= first else "negative")
    fig = go.Figure(go.Scatter(
        x=q.spark_dates, y=q.spark_closes, mode="lines", line=dict(color=colour, width=1.5),
        hovertemplate="%{x|%Y-%m-%d}: %{y:,.2f}<extra></extra>", name=q.symbol))
    fig.update_layout(template=th.plotly_template(theme), height=36, width=150,
                      margin=dict(l=0, r=0, t=2, b=2), showlegend=False,
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


def _change_cell(ch: wl.Change | None, asset_class: str) -> html.Td:
    if ch is None:
        return html.Td(queries.NOT_AVAILABLE, className="text-end na-value",
                       title="The stored history does not reach back this far.")
    tone = "text-success" if ch.pct > 0 else "text-danger" if ch.pct < 0 else ""
    return html.Td(_signed_pct(ch.pct), className=f"text-end {tone}",
                   title=f"Against the close of {_close_text(ch.base_close, asset_class)} "
                         f"on {ch.base_date}")


def _total_cell(tc: wl.TotalChange | None) -> html.Td:
    if tc is None:
        return html.Td(queries.NOT_AVAILABLE, className="text-end na-value",
                       title="The stored history does not reach back this far.")
    tone = "text-success" if tc.pct > 0 else "text-danger" if tc.pct < 0 else ""
    paid = (f"${tc.dividends:,.2f} a share of dividends went ex, each reinvested at its "
            "ex-date close" if tc.dividends > 0 else "no dividend went ex, so it equals the price change")
    return html.Td(_signed_pct(tc.pct), className=f"text-end {tone}",
                   title=f"Total return since {tc.base_date}: {paid}")


def symbol_cell(symbol: str, names: dict) -> html.Td:
    """The symbol; a crypto pair's is a button that opens it in the Crypto tab
    (views/company_search.pick). A button, not a link: after a look at
    another tab the address can already name the pair, and following a link to
    the address one is on does nothing."""
    coin = coingecko.COINS.get(symbol)
    if coin is None:
        return html.Td(html.Span(symbol, title=names.get(symbol, symbol), className="fw-semibold"))
    return html.Td(html.Button(symbol, id={"type": "wl-open", "symbol": symbol}, n_clicks=0,
                               className="wl-open fw-semibold", title=f"Open {coin.name} in the Crypto tab",
                               type="button"))


WATCHLIST_HEADERS = ["Symbol", "Class", "Last close", "1 day", "1 month", "1 month total",
                     "1 year", "1 year total", "Last 12 months", ""]
# Columns right-aligned: the close and the changes.
NUMBER_COLUMNS = range(2, 8)


def watchlist_table(con, store: wl.WatchlistStore, name: str | None,
                    theme: str = DEFAULT_THEME, company_names: dict | None = None):
    """The entries of one list with last close, changes and sparkline."""
    if not name:
        return html.P("No watchlist yet. Type a name and press Create.", className="text-muted")
    symbols = store.symbols(name)
    if not symbols:
        return html.P(f"{name} is empty. Pick a stock, ETF or crypto pair and press Add.",
                      className="text-muted")
    names = company_names or {}
    rows = []
    for s in symbols:
        q = wl.quote(con, s)
        remove = html.Td(dbc.Button("Remove", id={"type": "wl-remove", "symbol": s}, size="sm",
                                    color="secondary", outline=True, className="py-0"))
        if q is None:
            rows.append(html.Tr([html.Td(s), html.Td("not stored", colSpan=8,
                                                     className="na-value"), remove]))
            continue
        rows.append(html.Tr([
            symbol_cell(s, names), html.Td(q.asset_class.upper() if q.asset_class == "etf"
                                    else q.asset_class.capitalize()),
            html.Td([_close_text(q.last_close, q.asset_class),
                     html.Div(str(q.last_date), className="small text-muted")],
                    className="text-end"),
            *[cell for k, _ in wl.PERIODS for cell in (
                [_change_cell(q.changes[k], q.asset_class)]
                + ([_total_cell((q.total or {}).get(k))] if k in wl.TOTAL_PERIODS else []))],
            html.Td(dcc.Graph(figure=sparkline(q, theme), config={"displayModeBar": False},
                              style={"height": "36px", "width": "150px"})),
            remove,
        ]))
    header = html.Thead(html.Tr([html.Th(h, className="text-end" if i in NUMBER_COLUMNS else None)
                                 for i, h in enumerate(WATCHLIST_HEADERS)]))
    return dbc.Table([header, html.Tbody(rows)],
                     **{**FIN_TABLE, "className": "fin-table watchlist align-middle"}, id="wl-entries")


def watchlist_action(store: wl.WatchlistStore, trigger, selected: str | None,
                     name: str | None, symbol: str | None) -> tuple[str | None, str]:
    """Apply one button press. Returns the list to show next and a message;
    a refused request leaves the lists as they were and says why."""
    try:
        if trigger == "wl-create":
            new = store.create(name)
            return new, f"Created {new}."
        if not selected:
            raise wl.WatchlistError("Create a watchlist first.")
        if trigger == "wl-rename":
            new = store.rename(selected, name)
            return new, f"Renamed {selected} to {new}."
        if trigger == "wl-delete":
            store.delete(selected)
            rest = store.names()
            return (rest[0] if rest else None), f"Deleted {selected}."
        if trigger == "wl-add":
            store.add(selected, symbol)
            return selected, f"Added {symbol.upper()} to {selected}."
        if isinstance(trigger, dict) and trigger.get("type") == "wl-remove":
            store.remove(selected, trigger["symbol"])
            return selected, f"Removed {trigger['symbol']} from {selected}."
    except wl.WatchlistError as e:
        return selected, str(e)
    return selected, ""


def watchlist_controls(symbol_options: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Watchlists"),
        field_label("Watchlist", "wl-select"),
        dcc.Dropdown(id="wl-select", clearable=False, placeholder="No watchlist yet"),
        field_label("Watchlist name", "wl-name"),
        dbc.InputGroup([
            dbc.Input(id="wl-name", placeholder="Name", maxLength=wl.MAX_NAME_LENGTH),
            dbc.Button("Create", id="wl-create", color="primary"),
            dbc.Button("Rename", id="wl-rename", color="secondary"),
        ], size="sm", className="mt-2"),
        dbc.Button("Delete this list", id="wl-delete", color="danger", outline=True, size="sm",
                   className="mt-2"),
        html.H6("Add a symbol", className="mt-3"),
        field_label("Symbol to add", "wl-symbol"),
        dcc.Dropdown(id="wl-symbol", options=symbol_options, placeholder="Stock, ETF or crypto"),
        dbc.Button("Add", id="wl-add", color="primary", size="sm", className="mt-2"),
        html.Div(id="wl-message", className="small mt-2", role="status"),
        html.P(["Changes compare the last stored close with the previous close (1 day), the "
                "close one calendar month and one year earlier, or the last close before that "
                "date when markets were shut. Prices are split-adjusted, not dividend-adjusted. "
                "The total columns add the dividends paid over the same dates, each reinvested "
                "at its ex-date close. Hover a change for the close it compares with."],
               className="small text-muted mt-3"),
    ])


def watchlist_view(symbol_options: list[dict]) -> html.Div:
    """The tab: the list controls on the left; on the right the table of
    changes and, under it, the Risk card (views/risk.py)."""
    from .risk import risk_card
    from .weekly import link
    return html.Div(id="watchlist-view", className="ed-view", children=dbc.Row([
        dbc.Col(watchlist_controls(symbol_options), lg=3),
        dbc.Col([html.Div(id="wl-table"), risk_card(), link()], lg=9, className="ed-section"),
    ]))
