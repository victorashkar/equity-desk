"""The Company view's Valuation history card: one multiple (P/E, EV/EBIT or
EV/revenue) at every month end, from the filings public then
(mart.multiples_history), against its own median and interquartile range,
with the latest value marked and its percentile in the company's own history.

Every colour is a design token (views/theme.py): the multiple in the accent,
the 25th to 75th percentile band a light fill of the same accent, the median
a dashed line in the muted text colour, the latest value in the highlight
token used for the DCF's implied point. A month end with no value (a loss, a
missing line, no share count) is a gap in the line, never a zero.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import multiples_history as mh
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import empty_state, none_figure
from .theme import theme_name

GROUND = "raised"
HEIGHT = 340
# The axis stops at the 75th percentile plus this many interquartile ranges,
# so one year of an unusual profit or loss (Coca-Cola's P/E above 140x after
# the 2017 tax charge) does not flatten the rest; points above it are counted
# in the sentence above the chart.
AXIS_IQRS = 3
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
OPTIONS = [{"label": label, "value": key} for key, label in mh.MULTIPLES]


def times(v: float | None) -> str:
    return NOT_AVAILABLE if v is None else f"{v:,.1f}x"


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def period_text(r: dict) -> str:
    if r["basis"] is None:
        return "no 10-K or 10-Q filed yet"
    return f"{r['basis']} to {r['period_end'].isoformat()}"


def note_text(r: dict, multiple: str) -> str:
    """What a point rests on, or why it is not available."""
    if r[multiple] is None:
        return f"{NOT_AVAILABLE} ({r[f'{multiple}_reason']})"
    shares = (f"shares as of {r['shares_as_of'].isoformat()}"
              + (f" x {r['split_factor']:g} for later splits" if r["split_factor"] != 1 else ""))
    return f"figures filed by {r['figures_known_from'].isoformat()}; {shares}"


def history_figure(rows: list[dict], multiple: str, s: mh.Summary, dark: bool = True) -> go.Figure:
    """The multiple by month end, the interquartile band and median of its
    own history, and the latest value marked."""
    label = mh.LABELS[multiple]
    t = theme.theme_tokens(theme.figure_theme(dark))
    if s.n == 0:
        fig = none_figure(dark, GROUND)
        fig.add_annotation(text=f"{label}: {NOT_AVAILABLE} at any month end", showarrow=False,
                           x=0.5, y=0.5, xref="paper", yref="paper",
                           font=dict(color=t["na"], size=theme.px(t["text-sm"])))
        return fig
    xs = [r["month_end"].isoformat() for r in rows]
    fig = go.Figure()
    if s.enough:
        band = theme.rgba(t["accent"], 0.22 if dark else 0.16)
        fig.add_trace(go.Scatter(x=xs, y=[s.q1] * len(xs), name="25th percentile", mode="lines",
                                 line=dict(width=0, color=band), showlegend=False,
                                 hovertemplate="25th percentile %{y:.1f}x<extra></extra>"))
        fig.add_trace(go.Scatter(x=xs, y=[s.q3] * len(xs), name="75th percentile", mode="lines",
                                 line=dict(width=0, color=band), fill="tonexty", fillcolor=band,
                                 showlegend=False,
                                 hovertemplate="75th percentile %{y:.1f}x<extra></extra>"))
        fig.add_trace(go.Scatter(x=xs, y=[s.median] * len(xs), name="Median", mode="lines",
                                 line=dict(color=t["muted"], width=1.5, dash="dash"),
                                 hovertemplate="Median %{y:.1f}x<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=xs, y=[r[multiple] for r in rows], name=label, mode="lines", connectgaps=False,
        line=dict(color=t["accent"], width=2),
        customdata=[[period_text(r), note_text(r, multiple)] for r in rows],
        hovertemplate="<b>%{x|%b %Y}</b> " + label + " %{y:.1f}x<br>%{customdata[0]}<br>"
                      "%{customdata[1]}<extra></extra>"))
    if s.latest is not None:
        last = rows[-1]
        pct = f", {ordinal(round(s.percentile * 100))} percentile" if s.percentile is not None else ""
        fig.add_trace(go.Scatter(
            x=[xs[-1]], y=[s.latest], name="Latest", mode="markers",
            marker=dict(color=t["chart-implied"], size=11, line=dict(color=t[GROUND], width=2)),
            customdata=[[period_text(last), note_text(last, multiple)]],
            hovertemplate="<b>Latest, %{x}</b> " + label + " %{y:.1f}x" + pct
                          + "<br>%{customdata[0]}<extra></extra>"))
        fig.add_annotation(x=xs[-1], y=s.latest, text=f"{times(s.latest)}{pct}", showarrow=False,
                           xanchor="right", yanchor="bottom", yshift=8,
                           bgcolor=theme.rgba(t[GROUND], 0.85), borderpad=2,
                           font=dict(color=t["text"], size=theme.px(t["text-xs"])))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=HEIGHT, margin=dict(l=8, r=8, t=8, b=8), hovermode="closest",
                      legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(type="date", automargin=True)
    fig.update_yaxes(ticksuffix="x", rangemode="tozero", automargin=True)
    top = axis_top(rows, multiple, s)
    if top is not None:
        low = min(0.0, min(r[multiple] for r in rows if r[multiple] is not None))
        fig.update_yaxes(range=[low, top * 1.04])
    return fig


def axis_top(rows: list[dict], multiple: str, s: mh.Summary) -> float | None:
    """Where the y axis stops when some month ends lie far above the rest
    (beyond the 75th percentile plus AXIS_IQRS interquartile ranges, and the
    latest value); None when every point fits."""
    if not s.enough:
        return None
    top = max(s.q3 + AXIS_IQRS * (s.q3 - s.q1), s.latest or 0.0)
    return top if any(r[multiple] is not None and r[multiple] > top for r in rows) else None


def summary_text(s: mh.Summary, label: str, rows: list[dict]) -> str:
    """One paragraph: the latest value, where it sits in its own history, the
    median and the middle half, or why there is not enough history."""
    if s.n == 0:
        reasons = [r[f"{s.multiple}_reason"] for r in rows if r[f"{s.multiple}_reason"]]
        common = max(set(reasons), key=reasons.count) if reasons else ""
        return f"{label} is {NOT_AVAILABLE} at every stored month end ({common})."
    last = rows[-1]
    latest = (f"{label} {times(s.latest)} at the latest close, {s.latest_date.isoformat()} "
              f"({period_text(last)})" if s.latest is not None else
              f"{label} at the latest close ({s.latest_date.isoformat()}) is {NOT_AVAILABLE} "
              f"({s.latest_reason})")
    span = (f"{s.n} of {s.months} month ends from {s.first.strftime('%b %Y')} to "
            f"{s.last.strftime('%b %Y')} have a value")
    if not s.enough:
        return f"{latest}. {span}: fewer than {mh.MIN_POINTS}, too few for a median and range."
    where = (f", the {ordinal(round(s.percentile * 100))} percentile of its own history "
             f"(0 the lowest month end, 100 the highest)" if s.percentile is not None else "")
    return (f"{latest}{where}. {span}; median {times(s.median)}, the middle half between "
            f"{times(s.q1)} and {times(s.q3)}.")


def above_axis_text(rows: list[dict], multiple: str, top: float | None) -> str:
    """The month ends the axis leaves out, counted with the highest value."""
    above = [r for r in rows if top is not None and r[multiple] is not None and r[multiple] > top]
    if not above:
        return ""
    return (f" {len(above)} month ends lie above the chart's axis, up to "
            f"{times(max(r[multiple] for r in above))} ({above[0]['month_end'].strftime('%b %Y')} "
            f"to {above[-1]['month_end'].strftime('%b %Y')}).")


def history_panel(con, ticker: str, multiple: str, dark: bool) -> tuple:
    """The figure and summary sentence (or the empty state) for the app's callback."""
    multiple = multiple if multiple in mh.LABELS else "pe"
    rows = mh.history(con, ticker)
    if not rows:
        return none_figure(dark, GROUND), empty_state(
            "No stored prices for this company, so no history.",
            "the net income, operating income and revenue the multiples would use, under Statements.")
    s = mh.summarise(rows, multiple)
    return (history_figure(rows, multiple, s, dark),
            summary_text(s, mh.LABELS[multiple], rows)
            + above_axis_text(rows, multiple, axis_top(rows, multiple, s)))


def history_card() -> dbc.Card:
    """The card's frame; the callback fills the figure and the sentence."""
    return dbc.Card(id="history-card", className="mt-3", children=[
        dbc.CardHeader(["Valuation history ", html.Span(
            "(the multiple at every month end, from the 10-K and 10-Q figures filed by that "
            "day; against the company's own past, not its peers)", className="small text-muted")]),
        dbc.CardBody([
            dbc.RadioItems(id="history-multiple", value="pe", inline=True, options=OPTIONS,
                           className="small mb-1"),
            html.Div(id="history-summary", className="small mb-2"),
            graph_with_data("history-chart", GRAPH_CONFIG),
            html.P(["Each point uses the trailing twelve months to the latest quarter filed by "
                    "that month end (the latest fiscal year before four quarters are filed), the "
                    "cover-page share count filed by then and the close, put on one share basis "
                    "by later splits. A loss or a missing line is a gap. The shaded band is the "
                    "25th to 75th percentile of the month ends shown, the dashed line the median; "
                    "month ends far above the rest are counted above the chart and left off the axis "
                    "(their values are in 'Show data'). ",
                    html.Strong("Cheap or expensive against its own past is not a forecast.")],
                   className="small text-muted mb-0 mt-1"),
        ]),
    ])


def register(app, db) -> None:
    """Redraw the card when the company, the multiple or the theme changes."""
    @app.callback(Output("history-chart", "figure"), Output("history-summary", "children"),
                  Input("ticker", "value"), Input("history-multiple", "value"),
                  Input("theme-light", "value"))
    def _history(ticker, multiple, light):
        return history_panel(db.cursor(), ticker, multiple, theme_name(light) == "dark")
