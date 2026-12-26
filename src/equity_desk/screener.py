"""Stock screener over every company in the universe, on one of two periods.

period="fy" (the default): one row per company with the ratios of its latest
fiscal year from mart.ratios and the multiples from mart.valuation_snapshot
(only companies with a stored price have those). Fiscal years end in
different months, so this compares years that end up to a year apart.

period="ttm": the trailing twelve months to each company's latest quarter
end (mart.ratios_ttm), so every company is screened on four recent quarters;
the TTM multiples come from the snapshot's *_ttm columns. A TTM value is
missing when a quarter is missing or the quarters are not contiguous (it is
never the latest fiscal year instead), and the 3-year revenue CAGR has no
TTM version, so it reads "not available" in this mode. TTM growth (revenue,
operating income, net income) compares the TTM with the TTM four quarters
earlier (mart.ttm_growth: eight contiguous quarters, a positive year-earlier
figure). Operating and net income growth are screened on the TTM only; in
the fiscal-year mode they read "not available".

A value the filings do not give is None and is shown as "not available".

Filter rules, kept deliberately simple so they can be checked by hand:

- A filter is a closed range [low, high] on one metric; either bound may be
  left open (None). Bounds are inclusive.
- A company passes when every active filter holds for it (AND).
- A missing value does not fail a filter: the company stays in the result and
  the cell reads "not available". It is dropped only when the user asks for
  it (exclude_missing=True), and then only for metrics that have an active
  filter. A missing value is never treated as zero.
- Sorting puts missing values last in both directions; ties go by ticker.

Percentile filter: one ratio's percentile within the company's SIC division
(or across all companies) from mart.ratio_percentiles, on the same period
(latest fiscal year or TTM), as a column "percentile" from 0 to 1 that takes
a range filter like any metric, typed 0 to 100. A company whose ratio is not
ranked (missing, on negative equity or capital, or alone in its division)
has no percentile and follows the missing-value rule above.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import percentiles as pct
from .queries import NOT_AVAILABLE, fmt


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str        # "pct" (stored as a fraction, entered as a percent) or "x"
    group: str
    source: str      # mart.ratios or mart.valuation_snapshot


METRICS: list[Metric] = [
    Metric("revenue_growth", "Revenue growth", "pct", "Growth", "ratios"),
    Metric("revenue_cagr_3y", "Revenue CAGR, 3y", "pct", "Growth", "ratios"),
    Metric("operating_income_growth", "Operating income growth (TTM)", "pct", "Growth", "ratios"),
    Metric("net_income_growth", "Net income growth (TTM)", "pct", "Growth", "ratios"),
    Metric("gross_margin", "Gross margin", "pct", "Profitability", "ratios"),
    Metric("operating_margin", "Operating margin", "pct", "Profitability", "ratios"),
    Metric("net_margin", "Net margin", "pct", "Profitability", "ratios"),
    Metric("roe", "ROE", "pct", "Profitability", "ratios"),
    Metric("roic", "ROIC", "pct", "Profitability", "ratios"),
    Metric("debt_to_equity", "Debt to equity", "x", "Leverage", "ratios"),
    Metric("pe", "P/E", "x", "Valuation", "valuation"),
    Metric("ev_ebit", "EV/EBIT", "x", "Valuation", "valuation"),
    Metric("fcf_yield", "FCF yield", "pct", "Valuation", "valuation"),
]
BY_KEY = {m.key: m for m in METRICS}

_RATIO_KEYS = [m.key for m in METRICS if m.source == "ratios"]
_VALUATION_KEYS = [m.key for m in METRICS if m.source == "valuation"]

PERIODS = {"fy": "Latest fiscal year", "ttm": "Trailing twelve months"}
NO_TTM_VERSION = ("revenue_cagr_3y",)
NO_FY_VERSION = ("operating_income_growth", "net_income_growth")


def _cols(keys, missing) -> str:
    return ", ".join(("NULL::DOUBLE AS " + k) if k in missing else f"r.{k}" for k in keys)


# Latest fiscal year per company, ratios pivoted to columns, multiples joined
# on. LEFT JOINs keep every company even when a figure or a price is missing.
UNIVERSE_SQL = f"""
WITH latest AS (
    SELECT ticker, max(fiscal_year) AS fiscal_year FROM mart.fundamentals_wide GROUP BY ticker
),
r AS (
    SELECT r.ticker,
           {", ".join(f"max(r.value) FILTER (WHERE r.ratio = '{k}') AS {k}"
                      for k in _RATIO_KEYS if k not in NO_FY_VERSION)}
    FROM mart.ratios r JOIN latest l ON l.ticker = r.ticker AND l.fiscal_year = r.fiscal_year
    GROUP BY r.ticker
)
SELECT c.ticker, c.name, c.sic, c.sic_description AS industry, l.fiscal_year,
       {_cols(_RATIO_KEYS, NO_FY_VERSION)},
       {", ".join(f"v.{k}" for k in _VALUATION_KEYS)}
FROM raw.companies c
LEFT JOIN latest l ON l.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
LEFT JOIN mart.valuation_snapshot v ON v.ticker = c.ticker
ORDER BY c.ticker
"""


# The same columns on the trailing twelve months to each company's latest
# quarter end. A ratio with no TTM version is NULL.
TTM_UNIVERSE_SQL = f"""
WITH latest AS (
    SELECT ticker, fiscal_year, fiscal_quarter, period_end FROM mart.ttm WHERE is_latest
),
r AS (
    SELECT r.ticker,
           {", ".join(f"max(r.value) FILTER (WHERE r.ratio = '{k}') AS {k}"
                      for k in _RATIO_KEYS if k not in NO_TTM_VERSION)}
    FROM mart.ratios_ttm r JOIN latest l USING (ticker, fiscal_year, fiscal_quarter)
    GROUP BY r.ticker
)
SELECT c.ticker, c.name, c.sic, c.sic_description AS industry, NULL::INTEGER AS fiscal_year,
       l.period_end AS ttm_end,
       {_cols(_RATIO_KEYS, NO_TTM_VERSION)},
       {", ".join(f"v.{k}_ttm AS {k}" for k in _VALUATION_KEYS)}
FROM raw.companies c
LEFT JOIN latest l ON l.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
LEFT JOIN mart.valuation_snapshot v ON v.ticker = c.ticker
ORDER BY c.ticker
"""


@dataclass(frozen=True)
class Filter:
    metric: str
    low: float | None = None
    high: float | None = None

    @property
    def active(self) -> bool:
        return self.low is not None or self.high is not None


PERCENTILE = "percentile"


def universe(con, period: str = "fy", percentile_ratio: str | None = None,
             scope: str = "division") -> list[dict]:
    """One dict per company with raw (unformatted) metric values; None = missing.
    period is "fy" (latest fiscal year) or "ttm" (trailing twelve months).
    With `percentile_ratio`, each row also has "percentile": that ratio's
    percentile (0 to 1) within the company's SIC division, or across all
    companies with scope="all"."""
    if period not in PERIODS:
        raise ValueError(f"period must be one of {sorted(PERIODS)}, got {period!r}")
    cur = con.execute(UNIVERSE_SQL if period == "fy" else TTM_UNIVERSE_SQL)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    ranks = (pct.percentile_column(con, period, percentile_ratio, scope)
             if percentile_ratio else {})
    for r in rows:
        r[PERCENTILE] = ranks.get(r["ticker"])
    return rows


def passes(row: dict, filters: list[Filter], exclude_missing: bool = False) -> bool:
    for f in filters:
        if not f.active:
            continue
        v = row.get(f.metric)
        if v is None:
            if exclude_missing:
                return False
            continue
        if f.low is not None and v < f.low:
            return False
        if f.high is not None and v > f.high:
            return False
    return True


def apply_filters(rows: list[dict], filters: list[Filter], exclude_missing: bool = False) -> list[dict]:
    return [r for r in rows if passes(r, filters, exclude_missing)]


def sort_rows(rows: list[dict], key: str = "ticker", descending: bool = False) -> list[dict]:
    """Sort by one column; missing values go last whichever the direction."""
    present = [r for r in rows if r.get(key) is not None]
    missing = [r for r in rows if r.get(key) is None]
    present.sort(key=lambda r: r["ticker"])          # ties by ticker (stable sort)
    present.sort(key=lambda r: r[key], reverse=descending)
    missing.sort(key=lambda r: r["ticker"])
    return present + missing


def parse_bound(text, kind: str) -> float | None:
    """A bound as typed in the app: percent for "pct" metrics (15 means 15%),
    a plain multiple for "x" metrics. Blank means open."""
    if text is None or (isinstance(text, str) and not text.strip()):
        return None
    value = float(text)
    return value / 100 if kind == "pct" else value


def display_rows(rows: list[dict]) -> list[dict]:
    """Rows for the results table: formatted values, "not available" for None,
    and a link to the Company view."""
    out = []
    for r in rows:
        d = {"ticker": f"[{r['ticker']}](/?ticker={r['ticker']})", "name": r["name"],
             "industry": r["industry"] or NOT_AVAILABLE,
             "fiscal_year": (f"FY{r['fiscal_year']}" if r["fiscal_year"] else
                             f"TTM to {r['ttm_end']}" if r.get("ttm_end") else NOT_AVAILABLE)}
        for m in METRICS:
            d[m.key] = fmt(r.get(m.key), m.kind)
        p = r.get(PERCENTILE)
        d[PERCENTILE] = NOT_AVAILABLE if p is None else f"{p * 100:.0f}"
        out.append(d)
    return out


def screen(con, filters: list[Filter], exclude_missing: bool = False,
           sort_by: str = "ticker", descending: bool = False, period: str = "fy",
           percentile_ratio: str | None = None, scope: str = "division") -> list[dict]:
    """Query the universe, filter and sort: what one screener refresh does.
    A Filter on "percentile" needs `percentile_ratio`."""
    return sort_rows(apply_filters(universe(con, period, percentile_ratio, scope), filters,
                                   exclude_missing), sort_by, descending)
