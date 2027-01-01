"""Measure the pipeline on the committed extract.

1. Ratio reconciliation: every ratio the SQL mart produced is recomputed here
   in plain Python straight from the normalised XBRL facts (not from the
   warehouse tables) and compared; the trailing twelve-month ratios of
   mart.ratios_ttm likewise from the quarterly facts (quarterly.py), with the
   four-quarter windows and their contiguity rule written again in Python, and
   every column of mart.fundamentals_calendar and mart.ratios_calendar from the
   46-day calendar-year rule written again (python_calendar), and the DuPont
   parts of mart.ratios_dupont (python_dupont), and every Piotroski signal,
   Altman term and Sloan accrual ratio of mart.quality_scores
   (python_quality), and every Beneish M-score index and score of the same
   mart, and every DSO, DIO, DPO and cash conversion cycle of
   mart.working_capital (python_working_capital), and every bar and shareholder
   yield of mart.capital_allocation (python_capital_allocation), and the
   coefficients of every regression of mart.warranted_fits (ols). Percentages and multiples must agree within
   0.01 percentage points / 0.0001; dollar amounts within one dollar. A ratio
   that is NULL in SQL must also be uncomputable in Python (missing stays missing).
2. XBRL concept coverage: share of the 25 core dictionary concepts found for
   each company's latest fiscal year, with the missing ones listed, also summed
   per concept and per SIC division. Figures derived by a stated rule (see
   concepts.py) count as found and are also counted separately. The two bank
   lines (net interest income, provision for credit losses) are not core and
   are counted apart: how many companies report each, in finance and elsewhere.
3. Derivation check: wherever a company reports a concept directly and the
   inputs of its derivation as well, the derived value is compared with the
   reported one. This shows how far each derivation can be trusted.
4. Speed: warehouse build time, the latency of the queries behind the
   Company view, and the latency of one screener refresh on the full universe
   (query the 100 companies, apply the filters, sort, format the table).
5. DCF: for how many companies the filings give every default assumption and
   every base figure, what is missing for the rest, a check on every company
   that the sensitivity grid centre equals the base case, the default value per
   share against the latest close where a price is stored, for how many the
   bear, base and bull scenarios have enough filed years, a check that every
   tornado is centred on the base case, which assumption tops each tornado,
   the reverse DCF (for how many priced companies the close implies a revenue
   growth and an operating margin inside the searched range, how many are
   priced above their own three-year growth and margin, and the largest gap
   between the close and the DCF at a solved value), and the time of one
   slider move (recompute the DCF, the grid, the
   scenarios, the tornado and the peer check).
   Residual income: for how many finance filers (SIC 60 to 67) the residual
   income model gets a value from its defaults, the reason for each that does
   not, a check that its sensitivity grid centre equals the base case, and
   each value per share and implied price-to-book against the close.
   Warranted multiples: n, R-squared, coefficients and standard errors of
   every regression, who is left out and why, and the fit without the
   companies whose own ROIC, growth or payout is extreme.
7. Filing library (library.py, search.py): how often the section split
   found the key items across every fetched filing (from the committed
   library_summary.json), hit rate and mean reciprocal rank of the TF-IDF
   search on the hand-labelled queries in data/retrieval_queries.json, and
   the index build time and search latency on the committed passages.
   Market coverage: how many companies have a close, a P/E, EV/EBIT and
   FCF yield in the screener (latest fiscal year and TTM), and a beta
   regressed on SPY, with the reason for each beta of 1.
6. Valuation backtest (backtest.py): the default DCF on each past 10-K of the
   companies with stored prices, using only what was public on the filing
   date, against the close two years later: median absolute gap, the share of
   cases whose market-implied terminal growth lies inside the sensitivity
   grid, and the sample size with every skipped case and its reason.
8. Assistant (assistant.py): the 40 hand-written questions in
   data/assistant_questions.json answered without a model: how many figure,
   passage, refusal and not-found questions were handled as labelled, how many
   answers pass the source check, and the time per question.
9. Peer similarity (peers.py): the share of each company's top-5 peers by
   cosine similarity of standardised ratios that share its 2-digit SIC code,
   against the share random peers would give, a label-shuffle p-value, the
   ceiling, a breakdown by SIC division, and the size and build time of the
   company knowledge graph.
10. Freshness: the rows and age in days of every source table, and the date
   of each symbol's latest close, on the day the benchmark runs, against the
   limits the scheduled refresh keeps (pipeline.MAX_AGE_DAYS).

The SEC download figures (requests, time, peak requests per second) are read
from data/extract/fetch_stats.json, written by the fetch that made the extract.

With --local the same library, assistant and explainer measures run on the
local warehouse (data/equity_desk.duckdb, built by `python -m equity_desk.refresh
--offline`), which holds the committed filing text of all 100 companies
(data/library), not only the five fixture ones; they go to
results/benchmark_local.json.

Every results file carries a "run" record (runinfo.py): the command, the
machine, the package versions and the git commit it ran on.

Run:  python -m equity_desk.bench  [--out results/benchmark.json]
      python -m equity_desk.bench --local  [--out results/benchmark_local.json]
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from . import assistant as asst
from . import average_balances, backtest, config, dividends, queries, runinfo
from . import peers as pr
from . import library as lib
from . import search as srch
from . import screener as scr
from . import multiples as mu
from . import valuation as val
from .pipeline import MAX_AGE_DAYS
from .quality import DISTRESS, GREY, SAFE
from .concepts import (BRIDGE_CONCEPTS, CAPITAL_ALLOCATION_CONCEPTS, CONCEPTS, CORE_CONCEPTS,
                       DCF_CONCEPTS, QUALITY_CONCEPTS, WORKING_CAPITAL_CONCEPTS)
from .universe import DIVISION_NAMES, read_universe
from .warehouse import build
from .quarterly import normalise_quarters
from .xbrl_instance import load_annual_facts, load_company_facts
from .xbrl_normalise import derivation_check, normalise

PCT_TOL = 1e-4
USD_TOL = 1.0
DERIVATION_TOL = 0.01   # derived within 1% of the reported figure


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _avg(a, b):
    return (a + b) / 2 if a is not None and b is not None else None


def python_ratios(values: dict[int, dict[str, float]],
                  finance: bool = False) -> dict[tuple[int, str], float | None]:
    """Recompute every ratio from {fiscal_year: {concept: value}} with plain
    arithmetic. The three bank ratios only for a finance, insurance or
    real-estate filer (`finance`, SIC 6000 to 6799); net interest margin reads
    "average_interest_earning_assets", the figure read from the 10-K's average
    balance table (add_average_balances)."""
    out = {}
    for y, v in values.items():
        g = v.get
        prev = values.get(y - 1, {})
        prev3 = values.get(y - 3, {})
        gp = g("gross_profit")
        if gp is None and g("revenue") is not None and g("cost_of_revenue") is not None:
            gp = g("revenue") - g("cost_of_revenue")
        debt = (g("long_term_debt") + g("short_term_debt")
                if g("long_term_debt") is not None and g("short_term_debt") is not None else None)
        fcf = (g("operating_cash_flow") - g("capex")
               if g("operating_cash_flow") is not None and g("capex") is not None else None)
        avg_eq = ((g("equity") + prev["equity"]) / 2
                  if g("equity") is not None and prev.get("equity") is not None else None)
        tax_rate = _div(g("income_tax"), g("pretax_income"))
        invested = (g("equity") + debt - g("cash")
                    if None not in (g("equity"), debt, g("cash")) else None)
        nopat = (g("operating_income") * (1 - tax_rate)
                 if g("operating_income") is not None and tax_rate is not None else None)
        rev, rev3 = g("revenue"), prev3.get("revenue")
        cagr = ((rev / rev3) ** (1 / 3) - 1
                if rev is not None and rev3 is not None and rev > 0 and rev3 > 0 else None)
        eps_prev = prev.get("eps_diluted")
        out.update({
            (y, "gross_margin"): _div(gp, g("revenue")),
            (y, "operating_margin"): _div(g("operating_income"), g("revenue")),
            (y, "net_margin"): _div(g("net_income"), g("revenue")),
            (y, "roe"): _div(g("net_income"), avg_eq),
            (y, "roic"): _div(nopat, invested),
            (y, "revenue_growth"): (_div(rev, prev.get("revenue")) - 1
                                    if _div(rev, prev.get("revenue")) is not None else None),
            (y, "revenue_cagr_3y"): cagr,
            (y, "eps_growth"): (g("eps_diluted") / eps_prev - 1
                                if g("eps_diluted") is not None and eps_prev and eps_prev > 0 else None),
            (y, "free_cash_flow"): fcf,
            (y, "fcf_margin"): _div(fcf, g("revenue")),
            (y, "debt_to_equity"): _div(debt, g("equity")),
            (y, "current_ratio"): _div(g("current_assets"), g("current_liabilities")),
            (y, "interest_cover"): _div(g("operating_income"), g("interest_expense")),
            (y, "provision_to_average_loans"): (
                _div(g("provision_for_credit_losses"), _avg(g("loans"), prev.get("loans")))
                if finance and prev else None),
            (y, "nii_to_average_assets"): (
                _div(g("net_interest_income"), _avg(g("total_assets"), prev.get("total_assets")))
                if finance and prev else None),
            (y, "net_interest_margin"): (
                _div(g("net_interest_income"), g("average_interest_earning_assets"))
                if finance else None),
        })
    return out


def add_average_balances(values: dict[int, dict[str, float]],
                         average: dict[int, float]) -> dict[int, dict[str, float]]:
    """Put each year's average interest-earning assets ({fiscal year: USD})
    into `values` under "average_interest_earning_assets", only for years the
    facts already hold (a ratio row exists only for those)."""
    for y, v in average.items():
        if y in values:
            values[y]["average_interest_earning_assets"] = v
    return values


def add_printed_loans(values: dict[int, dict[str, float]],
                      loans: dict[int, float]) -> dict[int, dict[str, float]]:
    """Put each year's loans read from an Exhibit 13 balance sheet ({fiscal
    year: USD}) into `values`, only for years the facts hold and only where
    the facts have no loans value (the tagged figure wins, as in
    fundamentals_wide)."""
    for y, v in loans.items():
        if y in values and "loans" not in values[y]:
            values[y]["loans"] = v
    return values


TTM_FLOWS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "pretax_income",
             "income_tax", "net_income", "operating_cash_flow", "capex")


def _next_day(d: str) -> str:
    return (date.fromisoformat(d) + timedelta(days=1)).isoformat()


def _ttm_windows(quarters: list[tuple[int, int, str | None, str]],
                 values: dict[tuple[int, int], dict[str, float]]
                 ) -> list[tuple[tuple, bool, dict[str, float | None]]]:
    """Each quarter of the calendar in date order with whether its four-quarter
    window counts and the window's TTM flows (see python_ttm_ratios)."""
    qs = sorted(quarters, key=lambda q: q[3])
    out = []
    for i, q in enumerate(qs):
        window = qs[i - 3:i + 1] if i >= 3 else []
        ok = len(window) == 4 and all(w[2] is not None for w in window) and all(
            b[0] * 4 + b[1] - (a[0] * 4 + a[1]) == 1 and b[2] is not None and b[2] == _next_day(a[3])
            for a, b in zip(window, window[1:]))
        ttm: dict[str, float | None] = {}
        for c in TTM_FLOWS:
            parts = [values.get((w[0], w[1]), {}).get(c) for w in window] if ok else []
            ttm[c] = sum(parts) if parts and None not in parts else None
        out.append((q, ok, ttm))
    return out


GROWTH_FLOWS = ("revenue", "operating_income", "net_income")


def python_ttm_growth(quarters: list[tuple[int, int, str | None, str]],
                      values: dict[tuple[int, int], dict[str, float]]
                      ) -> dict[tuple[int, int], dict[str, float | bool | None]]:
    """Recompute mart.ttm_growth: for each quarter, the TTM against the TTM
    four quarters earlier in the calendar. The eight quarters count only when
    both four-quarter windows count, the earlier one ends exactly four
    quarters before (fiscal year x 4 + quarter), and this window's first
    quarter starts the day after it. A growth needs a positive earlier TTM."""
    windows = _ttm_windows(quarters, values)
    out: dict[tuple[int, int], dict[str, float | bool | None]] = {}
    for i, (q, ok, ttm) in enumerate(windows):
        prev = windows[i - 4] if i >= 4 else None
        first_start = windows[i - 3][0][2] if i >= 3 else None
        eight = bool(ok and prev is not None and prev[1]
                     and q[0] * 4 + q[1] - (prev[0][0] * 4 + prev[0][1]) == 4
                     and first_start == _next_day(prev[0][3]))
        row: dict[str, float | bool | None] = {"eight_contiguous": eight}
        for c in GROWTH_FLOWS:
            before = prev[2][c] if eight else None
            row[f"{c}_year_before"] = before
            row[f"{c}_growth"] = (ttm[c] / before - 1 if ttm[c] is not None and before is not None
                                  and before > 0 else None)
        row["operating_margin"] = _div(ttm["operating_income"], ttm["revenue"])
        row["net_margin"] = _div(ttm["net_income"], ttm["revenue"])
        out[(q[0], q[1])] = row
    return out


def python_ttm_ratios(quarters: list[tuple[int, int, str | None, str]],
                      values: dict[tuple[int, int], dict[str, float]]
                      ) -> dict[tuple[int, int, str], float | None]:
    """Recompute every TTM ratio from the quarter calendar [(fiscal year,
    quarter, start, end)] and {(fiscal year, quarter): {concept: value}}.

    A window is the quarter and the three before it in the calendar. It counts
    only when the four are consecutive (fiscal year x 4 + quarter goes up by
    one each time) and each has a known start, the day after the previous one ends; a flow
    sums only when all four quarters have it. Balance sheet lines are taken at
    the window's last quarter end. Growth is python_ttm_growth's."""
    out: dict[tuple[int, int, str], float | None] = {}
    growth = python_ttm_growth(quarters, values)
    for (fy, fq, _, _), _ok, ttm in _ttm_windows(quarters, values):
        g = values.get((fy, fq), {}).get
        gp = ttm["gross_profit"]
        if gp is None and ttm["revenue"] is not None and ttm["cost_of_revenue"] is not None:
            gp = ttm["revenue"] - ttm["cost_of_revenue"]
        debt = (g("long_term_debt") + g("short_term_debt")
                if g("long_term_debt") is not None and g("short_term_debt") is not None else None)
        fcf = (ttm["operating_cash_flow"] - ttm["capex"]
               if ttm["operating_cash_flow"] is not None and ttm["capex"] is not None else None)
        tax_rate = _div(ttm["income_tax"], ttm["pretax_income"])
        nopat = (ttm["operating_income"] * (1 - tax_rate)
                 if ttm["operating_income"] is not None and tax_rate is not None else None)
        invested = (g("equity") + debt - g("cash") if None not in (g("equity"), debt, g("cash"))
                    else None)
        out.update({
            (fy, fq, "revenue"): ttm["revenue"],
            (fy, fq, "operating_income"): ttm["operating_income"],
            (fy, fq, "net_income"): ttm["net_income"],
            (fy, fq, "free_cash_flow"): fcf,
            (fy, fq, "gross_margin"): _div(gp, ttm["revenue"]),
            (fy, fq, "operating_margin"): _div(ttm["operating_income"], ttm["revenue"]),
            (fy, fq, "net_margin"): _div(ttm["net_income"], ttm["revenue"]),
            (fy, fq, "fcf_margin"): _div(fcf, ttm["revenue"]),
            (fy, fq, "roe"): _div(ttm["net_income"], g("equity")),
            (fy, fq, "roic"): _div(nopat, invested),
            (fy, fq, "revenue_growth"): growth[(fy, fq)]["revenue_growth"],
            (fy, fq, "operating_income_growth"): growth[(fy, fq)]["operating_income_growth"],
            (fy, fq, "net_income_growth"): growth[(fy, fq)]["net_income_growth"],
            (fy, fq, "debt_to_equity"): _div(debt, g("equity")),
            (fy, fq, "current_ratio"): _div(g("current_assets"), g("current_liabilities")),
        })
    return out


TTM_USD = ("revenue", "operating_income", "net_income", "free_cash_flow")


def reconcile_ttm(con, extract_dir: Path) -> dict:
    """mart.ratios_ttm against python_ttm_ratios on the quarterly normaliser's output."""
    checked = matched = both_missing = 0
    mismatches = []
    latest_available = 0
    for ticker in config.COMPANIES:
        n = normalise_quarters(load_company_facts(extract_dir, ticker), ticker)
        values: dict[tuple[int, int], dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault((f.fiscal_year, f.fiscal_quarter), {})[f.concept] = f.value
        cal = [(q.fiscal_year, q.fiscal_quarter, q.period_start, q.period_end) for q in n.quarters]
        expected = python_ttm_ratios(cal, values)
        rows = con.execute("SELECT fiscal_year, fiscal_quarter, ratio, value FROM mart.ratios_ttm "
                           "WHERE ticker=?", [ticker]).fetchall()
        if len(rows) != len(expected):
            mismatches.append({"ticker": ticker, "problem": f"{len(rows)} rows in SQL, "
                                                            f"{len(expected)} in Python"})
        for fy, fq, name, sql_value in rows:
            py_value = expected.get((fy, fq, name))
            checked += 1
            tol = USD_TOL if name in TTM_USD else PCT_TOL
            if sql_value is None and py_value is None:
                matched += 1
                both_missing += 1
            elif sql_value is not None and py_value is not None and abs(sql_value - py_value) <= tol:
                matched += 1
            else:
                mismatches.append({"ticker": ticker, "fiscal_year": fy, "fiscal_quarter": fq,
                                   "ratio": name, "sql": sql_value, "python": py_value})
        if cal:
            last = max(cal, key=lambda q: q[3])
            latest_available += expected.get((last[0], last[1], "revenue")) is not None
    return {"checked": checked, "matched": matched, "both_missing": both_missing,
            "match_rate": matched / checked if checked else None,
            "companies_with_latest_ttm_revenue": latest_available,
            "mismatches": mismatches[:20]}


def ttm_summary(con) -> dict:
    """How far apart the windows a screen compares end: each company's latest
    fiscal year end against its latest TTM window end (latest quarter end),
    and how many latest TTM figures are available."""
    fy = [r[0] for r in con.execute(
        "SELECT max(period_end) FROM mart.fundamentals_wide GROUP BY ticker").fetchall()]
    rows = con.execute("SELECT t.ticker, t.period_end, t.contiguous, r.ratio, r.value "
                       "FROM mart.ttm t JOIN mart.ratios_ttm r USING (ticker, fiscal_year, fiscal_quarter) "
                       "WHERE t.is_latest").fetchall()
    ends = {t: e for t, e, _, _, _ in rows}
    available: dict[str, int] = {}
    for _, _, _, ratio, value in rows:
        available[ratio] = available.get(ratio, 0) + (value is not None)
    q = sorted(ends.values())
    lo, hi = q[0], q[-1]
    recent = [e for e in q if (q[-1] - e).days <= 92]
    return {"companies": len(ends),
            "fiscal_year_ends": {"earliest": str(min(fy)), "latest": str(max(fy)),
                                 "span_days": (max(fy) - min(fy)).days,
                                 "within_92_days_of_latest": sum((max(fy) - e).days <= 92
                                                                 for e in fy)},
            "ttm_ends": {"earliest": str(lo), "latest": str(hi), "span_days": (hi - lo).days,
                         "within_92_days_of_latest": len(recent),
                         "earlier": sorted(f"{t} {e}" for t, e in ends.items()
                                           if (hi - e).days > 92)},
            "latest_available": dict(sorted(available.items())),
            "quarters": con.execute("SELECT count(*) FROM mart.fundamentals_quarterly").fetchone()[0],
            # flows only (a balance sheet line has no start date): a derived
            # short-term debt at a year end is not a derived fourth quarter
            "derived_fourth_quarters": con.execute(
                "SELECT count(*) FROM staging.quarterly_fundamentals WHERE fiscal_quarter = 4 "
                "AND derived AND period_start IS NOT NULL").fetchone()[0],
            "derived_from_year_to_date": con.execute(
                "SELECT count(*) FROM staging.quarterly_fundamentals WHERE fiscal_quarter < 4 "
                "AND derived AND period_start IS NOT NULL").fetchone()[0],
            "windows": con.execute("SELECT count(*), count(*) FILTER (WHERE contiguous), "
                                   "count(revenue) FROM mart.ttm").fetchone(),
            # year-over-year TTM growth (mart.ttm_growth): eight contiguous quarters
            "growth": dict(zip(
                ("eight_contiguous", "revenue_growth", "operating_income_growth",
                 "net_income_growth", "first_revenue_growth", "companies_with_revenue_growth"),
                [str(v) if isinstance(v, date) else v for v in con.execute(
                    "SELECT count(*) FILTER (WHERE eight_contiguous), count(revenue_growth), "
                    "count(operating_income_growth), count(net_income_growth), "
                    "min(period_end) FILTER (WHERE revenue_growth IS NOT NULL), "
                    "count(DISTINCT ticker) FILTER (WHERE revenue_growth IS NOT NULL) "
                    "FROM mart.ttm_growth").fetchone()])),
            "first_quarter_end": str(con.execute(
                "SELECT min(period_end) FROM mart.fundamentals_quarterly").fetchone()[0])}


# ------------------------------------------------------------------ calendar years

CALENDAR_WINDOW_DAYS = 46     # the closing quarter ends within 46 days of 31 December
CALENDAR_MISSING = "a fiscal quarter is missing"
CALENDAR_NO_START = "the first quarter has no stored start date"
CALENDAR_NO_JOIN = ("the four quarters do not join (a quarter does not start the day after "
                    "the previous one ends)")
CALENDAR_FLOWS = TTM_FLOWS + ("free_cash_flow",)
CALENDAR_BALANCE = ("cash", "current_assets", "total_assets", "current_liabilities",
                    "long_term_debt", "short_term_debt", "equity")


def python_calendar(quarters: list[tuple[int, int, str | None, str]],
                    values: dict[tuple[int, int], dict[str, float]]) -> dict[int, dict]:
    """Recompute mart.fundamentals_calendar and mart.ratios_calendar for one
    company from its quarter calendar [(fiscal year, quarter, start, end)] and
    {(fiscal year, quarter): {concept: value}}, written from the rule:

    For each calendar year Y, look at every quarter end and its distance in
    days to 31 December Y. The quarters within 46 days are candidates; the
    nearest closes the year (the earlier on a tie). The year's quarters are the
    closing quarter and the three stored before it. The year is refused when
    there are fewer than four of them or their numbers (fiscal year x 4 +
    quarter) skip one, when the first has no start date, or when a quarter
    does not start the day after the one before ends. A flow is the sum over
    the four only when all four report it. Ratios are those of the TTM marts;
    growth needs year Y - 1 refused by none of these rules, closing exactly
    four quarters earlier and ending the day before year Y starts, and a
    positive figure in Y - 1.

    Returns {calendar_year: row}, the row's "ratios" a {ratio: value} dict."""
    qs = sorted(quarters, key=lambda q: q[3])
    closing: dict[int, tuple[int, int]] = {}      # year -> (position in qs, signed days)
    for i, q in enumerate(qs):
        end = date.fromisoformat(q[3])
        for year in (end.year - 1, end.year):
            days = (end - date(year, 12, 31)).days
            if abs(days) > CALENDAR_WINDOW_DAYS:
                continue
            if year not in closing or abs(days) < abs(closing[year][1]):
                closing[year] = (i, days)          # qs is in date order: earlier wins a tie
    rows: dict[int, dict] = {}
    for year, (i, days) in sorted(closing.items()):
        window = qs[max(0, i - 3):i + 1]
        number = [w[0] * 4 + w[1] for w in window]
        if len(window) < 4 or number[-1] - number[0] != 3:
            reason = CALENDAR_MISSING
        elif window[0][2] is None:
            reason = CALENDAR_NO_START
        elif any(b[2] != _next_day(a[3]) for a, b in zip(window, window[1:])):
            reason = CALENDAR_NO_JOIN
        else:
            reason = None
        last = qs[i]
        flows: dict[str, float | None] = {}
        for c in TTM_FLOWS:
            parts = [values.get((w[0], w[1]), {}).get(c) for w in window]
            flows[c] = sum(parts) if reason is None and None not in parts else None
        flows["free_cash_flow"] = (flows["operating_cash_flow"] - flows["capex"]
                                   if None not in (flows["operating_cash_flow"], flows["capex"])
                                   else None)
        bs = values.get((last[0], last[1]), {})
        rows[year] = {
            "fiscal_year": last[0], "fiscal_quarter": last[1],
            "first_fiscal_year": window[0][0], "first_fiscal_quarter": window[0][1],
            "quarters_used": ", ".join(sorted(f"FY{w[0]} Q{w[1]}" for w in window)),
            "window_start": window[0][2],
            "period_end": last[3], "days_from_year_end": days,
            "contiguous": reason is None, "refusal_reason": reason,
            "window_days": ((date.fromisoformat(last[3]) - date.fromisoformat(window[0][2])).days + 1
                            if reason is None else None),
            "closing_number": number[-1],
            **flows, **{k: bs.get(k) for k in CALENDAR_BALANCE},
        }
    for year, r in rows.items():
        g = {k: r[k] for k in CALENDAR_BALANCE}.get
        gp = r["gross_profit"]
        if gp is None and r["revenue"] is not None and r["cost_of_revenue"] is not None:
            gp = r["revenue"] - r["cost_of_revenue"]
        debt = (g("long_term_debt") + g("short_term_debt")
                if g("long_term_debt") is not None and g("short_term_debt") is not None else None)
        tax_rate = _div(r["income_tax"], r["pretax_income"])
        nopat = (r["operating_income"] * (1 - tax_rate)
                 if r["operating_income"] is not None and tax_rate is not None else None)
        invested = (g("equity") + debt - g("cash") if None not in (g("equity"), debt, g("cash"))
                    else None)
        prev = rows.get(year - 1)
        join = bool(prev and r["contiguous"] and prev["contiguous"]
                    and r["closing_number"] - prev["closing_number"] == 4
                    and r["window_start"] == _next_day(prev["period_end"]))

        def growth(c: str) -> float | None:
            if not join or r[c] is None or prev[c] is None or prev[c] <= 0:
                return None
            return r[c] / prev[c] - 1

        r["ratios"] = {
            "revenue": r["revenue"], "operating_income": r["operating_income"],
            "net_income": r["net_income"], "free_cash_flow": r["free_cash_flow"],
            "gross_margin": _div(gp, r["revenue"]),
            "operating_margin": _div(r["operating_income"], r["revenue"]),
            "net_margin": _div(r["net_income"], r["revenue"]),
            "fcf_margin": _div(r["free_cash_flow"], r["revenue"]),
            "roe": _div(r["net_income"], g("equity")),
            "roic": _div(nopat, invested),
            "revenue_growth": growth("revenue"),
            "operating_income_growth": growth("operating_income"),
            "net_income_growth": growth("net_income"),
            "debt_to_equity": _div(debt, g("equity")),
            "current_ratio": _div(g("current_assets"), g("current_liabilities")),
        }
    return rows


CALENDAR_COLUMNS = ("fiscal_year", "fiscal_quarter", "first_fiscal_year", "first_fiscal_quarter",
                    "quarters_used", "window_start", "period_end", "days_from_year_end",
                    "contiguous", "refusal_reason", "window_days") + CALENDAR_FLOWS
CALENDAR_USD = TTM_USD + TTM_FLOWS


def calendar_comparisons(con, expected: dict[str, dict[int, dict]]):
    """Yield (ticker, calendar year, column or ratio, SQL value, Python value,
    agrees) for every column of mart.fundamentals_calendar and every row of
    mart.ratios_calendar against `expected` ({ticker: python_calendar(...)}),
    and one 'row' item per company-year found on only one side."""
    sql = con.execute(
        "SELECT ticker, calendar_year, " + ", ".join(
            f"CAST({c} AS VARCHAR)" if c in ("window_start", "period_end") else c
            for c in CALENDAR_COLUMNS) + " FROM mart.fundamentals_calendar ORDER BY ALL").fetchall()
    seen = set()
    for ticker, year, *got in sql:
        seen.add((ticker, year))
        exp = expected.get(ticker, {}).get(year)
        if exp is None:
            yield ticker, year, "row", "in SQL", None, False
            continue
        for col, a in zip(CALENDAR_COLUMNS, got):
            b = exp[col]
            if col in CALENDAR_USD:
                ok = (a is None and b is None) or (
                    a is not None and b is not None and abs(a - b) <= USD_TOL)
            else:
                ok = a == b
            yield ticker, year, col, a, b, ok
    for ticker, years in expected.items():
        for year in years:
            if (ticker, year) not in seen:
                yield ticker, year, "row", None, "in Python", False
    for ticker, year, name, a in con.execute(
            "SELECT ticker, calendar_year, ratio, value FROM mart.ratios_calendar ORDER BY ALL"
            ).fetchall():
        exp = expected.get(ticker, {}).get(year)
        b = exp["ratios"].get(name) if exp else None
        tol = USD_TOL if name in TTM_USD else PCT_TOL
        ok = exp is not None and ((a is None and b is None) or (
            a is not None and b is not None and abs(a - b) <= tol))
        yield ticker, year, name, a, b, ok


def reconcile_calendar(con, extract_dir: Path) -> dict:
    """mart.fundamentals_calendar and mart.ratios_calendar against
    python_calendar on the quarterly normaliser's output."""
    expected = {}
    for ticker in config.COMPANIES:
        n = normalise_quarters(load_company_facts(extract_dir, ticker), ticker)
        values: dict[tuple[int, int], dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault((f.fiscal_year, f.fiscal_quarter), {})[f.concept] = f.value
        expected[ticker] = python_calendar(
            [(q.fiscal_year, q.fiscal_quarter, q.period_start, q.period_end) for q in n.quarters],
            values)
    checked = matched = both_missing = 0
    mismatches = []
    for ticker, year, name, a, b, ok in calendar_comparisons(con, expected):
        checked += 1
        matched += ok
        both_missing += ok and a is None and b is None
        if not ok:
            mismatches.append({"ticker": ticker, "calendar_year": year, "column": name,
                               "sql": a, "python": b})
    return {"checked": checked, "matched": matched, "both_missing": both_missing,
            "mismatch_count": len(mismatches), "mismatches": mismatches[:20]}


# ------------------------------------------------------------------ DuPont parts of ROE

DUPONT_PARTS = ("net_margin", "asset_turnover", "equity_multiplier", "tax_burden",
                "interest_burden", "operating_margin", "roe_three_step", "roe_five_step")


def dupont_parts(revenue, operating_income, pretax_income, net_income,
                 assets, equity, assets_before, equity_before) -> dict:
    """The DuPont parts of one period, written from their definitions (not
    from the SQL): averages are the mean of the two balances; a part needs
    every input and a non-zero denominator; a product needs every part."""
    avg_a = (assets + assets_before) / 2 if None not in (assets, assets_before) else None
    avg_e = (equity + equity_before) / 2 if None not in (equity, equity_before) else None
    if avg_a == 0:
        avg_a = None
    out = {"net_margin": _div(net_income, revenue),
           "asset_turnover": _div(revenue, avg_a),
           "equity_multiplier": _div(avg_a, avg_e),
           "tax_burden": _div(net_income, pretax_income),
           "interest_burden": _div(pretax_income, operating_income),
           "operating_margin": _div(operating_income, revenue)}
    three = [out[k] for k in ("net_margin", "asset_turnover", "equity_multiplier")]
    five = [out[k] for k in ("tax_burden", "interest_burden", "operating_margin",
                             "asset_turnover", "equity_multiplier")]
    out["roe_three_step"] = three[0] * three[1] * three[2] if None not in three else None
    out["roe_five_step"] = (five[0] * five[1] * five[2] * five[3] * five[4]
                            if None not in five else None)
    out["negative_average_equity"] = avg_e is not None and avg_e < 0
    return out


def python_dupont(annual: dict[int, dict[str, float]],
                  quarters: list[tuple[int, int, str | None, str]],
                  values: dict[tuple[int, int], dict[str, float]],
                  calendar_year: int | None) -> dict[str, dict]:
    """Recompute mart.ratios_dupont for one company: {period: parts}.

    Fiscal year Y: the year's flows and balances, the balances of year Y - 1
    when that year is stored. TTM: the latest quarter's four-quarter window
    (python_ttm_ratios' contiguity rule), the balances at its end and at the
    quarter four before it (fiscal year x 4 + quarter - 4). Calendar year:
    python_calendar's year, the balances at its closing quarter and at the
    quarter four before it."""
    out: dict[str, dict] = {}
    for y, v in sorted(annual.items()):
        b = annual.get(y - 1)
        g = v.get
        out[f"FY{y}"] = dupont_parts(g("revenue"), g("operating_income"), g("pretax_income"),
                                     g("net_income"), g("total_assets"), g("equity"),
                                     b.get("total_assets") if b is not None else None,
                                     b.get("equity") if b is not None else None)
    stored = {q[0] * 4 + q[1]: (q[0], q[1]) for q in quarters}

    def before(number: int) -> dict:
        key = stored.get(number - 4)
        return values.get(key, {}) if key else {}

    windows = _ttm_windows(quarters, values)
    if windows:
        q, _ok, ttm = windows[-1]
        bal, prev = values.get((q[0], q[1]), {}), before(q[0] * 4 + q[1])
        out["TTM"] = dupont_parts(ttm["revenue"], ttm["operating_income"], ttm["pretax_income"],
                                  ttm["net_income"], bal.get("total_assets"), bal.get("equity"),
                                  prev.get("total_assets"), prev.get("equity"))
    if calendar_year is not None:
        r = python_calendar(quarters, values).get(calendar_year)
        if r is not None:
            prev = before(r["closing_number"])
            out[f"CY{calendar_year}"] = dupont_parts(
                r["revenue"], r["operating_income"], r["pretax_income"], r["net_income"],
                r["total_assets"], r["equity"], prev.get("total_assets"), prev.get("equity"))
    return out


# ------------------------------------------------------------------ quality scores

PIOTROSKI = ("f_roa", "f_cfo", "f_delta_roa", "f_accrual", "f_delta_lever", "f_delta_liquid",
             "f_eq_offer", "f_delta_margin", "f_delta_turn")
QUALITY_FIGURES = ("roa", "cfo_to_assets", "leverage", "current_ratio", "asset_turnover",
                   "gross_margin", "market_value_equity", "z_x1", "z_x2", "z_x3", "z_x4", "z_x5",
                   "z_score", "balance_sheet_accrual_ratio", "cash_flow_accrual_ratio",
                   "m_dsri", "m_gmi", "m_aqi", "m_sgi", "m_depi", "m_sgai", "m_tata", "m_lvgi",
                   "m_score")
# Beneish (1999), the eight-variable model: the published coefficients in the
# order of the formula, the constant and the cut-off above which a score is
# flagged.
BENEISH = (("m_dsri", 0.920), ("m_gmi", 0.528), ("m_aqi", 0.404), ("m_sgi", 0.892),
           ("m_depi", 0.115), ("m_sgai", -0.172), ("m_tata", 4.679), ("m_lvgi", -0.327))
BENEISH_CONSTANT = -4.84
BENEISH_CUTOFF = -1.78
# Altman's weights and cut-offs: (weights of X1 to X5, distress below, safe above)
ALTMAN = {"original": ((1.2, 1.4, 3.3, 0.6, 1.0), 1.81, 2.99),
          "z_double_prime": ((6.56, 3.26, 6.72, 1.05, None), 1.10, 2.60)}
TEN_K_WINDOW_DAYS = 270     # the first 10-K filed within this many days of the year end
CLOSE_WINDOW_DAYS = 5       # a close at most this many days before the filing date


def cover_counts(rows: list[tuple]) -> list[dict]:
    """One cover-page count per filing from raw.cover_shares rows
    (as_of, shares, accession, form, filed, share_class, factor), written from
    the rule (share_classes.py), not from stg_cover_shares: a single-class
    count as filed, a multi-class filing the sum of shares x factor over its
    classes rounded to a whole share; a class with no factor gives no count;
    where a filing gives two dates, the later one."""
    by_filing: dict[str, list[tuple]] = {}
    for r in rows:
        by_filing.setdefault(r[2], []).append(r)
    out = []
    for accession, rs in by_filing.items():
        if any(r[6] is None for r in rs):
            continue
        if any(r[5] is not None for r in rs):
            as_of, shares = max(r[0] for r in rs), round(sum(r[1] * r[6] for r in rs))
        else:
            last = max(rs, key=lambda r: r[0])
            as_of, shares = last[0], last[1] * last[6]
        out.append({"accession": accession, "form": rs[0][3], "filed": rs[0][4],
                    "as_of": as_of, "shares": shares})
    return out


def first_ten_k(counts: list[dict], period_end) -> dict | None:
    """The cover count of the first 10-K filed after the year end, within
    TEN_K_WINDOW_DAYS."""
    from datetime import timedelta
    hits = [c for c in counts if c["form"] == "10-K" and period_end < c["filed"]
            <= period_end + timedelta(days=TEN_K_WINDOW_DAYS)]
    return min(hits, key=lambda c: (c["filed"], c["accession"])) if hits else None


def _split_product(splits: list[tuple], after, until=None) -> float:
    out = 1.0
    for d, ratio in splits:
        if d > after and (until is None or d <= until):
            out *= ratio
    return out


def python_quality(annual: dict[int, dict[str, float]], period_ends: dict[int, object],
                   sic: int | None, counts: list[dict], closes: list[tuple],
                   splits: list[tuple]) -> dict[int, dict]:
    """Recompute mart.quality_scores for one company from the published
    definitions (Piotroski 2000, Altman 1968 and 1995, Sloan 1996):
    {fiscal_year: {signal or figure: value}}. `annual` is {year: {concept:
    value}}, `closes` [(date, close)] sorted by date, `splits` [(date, ratio)]."""
    from bisect import bisect_right
    from datetime import timedelta
    dates = [d for d, _ in closes]
    first_close = dates[0] if dates else None

    def pos(x):
        return x is not None and x > 0

    def gm(v):
        gp = v.get("gross_profit")
        if gp is None and v.get("revenue") is not None and v.get("cost_of_revenue") is not None:
            gp = v["revenue"] - v["cost_of_revenue"]
        return _div(gp, v.get("revenue"))

    ten_ks = {y: first_ten_k(counts, e) for y, e in period_ends.items()}
    out: dict[int, dict] = {}
    for y in sorted(period_ends):
        v = annual.get(y, {})
        p1 = annual.get(y - 1, {}) if (y - 1) in period_ends else None
        p2 = annual.get(y - 2, {}) if (y - 2) in period_ends else None
        g = v.get
        a0, a1 = g("total_assets"), (p1 or {}).get("total_assets")
        a2 = (p2 or {}).get("total_assets")
        r: dict = {}
        r["roa"] = g("net_income") / a1 if g("net_income") is not None and pos(a1) else None
        roa_prior = ((p1 or {}).get("net_income") / a2
                     if (p1 or {}).get("net_income") is not None and pos(a2) else None)
        r["cfo_to_assets"] = (g("operating_cash_flow") / a1
                              if g("operating_cash_flow") is not None and pos(a1) else None)
        r["leverage"] = (g("long_term_debt") / ((a0 + a1) / 2)
                         if None not in (g("long_term_debt"), a0, a1) and a0 + a1 > 0 else None)
        ltd1 = (p1 or {}).get("long_term_debt")
        lev_prior = (ltd1 / ((a1 + a2) / 2) if None not in (ltd1, a1, a2) and pos(a1)
                     and pos(a2) else None)
        r["current_ratio"] = _div(g("current_assets"), g("current_liabilities"))
        cr_prior = _div((p1 or {}).get("current_assets"), (p1 or {}).get("current_liabilities"))
        r["asset_turnover"] = g("revenue") / a1 if g("revenue") is not None and pos(a1) else None
        rev1 = (p1 or {}).get("revenue")
        turn_prior = rev1 / a2 if rev1 is not None and pos(a2) else None
        r["gross_margin"] = gm(v)
        gm_prior = gm(p1) if p1 is not None else None

        r["f_roa"] = None if r["roa"] is None else int(r["roa"] > 0)
        r["f_cfo"] = None if r["cfo_to_assets"] is None else int(r["cfo_to_assets"] > 0)
        r["f_delta_roa"] = (None if r["roa"] is None or roa_prior is None
                            else int(r["roa"] > roa_prior))
        r["f_accrual"] = (None if r["roa"] is None or r["cfo_to_assets"] is None
                          else int(g("operating_cash_flow") > g("net_income")))
        r["f_delta_lever"] = (None if r["leverage"] is None or lev_prior is None or not pos(a1)
                              else int(r["leverage"] < lev_prior))
        r["f_delta_liquid"] = (None if r["current_ratio"] is None or cr_prior is None
                               else int(r["current_ratio"] > cr_prior))
        r["f_delta_margin"] = (None if r["gross_margin"] is None or gm_prior is None
                               else int(r["gross_margin"] > gm_prior))
        r["f_delta_turn"] = (None if r["asset_turnover"] is None or turn_prior is None
                             else int(r["asset_turnover"] > turn_prior))
        k, k1 = ten_ks.get(y), ten_ks.get(y - 1)
        if k is None or k1 is None or first_close is None or k1["as_of"] < first_close:
            r["f_eq_offer"] = None
        else:
            prior = k1["shares"] * _split_product(splits, k1["as_of"], k["as_of"])
            r["f_eq_offer"] = int(k["shares"] <= prior)
        have = [r[s] for s in PIOTROSKI if r[s] is not None]
        r["f_signals"] = len(have)
        r["f_score"] = sum(have) if have else None

        # Altman
        mve = None
        if k is not None and dates:
            i = bisect_right(dates, k["filed"]) - 1
            if i >= 0 and dates[i] >= k["filed"] - timedelta(days=CLOSE_WINDOW_DAYS):
                mve = closes[i][1] * k["shares"] * _split_product(splits, k["as_of"])
        r["market_value_equity"] = mve
        model = (None if sic is None or 6000 <= sic <= 6799 else
                 "original" if 2000 <= sic <= 3999 else "z_double_prime")
        r["z_model"] = model
        tl = g("total_liabilities")
        if model is None or not pos(a0):
            x1 = x2 = x3 = None
        else:
            x1 = (_div(g("current_assets") - g("current_liabilities"), a0)
                  if None not in (g("current_assets"), g("current_liabilities")) else None)
            x2, x3 = _div(g("retained_earnings"), a0), _div(g("operating_income"), a0)
        x4 = None
        if model is not None and pos(tl):
            x4 = _div(mve if model == "original" else g("equity"), tl)
        x5 = _div(g("revenue"), a0) if model == "original" and pos(a0) else None
        r.update(z_x1=x1, z_x2=x2, z_x3=x3, z_x4=x4, z_x5=x5)
        z = zone = None
        if model is not None:
            weights, low, high = ALTMAN[model]
            xs = (x1, x2, x3, x4, x5)[:4 if model == "z_double_prime" else 5]
            if None not in xs:
                z = sum(w * x for w, x in zip(weights, xs))
                zone = DISTRESS if z < low else SAFE if z > high else GREY
        r["z_score"], r["z_zone"] = z, zone

        # Sloan
        bs = cf = None
        if p1 is not None and None not in (a0, a1) and a0 + a1 > 0:
            avg = (a0 + a1) / 2
            need = ("current_assets", "cash", "current_liabilities", "short_term_debt")
            if all(g(c) is not None and p1.get(c) is not None for c in need) \
                    and g("depreciation") is not None:
                d = {c: g(c) - p1[c] for c in need}
                bs = ((d["current_assets"] - d["cash"])
                      - (d["current_liabilities"] - d["short_term_debt"])
                      - g("depreciation")) / avg
            if g("net_income") is not None and g("operating_cash_flow") is not None:
                cf = (g("net_income") - g("operating_cash_flow")) / avg
        r["balance_sheet_accrual_ratio"], r["cash_flow_accrual_ratio"] = bs, cf
        r.update(python_beneish(v, p1, sic))
        out[y] = r
    return out


def python_beneish(v: dict, p1: dict | None, sic: int | None) -> dict:
    """Beneish's eight indices and the M-score of one fiscal year, from the
    year's values `v` and last year's `p1` (None when that year is not
    stored). An index is None when an input is missing or its denominator is
    zero (total assets: not positive); the score is None when any index is;
    a finance filer (SIC 6000 to 6799) or a company with no SIC code has
    none."""
    out = {k: None for k, _ in BENEISH}
    out.update(m_score=None, m_flag=None)
    if sic is None or 6000 <= sic <= 6799:
        return out
    g = v.get
    q = (p1 or {}).get

    def have(*xs):
        return None not in xs

    def gm(get):
        gp = get("gross_profit")
        if gp is None and have(get("revenue"), get("cost_of_revenue")):
            gp = get("revenue") - get("cost_of_revenue")
        return _div(gp, get("revenue"))

    rev, rev1, ta, ta1 = g("revenue"), q("revenue"), g("total_assets"), q("total_assets")
    rec, rec1 = g("receivables"), q("receivables")
    if have(rec, rev, rec1, rev1) and p1 is not None and rev != 0 and rev1 != 0 and rec1 != 0:
        out["m_dsri"] = (rec / rev) / (rec1 / rev1)
    m0, m1 = gm(g), (gm(q) if p1 is not None else None)
    if have(m0, m1) and m0 != 0:
        out["m_gmi"] = m1 / m0
    ca, ca1, ppe, ppe1 = g("current_assets"), q("current_assets"), g("ppe_net"), q("ppe_net")
    if have(ca, ppe, ta, ca1, ppe1, ta1) and ta > 0 and ta1 > 0 and ca1 + ppe1 != ta1:
        out["m_aqi"] = (1 - (ca + ppe) / ta) / (1 - (ca1 + ppe1) / ta1)
    if have(rev, rev1) and rev1 != 0:
        out["m_sgi"] = rev / rev1
    dep, dep1 = g("depreciation"), q("depreciation")
    if have(dep, ppe, dep1, ppe1) and dep != 0 and dep + ppe != 0 and dep1 + ppe1 != 0:
        out["m_depi"] = (dep1 / (dep1 + ppe1)) / (dep / (dep + ppe))
    sga, sga1 = g("sga"), q("sga")
    if have(sga, rev, sga1, rev1) and rev != 0 and rev1 != 0 and sga1 != 0:
        out["m_sgai"] = (sga / rev) / (sga1 / rev1)
    if have(g("net_income"), g("operating_cash_flow"), ta) and ta > 0:
        out["m_tata"] = (g("net_income") - g("operating_cash_flow")) / ta
    cl, cl1, ltd, ltd1 = (g("current_liabilities"), q("current_liabilities"), g("long_term_debt"),
                          q("long_term_debt"))
    if have(cl, ltd, ta, cl1, ltd1, ta1) and ta > 0 and ta1 > 0 and cl1 + ltd1 != 0:
        out["m_lvgi"] = ((cl + ltd) / ta) / ((cl1 + ltd1) / ta1)
    if all(out[k] is not None for k, _ in BENEISH):
        out["m_score"] = BENEISH_CONSTANT + sum(w * out[k] for k, w in BENEISH)
        out["m_flag"] = out["m_score"] > BENEISH_CUTOFF
    return out


# ---------------------------------------------------------- working capital

WORKING_CAPITAL_DAYS = ("dso", "dio", "dpo", "cash_conversion_cycle")
WORKING_CAPITAL_FIGURES = ("average_receivables", "average_inventory", "average_payables")
DAYS_IN_YEAR = 365


def python_working_capital(annual: dict[int, dict[str, float]], years, sic: int | None
                           ) -> dict[int, dict]:
    """Recompute mart.working_capital for one company: {fiscal_year: {measure:
    value or None}}. Each balance is averaged with the previous fiscal year's
    (only when that year is stored), receivables over revenue, inventory and
    payables over cost of revenue, times 365; the cycle is DSO + DIO - DPO.
    A missing input, a revenue or cost that is not positive, or a finance,
    insurance or real-estate SIC code gives None."""
    finance = sic is not None and 6000 <= sic <= 6799
    out: dict[int, dict] = {}
    for y in sorted(years):
        v = annual.get(y, {})
        p = annual.get(y - 1, {}) if (y - 1) in years else None
        r: dict = {}
        for line, days, base in (("receivables", "dso", "revenue"),
                                 ("inventory", "dio", "cost_of_revenue"),
                                 ("payables", "dpo", "cost_of_revenue")):
            now, before = v.get(line), (p or {}).get(line)
            avg = (now + before) / 2 if now is not None and before is not None else None
            r[f"average_{line}"] = avg
            d = v.get(base)
            r[days] = (avg / d * DAYS_IN_YEAR
                       if avg is not None and d is not None and d > 0 and not finance else None)
        r["cash_conversion_cycle"] = (None if None in (r["dso"], r["dio"], r["dpo"])
                                      else r["dso"] + r["dio"] - r["dpo"])
        out[y] = r
    return out


def working_capital_summary(con) -> dict:
    """For each company's latest fiscal year: how many companies have each
    of DSO, DIO, DPO and the cycle, the most common reasons one is missing,
    and the lowest and highest cycles."""
    latest = ("SELECT * FROM mart.working_capital w WHERE fiscal_year = "
              "(SELECT max(fiscal_year) FROM mart.working_capital x WHERE x.ticker = w.ticker)")
    n, dso, dio, dpo, ccc, finance = con.execute(
        f"SELECT count(*), count(dso), count(dio), count(dpo), count(cash_conversion_cycle), "
        f"count(*) FILTER (WHERE sic BETWEEN 6000 AND 6799) FROM ({latest})").fetchone()
    reasons = {}
    for col in ("dso", "dio", "dpo"):
        rows = con.execute(
            f"SELECT regexp_replace({col}_reason, 'FY[0-9]{{4}}', 'FYyyyy') AS why, count(*) "
            f"FROM ({latest}) WHERE {col}_reason IS NOT NULL AND NOT coalesce(sic BETWEEN 6000 AND 6799, false) "
            f"GROUP BY 1 ORDER BY 2 DESC, 1").fetchall()
        reasons[col] = dict(rows)
    ranked = con.execute(f"SELECT ticker, fiscal_year, cash_conversion_cycle FROM ({latest}) "
                         "WHERE cash_conversion_cycle IS NOT NULL "
                         "ORDER BY cash_conversion_cycle, ticker").fetchall()
    return {"companies": n, "finance_filers": finance, "with_dso": dso, "with_dio": dio,
            "with_dpo": dpo, "with_cycle": ccc, "missing_reasons": reasons,
            "shortest_cycles": [{"ticker": t, "fiscal_year": y, "days": round(c, 1)}
                                for t, y, c in ranked[:5]],
            "longest_cycles": [{"ticker": t, "fiscal_year": y, "days": round(c, 1)}
                               for t, y, c in ranked[-5:]]}


def reconcile_working_capital(con, extract_dir: Path) -> dict:
    """Every measure of mart.working_capital against python_working_capital on
    values normalised again from the extract (not from the warehouse)."""
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    checked = both_missing = 0
    mismatches = []
    for ticker in config.COMPANIES:
        n = normalise(load_annual_facts(extract_dir, ticker), ticker)
        values: dict[int, dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault(f.fiscal_year, {})[f.concept] = f.value
        expected = python_working_capital(values, set(values), sic.get(ticker))
        cols = ", ".join(WORKING_CAPITAL_DAYS + WORKING_CAPITAL_FIGURES)
        for year, *got in con.execute(f"SELECT fiscal_year, {cols} FROM mart.working_capital "
                                      "WHERE ticker = ? ORDER BY 1", [ticker]).fetchall():
            exp = expected.get(year)
            for name, sql in zip(WORKING_CAPITAL_DAYS + WORKING_CAPITAL_FIGURES, got):
                py = None if exp is None else exp[name]
                checked += 1
                tol = USD_TOL if name in WORKING_CAPITAL_FIGURES else 1e-6
                if sql is None and py is None:
                    both_missing += 1
                elif sql is None or py is None or abs(sql - py) > tol:
                    mismatches.append({"ticker": ticker, "fiscal_year": year, "measure": name,
                                       "sql": sql, "python": py})
    return {"checked": checked, "both_missing": both_missing,
            "mismatch_count": len(mismatches), "mismatches": mismatches[:20]}


def working_capital_report(w: dict, rec: dict) -> str:
    cov = ", ".join(f"{k} {v}" for k, v in (("DSO", w["with_dso"]), ("DIO", w["with_dio"]),
                                            ("DPO", w["with_dpo"]), ("cycle", w["with_cycle"])))
    return "\n".join([
        f"Working capital cycle (latest fiscal year, {w['companies']} companies, "
        f"{w['finance_filers']} finance filers without one): {cov}",
        "  shortest cycles: " + ", ".join(f"{c['ticker']} FY{c['fiscal_year']} {c['days']}"
                                          for c in w["shortest_cycles"])
        + "; longest: " + ", ".join(f"{c['ticker']} FY{c['fiscal_year']} {c['days']}"
                                     for c in w["longest_cycles"]),
        f"  Python recomputation of every measure and average: {rec['mismatch_count']} "
        f"mismatches in {rec['checked']:,} values ({rec['both_missing']:,} missing in both)"])


# ------------------------------------------------------- capital allocation

CAPITAL_ALLOCATION_BARS = ("to_capex", "to_acquisitions", "to_dividends", "to_buybacks",
                           "to_debt", "to_cash", "to_other")
CAPITAL_ALLOCATION_YIELDS = ("dividend_yield", "buyback_yield", "issuance_yield",
                             "shareholder_yield")
# The concept behind each named bar, and its sign (debt issued is a source).
CAPITAL_ALLOCATION_LINES = (("to_capex", "capex", 1), ("to_acquisitions", "acquisitions", 1),
                            ("to_dividends", "dividends_paid", 1), ("to_buybacks", "buybacks", 1),
                            ("to_debt", "net_debt_issued", -1), ("to_cash", "cash_change", 1))
NO_SPLIT_SIC = (6000, 6299)
NEAREST_MONTH_END_DAYS = 31


def python_capital_allocation(annual: dict[int, dict[str, float]], years, sic: int | None,
                              period_ends: dict[int, date], month_ends: list[tuple[date, float | None]]
                              ) -> dict[int, dict]:
    """Recompute mart.capital_allocation for one company: {fiscal_year: {bar
    or yield: value or None}}. Each named bar is its tagged line (0 when
    untagged; debt with its sign turned), the residual is operating cash flow
    less the six; no split without operating cash flow or for SIC 6000 to
    6299. The yields divide dividends, buybacks and shares issued (0 when
    untagged, None when all three are) by the market value at the month end
    nearest the fiscal year end, at most 31 days away, the earlier on a tie;
    `month_ends` holds (month end, market value or None)."""
    no_split = sic is not None and NO_SPLIT_SIC[0] <= sic <= NO_SPLIT_SIC[1]
    out: dict[int, dict] = {}
    for y in sorted(years):
        v = annual.get(y, {})
        r: dict = dict.fromkeys(CAPITAL_ALLOCATION_BARS + CAPITAL_ALLOCATION_YIELDS)
        ocf = v.get("operating_cash_flow")
        if ocf is not None and not no_split:
            for bar, concept, sign in CAPITAL_ALLOCATION_LINES:
                r[bar] = sign * (v.get(concept) or 0.0)
            r["to_other"] = ocf - sum(r[b] for b, _, _ in CAPITAL_ALLOCATION_LINES)
        end = period_ends.get(y)
        near = [(abs((m - end).days), m, cap) for m, cap in month_ends
                if end is not None and abs((m - end).days) <= NEAREST_MONTH_END_DAYS]
        _, month_end, cap = min(near) if near else (None, None, None)
        r["month_end"], r["market_cap"] = month_end, cap
        lines = [v.get(k) for k in ("dividends_paid", "buybacks", "shares_issued")]
        if cap is not None and any(x is not None for x in lines):
            div, buy, issued = (x or 0.0 for x in lines)
            r["dividend_yield"], r["buyback_yield"] = div / cap, buy / cap
            r["issuance_yield"] = issued / cap
            r["shareholder_yield"] = (div + buy - issued) / cap
        out[y] = r
    return out


def capital_allocation_summary(con) -> dict:
    """How many company-years have a split and a yield, the share of
    operating cash flow left in the residual (median over the latest fiscal
    years with positive operating cash flow), each line's share of the
    universe's latest-year operating cash flow, and the highest and lowest
    shareholder yields of the latest fiscal year."""
    n, split, yields, banks = con.execute(
        "SELECT count(*), count(to_other), count(shareholder_yield), "
        "count(*) FILTER (WHERE sic BETWEEN 6000 AND 6299) FROM mart.capital_allocation").fetchone()
    latest = ("SELECT * FROM mart.capital_allocation c WHERE fiscal_year = "
              "(SELECT max(fiscal_year) FROM mart.capital_allocation x WHERE x.ticker = c.ticker)")
    companies, with_split, with_yield = con.execute(
        f"SELECT count(*), count(to_other), count(shareholder_yield) FROM ({latest})").fetchone()
    median_residual = con.execute(
        f"SELECT median(abs(to_other) / operating_cash_flow) FROM ({latest}) "
        "WHERE to_other IS NOT NULL AND operating_cash_flow > 0").fetchone()[0]
    cols = ", ".join(f"sum({b}) / sum(operating_cash_flow)" for b in CAPITAL_ALLOCATION_BARS)
    shares = con.execute(f"SELECT {cols} FROM ({latest}) WHERE to_other IS NOT NULL").fetchone()
    ranked = con.execute(f"SELECT ticker, fiscal_year, shareholder_yield FROM ({latest}) "
                         "WHERE shareholder_yield IS NOT NULL "
                         "ORDER BY shareholder_yield, ticker").fetchall()
    return {"company_years": n, "with_split": split, "with_yield": yields,
            "bank_broker_exchange_years": banks, "companies": companies,
            "latest_with_split": with_split, "latest_with_yield": with_yield,
            "median_residual_share_latest": median_residual,
            "latest_shares_of_operating_cash_flow": dict(zip(CAPITAL_ALLOCATION_BARS, shares)),
            "lowest_yields": [{"ticker": t, "fiscal_year": y, "yield": round(v, 4)}
                              for t, y, v in ranked[:5]],
            "highest_yields": [{"ticker": t, "fiscal_year": y, "yield": round(v, 4)}
                               for t, y, v in ranked[-5:]]}


def reconcile_capital_allocation(con, extract_dir: Path) -> dict:
    """Every bar and yield of mart.capital_allocation against
    python_capital_allocation on values normalised again from the extract
    (the market values from mart.multiples_history, which the evaluation
    suite recomputes from the raw prices and cover pages)."""
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    checked = both_missing = 0
    mismatches = []
    names = CAPITAL_ALLOCATION_BARS + CAPITAL_ALLOCATION_YIELDS
    for ticker in config.COMPANIES:
        n = normalise(load_annual_facts(extract_dir, ticker), ticker)
        values: dict[int, dict[str, float]] = {}
        ends: dict[int, date] = {}
        for f in n.chosen:
            values.setdefault(f.fiscal_year, {})[f.concept] = f.value
            end = date.fromisoformat(f.period_end)
            ends[f.fiscal_year] = max(ends.get(f.fiscal_year, end), end)
        months = con.execute("SELECT month_end, market_cap FROM mart.multiples_history "
                             "WHERE ticker = ? ORDER BY month_end", [ticker]).fetchall()
        expected = python_capital_allocation(values, set(values), sic.get(ticker), ends, months)
        for year, *got in con.execute(f"SELECT fiscal_year, {', '.join(names)} FROM "
                                      "mart.capital_allocation WHERE ticker = ? ORDER BY 1",
                                      [ticker]).fetchall():
            exp = expected.get(year)
            for name, sql in zip(names, got):
                py = None if exp is None else exp[name]
                checked += 1
                tol = USD_TOL if name.startswith("to_") else 1e-9
                if sql is None and py is None:
                    both_missing += 1
                elif sql is None or py is None or abs(sql - py) > tol:
                    mismatches.append({"ticker": ticker, "fiscal_year": year, "measure": name,
                                       "sql": sql, "python": py})
    return {"checked": checked, "both_missing": both_missing,
            "mismatch_count": len(mismatches), "mismatches": mismatches[:20]}


def capital_allocation_report(c: dict, rec: dict) -> str:
    sh = c["latest_shares_of_operating_cash_flow"]
    return "\n".join([
        f"Capital allocation: {c['with_split']} of {c['company_years']} company-years split "
        f"({c['bank_broker_exchange_years']} bank, broker and exchange years without one), "
        f"{c['with_yield']} with a shareholder yield; latest fiscal year: {c['latest_with_split']} "
        f"of {c['companies']} companies split, median residual "
        f"{c['median_residual_share_latest']:.1%} of operating cash flow",
        "  latest year, all companies with a split, share of operating cash flow: " + ", ".join(
            f"{k.removeprefix('to_')} {v:.1%}" for k, v in sh.items()),
        "  highest shareholder yields: " + ", ".join(
            f"{y['ticker']} FY{y['fiscal_year']} {y['yield']:.1%}" for y in reversed(c["highest_yields"]))
        + "; lowest: " + ", ".join(f"{y['ticker']} FY{y['fiscal_year']} {y['yield']:.1%}"
                                   for y in c["lowest_yields"]),
        f"  Python recomputation of every bar and yield: {rec['mismatch_count']} mismatches in "
        f"{rec['checked']:,} values ({rec['both_missing']:,} missing in both)"])


# ---------------------------------------------------------- warranted multiples

WARRANTED_INPUTS = {"ev_ebit": ("roic", "revenue_growth"), "pe": ("revenue_growth", "payout")}
WARRANTED_FENCE = 8        # interquartile ranges beyond the quartiles


def _quantile(xs: list[float], q: float) -> float:
    """Linear interpolation between order statistics (PERCENTILE.INC)."""
    ys = sorted(xs)
    h = (len(ys) - 1) * q
    i = int(h)
    return ys[i] + (h - i) * (ys[min(i + 1, len(ys) - 1)] - ys[i])


def ols(y: list[float], columns: list[list[float]]) -> dict | None:
    """Least squares by the normal equations in deviations from the mean, in
    plain Python with exact sums (math.fsum) and one or two columns: written
    apart from multiples.least_squares (numpy) and warranted_fits (DuckDB)."""
    n, k = len(y), len(columns)
    if n < k + 2:
        return None
    my, means = math.fsum(y) / n, [math.fsum(c) / n for c in columns]
    dy = [v - my for v in y]
    dx = [[v - m for v in c] for c, m in zip(columns, means)]

    def dot(a, b):
        return math.fsum(p * q for p, q in zip(a, b))

    if k == 1:
        s11 = dot(dx[0], dx[0])
        if s11 == 0:
            return None
        slopes, inverse = [dot(dx[0], dy) / s11], [[1 / s11]]
    else:
        s11, s22, s12 = dot(dx[0], dx[0]), dot(dx[1], dx[1]), dot(dx[0], dx[1])
        det = s11 * s22 - s12 * s12
        if det == 0:
            return None
        inverse = [[s22 / det, -s12 / det], [-s12 / det, s11 / det]]
        s1y, s2y = dot(dx[0], dy), dot(dx[1], dy)
        slopes = [inverse[0][0] * s1y + inverse[0][1] * s2y, inverse[1][0] * s1y + inverse[1][1] * s2y]
    residuals = [d - sum(b * c[i] for b, c in zip(slopes, dx)) for i, d in enumerate(dy)]
    sse, sst = dot(residuals, residuals), dot(dy, dy)
    s2 = sse / (n - k - 1)
    spread = sum(means[i] * inverse[i][j] * means[j] for i in range(k) for j in range(k))
    return {"n": n, "intercept": my - sum(b * m for b, m in zip(slopes, means)), "slopes": slopes,
            "intercept_se": math.sqrt(s2 * (1 / n + spread)),
            "slope_ses": [math.sqrt(s2 * inverse[i][i]) for i in range(k)],
            "r_squared": 1 - sse / sst, "residual_se": math.sqrt(s2)}


def python_warranted(companies: dict[str, dict]) -> dict:
    """The warranted multiples of one basis and multiple, from plain figures.

    `companies` maps a ticker to: finance (bool), multiple (None when a line
    is missing), positive (whether the figure it divides by and the enterprise
    value are above zero), capital_ok (False when ROIC would be on invested
    capital at or below zero), x1, x2, figure, claims (None for P/E), shares
    (None when the value is per share already) and basis_per_share.
    Returns {"fences", "fits": {"1", "2", "both"}, "rows": {ticker: {...}}}."""
    usable = {t: c for t, c in companies.items()
              if not c["finance"] and c["multiple"] is not None and c["positive"]}
    values = [c["multiple"] for c in usable.values()]
    fences = None
    if values:
        q1, q3 = _quantile(values, 0.25), _quantile(values, 0.75)
        fences = (q1 - WARRANTED_FENCE * (q3 - q1), q3 + WARRANTED_FENCE * (q3 - q1))
    sample = {t: c for t, c in sorted(usable.items()) if fences[0] <= c["multiple"] <= fences[1]
              and c["capital_ok"] and c["x1"] is not None and c["x2"] is not None}
    y = [c["multiple"] for c in sample.values()]
    x1, x2 = [c["x1"] for c in sample.values()], [c["x2"] for c in sample.values()]
    fits = {"1": ols(y, [x1]), "2": ols(y, [x2]), "both": ols(y, [x1, x2])}
    rows = {}
    for t, c in companies.items():
        f, b = fits["both"], None
        row = {"included": t in sample, "fitted_multiple": None, "residual": None, "value_per_share": None}
        if t in sample and f is not None:
            b = f["intercept"] + f["slopes"][0] * c["x1"] + f["slopes"][1] * c["x2"]
            row["fitted_multiple"], row["residual"] = b, c["multiple"] - b
            if b > 0:
                equity = b * c["figure"] - (c["claims"] or 0.0)
                row["value_per_share"] = equity if c["basis_per_share"] else equity / c["shares"]
        rows[t] = row
    return {"fences": fences, "fits": fits, "rows": rows}


def warranted_summary(con) -> dict:
    """R-squared, n and coefficients of every regression of mart.warranted_fits
    against the plain-Python normal equations, who is left out and why, and
    what the two-variable fits become when companies whose own ROIC, growth or
    payout lies beyond the same eight interquartile ranges are dropped too
    (the mart drops on the multiple only)."""
    out: dict = {"fits": {}, "left_out": {}, "without_extreme_figures": {}}
    worst = 0.0
    samples: dict[tuple[str, str], list[tuple]] = {}
    for basis, multiple, *r in con.execute(
            "SELECT basis, multiple, ticker, actual_multiple, input_1, input_2 "
            "FROM mart.warranted_sample WHERE included ORDER BY ALL").fetchall():
        samples.setdefault((basis, multiple), []).append(tuple(r))
    for (basis, multiple, model, engine, n, r2, s, a, ea, n1, b1, e1, n2, b2, e2) in con.execute(
            "SELECT basis, multiple, model, engine, n, r_squared, residual_se, intercept, intercept_se, "
            "input_1_name, slope_1, slope_1_se, input_2_name, slope_2, slope_2_se "
            "FROM mart.warranted_fits ORDER BY basis, multiple, engine, model").fetchall():
        rows = samples[(basis, multiple)]
        y = [r[1] for r in rows]
        by_name = dict(zip(WARRANTED_INPUTS[multiple], ([r[2] for r in rows], [r[3] for r in rows])))
        names = [n1] if n2 is None else [n1, n2]
        py = ols(y, [by_name[k] for k in names])
        stored = [a, b1] + ([] if n2 is None else [b2])
        worst = max([worst] + [abs(p - q) for p, q in zip(stored, [py["intercept"], *py["slopes"]])])
        slopes = {n1: round(b1, 4)} | ({} if n2 is None else {n2: round(b2, 4)})
        errors = {n1: round(e1, 4)} | ({} if n2 is None else {n2: round(e2, 4)})
        out["fits"].setdefault(basis, {}).setdefault(multiple, {})[model] = {
            "engine": engine, "n": n, "r_squared": round(r2, 4), "residual_se": round(s, 2),
            "intercept": round(a, 4), "intercept_se": round(ea, 4), "slopes": slopes,
            "slope_ses": errors}
    out["coefficients_within_1e-9"] = worst < 1e-9
    for (basis, multiple), rows in samples.items():
        kept, dropped = rows, []
        for i in (2, 3):
            q1, q3 = (_quantile([r[i] for r in rows], q) for q in (0.25, 0.75))
            low, high = q1 - WARRANTED_FENCE * (q3 - q1), q3 + WARRANTED_FENCE * (q3 - q1)
            dropped += [r[0] for r in rows if not low <= r[i] <= high]
        kept = [r for r in rows if r[0] not in dropped]
        f = ols([r[1] for r in kept], [[r[2] for r in kept], [r[3] for r in kept]])
        out["without_extreme_figures"].setdefault(basis, {})[multiple] = {
            "dropped": sorted(set(dropped)), "n": f["n"], "r_squared": round(f["r_squared"], 4),
            "slopes": dict(zip(WARRANTED_INPUTS[multiple], (round(b, 4) for b in f["slopes"]))),
            "slope_ses": dict(zip(WARRANTED_INPUTS[multiple], (round(e, 4) for e in f["slope_ses"])))}
    for basis, multiple, reason, tickers in con.execute(
            "SELECT basis, multiple, excluded_reason, list(ticker ORDER BY ticker) "
            "FROM mart.warranted_multiples WHERE NOT included GROUP BY ALL "
            "ORDER BY basis, multiple, count(*) DESC, excluded_reason").fetchall():
        out["left_out"].setdefault(basis, {}).setdefault(multiple, {})[reason] = tickers
    return out


def warranted_report(w: dict) -> str:
    lines = ["Warranted multiples (least squares across the non-finance companies; coefficients "
             + ("agree" if w["coefficients_within_1e-9"] else "DO NOT AGREE")
             + " with a plain-Python fit within 1e-9):"]
    labels = {"ev_ebit": "EV/EBIT", "pe": "P/E"}
    for basis, by_multiple in w["fits"].items():
        for multiple, models in by_multiple.items():
            for model, f in models.items():
                slopes = ", ".join(f"{k} {b:+.2f} (se {f['slope_ses'][k]:.2f})"
                                   for k, b in f["slopes"].items())
                lines.append(f"  {basis} {labels[multiple]} on {model}: n {f['n']}, R-squared "
                             f"{f['r_squared']:.4f}, intercept {f['intercept']:.2f}, {slopes}")
            e = w["without_extreme_figures"][basis][multiple]
            lines.append(f"  {basis} {labels[multiple]} without {', '.join(e['dropped']) or 'nobody'} "
                         f"(own figure beyond eight interquartile ranges): n {e['n']}, R-squared "
                         f"{e['r_squared']:.4f}")
    return "\n".join(lines)


def shown_calendar_year(calendars: dict[str, dict[int, dict]], companies: int) -> int | None:
    """The screener's calendar year, recomputed: the latest year at least
    half the companies have calendar-year revenue for."""
    counts: dict[int, int] = {}
    for rows in calendars.values():
        for y, r in rows.items():
            counts[y] = counts.get(y, 0) + (r["revenue"] is not None)
    years = [y for y, n in counts.items() if n * 2 >= companies]
    return max(years) if years else None


def calendar_summary(con) -> dict:
    """How many companies have each calendar year, the screener's calendar
    year, the refusals and their reasons, and how the closing quarters sit
    against 31 December (how many fiscal years differ from the calendar)."""
    by_year = {y: {"companies": n, "contiguous": c, "with_revenue": rv, "with_net_income": ni,
                   "with_free_cash_flow": f}
               for y, n, c, rv, ni, f in con.execute(
                   "SELECT calendar_year, count(*), count(*) FILTER (WHERE contiguous), "
                   "count(revenue), count(net_income), count(free_cash_flow) "
                   "FROM mart.fundamentals_calendar GROUP BY 1 ORDER BY 1").fetchall()}
    year = queries.calendar_year(con)
    offsets = con.execute(
        "SELECT count(*) FILTER (WHERE days_from_year_end = 0), "
        "count(*) FILTER (WHERE days_from_year_end <> 0 AND abs(days_from_year_end) <= 7), "
        "count(*) FILTER (WHERE abs(days_from_year_end) > 7), "
        "count(*) FILTER (WHERE fiscal_quarter <> 4) "
        "FROM mart.fundamentals_calendar WHERE calendar_year = ?", [year]).fetchone()
    growth = dict(con.execute(
        "SELECT ratio, count(value) FROM mart.ratios_calendar WHERE calendar_year = ? "
        "AND ratio LIKE '%growth' GROUP BY 1 ORDER BY 1", [year]).fetchall())
    refused = con.execute(
        "SELECT ticker, calendar_year, refusal_reason FROM mart.fundamentals_calendar "
        "WHERE NOT contiguous ORDER BY calendar_year, ticker").fetchall()
    reasons: dict[str, int] = {}
    for _, _, why in refused:
        reasons[why] = reasons.get(why, 0) + 1
    no_revenue = [t for (t,) in con.execute(
        "SELECT ticker FROM mart.fundamentals_calendar WHERE calendar_year = ? AND revenue IS NULL "
        "ORDER BY ticker", [year]).fetchall()]
    return {"screened_year": year, "by_year": by_year,
            "screened_year_closing_quarter": {
                "on_31_december": offsets[0], "within_7_days": offsets[1],
                "more_than_7_days": offsets[2], "not_a_fiscal_year_end": offsets[3]},
            "screened_year_growth": growth, "screened_year_without_revenue": no_revenue,
            "refused": len(refused), "refusal_reasons": dict(sorted(reasons.items())),
            "refused_after_2021": [f"{t} {y}" for t, y, _ in refused if y > 2021]}


def calendar_report(c: dict, rec: dict) -> str:
    y = c["screened_year"]
    s = c["by_year"][y]
    o = c["screened_year_closing_quarter"]
    return "\n".join([
        f"Calendar years: {s['contiguous']} of 100 companies have a calendar {y} (four contiguous "
        f"quarters closing within 46 days of 31 December), {s['with_revenue']} with revenue, "
        f"{s['with_net_income']} with net income, {s['with_free_cash_flow']} with free cash flow; "
        f"the closing quarter ends on 31 December for {o['on_31_december']}, within 7 days for "
        f"{o['within_7_days']} and further for {o['more_than_7_days']}; for "
        f"{o['not_a_fiscal_year_end']} it is not a fiscal year end",
        f"  calendar {y} growth: " + ", ".join(f"{k} {v}" for k, v in
                                                c["screened_year_growth"].items())
        + f"; {c['refused']} company-years refused (" + ", ".join(
            f"{k}: {v}" for k, v in c["refusal_reasons"].items()) + ")",
        f"  Python recomputation of every calendar column and ratio: {rec['mismatch_count']} "
        f"mismatches in {rec['checked']:,} values ({rec['both_missing']:,} missing in both)"])


def reconcile(con, extract_dir: Path) -> dict:
    checked = matched = both_missing = 0
    mismatches = []
    finance = {t for t, sic in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()
               if sic and 6000 <= int(sic) <= 6799}
    average = average_balances.by_company(extract_dir)
    loans = average_balances.loans_by_company(extract_dir)
    for ticker in config.COMPANIES:
        n = normalise(load_annual_facts(extract_dir, ticker), ticker)
        values: dict[int, dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault(f.fiscal_year, {})[f.concept] = f.value
        add_average_balances(values, average.get(ticker, {}))
        add_printed_loans(values, loans.get(ticker, {}))
        expected = python_ratios(values, ticker in finance)
        rows = con.execute("SELECT fiscal_year, ratio, value FROM mart.ratios WHERE ticker=?",
                           [ticker]).fetchall()
        for year, name, sql_value in rows:
            py_value = expected[(year, name)]
            checked += 1
            tol = USD_TOL if name == "free_cash_flow" else PCT_TOL
            if sql_value is None and py_value is None:
                matched += 1
                both_missing += 1
            elif sql_value is not None and py_value is not None and abs(sql_value - py_value) <= tol:
                matched += 1
            else:
                mismatches.append({"ticker": ticker, "fiscal_year": year, "ratio": name,
                                   "sql": sql_value, "python": py_value})
    return {"checked": checked, "matched": matched, "both_missing": both_missing,
            "match_rate": matched / checked if checked else None, "mismatches": mismatches[:20]}


# ------------------------------------------------------------------ percentiles

# The ratios mart.ratio_percentiles ranks: every ratio but the dollar amounts.
PERCENTILE_SKIP = ("free_cash_flow", "revenue", "operating_income", "net_income")
EQUITY_RANKED = ("roe", "debt_to_equity")


def unranked_reason(ratio: str, value: float | None, equity: float | None,
                    capital: float | None) -> str | None:
    """Why a value is left out of the ranking, or None when it is ranked."""
    if value is None:
        return "not available"
    if ratio in EQUITY_RANKED and equity is not None and equity <= 0:
        return "equity zero or negative"
    if ratio == "roic" and capital is not None and capital <= 0:
        return "invested capital zero or negative"
    return None


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    n, h = len(xs), len(xs) // 2
    return xs[h] if n % 2 else (xs[h - 1] + xs[h]) / 2


def python_percentiles(records: list[dict]) -> dict[tuple[str, str, str], dict]:
    """Rank each value within its division and across all records, written
    from the definition rather than with a window function.

    records: dicts with ticker, basis, ratio, value, equity, capital and
    division. For a ranked value x among the n ranked values of its group:
    rank = 1 + (values strictly below x), percentile = (rank - 1) / (n - 1)
    when n >= 2, else None. Unranked values get no rank, count or percentile."""
    groups: dict[tuple, list[float]] = {}
    for r in records:
        r = {**r, "reason": unranked_reason(r["ratio"], r["value"], r["equity"], r["capital"])}
        if r["reason"] is None:
            groups.setdefault((r["basis"], r["ratio"], r["division"]), []).append(r["value"])
            groups.setdefault((r["basis"], r["ratio"], None), []).append(r["value"])
    out = {}
    for r in records:
        reason = unranked_reason(r["ratio"], r["value"], r["equity"], r["capital"])
        row = {"reason": reason}
        for scope, key in (("division", r["division"]), ("all", None)):
            if reason is not None:
                row.update({f"{scope}_rank": None, f"{scope}_ranked": None,
                            f"{scope}_percentile": None, f"{scope}_median": None})
                continue
            vals = groups[(r["basis"], r["ratio"], key)]
            n = len(vals)
            rank = 1 + sum(v < r["value"] for v in vals)
            row.update({f"{scope}_rank": rank, f"{scope}_ranked": n,
                        f"{scope}_percentile": (rank - 1) / (n - 1) if n >= 2 else None,
                        f"{scope}_median": _median(vals)})
        out[(r["ticker"], r["basis"], r["ratio"])] = row
    return out


def _percentile_inputs(con, extract_dir: Path) -> list[dict]:
    """Each company's latest fiscal-year and latest TTM ratios, equity and
    invested capital, recomputed from the raw facts, with its SIC division."""
    from .universe import sic_division
    sic = dict(con.execute("SELECT ticker, sic FROM raw.companies").fetchall())
    finance = {t for t, s in sic.items() if s and 6000 <= int(s) <= 6799}
    records = []

    def capital(g) -> float | None:
        parts = (g("equity"), g("long_term_debt"), g("short_term_debt"), g("cash"))
        return None if None in parts else parts[0] + parts[1] + parts[2] - parts[3]

    average = average_balances.by_company(extract_dir)
    loans = average_balances.loans_by_company(extract_dir)
    for ticker in config.COMPANIES:
        division = sic_division(sic.get(ticker))
        n = normalise(load_annual_facts(extract_dir, ticker), ticker)
        values: dict[int, dict[str, float]] = {}
        for f in n.chosen:
            values.setdefault(f.fiscal_year, {})[f.concept] = f.value
        add_average_balances(values, average.get(ticker, {}))
        add_printed_loans(values, loans.get(ticker, {}))
        if values:
            fy = max(values)
            ratios = python_ratios(values, ticker in finance)
            g = values[fy].get
            for (y, name), v in ratios.items():
                if y == fy and name not in PERCENTILE_SKIP:
                    records.append({"ticker": ticker, "basis": "fy", "ratio": name, "value": v,
                                    "equity": g("equity"), "capital": capital(g),
                                    "division": division})
        q = normalise_quarters(load_company_facts(extract_dir, ticker), ticker)
        qvalues: dict[tuple[int, int], dict[str, float]] = {}
        for f in q.chosen:
            qvalues.setdefault((f.fiscal_year, f.fiscal_quarter), {})[f.concept] = f.value
        cal = [(c.fiscal_year, c.fiscal_quarter, c.period_start, c.period_end) for c in q.quarters]
        if cal:
            fy, fq = max(cal, key=lambda c: c[3])[:2]
            ttm = python_ttm_ratios(cal, qvalues)
            g = qvalues.get((fy, fq), {}).get
            for (y, qq, name), v in ttm.items():
                if (y, qq) == (fy, fq) and name not in PERCENTILE_SKIP:
                    records.append({"ticker": ticker, "basis": "ttm", "ratio": name, "value": v,
                                    "equity": g("equity"), "capital": capital(g),
                                    "division": division})
    return records


PERCENTILE_COLUMNS = ("division_rank", "division_ranked", "division_percentile", "division_median",
                      "all_rank", "all_ranked", "all_percentile", "all_median")


def reconcile_percentiles(con, extract_dir: Path) -> dict:
    """mart.ratio_percentiles against python_percentiles on ratios recomputed
    from the raw facts: same rows, same reason, rank, count, percentile and
    median (percentiles and medians within PCT_TOL relative to the value)."""
    expected = python_percentiles(_percentile_inputs(con, extract_dir))
    cur = con.execute("SELECT ticker, basis, ratio, division, unranked_reason, "
                      + ", ".join(PERCENTILE_COLUMNS) + " FROM mart.ratio_percentiles")
    rows = {(t, b, r): dict(zip(("division", "reason") + PERCENTILE_COLUMNS, rest))
            for t, b, r, *rest in cur.fetchall()}
    mismatches = []
    for key in sorted(set(rows) | set(expected)):
        sql, py = rows.get(key), expected.get(key)
        if sql is None or py is None:
            mismatches.append({"key": list(key), "problem": "only in " + ("Python" if sql is None
                                                                          else "SQL")})
            continue
        for col in ("reason",) + PERCENTILE_COLUMNS:
            a, b = sql[col], py[col]
            same = (a is None and b is None) or (
                a is not None and b is not None and
                (a == b if col in ("reason",) or col.endswith("rank") or col.endswith("ranked")
                 else abs(a - b) <= PCT_TOL * max(1.0, abs(b))))
            if not same:
                mismatches.append({"key": list(key), "column": col, "sql": a, "python": b})
    ranked = [v for v in rows.values() if v["reason"] is None]
    reasons: dict[str, int] = {}
    for v in rows.values():
        if v["reason"]:
            reasons[v["reason"]] = reasons.get(v["reason"], 0) + 1
    return {"rows": len(rows), "python_rows": len(expected),
            "checked_values": len(rows) * (1 + len(PERCENTILE_COLUMNS)),
            "ranked": len(ranked),
            "with_division_percentile": sum(v["division_percentile"] is not None for v in ranked),
            "unranked": dict(sorted(reasons.items())),
            "mismatches": mismatches[:20], "mismatch_count": len(mismatches)}


def percentile_report(p: dict) -> str:
    return (f"Ratio percentiles: {p['rows']:,} rows (latest fiscal year and TTM), {p['ranked']:,} "
            f"ranked ({p['with_division_percentile']:,} with a percentile in their SIC division); "
            f"unranked: " + ", ".join(f"{k} {v}" for k, v in p["unranked"].items())
            + f". Python recomputation from the raw facts: {p['mismatch_count']} mismatches in "
            f"{p['checked_values']:,} values (rank, count, percentile and median, in the division "
            "and across all companies, and the reason)")


def coverage(con) -> dict:
    """Concept coverage for each company's latest fiscal year."""
    sic = dict(con.execute("SELECT ticker, sic FROM raw.companies").fetchall())
    from .universe import sic_division
    per_company = {}
    for ticker, year in con.execute("SELECT ticker, max(fiscal_year) FROM staging.fundamentals "
                                    "GROUP BY ticker ORDER BY ticker").fetchall():
        rows = con.execute("SELECT concept, derived FROM staging.fundamentals "
                           "WHERE ticker=? AND fiscal_year=?", [ticker, year]).fetchall()
        core = {c.key for c in CORE_CONCEPTS}
        found = {c for c, _ in rows if c in core}
        derived = sorted(c for c, d in rows if d and c in core)
        missing = [c.key for c in CORE_CONCEPTS if c.key not in found]
        per_company[ticker] = {"fiscal_year": year, "division": sic_division(sic.get(ticker)),
                               "found": len(found), "derived": derived, "of": len(CORE_CONCEPTS),
                               "missing": missing,
                               "bank_lines": sorted(c for c, _ in rows if c not in core
                                                    and c not in BRIDGE_CONCEPTS + DCF_CONCEPTS
                                                    + QUALITY_CONCEPTS + WORKING_CAPITAL_CONCEPTS
                                                    + CAPITAL_ALLOCATION_CONCEPTS),
                               "bridge_lines": sorted(c for c, _ in rows if c in BRIDGE_CONCEPTS),
                               "dcf_lines": sorted(c for c, _ in rows if c in DCF_CONCEPTS),
                               "quality_lines": sorted(c for c, _ in rows if c in QUALITY_CONCEPTS),
                               "working_capital_lines": sorted(c for c, _ in rows
                                                               if c in WORKING_CAPITAL_CONCEPTS),
                               "capital_allocation_lines": sorted(
                                   c for c, _ in rows if c in CAPITAL_ALLOCATION_CONCEPTS)}
    total_found = sum(v["found"] for v in per_company.values())
    total_derived = sum(len(v["derived"]) for v in per_company.values())
    total = sum(v["of"] for v in per_company.values())

    per_concept = {}
    for c in CORE_CONCEPTS:
        lacking = [t for t, v in per_company.items() if c.key in v["missing"]]
        per_concept[c.key] = {"found": len(per_company) - len(lacking),
                              "derived": sum(c.key in v["derived"] for v in per_company.values()),
                              "missing_in": lacking}
    per_division = {}
    for v in per_company.values():
        d = per_division.setdefault(v["division"], {"name": DIVISION_NAMES.get(v["division"], "?"),
                                                    "companies": 0, "found": 0, "of": 0})
        d["companies"] += 1
        d["found"] += v["found"]
        d["of"] += v["of"]
    for d in per_division.values():
        d["coverage"] = d["found"] / d["of"]
    groups = {"bank_lines": {}, "bridge_lines": {}, "dcf_lines": {}, "quality_lines": {},
              "working_capital_lines": {}, "capital_allocation_lines": {}}
    for c in CONCEPTS:
        if c.core:
            continue
        kind = ("bridge_lines" if c.key in BRIDGE_CONCEPTS else
                "dcf_lines" if c.key in DCF_CONCEPTS else
                "quality_lines" if c.key in QUALITY_CONCEPTS else
                "working_capital_lines" if c.key in WORKING_CAPITAL_CONCEPTS else
                "capital_allocation_lines" if c.key in CAPITAL_ALLOCATION_CONCEPTS else "bank_lines")
        having = sorted(t for t, v in per_company.items() if c.key in v[kind])
        groups[kind][c.key] = {"companies": len(having),
                             "finance_division": sum(per_company[t]["division"] == "H" for t in having),
                             "in": having}
    return {"companies": len(per_company), "concepts": len(CORE_CONCEPTS),
            "overall": total_found / total, "bank_lines": groups["bank_lines"],
            "bridge_lines": groups["bridge_lines"], "dcf_lines": groups["dcf_lines"],
            "quality_lines": groups["quality_lines"],
            "working_capital_lines": groups["working_capital_lines"],
            "capital_allocation_lines": groups["capital_allocation_lines"],
            "overall_reported_only": (total_found - total_derived) / total,
            "derived_values": total_derived, "complete_companies":
                sum(not v["missing"] for v in per_company.values()),
            "per_division": dict(sorted(per_division.items())),
            "per_concept": per_concept, "per_company": per_company}


def derivation_checks(extract_dir: Path) -> dict:
    rows = []
    for ticker in config.COMPANIES:
        rows += derivation_check(load_annual_facts(extract_dir, ticker), ticker)
    out = {}
    for c in CONCEPTS:
        rs = [r for r in rows if r["concept"] == c.key]
        if not rs:
            continue
        close = [r for r in rs if abs(r["derived"] - r["reported"]) <= DERIVATION_TOL * abs(r["reported"])]
        exact = [r for r in rs if abs(r["derived"] - r["reported"]) < 0.5e6]
        out[c.key] = {"company_years": len(rs), "companies": len({r["ticker"] for r in rs}),
                      "within_1pct": len(close), "within_half_million": len(exact),
                      "share_within_1pct": len(close) / len(rs),
                      "largest_gaps": sorted(
                          ({k: r[k] for k in ("ticker", "fiscal_year", "reported", "derived")}
                           for r in rs if r not in close),
                          key=lambda r: -abs(r["derived"] - r["reported"]) / abs(r["reported"] or 1))[:5]}
    return out


def _ms_stats(samples: list[float]) -> dict:
    s = sorted(samples)
    return {"p50_ms": round(statistics.median(s) * 1000, 2),
            "p95_ms": round(s[min(len(s) - 1, int(0.95 * len(s)))] * 1000, 2),
            "n": len(s)}


# Screens timed by the benchmark, cycled in this order. Bounds as stored
# (fractions for percentages). Each runs with and without dropping missing values.
SCREENS: list[tuple[str, list[scr.Filter], str, bool]] = [
    ("no filter, by ticker", [], "ticker", False),
    ("operating margin >= 20%, by ROIC", [scr.Filter("operating_margin", low=0.20)], "roic", True),
    ("revenue growth 5% to 30% and debt to equity <= 1, by 3y CAGR",
     [scr.Filter("revenue_growth", 0.05, 0.30), scr.Filter("debt_to_equity", high=1.0)],
     "revenue_cagr_3y", True),
    ("ROE >= 15%, net margin >= 10%, P/E 0 to 30, by FCF yield",
     [scr.Filter("roe", low=0.15), scr.Filter("net_margin", low=0.10), scr.Filter("pe", 0, 30)],
     "fcf_yield", True),
    # The fiscal-year screen: the two TTM-only growth metrics are left out.
    ("all eleven fiscal-year metrics bounded, by EV/EBIT",
     [scr.Filter(m.key, -1e9, 1e9) for m in scr.METRICS
      if m.key not in scr.NO_FY_VERSION and m.source not in ("quality", "working_capital",
                                                               "capital_allocation", "warranted")],
     "ev_ebit", False),
]


def screener_speed(con, rounds: int = 200) -> dict:
    """Time one screener refresh (query, filter, sort, format) on the full universe."""
    times, sizes = [], {}
    for i in range(rounds):
        name, filters, key, desc = SCREENS[i % len(SCREENS)]
        exclude = bool((i // len(SCREENS)) % 2)
        t = time.perf_counter()
        rows = scr.display_rows(scr.screen(con, filters, exclude, key, desc))
        times.append(time.perf_counter() - t)
        sizes[f"{name}; {'drop' if exclude else 'keep'} missing"] = len(rows)
    return {**_ms_stats(times), "universe": len(scr.universe(con)), "result_sizes": sizes}


def dcf_summary(con, rounds: int = 200) -> dict:
    """Run the default DCF for every company; time one slider move. 'missing'
    counts every default the filings do not give, including a stock pay share
    the DCF does not need."""
    complete, missing, grid_ok, priced = [], {}, 0, {}
    scen, tornado_ok, top = {"available": 0, "not_available": []}, 0, {}
    rev_rows, rev_worst = {}, 0.0
    inputs = {t: val.company_inputs(con, t) for t in config.COMPANIES}
    for t, i in inputs.items():
        gaps = list(i.missing_base) + [k for k, d in i.defaults.items() if d.value is None]
        for g in gaps:
            missing[g] = missing.get(g, 0) + 1
        # An untagged stock pay share is a gap only where the DCF uses it (the
        # margin already holds stock pay where depreciation is tagged).
        needed = [g for g in gaps if g != "sbc_rate" or i.needs_sbc_rate()]
        a = i.assumptions()
        if needed or a is None:
            continue
        complete.append(t)
        r = val.dcf(i.base, a)
        grid_ok += val.sensitivity(i.base, a).centre == r.per_share
        s = val.scenarios(i.history, i.base, a, i.price)
        if s.available:
            scen["available"] += 1
        else:
            scen["not_available"].append(t)
        tor = val.tornado(i.base, a)
        tornado_ok += tor.base_value == r.per_share
        top[tor.bars[0].key] = top.get(tor.bars[0].key, 0) + 1
        if i.price is not None:
            rv = val.reverse_dcf(i.base, a, i.price, i.record)
            rev_rows[t] = {
                "implied_growth": round(rv.growth.value, 4) if rv.growth.solved else None,
                "implied_margin": round(rv.margin.value, 4) if rv.margin.solved else None,
                "own_growth_3y": None if i.record.growth is None else round(i.record.growth, 4),
                "own_margin_3y": None if i.record.margin is None else round(i.record.margin, 4)}
            for im in (rv.growth, rv.margin):
                if im.solved:
                    back = val.dcf(i.base, replace(a, **{im.key: im.value})).per_share
                    rev_worst = max(rev_worst, abs(back - i.price))
            priced[t] = {"dcf_per_share": round(r.per_share, 2), "close": round(i.price, 2),
                         "close_date": i.price_date, "gap": round(r.per_share / i.price - 1, 4),
                         "discount_rate": round(a.discount_rate, 4),
                         "cost_of_equity": round(a.cost_of_equity, 4), "beta": round(a.beta, 4),
                         "debt_weight": round(a.debt_weight, 4),
                         "terminal_share": round(r.terminal_share, 4)}
    times = []
    model = pr.load(con)
    for n in range(rounds):
        i = inputs[complete[n % len(complete)]]
        t0 = time.perf_counter()
        a = i.assumptions({"operating_margin": 0.20 + 0.001 * (n % 50)})
        val.dcf(i.base, a)
        val.sensitivity(i.base, a)
        val.scenarios(i.history, i.base, a, i.price)
        val.tornado(i.base, a)
        mu.value(con, i.ticker, [p.ticker for p in model.peers.get(i.ticker, [])])
        mu.traded_range(con, i.ticker)
        times.append(time.perf_counter() - t0)
    # The waterfall's worst case: every slider one step up from its default
    # and both switches flipped, 13 assumptions and 2^13 = 8,192 DCFs.
    att_times, att_error, att_ok = [], 0.0, 0
    for t in complete:
        i = inputs[t]
        d = i.assumptions()
        moved = replace(d, mid_year=not d.mid_year, count_sbc=not d.count_sbc,
                        **{s.key: getattr(d, s.key) + s.step for s in val.SPECS})
        if moved.discount_rate <= moved.terminal_growth:
            continue
        t0 = time.perf_counter()
        at = val.attribution(i.base, d, moved)
        att_times.append(time.perf_counter() - t0)
        if at.available:
            att_ok += 1
            att_error = max(att_error, abs(sum(p.effect for p in at.parts) - at.total))
    return {"companies": len(inputs), "complete_defaults": len(complete),
            "attribution_all_moved": {**_ms_stats(att_times), "available": att_ok,
                                      "max_sum_error": att_error},
            "financial_among_complete": sum(inputs[t].is_financial for t in complete),
            "missing": dict(sorted(missing.items(), key=lambda kv: -kv[1])),
            "grid_centre_equals_base": grid_ok, "priced": priced,
            "scenarios": scen, "tornado_centre_equals_base": tornado_ok,
            "tornado_top_assumption": dict(sorted(top.items(), key=lambda kv: -kv[1])),
            "slider_recompute": _ms_stats(times),
            "reverse_dcf": reverse_dcf_summary(rev_rows, rev_worst)}


def simulation_summary(con, rounds: int = 5) -> dict:
    """The Monte Carlo (valuation.simulate, 10,000 runs) for every company
    with a full default DCF: the time to simulate all of them, best of
    `rounds` passes (median too), the median time for one company, and per
    company the percentiles, the share above the close and the redraws."""
    inputs = {t: val.company_inputs(con, t) for t in config.COMPANIES}
    ready = {}
    for t, i in inputs.items():
        gaps = list(i.missing_base) + [k for k, d in i.defaults.items() if d.value is None]
        needed = [g for g in gaps if g != "sbc_rate" or i.needs_sbc_rate()]
        a = i.assumptions()
        if not needed and a is not None and a.discount_rate > a.terminal_growth:
            ready[t] = (i, a)
    passes, per_company = [], []
    sims = {}
    for _ in range(rounds):
        t0 = time.perf_counter()
        for t, (i, a) in ready.items():
            c0 = time.perf_counter()
            sims[t] = val.simulate(i.base, a, i.history, i.price)
            per_company.append(time.perf_counter() - c0)
        passes.append(time.perf_counter() - t0)
    rows = {}
    for t, s in sims.items():
        p = s.percentiles
        rows[t] = {"p10": round(p[0.10], 2), "p50": round(p[0.50], 2), "p90": round(p[0.90], 2),
                   "base": round(s.base_value, 2),
                   "share_above_close": None if s.price is None else round(s.share_above_close, 4),
                   "redraws": s.redraws,
                   "rank_corr_drawn": None if s.achieved_rank_corr is None else round(s.achieved_rank_corr, 4)}
    corr = [r["rank_corr_drawn"] for r in rows.values() if r["rank_corr_drawn"] is not None]
    above = [r["share_above_close"] for r in rows.values() if r["share_above_close"] is not None]
    return {"companies": len(ready), "runs_each": val.SIM_RUNS, "seed": val.SIM_SEED,
            "all_companies_s": {"best": round(min(passes), 3),
                                "median": round(statistics.median(passes), 3), "passes": rounds},
            "one_company_ms": _ms_stats(per_company),
            "with_redraws": sum(r["redraws"] > 0 for r in rows.values()),
            "redraws_total": sum(r["redraws"] for r in rows.values()),
            "rank_corr_worst_gap": round(max(abs(c - val.SIM_RANK_CORRELATION) for c in corr), 4),
            "base_inside_p10_p90": sum(r["p10"] <= r["base"] <= r["p90"] for r in rows.values()),
            "median_share_above_close": round(statistics.median(above), 4),
            "close_inside_p10_p90": sum(r["p10"] <= inputs[t].price <= r["p90"]
                                        for t, r in rows.items() if inputs[t].price is not None),
            "priced": len(above), "values": rows}


def yearly_outcomes_summary(con, symbol: str = "KO", rounds: int = 20) -> dict:
    """The range of one-year outcomes (outcomes.py, 10,000 paths) at the
    default settings: the time for one symbol, prices read and rule run
    included, and over every stored symbol how many get a range, the middle
    share of years that lose money and on how many the limit stops a path."""
    from . import outcomes as oc
    times = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        o = oc.run(con, symbol)
        times.append(time.perf_counter() - t0)
    every = [oc.run(con, s) for s, _ in queries.symbols(con)]
    got = [x for x in every if x.problem is None]
    return {"symbol": symbol, "rule": o.rule.key, "paths": len(o.ruled.final), "block_days": o.block,
            "year_days": o.year, "seed": oc.SEED, "past_days": o.days,
            "one_symbol_ms": {**_ms_stats(times), "max_ms": round(max(times) * 1000, 2)},
            "rule_percentiles": [round(x, 2) for x in o.ruled.dollars()],
            "hold_percentiles": [round(x, 2) for x in o.held.dollars()],
            "symbols": len(every), "symbols_with_a_range": len(got),
            "median_share_losing": {"rule": round(statistics.median(x.ruled.losing for x in got), 4),
                                    "hold": round(statistics.median(x.held.losing for x in got), 4)},
            "median_share_at_the_limit": {
                "rule": round(statistics.median(x.ruled.reached for x in got), 4),
                "hold": round(statistics.median(x.held.reached for x in got), 4)},
            "symbols_where_the_limit_stops_a_path": sum(x.ruled.reached > 0 for x in got)}


def yearly_outcomes_report(y: dict) -> str:
    lose, at = y["median_share_losing"], y["median_share_at_the_limit"]
    return (f"One-year outcomes: {y['paths']:,} paths for {y['symbol']} in a median "
            f"{y['one_symbol_ms']['p50_ms']:.1f} ms (slowest {y['one_symbol_ms']['max_ms']:.1f} ms); "
            f"a range for {y['symbols_with_a_range']} of {y['symbols']} symbols on the default rule; "
            f"middle symbol: {lose['rule']:.1%} of the rule's years lose money against {lose['hold']:.1%} "
            f"held, {at['rule']:.1%} against {at['hold']:.1%} reach the drawdown limit, which stops a "
            f"path of the rule on {y['symbols_where_the_limit_stops_a_path']} symbols")


def simulation_report(s: dict) -> str:
    a = s["all_companies_s"]
    return (f"Monte Carlo: {s['companies']} companies x {s['runs_each']:,} runs in {a['best']:.2f} s "
            f"(best of {a['passes']}, median {a['median']:.2f} s); one company median "
            f"{s['one_company_ms']['p50_ms']:.1f} ms; redraws at {s['with_redraws']} companies "
            f"({s['redraws_total']:,} runs); rank correlation within {s['rank_corr_worst_gap']:.4f} "
            f"of the setting; base case inside P10-P90 for {s['base_inside_p10_p90']}; close inside "
            f"P10-P90 for {s['close_inside_p10_p90']} of {s['priced']}; median share of runs above "
            f"the close {s['median_share_above_close']:.1%}")


def reverse_dcf_summary(rows: dict[str, dict], worst: float) -> dict:
    """How the growth and margin each close implies compare with the company's
    own last three years, over the priced companies with every default."""
    g = {t: r for t, r in rows.items() if r["implied_growth"] is not None}
    m = {t: r for t, r in rows.items() if r["implied_margin"] is not None}
    g_cmp = {t: r for t, r in g.items() if r["own_growth_3y"] is not None}
    m_cmp = {t: r for t, r in m.items() if r["own_margin_3y"] is not None}
    above_g = sorted(t for t, r in g_cmp.items() if r["implied_growth"] > r["own_growth_3y"])
    above_m = sorted(t for t, r in m_cmp.items() if r["implied_margin"] > r["own_margin_3y"])
    return {"priced": len(rows), "growth_solved": len(g), "margin_solved": len(m),
            "growth_no_solution": sorted(set(rows) - set(g)),
            "margin_no_solution": sorted(set(rows) - set(m)),
            "growth_compared": len(g_cmp), "priced_above_own_growth": len(above_g),
            "margin_compared": len(m_cmp), "priced_above_own_margin": len(above_m),
            "median_implied_growth": round(statistics.median(r["implied_growth"] for r in g.values()), 4)
            if g else None,
            "worst_plug_back_gap": worst, "companies": rows}


def reverse_dcf_report(rv: dict) -> str:
    return (f"  reverse DCF on {rv['priced']} priced companies: the close implies a growth for "
            f"{rv['growth_solved']} (median {rv['median_implied_growth']:.1%} a year) and a margin "
            f"for {rv['margin_solved']}; priced above their own three-year growth: "
            f"{rv['priced_above_own_growth']} of {rv['growth_compared']}, above their own margin: "
            f"{rv['priced_above_own_margin']} of {rv['margin_compared']}; worst plug-back gap "
            f"${rv['worst_plug_back_gap']:.2e}")


BRIDGE_CHANGE = 0.05      # a value "changes" when the full bridge moves it by more than 5%
_NEW_LINES = ("short_term_investments", "preferred_stock", "noncontrolling_interests",
              "redeemable_noncontrolling_interests", "operating_lease_liability",
              "operating_lease_cost")


def _debt_minus_cash(f: mu.Financials) -> mu.Financials:
    """The company as the bridge saw it before issue #91: debt minus cash only."""
    return replace(f, **{k: None for k in _NEW_LINES})


def bridge_effect(con) -> dict:
    """How many values the full bridge (bridge.py) moves by more than 5%
    against the old one, debt minus cash: the default DCF of every company
    with complete defaults, and the peer-median value per share of each EV
    multiple. Also the mid-year uplift of the DCF, (1 + WACC)^0.5 - 1 on EV."""
    dcf_rows, uplift = {}, []
    for t in config.COMPANIES:
        i = val.company_inputs(con, t)
        a = i.assumptions()
        if i.base is None or a is None or a.discount_rate <= a.terminal_growth:
            continue
        old_base = val.Base(i.base.revenue, i.base.total_debt, i.base.cash, i.base.shares)
        new, old = val.dcf(i.base, a).per_share, val.dcf(old_base, a).per_share
        mid = val.dcf(i.base, replace(a, mid_year=True))
        uplift.append(mid.per_share / new - 1 if new > 0 else None)
        dcf_rows[t] = {"old": round(old, 2), "new": round(new, 2),
                       "change": round(new / old - 1, 4) if old > 0 else None}
    model = pr.load(con)
    mult = {m.key: {} for m in mu.METHODS if m.enterprise}
    for t in config.COMPANIES:
        peers = [p.ticker for p in model.peers.get(t, [])]
        if not peers:
            continue
        v = mu.value(con, t, peers)
        old_bars = {b.method.key: b for b in mu.implied_values(
            _debt_minus_cash(v.company), [_debt_minus_cash(p) for p in v.peers])}
        for b in v.bars:
            ob = old_bars[b.method.key]
            if b.method.enterprise and b.plotted and ob.plotted and ob.median.per_share > 0:
                mult[b.method.key][t] = round(b.median.per_share / ob.median.per_share - 1, 4)

    def moved(changes) -> list[str]:
        return sorted(t for t, c in changes if c is not None and abs(c) > BRIDGE_CHANGE)
    dcf_moved = moved((t, r["change"]) for t, r in dcf_rows.items())
    ups = sorted(u for u in uplift if u is not None)
    return {"threshold": BRIDGE_CHANGE,
            "dcf": {"compared": len(dcf_rows), "changed": len(dcf_moved), "tickers": dcf_moved,
                    "values": {t: dcf_rows[t] for t in dcf_moved}},
            "multiples": {k: {"compared": len(c), "changed": len(moved(c.items())),
                              "tickers": moved(c.items())} for k, c in mult.items()},
            "mid_year_uplift_median": round(statistics.median(ups), 4) if ups else None}


def bridge_report(b: dict) -> str:
    d = b["dcf"]
    lines = [f"EV to equity bridge (debt, preferred, minority interests, cash, short-term "
             f"investments; leases only in lease-adjusted EV/EBITDA) against debt minus cash: "
             f"default DCF value moves by more than {b['threshold']:.0%} for {d['changed']} of "
             f"{d['compared']} companies ({', '.join(d['tickers'])})"]
    for k, m in b["multiples"].items():
        lines.append(f"  peer-median {mu.BY_KEY[k].label} value per share: {m['changed']} of "
                     f"{m['compared']} move by more than {b['threshold']:.0%}")
    lines.append(f"  mid-year discounting raises the median default DCF value by "
                 f"{b['mid_year_uplift_median']:.2%}")
    return "\n".join(lines)


SBC_CHANGE = 0.05         # a value "moves" when a stock pay rule changes it by more than 5%


def sbc_effect(con) -> dict:
    """Stock-based compensation in the default DCF of every company.

    The switch: the value with stock pay counted as a cost (on, the
    default) against added back (off), for every company that has both; how
    many move by more than 5%, the median move and the largest.

    The double count fixed by issue 113: where the operating margin already
    holds the stock pay expense (reinvestment from capex and depreciation),
    the DCF used to subtract it again. For every company with a default DCF
    and a stock pay share, the value under that old rule against the value
    now, how many move by more than 5% and the median move; and the
    companies that had no default because they tag no stock pay, which the
    margin rule no longer needs. Also how far the latest 10-K's diluted count
    is from the cover page."""
    rows, fix, valued, in_margin, gained, needs_tag = {}, {}, [], [], [], []
    gaps, not_comparable = {}, []
    for t in config.COMPANIES:
        i = val.company_inputs(con, t)
        on = i.assumptions()
        if i.base is None or on is None or on.discount_rate <= on.terminal_growth:
            if i.base is not None and i.defaults and i.missing_assumptions() == \
                    [val.SPECS_BY_KEY["sbc_rate"]]:
                needs_tag.append(t)
            continue
        new = val.dcf(i.base, on)
        valued.append(t)
        if i.sbc_in_margin:
            in_margin.append(t)
        s = i.defaults["sbc_rate"].value
        if s is None:
            gained.append(t)
        else:
            old = val.dcf(i.base, replace(on, sbc_in_margin=False, count_sbc=True)).per_share
            fix[t] = {"sbc_rate": round(s, 5), "double_counted": round(old, 2),
                      "counted_once": round(new.per_share, 2),
                      "change": round(new.per_share / old - 1, 4) if old > 0 else None}
        off = i.assumptions({val.COUNT_SBC: False})
        if off is not None and off.discount_rate > off.terminal_growth:
            added = val.dcf(i.base, off).per_share
            rows[t] = {"sbc_rate": round(off.sbc_rate, 5), "without": round(added, 2),
                       "with": round(new.per_share, 2),
                       "change": round(new.per_share / added - 1, 4) if added > 0 else None}
        dil = i.dilution(new.equity_value)
        if dil is not None and dil.comparable:
            gaps[t] = round(dil.gap, 4)
        elif dil is not None:
            not_comparable.append(t)

    def moved(d):
        return sorted(t for t, r in d.items() if r["change"] is not None and abs(r["change"]) > SBC_CHANGE)

    def median(d):
        xs = [r["change"] for r in d.values() if r["change"] is not None]
        return round(statistics.median(xs), 4) if xs else None

    fixed = {t: r for t, r in fix.items() if r["double_counted"] != r["counted_once"]}
    top = sorted(rows, key=lambda t: rows[t]["change"] if rows[t]["change"] is not None else 0)[:5]
    # Largest rise relative to the size of the old value (which can be negative).
    top_fix = sorted(fixed, key=lambda t: -(fixed[t]["counted_once"] - fixed[t]["double_counted"])
                     / abs(fixed[t]["double_counted"]))[:5]
    return {"threshold": SBC_CHANGE, "compared": len(rows), "moved": len(moved(rows)),
            "tickers": moved(rows), "median_change": median(rows),
            "largest": {t: rows[t] for t in top},
            "values": rows,
            "with_default": len(valued),
            "sbc_in_margin": len(in_margin), "sbc_line": sorted(t for t in valued if t not in in_margin),
            "double_count_fixed": len(fixed), "double_count_moved": len(moved(fixed)),
            "double_count_tickers": moved(fixed), "double_count_median_change": median(fixed),
            "double_count_largest": {t: fixed[t] for t in top_fix},
            "double_count_values": fixed,
            "default_gained": gained,
            "no_default_without_tag": needs_tag,
            "dilution_gap_median": round(statistics.median(gaps.values()), 4) if gaps else None,
            "dilution_gap_above_5pct": sorted(t for t, g in gaps.items() if abs(g) > 0.05),
            "dilution_compared": len(gaps), "dilution_not_comparable": not_comparable}


def _usd(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def sbc_report(b: dict) -> str:
    lines = [f"Stock-based compensation counted once: inside the operating margin for "
             f"{b['sbc_in_margin']} of {b['with_default']} default DCFs, a separate line for "
             f"{', '.join(b['sbc_line']) or 'none'}"]
    lines.append(f"  the double count removed (issue 113): {b['double_count_fixed']} default values "
                 f"change, {b['double_count_moved']} by more than {b['threshold']:.0%}, median "
                 f"{b['double_count_median_change']:+.1%}; largest: " + ", ".join(
                     f"{t} {_usd(v['double_counted'])} to {_usd(v['counted_once'])} "
                     f"({v['sbc_rate']:.1%} of revenue)" for t, v in b["double_count_largest"].items()))
    if b["default_gained"]:
        lines.append("  a default DCF without a stock pay tag, as the margin already holds it: "
                     + ", ".join(b["default_gained"]))
    lines.append(f"  counted (default on) against added back (off): value moves by more than "
                 f"{b['threshold']:.0%} for {b['moved']} of {b['compared']} companies, median change "
                 f"{b['median_change']:+.1%}; largest: " + ", ".join(
                     f"{t} {v['change']:+.1%} ({v['sbc_rate']:.1%} of revenue, {_usd(v['without'])} to "
                     f"{_usd(v['with'])})" for t, v in b["largest"].items()))
    if b["no_default_without_tag"]:
        lines.append("  no default because stock pay is a separate line and untagged: "
                     + ", ".join(b["no_default_without_tag"]))
    lines.append(f"  latest 10-K diluted share count against the cover page: median "
                 f"{b['dilution_gap_median']:+.1%} over {b['dilution_compared']} companies; more than "
                 f"5% apart for {', '.join(b['dilution_gap_above_5pct']) or 'none'}"
                 + (f"; not on the cover page's scale (tagging error): "
                    f"{', '.join(b['dilution_not_comparable'])}" if b["dilution_not_comparable"] else ""))
    return "\n".join(lines)


def residual_income_summary(con) -> dict:
    """The residual income model on every finance filer's defaults."""
    valued, not_valued, grid_ok = {}, {}, 0
    finance = 0
    for t in config.COMPANIES:
        i = val.company_inputs(con, t)
        if not i.is_financial:
            continue
        finance += 1
        gaps = list(i.ri_missing) + [f"{s.label.lower()}: {i.ri_defaults[s.key].how}"
                                     for s in val.RI_SPECS if i.ri_defaults[s.key].value is None]
        a = i.ri_assumptions()
        if gaps or a is None:
            not_valued[t] = gaps
            continue
        r = val.residual_income(i.book_equity, i.shares, a)
        grid_ok += val.ri_sensitivity(i.book_equity, i.shares, a).centre == r.per_share
        row = {"sic": i.sic, "per_share": round(r.per_share, 2),
               "book_per_share": round(r.book_per_share, 2), "implied_pb": round(r.implied_pb, 4),
               "roe": round(a.roe, 4), "payout_ratio": round(a.payout_ratio, 4),
               "cost_of_equity": round(a.cost_of_equity, 4)}
        if i.price is not None:
            row.update(close=round(i.price, 2), close_date=i.price_date,
                       market_pb=round(i.price / r.book_per_share, 4),
                       gap=round(r.per_share / i.price - 1, 4))
        valued[t] = row
    below = sum(v["per_share"] < v["close"] for v in valued.values() if "close" in v)
    return {"finance_filers": finance, "valued": len(valued), "grid_centre_equals_base": grid_ok,
            "value_below_close": below, "not_valued": not_valued, "values": valued}


def market_coverage(con) -> dict:
    """How far the stored prices reach: companies with a close, the screener's
    counts of companies with a P/E, EV/EBIT and FCF yield (latest fiscal year
    and TTM), the companies whose WACC beta is regressed on 60 monthly returns
    on SPY (and why the others get 1), and the split factors the snapshot uses."""
    cos = list(config.COMPANIES)
    priced = {s for (s,) in con.execute(
        "SELECT DISTINCT symbol FROM raw.prices WHERE asset_class = 'stock'").fetchall()}
    screener = {}
    for period in ("fy", "ttm"):
        rows = scr.universe(con, period)
        screener[period] = {k: sum(r[k] is not None for r in rows) for k in ("pe", "ev_ebit", "fcf_yield")}
    regressed, clipped, beta_one = [], [], {}
    for t in cos:
        i = val.company_inputs(con, t)
        b = i.beta_fit
        if b is not None and b.value is not None:
            regressed.append(t)
            if i.defaults["beta"].value != b.value:
                clipped.append({"ticker": t, "regressed": round(b.value, 4),
                                "used": i.defaults["beta"].value})
        else:
            beta_one[t] = i.defaults["beta"].how
    betas = sorted(val.company_inputs(con, t).beta_fit.value for t in regressed)
    adjusted = [{"ticker": t, "shares_split_factor": round(sk, 6), "eps_split_factor": round(ek, 6)}
                for t, sk, ek in con.execute(
                    "SELECT ticker, shares_split_factor, eps_split_factor FROM mart.valuation_snapshot "
                    "WHERE shares_split_factor <> 1 OR eps_split_factor <> 1 ORDER BY ticker").fetchall()]
    issues = dict(con.execute("SELECT kind, count(*) FROM raw.price_issues GROUP BY kind "
                              "ORDER BY kind").fetchall())
    return {
        "companies": len(cos),
        "priced_companies": len(priced & set(cos)),
        "close_dates": dict(con.execute(
            "SELECT CAST(d AS VARCHAR), count(*) FROM (SELECT symbol, max(date) AS d FROM raw.prices "
            "WHERE asset_class IN ('stock', 'etf') GROUP BY symbol) GROUP BY d ORDER BY d").fetchall()),
        "screener_with_value": screener,
        "beta_regressed": len(regressed),
        "beta_median": round(statistics.median(betas), 4) if betas else None,
        "beta_range": [round(betas[0], 4), round(betas[-1], 4)] if betas else None,
        "beta_clipped": clipped,
        "beta_one": beta_one,
        "price_issues": issues,
        "split_adjusted_snapshot": adjusted,
    }


def market_report(m: dict) -> str:
    fy, ttm = m["screener_with_value"]["fy"], m["screener_with_value"]["ttm"]
    lines = [
        f"Prices: {m['priced_companies']} of {m['companies']} companies have a stored close "
        f"(latest close: " + ", ".join(f"{d} for {n}" for d, n in m["close_dates"].items()) + ")",
        f"  screener, latest fiscal year: P/E for {fy['pe']}, EV/EBIT for {fy['ev_ebit']}, "
        f"FCF yield for {fy['fcf_yield']}; TTM: P/E for {ttm['pe']}, EV/EBIT for {ttm['ev_ebit']}, "
        f"FCF yield for {ttm['fcf_yield']}",
        f"  WACC beta regressed on 60 monthly returns on SPY for {m['beta_regressed']} companies "
        f"(median {m['beta_median']}, {m['beta_range'][0]} to {m['beta_range'][1]}; "
        f"{len(m['beta_clipped'])} kept within the slider range); beta 1 for "
        f"{len(m['beta_one'])}: " + ", ".join(m["beta_one"]),
        "  price checks: " + ", ".join(f"{k} {v}" for k, v in m["price_issues"].items()),
        "  snapshot figures put on the closes' split basis: " + ", ".join(
            f"{a['ticker']} (shares x {a['shares_split_factor']:g}, EPS / {a['eps_split_factor']:g})"
            for a in m["split_adjusted_snapshot"]),
    ]
    return "\n".join(lines)


def speed(extract_dir: Path, builds: int = 5, query_rounds: int = 100) -> dict:
    build_times = []
    con = None
    for _ in range(builds):
        t = time.perf_counter()
        con = build(":memory:", extract_dir, today=date(2026, 12, 22))
        build_times.append(time.perf_counter() - t)
    view_times = []
    tickers = list(config.COMPANIES)
    for i in range(query_rounds):
        ticker = tickers[i % len(tickers)]
        t = time.perf_counter()
        years = queries.fiscal_years(con, ticker)
        for st in ("income", "balance", "cashflow", "per_share"):
            queries.statement(con, ticker, st, years)
        queries.ratios(con, ticker, years)
        queries.valuation_snapshot(con, ticker)
        queries.price_history(con, ticker)
        view_times.append(time.perf_counter() - t)
    screener = screener_speed(con)
    con.close()
    return {"warehouse_build": _ms_stats(build_times), "company_view_queries": _ms_stats(view_times),
            "screener_refresh": screener}


def screener_trace_summary(con, extract_dir: Path) -> dict:
    """How long the trace of the Screener, its scatter and the Compare tab
    takes (screener_trace.py), every screen rendered and read back once."""
    from . import screener_trace, view_trace
    ctx = view_trace.context(con, extract_dir)
    t = time.perf_counter()
    s = screener_trace.run(ctx).summary()
    return {"seconds": round(time.perf_counter() - t, 1), "figures": s["checked"],
            "traced": s["passed"], "not_available": s["not_available"]["cells"],
            "screens": s["screens"], "failures": s["failures"]}


def screener_trace_report(s: dict) -> str:
    n = s["screens"]
    return (f"Screener, scatter and Compare trace: {s['traced']:,} of {s['figures']:,} figures on "
            f"{n['screener table']} tables, {n['scatter']} scatters and {n['compare']} comparisons "
            f"in {s['seconds']} s ({s['not_available']:,} 'not available', each with its missing input)")


def library_summary(con, extract_dir: Path) -> dict:
    out = {"committed_extract": srch.measure(con)}
    summary = extract_dir / "filings" / lib.SUMMARY_FILE
    if summary.exists():
        s = json.loads(summary.read_text())
        docs = s["documents"]
        out["universe"] = {"companies": len({d["ticker"] for d in docs}), "documents": len(docs),
                           "passages": sum(d["passages"] for d in docs),
                           "section_split": lib.section_coverage(docs),
                           "last_fetch": s["runs"][-1] if s["runs"] else None}
    return out


def multiples_history_summary(con) -> dict:
    """What mart.multiples_history holds: month ends, the basis of each, how
    many carry each multiple, and where each company's latest P/E sits in its
    own history (multiples_history.summarise)."""
    from . import multiples_history as mh
    rows, basis = con.execute(
        "SELECT count(*), count(DISTINCT ticker) FROM mart.multiples_history").fetchone(), \
        dict(con.execute("SELECT coalesce(basis, 'none'), count(*) FROM mart.multiples_history "
                         "GROUP BY 1").fetchall())
    out = {"rows": rows[0], "companies": rows[1], "basis": basis,
           "first_ttm": str(con.execute("SELECT min(month_end) FROM mart.multiples_history "
                                        "WHERE basis = 'TTM'").fetchone()[0])}
    for key, _ in mh.MULTIPLES:
        out[key] = {"with_value": con.execute(
            f"SELECT count({key}) FROM mart.multiples_history").fetchone()[0],
            "reasons": dict(con.execute(
                f"SELECT {key}_reason, count(*) FROM mart.multiples_history "
                f"WHERE {key}_reason IS NOT NULL GROUP BY 1 ORDER BY 2 DESC").fetchall())}
    below = above = summarised = 0
    for (t,) in con.execute("SELECT DISTINCT ticker FROM mart.multiples_history ORDER BY 1").fetchall():
        s = mh.summarise(mh.history(con, t), "pe")
        if s.median is None or s.latest is None:
            continue
        summarised += 1
        below += s.latest < s.median
        above += s.latest > s.median
    out["latest_pe"] = {"companies_with_summary": summarised, "below_own_median": below,
                        "above_own_median": above}
    return out


def multiples_history_report(m: dict) -> str:
    lp = m["latest_pe"]
    return (f"Multiples history: {m['rows']:,} month ends of {m['companies']} companies "
            f"({m['basis'].get('TTM', 0):,} on TTM figures from {m['first_ttm']}, "
            f"{m['basis'].get('FY', 0):,} on the latest fiscal year, {m['basis'].get('none', 0)} "
            f"before any 10-K filed); P/E at {m['pe']['with_value']:,}, EV/EBIT at "
            f"{m['ev_ebit']['with_value']:,}, EV/revenue at {m['ev_revenue']['with_value']:,}; "
            f"latest P/E below its own median for {lp['below_own_median']} of "
            f"{lp['companies_with_summary']} companies, above for {lp['above_own_median']}")


def freshness(con, as_of: date) -> dict:
    """Rows and age in days of every source table on `as_of`, against the
    limits of the scheduled refresh, and each symbol's latest close."""
    tables = []
    for name, rows, retrieved in con.execute(
            "SELECT table_name, row_count, retrieved_at FROM mart.freshness ORDER BY table_name"
    ).fetchall():
        age = (as_of - date.fromisoformat(str(retrieved)[:10])).days if retrieved else None
        limit = MAX_AGE_DAYS.get(name)
        tables.append({"table": name, "rows": rows, "retrieved_at": retrieved, "age_days": age,
                       "max_age_days": limit,
                       "stale": bool(limit is not None and age is not None and age > limit)})
    closes = dict(con.execute("SELECT symbol, CAST(max(date) AS VARCHAR) FROM raw.prices "
                              "GROUP BY symbol ORDER BY symbol").fetchall())
    return {"as_of": as_of.isoformat(), "tables": tables, "latest_close": closes,
            "stale": [t["table"] for t in tables if t["stale"]]}


def run(extract_dir: Path = config.EXTRACT_DIR, as_of: date | None = None) -> dict:
    con = build(":memory:", extract_dir, today=date(2026, 12, 22))
    counts = dict(con.execute(
        "SELECT 'fundamentals', count(*) FROM staging.fundamentals UNION ALL "
        "SELECT 'xbrl_facts', count(*) FROM raw.xbrl_facts UNION ALL "
        "SELECT 'price_rows', count(*) FROM raw.prices UNION ALL "
        "SELECT 'ratio_rows', count(*) FROM mart.ratios").fetchall())
    result = {
        "extract_retrieved": json.loads((extract_dir / "manifest.json").read_text())["files"][0]["retrieved_at"][:10],
        "companies": len(config.COMPANIES),
        "rows": counts,
        "ratio_reconciliation": reconcile(con, extract_dir),
        "ttm_ratio_reconciliation": reconcile_ttm(con, extract_dir),
        "percentile_reconciliation": reconcile_percentiles(con, extract_dir),
        "ttm": ttm_summary(con),
        "calendar_reconciliation": reconcile_calendar(con, extract_dir),
        "calendar": calendar_summary(con),
        "concept_coverage": coverage(con),
        "working_capital": working_capital_summary(con),
        "working_capital_reconciliation": reconcile_working_capital(con, extract_dir),
        "capital_allocation": capital_allocation_summary(con),
        "capital_allocation_reconciliation": reconcile_capital_allocation(con, extract_dir),
        "derivation_check": derivation_checks(extract_dir),
        "dcf": dcf_summary(con),
        "residual_income": residual_income_summary(con),
        "bridge": bridge_effect(con),
        "stock_based_compensation": sbc_effect(con),
        "market": market_coverage(con),
        "yearly_outcomes": yearly_outcomes_summary(con),
        "multiples_history": multiples_history_summary(con),
        "warranted_multiples": warranted_summary(con),
        "valuation_backtest": backtest.run(con, extract_dir),
        "dividends": dividends.summary(con),
        "screener_trace": screener_trace_summary(con, extract_dir),
        "library": library_summary(con, extract_dir),
        "assistant": asst.measure(con),
        "peers": pr.measure(con),
        "freshness": freshness(con, as_of or date.today()),
    }
    stats = extract_dir / "fetch_stats.json"
    if stats.exists():
        fetched = json.loads(stats.read_text())
        result["sec_fetch"] = fetched["sec"]
        if "yahoo" in fetched:
            result["price_fetch"] = fetched["yahoo"]
    con.close()
    result["speed"] = speed(extract_dir)
    return result


def run_local(db_path: Path = config.DB_PATH) -> dict:
    """Library, assistant and explainer measures on the local warehouse, which
    holds the filing text of every company in the universe."""
    import duckdb

    from . import learn
    with duckdb.connect(str(db_path), read_only=True) as con:
        passages = con.execute("SELECT count(*) FROM raw.filing_passages").fetchone()[0]
        bot = asst.Assistant(con)
        t = time.perf_counter()
        explained = learn.explain_all(con, bot)
        explain_s = round(time.perf_counter() - t, 1)
        return {"warehouse": str(Path(db_path).relative_to(config.ROOT)
                                 if Path(db_path).is_relative_to(config.ROOT) else db_path),
                "passages": passages,
                "library": srch.measure(con),
                "assistant": asst.measure(con),
                "explanations": {**explained, "seconds": explain_s},
                "freshness": freshness(con, date.today())}


def local_report(r: dict) -> str:
    lines = [library_report({"committed_extract": r["library"]}).replace(
        "(committed extract)", f"(local warehouse {r['warehouse']})"), asst.report(r["assistant"])]
    e = r["explanations"]
    lines.append(f"Explanations: {e['explanations']:,} ({e['lines_and_ratios']} lines and ratios x "
                 f"{e['companies']} companies); {e['passing_source_check']:,} pass the source check, "
                 f"{e['citing_the_printed_passage']:,} cite the filing passage printing the figure; "
                 f"median {e['median_ms']} ms, {e['seconds']} s in all")
    lines.append(freshness_report(r["freshness"]))
    return "\n".join(lines)


def ttm_report(t: dict) -> str:
    n, contiguous, revenue = t["windows"]
    a, g = t["latest_available"], t["growth"]
    return "\n".join([
        f"Quarters: {t['quarters']:,} company quarters; {t['derived_fourth_quarters']:,} fourth-quarter "
        f"figures derived as the year minus three quarters, {t['derived_from_year_to_date']:,} quarters "
        f"from two year-to-date figures; {contiguous:,} of {n:,} four-quarter windows contiguous, "
        f"{revenue:,} with TTM revenue",
        f"  latest fiscal year ends span {t['fiscal_year_ends']['span_days']} days "
        f"({t['fiscal_year_ends']['earliest']} to {t['fiscal_year_ends']['latest']}), "
        f"{t['fiscal_year_ends']['within_92_days_of_latest']} within 92 days of the latest; latest TTM "
        f"windows end {t['ttm_ends']['earliest']} to {t['ttm_ends']['latest']}, "
        f"{t['ttm_ends']['within_92_days_of_latest']} of {t['companies']} within 92 days of the latest",
        f"  TTM growth: {g['eight_contiguous']:,} eight-quarter windows contiguous; revenue growth at "
        f"{g['revenue_growth']:,} quarter ends ({g['companies_with_revenue_growth']} companies, from "
        f"{g['first_revenue_growth']}), operating income {g['operating_income_growth']:,}, net income "
        f"{g['net_income_growth']:,}; quarters from {t['first_quarter_end']}",
        "  latest TTM available: " + ", ".join(f"{k} {v}" for k, v in a.items())])


def freshness_report(f: dict) -> str:
    lines = [f"Freshness on {f['as_of']}:"]
    for t in f["tables"]:
        lines.append(f"  {t['table']}: {t['rows']:,} rows, {t['age_days']} days old "
                     f"(limit {t['max_age_days']}){' STALE' if t['stale'] else ''}")
    lines.append("  latest close: " + ", ".join(f"{k} {v}" for k, v in f["latest_close"].items()))
    return "\n".join(lines)


def report(r: dict) -> str:
    rec, cov, sp = r["ratio_reconciliation"], r["concept_coverage"], r["speed"]
    lines = [
        f"Extract retrieved {r['extract_retrieved']}, {r['companies']} companies, "
        f"{r['rows']['xbrl_facts']:,} annual XBRL facts, {r['rows']['price_rows']:,} price rows",
    ]
    if "sec_fetch" in r:
        f = r["sec_fetch"]
        lines.append(f"SEC fetch: {f['documents']} documents, {f['network_requests']} network requests "
                     f"in {f['seconds']} s, at most {f['max_requests_in_any_second']} in any one second")
    if "price_fetch" in r:
        f = r["price_fetch"]
        lines.append(f"Yahoo price fetch: {f['symbols']} symbols, {f['rows']:,} daily rows "
                     f"{f['first_date']} to {f['last_date']}; {f['from_cache']} from the cache, "
                     f"{f['network_requests']} network requests in {f['seconds']} s, at most "
                     f"{f['max_requests_in_any_second']} in any one second "
                     f"(limit {f['max_requests_per_second']})")
    lines += [
        "",
        f"Ratio reconciliation: {rec['matched']:,} of {rec['checked']:,} ratio values match an "
        f"independent Python recomputation ({rec['match_rate']:.2%}); "
        f"{rec['both_missing']:,} are missing in both",
        f"TTM ratio reconciliation: {r['ttm_ratio_reconciliation']['matched']:,} of "
        f"{r['ttm_ratio_reconciliation']['checked']:,} TTM ratio values match "
        f"({r['ttm_ratio_reconciliation']['match_rate']:.2%}); "
        f"{r['ttm_ratio_reconciliation']['both_missing']:,} are missing in both",
        ttm_report(r["ttm"]),
        *([calendar_report(r["calendar"], r["calendar_reconciliation"])]
          if "calendar" in r else []),
        *([percentile_report(r["percentile_reconciliation"])]
          if "percentile_reconciliation" in r else []),
        f"Concept coverage (latest fiscal year, {cov['companies']} companies): {cov['overall']:.1%} of "
        f"25 concepts ({cov['overall_reported_only']:.1%} without the {cov['derived_values']} derived "
        f"values); {cov['complete_companies']} companies have all 25",
        "By SIC division:",
    ]
    for d, v in cov["per_division"].items():
        lines.append(f"  {d} {v['name']}: {v['companies']} companies, {v['coverage']:.1%}")
    lines.append("Concepts most often missing:")
    for k, v in sorted(cov["per_concept"].items(), key=lambda kv: kv[1]["found"])[:8]:
        lines.append(f"  {k}: missing for {len(v['missing_in'])} companies")
    if cov.get("working_capital_lines"):
        lines.append("Working capital lines (not core; latest fiscal year): " + ", ".join(
            f"{k} {v['companies']} companies ({v['finance_division']} in finance)"
            for k, v in cov["working_capital_lines"].items()))
    if "working_capital" in r:
        lines.append(working_capital_report(r["working_capital"],
                                            r["working_capital_reconciliation"]))
    if cov.get("capital_allocation_lines"):
        lines.append("Capital allocation lines (not core; latest fiscal year): " + ", ".join(
            f"{k} {v['companies']} companies" for k, v in cov["capital_allocation_lines"].items()))
    if "capital_allocation" in r:
        lines.append(capital_allocation_report(r["capital_allocation"],
                                               r["capital_allocation_reconciliation"]))
    lines.append("Derivations against the reported figure where both exist (within 1%):")
    for k, v in r["derivation_check"].items():
        lines.append(f"  {k}: {v['within_1pct']} of {v['company_years']} company-years "
                     f"({v['companies']} companies)")
    lines += [
        f"Warehouse build from extract: median {sp['warehouse_build']['p50_ms']} ms "
        f"(n={sp['warehouse_build']['n']})",
        f"Company view queries: median {sp['company_view_queries']['p50_ms']} ms, "
        f"p95 {sp['company_view_queries']['p95_ms']} ms (n={sp['company_view_queries']['n']})",
        f"Screener refresh on {sp['screener_refresh']['universe']} companies: median "
        f"{sp['screener_refresh']['p50_ms']} ms, p95 {sp['screener_refresh']['p95_ms']} ms "
        f"(n={sp['screener_refresh']['n']})",
    ]
    for name, n in sp["screener_refresh"]["result_sizes"].items():
        lines.append(f"  {name}: {n} companies")
    if "screener_trace" in r:
        lines.append(screener_trace_report(r["screener_trace"]))
    d = r["dcf"]
    lines += [
        f"DCF with every default from the filings: {d['complete_defaults']} of {d['companies']} "
        f"companies ({d['financial_among_complete']} of them financial); grid centre equals the "
        f"base case for {d['grid_centre_equals_base']} of {d['complete_defaults']}",
        "  missing for the others: " + ", ".join(f"{k} {v}" for k, v in d["missing"].items()),
        f"  scenarios from the company's own years for {d['scenarios']['available']} of "
        f"{d['complete_defaults']}; tornado centre equals the base case for "
        f"{d['tornado_centre_equals_base']}; largest swing: "
        + ", ".join(f"{k} {v}" for k, v in d["tornado_top_assumption"].items()),
        f"  waterfall with all 11 sliders and both switches moved (8,192 DCFs): median "
        f"{d['attribution_all_moved']['p50_ms']} ms (n={d['attribution_all_moved']['n']}), parts "
        f"sum to the change within {d['attribution_all_moved']['max_sum_error']:.1e}",
        f"  one slider move (DCF, grid, scenarios, tornado, peer multiples): median {d['slider_recompute']['p50_ms']} ms, "
        f"p95 {d['slider_recompute']['p95_ms']} ms (n={d['slider_recompute']['n']})",
    ]
    if "reverse_dcf" in d:
        lines.append(reverse_dcf_report(d["reverse_dcf"]))
    for t, v in d["priced"].items():
        lines.append(f"  {t}: default DCF ${v['dcf_per_share']:,.2f} against close ${v['close']:,.2f} "
                     f"on {v['close_date']} ({v['gap']:+.1%}), terminal value {v['terminal_share']:.0%} of EV")
    if "bridge" in r:
        lines.append(bridge_report(r["bridge"]))
    if "stock_based_compensation" in r:
        lines.append(sbc_report(r["stock_based_compensation"]))
    ri = r["residual_income"]
    lines.append(f"Residual income value from the defaults: {ri['valued']} of {ri['finance_filers']} "
                 f"finance filers (SIC 60 to 67); grid centre equals the base case for "
                 f"{ri['grid_centre_equals_base']} of {ri['valued']}; value below the close for "
                 f"{ri['value_below_close']}")
    for t, why in ri["not_valued"].items():
        lines.append(f"  {t} not available: " + "; ".join(why))
    for t, v in ri["values"].items():
        lines.append(f"  {t}: ${v['per_share']:,.2f} a share, implied P/B {v['implied_pb']:.2f}x"
                     + (f" against close ${v['close']:,.2f} (P/B {v['market_pb']:.2f}x)"
                        if "close" in v else ""))
    lines.append(market_report(r["market"]))
    lines.append(yearly_outcomes_report(r["yearly_outcomes"]))
    if "multiples_history" in r:
        lines.append(multiples_history_report(r["multiples_history"]))
    if "warranted_multiples" in r:
        lines.append(warranted_report(r["warranted_multiples"]))
    lines.append(backtest.report(r["valuation_backtest"]))
    if "dividends" in r:
        lines.append(dividends.report(r["dividends"]))
    lines.append(library_report(r["library"]))
    lines.append(asst.report(r["assistant"]))
    lines.append(pr.report(r["peers"]))
    lines.append(freshness_report(r["freshness"]))
    if "run" in r:
        lines.append("Run: " + runinfo.describe(r["run"]))
    return "\n".join(lines)


def library_report(lb: dict) -> str:
    c = lb["committed_extract"]
    lines = [f"Filing library (committed extract): {c['passages']:,} passages from {c['documents']} "
             f"filings of {c['companies']} companies; TF-IDF index built in {c['index_build_s']} s"]
    rv = c["retrieval"]
    for mode in ("unfiltered", "company_filter"):
        m = rv[mode]
        lines.append(f"  {mode}: hit@1 {m['hit_at_1']:.1%}, hit@5 {m['hit_at_5']:.1%}, "
                     f"MRR@10 {m['mrr_at_10']:.3f} on {rv['queries']} hand-labelled queries")
    lat = c["latency"]
    lines.append(f"  search latency: median {lat['median_ms']} ms, p95 {lat['p95_ms']} ms "
                 f"(n={lat['searches']})")
    if "universe" in lb:
        u = lb["universe"]
        lines.append(f"Filing library (all fetched): {u['documents']} filings of {u['companies']} "
                     f"companies, {u['passages']:,} passages")
        for form, v in u["section_split"].items():
            found = ", ".join(f"{k} {n}" for k, n in v["found"].items())
            lines.append(f"  {form} sections found in {v['documents']} filings: {found}; "
                         f"no item headings: {', '.join(v['no_item_headings']) or 'none'}")
    return "\n".join(lines)


def coverage_markdown(r: dict) -> str:
    """Per-company table of the concepts not found, for results/coverage.md."""
    cov = r["concept_coverage"]
    names = {m.ticker: m.name for m in read_universe(config.UNIVERSE_FILE)}
    out = [
        "# Concept coverage per company",
        "",
        f"Generated by `python -m equity_desk.bench` on the extract retrieved {r['extract_retrieved']}. "
        f"Latest fiscal year of each company, {cov['concepts']} core concepts. \"Derived\" lists "
        "concepts computed by a stated rule (src/equity_desk/concepts.py) because the company does "
        "not tag them. A missing concept is shown as not available in the app; it is never estimated. "
        "\"Bank lines\" lists the bank lines that are not core (net interest income, provision for "
        "credit losses, loans) and \"Bridge lines\" the lines of the enterprise value to equity "
        "bridge (short-term investments, operating lease liability and cost, preferred stock, "
        "minority interests) where the company reports them, and \"Working capital\" the "
        "receivables, inventory and payables the cash conversion cycle reads, and \"Capital "
        "allocation\" the acquisitions, net debt issued, shares issued and change in cash lines "
        "the capital allocation split reads; none counts in Found.",
        "",
        f"Overall: {cov['overall']:.1%} ({cov['overall_reported_only']:.1%} without derived values).",
        "",
        "| Ticker | Company | SIC division | FY | Found | Derived | Missing | Bank lines | Bridge lines "
        "| Working capital | Capital allocation |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t, v in cov["per_company"].items():
        out.append(f"| {t} | {names.get(t, '')} | {v['division']} | {v['fiscal_year']} | "
                   f"{v['found']}/{v['of']} | {', '.join(v['derived']) or '-'} | "
                   f"{', '.join(v['missing']) or '-'} | {', '.join(v['bank_lines']) or '-'} | "
                   f"{', '.join(v['bridge_lines']) or '-'} | "
                   f"{', '.join(v.get('working_capital_lines', [])) or '-'} | "
                   f"{', '.join(v.get('capital_allocation_lines', [])) or '-'} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Benchmark equity-desk on the committed extract")
    ap.add_argument("--out", type=Path, help="default results/benchmark.json "
                    "(results/benchmark_local.json with --local)")
    ap.add_argument("--coverage-out", type=Path, default=config.ROOT / "results" / "coverage.md")
    ap.add_argument("--local", action="store_true",
                    help="measure the library, assistant and explainer on the local warehouse")
    ap.add_argument("--db", type=Path, default=config.DB_PATH)
    ap.add_argument("--simulation", type=Path, metavar="OUT",
                    help="only time the Monte Carlo for every company with a full default DCF "
                         "and write it here (results/simulation.json)")
    args = ap.parse_args(argv)
    raw_args = list(sys.argv[1:] if argv is None else argv)
    command = " ".join(["python -m equity_desk.bench", *raw_args])
    started = runinfo.record(command)
    if args.simulation:
        con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22))
        r = {"run": started, **simulation_summary(con)}
        con.close()
        args.simulation.parent.mkdir(parents=True, exist_ok=True)
        args.simulation.write_text(json.dumps(r, indent=2, default=str) + "\n")
        print(simulation_report(r))
        print("Run: " + runinfo.describe(started))
        return
    if args.local:
        out = args.out or config.ROOT / "results" / "benchmark_local.json"
        r = {"run": started, **run_local(args.db)}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(r, indent=2, default=str) + "\n")
        print(local_report(r))
        print("Run: " + runinfo.describe(started))
        return
    out = args.out or config.ROOT / "results" / "benchmark.json"
    r = {"run": started, **run()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, indent=2, default=str) + "\n")
    args.coverage_out.write_text(coverage_markdown(r))
    print(report(r))
    if r["ratio_reconciliation"]["mismatches"] or r["ttm_ratio_reconciliation"]["mismatches"]:
        raise SystemExit("ratio reconciliation found mismatches")
    if r["screener_trace"]["failures"]:
        raise SystemExit("the Screener and Compare trace found a figure without its source")
    if r["percentile_reconciliation"]["mismatch_count"]:
        raise SystemExit("percentile reconciliation found mismatches")


if __name__ == "__main__":
    main()
