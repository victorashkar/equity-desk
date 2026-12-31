"""The 'Test this screen' section under the Screener's table
(screen_backtest.py).

The reader picks a multiple, how often to rebalance and the cost per side. The
section shows the value of the cheapest, middle and most expensive third beside
the equal-weight average of every ranked company, the yearly gap between the
two outer thirds, the gap's t-statistic at the cost and at twice the cost, and
who was in each third on a chosen past date with the filings behind it.

The selection-bias notice stands above the chart. What the section leaves out
on purpose: no multiple is called the best, and a holding still running is not
offered among the dates (docs/ROADMAP.md, "Design changes").
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import screen_backtest as sb
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, live_region, none_figure
from .compare import transition

GROUND = "raised"            # the section is a card
VALUE_HEIGHT, GAP_HEIGHT = 380, 260
CONFIG = {"displaylogo": False}
GAP_TRACE = "Cheapest less most expensive"
# Token and dash of each curve: apart in dash as well as colour from the average.
STYLE = {"1": ("series-1", "solid", 2.5), "2": ("series-3", "solid", 1.5),
         "3": ("series-2", "solid", 2.5), "all": ("text", "dot", 1.5)}

NOTICE = ("These 100 companies were chosen in 2026 because they are large today. A company that "
          "failed, shrank or was bought since 2017 is missing, and one that grew enormously is in, "
          "so the return of every group below is flattered (survivorship and selection bias). "
          "Nobody in 2017 could have known to pick these 100. Only the "
          "difference between the groups says anything about the multiple, and only weakly.")
HOW = ("At each rebalance the companies are ranked by the multiple known that day, from figures and "
       "share counts already filed, and split into thirds. Each third is bought in equal weights at "
       "the close of the next trading day and left alone until the next rebalance. Dividends are "
       "reinvested; the cost is paid on everything bought and sold (100 bps is 1%). Quarterly is "
       "the end of March, June, September and December; yearly is the end of March, when most "
       "10-Ks are in.")
STUDY = ("A study of stored past prices, not advice. A holding that is still running is left out, so "
         "no list here is what the screen would hold now.")


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def _points(x: float) -> str:
    return f"{x * 100:+.2f} points"


# ------------------------------------------------------------------ the charts

def _layout(fig: go.Figure, t: dict, name: str, height: int, reduced: bool) -> None:
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=height,
        margin=dict(l=64, r=8, t=8, b=44), hovermode="x unified", transition=transition(reduced),
        hoverlabel=dict(font_size=theme.px(t["text-xs"])),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))


def value_figure(r: sb.Result, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The four curves from 100, on a log axis, where the same percentage
    change has the same height at any level."""
    if r.problem:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    xs = [str(r.months[0].start)] + [str(m.end) for m in r.months]
    fig = go.Figure()
    for g, label in sb.GROUPS:
        colour, dash, width = STYLE[g]
        fig.add_trace(go.Scatter(
            x=xs, y=[sb.START] + [m.values[g] for m in r.months], mode="lines", name=label,
            line=dict(color=t[colour], dash=dash, width=width),
            hovertemplate=f"{label} %{{y:,.1f}}<extra></extra>"))
    _layout(fig, t, name, VALUE_HEIGHT, reduced)
    fig.update_xaxes(title_text="Date", title_standoff=8)
    fig.update_yaxes(title_text="Value of 100 (log scale)", type="log", tickformat=",.0f", nticks=6)
    return fig


def gap_figure(r: sb.Result, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The cheapest third's return less the most expensive third's, by year."""
    if r.problem:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    years = r.years
    fig = go.Figure(go.Bar(
        x=[str(y.year) for y in years], y=[y.gap * 100 for y in years], name=GAP_TRACE,
        marker_color=[t[STYLE["1" if y.gap >= 0 else "3"][0]] for y in years],
        customdata=[[_pct(y.returns[sb.CHEAP]), _pct(y.returns[sb.DEAR]), str(y.months)] for y in years],
        hovertemplate=("%{y:+.1f} points: cheapest %{customdata[0]}, most expensive "
                       "%{customdata[1]}, %{customdata[2]} months<extra></extra>")))
    _layout(fig, t, name, GAP_HEIGHT, reduced)
    fig.update_layout(showlegend=False)
    fig.update_xaxes(type="category", automargin=True)
    fig.update_yaxes(title_text="Gap (points)", zeroline=True, zerolinecolor=t["border-strong"])
    return fig


# ------------------------------------------------------------------ the figures

def _head(cells: list[tuple[str, str]]) -> html.Thead:
    return html.Thead(html.Tr([html.Th(text, scope="col", title=title or None,
                                       className="text-end" if i else None)
                               for i, (text, title) in enumerate(cells)]))


def _row(label, *cells) -> html.Tr:
    return html.Tr([html.Th(label, scope="row")] + [html.Td(c, className="text-end") for c in cells])


def group_table(r: sb.Result) -> dbc.Table:
    rows = []
    for g, label in sb.GROUPS:
        fall, when = r.drawdown(g)
        turnover = r.turnover(g)
        rows.append(_row(label, f"{r.value(g):,.1f}", _pct(r.per_year(g)),
                         [_pct(fall), html.Br(), str(when)],
                         "one purchase" if turnover is None else _pct(turnover)))
    head = _head([("Group", ""), ("Value of 100", "After costs"),
                  ("Per year", "The constant yearly rate that gives the same end value"),
                  ("Drawdown", "Deepest fall from the highest earlier monthly mark; a fall "
                                     "within a month can be deeper"),
                  ("Turnover", "Share of the group replaced at an average rebalance")])
    return dbc.Table([head, html.Tbody(rows)], **{**FIN_TABLE, "hover": False}, id="sb-table")


def gap_table(r: sb.Result) -> dbc.Table:
    rows = [_row(f"{g.cost_bps:g} bps per side{note}", _points(g.mean),
                 "not available" if g.t is None else f"{g.t:.2f}", str(g.n))
            for g, note in ((r.gap, ""), (r.gap_double, " (twice the cost)"))]
    head = _head([("Cheapest less most expensive", ""), ("Average month", "In percentage points"),
                  ("t-statistic", "Average over its standard error (standard deviation / square "
                                  "root of the months)"), ("Months", "")])
    return dbc.Table([head, html.Tbody(rows)], **{**FIN_TABLE, "hover": False}, id="sb-gap-table")


def verdict(r: sb.Result) -> str:
    """What the t-statistic allows to be said, and no more."""
    g, d = r.gap, r.gap_double
    if g.t is None:
        return "One month gives no t-statistic, so nothing can be said about the difference."
    if not g.clear:
        return (f"The difference cannot be told apart from zero: its t-statistic of {g.t:.2f} over "
                f"{g.n} months is closer to zero than {sb.T_CLEAR:g}, so months like these turn up "
                "by chance when sorting on the multiple separates nothing.")
    text = (f"The difference is {abs(g.t):.2f} standard errors from zero over {g.n} months, more "
            f"than the {sb.T_CLEAR:g} that chance alone passes about one time in twenty.")
    if not d.clear:
        text += f" At twice the cost it cannot be told apart from zero (t-statistic {d.t:.2f})."
    return text + (" Three multiples and three frequencies make nine tests, so one passing is weak "
                   "evidence, and the companies were picked with hindsight.")


def sentence(r: sb.Result) -> str:
    return (f"Ranked on {r.label}, {r.frequency} rebalance, {r.months[0].start} to "
            f"{r.months[-1].end}: 100 became {r.value(sb.CHEAP):,.1f} in the cheapest third and "
            f"{r.value(sb.DEAR):,.1f} in the most expensive, {r.value('all'):,.1f} across all ranked "
            "companies, after costs.")


def coverage_sentence(r: sb.Result) -> str:
    counts = [m.ranked for m in r.months]
    text = (f"{len(r.rebalances)} rebalances with {min(counts)} to {max(counts)} ranked companies of "
            "100. ")
    if r.skipped:
        days = ", ".join(f"{d} ({n})" for d, n in r.skipped[-3:])
        text += (f"Not drawn: {len(r.skipped)} earlier rebalance{'' if len(r.skipped) == 1 else 's'}, "
                 f"up to the last one with fewer than {sb.MIN_RANKED} ranked companies: {days}. ")
    return text + ("A year counts the months that start in it, so the first and last year are "
                   "shorter.")


def screen_panel(con, multiple: str = sb.DEFAULT_MULTIPLE, frequency: str = sb.DEFAULT_FREQUENCY,
                 cost_bps: float | None = sb.DEFAULT_COST, dark: bool = True,
                 reduced: bool = False) -> tuple:
    """(the sentence a screen reader reads out, the tables, the value chart,
    the gap chart, the dates to choose from); the reason and empty charts when
    there is no result."""
    r = sb.run(con, multiple, frequency, cost_bps)
    if r.problem:
        return r.problem, None, value_figure(r, dark, reduced), gap_figure(r, dark, reduced), []
    box = [group_table(r), gap_table(r), html.P(verdict(r), id="sb-verdict", className="fw-semibold"),
           html.P(coverage_sentence(r), className="text-muted mb-0", id="sb-coverage")]
    return (sentence(r), box, value_figure(r, dark, reduced), gap_figure(r, dark, reduced),
            [str(d) for d in r.rebalances])


# ------------------------------------------------------------------ the members

def _third_table(name: str, rows: list[dict], label: str) -> html.Div:
    body = [_row(dcc.Link(m["ticker"], href=f"/?ticker={m['ticker']}", title=m["name"]),
                 f"{m['value']:,.2f}x",
                 html.Span(str(m["figures_known_from"]),
                           title=f"{m['basis']} figures to {m['period_end']}"),
                 str(m["shares_filed"]), _pct(m["holding_return"])) for m in rows]
    head = _head([("Company", ""), (label, "The multiple known on the ranking date"),
                  ("Figures filed", "The latest filing date among the figures used"),
                  ("Shares filed", "Filing date of the cover-page share count"),
                  ("Return", "From the purchase to the next rebalance, dividends included, "
                                  "before costs")])
    table = dbc.Table([head, html.Tbody(body)],
                      **{**FIN_TABLE, "responsive": False, "className": "fin-table mb-0"})
    return html.Div([html.H4(f"{name} ({len(rows)})", className="h6"),
                     html.Div(table, className="table-responsive ed-scroll-table", tabIndex="0",
                              role="region", **{"aria-label": f"{name}, members"})])


def members_panel(con, multiple: str, frequency: str, day: str | None):
    """The three thirds at one past rebalance and the companies left out."""
    m = sb.members(con, multiple, frequency, date.fromisoformat(day)) if day else None
    if m is None:
        return html.P("No finished holding on this date.", className="small mb-0")
    label = sb.LABELS[multiple]
    counts = Counter(x["reason"] for x in m.left_out)
    out = html.Div([
        html.H4(f"Left out: {len(m.left_out)} without a {label} on this date", className="h6 mt-3"),
        html.Ul([html.Li(f"{n} {reason}: " + ", ".join(x["ticker"] for x in m.left_out
                                                       if x["reason"] == reason))
                 for reason, n in counts.most_common()], className="mb-0"),
    ], id="sb-left-out")
    return [html.P(f"{len(m.ranked)} companies ranked at the close of {m.rank_date}, bought at the "
                   f"close of {m.start}, held to the close of {m.end}.", id="sb-members-line"),
            dbc.Row([dbc.Col(_third_table(sb.GROUP_NAMES[str(k)],
                                          [x for x in m.ranked if x["third"] == k], label),
                             xl=4, className="mb-3") for k in (1, 2, 3)]), out]


# ------------------------------------------------------------------ layout and callbacks

def screen_section() -> html.Section:
    """The section's fixed layout; the callbacks in register() fill it."""
    choices = [
        field_label("Rank by", "sb-multiple", visible=True),
        dbc.RadioItems(id="sb-multiple", value=sb.DEFAULT_MULTIPLE, inline=True, className="small mb-2",
                       options=[{"label": v, "value": k} for k, v in sb.LABELS.items()]),
        field_label("Rebalance", "sb-frequency", visible=True),
        dbc.RadioItems(id="sb-frequency", value=sb.DEFAULT_FREQUENCY, inline=True,
                       className="small mb-2",
                       options=[{"label": v, "value": k} for k, v in sb.FREQUENCIES]),
        field_label("Cost per side (bps)", "sb-cost", visible=True),
        dbc.Input(id="sb-cost", type="number", min=0, max=sb.MAX_COST, step="any", debounce=True,
                  value=sb.DEFAULT_COST, size="sm", className="mb-2"),
        html.P(HOW, className="small text-muted mb-2"),
        live_region("sb-live"),
        html.Div(id="sb-box", className="small")]
    charts = [
        html.H3("Value of each third", className="h6"), graph_with_data("sb-values", CONFIG),
        html.H3("Cheapest less most expensive, by year", className="h6 mt-2"),
        graph_with_data("sb-gap", CONFIG)]
    return html.Section([
        html.H2("Test this screen", className="h5", id="screen-test-title"),
        dbc.Alert(NOTICE, color="warning", className="small py-2 mb-2", id="sb-notice"),
        html.P(STUDY, className="small text-muted mb-2"),
        dbc.Row([dbc.Col(choices, lg=5, className="ed-section"),
                 dbc.Col(charts, lg=7, className="ed-section")]),
        html.H3("Who was in each third", className="h6 mt-3"),
        html.Div([field_label("Ranking date", "sb-date", visible=True),
                  dcc.Dropdown(id="sb-date", options=[], value=None, clearable=False)],
                 className="mb-2 sb-date"),
        html.Div(id="sb-members", className="small"),
    ], id="screen-test", className="card ed-card mt-3 p-3",
        **{"aria-labelledby": "screen-test-title"})


def register(app, db) -> None:
    from dash import Input, Output, State

    from .theme import theme_name

    @app.callback(Output("sb-live", "children"), Output("sb-box", "children"),
                  Output("sb-values", "figure"), Output("sb-gap", "figure"),
                  Output("sb-date", "options"), Output("sb-date", "value"),
                  Input("sb-multiple", "value"), Input("sb-frequency", "value"),
                  Input("sb-cost", "value"), Input("theme-light", "value"),
                  Input("reduced-motion", "data"), State("sb-date", "value"))
    def _screen_test(multiple, frequency, cost, light, reduced, chosen):
        *out, days = screen_panel(db.cursor(), multiple, frequency, cost,
                                  theme_name(light) == "dark", bool(reduced))
        # The date stays while it is still a rebalance; else the first one.
        return (*out, days, chosen if chosen in days else days[0] if days else None)

    @app.callback(Output("sb-members", "children"), Input("sb-multiple", "value"),
                  Input("sb-frequency", "value"), Input("sb-date", "value"))
    def _members(multiple, frequency, day):
        return members_panel(db.cursor(), multiple, frequency, day)
