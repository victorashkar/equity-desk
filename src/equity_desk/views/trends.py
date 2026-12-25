"""The Company view's Trends card: small multiples of revenue, operating income
and free cash flow, the three margins on one shared axis, and the waterfall
from revenue to free cash flow for one year (trends.py builds the numbers).

Every colour is a design token (views/theme.py): bars and totals in the
accent, steps up and down in positive and negative, the three margins in
their own chart tokens, "not available" in the na colour. A missing figure is
a gap with a "not available" label, never a zero bar.
"""

from __future__ import annotations

import textwrap

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import trends as tr
from ..queries import NOT_AVAILABLE, fmt
from . import theme
from .chart_data import graph_with_data

GROUND = "raised"                    # the charts sit inside a card
FLOW_HEIGHT, MARGIN_HEIGHT = 240, 380
STEP_HEIGHT, BRIDGE_PAD = 34, 90
MARGIN_TOKENS = {"gross_margin": "chart-gross", "operating_margin": "chart-operating",
                 "net_margin": "chart-net"}
TTM_PATTERN = "/"                    # the TTM bar is hatched
DERIVED_PATTERN = "/"                # so is a bridge step the tagged lines leave
# The width follows the column; the height is the figure's own (a waterfall
# grows with its rows), so Plotly's fill-the-container mode stays off.
# The card's four trend figures, in the order trends_panel returns them.
TREND_FIGURES = [f"trend-{k}" for k, _ in tr.FLOWS] + ["trend-margins"]
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}


def _t(dark: bool) -> dict[str, str]:
    return theme.theme_tokens(theme.figure_theme(dark))


def _layout(fig: go.Figure, dark: bool, height: int, title: str | None) -> None:
    """Theme, height and margins. A figure with a legend has its title in the
    page above it instead, so on a phone a legend that wraps cannot cover it."""
    t = _t(dark)
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=height, margin=dict(l=8, r=8, t=34 if title else 8, b=8),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    if title:
        fig.update_layout(title=dict(text=title, x=0.01, xanchor="left", y=0.98, yanchor="top",
                                     font=dict(size=theme.px(t["text-md"]), color=t["text"])))
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)


def _tick_text(trends: tr.Trends) -> list[str]:
    """FY2016 as FY16, so eleven or twelve years fit a phone's width; the TTM's
    end date is in the note above the charts and in each hover."""
    return [p if p == "TTM" else "FY" + p[-2:] for p in trends.periods]


def _mark_ttm(fig: go.Figure, trends: tr.Trends, dark: bool) -> None:
    """A dotted rule before the TTM category, so the last point reads as a
    different period from the fiscal years."""
    if trends.ttm_end is None:
        return
    x = len(trends.periods) - 1.5
    fig.add_shape(type="line", x0=x, x1=x, xref="x", y0=0, y1=1, yref="paper",
                  line=dict(color=_t(dark)["border-strong"], width=1, dash="dot"))


def _na_label(fig: go.Figure, x, text: str, dark: bool, **kw) -> None:
    t = _t(dark)
    fig.add_annotation(x=x, text=text, showarrow=False,
                       font=dict(color=t["na"], size=theme.px(t["text-xs"])), **kw)


def _missing_everywhere(fig: go.Figure, label: str, points: list[tr.Point], dark: bool) -> None:
    reason = points[0].note if points else ""
    _na_label(fig, 0.5, f"{label}: {NOT_AVAILABLE} in any year shown"
              + (f"<br>({reason})" if reason else ""), dark, xref="paper", y=0.5, yref="paper")


def flow_figure(trends: tr.Trends, key: str, dark: bool = True) -> go.Figure:
    """One small multiple: a flow in USD millions by fiscal year, the TTM bar
    hatched after a dotted rule, a missing year a gap labelled 'not available'."""
    label = dict(tr.FLOWS)[key]
    t = _t(dark)
    pts = trends.flows[key]
    fig = go.Figure(go.Bar(
        x=trends.periods, y=[p.value / 1e6 if p.available else None for p in pts],
        name=label, marker=dict(color=t["accent"], line=dict(width=0), cornerradius=3,
                                pattern=dict(shape=[TTM_PATTERN if p.period == "TTM" else ""
                                                    for p in pts],
                                             fgcolor=t[GROUND], fgopacity=1, solidity=0.3,
                                             fillmode="overlay")),
        customdata=[[p.period, fmt(p.value, "usd"), p.hover()] for p in pts],
        hovertemplate="<b>%{customdata[0]}</b> " + label + " %{customdata[1]}<br>"
                      "%{customdata[2]}<extra></extra>"))
    if not any(p.available for p in pts):
        _missing_everywhere(fig, label, pts, dark)
    else:
        for p in pts:
            if not p.available:
                _na_label(fig, p.period, NOT_AVAILABLE, dark, y=0, yanchor="bottom",
                          textangle=-90)
    _mark_ttm(fig, trends, dark)
    _layout(fig, dark, FLOW_HEIGHT, f"{label}, USD millions")
    fig.update_xaxes(type="category", tickvals=trends.periods, ticktext=_tick_text(trends))
    fig.update_yaxes(tickformat=",.0f", zeroline=True, zerolinecolor=t["border-strong"])
    fig.update_layout(showlegend=False, bargap=0.25)
    return fig


def margin_figure(trends: tr.Trends, dark: bool = True) -> go.Figure:
    """Gross, operating and net margin as three lines on one percent axis; the
    TTM point is an open marker after a dotted rule; a missing margin breaks
    its line and the year carries a 'not available' label."""
    t = _t(dark)
    fig = go.Figure()
    missing: dict[str, list[str]] = {}
    for key, label in tr.MARGINS:
        pts = trends.margins[key]
        colour = t[MARGIN_TOKENS[key]]
        fig.add_trace(go.Scatter(
            x=trends.periods, y=[p.value * 100 if p.available else None for p in pts],
            name=label, mode="lines+markers", connectgaps=False,
            line=dict(color=colour, width=2),
            marker=dict(color=colour, size=[10 if p.period == "TTM" else 7 for p in pts],
                        symbol=["diamond-open" if p.period == "TTM" else "circle" for p in pts],
                        line=dict(color=colour, width=2)),
            customdata=[[p.period, fmt(p.value, "pct"), p.hover()] for p in pts],
            hovertemplate="<b>%{customdata[0]}</b> " + label + " %{customdata[1]}<br>"
                          "%{customdata[2]}<extra></extra>"))
        if not any(p.available for p in pts):
            note = f" ({pts[0].note})" if pts and pts[0].note else ""
            missing.setdefault("all", []).append(
                f"{label}: {NOT_AVAILABLE} in any year shown{note}")
        else:
            for p in pts:
                if not p.available:
                    missing.setdefault(p.period, []).append(label)
    for period, labels in missing.items():
        if period == "all":
            _na_label(fig, 0.5, "<br>".join(labels), dark,
                      xref="paper", y=0.02, yref="paper", yanchor="bottom")
        else:
            _na_label(fig, period, "<br>".join(f"{lab} {NOT_AVAILABLE}" for lab in labels),
                      dark, y=0.02, yref="paper", yanchor="bottom", textangle=-90)
    _mark_ttm(fig, trends, dark)
    _layout(fig, dark, MARGIN_HEIGHT, None)
    fig.update_xaxes(type="category", tickvals=trends.periods, ticktext=_tick_text(trends))
    fig.update_yaxes(ticksuffix="%", zeroline=True, zerolinecolor=t["border-strong"])
    fig.update_layout(legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])),
                      hovermode="closest")
    return fig


# Row names on the waterfall's axis, short enough for two lines on a phone;
# the hover keeps the full name.
SHORT = {"Research and development": "R&D",
         "Selling, general and administrative": "SG&A",
         "Cost difference (tagged lines do not add up)": "Cost difference",
         "Other operating expenses and income": "Other operating items",
         "Non-operating income and expense": "Non-operating items",
         "Noncontrolling interests and other": "Noncontrolling int. and other",
         "Other (FCF is defined as OCF - capex)": "Other"}


def row_name(label: str) -> str:
    """The axis name of a bridge row ("Other items, gross profit to operating
    income" -> "Other items to operating income")."""
    if label.startswith("Other items, "):
        label = "Other items to " + label.split(" to ", 1)[1]
    return _wrap(SHORT.get(label, label))


def _wrap(label: str, width: int = 22) -> str:
    return "<br>".join(textwrap.wrap(label, width)) or label


def bridge_figure(b: tr.Bridge, dark: bool = True) -> go.Figure:
    """The waterfall, read top to bottom: each total a bar from zero (accent),
    each step a floating bar from the running total, down in the negative
    colour and up in the positive; a step the tagged lines leave is hatched.
    A missing total or line is an empty row labelled 'not available'."""
    t = _t(dark)
    fig = go.Figure()
    rows = [row_name(s.point.label) for s in b.steps]
    groups = (("Total", lambda s: s.kind == "total", t["accent"]),
              ("Increase", lambda s: s.kind == "step" and s.point.value > 0, t["positive"]),
              ("Decrease", lambda s: s.kind == "step" and s.point.value <= 0, t["negative"]))
    for name, test, colour in groups:
        # Plain bars first: the legend's swatch is drawn like the first bar.
        sel = sorted([(r, s) for r, s in zip(rows, b.steps) if s.end is not None and test(s)],
                     key=lambda rs: rs[1].point.key.startswith("other_"))
        fig.add_trace(go.Bar(
            orientation="h", name=name, y=[r for r, _ in sel],
            x=[s.point.value / 1e6 for _, s in sel], base=[s.base / 1e6 for _, s in sel],
            marker=dict(color=colour, line=dict(width=0), cornerradius=3,
                        pattern=dict(shape=[DERIVED_PATTERN if s.point.key.startswith("other_")
                                            else "" for _, s in sel],
                                     fgcolor=t[GROUND], fgopacity=1, solidity=0.3,
                                     fillmode="overlay")),
            customdata=[[s.point.label, fmt(s.point.value, "usd"), s.point.hover()]
                        for _, s in sel],
            hovertemplate="<b>%{customdata[0]}</b> %{customdata[1]}<br>%{customdata[2]}"
                          "<extra></extra>"))
    # Each bar's figure to the right of its right end, so a falling step's
    # label does not run into the row names.
    placed = [(r, s) for r, s in zip(rows, b.steps) if s.end is not None]
    fig.add_trace(go.Scatter(
        x=[max(s.base, s.end) / 1e6 for _, s in placed], y=[r for r, _ in placed],
        mode="text", text=[fmt(s.point.value, "usd") for _, s in placed],
        textposition="middle right", cliponaxis=False, showlegend=False, hoverinfo="skip",
        textfont=dict(color=t["text"], size=theme.px(t["text-xs"]))))
    ends = [v for _, s in placed for v in (s.base, s.end)] or [0.0]
    lo, hi = min(min(ends), 0.0) / 1e6, max(max(ends), 0.0) / 1e6
    # Room on the right for the figure printed after the longest bar.
    # (on a phone the plot is about 150 px wide and "$47,941m" takes 55 of them).
    x_range = [lo - 0.04 * (hi - lo), hi + 0.5 * (hi - lo)]
    # Rows without a bar still need their place on the axis, and a label.
    run = 0.0
    for r, s in zip(rows, b.steps):
        if s.end is not None:
            run = s.end
            continue
        _na_label(fig, run / 1e6 if run else 0, NOT_AVAILABLE, dark, y=r, xanchor="left")
    fig.add_trace(go.Scatter(x=[None] * len(rows), y=rows, mode="markers", showlegend=False,
                             hoverinfo="skip", marker=dict(color=t["na"])))
    _layout(fig, dark, BRIDGE_PAD + STEP_HEIGHT * len(rows), None)
    fig.update_yaxes(type="category", categoryorder="array", categoryarray=rows,
                     autorange="reversed", automargin=True,
                     tickfont=dict(size=theme.px(t["text-xs"])))
    fig.update_xaxes(tickformat=",.0f", zeroline=True, zerolinecolor=t["border-strong"],
                     automargin=True, range=x_range)
    fig.update_layout(barmode="overlay", bargap=0.3, hovermode="closest",
                      legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])))
    return fig


def bridge_check(b: tr.Bridge) -> str:
    """One sentence under the waterfall: first total plus the steps equals the
    last total, with both figures, or what could not be bridged."""
    placed = b.placed()
    totals = [s for s in placed if s.kind == "total"]
    if len(totals) < 2:
        return "Not enough totals are available to draw a bridge for this period."
    first, last = totals[0], totals[-1]
    steps = sum(s.point.value for s in placed if s.kind == "step")
    gaps = [s.point.label for s in b.steps if s.end is None]
    text = (f"{first.point.label} {fmt(first.point.value, 'usd')} plus the steps "
            f"({fmt(steps, 'usd')}) gives {last.point.label.lower()} "
            f"{fmt(first.point.value + steps, 'usd')}, against "
            f"{fmt(last.point.value, 'usd')} as stored.")
    if gaps:
        text += f" Not available: {', '.join(gaps)}."
    return text


def trends_card() -> dbc.Card:
    """The card's frame; the callbacks fill the figures."""
    graph = lambda i: graph_with_data(i, GRAPH_CONFIG)  # noqa: E731
    return dbc.Card(id="trends-card", className="mt-3", children=[
        dbc.CardHeader(["Trends ", html.Span(
            "(every stored fiscal year, the trailing twelve months hatched last; hover a bar "
            "or point for its XBRL tag, accession and whether it is derived)",
            className="small text-muted")]),
        dbc.CardBody([
            html.Div(id="trends-note", className="small text-muted mb-2"),
            dbc.Row([dbc.Col(graph(f"trend-{k}"), lg=4, className="trend-cell")
                     for k, _ in tr.FLOWS], className="g-2"),
            dbc.Row([
                dbc.Col([html.Div("Margins, % of revenue", className="trend-title"),
                         graph("trend-margins")], lg=6, className="trend-cell"),
                dbc.Col([
                    dbc.Row([
                        dbc.Col(html.Label("Revenue to free cash flow, USD millions, for",
                                           htmlFor="bridge-period", className="trend-title"),
                                width="auto"),
                        dbc.Col(dcc.Dropdown(id="bridge-period", clearable=False,
                                             searchable=False), xs=6, md=4),
                    ], className="g-2 align-items-center"),
                    graph("bridge"),
                    html.P(id="bridge-check", className="small mb-1"),
                    html.P("Read it top to bottom: each blue bar is a figure as stored; a red "
                           "bar takes money away, a green bar adds it; the hatched bars are the "
                           "part the tagged lines do not explain (derived).",
                           className="small text-muted mb-0"),
                ], lg=6, className="trend-cell"),
            ], className="g-2 mt-1"),
        ]),
    ])


def trends_panel(con, ticker: str, period: str | None, dark: bool, new_company: bool) -> tuple:
    """Everything the Trends card shows, for the app's one callback: the four
    trend figures and note, the bridge's period options and chosen period,
    the bridge and its check sentence. A new company opens on its latest
    fiscal year; a theme switch or a period choice keeps the period."""
    t = tr.trends(con, ticker)
    periods = tr.bridge_periods(con, ticker)
    if new_company or period not in periods:
        period = next((p for p in periods if p != "TTM"), periods[0] if periods else None)
    if period is None:
        bridge_out = (go.Figure(), "No fiscal year is stored for this company.")
    else:
        b = tr.bridge(con, ticker, period)
        bridge_out = (bridge_figure(b, dark), bridge_check(b))
    return (*trends_figures(t, dark), bridge_options(periods, t.ttm_end), period, *bridge_out)


def trends_figures(trends: tr.Trends, dark: bool = True) -> tuple:
    """The four trend figures and the note on the TTM point."""
    return (*(flow_figure(trends, k, dark) for k, _ in tr.FLOWS),
            margin_figure(trends, dark),
            trends.ttm_note or f"The last point is the trailing twelve months to "
                               f"{trends.ttm_end}, the sum of the latest four quarters.")


def bridge_options(periods: list[str], ttm_end: str | None) -> list[dict]:
    return [{"label": f"TTM to {ttm_end}" if p == "TTM" else p, "value": p} for p in periods]
