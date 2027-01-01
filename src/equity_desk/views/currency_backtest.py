"""The 'Test this score' section at the end of the Currencies tab
(currency_backtest.py, currency_chance.py).

It opens with the verdict: can the result be told apart from luck? Then the
settings, the figures at the cost set and at twice that, the curve, the drawdown
with the brake's dates, the gain split into exchange rate, interest and cost,
the place among 1,000 random rankings, the ledger of every monthly position,
the sealed months and the limits.

What it leaves out on purpose: what the score would hold now, any share of
months with a gain, and any suggestion to act on it (docs/ROADMAP.md, "Design
changes").
"""

from __future__ import annotations

import math
from datetime import date
from functools import lru_cache

import dash_bootstrap_components as dbc
import numpy as np
import plotly.graph_objects as go
from dash import dcc, html

from .. import chance as ch
from .. import currencies as cu
from .. import currency_backtest as cb
from .. import currency_chance as cc
from ..rules_backtest import START_CASH
from . import theme
from .chance import bins
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, live_region, none_figure
from .compare import transition

GROUND = "raised"
CONFIG = {"displaylogo": False}
EQUITY, DRAWDOWN, SPLIT, CHANCE = "ct-equity", "ct-drawdown", "ct-split", "ct-chance"
ALL = "all"
A_YEAR = math.sqrt(cc.MONTHS_A_YEAR)
PARTS = (("fx", "Exchange rate", "series-1", 1), ("interest", "Interest", "series-3", 1),
         ("cost", "Cost", "series-2", -1))
AS_GOOD, WORSE = "at or above the score's", "below the score's"

NOTICE = ("A simulation on past rates, for study. It is not advice, it is not connected to a broker and "
          "places no orders, and it does not say what the score would hold today. The last quarter of the "
          "months is left out until the settings are locked.")
HOW = (f"At each month end the currencies are ranked on the score as known that day. The top {cb.SIDE} are "
       f"held against the bottom {cb.SIDE} from the next daily rate to the last one of the following month, "
       "when everything is closed. Each position is sized so that the average absolute daily change of its "
       f"rate over {cb.CHANGE_DAYS} days moves equity by the same share. The brake is checked at every daily rate "
       "and acts at the next one: half size at the first drawdown, cash for good at the second.")
LIMITS = (
    "Interest is the gap between two 3-month interbank rates, as known at the month end. It stands in for "
    "the forward points a holder would really earn or pay, for which this project has no free source.",
    "The H.10 rates are one value a day, at noon in New York. A fall and recovery within a day is not seen, and "
    "an average true range (ATR) cannot be worked out; the size uses the average absolute daily change.",
    "Nine currencies, three against three, are very few. A weak link between score and return would be missed.",
    "Every position is closed and opened again at each month end, so the cost is that of a full turnover, more than "
    "someone who kept an unchanged position would pay. Between the two rates nothing is held.",
    "The cost is one flat rate for every currency and day. Taxes and margin are left out.")

INPUTS = (("cost_bps", "Cost per side (bps)"), ("risk_pct", "Daily move per position (% of equity)"),
          ("half_pct", "Half size at a drawdown of (%)"), ("stop_pct", "Stop at a drawdown of (%)"))
INPUT_IDS = tuple(f"ct-{k.replace('_', '-')}" for k, _ in INPUTS)


def usd(x: float, sign: bool = False) -> str:
    mark = "-" if x < 0 else "+" if sign and x > 0 else ""
    return f"{mark}${abs(x):,.2f}"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _month(d: date) -> str:
    return f"{d:%B %Y}"


# ------------------------------------------------------------------ the verdict

def _against(p: cc.Placed, dsr: float) -> str:
    out = []
    if not p.in_the_top:
        out.append(f"{p.as_good:,} of {len(p.random):,} random rankings did as well")
    if dsr < 1 - ch.LEVEL:
        out.append(f"the deflated Sharpe ratio is {dsr:.1%}, below {1 - ch.LEVEL:.0%}")
    return " and ".join(out)


def verdict_sentence(c: cc.Chance, v: ch.Verdict, where: str = "before the sealed ones") -> str:
    """Luck or not first, then the result."""
    r, dear = c.base.result, c.stress.result
    if v.apart:
        first = (f"This result can be told apart from luck: {c.base.as_good:,} of {len(c.base.random):,} random "
                 f"rankings did as well, the deflated Sharpe ratio is {v.dsr:.1%}, and both hold at twice the "
                 "cost. That is about the past only.")
    elif v.passes:
        first = ("This result can be told apart from luck at the cost set but not at twice the cost: there "
                 f"{_against(c.stress, v.dsr_stress)}.")
    else:
        first = f"This result cannot be told apart from luck: {_against(c.base, v.dsr)}."
    return (f"{first} Over {c.base.m.n} months {where}, {usd(r.start)} became {usd(r.final)} "
            f"(t-statistic {c.base.t:.2f}), and {usd(dear.final)} at twice the cost.")


def brake_sentence(r: cb.Result) -> str:
    if not r.brakes:
        return "The brake was not needed: the drawdown stayed above both limits."
    halves = [str(b.seen) for b in r.brakes if b.kind == cb.HALF]
    text = ""
    if halves:
        text = (f"The drawdown reached the first limit on {', '.join(halves)}; {r.months_half} of {r.months_held} "
                "months were opened at half size. ")
    if r.stopped is None:
        return text + "The second limit was not reached."
    return text + f"It reached the second limit on {r.stopped}, and the run stayed in cash from the next rate on."


def sum_sentence(r: cb.Result) -> str:
    return (f"The ledger adds up: exchange rate {usd(r.total('fx'), True)}, interest "
            f"{usd(r.total('interest'), True)}, cost {usd(-r.total('cost'), True)}, together "
            f"{usd(r.total('gain'), True)}, the change in equity.")


def summary_table(c: cc.Chance, v: ch.Verdict) -> dbc.Table:
    both, dsr = (c.base, c.stress), (v.dsr, v.dsr_stress)
    rows = [
        ("Cost per side", "", [f"{p.result.settings.cost_bps:g} bps" for p in both]),
        ("Equity at the end", f"From {usd(START_CASH)}", [usd(p.result.final) for p in both]),
        ("Exchange rate", "Change in the dollar rates on the units held", [usd(p.result.total("fx"), True) for p in both]),
        ("Interest", "3-month rate gaps earned or paid", [usd(p.result.total("interest"), True) for p in both]),
        ("Cost", "Every opening and closing", [usd(-p.result.total("cost"), True) for p in both]),
        ("Worst drawdown", "Against the highest equity so far, at the daily rates",
         [[_pct(p.result.worst.drawdown), html.Br(), f"on {p.result.worst.date}"] for p in both]),
        ("Sharpe ratio, a year", "Mean monthly return over its standard deviation, x sqrt(12); nothing is taken "
         "off for a risk-free rate", [f"{p.m.sharpe * A_YEAR:.2f}" for p in both]),
        ("t-statistic", "Monthly Sharpe ratio x sqrt(months)", [f"{p.t:.2f}" for p in both]),
        ("Random rankings that did as well", "A Sharpe ratio at or above the score's",
         [f"{p.as_good:,} of {len(p.random):,}" for p in both]),
        ("Deflated Sharpe ratio", "The probability that the true Sharpe ratio is above what the best of the "
         "settings tried would show by luck", [f"{x:.1%}" for x in dsr])]
    head = html.Thead(html.Tr([html.Th("Measure", scope="col"), html.Th("At this cost", scope="col", className="text-end"),
                               html.Th("At twice", scope="col", className="text-end")]))
    return dbc.Table([head, html.Tbody([html.Tr([html.Th(label, scope="row", title=title or None),
                                                 *[html.Td(x, className="text-end") for x in cells]])
                                        for label, title, cells in rows])],
                     **{**FIN_TABLE, "hover": False}, id="ct-table")


def tried_sentence(c: cc.Chance, v: ch.Verdict) -> str:
    first = ("One setting has been tried here, so there is no luck of the best to take off. " if v.trials == 1 else
             f"{v.trials:,} settings have been tried here; the best of them would be expected to show a Sharpe ratio "
             f"of {v.expected_best * A_YEAR:.2f} a year with no skill at all. ")
    r = c.base.result
    return first + (f"A random ranking opens the same {2 * cb.SIDE} positions a month. At full size the score's are worth "
                    f"{r.traded:.2f} times equity and the middle random ranking's {c.random_traded:.2f}.")


# ------------------------------------------------------------------ the charts

def _layout(fig: go.Figure, name: str, t: dict, height: int, reduced: bool) -> None:
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=height, hovermode="x unified",
                      margin=dict(l=88, r=8, t=8, b=44), transition=transition(reduced),
                      hoverlabel=dict(font_size=theme.px(t["text-xs"])),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))


def _theme(dark: bool) -> tuple[str, dict]:
    name = theme.figure_theme(dark)
    return name, theme.theme_tokens(name)


def equity_figure(c: cc.Chance | None, dark: bool = True, reduced: bool = False) -> go.Figure:
    if c is None:
        return none_figure(dark, GROUND)
    name, t = _theme(dark)
    fig = go.Figure([go.Scatter(
        x=[str(d.date) for d in r.days], y=[d.equity for d in r.days], mode="lines", name=label,
        line=dict(color=t[colour], width=width, dash=dash), hovertemplate=f"{label} $%{{y:,.2f}}<extra></extra>")
        for r, label, colour, width, dash in (
            (c.base.result, "At this cost", "accent", 2, "solid"),
            (c.stress.result, "At twice the cost", "chart-band", 1.5, "dot"))])
    fig.add_hline(y=START_CASH, line=dict(color=t["border-strong"], width=1))
    _layout(fig, name, t, 320, reduced)
    fig.update_xaxes(title_text="Date", title_standoff=8)
    fig.update_yaxes(title_text="Equity (US$)", tickprefix="$", tickformat=",.0f", nticks=6)
    return fig


def drawdown_figure(c: cc.Chance | None, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The drawdown, both limits as lines, and a mark on each day one was passed."""
    if c is None:
        return none_figure(dark, GROUND)
    name, t = _theme(dark)
    r = c.base.result
    fig = go.Figure(go.Scatter(
        x=[str(d.date) for d in r.days], y=[d.drawdown * 100 for d in r.days], mode="lines", name="Drawdown",
        line=dict(color=t["accent"], width=2), fill="tozeroy", fillcolor=theme.rgba(t["accent"], 0.12),
        hovertemplate="%{y:.2f}%<extra></extra>"))
    for limit, label in ((r.settings.half_pct, "Half size"), (r.settings.stop_pct, "Stop")):
        fig.add_hline(y=-limit, line=dict(color=t["negative"], width=1, dash="dot"), annotation_text=label,
                      annotation_position="bottom left",
                      annotation_font=dict(color=t["muted"], size=theme.px(t["text-xs"])))
    if r.brakes:
        for b in r.brakes:
            fig.add_vline(x=str(b.seen), line=dict(color=t["negative"], width=1, dash="dot"))
        fig.add_trace(go.Scatter(
            x=[str(b.seen) for b in r.brakes], y=[b.drawdown * 100 for b in r.brakes], mode="markers",
            name="Brake", marker=dict(symbol="diamond", size=10, color=t["negative"], line=dict(color=t[GROUND], width=2)),
            customdata=[[f"{b.kind}, acted on " + (str(b.acted) if b.acted else "the month's close")] for b in r.brakes],
            hovertemplate="%{x}: %{customdata[0]}<extra></extra>"))
    _layout(fig, name, t, 260, reduced)
    fig.update_xaxes(title_text="Date", title_standoff=8)
    fig.update_yaxes(title_text="Drawdown (%)", ticksuffix="%", rangemode="tozero")
    return fig


def by_year(r: cb.Result) -> dict[int, dict[str, float]]:
    """Each part's sum over the positions closed in a year."""
    out = {y: {k: 0.0 for k, *_ in PARTS} for y in sorted({m.until.year for m in r.months})}
    for p in r.ledger:
        for k, *_ in PARTS:
            out[p.closed.year][k] = round(out[p.closed.year][k] + getattr(p, k), 2)
    return out


def split_figure(c: cc.Chance | None, dark: bool = True, reduced: bool = False) -> go.Figure:
    """Exchange rate, interest and cost by year, with their sum."""
    if c is None:
        return none_figure(dark, GROUND)
    name, t = _theme(dark)
    years = by_year(c.base.result)
    xs = [str(y) for y in years]
    fig = go.Figure([go.Bar(x=xs, y=[sign * v[k] + 0.0 for v in years.values()], name=label,
                            marker=dict(color=t[colour], line=dict(color=t[GROUND], width=1)),
                            hovertemplate=f"{label} $%{{y:+,.2f}}<extra></extra>")
                     for k, label, colour, sign in PARTS])
    fig.add_trace(go.Scatter(x=xs, y=[round(sum(sign * v[k] for k, _, _, sign in PARTS), 2) for v in years.values()],
                             name="Gain", mode="markers", hovertemplate="<b>Gain $%{y:+,.2f}</b><extra></extra>",
                             marker=dict(symbol="diamond", size=9, color=t["text"], line=dict(color=t[GROUND], width=2))))
    _layout(fig, name, t, 300, reduced)
    fig.update_layout(barmode="relative", bargap=0.35)
    fig.update_xaxes(type="category", title_text="Year", title_standoff=8, automargin=True)
    fig.update_yaxes(title_text="Gain (US$)", tickprefix="$", tickformat=",.0f", zeroline=True,
                     zerolinecolor=t["border-strong"])
    return fig


def chance_figure(c: cc.Chance | None, dark: bool = True, reduced: bool = False) -> go.Figure:
    if c is None:
        return none_figure(dark, GROUND)
    name, t = _theme(dark)
    at = c.base.m.sharpe * A_YEAR
    edges, counts, width = bins(c.base.random * A_YEAR, at)
    sides = [AS_GOOD if e >= at else WORSE for e in edges]
    fig = go.Figure(go.Bar(
        x=[round(e + width / 2, 4) for e in edges], y=counts, width=width * 0.92, name="Random rankings",
        marker=dict(color=[t["accent"] if s == AS_GOOD else t["chart-band"] for s in sides], line=dict(width=0)),
        customdata=[[f"{e:.3f} to {e + width:.3f}", s] for e, s in zip(edges, sides)],
        hovertemplate="Sharpe ratio %{customdata[0]}, %{customdata[1]}<br>%{y:,} random rankings<extra></extra>"))
    fig.add_vline(x=at, line=dict(color=t["text"], width=2))
    left = at > (edges[0] + edges[-1] + width) / 2
    fig.add_annotation(x=at, y=1, xref="x", yref="paper", yanchor="bottom", showarrow=False,
                       xanchor="right" if left else "left", text=f"The score: {at:.2f}",
                       font=dict(color=t["text"], size=theme.px(t["text-xs"])))
    _layout(fig, name, t, 300, reduced)
    fig.update_layout(hovermode="closest", bargap=0, showlegend=False, margin=dict(l=56, r=8, t=28, b=44))
    fig.update_xaxes(title_text="Sharpe ratio, a year", title_standoff=8)
    fig.update_yaxes(title_text="Random rankings", rangemode="tozero")
    return fig


# ------------------------------------------------------------------ the ledger and the gaps

LEDGER_HEADERS = (
    ("Month end", "The day the ranking was made"), ("Currency", ""), ("Side", "Top three or bottom three of the ranking"),
    ("Rank", ""), ("Score", ""), ("Daily change", "Average absolute daily change over 14 days; not an ATR"),
    ("Rate gap", "3-month rate less the US one, % a year"), ("Opened", "The next daily rate"),
    ("Rate", "US dollars per unit"), ("Units", ""), ("Value", "At the opening rate"), ("Closed", ""), ("Rate", "US dollars per unit"),
    ("Ended by", ""), ("Exchange rate", ""), ("Interest", ""), ("Cost", "Opening and closing"), ("Gain", "After cost"))
TEXT_COLUMNS = (0, 1, 2, 7, 11, 13)


def ledger_row(p: cb.Position) -> html.Tr:
    ended = p.reason + (f"; half closed on {p.halved}" if p.halved else "")
    sized = (f"{usd(p.equity)} of equity x the daily move per position / {p.change * 100:.4f}%"
             + (", halved by the brake" if p.half else ""))
    cells = [str(p.decided), p.currency, "top" if p.side > 0 else "bottom", str(p.rank), f"{p.score:+.2f}",
             f"{p.change * 100:.3f}%", f"{p.gap:+.2f}", str(p.opened), f"{p.open_rate:.5g}", f"{p.units:,.2f}",
             usd(p.value), str(p.closed), f"{p.close_rate:.5g}", ended, usd(p.fx), usd(p.interest), usd(p.cost),
             usd(p.gain)]
    return html.Tr([html.Th(cells[0], scope="row", className="fw-normal text-nowrap"),
                    *[html.Td(x, className="text-nowrap" if i in TEXT_COLUMNS else "text-end",
                              title=sized if i == 10 else cu.NAMES[p.currency] if i == 1 else None)
                      for i, x in enumerate(cells) if i]])


def ledger_panel(r: cb.Result, year: int | str | None) -> list:
    """Every position closed in a year, or in all of them."""
    if r.problem:
        return []
    shown = [p for p in r.ledger if year in (None, ALL) or p.closed.year == int(year)]
    if not shown:
        return [html.P(f"No position was closed in {year}.", className="mb-2"), html.P(sum_sentence(r), className="mb-0")]
    parts = [round(sum(getattr(p, k) for p in shown), 2) for k in ("fx", "interest", "cost", "gain")]
    total = html.Tr([html.Th("Sum", scope="row"), *[html.Td("") for _ in range(13)],
                     *[html.Td(usd(x), className="text-end fw-semibold") for x in parts]])
    head = html.Thead(html.Tr([html.Th(h, scope="col", title=title or None,
                                       className=None if i in TEXT_COLUMNS else "text-end")
                               for i, (h, title) in enumerate(LEDGER_HEADERS)]))
    table = dbc.Table([head, html.Tbody([*map(ledger_row, shown), total])],
                      **{**FIN_TABLE, "responsive": False, "className": "fin-table mb-0"}, id="ct-ledger-table")
    return [html.P(f"{len(shown):,} of {len(r.ledger):,} positions.", className="mb-1"),
            html.Div(table, className="table-responsive rb-ledger"),
            html.P(sum_sentence(r), className="mt-2 mb-0")]


def missing_panel(months: list[cb.Month]) -> list:
    """Every month in which a currency lacked a factor or was not ranked."""
    if not months:
        return []
    cash = [m for m in months if not m.held]
    gaps = [m for m in months if m.missing or m.left_out]
    text = (f"In {len(gaps)} of {len(months)} months at least one currency lacked a factor; a score then rests on "
            "four factors, or the currency is left out. ")
    text += (f"{len(cash)} of them, the month ends of {', '.join(_month(m.decided) for m in cash)}, left fewer than "
             f"{2 * cb.SIDE} currencies to rank and were spent in cash." if cash else "None was spent in cash.")
    items = []
    for m in gaps:
        lacks = [f"{c} without {m.missing[c]}" for c in m.missing if c not in m.left_out]
        out = [f"{c} not ranked ({why})" for c, why in m.left_out.items()]
        items.append(html.Li(f"{m.decided}: {'; '.join(lacks + out)}"))
    return [html.P(text, className="mb-1"),
            html.Details([html.Summary("Every month with a missing factor"),
                          html.Ul(items, className="ps-3 mb-0 mt-1")], id="ct-missing-list")]


# ------------------------------------------------------------------ the sealed months

def seal_sentence(con, log: cc.CurrencyLog) -> str:
    spans = cb.calendar(con)
    if not spans:
        return "No stored month, so nothing is sealed."
    n = cb.open_months(len(spans))
    text = (f"Everything above uses month ends to {_month(spans[n - 1][0])}. The last {len(spans) - n} of {len(spans)}, "
            f"{_month(spans[n][0])} to {_month(spans[-1][0])}, are sealed for this test (the charts of scores above "
            "still show them). ")
    seen = log.openings(cc.LOG_NAME)
    if not seen:
        return text + "They have not been opened."
    return text + (f"They have been opened {'once' if len(seen) == 1 else f'{len(seen):,} times'}, first on "
                   f"{seen[0].opened_on}: another look is no longer unseen.")


def look_panel(look: cc.Look | str) -> list:
    if isinstance(look, str):
        return [html.P(f"Not opened. {look}", className="mb-0")]
    label = ("Unseen until now." if look.unseen else
             f"No longer unseen: the sealed months were first opened on {look.earlier[0].opened_on}, so this look "
             "cannot count as a fresh test.")
    parts = [html.P([html.Strong(label), f" The locked settings on {len(look.result.months)} sealed months. The opening "
                     "is recorded."], className="mb-2")]
    if look.chance is None:
        return [*parts, html.P("No position could be held in them.", className="mb-0")]
    return [*parts, html.P(verdict_sentence(look.chance, look.verdict, "that were sealed"),
                           className="fw-semibold mb-0")]


# ------------------------------------------------------------------ panels, layout and callbacks

def tested(con, s: cb.Settings) -> tuple[cb.Result, cc.Chance | None]:
    r = cb.run(con, s)
    return r, cc.place(r)


def test_panel(con, s: cb.Settings = cb.Settings(), dark: bool = True, reduced: bool = False,
               log: cc.CurrencyLog | None = None, of=tested) -> tuple:
    """(verdict, figures, equity, drawdown, split, random rankings)."""
    r, c = of(con, s)
    drawn = [f(c, dark, reduced) for f in (equity_figure, drawdown_figure, split_figure, chance_figure)]
    if c is None:
        return (r.problem or "No position could be held, so there is nothing to compare with luck.", None, *drawn)
    v = ch.judge(c, log.try_result(c) if log else ())
    return (verdict_sentence(c, v),
            [summary_table(c, v), html.P(brake_sentence(r), className="mb-2"),
             html.P(tried_sentence(c, v), className="mb-0")], *drawn)


def _setting(key: str, label: str) -> dbc.Col:
    _, low, high, _ = cb.BOUNDS[key]
    box = f"ct-{key.replace('_', '-')}"
    return dbc.Col([field_label(label, box, visible=True),
                    dbc.Input(id=box, type="number", min=low, max=high, step="any", debounce=True,
                              value=getattr(cb.Settings(), key), size="sm")], xs=6, className="d-flex flex-column justify-content-end")


def _chart(title: str, note: str, graph_id: str) -> dbc.Col:
    return dbc.Col([html.H3(title, className="h6"), html.P(note, className="small text-muted mb-1"),
                    graph_with_data(graph_id, CONFIG)], lg=6, className="ed-section")


def score_test_section(con) -> html.Section:
    months = cb.load(con)
    years = sorted({m.until.year for m in months}, reverse=True)
    return html.Section([
        html.H2("Test this score", className="h5", id="score-test-title"),
        html.Div(live_region("ct-verdict"), className="fw-semibold mb-2"),
        html.P(NOTICE, className="small text-muted mb-3", id="ct-notice"),
        dbc.Row(className="g-3", children=[
            dbc.Col([dbc.Row([_setting(*i) for i in INPUTS], className="g-2"),
                     html.P(HOW, className="small text-muted mt-2 mb-2"),
                     html.Div(id="ct-box", className="small")], lg=5, className="ed-section"),
            dbc.Col([html.H3("Equity", className="h6"), graph_with_data(EQUITY, CONFIG),
                     html.H3("Drawdown, with the days the brake was reached", className="h6 mt-2"),
                     graph_with_data(DRAWDOWN, CONFIG)], lg=7, className="ed-section")]),
        dbc.Row(className="g-3 mt-1", children=[
            _chart("Where the gain came from", "By the year a position was closed; the diamond is the sum.", SPLIT),
            _chart("Among 1,000 random rankings", "In colour from the score's line on: the random rankings that did "
                   "as well.", CHANCE)]),
        html.H3("Ledger of every monthly position", className="h6 mt-3"),
        dbc.Row(dbc.Col([field_label("Year of the ledger", "ct-year", visible=True),
                         dcc.Dropdown(id="ct-year", clearable=False, searchable=False, value=years[0] if years else ALL,
                                      options=[*[{"label": str(y), "value": y} for y in years],
                                               {"label": "All years", "value": ALL}])], xs=6, md=3), className="mb-2"),
        html.Div(id="ct-ledger", className="small"),
        html.H3("The sealed months", className="h6 mt-3"),
        html.P(id="ct-seal", className="small mb-2"),
        dbc.Button("Lock these settings and open the sealed months", id="ct-lock", color="primary", size="sm", n_clicks=0,
                   className="align-self-start"),
        html.Div(id="ct-holdout", className="small mt-2", **{"aria-live": "polite"}),
        html.H3("Limits", className="h6 mt-3"),
        html.Div([html.Ul([html.Li(x) for x in LIMITS], className="ps-3 mb-2"), *missing_panel(months)],
                 className="small", id="ct-limits"),
    ], id="score-test", className="card ed-card mt-3 p-3", **{"aria-labelledby": "score-test-title"})


def settings_from_inputs(values) -> cb.Settings:
    return cb.Settings(**{key: v for (key, _), v in zip(INPUTS, values)})


def register(app, db, log: cc.CurrencyLog) -> None:
    from dash import Input, Output, ctx

    from .theme import theme_name

    # A theme switch must not run the 2,000 rankings again; the warehouse does
    # not change while the app runs.
    @lru_cache(maxsize=32)
    def kept(s: cb.Settings):
        return tested(db.cursor(), s)

    boxes = [Input(i, "value") for i in INPUT_IDS]

    @app.callback(Output("ct-verdict", "children"), Output("ct-box", "children"),
                  *[Output(i, "figure") for i in (EQUITY, DRAWDOWN, SPLIT, CHANCE)],
                  *boxes, Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _test(*args):
        *values, light, reduced = args
        return test_panel(db.cursor(), settings_from_inputs(values), theme_name(light) == "dark", bool(reduced),
                          log, lambda con, s: kept(s))

    @app.callback(Output("ct-ledger", "children"), *boxes, Input("ct-year", "value"))
    def _ledger(*args):
        *values, year = args
        return ledger_panel(cb.run(db.cursor(), settings_from_inputs(values)), year)

    @app.callback(Output("ct-seal", "children"), Output("ct-holdout", "children"),
                  Input("ct-lock", "n_clicks"), *boxes, running=[(Output("ct-lock", "disabled"), True, False)])
    def _sealed(clicks, *values):
        con, shown = db.cursor(), None
        # Only a click opens them; changing a setting clears what was shown.
        if ctx.triggered_id == "ct-lock" and clicks:
            shown = look_panel(cc.open_holdout(con, log, settings_from_inputs(values)))
        return seal_sentence(con, log), shown
