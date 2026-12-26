"""Each company's own valuation history: P/E, EV/EBIT and EV/revenue at every
month end, from only what had been filed by then.

mart.multiples_history (dbt) holds the series; this module reads it for the
Company view's card, summarises one multiple's history (median, interquartile
range, the latest value's percentile in its own history) and recomputes every
row from the raw files for the evaluation suite.

The summary, over the month ends that have a value (a loss or a missing line
is left out, not counted as zero):

  median, 25th and 75th percentile   straight-line, as PERCENTILE.INC
                                     (valuation.percentile)
  percentile of the latest value     PERCENT_RANK, as the ratio_percentiles
                                     mart: (values below the latest) / (n - 1),
                                     0 the lowest month end, 1 the highest

Recomputation (`recompute`). For each month end of the raw price file (the
last close of each calendar month), the company facts are cut to the facts
filed on or before that day (backtest.known_on) and the normalisers the app
uses are run on what is left; the four-quarter sums, the contiguity rule, the
choice between the TTM and the latest fiscal year, the cover-page count
filed by then, the split factor from the raw split file, the bridge and the
three multiples are then written again here in Python, apart from the SQL's
ASOF join and window functions. The normalisers' own rules are checked
against the raw rows by the evaluation suite's fact and quarter families.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import config
from .backtest import known_on
from .point_in_time import FILING_FORMS, filing_dates
from .quarterly import normalise_quarters
from .valuation import percentile
from . import share_classes
from .xbrl_instance import load_annual_facts, load_company_facts
from .xbrl_normalise import normalise

MULTIPLES = (("pe", "P/E"), ("ev_ebit", "EV/EBIT"), ("ev_revenue", "EV/revenue"))
LABELS = dict(MULTIPLES)
FORMULAS = {
    "pe": "Market cap / net income (TTM, or the latest fiscal year before four quarters are filed)",
    "ev_ebit": "Enterprise value / operating income (same period)",
    "ev_revenue": "Enterprise value / revenue (same period)",
}
FLOWS = ("revenue", "operating_income", "net_income")
BALANCES = ("long_term_debt", "short_term_debt", "cash")
CLAIMS = ("preferred_stock", "noncontrolling_interests", "redeemable_noncontrolling_interests")
MIN_POINTS = 12          # a summary needs a year of month ends with a value

COLUMNS = ("month_end", "close", "basis", "period_end", "revenue", "operating_income",
           "net_income", "total_debt", "cash", "other_claims", "figures_known_from", "shares",
           "shares_as_of", "shares_filed", "shares_accession", "split_factor", "market_cap",
           "enterprise_value", "pe", "ev_ebit", "ev_revenue", "pe_reason", "ev_ebit_reason",
           "ev_revenue_reason")


# ------------------------------------------------------------------ the series

def history(con, ticker: str) -> list[dict]:
    """The mart's rows for one company, oldest month end first."""
    cur = con.execute(f"SELECT {', '.join(COLUMNS)} FROM mart.multiples_history "
                      "WHERE ticker = ? ORDER BY month_end", [ticker])
    return [dict(zip(COLUMNS, r)) for r in cur.fetchall()]


@dataclass(frozen=True)
class Summary:
    multiple: str
    n: int                      # month ends with a value
    months: int                 # month ends stored
    first: date | None          # first and last month end with a value
    last: date | None
    median: float | None
    q1: float | None
    q3: float | None
    latest: float | None        # the value at the latest month end (None: not available)
    latest_date: date | None
    latest_reason: str | None   # why the latest value is not available
    percentile: float | None    # PERCENT_RANK of the latest value, 0 to 1

    @property
    def enough(self) -> bool:
        return self.n >= MIN_POINTS


def percent_rank(values: list[float], x: float) -> float | None:
    """(number of values below x) / (n - 1); None for fewer than two values."""
    if len(values) < 2:
        return None
    return sum(v < x for v in values) / (len(values) - 1)


def summarise(rows: list[dict], multiple: str) -> Summary:
    """The median, interquartile range and latest value of one multiple."""
    dated = [(r["month_end"], r[multiple]) for r in rows if r[multiple] is not None]
    values = [v for _, v in dated]
    last = rows[-1] if rows else None
    latest = last[multiple] if last else None
    enough = len(values) >= MIN_POINTS
    return Summary(
        multiple, len(values), len(rows),
        dated[0][0] if dated else None, dated[-1][0] if dated else None,
        percentile(values, 0.5) if enough else None,
        percentile(values, 0.25) if enough else None,
        percentile(values, 0.75) if enough else None,
        latest, last["month_end"] if last else None,
        last[f"{multiple}_reason"] if last else None,
        percent_rank(values, latest) if enough and latest is not None else None)


# ------------------------------------------------------------------ recomputation from raw

def raw_month_ends(price_csv: Path) -> list[tuple[str, float]]:
    """(last date, its close) of every calendar month in a raw Yahoo price file."""
    last: dict[str, tuple[str, float]] = {}
    with price_csv.open() as fh:
        for rec in csv.DictReader(fh):
            if not rec.get("close"):
                continue
            last[rec["date"][:7]] = (rec["date"], float(rec["close"]))
    return [last[k] for k in sorted(last)]


def _next_day(d: str) -> str:
    return (date.fromisoformat(d) + timedelta(days=1)).isoformat()


def ttm_sum(quarters: list, end: str) -> tuple[float, str] | None:
    """The four quarters ending at `end` among one line's quarters (sorted by
    period end): their sum and latest filing date, if there are four and each
    starts the day after the previous one ends."""
    idx = next((i for i, q in enumerate(quarters) if q.period_end == end), None)
    if idx is None or idx < 3:
        return None
    window = quarters[idx - 3: idx + 1]
    if any(window[i].period_start != _next_day(window[i - 1].period_end) for i in (1, 2, 3)):
        return None
    return sum(q.value for q in window), max(q.filed for q in window)


def _figures(qn, an) -> dict:
    """Basis, period end and figures from normalised quarters and years."""
    by_q: dict[str, list] = {}
    q_at: dict[tuple[str, str], float] = {}
    for f in qn.chosen:
        if f.concept in FLOWS:
            by_q.setdefault(f.concept, []).append(f)
        q_at[(f.concept, f.period_end)] = f.value
    for qs in by_q.values():
        qs.sort(key=lambda f: f.period_end)
    years = {}
    for f in an.chosen:
        years[(f.concept, f.period_end)] = f.value
    quarter_end = max((f.period_end for qs in by_q.values() for f in qs), default=None)
    year_end = max((e for (c, e) in years if c in FLOWS), default=None)
    ttm = {c: ttm_sum(by_q.get(c, []), quarter_end) for c in FLOWS} if quarter_end else {}
    out: dict = {"basis": None, "period_end": None}
    if quarter_end and quarter_end >= (year_end or "") and any(ttm.values()):
        out.update(basis="TTM", period_end=quarter_end,
                   **{c: ttm[c][0] if ttm[c] else None for c in FLOWS},
                   **{c: q_at.get((c, quarter_end)) for c in BALANCES})
    elif year_end:
        out.update(basis="FY", period_end=year_end,
                   **{c: years.get((c, year_end)) for c in FLOWS + BALANCES})
    else:
        return out
    claims = sum(years.get((c, year_end)) or 0.0 for c in CLAIMS) if year_end else 0.0
    sti = years.get(("short_term_investments", year_end)) if year_end else None
    out["other_claims"] = claims - (sti or 0.0)
    ltd, std = out.get("long_term_debt"), out.get("short_term_debt")
    out["total_debt"] = ltd + std if ltd is not None and std is not None else None
    return out


def raw_shares_on(cover_rows: list[dict], day: str) -> dict | None:
    """The cover-page count of the latest 10-K or 10-Q filed on or before `day`
    (between two counts of one filing, the later date)."""
    rows = [r for r in cover_rows if r.get("form") in FILING_FORMS and r["filed"] <= day]
    return max(rows, key=lambda r: (r["filed"], r["end"], r["accn"])) if rows else None


def multiples(f: dict) -> dict:
    """Market cap, EV and the three multiples from a row's inputs (None where
    the mart's rules give 'not available')."""
    out = {"market_cap": None, "enterprise_value": None, "pe": None, "ev_ebit": None,
           "ev_revenue": None}
    if f.get("shares") is None:
        return out
    cap = f["close"] * f["shares"] * f["split_factor"]
    out["market_cap"] = cap
    ev = (cap + f["total_debt"] - f["cash"] + f["other_claims"]
          if f.get("total_debt") is not None and f.get("cash") is not None else None)
    out["enterprise_value"] = ev
    ni, oi, rev = f.get("net_income"), f.get("operating_income"), f.get("revenue")
    out["pe"] = cap / ni if ni is not None and ni > 0 else None
    out["ev_ebit"] = ev / oi if ev is not None and ev > 0 and oi is not None and oi > 0 else None
    out["ev_revenue"] = ev / rev if ev is not None and ev > 0 and rev is not None and rev > 0 else None
    return out


def recompute(ticker: str, extract_dir: Path = config.EXTRACT_DIR) -> list[dict]:
    """Every month end's row, recomputed from the raw files (see the module notes)."""
    price_csv = extract_dir / "prices" / f"{ticker}.csv"
    if not price_csv.exists():
        return []
    qf, af = load_company_facts(extract_dir, ticker), load_annual_facts(extract_dir, ticker)
    days = sorted(set(filing_dates(qf)) | set(filing_dates(af)))
    # The company facts' counts, and for a multi-class company its classes
    # summed on the stated basis from the filings' own instances (share_classes.py).
    cover = share_classes.cover_rows(extract_dir, ticker)
    split_file = extract_dir / "prices" / f"{ticker}_splits.json"
    splits = [(s["date"], s["numerator"] / s["denominator"])
              for s in (json.loads(split_file.read_text()) if split_file.exists() else [])]
    cache: dict[str | None, dict] = {}
    out = []
    for day, close in raw_month_ends(price_csv):
        # The facts filed by `day` are those filed by the last filing date on
        # or before it, so the normalisers run once per filing date.
        cut = max((d for d in days if d <= day), default=None)
        if cut not in cache:
            cache[cut] = (_figures(normalise_quarters(known_on(qf, cut), ticker),
                                   normalise(known_on(af, cut), ticker))
                          if cut else {"basis": None, "period_end": None})
        row = {"ticker": ticker, "month_end": day, "close": close, **cache[cut]}
        sh = raw_shares_on(cover, day)
        row["shares"] = float(sh["val"]) if sh else None
        row["shares_as_of"] = sh["end"] if sh else None
        row["split_factor"] = 1.0
        if sh:
            for d, ratio in splits:
                if d > sh["end"]:
                    row["split_factor"] *= ratio
        row.update(multiples(row))
        out.append(row)
    return out
