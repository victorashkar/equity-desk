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
figure). Operating and net income growth are screened on the TTM and the
calendar year; in the fiscal-year mode they read "not available".

period="cal": one calendar year for every company (mart.ratios_calendar),
the latest year at least half the companies have (queries.calendar_year,
calendar 2025 on the committed extract): the four contiguous fiscal quarters
whose last one ends within 46 days of 31 December, so a screen compares the
same twelve months, give or take the days between the quarter ends. Growth
is against the previous calendar year. A year with a missing quarter, or
quarters that do not join, gives "not available". The market multiples are
priced on the latest close against the latest 10-K or TTM, the 3-year CAGR
has no calendar version and the percentile ranks only the latest fiscal year
and TTM, so these read "not available" in this mode.

Quality scores (mart.quality_scores, issue 138): the Piotroski F-score, the
Altman Z-score and the cash-flow accrual ratio of the latest fiscal year.
They are fiscal-year measures with no TTM or calendar-year version, so they
read "not available" in those modes. The F-score filters on the score and is
shown with the number of signals it is out of ("6 of 7"); the Z-score is
shown with its zone and variant (Z for manufacturers, Z'' for other
non-finance companies); a finance filer has no Z-score.

Beneish M-score (mart.quality_scores, issue 166): the eight-index score of
the latest fiscal year, shown against its -1.78 cut-off ('-2.35 below -1.78');
a filter is a range on the score, so 'low -1.78' keeps the flagged ones and
the cut-off itself. Like the other quality scores it is fiscal-year only,
and a finance filer, or a company missing one of the eight indices, has none.

Cash conversion cycle (mart.working_capital, issue 151): days sales
outstanding + days inventory outstanding - days payables outstanding of the
latest fiscal year, in days, on average balances. Like the quality scores it
is a fiscal-year measure, 'not available' on the TTM and the calendar year,
and for a company without receivables, inventory or payables (and for every
finance filer); a negative cycle (suppliers paid after customers) passes a
filter like any other value.

Shareholder yield (mart.capital_allocation, issue 152): dividends plus
buybacks less cash from shares issued in the latest fiscal year, over the
market value of equity at the month end nearest that fiscal year end. A
fiscal-year measure like the two above, 'not available' on the TTM and the
calendar year; a negative yield (more shares issued than bought back and paid
out) passes a filter like any other value.

Residuals of the warranted multiples (mart.warranted_multiples, issue 174):
the company's EV/EBIT or P/E less the one a regression across the non-finance
companies gives its ROIC, revenue growth and payout, in turns of the multiple.
Above zero the company trades on more than the regression gives. Both exist on
the latest fiscal year and the TTM, not on the calendar year; a finance filer,
and a company left out of the regression, has none.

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
from .queries import NOT_AVAILABLE, calendar_year, fmt, quarters_span


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str        # "pct" (stored as a fraction, entered as a percent), "x", or a plain
                     # number: "score" (the F-score), "z" (the Z-score), "m" (the
                     # M-score) or "days"
    group: str
    source: str      # mart.ratios, mart.valuation_snapshot, mart.quality_scores,
                     # mart.working_capital, mart.capital_allocation or
                     # mart.warranted_multiples


METRICS: list[Metric] = [
    Metric("revenue_growth", "Revenue growth", "pct", "Growth", "ratios"),
    Metric("revenue_cagr_3y", "Revenue CAGR, 3y", "pct", "Growth", "ratios"),
    Metric("operating_income_growth", "Operating income growth (TTM, CY)", "pct", "Growth", "ratios"),
    Metric("net_income_growth", "Net income growth (TTM, CY)", "pct", "Growth", "ratios"),
    Metric("gross_margin", "Gross margin", "pct", "Profitability", "ratios"),
    Metric("operating_margin", "Operating margin", "pct", "Profitability", "ratios"),
    Metric("net_margin", "Net margin", "pct", "Profitability", "ratios"),
    Metric("roe", "ROE", "pct", "Profitability", "ratios"),
    Metric("roic", "ROIC", "pct", "Profitability", "ratios"),
    Metric("debt_to_equity", "Debt to equity", "x", "Leverage", "ratios"),
    Metric("pe", "P/E", "x", "Valuation", "valuation"),
    Metric("ev_ebit", "EV/EBIT", "x", "Valuation", "valuation"),
    Metric("fcf_yield", "FCF yield", "pct", "Valuation", "valuation"),
    Metric("ev_ebit_residual", "EV/EBIT less warranted", "x", "Valuation", "warranted"),
    Metric("pe_residual", "P/E less warranted", "x", "Valuation", "warranted"),
    Metric("f_score", "Piotroski F-score", "score", "Quality", "quality"),
    Metric("z_score", "Altman Z-score", "z", "Quality", "quality"),
    Metric("cash_flow_accrual_ratio", "Accrual ratio (cash flow)", "pct", "Quality", "quality"),
    Metric("m_score", "Beneish M-score", "m", "Quality", "quality"),
    Metric("cash_conversion_cycle", "Cash conversion cycle", "days", "Working capital",
           "working_capital"),
    Metric("shareholder_yield", "Shareholder yield", "pct", "Capital allocation",
           "capital_allocation"),
]
BY_KEY = {m.key: m for m in METRICS}

_RATIO_KEYS = [m.key for m in METRICS if m.source == "ratios"]
_VALUATION_KEYS = [m.key for m in METRICS if m.source == "valuation"]
_QUALITY_KEYS = [m.key for m in METRICS if m.source == "quality"]
# Shown beside the quality scores: the count of signals, the zone and variant,
# the M-score's side of the cut-off.
_QUALITY_EXTRAS = ("f_signals", "z_zone", "z_model", "m_flag")
_QUALITY_COLS = ", ".join(f"q.{k}" for k in _QUALITY_KEYS + list(_QUALITY_EXTRAS))
_WC_KEYS = [m.key for m in METRICS if m.source == "working_capital"]
_CA_KEYS = [m.key for m in METRICS if m.source == "capital_allocation"]
_RESIDUAL_KEYS = [m.key for m in METRICS if m.source == "warranted"]
_NO_QUALITY = ", ".join([f"NULL::DOUBLE AS {k}" for k in _QUALITY_KEYS + _WC_KEYS + _CA_KEYS]
                        + [f"NULL::INTEGER AS f_signals", "NULL::VARCHAR AS z_zone",
                           "NULL::VARCHAR AS z_model", "NULL::BOOLEAN AS m_flag"])

PERIODS = {"fy": "Latest fiscal year", "ttm": "Trailing twelve months", "cal": "Calendar year"}
NO_TTM_VERSION = ("revenue_cagr_3y",)
NO_CALENDAR_VERSION = ("revenue_cagr_3y",)
NO_FY_VERSION = ("operating_income_growth", "net_income_growth")


def _residual_cols(basis: str) -> str:
    """The residual columns on one basis, as scalar subqueries (one row per
    company, basis and multiple)."""
    return ", ".join(f"(SELECT residual FROM mart.warranted_multiples wm WHERE wm.ticker = c.ticker "
                     f"AND wm.basis = '{basis}' AND wm.multiple = '{k.removesuffix('_residual')}') AS {k}"
                     for k in _RESIDUAL_KEYS)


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
       {", ".join(f"v.{k}" for k in _VALUATION_KEYS)},
       {_residual_cols("fy")},
       {_QUALITY_COLS},
       {", ".join(f"w.{k}" for k in _WC_KEYS)},
       {", ".join(f"a.{k}" for k in _CA_KEYS)}
FROM raw.companies c
LEFT JOIN latest l ON l.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
LEFT JOIN mart.valuation_snapshot v ON v.ticker = c.ticker
LEFT JOIN mart.quality_scores q ON q.ticker = c.ticker AND q.fiscal_year = l.fiscal_year
LEFT JOIN mart.working_capital w ON w.ticker = c.ticker AND w.fiscal_year = l.fiscal_year
LEFT JOIN mart.capital_allocation a ON a.ticker = c.ticker AND a.fiscal_year = l.fiscal_year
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
       {", ".join(f"v.{k}_ttm AS {k}" for k in _VALUATION_KEYS)},
       {_residual_cols("ttm")},
       {_NO_QUALITY}
FROM raw.companies c
LEFT JOIN latest l ON l.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
LEFT JOIN mart.valuation_snapshot v ON v.ticker = c.ticker
ORDER BY c.ticker
"""


# The same columns on one calendar year (the ? is the year), with the fiscal
# quarters it sums. The multiples have no calendar version: NULL.
CALENDAR_UNIVERSE_SQL = f"""
WITH y AS (
    SELECT ticker, calendar_year, first_fiscal_year, first_fiscal_quarter, fiscal_year AS last_fy,
           fiscal_quarter AS last_fq, contiguous, refusal_reason
    FROM mart.fundamentals_calendar WHERE calendar_year = ?
),
r AS (
    SELECT r.ticker,
           {", ".join(f"max(r.value) FILTER (WHERE r.ratio = '{k}') AS {k}"
                      for k in _RATIO_KEYS if k not in NO_CALENDAR_VERSION)}
    FROM mart.ratios_calendar r JOIN y USING (ticker, calendar_year)
    GROUP BY r.ticker
)
SELECT c.ticker, c.name, c.sic, c.sic_description AS industry, NULL::INTEGER AS fiscal_year,
       y.calendar_year, y.first_fiscal_year, y.first_fiscal_quarter, y.last_fy, y.last_fq,
       y.contiguous AS calendar_contiguous, y.refusal_reason AS calendar_refusal,
       {_cols(_RATIO_KEYS, NO_CALENDAR_VERSION)},
       {", ".join(f"NULL::DOUBLE AS {k}" for k in _VALUATION_KEYS + _RESIDUAL_KEYS)},
       {_NO_QUALITY}
FROM raw.companies c
LEFT JOIN y ON y.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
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
    period is "fy" (latest fiscal year), "ttm" (trailing twelve months) or
    "cal" (queries.calendar_year's calendar year). With `percentile_ratio`,
    each row also has "percentile": that ratio's percentile (0 to 1) within
    the company's SIC division, or across all companies with scope="all"
    (None on the calendar year, which is not ranked)."""
    if period not in PERIODS:
        raise ValueError(f"period must be one of {sorted(PERIODS)}, got {period!r}")
    if period == "cal":
        cur = con.execute(CALENDAR_UNIVERSE_SQL, [calendar_year(con)])
    else:
        cur = con.execute(UNIVERSE_SQL if period == "fy" else TTM_UNIVERSE_SQL)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    ranks = (pct.percentile_column(con, period, percentile_ratio, scope)
             if percentile_ratio and period != "cal" else {})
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


def period_text(r: dict) -> str:
    """The Period column: 'FY2025', 'TTM to 2026-10-02', or for a calendar
    year 'CY2025: FY2025 Q2 to FY2026 Q1' (the fiscal quarters it sums) or
    'CY2025: not available (a fiscal quarter is missing)'."""
    if r.get("fiscal_year"):
        return f"FY{r['fiscal_year']}"
    if r.get("ttm_end"):
        return f"TTM to {r['ttm_end']}"
    if r.get("calendar_year"):
        if r.get("calendar_contiguous"):
            return (f"CY{r['calendar_year']}: " + quarters_span(
                r["first_fiscal_year"], r["first_fiscal_quarter"], r["last_fy"], r["last_fq"]))
        return f"CY{r['calendar_year']}: {NOT_AVAILABLE} ({r['calendar_refusal']})"
    return NOT_AVAILABLE


Z_VARIANT = {"original": "Z", "z_double_prime": "Z''"}


def metric_text(r: dict, m: Metric) -> str:
    """A cell of the results table: the F-score with its count ('6 of 7'),
    the Z-score with its zone and variant ('2.41 grey, Z''), the M-score
    with its side of the -1.78 cut-off ('-2.35 below -1.78'), anything else
    by queries.fmt."""
    v = r.get(m.key)
    if v is None:
        return NOT_AVAILABLE
    if m.kind == "score":
        return f"{v:.0f} of {r['f_signals']}"
    if m.kind == "z":
        return f"{v:.2f} {r['z_zone']}, {Z_VARIANT[r['z_model']]}"
    if m.kind == "m":
        return f"{v:.2f} {'above' if r['m_flag'] else 'below'} -1.78"
    return fmt(v, m.kind)


def display_rows(rows: list[dict]) -> list[dict]:
    """Rows for the results table: formatted values, "not available" for None,
    and a link to the Company view."""
    out = []
    for r in rows:
        d = {"ticker": f"[{r['ticker']}](/?ticker={r['ticker']})", "name": r["name"],
             "industry": r["industry"] or NOT_AVAILABLE, "fiscal_year": period_text(r)}
        for m in METRICS:
            d[m.key] = metric_text(r, m)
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
