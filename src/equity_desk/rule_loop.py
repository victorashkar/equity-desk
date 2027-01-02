"""An idea written as a sentence (rule_text.py), tested, questioned and
rewritten at most three times, on the prices before the holdout only.

One version at a time:

  1. the version runs through rules_backtest.simulate and is counted among the
     settings tried on its symbol (holdout.RuleLog), before anything about it
     is shown, so the deflated Sharpe ratio of chance.py pays for it;
  2. the skeptic (`questions`) asks five things in a fixed order and lists the
     ones the version fails:
       trades       fewer than 30 trades
       hold         ended no higher than buy and hold, after costs
       chance       not told apart from chance (chance.py: 1,000 random rules,
                    1,000 shuffled orders, the deflated Sharpe ratio)
       cost         at twice the cost it fails one of the two above
       one trade    one trade made more than half of the profit, or there is none
  3. no failure: the idea survives. Otherwise the critic (`rewrite`) looks up the
     first failure in TABLE and changes the one condition or setting named there
     by one step, and the next version starts at 1.

It ends with a version that fails nothing, after MAX_REWRITES rewrites, or when
the table has no step left that gives a version not tried before. The critic
never searches: it does not run two steps and keep the better one.

The table. "Quicker" makes a condition hold more readily, "slower" less:

  failure     what is changed                                            how
  trades      the buy condition that held at the fewest closes           quicker
  hold        the sell condition that held at the most closes            slower
  chance      the buy condition that held at the most closes             slower
  cost        the stop's distance                                        + 1 ATR
  one trade   the sell condition that held at the fewest closes          quicker

  one step    quicker                                 slower
  crossing    "crosses above" becomes "is above"      (the step of its indicator)
  average     half the days of the longer one         twice the days (2 to 250)
  RSI         its level 10 points nearer              10 points further (10 to 90)
  MACD        against zero becomes against its signal the reverse
  Bollinger   the next band nearer                    the next band further
  ATR         its level 1 point nearer                1 point further (1 to 20%)

When the condition named has no step, the next one in the same order is taken.

A dropped idea cannot be handed in again for three more rewrites: a sentence that
was already a version on the same prices returns what was found then. A reader can
still write a new idea after seeing an old one fail. It starts with every earlier
setting counted against it.

What "survives" means: this rule did well on the first three quarters of one price
history. The sealed last quarter is not read here; opening it stays a separate
step (holdout.py).

Run:  python -m equity_desk.rule_loop --symbol KO "buy when ..., sell when ..."   (reads it back)
      ... the same with --confirm                                                 (runs it)
      python -m equity_desk.rule_loop --out results/rule_loop.json    (the false pass rate)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date
from multiprocessing import get_context
from pathlib import Path

from . import chance as ch
from . import indicators as ind
from . import rule_text as rt
from . import rules_backtest as rb

MAX_REWRITES = 3
ONE_TRADE = 0.5               # the share of the profit one trade may make
TRADES, HOLD, CHANCE, COST, SINGLE = "trades", "hold", "chance", "cost", "one trade"
LABELS = {TRADES: "Too few trades", HOLD: "No better than buy and hold after costs",
          CHANCE: "Not told apart from chance", COST: "Fails at twice the cost",
          SINGLE: "One trade earns most of the profit"}
SURVIVING, DROPPED = "surviving", "dropped"


# ------------------------------------------------------------------ the skeptic

@dataclass(frozen=True)
class Check:
    key: str
    passed: bool
    text: str                     # what was found, with its numbers


def _usd(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.2f}"


def _plural(n: int) -> str:
    return f"{n:,} trade{'' if n == 1 else 's'}"


def dearer(bars: Sequence[rb.Bar], dividends: Mapping[date, float], r: rb.Result) -> rb.Result:
    """The same run at twice the cost."""
    s = replace(r.settings, cost_bps=ch.STRESS * r.settings.cost_bps)
    start = next(i for i, b in enumerate(bars) if b.date == r.days[0].date)
    return rb.simulate(bars, dividends, rb.signals(bars, r.rule, s), s, start)


def _chance_text(p: ch.Placed, dsr: float, trials: int) -> str:
    return (f"{p.random_as_good:,} of {len(p.random):,} random rules and {p.shuffled_as_good:,} of "
            f"{len(p.shuffled):,} shuffled orders did as well (at most 5% may), and the deflated Sharpe "
            f"ratio is {dsr:.1%} for {trials:,} setting{'' if trials == 1 else 's'} tried (95% is "
            "needed)")


def questions(r: rb.Result, dear: rb.Result, c: ch.Chance | None, v: ch.Verdict | None
              ) -> list[Check]:
    """The five checks, in the order the critic reads them."""
    n = len(r.trades)
    none = "It made no trade, so there is nothing to tell apart."
    best = max(r.trades, key=lambda t: t.profit, default=None)
    ahead = dear.final > dear.hold_final
    if r.profit <= 0:
        single = f"There is no profit to share out: the trades made {_usd(r.profit)} together."
    else:
        single = (f"The best trade, bought {best.fill_date}, made {_usd(best.profit)} and all trades "
                  f"together {_usd(r.profit)}, so it made {best.profit / r.profit:.1%} of the profit (at "
                  f"most {ONE_TRADE:.0%} may be one trade's).")
    bps = ch.STRESS * r.settings.cost_bps
    return [
        Check(TRADES, n >= ch.FEW_TRADES, f"{_plural(n)}; at least {ch.FEW_TRADES} are needed."),
        Check(HOLD, r.final > r.hold_final,
              f"The rule ended at {_usd(r.final)}, buy and hold at {_usd(r.hold_final)}, both after "
              "costs."),
        Check(CHANCE, bool(v and v.passes), none if c is None else
              f"{_chance_text(c.base, v.dsr, v.trials)}."),
        Check(COST, bool(v and v.passes_stress and ahead), none if c is None else
              f"At {bps:g} basis points a side the rule ended at {_usd(dear.final)}, buy and hold at "
              f"{_usd(dear.hold_final)}; {_chance_text(c.stress, v.dsr_stress, v.trials)}."),
        Check(SINGLE, r.profit > 0 and best.profit <= ONE_TRADE * r.profit, single)]


# ------------------------------------------------------------------ the critic's steps

QUICKER, SLOWER = "quicker", "slower"
# failure: (part, which condition by the closes it held at, step), or the stop.
TABLE = {TRADES: ("buy", "fewest", QUICKER), HOLD: ("sell", "most", SLOWER),
         CHANCE: ("buy", "most", SLOWER), COST: None, SINGLE: ("sell", "fewest", QUICKER)}
WHY = {
    TRADES: "The buy condition that held at the fewest closes holds the trades down, so it is made to "
            "hold more readily.",
    HOLD: "The rule leaves too early to keep up with holding, so the sell condition that held at the "
          "most closes is made to hold less readily.",
    CHANCE: "The purchases are timed no better than at random, so the buy condition that held at the "
            "most closes, and so chose least, is made stricter.",
    COST: "The costs take what the rule earns, so the stop is set one ATR further away: smaller "
          "positions, sold by the stop less often.",
    SINGLE: "The profit rests on one long trade, so the sell condition that held at the fewest closes "
            "is made to hold more readily."}
RSI_STEP, RSI_RANGE = 10, (10, 90)
ATR_STEP, ATR_RANGE = 1, (1, 20)
LONGEST = rt.PERIODS[1]


def step(c: rt.Cond, way: str) -> rt.Cond | None:
    """One step of the table on one condition; None when it has none."""
    if way == QUICKER and c.crossing:
        return replace(c, op=rt.ABOVE if c.op == rt.UP else rt.BELOW)
    more = way == QUICKER
    if isinstance(c.right, float) and rt.kind(c.left) in (rt.LEVEL, rt.RANGE):
        size, (lo, hi) = ((RSI_STEP, RSI_RANGE) if rt.kind(c.left) == rt.LEVEL
                          else (ATR_STEP, ATR_RANGE))
        # Above a level: a lower one is met sooner. Below one: a higher one is.
        new = c.right + (-size if c.upward == more else size)
        return replace(c, right=new) if lo <= new <= hi else None
    if rt.kind(c.left) in (rt.MOMENTUM, rt.HIST):
        if way == SLOWER and (c.right == rt.SIGNAL and c.left == rt.MACD or c.left == rt.HISTOGRAM):
            return replace(c, left=rt.MACD, right=0.0)
        if way == QUICKER and c.left == rt.MACD and c.right == 0:
            return replace(c, right=rt.SIGNAL)
        return None
    averages = [t for t in (c.left, c.right) if t.name in ("sma", "ema")]
    if averages:
        longer = max(averages, key=lambda t: t.n)
        days = longer.n // 2 if more else longer.n * 2
        others = [t.n for t in averages if t is not longer]
        # The longer of two averages stays the longer one, or the condition would turn round.
        if not max([rt.PERIODS[0] - 1, *others]) < days <= LONGEST:
            return None
        new = replace(longer, n=days)
        return replace(c, left=new) if longer is c.left else replace(c, right=new)
    bands = [t for t in (c.left, c.right) if t in rt.BANDS]
    if len(bands) == 1:
        # The close above a band: a lower band is met sooner; below it: a higher one.
        over = c.upward == (c.right is bands[0])
        at = rt.BANDS.index(bands[0]) + (-1 if over == more else 1)
        if 0 <= at < len(rt.BANDS):
            new = rt.BANDS[at]
            return replace(c, left=new) if c.left is bands[0] else replace(c, right=new)
    return None


@dataclass(frozen=True)
class Change:
    """One thing changed: a condition of one part, or the stop."""
    check: str                    # the failure it answers
    where: str                    # "buy condition", "sell condition" or "stop"
    old: str
    new: str
    why: str


def held_at(logic: rt.Logic, bars: Sequence[rb.Bar], start: int) -> dict[tuple[str, int], int]:
    """At how many closes of the test each condition held on its own."""
    of = rt.series([b.close for b in bars], [b.high for b in bars], [b.low for b in bars])
    return {(side, k): sum(bool(rt.holds(c, of, i)) for i in range(start, len(bars)))
            for side in ("buy", "sell") for k, c in enumerate(getattr(logic, side).conds)}


def rewrites(failure: str, logic: rt.Logic, s: rb.Settings, held: Mapping[tuple[str, int], int]):
    """The table's steps for one failure, in order: (rule, settings, change)."""
    if TABLE[failure] is None:
        new = s.stop_atr + 1
        if new <= rb.BOUNDS["stop_atr"][2]:
            yield logic, replace(s, stop_atr=new), Change(
                failure, "stop", f"{s.stop_atr:g} ATRs under the purchase",
                f"{new:g} ATRs under the purchase", WHY[failure])
        return
    side, which, way = TABLE[failure]
    part: rt.Part = getattr(logic, side)
    sign = 1 if which == "fewest" else -1
    for k in sorted(range(len(part.conds)), key=lambda k: (sign * held[side, k], k)):
        new = step(part.conds[k], way)
        if new is None or new in part.conds:
            continue
        conds = (*part.conds[:k], new, *part.conds[k + 1:])
        changed = replace(logic, **{side: replace(part, conds=conds)})
        # The sentence must be one the grammar itself would accept.
        if rt.parse(rt.sentence(changed)) == changed:
            yield changed, s, Change(failure, f"{side} condition", rt.cond_text(part.conds[k]),
                                     rt.cond_text(new), WHY[failure])


# ------------------------------------------------------------------ the loop

@dataclass(frozen=True)
class Version:
    """One setting tried, and everything shown about it."""
    number: int
    sentence: str
    code: str
    settings: rb.Settings
    change: Change | None         # from the version before; None for the first
    checks: tuple[Check, ...]
    trades: int
    final: float
    hold_final: float
    sharpe: float                 # a day; 0 without a trade
    trials: int                   # settings tried on the symbol by then, this one included

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    @classmethod
    def read(cls, d: dict) -> Version:
        """From the rule log's JSON."""
        return cls(**{**d, "settings": rb.Settings(**d["settings"]),
                      "change": d["change"] and Change(**d["change"]),
                      "checks": tuple(Check(**c) for c in d["checks"])})


@dataclass(frozen=True)
class Idea:
    versions: tuple[Version, ...]
    status: str
    ended_by: str | None          # the check the last version failed first
    reason: str                   # why the loop stopped
    id: int | None = None
    symbol: str = ""
    period: str = rb.DEFAULT_PERIOD
    started_at: str = ""
    again: int | None = None      # the version a repeated sentence had been

    @classmethod
    def read(cls, d: dict) -> Idea:
        return cls(tuple(Version.read(v) for v in d["versions"]), d["status"], d["ended_by"],
                   d["reason"], d["id"], d["symbol"], d["period"], d["started_at"])


Try = Callable[[rb.Result], list[float]]


def pursue(bars: Sequence[rb.Bar], dividends: Mapping[date, float], symbol: str, logic: rt.Logic,
           settings: rb.Settings, period: str, tried: Try,
           keep: Callable[[rb.Result, Version], None] = lambda r, v: None,
           n: int = ch.RANDOM_RULES) -> Idea | str:
    """The loop on the given prices, which must end before the holdout. `tried`
    counts a result and returns the Sharpe ratio of every setting so far; `keep`
    stores a version. The reason when the idea cannot be run at all."""
    r = rb.run_bars(bars, dividends, symbol, rb.written(logic), settings, period)
    if r.problem:
        return r.problem
    versions: list[Version] = []
    seen, change = {(logic, settings)}, None
    for number in range(1, MAX_REWRITES + 2):
        sharpes = tried(r)
        c = ch.place(bars, dividends, r, n)
        v = c and ch.judge(c, sharpes)
        version = Version(number, r.rule.key, rt.code(logic), settings, change,
                          tuple(questions(r, dearer(bars, dividends, r), c, v)), len(r.trades),
                          r.final, r.hold_final, ch.sharpe_of(r) or 0.0, len(sharpes))
        keep(r, version)
        versions.append(version)
        if not version.failures:
            return Idea(tuple(versions), SURVIVING, None, "It failed none of the five checks.")
        first = version.failures[0].key
        if number > MAX_REWRITES:
            return Idea(tuple(versions), DROPPED, first,
                        f"Three rewrites are the most, and version {number} still fails a check.")
        start = next(i for i, b in enumerate(bars) if b.date == r.days[0].date)
        for new, s, what in rewrites(first, logic, settings, held_at(logic, bars, start)):
            if (new, s) in seen:
                continue
            again = rb.run_bars(bars, dividends, symbol, rb.written(new), s, period)
            if again.problem is None:      # an average too long for the history is passed over
                break
        else:
            return Idea(tuple(versions), DROPPED, first,
                        "The table has no step left for this check that was not tried before.")
        logic, settings, change, r = new, s, what, again
        seen.add((logic, settings))
    raise AssertionError("unreachable: the last round returns")


def run(con, log, symbol: str, text: str, settings: rb.Settings = rb.Settings(),
        period: str = rb.DEFAULT_PERIOD) -> Idea | str:
    """Pursue a confirmed sentence on one stored symbol and log every version
    (`log`: holdout.RuleLog). The reason when nothing was run."""
    from .holdout import setting_key
    logic = rt.parse(text)
    if isinstance(logic, rt.Refusal):
        return logic.message
    problems = settings.problems()
    if problems:
        return " ".join(problems)
    bars, dividends = rb.load(con, symbol)
    if not bars:
        return f"No stored price for {symbol or 'this company'}, so there is nothing to test."
    through = bars[-1].date
    known = log.idea_with(symbol, setting_key(rb.written(logic), settings, period), through)
    if known:
        idea = next(Idea.read(d) for d in log.ideas() if d["id"] == known[0])
        return replace(idea, again=known[1])
    at: list[int] = []

    def tried(r: rb.Result) -> list[float]:
        # A version without a trade counts as a Sharpe ratio of 0.
        return log.try_setting(r, idle=0.0)

    def keep(r: rb.Result, v: Version) -> None:
        if not at:
            at.append(log.start_idea(symbol, period, through))
        log.add_version(at[0], v.number, setting_key(r.rule, r.settings, r.period), asdict(v))
    idea = pursue(bars, dividends, symbol, logic, settings, period, tried, keep)
    if isinstance(idea, str):
        return idea
    log.end_idea(at[0], idea.status, idea.ended_by, idea.reason)
    return next(Idea.read(d) for d in log.ideas() if d["id"] == at[0])


# ------------------------------------------------------------------ prices with no pattern

# The ideas of the false pass rate: the four fixed rules, the example of the
# section, and one or more for every other indicator and word of the grammar.
IDEAS = (
    *(t.format(low=ind.RSI_OVERSOLD, high=ind.RSI_OVERBOUGHT) for t in rb.AS_SENTENCES.values()),
    "buy when the close is above the 100-day average and RSI is below 60, sell when MACD falls below its "
    "signal",
    "buy when the close rises above the 20-day exponential average, sell when it falls below the 20-day "
    "exponential average",
    "buy when the close is below the lower Bollinger band, sell when the close is above the middle "
    "Bollinger band",
    "buy when MACD is above zero and the ATR is below 3% of the close, sell when MACD is below zero",
    "buy when RSI rises above 50, sell when RSI falls below 40 or the close is below the 50-day average",
    "buy when the MACD histogram is above zero or RSI is below 30, sell when RSI is above 70",
)
NULL_SERIES, NULL_CLOSES = 100, 1_882          # as many closes as a stock's history before its holdout
TREND_SERIES, TREND = 10, 0.005


def memory_log() -> Try:
    """Counts the settings of one simulated series."""
    sharpes: list[float] = []

    def tried(r: rb.Result) -> list[float]:
        sharpes.append(ch.sharpe_of(r) or 0.0)
        return list(sharpes)
    return tried


def simulated_idea(job: tuple[int, int, int, float]) -> dict:
    """One idea on one simulated series of its own: (seed, which idea, closes, trend)."""
    seed, which, closes, trend = job
    bars = ch.simulated_bars(seed, closes, trend=trend)
    idea = pursue(bars, {}, "simulated", rt.parse(IDEAS[which]), rb.Settings(), rb.DEFAULT_PERIOD,
                  memory_log())
    return {"seed": seed, "idea": which, "versions": len(idea.versions), "status": idea.status,
            "ended_by": idea.ended_by, "failed": [[c.key for c in v.failures] for v in idea.versions]}


def count(rows: Sequence[dict]) -> dict:
    """The rates, from the rows alone."""
    n = len(rows)
    passed = sum(r["status"] == SURVIVING for r in rows)
    return {"ideas": n, "versions": sum(r["versions"] for r in rows), "passed": passed,
            "rate": passed / n,
            "passed_first_version": sum(not r["failed"][0] for r in rows),
            "versions_by_idea": {k: sum(r["versions"] == k for r in rows)
                                 for k in range(1, MAX_REWRITES + 2)},
            "passed_the_chance_check_in_some_version": sum(
                any(CHANCE not in f for f in r["failed"]) for r in rows),
            "ended_by": {k: sum(r["ended_by"] == k for r in rows) for k in LABELS},
            "passed_by_idea": [sum(r["status"] == SURVIVING for r in rows if r["idea"] == k)
                               for k in range(len(IDEAS))]}


def simulated_rates(pool=map, series: int = NULL_SERIES) -> dict:
    """The whole loop on prices without a pattern, where every pass is a false
    one, and on prices with a planted trend, to show that it can pass."""
    null = list(pool(simulated_idea, [(20_000 + 100 * i + k, k, NULL_CLOSES, 0.0)
                                      for i in range(series) for k in range(len(IDEAS))]))
    trend = list(pool(simulated_idea, [(90_000 + 100 * i + k, k, NULL_CLOSES, TREND)
                                       for i in range(TREND_SERIES) for k in range(len(IDEAS))]))
    return {"ideas": list(IDEAS), "closes": NULL_CLOSES, "no_pattern": {**count(null), "rows": null},
            "planted_trend": {"trend_a_day": TREND, **count(trend), "rows": trend}}


# ------------------------------------------------------------------ the command

def idea_text(idea: Idea) -> str:
    lines = []
    for v in idea.versions:
        if v.change:
            lines.append(f"  the critic changed the {v.change.where} for '{LABELS[v.change.check]}': "
                         f"{v.change.old} -> {v.change.new}")
        lines.append(f"version {v.number}: {v.sentence} ({_plural(v.trades)}, {_usd(v.final)} against "
                     f"{_usd(v.hold_final)}; {v.trials} settings tried)")
        lines += [f"    {'passes' if c.passed else 'FAILS '} {LABELS[c.key]}? {c.text}" for c in v.checks]
    ended = f", ended by '{LABELS[idea.ended_by]}'" if idea.ended_by else ""
    return "\n".join([*lines, f"{idea.status}{ended}. {idea.reason}",
                      "A simulation on past prices before the holdout, not advice."])


def report(r: dict) -> str:
    n, t = r["no_pattern"], r["planted_trend"]
    return (f"{n['passed']} of {n['ideas']} ideas ({n['rate']:.1%}) pass the whole loop on simulated "
            f"prices without a pattern, {n['versions']:,} versions; ended by "
            f"{', '.join(f'{LABELS[k].lower()} {v}' for k, v in n['ended_by'].items())}\n"
            f"{t['passed']} of {t['ideas']} pass on simulated prices with a planted trend of "
            f"{t['trend_a_day']:.1%} a day")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Test a rule written as a sentence, or the loop itself")
    ap.add_argument("sentence", nargs="?", help="the rule; without it, the loop on simulated prices")
    ap.add_argument("--symbol", default="KO")
    ap.add_argument("--confirm", action="store_true", help="run the sentence as it was read back")
    ap.add_argument("--out", type=Path, help="write the rates on simulated prices here")
    ap.add_argument("--workers", type=int, default=max(1, min(16, (os.cpu_count() or 2) - 2)))
    args = ap.parse_args(argv)
    from . import config, runinfo
    if args.sentence:
        from .evaluation import EVAL_TODAY
        from .holdout import RuleLog
        from .warehouse import build
        logic = rt.parse(args.sentence)
        if isinstance(logic, rt.Refusal):
            raise SystemExit(logic.message)
        print(f"Read as: {rt.sentence(logic)}\n{rt.code(logic)}\n")
        if not args.confirm:
            print("Nothing has been run. Add --confirm to run it.")
            return
        con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
        idea = run(con, RuleLog(config.RULE_LOG_DB), args.symbol, args.sentence)
        print(idea if isinstance(idea, str) else idea_text(idea))
        return
    raw = list(sys.argv[1:] if argv is None else argv)
    started = runinfo.record(" ".join(["python -m equity_desk.rule_loop", *raw]))
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn")) as pool:
        r = {"run": started, "level": ch.LEVEL, "max_rewrites": MAX_REWRITES, **simulated_rates(
            lambda f, jobs: pool.map(f, jobs, chunksize=2))}
    print(report(r))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(r, indent=1) + "\n")


if __name__ == "__main__":
    main()
