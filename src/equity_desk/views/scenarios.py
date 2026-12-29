"""Scenarios and tornado of the DCF card (valuation.scenarios, valuation.tornado).

The scenario table shows bear, base and bull: revenue growth and operating
margin from the company's own filed years, the other assumptions at the
sliders, with the value per share and its gap to the close.

The tornado has one row per assumption, largest swing at the top. Each row is
two bars from the base DCF: one to the value with that input at the low end of
its stated range (chart-3 blue), one to the value at the high end (chart-4
orange). Blue and orange stay apart for the common colour-vision deficiencies;
the row label also states the two inputs and the hover gives both values, so
colour is never the only cue. The base DCF is a dashed line in the text colour.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import valuation as val
from . import theme
from .common import FIN_TABLE, none_figure, pct, per_share

LOW_COLOUR, HIGH_COLOUR = "chart-3", "chart-4"


def _input(key: str, x: float) -> str:
    return f"{x:.2f}" if val.SPECS_BY_KEY[key].unit == "x" else pct(x, 2)


def bar_label(b: val.Bar) -> str:
    return f"{b.label} ({_input(b.key, b.low_input)} to {_input(b.key, b.high_input)})"


def scenario_table(s: val.Scenarios, price: float | None, price_date: str | None) -> list:
    """The table, or the reason the scenarios are not available."""
    if not s.available:
        return [html.P(f"Scenarios {s.reason}.", className="small", id="dcf-scenarios-na")]
    head = html.Thead(html.Tr([html.Th(h, className="text-end" if i else "") for i, h in enumerate(
        ["Scenario", "Revenue growth", "Operating margin", "Per share", "Gap to close"])]))
    body = []
    for r in s.rows:
        value = per_share(r.per_share) if r.per_share is not None else "WACC <= terminal growth"
        gap = pct(r.gap) if r.gap is not None else ("no stored close" if price is None else "")
        cls = "fw-bold" if r.name == "Base" else ""
        body.append(html.Tr([html.Td(f"{r.name} ({r.percentile * 100:.0f}th)", className=cls)] +
                            [html.Td(x, className="text-end " + cls) for x in
                             (pct(r.revenue_growth, 2), pct(r.operating_margin, 2), value, gap)]))
    return [dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-scenarios"),
            html.P((f"Gap to the ${price:,.2f} close of {price_date}. " if price is not None else "")
                   + f"Rule: {s.reason}. Percentiles interpolate in a straight line between the "
                   "sorted years, as a spreadsheet's PERCENTILE.INC.", className="small text-muted")]


def tornado_figure(t: val.Tornado, dark: bool = True) -> go.Figure:
    """Two bars per assumption from the base DCF, to the value at the low and
    at the high input; largest swing at the top."""
    name = theme.figure_theme(dark)
    tok = theme.theme_tokens(name)
    labels = [bar_label(b) for b in t.bars]
    fig = go.Figure()
    for end, colour in (("low", LOW_COLOUR), ("high", HIGH_COLOUR)):
        drawn = [b for b in t.bars if getattr(b, f"{end}_value") is not None]
        fig.add_trace(go.Bar(
            y=[bar_label(b) for b in drawn],
            x=[getattr(b, f"{end}_value") - t.base_value for b in drawn],
            base=[t.base_value] * len(drawn), orientation="h",
            name=f"Input at the {end} end", width=0.6,
            marker=dict(color=tok[colour], line=dict(width=1, color=tok["raised"])),
            customdata=[[_input(b.key, getattr(b, f"{end}_input")), getattr(b, f"{end}_value")]
                        for b in drawn],
            hovertemplate="<b>%{y}</b><br>Input %{customdata[0]}: value $%{customdata[1]:,.2f}"
                          "<extra></extra>"))
    for b in t.bars:
        if b.reason:
            fig.add_annotation(y=bar_label(b), x=1, xref="paper", xanchor="right", showarrow=False,
                               text=b.reason, font=dict(color=tok["muted"],
                                                        size=theme.px(tok["text-xs"])))
    fig.add_vline(x=t.base_value, line=dict(color=tok["text"], width=2, dash="dash"))
    fig.add_annotation(x=t.base_value, y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text=f"Base DCF ${t.base_value:,.2f}", font=dict(color=tok["text"]))
    fig.update_layout(
        template=theme.plotly_template(name, "raised"), height=90 + 34 * len(t.bars),
        margin=dict(l=0, r=10, t=30, b=40), barmode="overlay", bargap=0.35,
        legend=dict(orientation="h", y=-0.08, yanchor="top", x=0),
        xaxis=dict(tickprefix="$"),
        yaxis=dict(categoryorder="array", categoryarray=labels, autorange="reversed",
                   automargin=True),
        hovermode="closest")
    return fig


def tornado_note(t: val.Tornado) -> str:
    top = t.bars[0]
    if top.swing is None:
        return "No assumption could be moved both ways; see the reasons on the chart."
    lo, hi = sorted((top.low_value, top.high_value))
    return (f"{top.label} moves the value most: from ${lo:,.2f} to ${hi:,.2f} as it goes from "
            f"{_input(top.key, top.low_input)} to {_input(top.key, top.high_input)}, against a "
            f"base of ${t.base_value:,.2f}. Each row moves one assumption by a stated step "
            "(growth, margin, tax, working capital, RONIC and terminal margin 2 points, "
            "reinvestment and debt weight 5, equity risk premium, cost of debt and stock-based "
            "compensation 1, terminal growth 0.5, beta 0.2), kept within its slider, with the "
            "other twelve at the sliders.")


def dcf_scenarios(inputs: val.Inputs, overrides: dict[str, float | None],
                  dark: bool = True) -> tuple[list, go.Figure, str]:
    """Scenario table, tornado figure and the line under it, for the sliders."""
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None or inputs.risk_free is None:
        msg = "Scenarios and the tornado appear once the DCF above can run."
        return [html.P(msg, className="small")], none_figure(dark, "raised"), ""
    if a.discount_rate <= a.terminal_growth:
        msg = "Not computed: the WACC must be above terminal growth."
        return [html.P(msg, className="small")], none_figure(dark, "raised"), ""
    s = val.scenarios(inputs.history, inputs.base, a, inputs.price)
    t = val.tornado(inputs.base, a)
    return (scenario_table(s, inputs.price, inputs.price_date), tornado_figure(t, dark),
            tornado_note(t))
