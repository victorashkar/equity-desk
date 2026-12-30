"""The Company view's Trends card: small multiples of revenue, operating income
and free cash flow, the three margins on one shared axis, the waterfall
from revenue to free cash flow for one year (trends.py builds the numbers)
and, under it, the income flow for the same year (views/income_flow.py).

Every colour is a design token (views/theme.py): bars and totals in the
accent, steps up and down in positive and negative, the three margins in
their own chart tokens, "not available" in the na colour. A missing figure is
a gap with a "not available" label, never a zero bar.
"""

from __future__ import annotations

import textwrap
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, dcc, html
from dash.exceptions import PreventUpdate

from .. import trends as tr
from .. import trends_quarterly as tq
from ..queries import NOT_AVAILABLE, fmt
from . import theme
from .chart_data import graph_with_data
from .income_flow import flow_section
from .terminal import cell_ink

GROUND = "raised"                    # the charts sit inside a card
FLOW_HEIGHT, MARGIN_HEIGHT = 240, 380
STEP_HEIGHT, BRIDGE_PAD = 34, 90
MARGIN_TOKENS = {"gross_margin": "chart-gross", "operating_margin": "chart-operating",
                 "net_margin": "chart-net", "net_interest_margin": "chart-nim"}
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
    """Gross, operating and net margin as three lines on one percent axis, and
    for a bank a fourth, its net interest margin (net interest income over
    the average interest-earning assets its 10-Ks print); the TTM point is an
    open marker after a dotted rule; a missing margin breaks its line and the
    year carries a 'not available' label."""
    t = _t(dark)
    fig = go.Figure()
    missing: dict[str, list[str]] = {}
    labels = dict(tr.MARGINS) | {tr.NIM[0]: tr.NIM[1] + " (% of earning assets)"}
    for key in trends.margins:                  # a bank's net interest margin last
        pts, label = trends.margins[key], labels[key]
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
            "(by fiscal year with the trailing twelve months hatched last, or by fiscal "
            "quarter with the derived fourth quarter hatched; hover a bar or point for its "
            "XBRL tag, accession and whether it is derived)",
            className="small text-muted")]),
        dbc.CardBody([
            html.Div([
                html.Span("Show", id="trends-mode-label", className="small text-muted me-2"),
                dbc.RadioItems(id="trends-mode", options=MODES, value="fy", inline=True,
                               className="btn-group trends-mode", inputClassName="btn-check",
                               labelClassName="btn btn-outline-primary btn-sm",
                               labelCheckedClassName="active"),
            ], role="group", **{"aria-labelledby": "trends-mode-label"},
                className="d-flex align-items-center mb-2"),
            html.Div(id="trends-fy-pane", className="trends-pane", children=[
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
            flow_section(),
            ]),
            quarter_pane(),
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


# ---------------------------------------------------------------- quarter mode
# The card's Fiscal year / Quarter switch. The mode is kept in the address
# (?ticker=KO&trends=q) so a quarter view can be shared and reopened.
MODES = [{"label": "Fiscal year", "value": "fy"}, {"label": "Quarter", "value": "q"}]
URL_KEY, QUARTER = "trends", "q"
QUARTER_FIGURES = [f"qtrend-{k}" for k, _ in tr.FLOWS] + ["qtrend-margins", "qtrend-growth"]
FOURTH_PATTERN = "/"                 # a derived fourth quarter is hatched
GROWTH_HEIGHT = 230


def mode_from_search(search: str | None) -> str:
    """'q' for an address with trends=q, else 'fy'."""
    values = parse_qs((search or "").lstrip("?")).get(URL_KEY, [])
    return QUARTER if QUARTER in values else "fy"


def search_for(ticker: str | None, mode: str, valuation: str = "") -> str:
    """The query string that reopens this company in this mode, with the moved
    sliders' keys (views/address.py) when there are any."""
    parts = ([f"ticker={ticker}"] if ticker else []) + ([f"{URL_KEY}={QUARTER}"]
                                                        if mode == QUARTER else [])
    parts += [valuation] if valuation else []
    return "?" + "&".join(parts) if parts else ""


def pane_styles(mode: str | None) -> tuple[dict, dict]:
    """(fiscal-year pane, quarter pane): the hidden one is not displayed; the
    shown one fades in by its CSS class (none under reduced motion)."""
    hide = {"display": "none"}
    return (hide, {}) if mode == QUARTER else ({}, hide)


def _quarter_ticks(qt: tq.QuarterTrends) -> tuple[list[str], list[str]]:
    """One tick per fiscal year, at its first quarter on the axis ('FY26');
    the quarter of each bar is in its hover and in the data table."""
    vals, text, seen = [], [], set()
    for s in qt.slots:
        if s.fiscal_year not in seen:
            seen.add(s.fiscal_year)
            vals.append(s.label)
            text.append(f"FY{str(s.fiscal_year)[-2:]}")
    return vals, text


def _year_rules(fig: go.Figure, qt: tq.QuarterTrends, dark: bool) -> None:
    """A dotted rule before each fiscal year's first quarter."""
    colour = _t(dark)["border"]
    for i, s in enumerate(qt.slots):
        if i and s.fiscal_quarter == 1:
            fig.add_shape(type="line", x0=i - 0.5, x1=i - 0.5, xref="x", y0=0, y1=1,
                          yref="paper", line=dict(color=colour, width=1, dash="dot"))


def _quarter_axes(fig: go.Figure, qt: tq.QuarterTrends) -> None:
    vals, text = _quarter_ticks(qt)
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=qt.periods,
                     tickvals=vals, ticktext=text)


def _growth_text(g: tq.Growth) -> str:
    if g.value is None:
        return f"Year on year: {NOT_AVAILABLE} ({g.note})"
    return f"Year on year, against {g.against}: {g.value * 100:+.1f}%"


def quarter_flow_figure(qt: tq.QuarterTrends, key: str, dark: bool = True) -> go.Figure:
    """One flow in USD millions for each fiscal quarter; the derived fourth
    quarter hatched, its formula in the hover; a missing quarter a gap
    labelled 'not available'."""
    label = dict(tr.FLOWS)[key]
    t = _t(dark)
    pts, grow = qt.flows[key], qt.growth[key]
    fig = go.Figure(go.Bar(
        x=qt.periods, y=[p.value / 1e6 if p.available else None for p in pts],
        name=label, marker=dict(color=t["accent"], line=dict(width=0), cornerradius=3,
                                pattern=dict(shape=[FOURTH_PATTERN if f else "" for f in qt.fourth],
                                             fgcolor=t[GROUND], fgopacity=1, solidity=0.3,
                                             fillmode="overlay")),
        customdata=[[p.period, fmt(p.value, "usd"),
                     ("Fourth quarter: the 10-K year minus the three 10-Qs<br>" if f else "")
                     + p.hover() + "<br>" + _wrap_hover(_growth_text(g))]
                    for p, g, f in zip(pts, grow, qt.fourth)],
        hovertemplate="<b>%{customdata[0]}</b> " + label + " %{customdata[1]}<br>"
                      "%{customdata[2]}<extra></extra>"))
    if pts and not any(p.available for p in pts):
        _missing_everywhere(fig, label, pts, dark)
    else:
        for p in pts:
            if not p.available:
                _na_label(fig, p.period, NOT_AVAILABLE, dark, y=0, yanchor="bottom",
                          textangle=-90)
    _year_rules(fig, qt, dark)
    _layout(fig, dark, FLOW_HEIGHT, f"{label}, USD millions")
    _quarter_axes(fig, qt)
    fig.update_yaxes(tickformat=",.0f", zeroline=True, zerolinecolor=t["border-strong"])
    fig.update_layout(showlegend=False, bargap=0.2)
    return fig


def _wrap_hover(text: str) -> str:
    return tr._wrap(text)


def quarter_margin_figure(qt: tq.QuarterTrends, dark: bool = True) -> go.Figure:
    """Gross, operating and net margin for each quarter on one percent axis;
    a fourth quarter's point is an open marker (derived); a missing margin
    breaks its line and the quarter carries a 'not available' label."""
    t = _t(dark)
    fig = go.Figure()
    missing: dict[str, list[str]] = {}
    for key, label in tr.MARGINS:
        pts = qt.margins[key]
        colour = t[MARGIN_TOKENS[key]]
        fig.add_trace(go.Scatter(
            x=qt.periods, y=[p.value * 100 if p.available else None for p in pts],
            name=label, mode="lines+markers", connectgaps=False,
            line=dict(color=colour, width=2),
            marker=dict(color=colour, size=8,
                        symbol=["circle-open" if f else "circle" for f in qt.fourth],
                        line=dict(color=colour, width=2)),
            customdata=[[p.period, fmt(p.value, "pct"), p.hover()] for p in pts],
            hovertemplate="<b>%{customdata[0]}</b> " + label + " %{customdata[1]}<br>"
                          "%{customdata[2]}<extra></extra>"))
        if pts and not any(p.available for p in pts):
            missing.setdefault("all", []).append(f"{label}: {NOT_AVAILABLE} in any quarter shown")
        else:
            for p in pts:
                if not p.available:
                    missing.setdefault(p.period, []).append(label)
    for period, labels in missing.items():
        if period == "all":
            _na_label(fig, 0.5, "<br>".join(labels), dark,
                      xref="paper", y=0.02, yref="paper", yanchor="bottom")
        elif len(labels) == len(tr.MARGINS):
            _na_label(fig, period, NOT_AVAILABLE, dark, y=0.02, yref="paper",
                      yanchor="bottom", textangle=-90)
        else:
            _na_label(fig, period, "<br>".join(f"{lab} {NOT_AVAILABLE}" for lab in labels),
                      dark, y=0.02, yref="paper", yanchor="bottom", textangle=-90)
    _year_rules(fig, qt, dark)
    _layout(fig, dark, MARGIN_HEIGHT, None)
    _quarter_axes(fig, qt)
    fig.update_yaxes(ticksuffix="%", zeroline=True, zerolinecolor=t["border-strong"])
    fig.update_layout(legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])),
                      hovermode="closest")
    return fig


def growth_scale(qt: tq.QuarterTrends, key: str = "revenue") -> float:
    """Half the width of the colour scale, in percent: the largest growth
    shown, rounded up to 5 points, at least 5 and at most 50 (a quarter
    beyond takes the end colour; its cell still prints its own figure)."""
    vals = [abs(g.value) * 100 for g in qt.growth[key] if g.available]
    top = max(vals, default=5.0)
    return float(min(50, max(5, 5 * -(-top // 5))))


def growth_figure(qt: tq.QuarterTrends, dark: bool = True, key: str = "revenue") -> go.Figure:
    """The heat strip: growth on the same fiscal quarter a year earlier, fiscal
    years across and Q1 to Q4 down, on the diverging tokens (grey at zero).
    Each cell prints its figure; 'n/a' is a quarter on the axis whose growth
    is not available (the hover and the data table say why); a blank cell is
    a quarter before the first or after the last shown."""
    name = theme.figure_theme(dark)
    t = _t(dark)
    stops = theme.diverging(name)
    years, grid = tq.growth_grid(qt, key)
    xs, ys = [f"FY{y}" for y in years], ["Q1", "Q2", "Q3", "Q4"]
    cap = growth_scale(qt, key)
    z = [[g.value * 100 if g is not None and g.available else None for g in row] for row in grid]
    hover = [[("" if g is None else
               f"<b>{g.period}</b> {dict(tr.FLOWS)[key].lower()} growth "
               f"{fmt(g.value, 'pct') if g.available else NOT_AVAILABLE}<br>"
               + "<br>".join(tr._wrap(part) for part in g.note.split("; ")))
              for g in row] for row in grid]
    fig = go.Figure(go.Heatmap(
        x=xs, y=ys, z=z, zmin=-cap, zmax=cap, zmid=0, colorscale=stops, xgap=2, ygap=2,
        name=f"{dict(tr.FLOWS)[key]} growth", hoverongaps=True, customdata=hover,
        colorbar=dict(orientation="h", thickness=8, len=0.6, x=0.5, xanchor="center",
                      y=-0.18, yanchor="top", ticksuffix="%",
                      tickfont=dict(size=theme.px(t["text-xs"]), color=t["muted"]),
                      outlinewidth=0),
        hovertemplate="%{customdata}<extra></extra>"))
    for i, row in enumerate(grid):
        for j, g in enumerate(row):
            if g is None:
                continue
            if g.available:
                f = 0.5 + max(-cap, min(cap, g.value * 100)) / (2 * cap)
                fig.add_annotation(x=xs[j], y=ys[i], text=f"{g.value * 100:.1f}%",
                                   showarrow=False,
                                   font=dict(color=cell_ink(stops, f), size=theme.px(t["text-xs"])))
            else:
                fig.add_annotation(x=xs[j], y=ys[i], text="n/a", showarrow=False,
                                   font=dict(color=t["na"], size=theme.px(t["text-xs"])))
    _layout(fig, dark, GROWTH_HEIGHT, None)
    fig.update_yaxes(type="category", autorange="reversed", showgrid=False)
    fig.update_xaxes(type="category", showgrid=False, side="top")
    fig.update_layout(plot_bgcolor=t[GROUND], margin=dict(l=8, r=8, t=8, b=48))
    return fig


def quarter_note(qt: tq.QuarterTrends) -> str:
    """The line above the quarter charts: the span, the derived fourth
    quarters and the quarters that are gaps."""
    if not qt.slots:
        return "No 10-Q quarter is stored for this company."
    first, last = qt.slots[0].label, qt.slots[-1].label
    gaps = [s.label for s, p in zip(qt.slots, qt.flows["revenue"]) if not p.available]
    text = (f"Each fiscal quarter from {first} to {last}. A hatched bar (an open point on the "
            "margins) is a fourth quarter: no 10-Q is filed for it, so it is the 10-K year "
            "minus the three 10-Qs. Growth compares each quarter with the same quarter a year "
            "earlier, never with the quarter before, so a seasonal quarter does not read as "
            "growth.")
    if gaps:
        text += f" Revenue not available: {', '.join(gaps)} (hover for the reason)."
    return text


def quarter_panel(con, ticker: str, dark: bool) -> tuple:
    """The quarter pane, for the app's callback: the five figures and the note."""
    qt = tq.quarter_trends(con, ticker)
    return (*(quarter_flow_figure(qt, k, dark) for k, _ in tr.FLOWS),
            quarter_margin_figure(qt, dark), growth_figure(qt, dark), quarter_note(qt))


def quarter_pane() -> html.Div:
    graph = lambda i: graph_with_data(i, GRAPH_CONFIG)  # noqa: E731
    return html.Div(id="trends-q-pane", className="trends-pane", style={"display": "none"},
                    children=[
        html.Div(id="trends-q-note", className="small text-muted mb-2"),
        dbc.Row([dbc.Col(graph(f"qtrend-{k}"), lg=4, className="trend-cell")
                 for k, _ in tr.FLOWS], className="g-2"),
        dbc.Row([
            dbc.Col([html.Div("Margins by quarter, % of revenue", className="trend-title"),
                     graph("qtrend-margins")], lg=6, className="trend-cell"),
            dbc.Col([html.Div("Revenue growth on the same quarter a year earlier",
                              className="trend-title"),
                     graph("qtrend-growth"),
                     html.P("Blue is growth, red a decline, grey no change; 'n/a' is a quarter "
                            "whose growth is not available (hover a cell for the reason).",
                            className="small text-muted mb-0")],
                    lg=6, className="trend-cell"),
        ], className="g-2 mt-1"),
    ])


def register_quarter_mode(app, db) -> None:
    """The switch shows one pane, which fades in by its CSS class (the design
    system's --ed-duration and --ed-ease, none under prefers-reduced-motion);
    the quarter pane is drawn only while it is shown (a new company or theme
    redraws it then)."""
    @app.callback(Output("trends-fy-pane", "style"), Output("trends-q-pane", "style"),
                  Input("trends-mode", "value"))
    def _trends_mode(mode):
        return pane_styles(mode)

    @app.callback(*[Output(i, "figure") for i in QUARTER_FIGURES],
                  Output("trends-q-note", "children"), Input("ticker", "value"),
                  Input("theme-light", "value"), Input("trends-mode", "value"))
    def _trends_quarters(ticker, light, mode):
        if mode != QUARTER or not ticker:
            raise PreventUpdate
        return quarter_panel(db.cursor(), ticker, not light)
