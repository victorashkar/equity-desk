"""The Trends card's quarter mode: every fiscal quarter since fiscal 2021.

A read-only builder over mart.fundamentals_quarterly (one row per company and
fiscal quarter of quarterly.py's calendar) and staging.quarterly_fundamentals
(the tag, accession and formula of each value), kept apart from the charts
(views/trends.py) so tests and the view trace can check every number:

* revenue, operating income and free cash flow (operating cash flow minus
  capital expenditure) for each quarter. No 10-Q is filed for the fourth
  quarter, so its figures are the 10-K's fiscal year minus the first three
  quarters (quarterly.py rule 4); each such point is marked `fourth` and
  carries that formula with every accession, so the chart can hatch it;
* gross, operating and net margin for each quarter, over the quarter's own
  revenue (gross profit as tagged, else revenue - cost of revenue, as the
  annual marts do);
* year-on-year growth of each flow: the quarter against the same fiscal
  quarter one year earlier (Q3 FY2026 against Q3 FY2025), never against the
  previous quarter, so a seasonal quarter (a retailer's holiday quarter) does
  not read as growth. Growth needs both quarters and a positive base; a
  quarter whose length differs from the year-earlier one by a week or more
  (a 53-week year's longer fourth quarter) says so in the hover.

Quarters run from the first stored quarter of fiscal 2021 or later to the
latest one, with no hole: a quarter the calendar does not have (its 10-Q is
not stored) is a slot with no row, and every figure in it is "not available"
with the reason. Nothing is estimated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import queries
from .trends import FLOWS, MARGINS, NOT_AVAILABLE, Point, _combine

FIRST_YEAR = 2021
# A quarter longer or shorter than the year-earlier one by this many days or
# more (a week) is flagged next to its growth (52/53-week years, Costco's 16-week Q4).
LENGTH_GAP_DAYS = 7
GROWTH_FLOWS = tuple(k for k, _ in FLOWS)
COLUMNS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income",
           "operating_cash_flow", "capex")
LABELS = {"revenue": "Revenue", "cost_of_revenue": "Cost of revenue",
          "gross_profit": "Gross profit", "operating_income": "Operating income",
          "net_income": "Net income", "operating_cash_flow": "Operating cash flow",
          "capex": "Capital expenditure", "free_cash_flow": "Free cash flow"}


@dataclass(frozen=True)
class Slot:
    """One fiscal quarter on the axis, stored or not."""
    fiscal_year: int
    fiscal_quarter: int
    period_start: str | None
    period_end: str | None
    stored: bool                     # a row of mart.fundamentals_quarterly exists

    @property
    def label(self) -> str:
        return f"FY{self.fiscal_year} Q{self.fiscal_quarter}"

    @property
    def index(self) -> int:
        return self.fiscal_year * 4 + self.fiscal_quarter

    @property
    def days(self) -> int | None:
        if not self.period_start or not self.period_end:
            return None
        return (date.fromisoformat(self.period_end) - date.fromisoformat(self.period_start)).days + 1


@dataclass(frozen=True)
class Growth:
    """Year-on-year growth of one flow in one quarter."""
    key: str
    period: str                      # "FY2026 Q4"
    against: str                     # "FY2025 Q4"
    value: float | None              # a fraction; None = not available
    current: float | None
    prior: float | None
    note: str                        # the formula, or why not available

    @property
    def available(self) -> bool:
        return self.value is not None

    def hover(self) -> str:
        if self.value is None:
            return f"{NOT_AVAILABLE}: {self.note}"
        return self.note


@dataclass(frozen=True)
class QuarterTrends:
    ticker: str
    slots: list[Slot]
    flows: dict[str, list[Point]]
    margins: dict[str, list[Point]]
    growth: dict[str, list[Growth]]
    fourth: list[bool]               # per slot: the figures are the 10-K year minus Q1 to Q3

    @property
    def periods(self) -> list[str]:
        return [s.label for s in self.slots]

    @property
    def years(self) -> list[int]:
        return sorted({s.fiscal_year for s in self.slots})


# ---------------------------------------------------------------- reading the mart

def mart_rows(con, ticker: str) -> dict[tuple[int, int], dict]:
    """mart.fundamentals_quarterly rows of one company from fiscal 2021, by
    (fiscal year, quarter)."""
    cols = ("fiscal_year", "fiscal_quarter", "period_start", "period_end") + COLUMNS
    rows = con.execute(
        f"SELECT {', '.join(cols)} FROM mart.fundamentals_quarterly WHERE ticker = ? "
        "AND fiscal_year >= ? ORDER BY quarter_index", [ticker, FIRST_YEAR]).fetchall()
    out = {}
    for r in rows:
        d = dict(zip(cols, r))
        for k in ("period_start", "period_end"):
            d[k] = d[k].isoformat() if d[k] is not None else None
        out[(d["fiscal_year"], d["fiscal_quarter"])] = d
    return out


def slots(rows: dict[tuple[int, int], dict]) -> list[Slot]:
    """Every quarter from the first stored to the last, holes included."""
    if not rows:
        return []
    idx = sorted(y * 4 + q for y, q in rows)
    out = []
    for i in range(idx[0], idx[-1] + 1):
        y, q = divmod(i, 4)
        if q == 0:                       # quarter_index = year x 4 + quarter, so Q4 is i % 4 == 0
            y, q = y - 1, 4
        r = rows.get((y, q))
        out.append(Slot(y, q, r and r["period_start"], r and r["period_end"], r is not None))
    return out


def _facts(con, ticker: str) -> dict[tuple[str, int, int], tuple[str, str, bool, str | None]]:
    rows = con.execute(
        "SELECT concept, fiscal_year, fiscal_quarter, tag, accession, derived, formula "
        "FROM staging.quarterly_fundamentals WHERE ticker = ? AND fiscal_year >= ? "
        "AND concept IN (SELECT unnest(?))", [ticker, FIRST_YEAR, list(COLUMNS)]).fetchall()
    return {(c, y, q): (t, a, bool(d), f) for c, y, q, t, a, d, f in rows}


def _missing_reason(key: str, slot: Slot, rows: dict, facts: dict) -> str:
    if not slot.stored:
        return f"no 10-Q is stored for {slot.label}, so the quarter is a gap"
    if slot.fiscal_quarter == 4:
        absent = [f"Q{q}" for q in (1, 2, 3)
                  if (rows.get((slot.fiscal_year, q)) or {}).get(key) is None]
        if absent:
            return (f"the fourth quarter is the 10-K year minus Q1 to Q3, and "
                    f"{' and '.join(absent)} {'is' if len(absent) == 1 else 'are'} not available")
        return "the 10-K gives no fiscal-year figure under the tag of the quarters"
    return "no matching XBRL tag in the 10-Q for this quarter"


def _point(key: str, slot: Slot, rows: dict, facts: dict) -> Point:
    label = LABELS[key]
    r = rows.get((slot.fiscal_year, slot.fiscal_quarter))
    value = r.get(key) if r else None
    if value is None:
        return Point(key, label, slot.label, None, "", "", False,
                     _missing_reason(key, slot, rows, facts))
    tag, acc, derived, formula = facts[(key, slot.fiscal_year, slot.fiscal_quarter)]
    if tag.startswith("derived: "):
        tag = tag[len("derived: "):]
    return Point(key, label, slot.label, value, tag, acc, derived, formula or "")


def _fcf(slot: Slot, ocf: Point, capex: Point) -> Point:
    value = ocf.value - capex.value if ocf.available and capex.available else None
    formula = "operating cash flow - capital expenditure"
    if slot.fiscal_quarter == 4 and value is not None:
        formula += "; both the 10-K year minus Q1 to Q3"
    return _combine("free_cash_flow", "Free cash flow", slot.label, value, [ocf, capex], formula,
                    None if slot.stored else _missing_reason("free_cash_flow", slot, {}, {}))


def _gross_profit(slot: Slot, pts: dict[str, Point]) -> Point:
    gp = pts["gross_profit"]
    if gp.available:
        return gp
    r, c = pts["revenue"], pts["cost_of_revenue"]
    value = r.value - c.value if r.available and c.available else None
    return _combine("gross_profit", "Gross profit", slot.label, value, [r, c],
                    "revenue - cost of revenue (gross profit not tagged)")


def _margin(key: str, label: str, slot: Slot, numer: Point, revenue: Point) -> Point:
    if not slot.stored:
        return Point(key, label, slot.label, None, "", "", False,
                     _missing_reason(key, slot, {}, {}))
    if not numer.available or not revenue.available:
        absent = [p.label for p in (numer, revenue) if not p.available]
        return Point(key, label, slot.label, None, "", "", True, "needs " + " and ".join(absent))
    if revenue.value <= 0:
        return Point(key, label, slot.label, None, "", "", True, "revenue is not positive")
    formula = (f"{numer.label.lower()} / revenue = {queries.fmt(numer.value, 'usd')} / "
               f"{queries.fmt(revenue.value, 'usd')}")
    if numer.key == "gross_profit" and numer.derived and "not tagged" in numer.note:
        formula += "; gross profit = " + numer.note
    return _combine(key, label, slot.label, numer.value / revenue.value, [numer, revenue],
                    formula)


def growth(key: str, slot: Slot, before: Slot | None, cur: Point, prior: Point | None) -> Growth:
    """`cur` against the same fiscal quarter a year earlier (`prior`)."""
    against = f"FY{slot.fiscal_year - 1} Q{slot.fiscal_quarter}"
    label = LABELS[key]
    pv = prior.value if prior is not None else None
    if before is None or not before.stored:
        why = (f"{against} is not stored" if slot.fiscal_year - 1 >= FIRST_YEAR else
               f"{against} is before fiscal {FIRST_YEAR}, the first year shown")
        return Growth(key, slot.label, against, None, cur.value, None, why)
    if not cur.available or pv is None:
        absent = [p for p, v in ((slot.label, cur.value), (against, pv)) if v is None]
        return Growth(key, slot.label, against, None, cur.value, pv,
                      f"needs {label.lower()} for {' and '.join(absent)}")
    if pv <= 0:
        return Growth(key, slot.label, against, None, cur.value, pv,
                      f"{label.lower()} in {against} is not positive "
                      f"({queries.fmt(pv, 'usd')}), so growth is not meaningful")
    note = (f"{label} {slot.label} / {against} - 1 = {queries.fmt(cur.value, 'usd')} / "
            f"{queries.fmt(pv, 'usd')} - 1")
    if slot.days and before.days and abs(slot.days - before.days) >= LENGTH_GAP_DAYS:
        note += (f"; {slot.label} covers {slot.days} days, {against} {before.days}, "
                 "so part of the change is the length of the quarter")
    return Growth(key, slot.label, against, cur.value / pv - 1, cur.value, pv, note)


def quarter_trends(con, ticker: str) -> QuarterTrends:
    """Every fiscal quarter of one company since fiscal 2021."""
    rows = mart_rows(con, ticker)
    facts = _facts(con, ticker)
    sl = slots(rows)
    by_index = {s.index: s for s in sl}
    flows: dict[str, list[Point]] = {k: [] for k, _ in FLOWS}
    margins: dict[str, list[Point]] = {k: [] for k, _ in MARGINS}
    for s in sl:
        pts = {c: _point(c, s, rows, facts) for c in COLUMNS}
        pts["free_cash_flow"] = _fcf(s, pts["operating_cash_flow"], pts["capex"])
        for k, _ in FLOWS:
            flows[k].append(pts[k])
        numer = {"gross_margin": _gross_profit(s, pts), "operating_margin": pts["operating_income"],
                 "net_margin": pts["net_income"]}
        for k, label in MARGINS:
            margins[k].append(_margin(k, label, s, numer[k], pts["revenue"]))
    pos = {s.index: i for i, s in enumerate(sl)}
    grow: dict[str, list[Growth]] = {k: [] for k in GROWTH_FLOWS}
    for k in GROWTH_FLOWS:
        for i, s in enumerate(sl):
            j = pos.get(s.index - 4)
            grow[k].append(growth(k, s, by_index.get(s.index - 4), flows[k][i],
                                  flows[k][j] if j is not None else None))
    return QuarterTrends(ticker, sl, flows, margins, grow,
                         [s.fiscal_quarter == 4 for s in sl])


def growth_grid(qt: QuarterTrends, key: str = "revenue") -> tuple[list[int], list[list[Growth | None]]]:
    """The heat strip's grid: fiscal years across, Q1 to Q4 down; a cell with
    no quarter on the axis (before the first or after the last) is None."""
    years = qt.years
    cells = {(g_slot.fiscal_year, g_slot.fiscal_quarter): g
             for g_slot, g in zip(qt.slots, qt.growth[key])}
    return years, [[cells.get((y, q)) for y in years] for q in (1, 2, 3, 4)]
