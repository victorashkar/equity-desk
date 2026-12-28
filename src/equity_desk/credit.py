"""The DCF's cost of debt against a synthetic credit rating.

The DCF's default cost of debt is interest expense over average debt
(valuation._cost_of_debt_default). It looks backward: a company that issued
fixed-rate bonds at 2% in 2021 still shows about 2% in 2025, whatever it
would pay to borrow today. The standard cross-check is a synthetic rating:

    interest coverage  = EBIT / interest expense               (operating income)
    rating, spread     = the band of the published table the coverage falls in
    synthetic cost of debt = 10-year Treasury on the DCF's date + that spread

The table is Damodaran's for large non-financial firms, committed as
data/reference/coverage_ratings.csv with its source URL and retrieval date.
A coverage at or above a band's lower bound and below the next band's takes
that band, the lowest band taking everything below (a loss is D2/D), as the
lookup in the published spreadsheet does; `rate` here and the SQL of
mart.credit_metrics apply the same rule, and the tests hold them to each
other on every row and at both sides of every edge.

mart.credit_metrics has the coverage, net debt / EBITDA and debt / capital of
every company and fiscal year, each with the reason when it is missing
(finance, insurance and real-estate filers are excluded with theirs). This
module reads it for the DCF card's credit section, builds the sentence that
compares the two costs of debt, and gives the backtest the same lookup on
the facts filed by each past 10-K.
"""

from __future__ import annotations

import bisect
import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import config

# The two costs of debt "differ" on the card when they are more than this apart.
DIFFERENCE = 0.01


@dataclass(frozen=True)
class Band:
    position: int              # 1 = the lowest coverage
    greater_than: float        # the page's "greater than" (the band's lower bound)
    up_to: float               # the page's "<= to", as printed
    rating: str
    spread: float              # default spread over the Treasury, a fraction


@dataclass(frozen=True)
class Table:
    bands: tuple[Band, ...]
    source_url: str
    data_as_of: str
    retrieved: str
    name: str

    def rate(self, coverage: float) -> Band:
        """The band a coverage falls in: the last whose lower bound it is at
        or above; below the second band's bound, the lowest."""
        floors = [b.greater_than for b in self.bands[1:]]
        return self.bands[bisect.bisect_right(floors, coverage)]


def load_table(path: Path = config.RATINGS_FILE) -> Table:
    with path.open() as fh:
        rows = list(csv.DictReader(fh))
    bands = tuple(Band(i, float(r["coverage_greater_than"]), float(r["coverage_up_to"]),
                       r["rating"], float(r["spread_pct"]) / 100)
                  for i, r in enumerate(rows, 1))
    first = rows[0]
    return Table(bands, first["source_url"], first["data_as_of"], first["retrieved"],
                 first["table"])


@lru_cache(maxsize=1)
def table() -> Table:
    return load_table()


def rate(coverage: float) -> Band:
    return table().rate(coverage)


# ---------------------------------------------------------------- the latest rating

@dataclass(frozen=True)
class Rating:
    """One fiscal year's row of mart.credit_metrics: the coverage and what it
    maps to, or the reason there is none."""
    fiscal_year: int
    ebit: float | None
    interest_expense: float | None
    coverage: float | None
    rating: str | None
    spread: float | None
    band_greater_than: float | None
    band_up_to: float | None
    reason: str | None         # why there is no coverage (None when there is one)

    @property
    def available(self) -> bool:
        return self.coverage is not None

    def cost_of_debt(self, risk_free: float) -> float | None:
        return None if self.spread is None else risk_free + self.spread


COLUMNS = ("ticker", "fiscal_year", "period_end", "sic", "ebit", "interest_expense",
           "depreciation", "ebitda", "long_term_debt", "short_term_debt", "total_debt", "cash",
           "net_debt", "equity", "interest_coverage", "coverage_reason", "rating_position",
           "rating", "default_spread", "band_greater_than", "band_up_to", "net_debt_to_ebitda",
           "net_debt_ebitda_reason", "debt_to_capital", "debt_capital_reason", "excluded_reason")


def rows(con, ticker: str) -> list[dict]:
    """Every fiscal year of mart.credit_metrics for one company, oldest first."""
    cur = con.execute(f"SELECT {', '.join(COLUMNS)} FROM mart.credit_metrics WHERE ticker = ? "
                      "ORDER BY fiscal_year", [ticker])
    return [dict(zip(COLUMNS, r)) for r in cur.fetchall()]


def _rating(r: dict) -> Rating:
    return Rating(r["fiscal_year"], r["ebit"], r["interest_expense"], r["interest_coverage"],
                  r["rating"], r["default_spread"], r["band_greater_than"], r["band_up_to"],
                  r["coverage_reason"])


def latest_rating(con, ticker: str, fiscal_year: int | None) -> Rating | None:
    """The rating of the fiscal year the DCF starts from; None when the mart
    has no row for it (or the table is not built)."""
    if fiscal_year is None:
        return None
    try:
        got = [r for r in rows(con, ticker) if r["fiscal_year"] == fiscal_year]
    except Exception:           # a warehouse built before mart.credit_metrics existed
        return None
    return _rating(got[0]) if got else None


def rating_from_row(row: dict) -> Rating:
    """The same rating from a fundamentals_wide-shaped dict (the backtest's
    facts as filed on a past date), by the rules of mart.credit_metrics; a
    finance filer is never passed here, the backtest skips it before."""
    fy, ebit, interest = row["fiscal_year"], row.get("operating_income"), row.get("interest_expense")
    reason = None
    if ebit is None:
        reason = f"no operating income (EBIT) tagged in FY{fy}"
    elif interest is None:
        reason = f"no interest expense tagged in FY{fy}"
    elif interest == 0:
        reason = f"interest expense is $0 in FY{fy}, so coverage has no finite value"
    elif interest < 0:
        reason = (f"interest expense is tagged as negative in FY{fy} (interest income or a net "
                  "figure), so it is not a cost to cover")
    if reason:
        return Rating(fy, ebit, interest, None, None, None, None, None, reason)
    cov = ebit / interest
    b = rate(cov)
    return Rating(fy, ebit, interest, cov, b.rating, b.spread, b.greater_than, b.up_to, None)


# ---------------------------------------------------------------- the card's comparison

def _pct(x: float) -> str:
    return f"{x * 100:.2f}%"


@dataclass(frozen=True)
class Check:
    """The synthetic cost of debt beside the DCF's default."""
    rating: Rating | None
    risk_free: float | None
    risk_free_date: str | None
    synthetic: float | None        # risk_free + spread
    default: float | None          # the DCF's default cost of debt (slider default)
    default_how: str

    @property
    def gap(self) -> float | None:
        if self.synthetic is None or self.default is None:
            return None
        return self.synthetic - self.default

    @property
    def differs(self) -> bool:
        return self.gap is not None and abs(self.gap) > DIFFERENCE

    def sentence(self) -> str:
        """What the two costs of debt say, and why they can differ."""
        r = self.rating
        if r is None:
            return "No synthetic rating: the latest fiscal year has no credit measures stored."
        if not r.available:
            return f"No synthetic rating for FY{r.fiscal_year}: {r.reason}."
        if self.risk_free is None:
            return "No synthetic cost of debt: no 10-year Treasury yield is stored."
        head = (f"FY{r.fiscal_year} interest coverage {r.coverage:.2f}x maps to {r.rating}, a "
                f"default spread of {_pct(r.spread)}; with the 10-year Treasury at "
                f"{_pct(self.risk_free)} on {self.risk_free_date} the synthetic cost of debt is "
                f"{_pct(self.synthetic)}")
        if self.default is None:
            return head + f". The DCF has no default cost of debt to compare: {self.default_how}."
        gap = self.gap
        if not self.differs:
            return (head + f", within one point of the {_pct(self.default)} the DCF takes by "
                           f"default ({abs(gap) * 100:.2f} points apart).")
        if gap > 0:
            return (head + f", {gap * 100:.2f} points above the {_pct(self.default)} the DCF "
                           "takes from interest expense over average debt. Interest over average "
                           "debt looks back: it stays low when the debt is fixed-rate and was "
                           "issued when rates were lower, when interest is capitalised into "
                           "assets under construction instead of being expensed, or when debt "
                           "raised late in the year has paid only a few months' interest. The "
                           "synthetic rate is closer to what new borrowing would cost today.")
        return (head + f", {-gap * 100:.2f} points below the {_pct(self.default)} the DCF takes "
                       "from interest expense over average debt. Interest over average debt can "
                       "run high when older debt carries coupons above today's rates, when the "
                       "interest line holds more than bond coupons (fees, lease or tax interest, "
                       "hedging losses), when floating-rate debt reset higher, or when debt "
                       "repaid late in the year is still in the interest but not in the "
                       "year-end balance; and a coverage-only rating does not see every risk a "
                       "rating agency would.")


def check(inputs) -> Check:
    """The comparison for a company's DCF inputs (valuation.Inputs)."""
    d = inputs.defaults.get("cost_of_debt")
    return Check(inputs.credit, inputs.risk_free, inputs.risk_free_date,
                 inputs.synthetic_cost_of_debt, d.value if d else None,
                 d.how if d else "not computed")
