"""Look through the two stored funds to the companies inside them.

The holdings are the funds' own N-PORT filings (nport.py) and the arithmetic is
dbt SQL:

  mart.fund_report_checks    does each report add up, and if not, why
  mart.fund_weights          each company's weight in each report
  mart.fund_month_companies  what each stored company held earned for its price
  mart.fund_months           top ten, P/E, operating margin and their coverage
  mart.fund_overlap          the sum of the smaller of the two weights

This module only reads those tables for one month end, so the page, the company
card and the watchlist agree. A month shows the latest report filed by it and
never a later one. A weight is the one on the report date: it is not moved with
prices since.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .nport import FUNDS
from .universe import DIVISION_NAMES

MIN_COVERAGE = 0.5          # fund_months.sql: below this an average is not available
TOTAL_TOLERANCE = 0.0001    # fund_report_checks.sql
TOP = 15                    # companies in the page's table
OTHER_COMPANIES = "Not one of the 100 companies"
NO_COMPANY = "Money market funds and futures"


def _rows(con, sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


@dataclass(frozen=True)
class Page:
    """Everything the Funds tab shows for one fund at one month end."""
    fund: str
    month: dict                 # its mart.fund_months row
    others: list[dict]          # the same month's row of every stored fund
    check: dict                 # the report's mart.fund_report_checks row
    top: list[dict]             # the heaviest companies, each with its "classes"
    divisions: list[dict]       # name, weight, companies; heaviest first
    history: list[dict]         # fund, report_date, filed, top_ten_weight by then
    overlap: dict | None        # the month's mart.fund_overlap row
    overlaps: list[dict]        # one per pair of reports, up to the month
    shared: list[dict]          # the companies that make up the overlap, heaviest first
    not_covered: list[dict]     # stored companies without earnings or a margin
    checks: list[dict]          # every report of the fund filed by then


def months(con, fund: str) -> list[date]:
    """The month ends a fund can be shown at, newest first."""
    return [r[0] for r in con.execute("SELECT month_end FROM mart.fund_months WHERE fund = ? "
                                      "ORDER BY month_end DESC", [fund]).fetchall()]


def page(con, fund: str, month_end: date) -> Page | None:
    """The fund as known at `month_end`; None when no report was filed by then."""
    others = _rows(con, "SELECT * FROM mart.fund_months WHERE month_end = ? ORDER BY fund DESC", [month_end])
    month = next((r for r in others if r["fund"] == fund), None)
    if month is None:
        return None
    acc = month["accession"]
    top = _rows(con, "SELECT company_key, ticker, name, weight, value_usd, rank, lines FROM mart.fund_weights "
                     "WHERE fund = ? AND accession = ? AND rank <= ? ORDER BY rank", [fund, acc, TOP])
    lines = _rows(con, "SELECT company_key, title, share_class, weight, value_usd FROM staging.stg_fund_holdings "
                       "WHERE fund = ? AND accession = ? AND company_key IS NOT NULL ORDER BY weight DESC",
                  [fund, acc])
    for r in top:
        r["classes"] = [x for x in lines if x["company_key"] == r["company_key"]] if r["lines"] > 1 else []
    divisions = _rows(con, """
        SELECT division, ticker IS NOT NULL AS stored, sum(weight ORDER BY rank) AS weight, count(*) AS companies
        FROM mart.fund_weights WHERE fund = ? AND accession = ? GROUP BY ALL""", [fund, acc])
    parts = [{"name": DIVISION_NAMES.get(d["division"], "No SIC division") if d["stored"] else OTHER_COMPANIES,
              "weight": d["weight"], "companies": d["companies"]} for d in divisions]
    rest, n = con.execute("SELECT sum(weight ORDER BY line), count(*) FROM staging.stg_fund_holdings "
                          "WHERE fund = ? AND accession = ? AND company_key IS NULL", [fund, acc]).fetchone()
    if n:
        parts.append({"name": NO_COMPANY, "weight": rest, "companies": n})
    overlap = next(iter(_rows(con, "SELECT * FROM mart.fund_overlap WHERE month_end = ?", [month_end])), None)
    return Page(
        fund, month, others,
        _rows(con, "SELECT * FROM mart.fund_report_checks WHERE fund = ? AND accession = ?", [fund, acc])[0],
        top, sorted(parts, key=lambda p: -p["weight"]),
        _rows(con, "SELECT DISTINCT fund, report_date, filed, accession, top_ten_weight FROM mart.fund_months "
                   "WHERE month_end <= ? ORDER BY fund DESC, report_date", [month_end]),
        overlap,
        _rows(con, "SELECT report_date_a, report_date_b, filed_a, filed_b, companies_in_both, overlap, "
                   "min(month_end) AS first_month FROM mart.fund_overlap WHERE month_end <= ? "
                   "GROUP BY ALL ORDER BY first_month", [month_end]),
        shared(con, overlap) if overlap else [],
        _rows(con, "SELECT ticker, weight, earnings_reason, margin_reason FROM mart.fund_month_companies "
                   "WHERE fund = ? AND month_end = ? AND (earnings_reason IS NOT NULL OR margin_reason IS NOT NULL) "
                   "ORDER BY weight DESC, ticker", [fund, month_end]),
        _rows(con, "SELECT * FROM mart.fund_report_checks WHERE fund = ? AND filed <= ? "
                   "ORDER BY report_date DESC, filed DESC", [fund, month_end]))


def shared(con, overlap: dict) -> list[dict]:
    """The companies both reports hold, the largest contribution first."""
    return _rows(con, """
        SELECT a.ticker, a.name, a.weight AS weight_a, b.weight AS weight_b, least(a.weight, b.weight) AS smaller
        FROM mart.fund_weights a JOIN mart.fund_weights b USING (company_key)
        WHERE a.fund = ? AND a.accession = ? AND b.fund = ? AND b.accession = ?
        ORDER BY smaller DESC, a.name""",
                 [overlap["fund_a"], overlap["accession_a"], overlap["fund_b"], overlap["accession_b"]])


def latest_reports(con) -> dict[str, dict]:
    """Each fund's newest report: accession, report_date, filed, source_url."""
    return {r["fund"]: r for r in _rows(con, """
        SELECT fund, accession, report_date, filed, source_url FROM mart.fund_report_checks
        QUALIFY row_number() OVER (PARTITION BY fund ORDER BY report_date DESC, filed DESC) = 1
        ORDER BY fund DESC""")}


def weights_of(con, tickers: list[str], funds: list[str] | None = None) -> dict[tuple[str, str], dict]:
    """{(ticker, fund): weight, rank, lines} in each fund's newest report; a
    company a fund does not hold has no entry."""
    reports = latest_reports(con)
    out = {}
    for f in funds if funds is not None else list(FUNDS):
        if f not in reports or not tickers:
            continue
        for r in _rows(con, "SELECT ticker, weight, rank, lines FROM mart.fund_weights WHERE fund = ? "
                            "AND accession = ? AND list_contains(?, ticker)",
                       [f, reports[f]["accession"], list(tickers)]):
            out[r["ticker"], f] = r
    return out
