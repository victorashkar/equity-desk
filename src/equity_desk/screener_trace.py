"""Trace every figure of the Screener, its scatter and the Compare tab.

The same check as view_trace.py makes on the Company view, for the two tabs
used to compare companies. Each screen is rendered with the functions the
app's callbacks call (views/screener.screener_result, views/scatter.
scatter_panel, views/compare.compare_panel), read back, and matched to the
mart row or raw 10-K value behind it at the rounding of its printed format.
What a screen should show (which companies pass, their order, the medians,
the axis cuts, the marks) is worked out again here from the marts, not with
screener.py, scatter.py or compare.py.

Screens. On each period (latest fiscal year, TTM, the calendar year):
  - the table with no filter, in ticker order, and the scatter on every pair
    of its metrics, linear, and on a log scale where an axis is a multiple;
  - for each metric, the table with a minimum at the metric's median, missing
    values kept, sorted from high to low; and with a maximum at the median,
    missing values dropped, sorted from low to high. The scatter of the same
    companies on that metric (the default axes where it is not an axis);
  - for each ratio of the percentile filter and both scopes, the table with
    a minimum percentile of 50.
Compare: the pairs in PAIRS and every company once (the 100 companies two at
a time in ticker order), each with all three periods.

What is matched:
  screener     each row's place in the order and its ticker, company and
  table        industry; the period; each cell to its mart row by ticker and
               metric (the Z-score's zone and variant and the M-score's side
               of the cut-off worked out here); every number of the line above
               the table by position; the price note
  scatter      each point's x and y, hover values and formulas to the mart
               rows of its ticker; the points in each legend entry; each median
               line's place, length and hover; the regression line and its
               band to mart.warranted_fits; an axis cut; every number of the
               sentence under the chart by position
  compare      each ratio cell (table and phone card) to its mart row, its
  ratios       period, formula and best or worst mark
  compare      each revenue point to the raw 10-K revenue, over the first
  charts       common year's; each margin and return point to mart.ratios; the
               shared axis of each group; the years left out
  compare dcf  the value to valuation.dcf at the defaults, the close to the raw
               price file, the gap worked out again

'Not available' passes only where the source has no value and the missing
input is found: an untagged line of the raw 10-K, a line missing in one of the
quarters, the reason the mart stores, or a metric with no version on that
period. Every such cell is counted under its reason. One with no reason fails.

Not read: metric names, the notes under the filters and the multiples' formula
texts (definitions, not figures) and the 'Show data' tables (tests/
test_chart_data.py checks those against the chart traces).

Run:  python -m equity_desk.view_trace --screener
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations

from . import queries
from . import valuation as val
from . import view_trace as vt

NA = queries.NOT_AVAILABLE
PERIODS = ("fy", "ttm", "cal")

# Pairs a reader would compare, beside every company once: the tab's own
# example, close rivals, negative equity (McDonald's, Starbucks), a bank
# against an industrial company, and fiscal years that end months apart.
PAIRS = (("KO", "PM"), ("AAPL", "MSFT"), ("HD", "LOW"), ("MCD", "SBUX"), ("JPM", "BAC"),
         ("V", "MA"), ("WMT", "COST"), ("NVDA", "AMD"), ("KO", "JPM"), ("AAPL", "WMT"))

LINE_POINTS = 25              # points of the regression line and its band
CUT_IQRS = 8                  # an axis stops at the last value within this many ranges
CUT_PAD = 0.06                # and is padded by this share of its length
M_CUTOFF = -1.78

tokens = lru_cache(maxsize=None)(lambda text: tuple(vt.tokens(text)))


# ------------------------------------------------------------------ the marts, read once
RATIO_KEYS = {"revenue_growth", "revenue_cagr_3y", "operating_income_growth", "net_income_growth",
              "gross_margin", "operating_margin", "net_margin", "roe", "roic", "debt_to_equity"}
QUALITY_REASONS = {"z_score": "z_reason", "m_score": "m_reason",
                   "cash_flow_accrual_ratio": "cash_flow_accrual_reason"}
GROWTH_OF = {"revenue_growth": "revenue", "operating_income_growth": "operating_income",
             "net_income_growth": "net_income"}
# The lines each ratio needs, by the names of mart.fundamentals_wide.
NEEDS = {
    "operating_margin": ("operating_income", "revenue"),
    "net_margin": ("net_income", "revenue"),
    "fcf_margin": ("operating_cash_flow", "capex", "revenue"),
    "roe": ("net_income", "equity"),
    "roic": ("operating_income", "income_tax", "pretax_income", "equity", "long_term_debt",
             "short_term_debt", "cash"),
    "debt_to_equity": ("long_term_debt", "short_term_debt", "equity"),
    "current_ratio": ("current_assets", "current_liabilities"),
    "interest_cover": ("operating_income", "interest_expense"),
}
# The line each ratio divides by: zero there leaves the ratio without a value.
DIVIDES_BY = {"interest_cover": "interest_expense", "debt_to_equity": "equity",
              "current_ratio": "current_liabilities", "gross_margin": "revenue",
              "operating_margin": "revenue", "net_margin": "revenue", "fcf_margin": "revenue"}
BALANCES = ("equity", "long_term_debt", "short_term_debt", "cash", "current_assets",
            "current_liabilities")
MARKET_NEEDS = {
    ("pe", "fy"): ("eps_diluted",), ("pe", "ttm"): ("net_income",),
    ("ev_ebit", "fy"): ("long_term_debt", "short_term_debt", "cash", "operating_income"),
    ("fcf_yield", "fy"): ("operating_cash_flow", "capex"),
}
MARKET_NEEDS["ev_ebit", "ttm"] = MARKET_NEEDS["ev_ebit", "fy"]
MARKET_NEEDS["fcf_yield", "ttm"] = MARKET_NEEDS["fcf_yield", "fy"]
WORDS = {"rnd": "R&D", "sga": "SG&A", "eps_diluted": "diluted EPS", "capex": "capital expenditure"}


def _word(line: str) -> str:
    return WORDS.get(line, line.replace("_", " "))


def _dicts(con, sql: str, params=()) -> list[dict]:
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def generic(reason: str) -> str:
    """A stored reason without its company's year, date and SIC code, so the
    same reason counts as one."""
    reason = re.sub(r"SIC \d{4} is", "a SIC code in", reason)
    reason = re.sub(r"\d{4}-\d{2}-\d{2}", "a date", reason)
    # The M-score and the cash conversion cycle list every missing part.
    reason = re.sub(r"\bFY\d{4}\b", "a fiscal year", reason)
    return reason.split(" (6000 to 6799)")[0].split(": its receivables")[0]


@dataclass
class Marts:
    """The rows behind both tabs, keyed by period, company and metric, read
    with one plain query a mart."""
    con: object
    years: dict[str, dict[int, dict[str, float]]]      # raw 10-K values
    companies: dict[str, dict] = field(default_factory=dict)
    latest: dict[str, int] = field(default_factory=dict)
    ratios: dict[tuple, tuple] = field(default_factory=dict)     # (period, ticker, ratio) -> value, formula
    history: dict[tuple, float | None] = field(default_factory=dict)   # (ticker, ratio, year)
    lines: dict[str, dict[str, dict]] = field(default_factory=dict)    # period -> ticker -> lines
    before: dict[str, dict[str, dict]] = field(default_factory=dict)   # the period a year earlier
    snapshot: dict[str, dict] = field(default_factory=dict)
    quality: dict[str, dict] = field(default_factory=dict)
    capital: dict[str, dict] = field(default_factory=dict)
    cycle: dict[str, dict] = field(default_factory=dict)
    warranted: dict[tuple, dict] = field(default_factory=dict)   # (ticker, basis, multiple)
    percentiles: dict[tuple, dict] = field(default_factory=dict)  # (ticker, basis, ratio)
    divisions: dict[str, str] = field(default_factory=dict)
    fits: dict[tuple, dict] = field(default_factory=dict)        # (basis, multiple, figure)
    year: int | None = None

    @property
    def tickers(self) -> list[str]:
        return sorted(self.companies)

    def value(self, period: str, ticker: str, metric: str) -> float | None:
        """The mart's value of one screener or Compare metric."""
        if metric.endswith("_residual"):
            row = self.warranted.get((ticker, period, metric.removesuffix("_residual")))
            return row["residual"] if row else None
        if metric in ("pe", "ev_ebit", "fcf_yield"):
            return (None if period == "cal" else
                    self.snapshot.get(ticker, {}).get(metric + ("_ttm" if period == "ttm" else "")))
        if metric in ("f_score", *QUALITY_REASONS):
            return self.quality.get(ticker, {}).get(metric) if period == "fy" else None
        if metric == "cash_conversion_cycle":
            return self.cycle.get(ticker, {}).get(metric) if period == "fy" else None
        if metric == "shareholder_yield":
            return self.capital.get(ticker, {}).get(metric) if period == "fy" else None
        return self.ratios.get((period, ticker, metric), (None, None))[0]

    def formula(self, period: str, ticker: str, metric: str) -> str | None:
        return self.ratios.get((period, ticker, metric), (None, None))[1]

    def percentile(self, period: str, ticker: str, ratio: str | None, scope: str) -> float | None:
        row = self.percentiles.get((ticker, period, ratio))
        return row["division_percentile" if scope == "division" else "all_percentile"] if row else None

    # -------------------------------------------------------------- why a value is missing
    def _absent(self, period: str, ticker: str, needs) -> str | None:
        """The needed lines that the period's own figures lack, or None."""
        v = self.lines[period].get(ticker)
        if v is None:
            return "no period stored"
        gone = [k for k in needs if v.get(k) is None]
        if not gone:
            return None
        if period == "fy":
            return " and ".join(map(_word, gone)) + " not tagged in the 10-K"
        flows = [_word(k) for k in gone if k not in BALANCES]
        if flows and not v["contiguous"]:
            return v.get("refusal_reason") or "the four quarters do not join"
        # A flow needs all four quarters, a balance only the last quarter end.
        balances = [_word(k) for k in gone if k in BALANCES]
        return "; ".join(" and ".join(names) + where for names, where in (
            (flows, " missing in one of the four quarters"),
            (balances, " not tagged at the last quarter end")) if names)

    def reason(self, period: str, ticker: str, metric: str) -> str | None:
        """Why the metric has no value: the missing input, or None when every
        input is there (then 'not available' is wrong)."""
        if period != "fy" and metric in ("f_score", "cash_conversion_cycle", "shareholder_yield",
                                         "revenue_cagr_3y", "interest_cover", *QUALITY_REASONS):
            return "fiscal-year measure, no version on this period"
        if period == "fy" and metric in ("operating_income_growth", "net_income_growth"):
            return "TTM and calendar-year measure, no fiscal-year version"
        if period == "cal" and (metric in ("pe", "ev_ebit", "fcf_yield")
                                or metric.endswith("_residual")):
            return "a multiple of the latest close, no calendar-year version"
        if metric.endswith("_residual"):
            row = self.warranted.get((ticker, period, metric.removesuffix("_residual")))
            return row["excluded_reason"] if row else "not in the regression"
        if metric == "f_score":
            return "no signal available" if not self.quality.get(ticker, {}).get("f_signals") else None
        if metric in QUALITY_REASONS:
            return self.quality.get(ticker, {}).get(QUALITY_REASONS[metric])
        if metric == "cash_conversion_cycle":
            return self.cycle.get(ticker, {}).get("cycle_reason")
        if metric == "shareholder_yield":
            return self.capital.get(ticker, {}).get("yield_reason")
        if (metric, period) in MARKET_NEEDS:
            snap = self.snapshot.get(ticker)
            if snap is None:
                return "no stored close"
            if snap["market_cap"] is None and (metric, period) != ("pe", "fy"):
                return "no cover-page share count"
            return self._absent(period, ticker, MARKET_NEEDS[metric, period])
        v = self.lines[period].get(ticker) or {}
        if metric == "gross_margin":
            why = self._absent(period, ticker, ("revenue",))
            if why is None and v.get("gross_profit") is None:
                gone = self._absent(period, ticker, ("cost_of_revenue",))
                why = gone and gone.replace("cost of revenue", "gross profit and cost of revenue")
            return why or self._zero(v, metric)
        if metric in GROWTH_OF or metric == "revenue_cagr_3y":
            line = GROWTH_OF.get(metric, "revenue")
            why = self._absent(period, ticker, (line,))
            if why:
                return why
            if period == "fy":
                back = 3 if metric == "revenue_cagr_3y" else 1
                old = self.years.get(ticker, {}).get(self.latest[ticker] - back, {}).get(line)
            else:
                old = self.before[period].get(ticker, {}).get(line)
            ago = "three years" if metric == "revenue_cagr_3y" else "a year"
            if old is None:
                return f"no {_word(line)} {ago} earlier to compare with"
            return f"{_word(line)} {ago} earlier is zero or a loss" if old <= 0 else None
        why = self._absent(period, ticker, NEEDS[metric])
        if why is None and metric == "roe" and period == "fy" and self.years.get(ticker, {}).get(
                self.latest[ticker] - 1, {}).get("equity") is None:
            return "equity not tagged in the 10-K a year earlier"
        return why or self._zero(v, metric)

    @staticmethod
    def _zero(lines: dict, metric: str) -> str | None:
        line = DIVIDES_BY.get(metric)
        return f"{_word(line)} is zero" if line and lines.get(line) == 0 else None

    def percentile_reason(self, period: str, ticker: str, ratio: str | None, scope: str) -> str | None:
        if not ratio:
            return "no ratio chosen to rank"
        if period == "cal":
            return "percentiles rank the latest fiscal year and TTM only"
        row = self.percentiles.get((ticker, period, ratio))
        if row is None:
            return "the ratio has no version on this period"
        if row["unranked_reason"]:
            return ("the ratio is not available" if row["unranked_reason"] == NA
                    else row["unranked_reason"])
        n = row["division_ranked" if scope == "division" else "all_ranked"]
        return "the only company of its division with the ratio" if n < 2 else None

    def not_meaningful(self, period: str, ticker: str, metric: str, lines: dict | None = None) -> bool:
        """A return or leverage ratio on zero or negative equity or capital."""
        v = lines if lines is not None else self.lines[period].get(ticker) or {}
        if metric in ("roe", "debt_to_equity"):
            return v.get("equity") is not None and v["equity"] <= 0
        if metric == "roic":
            parts = [v.get(k) for k in ("equity", "long_term_debt", "short_term_debt", "cash")]
            return None not in parts and parts[0] + parts[1] + parts[2] - parts[3] <= 0
        return False

    def period_text(self, period: str, ticker: str) -> str:
        """The Period column, from the period's own row."""
        v = self.lines[period].get(ticker)
        if period == "fy":
            return f"FY{self.latest[ticker]}" if ticker in self.latest else NA
        if v is None:
            return NA
        if period == "ttm":
            return f"TTM to {v['period_end']}"
        if not v["contiguous"]:
            return f"CY{self.year}: {NA} ({v['refusal_reason']})"
        return (f"CY{self.year}: FY{v['first_fiscal_year']} Q{v['first_fiscal_quarter']} to "
                f"FY{v['fiscal_year']} Q{v['fiscal_quarter']}")


def read_marts(con, years: dict[str, dict[int, dict[str, float]]]) -> Marts:
    m = Marts(con, years)
    m.companies = {r["ticker"]: r for r in _dicts(
        con, "SELECT ticker, name, sic, sic_description FROM raw.companies")}
    m.latest = dict(con.execute(
        "SELECT ticker, max(fiscal_year) FROM mart.fundamentals_wide GROUP BY 1").fetchall())
    # The screened calendar year: the latest that half the companies have revenue for.
    have = Counter(y for (y,) in con.execute("SELECT calendar_year FROM mart.fundamentals_calendar "
                                             "WHERE revenue IS NOT NULL").fetchall())
    m.year = max((y for y, n in have.items() if 2 * n >= len(m.companies)), default=None)
    for t, y, ratio, v, f in con.execute(
            "SELECT ticker, fiscal_year, ratio, value, formula FROM mart.ratios").fetchall():
        m.history[t, ratio, y] = v
        if y == m.latest[t]:
            m.ratios["fy", t, ratio] = (v, f)
    ttm = _dicts(con, "SELECT * FROM mart.ttm")
    ends = {r["ticker"]: r["period_end"] for r in ttm if r["is_latest"]}
    for t, end, ratio, v, f in con.execute(
            "SELECT ticker, period_end, ratio, value, formula FROM mart.ratios_ttm").fetchall():
        if end == ends.get(t):
            m.ratios["ttm", t, ratio] = (v, f)
    for t, ratio, v, f in con.execute("SELECT ticker, ratio, value, formula FROM mart.ratios_calendar "
                                      "WHERE calendar_year = ?", [m.year]).fetchall():
        m.ratios["cal", t, ratio] = (v, f)
    m.lines["fy"] = {t: years.get(t, {}).get(y, {}) for t, y in m.latest.items()}
    m.lines["ttm"] = {r["ticker"]: r for r in ttm if r["is_latest"]}
    calendar = _dicts(con, "SELECT * FROM mart.fundamentals_calendar WHERE calendar_year IN (?, ?)",
                      [m.year, (m.year or 0) - 1])
    m.lines["cal"] = {r["ticker"]: r for r in calendar if r["calendar_year"] == m.year}
    index = {(r["ticker"], r["quarter_index"]): r for r in ttm}
    m.before["ttm"] = {t: index.get((t, r["quarter_index"] - 4), {}) for t, r in m.lines["ttm"].items()}
    m.before["cal"] = {r["ticker"]: r for r in calendar if r["calendar_year"] != m.year}
    m.snapshot = {r["ticker"]: r for r in _dicts(con, "SELECT * FROM mart.valuation_snapshot")}
    for name, table in (("quality", "quality_scores"), ("cycle", "working_capital"),
                        ("capital", "capital_allocation")):
        setattr(m, name, {r["ticker"]: r for r in _dicts(con, f"SELECT * FROM mart.{table}")
                          if r["fiscal_year"] == m.latest.get(r["ticker"])})
    m.warranted = {(r["ticker"], r["basis"], r["multiple"]): r
                   for r in _dicts(con, "SELECT * FROM mart.warranted_multiples")}
    m.percentiles = {(r["ticker"], r["basis"], r["ratio"]): r
                     for r in _dicts(con, "SELECT * FROM mart.ratio_percentiles")}
    m.divisions = {t: r["division"] for (t, _, _), r in m.percentiles.items()}
    m.fits = {(r["basis"], r["multiple"], r["model"]): r for r in _dicts(
        con, "SELECT * FROM mart.warranted_fits WHERE engine = 'duckdb'")}
    return m


# ------------------------------------------------------------------ the ledger
@dataclass
class Trace:
    """The checks of both tabs: the figures (view_trace.Ledger), and every
    'not available' under its period, metric and missing input."""
    marts: Marts
    ledger: vt.Ledger = field(default_factory=vt.Ledger)
    missing: Counter = field(default_factory=Counter)
    screens: Counter = field(default_factory=Counter)
    _rows: dict = field(default_factory=dict)

    def rows(self, s: "Screen") -> list[str]:
        """expected_rows, kept for the scatters of the same screen."""
        if s not in self._rows:
            self._rows[s] = expected_rows(self.marts, s)
        return self._rows[s]

    def add(self, ok: bool, ticker: str, card: str, where: str, printed, kind: str, source: str) -> None:
        self.ledger.add(bool(ok), ticker, card, where, str(printed), kind, source)

    def same(self, got, want, ticker: str, card: str, where: str, kind: str) -> None:
        self.add(got == want, ticker, card, where, got, kind, f"should be {want!r}")

    def numbers(self, text: str, want: list, ticker: str, card: str, where: str) -> None:
        """Every number of a sentence, in the order they are printed."""
        got = tokens(text)
        self.add(len(got) == len(want), ticker, card, f"{where}: how many numbers", len(got), "count",
                 f"{len(want)} numbers in: {text[:200]}")
        for i, (t, w) in enumerate(zip(got, want), start=1):
            ok = t.value == w if isinstance(w, str) or t.kind == "fy" else (
                not isinstance(t.value, str) and vt.close_to(t.value, w, t.tol))
            self.add(ok, ticker, card, f"{where}: number {i}", t.text, t.kind, f"should be {w!r}")

    def figure(self, text: str, source: float | None, why, ticker: str, card: str, where: str,
               kind: str, label: str) -> None:
        """One printed figure, or 'not available' with `why` (called only then)
        giving the missing input."""
        if source is None:
            reason = why()
            ok = text == NA and reason is not None
            if ok:
                self.missing[label, generic(reason)] += 1
            self.add(ok, ticker, card, where, text, "not available",
                     f"{label} has no value ({reason or 'but no missing input is found'})")
            return
        ts = tokens(text)
        ok = len(ts) == 1 and ts[0].kind == kind and vt.close_to(ts[0].value, source, ts[0].tol)
        self.add(ok, ticker, card, where, text, kind, f"{label} is {source!r}")

    def point(self, got, source, ticker: str, card: str, where: str, label: str) -> None:
        """A drawn number, equal to its source to floating-point rounding."""
        ok = (got is None) == (source is None) and (
            got is None or math.isclose(got, source, rel_tol=1e-9, abs_tol=1e-9))
        self.add(ok, ticker, card, where, repr(got), "trace", f"{label} is {source!r}")

    def summary(self, max_failures: int = 60) -> dict:
        by: dict[str, dict[str, int]] = {}
        for (label, reason), n in sorted(self.missing.items()):
            by.setdefault(label, {})[reason] = n
        stored = self.ledger.companies & set(self.marts.companies)
        return {**self.ledger.summary(max_failures), "companies": len(stored), "screens": dict(sorted(self.screens.items())),
                "not_available": {"cells": sum(self.missing.values()), "by_figure": by}}


# ------------------------------------------------------------------ the screener table
KIND = {"pct": "pct", "x": "x"}


@dataclass(frozen=True)
class Screen:
    """One state of the Screener's controls: bounds as typed, percent metrics
    in percent."""
    period: str = "fy"
    metric: str | None = None             # the filtered metric
    low: float | None = None
    high: float | None = None
    drop_missing: bool = False
    sort: str = "ticker"
    descending: bool = False
    ratio: str | None = None              # the percentile filter
    scope: str = "division"
    pct_low: float | None = None

    @property
    def name(self) -> str:
        out = self.period
        if self.metric:
            out += f", {self.metric}" + (f" >= {self.low:g}" if self.low is not None else "") + (
                f" <= {self.high:g}" if self.high is not None else "")
        if self.ratio:
            out += f", {self.ratio} percentile {self.scope} >= {self.pct_low:g}"
        return out

    def controls(self) -> tuple[list, list, list]:
        """(minimum boxes, maximum boxes, drop-missing checkbox) for the callbacks."""
        from . import screener as scr
        keys = [m.key for m in scr.METRICS]
        return ([self.low if k == self.metric else None for k in keys],
                [self.high if k == self.metric else None for k in keys],
                ["exclude"] if self.drop_missing else [])

    def percentile(self) -> tuple:
        return self.ratio, self.scope, self.pct_low, None


def _cell_value(m: Marts, s: Screen, ticker: str, key: str) -> float | None:
    if key == "percentile":
        return m.percentile(s.period, ticker, s.ratio, s.scope)
    return m.value(s.period, ticker, key)


def expected_rows(m: Marts, s: Screen) -> list[str]:
    """The tickers that pass, in the table's order: worked out from the marts."""
    from .screener import BY_KEY
    bounds = []
    if s.metric:
        unit = 100 if BY_KEY[s.metric].kind == "pct" else 1
        bounds.append((s.metric, None if s.low is None else s.low / unit,
                       None if s.high is None else s.high / unit))
    if s.ratio:
        bounds.append(("percentile", s.pct_low / 100, None))
    out = []
    for t in m.tickers:
        ok = True
        for key, low, high in bounds:
            v = _cell_value(m, s, t, key)
            if v is None:
                ok &= not s.drop_missing
            else:
                ok &= (low is None or v >= low) and (high is None or v <= high)
        if ok:
            out.append(t)
    if s.sort != "ticker":
        value = {t: _cell_value(m, s, t, s.sort) for t in out}
        sign = -1 if s.descending else 1
        out.sort(key=lambda t: (value[t] is None, sign * (value[t] or 0.0), t))
    return out


def check_table(tr: Trace, s: Screen, rows: list[dict], summary: str) -> None:
    """The results table and the line above it."""
    from . import screener as scr
    m, card = tr.marts, "screener table"
    kinds = {x.key: x.kind for x in scr.METRICS}
    want = tr.rows(s)
    tr.screens["screener table"] += 1
    shown = [re.match(r"\[([^\]]+)\]", r["ticker"]).group(1) for r in rows]
    tr.add(len(rows) == len(want), "*", card, f"{s.name}: rows", len(rows), "count",
           f"{len(want)} companies pass")
    for i, (r, t) in enumerate(zip(rows, shown), start=1):
        w = want[i - 1] if i <= len(want) else None
        tr.add(t == w, t, card, f"{s.name}: row {i}", t, "order", f"row {i} is {w} sorted by {s.sort}")
        c = m.companies.get(t)
        if c is None:
            continue
        tr.same((r["ticker"], r["name"], r["industry"]),
                (f"[{t}](/?ticker={t})", c["name"], c["sic_description"] or NA), t, card,
                f"{s.name}: company", "text")
        tr.same(r["fiscal_year"], m.period_text(s.period, t), t, card, f"{s.name}: period", "date")
        for key, kind in kinds.items():
            _check_metric(tr, s, t, key, kind, r[key])
        tr.figure(r["percentile"], (lambda p: None if p is None else p * 100)(
                      m.percentile(s.period, t, s.ratio, s.scope)),
                  lambda: m.percentile_reason(s.period, t, s.ratio, s.scope), t, card,
                  f"{s.name}: percentile", "number", f"{s.period} percentile")
    _check_summary(tr, s, want, summary)


def _check_metric(tr: Trace, s: Screen, t: str, key: str, kind: str, text: str) -> None:
    m, card = tr.marts, "screener table"
    v = m.value(s.period, t, key)
    where, label = f"{s.name}: {key}", f"{s.period} {key}"
    if v is None or kind in ("pct", "x"):
        tr.figure(text, v, lambda: m.reason(s.period, t, key), t, card, where,
                  KIND.get(kind, "number"), label)
        return
    q = m.quality.get(t, {})
    words = None
    want = [v]
    if kind == "score":
        want, words = [v, q["f_signals"]], " of "
    elif kind == "z":
        maker = 2000 <= int(m.companies[t]["sic"]) <= 3999
        low, high = (1.81, 2.99) if maker else (1.10, 2.60)
        words = (" distress" if v < low else " safe" if v > high else " grey") + (
            ", Z" if maker else ", Z''")
    elif kind == "m":
        want, words = [v, M_CUTOFF], " above " if v > M_CUTOFF else " below "
    elif kind == "days":
        words = " days"
    ts = tokens(text)
    rest = text
    for x in ts:
        rest = rest.replace(x.text, "", 1)
    ok = (len(ts) == len(want) and all(x.kind == "number" and vt.close_to(x.value, w, x.tol)
                                       for x, w in zip(ts, want)) and rest == words)
    tr.add(ok, t, card, where, text, "number", f"{label} is {want!r}{words}")


def _check_summary(tr: Trace, s: Screen, want: list[str], summary: str) -> None:
    """The line above the table: the companies that pass, the filters, those
    without a value and the period's dates, by position."""
    m = tr.marts
    n = len(m.tickers)
    numbers: list = [len(want), n]
    filtered = [k for k, on in ((s.metric, s.metric), ("percentile", s.ratio)) if on]
    if filtered:
        gap = sum(any(_cell_value(m, s, t, k) is None for k in filtered) for t in want)
        numbers += [len(filtered), gap]
    if s.period == "ttm":
        ends = [str(v["period_end"]) for v in m.lines["ttm"].values()]
        numbers += [min(ends), max(ends)]
    if s.period == "cal":
        numbers += [m.year, sum(bool(v["contiguous"]) for v in m.lines["cal"].values()), n, 46, 31]
    tr.numbers(summary, numbers, "*", "screener table", f"{s.name}: line above the table")


# ------------------------------------------------------------------ the scatter
def _middle(values: list[float]) -> float:
    xs = sorted(values)
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2


def axis_cut(values: list[float]) -> tuple[float, float] | None:
    """The lowest and highest value within CUT_IQRS interquartile ranges of
    the quartiles when some value lies past them (four values or more)."""
    if len(values) < 4:
        return None
    q1, q3 = vt.percentile_inc(values, 0.25), vt.percentile_inc(values, 0.75)
    low, high = q1 - CUT_IQRS * (q3 - q1), q3 + CUT_IQRS * (q3 - q1)
    inside = [v for v in values if low <= v <= high]
    return None if len(inside) == len(values) else (min(inside), max(inside))


def check_scatter(tr: Trace, s: Screen, x: str, y: str, log: bool, fig, text: str) -> None:
    """The points, median lines, regression line, axis cuts and sentence of
    the scatter of the companies that pass the screen."""
    from . import screener as scr
    m, card = tr.marts, "scatter"
    tr.screens["scatter"] += 1
    metric = {k.key: k for k in scr.METRICS}
    label = {k: metric[k].label for k in (x, y)}
    kind = {k: metric[k].kind for k in (x, y)}
    name = f"{s.name}: {y} against {x}" + (" (log)" if log else "")
    logs = {k: log and kind[k] == "x" for k in (x, y)}
    scale = {k: 100 if kind[k] == "pct" else 1 for k in (x, y)}
    passing = sorted(tr.rows(s))
    points: dict[str, tuple[float, float]] = {}
    left_out: list[tuple[str, str]] = []
    axes = (x, y)
    for t in passing:
        pair = {k: m.value(s.period, t, k) for k in axes}
        gone = [label[k] for k in axes if pair[k] is None]
        low = [label[k] for k in axes if not gone and logs[k] and pair[k] <= 0]
        if gone:
            left_out.append((t, " and ".join(gone) + " not available"))
        elif low:
            left_out.append((t, " and ".join(low) + " zero or negative (log axis)"))
        else:
            points[t] = (pair[x], pair[y])
    groups: dict[str, list[str]] = {}
    for t in points:
        groups.setdefault(m.divisions[t], []).append(t)
    traces = {d.uid: d for d in fig.data}
    wanted = {f"pts-{d}" for d in groups} | {f"median-{d}-{a}" for d, ts in groups.items()
                                             if len(ts) >= 2 for a in "xy"}
    cut = {k: None if logs[k] else axis_cut([p[i] for p in points.values()])
           for i, k in enumerate(axes)}
    fit, line = _expected_line(m, s.period, axes, logs, points, cut)
    if line:
        wanted |= {"fit-line", "fit-lower", "fit-upper"}
    tr.same(sorted(traces), sorted(wanted), "*", card, f"{name}: series drawn", "count")
    for d, ts in sorted(groups.items()):
        t_ = traces.get(f"pts-{d}")
        if t_ is not None:
            _check_points(tr, s, axes, name, label, kind, scale, points, d, ts, t_)
        for i, axis in enumerate("xy"):
            t_ = traces.get(f"median-{d}-{axis}")
            if t_ is None or len(ts) < 2:
                continue
            mid = _middle([points[t][i] for t in ts])
            other = [points[t][1 - i] * scale[axes[1 - i]] for t in ts]
            where = f"{name}: median {label[axes[i]]} of division {d}"
            at, along = (t_.x, t_.y) if axis == "x" else (t_.y, t_.x)
            for got in at:
                tr.point(got, mid * scale[axes[i]], "*", card, where, "the median of the points")
            tr.same(len(at), 2, "*", card, where + " ends", "count")
            for got, w in zip(along, (min(other), max(other))):
                tr.point(got, w, "*", card, where + " length", "the division's lowest or highest point")
            hover = t_.hovertemplate.rsplit(": ", 1)[-1]
            tr.numbers(hover, [mid, len(ts)], "*", card, where + " hover")
            for c in t_.customdata:
                tr.numbers(c[1], [len(ts)], "*", card, where + " data")
    if line:
        _check_line(tr, name, axes, scale, fit, line, traces)
    for i, (k, axis) in enumerate(zip(axes, (fig.layout.xaxis, fig.layout.yaxis))):
        want = None
        if cut[k] is not None and points:
            low, high = (v * scale[k] for v in cut[k])
            pad = (high - low) * CUT_PAD or 1.0
            want = (low - pad, high + pad)
        got = axis.range
        if points:
            tr.same(axis.type, "log" if logs[k] else "linear", "*", card,
                    f"{name}: {'xy'[i]} axis scale", "text")
            tr.add((got is None) == (want is None), "*", card, f"{name}: {'xy'[i]} axis cut",
                   got, "trace", f"the cut should be {want!r}")
        for g, w in zip(got or (), want or ()):
            tr.point(g, w, "*", card, f"{name}: {'xy'[i]} axis end", "the last value within the ranges")
    if not points:
        note = " ".join(a.text or "" for a in fig.layout.annotations)
        tr.add(note.startswith("No company that passes the filters"), "*", card, f"{name}: empty chart",
               note, "text", "no company has both values")
    _check_sentence(tr, name, axes, label, scale, points, left_out, cut, fit if line else None, text,
                    log and not any(logs.values()))


def _check_points(tr, s, axes, name, label, kind, scale, points, d, ts, trace) -> None:
    from . import scatter as sc
    m, card = tr.marts, "scatter"
    tr.numbers(trace.name.rsplit(" ", 1)[-1], [len(ts)], "*", card, f"{name}: legend of division {d}")
    drawn = [c[0] for c in trace.customdata]
    tr.same(sorted(drawn), ts, "*", card, f"{name}: companies of division {d}", "count")
    order = [trace.hovertemplate.find(p) for p in (
        "%{customdata[0]}", "%{customdata[1]}", f"{label[axes[0]]} %{{customdata[2]}} = %{{customdata[4]}}",
        f"{label[axes[1]]} %{{customdata[3]}} = %{{customdata[5]}}")]
    tr.add(-1 not in order and order == sorted(order), "*", card, f"{name}: hover of division {d}",
           trace.hovertemplate, "text", "ticker, company, then each axis's label, value and formula")
    for gx, gy, c in zip(trace.x, trace.y, trace.customdata):
        t = c[0]
        if t not in points:
            continue
        where = f"{name}: point"
        tr.same(c[1], m.companies[t]["name"], t, card, where + " company", "text")
        for i, (k, got) in enumerate(zip(axes, (gx, gy))):
            tr.point(got, points[t][i] * scale[k], t, card, f"{where} {'xy'[i]}", f"{s.period} {k}")
            tr.figure(c[2 + i], points[t][i], lambda: None, t, card, f"{where} hover {'xy'[i]}",
                      kind[k], f"{s.period} {k}")
            stored = (m.formula(s.period, t, k) if k in RATIO_KEYS
                      else sc.VALUATION_FORMULAS[s.period][k])
            tr.same(c[4 + i], stored, t, card, f"{where} formula {'xy'[i]}", "text")


def _expected_line(m: Marts, period: str, axes, logs, points, cut):
    """The one-variable fit of these axes (mart.warranted_fits) and its line as
    (figure, fitted, low, high), or (None, [])."""
    x, y = axes
    for multiple, figure, i in ((y, x, 0), (x, y, 1)):
        fit = m.fits.get((period, multiple, figure))
        if fit is None or not points:
            continue
        values = [p[i] for p in points.values()]
        low, high = cut[figure] or (min(values), max(values))
        low, high = max(low, fit["input_1_min"]), min(high, fit["input_1_max"])
        if low >= high:
            return fit, []
        t = val.t_critical(fit["n"] - 2)
        line = []
        for k in range(LINE_POINTS):
            v = low + (high - low) * k / (LINE_POINTS - 1)
            at = fit["intercept"] + fit["slope_1"] * v
            # s^2 (1/n + (v - mean)^2 / Sxx), with s^2 / Sxx = the slope's error squared
            half = t * math.sqrt(fit["residual_se"] ** 2 / fit["n"]
                                 + ((v - fit["input_1_mean"]) * fit["slope_1_se"]) ** 2)
            if not logs[multiple] or at - half > 0:
                line.append((v, at, at - half, at + half))
        return {**fit, "figure": figure}, line
    return None, []


def _check_line(tr, name, axes, scale, fit, line, traces) -> None:
    figure_on_x = fit["figure"] == axes[0]
    for uid, k in (("fit-line", 1), ("fit-lower", 2), ("fit-upper", 3)):
        t = traces.get(uid)
        if t is None:
            continue
        where = f"{name}: {uid}"
        tr.same(len(t.x), len(line), "*", "scatter", where + " points", "count")
        for gx, gy, row in zip(t.x, t.y, line):
            figure, multiple = (gx, gy) if figure_on_x else (gy, gx)
            tr.point(figure, row[0] * scale[fit["figure"]], "*", "scatter", where + " figure",
                     "the sample's range")
            tr.point(multiple, row[k], "*", "scatter", where + " multiple", "mart.warranted_fits")
    if "fit-line" in traces:
        tr.numbers(traces["fit-line"].name, [fit["n"]], "*", "scatter", f"{name}: legend of the line")


def _check_sentence(tr, name, axes, label, scale, points, left_out, cut, fit, text, no_log) -> None:
    """Every number of the sentence under the chart, by position, and the
    companies it names."""
    card = "scatter"
    numbers: list = [len(points)]
    counts = sorted(Counter(why for _, why in left_out).items(), key=lambda kv: (-kv[1], kv[0]))
    if left_out:
        numbers += [len(left_out), *(n for _, n in counts)]
        listed = ", ".join(f"{why} ({n})" for why, n in counts)
        tr.add(f"not plotted: {listed}. Not plotted: {', '.join(t for t, _ in left_out)}." in text,
               "*", card, f"{name}: companies not plotted", text[:200], "text",
               f"{listed}: {', '.join(t for t, _ in left_out)}")
    beyond = [(t, k, points[t][i]) for t in sorted(points) for i, k in enumerate(axes)
              if cut[k] is not None and not cut[k][0] <= points[t][i] <= cut[k][1]]
    if beyond:
        numbers += [CUT_IQRS, *(v for _, _, v in beyond)]
    for t, k, _ in beyond:
        tr.add(f"{t} {label[k]} " in text, t, card, f"{name}: beyond the {k} axis", text[:200], "text",
               "named under the chart")
    if fit is not None:
        slope = fit["slope_1"] / 100
        numbers += [fit["n"], fit["intercept"], abs(slope), fit["r_squared"], fit["r_squared"], 0.95]
        tr.add(f"x {'-' if slope < 0 else '+'} " in text, "*", card, f"{name}: sign of the slope",
               text[-200:], "text", f"the slope is {fit['slope_1']!r}")
    tr.same("neither axis is one" in text, bool(no_log), "*", card, f"{name}: log scale note", "text")
    tr.numbers(text, numbers, "*", card, f"{name}: sentence")


# ------------------------------------------------------------------ Compare
COMPARE_RATIOS = (("gross_margin", "pct"), ("operating_margin", "pct"), ("net_margin", "pct"),
                  ("fcf_margin", "pct"), ("roe", "pct"), ("roic", "pct"), ("revenue_growth", "pct"),
                  ("debt_to_equity", "x"), ("current_ratio", "x"), ("interest_cover", "x"),
                  ("shareholder_yield", "pct"))
LOWER_IS_BETTER = ("debt_to_equity",)


def _compare_label(ratio: str) -> str:
    return "Shareholder yield" if ratio == "shareholder_yield" else queries.RATIO_LABELS[ratio][0]


def _marks(m: Marts, period: str, pair, ratio: str) -> dict[str, str | None]:
    """Best and worst among the figures that can be ranked, when two differ."""
    ranked = {t: m.value(period, t, ratio) for t in pair
              if m.value(period, t, ratio) is not None and not m.not_meaningful(period, t, ratio)}
    out: dict[str, str | None] = dict.fromkeys(pair)
    if len(set(ranked.values())) > 1:
        good, bad = max(ranked.values()), min(ranked.values())
        if ratio in LOWER_IS_BETTER:
            good, bad = bad, good
        for t, v in ranked.items():
            out[t] = "best" if v == good else "worst" if v == bad else None
    return out


def _badge(c) -> str | None:
    return next((vt.text_of(x) for x in vt.walk(c) if type(x).__name__ == "Badge"), None)


def check_compare(tr: Trace, inputs: dict[str, val.Inputs], extract_dir, pair, panel) -> None:
    """Everything the Compare tab shows for the companies in `pair`."""
    m = tr.marts
    tr.screens["compare"] += 1
    message, table, cards, index_note, legend, note, dcf, index, *multiples = panel
    who = " / ".join(pair)
    tr.same(re.findall(r"[A-Z][A-Z.\-]*(?=[,.])", message.removeprefix("Comparing ")), list(pair), who,
            "compare ratios", f"{who}: message", "text")
    tr.same([vt.text_of(x).split(" ", 1) for x in legend],
            [[t, m.companies[t]["name"]] for t in pair], who, "compare charts", f"{who}: legend", "text")
    # The rows the table should have: a ratio with no version on a period has no row there.
    lines = [(r, k, p) for r, k in COMPARE_RATIOS for p in PERIODS
             if p == "fy" or any((p, t, r) in m.ratios for t in pair)]
    head, body = vt.rows_of(table)
    tr.same([vt.text_of(c) for c in head], ["Ratio", "Period", *pair], who, "compare ratios",
            f"{who}: columns", "text")
    tr.same(len(body), len(lines), who, "compare ratios", f"{who}: rows", "count")
    phone = [list(zip(vt._children(dl)[::2], vt._children(dl)[1::2]))
             for dl in vt.walk(cards) if type(dl).__name__ == "Dl"]
    tr.same([len(x) for x in phone], [len(lines)] * len(pair), who, "compare ratios",
            f"{who}: phone card rows", "count")
    for i, ((ratio, kind, period), cells) in enumerate(zip(lines, body)):
        where = f"{who}: {ratio} {period}"
        cells = list(cells)
        if len(cells) == len(pair) + 2:             # the ratio's own cell spans its lines
            _check_formulas(tr, who, where, period, pair, ratio, cells.pop(0))
        heading = {"fy": "Latest FY", "ttm": "TTM", "cal": f"Calendar {m.year}"}[period]
        tr.same(vt.text_of(cells[0]), heading, who, "compare ratios", where + " heading", "date")
        marks = _marks(m, period, pair, ratio)
        for k, (t, cell) in enumerate(zip(pair, cells[1:])):
            _check_ratio(tr, where, period, t, ratio, kind, marks[t], cell)
            if k < len(phone) and i < len(phone[k]):
                term, dd = phone[k][i]
                tr.same(vt.text_of(term), f"{_compare_label(ratio)}, {m.period_text(period, t)}", t,
                        "compare ratios", where + " phone card term", "date")
                _check_ratio(tr, where + " phone card", period, t, ratio, kind, marks[t], dd)
    _check_index(tr, who, pair, index, index_note)
    _check_multiples(tr, who, pair, multiples, note)
    _check_dcf(tr, who, pair, inputs, extract_dir, dcf)


def _check_formulas(tr, who, where, period, pair, ratio, cell) -> None:
    m = tr.marts
    parts = [vt.text_of(x) for x in vt._children(cell)]
    seen: list[str] = []
    for t in pair:
        f = m.formula(period, t, ratio)
        if f and f not in seen:
            seen.append(f)
    if ratio != "shareholder_yield":                 # its formula is a definition of the tab's own
        tr.same(parts[1], " or ".join(seen) or NA, who, "compare ratios", where + " formula", "text")
    better = "lower" if ratio in LOWER_IS_BETTER else "higher"
    tr.same((parts[0], parts[2]), (_compare_label(ratio), f"{better} is better"), who,
            "compare ratios", where + " label", "text")


def _check_ratio(tr, where, period, t, ratio, kind, mark, cell) -> None:
    m, card = tr.marts, "compare ratios"
    v = m.value(period, t, ratio)
    span = next(x for x in vt.walk(cell) if type(x).__name__ == "Span")
    tr.figure(vt.text_of(span), v, lambda: m.reason(period, t, ratio), t, card, where, kind,
              f"{period} {ratio}")
    tr.same(_badge(cell), mark, t, card, where + " mark", "mark")
    unranked = v is not None and m.not_meaningful(period, t, ratio)
    tr.same("not ranked" in vt.text_of(cell), unranked, t, card, where + " ranked", "mark")
    title, when = cell.title, m.period_text(period, t)
    formula = m.formula(period, t, ratio)
    start = "; ".join(x for x in (when, formula) if x)
    tr.add(title.startswith(start) and ("not ranked" in title) == unranked, t, card, where + " hover",
           title, "text", f"starts with {start!r}")
    if type(cell).__name__ == "Td":
        shown = [vt.text_of(x) for x in vt._children(cell)
                 if getattr(x, "className", None) == "cmp-period"]
        tr.same(shown[0], when.replace("TTM ", "").split(": ", 1)[-1], t, card, where + " period", "date")


def _check_index(tr, who, pair, fig, note) -> None:
    """Each revenue point against the raw 10-K revenue of its year."""
    m, card = tr.marts, "compare charts"
    revenue = {t: {y: v["revenue"] for y, v in m.years.get(t, {}).items() if v.get("revenue") is not None}
               for t in pair}
    common = set.intersection(*(set(r) for r in revenue.values()))
    tr.same(bool(fig.data), bool(common), who, card, f"{who}: revenue chart drawn", "count")
    if not common:
        tr.numbers(note, [], who, card, f"{who}: revenue note")
        return
    first = min(common)
    years = sorted({y for r in revenue.values() for y in r if y >= first})
    tr.numbers(note, [first, 100], who, card, f"{who}: revenue note")
    tr.same([d.name for d in fig.data], list(pair), who, card, f"{who}: revenue lines", "text")
    for t, line in zip(pair, fig.data):
        tr.same(list(line.x), [f"FY{y}" for y in years], t, card, f"{who}: revenue years", "fy")
        for y, got, c in zip(years, line.y, line.customdata):
            raw = revenue[t].get(y)
            tr.point(got, None if raw is None else raw / revenue[t][first] * 100, t, card,
                     f"{who}: revenue index FY{y}", f"raw 10-K revenue FY{y} / FY{first} x 100")
            tr.figure(c[0], raw, lambda: "no revenue tagged in that fiscal year", t, card,
                      f"{who}: revenue hover FY{y}", "usd_m", "revenue by fiscal year")
    tr.same([(s.y0, s.y1) for s in fig.layout.shapes], [(100, 100)], who, card,
            f"{who}: line at 100", "trace")


def _check_multiples(tr, who, pair, figs, note) -> None:
    """Each margin and return point against mart.ratios, a return on zero or
    negative equity or capital left out and named in the note."""
    m, card = tr.marts, "compare charts"
    revenue = [{y for y, v in m.years.get(t, {}).items() if v.get("revenue") is not None} for t in pair]
    common = set.intersection(*revenue)
    first = min(common) if common else 0
    years = sorted({y for (t, _, y) in m.history if t in pair and y >= first})
    left: dict[tuple[str, str], set[int]] = {}
    groups = (("gross_margin", "operating_margin", "net_margin"), ("roe", "roic"))
    want: dict[str, dict[str, list]] = {}
    for ratio in (r for g in groups for r in g):
        for t in pair:
            row = []
            for y in years:
                v = m.history.get((t, ratio, y))
                if v is not None and m.not_meaningful("fy", t, ratio, m.years.get(t, {}).get(y, {})):
                    left.setdefault((t, ratio), set()).add(y)
                    v = None
                row.append(v)
            want.setdefault(ratio, {})[t] = row
    figs = iter(figs)
    for group in groups:
        drawn = [v for r in group for t in pair for v in want[r][t] if v is not None]
        for ratio in group:
            fig = next(figs)
            tr.same(bool(fig.data), bool(drawn), who, card, f"{who}: {ratio} chart drawn", "count")
            if not drawn:
                continue
            low, high = min(0.0, *drawn), max(0.0, *drawn)
            pad = (high - low) * 0.05 or 0.05
            for got, w in zip(fig.layout.yaxis.range, (low - pad, high + pad)):
                tr.point(got, w * 100, who, card, f"{who}: {ratio} axis", "the group's shared range")
            tr.same([d.name for d in fig.data], list(pair), who, card, f"{who}: {ratio} lines", "text")
            for t, line in zip(pair, fig.data):
                tr.same(list(line.x), [f"FY{y % 100:02d}" for y in years], t, card,
                        f"{who}: {ratio} years", "fy")
                for y, got, c, v in zip(years, line.y, line.customdata, want[ratio][t]):
                    where = f"{who}: {ratio} FY{y}"
                    tr.point(got, None if v is None else v * 100, t, card, where, "mart.ratios")
                    tr.same(c[0], f"FY{y}", t, card, where + " hover year", "fy")
                    tr.figure(c[1], v, lambda: _history_reason(m, t, ratio, y, left), t, card,
                              where + " hover", "pct", f"{ratio} by fiscal year")
    named: dict[tuple[str, str], set[int]] = {}
    labels = {_compare_label(r).lower(): r for r in want}
    for t, label, span in re.findall(r"([A-Z][A-Z.\-]*) ([a-z ]+) left out for (FY[FY\d, \-]+):", note):
        shown = named.setdefault((t, labels.get(label, label)), set())
        for part in span.split(", "):
            ends = [int(p[2:]) for p in part.split("-")]
            shown.update(range(ends[0], ends[-1] + 1))
    tr.same(named, left, who, card, f"{who}: years left out", "fy")


def _history_reason(m: Marts, t: str, ratio: str, y: int, left) -> str | None:
    if y in left.get((t, ratio), ()):
        return "left out: equity or invested capital is zero or negative"
    v = m.years.get(t, {}).get(y)
    if v is None:
        return "no 10-K stored for that fiscal year"
    needs = NEEDS.get(ratio) or ("revenue",)
    gone = [_word(k) for k in needs if v.get(k) is None]
    if ratio == "gross_margin" and v.get("gross_profit") is None and v.get("cost_of_revenue") is None:
        gone.append("gross profit and cost of revenue")
    if gone:
        return " and ".join(gone) + " not tagged in the 10-K"
    if ratio == "roe" and m.years.get(t, {}).get(y - 1, {}).get("equity") is None:
        return "equity not tagged in the 10-K a year earlier"
    return None


def _check_dcf(tr, who, pair, inputs, extract_dir, box) -> None:
    """Each company's default DCF against its last close."""
    m, card = tr.marts, "compare dcf"
    cards = [c for c in vt.walk(box) if type(c).__name__ == "Card"]
    tr.same(len(cards), len(pair), who, card, f"{who}: cards", "count")
    for t, c in zip(pair, cards):
        where = f"{who}: default DCF"
        i = inputs[t]
        a = i.assumptions()
        value = (val.dcf(i.base, a).per_share if i.base is not None and a is not None
                 and a.discount_rate > a.terminal_growth else None)
        head = vt.text_of(vt._children(c)[0])
        tr.same(head.split()[:3], [t, f"FY{m.latest[t]}", "10-K"], t, card, where + " heading", "fy")
        shown = [[vt.text_of(x) for x in vt._children(dd)] for dd in vt.walk(c)
                 if type(dd).__name__ == "Dd"]
        tr.figure(shown[0][0], value, lambda: _dcf_reason(m, i, t), t, card, where, "usd",
                  "default DCF")
        if value is None:
            gone = _dcf_reason(m, i, t) or "?"
            named = shown[0][1] if len(shown[0]) > 1 else ""
            tr.add(all(part in named for part in gone.split(": ", 1)[-1].split(", ")), t, card,
                   where + " reason", named, "text", gone)
        raw = vt.raw_close_on_or_before(extract_dir, t, None)
        if raw is None:
            tr.figure(shown[1][0], None, lambda: "no stored close", t, card, where + " close", "usd",
                      "close")
        else:
            tr.numbers(shown[1][0], list(raw), t, card, where + " close")
        gap = None if value is None or raw is None else value / raw[0] - 1
        text = shown[2][0]
        tr.figure(text, None if gap is None else abs(gap),
                  lambda: "no close" if raw is None else "no default DCF value", t, card,
                  where + " gap", "pct", "DCF against the close")
        if gap is not None:
            tr.same(text.split(" ", 1)[-1], f"{'above' if gap >= 0 else 'below'} the close", t, card,
                    where + " side", "text")


def _dcf_reason(m: Marts, i: val.Inputs, t: str) -> str | None:
    """The filed lines or defaults the DCF lacks, each checked to be absent."""
    if i.base is None:
        v = m.lines["fy"].get(t) or {}
        lines = [k for k in i.missing_base if v.get(k) is None]
        return ("the latest 10-K lacks: " + ", ".join(_word(k) for k in lines)
                if lines and len(lines) == len(i.missing_base) else None)
    gone = [s.label.lower() for s in i.missing_assumptions()]
    return "no default for: " + ", ".join(gone) if gone else None


# ------------------------------------------------------------------ every screen
def screens(m: Marts) -> list[Screen]:
    """Every table screen, in the order the module's docstring lists them."""
    from . import screener as scr
    from .views.screener import PERCENTILE_OPTIONS
    out = []
    for period in PERIODS:
        out.append(Screen(period))
        for metric in scr.METRICS:
            have = [v for t in m.tickers if (v := m.value(period, t, metric.key)) is not None]
            typed = round(_middle(have) * (100 if metric.kind == "pct" else 1), 2) if have else 0.0
            out.append(Screen(period, metric.key, low=typed, sort=metric.key, descending=True))
            out.append(Screen(period, metric.key, high=typed, drop_missing=True, sort=metric.key))
        for option in PERCENTILE_OPTIONS:
            for scope in ("division", "all"):
                out.append(Screen(period, sort="percentile", descending=True, ratio=option["value"],
                                  scope=scope, pct_low=50))
    return out


def plots(s: Screen) -> list[tuple[str, str, bool]]:
    """The scatter's (x, y, log) states drawn for one screen."""
    from . import scatter as sc, screener as scr
    from .views.scatter import OPTIONS
    axes = [o["value"] for o in OPTIONS]
    if s.ratio:
        return []
    if s.metric is None:
        pairs = list(combinations(axes, 2))
        return [(x, y, False) for x, y in pairs] + [
            (x, y, True) for x, y in pairs if "x" in (scr.BY_KEY[x].kind, scr.BY_KEY[y].kind)]
    if s.metric not in axes or s.metric == sc.DEFAULT_X:
        return [(sc.DEFAULT_X, sc.DEFAULT_Y, False)]
    return [(s.metric, sc.DEFAULT_X, False)]


def compare_pairs(m: Marts) -> list[tuple[str, str]]:
    """PAIRS, then every company once, in ticker order."""
    known = m.tickers
    return [*PAIRS, *(p for p in zip(known[::2], known[1::2]) if p not in PAIRS)]


def check_price_note(tr: Trace) -> None:
    """The year in the period switch, and the note under the table: how many
    companies have a stored price."""
    from .views.screener import period_label, price_note
    con = tr.marts.con
    priced = {s for (s,) in con.execute("SELECT DISTINCT symbol FROM raw.prices").fetchall()}
    n, have = len(tr.marts.tickers), len(priced & set(tr.marts.tickers))
    numbers = [have] if have == n else [have, n, n - have]
    tr.same(period_label("cal", queries.calendar_year(con)), f"Calendar {tr.marts.year}", "*",
            "screener table", "period switch", "date")
    tr.numbers(price_note(queries.coverage(con)), numbers, "*", "screener table", "price note")


def run(ctx: vt.Context, pairs=None) -> Trace:
    """Render every screen as the app's callbacks do and check each figure."""
    from .views.compare import compare_panel
    from .views.scatter import scatter_panel
    from .views.screener import screener_result
    con = ctx.con
    tr = Trace(read_marts(con, ctx.values))
    check_price_note(tr)
    for s in screens(tr.marts):
        lows, highs, drop = s.controls()
        sort = [] if s.sort == "ticker" else [
            {"column_id": s.sort, "direction": "desc" if s.descending else "asc"}]
        check_table(tr, s, *screener_result(con, lows, highs, drop, sort, s.period, *s.percentile()))
        for x, y, log in plots(s):
            fig, text, _ = scatter_panel(con, x, y, ["log"] if log else [], True, False, lows, highs,
                                         drop, s.period, *s.percentile())
            check_scatter(tr, s, x, y, log, fig, text)
    names = {t: c["name"] for t, c in tr.marts.companies.items()}
    pairs = compare_pairs(tr.marts) if pairs is None else pairs
    inputs = {t: val.company_inputs(con, t) for t in {t for p in pairs for t in p}}
    for pair in pairs:
        check_compare(tr, inputs, ctx.extract_dir, pair, compare_panel(con, list(pair), names))
    return tr


def report(s: dict) -> str:
    n, na = s["screens"], s["not_available"]
    lines = [f"Screener and Compare figures traced to their source: {s['passed']:,} of "
             f"{s['checked']:,} on {n.get('screener table', 0)} tables, {n.get('scatter', 0)} scatters "
             f"and {n.get('compare', 0)} comparisons"]
    lines += [f"  {k}: {v['passed']:,} of {v['checked']:,}" for k, v in s["by_card"].items()]
    lines.append(f"  'not available', each with its missing input: {na['cells']:,}")
    lines += [f"    failed: {f['ticker']} | {f['card']} | {f['where']} | {f['printed'][:120]} | "
              f"{f['reason'][:200]}" for f in s["failures"]]
    return "\n".join(lines)
