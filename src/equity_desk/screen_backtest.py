"""Test a screen on past prices: has sorting companies on a multiple separated
their later returns?

The ranking and the holding returns are dbt SQL:

  mart.screen_ranks      every company at every month end on P/E, EV/EBIT and
                         EV/revenue as known that day: its rank and third, or
                         the reason it has no multiple
  mart.screen_holdings   what each ranked company returned while held
  mart.screen_months     each third's month before costs, and the share of its
                         value traded at each rebalance

This module charges the cost, compounds the months and describes the gap
between the cheapest and the most expensive third. With V the value of a group
before a month's trading, T the traded share (bought plus sold) and c the cost
per side:

    V(next mark) = V x (1 - c x T) x (1 + month_return)

Every group, the equal-weight average of all ranked companies included, pays
the cost the same way; the groups are not sold at the end.

The gap of a month is the cheapest third's return less the most expensive
third's, both after costs. Its t-statistic is mean / (sd / sqrt(months)), with
sd the sample standard deviation: how many standard errors the average gap is
from zero. Below T_CLEAR in size the section says that the gap cannot be told
apart from zero.

What this cannot remove: the 100 companies were picked in 2026 because they
are large in 2026 (universe.py). Companies that failed, shrank or were bought
are missing, so every group's return is flattered. No multiple is ranked as
the best one, and a holding that is still running is left out, so the section
never lists what the screen would hold now (docs/ROADMAP.md, "Design changes").
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

from .multiples_history import LABELS

FREQUENCIES = (("monthly", "Monthly"), ("quarterly", "Quarterly"), ("yearly", "Yearly"))
GROUPS = (("1", "Cheapest third"), ("2", "Middle third"), ("3", "Most expensive third"),
          ("all", "All ranked, equal weight"))
GROUP_NAMES = dict(GROUPS)
CHEAP, DEAR = "1", "3"

DEFAULT_MULTIPLE, DEFAULT_FREQUENCY, DEFAULT_COST = "pe", "monthly", 10.0
MAX_COST = 200.0             # basis points per side
MIN_RANKED = 30              # a rebalance with fewer ranked companies is not drawn
START = 100.0                # what each curve starts at
T_CLEAR = 2.0                # about the 5% level for a hundred months


@dataclass(frozen=True)
class Month:
    start: date                     # the first trading day of the holding month
    end: date                       # the first trading day of the next one
    rebalance: date                 # the ranking date of the companies held
    ranked: int
    traded: dict[str, float]        # group -> share of its value bought plus sold at `start`
    returns: dict[str, float]       # group -> return after costs
    values: dict[str, float]        # group -> value at `end`, before that day's trading

    @property
    def gap(self) -> float:
        return self.returns[CHEAP] - self.returns[DEAR]


@dataclass(frozen=True)
class Gap:
    """The monthly gap between the cheapest and the most expensive third."""
    cost_bps: float
    n: int
    mean: float
    sd: float | None
    t: float | None

    @property
    def clear(self) -> bool:
        return self.t is not None and abs(self.t) >= T_CLEAR


@dataclass(frozen=True)
class Year:
    year: int
    months: int
    returns: dict[str, float]

    @property
    def gap(self) -> float:
        return self.returns[CHEAP] - self.returns[DEAR]


@dataclass(frozen=True)
class Result:
    multiple: str
    frequency: str
    cost_bps: float | None
    problem: str | None = None
    months: list[Month] = field(default_factory=list)
    skipped: list[tuple[date, int]] = field(default_factory=list)   # rebalances not drawn
    gap: Gap | None = None
    gap_double: Gap | None = None          # the same at twice the cost

    @property
    def label(self) -> str:
        return LABELS[self.multiple]

    @property
    def rebalances(self) -> list[date]:
        return sorted({m.rebalance for m in self.months})

    def value(self, group: str) -> float:
        return self.months[-1].values[group]

    def per_year(self, group: str) -> float:
        """The constant yearly rate that gives the same end value."""
        days = (self.months[-1].end - self.months[0].start).days
        return (self.value(group) / START) ** (365.25 / days) - 1

    def drawdown(self, group: str) -> tuple[float, date]:
        """The deepest fall from the highest earlier mark, and its date. On
        the monthly marks; a fall within a month can be deeper."""
        peak, worst = START, (0.0, self.months[0].start)
        for m in self.months:
            v = m.values[group]
            peak = max(peak, v)
            if v / peak - 1 < worst[0]:
                worst = (v / peak - 1, m.end)
        return worst

    def turnover(self, group: str) -> float | None:
        """The share of the group replaced at an average rebalance: half of
        what is bought plus sold. The first purchase replaces nothing."""
        later = [m.traded[group] / 2 for before, m in zip(self.months, self.months[1:])
                 if m.rebalance != before.rebalance]
        return sum(later) / len(later) if later else None

    @property
    def years(self) -> list[Year]:
        """Each calendar year, a month counted in the year it starts in."""
        out = []
        for y in sorted({m.start.year for m in self.months}):
            ms = [m for m in self.months if m.start.year == y]
            out.append(Year(y, len(ms), {g: math.prod(1 + m.returns[g] for m in ms) - 1
                                         for g in GROUP_NAMES}))
        return out


def gap_of(months: list[Month], cost_bps: float) -> Gap:
    d = [m.gap for m in months]
    n = len(d)
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) if n > 1 else None
    return Gap(cost_bps, n, mean, sd, mean / (sd / math.sqrt(n)) if sd else None)


def compound(rows: list[dict], cost_bps: float) -> list[Month]:
    """The months of mart.screen_months (one dict per group and month, in
    order) compounded from START after costs. The first month buys everything,
    whatever the mart's traded share says: an earlier holding was not drawn."""
    cost = cost_bps / 10_000
    values = {g: START for g in GROUP_NAMES}
    by_month: dict[date, dict[str, dict]] = {}
    for r in rows:
        by_month.setdefault(r["month_start"], {})[r["grp"]] = r
    out: list[Month] = []
    for start in sorted(by_month):
        groups = by_month[start]
        traded = {g: 1.0 if not out else r["traded"] for g, r in groups.items()}
        returns = {g: (1 - cost * traded[g]) * (1 + r["month_return"]) - 1
                   for g, r in groups.items()}
        values = {g: values[g] * (1 + returns[g]) for g in returns}
        first = groups["all"]
        out.append(Month(start, first["month_end"], first["rank_date"], first["ranked_companies"],
                         traded, returns, values))
    return out


def problem_of(multiple: str, frequency: str, cost_bps) -> str | None:
    if multiple not in LABELS:
        return "Choose P/E, EV/EBIT or EV/revenue."
    if frequency not in dict(FREQUENCIES):
        return "Choose a monthly, quarterly or yearly rebalance."
    if not isinstance(cost_bps, (int, float)) or not 0 <= cost_bps <= MAX_COST:
        return f"Cost per side must be a number from 0 to {MAX_COST:.0f} basis points."
    return None


def run(con, multiple: str = DEFAULT_MULTIPLE, frequency: str = DEFAULT_FREQUENCY,
        cost_bps: float = DEFAULT_COST, min_ranked: int = MIN_RANKED) -> Result:
    """The screen's test on the stored history. A rebalance with fewer than
    min_ranked ranked companies is not drawn; since a curve cannot jump over a
    gap, the test is the unbroken run of rebalances after the last such one."""
    problem = problem_of(multiple, frequency, cost_bps)
    if problem:
        return Result(multiple, frequency, None, problem)
    cur = con.execute("SELECT grp, rank_date, month_start, month_end, ranked_companies, "
                      "month_return, traded FROM mart.screen_months "
                      "WHERE multiple = ? AND frequency = ? ORDER BY month_start, grp",
                      [multiple, frequency])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    short = max((r["rank_date"] for r in rows if r["ranked_companies"] < min_ranked), default=None)
    skipped = sorted({(r["rank_date"], r["ranked_companies"]) for r in rows
                      if short and r["rank_date"] <= short})
    rows = [r for r in rows if not short or r["rank_date"] > short]
    if not rows:
        return Result(multiple, frequency, cost_bps,
                      f"No finished holding with at least {min_ranked} companies that have a "
                      f"{LABELS[multiple]}, so nothing is drawn.", skipped=skipped)
    months = compound(rows, cost_bps)
    return Result(multiple, frequency, cost_bps, None, months, skipped, gap_of(months, cost_bps),
                  gap_of(compound(rows, 2 * cost_bps), 2 * cost_bps))


# ------------------------------------------------------------------ one rebalance's members

@dataclass(frozen=True)
class Members:
    rank_date: date
    start: date
    end: date
    ranked: list[dict]        # ticker, name, value, rank, third, filing dates, holding_return
    left_out: list[dict]      # ticker, name, reason


def members(con, multiple: str, frequency: str, rank_date: date) -> Members | None:
    """Who was in each third at one finished rebalance and who was left out;
    None when the date is not one (a holding still running has no row)."""
    cur = con.execute("""
        SELECT h.ticker, c.name, h.value, h.rank, h.third, r.basis, r.period_end,
               r.figures_known_from, r.shares_filed, h.holding_return, h.start_date, h.end_date
        FROM mart.screen_holdings h
        JOIN mart.screen_ranks r USING (multiple, rank_date, ticker)
        JOIN staging.stg_companies c ON c.ticker = h.ticker
        WHERE h.multiple = ? AND h.frequency = ? AND h.rank_date = ? ORDER BY h.rank""",
                      [multiple, frequency, rank_date])
    cols = [d[0] for d in cur.description]
    ranked = [dict(zip(cols, r)) for r in cur.fetchall()]
    if not ranked:
        return None
    left = con.execute("""
        SELECT r.ticker, c.name, r.reason FROM mart.screen_ranks r
        JOIN staging.stg_companies c ON c.ticker = r.ticker
        WHERE r.multiple = ? AND r.rank_date = ? AND r.third IS NULL ORDER BY r.reason, r.ticker""",
                       [multiple, rank_date]).fetchall()
    return Members(rank_date, ranked[0]["start_date"], ranked[0]["end_date"], ranked,
                   [dict(zip(("ticker", "name", "reason"), r)) for r in left])

