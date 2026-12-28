"""Cash dividends from the price source, the total return index, and a check
of the stored dividends against each 10-K's tagged dividends paid (issue 161).

Price return and total return
-----------------------------
A close-to-close change is the price return. An owner also received the
dividends paid in between. The total return reinvests each cash dividend in
the same stock at the close of its ex-date (the first day the shares trade
without the right to it, when the price drops by about the dividend):

    total return on day t = (close_t + dividend_t) / close_{t-1} - 1
    index_t               = index_{t-1} x (close_t + dividend_t) / close_{t-1}

dividend_t is the cash per share going ex on day t, 0 on any other day, so a
day without a stored dividend gives the price return, never a zero. The index
is mart.total_return_index (a dbt model); `total_return_index` below is the
same rule step by step, which the evaluation suite runs on the raw CSV files.

Basis of the amounts
--------------------
Yahoo restates the closes for every later split (fetch.yahoo_dividends), and
the dividend amounts with them, so both are on one basis. One exception was
found by the 10-K check below: Yahoo shows AT&T's dividends before the
1.324-for-1 adjustment it applies to the closes for the WarnerMedia spin-off
of 2022-04-11 as paid ($0.52 a quarter in 2021, the 10-K's figure), while its
closes before that day are divided by 1.324. NOT_RESTATED lists such cases;
the warehouse divides those amounts by the ratio so they sit on the closes'
basis, and keeps the amount as sent.

The 10-K check
--------------
For each fiscal year whose 10-K tags dividends paid and whose whole year the
stored prices cover:

    estimate = sum over the ex-dates in the fiscal year of
               dividend per share x the cover-page count dated on or before the ex-date

each dividend first put on the basis of that count (times the splits dated
after the count's date). The estimate should land within TOLERANCE of the
tagged PaymentsOfDividends (or the concept's other tags). A year outside it is
listed with the first reason below that applies, else "not explained":

  no dividend stored     the price data has no ex-date in the fiscal year
  (a reason read in the 10-K by hand, NOTED: Lilly's employee benefit trust)
  possible duplicate     two ex-dates DUPLICATE_DAYS or fewer apart (a special
                         dividend next to a regular one, or a duplicate row)
  payment timing         ex-dates moved back by PAY_LAG_DAYS (payment comes
                         two to six weeks after the ex-date) land within the
                         tolerance: a dividend going ex near one year end was
                         paid in the next
  preferred dividends    the tag is not PaymentsOfDividendsCommonStock, the company
                         carries preferred stock, and the estimate is below
                         the tag: the total includes preferred dividends,
                         which the common dividend per share leaves out

Run:  python -m equity_desk.dividends   (prints the check, writes nothing)
"""

from __future__ import annotations

import argparse
import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from .prices import split_factor, stored_splits

TOLERANCE = 0.05       # |estimate / tagged dividends paid - 1| at most 5%
PAY_LAG_DAYS = 45      # how far the timing reason moves the ex-date window back

COMMON_ONLY_TAG = "PaymentsOfDividendsCommonStock"
DUPLICATE_DAYS = 10    # two ex-dates this close are listed as a possible duplicate

# Mismatches whose reason was read in the company's 10-K by hand (library
# passage, accession given), applied before the stated rules.
NOTED: dict[str, str] = {
    "LLY": ("shares in the employee benefit trust: Lilly's 10-K (0000059478-26-000013) says "
            "\"We have an employee benefit trust that held 50 million shares of our common stock\"; "
            "the cover-page count includes them, about 5% of it, and their dividends stay inside "
            "the company"),
}

# Symbol -> split dates before which Yahoo's dividend amounts are as paid while
# its closes are restated (see "Basis of the amounts").
NOT_RESTATED: dict[str, tuple[str, ...]] = {"T": ("2022-04-11",)}


def on_close_basis(symbol: str, dividends: list[dict], splits: list[dict]) -> list[dict]:
    """Each dividend with "amount" on the closes' basis, "amount_as_sent" as
    Yahoo sent it and "restated_by", the factor the amount was divided by
    (1 unless NOT_RESTATED names a later split)."""
    ratios = {s["date"]: s["numerator"] / s["denominator"] for s in splits}
    out = []
    for d in dividends:
        f = 1.0
        for when in NOT_RESTATED.get(symbol, ()):
            if d["date"] < when:
                f *= ratios[when]
        out.append({"date": d["date"], "amount": d["amount"] / f,
                    "amount_as_sent": d["amount"], "restated_by": f})
    return out


# ---------------------------------------------------------------- the index

def total_return_index(closes: list[tuple[str, float]], dividends: dict[str, float]
                       ) -> list[tuple[str, float, float]]:
    """(date, price index, total return index) for (date, close) pairs sorted
    by date and {ex-date: dividend per share}, both indexes 1 on the first
    close: index_t = index_{t-1} x (close_t + dividend_t) / close_{t-1}."""
    out = []
    tr = 1.0
    for i, (d, c) in enumerate(closes):
        if i:
            tr *= (c + dividends.get(d, 0.0)) / closes[i - 1][1]
        out.append((d, c / closes[0][1], tr))
    return out


def stored_index(con, symbol: str) -> list[tuple[str, float]]:
    """(ISO date, total return index) of every stored day of one symbol from
    mart.total_return_index, oldest first. The index takes the place of the
    close where a return is wanted with dividends: index_b / index_a - 1 is
    the total return from a to b."""
    return [(str(d), v) for d, v in con.execute(
        "SELECT date, total_return_index FROM mart.total_return_index WHERE symbol = ? "
        "ORDER BY date", [symbol]).fetchall()]


def dividends_between(con, symbol: str, after: str, through: str) -> float:
    """Cash per share (closes' basis) going ex after `after` up to and
    including `through`."""
    v = con.execute("SELECT sum(amount) FROM raw.dividends WHERE symbol = ? AND ex_date > ? "
                    "AND ex_date <= ?", [symbol, after, through]).fetchone()[0]
    return v or 0.0


# ---------------------------------------------------------------- the 10-K check

@dataclass(frozen=True)
class YearCheck:
    ticker: str
    fiscal_year: int
    period_end: str
    tag: str
    accession: str
    paid: float                 # tagged dividends paid, USD
    ex_dates: int               # ex-dates stored in the fiscal year
    per_share: float            # dividends per share on the 10-K's cover-page basis
    estimate: float | None      # sum of dividend x cover count
    gap: float | None           # estimate / paid - 1
    within: bool
    reason: str                 # "" when within the tolerance


def _cover_counts(con, ticker: str) -> list[tuple[str, float, str]]:
    """(as_of, shares, filed) of every cover-page count, oldest first."""
    return [(str(a), s, str(f)) for a, s, f in con.execute(
        "SELECT as_of, shares, filed FROM staging.stg_cover_shares WHERE ticker = ? AND shares > 0 "
        "ORDER BY as_of, filed", [ticker]).fetchall()]


def _count_on(counts: list[tuple[str, float, str]], d: str) -> tuple[str, float, str] | None:
    last = None
    for c in counts:
        if c[0] > d:
            break
        last = c
    return last


def _estimate(divs, counts, splits, start: str, end: str):
    """Sum of dividend x count over the ex-dates in (start, end], and the
    dividends per share on the latest count's basis; None if an ex-date has no
    count dated on or before it."""
    total, per_share, n = 0.0, 0.0, 0
    for d, amount in divs:
        if not (start < d <= end):
            continue
        n += 1
        c = _count_on(counts, d)
        if c is None:
            return None, None, n
        # A count is on the basis of its filing date: TJX's 10-Q gives
        # 1,233m shares as of 3 November 2018, after the 2-for-1 split of
        # 7 November, because it was filed after the split.
        on_count = amount * split_factor(splits, c[2])
        total += on_count * c[1]
        per_share += on_count
    return total, per_share, n


def _close_pair(divs, start: str, end: str) -> tuple[str, str] | None:
    """The first two ex-dates in (start, end] at most DUPLICATE_DAYS apart."""
    inside = [d for d, _ in divs if start < d <= end]
    for a, b in zip(inside, inside[1:]):
        if (date.fromisoformat(b) - date.fromisoformat(a)).days <= DUPLICATE_DAYS:
            return a, b
    return None


def check_company(con, ticker: str) -> list[YearCheck]:
    first = con.execute("SELECT min(date) FROM raw.prices WHERE symbol = ?", [ticker]).fetchone()[0]
    if first is None:
        return []
    first = str(first)
    divs = [(str(d), a) for d, a in con.execute(
        "SELECT ex_date, amount FROM raw.dividends WHERE symbol = ? ORDER BY ex_date",
        [ticker]).fetchall()]
    counts = _cover_counts(con, ticker)
    splits = stored_splits(con, ticker)
    rows = con.execute(
        "SELECT f.fiscal_year, f.period_end, f.value, f.tag, f.accession, p.value "
        "FROM staging.stg_fundamentals f LEFT JOIN staging.stg_fundamentals p "
        "ON p.ticker = f.ticker AND p.fiscal_year = f.fiscal_year AND p.concept = 'preferred_stock' "
        "WHERE f.ticker = ? AND f.concept = 'dividends_paid' AND f.value > 0 "
        "ORDER BY f.fiscal_year", [ticker]).fetchall()
    out = []
    for fy, pe, paid, tag, accn, preferred in rows:
        end = str(pe)
        start = (date.fromisoformat(end) - timedelta(days=365)).isoformat()
        if start < first:
            continue  # the stored prices do not cover the whole fiscal year
        est, per_share, n = _estimate(divs, counts, splits, start, end)
        if est is None and n:
            continue  # no cover-page count yet on an ex-date
        gap = est / paid - 1 if n else -1.0
        within = n > 0 and abs(gap) <= TOLERANCE
        reason = ""
        if not within:
            lag = timedelta(days=PAY_LAG_DAYS)
            shifted = _estimate(divs, counts, splits,
                                (date.fromisoformat(start) - lag).isoformat(),
                                (date.fromisoformat(end) - lag).isoformat())[0]
            close = _close_pair(divs, start, end)
            if n == 0:
                reason = "no dividend stored: the price data has no ex-date in the fiscal year"
            elif ticker in NOTED:
                reason = NOTED[ticker]
            elif close:
                reason = (f"possible duplicate: two dividends stored {close[0]} and {close[1]}, "
                          f"{DUPLICATE_DAYS} days or less apart")
            elif shifted and abs(shifted / paid - 1) <= TOLERANCE:
                reason = (f"payment timing: with the ex-dates moved back {PAY_LAG_DAYS} days the "
                          f"estimate is {shifted / paid - 1:+.1%}, so a dividend going ex near a "
                          "year end was paid in the next")
            elif tag != COMMON_ONLY_TAG and (preferred or 0) > 0 and gap < 0:
                reason = (f"preferred dividends: {tag} is the total paid and the company carries "
                          f"${preferred / 1e6:,.0f}m of preferred stock, whose dividends the "
                          "common dividend per share leaves out")
            else:
                reason = "not explained by the stated rules"
        out.append(YearCheck(ticker, fy, end, tag, accn, paid, n, per_share or 0.0,
                             est if n else 0.0, gap, within, reason))
    return out


def check_all(con) -> list[YearCheck]:
    tickers = [t for (t,) in con.execute("SELECT ticker FROM raw.companies ORDER BY ticker").fetchall()]
    return [r for t in tickers for r in check_company(con, t)]


def summarise(checks: list[YearCheck]) -> dict:
    """Counts for the README and the benchmark: years checked, within the
    tolerance, and the mismatches by reason."""
    misses = [c for c in checks if not c.within]
    by_reason: dict[str, int] = {}
    for c in misses:
        key = c.reason.split(":", 1)[0]
        by_reason[key] = by_reason.get(key, 0) + 1
    gaps = [abs(c.gap) for c in checks if c.within]
    return {
        "tolerance": TOLERANCE,
        "pay_lag_days": PAY_LAG_DAYS,
        "years_checked": len(checks),
        "companies": len({c.ticker for c in checks}),
        "within": len(checks) - len(misses),
        "median_abs_gap_within": statistics.median(gaps) if gaps else None,
        "mismatches_by_reason": dict(sorted(by_reason.items())),
        "mismatches": [{"ticker": c.ticker, "fiscal_year": c.fiscal_year, "tag": c.tag,
                        "accession": c.accession, "paid": c.paid, "estimate": c.estimate,
                        "gap": None if c.gap is None or math.isnan(c.gap) else round(c.gap, 4),
                        "reason": c.reason} for c in misses],
    }


def beta_comparison(con) -> dict:
    """The default beta regression on price returns against the same
    regression on total returns (the DCF card's switch), over the companies
    with both."""
    from . import valuation as val
    rows = []
    for (t,) in con.execute("SELECT ticker FROM raw.companies ORDER BY ticker").fetchall():
        i = val.company_inputs(con, t)
        a, b = i.beta_fit, i.beta_fit_total
        if a is not None and a.value is not None and b is not None and b.value is not None:
            rows.append((t, a.value, b.value))
    moves = [b - a for _, a, b in rows]
    lo, hi = min(rows, key=lambda r: r[2] - r[1]), max(rows, key=lambda r: r[2] - r[1])
    return {"companies": len(rows), "median_change": statistics.median(moves),
            "largest_fall": {"ticker": lo[0], "price": lo[1], "total": lo[2]},
            "largest_rise": {"ticker": hi[0], "price": hi[1], "total": hi[2]},
            "moved_by_0_05_or_more": sum(abs(m) >= 0.05 for m in moves),
            "examples": {t: {"price": a, "total": b} for t, a, b in rows if t in ("KO", "VZ")}}


def summary(con) -> dict:
    """What the benchmark records: dividends stored, the 10-K check, and the
    total return beta against the price return beta."""
    n, symbols = con.execute("SELECT count(*), count(DISTINCT symbol) FROM raw.dividends").fetchone()
    restated = con.execute("SELECT count(*) FROM raw.dividends WHERE restated_by <> 1").fetchone()[0]
    return {"dividends": n, "symbols_paying": symbols, "restated_to_close_basis": restated,
            "index_rows": con.execute("SELECT count(*) FROM mart.total_return_index").fetchone()[0],
            "check_10k": summarise(check_all(con)), "beta": beta_comparison(con)}


def report(d: dict) -> str:
    c, b = d["check_10k"], d["beta"]
    lines = [f"Dividends: {d['dividends']:,} of {d['symbols_paying']} symbols "
             f"({d['restated_to_close_basis']} put on the closes' basis), total return index "
             f"{d['index_rows']:,} rows",
             f"  against the 10-Ks: {c['within']} of {c['years_checked']} fiscal years of "
             f"{c['companies']} companies within {c['tolerance']:.0%} of the tagged dividends paid; "
             + "; ".join(f"{k} {v}" for k, v in c["mismatches_by_reason"].items()),
             f"  beta on total returns against price returns, {b['companies']} companies: median "
             f"change {b['median_change']:+.3f}, from {b['largest_fall']['ticker']} "
             f"{b['largest_fall']['total'] - b['largest_fall']['price']:+.3f} to "
             f"{b['largest_rise']['ticker']} {b['largest_rise']['total'] - b['largest_rise']['price']:+.3f}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    import duckdb

    from . import config

    ap = argparse.ArgumentParser(description="Check the stored dividends against the 10-Ks.")
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    con = duckdb.connect(args.db, read_only=True)
    s = summarise(check_all(con))
    print(f"{s['within']} of {s['years_checked']} fiscal years of {s['companies']} companies within "
          f"{s['tolerance']:.0%} of the tagged dividends paid")
    for reason, n in s["mismatches_by_reason"].items():
        print(f"  {reason}: {n}")
    for m in s["mismatches"]:
        print(f"  {m['ticker']} FY{m['fiscal_year']} {m['gap']:+.1%}  {m['reason']}")


if __name__ == "__main__":
    main()
