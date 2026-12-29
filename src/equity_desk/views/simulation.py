"""The DCF card's Monte Carlo panel (valuation.simulate).

Two charts and two tables:

- the distribution of value per share over the 10,000 runs, as two panels
  on one value axis: the share of runs in each of 40 equal bins between the
  1st and 99th percentile (bars, accent), and below it the share of all runs
  at or below each bin's upper edge (the cumulative curve, chart-1). Each
  panel has its own single y scale; there is no second axis. The close, the
  card's base case and the 10th, 50th and 90th percentiles are vertical lines
  through both panels, named at the top, each in its own dash pattern so
  colour is never the only cue;
- the contribution chart: one horizontal bar per input, its rank
  correlation with the value, positive in the positive token and negative in
  the negative one, the sign also printed in the label;
- the figures (percentiles, mean, standard deviation, its sampling error,
  share above the close, the redraws, the copula's setting and the rank
  correlation the draws reached), and the five ranges with their source.

Both figures carry the design system's transition, none under reduced
motion, and a 'Show data' table built from their traces.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html
from plotly.subplots import make_subplots

from .. import valuation as val
from . import theme
from .common import FIN_TABLE, definition_list, none_figure, pct, per_share
from .compare import transition

GROUND = "raised"
# (name, token, dash) of each vertical marker.
MARKERS = (("Close", "text", "solid"), ("Base case", "chart-marker", "dash"),
           ("P10", "muted", "dot"), ("P50", "muted", "dashdot"), ("P90", "muted", "dot"))


def _input(key: str, x: float) -> str:
    return pct(x, 2)


def markers(s: val.Simulation) -> list[tuple[str, float]]:
    """(name, value per share) of each marked line; no close without a price."""
    p = s.percentiles
    out = [] if s.price is None else [("Close", s.price)]
    out += [("Base case", s.base_value), ("P10", p[0.10]), ("P50", p[0.50]), ("P90", p[0.90])]
    return out


def label_levels(xs: list[float], lo: float, hi: float, gap: float = 0.12) -> list[int]:
    """A row for each marker's label so that no two labels in a row sit
    closer than `gap` of the axis: walking left to right, each label takes
    the lowest row whose last label is far enough to its left."""
    span = max(hi - lo, 1e-9)
    last: list[float] = []
    out = [0] * len(xs)
    for i in sorted(range(len(xs)), key=lambda k: xs[k]):
        row = next((r for r, x in enumerate(last) if (xs[i] - x) / span >= gap), len(last))
        if row == len(last):
            last.append(xs[i])
        else:
            last[row] = xs[i]
        out[i] = row
    return out


def distribution_figure(s: val.Simulation, dark: bool = True, reduced: bool = False) -> go.Figure:
    name = theme.figure_theme(dark)
    tok = theme.theme_tokens(name)
    edges, counts = s.histogram()
    centres = [round(float(lo + hi) / 2, 2) for lo, hi in zip(edges[:-1], edges[1:])]
    width = float(edges[1] - edges[0])
    ranges = [f"${lo:,.2f} to ${hi:,.2f}" for lo, hi in zip(edges[:-1], edges[1:])]
    shares = [100 * c / s.runs for c in counts]
    cumulative = [100 * float(x) for x in s.share_at_or_below(edges[1:])]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        row_heights=[0.62, 0.38])
    fig.add_trace(go.Bar(
        x=centres, y=shares, width=width * 0.92, name="Share of runs in the bin",
        marker=dict(color=tok["accent"], line=dict(width=0)),
        customdata=[[r] for r in ranges],
        hovertemplate="%{customdata[0]}<br>%{y:.2f}% of runs<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=centres, y=cumulative, mode="lines", name="Share of runs at or below the bin's top",
        line=dict(color=tok["chart-1"], width=2, shape="hv"),
        customdata=[[r] for r in ranges],
        hovertemplate="At or below the top of %{customdata[0]}: %{y:.2f}% of runs<extra></extra>"),
        row=2, col=1)
    style = {m[0]: m for m in MARKERS}
    marks = markers(s)
    levels = label_levels([x for _, x in marks], float(edges[0]), float(edges[-1]))
    for (label, x), level in zip(marks, levels):
        _, colour, dash = style[label]
        for row in (1, 2):
            fig.add_vline(x=x, line=dict(color=tok[colour], width=2 if label in ("Close", "Base case") else 1.5,
                                         dash=dash), row=row, col=1)
        fig.add_annotation(x=x, y=1.0 + 0.075 * level, xref="x", yref="paper", yanchor="bottom",
                           showarrow=False, text=label,
                           font=dict(color=tok["text"], size=theme.px(tok["text-xs"])))
    top = 30 + 26 * (max(levels) + 1)
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=380 + top,
        margin=dict(l=0, r=10, t=top, b=40), bargap=0, showlegend=True,
        legend=dict(orientation="h", y=-0.1, yanchor="top", x=0),
        hovermode="closest", transition=transition(reduced))
    fig.update_yaxes(automargin=True)
    fig.update_yaxes(title_text="% of runs", ticksuffix="%", row=1, col=1)
    fig.update_yaxes(title_text="% at or below", ticksuffix="%", range=[0, 100], row=2, col=1)
    fig.update_xaxes(tickprefix="$", row=2, col=1)
    return fig


def contribution_label(c: val.Contribution) -> str:
    return c.label


def contribution_figure(s: val.Simulation, dark: bool = True, reduced: bool = False) -> go.Figure:
    name = theme.figure_theme(dark)
    tok = theme.theme_tokens(name)
    drawn = [c for c in s.contributions if c.rank_corr is not None]
    by_key = {r.key: r for r in s.ranges}
    fig = go.Figure(go.Bar(
        y=[contribution_label(c) for c in drawn], x=[c.rank_corr for c in drawn],
        base=[0.0] * len(drawn), orientation="h", name="Rank correlation with the value",
        width=0.6,
        marker=dict(color=[tok["positive"] if c.rank_corr >= 0 else tok["negative"] for c in drawn],
                    line=dict(width=1, color=tok[GROUND])),
        customdata=[[f"{_input(c.key, by_key[c.key].low)} to {_input(c.key, by_key[c.key].high)}",
                     "value rises with it" if c.rank_corr >= 0 else "value falls as it rises"]
                    for c in drawn],
        text=[f"{c.rank_corr:+.2f}" for c in drawn], textposition="outside",
        textfont=dict(color=tok["text"]),
        hovertemplate="<b>%{y}</b> (%{customdata[0]})<br>Rank correlation %{x:+.2f}: "
                      "%{customdata[1]}<extra></extra>"))
    for c in s.contributions:
        if c.rank_corr is None:
            fig.add_annotation(x=0, y=c.label, showarrow=False, xanchor="left", text=c.reason,
                               font=dict(color=tok["muted"], size=theme.px(tok["text-xs"])))
    labels = [c.label for c in s.contributions]
    fig.add_vline(x=0, line=dict(color=tok["muted"], width=1))
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=80 + 40 * len(labels),
        margin=dict(l=0, r=10, t=10, b=30), showlegend=False, hovermode="closest",
        xaxis=dict(range=[-1.15, 1.15], zeroline=False, title_text="Rank correlation with value"),
        yaxis=dict(categoryorder="array", categoryarray=labels, autorange="reversed",
                   automargin=True),
        transition=transition(reduced))
    return fig


def range_table(s: val.Simulation) -> html.Div:
    """Each input's low, mode and high, and under the table where each low
    and high comes from."""
    head = html.Thead(html.Tr([html.Th("Input")] + [html.Th(h, className="text-end") for h in
                                                     ("Low", "Mode (slider)", "High")]))
    body = [html.Tr([html.Th(r.label)]
                    + [html.Td(_input(r.key, x), className="text-end") for x in (r.low, r.mode, r.high)])
            for r in s.ranges]
    return html.Div([
        dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-sim-ranges"),
        html.Ul([html.Li(f"{r.label}: {r.source}.") for r in s.ranges],
                className="small text-muted ps-3", id="dcf-sim-sources"),
    ])


def summary_items(s: val.Simulation, price_date: str | None) -> list[tuple[str, str]]:
    p = s.percentiles
    items = [
        ("Runs", f"{s.runs:,} (seed {s.seed})"),
        ("Base case (the card's DCF)", f"{per_share(s.base_value)}, at the "
                                       f"{s.base_percentile * 100:.0f}th percentile of the runs"),
        ("10th percentile", per_share(p[0.10])),
        ("50th percentile (median)", per_share(p[0.50])),
        ("90th percentile", per_share(p[0.90])),
        ("Mean", f"{per_share(s.mean)} (sampling error {per_share(s.std_error)}: standard "
                 f"deviation {per_share(s.std)} / square root of the runs)"),
    ]
    if s.price is None:
        items.append(("Share of runs above the close", "not available: no stored close"))
    else:
        items.append((f"Share of runs above the close (${s.price:,.2f}, {price_date})",
                      pct(s.share_above_close, 1)))
    achieved = s.achieved_rank_corr
    items += [
        ("Redrawn (terminal growth not below the WACC)", f"{s.redraws:,} runs"),
        ("Rank correlation, growth with margin", f"set {s.rank_corr_setting:.2f}, drawn "
         + ("not available (a range has no width)" if achieved is None else f"{achieved:.3f}")),
    ]
    return items


def simulation_note(s: val.Simulation) -> str:
    p = s.percentiles
    top = next((c for c in s.contributions if c.rank_corr is not None), None)
    text = (f"Eight runs in ten fall between {per_share(p[0.10])} and {per_share(p[0.90])} a share. ")
    if s.price is not None:
        text += f"{pct(s.share_above_close, 1)} of the runs are worth more than the close. "
    if top is not None:
        text += (f"The value follows {top.label.lower()} most closely (rank correlation "
                 f"{top.rank_corr:+.2f}). ")
    edges, counts = s.histogram()
    text += (f"The chart shows the runs from {per_share(float(edges[0]))} to "
             f"{per_share(float(edges[-1]))} (the 1st to 99th percentile); the "
             f"{s.runs - int(counts.sum()):,} runs beyond are left off the chart but counted in "
             "every figure.")
    return text


def dcf_simulation(inputs: val.Inputs, overrides: dict, dark: bool = True,
                   reduced: bool = False) -> tuple[list, go.Figure, go.Figure, str]:
    """The figures box, the distribution, the contribution chart and the
    sentence under them; empty figures and the reason when there is no DCF."""
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None or inputs.risk_free is None:
        msg = "The simulation appears once the DCF above can run."
        return [html.P(msg, className="small")], none_figure(dark, GROUND), none_figure(dark, GROUND), ""
    if a.discount_rate <= a.terminal_growth:
        msg = "Not computed: the WACC must be above terminal growth."
        return [html.P(msg, className="small")], none_figure(dark, GROUND), none_figure(dark, GROUND), ""
    s = val.simulate(inputs.base, a, inputs.history, inputs.price)
    box = [definition_list(summary_items(s, inputs.price_date), "snapshot", id="dcf-sim-summary"),
           range_table(s)]
    return (box, distribution_figure(s, dark, reduced), contribution_figure(s, dark, reduced),
            simulation_note(s))


def simulation_section() -> list:
    """The panel's place on the DCF card, under the scenarios and tornado."""
    from .chart_data import graph_with_data
    return [
        html.H6("Monte Carlo: the value when the assumptions move together", className="mt-3"),
        html.P("Revenue growth, operating margin, reinvestment rate, WACC and terminal growth are "
               "each drawn 10,000 times from a triangle running from the low to the high of the "
               "ranges above (the bear and bull scenarios, the tornado's steps and the grid's "
               "edges), most likely at the slider; growth and margin tend to move together. Each "
               "draw is one DCF. Top: how many runs land at each value; below: the share at or "
               "below it. Hover a bar for its range.", className="small text-muted mb-1"),
        graph_with_data("dcf-sim-hist", {"displaylogo": False}),
        html.P(id="dcf-sim-note", className="small"),
        dbc.Row([
            dbc.Col([html.Div(id="dcf-sim-box", className="small")], lg=6),
            dbc.Col([
                html.P("Which input the value follows: the rank correlation of each input's "
                       "draws with the value (+1: always rises with it, 0: no link).",
                       className="small text-muted mb-1"),
                graph_with_data("dcf-sim-contrib", {"displaylogo": False}),
            ], lg=6),
        ]),
    ]


def register(app, db) -> None:
    """The panel's callback: redrawn on every slider or switch move, a new
    company, the theme and the browser's reduced-motion setting."""
    from dash import Input, Output

    from .dcf import DCF_IN, overrides_from_sliders
    from .theme import theme_name

    @app.callback(Output("dcf-sim-box", "children"), Output("dcf-sim-hist", "figure"),
                  Output("dcf-sim-contrib", "figure"), Output("dcf-sim-note", "children"),
                  Input("ticker", "value"), *DCF_IN, Input("theme-light", "value"),
                  Input("reduced-motion", "data"))
    def _dcf_simulation(ticker, values, mid, sbc, synth, ronic, fade, light, reduced):
        inputs = val.company_inputs(db.cursor(), ticker)
        return dcf_simulation(inputs, overrides_from_sliders(values, mid, sbc, inputs, synth, ronic, fade),
                              dark=theme_name(light) == "dark", reduced=bool(reduced))
