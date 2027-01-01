"""Could the currency test's result be luck? 1,000 random rankings, the
deflated Sharpe ratio, twice the cost, and the sealed months.

Random rankings. Each one puts the month's ranked currencies in a random order,
month by month, and then goes through the same simulation: the same months, the
same three against three, sizes, costs and brake (currency_backtest.py). Every
position is closed at each month end, so a random ranking opens exactly as many
positions as the score; the value it trades differs only because a calmer
currency gets a larger position, and both averages are reported, with the
brake's halving taken out. A ranking that loses more spends more months at half
size and then trades less. The draws come from a fixed seed.

Sharpe ratio: the mean of the monthly returns on equity over their standard
deviation (n - 1), x sqrt(12) a year; nothing is taken off for a risk-free
rate. A month in cash, before or after a stop, counts as a return of 0. The
t-statistic is the monthly ratio times sqrt(months).

p-value: (1 + random rankings with a Sharpe ratio at or above the score's) /
1,001. The deflated Sharpe ratio is chance.py's, on monthly returns, for every
setting tried. The result is told apart from luck only when p is at most 5% and
the deflated ratio at least 95%, at the cost set and again at twice that.

Is the test itself right? On simulated rates with no pattern (`simulated`) a
currency's drift takes back exactly the interest it pays, so no ranking can
earn anything on average. The share of such histories that pass the 5% test
must stay near 5%; a planted link between score and next month must pass.

The sealed months. open_holdout() writes the opening to the rule log of
holdout.py first and reads the months only then. The run starts again with
$10,000, and the first opening is the only one that counts as unseen.

Run:  python -m equity_desk.currency_chance --out results/currency_test.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from . import chance as ch
from . import currency_backtest as cb
from . import holdout as ho
from .rules_backtest import START_CASH

RANDOM_RANKINGS = 1_000
SEED = 211
MONTHS_A_YEAR = 12
LOG_NAME = "G10 currency score"           # its name in the rule log, beside the symbols


# ------------------------------------------------------------------ many rankings at once

@dataclass(frozen=True)
class Many:
    equity: np.ndarray            # the start and each month's end x runs
    traded: np.ndarray            # currency_backtest.Result.traded

    def sharpes(self) -> np.ndarray:
        """Monthly Sharpe ratios; 0 for a run whose returns never vary."""
        r = self.equity[1:] / self.equity[:-1] - 1
        sd = r.std(axis=0, ddof=1)
        return np.divide(r.mean(axis=0), sd, out=np.zeros(r.shape[1]), where=sd > 0)


def _cents(x):
    return np.copysign(np.floor(np.abs(x) * 100 + 0.5 + 1e-6) / 100, x) + 0.0


def _cut(units):
    return np.floor(units * 1e6 + 1e-6) / 1e6


def random_orders(months: Sequence[cb.Month], n: int = RANDOM_RANKINGS, seed: int = SEED
                  ) -> list[np.ndarray]:
    """For each month, `n` random orders of its ranked currencies, one a
    column, as positions in Month.ranked."""
    rng = np.random.default_rng(seed)
    return [np.argsort(rng.random((len(m.ranked), n)), axis=0) for m in months]


def simulate_many(months: Sequence[cb.Month], orders: Sequence[np.ndarray], s: cb.Settings,
                  bps: np.ndarray | float | None = None, cash: float = START_CASH) -> Many:
    """currency_backtest.simulate for many rankings; `bps` may give each run a
    cost of its own. The steps are simulate's; the tests hold the two equal to
    the cent."""
    n = orders[0].shape[1]
    bps = np.broadcast_to(np.asarray(s.cost_bps if bps is None else bps, dtype=float), (n,))
    side = np.repeat([1.0, -1.0], cb.SIDE)[:, None]
    booked = np.zeros(n)                       # every closed gain less every cost so far
    equity, peak = np.full(n, cash), np.full(n, cash)
    stopped = np.zeros(n, dtype=bool)
    curve, traded, held_months = [equity], np.zeros(n), np.zeros(n)
    for m, order in zip(months, orders):
        half = equity <= peak * (1 - s.half_pct / 100)
        if not m.held:
            curve.append(equity)
            continue
        pick = np.concatenate([order[:cb.SIDE], order[-cb.SIDE:]])
        rates = np.array([m.rates[c] for c in m.ranked])
        gap = np.array([m.gap[c] for c in m.ranked])[pick]
        change = np.array([m.change[c] for c in m.ranked])[pick]
        opened = rates[:, 0][pick]
        on = ~stopped
        size = np.where(half, 0.5, 1.0)
        left = np.where(on, _cut(equity * s.risk_pct / 100 / change * size / opened), 0.0)
        value = _cents(left * opened)
        traded += np.where(on, value.sum(axis=0) / equity / size, 0.0)
        held_months += on
        booked = booked - _cents(value * bps / 10_000).sum(axis=0)
        act_half = act_stop = np.zeros(n, dtype=bool)
        for k, day in enumerate(m.days):
            rate, spent = rates[:, k][pick], (day - m.days[0]).days
            if k:
                out = act_stop | (k == len(m.days) - 1)
                # What is closed now: everything, half of it, or nothing.
                sold = np.where(out, left, np.where(act_half, _cut(left / 2), 0.0))
                if sold.any():
                    worth = np.where(out, value, _cents(sold * opened))
                    booked = booked + (
                        _cents(side * sold * (rate - opened))
                        + _cents(side * worth * gap / 100 * spent / cb.DAY_COUNT)
                        - _cents(_cents(sold * rate) * bps / 10_000)).sum(axis=0)
                    left, value = np.where(out, 0.0, _cut(left - sold)), _cents(value - worth)
            running = (_cents(side * left * (rate - opened))
                       + _cents(side * value * gap / 100 * spent / cb.DAY_COUNT)).sum(axis=0)
            equity = _cents(cash + booked + running)
            peak = np.maximum(peak, equity)
            act_stop = ~stopped & (equity <= peak * (1 - s.stop_pct / 100))
            stopped = stopped | act_stop
            act_half = ~stopped & ~half & (equity <= peak * (1 - s.half_pct / 100))
            half = half | act_half
        curve.append(equity)
    return Many(np.array(curve), np.divide(traded, held_months, out=np.zeros(n), where=held_months > 0))


# ------------------------------------------------------------------ one result, tested

@dataclass(frozen=True)
class Placed:
    """The score among the random rankings, at one cost."""
    result: cb.Result
    m: ch.Moments                 # of the monthly returns
    random: np.ndarray            # monthly Sharpe ratios

    @property
    def t(self) -> float:
        return self.m.sharpe * math.sqrt(self.m.n)

    @property
    def as_good(self) -> int:
        return int((self.random >= self.m.sharpe).sum())

    @property
    def p(self) -> float:
        return (1 + self.as_good) / (1 + len(self.random))

    @property
    def in_the_top(self) -> bool:
        return self.p <= ch.LEVEL


@dataclass(frozen=True)
class Chance:
    base: Placed
    stress: Placed                # at chance.STRESS times the cost
    random_traded: float          # of the middle random ranking, at the cost set


def place(r: cb.Result, n: int = RANDOM_RANKINGS, seed: int = SEED) -> Chance | None:
    """None when the run never held a position, or never moved."""
    if r.problem or not r.ledger:
        return None
    dear = replace(r.settings, cost_bps=ch.STRESS * r.settings.cost_bps)
    both = (r, cb.simulate(r.months, dear))
    ms = [ch.moments(x.month_equity) for x in both]
    if None in ms:
        return None
    orders = random_orders(r.months, n, seed)
    bps = np.repeat([r.settings.cost_bps, dear.cost_bps], n)
    many = simulate_many(r.months, [np.tile(o, 2) for o in orders], r.settings, bps)
    draws = many.sharpes()
    return Chance(Placed(r, ms[0], draws[:n]), Placed(both[1], ms[1], draws[n:]),
                  float(np.median(many.traded[:n])))


# ------------------------------------------------------------------ the sealed months

class CurrencyLog(ho.RuleLog):
    """The rule log, with this test's settings. The Sharpe ratios it keeps
    under LOG_NAME are monthly."""
    settings_type = cb.Settings

    def try_result(self, c: Chance) -> list[float]:
        """Record the settings; the Sharpe ratio of every distinct one tried."""
        key = json.dumps({k: float(v) for k, v in asdict(c.base.result.settings).items()}, sort_keys=True)
        return self.note(LOG_NAME, key, c.base.m.sharpe)


@dataclass(frozen=True)
class Look:
    """What an opening showed."""
    result: cb.Result
    earlier: list[ho.Opening]
    chance: Chance | None
    verdict: ch.Verdict | None

    @property
    def unseen(self) -> bool:
        return not self.earlier


def open_holdout(con, log: CurrencyLog, s: cb.Settings, today: date | None = None) -> Look | str:
    """Lock the settings, record the opening, then run them on the sealed
    months. The reason, and no opening, when they have no result before them."""
    before = cb.run(con, s)
    if before.problem:
        return before.problem
    earlier = log.openings(LOG_NAME)
    log.record_opening(ho.Opening(LOG_NAME, "score", s, today or date.today()))
    r = cb.simulate(cb.load_sealed(con), s)
    c = place(r)
    return Look(r, earlier, c, c and ch.judge(c))


# ------------------------------------------------------------------ rates with no pattern

CODES = tuple("ABCDEFGHI")
WARM_UP = 13                      # months of rates before the first score


def _z(x: np.ndarray) -> np.ndarray:
    return (x - x.mean()) / x.std(ddof=1)


def simulated(seed: int, months: int = 60, edge: float = 0.0) -> list[cb.Month]:
    """Made-up months of nine currencies. The score is the average of three
    z-scores: the rate gap (slow to change, as real ones are), the change in
    the rate from 12 months to 1 month before (worked out from the simulated
    rates) and a slow random factor. Each rate is a random walk whose drift
    takes back its rate gap, so without `edge` nothing predicts a gain.
    `edge` adds that many standard deviations of a day's move per point of
    score to the drift."""
    rng = np.random.default_rng(seed)
    n, vol = len(CODES), rng.uniform(0.003, 0.007, len(CODES))
    gap, slow = rng.normal(0, 1.5, n), rng.normal(0, 1, n)
    ends = [date(y, m, 1) - timedelta(1) for y in range(2000, 2003 + (months + WARM_UP) // 12)
            for m in range(1, 13)][:months + WARM_UP + 1]
    level, rates, closes, out = np.ones(n), [], [], []
    score = np.zeros(n)
    for i, (decided, until) in enumerate(zip(ends, ends[1:])):
        ranked = None
        if i >= WARM_UP:
            score = (_z(gap) + _z(closes[-2] / closes[-13]) + _z(slow)) / 3
            change = np.abs(np.diff(np.array(rates[-cb.CHANGE_DAYS - 1:]), axis=0)
                            / np.array(rates[-cb.CHANGE_DAYS - 1:-1])).mean(axis=0)
            ranked = tuple(CODES[j] for j in np.argsort(-score))
            ranked = (ranked, dict(zip(CODES, score.tolist())), dict(zip(CODES, change.tolist())),
                      dict(zip(CODES, gap.tolist())))
        days = [decided + timedelta(d) for d in range(1, (until - decided).days + 1)]
        days = [d for d in days if d.weekday() < 5]
        before, held = decided, []
        for d in days:
            drift = -gap / 100 * (d - before).days / cb.DAY_COUNT + edge * score * vol
            level = level * (1 + drift + vol * rng.normal(0, 1, n))
            before = d
            held.append(level)
        if ranked:
            table = np.array(held)
            out.append(cb.Month(decided, until, *ranked, {}, {}, tuple(days),
                                {c: tuple(table[:, j].tolist()) for j, c in enumerate(CODES)}))
        rates += held
        closes.append(level)
        gap = 0.97 * gap + rng.normal(0, 0.35, n)
        slow = 0.95 * slow + rng.normal(0, 0.3, n)
    return out


def null_run(job: tuple[int, int, float, int]) -> tuple[bool, bool, float]:
    """(past the 5% test, told apart from luck, p) on one simulated history."""
    seed, months, edge, n = job
    c = place(cb.simulate(simulated(seed, months, edge), cb.Settings()), n)
    return c.base.in_the_top, ch.judge(c).apart, c.base.p


def most_by_luck(n: int) -> int:
    """The tolerance: 5% of n histories plus two standard errors of a count."""
    return math.floor(ch.LEVEL * n + 2 * math.sqrt(n * ch.LEVEL * (1 - ch.LEVEL)))


def null_rates(histories: int = 400, months: int = 105, edge: float = 0.0, n: int = RANDOM_RANKINGS,
               pool=map) -> dict:
    got = list(pool(null_run, [(1_000 + i, months, edge, n) for i in range(histories)]))
    return {"histories": histories, "months": months, "edge": edge, "random_rankings": n,
            "passed": sum(g[0] for g in got), "told_apart": sum(g[1] for g in got),
            "most_allowed": most_by_luck(histories)}


# ------------------------------------------------------------------ the report

def figures(p: Placed, dsr: float) -> dict:
    r = p.result
    return {"cost_bps": r.settings.cost_bps, "final": r.final, "total_return": round(r.total_return, 6),
            "fx": r.total("fx"), "interest": r.total("interest"), "cost": r.total("cost"),
            "worst_drawdown": round(r.worst.drawdown, 6), "worst_on": str(r.worst.date),
            "brakes": [{"kind": b.kind, "seen": str(b.seen), "acted": b.acted and str(b.acted)}
                       for b in r.brakes],
            "sharpe_a_year": round(p.m.sharpe * math.sqrt(MONTHS_A_YEAR), 6), "t": round(p.t, 6),
            "random_as_good": p.as_good, "p": round(p.p, 6), "dsr": round(dsr, 6),
            "middle_random_sharpe_a_year":
                round(float(np.median(p.random)) * math.sqrt(MONTHS_A_YEAR), 6)}


def summary(con, s: cb.Settings = cb.Settings()) -> dict:
    """The test before the sealed months, at the cost set and at twice that."""
    r = cb.run(con, s)
    c = place(r)
    v = ch.judge(c)
    n = len(cb.calendar(con))
    return {"settings": asdict(s), "settings_tried": v.trials, "random_rankings": len(c.base.random),
            "seed": SEED, "first_month_end": str(r.months[0].decided),
            "last_rate": str(r.days[-1].date), "months": c.base.m.n, "months_held": r.months_held,
            "months_opened_at_half": r.months_half,
            "months_in_cash": [str(m.decided) for m in r.months if not m.held],
            "positions": len(r.ledger), "sealed_months": n - cb.open_months(n), "sealed_opened": False,
            "traded_a_month": round(r.traded, 6), "random_traded_a_month": round(c.random_traded, 6),
            "base": figures(c.base, v.dsr), "stress": figures(c.stress, v.dsr_stress),
            "told_apart": v.apart}


def report(r: dict) -> str:
    t, lines = r["test"], []
    lines.append(f"{t['months']} months from {t['first_month_end']} to {t['last_rate']}, "
                 f"{t['months_held']} held, {t['positions']} positions; {t['sealed_months']} sealed")
    for k in ("base", "stress"):
        v = t[k]
        lines.append(f"  {v['cost_bps']:g} bps a side: ${START_CASH:,.2f} to ${v['final']:,.2f} "
                     f"(rate {v['fx']:+,.2f}, interest {v['interest']:+,.2f}, cost {-v['cost']:+,.2f}), "
                     f"worst drawdown {v['worst_drawdown']:.1%}, t {v['t']:.2f}, "
                     f"{v['random_as_good']} of {t['random_rankings']:,} random rankings as good, "
                     f"deflated Sharpe {v['dsr']:.1%}")
    lines.append(f"  told apart from luck: {t['told_apart']}")
    for k, label in (("no_pattern", "no pattern"), ("planted", "a planted pattern")):
        v = r[k]
        lines.append(f"  {v['histories']} simulated histories, {label}: {v['passed']} pass the 5% test, "
                     f"{v['told_apart']} told apart")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Test the currency score against random rankings")
    ap.add_argument("--out", type=Path, help="write the result here")
    ap.add_argument("--workers", type=int, default=max(1, min(16, (os.cpu_count() or 2) - 2)))
    args = ap.parse_args(argv)
    from . import config, runinfo
    from .evaluation import EVAL_TODAY
    from .warehouse import build
    raw = list(sys.argv[1:] if argv is None else argv)
    started = runinfo.record(" ".join(["python -m equity_desk.currency_chance", *raw]))
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn")) as pool:
        r = {"run": started, "test": summary(con), "no_pattern": null_rates(pool=pool.map),
             "planted": null_rates(100, edge=0.1, pool=pool.map)}
    print(report(r))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(r, indent=1) + "\n")


if __name__ == "__main__":
    main()
