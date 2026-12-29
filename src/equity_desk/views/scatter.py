"""The Screener's scatter, above the results table: the companies that pass
the filters on any two of the screener's metrics (scatter.py builds the
numbers).

- One trace per SIC division, coloured by its division-<letter> token and
  drawn with its own marker shape, so a division is told apart by shape as
  well as colour. Clicking a division in the legend hides or shows it with
  its median lines (one legend group per division).
- Each division's median of the x values (a vertical dashed line across the
  division's y range) and of the y values (a horizontal one across its x
  range), in the division's colour.
- The regression line of a multiple on ROIC or revenue growth with its 95%
  band, in the text colour under the points, when the axes are such a pair
  (scatter.fit_line); its own legend entry hides both.
- Hover: ticker, company, division, both values and both formulas. A click
  on a point opens the company in the Company view (app.py sets ?ticker=).
- Percent metrics are drawn in percent (15 for 15%), multiples as they are;
  a log axis is offered for the multiples.
- Redraws with the design system's transition, none under reduced motion
  (views/compare.transition); 'Show data' lists every trace point by point.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import ALL, Input, Output, dcc, html
from dash.exceptions import PreventUpdate

from .. import scatter as sc
from .. import screener as scr
from ..queries import fmt
from . import theme
from .chart_data import graph_with_data
from .common import field_label, none_figure
from .compare import transition
from .screener import screened_rows
from .theme import theme_name

GRAPH_ID = "scr-scatter"
GROUND = "raised"
HEIGHT = 440
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
# A second channel beside colour: one marker shape per division.
SYMBOLS = {"B": "square", "C": "triangle-down", "D": "circle", "E": "diamond",
           "F": "cross", "G": "triangle-up", "H": "star", "I": "x"}
# The quality scores are table columns only: an F-score takes ten values and
# the two Z variants are on different scales, so neither makes a scatter axis.
# The cash conversion cycle and the shareholder yield are table columns and
# filters only, as in their issues (151, 152); the scatter reads the ratio
# and valuation marts. The residuals are the distance from the regression the
# chart draws, so they too are columns and filters, not axes.
OPTIONS = [{"label": m.label, "value": m.key} for m in scr.METRICS
           if m.source not in ("quality", "working_capital", "capital_allocation", "warranted")]
UNIT = {"pct": "%", "x": "x"}
# customdata of every trace: [ticker ('' on a median line), company, x as
# shown, y as shown, x formula, y formula]
TICKER, COMPANY, X_TEXT, Y_TEXT, X_FORMULA, Y_FORMULA = range(6)


def plotted(value: float, metric: str) -> float:
    """The number the chart draws: a percent metric in percent."""
    return value * 100 if scr.BY_KEY[metric].kind == "pct" else value


def axis_title(metric: str) -> str:
    m = scr.BY_KEY[metric]
    return f"{m.label} ({UNIT[m.kind]})"


def division_colour(dark: bool, division: str) -> str:
    t = theme.theme_tokens(theme.figure_theme(dark))
    return t.get(f"division-{division.lower()}", t["chart-band"])


def _empty(dark: bool, text: str) -> go.Figure:
    fig = none_figure(dark, GROUND)
    t = theme.theme_tokens(theme.figure_theme(dark))
    fig.update_layout(height=120, annotations=[dict(
        text=text, xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
        font=dict(color=t["na"], size=theme.px(t["text-sm"])))])
    return fig


def trace_uid(text: str) -> str:
    """A trace uid Plotly can put in a CSS selector: letters, digits and dashes."""
    return "".join(c if c.isalnum() or c == "-" else "-" for c in text)


def _add_fit(fig: go.Figure, plot: sc.Plot, t: dict) -> None:
    """The 95% band (two edges, the space between filled) and the regression
    line, drawn first so the points sit on top."""
    line = plot.line()
    if not line:
        return
    f = plot.fit
    on_x = f.figure == plot.x
    label = f"{scr.BY_KEY[f.multiple].label} on {scr.BY_KEY[f.figure].label}"
    figures = [plotted(v, f.figure) for v, *_ in line]
    band = dict(mode="lines", line=dict(width=0, color=t["chart-band"]), legendgroup="fit",
                showlegend=False)
    for uid, name, k, style in (
            ("fit-lower", "95% band, lower edge", 2, band),
            ("fit-upper", "95% band, upper edge", 3,
             {**band, "fill": "tonexty" if on_x else "tonextx",
              "fillcolor": theme.rgba(t["chart-band"], 0.25)}),
            ("fit-line", f"Regression line ({f.n})", 1,
             dict(mode="lines", line=dict(width=2.5, color=t["text"]), legendgroup="fit"))):
        multiples = [plotted(row[k], f.multiple) for row in line]
        fig.add_trace(go.Scatter(
            x=figures if on_x else multiples, y=multiples if on_x else figures, name=name, uid=uid,
            customdata=[["", label, "", "", "", ""]] * len(line),
            hovertemplate=(f"{name}: {label}<br>" + ("%{y:.1f}x at %{x:.1f}%" if on_x
                                                      else "%{x:.1f}x at %{y:.1f}%")
                           + "<extra></extra>"), **style))


def scatter_figure(plot: sc.Plot, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The points by division, the division medians, the axes on the chosen
    metrics (log for a multiple when asked)."""
    if not plot.points:
        return _empty(dark, f"No company that passes the filters has both "
                            f"{scr.BY_KEY[plot.x].label} and {scr.BY_KEY[plot.y].label}")
    t = theme.theme_tokens(theme.figure_theme(dark))
    xm, ym = scr.BY_KEY[plot.x], scr.BY_KEY[plot.y]
    fig = go.Figure()
    _add_fit(fig, plot, t)
    for g in plot.groups:
        colour = division_colour(dark, g.division)
        label = (f"{g.division} {g.short_name}" if g.division != sc.NO_DIVISION
                 else g.short_name)
        fig.add_trace(go.Scatter(
            x=[plotted(p.x, plot.x) for p in g.points], y=[plotted(p.y, plot.y) for p in g.points],
            name=f"{label} ({len(g.points)})", legendgroup=g.division, uid=trace_uid(f"pts-{g.division}"),
            mode="markers",
            marker=dict(color=colour, size=10, symbol=SYMBOLS.get(g.division, "hexagon"),
                        line=dict(color=t[GROUND], width=1.5)),
            customdata=[[p.ticker, p.name, fmt(p.x, xm.kind), fmt(p.y, ym.kind),
                         p.x_formula, p.y_formula] for p in g.points],
            hovertemplate=("<b>%{customdata[0]}</b> %{customdata[1]}<br>" + g.name + "<br>"
                           + xm.label + " %{customdata[2]} = %{customdata[4]}<br>"
                           + ym.label + " %{customdata[3]} = %{customdata[5]}<extra></extra>")))
        if g.x_median is None:
            continue
        xs = [plotted(p.x, plot.x) for p in g.points]
        ys = [plotted(p.y, plot.y) for p in g.points]
        mx, my = plotted(g.x_median, plot.x), plotted(g.y_median, plot.y)
        line = dict(color=colour, width=1.5, dash="dash")
        for axis, name, lx, ly, text in (
                ("y", f"{g.name} median {ym.label}", [min(xs), max(xs)], [my, my],
                 fmt(g.y_median, ym.kind)),
                ("x", f"{g.name} median {xm.label}", [mx, mx], [min(ys), max(ys)],
                 fmt(g.x_median, xm.kind))):
            # Plotly builds a CSS selector from the uid during a transition,
            # so it holds no space or slash (a name like 'Manufacturing
            # median EV/EBIT' broke the redraw when the points went away).
            fig.add_trace(go.Scatter(
                x=lx, y=ly, name=name, legendgroup=g.division, showlegend=False,
                uid=trace_uid(f"median-{g.division}-{axis}"), mode="lines", line=line, opacity=0.8,
                customdata=[["", f"median of {len(g.points)}", "", "", "", ""]] * 2,
                hovertemplate=f"{name}: {text} ({len(g.points)} companies)<extra></extra>"))
    fig.update_layout(
        template=theme.plotly_template(theme.figure_theme(dark), GROUND), height=HEIGHT,
        margin=dict(l=8, r=8, t=8, b=8), hovermode="closest", transition=transition(reduced),
        # Keeps the divisions hidden in the legend while the filters change;
        # new axes start with every division shown.
        uirevision=f"{plot.x}|{plot.y}|{plot.log_x}|{plot.log_y}",
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", xanchor="left",
                    font_size=theme.px(t["text-xs"]), itemclick="toggle",
                    itemdoubleclick="toggleothers",
                    title=dict(text="SIC division (click to hide or show)", side="top",
                               font=dict(color=t["muted"], size=theme.px(t["text-xs"])))),
        hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(title_text=axis_title(plot.x), type="log" if plot.log_x else "linear",
                     ticksuffix="%" if xm.kind == "pct" else "x", automargin=True,
                     zeroline=True, zerolinecolor=t["border-strong"])
    fig.update_yaxes(title_text=axis_title(plot.y), type="log" if plot.log_y else "linear",
                     ticksuffix="%" if ym.kind == "pct" else "x", automargin=True,
                     zeroline=True, zerolinecolor=t["border-strong"])
    for axis, metric, r in (("xaxis", plot.x, plot.x_range), ("yaxis", plot.y, plot.y_range)):
        if r is not None:
            lo, hi = plotted(r[0], metric), plotted(r[1], metric)
            pad = (hi - lo) * 0.06 or 1.0
            fig.update_layout({axis: dict(range=[lo - pad, hi + pad])})
    return fig


def scatter_panel(con, x: str | None, y: str | None, log: list | None, dark: bool,
                  reduced: bool, mins: list, maxs: list, exclude: list | None,
                  period: str | None = "fy", pct_ratio: str | None = None,
                  pct_scope: str | None = "division", pct_min=None, pct_max=None
                  ) -> tuple[go.Figure, str, sc.Plot]:
    """The callback's body: the screener's filtered rows on the chosen axes,
    the figure and the not-plotted sentence."""
    x = x if x in scr.BY_KEY else sc.DEFAULT_X
    y = y if y in scr.BY_KEY else sc.DEFAULT_Y
    period = period or "fy"
    _, rows, _ = screened_rows(con, mins, maxs, exclude, period, pct_ratio, pct_scope,
                               pct_min, pct_max)
    plot = sc.plot_data(rows, x, y, period, sc.formulas(con, period, [x, y]), bool(log),
                        sc.fit_line(con, period, x, y))
    text = sc.not_plotted_text(plot)
    if log and not (plot.log_x or plot.log_y):
        text += " The log scale applies to multiples only; neither axis is one."
    return (scatter_figure(plot, dark, reduced),
            text + sc.beyond_text(plot) + sc.fit_text(plot), plot)


def scatter_card() -> dbc.Card:
    """The card's frame: the two axis choices, the log switch, the chart, its
    data table and the not-plotted line."""
    return dbc.Card(id="scr-scatter-card", className="mb-3", children=[
        dbc.CardHeader(["Scatter ", html.Span(
            "(the companies that pass the filters; a point per company, coloured and shaped by "
            "SIC division)", className="small text-muted")]),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([field_label("Horizontal axis", "scr-x", visible=True),
                         dcc.Dropdown(id="scr-x", options=OPTIONS, value=sc.DEFAULT_X,
                                      clearable=False)], xs=12, sm=5),
                dbc.Col([field_label("Vertical axis", "scr-y", visible=True),
                         dcc.Dropdown(id="scr-y", options=OPTIONS, value=sc.DEFAULT_Y,
                                      clearable=False)], xs=12, sm=5),
                dbc.Col([field_label("Axis scale", "scr-log", visible=True),
                         dbc.Checklist(id="scr-log", className="small", value=[],
                                       options=[{"label": "Log for multiples",
                                                 "value": "log"}])], xs=12, sm=2),
            ], className="g-2 mb-2"),
            graph_with_data(GRAPH_ID, GRAPH_CONFIG),
            html.P(id="scr-not-plotted", className="small mb-1 mt-1", role="status",
                   **{"aria-live": "polite"}),
            html.P("A company is plotted only when both values are filed; a missing value is "
                   "counted here, never drawn at zero. The dashed lines are each division's "
                   f"median of the plotted companies (at least {sc.MIN_FOR_MEDIAN}). EV/EBIT "
                   "against ROIC or revenue growth, and P/E against revenue growth, also draw the "
                   "regression line behind the warranted multiples. Hover a "
                   "point for both values and their formulas; click it to open the company.",
                   className="small text-muted mb-0"),
        ]),
    ])


def register(app, db) -> None:
    """Redraw on any filter, axis, log, theme or motion change; a click on a
    point opens the Company view through the address (?ticker=)."""
    @app.callback(Output(GRAPH_ID, "figure"), Output("scr-not-plotted", "children"),
                  Input("scr-x", "value"), Input("scr-y", "value"), Input("scr-log", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"),
                  Input({"type": "scr-min", "metric": ALL}, "value"),
                  Input({"type": "scr-max", "metric": ALL}, "value"),
                  Input("scr-exclude-missing", "value"), Input("scr-period", "value"),
                  *(Input(f"scr-pct-{k}", "value") for k in ("ratio", "scope", "min", "max")))
    def _scatter(x, y, log, light, reduced, mins, maxs, exclude, period, *percentile):
        fig, text, _ = scatter_panel(db.cursor(), x, y, log, theme_name(light) == "dark",
                                     bool(reduced), mins, maxs, exclude, period, *percentile)
        return fig, text

    @app.callback(Output("ticker", "value", allow_duplicate=True),
                  Output("main-tab", "active_tab", allow_duplicate=True),
                  Output("url", "search", allow_duplicate=True),
                  Input(GRAPH_ID, "clickData"), prevent_initial_call=True)
    def _open(click):
        target = clicked_ticker(click)
        if not target:
            raise PreventUpdate
        return target, "company", f"?ticker={target}"


def clicked_ticker(click: dict | None) -> str | None:
    """The ticker of a clicked point; None for a median line or no click."""
    points = (click or {}).get("points") or []
    cd = points[0].get("customdata") if points else None
    return (cd[TICKER] or None) if cd else None

