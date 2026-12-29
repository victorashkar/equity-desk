"""The Screener's scatter: the companies that pass the screener's filters on
two of its metrics, grouped by SIC division, with each division's median.

The rows are the screener's own (views.screener.screened_rows), so a point
is the same number as the table cell of the same company. Rules, kept so
they can be checked by hand:

- A company is plotted only when both of its values are present. A missing
  value is never plotted at zero: the company is counted under the chart
  with the reason ("EV/EBIT not available").
- On a log axis (offered for the multiples, metrics of kind "x") a value of
  zero or below cannot be drawn; such a company is counted the same way
  ("EV/EBIT zero or negative, log axis").
- A division's median lines are the median of the x values and the median
  of the y values of that division's plotted companies (the middle value,
  or the mean of the two middle values for an even count), drawn only when
  at least MIN_FOR_MEDIAN companies of the division are plotted.
- A linear axis stops at the last plotted value within AXIS_IQRS
  interquartile ranges of the quartiles when some values lie past that, so
  one company with almost no invested capital (McKesson's ROIC of 1,348%)
  does not flatten the rest. Eight ranges, not the usual three of an outlier
  test, so that high but ordinary figures (Apple's 84% ROIC) stay on the
  chart. The companies past it stay in the traces and the data table and
  are named under the chart with their value. A log axis is not cut.
- The division is the SEC's SIC division of the company's 4-digit code
  (universe.SIC_DIVISIONS), the same grouping the percentile column uses.

- The regression line (mart.warranted_fits, issue 174) is drawn when one axis is
  EV/EBIT or P/E and the other a figure that multiple is regressed on alone:
  EV/EBIT against ROIC or revenue growth, P/E against revenue growth, on the
  latest fiscal year or the TTM. It is fitted on every non-finance company in
  the regression's sample, whatever the filters show, and drawn over the
  plotted part of the figure's range. The band is where the line itself could
  lie at 95% confidence, as on the beta chart:
  fitted +- t(0.975, n - 2) x s x sqrt(1/n + (x - mean)^2 / Sxx).

Each point carries the formula of both values: the ratio marts store one per
company and period (gross margin says when gross profit is not tagged); the
multiples' formulas are those of mart.valuation_snapshot.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import screener as scr
from .queries import calendar_year, fmt
from .universe import DIVISION_NAMES, sic_division
from .valuation import t_critical

DEFAULT_X = "ev_ebit"
DEFAULT_Y = "roic"
MIN_FOR_MEDIAN = 2
AXIS_IQRS = 8
MIN_FOR_AXIS_CUT = 4
NO_DIVISION = "?"

# The multiples' formulas, as mart.valuation_snapshot computes them.
VALUATION_FORMULAS = {
    "fy": {
        "pe": "Close / (diluted EPS of the latest 10-K / later split factor)",
        "ev_ebit": "(Market cap + LongTermDebt + ShortTermDebt - Cash + other claims) "
                   "/ OperatingIncomeLoss, latest 10-K",
        "fcf_yield": "(Operating cash flow - Capital expenditure) / Market cap, latest 10-K",
    },
    "ttm": {
        "pe": "Market cap / TTM NetIncomeLoss",
        "ev_ebit": "(Market cap + LongTermDebt + ShortTermDebt - Cash at the latest quarter end "
                   "+ other claims) / TTM OperatingIncomeLoss",
        "fcf_yield": "(TTM Operating cash flow - TTM Capital expenditure) / Market cap",
    },
    # The multiples have no calendar-year version (screener.CALENDAR_UNIVERSE_SQL).
    "cal": {k: "no calendar-year version" for k in ("pe", "ev_ebit", "fcf_yield")},
}

FY_FORMULAS_SQL = """
WITH latest AS (SELECT ticker, max(fiscal_year) AS fiscal_year FROM mart.fundamentals_wide
                GROUP BY ticker)
SELECT r.ticker, r.ratio, r.formula FROM mart.ratios r
JOIN latest l ON l.ticker = r.ticker AND l.fiscal_year = r.fiscal_year
WHERE r.ratio IN ({keys})
"""
TTM_FORMULAS_SQL = """
SELECT r.ticker, r.ratio, r.formula FROM mart.ratios_ttm r
JOIN mart.ttm t USING (ticker, fiscal_year, fiscal_quarter)
WHERE t.is_latest AND r.ratio IN ({keys})
GROUP BY ALL
"""
CALENDAR_FORMULAS_SQL = """
SELECT r.ticker, r.ratio, r.formula FROM mart.ratios_calendar r
WHERE r.calendar_year = ? AND r.ratio IN ({keys})
"""


def formulas(con, period: str, keys: list[str]) -> dict[tuple[str, str], str]:
    """{(ticker, metric): formula} for the chosen metrics on one period."""
    out: dict[tuple[str, str], str] = {}
    ratio_keys = [k for k in keys if scr.BY_KEY[k].source == "ratios"]
    if ratio_keys:
        sql = {"fy": FY_FORMULAS_SQL, "ttm": TTM_FORMULAS_SQL,
               "cal": CALENDAR_FORMULAS_SQL}[period].format(keys=", ".join("?" for _ in ratio_keys))
        params = ([calendar_year(con)] if period == "cal" else []) + ratio_keys
        for ticker, ratio, formula in con.execute(sql, params).fetchall():
            out[(ticker, ratio)] = formula
    return out


def formula_for(table: dict, period: str, ticker: str, metric: str) -> str:
    if scr.BY_KEY[metric].source == "valuation":
        return VALUATION_FORMULAS[period][metric]
    return table.get((ticker, metric), "no formula stored")


def division_of(row: dict) -> str:
    return sic_division(row.get("sic")) or NO_DIVISION


# Legend labels short enough for a 375 px phone; hover and 'Show data' give
# the full division name.
SHORT_NAMES = {"A": "Agriculture", "B": "Mining", "C": "Construction", "D": "Manufacturing",
               "E": "Transport, utilities", "F": "Wholesale", "G": "Retail",
               "H": "Finance, real estate", "I": "Services", "J": "Public admin.",
               "K": "Nonclassifiable"}


def division_name(code: str) -> str:
    return DIVISION_NAMES.get(code, "No SIC division")


def short_name(code: str) -> str:
    return SHORT_NAMES.get(code, "No SIC division")


LINE_POINTS = 25


@dataclass(frozen=True)
class FitLine:
    """A one-variable row of mart.warranted_fits."""
    multiple: str                 # the metric regressed: ev_ebit or pe
    figure: str                   # the metric it is regressed on: roic or revenue_growth
    n: int
    r_squared: float
    residual_se: float
    intercept: float
    slope: float
    slope_se: float
    low: float                    # the figure's range and mean in the sample
    high: float
    mean: float

    def fitted(self, value: float) -> float:
        return self.intercept + self.slope * value

    def band(self, value: float) -> tuple[float, float]:
        """The 95% confidence interval of the line at one value of the figure."""
        # slope_se = s / sqrt(Sxx), so (x - mean)^2 / Sxx x s^2 = ((x - mean) x slope_se)^2
        half = t_critical(self.n - 2) * math.hypot(self.residual_se / math.sqrt(self.n),
                                                   (value - self.mean) * self.slope_se)
        return self.fitted(value) - half, self.fitted(value) + half


def fit_line(con, period: str, x: str, y: str) -> FitLine | None:
    """The stored fit for the two axes, whichever holds the multiple; None
    when the multiple is not regressed on the other axis alone."""
    row = con.execute(
        "SELECT multiple, model, n, r_squared, residual_se, intercept, slope_1, slope_1_se, "
        "input_1_min, input_1_max, input_1_mean FROM mart.warranted_fits WHERE engine = 'duckdb' "
        "AND basis = ? AND ((multiple = ? AND model = ?) OR (multiple = ? AND model = ?))",
        [period, x, y, y, x]).fetchone()
    return FitLine(*row) if row else None


@dataclass(frozen=True)
class Point:
    ticker: str
    name: str
    division: str
    x: float
    y: float
    x_formula: str
    y_formula: str


@dataclass
class Group:
    division: str
    points: list[Point] = field(default_factory=list)

    @property
    def name(self) -> str:
        return division_name(self.division)

    @property
    def short_name(self) -> str:
        return short_name(self.division)

    @property
    def x_median(self) -> float | None:
        return median([p.x for p in self.points])

    @property
    def y_median(self) -> float | None:
        return median([p.y for p in self.points])


@dataclass
class Plot:
    x: str
    y: str
    period: str
    log_x: bool
    log_y: bool
    groups: list[Group]
    not_plotted: list[tuple[str, str]]          # (ticker, reason)
    fit: FitLine | None = None

    @property
    def points(self) -> list[Point]:
        return [p for g in self.groups for p in g.points]

    @property
    def x_range(self) -> tuple[float, float] | None:
        return None if self.log_x else axis_range([p.x for p in self.points])

    @property
    def y_range(self) -> tuple[float, float] | None:
        return None if self.log_y else axis_range([p.y for p in self.points])

    def line(self) -> list[tuple[float, float, float, float]]:
        """The regression line as (figure, fitted, band low, band high) at evenly
        spaced values of the figure, over the part of the sample's range that
        the plotted companies cover; empty without a fit. A log axis cannot
        draw a band edge at or below zero, so those values are left out."""
        if self.fit is None:
            return []
        on_x = self.fit.figure == self.x
        values = [p.x if on_x else p.y for p in self.points]
        cut = self.x_range if on_x else self.y_range
        if not values:
            return []
        lo, hi = cut or (min(values), max(values))
        lo, hi = max(lo, self.fit.low), min(hi, self.fit.high)
        if lo >= hi:
            return []
        out = []
        for i in range(LINE_POINTS):
            v = lo + (hi - lo) * i / (LINE_POINTS - 1)
            row = (v, self.fit.fitted(v), *self.fit.band(v))
            if not (self.log_y if on_x else self.log_x) or row[2] > 0:
                out.append(row)
        return out

    def beyond(self) -> list[tuple[Point, str]]:
        """The plotted companies past an axis cut, with the metric that is."""
        out = []
        for p in sorted(self.points, key=lambda p: p.ticker):
            past = [key for key, v, r in ((self.x, p.x, self.x_range), (self.y, p.y, self.y_range))
                    if r is not None and not r[0] <= v <= r[1]]
            out.extend((p, key) for key in past)
        return out


def fences(values: list[float]) -> tuple[float, float] | None:
    """Q1 - AXIS_IQRS x IQR and Q3 + AXIS_IQRS x IQR, the quartiles by linear
    interpolation (PERCENTILE.INC); None below MIN_FOR_AXIS_CUT values."""
    if len(values) < MIN_FOR_AXIS_CUT:
        return None
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return q1 - AXIS_IQRS * (q3 - q1), q3 + AXIS_IQRS * (q3 - q1)


def axis_range(values: list[float]) -> tuple[float, float] | None:
    """Where a linear axis is cut: the lowest and highest values inside the
    fences, or None when every value lies inside them."""
    f = fences(values)
    if f is None or all(f[0] <= v <= f[1] for v in values):
        return None
    inside = [v for v in values if f[0] <= v <= f[1]]
    return min(inside), max(inside)


def median(values: list[float]) -> float | None:
    """The middle value, or the mean of the two middle ones; None below
    MIN_FOR_MEDIAN values."""
    return statistics.median(values) if len(values) >= MIN_FOR_MEDIAN else None


def can_log(metric: str) -> bool:
    """A log axis is offered for the multiples only."""
    return scr.BY_KEY[metric].kind == "x"


def _reason(row: dict, x: str, y: str, log_x: bool, log_y: bool) -> str | None:
    lx, ly = scr.BY_KEY[x].label, scr.BY_KEY[y].label
    missing = [label for key, label in ((x, lx), (y, ly)) if row.get(key) is None]
    if missing:
        return " and ".join(missing) + " not available"
    bad = [label for key, label, log in ((x, lx, log_x), (y, ly, log_y))
           if log and row[key] <= 0]
    if bad:
        return " and ".join(bad) + " zero or negative (log axis)"
    return None


def plot_data(rows: list[dict], x: str, y: str, period: str = "fy",
              formula_table: dict | None = None, log: bool = False,
              fit: FitLine | None = None) -> Plot:
    """The screener's filtered rows split into plotted points by division and
    the companies not plotted with their reason. `log` puts each axis whose
    metric is a multiple on a log scale."""
    if x not in scr.BY_KEY or y not in scr.BY_KEY:
        raise ValueError(f"unknown metric {x!r} or {y!r}")
    log_x, log_y = log and can_log(x), log and can_log(y)
    table = formula_table or {}
    groups: dict[str, Group] = {}
    not_plotted = []
    for r in sorted(rows, key=lambda r: r["ticker"]):
        reason = _reason(r, x, y, log_x, log_y)
        if reason:
            not_plotted.append((r["ticker"], reason))
            continue
        d = division_of(r)
        groups.setdefault(d, Group(d)).points.append(Point(
            r["ticker"], r["name"], d, r[x], r[y],
            formula_for(table, period, r["ticker"], x), formula_for(table, period, r["ticker"], y)))
    return Plot(x, y, period, log_x, log_y, [groups[k] for k in sorted(groups)], not_plotted, fit)


def fit_text(plot: Plot) -> str:
    """The regression line in words, or nothing when the axes have none."""
    f = plot.fit
    if f is None or not plot.line():
        return ""
    multiple, figure = scr.BY_KEY[f.multiple].label, scr.BY_KEY[f.figure].label
    per_point = f.slope / 100
    explained = f"{f.r_squared:.1%}"
    return (f" Regression line over {f.n} non-finance companies, whatever the filters: {multiple} = "
            f"{f.intercept:.1f}x {'-' if per_point < 0 else '+'} {abs(per_point):.3f}x for each "
            f"percentage point of {figure}, R-squared {f.r_squared:.3f} ({figure} alone accounts "
            f"for {explained} of the differences in {multiple}); the band is the line's 95% "
            "confidence interval.")


def beyond_text(plot: Plot) -> str:
    """The companies past an axis cut, named with their value."""
    items = plot.beyond()
    if not items:
        return ""
    shown = ", ".join(f"{p.ticker} {scr.BY_KEY[key].label} "
                      f"{fmt(p.x if key == plot.x else p.y, scr.BY_KEY[key].kind)}"
                      for p, key in items)
    return (f" Beyond the axes, which stop at the last value within {AXIS_IQRS} interquartile "
            f"ranges of the quartiles: {shown} (in 'Show data'; Autoscale shows them).")


def not_plotted_text(plot: Plot) -> str:
    """'12 not plotted: EV/EBIT not available (9), ROIC not available (3).'
    with the tickers, or that every filtered company is plotted."""
    n = len(plot.not_plotted)
    plotted = len(plot.points)
    head = f"{plotted} {'company' if plotted == 1 else 'companies'} plotted"
    if not n:
        return head + "; every company that passes the filters has both values."
    counts = Counter(reason for _, reason in plot.not_plotted)
    reasons = ", ".join(f"{reason} ({k})" for reason, k in
                        sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    tickers = ", ".join(t for t, _ in plot.not_plotted)
    return f"{head}. {n} not plotted: {reasons}. Not plotted: {tickers}."
