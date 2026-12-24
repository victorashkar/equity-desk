"""Turn 10-Q and 10-K facts into one value per concept per fiscal quarter.

Trailing twelve-month (TTM) figures add up the latest four quarters, so a
screen can compare every company over the same recent window instead of
fiscal years that end up to a year apart. A 10-Q reports the quarter (three
months) and, for most lines, the fiscal year to date (six or nine months);
the cash flow statement is often to date only. No 10-Q is filed for the
fourth quarter: the 10-K reports the full year instead.

Rules, in order (the annual rules of xbrl_normalise.py, applied to quarters):

1. The fiscal calendar. A fiscal year starts on the start date of a 10-K
   full-year fact (350 to 380 days), on the day after a 10-K year ends, or on
   the start date of a 10-Q year-to-date fact (more than 100 days, less than
   350: Amazon's 10-Qs also give twelve-month cash flows, which start no
   fiscal year); a 10-Q's first-quarter figure starts on the same date. A
   quarter's number is its end date's distance from the year's start in
   quarters (91.3 days each), rounded: 1, 2 or 3 from a 10-Q, 4 from the 10-K
   year end. Its fiscal year label is that of the year it ends (the 10-K's
   year end, or, before the 10-K is filed, the start plus 364 days), named as
   in xbrl_normalise.fiscal_year_label. A quarter's start is the day after the
   previous quarter's end (the year's start for the first quarter).
2. The same period reported in several filings (a 10-Q repeats last year's
   quarter as its comparative column): the latest filing wins.
3. A flow for quarters 1 to 3 is the 10-Q's three-month figure (80 to 100
   days). If the 10-Q gives only the year to date, the quarter is derived as
   the year to date at its end minus the year to date at the previous
   quarter's end, both under the same tag (marked as derived).
4. The fourth quarter of a flow is always derived: the 10-K's full year minus
   the first three quarters, under the same tag (marked as derived).
5. A balance sheet line is the value the 10-Q (or, at a year end, the 10-K)
   reports at the quarter's end date. A derivation of concepts.py (short-term
   debt) is applied to the same date's inputs when the line is not tagged.
6. For each concept and quarter, the first tag in the dictionary's priority
   order that gives a value wins. A quarter no tag gives is missing; nothing
   is estimated.

Every value keeps its tag, the accession of the filing it comes from (for a
fourth quarter the 10-K, for a quarter derived from two year-to-date figures
the later 10-Q) and, for a derived value, its formula with the accession of
every input.

The rows may include those read from a 10-Q's own XBRL instance where the
company facts stop early (xbrl_instance.merge); such a row carries the
instance URL in "src", and a value taken from it keeps that URL as its source.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from .concepts import QUARTERLY_CONCEPTS, Concept
from .fetch import ANNUAL_FORMS, QUARTERLY_FORMS, SEC_FACTS
from .xbrl_normalise import MAX_YEAR_DAYS, MIN_YEAR_DAYS, fiscal_year_label

MIN_QUARTER_DAYS = 80
MAX_QUARTER_DAYS = 100
YEAR_TO_DATE_MIN_DAYS = 100     # a 10-Q period longer than a quarter is year to date
DAYS_PER_QUARTER = 91.3


@dataclass(frozen=True)
class Quarter:
    ticker: str
    fiscal_year: int
    fiscal_quarter: int
    period_start: str | None     # None when the previous quarter is not reported
    period_end: str
    year_start: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class QuarterFact:
    ticker: str
    concept: str
    tag: str
    fiscal_year: int
    fiscal_quarter: int
    period_start: str | None     # None for a balance sheet line
    period_end: str
    value: float
    unit: str
    accession: str               # the filing, or the latest filing among a derivation's inputs
    form: str
    filed: str
    source_url: str
    derived: bool = False
    formula: str | None = None   # how a derived value was computed, with every input's accession

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class QuarterlyNormalised:
    ticker: str
    quarters: list[Quarter]
    chosen: list[QuarterFact]
    missing: list[tuple[str, int, int]]    # (concept, fiscal year, quarter) no tag gives

    def value(self, concept: str, fiscal_year: int, fiscal_quarter: int) -> float | None:
        for f in self.chosen:
            if (f.concept, f.fiscal_year, f.fiscal_quarter) == (concept, fiscal_year, fiscal_quarter):
                return f.value
        return None


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(start: str, end: str) -> int:
    return (_d(end) - _d(start)).days


def _rows(facts: dict, tag: str, unit: str, forms) -> list[dict]:
    body = facts.get("us-gaap", {}).get(tag)
    if not body:
        return []
    return [r for r in body.get("units", {}).get(unit, []) if r.get("form") in forms]


def _latest(rows: list[dict]) -> dict[tuple[str | None, str], dict]:
    """Latest-filed row for each (start, end)."""
    out: dict[tuple[str | None, str], dict] = {}
    for r in rows:
        key = (r.get("start"), r["end"])
        prev = out.get(key)
        if prev is None or (r["filed"], r["accn"]) > (prev["filed"], prev["accn"]):
            out[key] = r
    return out


def quarter_number(year_start: str, end: str) -> int:
    return round((_days(year_start, end) + 1) / DAYS_PER_QUARTER)


def _flow_concepts():
    return [c for c in QUARTERLY_CONCEPTS if c.kind == "duration"]


def calendar(facts: dict, ticker: str = "") -> list[Quarter]:
    """The company's fiscal quarters that a 10-Q reports, plus the fourth
    quarter of each such year that a 10-K closes, oldest first."""
    year_ends: dict[str, str] = {}          # year start -> year end, from the 10-Ks
    year_starts: set[str] = set()
    q_ends: dict[tuple[str, int], Counter] = {}
    q_rows: list[dict] = []
    for c in _flow_concepts():
        for tag in c.tags:
            for r in _rows(facts, tag, c.unit, ANNUAL_FORMS):
                if r.get("start") and MIN_YEAR_DAYS <= _days(r["start"], r["end"]) <= MAX_YEAR_DAYS:
                    year_ends[r["start"]] = r["end"]
                    year_starts.add(r["start"])
            for r in _rows(facts, tag, c.unit, QUARTERLY_FORMS):
                if not r.get("start"):
                    continue
                q_rows.append(r)
                if YEAR_TO_DATE_MIN_DAYS < _days(r["start"], r["end"]) < MIN_YEAR_DAYS:
                    year_starts.add(r["start"])
    # The day after a 10-K year end starts the next year, which gives the year
    # start of a first quarter filed before any longer period of that year.
    year_starts |= {(_d(e) + timedelta(days=1)).isoformat() for e in year_ends.values()}
    starts = sorted(year_starts)
    for r in q_rows:
        days = _days(r["start"], r["end"])
        if days >= MIN_YEAR_DAYS:
            continue                           # a twelve-month figure in a 10-Q (Amazon's cash flow)
        if r["start"] in year_starts:
            ys = r["start"]                    # year to date, or the first quarter
        elif MIN_QUARTER_DAYS <= days <= MAX_QUARTER_DAYS:
            before = [s for s in starts if s < r["start"]]
            if not before:
                continue
            ys = before[-1]                    # a later quarter of the year that started last
        else:
            continue
        k = quarter_number(ys, r["end"])
        if 1 <= k <= 3:
            q_ends.setdefault((ys, k), Counter())[r["end"]] += 1
    out: list[Quarter] = []
    for ys in sorted({ys for ys, _ in q_ends}):
        ye = year_ends.get(ys)
        label = fiscal_year_label(ye) if ye else fiscal_year_label(
            (_d(ys) + timedelta(days=364)).isoformat())
        ends = {k: q_ends[(ys, k)].most_common(1)[0][0] for k in (1, 2, 3) if (ys, k) in q_ends}
        if ye:
            ends[4] = ye
        for k in sorted(ends):
            # When the previous quarter is not reported this one's start is
            # unknown (None): no TTM window can run across the gap.
            start = ys if k == 1 else (
                (_d(ends[k - 1]) + timedelta(days=1)).isoformat() if k - 1 in ends else None)
            out.append(Quarter(ticker, label, k, start, ends[k], ys))
    return sorted(out, key=lambda q: q.period_end)


def _flow_by_tag(facts: dict, concept: Concept, tag: str, quarters: list[Quarter],
                 ticker: str, url: str) -> dict[tuple[int, int], QuarterFact]:
    """Each quarter's value of one flow under one tag (rules 2 to 4)."""
    q_rows = _latest(_rows(facts, tag, concept.unit, QUARTERLY_FORMS))
    y_rows = _latest(_rows(facts, tag, concept.unit, ANNUAL_FORMS))
    by_year: dict[str, dict[int, Quarter]] = {}
    for q in quarters:
        by_year.setdefault(q.year_start, {})[q.fiscal_quarter] = q
    out: dict[tuple[int, int], QuarterFact] = {}

    def fact(q: Quarter, value: float, src: list[dict], formula: str | None,
             filing: dict | None = None) -> QuarterFact:
        last = filing or max(src, key=lambda r: (r["filed"], r["accn"]))
        # A reported quarter keeps its own start date; a derived one the calendar's.
        start = src[0]["start"] if formula is None else q.period_start
        return QuarterFact(ticker, concept.key, tag, q.fiscal_year, q.fiscal_quarter,
                           start, q.period_end, value, concept.unit, last["accn"],
                           last["form"], last["filed"], last.get("src", url),
                           formula is not None, formula)

    for ys, qs in by_year.items():
        got: dict[int, tuple[float, list[dict]]] = {}
        for k in (1, 2, 3):
            q = qs.get(k)
            if q is None:
                continue
            three = [r for (s, e), r in q_rows.items() if e == q.period_end and s
                     and MIN_QUARTER_DAYS <= _days(s, e) <= MAX_QUARTER_DAYS]
            if three:
                r = max(three, key=lambda r: (r["filed"], r["accn"]))
                got[k] = (float(r["val"]), [r])
                out[(q.fiscal_year, k)] = fact(q, float(r["val"]), [r], None)
                continue
            if k == 1 or k - 1 not in qs:
                continue
            ytd = q_rows.get((ys, q.period_end))
            ytd_prev = q_rows.get((ys, qs[k - 1].period_end))
            if ytd is None or ytd_prev is None:
                continue
            value = float(ytd["val"]) - float(ytd_prev["val"])
            got[k] = (value, [ytd, ytd_prev])
            out[(q.fiscal_year, k)] = fact(
                q, value, [ytd, ytd_prev],
                f"{3 * k} months to date ({ytd['accn']}) - {3 * (k - 1)} months to date "
                f"({ytd_prev['accn']})")
        q4 = qs.get(4)
        fy = y_rows.get((ys, q4.period_end)) if q4 else None
        if fy is None or not all(k in got for k in (1, 2, 3)):
            continue
        value = float(fy["val"]) - sum(got[k][0] for k in (1, 2, 3))
        src = [fy] + [r for k in (1, 2, 3) for r in got[k][1]]
        accs = ", ".join(dict.fromkeys(r["accn"] for k in (1, 2, 3) for r in got[k][1]))
        out[(q4.fiscal_year, 4)] = fact(
            q4, value, src, f"fiscal year ({fy['accn']}) - Q1 - Q2 - Q3 ({accs})", filing=fy)
    return out


def _balance_by_tag(facts: dict, concept: Concept, tags, quarters: list[Quarter],
                    ticker: str, url: str) -> dict[tuple[str, int, int], QuarterFact]:
    """Each quarter-end value of the given tags (rules 2 and 5)."""
    out: dict[tuple[str, int, int], QuarterFact] = {}
    ends = {q.period_end: q for q in quarters}
    for tag in tags:
        rows = _latest(_rows(facts, tag, concept.unit, QUARTERLY_FORMS | ANNUAL_FORMS))
        for (start, end), r in rows.items():
            q = ends.get(end)
            if start is not None or q is None:
                continue
            out[(tag, q.fiscal_year, q.fiscal_quarter)] = QuarterFact(
                ticker, concept.key, tag, q.fiscal_year, q.fiscal_quarter, None, end,
                float(r["val"]), concept.unit, r["accn"], r["form"], r["filed"], r.get("src", url))
    return out


def normalise_quarters(company_facts: dict, ticker: str) -> QuarterlyNormalised:
    cik = int(company_facts["cik"])
    facts = company_facts.get("facts", {})
    url = SEC_FACTS.format(cik=cik)
    quarters = calendar(facts, ticker)
    chosen: list[QuarterFact] = []
    missing: list[tuple[str, int, int]] = []
    for c in QUARTERLY_CONCEPTS:
        if c.kind == "duration":
            by_tag = {tag: _flow_by_tag(facts, c, tag, quarters, ticker, url) for tag in c.tags}
            for q in quarters:
                key = (q.fiscal_year, q.fiscal_quarter)
                pick = next((by_tag[t][key] for t in c.tags if key in by_tag[t]), None)
                (chosen.append(pick) if pick else missing.append((c.key, *key)))
            continue
        own = _balance_by_tag(facts, c, c.tags, quarters, ticker, url)
        inputs = (_balance_by_tag(facts, c, c.derivation.inputs, quarters, ticker, url)
                  if c.derivation else {})
        for q in quarters:
            key = (q.fiscal_year, q.fiscal_quarter)
            pick = next((own[(t, *key)] for t in c.tags if (t, *key) in own), None)
            if pick is None and c.derivation:
                got = c.derivation.compute(
                    lambda tag: inputs[(tag, *key)].value if (tag, *key) in inputs else None)
                if got is not None:
                    value, used, formula = got
                    src = [inputs[(t, *key)] for t in used]
                    base = max(src, key=lambda f: (f.filed, f.accession))
                    if len(used) == 1:
                        pick = QuarterFact(**{**base.as_dict(), "concept": c.key})
                    else:
                        accs = ", ".join(dict.fromkeys(f.accession for f in src))
                        pick = QuarterFact(**{**base.as_dict(), "concept": c.key,
                                              "tag": f"derived: {formula}", "value": value,
                                              "derived": True, "formula": f"{formula} ({accs})"})
            (chosen.append(pick) if pick else missing.append((c.key, *key)))
    return QuarterlyNormalised(ticker, quarters, chosen, missing)


if __name__ == "__main__":   # python -m equity_desk.quarterly TICKER
    import sys
    from pathlib import Path

    from .xbrl_instance import load_company_facts

    ticker = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    extract = Path(__file__).resolve().parents[2] / "data" / "extract"
    n = normalise_quarters(load_company_facts(extract, ticker), ticker)
    for q in n.quarters:
        print(q.fiscal_year, f"Q{q.fiscal_quarter}", q.period_start, q.period_end)
    for f in n.chosen:
        if f.concept == "revenue":
            print(f.fiscal_year, f.fiscal_quarter, f.value, f.accession, f.formula or "")
