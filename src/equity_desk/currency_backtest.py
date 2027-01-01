"""Test the currency score on past rates: would holding the three highest-scored
currencies against the three lowest have gained or lost?

A simulation on stored figures. It has no broker and no orders, and the last
month it holds is one that has ended.

The rules, in order:

1. Ranking, at each month end, on mart.currency_scores as known that day. A
   currency is ranked when it has a score, a 3-month rate to set against the US
   one (its carry factor) and 14 daily changes known that day; otherwise it is
   left out with the reason. With fewer than six ranked, the month is spent in
   cash. Equal scores go in the order of the currency codes.
2. Size. `change` is the average absolute daily change of the dollar rate over
   the 14 newest changes known at the month end. The H.10 rates have one value
   a day and no high or low, so this is not an average true range (ATR).
       value = equity x risk_pct / change          (half of it under the brake)
   so each position moves by about risk_pct of equity on an average day. Units
   are cut to six decimals at the first rate after the month end.
3. Holding: from the first daily rate after the month end to the last one of
   the month that follows. Everything is closed there, also a currency that is
   held again, so each month stands alone and pays the cost in full.
4. Gain, in dollars, side +1 for the top three and -1 for the bottom three:
       exchange rate = side x units x (rate - opening rate)
       interest      = side x opening value x rate gap x calendar days / 360
       cost          = value x cost_bps / 10,000, on every opening and closing
   The rate gap is the currency's 3-month rate less the US one, as known at the
   month end, and stays fixed for the month. Every amount is rounded to the cent.
5. Brake, checked at every daily rate against the highest equity so far. At
   half_pct down, half of every position is closed at the next rate, and later
   months open at half size until a month end finds the drawdown smaller than
   that. At stop_pct down, everything is closed at the next rate and the run
   stays in cash. Nothing is opened after that.

The last quarter of the months is sealed (HOLDOUT_SHARE). load() asks the
database for nothing later than the last rate of the last open month;
load_sealed() is only for currency_chance.open_holdout, which records the
opening first.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from . import currencies as cu
from .rules_backtest import HOLDOUT_SHARE, START_CASH, cost_of, cut
from .rules_backtest import cents as _cents

SIDE = 3                      # currencies held on each side
CHANGE_DAYS = 14
DAY_COUNT = 360
MONTH_END, STOPPED = "month end", "drawdown stop"
HALF, STOP = "half size", "stop"


@dataclass(frozen=True)
class Settings:
    """Fixed before the first run of the test."""
    cost_bps: float | None = 2.0          # per side, on the value traded
    risk_pct: float | None = 0.10         # % of equity one position moves on an average day
    half_pct: float | None = 10.0         # drawdown at which the size is halved
    stop_pct: float | None = 20.0         # drawdown at which the run ends


BOUNDS = {"cost_bps": ("Cost per side", 0.0, 100.0, "bps"),
          "risk_pct": ("Daily move per position", 0.01, 0.5, "% of equity"),
          "half_pct": ("Half size at a drawdown of", 1.0, 90.0, "%"),
          "stop_pct": ("Stop at a drawdown of", 2.0, 95.0, "%")}


def problem_with(s: Settings) -> str | None:
    """Which setting is missing or out of range, in words."""
    for key, (label, low, high, unit) in BOUNDS.items():
        v = getattr(s, key)
        if v is None or not low <= v <= high:
            return f"{label} must be from {low:g} to {high:g} {unit}."
    if s.half_pct >= s.stop_pct:
        return "The drawdown that halves the size must be smaller than the one that stops the run."
    return None


@dataclass(frozen=True)
class Month:
    """One month end and the holding that follows it."""
    decided: date                          # the month end
    until: date                            # the next one
    ranked: tuple[str, ...]                # highest score first
    scores: Mapping[str, float]
    change: Mapping[str, float]            # average absolute daily change, 0.005 = 0.5%
    gap: Mapping[str, float]               # 3-month rate less the US one, % a year
    left_out: Mapping[str, str]            # currency: why it is not ranked
    missing: Mapping[str, str]             # currency: the factors its score lacks
    days: tuple[date, ...]                 # the daily rates of the holding
    rates: Mapping[str, tuple[float, ...]] # US dollars per unit on those days

    def can_hold(self, side: int = SIDE) -> bool:
        return len(self.ranked) >= 2 * side and len(self.days) >= 2

    @property
    def held(self) -> bool:
        return self.can_hold()


@dataclass
class Position:
    """One line of the ledger."""
    decided: date
    currency: str
    side: int                              # +1 held, -1 owed
    rank: int
    score: float
    change: float
    gap: float
    equity: float                          # at the decision
    half: bool                             # opened at half size
    opened: date
    open_rate: float
    units: float
    value: float
    cost: float
    left: float = 0.0                      # units still open
    value_left: float = 0.0                # their opening value
    fx: float = 0.0                        # gains so far; final once closed
    interest: float = 0.0
    done: tuple[float, float] = (0.0, 0.0) # fx and interest of the half closed early
    halved: date | None = None
    closed: date | None = None
    close_rate: float | None = None
    reason: str = ""

    @property
    def gain(self) -> float:
        return round(self.fx + self.interest - self.cost, 2)


@dataclass(frozen=True)
class Day:
    """One daily rate of the run; the gains are sums since its start."""
    date: date
    equity: float
    drawdown: float                        # 0 or below
    fx: float
    interest: float
    cost: float


@dataclass(frozen=True)
class Brake:
    """A limit passed: seen at one daily rate, acted on at the next."""
    kind: str                              # HALF or STOP
    seen: date
    drawdown: float
    acted: date | None                     # None: the positions were being closed anyway


@dataclass
class Result:
    settings: Settings
    months: list[Month]
    days: list[Day] = field(default_factory=list)
    month_equity: list[float] = field(default_factory=list)   # the start, then each month's end
    ledger: list[Position] = field(default_factory=list)
    brakes: list[Brake] = field(default_factory=list)
    problem: str | None = None

    @property
    def start(self) -> float:
        return self.month_equity[0]

    @property
    def final(self) -> float:
        return self.month_equity[-1]

    @property
    def total_return(self) -> float:
        return self.final / self.start - 1

    @property
    def worst(self) -> Day:
        return min(self.days, key=lambda d: (d.drawdown, d.date))

    @property
    def stopped(self) -> date | None:
        return next((b.seen for b in self.brakes if b.kind == STOP), None)

    def total(self, part: str) -> float:
        return round(sum(getattr(p, part) for p in self.ledger), 2)

    @property
    def months_held(self) -> int:
        return len({p.decided for p in self.ledger})

    @property
    def months_half(self) -> int:
        """Months opened at half size."""
        return len({p.decided for p in self.ledger if p.half})

    @property
    def returns(self) -> list[float]:
        """A month's return; 0 for a month in cash."""
        e = self.month_equity
        return [b / a - 1 for a, b in zip(e, e[1:])]

    @property
    def traded(self) -> float:
        """Value opened a month over equity at the decision, averaged over the
        months held, with the brake's halving taken out: the turnover the
        ranking itself asks for."""
        by: dict[date, float] = {}
        for p in self.ledger:
            by[p.decided] = by.get(p.decided, 0.0) + p.value / p.equity / (0.5 if p.half else 1)
        return sum(by.values()) / len(by) if by else 0.0


def cents(x: float) -> float:
    """To the cent, half a cent away from zero."""
    return math.copysign(_cents(abs(x)), x) + 0.0


# ------------------------------------------------------------------ the simulation

def _mark(p: Position, day: date, rate: float) -> None:
    p.fx = round(p.done[0] + cents(p.side * p.left * (rate - p.open_rate)), 2)
    p.interest = round(p.done[1] + cents(
        p.side * p.value_left * p.gap / 100 * (day - p.opened).days / DAY_COUNT), 2)


def _halve(p: Position, day: date, rate: float, bps: float) -> None:
    """Close half of the units at this rate; the rest runs on."""
    sold = cut(p.left / 2)
    value = cents(sold * p.open_rate)
    p.done = (cents(p.side * sold * (rate - p.open_rate)),
              cents(p.side * value * p.gap / 100 * (day - p.opened).days / DAY_COUNT))
    p.cost = round(p.cost + cost_of(cents(sold * rate), bps), 2)
    p.left, p.value_left, p.halved = cut(p.left - sold), round(p.value_left - value, 2), day


def _close(p: Position, day: date, rate: float, bps: float, reason: str) -> None:
    _mark(p, day, rate)
    p.cost = round(p.cost + cost_of(cents(p.left * rate), bps), 2)
    p.closed, p.close_rate, p.reason = day, rate, reason


def simulate(months: Sequence[Month], s: Settings, cash: float = START_CASH,
             order: Sequence[Sequence[str]] | None = None, side: int = SIDE) -> Result:
    """Run the rules above. `order` replaces each month's ranking, `side` the
    number of currencies held on each side."""
    r = Result(s, list(months), month_equity=[cash])
    r.days.append(Day(months[0].decided, cash, 0.0, 0.0, 0.0, 0.0))
    equity = peak = cash
    half = stopped = False

    def record(day: date) -> None:
        nonlocal equity, peak
        fx, interest, cost = (r.total(k) for k in ("fx", "interest", "cost"))
        equity = round(cash + fx + interest - cost, 2)
        peak = max(peak, equity)
        r.days.append(Day(day, equity, equity / peak - 1, fx, interest, cost))

    for i, m in enumerate(months):
        half = equity <= peak * (1 - s.half_pct / 100)
        ranked = m.ranked if order is None else order[i]
        held: list[Position] = []
        act = None                         # what the last daily rate decided
        for k, day in enumerate(m.days):
            last = k == len(m.days) - 1
            if k == 0 and m.can_hold(side) and not stopped:
                chosen = [*[(c, 1) for c in ranked[:side]], *[(c, -1) for c in ranked[-side:]]]
                for c, sign in chosen:
                    rate = m.rates[c][0]
                    target = equity * s.risk_pct / 100 / m.change[c] * (0.5 if half else 1)
                    units = cut(target / rate)
                    value = cents(units * rate)
                    held.append(Position(
                        m.decided, c, sign, ranked.index(c) + 1, m.scores[c], m.change[c], m.gap[c],
                        equity, half, day, rate, units, value, cost_of(value, s.cost_bps),
                        left=units, value_left=value))
                r.ledger += held
            elif held and (last or act == STOP):
                for p in held:
                    _close(p, day, m.rates[p.currency][k], s.cost_bps,
                           STOPPED if act == STOP else MONTH_END)
                held = []
            elif held:
                for p in held:
                    if act == HALF:
                        _halve(p, day, m.rates[p.currency][k], s.cost_bps)
                    _mark(p, day, m.rates[p.currency][k])
            act = None
            record(day)
            acted = m.days[k + 1] if held else None
            if stopped:
                continue
            if equity <= peak * (1 - s.stop_pct / 100):
                stopped, act = True, STOP
                r.brakes.append(Brake(STOP, day, equity / peak - 1, acted))
            elif not half and equity <= peak * (1 - s.half_pct / 100):
                half, act = True, HALF
                # A halving due at the month's last rate is overtaken by the close.
                r.brakes.append(Brake(HALF, day, equity / peak - 1,
                                      acted if held and k + 1 < len(m.days) - 1 else None))
        r.month_equity.append(equity)
    return r


# ------------------------------------------------------------------ the stored months

def open_months(n: int) -> int:
    """How many of n months come before the sealed ones."""
    return math.floor(n * (1 - HOLDOUT_SHARE))


def calendar(con) -> list[tuple[date, date]]:
    """(month end, next month end) of every holding that has ended, oldest
    first. Dates only. The last is the month before the one of the newest
    stored rate, which may still be running."""
    ends = [d for d, in con.execute(
        "SELECT DISTINCT month_end FROM mart.currency_scores ORDER BY month_end").fetchall()]
    newest = con.execute("SELECT max(period_end) FROM staging.stg_macro_values "
                         "WHERE concept = 'fx'").fetchone()[0]
    return [(a, b) for a, b in zip(ends, ends[1:]) if newest is not None and b < newest]


def _read(con, spans: Sequence[tuple[date, date]]) -> list[Month]:
    """The months of `spans`. Nothing decided after the last of them is asked
    for, and no rate after its holding ends."""
    if not spans:
        return []
    first, end, last = spans[0][0], spans[-1][0], spans[-1][1]
    rows: dict[date, dict[str, tuple]] = {}
    for m, *row in con.execute(
            "SELECT s.month_end, s.currency, s.score, s.missing, s.reason, f.value, f.reason "
            "FROM mart.currency_scores s JOIN mart.currency_factors f "
            "ON f.month_end = s.month_end AND f.currency = s.currency AND f.factor = 'carry' "
            "WHERE s.month_end BETWEEN ? AND ? ORDER BY s.month_end, s.currency",
            [first, end]).fetchall():
        rows.setdefault(m, {})[row[0]] = tuple(row[1:])
    seen: dict[str, list[tuple]] = {c: [] for c in cu.CODES}
    for c, day, value, since, until in con.execute(
            "SELECT currency, period_end, value, known_from, known_to FROM staging.stg_macro_values "
            "WHERE concept = 'fx' AND period_end <= ? ORDER BY currency, period_end, known_from",
            [last]).fetchall():
        seen[c].append((day, value, since, until))
    final = {c: {day: v for day, v, *_ in got} for c, got in seen.items()}      # as last revised
    every = sorted(set.intersection(*(set(f) for f in final.values())))
    out = []
    for decided, until in spans:
        scores, change, gap, left, missing = {}, {}, {}, {}, {}
        for c in cu.CODES:
            score, lacks, why, carry, no_carry = rows[decided][c]
            if lacks:
                missing[c] = lacks
            known = [v for day, v, a, b in seen[c] if a <= decided <= b][-CHANGE_DAYS - 1:]
            moves = [abs(y / x - 1) for x, y in zip(known, known[1:])]
            if score is None:
                left[c] = f"no score: {why}"
            elif carry is None:
                left[c] = f"no interest rate to set against the US one: {no_carry}"
            elif len(moves) < CHANGE_DAYS or not sum(moves):
                left[c] = f"fewer than {CHANGE_DAYS} daily changes known"
            else:
                scores[c], gap[c], change[c] = score, carry, sum(moves) / len(moves)
        days = tuple(d for d in every if decided < d <= until)
        out.append(Month(decided, until, tuple(sorted(scores, key=lambda c: (-scores[c], c))), scores,
                         change, gap, left, missing, days,
                         {c: tuple(final[c][d] for d in days) for c in cu.CODES}))
    return out


def load(con) -> list[Month]:
    """The months before the sealed ones, from the first that can be held."""
    spans = calendar(con)
    got = _read(con, spans[:open_months(len(spans))])
    while got and not got[0].held:
        got.pop(0)
    return got


def load_sealed(con) -> list[Month]:
    """The sealed months. Only for currency_chance.open_holdout, which records
    the opening first."""
    spans = calendar(con)
    return _read(con, spans[open_months(len(spans)):])


def run(con, s: Settings = Settings()) -> Result:
    """The test before the sealed months; `problem` says why there is none."""
    problem = problem_with(s)
    months = [] if problem else load(con)
    if not months:
        return Result(s, [], problem=problem or "No stored month has six currencies to rank.")
    return simulate(months, s)
