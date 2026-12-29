"""The Trends card's income flow: a Sankey diagram from revenue to net income
for the year chosen by the waterfall's control (income_flow.py builds it).

Colours are design tokens: totals (revenue, gross profit, operating income,
net income) and a bank's revenue parts in the accent, costs in the negative
colour, an inflow (an other-income gain, a tax benefit) in the positive
colour; each link takes its target's colour (its source's, into a total),
made see-through. A derived node says so in its label and gives its formula
in the hover. The figure keeps a minimum width and sits in a box that scrolls
sideways on a phone, so the labels are never cut or shrunk.
"""

from __future__ import annotations

import plotly.graph_objects as go
from dash import Input, Output, dcc, html

from .. import income_flow as inf
from .. import trends as tr
from ..queries import fmt
from . import theme
from .chart_data import data_toggle
from .compare import transition

GROUND = "raised"
HEIGHT = 440
MIN_WIDTH = 720          # px: below this the box scrolls sideways
GRAPH_ID = "income-flow"
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
ROLE_TOKEN = {"total": "accent", "income": "accent", "cost": "negative", "inflow": "positive"}
LINK_ALPHA = 0.38


def _t(dark: bool) -> dict[str, str]:
    return theme.theme_tokens(theme.figure_theme(dark))


def node_label(n: inf.Node) -> str:
    """The label beside a node: its name, then its amount (and 'derived')."""
    amount = fmt(n.value, "usd")
    return f"{n.label}<br>{amount}" + (" derived" if n.derived else "")


def positions(flow: inf.Flow) -> tuple[list[float], list[float]]:
    """x and y of each node's centre (0 to 1): one column per step, the nodes
    of a column stacked in their order with a gap, sized to their value."""
    cols = max(n.column for n in flow.nodes) + 1
    gap = 0.06
    totals = {c: sum(n.value for n in flow.nodes if n.column == c) for c in range(cols)}
    counts = {c: sum(1 for n in flow.nodes if n.column == c) for c in range(cols)}
    span = max(totals[c] * (1 + gap * (counts[c] - 1)) for c in range(cols)) or 1.0
    xs, ys, used = [], [], {c: 0.0 for c in range(cols)}
    for n in flow.nodes:
        c = n.column
        xs.append(min(max(c / (cols - 1) if cols > 1 else 0.5, 0.001), 0.999))
        y = (used[c] + n.value / 2) / span
        ys.append(min(max(y, 0.001), 0.999))
        used[c] += n.value + gap * totals[c]
    return xs, ys


def flow_figure(flow: inf.Flow, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The Sankey of a drawn flow, in USD millions."""
    t = _t(dark)
    index = {n.key: i for i, n in enumerate(flow.nodes)}
    colour = {n.key: t[ROLE_TOKEN[n.role]] for n in flow.nodes}
    role = {n.key: n.role for n in flow.nodes}
    xs, ys = positions(flow)
    link_colour = [theme.rgba(colour[lk.source] if role[lk.target] == "total" else
                              colour[lk.target], LINK_ALPHA) for lk in flow.links]
    labels = {n.key: n.label for n in flow.nodes}
    fig = go.Figure(go.Sankey(
        arrangement="fixed", valueformat=",.0f", valuesuffix="m",
        name="Income flow",
        node=dict(label=[node_label(n) for n in flow.nodes], x=xs, y=ys, pad=14, thickness=14,
                  color=[colour[n.key] for n in flow.nodes], line=dict(width=0),
                  customdata=[[n.label, n.value / 1e6, n.point.hover(), fmt(n.signed, "usd"),
                               n.key] for n in flow.nodes],
                  hovertemplate="<b>%{customdata[0]}</b> %{customdata[3]}<br>%{customdata[2]}"
                                "<extra></extra>"),
        link=dict(source=[index[lk.source] for lk in flow.links],
                  target=[index[lk.target] for lk in flow.links],
                  value=[lk.value / 1e6 for lk in flow.links], color=link_colour,
                  customdata=[[labels[lk.source], labels[lk.target], fmt(lk.value, "usd")]
                              for lk in flow.links],
                  hovertemplate="%{customdata[0]} to %{customdata[1]}: %{customdata[2]}"
                                "<extra></extra>"),
        textfont=dict(color=t["text"], size=theme.px(t["text-xs"]), shadow="none")))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=HEIGHT, margin=dict(l=8, r=8, t=8, b=8),
                      transition=transition(reduced),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    return fig


def empty_figure(dark: bool, height: int = 80) -> go.Figure:
    """No chart: a blank figure on the card's ground (the reason is in the text)."""
    fig = go.Figure()
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=height, margin=dict(l=8, r=8, t=8, b=8))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def flow_note(flow: inf.Flow) -> str:
    """The sentence under the chart: revenue in, net income out, and what was
    folded or drawn as an inflow; or the reason there is no chart."""
    if not flow.drawn:
        return flow.reason or "No flow is stored for this period."
    rev, ni = flow.node("revenue"), flow.node("net_income")
    costs = sum(n.value for n in flow.nodes if n.role == "cost")
    inflows = sum(n.value for n in flow.nodes if n.role == "inflow")
    text = (f"Revenue {fmt(rev.value, 'usd')} less costs {fmt(costs, 'usd')}"
            + (f" plus inflows {fmt(inflows, 'usd')}" if inflows else "")
            + f" leaves net income {fmt(ni.value, 'usd')}"
            + (f" ({fmt(ni.value / rev.value, 'pct')} of revenue)." if rev.value else "."))
    if flow.notes:
        text += " " + " ".join(flow.notes)
    return text


def period_title(period: str | None, ttm_end: str | None) -> str:
    if period == "TTM":
        return f"the trailing twelve months to {ttm_end}" if ttm_end else "the TTM"
    return period or ""


def flow_panel(con, ticker: str | None, period: str | None, dark: bool,
               reduced: bool = False) -> tuple:
    """(figure, the figure box's style, the note, the title) for the app's
    callback. A period the company does not have (a new company before its
    period is set) opens on its latest fiscal year, as the waterfall does."""
    if not ticker:
        return empty_figure(dark), {"display": "none"}, "", ""
    periods = tr.bridge_periods(con, ticker)
    if period not in periods:
        period = next((p for p in periods if p != "TTM"), periods[0] if periods else None)
    if period is None:
        return (empty_figure(dark), {"display": "none"},
                "No fiscal year is stored for this company.", "")
    flow = inf.income_flow(con, ticker, period)
    ttm_end = tr._ttm(con, ticker).period_end if period == "TTM" else None
    title = f"Where the revenue went, USD millions, for {period_title(period, ttm_end)}"
    if not flow.drawn:
        return empty_figure(dark), {"display": "none"}, flow_note(flow), title
    return flow_figure(flow, dark, reduced), {}, flow_note(flow), title


def flow_section() -> html.Div:
    """The card's row: title, the scrolling box with the Sankey, the 'Show
    data' toggle, the sentence and how to read it."""
    return html.Div(className="trend-cell mt-2", children=[
        html.Div(id="income-flow-title", className="trend-title"),
        html.Div(id="income-flow-box", className="income-flow-scroll", tabIndex="0",
                 role="region", **{"aria-label": "Income flow from revenue to net income, "
                                                 "scrolls sideways on a narrow screen"},
                 children=dcc.Graph(id=GRAPH_ID, config=GRAPH_CONFIG,
                                    className="income-flow-graph",
                                    style={"minWidth": f"{MIN_WIDTH}px"})),
        data_toggle(GRAPH_ID),
        html.P("Scroll the diagram sideways to see every step.",
               className="small text-muted mb-1 d-md-none"),
        html.P(id="income-flow-note", className="small mb-1"),
        html.P("Read it left to right: blue boxes are totals as stored, red ones are what each "
               "total paid for, green ones flow in (other income, a tax benefit). Boxes marked "
               "derived are the difference that makes the flows add up; hover a box for its XBRL "
               "tag and accession or its formula. The waterfall's year control above picks the "
               "year.", className="small text-muted mb-0"),
    ])


def register(app, db) -> None:
    """Redrawn on a new company, a new period in the waterfall's control, the
    theme and the browser's reduced-motion setting."""
    from .theme import theme_name

    @app.callback(Output(GRAPH_ID, "figure"), Output("income-flow-box", "style"),
                  Output("income-flow-note", "children"), Output("income-flow-title", "children"),
                  Input("ticker", "value"), Input("bridge-period", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _income_flow(ticker, period, light, reduced):
        return flow_panel(db.cursor(), ticker, period, theme_name(light) == "dark",
                          bool(reduced))
