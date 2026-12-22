"""Turn raw XBRL company facts into one value per concept per fiscal year.

Steps, in order:

1. Keep facts from annual reports (10-K, 10-K/A, 10-KT) in the concept's unit.
2. Flow items (revenue, cash flow) must cover a full year: 350 to 380 days,
   which allows 52- and 53-week fiscal years. Quarterly or six-month figures that
   appear inside a 10-K are dropped.
3. Balance-sheet items must be measured on a fiscal year end, i.e. a date that
   ends one of the company's annual periods.
4. The same period is often reported again in later filings (as the comparative
   column, or restated). The figure from the latest filing wins. Every earlier
   figure is kept in the history list with its accession number.
5. For each concept and year, the first tag in the dictionary's priority order
   that has a value is used. If none has a value the concept is missing for that
   year; nothing is estimated.

The fiscal year label is the calendar year in which the fiscal year ends
(Apple's year to 28 Sep 2024 is FY2024, Walmart's year to 31 Jan 2025 is
FY2025, matching how both companies name them). A year that ends in the first
seven days of January is labelled with the previous year, since 52/53-week
filers name it that way.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from .concepts import CONCEPTS, Concept
from .fetch import ANNUAL_FORMS, SEC_FACTS

MIN_YEAR_DAYS = 350
MAX_YEAR_DAYS = 380


@dataclass(frozen=True)
class Fact:
    ticker: str
    concept: str
    tag: str
    fiscal_year: int
    period_start: str | None
    period_end: str
    value: float
    unit: str
    accession: str
    form: str
    filed: str
    source_url: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Normalised:
    ticker: str
    cik: int
    name: str
    chosen: list[Fact]       # one fact per (concept, fiscal_year)
    history: list[Fact]      # every annual-report fact seen, including superseded ones
    missing: list[tuple[str, int]]  # (concept, fiscal_year) with no matching tag

    def value(self, concept: str, fiscal_year: int) -> float | None:
        for f in self.chosen:
            if f.concept == concept and f.fiscal_year == fiscal_year:
                return f.value
        return None

    def fiscal_years(self) -> list[int]:
        return sorted({f.fiscal_year for f in self.chosen})


def fiscal_year_label(period_end: str) -> int:
    d = date.fromisoformat(period_end)
    if d.month == 1 and d.day <= 7:
        return d.year - 1
    return d.year


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _annual_rows(facts: dict, concept: Concept, tag: str) -> list[dict]:
    body = facts.get("us-gaap", {}).get(tag)
    if not body:
        return []
    return [r for r in body.get("units", {}).get(concept.unit, [])
            if r.get("form") in ANNUAL_FORMS]


def _year_ends(facts: dict) -> set[str]:
    """Every date that ends a full-year duration fact in an annual report."""
    ends = set()
    for concept in CONCEPTS:
        if concept.kind != "duration":
            continue
        for tag in concept.tags:
            for r in _annual_rows(facts, concept, tag):
                if r.get("start") and MIN_YEAR_DAYS <= _days(r["start"], r["end"]) <= MAX_YEAR_DAYS:
                    ends.add(r["end"])
    return ends


def normalise(company_facts: dict, ticker: str) -> Normalised:
    cik = int(company_facts["cik"])
    facts = company_facts.get("facts", {})
    url = SEC_FACTS.format(cik=cik)
    year_ends = _year_ends(facts)

    history: list[Fact] = []
    # latest[(concept, tag, fiscal_year)] -> Fact from the latest filing
    latest: dict[tuple[str, str, int], Fact] = {}

    for concept in CONCEPTS:
        for tag in concept.tags:
            for r in _annual_rows(facts, concept, tag):
                if concept.kind == "duration":
                    if not r.get("start"):
                        continue
                    if not MIN_YEAR_DAYS <= _days(r["start"], r["end"]) <= MAX_YEAR_DAYS:
                        continue
                elif r["end"] not in year_ends:
                    continue
                fact = Fact(
                    ticker=ticker, concept=concept.key, tag=tag,
                    fiscal_year=fiscal_year_label(r["end"]),
                    period_start=r.get("start"), period_end=r["end"],
                    value=float(r["val"]), unit=concept.unit,
                    accession=r["accn"], form=r["form"], filed=r["filed"],
                    source_url=url,
                )
                history.append(fact)
                key = (concept.key, tag, fact.fiscal_year)
                prev = latest.get(key)
                if prev is None or (fact.filed, fact.accession) > (prev.filed, prev.accession):
                    latest[key] = fact

    years = sorted({k[2] for k in latest})
    chosen: list[Fact] = []
    missing: list[tuple[str, int]] = []
    for concept in CONCEPTS:
        for year in years:
            pick = next((latest[(concept.key, tag, year)] for tag in concept.tags
                         if (concept.key, tag, year) in latest), None)
            if pick is None:
                missing.append((concept.key, year))
            else:
                chosen.append(pick)

    history.sort(key=lambda f: (f.concept, f.fiscal_year, f.filed, f.accession))
    return Normalised(ticker=ticker, cik=cik, name=company_facts.get("entityName", ticker),
                      chosen=chosen, history=history, missing=missing)
