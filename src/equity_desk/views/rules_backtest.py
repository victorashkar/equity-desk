"""The 'Test this rule' section under the price chart (rules_backtest.py).

The reader picks a rule built from the chart's indicators, a period, the cost
and the risk limits. The section shows the equity of the rule beside buy and
hold on total return, both drawdowns, a table of the two, and the ledger of
every simulated trade, all before the sealed holdout. views/chance.py adds the
chance test and the holdout under them, and views/written_rule.py the rule the
reader writes as a sentence.

What it leaves out on purpose: no share of winning trades, no statement of
what the rule reads at the last close, no suggestion to do anything
(docs/ROADMAP.md, "Design changes").
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import rules_backtest as rb
from . import chance as chance_view
from . import theme
from . import written_rule as written_view
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, live_region, none_figure
from .compare import transition

GROUND = "raised"            # the section is a card
EQUITY_HEIGHT, DRAWDOWN_HEIGHT = 380, 260
CONFIG = {"displaylogo": False}
RULE_TRACE, HOLD_TRACE = "The rule", "Buy and hold, total return"

NOTICE = ("A simulation on stored past prices, for study. It is not advice, it is not connected "
          "to a broker, and it does not say what the rule reads today. One past path says little "
          "about the next one, and trying several rules and keeping the best makes that one look "
          "better than it is. The last quarter of the stored closes is left out until the rule is "
          "locked.")
HOW = ("Long or in cash. The rule is read at each close and filled at the next stored open; each "
       "purchase and sale pays the cost (100 bps is 1%); dividends are credited on the ex-date; nothing is "
       "borrowed and cash earns nothing. The size of a trade is set so that a sale at its stop "
       "loses the risk per trade. A day down by the daily limit takes no new entry; a drawdown at "
       "its limit ends the test.")

# Setting and the label of its box.
INPUTS = (("cost_bps", "Cost per side (bps)"), ("stop_atr", "Stop (x ATR)"),
          ("risk_pct", "Risk per trade (%)"), ("daily_loss_pct", "Daily loss limit (%)"),
          ("drawdown_pct", "Drawdown limit (%)"), ("rsi_low", "RSI: enter below"),
          ("rsi_high", "RSI: leave above"))
INPUT_IDS = tuple(f"rb-{key.replace('_', '-')}" for key, _ in INPUTS)


def usd(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.2f}"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _size(units: float) -> str:
    return f"{units:,.4f}" if units >= 1 else f"{units:.6f}"


# ------------------------------------------------------------------ the charts

def _stop_mark(fig: go.Figure, r: rb.Result, t: dict) -> None:
    if r.stopped is not None:
        fig.add_vline(x=str(r.stopped), line=dict(color=t["negative"], width=1.5, dash="dot"))


def equity_figure(r: rb.Result, dark: bool = True, reduced: bool = False) -> go.Figure:
    """Both equity curves on a log axis, where the same percentage change has
    the same height at any level."""
    if r.problem:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    xs = [str(d.date) for d in r.days]
    fig = go.Figure([
        go.Scatter(x=xs, y=[d.hold_equity for d in r.days], mode="lines", name=HOLD_TRACE,
                   line=dict(color=t["chart-band"], width=1.5),
                   hovertemplate="Buy and hold $%{y:,.2f}<extra></extra>"),
        go.Scatter(x=xs, y=[d.equity for d in r.days], mode="lines", name=RULE_TRACE,
                   line=dict(color=t["accent"], width=2),
                   customdata=[[d.decision] for d in r.days],
                   hovertemplate="Rule $%{y:,.2f} %{customdata[0]}<extra></extra>")])
    _stop_mark(fig, r, t)
    _layout(fig, t, name, EQUITY_HEIGHT, reduced)
    fig.update_yaxes(title_text="Equity (US$, log scale)", type="log", tickprefix="$",
                     tickformat=",.0f", nticks=6)
    return fig


def drawdown_figure(r: rb.Result, dark: bool = True, reduced: bool = False) -> go.Figure:
    """Both drawdowns from their highest close, with the limit as a line."""
    if r.problem:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    xs = [str(d.date) for d in r.days]
    fig = go.Figure([
        go.Scatter(x=xs, y=[d.hold_drawdown * 100 for d in r.days], mode="lines", name=HOLD_TRACE,
                   line=dict(color=t["chart-band"], width=1.5),
                   hovertemplate="Buy and hold %{y:.2f}%<extra></extra>"),
        go.Scatter(x=xs, y=[d.drawdown * 100 for d in r.days], mode="lines", name=RULE_TRACE,
                   line=dict(color=t["accent"], width=2), fill="tozeroy",
                   fillcolor=theme.rgba(t["accent"], 0.12),
                   hovertemplate="Rule %{y:.2f}%<extra></extra>")])
    fig.add_hline(y=-r.settings.drawdown_pct, line=dict(color=t["negative"], width=1, dash="dot"),
                  annotation_text="Drawdown limit of the rule", annotation_position="bottom left",
                  annotation_font=dict(color=t["muted"], size=theme.px(t["text-xs"])))
    _stop_mark(fig, r, t)
    _layout(fig, t, name, DRAWDOWN_HEIGHT, reduced)
    fig.update_layout(showlegend=False)
    fig.update_yaxes(title_text="Drawdown (%)", ticksuffix="%", rangemode="tozero")
    return fig


def _layout(fig: go.Figure, t: dict, name: str, height: int, reduced: bool) -> None:
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=height,
        margin=dict(l=76, r=8, t=8, b=44), hovermode="x unified", transition=transition(reduced),
        hoverlabel=dict(font_size=theme.px(t["text-xs"])),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_xaxes(title_text="Date", title_standoff=8)


# ------------------------------------------------------------------ the figures and the ledger

def summary_table(r: rb.Result) -> dbc.Table:
    n = len(r.days)
    worst, hold = r.worst, r.hold_worst
    rows = [
        ("Equity at the end", usd(r.final), usd(r.hold_final), ""),
        ("Total return", _pct(r.total_return), _pct(r.hold_return), ""),
        ("Worst drawdown", [_pct(worst.drawdown), html.Br(), f"on {worst.date}"],
         [_pct(hold.hold_drawdown), html.Br(), f"on {hold.date}"], "Closing equity over its highest earlier close"),
        ("Costs paid", usd(r.costs), usd(r.hold_cost), ""),
        ("Dividends", usd(r.dividends), "reinvested", "Buy and hold reinvests each one at the "
         "ex-date close"),
        ("Closes with a position", f"{r.closes_held:,} of {n:,}", "throughout", ""),
        ("Average share invested", _pct(r.invested), "all of it",
         "The position over equity, averaged over every close; small when the stop is far away "
         "against the risk per trade"),
    ]
    head = html.Thead(html.Tr([html.Th("Measure", scope="col"),
                               html.Th("The rule", scope="col", className="text-end"),
                               html.Th("Buy and hold", scope="col", className="text-end")]))
    body = html.Tbody([html.Tr([html.Th(label, scope="row", title=title or None),
                                html.Td(a, className="text-end"), html.Td(b, className="text-end")])
                       for label, a, b, title in rows])
    return dbc.Table([head, body], **{**FIN_TABLE, "hover": False}, id="rb-table")


def sentence(r: rb.Result) -> str:
    return (f"{r.symbol} on '{r.rule.label}', from the close of {r.days[0].date} to {r.days[-1].date} "
            f"({len(r.days):,} closes): {usd(r.start)} became {usd(r.final)} under the rule and "
            f"{usd(r.hold_final)} held throughout, both after costs.")


def limits_sentence(r: rb.Result) -> str:
    """What the two limits did in this run."""
    n = len(r.refused)
    if n:
        text = (f"The daily loss limit refused {n:,} entr{'y' if n == 1 else 'ies'}, "
                f"{'on' if n == 1 else 'the last on'} {r.refused[-1]}. ")
    else:
        text = "The daily loss limit refused no entry. "
    if r.stopped is None:
        return text + "The drawdown limit was not reached."
    return text + (f"The drawdown limit was reached at the close of {r.stopped} and ended the "
                   "test: the money stayed in cash from the next open.")


def sum_sentence(r: rb.Result) -> str:
    """The ledger added up."""
    return (f"The ledger adds up: price changes {usd(r.price_change)} plus dividends "
            f"{usd(r.dividends)} less costs {usd(r.costs)} is {usd(r.profit)}, the change in "
            f"equity.")


LEDGER_HEADERS = (("Trade", ""), ("Signal", "The close at which the rule said enter"),
                  ("Bought", "The next stored open"), ("Price", ""),
                  ("Size", "Units of today's split-adjusted shares, or coins"),
                  ("Stop", "Fill price less the stop multiple x ATR"),
                  ("Sold", ""), ("Price", ""), ("Exit reason", ""), ("Dividends", ""),
                  ("Cost", "Both sides"), ("Profit or loss", "After costs, with dividends"))
_TEXT_COLUMNS = (0, 1, 2, 6, 8)


def ledger_table(r: rb.Result) -> html.Div | html.P:
    """Every simulated trade, oldest first."""
    if not r.trades:
        return html.P("The rule made no trade in this period.", className="small mb-0",
                      id="rb-no-trade")
    body = []
    for t in r.trades:
        read = ", ".join(f"{name} {x:,.2f}" for name, x in zip(r.rule.names, t.reading))
        signal = f"{read}; ATR {t.atr:,.4f}; equity {usd(t.signal_equity)}"
        size = ("Held to the cash available: below the risk size" if t.capped else
                "Risk per trade x equity / (stop multiple x ATR)")
        decided = (f"Decided at the close of {t.exit_decided}" if t.exit_decided else
                   "Filled during the day, with no signal" if t.reason == rb.STOP else
                   "The open was at or below the stop" if t.reason == rb.STOP_GAP else
                   "The last close of the test")
        cells = [html.Th(str(t.number), scope="row"), html.Td(str(t.signal_date), title=signal),
                 html.Td(str(t.fill_date)), html.Td(usd(t.fill_price)),
                 html.Td(_size(t.units), title=f"{size}. Worth {usd(t.entry_value)}"),
                 html.Td(usd(t.stop)), html.Td(str(t.exit_date), title=decided),
                 html.Td(usd(t.exit_price)), html.Td(t.reason), html.Td(usd(t.dividends)),
                 html.Td(usd(t.cost), title=f"{usd(t.entry_cost)} to buy, {usd(t.exit_cost)} to sell"),
                 html.Td(usd(t.profit))]
        for i, c in enumerate(cells):
            if i not in _TEXT_COLUMNS:
                c.className = "text-end"
        body.append(html.Tr(cells))
    head = html.Thead(html.Tr([
        html.Th(h, scope="col", title=title or None,
                className=None if i in _TEXT_COLUMNS else "text-end")
        for i, (h, title) in enumerate(LEDGER_HEADERS)]))
    table = dbc.Table([head, html.Tbody(body)],
                      **{**FIN_TABLE, "responsive": False, "className": "fin-table mb-0"},
                      id="rb-ledger-table")
    return html.Div(table, className="table-responsive rb-ledger")


def rule_test_panel(con, symbol: str | None, rule: str | rb.Rule | None = rb.DEFAULT_RULE,
                    settings: rb.Settings = rb.Settings(), period: str = rb.DEFAULT_PERIOD,
                    dark: bool = True, reduced: bool = False) -> tuple:
    """(the sentence a screen reader reads out, the limits and the table, the
    equity chart, the drawdown chart, the ledger); the reason and empty charts
    when there is no result."""
    r = chance_view.result_of(con, symbol, rule, settings, period)
    if r.problem:
        return (r.problem, None, equity_figure(r, dark, reduced), drawdown_figure(r, dark, reduced),
                None)
    box = [html.P(limits_sentence(r), className="mb-2"), summary_table(r)]
    ledger = [html.H3(f"Ledger: {len(r.trades):,} simulated trade{'' if len(r.trades) == 1 else 's'}",
                      className="h6 mt-3"),
              ledger_table(r), html.P(sum_sentence(r), className="mt-2 mb-0")]
    return (sentence(r), box, equity_figure(r, dark, reduced), drawdown_figure(r, dark, reduced),
            ledger)


# ------------------------------------------------------------------ layout and callback

def _setting(key: str, label: str) -> dbc.Col:
    _, lo, hi, _ = rb.BOUNDS[key]
    box = f"rb-{key.replace('_', '-')}"
    return dbc.Col([field_label(label, box, visible=True),
                    dbc.Input(id=box, type="number", min=lo, max=hi, step="any", debounce=True,
                              value=getattr(rb.Settings(), key), size="sm")],
                   xs=6, sm=4, id=f"{box}-col")


def rule_test_section(model: bool = False) -> html.Section:
    """The section's fixed layout, the choices and figures beside the charts
    from 992 px and the ledger across; the callback in register() fills it.
    `model`: a local model can propose a sentence."""
    choices = [
        field_label("Rule", "rb-rule"),
        dbc.RadioItems(id="rb-rule", value=rb.DEFAULT_RULE, className="small",
                       options=[*({"label": r.label, "value": k} for k, r in rb.RULES.items()),
                                {"label": written_view.WRITTEN_LABEL, "value": written_view.WRITTEN}]),
        written_view.write_block(model),
        field_label("Period of the rule test", "rb-period"),
        dbc.RadioItems(id="rb-period", value=rb.DEFAULT_PERIOD, inline=True, className="small mt-2",
                       options=[{"label": label, "value": k} for k, label, _ in rb.PERIODS]),
        dbc.Row([_setting(*i) for i in INPUTS], className="g-2 mt-1"),
        html.P(HOW, className="small text-muted mt-2 mb-2"),
        live_region("rb-live"),
        html.Div(id="rb-box", className="small")]
    charts = [
        html.H3("Equity", className="h6"), graph_with_data("rb-equity", CONFIG),
        html.H3("Drawdown", className="h6 mt-2"), graph_with_data("rb-drawdown", CONFIG)]
    return html.Section([
        html.H2("Test this rule", className="h5", id="rule-test-title"),
        html.P(NOTICE, className="small text-muted mb-2"),
        dbc.Row([dbc.Col(choices, lg=5, className="ed-section"),
                 dbc.Col(charts, lg=7, className="ed-section")]),
        written_view.result_block(),
        html.Div(id="rb-ledger", className="small"),
        chance_view.chance_block(),
    ], id="rule-test", className="card ed-card mt-3 p-3", **{"aria-labelledby": "rule-test-title"})


def settings_from_inputs(values) -> rb.Settings:
    """The boxes' values; an emptied or out-of-range box arrives as None and
    the test says which one instead of running with something else."""
    return rb.Settings(**{key: v for (key, _), v in zip(INPUTS, values)})


def register(app, db, log, llm=None) -> None:
    """`log`: the holdout.RuleLog of settings tried and holdouts opened. `llm`:
    a local model that may propose a sentence, or None."""
    from dash import Input, Output

    from .theme import theme_name

    @app.callback(Output("rb-live", "children"), Output("rb-box", "children"),
                  Output("rb-equity", "figure"), Output("rb-drawdown", "figure"),
                  Output("rb-ledger", "children"),
                  Output("rb-rsi-low-col", "style"), Output("rb-rsi-high-col", "style"),
                  Input("symbol", "value"), Input("rb-rule", "value"), Input("rb-period", "value"),
                  *[Input(i, "value") for i in INPUT_IDS],
                  Input("theme-light", "value"), Input("reduced-motion", "data"),
                  Input("wr-last", "data"))
    def _rule_test(symbol, rule, period, *rest):
        *values, light, reduced, last = rest
        shown = None if rule == "rsi" else {"display": "none"}
        return (*rule_test_panel(db.cursor(), symbol, written_view.chosen(rule, last, symbol),
                                 settings_from_inputs(values), period or rb.DEFAULT_PERIOD,
                                 theme_name(light) == "dark", bool(reduced)), shown, shown)

    chance_view.register(app, db, INPUT_IDS, settings_from_inputs, log)
    written_view.register(app, db, INPUT_IDS, settings_from_inputs, log, llm)
