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
   that has a value is used.
6. If no tag has a value and the concept has a derivation (see concepts.py),
   the derivation is tried on the same year's reported inputs (it is also
   told which inputs the company reports in any year). The result is
   marked derived=True and its tag field holds "derived: <formula>". If the
   inputs are missing too, the concept is missing for that year; nothing is
   estimated.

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
    derived: bool = False   # computed from other reported tags by a stated rule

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


def _latest_by_tag(facts: dict, concept: Concept, tags, year_ends: set[str], ticker: str,
                   url: str, history: list[Fact] | None) -> dict[tuple[str, int], Fact]:
    """Latest-filed fact for each (tag, fiscal year), applying the full-year and
    year-end filters. Every accepted fact is appended to `history` if given."""
    latest: dict[tuple[str, int], Fact] = {}
    for tag in tags:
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
                source_url=r.get("src", url),
            )
            if history is not None:
                history.append(fact)
            key = (tag, fact.fiscal_year)
            prev = latest.get(key)
            if prev is None or (fact.filed, fact.accession) > (prev.filed, prev.accession):
                latest[key] = fact
    return latest


def _derive(concept: Concept, inputs: dict[tuple[str, int], Fact], year: int) -> Fact | None:
    def lookup(tag: str) -> float | None:
        f = inputs.get((tag, year))
        return f.value if f else None

    tagged = frozenset(t for t, _ in inputs)
    got = concept.derivation.compute(lookup, tagged)
    if got is None:
        return None
    value, used, formula = got
    # The latest-filed input names the filing; between inputs of one filing, a
    # part read from the 10-K document itself (an extension tag) names that
    # document, the one place every part can be seen.
    base = max((inputs[(t, year)] for t in used),
               key=lambda f: (f.filed, f.accession, "/api/xbrl/companyfacts/" not in f.source_url))
    if len(used) == 1 and value == base.value:
        # A one-input result is simply the reported tag, not a derivation
        # (unless the rule changes its sign: net debt issued from a
        # repayments line alone).
        return Fact(**{**base.as_dict(), "concept": concept.key})
    return Fact(**{**base.as_dict(), "concept": concept.key, "tag": f"derived: {formula}",
                   "value": value, "derived": True})


def normalise(company_facts: dict, ticker: str) -> Normalised:
    cik = int(company_facts["cik"])
    facts = company_facts.get("facts", {})
    url = SEC_FACTS.format(cik=cik)
    year_ends = _year_ends(facts)

    history: list[Fact] = []
    latest: dict[str, dict[tuple[str, int], Fact]] = {
        c.key: _latest_by_tag(facts, c, c.tags, year_ends, ticker, url, history) for c in CONCEPTS
    }
    derivation_inputs = {
        c.key: _latest_by_tag(facts, c, c.derivation.inputs, year_ends, ticker, url, None)
        for c in CONCEPTS if c.derivation
    }

    years = sorted({y for by_tag in latest.values() for (_, y) in by_tag})
    chosen: list[Fact] = []
    missing: list[tuple[str, int]] = []
    for concept in CONCEPTS:
        for year in years:
            pick = next((latest[concept.key][(tag, year)] for tag in concept.tags
                         if (tag, year) in latest[concept.key]), None)
            if pick is None and concept.derivation:
                pick = _derive(concept, derivation_inputs[concept.key], year)
            if pick is None:
                missing.append((concept.key, year))
            else:
                chosen.append(pick)

    history.sort(key=lambda f: (f.concept, f.fiscal_year, f.filed, f.accession))
    return Normalised(ticker=ticker, cik=cik, name=company_facts.get("entityName", ticker),
                      chosen=chosen, history=history, missing=missing)


def derivation_check(company_facts: dict, ticker: str) -> list[dict]:
    """Test each derivation where the company also reports the concept directly.

    For every concept with a derivation and every fiscal year in which both the
    reported tag and all inputs of the derivation exist, return the reported
    value and the derived value. This measures how far a derived figure can be
    trusted on companies where the answer is known."""
    cik = int(company_facts["cik"])
    facts = company_facts.get("facts", {})
    url = SEC_FACTS.format(cik=cik)
    year_ends = _year_ends(facts)
    out = []
    for concept in CONCEPTS:
        if not concept.derivation:
            continue
        reported = _latest_by_tag(facts, concept, concept.tags, year_ends, ticker, url, None)
        inputs = _latest_by_tag(facts, concept, concept.derivation.inputs, year_ends, ticker, url, None)
        for year in sorted({y for _, y in reported}):
            rep = next((reported[(t, year)] for t in concept.tags if (t, year) in reported), None)
            got = _derive(concept, inputs, year)
            if rep is None or got is None or not got.derived:
                continue
            out.append({"ticker": ticker, "concept": concept.key, "fiscal_year": year,
                        "reported": rep.value, "reported_tag": rep.tag,
                        "derived": got.value, "formula": got.tag})
    return out


def tag_and_revision_summary(normalised: list[Normalised]) -> dict:
    """Measure two things the normaliser has to cope with, over reported facts only
    (derived figures have no tag of their own and no filing history):

    - tag drift: a company reports one concept under more than one tag across its
      fiscal years (Apple's revenue moved from Revenues to
      RevenueFromContractWithCustomerExcludingAssessedTax);
    - revisions: the value used for a concept and year (from the latest filing)
      differs from the value first filed for that year under the same tag, because
      a later 10-K restated, reclassified or re-scaled it (a stock split restates
      every earlier share count).

    Returns counts and every revision with both values and both accession numbers."""
    pairs = drifting = 0
    revenue_switchers: list[str] = []
    checked = 0
    revisions: list[dict] = []
    for n in normalised:
        tags: dict[str, set[str]] = {}
        for f in n.chosen:
            if not f.derived:
                tags.setdefault(f.concept, set()).add(f.tag)
        pairs += len(tags)
        drifting += sum(1 for t in tags.values() if len(t) > 1)
        if len(tags.get("revenue", ())) > 1:
            revenue_switchers.append(n.ticker)
        first: dict[tuple[str, int, str], Fact] = {}
        for f in n.history:
            key = (f.concept, f.fiscal_year, f.tag)
            if key not in first or (f.filed, f.accession) < (first[key].filed, first[key].accession):
                first[key] = f
        for f in n.chosen:
            orig = first.get((f.concept, f.fiscal_year, f.tag))
            if f.derived or orig is None:
                continue   # derived, or taken from a derivation input with no history of its own
            checked += 1
            if orig.value != f.value:
                revisions.append({"ticker": n.ticker, "concept": f.concept, "fiscal_year": f.fiscal_year,
                                  "tag": f.tag, "first_value": orig.value, "first_accession": orig.accession,
                                  "latest_value": f.value, "latest_accession": f.accession})
    return {
        "companies": len(normalised),
        "company_concepts": pairs,
        "company_concepts_with_tag_drift": drifting,
        "revenue_tag_switchers": sorted(revenue_switchers),
        "concept_years_checked": checked,
        "concept_years_revised": len(revisions),
        "companies_with_revisions": len({r["ticker"] for r in revisions}),
        "revised_by_under_5pct": sum(1 for r in revisions if r["first_value"]
                                     and abs(r["latest_value"] / r["first_value"] - 1) < 0.05),
        "revisions": revisions,
    }


def summarise_extract(sec_dir) -> dict:
    """tag_and_revision_summary over every companyfacts file in the extract."""
    import json
    from pathlib import Path
    paths = sorted(Path(sec_dir).glob("companyfacts_*.json"))
    return tag_and_revision_summary(
        [normalise(json.loads(p.read_text()), p.stem.removeprefix("companyfacts_")) for p in paths])


if __name__ == "__main__":   # python -m equity_desk.xbrl_normalise [sec_dir]
    import json
    import sys
    from pathlib import Path
    sec = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "data" / "extract" / "sec"
    s = summarise_extract(sec)
    print(json.dumps({k: v for k, v in s.items() if k != "revisions"}, indent=2))
