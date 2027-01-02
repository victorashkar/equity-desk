"""The end of the 'Test this rule' section: could the result be luck?
(chance.py, holdout.py)

A chart of the 1,000 random rules' Sharpe ratios with the rule's own marked, a
table at the cost set and at twice that, the sealed holdout with the button that
locks the rule and opens it, and one plain sentence as the last line.
"""

from __future__ import annotations

import math
from functools import lru_cache

import dash_bootstrap_components as dbc
import numpy as np
import plotly.graph_objects as go
from dash import html

from .. import chance as ch
from .. import holdout as ho
from .. import rules_backtest as rb
from ..risk import periods_per_year
from . import theme
from . import written_rule as written_view
from .chart_data import graph_with_data
from .common import FIN_TABLE, live_region, none_figure
from .compare import transition

GROUND = "raised"
HEIGHT = 320
BINS = 40
CONFIG = {"displaylogo": False}
BELOW, AT_LEAST = "below the rule", "at or above the rule"

WHY = (f"A good-looking result is easy to get by luck or by trying enough settings. So "
       f"{ch.RANDOM_RULES:,} random rules, with about as many trades and as many closes in the "
       "market but no reason for their timing, go through the same simulation at the same "
       "costs; and the rule itself is replayed on the same days in "
       f"{ch.RANDOM_RULES:,} random orders.")


def _count(n: int, of: int) -> str:
    return f"{n:,} of {of:,}"


def per_year(con, symbol: str) -> int:
    row = con.execute("SELECT any_value(asset_class) FROM raw.prices WHERE symbol = ?",
                      [symbol]).fetchone()
    return periods_per_year(row[0])


def result_of(con, symbol: str | None, rule: str | rb.Rule | None, settings: rb.Settings,
              period: str) -> rb.Result:
    """The rule before the holdout. None is the reader's own rule before one
    was run on the symbol."""
    if rule is None:
        return rb.Result(symbol or "", rb.RULES[rb.DEFAULT_RULE], settings, period,
                         problem=written_view.NO_WRITTEN)
    return rb.run(con, symbol or "", rule, settings, period)


def chance_of(con, symbol: str | None, rule: str | rb.Rule | None, settings: rb.Settings, period: str
              ) -> tuple[rb.Result, ch.Chance | None]:
    """The rule before the holdout and its chance test."""
    r = result_of(con, symbol, rule, settings, period)
    return r, None if r.problem else ch.place(*rb.load(con, symbol), r)


# ------------------------------------------------------------------ the chart

def bins(values: np.ndarray, at: float) -> tuple[list[float], list[int], float]:
    """(lower edges, counts, width): about BINS bins with one edge exactly on
    `at`, so the bars from there on hold every value at or above it."""
    low, high = min(float(values.min()), at), max(float(values.max()), at)
    width = (high - low) / BINS or 0.01
    # Counted on each side of `at`, so rounding cannot move a value across it.
    k = np.floor((values - at) / width).astype(int)
    k = np.where(values >= at, np.maximum(k, 0), np.minimum(k, -1))
    first, last = min(int(k.min()), -1), max(int(k.max()), 0)
    counts = np.bincount(k - first, minlength=last - first + 1)
    return [at + width * i for i in range(first, last + 1)], counts.tolist(), width


def chance_figure(c: ch.Chance | None, a_year: int, dark: bool = True, reduced: bool = False
                  ) -> go.Figure:
    if c is None:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    scale = math.sqrt(a_year)
    rule = c.base.m.sharpe * scale
    edges, counts, width = bins(c.base.random * scale, rule)
    sides = [AT_LEAST if e >= rule else BELOW for e in edges]
    fig = go.Figure(go.Bar(
        x=[round(e + width / 2, 4) for e in edges], y=counts, width=width * 0.92, name="Random rules",
        marker=dict(color=[t["accent"] if s == AT_LEAST else t["chart-band"] for s in sides],
                    line=dict(width=0)),
        customdata=[[f"{e:.3f} to {e + width:.3f}", s] for e, s in zip(edges, sides)],
        hovertemplate="Sharpe ratio %{customdata[0]}, %{customdata[1]}<br>%{y:,} random rules"
                      "<extra></extra>"))
    fig.add_vline(x=rule, line=dict(color=t["text"], width=2))
    left = rule > (edges[0] + edges[-1] + width) / 2         # the label on the wider side
    fig.add_annotation(x=rule, y=1, xref="x", yref="paper", yanchor="bottom", showarrow=False,
                       xanchor="right" if left else "left", text=f"The rule: {rule:.2f}",
                       font=dict(color=t["text"], size=theme.px(t["text-xs"])))
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=HEIGHT, bargap=0,
                      margin=dict(l=56, r=8, t=28, b=44), showlegend=False, hovermode="closest",
                      transition=transition(reduced),
                      hoverlabel=dict(font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(title_text="Sharpe ratio, a year", title_standoff=8)
    fig.update_yaxes(title_text="Random rules", rangemode="tozero")
    return fig


# ------------------------------------------------------------------ the table and the sentences

def _table(head: tuple[str, ...], rows: list[tuple], table_id: str) -> dbc.Table:
    return dbc.Table([
        html.Thead(html.Tr([html.Th(h, scope="col", className="text-end" if i else None)
                            for i, h in enumerate(head)])),
        html.Tbody([html.Tr([html.Th(label, scope="row", title=title or None),
                             *[html.Td(x, className="text-end") for x in cells]])
                    for label, title, *cells in rows])],
        **{**FIN_TABLE, "hover": False}, id=table_id)


def _measures(c: ch.Chance, v: ch.Verdict, a_year: int) -> list[tuple]:
    both, scale = (c.base, c.stress), math.sqrt(a_year)
    return [
        ("Cost per side", "", *[f"{p.cost_bps:g} bps" for p in both]),
        ("Sharpe ratio, a year", f"Mean daily return over its standard deviation, x sqrt({a_year}); "
         "nothing taken off for a risk-free rate, as cash earns nothing here",
         *[f"{p.m.sharpe * scale:.2f}" for p in both]),
        ("Middle random rule", "The median Sharpe ratio of the random rules",
         *[f"{float(np.median(p.random)) * scale:.2f}" for p in both]),
        ("Random rules that did as well", "A Sharpe ratio at or above the rule's",
         *[_count(p.random_as_good, len(p.random)) for p in both]),
        ("Shuffled orders in which it did as well", "The rule on the same days in a random order",
         *[_count(p.shuffled_as_good, len(p.shuffled)) for p in both]),
        ("Deflated Sharpe ratio", "The probability that the true Sharpe ratio is above what the "
         "best of the settings tried would show by luck", f"{v.dsr:.1%}", f"{v.dsr_stress:.1%}")]


def chance_table(c: ch.Chance, v: ch.Verdict, a_year: int) -> dbc.Table:
    return _table(("Measure", "At this cost", "At twice"), _measures(c, v, a_year),
                  "rb-chance-table")


def tried_sentence(c: ch.Chance, v: ch.Verdict, a_year: int) -> str:
    n = v.trials
    if n == 1:
        first = f"One setting has been tried on {c.result.symbol}, so there is no luck of the best to take off. "
    else:
        first = (f"{n:,} settings have been tried on {c.result.symbol}; the best of them would be "
                 f"expected to show a Sharpe ratio of {v.expected_best * math.sqrt(a_year):.2f} a "
                 "year with no skill at all. ")
    return first + (f"The middle random rule made {c.random_trades:,.0f} trades and held a position at "
                    f"{c.random_held:,.0f} closes; the rule made {c.trades:,} and held at "
                    f"{c.result.closes_held:,}.")


def _against(p: ch.Placed, dsr: float) -> list[str]:
    """Why a result is not told apart from chance at one cost."""
    out = []
    if p.p_random > ch.LEVEL:
        out.append(f"{_count(p.random_as_good, len(p.random))} random rules did as well")
    if (1 + p.shuffled_as_good) / (1 + len(p.shuffled)) > ch.LEVEL:
        out.append(f"the rule did as well in {_count(p.shuffled_as_good, len(p.shuffled))} random "
                   "orders of the same days")
    if dsr < 1 - ch.LEVEL:
        out.append(f"its deflated Sharpe ratio is {dsr:.1%}, below {1 - ch.LEVEL:.0%}")
    return out


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def verdict_sentence(c: ch.Chance, v: ch.Verdict, where: str = "before the holdout") -> str:
    """One plain sentence: apart from chance or not, why, on how many trades."""
    trades = f"{c.trades:,} trade{'' if c.trades == 1 else 's'}"
    who = f"On its {trades} {where}, '{c.result.rule.label}' on {c.result.symbol}"
    few = (f"; and {trades} are too few to judge a rule by (below {ch.FEW_TRADES})"
           if c.trades < ch.FEW_TRADES else "")
    if v.apart:
        return (f"{who} can be told apart from chance: {_count(c.base.random_as_good, len(c.base.random))} "
                f"random rules did as well, its deflated Sharpe ratio is {v.dsr:.1%}, and it holds "
                f"at twice the cost; that is about the past only{few}.")
    if v.passes:
        return (f"{who} can be told apart from chance at the cost set but not at twice the cost, "
                f"where {_join(_against(c.stress, v.dsr_stress))}{few}.")
    return f"{who} cannot be told apart from chance: {_join(_against(c.base, v.dsr))}{few}."


def no_trade_sentence(r: rb.Result) -> str:
    return (f"'{r.rule.label}' made no trade on {r.symbol}, so there is nothing to compare with "
            "chance.")


# ------------------------------------------------------------------ the holdout

def _opened(o: ho.Opening) -> str:
    rule = rb.RULES[o.rule].label if o.rule in rb.RULES else o.rule.rstrip(".")
    return f"{o.opened_on} with '{rule}'"


def seal_sentence(con, log: ho.RuleLog, symbol: str | None) -> str:
    """How the closes are split (their dates only) and whether anyone looked."""
    days = [d for d, in con.execute("SELECT date FROM raw.prices WHERE symbol = ? ORDER BY date",
                                    [symbol or ""]).fetchall()]
    if not days:
        return "No stored price, so there is no holdout."
    n = rb.open_closes(len(days))
    text = (f"Everything above uses the first {n:,} of {symbol}'s {len(days):,} stored closes, to "
            f"{days[n - 1]}. The last {len(days) - n:,}, to {days[-1]}, are sealed for this test "
            "(the price chart still draws them). ")
    seen = log.openings(symbol)
    if not seen:
        return text + "They have not been opened."
    times = "once" if len(seen) == 1 else f"{len(seen):,} times"
    return text + (f"They have been opened {times}, first on {_opened(seen[0])}: another look is no "
                   "longer unseen.")


def look_panel(look: ho.Look | str, a_year: int) -> list:
    """What an opening showed, labelled seen or unseen."""
    if isinstance(look, str):
        return [html.P(f"Not opened. {look}", className="mb-0")]
    r = look.result
    label = ("Unseen until now." if look.unseen else
             f"No longer unseen: this holdout was first opened on {_opened(look.earlier[0])}, so "
             "this look cannot count as a fresh test.")
    parts = [html.P([html.Strong(label), f" The locked rule on the {len(r.days) - 1:,} sealed closes "
                     f"from {r.days[1].date} to {r.days[-1].date}. The opening is recorded."],
                    className="mb-2")]
    rows = [("Total return", "", f"{r.total_return:.1%}", f"{r.hold_return:.1%}"),
            ("Worst drawdown", "", f"{r.worst.drawdown:.1%}", f"{r.hold_worst.hold_drawdown:.1%}")]
    parts.append(_table(("On the holdout", "The rule", "Buy and hold"), rows, "rb-holdout-return"))
    if look.chance is None:
        return [*parts, html.P(no_trade_sentence(r), className="fw-semibold mb-0")]
    parts.append(_table(("Against chance", "At this cost", "At twice"),
                        _measures(look.chance, look.verdict, a_year), "rb-holdout-chance"))
    return [*parts, html.P(verdict_sentence(look.chance, look.verdict, "on the holdout"),
                           className="fw-semibold mb-0")]


# ------------------------------------------------------------------ layout and callbacks

def chance_panel(con, symbol: str | None, rule: str | rb.Rule | None = rb.DEFAULT_RULE,
                 settings: rb.Settings = rb.Settings(), period: str = rb.DEFAULT_PERIOD,
                 dark: bool = True, reduced: bool = False, log: ho.RuleLog | None = None,
                 of=chance_of) -> tuple:
    """(the last sentence, the table and its note, the chart). With a log, the
    setting is counted among those tried on the symbol. `of` works out the
    chance test (the app keeps recent ones)."""
    r, c = of(con, symbol, rule, settings, period)
    if c is None:
        return r.problem or no_trade_sentence(r), None, chance_figure(None, 1, dark, reduced)
    a_year = per_year(con, symbol)
    v = ch.judge(c, log.try_setting(r) if log else ())
    return (verdict_sentence(c, v),
            [chance_table(c, v, a_year), html.P(tried_sentence(c, v, a_year), className="mb-0")],
            chance_figure(c, a_year, dark, reduced))


def chance_block() -> html.Div:
    return html.Div([
        html.H3("Could this be luck?", className="h6 mt-3"),
        html.P(WHY, className="small text-muted mb-2"),
        dbc.Row([
            dbc.Col(html.Div(id="rb-chance-box", className="small"), lg=5, className="ed-section"),
            dbc.Col([html.H4("Sharpe ratios of the random rules", className="h6"),
                     html.P("In colour from the rule's line on: the random rules that did as well.",
                            className="small text-muted mb-0"),
                     graph_with_data("rb-chance", CONFIG)], lg=7, className="ed-section")]),
        html.H3("The sealed holdout", className="h6 mt-3"),
        html.P(id="rb-seal", className="small mb-2"),
        dbc.Button("Lock this rule and open the holdout", id="rb-lock", color="primary",
                   size="sm", n_clicks=0),
        html.Div(id="rb-holdout", className="small mt-2", **{"aria-live": "polite"}),
        html.H3("In one sentence", className="h6 mt-3"),
        live_region("rb-verdict"),
    ])


def register(app, db, input_ids: tuple[str, ...], settings_from_inputs, log: ho.RuleLog) -> None:
    from dash import Input, Output, ctx

    from .theme import theme_name

    # A theme switch or a second visit must not draw the 2,000 runs again. The
    # warehouse does not change while the app runs.
    @lru_cache(maxsize=64)
    def kept(symbol, rule, settings, period):
        return chance_of(db.cursor(), symbol, rule, settings, period)

    @app.callback(Output("rb-verdict", "children"), Output("rb-chance-box", "children"),
                  Output("rb-chance", "figure"),
                  Input("symbol", "value"), Input("rb-rule", "value"), Input("rb-period", "value"),
                  *[Input(i, "value") for i in input_ids],
                  Input("theme-light", "value"), Input("reduced-motion", "data"),
                  Input("wr-last", "data"))
    def _chance(symbol, rule, period, *rest):
        *values, light, reduced, last = rest
        return chance_panel(db.cursor(), symbol, written_view.chosen(rule, last, symbol),
                            settings_from_inputs(values), period or rb.DEFAULT_PERIOD,
                            theme_name(light) == "dark", bool(reduced), log,
                            lambda con, *key: kept(*key))

    @app.callback(Output("rb-seal", "children"), Output("rb-holdout", "children"),
                  Input("rb-lock", "n_clicks"), Input("symbol", "value"), Input("rb-rule", "value"),
                  Input("rb-period", "value"), *[Input(i, "value") for i in input_ids],
                  Input("wr-last", "data"),
                  running=[(Output("rb-lock", "disabled"), True, False)])
    def _holdout(clicks, symbol, rule, period, *rest):
        *values, last = rest
        con = db.cursor()
        # Only a click opens it. Changing the symbol or the rule clears what
        # was shown: that result belongs to the rule that was locked.
        shown = None
        if ctx.triggered_id == "rb-lock" and clicks and symbol:
            locked = written_view.chosen(rule, last, symbol)
            look = (written_view.NO_WRITTEN if locked is None else
                    ho.open_holdout(con, log, symbol, locked, settings_from_inputs(values)))
            shown = look_panel(look, per_year(con, symbol))
        return seal_sentence(con, log, symbol), shown
