"""What following an indicator rule would have done on the stored prices,
after costs: one symbol, one rule, long or in cash.

A simulation on past prices only. It has no broker connection, places no
order, and does not say what the rule reads today: the last close of the test
is where it ends, never a decision.

The holdout. The last HOLDOUT_SHARE of every price history is sealed. `load`,
and so `run` and everything the section draws while a rule is being chosen,
reads only the closes before it. The sealed part is read by `load_all`, which
only holdout.py calls, after it has written the opening down.

The rules (RULES) use the indicators the price chart draws (indicators.py):
the close against its 50-day SMA, the 20-day SMA against the 50-day, the
RSI(14) below one level and above another, the MACD line against its signal.
Each gives, at every close, "enter", "leave" or neither. A rule the reader wrote
as a sentence (rule_text.py, `written`) gives the same three and runs through
the same simulation.

One day, in this order (simulate):

  open     1. a dividend going ex today is credited on the units held at the
              previous close (units x cash per share);
           2. the order decided at the previous close is filled at this open:
              a sale, or a purchase;
           3. a position whose stop is at or above the open is sold at the
              open: the price gapped through the stop, and the stop's own
              price was never traded.
  day      4. a position whose stop is at or above the day's low (and below
              its open) is sold at the stop. This includes the day it was
              bought.
  close    5. equity = cash + units x close. The day's loss is against the
              previous close's equity, the drawdown against the highest
              closing equity so far.
           6. decide, from this close and earlier ones only: sell when the
              rule says leave; buy when in cash and the rule says enter.
              Either is filled at the next open.

Costs. Every purchase and every sale pays `cost_bps` of its value.

The risk layer. These are rules of the simulation, applied here in the code
that decides and fills, not figures computed afterwards:

  size            units = risk share x equity / (stop multiple x ATR(14)), both
                  read at the signal's close. The stop sits that distance under
                  the fill price, so a sale at the stop loses the risk share of
                  equity (costs come on top, and a gap can lose more). The
                  purchase and its cost never exceed the cash held: no
                  borrowing, and then the stop loses less than the risk share.
  daily loss      a day that closes down by the limit or more takes no new
                  entry: the signal read at that close is refused. The next
                  close starts afresh.
  drawdown        a close at or below the limit under the highest closing
                  equity ends the test: the position is sold at the next open
                  and nothing is bought again. The money stays in cash.

After a stop the rule may enter again at the next close that still says
"enter"; the daily loss limit is what holds it back on a bad day.

Money. Every cash movement (value bought or sold, cost, dividend) is rounded
to the cent (half a cent up) and units are cut to six decimals, so the ledger's profits add up to
the change in equity exactly. Prices are split-adjusted, so units are units of
today's shares; part units are allowed. Cash earns nothing. A dividend is
counted on its ex-date, though it is paid some weeks later, before tax.

The end. A position still open at the last close of the test is sold there, with
its cost, so that both curves end in cash.

Buy and hold, the comparison: all the cash into the same symbol at the first
open after the test starts, every dividend reinvested at its ex-date close
(total return, as mart.total_return_index), the same cost to buy and to sell.

Not available. The test needs its rule's indicators and the ATR defined at its
first close, and at least MIN_DAYS more closes; otherwise `run` returns the
reason and no result.

Run:  python -m equity_desk.rules_backtest                  (every symbol and rule)
      python -m equity_desk.rules_backtest --symbol KO --rule sma    (one ledger)
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path

from . import config
from . import indicators as ind
from . import rule_text as rt
from .watchlist import months_back

START_CASH = 10_000.00
SMA_FAST, SMA_SLOW = ind.BOLLINGER_PERIOD, ind.SMA_OVERLAY       # both drawn on the chart
HOLDOUT_SHARE = 0.25          # the last part of every history, sealed until a rule is locked
MIN_DAYS = 252                # closes after the first one: about a year of trading days
UNIT = 1e-6                   # the smallest part of a unit bought
# (key, label, years before the holdout); None is every close the rule can use.
PERIODS = (("3y", "3 years", 3), ("5y", "5 years", 5), ("all", "All of it", None))
DEFAULT_PERIOD = "all"

ENTER, LEAVE = 1, -1

# Why a position was closed.
RULE_EXIT = "Rule says leave"
STOP = "Stop"
STOP_GAP = "Stop, gapped open"
DRAWDOWN = "Drawdown limit"
END = "End of the test"

# What was decided at a close.
BUY, SELL = "buy at the next open", "sell at the next open"
REFUSED = "entry refused: daily loss limit"
STOPPED = "test stopped: drawdown limit"


@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    enter: str
    leave: str
    names: tuple[str, ...]        # the two numbers the rule compares (two a condition)
    logic: rt.Logic | None = None  # the conditions of a rule written as a sentence


RULES = {r.key: r for r in (
    Rule("sma", f"Close above its {SMA_SLOW}-day SMA",
         f"the close is above the {SMA_SLOW}-day SMA", f"it is at or below the {SMA_SLOW}-day SMA",
         ("Close", f"SMA {SMA_SLOW}")),
    Rule("cross", f"{SMA_FAST}-day SMA above the {SMA_SLOW}-day SMA",
         f"the {SMA_FAST}-day SMA is above the {SMA_SLOW}-day SMA",
         f"it is at or below the {SMA_SLOW}-day SMA", (f"SMA {SMA_FAST}", f"SMA {SMA_SLOW}")),
    Rule("rsi", f"RSI({ind.RSI_PERIOD}) below one level, until above another",
         "the RSI is below the lower level", "the RSI is above the upper level",
         ("RSI", "RSI level")),
    Rule("macd", "MACD above its signal line",
         "the MACD line is above its signal line", "it is at or below its signal line",
         ("MACD", "Signal")),
)}
DEFAULT_RULE = "sma"

# The same four as sentences, {low} and {high} being the RSI levels.
AS_SENTENCES = {
    "sma": f"buy when the close is above the {SMA_SLOW}-day average, "
           f"sell when it is at or below the {SMA_SLOW}-day average",
    "cross": f"buy when the {SMA_FAST}-day average is above the {SMA_SLOW}-day average, "
             f"sell when it is at or below the {SMA_SLOW}-day average",
    "rsi": "buy when RSI is below {low:g}, sell when RSI is above {high:g}",
    "macd": "buy when MACD is above its signal, sell when it is at or below its signal",
}


def written(logic: rt.Logic) -> Rule:
    """A rule read from a sentence. Its key is the sentence in its fixed form,
    so the rule log names it in words and the grammar can read it back."""
    def name(x) -> str:
        return rt.term_text(x).removeprefix("the ") if isinstance(x, rt.Term) else "level"
    text = rt.sentence(logic)
    return Rule(text, text.rstrip("."), rt.part_text(logic.buy), rt.part_text(logic.sell),
                tuple(name(x) for c in logic.buy.conds for x in (c.left, c.right)), logic)


def rule_of(rule: str | Rule) -> Rule:
    """A fixed rule's key, or a Rule as it is."""
    return rule if isinstance(rule, Rule) else RULES[rule]


@dataclass(frozen=True)
class Settings:
    """What the reader may change, as percentages where the name says so."""
    cost_bps: float = 10.0            # per side, of the value traded
    stop_atr: float = 2.0             # the stop's distance in ATRs
    risk_pct: float = 1.0             # % of equity lost when a stop fills at its price
    daily_loss_pct: float = 2.0       # % of the previous close's equity
    drawdown_pct: float = 20.0        # % under the highest closing equity
    rsi_low: float = float(ind.RSI_OVERSOLD)
    rsi_high: float = float(ind.RSI_OVERBOUGHT)

    def problems(self) -> list[str]:
        """Why these settings cannot be run, one sentence each."""
        out = []
        for f in fields(self):
            v = getattr(self, f.name)
            label, lo, hi, unit = BOUNDS[f.name]
            if (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    or not lo <= v <= hi):
                out.append(f"{label} must be a number from {lo:g} to {hi:g}{unit}.")
        return out


# Name, lowest, highest and unit of each setting.
BOUNDS = {
    "cost_bps": ("Cost per side", 0, 200, " basis points"),
    "stop_atr": ("Stop distance", 0.5, 10, " ATRs"),
    "risk_pct": ("Risk per trade", 0.1, 10, "% of equity"),
    "daily_loss_pct": ("Daily loss limit", 0.1, 50, "% of equity"),
    "drawdown_pct": ("Drawdown limit", 1, 90, "% of equity"),
    "rsi_low": ("Lower RSI level", 1, 50, ""),
    "rsi_high": ("Upper RSI level", 50, 99, ""),
}


@dataclass(frozen=True)
class Bar:
    date: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Signals:
    """What the rule and the ATR read at every close."""
    says: list[int | None]                     # ENTER, LEAVE, 0 (neither), None (not defined yet)
    readings: list[tuple[float, ...] | None]   # the numbers compared, two a condition to enter
    atr: ind.Series

    def first_ready(self) -> int | None:
        return next((i for i, (s, a) in enumerate(zip(self.says, self.atr))
                     if s is not None and a is not None), None)


@dataclass
class Trade:
    """One round trip. Cash amounts are whole cents."""
    number: int
    signal_date: date
    reading: tuple[float, ...]
    signal_close: float
    signal_equity: float
    atr: float
    fill_date: date
    fill_price: float
    units: float
    capped: bool                       # held to the cash available, below the risk size
    stop: float
    entry_value: float
    entry_cost: float
    dividends: float = 0.0
    exit_decided: date | None = None   # the close that decided it; None for a stop
    exit_date: date | None = None
    exit_price: float | None = None
    exit_value: float = 0.0
    exit_cost: float = 0.0
    reason: str = ""

    @property
    def cost(self) -> float:
        return round(self.entry_cost + self.exit_cost, 2)

    @property
    def profit(self) -> float:
        return round(self.exit_value - self.entry_value - self.cost + self.dividends, 2)


@dataclass(frozen=True)
class Day:
    """One close of the test."""
    date: date
    cash: float
    units: float
    equity: float
    drawdown: float                    # 0 or below, against the highest closing equity
    hold_equity: float
    hold_drawdown: float
    decision: str = ""


@dataclass
class Result:
    symbol: str
    rule: Rule
    settings: Settings
    period: str
    days: list[Day] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    refused: list[date] = field(default_factory=list)       # entries the daily loss limit refused
    stopped: date | None = None                             # the close that hit the drawdown limit
    hold_cost: float = 0.0
    problem: str | None = None                              # why there is no result

    @property
    def start(self) -> float:
        return self.days[0].equity

    @property
    def final(self) -> float:
        return self.days[-1].equity

    @property
    def hold_final(self) -> float:
        return self.days[-1].hold_equity

    @property
    def total_return(self) -> float:
        return self.final / self.start - 1

    @property
    def hold_return(self) -> float:
        return self.hold_final / self.start - 1

    def _worst(self, name: str) -> Day:
        return min(self.days, key=lambda d: (getattr(d, name), d.date))

    @property
    def worst(self) -> Day:
        return self._worst("drawdown")

    @property
    def hold_worst(self) -> Day:
        return self._worst("hold_drawdown")

    @property
    def costs(self) -> float:
        return round(sum(t.cost for t in self.trades), 2)

    @property
    def dividends(self) -> float:
        return round(sum(t.dividends for t in self.trades), 2)

    @property
    def profit(self) -> float:
        return round(sum(t.profit for t in self.trades), 2)

    @property
    def price_change(self) -> float:
        """What the trades made on price alone, before costs and dividends."""
        return round(sum(t.exit_value - t.entry_value for t in self.trades), 2)

    @property
    def closes_held(self) -> int:
        """Closes at which a position was held (sold at the last one: not held)."""
        return sum(d.units > 0 for d in self.days)

    @property
    def invested(self) -> float:
        """The average share of equity in the position over the test's closes."""
        return statistics.fmean((d.equity - d.cash) / d.equity for d in self.days)

    @property
    def gap(self) -> float:
        """Ledger against curve: 0 when every cent of the change in equity is
        a trade's price change, dividend or cost."""
        return round(self.price_change + self.dividends - self.costs
                     - (self.final - self.start), 2)


# ------------------------------------------------------------------ the rules

def signals(bars: Sequence[Bar], rule: Rule, s: Settings) -> Signals:
    """The rule and the ATR(14) at every close, each from that close and
    earlier prices only."""
    closes = [b.close for b in bars]
    if rule.logic is not None:
        return _written_signals(bars, closes, rule.logic)
    if rule.key == "sma":
        a, b = closes, ind.sma(closes, SMA_SLOW)
    elif rule.key == "cross":
        a, b = ind.sma(closes, SMA_FAST), ind.sma(closes, SMA_SLOW)
    elif rule.key == "macd":
        m = ind.macd(closes)
        a, b = m.macd, m.signal
    else:
        a, b = ind.rsi(closes), None
    says: list[int | None] = []
    readings: list[tuple[float, float] | None] = []
    for i in range(len(bars)):
        x = a[i]
        y = s.rsi_low if b is None else b[i]
        if x is None or y is None:
            says.append(None)
            readings.append(None)
            continue
        readings.append((x, y))
        if b is None:
            says.append(ENTER if x < s.rsi_low else LEAVE if x > s.rsi_high else 0)
        else:
            says.append(ENTER if x > y else LEAVE)
    return Signals(says, readings, ind.atr([b.high for b in bars], [b.low for b in bars], closes))


def _written_signals(bars: Sequence[Bar], closes: list[float], logic: rt.Logic) -> Signals:
    """LEAVE where the sell part holds, else ENTER where the buy part does."""
    highs, lows = [b.high for b in bars], [b.low for b in bars]
    of = rt.series(closes, highs, lows)
    says: list[int | None] = []
    readings: list[tuple[float, ...] | None] = []
    for i in range(len(bars)):
        buy, sell = rt.part_holds(logic.buy, of, i), rt.part_holds(logic.sell, of, i)
        if buy is None or sell is None:
            says.append(None)
            readings.append(None)
            continue
        says.append(LEAVE if sell else ENTER if buy else 0)
        readings.append(tuple(x for c in logic.buy.conds for x in rt.pair(c, of, i)))
    return Signals(says, readings, ind.atr(highs, lows, closes))


# ------------------------------------------------------------------ the simulation

def cents(x: float) -> float:
    """An amount of 0 or more to the cent, half a cent up. The 1e-6 keeps an
    exact half, which binary floats store a hair under or over, always up."""
    return math.floor(x * 100 + 0.5 + 1e-6) / 100


def cut(units: float) -> float:
    """Units cut (never rounded up) to six decimals."""
    return math.floor(units / UNIT + 1e-6) / 1e6


def cost_of(value: float, bps: float) -> float:
    return cents(value * bps / 10_000)


def affordable(cash: float, price: float, bps: float) -> float:
    """The most units, cut to six decimals, whose value and cost fit in `cash`."""
    units = cut(cash / (price * (1 + bps / 10_000)))
    value = cents(units * price)
    if value + cost_of(value, bps) > cash + 1e-9:       # both rounded up: at most a cent over
        units = cut((cash - 0.01) / (price * (1 + bps / 10_000)))
    return max(units, 0.0)


def hold_curve(bars: Sequence[Bar], dividends: Mapping[date, float], start: int,
               bps: float, cash: float) -> tuple[list[float], float]:
    """Buy and hold's equity at every close from bars[start], and what it paid
    in costs. Bought at the first open, dividends reinvested at the ex-date
    close, sold at the last close."""
    units = affordable(cash, bars[start + 1].open, bps)
    value = cents(units * bars[start + 1].open)
    cost = cost_of(value, bps)
    left = cents(cash - value - cost)
    out = [cash]
    for i in range(start + 1, len(bars)):
        # Bought on the first day's open, so a dividend going ex that day is
        # the seller's.
        d = dividends.get(bars[i].date, 0.0) if i > start + 1 else 0.0
        units *= 1 + d / bars[i].close
        out.append(cents(left + units * bars[i].close))
    last = cost_of(cents(units * bars[-1].close), bps)
    out[-1] = cents(out[-1] - last)
    return out, cents(cost + last)


def simulate(bars: Sequence[Bar], dividends: Mapping[date, float], sig: Signals, s: Settings,
             start: int, cash: float = START_CASH) -> Result:
    """Run the rule from the close of bars[start] to the last bar. The module's
    docstring gives the order of a day."""
    result = Result("", RULES[DEFAULT_RULE], s, "")
    hold, result.hold_cost = hold_curve(bars, dividends, start, s.cost_bps, cash)
    units, trade, order = 0.0, None, None          # order: what the last close decided
    order_at, order_reason = start, ""
    peak = hold_peak = equity = cash

    def sell(i: int, price: float, reason: str, decided: date | None) -> None:
        nonlocal cash, units, trade
        trade.exit_date, trade.exit_price = bars[i].date, price
        trade.exit_value = cents(units * price)
        trade.exit_cost = cost_of(trade.exit_value, s.cost_bps)
        trade.reason, trade.exit_decided = reason, decided
        cash = cents(cash + trade.exit_value - trade.exit_cost)
        units, trade = 0.0, None

    def buy(i: int, j: int) -> None:
        """Fill at bars[i]'s open the entry decided at the close of bars[j]."""
        nonlocal cash, units, trade
        price, distance = bars[i].open, s.stop_atr * sig.atr[j]
        room = affordable(cash, price, s.cost_bps)
        want = cut(s.risk_pct / 100 * equity / distance)
        units = min(want, room)
        if units <= 0:
            return
        value = cents(units * price)
        trade = Trade(len(result.trades) + 1, bars[j].date, sig.readings[j], bars[j].close, equity,
                      sig.atr[j], bars[i].date, price, units, want > room, price - distance,
                      value, cost_of(value, s.cost_bps))
        cash = cents(cash - value - trade.entry_cost)
        result.trades.append(trade)

    for i in range(start, len(bars)):
        bar, last = bars[i], i == len(bars) - 1
        previous = equity
        if i > start:
            if units:
                paid = cents(units * dividends.get(bar.date, 0.0))
                trade.dividends = cents(trade.dividends + paid)
                cash = cents(cash + paid)
            if order == SELL:
                sell(i, bar.open, order_reason, bars[order_at].date)
            elif order == BUY:
                buy(i, order_at)
            if units and bar.open <= trade.stop:
                sell(i, bar.open, STOP_GAP, None)
            elif units and bar.low <= trade.stop:
                sell(i, trade.stop, STOP, None)
            if units and last:
                sell(i, bar.close, END, None)
        order, decision = None, ""
        equity = cents(cash + units * bar.close)
        peak = max(peak, equity)
        hold_now = hold[i - start]
        hold_peak = max(hold_peak, hold_now)
        if not last and result.stopped is None:
            if equity <= peak * (1 - s.drawdown_pct / 100):
                result.stopped, decision = bar.date, STOPPED
                if units:
                    order, order_reason = SELL, DRAWDOWN
            elif units and sig.says[i] == LEAVE:
                order, order_reason, decision = SELL, RULE_EXIT, SELL
            # An ATR of 0 (a price that never moved) gives no distance to size by.
            elif not units and sig.says[i] == ENTER and sig.atr[i] > 0:
                if equity <= previous * (1 - s.daily_loss_pct / 100):
                    result.refused.append(bar.date)
                    decision = REFUSED
                else:
                    order, decision = BUY, BUY
            order_at = i
        result.days.append(Day(bar.date, cash, units, equity, equity / peak - 1,
                               hold_now, hold_now / hold_peak - 1, decision))
    return result


# ------------------------------------------------------------------ one symbol from the warehouse

def open_closes(n: int) -> int:
    """How many of a history's n closes come before its holdout."""
    return math.floor(n * (1 - HOLDOUT_SHARE))


def load(con, symbol: str) -> tuple[list[Bar], dict[date, float]]:
    """The daily prices before the holdout, oldest first, and the cash per
    share going ex on each date up to the last of them. Of the sealed rows
    only the dates are read, to find where the holdout starts; no sealed price or
    dividend is."""
    days = [d for d, in con.execute("SELECT date FROM raw.prices WHERE symbol = ? ORDER BY date",
                                    [symbol]).fetchall()]
    n = open_closes(len(days))
    return _read(con, symbol, days[n - 1]) if n else ([], {})


def load_all(con, symbol: str) -> tuple[list[Bar], dict[date, float]]:
    """The same with the holdout. Only for holdout.py, which records it first."""
    return _read(con, symbol, None)


def _read(con, symbol: str, last: date | None) -> tuple[list[Bar], dict[date, float]]:
    """The prices up to the close of `last` (every one when None) and their
    dividends, a special and a regular dividend of one day added."""
    bars = [Bar(*r) for r in con.execute(
        "SELECT date, open, high, low, close FROM raw.prices WHERE symbol = ? AND date <= ? ORDER BY date",
        [symbol, last or date.max]).fetchall()]
    if not bars:
        return [], {}
    return bars, dict(con.execute(
        "SELECT ex_date, sum(amount) FROM raw.dividends WHERE symbol = ? AND ex_date <= ? "
        "GROUP BY ex_date", [symbol, bars[-1].date]).fetchall())


def first_close(bars: Sequence[Bar], sig: Signals, symbol: str, period: str
                ) -> tuple[int | None, str | None]:
    """(index of the test's first close, None), or (None, why there is no test)."""
    if period not in {k for k, _, _ in PERIODS}:
        raise ValueError(f"unknown period {period!r}")
    if not bars:
        return None, f"No stored price for {symbol or 'this company'}, so there is nothing to test."
    years = next(y for k, _, y in PERIODS if k == period)
    have = (f"{symbol} has {len(bars):,} closes before its holdout, {bars[0].date} to "
            f"{bars[-1].date}")
    ready = sig.first_ready()
    if ready is None or len(bars) - 1 - ready < MIN_DAYS:
        return None, (f"Not enough history: {have}. A test needs the rule's indicators and the "
                      f"ATR to be defined and then at least {MIN_DAYS} more closes.")
    if years is None:
        return ready, None
    begin = months_back(bars[-1].date, 12 * years)
    at = max((i for i, b in enumerate(bars) if b.date <= begin), default=None)
    if at is None or at < ready:
        return None, (f"Not enough history: {have}, and the rule's indicators are first defined on "
                      f"{bars[ready].date}. A test of the {years} years before the holdout starts "
                      f"on {begin}.")
    return at, None


def run_bars(bars: Sequence[Bar], dividends: Mapping[date, float], symbol: str,
             rule: str | Rule = DEFAULT_RULE, settings: Settings = Settings(),
             period: str = DEFAULT_PERIOD) -> Result:
    chosen = rule_of(rule)
    problems = settings.problems()
    if problems:
        return Result(symbol, chosen, settings, period, problem=" ".join(problems))
    sig = signals(bars, chosen, settings)
    start, why = first_close(bars, sig, symbol, period)
    if why:
        return Result(symbol, chosen, settings, period, problem=why)
    r = simulate(bars, dividends, sig, settings, start)
    r.symbol, r.rule, r.period = symbol, chosen, period
    return r


def run(con, symbol: str, rule: str | Rule = DEFAULT_RULE, settings: Settings = Settings(),
        period: str = DEFAULT_PERIOD) -> Result:
    """Test one rule on one stored symbol, before its holdout; `problem` says
    why there is no result."""
    return run_bars(*load(con, symbol), symbol, rule, settings, period)


# ------------------------------------------------------------------ every symbol and rule

def every_symbol(con) -> dict:
    """The default settings on every stored symbol and rule, before the
    holdout: whether each ledger adds up, and how the rule ended against buy
    and hold."""
    from .queries import symbols
    out: dict = {"start_cash": START_CASH, "settings": vars(Settings()), "period": DEFAULT_PERIOD,
                 "runs": 0, "ledgers_that_add_up": 0, "trades": 0, "not_tested": [], "rules": {}}
    names = symbols(con)
    data = {s: load(con, s) for s, _ in names}
    for key, rule in RULES.items():
        got = [run_bars(*data[s], s, key) for s, _ in names]
        done = [r for r in got if r.problem is None]
        out["not_tested"] += [f"{r.symbol} {key}: {r.problem}" for r in got if r.problem]
        out["runs"] += len(done)
        out["ledgers_that_add_up"] += sum(r.gap == 0 for r in done)
        out["trades"] += sum(len(r.trades) for r in done)
        out["rules"][key] = {
            "label": rule.label, "symbols": len(done),
            "ended_above_buy_and_hold": sum(r.final > r.hold_final for r in done),
            "ended_above_start": sum(r.final > r.start for r in done),
            "median_return": statistics.median(r.total_return for r in done),
            "median_hold_return": statistics.median(r.hold_return for r in done),
            "median_worst_drawdown": statistics.median(r.worst.drawdown for r in done),
            "median_hold_worst_drawdown": statistics.median(r.hold_worst.hold_drawdown for r in done),
            "median_costs": statistics.median(r.costs for r in done),
            "stopped_by_drawdown_limit": sum(r.stopped is not None for r in done),
            "entries_refused_by_daily_limit": sum(len(r.refused) for r in done),
            "trades": sum(len(r.trades) for r in done)}
    return out


def report(r: dict) -> str:
    lines = [f"{r['ledgers_that_add_up']} of {r['runs']} ledgers add up to the change in equity "
             f"({r['trades']:,} trades); {len(r['not_tested'])} not tested"]
    for v in r["rules"].values():
        lines.append(
            f"  {v['label']}: ended above buy and hold on {v['ended_above_buy_and_hold']} of "
            f"{v['symbols']}; median return {v['median_return']:.1%} against "
            f"{v['median_hold_return']:.1%}, median worst drawdown {v['median_worst_drawdown']:.1%} "
            f"against {v['median_hold_worst_drawdown']:.1%}, stopped by the drawdown limit "
            f"{v['stopped_by_drawdown_limit']}, entries refused {v['entries_refused_by_daily_limit']}")
    return "\n".join(lines)


def ledger_text(r: Result) -> str:
    if r.problem:
        return r.problem
    lines = [f"{r.symbol}, {r.rule.label}, {r.days[0].date} to {r.days[-1].date}"]
    for t in r.trades:
        lines.append(f"{t.number:>4}  signal {t.signal_date}  buy {t.fill_date} {t.units:.6f} at "
                     f"{t.fill_price:.4f}  sell {t.exit_date} at {t.exit_price:.4f}  dividends "
                     f"{t.dividends:.2f}  cost {t.cost:.2f}  {t.reason}  {t.profit:+.2f}")
    lines.append(f"price change {r.price_change:.2f} + dividends {r.dividends:.2f} - costs "
                 f"{r.costs:.2f} = {r.profit:.2f}; equity {r.start:.2f} to {r.final:.2f}; buy and "
                 f"hold {r.hold_final:.2f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Test an indicator rule on the stored prices")
    ap.add_argument("--symbol", help="print the ledger of this symbol (default: summarise all)")
    ap.add_argument("--rule", choices=list(RULES), default=DEFAULT_RULE)
    ap.add_argument("--period", choices=[k for k, _, _ in PERIODS], default=DEFAULT_PERIOD)
    ap.add_argument("--out", type=Path, help="write the summary of every symbol and rule here")
    args = ap.parse_args(argv)
    from . import runinfo
    from .evaluation import EVAL_TODAY
    from .warehouse import build
    raw = list(sys.argv[1:] if argv is None else argv)
    started = runinfo.record(" ".join(["python -m equity_desk.rules_backtest", *raw]))
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    if args.symbol:
        print(ledger_text(run(con, args.symbol, args.rule, period=args.period)))
        return
    r = {"run": started, **every_symbol(con)}
    print(report(r))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(r, indent=2, default=str) + "\n")
    if r["ledgers_that_add_up"] != r["runs"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
