"""The Segments card's 'Currency risk ahead' block (positioning.py), under the
exchange rate block and shown with it, on the geography split.

A table of the latest fiscal year's revenue by currency with what a move set
by a slider takes off it and the dollar's change over one and three years; a
table of how futures traders are positioned in each of those currencies; and,
for one of them, a chart of the z-scores of leveraged funds and asset managers
by the day each report was published. A currency without a CME contract in the
extract reads 'no futures data', and the remainder (regions, several
currencies, untagged revenue) has no currency to move.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, ctx, dcc, html

from .. import positioning as po
from ..queries import NOT_AVAILABLE, fmt
from . import theme
from .chart_data import graph_with_data
from .common import slider_label
from .theme import theme_name

GRAPH_ID = "seg-positions"
MOVE_ID = "segment-move"
MOVE_RANGE = (1, 30)
USUAL = 2.0                  # standard deviations; the dotted lines and the word 'unusually'
COLOURS = {"lev": "chart-alloc-2", "asset_mgr": "chart-alloc-1"}
REASONS = {"fewer than 104 weekly reports": "fewer than 104 weekly reports in the three years before",
           "no variation": "the position did not change in the three years before"}
REMAINDER = "No single currency"


def name_of(plural: str) -> str:
    return plural[0].upper() + plural[1:]


def signed(v: float | None) -> str:
    return NOT_AVAILABLE if v is None else f"{v * 100:+.1f}%"


def score(z: float | None) -> str:
    return NOT_AVAILABLE if z is None else f"{z:+.2f}"


def line_name(r: dict) -> str:
    if r["line"] == "remainder":
        return REMAINDER
    return f"{'US dollars' if r['line'] == 'US dollars' else name_of(r['currency_plural'])} ({r['places']})"


def basis(r: dict) -> str:
    """The last cell: the rate behind a currency's changes, or what the line is."""
    if r["line"] == "currency":
        return (NOT_AVAILABLE if r["rate"] is None else
                f"{r['rate']:,g} {r['currency_plural']} per US$ since {r['rate_date']}")
    if r["line"] == "US dollars":
        return "no exchange rate between these sales and the reported dollars"
    parts = []
    if abs(r["regional"]) >= 0.5e6:
        parts.append(f"{fmt(r['regional'], 'usd')} tagged to regions, to lines with several currencies "
                     "or as eliminations")
    if r["untagged"] >= 0.5e6:
        parts.append(f"{fmt(r['untagged'], 'usd')} not tagged to any place")
    elif r["untagged"] <= -0.5e6:
        parts.append(f"the parts add up to {fmt(-r['untagged'], 'usd')} more than revenue")
    return "; ".join(parts) or "every part has one currency"


def foreign(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["line"] == "currency"]


def exposure_summary(rows: list[dict], move: float) -> str:
    if not rows:
        return ""
    fy, total = rows[0]["fiscal_year"], rows[0]["total"]
    got, rest = foreign(rows), next(r for r in rows if r["line"] == "remainder")
    if got:
        revenue = sum(r["revenue"] for r in got)
        effect = po.move_effect(revenue, move)
        text = (f"FY{fy}: {fmt(revenue, 'usd')} of revenue, {fmt(revenue / total, 'pct')} of the total, is "
                f"tagged to countries with a single foreign currency. If "
                f"{'each of these currencies' if len(got) > 1 else 'that currency'} fell {move:g}% "
                f"against the dollar, revenue would be {fmt(-effect, 'usd')} lower, "
                f"{fmt(-effect / total, 'pct')} of the total; a rise of {move:g}% adds the same.")
    else:
        text = f"FY{fy}: no revenue is tagged to a country with a single foreign currency."
    text += (f" {fmt(rest['revenue'], 'usd')}, {fmt(rest['share'], 'pct')} of the total, has no single "
             "currency, so a move in it is not worked out.")
    if rows[0]["newest_revenue_year"] > fy:
        text += (f" The latest 10-K, for FY{rows[0]['newest_revenue_year']}, gives no split by place: "
                 f"FY{fy} is the last year with one.")
    return text


def exposure_table(rows: list[dict], move: float) -> dbc.Table | html.P:
    if not rows:
        return html.P("")
    right, total = "text-end", rows[0]["total"]
    body = []
    for r in rows:
        moves = r["line"] == "currency"
        na = right if moves else right + " na-value"
        none = "no move" if r["line"] == "US dollars" else NOT_AVAILABLE
        body.append(html.Tr([
            html.Th(line_name(r), scope="row", className="fw-normal"),
            html.Td(fmt(r["revenue"], "usd"), className=right),
            html.Td(fmt(r["share"], "pct"), className=right),
            html.Td(fmt(po.move_effect(r["revenue"], move), "usd") if moves else none, className=na),
            html.Td(signed(r["change_1y"]) if moves else none, className=na),
            html.Td(signed(r["change_3y"]) if moves else none, className=na),
            html.Td(basis(r), className="small text-muted")]))
    got = foreign(rows)
    effect = sum(po.move_effect(r["revenue"], move) for r in got) if got else None
    body.append(html.Tr([
        html.Th("Consolidated revenue", scope="row"), html.Td(fmt(total, "usd"), className=right),
        html.Td(fmt(1.0, "pct"), className=right),
        html.Td(fmt(effect, "usd"), className=right + ("" if got else " na-value")),
        html.Td(""), html.Td(""),
        html.Td(f"{rows[0]['total_tag']}, 10-K {rows[0]['total_accession']}",
                className="small text-muted")]))
    heads = [(f"FY{rows[0]['fiscal_year']}", None), ("Revenue", right), ("Share", right),
             (f"If it falls {move:g}%", right), ("US$ rate, 1 year", right),
             ("US$ rate, 3 years", right), ("Rate used, or what the line is", None)]
    cells = [html.Th(h, scope="col", className=c) for h, c in heads]
    cells[-1].style = {"minWidth": "18rem"}
    return dbc.Table([html.Thead(html.Tr(cells)), html.Tbody(body)], size="sm",
                     className="mb-1 seg-table", responsive=True)


def exposure_panel(con, ticker: str | None, axis: str | None, move: float | None) -> tuple:
    """(the sentence, the table) for the slider's move in percent."""
    rows = po.exposure(con, ticker) if ticker and axis == "geography" else []
    move = po.DEFAULT_MOVE if move is None else move
    return exposure_summary(rows, move), exposure_table(rows, move)


# ------------------------------------------------------------ futures positions
def positions_table(rows: list[dict], held: dict[str, dict | None]) -> dbc.Table | html.P:
    """The newest known report for each of the company's currencies."""
    if not rows:
        return html.P("")
    right = "text-end"
    body = []
    for r in rows:
        p = held[r["currency"]]
        head = html.Th(name_of(r["currency_plural"]), scope="row", className="fw-normal")
        if p is None:
            body.append(html.Tr([head, html.Td(po.NO_FUTURES, colSpan=5, className="na-value")]))
            continue
        body.append(html.Tr([
            head, *[c for key, _ in po.GROUPS for c in (
                html.Td(signed(p[f"{key}_share"]), className=right),
                html.Td(score(p[f"{key}_z"]),
                        className=right + (" na-value" if p[f"{key}_z"] is None else "")))],
            html.Td(f"{p['report_date']}, published {p['known_date']}", className="small text-muted")]))
    heads = [("Futures", None)] + [h for _, g in po.GROUPS for h in (
        (f"{g}, net", right), ("z-score", right))] + [("Positions of", None)]
    cells = [html.Th(h, scope="col", className=c) for h, c in heads]
    cells[-1].style = {"minWidth": "12rem"}
    return dbc.Table([html.Thead(html.Tr(cells)), html.Tbody(body)], size="sm",
                     className="mb-1 seg-table", responsive=True)


def _lean(p: dict, key: str, group: str) -> str:
    net, share, z = p[f"{key}_net"], p[f"{key}_share"], p[f"{key}_z"]
    side = "net long" if net > 0 else "net short" if net < 0 else "neither net long nor net short"
    text = f"{group} are {side}"
    if net:
        text += f" {abs(net):,} contracts, {fmt(abs(share), 'pct')} of open interest"
    if z is None:
        return text + f" (z-score {NOT_AVAILABLE}: {REASONS[p['reason']]})"
    how = ("unusually long" if z >= USUAL else "unusually short" if z <= -USUAL
           else "within the usual range") + " for them"
    return text + f", a z-score of {score(z)}: {how}"


def positions_summary(rows: list[dict], held: dict, currency: str | None) -> str:
    if not rows:
        return ""
    none = [r["currency_plural"] for r in rows if held[r["currency"]] is None]
    text = ""
    if currency is not None:
        p = held[currency]
        plural = next(r["currency_plural"] for r in rows if r["currency"] == currency)
        text = (f"{name_of(plural)}, positions of {p['report_date']} published {p['known_date']}: "
                + "; ".join(_lean(p, key, group.lower()) for key, group in po.GROUPS) + ".")
    if none:
        text += f" {'No' if text else 'There is no'} futures data for: {', '.join(none)}."
    return text.strip()


def positions_figure(history: list[dict], dark: bool = True) -> go.Figure:
    """Both groups' z-scores, each from the day its report was published until
    the next one came out (steps, so nothing is drawn between two reports)."""
    from .segments import _profit_layout
    t = theme.theme_tokens(theme.figure_theme(dark))
    got = [p for p in history if p["reason"] is None]
    fig = go.Figure()
    for key, group in po.GROUPS:
        fig.add_trace(go.Scatter(
            x=[p["known_date"] for p in got], y=[p[f"{key}_z"] for p in got], name=group, mode="lines",
            line=dict(color=t[COLOURS[key]], width=2, dash="solid" if key == "lev" else "dash", shape="hv"),
            customdata=[[p["report_date"], f"{signed(p[f'{key}_share'])} of open interest",
                         f"{p[f'{key}_net']:+,} of {p['open_interest']:,} contracts",
                         f"average {signed(p[f'{key}_mean'])}, standard deviation "
                         f"{fmt(p[f'{key}_sd'], 'pct')} over {p['reports']} reports"] for p in got],
            hovertemplate="<b>%{fullData.name}</b> z-score %{y:+.2f}<br>published %{x|%Y-%m-%d}, "
                          "positions of %{customdata[0]}<br>net %{customdata[1]}<br>%{customdata[2]}"
                          "<br>%{customdata[3]}<extra></extra>"))
    _profit_layout(fig, t, dark, 300)
    for level in (-USUAL, USUAL):
        fig.add_hline(y=level, line=dict(color=t["chart-band"], width=1, dash="dot"))
    fig.update_xaxes(type="date")
    fig.update_yaxes(tickformat=".0f", zeroline=True, zerolinecolor=t["border-strong"])
    return fig


def positions_panel(con, ticker: str | None, axis: str | None, currency: str | None,
                    dark: bool) -> tuple:
    """(currency options, the currency, its control's style, figure, the
    figure box's style, the sentence, the table). Opens on the largest of the
    company's currencies that has futures data; the table lists them all."""
    from .segments import empty_figure
    hide = {"display": "none"}
    rows = foreign(po.exposure(con, ticker)) if ticker and axis == "geography" else []
    held = {r["currency"]: po.latest(con, r["currency"]) for r in rows}
    options = [{"label": name_of(r["currency_plural"]), "value": r["currency"]}
               for r in rows if held[r["currency"]]]
    values = [o["value"] for o in options]
    if currency not in values:
        currency = values[0] if values else None
    shown = {} if currency else hide
    return (options, currency, shown,
            positions_figure(po.history(con, currency), dark) if currency else empty_figure(dark),
            shown, positions_summary(rows, held, currency), positions_table(rows, held))


# ------------------------------------------------------------------ layout
def exposure_section() -> html.Div:
    lo, hi = MOVE_RANGE
    return html.Div(id="segment-exposure", children=[
        html.H3("Currency risk ahead: revenue still exposed", className="h6 mt-3 mb-1"),
        html.P(id="segment-exposure-summary", className="small mb-2"),
        html.Div(className="dcf-sliders", style={"maxWidth": "28rem"}, children=html.Div([
            slider_label("Fall of each currency against the dollar",
                         "The dollar value of sales in a currency falls by the same percentage as "
                         "the currency.", MOVE_ID, "%"),
            dcc.Slider(id=MOVE_ID, min=lo, max=hi, step=1, value=po.DEFAULT_MOVE, updatemode="drag",
                       marks={lo: f"{lo}%", hi: f"{hi}%"}, allow_direct_input=False,
                       tooltip={"placement": "bottom", "always_visible": True}),
            html.Div(f"Default {po.DEFAULT_MOVE}%", className="dcf-how small text-muted mb-2")])),
        html.Div(id="segment-exposure-table"),
        html.P(["The slider is arithmetic on last year's revenue. It ignores hedges, costs in the same "
                "currency and sales priced in US dollars (a miner's gold, for example), each of which "
                "makes the real effect smaller or larger. A region is never given a currency. The US$ "
                "rate is the Treasury's: a plus means the dollar has risen against the currency."],
               className="small text-muted mb-2 mt-1"),
        html.H3("How futures traders are positioned", className="h6 mt-3 mb-1"),
        html.Div(id="segment-positions-table"),
        dbc.Row(id="segment-positions-control", className="g-2 align-items-center mb-1", children=[
            dbc.Col(html.Label("Chart of z-scores for", htmlFor="segment-positions-currency",
                               className="small"), width="auto"),
            dbc.Col(dcc.Dropdown(id="segment-positions-currency", clearable=False, searchable=False),
                    xs=7, md=4, lg=3)]),
        html.P(id="segment-positions-summary", className="small mb-2"),
        html.Div(id="segment-positions-box", children=graph_with_data(
            GRAPH_ID, {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]})),
        html.P(["Positioning describes traders' bets and forecasts nothing. Net is longs less shorts as a "
                "share of open interest in the CME contract; the z-score sets it against the group's "
                "own weekly reports of the three years before, and the dotted lines mark 2 standard "
                "deviations. Each report (CFTC, Traders in Financial Futures) is dated by the day it was "
                "published, not the earlier day it describes. This is not investment advice."],
               className="small text-muted mb-2 mt-1")])


def register(app, db) -> None:
    @app.callback(Output("segment-exposure-summary", "children"),
                  Output("segment-exposure-table", "children"),
                  Input("ticker", "value"), Input("segment-axis", "value"), Input(MOVE_ID, "value"))
    def _exposure(ticker, axis, move):
        return exposure_panel(db.cursor(), ticker, axis, move)

    @app.callback(Output("segment-positions-currency", "options"),
                  Output("segment-positions-currency", "value"),
                  Output("segment-positions-control", "style"), Output(GRAPH_ID, "figure"),
                  Output("segment-positions-box", "style"),
                  Output("segment-positions-summary", "children"),
                  Output("segment-positions-table", "children"),
                  Input("ticker", "value"), Input("segment-axis", "value"),
                  Input("segment-positions-currency", "value"), Input("theme-light", "value"))
    def _positions(ticker, axis, currency, light):
        if ctx.triggered_id == "ticker":        # a new company opens on its own largest currency
            currency = None
        return positions_panel(db.cursor(), ticker, axis, currency, theme_name(light) == "dark")
