"""The range of one-year results a tested rule could have had: a Monte Carlo on
the days before the holdout (rules_backtest.py).

The rule test shows the one history that happened. Here 10,000 other years are
put together from pieces of it, and the rule's own daily results are replayed on
each.

  source   the daily changes of the rule's equity and of buy and hold's, over
           the closes of the rule test: after costs, with dividends, stops and
           the daily loss limit. The rule is run once more for this without its
           drawdown limit, or every day after the limit would be a day in cash
           and the limit would count twice.
  blocks   a year is built from blocks of `block` consecutive days, each
           starting on a day drawn at random (every start at which a whole block
           fits is equally likely, and a day may be drawn again). The last block
           is cut where the year is full: 252 days, or 365 for crypto (risk.py).
           Inside a block the days keep their order, so a calm or a rough
           stretch stays together; blocks of one day would mix them evenly
           ("moving block bootstrap", Kuensch 1989). The rule and buy and hold
           get the same days on every path.
  path     $10,000 x (1 + change of day 1) x (1 + change of day 2) x ...
  limit    a close at or below the drawdown limit under the path's highest close
           (the starting $10,000 included) stops the rule: that day counts, and
           the rest of the year is in cash. Buy and hold has no limit, as in
           the rule test; how many of its paths fell that far is counted, and
           they go on.

Every path's end is rounded to the cent, and a path loses money when it ends
below $10,000.00. Percentiles are numpy's default: with n sorted results, the
p-th lies at position (n - 1) x p / 100, between two results in proportion.

What this leaves out. The result is a statement about the past days of one
symbol, and only holds for a year made of such days: no day worse than the
worst of them can be drawn. The days in the first and last block of the history are
drawn less often than the others. A block may begin with the rule in the
middle of a trade, as it was on that day. The rule test sells at the open after
the limit is hit; a path stops at the close itself.

Not available. Without a result of the rule test, with fewer daily changes
than a year has days, or with fewer than MIN_TRADES trades, `run` gives the
reason and no range. The sealed prices are never read: everything comes
through rules_backtest.load.

Run:  python -m equity_desk.outcomes --symbol KO --rule sma
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

import numpy as np

from . import rules_backtest as rb
from .risk import periods_per_year

PATHS = 10_000
SEED = 202
BLOCK_DAYS = 21               # about a month of trading days
BLOCK_BOUNDS = (1, 126)
MIN_TRADES = 10
PERCENTILES = (5, 25, 50, 75, 95)
NO_LIMIT = 100.0              # a drawdown of 100% needs an equity of zero
# Products of daily changes miss an exact limit by a hair in binary floats.
HAIR = 1e-12


@dataclass(frozen=True)
class Paths:
    """Many one-year paths of one equity curve, one entry per path."""
    final: np.ndarray             # dollars, to the cent
    worst: np.ndarray             # the worst drawdown, 0 or below
    hit: np.ndarray               # the day (from 1) of the first close at the limit; 0 if none

    @property
    def returns(self) -> np.ndarray:
        return self.final / rb.START_CASH - 1

    @property
    def losing(self) -> float:
        """The share of paths that end below the start."""
        return float((self.final < rb.START_CASH).mean())

    @property
    def reached(self) -> float:
        """The share of paths with a close at the limit."""
        return float((self.hit > 0).mean())

    def dollars(self) -> list[float]:
        return [float(x) for x in np.percentile(self.final, PERCENTILES)]

    def drawdowns(self) -> list[float]:
        """Percentiles of the worst drawdown, the deepest first."""
        return [float(x) for x in np.percentile(self.worst, PERCENTILES)]


@dataclass(frozen=True)
class Outcomes:
    symbol: str
    rule: rb.Rule
    settings: rb.Settings
    block: int
    problem: str | None = None    # why there is no range
    year: int = 0                 # days in a path
    first: date | None = None     # of the daily changes drawn from
    last: date | None = None
    days: int = 0
    trades: int = 0               # the rule's, without its drawdown limit
    ruled: Paths | None = None
    held: Paths | None = None


# ------------------------------------------------------------------ the paths

def draw(days: int, block: int, year: int, paths: int = PATHS, seed: int = SEED) -> np.ndarray:
    """Which day (0 to days - 1) each path has on each day of its year: one row
    per path."""
    blocks = math.ceil(year / block)
    starts = np.random.default_rng(seed).integers(0, days - block + 1, (paths, blocks))
    return (starts[:, :, None] + np.arange(block)).reshape(paths, -1)[:, :year]


def replay(changes: np.ndarray, limit_pct: float, stops: bool = True) -> Paths:
    """Follow the daily changes of every path (one row each). With `stops`, a
    path is in cash after the close at which its drawdown reaches the limit;
    without, the limit is only noted."""
    growth = np.cumprod(1 + changes, axis=1)
    peak = np.maximum(np.maximum.accumulate(growth, axis=1), 1.0)
    at_limit = growth <= peak * (1 - limit_pct / 100) + HAIR
    hit = np.where(at_limit.any(axis=1), at_limit.argmax(axis=1) + 1, 0)
    drawdown = growth / peak - 1
    rows = np.arange(len(growth))
    last = np.where((hit > 0) & stops, hit, growth.shape[1]) - 1
    # Before the limit no close is as deep as the one that reaches it.
    worst = np.where((hit > 0) & stops, drawdown[rows, last], drawdown.min(axis=1))
    return Paths(np.floor(rb.START_CASH * growth[rows, last] * 100 + 0.5 + 1e-6) / 100, worst, hit)


# ------------------------------------------------------------------ one rule on one symbol

def daily_changes(equity: Sequence[float]) -> np.ndarray:
    e = np.asarray(equity, dtype=float)
    return e[1:] / e[:-1] - 1


def problems(block) -> str | None:
    lo, hi = BLOCK_BOUNDS
    if isinstance(block, bool) or not isinstance(block, (int, float)) or block != block \
            or not lo <= block <= hi or block != int(block):
        return f"Block length must be a whole number from {lo} to {hi} days."
    return None


def run_bars(bars: Sequence[rb.Bar], dividends: Mapping[date, float], symbol: str, a_year: int,
             rule: str = rb.DEFAULT_RULE, settings: rb.Settings = rb.Settings(),
             period: str = rb.DEFAULT_PERIOD, block: int = BLOCK_DAYS, paths: int = PATHS,
             seed: int = SEED) -> Outcomes:
    chosen = rb.RULES[rule]

    def none(why: str) -> Outcomes:
        return Outcomes(symbol, chosen, settings, block, why)
    why = " ".join(filter(None, [*settings.problems(), problems(block)]))
    if why:
        return none(why)
    sig = rb.signals(bars, chosen, settings)
    start, why = rb.first_close(bars, sig, symbol, period)
    if why:
        return none(why)
    days = len(bars) - 1 - start
    if days < a_year:
        return none(f"Not enough history for a range of years: the rule test has {days:,} daily "
                    f"changes of {symbol} before its holdout, and a year has {a_year:,}.")
    r = rb.simulate(bars, dividends, sig, replace(settings, drawdown_pct=NO_LIMIT), start)
    if len(r.trades) < MIN_TRADES:
        n = len(r.trades)
        return none(f"Too few trades for a range of years: '{chosen.label}' made {n} "
                    f"trade{'' if n == 1 else 's'} on {symbol} in this period, and at least "
                    f"{MIN_TRADES} are needed.")
    order = draw(days, int(block), a_year, paths, seed)
    limit = settings.drawdown_pct
    return Outcomes(
        symbol, chosen, settings, int(block), None, a_year, r.days[1].date, r.days[-1].date, days,
        len(r.trades), replay(daily_changes([d.equity for d in r.days])[order], limit),
        replay(daily_changes([d.hold_equity for d in r.days])[order], limit, stops=False))


def run(con, symbol: str, rule: str = rb.DEFAULT_RULE, settings: rb.Settings = rb.Settings(),
        period: str = rb.DEFAULT_PERIOD, block: int = BLOCK_DAYS) -> Outcomes:
    """The range for one rule on one stored symbol, from before its holdout."""
    row = con.execute("SELECT any_value(asset_class) FROM raw.prices WHERE symbol = ?",
                      [symbol]).fetchone()
    return run_bars(*rb.load(con, symbol), symbol, periods_per_year(row[0]), rule, settings, period,
                    block)


def report(o: Outcomes) -> str:
    if o.problem:
        return o.problem
    lines = [f"{o.symbol}, {o.rule.label}: {len(o.ruled.final):,} years of {o.year} days in blocks of "
             f"{o.block}, from {o.days:,} daily changes, {o.first} to {o.last}",
             "percentile " + "".join(f"{p:>12}" for p in PERCENTILES)]
    for name, p in (("rule", o.ruled), ("hold", o.held)):
        lines.append(f"{name} end   " + "".join(f"{x:>12,.2f}" for x in p.dollars()))
        lines.append(f"{name} worst " + "".join(f"{x:>12.1%}" for x in p.drawdowns()))
        lines.append(f"{name}: {p.losing:.1%} lose money, {p.reached:.1%} reach the "
                     f"{o.settings.drawdown_pct:g}% limit")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="The range of one-year results of a tested rule")
    ap.add_argument("--symbol", default="KO")
    ap.add_argument("--rule", choices=list(rb.RULES), default=rb.DEFAULT_RULE)
    ap.add_argument("--period", choices=[k for k, _, _ in rb.PERIODS], default=rb.DEFAULT_PERIOD)
    ap.add_argument("--block", type=int, default=BLOCK_DAYS)
    ap.add_argument("--drawdown", type=float, default=rb.Settings().drawdown_pct)
    args = ap.parse_args(argv)
    from . import config
    from .evaluation import EVAL_TODAY
    from .warehouse import build
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    print(report(run(con, args.symbol, args.rule, rb.Settings(drawdown_pct=args.drawdown), args.period,
                     args.block)))


if __name__ == "__main__":
    main()
