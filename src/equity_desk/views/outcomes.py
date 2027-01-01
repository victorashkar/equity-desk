"""The last block of the 'Test this rule' section: the range of one-year
results the rule could have had (outcomes.py).

The reader sets the block length here; the drawdown limit is the one of the
rule test above, so the section has a single limit. Two histograms on one
scale, the rule's over buy and hold's, a table of the year's result and one of
the worst drawdowns, and the sentence a screen reader reads out.
"""

from __future__ import annotations

import math

import dash_bootstrap_components as dbc
import numpy as np
import plotly.graph_objects as go
from dash import html
from plotly.subplots import make_subplots

from .. import chance as ch
from .. import outcomes as oc
from .. import rules_backtest as rb
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, live_region, none_figure
from .compare import transition

GROUND = "raised"
HEIGHT = 440
CONFIG = {"displaylogo": False}
RULE_TRACE, HOLD_TRACE = "The rule", "Buy and hold"
MOST_BINS = 100
WIDTHS = (0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)   # points

WHY = (f"The rule test shows the one history that happened. Here {oc.PATHS:,} other years are put "
       "together from blocks of consecutive days of it, and the rule's own daily results, after "
       "costs, are followed along each from $10,000. Once a path's drawdown reaches the limit, the "
       "rest of that year is in cash. Buy and hold gets the same days and has no limit.")
CAVEAT = ("The range comes from the past days of this one symbol, before the sealed holdout, and "
          "assumes the future looks like them: no day worse than the worst of them can appear. "
          "It is not a forecast and not advice.")
BLOCK_HELP = ("Longer blocks keep calm and rough stretches together; blocks of one day mix all days. "
              "The limit is the 'Drawdown limit' box of the rule test above.")


def usd(x: float) -> str:
    return f"${x:,.2f}"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _ordinal(p: int) -> str:
    return "50th (median)" if p == 50 else f"{p}th"


# ------------------------------------------------------------------ the chart

def bins(a: np.ndarray, b: np.ndarray) -> tuple[list[float], float]:
    """(lower edges, width) in points for two sets of results in percent: one
    edge on 0, the smallest round width that needs at most MOST_BINS bins from
    the 0.5th to the 99.5th percentile of both. Results beyond go into the
    first and last bin."""
    low = min(float(np.percentile(x, 0.5)) for x in (a, b))
    high = max(float(np.percentile(x, 99.5)) for x in (a, b))
    for width in WIDTHS:
        first, last = math.floor(low / width), math.floor(high / width)
        if last - first < MOST_BINS:
            break
    return [round(k * width, 6) for k in range(first, last + 1)], width


def counts(values: np.ndarray, edges: list[float]) -> list[int]:
    """How many values fall in each bin, a value on an edge in the bin above it."""
    at = np.searchsorted(edges, values, side="right") - 1
    return np.bincount(np.maximum(at, 0), minlength=len(edges)).tolist()


def _ranges(edges: list[float], width: float) -> list[str]:
    def show(x: float) -> str:
        return f"{round(x, 2) + 0.0:g}%"
    return [f"below {show(edges[0] + width)}",
            *[f"{show(e)} to {show(e + width)}" for e in edges[1:-1]], f"{show(edges[-1])} or more"]


def years_figure(o: oc.Outcomes, dark: bool = True, reduced: bool = False) -> go.Figure:
    if o.problem:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    small = theme.px(t["text-xs"])
    # Rounded, so a path that ends at $10,000.00 is 0 and not a hair under it.
    results = [np.round(p.returns * 100, 6) for p in (o.ruled, o.held)]
    edges, width = bins(*results)
    ranges = _ranges(edges, width)
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.14)
    for row, (p, values, label, colour) in enumerate(
            zip((o.ruled, o.held), results, (RULE_TRACE, HOLD_TRACE), (t["accent"], t["chart-band"])), 1):
        # The table under the chart needs the ranges once; the hover of both
        # bars reads them from the text.
        fig.add_trace(go.Bar(
            x=[round(e + width / 2, 6) for e in edges],
            y=[n * 100 / len(values) for n in counts(values, edges)], width=width * 0.92, name=label,
            marker=dict(color=colour, line=dict(width=0)), hovertext=ranges,
            customdata=[[r] for r in ranges] if row == 1 else None,
            hovertemplate=f"{label}, a year of %{{hovertext}}<br>%{{y:.2f}}% of paths<extra></extra>"),
            row=row, col=1)
        at = [x / rb.START_CASH * 100 - 100 for x in p.dollars()]
        for k, dash in ((0, "dot"), (2, "solid"), (4, "dot")):
            fig.add_vline(x=at[k], line=dict(color=t["text"], width=1.5, dash=dash), row=row, col=1)
        fig.add_annotation(
            x=0, y=1, xref="x domain" if row == 1 else "x2 domain",
            yref="y domain" if row == 1 else "y2 domain", xanchor="left", yanchor="bottom",
            showarrow=False, font=dict(color=t["text"], size=small),
            text=f"{label}: {at[0]:.1f}% / {at[2]:.1f}% / {at[4]:.1f}%")
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=HEIGHT, bargap=0,
                      margin=dict(l=56, r=8, t=28, b=44), showlegend=False, hovermode="closest",
                      transition=transition(reduced), hoverlabel=dict(font_size=small))
    # Blank ticks keep the first label of the x axis clear of the y axis's 0%.
    fig.update_xaxes(ticksuffix="%", ticks="outside", ticklen=6, tickwidth=0)
    fig.update_xaxes(title_text="Result of the year", title_standoff=8, row=2, col=1)
    fig.update_yaxes(title_text="Paths", ticksuffix="%", rangemode="tozero", nticks=5)
    return fig


# ------------------------------------------------------------------ the tables and the sentences

def _table(head: tuple[str, ...], rows: list[tuple], table_id: str) -> dbc.Table:
    return dbc.Table([
        html.Thead(html.Tr([html.Th(h, scope="col", className="text-end" if i else None)
                            for i, h in enumerate(head)])),
        html.Tbody([html.Tr([html.Th(label, scope="row", title=title or None),
                             *[html.Td(x, className="text-end") for x in cells]])
                    for label, title, *cells in rows])],
        **{**FIN_TABLE, "hover": False}, id=table_id)


def _meaning(p: int) -> str:
    return f"{p} in 100 paths were worse"


def result_table(o: oc.Outcomes) -> dbc.Table:
    both = (o.ruled, o.held)
    rows = [(_ordinal(p), _meaning(p),
             *[[usd(x.dollars()[i]), html.Br(), _pct(x.dollars()[i] / rb.START_CASH - 1)] for x in both])
            for i, p in enumerate(oc.PERCENTILES)]
    rows += [
        ("Paths that lose money", "Ended below $10,000.00", *[_pct(x.losing) for x in both]),
        (f"Paths that reach the {o.settings.drawdown_pct:g}% drawdown limit",
         "A close that far under the path's highest close", [_pct(o.ruled.reached), html.Br(), "then in cash"],
         [_pct(o.held.reached), html.Br(), "and held on"])]
    return _table(("Result of the year, percentile", RULE_TRACE, HOLD_TRACE), rows, "rb-years-table")


def drawdown_table(o: oc.Outcomes) -> dbc.Table:
    both = (o.ruled.drawdowns(), o.held.drawdowns())
    return _table(("Worst drawdown in the year, percentile", RULE_TRACE, HOLD_TRACE),
                  [(_ordinal(p), _meaning(p), *[_pct(x[i]) for x in both])
                   for i, p in enumerate(oc.PERCENTILES)], "rb-years-drawdowns")


def sentence(o: oc.Outcomes) -> str:
    a, b = o.ruled.dollars(), o.held.dollars()
    return (f"{o.symbol} on '{o.rule.label}': nine in ten of the {len(o.ruled.final):,} years ended "
            f"between {usd(a[0])} and {usd(a[-1])} under the rule and between {usd(b[0])} and "
            f"{usd(b[-1])} held throughout. {_pct(o.ruled.losing)} of the rule's years lost money, and "
            f"the {o.settings.drawdown_pct:g}% drawdown limit stopped {_pct(o.ruled.reached)}.")


def note(o: oc.Outcomes) -> str:
    few = (f" {o.trades:,} trades are few (below {ch.FEW_TRADES}): the range repeats the luck of those."
           if o.trades < ch.FEW_TRADES else "")
    return (f"Each year is {o.year} days in blocks of {o.block}, drawn from the {o.days:,} daily "
            f"changes from {o.first} to {o.last}. In those days the rule made {o.trades:,} trades, run "
            "without its drawdown limit, which is applied inside each path instead. The two tables are "
            f"ranked separately: the year at a percentile of one is not the year at it in the other.{few}")


def outcomes_panel(con, symbol: str | None, rule: str = rb.DEFAULT_RULE,
                   settings: rb.Settings = rb.Settings(), period: str = rb.DEFAULT_PERIOD,
                   block: int | None = oc.BLOCK_DAYS, dark: bool = True, reduced: bool = False,
                   o: oc.Outcomes | None = None) -> tuple:
    """(the sentence, the tables and the note, the chart); the reason and an
    empty chart when there is no range. `o` is the range when it is already
    worked out."""
    o = o or oc.run(con, symbol or "", rule, settings, period, block)
    if o.problem:
        return o.problem, None, years_figure(o, dark, reduced)
    return (sentence(o), [result_table(o), drawdown_table(o), html.P(note(o), className="mb-3")],
            years_figure(o, dark, reduced))


# ------------------------------------------------------------------ layout and callback

def outcomes_block() -> html.Div:
    lo, hi = oc.BLOCK_BOUNDS
    return html.Div([
        html.H3("The range of one-year outcomes", className="h6 mt-3"),
        html.P(WHY, className="small text-muted mb-2"),
        html.P(CAVEAT, className="small mb-2", id="rb-years-caveat"),
        dbc.Row([
            dbc.Col([
                field_label("Block length (days)", "rb-block", visible=True),
                dbc.Input(id="rb-block", type="number", min=lo, max=hi, step=1, debounce=True,
                          value=oc.BLOCK_DAYS, size="sm", className="w-auto"),
                html.P(BLOCK_HELP, className="small text-muted mt-1 mb-2"),
                live_region("rb-years-live"),
                html.Div(id="rb-years-box", className="small")], lg=5, className="ed-section"),
            dbc.Col([html.H4(f"{oc.PATHS:,} one-year results", className="h6"),
                     html.P("Dotted, solid, dotted line: the 5th percentile, the median and the 95th, "
                            "in the order of the figures above each chart.",
                            className="small text-muted mb-0"),
                     graph_with_data("rb-years", CONFIG)], lg=7, className="ed-section")]),
    ], id="rb-outcomes")


def register(app, db, input_ids: tuple[str, ...], settings_from_inputs) -> None:
    from dash import Input, Output

    from .theme import theme_name

    @app.callback(Output("rb-years-live", "children"), Output("rb-years-box", "children"),
                  Output("rb-years", "figure"),
                  Input("symbol", "value"), Input("rb-rule", "value"), Input("rb-period", "value"),
                  *[Input(i, "value") for i in input_ids], Input("rb-block", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _years(symbol, rule, period, *rest):
        *values, block, light, reduced = rest
        return outcomes_panel(db.cursor(), symbol, rule or rb.DEFAULT_RULE,
                              settings_from_inputs(values), period or rb.DEFAULT_PERIOD, block,
                              theme_name(light) == "dark", bool(reduced))
