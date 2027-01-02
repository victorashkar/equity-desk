"""Could a rule's result be luck? The chance test beside the rule test
(rules_backtest.py).

1,000 random rules. A random rule is the tested rule with its timing taken
away: the rule's own signals are cut into the spells in which it says "in" and
the spells in which it says "out", the "in" spells are put in a random order,
so are the "out" spells, the two are laid alternately, and the whole series is
turned by a random number of days. A random rule therefore says "in" at about as
many closes as the rule, and knows nothing about the price. Each one runs
through the same simulation, with the same costs, stops, sizes and limits.
Stops hit a random rule more or less often than the rule, so the number of
spells is moved until the middle random rule makes about as many trades
(`matched_signals`); the trades and closes held of both are reported. The draws
come from a fixed seed.

Sharpe ratio. The mean of the daily returns on equity over their standard
deviation (n - 1), with nothing taken off for a risk-free rate, because cash
earns nothing in the simulation. Printed a year: x sqrt(252), or x sqrt(365)
for crypto (risk.py). A random rule that never traded counts as 0.

p-value: (1 + draws with a Sharpe ratio at or above the rule's) / 1,001. The
rule counts as one of the draws, so it is never 0.

1,000 shuffled histories. Random rules alone are not a fair test of every rule.
A rule that leaves after a rise, as the RSI one does, closes many small gains
and few large losses, and on prices with no pattern at all its Sharpe ratio lands
in the top 5% of the random rules about three times as often as it should; a
rule that leaves after a fall lands there almost never (`null_rates`, reported by
the benchmark). So the same rule is also run on the same days in a random
order: each day keeps its own gap, high, low, close and dividend, measured from
the close before, and the closes before the test stay where they are. Holding
throughout ends at the same price on every one of them. If the order of the
days carries nothing the rule can use, the real order is one more draw, and
the p-value is right for any rule. Shuffling also breaks up calm and rough
spells, which real prices have. The test's p is the larger of the two.

Deflated Sharpe ratio (Bailey and Lopez de Prado, "The Deflated Sharpe Ratio",
Journal of Portfolio Management 40(5), 2014), on daily figures:

  SR0 = sqrt(V) x ((1 - g) x z(1 - 1/N) + g x z(1 - 1/(N x e)))
  DSR = Z((SR - SR0) x sqrt(T - 1) / sqrt(1 - skew x SR + (kurtosis - 1) / 4 x SR^2))

N settings tried, V the variance (n - 1) of their Sharpe ratios, T returns, g
Euler's constant, Z the normal distribution and z its inverse, kurtosis 3 for
a normal distribution. SR0 is the best Sharpe ratio N settings with no skill
would be expected to show. With N = 1, SR0 is 0 and the DSR is the
probabilistic Sharpe ratio against zero.

The two ask different things. The random rules answer "was the timing better
than chance", since they hold the same share of a market that may itself have
risen. The deflated ratio answers "is the Sharpe ratio above zero after the
number of settings tried". A result is told apart from chance only when both
say so (p at most 5%, DSR at least 95%), and again at twice the cost.

Run:  python -m equity_desk.chance                             (every symbol and rule)
      python -m equity_desk.chance --out results/chance.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from multiprocessing import get_context
from pathlib import Path
from statistics import NormalDist

import numpy as np

from . import indicators as ind
from . import rule_text as rt
from . import rules_backtest as rb

RANDOM_RULES = 1_000
SEED = 188
LEVEL = 0.05                  # the test's level; the deflated ratio must reach 1 - LEVEL
FEW_TRADES = 30               # below this many trades the card warns
STRESS = 2                    # the cost of the second run, as a multiple of the first
MATCH_BATCH, MATCH_STEPS = 200, 5      # how the random rules' trades are matched
EULER_GAMMA = 0.5772156649015329
_NORMAL = NormalDist()


# ------------------------------------------------------------------ the Sharpe ratios

@dataclass(frozen=True)
class Moments:
    """What the deflated Sharpe ratio needs from a series of daily returns."""
    sharpe: float                 # a day
    n: int                        # returns
    skew: float
    kurtosis: float               # 3 for a normal distribution


def moments(equity: Sequence[float]) -> Moments | None:
    """Of the daily returns of an equity curve; None when they never vary."""
    e = np.asarray(equity, dtype=float)
    r = e[1:] / e[:-1] - 1
    d = r - r.mean() if len(r) else r
    m2 = float((d ** 2).mean()) if len(r) > 1 else 0.0
    if m2 == 0:
        return None
    return Moments(float(r.mean() / r.std(ddof=1)), len(r), float((d ** 3).mean()) / m2 ** 1.5,
                   float((d ** 4).mean()) / m2 ** 2)


def expected_best(trials: int, variance: float) -> float:
    """SR0: the highest Sharpe ratio expected of `trials` settings without
    skill whose Sharpe ratios have this variance. 0 for a single one."""
    if trials < 1:
        raise ValueError("at least one setting was tried")
    if trials == 1:
        return 0.0
    z = _NORMAL.inv_cdf
    return math.sqrt(variance) * ((1 - EULER_GAMMA) * z(1 - 1 / trials)
                                  + EULER_GAMMA * z(1 - 1 / (trials * math.e)))


def probabilistic_sharpe(m: Moments, benchmark: float = 0.0) -> float:
    """The probability that the true Sharpe ratio is above `benchmark` (a day)."""
    spread = 1 - m.skew * m.sharpe + (m.kurtosis - 1) / 4 * m.sharpe ** 2
    return _NORMAL.cdf((m.sharpe - benchmark) * math.sqrt(m.n - 1) / math.sqrt(spread))


def deflated_sharpe(m: Moments, trials: int, variance: float) -> float:
    return probabilistic_sharpe(m, expected_best(trials, variance))


# ------------------------------------------------------------------ many runs at once

@dataclass(frozen=True)
class Prices:
    """One row per close; each a number, or one value per run where the runs
    have prices of their own (the shuffled histories)."""
    open: Sequence
    high: Sequence
    low: Sequence
    close: Sequence
    paid: Sequence                # cash per share going ex on the day

    @classmethod
    def of(cls, bars: Sequence[rb.Bar], dividends: Mapping[date, float]) -> Prices:
        return cls([b.open for b in bars], [b.high for b in bars], [b.low for b in bars],
                   [b.close for b in bars], [dividends.get(b.date, 0.0) for b in bars])


@dataclass(frozen=True)
class Many:
    """The runs of `simulate_many`, one column or entry per run."""
    equity: np.ndarray            # closes x runs
    trades: np.ndarray
    held: np.ndarray              # closes at which a position was held

    def sharpes(self) -> np.ndarray:
        """Daily Sharpe ratios; 0 for a run that never traded."""
        r = self.equity[1:] / self.equity[:-1] - 1
        sd = r.std(axis=0, ddof=1)
        return np.divide(r.mean(axis=0), sd, out=np.zeros(r.shape[1]), where=sd > 0)


def _cents(x):
    return np.floor(x * 100 + 0.5 + 1e-6) / 100


def _cut(units):
    return np.floor(units / rb.UNIT + 1e-6) / 1e6


def simulate_many(prices: Prices, says: np.ndarray, atr: Sequence, s: rb.Settings, start: int,
                  bps: np.ndarray | float | None = None) -> Many:
    """rules_backtest.simulate for many runs. says[k, j] is what run j reads
    at the close `start + k`; `bps` may give each run a cost of its own. The
    steps and their order are simulate's, on arrays; the tests hold the two
    equal to the cent."""
    n, end = says.shape[1], len(prices.close) - 1
    bps = s.cost_bps if bps is None else bps
    cash = np.full(n, rb.START_CASH)
    equity, peak = cash.copy(), cash.copy()
    units, stop = np.zeros(n), np.zeros(n)
    buying, selling, stopped = (np.zeros(n, dtype=bool) for _ in range(3))
    trades, held = np.zeros(n, dtype=int), np.zeros(n, dtype=int)
    curve = np.empty((end + 1 - start, n))

    def sell(who: np.ndarray, price) -> None:
        nonlocal cash, units
        value = _cents(units * price)
        cash = np.where(who, _cents(cash + value - _cents(value * bps / 10_000)), cash)
        units = np.where(who, 0.0, units)

    for i in range(start, end + 1):
        opened, close = prices.open[i], prices.close[i]
        previous = equity
        if i > start:
            if np.any(prices.paid[i]):
                cash = _cents(cash + _cents(units * prices.paid[i]))
            if selling.any():
                sell(selling, opened)
            if buying.any():
                distance = s.stop_atr * atr[i - 1]
                each = opened * (1 + bps / 10_000)
                room = _cut(cash / each)
                value = _cents(room * opened)
                over = value + _cents(value * bps / 10_000) > cash + 1e-9
                room = np.maximum(np.where(over, _cut((cash - 0.01) / each), room), 0.0)
                with np.errstate(divide="ignore", invalid="ignore"):      # an ATR of 0 buys nothing
                    size = np.minimum(_cut(s.risk_pct / 100 * equity / distance), room)
                filled = buying & (size > 0)
                value = _cents(size * opened)
                cash = np.where(filled, _cents(cash - value - _cents(value * bps / 10_000)), cash)
                units = np.where(filled, size, units)
                stop = np.where(filled, opened - distance, stop)
                trades += filled
            gap = (units > 0) & (opened <= stop)
            if gap.any():
                sell(gap, opened)
            hit = (units > 0) & (prices.low[i] <= stop)
            if hit.any():
                sell(hit, stop)
            if i == end:
                sell(units > 0, close)
        equity = _cents(cash + units * close)
        peak = np.maximum(peak, equity)
        curve[i - start] = equity
        into = units > 0
        held += into
        if i < end:
            deep = ~stopped & (equity <= peak * (1 - s.drawdown_pct / 100))
            free = ~stopped & ~deep
            stopped = stopped | deep
            now = says[i - start]
            selling = into & (deep | (free & (now == rb.LEAVE)))
            buying = (free & ~into & (now == rb.ENTER) & (atr[i] > 0)
                      & ~(equity <= previous * (1 - s.daily_loss_pct / 100)))
    return Many(curve, trades, held)


# ------------------------------------------------------------------ the random rules

def spells(says: Sequence[int]) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The signals cut into the spells in and the spells out. A spell in runs
    from an "enter" to the close before the next "leave"; the closes between
    that say neither stay where they are inside it."""
    inside, outside, at, state = [], [], 0, None
    for i, v in enumerate(says):
        new = True if v == rb.ENTER else False if v == rb.LEAVE else bool(state)
        if state is not None and new != state:
            (inside if state else outside).append(np.asarray(says[at:i], dtype=np.int8))
            at = i
        state = new
    if state is not None:
        (inside if state else outside).append(np.asarray(says[at:], dtype=np.int8))
    return inside, outside


def _shuffled(parts: list[np.ndarray], k: int, rng: np.random.Generator, inside: bool
              ) -> list[np.ndarray]:
    """The spells in a random order, laid end to end and cut into `k` spells:
    with fewer than before, cuts are taken out at random; with more, new ones
    are made at random. No close is added or lost. A new spell in starts with
    an "enter"."""
    parts = [parts[i] for i in rng.permutation(len(parts))]
    row = np.concatenate(parts)
    cuts = np.cumsum([len(p) for p in parts])[:-1]
    k = min(max(k, 1), len(row))
    if k <= len(parts):
        cuts = np.sort(rng.choice(cuts, k - 1, replace=False))
    else:
        new = rng.choice(np.setdiff1d(np.arange(1, len(row)), cuts), k - len(parts), replace=False)
        if inside:
            row[new] = rb.ENTER
        cuts = np.sort(np.concatenate([cuts, new]))
    return np.split(row, cuts)


def random_signals(says: Sequence[int], n: int = RANDOM_RULES, seed: int = SEED,
                   k: int | None = None) -> np.ndarray:
    """`n` random rules, one a column, from the rule's own spells (above),
    with `k` spells in each (as many as the rule's when None)."""
    inside, outside = spells(says)
    if not inside or not outside:            # always in or always out: no timing to shuffle
        return np.repeat(np.asarray(says, dtype=np.int8)[:, None], n, axis=1)
    k = len(inside) if k is None else k
    rng = np.random.default_rng(seed)
    out = np.empty((len(says), n), dtype=np.int8)
    for j in range(n):
        a = _shuffled(inside, k, rng, True)
        b = _shuffled(outside, max(len(a) + len(outside) - len(inside), 1), rng, False)
        if len(b) > len(a) or (len(a) == len(b) and rng.random() < 0.5):
            a, b = b, a
        row = [x for pair in zip(a, b) for x in pair] + a[len(b):]
        out[:, j] = np.roll(np.concatenate(row), int(rng.integers(len(says))))
    return out


def matched_signals(prices: Prices, sig: rb.Signals, s: rb.Settings, start: int, trades: int,
                    n: int = RANDOM_RULES, seed: int = SEED) -> np.ndarray:
    """Random rules that trade about as often as the rule's `trades`. A rule
    built from the price meets its stops more or less often than a random one,
    so the number of spells is moved until the middle random rule of a trial
    batch makes the same number of trades, or MATCH_STEPS were taken."""
    says = sig.says[start:]
    k = first = len(spells(says)[0])
    best = (math.inf, first)
    for _ in range(MATCH_STEPS if first else 0):
        batch = random_signals(says, MATCH_BATCH, seed + 1, k)
        got = float(np.median(simulate_many(prices, batch, sig.atr, s, start).trades))
        best = min(best, (abs(got - trades), k))
        step = max(1, round(k * trades / max(got, 1)))
        if abs(got - trades) <= 0.5 or step == k:
            break
        k = step
    return random_signals(says, n, seed, best[1])


# ------------------------------------------------------------------ the same days in another order

def shuffled_prices(bars: Sequence[rb.Bar], dividends: Mapping[date, float], start: int,
                    n: int = RANDOM_RULES, seed: int = SEED) -> Prices:
    """`n` histories: the closes up to bars[start] as they were, then the
    later days in a random order, each with its moves from the close before."""
    raw = np.array([[b.open, b.high, b.low, b.close, dividends.get(b.date, 0.0)] for b in bars])
    before = raw[start:-1, 3]
    moves = raw[start + 1:] / before[:, None]
    rng = np.random.default_rng(seed)
    order = np.argsort(rng.random((len(moves), n)), axis=0)
    closes = raw[start, 3] * np.cumprod(moves[:, 3][order], axis=0)
    base = np.vstack([np.full(n, raw[start, 3]), closes[:-1]])
    out = []
    for c in range(5):
        later = closes if c == 3 else moves[:, c][order] * base
        out.append(np.vstack([np.repeat(raw[:start + 1, c, None], n, axis=1), later]))
    return Prices(*out)


def signals_many(p: Prices, rule: rb.Rule, s: rb.Settings, start: int) -> tuple[np.ndarray, list]:
    """rules_backtest.signals for many histories: (what each run reads at each
    close from `start` on, every run's ATR at each close)."""
    closes = p.close
    change = np.diff(closes, axis=0)
    ranges = (np.maximum(p.high[1:], closes[:-1]) - np.minimum(p.low[1:], closes[:-1]))
    if rule.logic is not None:
        atr = _wilder(ranges, ind.ATR_PERIOD)
        return _written_many(p, change, atr, rule.logic, start), atr
    if rule.key == "sma":
        a, b = closes, ind.sma(closes, rb.SMA_SLOW)
    elif rule.key == "cross":
        a, b = ind.sma(closes, rb.SMA_FAST), ind.sma(closes, rb.SMA_SLOW)
    elif rule.key == "macd":
        m = ind.macd(closes)
        a, b = m.macd, m.signal
    else:
        a, b = _rsi_many(change, ind.RSI_PERIOD), None
    says = np.zeros((len(closes) - start, closes.shape[1]), dtype=np.int8)
    for i in range(start, len(closes)):
        if b is None:
            says[i - start][a[i] < s.rsi_low] = rb.ENTER
            says[i - start][a[i] > s.rsi_high] = rb.LEAVE
        else:
            says[i - start] = np.where(a[i] > b[i], rb.ENTER, rb.LEAVE)
    return says, _wilder(ranges, ind.ATR_PERIOD)


def _rsi_many(change: np.ndarray, n: int) -> list:
    up, down = _wilder(np.maximum(change, 0.0), n), _wilder(np.maximum(-change, 0.0), n)
    with np.errstate(divide="ignore", invalid="ignore"):   # no fall: 100; no move: neither
        return [None if u is None else 100 - 100 / (1 + u / d) for u, d in zip(up, down)]


def _bands_many(closes: np.ndarray) -> list[list]:
    """indicators.bollinger's lower, middle and upper band for many histories."""
    n = ind.BOLLINGER_PERIOD
    middle = ind.sma(closes, n)
    wide = [None if m is None else ind.BOLLINGER_K * np.sqrt(
        sum((x - m) ** 2 for x in closes[i - n + 1:i + 1]) / n) for i, m in enumerate(middle)]
    return [[None if m is None else m + side * w for m, w in zip(middle, wide)] for side in (-1, 0, 1)]


def _written_many(p: Prices, change: np.ndarray, atr: list, logic: rt.Logic, start: int) -> np.ndarray:
    """What a rule written as a sentence says, as rules_backtest.signals does."""
    closes, kept = p.close, {}

    def of(t: rt.Term) -> list:
        if t not in kept:
            if t.name == "rsi":
                kept[t] = _rsi_many(change, t.n)
            elif t.name == "atr":
                kept[t] = rt.percent_of(atr, closes)
            elif t in rt.BANDS:
                kept.update(zip(rt.BANDS, _bands_many(closes)))
            else:
                kept[t] = rt.simple_series(t, closes)
        return kept[t]
    says = np.zeros((len(closes) - start, closes.shape[1]), dtype=np.int8)
    for i in range(start, len(closes)):
        row = says[i - start]
        row[rt.part_holds(logic.buy, of, i)] = rb.ENTER
        row[rt.part_holds(logic.sell, of, i)] = rb.LEAVE
    return says


def _wilder(rows: np.ndarray, n: int) -> list:
    """Wilder's average of rows 1, 2, ...: first defined at position n."""
    out: list = [None] * (len(rows) + 1)
    out[n] = mean = rows[:n].mean(axis=0)
    for i in range(n, len(rows)):
        out[i + 1] = mean = (mean * (n - 1) + rows[i]) / n
    return out


# ------------------------------------------------------------------ one rule, tested

@dataclass(frozen=True)
class Placed:
    """The rule among its 1,000 random rules and 1,000 shuffled histories, at
    one cost."""
    cost_bps: float
    m: Moments
    random: np.ndarray            # daily Sharpe ratios of the random rules
    shuffled: np.ndarray          # and of the rule on the shuffled histories

    @property
    def random_as_good(self) -> int:
        return int((self.random >= self.m.sharpe).sum())

    @property
    def shuffled_as_good(self) -> int:
        return int((self.shuffled >= self.m.sharpe).sum())

    @property
    def p_random(self) -> float:
        return (1 + self.random_as_good) / (1 + len(self.random))

    @property
    def p(self) -> float:
        return max(self.p_random, (1 + self.shuffled_as_good) / (1 + len(self.shuffled)))

    @property
    def in_the_top(self) -> bool:
        """The 5% test: ahead of both sets of draws."""
        return self.p <= LEVEL


@dataclass(frozen=True)
class Chance:
    """The chance test of one result."""
    result: rb.Result
    base: Placed
    stress: Placed                # at STRESS times the cost
    signals: np.ndarray           # what each random rule says, one a column
    random_trades: float          # of the middle random rule, at the cost set
    random_held: float

    @property
    def trades(self) -> int:
        return len(self.result.trades)


@dataclass(frozen=True)
class Verdict:
    """The deflated ratios, for the settings tried, and what they add up to."""
    trials: int
    expected_best: float          # SR0, a day
    dsr: float
    dsr_stress: float
    passes: bool                  # at the cost set
    passes_stress: bool

    @property
    def apart(self) -> bool:
        return self.passes and self.passes_stress


def sharpe_of(r: rb.Result) -> float | None:
    """A result's Sharpe ratio a day; None without a result or a trade."""
    m = moments([d.equity for d in r.days]) if r.days else None
    return m and m.sharpe


def place(bars: Sequence[rb.Bar], dividends: Mapping[date, float], r: rb.Result,
          n: int = RANDOM_RULES, seed: int = SEED) -> Chance | None:
    """Place a result of rules_backtest among its draws, at its own cost and at
    STRESS times that. None when the rule made no trade. `bars` must be those the
    result was run on; its test may start after the first."""
    if not r.trades:
        return None
    s = r.settings
    start = next(i for i, b in enumerate(bars) if b.date == r.days[0].date)
    prices, sig = Prices.of(bars, dividends), rb.signals(bars, r.rule, s)
    dear = replace(s, cost_bps=STRESS * s.cost_bps)
    again = rb.simulate(bars, dividends, sig, dear, start)
    curves = [moments([d.equity for d in x.days]) for x in (r, again)]
    if None in curves:
        return None
    # Both costs in one run: the first n columns at the cost set.
    bps = np.repeat([s.cost_bps, dear.cost_bps], n)
    says = matched_signals(prices, sig, s, start, len(r.trades), n, seed)
    random = simulate_many(prices, np.tile(says, 2), sig.atr, s, start, bps)
    mixed = shuffled_prices(bars, dividends, start, n, seed)
    said, atr = signals_many(mixed, r.rule, s, start)
    twice = Prices(*(np.tile(getattr(mixed, f), 2) for f in ("open", "high", "low", "close", "paid")))
    order = simulate_many(twice, np.tile(said, 2), [a if a is None else np.tile(a, 2) for a in atr],
                          s, start, bps)
    a, b = random.sharpes(), order.sharpes()
    return Chance(r, Placed(s.cost_bps, curves[0], a[:n], b[:n]),
                  Placed(dear.cost_bps, curves[1], a[n:], b[n:]), says,
                  float(np.median(random.trades[:n])), float(np.median(random.held[:n])))


def judge(c: Chance, tried: Sequence[float] = ()) -> Verdict:
    """`tried`: the daily Sharpe ratio of every setting tried, this one
    included; empty when it is the only one."""
    trials = max(len(tried), 1)
    v = float(np.var(tried, ddof=1)) if trials > 1 else 0.0
    best = expected_best(trials, v)
    dsr = [probabilistic_sharpe(p.m, best) for p in (c.base, c.stress)]
    ok = [p.in_the_top and d >= 1 - LEVEL for p, d in zip((c.base, c.stress), dsr)]
    return Verdict(trials, best, *dsr, *ok)


# ------------------------------------------------------------------ prices with no pattern

def simulated_bars(seed: int, closes: int, volatility: float = 0.015, drift: float = 0.0,
                   trend: float = 0.0, spell: int = 125) -> list[rb.Bar]:
    """Made-up daily prices from independent normal steps, eight a day, so with
    `trend` 0 no rule can know anything about the next one. With a trend, the
    drift is +trend a day for `spell` days, then -trend for as many."""
    rng = np.random.default_rng(seed)
    daily = drift + trend * np.where(np.arange(closes) // spell % 2 == 0, 1.0, -1.0)
    steps = rng.normal(daily[:, None] / 8, volatility / math.sqrt(8), (closes, 8))
    path = 100 * np.exp(np.cumsum(steps.ravel())).reshape(closes, 8)
    first = date(2000, 1, 1).toordinal()
    return [rb.Bar(date.fromordinal(first + i), float(d[0]), float(d.max()), float(d.min()),
                   float(d[-1])) for i, d in enumerate(path)]


def null_run(job: tuple[int, str, int]) -> tuple[str, bool, bool, bool]:
    """(rule, ahead of the random rules, past the 5% test, told apart) of one
    rule on one series without a pattern."""
    seed, rule, closes = job
    bars = simulated_bars(seed, closes)
    c = place(bars, {}, rb.run_bars(bars, {}, "simulated", rule))
    if c is None:
        return rule, False, False, False
    return rule, c.base.p_random <= LEVEL, c.base.in_the_top, judge(c).apart


def null_rates(series: int = 400, closes: int = 400, pool=map) -> dict:
    """How often each rule passes on prices without a pattern: 5% or less is
    what the test promises."""
    got = list(pool(null_run, [(1_000 + i, rule, closes) for rule in rb.RULES for i in range(series)]))
    return {"series": series, "closes": closes, "rules": {
        key: {name: sum(g[k] for g in got if g[0] == key)
              for k, name in ((1, "ahead_of_random_rules"), (2, "passed"), (3, "told_apart"))}
        for key in rb.RULES}}


# ------------------------------------------------------------------ every symbol and rule

def benjamini_hochberg(ps: Sequence[float], level: float = LEVEL) -> int:
    """How many of the p-values pass with the false discovery rate held at
    `level`: the largest k whose k-th smallest p is at most level x k / n."""
    ranked = sorted(ps)
    return max((k for k, p in enumerate(ranked, 1) if p <= level * k / len(ranked)), default=0)


def _symbol_job(job) -> list[tuple]:
    symbol, a_year, bars, dividends = job
    placed = [place(bars, dividends, rb.run_bars(bars, dividends, symbol, key)) for key in rb.RULES]
    return [(symbol, key, a_year, c) for key, c in zip(rb.RULES, placed) if c]


def summarise(rows: list[dict]) -> dict:
    """The counts, from the rows alone."""
    out: dict = {"runs": len(rows), "expected_by_luck": round(LEVEL * len(rows), 1),
                 "below_30_trades": sum(r["trades"] < FEW_TRADES for r in rows)}
    for name in ("base", "stress"):
        ps = [r[name]["p"] for r in rows]
        out[name] = {
            "ahead_of_random_rules": sum(r[name]["p_random"] <= LEVEL for r in rows),
            "passed": sum(p <= LEVEL for p in ps),
            "after_benjamini_hochberg": benjamini_hochberg(ps),
            "smallest_p": min(ps),
            "passed_and_deflated_for_the_symbols_rules": sum(
                r[name]["p"] <= LEVEL and r[name]["dsr_symbol"] >= 1 - LEVEL for r in rows),
            "passed_and_deflated_for_every_run": sum(
                r[name]["p"] <= LEVEL and r[name]["dsr_all"] >= 1 - LEVEL for r in rows)}
    out["told_apart"] = sum(r["told_apart"] for r in rows)
    out["by_rule"] = {key: {"runs": sum(r["rule"] == key for r in rows),
                            "passed": sum(r["rule"] == key and r["base"]["p"] <= LEVEL for r in rows),
                            "passed_at_twice_the_cost": sum(
                                r["rule"] == key and r["stress"]["p"] <= LEVEL for r in rows)}
                      for key in rb.RULES}
    return out


def rows_of(con, symbols: Sequence[str] | None = None, pool=map) -> list[dict]:
    """Every default rule on every stored symbol (or `symbols`), before the
    holdout. The deflated ratio is worked out twice: for the rules tried on the
    symbol, and for every run of the benchmark."""
    from .queries import symbols as stored
    from .risk import periods_per_year
    jobs = [(s, periods_per_year(kind), *rb.load(con, s)) for s, kind in stored(con)
            if symbols is None or s in symbols]
    runs = [x for part in pool(_symbol_job, jobs) for x in part]
    every = [c.base.m.sharpe for *_, c in runs]
    rows = []
    for symbol, key, a_year, c in runs:
        own = judge(c, [x.base.m.sharpe for s, _, _, x in runs if s == symbol])
        wide = judge(c, every)
        row = {"symbol": symbol, "rule": key, "trades": c.trades,
               "random_trades": c.random_trades, "closes_held": c.result.closes_held,
               "random_closes_held": c.random_held, "told_apart": own.apart}
        for name, p, d, w in (("base", c.base, own.dsr, wide.dsr),
                              ("stress", c.stress, own.dsr_stress, wide.dsr_stress)):
            row[name] = {"sharpe_a_year": round(p.m.sharpe * math.sqrt(a_year), 6),
                         "random_as_good": p.random_as_good, "shuffled_as_good": p.shuffled_as_good,
                         "p_random": round(p.p_random, 6), "p": round(p.p, 6),
                         "dsr_symbol": round(d, 6), "dsr_all": round(w, 6)}
        rows.append(row)
    return rows


def report(r: dict) -> str:
    s, n = r["summary"], r["no_pattern"]
    lines = [f"{s['runs']} runs (4 default rules on every stored symbol, before the holdout); "
             f"{s['expected_by_luck']:g} expected to pass the 5% test by luck"]
    for name, label in (("base", "at 10 bps a side"), ("stress", "at twice the cost")):
        v = s[name]
        lines.append(f"  {label}: {v['passed']} pass, {v['after_benjamini_hochberg']} after "
                     f"Benjamini-Hochberg over every run (smallest p {v['smallest_p']:.4f}); with the "
                     f"deflated Sharpe ratio too, {v['passed_and_deflated_for_the_symbols_rules']} for "
                     f"4 settings a symbol, {v['passed_and_deflated_for_every_run']} for {s['runs']}")
    lines.append(f"  told apart from chance, both costs: {s['told_apart']}; fewer than {FEW_TRADES} "
                 f"trades: {s['below_30_trades']}")
    lines.append(f"on {n['series']} simulated series without a pattern, passed: " + ", ".join(
        f"{k} {v['passed']} (ahead of the random rules alone {v['ahead_of_random_rules']})"
        for k, v in n["rules"].items()))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Test the default rules on every symbol against chance")
    ap.add_argument("--out", type=Path, help="write every run and the counts here")
    ap.add_argument("--workers", type=int, default=max(1, min(16, (os.cpu_count() or 2) - 2)))
    args = ap.parse_args(argv)
    from . import config, runinfo
    from .evaluation import EVAL_TODAY
    from .warehouse import build
    raw = list(sys.argv[1:] if argv is None else argv)
    started = runinfo.record(" ".join(["python -m equity_desk.chance", *raw]))
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn")) as pool:
        def spread(f, jobs):
            return pool.map(f, jobs, chunksize=max(1, len(jobs) // (8 * args.workers)))
        rows = rows_of(con, pool=spread)
        r = {"run": started, "level": LEVEL, "random_rules": RANDOM_RULES, "seed": SEED,
             "holdout_share": rb.HOLDOUT_SHARE, "summary": summarise(rows),
             "no_pattern": null_rates(pool=spread), "rows": rows}
    print(report(r))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(r, indent=1) + "\n")


if __name__ == "__main__":
    main()
