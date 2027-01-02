"""Crypto tab: one Binance pair at a time (BTCUSDT or ETHUSDT).

- the same price chart as the Company view, with its indicators;
- how much of the coin there is and what it is worth: price, circulating,
  total and maximum supply, market value, fully diluted value, the share
  issued, the dilution still to come and the 30-day volume over market value,
  each with its formula and retrieval time (mart.crypto_supply);
- the stored Binance close beside CoinGecko's price of the same day, with the
  gap in percent (mart.crypto_price_check).

CoinGecko's data may not be passed on, so the repository has none of it: the
last two parts are drawn only after the user has fetched it with their own key
(coingecko.py), and until then the tab says how.

The tab opens from a pair's row in the Watchlist, from the navbar search and
at /?crypto=BTCUSDT (views/navigation.py). The pair shown is the one the
address names, else the last one shown.
"""

from __future__ import annotations

from datetime import datetime
from statistics import median
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html
from dash.exceptions import PreventUpdate

from .. import coingecko as cg
from .. import queries
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, none_figure
from .company import DEFAULT_INDICATORS, INDICATOR_OPTIONS, price_figure
from .compare import transition
from .theme import theme_name

GROUND = "raised"
GAP_HEIGHT = 260
FIRST = next(iter(cg.COINS))


def pair_from_search(search: str | None) -> str | None:
    """The stored pair an address names (?crypto=BTCUSDT), or None."""
    named = parse_qs((search or "").lstrip("?")).get("crypto", [""])[0].upper()
    return named if named in cg.COINS else None


def search_for(symbol: str) -> str:
    return f"?crypto={symbol}"


# ------------------------------------------------------------ text
def value_text(f: cg.Figure, unit: str) -> str:
    """A figure as printed: a price to the cent, large dollar amounts in
    billions, coins in whole units, shares in percent."""
    if f.value is None:
        return queries.NOT_AVAILABLE
    if f.unit == "coins":
        return f"{f.value:,.0f} {unit}"
    if f.unit == "pct":
        return f"{f.value * 100:.1f}%"
    return f"${f.value:,.2f}" if f.metric == "price" else f"${f.value / 1e9:,.1f} billion"


def time_text(stamp: str) -> str:
    """'2026-12-22T09:30:05Z' as '2026-12-22 09:30 UTC'."""
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%d %H:%M UTC")


def close_line(con, symbol: str) -> str:
    row = con.execute("SELECT close, CAST(date AS VARCHAR), retrieved_at FROM raw.prices WHERE symbol = ? "
                      "ORDER BY date DESC LIMIT 1", [symbol]).fetchone()
    if row is None:
        return f"No stored price for {symbol}."
    return (f"Last stored Binance close: {row[0]:,.2f} USDT on {row[1]} (retrieved "
            f"{time_text(row[2])}). USDT is a stablecoin meant to be worth one US dollar.")


# ------------------------------------------------------------ parts
def pair_links(symbol: str) -> list:
    """One link per pair, the one shown filled and said to be shown."""
    return [dcc.Link([s, html.Span(f", {c.name}" + (", shown now" if s == symbol else ""),
                                   className="visually-hidden")],
                     href=f"/{search_for(s)}", className="btn btn-sm me-2 "
                     + ("btn-primary" if s == symbol else "btn-outline-secondary"))
            for s, c in cg.COINS.items()]


def how_to_get(name: str) -> list:
    """What stands in for the supply figures before they have been fetched."""
    return [
        html.P(f"The supply and market value of {name} are not stored on this computer. They come from "
               "CoinGecko, whose terms do not allow its data to be passed on, so they are not part "
               "of this project's files. The price chart does not need them.", className="mb-2"),
        html.P("To get them:", className="mb-1"),
        html.Ol([
            html.Li(["make a free API key at ", html.A("coingecko.com/en/api", href=cg.ATTRIBUTION_URL,
                                                       target="_blank"), ";"]),
            html.Li(["set it as the environment variable ", html.Code(cg.KEY_VARIABLE), ";"]),
            html.Li(["run ", html.Code(cg.FETCH_COMMAND), " and then ", html.Code(cg.LOAD_COMMAND), ";"]),
            html.Li("start the app again."),
        ], className="mb-0"),
    ]


def supply_table(figures: list[cg.Figure], unit: str) -> dbc.Table:
    """A row per figure: its name over its formula (or the reason there is no
    value), the value and when it was retrieved."""
    rows = []
    for f in figures:
        missing = f.value is None
        note = f"{queries.NOT_AVAILABLE}: {f.reason}" if missing else f.formula
        rows.append(html.Tr([
            html.Th([f.label, html.Div(note, className="crypto-how")], scope="row"),
            html.Td(value_text(f, unit), title="" if missing else f"{f.value:,.6g}" if f.unit == "pct"
                    else f"{f.value:,.2f}", className="text-end" + (" na-value" if missing else "")),
            html.Td(time_text(f.retrieved_at), className="text-end"),
        ]))
    head = html.Thead(html.Tr([html.Th("Figure and how it is worked out", scope="col"),
                               html.Th("Value", scope="col", className="text-end"),
                               html.Th("Retrieved", scope="col", className="text-end")]))
    return dbc.Table([head, html.Tbody(rows)], id="crypto-supply-table",
                     **{**FIN_TABLE, "className": "fin-table crypto-table"})


def reading(symbol: str, figures: list[cg.Figure]) -> str:
    """The supply in one or two sentences, from the same figures."""
    coin, by = cg.COINS[symbol], {f.metric: f for f in figures}
    share, more = by["issued_share"], by["dilution"]
    if share.value is not None and more.value is not None:
        return (f"{share.value * 100:.1f}% of all the {coin.unit} that can ever exist has been issued. Issuing the "
                f"rest would add {more.value * 100:.1f}% to the coins in circulation: at the same market "
                "value each coin would then be worth less, as a share is after a company issues more.")
    return (f"{share.reason or more.reason}. So nobody can say what share of it has been issued or how much "
            "dilution is still to come, and the three figures that need a maximum are left out.")


def sent_line(figures: list[cg.Figure]) -> str:
    """Market value as worked out here against the market cap CoinGecko sent."""
    f = next(f for f in figures if f.metric == "market_value")
    if f.value is None or f.as_sent is None:
        return ""
    return (f"Check: CoinGecko's own market cap in the same answer is ${f.as_sent / 1e9:,.1f} billion; "
            f"price x circulating supply differs from it by {(f.value / f.as_sent - 1) * 100:+.2f}%.")


def credit() -> html.P:
    return html.P([html.A(cg.ATTRIBUTION, href=cg.ATTRIBUTION_URL, target="_blank"),
                   ". For use on this computer only. CoinGecko asks that a stored copy be refreshed "
                   "at least every 24 hours: ", html.Code(cg.FETCH_COMMAND), "."],
                  className="crypto-credit mb-0")


def supply_body(con, symbol: str) -> list:
    figures = cg.figures(con, symbol)
    if not figures:
        return how_to_get(cg.COINS[symbol].name)
    sent = sent_line(figures)
    return [html.P(reading(symbol, figures), id="crypto-reading"),
            supply_table(figures, cg.COINS[symbol].unit),
            *([html.P(sent, className="small text-muted mb-1", id="crypto-sent")] if sent else []),
            credit()]


# ------------------------------------------------------------ Binance against CoinGecko
def gap_sentence(checks: list[cg.DayCheck]) -> str:
    last, widest = checks[-1], max(checks, key=lambda c: abs(c.gap))
    return (f"{last.day}, the last day both have: Binance close {last.binance_close:,.2f} USDT, CoinGecko "
            f"${last.coingecko_price:,.2f}, gap {last.gap * 100:+.2f}%. Over {len(checks)} "
            f"day{'' if len(checks) == 1 else 's'} the median size of the gap is "
            f"{median(abs(c.gap) for c in checks) * 100:.2f}% and the widest {widest.gap * 100:+.2f}% "
            f"on {widest.day}.")


def gap_figure(checks: list[cg.DayCheck], dark: bool = True, reduced: bool = False) -> go.Figure:
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = go.Figure(go.Scatter(
        x=[c.day for c in checks], y=[c.gap * 100 for c in checks], mode="lines", name="Gap",
        line=dict(color=t["accent"], width=1.5),
        customdata=[[c.binance_close, c.coingecko_price] for c in checks],
        hovertemplate=("<b>%{x|%Y-%m-%d}</b><br>gap %{y:+.2f}%<br>Binance close %{customdata[0]:,.2f} USDT"
                       "<br>CoinGecko $%{customdata[1]:,.2f}<extra></extra>")))
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=GAP_HEIGHT, showlegend=False,
                      margin=dict(l=8, r=8, t=8, b=8), hovermode="closest", transition=transition(reduced),
                      xaxis=dict(automargin=True, type="date"),
                      yaxis=dict(title=dict(text="Gap, %"), zeroline=True,
                                 zerolinecolor=t["border-strong"], automargin=True))
    return fig


def gap_parts(con, symbol: str, dark: bool, reduced: bool) -> tuple:
    """(the sentence, the figure, the card's style): the card is hidden until
    there is a CoinGecko price for a stored Binance day."""
    checks = cg.price_checks(con, symbol)
    if not checks:
        return None, none_figure(dark, GROUND), {"display": "none"}
    return gap_sentence(checks), gap_figure(checks, dark, reduced), None


# ------------------------------------------------------------ layout and callbacks
def crypto_view() -> html.Div:
    return html.Div(id="crypto-view", className="ed-view", children=[
        dcc.Store(id="crypto-symbol", data=FIRST),
        html.Div([html.H2(id="crypto-title", className="h5 mb-0 me-3"),
                  html.Nav(id="crypto-pairs", **{"aria-label": "Crypto pairs"})],
                 className="d-flex flex-wrap align-items-center gap-2 mb-1"),
        html.P(id="crypto-close", className="small text-muted"),
        dbc.Row([
            dbc.Col([
                field_label("Indicators on the crypto chart", "crypto-indicators"),
                dbc.Checklist(id="crypto-indicators", options=INDICATOR_OPTIONS,
                              value=DEFAULT_INDICATORS, inline=True, className="small"),
                graph_with_data("crypto-chart", {"displaylogo": False}),
            ], lg=7, className="ed-section"),
            dbc.Col(dbc.Card([dbc.CardHeader("Supply, dilution and market value"),
                              dbc.CardBody(id="crypto-supply")]), lg=5),
        ]),
        html.Div(dbc.Card([
            dbc.CardHeader("Binance close against CoinGecko's price of the same day"),
            dbc.CardBody([
                html.P(id="crypto-gap-text", className="small mb-1"),
                html.P("Gap = Binance close / CoinGecko price - 1. Both are prices at the end of the day in "
                       "UTC. Binance is one exchange and quotes in USDT; CoinGecko averages many exchanges and "
                       "quotes in US dollars.", className="small text-muted mb-1"),
                graph_with_data("crypto-gap", {"displaylogo": False}),
            ])]), id="crypto-gap-card", className="mt-3", style={"display": "none"}),
    ])


def register(app, db) -> None:
    @app.callback(Output("crypto-symbol", "data"), Input("url", "search"), State("crypto-symbol", "data"))
    def _symbol(search, shown):
        # An address about something else leaves the last pair in the tab.
        named = pair_from_search(search)
        if named is None or named == shown:
            raise PreventUpdate
        return named

    @app.callback(Output("crypto-title", "children"), Output("crypto-pairs", "children"),
                  Output("crypto-close", "children"), Output("crypto-supply", "children"),
                  Input("crypto-symbol", "data"))
    def _supply(symbol):
        con = db.cursor()
        return (f"{cg.COINS[symbol].name} ({symbol})", pair_links(symbol), close_line(con, symbol),
                supply_body(con, symbol))

    @app.callback(Output("crypto-chart", "figure"), Input("crypto-symbol", "data"),
                  Input("crypto-indicators", "value"), Input("theme-light", "value"))
    def _chart(symbol, shown, light):
        return price_figure(queries.price_history(db.cursor(), symbol), symbol,
                            dark=theme_name(light) == "dark", show=shown)

    @app.callback(Output("crypto-gap-text", "children"), Output("crypto-gap", "figure"),
                  Output("crypto-gap-card", "style"), Input("crypto-symbol", "data"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _gap(symbol, light, reduced):
        return gap_parts(db.cursor(), symbol, theme_name(light) == "dark", bool(reduced))
