"""Similar past cases and what happened next.

A *case* is a moment in the stored history described by a few numbers, with
the price changes that followed it. There are two kinds:

- price setup: one symbol (stock, ETF or crypto pair) at the close of one day,
  described by six numbers computed only from closes up to that day:
    ret_1m      close / close one calendar month earlier - 1
    ret_3m      close / close three calendar months earlier - 1
    rsi_14      Wilder's 14-period RSI (indicators.py)
    sma50_gap   close / 50-period simple moving average - 1
    vol_1m      standard deviation of the last 20 daily log returns, annualised
                with sqrt(252) for stocks and ETFs and sqrt(365) for crypto
    boll_pct_b  (close - lower band) / (upper band - lower band), 20-period
                2-sigma Bollinger bands; 0 = on the lower band, 1 = on the upper
- company-year valuation: one company on the day its 10-K was filed, described
  by five numbers that use only the facts filed by that day (the same
  first-reported figures as the backtest, backtest.known_on) and the close on
  or before that day:
    earnings_yield   net income / market value of equity
    fcf_yield        (operating cash flow - capex) / market value of equity
    ev_to_revenue    (market value + debt - cash) / revenue
    operating_margin operating income / revenue
    revenue_growth   revenue / prior-year revenue - 1
  Market value is the close times the cover-page share count filed by that
  day, multiplied by every later split ratio (stored closes are split-adjusted).

What happened next: the forward return over 3, 6 and 12 calendar months,

    forward return = close on or before (case date + n months) / case close - 1

on the stored split-adjusted closes (dividends are not included). The end
date is moved back to the last close on or before it, as in watchlist.py; if
that close is more than a week before the end date, or the stored prices do
not reach the end date yet, the outcome is unknown (None).

Retrieval. Every number is winsorised at the 5th and 95th percentile and
turned into a z-score over all cases of its kind (peers.fit_scales, the same
standardisation as the peer graph), and the z-vectors go into a matrix: the
vector index. The distance between the current case and a past case is the
root mean square difference of their z-scores over the numbers both have,

    distance = sqrt( sum_i (zq_i - zc_i)^2 / shared )

so 0 is identical and 1 means the two differ by one standard deviation per
number on average. Euclidean distance is used rather than cosine because size
matters here: a +2% month and a +20% month point the same way but are not the
same setup. A company-year with one number missing is compared on the other
four (at least MIN_SHARED of them); a price setup always has all six.

No look-ahead. A past case is eligible only when it is dated before the
current case and its 3-month outcome was already known on the current case's
date (the end date of its 3-month window is on or before that date). The
6-month and 12-month statistics use only the neighbours whose own 6- or
12-month window had ended by then, so they can rest on fewer cases.

Overlap. Consecutive days of one symbol have nearly the same numbers and
nearly the same future, so the nearest neighbours are taken greedily by
distance, skipping a case when a closer one of the same symbol lies within
MIN_GAP_DAYS calendar days. The windows of neighbours of one symbol can still
overlap (a 12-month window spans several 30-day steps), which is one more
reason to read a small sample with care.

Statistics per horizon, over the neighbours whose outcome is known:
average and median forward return, win rate (share with a return above zero;
exactly zero is not a win), best and worst, the sample size and the number of
distinct symbols. Next to them, the base rate: the same average and win rate
over every eligible past case of the kind, so a reader can see whether the
similar cases did anything different from the market of the period. Fewer
than MIN_SAMPLE cases gives the warning "read it as a lead, not a result".

Historical analysis only: this looks at what followed similar moments in the
stored data. It places no orders and connects to no broker.
"""

from __future__ import annotations

import json
import math
import statistics
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from . import backtest, config
from . import indicators as ind
from .peers import Feature, Scale, fit_scales, standardise
from .prices import load_splits
from .watchlist import _close_on_or_before, months_back

HORIZONS = (("3m", 3, "3-month"), ("6m", 6, "6-month"), ("12m", 12, "12-month"))
MIN_SAMPLE = 30          # fewer known outcomes than this gives the small-sample warning
SMALL_SAMPLE_TEXT = "read it as a lead, not a result"
MAX_STALE_DAYS = 7       # the close used must be within a week of the date it stands for
MIN_GAP_DAYS = 30        # neighbours of one symbol at least this far apart
VOL_WINDOW = 20
PERIODS_PER_YEAR = {"stock": 252, "etf": 252, "crypto": 365}

PRICE_FEATURES = [
    Feature("ret_1m", "1-month return", "Price setup", "close / close one month earlier - 1"),
    Feature("ret_3m", "3-month return", "Price setup", "close / close three months earlier - 1"),
    Feature("rsi_14", "RSI 14", "Price setup", "Wilder's relative strength index, 14 periods"),
    Feature("sma50_gap", "Gap to 50-day SMA", "Price setup", "close / SMA(50) - 1"),
    Feature("vol_1m", "Volatility, 1 month", "Price setup",
            "stdev of the last 20 daily log returns x sqrt(periods per year)"),
    Feature("boll_pct_b", "Bollinger %B", "Price setup", "(close - lower band) / (upper - lower)"),
]
VALUATION_FEATURES = [
    Feature("earnings_yield", "Earnings yield", "Valuation", "Net income / market value"),
    Feature("fcf_yield", "FCF yield", "Valuation", "(Operating cash flow - capex) / market value"),
    Feature("ev_to_revenue", "EV / revenue", "Valuation", "(Market value + debt - cash) / revenue"),
    Feature("operating_margin", "Operating margin", "Valuation", "Operating income / revenue"),
    Feature("revenue_growth", "Revenue growth", "Valuation", "Revenue / prior-year revenue - 1"),
]
KINDS = {
    "price": {"features": PRICE_FEATURES, "k": 40, "min_shared": 6, "label": "price setup"},
    "valuation": {"features": VALUATION_FEATURES, "k": 10, "min_shared": 4,
                  "label": "company-year valuation"},
}


def months_forward(d: date, n: int) -> date:
    """The same day n calendar months later, clamped to the end of the month."""
    return months_back(d, -n)


@dataclass(frozen=True)
class Outcome:
    target: date      # case date + n months
    end_date: date    # the close used: last stored close on or before target
    end_close: float
    ret: float        # end_close / case close - 1


@dataclass
class Case:
    kind: str                                # "price" or "valuation"
    symbol: str
    date: date                               # setup day, or 10-K filing date
    close: float                             # close on (or last before) that date
    features: dict[str, float | None]
    outcomes: dict[str, Outcome | None]      # keys of HORIZONS
    label: str = ""
    detail: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        if self.kind == "valuation":
            return f"case:valuation:{self.symbol}:FY{self.detail['fiscal_year']}"
        return f"case:price:{self.symbol}:{self.date.isoformat()}"

    def known_by(self, horizon: str, day: date) -> bool:
        o = self.outcomes.get(horizon)
        return o is not None and o.target <= day


def forward_outcomes(dates: list[date], closes: list[float], i: int) -> dict[str, Outcome | None]:
    """3, 6 and 12-month forward returns from position i of a date-sorted series."""
    out: dict[str, Outcome | None] = {}
    for key, n, _ in HORIZONS:
        target = months_forward(dates[i], n)
        j = _close_on_or_before(dates, closes, target) if target <= dates[-1] else None
        if j is None or j <= i or (target - dates[j]).days > MAX_STALE_DAYS:
            out[key] = None
        else:
            out[key] = Outcome(target, dates[j], closes[j], closes[j] / closes[i] - 1)
    return out


def _back_return(dates, closes, i, months) -> float | None:
    start = months_back(dates[i], months)
    j = _close_on_or_before(dates, closes, start)
    if j is None or (start - dates[j]).days > MAX_STALE_DAYS:
        return None
    return closes[i] / closes[j] - 1


# ---------------------------------------------------------------- price setups

def price_series_cases(symbol: str, asset_class: str, dates: list[date],
                       closes: list[float]) -> list[Case]:
    """One case per stored close that has every setup number (after the
    warm-up: three months of history and 50 closes)."""
    rsi = ind.rsi(closes)
    sma50 = ind.sma(closes, ind.SMA_OVERLAY)
    boll = ind.bollinger(closes)
    logret = [None] + [math.log(closes[k] / closes[k - 1]) for k in range(1, len(closes))]
    ppy = PERIODS_PER_YEAR.get(asset_class, 252)
    out = []
    for i in range(len(closes)):
        r1, r3 = _back_return(dates, closes, i, 1), _back_return(dates, closes, i, 3)
        if None in (r1, r3, rsi[i], sma50[i], boll.upper[i]) or i < VOL_WINDOW:
            continue
        width = boll.upper[i] - boll.lower[i]
        if width <= 0:
            continue
        vol = statistics.stdev(logret[i - VOL_WINDOW + 1:i + 1]) * math.sqrt(ppy)
        feats = {"ret_1m": r1, "ret_3m": r3, "rsi_14": rsi[i],
                 "sma50_gap": closes[i] / sma50[i] - 1, "vol_1m": vol,
                 "boll_pct_b": (closes[i] - boll.lower[i]) / width}
        out.append(Case("price", symbol, dates[i], closes[i], feats,
                        forward_outcomes(dates, closes, i),
                        label=f"{symbol} on {dates[i].isoformat()}",
                        detail={"asset_class": asset_class}))
    return out


def _price_rows(con) -> dict[str, tuple[str, list[date], list[float]]]:
    series: dict[str, tuple[str, list, list]] = {}
    for sym, cls, d, c in con.execute(
            "SELECT symbol, asset_class, date, close FROM raw.prices ORDER BY symbol, date").fetchall():
        s = series.setdefault(sym, (cls, [], []))
        s[1].append(d)
        s[2].append(c)
    return series


def price_cases(con) -> list[Case]:
    out = []
    for sym, (cls, dates, closes) in _price_rows(con).items():
        out += price_series_cases(sym, cls, dates, closes)
    return out


# ---------------------------------------------------------------- valuation cases

def valuation_case(facts: dict, ticker: str, fiscal_year: int, filed: str, accession: str,
                   dates: list[date], closes: list[float], splits: list[dict]) -> Case | str:
    """The company-year case on its 10-K filing date, or the reason there is none."""
    day = date.fromisoformat(filed)
    i = _close_on_or_before(dates, closes, day)
    if i is None or (day - dates[i]).days > MAX_STALE_DAYS:
        return f"no stored close within a week before {filed}"
    rows = [r for r in backtest.wide_rows(backtest.known_on(facts, filed), ticker)
            if r["fiscal_year"] <= fiscal_year]
    if not rows or rows[-1]["fiscal_year"] != fiscal_year:
        return f"FY{fiscal_year} not in the facts filed by {filed}"
    sh = backtest.shares_on(facts, filed)
    if sh is None:
        return f"no cover-page share count filed by {filed}"
    factor = backtest.split_factor(splits, sh[1])
    mcap = closes[i] * sh[0] * factor
    r = rows[-1]
    g = r.get
    rev = g("revenue") if g("revenue") and g("revenue") > 0 else None
    debt = (g("long_term_debt") + g("short_term_debt")
            if g("long_term_debt") is not None and g("short_term_debt") is not None else None)
    feats = {
        "earnings_yield": g("net_income") / mcap if g("net_income") is not None else None,
        "fcf_yield": ((g("operating_cash_flow") - g("capex")) / mcap
                      if g("operating_cash_flow") is not None and g("capex") is not None else None),
        "ev_to_revenue": ((mcap + debt - g("cash")) / rev
                          if rev and debt is not None and g("cash") is not None else None),
        "operating_margin": g("operating_income") / rev if rev and g("operating_income") is not None else None,
        "revenue_growth": g("revenue_growth"),
    }
    return Case("valuation", ticker, dates[i], closes[i], feats, forward_outcomes(dates, closes, i),
                label=f"{ticker} FY{fiscal_year} (10-K filed {filed})",
                detail={"fiscal_year": fiscal_year, "filed": filed, "accession": accession,
                        "shares": sh[0] * factor, "market_value": mcap})


def valuation_cases(con, extract_dir: Path = config.EXTRACT_DIR) -> tuple[list[Case], list[dict]]:
    """Every company-year with a stored close on its 10-K filing date, and the
    fiscal years left out with the reason."""
    series = _price_rows(con)
    cases, skipped = [], []
    for t, (cls, dates, closes) in series.items():
        if cls != "stock":
            continue
        facts = json.loads((extract_dir / "sec" / f"companyfacts_{t}.json").read_text())
        splits = load_splits(t, extract_dir)
        for fy, (filed, accn) in backtest.filing_dates(facts).items():
            c = valuation_case(facts, t, fy, filed, accn, dates, closes, splits)
            if isinstance(c, str):
                skipped.append({"ticker": t, "fiscal_year": fy, "filed": filed, "reason": c})
            else:
                cases.append(c)
    return cases, skipped


# ---------------------------------------------------------------- statistics

@dataclass(frozen=True)
class Stats:
    horizon: str
    label: str
    n: int
    mean: float | None
    median: float | None
    win_rate: float | None
    best: float | None
    worst: float | None
    symbols: int
    base_n: int
    base_mean: float | None
    base_win_rate: float | None
    warning: str | None


def small_sample_warning(n: int, label: str, min_sample: int = MIN_SAMPLE) -> str | None:
    if n == 0:
        return f"No similar past case has a known {label} outcome yet."
    if n < min_sample:
        case = "case has" if n == 1 else "cases have"
        return (f"Only {n} similar past {case} a known {label} outcome "
                f"(fewer than {min_sample}): {SMALL_SAMPLE_TEXT}.")
    return None


def outcome_stats(horizon: str, label: str, returns: list[float], symbols: list[str],
                  base: list[float], min_sample: int = MIN_SAMPLE) -> Stats:
    """Average, median, win rate (return > 0), best and worst of `returns`, with
    the base rate over `base` and the small-sample warning."""
    n = len(returns)
    return Stats(
        horizon, label, n,
        statistics.fmean(returns) if n else None,
        statistics.median(returns) if n else None,
        sum(r > 0 for r in returns) / n if n else None,
        max(returns) if n else None,
        min(returns) if n else None,
        len(set(symbols)),
        len(base),
        statistics.fmean(base) if base else None,
        sum(r > 0 for r in base) / len(base) if base else None,
        small_sample_warning(n, label, min_sample),
    )


# ---------------------------------------------------------------- the vector index

@dataclass
class Neighbour:
    case: Case
    distance: float
    shared: int


@dataclass
class Result:
    query: Case
    neighbours: list[Neighbour]
    stats: dict[str, Stats]
    eligible: int          # past cases the search could choose from
    ms: float              # search and statistics, milliseconds


class CaseIndex:
    """z-scored feature vectors of every case of one kind in a numpy matrix,
    searched by root-mean-square distance over the shared numbers."""

    def __init__(self, cases: list[Case], kind: str):
        spec = KINDS[kind]
        self.kind = kind
        self.cases = sorted(cases, key=lambda c: (c.date, c.symbol))
        self.k = spec["k"]
        self.min_shared = spec["min_shared"]
        self.scales: dict[str, Scale] = fit_scales([c.features for c in self.cases], spec["features"])
        self.keys = [f.key for f in spec["features"] if f.key in self.scales]
        self.matrix = np.array([self._vector(c) for c in self.cases], dtype=float).reshape(
            len(self.cases), len(self.keys))
        self.days = np.array([c.date.toordinal() for c in self.cases])
        # ordinal of each outcome's target date; +inf when the outcome is unknown
        self.targets = {h: np.array([c.outcomes[h].target.toordinal() if c.outcomes.get(h) else np.inf
                                     for c in self.cases]) for h, _, _ in HORIZONS}
        self.returns = {h: np.array([c.outcomes[h].ret if c.outcomes.get(h) else np.nan
                                     for c in self.cases]) for h, _, _ in HORIZONS}

    def _vector(self, c: Case) -> list[float]:
        z = standardise(c.features, self.scales)
        return [z.get(k, np.nan) for k in self.keys]

    def distances(self, query: Case) -> tuple[np.ndarray, np.ndarray]:
        """(distance, shared count) from the query to every case; inf when fewer
        than min_shared numbers are shared."""
        q = np.array(self._vector(query), dtype=float)
        diff = self.matrix - q
        ok = ~np.isnan(diff)
        shared = ok.sum(axis=1)
        sq = np.where(ok, diff * diff, 0.0).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            d = np.sqrt(sq / shared)
        d[shared < self.min_shared] = np.inf
        return d, shared

    def search(self, query: Case, k: int | None = None, min_gap_days: int = MIN_GAP_DAYS,
               min_sample: int = MIN_SAMPLE) -> Result:
        t0 = time.perf_counter()
        k = k or self.k
        day = query.date.toordinal()
        d, shared = self.distances(query)
        eligible = (self.days < day) & (self.targets["3m"] <= day) & np.isfinite(d)
        idx = np.flatnonzero(eligible)
        chosen: list[int] = []
        taken: dict[str, list[int]] = {}
        for i in idx[np.argsort(d[idx], kind="stable")]:
            c = self.cases[i]
            if c.key == query.key:
                continue
            if any(abs(self.days[i] - j) < min_gap_days for j in taken.get(c.symbol, [])):
                continue
            chosen.append(i)
            taken.setdefault(c.symbol, []).append(self.days[i])
            if len(chosen) == k:
                break
        stats = {}
        for h, _, label in HORIZONS:
            known = [i for i in chosen if self.targets[h][i] <= day]
            base_mask = eligible & (self.targets[h] <= day)
            stats[h] = outcome_stats(h, label, [float(self.returns[h][i]) for i in known],
                                     [self.cases[i].symbol for i in known],
                                     self.returns[h][base_mask].tolist(), min_sample)
        neighbours = [Neighbour(self.cases[i], float(d[i]), int(shared[i])) for i in chosen]
        return Result(query, neighbours, stats, int(eligible.sum()),
                      (time.perf_counter() - t0) * 1000)

    def latest(self, symbol: str) -> Case | None:
        """The most recent case of a symbol: the current price setup, or the
        company-year of the latest 10-K."""
        own = [c for c in self.cases if c.symbol == symbol]
        return own[-1] if own else None

    def on_or_before(self, symbol: str, day: date) -> Case | None:
        own = [c for c in self.cases if c.symbol == symbol and c.date <= day]
        return own[-1] if own else None


@dataclass
class Indexes:
    price: CaseIndex
    valuation: CaseIndex
    skipped_valuation: list[dict]
    build_ms: float

    def __getitem__(self, kind: str) -> CaseIndex:
        return self.price if kind == "price" else self.valuation


def build_indexes(con, extract_dir: Path = config.EXTRACT_DIR) -> Indexes:
    t0 = time.perf_counter()
    vcases, skipped = valuation_cases(con, extract_dir)
    out = Indexes(CaseIndex(price_cases(con), "price"), CaseIndex(vcases, "valuation"), skipped, 0.0)
    out.build_ms = (time.perf_counter() - t0) * 1000
    return out


# ---------------------------------------------------------------- measurement

def _q(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def walk_forward(index: CaseIndex, start: date, step_months: int = 1, horizon: str = "3m") -> dict:
    """Does the similar-case average say anything about the case's own future?

    On the first stored close of every month from `start`, for every symbol,
    the search runs with only what was known that day; the case's own outcome
    is then compared with the neighbours' average and with the base rate. A
    query counts when both averages and its own outcome are known."""
    rows = []
    symbols = sorted({c.symbol for c in index.cases})
    end = index.cases[-1].date
    d = start
    while d <= end:
        for s in symbols:
            q = next((c for c in index.cases if c.symbol == s and c.date >= d
                      and c.date < months_forward(d, step_months)), None)
            if q is None or q.outcomes.get(horizon) is None:
                continue
            r = index.search(q)
            st = r.stats[horizon]
            if st.mean is None or st.base_mean is None:
                continue
            rows.append((st.mean, st.base_mean, q.outcomes[horizon].ret))
        d = months_forward(d, step_months)
    if not rows:
        return {"queries": 0}
    sim_hit = sum((m > 0) == (o > 0) for m, _, o in rows)
    base_hit = sum((b > 0) == (o > 0) for _, b, o in rows)
    up = [o for m, _, o in rows if m > 0]
    down = [o for m, _, o in rows if m <= 0]
    corr = float(np.corrcoef([m for m, _, _ in rows], [o for _, _, o in rows])[0, 1]) if len(rows) > 2 else None
    return {"horizon": horizon, "start": start.isoformat(), "queries": len(rows),
            "similar_sign_right": sim_hit, "base_sign_right": base_hit,
            "mean_outcome_when_similar_up": statistics.fmean(up) if up else None,
            "queries_similar_up": len(up),
            "mean_outcome_when_similar_down": statistics.fmean(down) if down else None,
            "queries_similar_down": len(down),
            "correlation": corr}


def measure(con, extract_dir: Path = config.EXTRACT_DIR, rounds: int = 200) -> dict:
    """Index sizes, build time, search latency on the current case of every
    symbol and on `rounds` historical cases spread evenly through the history,
    the small-sample warnings on the current cases, and a walk-forward check."""
    ix = build_indexes(con, extract_dir)
    sk = ix.skipped_valuation
    no_price = [x for x in sk if x["reason"].startswith("no stored close")]
    out: dict = {"build_ms": round(ix.build_ms, 1),
                 "valuation_skipped": {
                     "count": len(sk),
                     "before_stored_prices": len(no_price),
                     "latest_filed_without_price": max((x["filed"] for x in no_price), default=None),
                     "other": [f"{x['ticker']} FY{x['fiscal_year']}: {x['reason']}"
                               for x in sk if x not in no_price]}}
    for kind in ("price", "valuation"):
        index = ix[kind]
        cur = {}
        for s in sorted({c.symbol for c in index.cases}):
            q = index.latest(s)
            r = index.search(q)
            cur[s] = {"case": q.label, "eligible": r.eligible, "neighbours": len(r.neighbours),
                      **{h: {"n": st.n, "mean": st.mean, "win_rate": st.win_rate,
                             "base_mean": st.base_mean, "base_win_rate": st.base_win_rate,
                             "warning": st.warning is not None}
                         for h, st in r.stats.items()}}
        step = max(1, len(index.cases) // rounds)
        times = [index.search(index.cases[i]).ms for i in range(0, len(index.cases), step)][:rounds]
        if not times:
            times = [0.0]
        out[kind] = {
            "cases": len(index.cases),
            "symbols": len({c.symbol for c in index.cases}),
            "first_date": index.cases[0].date.isoformat() if index.cases else None,
            "last_date": index.cases[-1].date.isoformat() if index.cases else None,
            "dimensions": len(index.keys),
            "k": index.k,
            "with_known_12m": int(np.isfinite(index.targets["12m"]).sum()),
            "search_ms": {"n": len(times), "p50": round(statistics.median(times), 3),
                          "p95": round(_q(times, 0.95), 3), "max": round(max(times), 3)},
            "current": cur,
        }
    out["price"]["walk_forward_3m"] = walk_forward(ix.price, date(2023, 1, 1))
    return out


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.1%}"


def report(m: dict) -> str:
    lines = [f"Research memory, similar past cases (index build {m['build_ms']} ms):"]
    for kind in ("price", "valuation"):
        v = m[kind]
        lines.append(f"  {KINDS[kind]['label']}: {v['cases']:,} cases of {v['symbols']} symbols "
                     f"({v['first_date']} to {v['last_date']}), {v['dimensions']} numbers, k = {v['k']}, "
                     f"{v['with_known_12m']:,} with a known 12-month outcome; search median "
                     f"{v['search_ms']['p50']} ms, p95 {v['search_ms']['p95']} ms, max "
                     f"{v['search_ms']['max']} ms (n={v['search_ms']['n']})")
        for s, c in v["current"].items():
            parts = []
            for h, _, _ in HORIZONS:
                st = c[h]
                wr = "n/a" if st["win_rate"] is None else f"{st['win_rate']:.0%}"
                bwr = "n/a" if st["base_win_rate"] is None else f"{st['base_win_rate']:.0%}"
                parts.append(f"{h} n={st['n']} avg {_pct(st['mean'])} win {wr} "
                             f"(base {_pct(st['base_mean'])}, {bwr})"
                             + (" [small sample]" if st["warning"] else ""))
            lines.append(f"    {c['case']}: " + "; ".join(parts))
    sk = m["valuation_skipped"]
    if sk["count"]:
        lines.append(f"  company-years without a valuation case: {sk['count']}, of which "
                     f"{sk['before_stored_prices']} have no stored close in the week before the 10-K "
                     f"was filed (latest such filing {sk['latest_filed_without_price']})"
                     + (f"; others: {'; '.join(sk['other'])}" if sk["other"] else ""))
    w = m["price"]["walk_forward_3m"]
    if w.get("queries"):
        lines.append(
            f"  walk-forward, 3-month, monthly from {w['start']}: {w['queries']} queries; sign of the "
            f"similar-case average right {w['similar_sign_right']} times, sign of the base rate right "
            f"{w['base_sign_right']}; own 3-month return averaged {_pct(w['mean_outcome_when_similar_up'])} "
            f"when the similar cases were up on average (n={w['queries_similar_up']}) and "
            f"{_pct(w['mean_outcome_when_similar_down'])} when they were not "
            f"(n={w['queries_similar_down']}); correlation {w['correlation']:.2f}")
    return "\n".join(lines)


if __name__ == "__main__":
    from .warehouse import build
    _con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22))
    print(report(measure(_con)))
