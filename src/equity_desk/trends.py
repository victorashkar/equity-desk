"""Fundamentals trends and the revenue to free cash flow bridge.

Two read-only builders over the warehouse, kept apart from the charts
(views/trends.py) so tests can check every number without a browser:

* `trends(con, ticker)`: revenue, operating income and free cash flow for every
  stored fiscal year, and the gross, operating and net margin, each with its
  trailing twelve months (TTM) as a final point when the TTM ends after the
  latest fiscal year. Values come from staging.fundamentals, mart.ratios and
  mart.ttm / mart.ratios_ttm as stored; nothing is recomputed here except the
  text that says where a figure came from. A bank (a finance filer with a net
  interest margin in mart.ratios) also gets its net interest margin on the
  same axis: net interest income over the average interest-earning assets
  printed in its 10-Ks, from 2019 (stg_average_balances); it has no TTM
  point, since the average balance table is printed only in the 10-K.

* `bridge(con, ticker, period)`: a waterfall for one fiscal year (or the TTM)
  from revenue to gross profit, operating income, pretax income, net income,
  operating cash flow and free cash flow. The bars at those seven points
  ("totals") are the stored figures. Between two totals the steps are the
  tagged lines that sit there (cost of revenue; R&D and SG&A; income tax;
  capital expenditure) and one derived step for whatever the tagged lines do
  not explain, so the steps always add up to the next total. A total or line
  the filings do not give is a gap marked "not available", never a zero.

Every Point carries its XBRL tag and accession, or the formula it was derived
from, so the chart can show it on hover.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field

from . import queries

NOT_AVAILABLE = queries.NOT_AVAILABLE

FLOWS = (("revenue", "Revenue"), ("operating_income", "Operating income"),
         ("free_cash_flow", "Free cash flow"))
MARGINS = (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
           ("net_margin", "Net margin"))
# Drawn only for a bank, on the same percent axis: its base is the average
# interest-earning assets, not revenue.
NIM = ("net_interest_margin", "Net interest margin")

# The seven totals of the bridge, in order, and the tagged lines between each
# total and the next (sign -1: the line is subtracted on the way down).
TOTALS = (("revenue", "Revenue"), ("gross_profit", "Gross profit"),
          ("operating_income", "Operating income"), ("pretax_income", "Pretax income"),
          ("net_income", "Net income"), ("operating_cash_flow", "Operating cash flow"),
          ("free_cash_flow", "Free cash flow"))
BETWEEN = {
    "revenue": [("cost_of_revenue", "Cost of revenue")],
    "gross_profit": [("rnd", "Research and development"),
                     ("sga", "Selling, general and administrative")],
    "operating_income": [],
    "pretax_income": [("income_tax", "Income tax")],
    "net_income": [],
    "operating_cash_flow": [("capex", "Capital expenditure")],
}
# What the derived step between two adjacent totals stands for.
REMAINDER = {
    "revenue": "Cost difference (tagged lines do not add up)",
    "gross_profit": "Other operating expenses and income",
    "operating_income": "Non-operating income and expense",
    "pretax_income": "Noncontrolling interests and other",
    "net_income": "Non-cash items and working capital",
    "operating_cash_flow": "Other (FCF is defined as OCF - capex)",
}
LABELS = dict(TOTALS) | {k: lab for v in BETWEEN.values() for k, lab in v}
CONCEPTS = ("revenue", "cost_of_revenue", "gross_profit", "rnd", "sga", "operating_income",
            "pretax_income", "income_tax", "net_income", "operating_cash_flow", "capex")
# A step smaller than this (in USD) is not drawn: the totals already meet.
ZERO = 1.0


@dataclass(frozen=True)
class Point:
    """One bar or point: a figure for one period with where it came from."""
    key: str
    label: str
    period: str                    # "FY2025" or "TTM"
    value: float | None            # USD, or a fraction for a margin; None = not available
    tag: str                       # XBRL tag(s), or "" when not available
    accession: str                 # accession number(s), or ""
    derived: bool
    note: str = ""                 # the formula when derived, or why not available

    @property
    def available(self) -> bool:
        return self.value is not None

    def hover(self) -> str:
        """The hover text: tag, accession and whether the figure is derived."""
        note = "<br>  ".join(_wrap(part) for part in self.note.split("; "))
        if self.value is None:
            return f"{NOT_AVAILABLE}: {note}" if note else NOT_AVAILABLE
        lines = [f"XBRL tag: {self.tag.replace(' ; ', ', ')}",
                 f"Accession: {self.accession.replace(' ; ', ', ')}",
                 "Derived: " + (f"yes, {note}" if self.derived else "no, as filed")]
        return "<br>".join(lines)


@dataclass(frozen=True)
class Trends:
    ticker: str
    periods: list[str]                         # x categories: FY years, then "TTM" if shown
    flows: dict[str, list[Point]]
    margins: dict[str, list[Point]]
    ttm_end: str | None = None                 # TTM period end when the TTM point is shown
    ttm_note: str = ""                         # why there is no TTM point, when there is none


@dataclass(frozen=True)
class Step:
    """A bar of the bridge: a total from zero, or a step from `base`."""
    point: Point
    kind: str                      # "total" or "step"
    base: float | None             # where the bar starts; None for a gap

    @property
    def end(self) -> float | None:
        if self.point.value is None or self.base is None:
            return None
        return self.base + self.point.value


@dataclass(frozen=True)
class Bridge:
    ticker: str
    period: str
    steps: list[Step] = field(default_factory=list)

    def totals(self) -> list[Step]:
        return [s for s in self.steps if s.kind == "total"]

    def placed(self) -> list[Step]:
        return [s for s in self.steps if s.end is not None]


def _wrap(text: str, width: int = 64) -> str:
    """Break a long hover line at spaces so the label stays narrow on a phone."""
    return "<br>    ".join(textwrap.wrap(text, width)) or text


# ---------------------------------------------------------------- reading the marts

def fiscal_years(con, ticker: str) -> list[int]:
    return [r[0] for r in con.execute(
        "SELECT DISTINCT fiscal_year FROM staging.fundamentals WHERE ticker=? ORDER BY 1",
        [ticker]).fetchall()]


def _annual_facts(con, ticker: str) -> dict[tuple[str, int], tuple[float, str, str, bool]]:
    rows = con.execute(
        "SELECT concept, fiscal_year, value, tag, accession, derived FROM staging.fundamentals "
        "WHERE ticker=? AND concept IN (SELECT unnest(?))", [ticker, list(CONCEPTS)]).fetchall()
    return {(c, y): (v, t, a, bool(d)) for c, y, v, t, a, d in rows}


def _fact_point(key: str, period: str, got, label: str | None = None) -> Point:
    label = label or LABELS.get(key, key)
    if got is None:
        return Point(key, label, period, None, "", "", False, "no matching XBRL tag in the 10-K")
    value, tag, acc, derived = got
    if derived and tag.startswith("derived: "):
        return Point(key, label, period, value, tag[len("derived: "):], acc, True,
                     "by the stated rule " + tag[len("derived: "):])
    return Point(key, label, period, value, tag, acc, bool(derived))


def _combine(key: str, label: str, period: str, value: float | None, parts: list[Point],
             formula: str, missing_note: str | None = None) -> Point:
    """A figure derived from other points: their tags and accessions joined."""
    if value is None:
        absent = [p.label for p in parts if p.value is None]
        note = missing_note or ("needs " + " and ".join(absent) if absent else "")
        return Point(key, label, period, None, "", "", True, note)
    tags = " ; ".join(dict.fromkeys(t for p in parts for t in p.tag.split(" ; ") if t))
    accs = " ; ".join(dict.fromkeys(a for p in parts for a in p.accession.split(" ; ") if a))
    return Point(key, label, period, value, tags, accs, True, formula)


@dataclass(frozen=True)
class _Ttm:
    period_end: str
    values: dict[str, float | None]
    tags: dict[str, str]
    accessions: dict[str, str]
    notes: dict[str, str]
    ratios: dict[str, float | None]
    formulas: dict[str, str]


def _ttm(con, ticker: str) -> _Ttm | None:
    """The latest TTM (queries.latest_ttm) with each flow's tags and the
    accessions of its four quarters."""
    t = queries.latest_ttm(con, ticker)
    if t is None:
        return None
    quarters = con.execute(
        "SELECT fiscal_year, fiscal_quarter FROM mart.fundamentals_quarterly WHERE ticker=? "
        "AND period_end <= ? ORDER BY period_end DESC LIMIT 4", [ticker, t.period_end]).fetchall()
    facts = con.execute(
        "SELECT concept, fiscal_year, fiscal_quarter, tag, accession, derived FROM "
        "staging.quarterly_fundamentals WHERE ticker=?", [ticker]).fetchall()
    by = {(c, y, q): (tag, acc, d) for c, y, q, tag, acc, d in facts}
    tags, accs, notes = {}, {}, {}
    for c in queries.TTM_FLOWS:
        got = [by.get((c, y, q)) for y, q in reversed(quarters)]
        got = [g for g in got if g]
        tags[c] = " ; ".join(dict.fromkeys(g[0] for g in got))
        accs[c] = " ; ".join(dict.fromkeys(g[1] for g in got))
        notes[c] = t.sources[c]
    return _Ttm(t.period_end, dict(t.values), tags, accs, notes, dict(t.ratios), dict(t.formulas))


def _ttm_point(key: str, tt: _Ttm, label: str | None = None) -> Point:
    label = label or LABELS.get(key, key)
    if key not in tt.values:
        return Point(key, label, "TTM", None, "", "", False,
                     "quarterly figures are not loaded for this line")
    v = tt.values[key]
    if v is None:
        return Point(key, label, "TTM", None, "", "", True, tt.notes[key])
    return Point(key, label, "TTM", v, tt.tags[key], tt.accessions[key], True, tt.notes[key])


def _ttm_after_latest_year(con, ticker: str, tt: _Ttm | None) -> tuple[bool, str]:
    if tt is None:
        return False, "No TTM: no 10-Q quarter is stored for this company."
    fy_end = con.execute("SELECT max(period_end) FROM staging.fundamentals WHERE ticker=?",
                         [ticker]).fetchone()[0]
    if fy_end is not None and str(fy_end) >= tt.period_end:
        return False, (f"No separate TTM point: the latest TTM ends {tt.period_end}, the end of "
                       "the latest fiscal year, so it equals that year.")
    return True, ""


# ---------------------------------------------------------------- trends

def _fcf_point(period: str, ocf: Point, capex: Point, value: float | None) -> Point:
    return _combine("free_cash_flow", "Free cash flow", period, value, [ocf, capex],
                    "operating cash flow - capital expenditure")


def trends(con, ticker: str) -> Trends:
    """The trend series of one company over every stored fiscal year, with the
    TTM as the final point when it ends after the latest fiscal year."""
    years = fiscal_years(con, ticker)
    facts = _annual_facts(con, ticker)
    ratio_rows = con.execute(
        "SELECT ratio, fiscal_year, value, formula FROM mart.ratios WHERE ticker=? "
        "AND ratio IN ('free_cash_flow', 'gross_margin', 'operating_margin', 'net_margin')",
        [ticker]).fetchall()
    ratio = {(r, y): (v, f) for r, y, v, f in ratio_rows}
    tt = _ttm(con, ticker)
    show_ttm, ttm_note = _ttm_after_latest_year(con, ticker, tt)

    flows: dict[str, list[Point]] = {k: [] for k, _ in FLOWS}
    margins: dict[str, list[Point]] = {k: [] for k, _ in MARGINS}
    for y in years:
        period = f"FY{y}"
        pts = {c: _fact_point(c, period, facts.get((c, y))) for c in CONCEPTS}
        flows["revenue"].append(pts["revenue"])
        flows["operating_income"].append(pts["operating_income"])
        flows["free_cash_flow"].append(_fcf_point(
            period, pts["operating_cash_flow"], pts["capex"], ratio.get(("free_cash_flow", y),
                                                                       (None, ""))[0]))
        gp = _gross_profit(pts, period)
        numer = {"gross_margin": gp, "operating_margin": pts["operating_income"],
                 "net_margin": pts["net_income"]}
        for key, label in MARGINS:
            value, formula = ratio.get((key, y), (None, ""))
            margins[key].append(_combine(key, label, period, value,
                                         [numer[key], pts["revenue"]], formula,
                                         None if value is not None else
                                         _missing_margin(numer[key], pts["revenue"])))
    periods = [f"FY{y}" for y in years]
    if show_ttm:
        periods.append("TTM")
        p = {c: _ttm_point(c, tt) for c in queries.TTM_FLOWS}
        flows["revenue"].append(p["revenue"])
        flows["operating_income"].append(p["operating_income"])
        flows["free_cash_flow"].append(_fcf_point("TTM", p["operating_cash_flow"], p["capex"],
                                                  tt.ratios.get("free_cash_flow")))
        gp = _gross_profit(p, "TTM")
        numer = {"gross_margin": gp, "operating_margin": p["operating_income"],
                 "net_margin": p["net_income"]}
        for key, label in MARGINS:
            value = tt.ratios.get(key)
            margins[key].append(_combine(key, label, "TTM", value, [numer[key], p["revenue"]],
                                         tt.formulas.get(key, ""),
                                         None if value is not None else
                                         _missing_margin(numer[key], p["revenue"])))
    nim = _net_interest_margin(con, ticker, years, show_ttm)
    if nim:
        margins[NIM[0]] = nim
    return Trends(ticker, periods, flows, margins, tt.period_end if show_ttm else None, ttm_note)


def _net_interest_margin(con, ticker: str, years: list[int], show_ttm: bool) -> list[Point]:
    """The net interest margin points of a bank, one per fiscal year (and a
    'not available' TTM point), or [] when the company has no net interest
    margin in any year (not a bank, or no average balance table read)."""
    ratio = {y: (v, f) for y, v, f in con.execute(
        "SELECT fiscal_year, value, formula FROM mart.ratios WHERE ticker=? "
        "AND ratio='net_interest_margin'", [ticker]).fetchall()}
    if not any(v is not None for v, _ in ratio.values()):
        return []
    nii = {y: (v, t, a, bool(d)) for y, v, t, a, d in con.execute(
        "SELECT fiscal_year, value, tag, accession, derived FROM staging.fundamentals "
        "WHERE ticker=? AND concept='net_interest_income'", [ticker]).fetchall()}
    avg = {y: (v, a) for y, v, a in con.execute(
        "SELECT fiscal_year, average_interest_earning_assets, accession "
        "FROM staging.stg_average_balances WHERE ticker=?", [ticker]).fetchall()}
    first = min(avg) if avg else None
    out = []
    for y in years:
        period = f"FY{y}"
        income = _fact_point("net_interest_income", period, nii.get((y)), "Net interest income")
        if y in avg:
            v, acc = avg[y]
            assets = Point("average_interest_earning_assets", "Average interest-earning assets",
                           period, v, "average balance table (printed, no XBRL tag)", acc, False)
        else:
            assets = Point("average_interest_earning_assets", "Average interest-earning assets",
                           period, None, "", "", False,
                           f"no stored 10-K's average balance table gives {y}"
                           + (f" (the earlier 10-Ks are stored from fiscal {first})"
                              if first is not None and y < first else ""))
        value, formula = ratio.get(y, (None, ""))
        missing = None
        if value is None:
            missing = assets.note if assets.value is None else (
                "needs Net interest income" if income.value is None else "")
        out.append(_combine(NIM[0], NIM[1], period, value, [income, assets], formula, missing))
    if show_ttm:
        out.append(Point(NIM[0], NIM[1], "TTM", None, "", "", False,
                         "the average balance table is printed only in the 10-K, so there is "
                         "no trailing twelve-month margin"))
    return out


def _gross_profit(pts: dict[str, Point], period: str) -> Point:
    """Gross profit as tagged, else revenue - cost of revenue (derived), as
    mart.ratios does for the gross margin."""
    gp = pts["gross_profit"]
    if gp.value is not None:
        return gp
    r, c = pts["revenue"], pts["cost_of_revenue"]
    value = r.value - c.value if r.value is not None and c.value is not None else None
    return _combine("gross_profit", "Gross profit", period, value, [r, c],
                    "revenue - cost of revenue (gross profit not tagged)")


def _missing_margin(numer: Point, revenue: Point) -> str:
    absent = [p.label for p in (numer, revenue) if p.value is None]
    return ("needs " + " and ".join(absent)) if absent else "revenue is zero"


# ---------------------------------------------------------------- the bridge

def bridge_periods(con, ticker: str) -> list[str]:
    """The periods a bridge can be drawn for, newest first: the TTM when it
    ends after the latest fiscal year, then every stored fiscal year."""
    tt = _ttm(con, ticker)
    show_ttm, _ = _ttm_after_latest_year(con, ticker, tt)
    return (["TTM"] if show_ttm else []) + [f"FY{y}" for y in reversed(fiscal_years(con, ticker))]


def _bridge_points(con, ticker: str, period: str) -> dict[str, Point]:
    if period == "TTM":
        tt = _ttm(con, ticker)
        if tt is None:
            raise ValueError(f"no TTM stored for {ticker}")
        pts = {c: _ttm_point(c, tt) for c in CONCEPTS}
        fcf_value = tt.ratios.get("free_cash_flow")
    else:
        year = int(period.removeprefix("FY"))
        facts = _annual_facts(con, ticker)
        pts = {c: _fact_point(c, period, facts.get((c, year))) for c in CONCEPTS}
        row = con.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=? "
                          "AND ratio='free_cash_flow'", [ticker, year]).fetchone()
        fcf_value = row[0] if row else None
    pts["gross_profit"] = _gross_profit(pts, period)
    pts["free_cash_flow"] = _fcf_point(period, pts["operating_cash_flow"], pts["capex"],
                                       fcf_value)
    return pts


def _money(v: float) -> str:
    return queries.fmt(v, "usd")


def _negated(p: Point) -> Point:
    """A line that is subtracted on the way down, as a step (cost 245 -> -245)."""
    return Point(p.key, p.label, p.period, -p.value, p.tag, p.accession, p.derived, p.note)


def _unplaced(p: Point, why: str) -> Point:
    return Point(p.key, p.label, p.period, None, p.tag, p.accession, p.derived, why)


def bridge(con, ticker: str, period: str) -> Bridge:
    """The revenue to free cash flow waterfall for one period ("FY2025" or
    "TTM"). Totals are the stored figures; each tagged line between two
    totals is a step, and one derived step closes the gap the tagged lines
    leave, so the steps from one placed total add up exactly to the next."""
    pts = _bridge_points(con, ticker, period)
    steps: list[Step] = []
    anchor: Point | None = None        # the last total with a value
    run = 0.0                          # where the next step starts
    explained: list[Point] = []        # tagged lines placed since the anchor
    missing: list[str] = []            # lines and totals not available since the anchor
    for key, label in TOTALS:
        total = pts[key]
        if total.value is not None:
            if anchor is not None:
                rest = total.value - run
                if abs(rest) >= ZERO:
                    steps.append(Step(_remainder(anchor, total, explained, missing, rest, period),
                                      "step", run))
            steps.append(Step(total, "total", 0.0))
            anchor, run, explained, missing = total, total.value, [], []
        else:
            steps.append(Step(total, "total", None))
            missing.append(label)
        for k, _ in BETWEEN.get(key, []):
            p = pts[k]
            if p.value is None:
                steps.append(Step(p, "step", None))
                missing.append(p.label)
            elif anchor is None:
                steps.append(Step(_unplaced(p, "cannot be placed: " + ", ".join(missing)
                                            + " not available"), "step", None))
            else:
                steps.append(Step(_negated(p), "step", run))
                run -= p.value
                explained.append(p)
    # Steps after the last placed total reach no total, so they are not drawn.
    last = max((i for i, s in enumerate(steps) if s.kind == "total" and s.end is not None),
               default=len(steps))
    for i in range(last + 1, len(steps)):
        s = steps[i]
        if s.end is not None:
            steps[i] = Step(_unplaced(s.point, "cannot be placed: the next total is not "
                                      "available"), "step", None)
    return Bridge(ticker, period, steps)


def _remainder(anchor: Point, total: Point, explained: list[Point], missing: list[str],
               rest: float, period: str) -> Point:
    """The derived step between two placed totals: the next total minus the
    last one plus the tagged lines placed in between."""
    adjacent = TOTALS[[k for k, _ in TOTALS].index(anchor.key) + 1][0] == total.key
    name = (REMAINDER[anchor.key] if adjacent and not missing
            else f"Other items, {anchor.label.lower()} to {total.label.lower()}")
    formula = (f"{total.label} - {anchor.label}"
               + "".join(f" + {p.label}" for p in explained)
               + f" = {_money(total.value)} - {_money(anchor.value)}"
               + "".join(f" + {_money(p.value)}" for p in explained)
               + (f"; includes {', '.join(missing)} (not available)" if missing else ""))
    return _combine(f"other_{anchor.key}", name, period, rest, [anchor, total] + explained,
                    formula)
