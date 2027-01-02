"""The Crypto tab: what can be stated about bitcoin and ether from data, and
what cannot (crypto.py holds the rules, mart.crypto_* the arithmetic).

Key figures from CoinGecko's latest stored reading, each with its formula; the
market value with the day's volume over it; the supply derived from market
value and price; and CoinGecko's price beside the stored Binance close of the
same moment, the gap drawn and the large ones listed. Statements, ratios and
the DCF do not apply, and the page says why.

CoinGecko's figures are on a machine only if its own key fetched them, so the
page has an empty state: the command to run, and the Binance closes alone. Its
terms ask for the attribution beside the data and a refresh every 24 hours;
an older copy is marked.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html, no_update
from plotly.subplots import make_subplots

from .. import crypto as cx
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, none_figure
from .compare import transition

GROUND = "raised"
CONFIG = {"displaylogo": False}
COINGECKO = "https://www.coingecko.com/en/api"
SHOWN_WITHOUT_STORE = 365        # Binance closes drawn when there is nothing to compare them with

NO_DCF = ("There are no statements, ratios or DCF here: a coin makes no filings to take figures "
          "from and has no cash flows to discount.")
EMPTY = ("CoinGecko's figures are not stored on this machine, so market value, supply and turnover "
         "are not available. Its terms let an application keep a copy but not pass it on, so they "
         "are not in the repository either.")


def address(symbol: str) -> str:
    return f"/?crypto={symbol}"


def symbol_from_search(search: str | None) -> str | None:
    """The coin an address names (/?crypto=ETHUSDT), if it is one of the two."""
    named = parse_qs((search or "").lstrip("?")).get("crypto", [None])[0]
    return named if named in cx.BY_SYMBOL else None


def attribution() -> html.P:
    """The notice CoinGecko's terms and attribution guide ask for, near its data."""
    return html.P([html.A("Powered by CoinGecko", href=COINGECKO, target="_blank", rel="noopener"),
                   ". Data provided by CoinGecko."], className="small text-muted mb-2 cx-attribution")


# ------------------------------------------------------------------ numbers as printed
def usd_m(x: float | None) -> str:
    return NOT_AVAILABLE if x is None else f"${x / 1e6:,.0f}m"


def coins(x: float | None, unit: str) -> str:
    return NOT_AVAILABLE if x is None else f"{x:,.0f} {unit}"


def pct(x: float | None, digits: int = 2) -> str:
    return NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def signed(x: float, digits: int = 2) -> str:
    return f"{x * 100:+.{digits}f}%"


def moment(at: datetime) -> str:
    return f"{at:%Y-%m-%d %H:%M} UTC"


# ------------------------------------------------------------------ key figures
def figures(s: dict, last: dict | None, unit: str) -> list[tuple[str, str, str]]:
    """(name, value, how it is worked out) of each key figure."""
    if s["no_maximum"]:
        issued = ("no maximum", "The protocol sets no largest number of coins, so there is no share to give.")
        diluted = ("Price x total supply, since there is no maximum: every coin that exists, "
                   "not every coin there could be.")
    else:
        issued = (pct(s["issued_share"]), "Circulating supply / maximum supply of "
                  f"{coins(s['max_supply'], unit)}.")
        diluted = (f"Price x maximum supply. CoinGecko's own figure, {usd_m(s['reported_fully_diluted_usd'])}, "
                   "uses the total supply, the coins issued so far.")
    growth = last["supply_growth_52w"] if last else None
    return [
        ("Market value", usd_m(s["market_cap_usd"]),
         f"Price of ${s['price_usd']:,.2f} x circulating supply, as CoinGecko reports it."),
        ("Circulating supply", coins(s["circulating_supply"], unit),
         "Coins in public hands, as CoinGecko reports them. The nearest thing to a company's "
         "shares outstanding."),
        ("Share of maximum issued", *issued),
        ("Fully diluted value", usd_m(s["fully_diluted_usd"]), diluted),
        ("Volume over market value", pct(s["turnover"]),
         f"{usd_m(s['volume_usd'])} traded in the last 24 hours / market value."),
        ("Supply growth, 52 weeks", pct(growth),
         "Derived: (market value / price) now over the same 364 days earlier, minus 1. The "
         "dilution of a holder, as new shares dilute a shareholder." if growth is not None else
         "Derived from two days 364 days apart; the store does not hold both yet."),
    ]


def figure_tiles(s: dict, last: dict | None, unit: str) -> html.Dl:
    return html.Dl([html.Div([html.Dt(name), html.Dd([
        html.Span(value, className="cx-value" + (" na-value" if value == NOT_AVAILABLE else "")),
        html.Span(how, className="cx-how")])], className="cx-tile")
        for name, value, how in figures(s, last, unit)], className="cx-tiles mb-2", id="cx-tiles")


def supply_sentence(s: dict, unit: str) -> str:
    """The derived supply against the reported one on the day both are stored."""
    limit = pct(cx.SUPPLY_TOLERANCE, 1)
    if s["implied_supply"] is None:
        return (f"The reading of {moment(s['as_of'])} has no daily row of the same day, so the derived "
                "supply is not checked.")
    verdict = "within" if s["within_tolerance"] else "OUTSIDE"
    return (f"Check: on {s['checked_at']:%Y-%m-%d} at 00:00 UTC market value / price gives "
            f"{coins(s['implied_supply'], unit)}, {signed(s['supply_difference'], 4)} from the "
            f"{coins(s['circulating_supply'], unit)} reported at {moment(s['as_of'])}, {verdict} the "
            f"tolerance of {limit}.")


# ------------------------------------------------------------------ charts
def _finish(fig: go.Figure, dark: bool, reduced: bool, height: int) -> go.Figure:
    t = theme.theme_tokens(theme.figure_theme(dark))
    size = theme.px(t["text-xs"])
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND), height=height,
                      margin=dict(l=8, r=8, t=8, b=8), hovermode="x unified",
                      transition=transition(reduced), hoverlabel=dict(font_size=size),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)
    return fig


def _colours(dark: bool) -> dict:
    return theme.theme_tokens(theme.figure_theme(dark))


def _day(r: dict) -> str:
    return f"{r['stamped_at']:%Y-%m-%d}"


def value_figure(daily: list[dict], dark: bool = True, reduced: bool = False) -> go.Figure:
    """Market value, and under it the day's volume as a share of it."""
    if not daily:
        return none_figure(dark, GROUND)
    t, xs = _colours(dark), [_day(r) for r in daily]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.62, 0.38])
    fig.add_trace(go.Scatter(x=xs, y=[r["market_cap_usd"] / 1e9 for r in daily], mode="lines",
                             name="Market value", line=dict(color=t["accent"], width=2),
                             hovertemplate="$%{y:,.1f}bn<extra>Market value</extra>"), row=1, col=1)
    fig.add_trace(go.Bar(x=xs, y=[r["turnover"] * 100 for r in daily], name="Volume over market value",
                         marker=dict(color=t["chart-2"], line_width=0),
                         hovertemplate="%{y:.2f}%<extra>Volume over market value</extra>"), row=2, col=1)
    _finish(fig, dark, reduced, 400)
    fig.update_yaxes(title_text="US$ billions", row=1, col=1)
    fig.update_yaxes(title_text="% a day", rangemode="tozero", row=2, col=1)
    fig.update_xaxes(title_text="Day (00:00 UTC)", row=2, col=1)
    return fig


def supply_figure(daily: list[dict], readings: list[dict], dark: bool = True,
                  reduced: bool = False) -> go.Figure:
    """The derived supply by day and, on the days with a reading, the supply
    CoinGecko reported. The axis does not start at zero: the change is small."""
    if not daily:
        return none_figure(dark, GROUND)
    t, xs = _colours(dark), [_day(r) for r in daily]
    reported = {f"{s['checked_at']:%Y-%m-%d}": s["circulating_supply"] for s in readings
                if s["checked_at"] is not None}
    fig = go.Figure([
        go.Scatter(x=xs, y=[r["implied_supply"] / 1e6 for r in daily], mode="lines",
                   name="Derived: market value / price", line=dict(color=t["accent"], width=2),
                   hovertemplate="%{y:,.4f}m<extra>Derived</extra>"),
        go.Scatter(x=xs, y=[reported[x] / 1e6 if x in reported else None for x in xs], mode="markers",
                   name="Reported circulating supply",
                   marker=dict(color=t["chart-1"], size=10, symbol="diamond"),
                   hovertemplate="%{y:,.4f}m<extra>Reported</extra>")])
    _finish(fig, dark, reduced, 400)
    fig.update_yaxes(title_text="Million coins (axis not from zero)")
    fig.update_xaxes(title_text="Day (00:00 UTC)")
    return fig


def price_rows(daily: list[dict], closes: dict[datetime, float]) -> list[tuple]:
    """(moment, CoinGecko price, Binance close, gap, large) for every moment
    either source has between CoinGecko's first and last day; the last year of
    closes when CoinGecko has none."""
    got = {r["stamped_at"]: r for r in daily}
    if got:
        at = sorted(set(got) | {m for m in closes if min(got) <= m <= max(got)})
    else:
        at = sorted(closes)[-SHOWN_WITHOUT_STORE:]
    return [(m, got[m]["price_usd"] if m in got else None, closes.get(m),
             got[m]["gap"] if m in got else None, bool(m in got and got[m]["large_gap"])) for m in at]


def price_figure(rows: list[tuple], dark: bool = True, reduced: bool = False) -> go.Figure:
    """Both prices at the same moments and, under them, CoinGecko's over
    Binance's minus 1; a gap above the limit takes the negative colour."""
    if not rows:
        return none_figure(dark, GROUND)
    t, xs = _colours(dark), [f"{r[0]:%Y-%m-%d}" for r in rows]
    both = any(r[1] is not None for r in rows)
    fig = make_subplots(rows=2 if both else 1, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        row_heights=[0.62, 0.38] if both else [1])
    fig.add_trace(go.Scatter(x=xs, y=[r[2] for r in rows], mode="lines", name="Binance close",
                             line=dict(color=t["chart-1"], width=4 if both else 2),
                             hovertemplate="%{y:,.2f} USDT<extra>Binance</extra>"), row=1, col=1)
    if both:
        fig.add_trace(go.Scatter(x=xs, y=[r[1] for r in rows], mode="lines", name="CoinGecko price",
                                 line=dict(color=t["accent"], width=1.5),
                                 hovertemplate="$%{y:,.2f}<extra>CoinGecko</extra>"), row=1, col=1)
        fig.add_trace(go.Bar(x=xs, y=[None if r[3] is None else r[3] * 100 for r in rows], name="Gap",
                             marker=dict(color=[t["negative"] if r[4] else t["muted"] for r in rows],
                                         line_width=0),
                             hovertemplate="%{y:+.3f}%<extra>Gap</extra>"), row=2, col=1)
        for y in (cx.LARGE_GAP * 100, -cx.LARGE_GAP * 100):
            fig.add_hline(y=y, line=dict(color=t["chart-band"], width=1, dash="dot"), row=2, col=1)
        fig.update_yaxes(title_text="Gap, %", row=2, col=1)
    _finish(fig, dark, reduced, 420 if both else 300)
    fig.update_yaxes(title_text="Price", row=1, col=1)
    fig.update_xaxes(title_text="Moment (00:00 UTC)", row=2 if both else 1, col=1)
    return fig


# ------------------------------------------------------------------ the two sources in words
def compare_text(rows: list[tuple], aligned: dict[int, dict]) -> list:
    gaps = [r for r in rows if r[3] is not None]
    if not gaps:
        return [html.P("With only one source stored there is no gap to draw.", className="small mb-0")]
    large = sorted((r for r in gaps if r[4]), key=lambda r: -abs(r[3]))
    limit = pct(cx.LARGE_GAP, 1)
    out = [attribution()]            # not on a chart of Binance closes alone
    if aligned:
        here = aligned[0]
        shifted = " and ".join(f"{pct(aligned[o]['median_gap'])} against the close a day {word}"
                               for o, word in ((-1, "earlier"), (1, "later")) if o in aligned)
        out.append(html.P(
            f"Over {here['days']:,} shared moments the median gap is {pct(here['median_gap'])}; it is "
            f"{shifted}. The two sources are "
            + ("matched on the right day." if here["is_smallest"] else "NOT matched on the right day."),
            className="small mb-2" + ("" if here["is_smallest"] else " text-danger"), id="cx-aligned"))
    if not large:
        out.append(html.P(f"No gap is above {limit}.", className="small mb-0"))
        return out
    head = html.Thead(html.Tr([html.Th("Moment (00:00 UTC)", scope="col")] + [
        html.Th(h, scope="col", className="text-end") for h in ("CoinGecko, US$", "Binance, USDT", "Gap")]))
    body = html.Tbody([html.Tr([html.Th(f"{m:%Y-%m-%d}", scope="row"),
                                html.Td(f"{a:,.2f}", className="text-end"),
                                html.Td(f"{b:,.2f}", className="text-end"),
                                html.Td(signed(g), className="text-end")]) for m, a, b, g, _ in large])
    out += [html.H3(f"Gaps above {limit}, largest first ({len(large)})", className="h6"),
            dbc.Table([head, body], **{**FIN_TABLE, "hover": False}, id="cx-gaps")]
    return out


WHY_THEY_DIFFER = [
    html.Strong("Time of day. "), "CoinGecko's daily price is the one at 00:00 UTC. Binance's candle of a "
    "day closes at the following 00:00 UTC, so the close of the 21st stands beside CoinGecko's price "
    "of the 22nd. ",
    html.Strong("Dollar and USDT. "), "CoinGecko quotes US dollars, averaged over many exchanges. Binance's "
    "pair is quoted in USDT, a token meant to be worth one dollar and usually a few hundredths of a "
    "percent away from it. So a small gap is normal; a large one is a sharp move around midnight, a "
    "USDT price off one dollar or an error in one source, and the data here does not say which."]


# ------------------------------------------------------------------ the page
def notice(s: dict | None, now: datetime | None = None):
    """Why there are no figures, or that the stored copy is past the 24 hours
    the terms give it; nothing when it is fresh."""
    how = [html.Code("python -m equity_desk.fetch --crypto"), ", then ",
           html.Code("python -m equity_desk.refresh --offline"), ", and restart the app."]
    if s is None:
        return html.Div([html.P(EMPTY, className="mb-1"), html.P(
            ["To store them, put a free CoinGecko key in ", html.Code(cx.KEY_VARIABLE), ", run ", *how],
            className="mb-0")], className="ed-empty small", id="cx-empty")
    if cx.refresh_due(s["retrieved_at"], now):
        return dbc.Alert([f"CoinGecko's figures were fetched on {s['retrieved_at'][:10]}, more than "
                          f"{cx.REFRESH_HOURS} hours ago, and its terms ask for a daily refresh. Run ", *how],
                         color="warning", className="small py-2", id="cx-stale")
    return None


def crypto_panel(con, symbol: str, dark: bool = True, reduced: bool = False,
                 now: datetime | None = None) -> tuple:
    """(notice, key figures, style of the cards that need CoinGecko, value
    chart, supply chart, supply check, price chart, comparison)."""
    coin = cx.BY_SYMBOL[symbol]
    daily, readings = cx.daily(con, symbol), cx.supplies(con, symbol)
    latest = readings[-1] if readings else None
    rows = price_rows(daily, cx.closes(con, symbol))
    shown = [] if latest is None else [
        html.P(f"{coin.name}, CoinGecko's reading of {moment(latest['as_of'])}. The fully diluted "
               "value is worked out, not a price anyone has paid.", className="small text-muted mb-2"),
        figure_tiles(latest, daily[-1] if daily else None, coin.unit), attribution()]
    return (notice(latest, now), shown, {"display": "none"} if latest is None else {},
            value_figure(daily, dark, reduced), supply_figure(daily, readings, dark, reduced),
            supply_sentence(latest, coin.unit) if latest else "",
            price_figure(rows, dark, reduced), compare_text(rows, cx.alignment(con, symbol)))


OUTPUTS = (("cx-notice", "children"), ("cx-figures", "children"), ("cx-series", "style"),
           ("cx-value", "figure"), ("cx-supply", "figure"), ("cx-supply-check", "children"),
           ("cx-price", "figure"), ("cx-compare", "children"))


def skeleton(lines: int = 3) -> html.Div:
    """Grey bars where text will stand, until the first answer replaces them."""
    return html.Div([html.Div(className="ed-skeleton") for _ in range(lines)], **{"aria-hidden": "true"})


def _card(title: str, body: list, **kw) -> dbc.Card:
    return dbc.Card([dbc.CardHeader(html.H3(title, className="h6 mb-0")), dbc.CardBody(body)], **kw)


def crypto_view() -> html.Div:
    """The tab's fixed layout; the callback in register() fills it."""
    return html.Div(id="crypto-view", className="ed-view", children=[
        html.H2("Crypto: supply, market value and two price sources", className="h5"),
        html.P(NO_DCF, className="small mb-2", id="cx-no-dcf"),
        field_label("Coin", "cx-symbol"),
        dbc.RadioItems(id="cx-symbol", value=cx.COINS[0].symbol, inline=True, className="small mb-2",
                       options=[{"label": f"{c.name} ({c.symbol})", "value": c.symbol} for c in cx.COINS]),
        html.Div(id="cx-notice", role="status"),
        html.Div(skeleton(), id="cx-figures"),
        html.Div(className="ed-cards", id="cx-series", children=[
            _card("Market value and how much of it trades in a day",
                  [attribution(), graph_with_data("cx-value", CONFIG)]),
            _card("Circulating supply, derived from market value and price",
                  [attribution(), graph_with_data("cx-supply", CONFIG),
                   html.P(id="cx-supply-check", className="small mb-1"),
                   html.P("The free key gives no history of the supply, so the line is derived: market "
                          "value / price of each day, the supply CoinGecko multiplied by.",
                          className="small text-muted mb-0")]),
        ]),
        _card("Two price sources: CoinGecko against Binance", [
            graph_with_data("cx-price", CONFIG),
            html.Div(skeleton(2), id="cx-compare", className="mt-2"),
            html.P(WHY_THEY_DIFFER, className="small text-muted mb-0 mt-2", id="cx-why"),
        ], className="mt-3"),
    ])


def price_chart_note(symbol: str | None):
    """Under the Company tab's price chart, when it shows a coin."""
    coin = cx.BY_SYMBOL.get(symbol)
    return None if coin is None else [
        html.A(f"{coin.name}'s supply, market value and second price source", href=address(symbol)),
        " are on the Crypto tab."]


def register(app, db) -> None:
    from .theme import theme_name

    @app.callback(*[Output(i, p) for i, p in OUTPUTS], Input("cx-symbol", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _crypto(symbol, light, reduced):
        return crypto_panel(db.cursor(), symbol, theme_name(light) == "dark", bool(reduced))

    @app.callback(Output("cx-symbol", "value"), Input("url", "search"))
    def _coin(search):
        return symbol_from_search(search) or no_update

    @app.callback(Output("symbol-note", "children"), Input("symbol", "value"))
    def _note(symbol):
        return price_chart_note(symbol)
