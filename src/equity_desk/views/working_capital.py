"""The Company view's Working capital card (mart.working_capital).

A small chart of the cycle's three parts over every stored fiscal year: days
sales outstanding and days inventory outstanding as bars stacked above zero
(the days cash waits in stock and in customers' hands), days payables
outstanding as a bar below zero (the days suppliers wait), and the cash
conversion cycle, their sum, as a line. A year with a missing part has no bar
for it and no cycle point (a gap, never a zero); the hover and the 'Show
data' table give the reason. Colours are design tokens (views/theme.py).
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import working_capital as wc
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .theme import theme_name

GROUND = "raised"
HEIGHT = 300
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
# (measure, trace name, colour token, sign drawn): payables below zero.
TRACES = (("dso", "DSO", "chart-3", 1), ("dio", "DIO", "chart-1", 1),
          ("dpo", "DPO (below zero)", "chart-2", -1))
CYCLE_TRACE = "Cash conversion cycle"


def hover_note(r: dict, key: str, src: dict) -> str:
    """What a bar or point rests on, or why it is missing."""
    return wc.value_title(r, key, src)


def wc_figure(rows: list[dict], src: dict, dark: bool = True) -> go.Figure:
    t = theme.theme_tokens(theme.figure_theme(dark))
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    for key, name, colour, sign in TRACES:
        fig.add_trace(go.Bar(
            x=periods, y=[None if r[key] is None else sign * r[key] for r in rows], name=name,
            marker_color=t[colour],
            customdata=[[p, wc.fmt_days(r[key]), hover_note(r, key, src)]
                        for p, r in zip(periods, rows)],
            hovertemplate="<b>%{customdata[0]}</b> " + wc.BY_KEY[key].short
                          + " %{customdata[1]}<br>%{customdata[2]}<extra></extra>"))
    key = "cash_conversion_cycle"
    fig.add_trace(go.Scatter(
        x=periods, y=[r[key] for r in rows], name=CYCLE_TRACE, mode="lines+markers",
        connectgaps=False, line=dict(color=t["text"], width=2),
        marker=dict(color=t["text"], size=7),
        customdata=[[p, wc.fmt_days(r[key]), hover_note(r, key, src)]
                    for p, r in zip(periods, rows)],
        hovertemplate="<b>%{customdata[0]}</b> cycle %{customdata[1]}<br>"
                      "%{customdata[2]}<extra></extra>"))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      barmode="relative", height=HEIGHT, hovermode="closest",
                      margin=dict(l=8, r=8, t=10, b=8),
                      legend=dict(orientation="h", y=-0.15, font_size=theme.px(t["text-xs"])),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(type="category", automargin=True, tickfont_size=theme.px(t["text-xs"]))
    fig.update_yaxes(ticksuffix=" d", zeroline=True, zerolinecolor=t["border-strong"],
                     automargin=True, tickfont_size=theme.px(t["text-xs"]))
    return fig


def summary(r: dict | None) -> str:
    """The latest fiscal year in one sentence, or why there is no cycle."""
    if r is None:
        return "No fiscal year is stored for this company."
    y = r["fiscal_year"]
    if r["cash_conversion_cycle"] is None:
        return f"FY{y} cash conversion cycle: {NOT_AVAILABLE} ({r['cycle_reason']})."
    c = r["cash_conversion_cycle"]
    sense = ("suppliers are paid after customers pay, so suppliers fund the stock and the "
             "receivables" if c < 0 else
             "cash leaves for stock and receivables before it comes back from customers")
    return (f"FY{y}: customers pay in {wc.fmt_days(r['dso'])}, stock is held "
            f"{wc.fmt_days(r['dio'])} and suppliers are paid in {wc.fmt_days(r['dpo'])}, "
            f"a cash conversion cycle of {wc.fmt_days(c)}: {sense}.")


def working_capital_panel(con, ticker: str, dark: bool) -> tuple[go.Figure, str]:
    """The figure and the sentence on the latest fiscal year."""
    rows = wc.rows(con, ticker)
    return wc_figure(rows, wc.sources(con, ticker), dark), summary(rows[-1] if rows else None)


def working_capital_card() -> dbc.Card:
    """The card's frame; the callback fills it."""
    return dbc.Card(id="wc-card", className="mt-3", children=[
        dbc.CardHeader(["Working capital cycle ", html.Span(
            "(every stored fiscal year, balances averaged over the two year ends)",
            className="small text-muted")]),
        dbc.CardBody([
            html.P(id="wc-summary", className="small mb-2"),
            graph_with_data("wc-chart", GRAPH_CONFIG),
            html.P(["Bars above zero are the days cash is tied up: days inventory outstanding "
                    "(average inventory / cost of revenue x 365) and days sales outstanding "
                    "(average receivables / revenue x 365). The bar below zero is days payables "
                    "outstanding (average payables / cost of revenue x 365), the days suppliers "
                    "wait. The line is the cash conversion cycle, DSO + DIO - DPO. A missing "
                    "line leaves a gap, never a zero; the formulas and 10-K sources of each "
                    "year are in the ratio table's tooltips."],
                   className="small text-muted mb-0 mt-1"),
        ]),
    ])


def register(app, db) -> None:
    """Redraw the card when the company or the theme changes."""
    @app.callback(Output("wc-chart", "figure"), Output("wc-summary", "children"),
                  Input("ticker", "value"), Input("theme-light", "value"))
    def _wc(ticker, light):
        return working_capital_panel(db.cursor(), ticker, theme_name(light) == "dark")
