"""Where a company's ratio sits in its industry: the strips of the Company
view's ratio table and the screener's percentile filter.

Everything is read from mart.ratio_percentiles (dbt), which ranks each
company's latest fiscal-year and TTM ratios within its SIC division and
across all companies with PERCENT_RANK: 0 is the lowest value, 1 the
highest, tied companies share the lower rank, and a missing value or a
return or leverage ratio on zero or negative equity or capital is left
unranked with the reason. A percentile says where a figure sits, not
whether it is good.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from .queries import RATIO_LABELS, fmt
from .universe import DIVISION_NAMES

BASES = {"fy": "latest fiscal year", "ttm": "trailing twelve months"}
SCOPES = {"division": "within its SIC division", "all": "across all companies"}
# The ratio labels of the Company view, and the two growth ratios that only
# have a TTM version.
LABELS = {**RATIO_LABELS,
          "operating_income_growth": ("Operating income growth", "pct"),
          "net_income_growth": ("Net income growth", "pct")}


def ordinal(n: int) -> str:
    """1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st ..."""
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def as_percent_rank(p: float | None) -> str:
    """A 0 to 1 percentile as a whole number out of 100: 0.7283 -> '73rd'."""
    return "no percentile" if p is None else f"{ordinal(round(p * 100))}"


@dataclass(frozen=True)
class Strip:
    """One ratio's strip: the company's value and every ranked company of its
    division, with the median and its rank."""
    ticker: str
    ratio: str
    basis: str
    period: str
    division: str
    value: float | None
    reason: str | None                    # why the company is not ranked
    rank: int | None
    ranked: int                           # companies ranked in the division
    percentile: float | None
    median: float | None
    all_percentile: float | None
    all_ranked: int | None
    others: tuple[tuple[str, float], ...]  # (ticker, value) of every ranked company

    @property
    def division_name(self) -> str:
        return DIVISION_NAMES.get(self.division, self.division)

    @property
    def kind(self) -> str:
        return LABELS[self.ratio][1]

    @property
    def scale(self) -> tuple[float, float]:
        """The strip's ends: the lowest and highest ranked value, but no
        further out than Tukey's fences, 1.5 interquartile ranges beyond the
        first and third quartile (inclusive method), so one extreme company
        does not squeeze every other dot into one end."""
        values = sorted(v for _, v in self.others)
        lo, hi = values[0], values[-1]
        if len(values) >= 4:
            q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
            lo, hi = max(lo, q1 - 1.5 * (q3 - q1)), min(hi, q3 + 1.5 * (q3 - q1))
        return lo, hi

    def beyond(self, value: float) -> bool:
        """True for a value outside the strip's ends, drawn at the end as a ring."""
        lo, hi = self.scale
        return value < lo or value > hi

    def position(self, value: float) -> float:
        """Where a value sits on the strip, 0 to 100 percent of its width:
        linear between the strip's ends, a value beyond them at the end."""
        lo, hi = self.scale
        if hi == lo:
            return 50.0
        return min(100.0, max(0.0, (value - lo) / (hi - lo) * 100))

    def summary(self) -> str:
        """Short text beside the strip."""
        if self.reason:
            return f"not ranked: {self.reason}"
        if self.percentile is None:
            return "only company ranked in its division"
        return f"{as_percent_rank(self.percentile)} pct of {self.ranked}"

    def sentence(self, name: str) -> str:
        """The strip's tooltip: what the rank says, in words."""
        label = LABELS[self.ratio][0].lower()
        head = f"{name} {label}, {self.period}: {fmt(self.value, self.kind)}. "
        if self.reason:
            return (head + f"Not ranked ({self.reason}). The dots are the {self.ranked} "
                    f"{self.division_name} companies that are ranked.")
        if self.percentile is None:
            return head + f"The only {self.division_name} company with this ratio, so no percentile."
        return (head + f"{as_percent_rank(self.percentile)} percentile of {self.ranked} "
                f"{self.division_name} companies (0 = lowest value, 100 = highest; rank "
                f"{self.rank} from the bottom, ties share the lower rank); division median "
                f"{fmt(self.median, self.kind)}. Across all {self.all_ranked} ranked companies: "
                f"{as_percent_rank(self.all_percentile)} percentile. A high percentile is a high "
                "value, not a good one.")


def strips(con, ticker: str, basis: str = "fy") -> dict[str, Strip]:
    """{ratio: Strip} for one company on one basis; a ratio whose division has
    no ranked company (a bank ratio outside finance) has no strip."""
    if basis not in BASES:
        raise ValueError(f"basis must be one of {sorted(BASES)}, got {basis!r}")
    own = con.execute(
        "SELECT ratio, period, division, value, unranked_reason, division_rank, "
        "division_percentile, all_percentile, all_ranked FROM mart.ratio_percentiles "
        "WHERE ticker = ? AND basis = ?", [ticker, basis]).fetchall()
    out = {}
    for ratio, period, division, value, reason, rank, pct, all_pct, all_ranked in own:
        others = con.execute(
            "SELECT ticker, value FROM mart.ratio_percentiles WHERE basis = ? AND ratio = ? "
            "AND division = ? AND unranked_reason IS NULL ORDER BY value, ticker",
            [basis, ratio, division]).fetchall()
        if not others:
            continue
        median = con.execute(
            "SELECT median(value) FROM mart.ratio_percentiles WHERE basis = ? AND ratio = ? "
            "AND division = ? AND unranked_reason IS NULL", [basis, ratio, division]).fetchone()[0]
        out[ratio] = Strip(ticker, ratio, basis, period, division, value, reason, rank,
                           len(others), pct, median, all_pct, all_ranked, tuple(others))
    return out


def percentile_ratios(con, basis: str) -> list[str]:
    """The ratios with at least one percentile on this basis, in LABELS order."""
    have = {r for (r,) in con.execute(
        "SELECT DISTINCT ratio FROM mart.ratio_percentiles WHERE basis = ? "
        "AND all_percentile IS NOT NULL", [basis]).fetchall()}
    return [r for r in LABELS if r in have]


def percentile_column(con, basis: str, ratio: str, scope: str = "division") -> dict[str, float | None]:
    """{ticker: percentile} for every company on one basis and ratio; None when
    the company is not ranked or is alone in its division."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {sorted(SCOPES)}, got {scope!r}")
    col = "division_percentile" if scope == "division" else "all_percentile"
    return dict(con.execute(f"SELECT ticker, {col} FROM mart.ratio_percentiles "
                            "WHERE basis = ? AND ratio = ?", [basis, ratio]).fetchall())
