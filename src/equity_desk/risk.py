"""How the symbols of a watchlist have behaved: volatility, drawdown, beta
to SPY and pairwise correlation, computed in SQL over the stored daily
closes (mart.total_return_index).

Descriptive statistics of past prices only. None of them is a forecast, a
signal or advice.

Every figure is on total returns: the index reinvests each stored cash
dividend at its ex-date close (dividends.py), so a stock that pays one is
not made to look more volatile or deeper in drawdown on its ex-dates. A
symbol without dividends (crypto, a stock that pays none) has a total
return equal to its price return.

The window. A window of N years ends at the latest stored close of any
symbol in the list (`end`) and starts N calendar years earlier (`start`,
29 February going to 28 February). A daily return dated after `start` and
on or before `end` is in the window; its base is the close before it, so
the first return in the window is measured from the last close on or
before `start`. 'All stored' takes every stored close.

Daily return. r_t = ln(I_t / I_{t-1}), the log of the total return index
over its previous stored value: the previous trading day for a stock or an
ETF, the previous calendar day for crypto, which trades every day.

Volatility. The sample standard deviation of the daily log returns in the
window, annualised by the square root of the number of returns in a year:
x sqrt(252) for stocks and ETFs (about 252 trading days a year on US
exchanges) and x sqrt(365) for crypto (every calendar day trades). The rule
assumes the daily returns are independent, so their variance adds up over a
year.

Maximum drawdown. Inside the window the index is followed day by day with
its running maximum, MAX(I) OVER (ORDER BY date ROWS BETWEEN UNBOUNDED
PRECEDING AND CURRENT ROW); the drawdown on a day is I / running max - 1.
The maximum drawdown is the lowest of these; its trough is the day it is
reached (the first such day), its peak the last day on or before the trough
at which the index stood at that running maximum, and its recovery the
first day after the trough on which the index is back at or above the peak
(none when it has not been by the last close).

Beta to SPY (1 year). Always over the last year, whatever window is picked:
the least-squares slope of the symbol's daily log returns on SPY's,
REGR_SLOPE(r_symbol, r_SPY), on the dates both trade (see pairs below).

Pairs (correlation and beta). Two series are paired on the dates both have
a close; each return of the pair runs from the previous common date. A
crypto pair's weekend closes are dropped for a pairing with a stock, so its
Monday return runs from Friday's close, the same stretch the stock's does.
The correlation is CORR(r_a, r_b) of those returns in the window, with the
count of common returns shown beside it.

Not available. A statistic needs at least MIN_RETURNS (60) returns (for a
pair, common returns); fewer read 'not available' with the count and the
dates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from math import sqrt

from .watchlist import months_back

TABLE = "mart.total_return_index"
BENCHMARK = "SPY"
MIN_RETURNS = 60
BETA_YEARS = 1
# Returns in a year by asset class, the annualising rule.
PERIODS_PER_YEAR = {"stock": 252, "etf": 252, "crypto": 365}
# (key, label, years); None is every stored close.
WINDOWS = (("1y", "1 year", 1), ("3y", "3 years", 3), ("all", "All stored", None))
DEFAULT_WINDOW = "1y"


def periods_per_year(asset_class: str) -> int:
    return PERIODS_PER_YEAR.get(asset_class, 252)


def annualising_rule(asset_class: str) -> str:
    n = periods_per_year(asset_class)
    why = "every calendar day trades" if n == 365 else "about 252 trading days a year"
    return f"x sqrt({n}): {why}"


@dataclass(frozen=True)
class Window:
    key: str
    label: str
    start: date | None         # returns dated after this; None: every stored close
    end: date | None


def window(con, symbols: list[str], key: str = DEFAULT_WINDOW) -> Window:
    """The window of `key` ending at the list's latest stored close."""
    label, years = next(((lab, y) for k, lab, y in WINDOWS if k == key), (None, None))
    if label is None:
        raise ValueError(f"unknown window {key!r}")
    end = _latest(con, symbols)
    start = months_back(end, 12 * years) if (years and end) else None
    return Window(key, label, start, end)


def _latest(con, symbols: list[str]) -> date | None:
    if not symbols:
        return None
    return con.execute(f"SELECT MAX(date) FROM {TABLE} WHERE list_contains(?, symbol)",
                       [list(symbols)]).fetchone()[0]


def too_few(n: int, first, last, what: str = "daily returns") -> str:
    span = f" ({first} to {last})" if n else ""
    return (f"not available: {n} {what} in the window{span}; at least {MIN_RETURNS} are needed")


# ---------------------------------------------------------------- volatility

VOLATILITY_SQL = f"""
WITH daily AS (
    SELECT symbol, asset_class, date,
           LN(total_return_index
              / LAG(total_return_index) OVER (PARTITION BY symbol ORDER BY date)) AS r
    FROM {TABLE}
    WHERE list_contains($symbols, symbol)
)
SELECT symbol,
       ANY_VALUE(asset_class)                            AS asset_class,
       COUNT(r)                                          AS returns,
       MIN(date)                                         AS first_return,
       MAX(date)                                         AS last_return,
       AVG(r)                                            AS mean_daily,
       STDDEV_SAMP(r)                                    AS daily_sd,
       STDDEV_SAMP(r) * SQRT(CASE ANY_VALUE(asset_class) WHEN 'crypto' THEN 365 ELSE 252 END)
                                                         AS volatility
FROM daily
WHERE r IS NOT NULL
  AND ($start IS NULL OR date > $start)
  AND ($end IS NULL OR date <= $end)
GROUP BY symbol
"""


@dataclass(frozen=True)
class Volatility:
    symbol: str
    asset_class: str
    returns: int
    first: date | None
    last: date | None
    daily_sd: float | None
    value: float | None          # annualised; None below MIN_RETURNS
    reason: str | None


def volatilities(con, symbols: list[str], w: Window) -> dict[str, Volatility]:
    rows = con.execute(VOLATILITY_SQL, {"symbols": list(symbols), "start": w.start,
                                        "end": w.end}).fetchall()
    out = {}
    for s, cls, n, first, last, _, sd, vol in rows:
        ok = n >= MIN_RETURNS
        out[s] = Volatility(s, cls, n, first, last, sd, vol if ok else None,
                            None if ok else too_few(n, first, last))
    return out


# ---------------------------------------------------------------- drawdown

DRAWDOWN_SQL = f"""
WITH series AS (
    SELECT date, total_return_index AS idx
    FROM {TABLE}
    WHERE symbol = $symbol
      AND ($end IS NULL OR date <= $end)
      AND ($start IS NULL OR date >= COALESCE(
            (SELECT MAX(date) FROM {TABLE} WHERE symbol = $symbol AND date <= $start),
            (SELECT MIN(date) FROM {TABLE} WHERE symbol = $symbol)))
)
SELECT date, idx,
       MAX(idx) OVER (ORDER BY date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_max,
       idx / MAX(idx) OVER (ORDER BY date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) - 1
           AS drawdown
FROM series
ORDER BY date
"""

WORST_SQL = f"""
WITH dd AS ({DRAWDOWN_SQL}),
trough AS (
    SELECT date AS trough_date, idx AS trough_idx, running_max AS peak_idx, drawdown
    FROM dd ORDER BY drawdown, date LIMIT 1
)
SELECT t.drawdown, t.trough_date, t.trough_idx, t.peak_idx,
       (SELECT MAX(date) FROM dd WHERE date <= t.trough_date AND idx >= t.peak_idx) AS peak_date,
       (SELECT MIN(date) FROM dd WHERE date > t.trough_date AND idx >= t.peak_idx) AS recovery_date,
       (SELECT MAX(date) FROM dd) AS last_date
FROM trough t
"""


@dataclass(frozen=True)
class DrawdownPoint:
    date: date
    index: float
    running_max: float
    drawdown: float


@dataclass(frozen=True)
class Drawdown:
    depth: float                 # -0.25 = the index fell 25% below its peak
    peak_date: date | None
    peak_index: float
    trough_date: date | None
    trough_index: float
    recovery_date: date | None   # None: not back at the peak by last_date
    last_date: date

    @property
    def days_to_trough(self) -> int | None:
        return (self.trough_date - self.peak_date).days if self.peak_date else None

    @property
    def days_to_recover(self) -> int | None:
        if self.recovery_date is None or self.trough_date is None:
            return None
        return (self.recovery_date - self.trough_date).days

    @property
    def stretch_end(self) -> date | None:
        """Where the worst stretch ends: the recovery, or the last close."""
        return self.recovery_date or self.last_date


def drawdown_series(con, symbol: str, w: Window) -> list[DrawdownPoint]:
    rows = con.execute(DRAWDOWN_SQL, {"symbol": symbol, "start": w.start, "end": w.end}).fetchall()
    return [DrawdownPoint(*r) for r in rows]


def worst_drawdown(con, symbol: str, w: Window) -> Drawdown | None:
    row = con.execute(WORST_SQL, {"symbol": symbol, "start": w.start, "end": w.end}).fetchone()
    if row is None or row[0] is None:
        return None
    depth, trough, trough_idx, peak_idx, peak, recovery, last = row
    if depth >= 0:          # never below its running maximum
        return Drawdown(0.0, None, peak_idx, None, trough_idx, None, last)
    return Drawdown(depth, peak, peak_idx, trough, trough_idx, recovery, last)


# ---------------------------------------------------------------- pairs

PAIRS_SQL = f"""
WITH prices AS (
    SELECT symbol, date, total_return_index AS idx
    FROM {TABLE}
    WHERE list_contains($symbols, symbol) AND ($end IS NULL OR date <= $end)
),
common AS (           -- the dates both series have a close
    SELECT a.symbol AS a, b.symbol AS b, a.date, a.idx AS ia, b.idx AS ib
    FROM prices a JOIN prices b ON a.date = b.date AND a.symbol < b.symbol
),
returns AS (          -- each return from the previous common date
    SELECT a, b, date,
           LN(ia / LAG(ia) OVER w) AS ra,
           LN(ib / LAG(ib) OVER w) AS rb
    FROM common
    WINDOW w AS (PARTITION BY a, b ORDER BY date)
)
SELECT a, b, COUNT(ra) AS n, MIN(date) AS first_return, MAX(date) AS last_return,
       CORR(ra, rb) AS correlation,
       REGR_SLOPE(ra, rb) AS slope_a_on_b,
       REGR_SLOPE(rb, ra) AS slope_b_on_a
FROM returns
WHERE ra IS NOT NULL AND ($start IS NULL OR date > $start)
GROUP BY a, b
"""


@dataclass(frozen=True)
class Pair:
    a: str
    b: str
    returns: int                 # common daily returns in the window
    first: date | None
    last: date | None
    correlation: float | None    # None below MIN_RETURNS
    reason: str | None


def _pair_rows(con, symbols: list[str], start, end):
    return con.execute(PAIRS_SQL, {"symbols": list(symbols), "start": start,
                                   "end": end}).fetchall()


def correlations(con, symbols: list[str], w: Window) -> dict[tuple[str, str], Pair]:
    """Every pair of the list, keyed both ways round. A pair with no common
    date at all is left out (the matrix shows it as not available)."""
    out = {}
    for a, b, n, first, last, corr, _, _ in _pair_rows(con, symbols, w.start, w.end):
        ok = n >= MIN_RETURNS and corr is not None
        reason = None if ok else (
            too_few(n, first, last, "common daily returns") if n < MIN_RETURNS
            else "not available: one of the two did not move over the window")
        p = Pair(a, b, n, first, last, corr if ok else None, reason)
        out[(a, b)] = p
        out[(b, a)] = Pair(b, a, n, first, last, p.correlation, reason)
    return out


@dataclass(frozen=True)
class Beta:
    symbol: str
    value: float | None
    returns: int
    first: date | None
    last: date | None
    reason: str | None


def betas(con, symbols: list[str], end: date | None) -> dict[str, Beta]:
    """Each symbol's 1-year beta to SPY: the slope of its daily log returns on
    SPY's on the dates both trade, over the BETA_YEARS years to `end`."""
    out: dict[str, Beta] = {}
    if end is None:
        return out
    start = months_back(end, 12 * BETA_YEARS)
    stored = {r[0] for r in con.execute(f"SELECT DISTINCT symbol FROM {TABLE} WHERE symbol = ?",
                                        [BENCHMARK]).fetchall()}
    if BENCHMARK not in stored:
        return {s: Beta(s, None, 0, None, None, f"not available: {BENCHMARK} has no stored "
                                                 "closes") for s in symbols}
    rows = _pair_rows(con, sorted(set(symbols) | {BENCHMARK}), start, end)
    found = {}
    for a, b, n, first, last, _, slope_ab, slope_ba in rows:
        if BENCHMARK not in (a, b):
            continue
        other, slope = (a, slope_ab) if b == BENCHMARK else (b, slope_ba)
        found[other] = (n, first, last, slope)
    for s in symbols:
        if s == BENCHMARK:      # SPY on itself: a slope of exactly 1
            v = volatilities(con, [s], Window("beta", "1 year", start, end)).get(s)
            n, first, last = (v.returns, v.first, v.last) if v else (0, None, None)
            ok = n >= MIN_RETURNS
            out[s] = Beta(s, 1.0 if ok else None, n, first, last,
                          None if ok else too_few(n, first, last))
            continue
        n, first, last, slope = found.get(s, (0, None, None, None))
        ok = n >= MIN_RETURNS and slope is not None
        out[s] = Beta(s, slope if ok else None, n, first, last,
                      None if ok else too_few(n, first, last, f"daily returns in common with "
                                              f"{BENCHMARK} over the last year"))
    return out


# ---------------------------------------------------------------- the card

@dataclass(frozen=True)
class SymbolRisk:
    symbol: str
    asset_class: str
    volatility: Volatility
    drawdown: Drawdown | None
    beta: Beta | None

    @property
    def available(self) -> bool:
        return self.volatility.value is not None


@dataclass
class Risk:
    window: Window
    rows: list[SymbolRisk]
    pairs: dict[tuple[str, str], Pair] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)       # in the list, no stored close

    @property
    def symbols(self) -> list[str]:
        return [r.symbol for r in self.rows]

    def pair(self, a: str, b: str) -> Pair | None:
        return self.pairs.get((a, b))


def risk(con, symbols: list[str], key: str = DEFAULT_WINDOW) -> Risk:
    """Every statistic of the card for the symbols of one list, in list order."""
    w = window(con, symbols, key)
    vols = volatilities(con, symbols, w)
    bets = betas(con, list(vols), w.end)
    rows, missing = [], []
    for s in symbols:
        v = vols.get(s)
        if v is None:
            missing.append(s)
            continue
        dd = worst_drawdown(con, s, w) if v.value is not None else None
        rows.append(SymbolRisk(s, v.asset_class, v, dd, bets.get(s)))
    pairs = correlations(con, [r.symbol for r in rows], w) if len(rows) > 1 else {}
    return Risk(w, rows, pairs, missing)


def annualised(daily_sd: float, asset_class: str) -> float:
    """The annualising rule on its own, for the hand checks."""
    return daily_sd * sqrt(periods_per_year(asset_class))
