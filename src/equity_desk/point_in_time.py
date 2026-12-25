"""What the filings said on each date: figure vintages and cover-page share counts.

The stored fundamentals keep the latest filing's value of every figure, and a
10-Q repeats last year's quarter as its comparative column, so the stored
value of a quarter is usually the one filed a year later. A multiple at a
past month end must not use it. This module records, for each company, every
value a figure has had and the day it became public, so that the
multiples_history mart can take at each month end only what had been filed by
then (an ASOF join on the filing date).

How a vintage is found. For every date on which the company filed a 10-K or
10-Q (or an amendment), the normalisers the app uses (quarterly.py for the
fiscal quarters, xbrl_normalise.py for the fiscal years) are run again on the
company facts with every fact filed after that date removed (backtest.known_on).
A figure, identified by company, basis (quarter or fiscal year), line and
period end, gets a new vintage row the first time it appears and each time its
value changes; `known_from` is that filing date. So a quarter first filed in
its own 10-Q enters on that 10-Q's date, a fourth quarter (the fiscal year
minus the first three) on the 10-K's date, and a restated value only from the
filing that restated it. The rules for picking tags, deriving quarters and
letting the latest filing win are exactly those of the stored figures; only
the facts they see are cut at the date.

Cover-page share counts (dei:EntityCommonStockSharesOutstanding) are kept for
every 10-K and 10-Q, with the date the count is given for (`as_of`) and the
date it was filed.

Run:  python -m equity_desk.point_in_time KO   (prints Coca-Cola's vintages)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .backtest import known_on
from .fetch import ANNUAL_FORMS, QUARTERLY_FORMS
from .quarterly import normalise_quarters
from .xbrl_normalise import normalise

FILING_FORMS = ANNUAL_FORMS | QUARTERLY_FORMS
# The lines a multiple reads. Quarters: the three flows summed over four
# quarters and the debt and cash at the last quarter end. Fiscal years: the
# same flows and lines, plus the bridge lines that only the 10-K tags.
QUARTER_LINES = ("revenue", "operating_income", "net_income",
                 "long_term_debt", "short_term_debt", "cash")
YEAR_LINES = QUARTER_LINES + ("short_term_investments", "preferred_stock",
                              "noncontrolling_interests", "redeemable_noncontrolling_interests")
# The first filing date a vintage is kept for: the stored closes start on
# 27 December 2016, so the earliest month end needs the 10-K and 10-Qs filed
# in 2016 (fiscal years ending in 2015).
FIRST_FILING = "2015-01-01"


@dataclass(frozen=True)
class Vintage:
    ticker: str
    basis: str                  # "quarter" or "year"
    concept: str
    fiscal_year: int
    fiscal_quarter: int | None  # None for a fiscal year
    period_start: str | None    # None for a balance sheet line (or an unknown quarter start)
    period_end: str
    value: float
    tag: str
    accession: str
    form: str
    filed: str                  # filing date of the fact itself (the latest input's, if derived)
    known_from: str             # the first filing date on which the figure had this value
    derived: bool

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CoverShares:
    ticker: str
    as_of: str                  # the date the cover page gives the count for
    shares: float
    accession: str
    form: str
    filed: str

    def as_dict(self) -> dict:
        return asdict(self)


def filing_dates(company_facts: dict, forms=FILING_FORMS, since: str = FIRST_FILING) -> list[str]:
    """Every date on which a fact from one of `forms` was filed."""
    dates = {r["filed"] for tags in company_facts.get("facts", {}).values()
             for body in tags.values() for rows in body.get("units", {}).values()
             for r in rows if r.get("form") in forms and r.get("filed", "") >= since}
    return sorted(dates)


def _quarters_on(quarter_facts: dict, ticker: str, day: str) -> dict:
    """{(basis, concept, period_end): fact} of the quarters, on facts filed by `day`."""
    return {("quarter", f.concept, f.period_end): f
            for f in normalise_quarters(known_on(quarter_facts, day), ticker).chosen
            if f.concept in QUARTER_LINES}


def _years_on(annual_facts: dict, ticker: str, day: str) -> dict:
    """The same for the fiscal years. xbrl_normalise reads 10-K rows only, so
    its result changes only on a day a 10-K (or amendment) was filed."""
    return {("year", f.concept, f.period_end): f
            for f in normalise(known_on(annual_facts, day), ticker).chosen
            if f.concept in YEAR_LINES}


def vintages(quarter_facts: dict, annual_facts: dict, ticker: str) -> list[Vintage]:
    """Every value each figure has had, with the filing date it became public.

    `quarter_facts` are the company facts with the 10-Q instance rows merged
    in (xbrl_instance.load_company_facts), `annual_facts` with the 10-K
    extension rows (xbrl_instance.load_annual_facts), as the warehouse reads them."""
    annual_days = set(filing_dates(annual_facts, ANNUAL_FORMS))
    days = sorted(set(filing_dates(quarter_facts)) | annual_days)
    seen: dict[tuple, float] = {}
    out: list[Vintage] = []
    for day in days:
        figures = _quarters_on(quarter_facts, ticker, day)
        if day in annual_days:
            figures.update(_years_on(annual_facts, ticker, day))
        for key, f in sorted(figures.items()):
            if key in seen and seen[key] == f.value:
                continue
            seen[key] = f.value
            basis = key[0]
            out.append(Vintage(
                ticker, basis, f.concept, f.fiscal_year,
                f.fiscal_quarter if basis == "quarter" else None,
                f.period_start, f.period_end, f.value, f.tag, f.accession, f.form, f.filed,
                day, bool(f.derived)))
    return out


def cover_shares(company_facts: dict, ticker: str) -> list[CoverShares]:
    """Every cover-page share count a 10-K or 10-Q (or amendment) gave."""
    rows = (company_facts.get("facts", {}).get("dei", {})
            .get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []))
    return [CoverShares(ticker, r["end"], float(r["val"]), r["accn"], r["form"], r["filed"])
            for r in rows if r.get("form") in FILING_FORMS]


if __name__ == "__main__":   # python -m equity_desk.point_in_time TICKER
    import sys

    from . import config
    from .xbrl_instance import load_annual_facts, load_company_facts

    ticker = sys.argv[1] if len(sys.argv) > 1 else "KO"
    for v in vintages(load_company_facts(config.EXTRACT_DIR, ticker),
                      load_annual_facts(config.EXTRACT_DIR, ticker), ticker):
        print(v.known_from, v.basis, v.concept, v.period_end, f"{v.value:,.0f}", v.accession)
