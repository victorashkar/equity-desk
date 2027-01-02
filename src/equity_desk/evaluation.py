"""Evaluation suite: automated financial checks against the raw XBRL facts,
and a question set for the cited assistant, with frozen scores.

Part 1, financial checks. Each check reads the committed raw files
(data/extract/sec/companyfacts_*.json, the 10-Q XBRL instance rows
sec/xbrl10q_*.json, the 10-K extension rows sec/xbrl10k_*.json, prices/*.csv, treasury/*.csv) directly, not the warehouse
tables, and compares them with what the warehouse holds.

  fact       Every stored value (staging.fundamentals) is found in the raw
             company facts: same tag, period, accession and value, in a 10-K;
             a flow covers 350 to 380 days; the fiscal year label follows the
             period end; no later 10-K reports the same tag and period; no tag
             higher in the dictionary's priority order reports the same
             period. A derived value is recomputed from the raw inputs of the
             same period, and none of the concept's own tags may report it.
  provision  The provision for credit losses of every company and fiscal
             year, rebuilt from the raw rows by its rule written out again
             here: the newest full-year 10-K row of the total tag, else the
             sum of the newest rows of the parts (loans, lending commitments,
             securities, other; first tag of each kind), not available when a
             kind the company reports in another year is missing; one part
             alone is stored as reported, two or more as derived. Value, tag,
             derived flag and accession must match, missing must be missing in
             both, and a part read from a 10-K's extension tags must come from
             the latest 10-K of the submissions list (the file's URL naming
             that 10-K's primary document) or from an earlier 10-K filed
             before it that is the newest file for some year, its URL in its
             own accession's folder; every row names the file's accession.
  table      Every average interest-earning assets figure read from a bank's
             average balance table (average_balances.py), traced to its
             passage in the committed library (data/library): the latest
             10-K's accession, the passage id, the printed line in the
             passage, the cell at the stored column read again, the unit
             and the year header (a figure read from Exhibit 13, as for Wells
             Fargo and BNY, must come from that 10-K's exhibit file, which
             names the exhibit); the loans read from an Exhibit 13 balance
             sheet the same way; and every finance filer's 10-K listed as
             not found still gives nothing when the rule is run again on the
             10-K and its exhibit. Net interest margin and Wells Fargo's
             provision to average loans in the ratio family use these traced
             figures only.
  ratio      Every ratio row (mart.ratios), including the ones that are
             missing, is recomputed in Python from the values found in the
             raw facts (bench.python_ratios). Within 0.0001, or $1 for free
             cash flow; missing must be missing in both.
  capital_allocation
             Every bar of mart.capital_allocation (capex, acquisitions,
             dividends, buybacks, debt repaid net, change in cash and the
             residual), missing ones included, and every dividend, buyback,
             issuance and shareholder yield, recomputed by
             bench.python_capital_allocation from the values traced to the
             raw 10-K rows (net debt issued recomputed from the raw debt
             lines by its rule) and the fiscal year ends of the stored facts;
             the market value at the nearest month end is
             mart.multiples_history's, which that family recomputes from raw.
  economic_profit
             Every row of mart.economic_profit: NOPAT, average invested
             capital and ROIC from the values traced to the raw 10-K rows;
             the 10-year yield and its date, beta (60 monthly returns on
             SPY), close and its date, market value, cost of debt, tax rate,
             debt weight and WACC from the raw Treasury, price, split and
             cover-page files cut at the fiscal year end (nothing dated
             after it), by the DCF's default rules written again here; and
             economic profit = (ROIC - WACC) x average invested capital.
  identity   Accounting identities on the values one 10-K reports for one
             period, only where every line is tagged (never on derived values):
               assets = liabilities and equity                 (exact to $1)
               liabilities and equity = liabilities + total equity
                   (+ noncontrolling interests, + redeemable equity of the
                   parent and of noncontrolling interests)          (to $1m)
               gross profit = revenue - cost of revenue         (to $1m)
               current assets <= total assets, current liabilities <= total
               liabilities, cash <= current assets
             $1m is one unit of rounding in a filing shown in millions.
  valuation  For every company, the DCF's starting figures (revenue, debt,
             cash, cover-page shares), the 10-year Treasury yield and the four
             default assumptions recomputed from the raw facts by the rules in
             valuation.py, and the beta from the raw price files; the rate the
             DCF discounts with traced to its row (file and line) in the raw
             Treasury CSV, with its date, and the stale flag recomputed from
             that date and the latest close in the raw price files; for the
             priced companies, the close, the split factors, market value,
             enterprise value, P/E, EV/EBIT and FCF yield of the valuation
             snapshot recomputed from the raw price file, the raw split file
             (a cover-page count or EPS filed before a split is put on the
             closes' basis) and the raw facts.
  quarter    Every quarter of the calendar ends on a date a raw 10-Q period or
             10-K year ends, and every stored quarterly value
             (staging.quarterly_fundamentals) is rebuilt from the raw 10-Q and
             10-K rows: a reported quarter from the latest 10-Q's three-month
             figure (same accession and value), a quarter derived from two
             year-to-date figures and a fourth quarter (the 10-K year minus
             the three quarters, each rebuilt the same way) recomputed, with
             every input's accession in the formula; no tag higher in the
             priority order gives the quarter. Balance sheet lines as the
             latest raw row at the quarter end. Every value names the file it
             came from: the 10-Q's XBRL instance URL when its accession is one
             the fallback read, else the company facts URL. Each fallback file
             is checked against the submissions list: a 10-Q with the same
             filing and report date, filed after the latest filing in the
             company facts, its URL the _htm.xml instance in that accession's
             EDGAR folder, and every row carrying that accession.
  ttm_ratio  Every row of mart.ratios_ttm, missing ones included, recomputed
             in Python (bench.python_ttm_ratios, its own four-quarter window
             and contiguity rule) from the quarterly values rebuilt from raw;
             the valuation family adds the snapshot's TTM P/E, EV/EBIT, FCF
             yield and enterprise value.
  ttm_growth Every row of mart.ttm_growth, missing values included: whether
             the eight quarters are contiguous, the three year-earlier TTM
             figures, the three growths and the two margins, recomputed by
             bench.python_ttm_growth from the quarterly values rebuilt from raw.
  calendar   Every column of mart.fundamentals_calendar (the closing quarter
             within 46 days of 31 December, the fiscal quarters used, the
             window's start and length, contiguity and the refusal reason,
             each flow) and every row of mart.ratios_calendar, missing ones
             included, recomputed by bench.python_calendar (the 46-day rule
             and contiguity written again) from the quarterly values the
             quarter family rebuilt from the raw 10-Q and 10-K rows, on the
             quarter calendar whose every end the quarter family found in
             the raw facts.
  price      Every stored Yahoo row of the 100 companies, SPY and QQQ
             (raw.prices) against the raw price file the manifest names:
             same date, open, high, low, close, split-adjusted close and
             volume, the manifest's URL and retrieval time, nothing extra
             or missing; each series' last stored date against the end date
             the manifest records ("until", where the ten-year fetch held the
             end of the five-year file it replaced); every stored split event
             against the raw split file. (The raw files are the CSVs fetch.py writes from each
             Yahoo response; tests/test_fetch_prices.py compares them with
             the cached responses where data/raw is present.)
  multiples_history
             Every row of mart.multiples_history (each company's P/E,
             EV/EBIT and EV/revenue at every month end), missing ones
             included, recomputed by multiples_history.recompute: the month
             ends and closes from the raw price file, the facts cut to those
             filed by the month end and normalised again, the four-quarter
             sums, contiguity and basis, the cover-page count filed by then
             from the raw company facts (or a multi-class company's classes
             summed from its instance rows), the split factor from the raw split
             file, the bridge and the three multiples written again in Python.
             Four checks a row: the inputs (month end, close, basis, period
             end, the figures, debt, cash, other claims, shares, split
             factor, market cap and enterprise value) and each multiple.
  warranted  Every row of mart.warranted_multiples and mart.warranted_fits
             recomputed from the raw 10-K and 10-Q facts and the raw price,
             dividend and split files: each multiple, ROIC, revenue growth
             and payout, the eight-IQR fences, who is left out with the
             reason, n, R-squared, the coefficients and standard errors of
             every regression by normal equations in plain Python
             (bench.ols), and each fitted multiple, residual and value per
             share.
  cover_classes
             Every cover-page count of the companies with more than one
             class of common stock (share_classes.py), traced to the rows of
             each filing's own XBRL instance in the extract
             (sec/coverclasses_<ticker>.json): every class row of
             raw.cover_shares has the same accession, member, context, date,
             shares and instance URL (in that accession's EDGAR folder) as a
             row of the file; every factor is written again from the
             company's stated rule here (1 for equal rights, the charter
             ratio, the filing's own conversion rate fact at the latest date
             on or before the cover date, 0 for an excluded class); every
             summed count of stg_cover_shares equals the sum of shares x
             factor over that filing's rows, rounded to a share, and every
             filing whose classes all have a factor has one; the latest
             count in raw.shares_outstanding is the latest of these sums.
  segments   Revenue by business segment, product and geography
             (segments.py), rebuilt from each 10-K's facts, presentation
             role trees and labels in the extract (sec/segments_<ticker>.json,
             trimmed from the filings' own XBRL instances and linkbases):
             every instance and linkbase URL in its accession's EDGAR folder;
             every row of raw.segment_facts traced to its fact (accession,
             context, tag, member, axis, kind, period, value, fiscal year,
             URL) and its counted flag from the breakdown rules written
             out again here (the role with the most members that have a
             fact for the filing's year, the first revenue tag in priority
             order, the reconciling items listed in that role); every part
             of stg_segment_revenue from the latest 10-K giving its axis and
             year, its share of the revenue traced to the raw 10-K row and
             its growth on the same member a year earlier (same 10-K where
             it prints that year), a part known by its label; every row of
             mart.segment_revenue: the
             segment, elimination and corporate sums, the revenue, the gap
             and the reason by the half-percent rule. Segment profit the
             same way: the profit facts of each instance with the choice of
             measure, table, subtotals and reconciling items worked again
             (raw_profit_rows), then every line of mart.segment_profit: its
             value, accession and kind, the revenue of the same member in
             the same 10-K, the margin, both shares, the sums, the
             consolidated figure (the 10-K's own, else the raw company
             facts), the gap, the company margin and the reason.
  currency   How much of each country's change in revenue is the exchange
             rate (exchange_rates.py): every row of raw.exchange_rates
             against its line of the Treasury file (fx/rates_of_exchange.csv);
             then, for every geography part of every year, the currency from
             the written map read again here, the year's quarter ends from
             the 10-Q periods in the raw facts (else worked back from the
             year end), the rate in force on each from the raw rows, the
             weighted average, the prior year of the same country from the
             segments file, both effects with exact fractions, or the reason
             there is none, against mart.currency_effects and
             mart.fiscal_year_rates, and the two effects summing to the
             change within $1.
  macro      The rates, growth, inflation and exchange rates of the G10
             currencies (macro.py): every value and vintage of
             raw.macro_observations against its line of the FRED and OECD
             files; then every row of mart.macro_monthly by replaying each
             month end as a day: the newest period whose value the files say
             was known, the value in force that day (turned over, or divided
             by the base value known the same day), its period, age, known
             date, how that is dated and its series, or a reason where there
             is none; and the H.10 rate against Treasury's at every quarter end.
  crypto     Every stored Binance close of the two crypto pairs against its
             file and, with a CoinGecko store, every row of mart.crypto_daily,
             crypto_supply and crypto_alignment worked out again from the raw
             answers (crypto_trace.py). CoinGecko's terms keep its figures
             out of the repository, so the frozen counts are without a store;
             --crypto runs the two crypto families on this machine's own.
  crypto_view
             Every figure the Crypto tab prints and every point it draws
             against the same files, or its empty state without a store.
  revision   Every row of mart.revisions (each reported figure's first and
             latest value) is rebuilt from the raw facts of its tag and fiscal
             year (10-K rows, full-year flows, balance-sheet dates that end a
             fiscal year): first value, accession and filing date from the
             earliest filing, latest value and accession from the newest, the
             number of 10-Ks, change and percent change, and the kind
             (unchanged, stock split, other) with the split ratio, recomputed
             by the mart's rules from the raw split files of the price
             responses (prices/*_splits.json).
  screen     The Screener's 'Test this screen' again, apart from its SQL and
             screen_backtest.py: the multiples recomputed from the raw
             company facts and prices (as in multiples_history), every
             company's rank and third at every month end or its place among
             the companies left out, every holding return from the raw closes
             and dividends, and, for three multiples and three frequencies,
             the four groups played in dollars month by month, with the gap,
             its t-statistic at the cost and at twice the cost, turnover,
             drawdown and the yearly gap.
  company_view
             Every figure the Company view prints for each of the 100
             companies, read back from the rendered page and its chart
             traces and matched to its source at the rounding of its format
             (view_trace.py): statements, ratios, TTM column, percentile
             strips, valuation snapshot, DCF card (or residual income card),
             scenarios and tornado, football field, 3D view, projection, the rule test and
             valuation history. One check a printed figure; its count is
             frozen as company_view_figures.
  screener_view
             Every figure of the Screener's table, its scatter and the Compare
             tab (screener_trace.py), on the latest fiscal year, the TTM and
             the calendar year: every cell, hover and drawn point against its
             mart row or raw 10-K value, the companies that pass and their
             order, medians, axis cuts and best and worst marks worked out
             again, and every 'not available' under its missing input. Its
             count is frozen as screener_view_figures.

Part 2, questions. data/eval_questions.json holds questions generated from
templates over the committed extract (python -m equity_desk.evaluation
--generate); the 40 hand-written questions of data/assistant_questions.json
are added at run time. Every question has a label (figure, refuse, not_found;
answerable or not), and a figure question carries the expected value, worked
out from the raw fact (not from the assistant), and its source (tag and
accession, or ratio formula). The assistant answers each one without a model
(extractive mode, the mode CI can run) and assistant.grade() scores it.

Scores, frozen in results/eval_scores.json:
  faithfulness           answered questions whose answer passes the source
                         check (every sentence cited, every number and quote
                         in a cited source)
  answer_accuracy        answerable questions answered with the labelled
                         figure (or passage)
  refusal_accuracy       guidance, forecast and advice questions refused
  unanswerable_accuracy  questions the stored data cannot answer that get
                         "Not in the stored data."
  check_pass_rate        financial checks passed, overall and per family
`--check` reruns everything and exits non-zero if any score, or the number of
checks, questions or Company view figures, is below the frozen value.

Run:  python -m equity_desk.evaluation            print the scores
      python -m equity_desk.evaluation --check    compare with results/eval_scores.json
      python -m equity_desk.evaluation --freeze   write results/eval_scores.json
      python -m equity_desk.evaluation --generate rewrite data/eval_questions.json
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import assistant as asst
from . import config
from . import multiples_history as mh
from . import share_classes
from .bench import (PCT_TOL, TTM_USD, USD_TOL, add_average_balances, add_printed_loans,
                    DUPONT_PARTS, PIOTROSKI, QUALITY_FIGURES, calendar_comparisons, cover_counts,
                    WARRANTED_INPUTS, WORKING_CAPITAL_DAYS, WORKING_CAPITAL_FIGURES,
                    CAPITAL_ALLOCATION_BARS, CAPITAL_ALLOCATION_YIELDS, python_capital_allocation,
                    python_calendar, python_dupont, python_quality, python_warranted,
                    python_working_capital,
                    python_ratios, python_ttm_growth, python_ttm_ratios, shown_calendar_year)
from .concepts import (BRIDGE_CONCEPTS, CAPITAL_ALLOCATION_CONCEPTS, CONCEPTS, DCF_CONCEPTS, QUALITY_CONCEPTS, WORKING_CAPITAL_CONCEPTS, CONCEPTS_BY_KEY, CORE_CONCEPTS, PROVISION_PARTS,
                       TEMPORARY_EQUITY, TOTAL_EQUITY_WITH_NCI, TOTAL_PROVISION)
from .fetch import ANNUAL_FORMS, EARLIEST_QUARTER_END, QUARTERLY_FORMS, SEC_FACTS
from .valuation import DEBT_SPREAD, HISTORY_YEARS, SPECS_BY_KEY, STALE_RATE_BUSINESS_DAYS, STATUTORY_TAX
from .xbrl_instance import extension_years

QUESTIONS_FILE = config.DATA_DIR / "eval_questions.json"
SCORES_FILE = config.ROOT / "results" / "eval_scores.json"
EVAL_TODAY = date(2026, 12, 22)        # retrieval date of the committed extract

EXACT_TOL = 1.0          # dollars: two tags for the same line must agree exactly
ROUNDING_TOL = 1e6       # dollars: one unit of rounding in a filing shown in millions
REL_TOL = 1e-9           # snapshot multiples recomputed from the same inputs
MIN_YEAR_DAYS, MAX_YEAR_DAYS = 350, 380


# ============================================================ raw facts
class RawFacts:
    """One company's raw annual-report facts, by tag and unit."""

    def __init__(self, company_facts: dict, instances: list[dict] = (),
                 extensions: list[dict] = ()) -> None:
        self.cik = int(company_facts.get("cik", 0))
        self.facts_url = SEC_FACTS.format(cik=self.cik)
        gaap = company_facts.get("facts", {}).get("us-gaap", {})
        # The latest filing the company facts hold, before any 10-Q instance
        # rows are added (the fallback reads only 10-Qs filed after it).
        self.facts_last_filed = max((r["filed"] for b in gaap.values()
                                     for rows in b.get("units", {}).values() for r in rows),
                                    default="")
        # Rows read from 10-Q XBRL instances join the company facts rows under
        # the same tag and unit; each instance's URL is kept by accession.
        self.instances = {i["accession"]: i for i in instances}
        if instances:
            gaap = {t: {"units": {u: list(rows) for u, rows in b.get("units", {}).items()}}
                    for t, b in gaap.items()}
            for inst in instances:
                for tag, units in inst["facts"].items():
                    for unit, rows in units.items():
                        gaap.setdefault(tag, {"units": {}})["units"].setdefault(unit, []).extend(rows)
        # Extension rows read from a 10-K's inline XBRL keep their prefixed
        # tag, which no company facts tag shares.
        self.extensions = list(extensions)
        if extensions:
            gaap = {t: {"units": {u: list(rows) for u, rows in b.get("units", {}).items()}}
                    for t, b in gaap.items()}
            for ext in extensions:
                for tag, units in ext["facts"].items():
                    for unit, rows in units.items():
                        gaap.setdefault(tag, {"units": {}})["units"].setdefault(unit, []).extend(rows)
        self.gaap = gaap
        dei = company_facts.get("facts", {}).get("dei", {})
        self.cover_shares = dei.get("EntityCommonStockSharesOutstanding", {}) \
            .get("units", {}).get("shares", [])

    def full_year_rows(self, tag: str, unit: str = "USD") -> list[dict]:
        """Annual-report rows of a flow that cover 350 to 380 days."""
        return [r for r in self.rows(tag, unit) if r.get("start") and MIN_YEAR_DAYS
                <= (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days <= MAX_YEAR_DAYS]

    def tagged(self, tags, unit: str = "USD", duration: bool = True) -> frozenset:
        """The tags with at least one annual-report row (a full year for a flow)."""
        return frozenset(t for t in tags
                         if (self.full_year_rows(t, unit) if duration else self.rows(t, unit)))

    def source_url(self, accession: str) -> str:
        """The file a quarterly value of this filing must name."""
        inst = self.instances.get(accession)
        return inst["source_url"] if inst else self.facts_url

    def rows(self, tag: str, unit: str = "USD") -> list[dict]:
        body = self.gaap.get(tag)
        if not body:
            return []
        return [r for r in body.get("units", {}).get(unit, []) if r.get("form") in ANNUAL_FORMS]

    def all_rows(self, tag: str, unit: str, forms) -> list[dict]:
        body = self.gaap.get(tag)
        if not body:
            return []
        return [r for r in body.get("units", {}).get(unit, []) if r.get("form") in forms]

    def newest(self, tag: str, unit: str, forms, end: str, start: str | None) -> dict | None:
        """The latest-filed row of these forms for exactly this period."""
        rows = [r for r in self.all_rows(tag, unit, forms)
                if r["end"] == end and r.get("start") == start]
        return max(rows, key=lambda r: (r["filed"], r["accn"])) if rows else None

    def period(self, tag: str, end: str, start: str | None, unit: str = "USD",
               accession: str | None = None) -> list[dict]:
        return [r for r in self.rows(tag, unit) if r["end"] == end and r.get("start") == start
                and (accession is None or r["accn"] == accession)]

    def latest(self, tag: str, end: str, start: str | None, unit: str = "USD",
               accession: str | None = None) -> float | None:
        rows = self.period(tag, end, start, unit, accession)
        if not rows:
            return None
        return float(max(rows, key=lambda r: (r["filed"], r["accn"]))["val"])


def finance_filers(extract_dir: Path = config.EXTRACT_DIR) -> set[str]:
    """Companies whose submissions give a SIC code from 6000 to 6799 (finance,
    insurance and real estate): the ones the two bank ratios are computed for."""
    out = set()
    for t in config.COMPANIES:
        sic = json.loads((extract_dir / "sec" / f"submissions_{t}.json").read_text()).get("sic")
        if sic and 6000 <= int(sic) <= 6799:
            out.add(t)
    return out


def raw_class_sums(ticker: str, doc: dict) -> dict[str, dict]:
    """{accession: row} of a multi-class company's cover-page counts, summed
    again here from its instance rows by the stated rule (share_classes.RULES:
    the factors, written out again): a dei-shaped row with the classes and
    their factors, or None for a filing with a class that has no factor."""
    from .share_classes import RULES
    rule = RULES[ticker]
    out: dict[str, dict] = {}
    for f in doc["filings"]:
        if not f["classes"]:
            continue
        total, parts = 0.0, []
        for c in f["classes"]:
            want = rule.factors.get(c["share_class"], rule.default)
            if want == "tagged":
                rates = [r for r in f["rates"] if r["share_class"] == c["share_class"]
                         and r["date"] <= c["as_of"]]
                rate = max(rates, key=lambda r: r["date"]) if rates else None
                factor = rate["rate"] if rate else None
                parts.append((c, factor, rate))
            else:
                factor = 0.0 if want == "excluded" else (None if want is None else float(want))
                parts.append((c, factor, None))
            if factor is None:
                total = None
            elif total is not None:
                total += c["shares"] * factor
        out[f["accession"]] = None if total is None else {
            "end": max(c["as_of"] for c in f["classes"]), "val": round(total),
            "accn": f["accession"], "form": f["form"], "filed": f["filed"],
            "src": f["source_url"], "parts": parts}
    return out


def raw_class_docs(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, dict]:
    from .share_classes import FILE_PREFIX
    return {p.stem.removeprefix(FILE_PREFIX): json.loads(p.read_text())
            for p in sorted((extract_dir / "sec").glob(f"{FILE_PREFIX}*.json"))}


def load_raw(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, RawFacts]:
    sec = extract_dir / "sec"
    docs = raw_class_docs(extract_dir)
    raw = {t: RawFacts(json.loads((sec / f"companyfacts_{t}.json").read_text()),
                        [json.loads(p.read_text()) for p in sorted(sec.glob(f"xbrl10q_{t}_*.json"))],
                        [json.loads(p.read_text()) for p in sorted(sec.glob(f"xbrl10k_{t}_*.json"))])
           for t in config.COMPANIES}
    # A multi-class company's counts, summed from its instance rows, join the
    # company facts' own cover-page counts (none, for these companies).
    for t, doc in docs.items():
        if t in raw:
            held = {r["accn"] for r in raw[t].cover_shares}
            raw[t].cover_shares = list(raw[t].cover_shares) + [
                r for a, r in raw_class_sums(t, doc).items() if r is not None and a not in held]
    return raw


def fy_label(end: str) -> int:
    d = date.fromisoformat(end)
    return d.year - 1 if d.month == 1 and d.day <= 7 else d.year


@dataclass
class Family:
    """One family of checks, counted overall and per group (the detail named
    by group_key: the concept, ratio, identity or valuation input)."""
    name: str
    group_key: str
    checked: int = 0
    passed: int = 0
    groups: dict[str, list[int]] = field(default_factory=dict)   # group -> [checked, passed]
    failures: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)                    # further counts to report

    def add(self, ok: bool, **detail) -> None:
        self.checked += 1
        g = self.groups.setdefault(str(detail.get(self.group_key)), [0, 0])
        g[0] += 1
        if ok:
            self.passed += 1
            g[1] += 1
        else:
            self.failures.append(detail)

    def summary(self, max_failures: int = 60) -> dict:
        return {"checked": self.checked, "passed": self.passed,
                "pass_rate": self.passed / self.checked if self.checked else None,
                "by_" + self.group_key: {k: {"checked": c, "passed": p}
                                         for k, (c, p) in sorted(self.groups.items())},
                **self.extra, "failures": self.failures[:max_failures]}


def _facts(con) -> list[dict]:
    cur = con.execute("SELECT ticker, concept, tag, fiscal_year, period_start, period_end, value, "
                      "unit, accession, form, filed, derived FROM staging.fundamentals "
                      "ORDER BY ticker, concept, fiscal_year")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ============================================================ fact checks
def fact_problem(f: dict, raw: RawFacts) -> str | None:
    """Why the stored fact does not trace to the raw facts, or None if it does."""
    c = CONCEPTS_BY_KEY[f["concept"]]
    start = f["period_start"] if c.kind == "duration" else None
    if f["form"] not in ANNUAL_FORMS:
        return f"form {f['form']} is not an annual report"
    if fy_label(f["period_end"]) != f["fiscal_year"]:
        return f"period ending {f['period_end']} is not fiscal {f['fiscal_year']}"
    if c.kind == "duration":
        if not start:
            return "flow without a start date"
        days = (date.fromisoformat(f["period_end"]) - date.fromisoformat(start)).days
        if not MIN_YEAR_DAYS <= days <= MAX_YEAR_DAYS:
            return f"flow covers {days} days, not a full year"
    own = [t for t in c.tags if raw.period(t, f["period_end"], start, c.unit)]
    if f["derived"]:
        if own:
            return f"derived although {own[0]} reports this period"
        lookup = lambda tag: raw.latest(tag, f["period_end"], start, c.unit)   # noqa: E731
        got = c.derivation.compute(lookup, raw.tagged(c.derivation.inputs, c.unit,
                                                      c.kind == "duration"))
        if got is None:
            return "derivation inputs not all in the raw facts for this period"
        if abs(got[0] - f["value"]) > EXACT_TOL:
            return f"derived value {got[0]:,.0f} recomputed from raw, stored {f['value']:,.0f}"
        return None
    allowed = c.tags + (c.derivation.inputs if c.derivation else ())
    if f["tag"] not in allowed:
        return f"tag {f['tag']} is not in the dictionary for {c.key}"
    rows = raw.period(f["tag"], f["period_end"], start, c.unit)
    mine = [r for r in rows if r["accn"] == f["accession"]]
    if not mine:
        return f"no raw {f['tag']} fact for this period in {f['accession']}"
    if not any(float(r["val"]) == f["value"] for r in mine):
        return f"raw value {mine[0]['val']:,} differs from stored {f['value']:,.0f}"
    newest = max(rows, key=lambda r: (r["filed"], r["accn"]))
    if (newest["filed"], newest["accn"]) > (f["filed"], f["accession"]):
        return f"a later 10-K ({newest['accn']}) reports this period"
    higher = c.tags[:c.tags.index(f["tag"])] if f["tag"] in c.tags else c.tags
    for t in higher:
        if raw.period(t, f["period_end"], start, c.unit):
            return f"{t}, higher in the priority order, reports this period"
    return None


def fact_checks(facts: list[dict], raw: dict[str, RawFacts]) -> Family:
    fam = Family("fact", "concept")
    for f in facts:
        p = fact_problem(f, raw[f["ticker"]])
        fam.add(p is None, ticker=f["ticker"], concept=f["concept"], fiscal_year=f["fiscal_year"],
                problem=p)
    return fam


# ============================================================ provision checks
def expected_provisions(raw: RawFacts) -> dict[int, tuple[float, str, bool, str] | None]:
    """{fiscal year: (value, tag, derived, accession) or None} by the rule of
    concepts._provision, written out again from the raw rows."""
    newest: dict[tuple[str, int], dict] = {}
    for tag in (TOTAL_PROVISION,) + tuple(t for _, tags in PROVISION_PARTS for t in tags):
        for r in raw.full_year_rows(tag):
            key = (tag, fy_label(r["end"]))
            if key not in newest or (r["filed"], r["accn"]) > (newest[key]["filed"], newest[key]["accn"]):
                newest[key] = r
    reported = {t for t, _ in newest}
    out: dict[int, tuple[float, str, bool, str] | None] = {}
    for year in sorted({y for _, y in newest}):
        total = newest.get((TOTAL_PROVISION, year))
        if total is not None:
            out[year] = (float(total["val"]), TOTAL_PROVISION, False, total["accn"])
            continue
        parts, complete = [], True
        for _, tags in PROVISION_PARTS:
            tag = next((t for t in tags if (t, year) in newest), None)
            if tag is not None:
                parts.append(tag)
            elif reported & set(tags):
                complete = False
        if not complete or not parts:
            out[year] = None
            continue
        rows = [newest[(t, year)] for t in parts]
        last = max(rows, key=lambda r: (r["filed"], r["accn"]))["accn"]
        if len(parts) == 1:
            out[year] = (float(rows[0]["val"]), parts[0], False, last)
        else:
            out[year] = (sum(float(r["val"]) for r in rows), "derived: " + " + ".join(parts), True, last)
    return out


def provision_checks(facts: list[dict], raw: dict[str, RawFacts],
                     extract_dir: Path = config.EXTRACT_DIR) -> Family:
    fam = Family("provision", "ticker")
    stored = {(f["ticker"], f["fiscal_year"]): f for f in facts
              if f["concept"] == "provision_for_credit_losses"}
    for ticker, r in raw.items():
        expected = expected_provisions(r)
        years = sorted(set(expected) | {y for t, y in stored if t == ticker})
        for year in years:
            e, f = expected.get(year), stored.get((ticker, year))
            if e is None or f is None:
                problem = None if e is None and f is None else (
                    f"stored {f['value']:,.0f} but the rule gives none" if e is None
                    else f"rule gives {e[0]:,.0f} ({e[1]}) but nothing is stored")
            elif abs(e[0] - f["value"]) > EXACT_TOL:
                problem = f"rule gives {e[0]:,.0f}, stored {f['value']:,.0f}"
            elif (e[1], e[2], e[3]) != (f["tag"], bool(f["derived"]), f["accession"]):
                problem = f"rule gives {e[1]} ({e[3]}), stored {f['tag']} ({f['accession']})"
            else:
                problem = None
            fam.add(problem is None, ticker=ticker, fiscal_year=year, problem=problem,
                    value=f["value"] if f else None)
        subs = json.loads((extract_dir / "sec" / f"submissions_{ticker}.json").read_text())
        tenks = [x for x in subs["filings"] if x["form"] == "10-K"]
        latest = max(tenks, key=lambda x: x["filingDate"]) if tenks else None
        newest_by_year: dict[int, str] = {}
        for ext in sorted(r.extensions, key=lambda e: e["filed"]):
            for year in extension_years(ext["facts"]):
                newest_by_year[year] = ext["accession"]
        for ext in r.extensions:
            rows = [row for units in ext["facts"].values() for rs in units.values() for row in rs]
            folder = (f"https://www.sec.gov/Archives/edgar/data/{r.cik}/"
                      f"{ext['accession'].replace('-', '')}/")
            if latest is not None and ext["accession"] == latest["accessionNumber"]:
                # the latest 10-K: as the submissions list names it
                ok = (ext["source_url"] == folder + latest["primaryDocument"]
                      and ext["filed"] == latest["filingDate"])
            else:
                # an earlier 10-K (filing.files pages of the submissions, not
                # in the trimmed list): filed before the latest, a 10-K, its
                # document in its own accession's folder, and the newest
                # file for at least one year it supplies
                ok = (latest is not None and ext["form"] == "10-K"
                      and ext["filed"] < latest["filingDate"]
                      and ext["source_url"].startswith(folder) and ext["source_url"].endswith(".htm")
                      and ext["accession"] in newest_by_year.values())
            ok = ok and all(row["accn"] == ext["accession"] for row in rows)
            fam.add(ok, ticker=ticker, fiscal_year=None, value=None,
                    problem=None if ok else f"extension file {ext['accession']} is not a 10-K "
                                            f"document of the company, adds no year, or its rows "
                                            f"name another filing")
    return fam


# ============================================================ table checks
def _printed_cells(line: str) -> list[float | None]:
    """The numeric cells of a printed table line, written apart from
    average_balances.numeric_cells: each cell that holds an amount or a
    percentage, in order; an amount as a number ("$", "," and spaces dropped,
    brackets negative), a percentage as None (it is never a balance). The
    label, blanks and dashes are not cells."""
    out: list[float | None] = []
    for cell in line.split("|"):
        c = cell.strip().replace("$", "").replace(",", "").replace(" ", "")
        neg = c.startswith("(") and c.endswith(")")
        c = c.strip("()")
        pct = c.endswith("%")
        c = c.rstrip("%")
        if not c or not c.replace(".", "", 1).isdigit():
            continue
        out.append(None if pct else (-float(c) if neg else float(c)))
    return out


def table_checks(con, extract_dir: Path = config.EXTRACT_DIR,
                 library_dir: Path = config.LIBRARY_DIR
                 ) -> tuple[Family, dict[str, dict[int, float]], dict[str, dict[int, float]]]:
    """Every average interest-earning assets figure read from a 10-K's (or its
    Exhibit 13's) average balance table, and every loans figure read from an
    Exhibit 13 balance sheet, traced to its passage in the committed library,
    and every finance filer's 10-K the table was not found in.

    A figure passes when: the warehouse row equals the file's (value,
    accession, passage); its document is the company's latest 10-K in the
    submissions list, or one of its earlier 10-Ks listed in
    data/library/earlier/earlier_10ks.json (for an exhibit, the exhibit file
    of that 10-K, which names the exhibit); the year is the 10-K's own or one
    of the two before it (no year without a filing that prints it); no newer
    stored 10-K, read again by the rule, prints the year (the newest wins);
    the passage with its id belongs to that accession; the printed line (the
    row, or the label and the next line; or the label and each line of a row
    printed over several, which must follow one another in the document) is
    in the passage text; the cell at the stored column, read again by
    _printed_cells, times the stated unit is the value; the passage says
    "millions" for a unit of 1,000,000; and the header's years, found in the
    same document, include the fiscal year. A 10-K listed as not found passes
    when the rule, run again on its passages and on those of its exhibit,
    still finds nothing; a company with figures passes when every year from
    the first year kept to its latest 10-K's has a figure or is listed as
    missing with a reason, and a year listed as missing has none. Returns
    the family, {ticker: {year: value}} of the average balances that passed
    and the same for the loans, for the ratio checks."""
    from .average_balances import FIRST_YEAR, load as load_balances, read_document
    from .library import EARLIER_DIR, fiscal_year_of, read_earlier_index, read_passage_file
    fam = Family("table", "ticker")
    data = load_balances(extract_dir)
    traced: dict[str, dict[int, float]] = {}
    traced_loans: dict[str, dict[int, float]] = {}
    docs: dict[str, tuple[dict, list[dict]]] = {}
    earlier = {(e["ticker"], e["accession"]) for e in read_earlier_index(library_dir)["filings"]}
    first_year = data.get("first_year", FIRST_YEAR)

    def document(ticker: str, accession: str, exhibit: str = ""):
        key = f"{ticker}_10-K_{accession}" + (f"_{exhibit}" if exhibit else "")
        if key not in docs:
            path = next((p for p in (library_dir / f"{key}.jsonl.gz",
                                     library_dir / EARLIER_DIR / f"{key}.jsonl.gz")
                         if p.exists()), None)
            docs[key] = read_passage_file(path) if path else (None, [])
        return docs[key]

    def years_read(ticker: str, accession: str, exhibit: str) -> set[int]:
        """The years the rule reads from a stored 10-K, run again."""
        for ex in ("", exhibit):
            doc, passages = document(ticker, accession, ex)
            if doc is not None:
                got = read_document(doc, passages)[0]
                if got:
                    return {g.fiscal_year for g in got}
        return set()

    stored_10ks = [d for d in data["documents"]]

    for kind, table, figures, out in (
            ("average interest-earning assets", "average_balances", data["figures"], traced),
            ("loans", "printed_loans", data.get("loans", []), traced_loans)):
        stored = {(t, y): (v, a, pid) for t, y, v, a, pid in con.execute(
            f"SELECT ticker, fiscal_year, value, accession, passage_id FROM raw.{table}").fetchall()}
        for f in figures:
            t, y, exhibit = f["ticker"], f["fiscal_year"], f.get("exhibit", "")
            problem = None
            subs = json.loads((extract_dir / "sec" / f"submissions_{t}.json").read_text())
            tenks = [x for x in subs["filings"] if x["form"] == "10-K"]
            latest = max(tenks, key=lambda x: x["filingDate"]) if tenks else None
            doc, passages = document(t, f["accession"], exhibit)
            passage = next((p for p in passages if p["passage_id"] == f["passage_id"]), None)
            lines = [ln for p in sorted(passages, key=lambda p: p["seq"]) for ln in p["text"].split("\n")]
            printed = f["line"].split("\n")
            if len(printed) > 1:                       # a row printed over several lines
                numbers_line, rest = printed[1], printed[1:]
                cells = [c for ln in rest for c in _printed_cells(ln)]
                follows = any(lines[j:j + len(printed)] == printed for j in range(len(lines)))
            else:
                numbers_line = f["line"].split(" | ", 1)[1] if (
                    passage is not None and f["line"] not in passage["text"].split("\n")) else f["line"]
                cells = _printed_cells(numbers_line)
                follows = True
            own_year = fiscal_year_of(doc["report_date"]) if doc is not None else None
            newer = [d for d in stored_10ks if d["ticker"] == t and doc is not None
                     and d["filing_date"] > doc["filing_date"] and d["found"]
                     and y <= d["fiscal_year"] <= y + 2]
            if stored.get((t, y)) != (f["value"], f["accession"], f["passage_id"]):
                problem = "the warehouse row differs from the file"
            elif latest is None or (latest["accessionNumber"] != f["accession"]
                                    and (t, f["accession"]) not in earlier):
                problem = "not the latest 10-K in the submissions list nor a listed earlier 10-K"
            elif doc is None or not (own_year - 2 <= y <= own_year) or y < first_year:
                problem = "the year is not one the 10-K prints (its own or the two before)"
            elif any(y in years_read(t, d["accession"], d.get("exhibit", "")) for d in newer):
                problem = "a newer stored 10-K prints this year"
            elif not follows:
                problem = "the lines of the row do not follow one another in the document"
            elif doc is None or passage is None or passage["accession"] != f["accession"]:
                problem = "passage not found in the committed library"
            elif exhibit and (doc.get("exhibit") != exhibit or doc["url"] != f["url"]
                              or not passage["section_label"].startswith("Exhibit 13")):
                problem = "the exhibit is not named on the document and passage"
            elif kind == "loans" and not exhibit:
                problem = "a loans figure is read only from an Exhibit 13 balance sheet"
            elif numbers_line not in passage["text"].split("\n"):
                problem = "the printed line is not in the passage"
            elif (f["column"] >= len(cells) or cells[f["column"]] is None
                  or abs(cells[f["column"]] * f["unit"] - f["value"]) > 0.5):
                problem = "the cell read again does not give the value"
            elif f["unit"] != 1_000_000 or not any("millions" in ln.lower() for ln in lines):
                problem = "unit not stated as millions"
            elif not all(h in lines for h in f["header"].split("\n")) or str(y) not in f["header"]:
                problem = "the header is not in the document or lacks the fiscal year"
            fam.add(problem is None, ticker=t, fiscal_year=y, value=f["value"], problem=problem,
                    figure=kind, exhibit=exhibit or None)
            if problem is None:
                out.setdefault(t, {})[y] = f["value"]
    for d in data["documents"]:
        if d["found"]:
            continue
        main, passages = document(d["ticker"], d["accession"])
        ok = main is not None and not read_document(main, passages)[0]
        if ok and d.get("exhibit"):
            ex, ex_passages = document(d["ticker"], d["accession"], d["exhibit"])
            ok = ex is not None and not read_document(ex, ex_passages)[0]
        fam.add(ok, ticker=d["ticker"], fiscal_year=None, value=None,
                problem=None if ok else "listed as not found, but the rule finds a figure "
                                        "or the 10-K is not in the library",
                figure="average interest-earning assets", exhibit=d.get("exhibit") or None)
    have = {(f["ticker"], f["fiscal_year"]) for f in data["figures"]}
    missing = {(m["ticker"], m["fiscal_year"]): m["reason"] for m in data.get("missing", [])}
    for t in sorted({f["ticker"] for f in data["figures"]}):
        last = max(d["fiscal_year"] for d in data["documents"] if d["ticker"] == t)
        gaps = [y for y in range(first_year, last + 1)
                if ((t, y) in have) == ((t, y) in missing) or ((t, y) in missing
                                                              and not missing[(t, y)])]
        fam.add(not gaps, ticker=t, fiscal_year=None, value=None,
                problem=None if not gaps else f"years {gaps} have no figure and no listed reason, "
                                              "or both",
                figure="average interest-earning assets, every year", exhibit=None)
    return fam, traced, traced_loans


# ============================================================ ratio checks
def traced_values(facts: list[dict], raw: dict[str, RawFacts]) -> dict[str, dict[int, dict[str, float]]]:
    """{ticker: {fiscal_year: {concept: value}}} with each value taken from the
    raw file (the stored fact's raw row, or its derivation recomputed from raw)."""
    out: dict[str, dict[int, dict[str, float]]] = {}
    for f in facts:
        c = CONCEPTS_BY_KEY[f["concept"]]
        start = f["period_start"] if c.kind == "duration" else None
        r = raw[f["ticker"]]
        if f["derived"]:
            got = c.derivation.compute(lambda tag: r.latest(tag, f["period_end"], start, c.unit),
                                       r.tagged(c.derivation.inputs, c.unit, c.kind == "duration"))
            value = got[0] if got else None
        else:
            value = r.latest(f["tag"], f["period_end"], start, c.unit, f["accession"])
        if value is not None:
            out.setdefault(f["ticker"], {}).setdefault(f["fiscal_year"], {})[f["concept"]] = value
    return out


def ratio_checks(con, values: dict[str, dict[int, dict[str, float]]],
                 finance: set[str] | None = None,
                 average: dict[str, dict[int, float]] | None = None,
                 loans: dict[str, dict[int, float]] | None = None) -> Family:
    """`average` and `loans`: the average interest-earning assets and the
    Exhibit 13 loans that passed the table checks, {ticker: {year: USD}};
    worked out here when not given."""
    fam = Family("ratio", "ratio")
    finance = finance_filers() if finance is None else finance
    if average is None or loans is None:
        _, average, loans = table_checks(con)
    for t, by_year in average.items():
        add_average_balances(values.get(t, {}), by_year)
    for t, by_year in loans.items():
        add_printed_loans(values.get(t, {}), by_year)
    expected = {t: python_ratios(v, t in finance) for t, v in values.items()}
    for ticker, year, name, sql in con.execute(
            "SELECT ticker, fiscal_year, ratio, value FROM mart.ratios ORDER BY ALL").fetchall():
        py = expected.get(ticker, {}).get((year, name))
        tol = USD_TOL if name == "free_cash_flow" else PCT_TOL
        ok = (sql is None and py is None) or (
            sql is not None and py is not None and abs(sql - py) <= tol)
        fam.add(ok, ticker=ticker, fiscal_year=year, ratio=name, sql=sql, raw=py)
    return fam


# ============================================================ identity checks
IDENTITIES = ("assets = liabilities and equity",
              "liabilities and equity = liabilities + equity",
              "gross profit = revenue - cost of revenue",
              "current assets <= total assets",
              "current liabilities <= total liabilities",
              "cash <= current assets")


def identity_checks(facts: list[dict], raw: dict[str, RawFacts]) -> Family:
    """Identities on one 10-K and one period: the accession and period of the
    stored total assets (balance sheet) or revenue (income statement)."""
    fam = Family("identity", "identity")
    by = {(f["ticker"], f["fiscal_year"], f["concept"]): f for f in facts if not f["derived"]}
    for (ticker, year, concept), f in sorted(by.items()):
        r = raw[ticker]
        acc, end = f["accession"], f["period_end"]

        def v(tag, start=None):
            return r.latest(tag, end, start, "USD", acc)

        where = {"ticker": ticker, "fiscal_year": year, "accession": acc}
        if concept == "total_assets":
            assets = f["value"]
            total = v("LiabilitiesAndStockholdersEquity")
            if total is not None:
                fam.add(abs(assets - total) <= EXACT_TOL, identity=IDENTITIES[0], **where,
                        left=assets, right=total)
            liab = v("Liabilities")
            eq = v(TOTAL_EQUITY_WITH_NCI)
            parts = [TOTAL_EQUITY_WITH_NCI]
            if eq is None and v("StockholdersEquity") is not None:
                eq = v("StockholdersEquity") + (v("MinorityInterest") or 0.0)
                parts = ["StockholdersEquity"] + (["MinorityInterest"] if v("MinorityInterest") else [])
            # Redeemable equity: the combined tag if reported, otherwise the parent's
            # temporary equity plus redeemable noncontrolling interests, each if reported.
            combined, *separate = TEMPORARY_EQUITY
            temp_tags = [combined] if v(combined) is not None else \
                [t for t in separate if v(t) is not None]
            if total is not None and liab is not None and eq is not None:
                right = liab + eq + sum(v(t) for t in temp_tags)
                fam.add(abs(total - right) <= ROUNDING_TOL, identity=IDENTITIES[1], **where,
                        left=total, right=right, tags=" + ".join(["Liabilities"] + parts + temp_tags))
            ca = by.get((ticker, year, "current_assets"))
            if ca is not None and ca["accession"] == acc:
                fam.add(ca["value"] <= assets, identity=IDENTITIES[3], **where,
                        left=ca["value"], right=assets)
            cash = by.get((ticker, year, "cash"))
            if (ca is not None and cash is not None and cash["accession"] == ca["accession"]
                    and cash["tag"] == "CashAndCashEquivalentsAtCarryingValue"):
                fam.add(cash["value"] <= ca["value"], identity=IDENTITIES[5], **where,
                        left=cash["value"], right=ca["value"])
        elif concept == "total_liabilities":
            cl = by.get((ticker, year, "current_liabilities"))
            if cl is not None and cl["accession"] == acc:
                fam.add(cl["value"] <= f["value"], identity=IDENTITIES[4], **where,
                        left=cl["value"], right=f["value"])
        elif concept == "gross_profit":
            rev = by.get((ticker, year, "revenue"))
            cost = by.get((ticker, year, "cost_of_revenue"))
            if rev is None or cost is None:
                continue
            start = f["period_start"]
            rv = r.latest(rev["tag"], end, start, "USD", acc)
            cv = r.latest(cost["tag"], end, start, "USD", acc)
            if rv is not None and cv is not None:
                fam.add(abs(f["value"] - (rv - cv)) <= ROUNDING_TOL, identity=IDENTITIES[2], **where,
                        left=f["value"], right=rv - cv, tags=f"{rev['tag']} - {cost['tag']}")
    return fam


# ============================================================ valuation input checks
def _close(path: Path) -> tuple[float, str]:
    with path.open() as fh:
        rows = [r for r in csv.DictReader(fh) if r["close"]]
    last = max(rows, key=lambda r: r["date"])
    return float(last["close"]), last["date"]


def raw_ten_year(extract_dir: Path) -> tuple[float, str]:
    """Latest 10-year par yield in the raw Treasury files, as a fraction."""
    best = None
    for p in sorted((extract_dir / "treasury").glob("*.csv")):
        with p.open() as fh:
            for rec in csv.DictReader(fh):
                if rec.get("10 Yr"):
                    d = datetime.strptime(rec["Date"], "%m/%d/%Y").date()
                    if best is None or d > best[1]:
                        best = (float(rec["10 Yr"]) / 100, d)
    return best[0], str(best[1])


def raw_ten_year_row(extract_dir: Path, on: str) -> tuple[str, int, float] | None:
    """The row of the raw Treasury CSV holding the 10-year par yield of the
    ISO date `on`: the file, its line number (the header is line 1) and the
    yield as a fraction; None if no row has that date and a 10-year yield."""
    day = date.fromisoformat(on)
    p = extract_dir / "treasury" / f"yield_curve_{day.year}.csv"
    if not p.exists():
        return None
    with p.open() as fh:
        for line, rec in enumerate(csv.DictReader(fh), start=2):
            if rec.get("10 Yr") and datetime.strptime(rec["Date"], "%m/%d/%Y").date() == day:
                return str(p.relative_to(extract_dir)), line, float(rec["10 Yr"]) / 100
    return None


def raw_latest_close_date(extract_dir: Path) -> str | None:
    """Latest date with a close in the raw stock and ETF price files."""
    dates = [_close(p)[1] for p in (extract_dir / "prices" / f"{s}.csv"
                                    for s in config.PRICE_STOCKS + config.ETFS) if p.exists()]
    return max(dates) if dates else None


def business_days_after(first: str, last: str) -> int:
    """Bond market business days d with first < d <= last, counted day by day
    from the holiday list (not through valuation.business_days_between)."""
    from .bond_calendar import holidays
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    closed = holidays(b)
    return sum((d := a + timedelta(days=k)).weekday() < 5 and d not in closed
               for k in range(1, (b - a).days + 1))


def _clip(x: float, key: str) -> float:
    s = SPECS_BY_KEY[key]
    return min(max(x, s.low), s.high)


def raw_defaults(years: dict[int, dict[str, float]], risk_free: float | None = None,
                 price: float | None = None, shares: float | None = None) -> dict[str, float | None]:
    """The DCF default assumptions, recomputed from raw values by the rules
    stated in valuation.SPECS (written again here, not called). The WACC
    inputs other than beta are included: cost of debt (falls back to the
    Treasury yield + DEBT_SPREAD) and debt weight (market equity at `price`
    when given, else book equity)."""
    if not years:
        return {}
    fy = max(years)
    last = years[fy]
    g = lambda y, k: years.get(y, {}).get(k)   # noqa: E731
    out: dict[str, float | None] = {}
    rev, rev1, rev3 = g(fy, "revenue"), g(fy - 1, "revenue"), g(fy - 3, "revenue")
    if rev is not None and rev3 is not None and rev > 0 and rev3 > 0:
        out["revenue_growth"] = _clip((rev / rev3) ** (1 / 3) - 1, "revenue_growth")
    elif rev is not None and rev1:
        out["revenue_growth"] = _clip(rev / rev1 - 1, "revenue_growth")
    else:
        out["revenue_growth"] = None
    recent = [y for y in sorted(years) if y > fy - HISTORY_YEARS]
    used = [y for y in recent if g(y, "operating_income") is not None and g(y, "revenue")]
    out["operating_margin"] = (_clip(sum(g(y, "operating_income") for y in used)
                                     / sum(g(y, "revenue") for y in used), "operating_margin")
                               if used else None)
    tax, pre = last.get("income_tax"), last.get("pretax_income")
    out["tax_rate"] = (_clip(tax / pre, "tax_rate") if tax is not None and pre is not None and pre > 0
                       else STATUTORY_TAX)

    def nopat(y):
        oi, t, p = g(y, "operating_income"), g(y, "income_tax"), g(y, "pretax_income")
        return None if None in (oi, t, p) or p <= 0 else oi * (1 - t / p)

    r1 = [(g(y, "capex") - g(y, "depreciation"), nopat(y)) for y in recent
          if g(y, "capex") is not None and g(y, "depreciation") is not None and nopat(y) is not None]
    r2 = [(g(y, "operating_cash_flow") - g(y, "capex"), nopat(y)) for y in recent
          if g(y, "capex") is not None and g(y, "operating_cash_flow") is not None
          and nopat(y) is not None]
    used_r, rule = (r1, 1) if r1 else (r2, 2)
    if not used_r or sum(n for _, n in used_r) <= 0:
        out["reinvestment_rate"] = None
    else:
        share = sum(a for a, _ in used_r) / sum(n for _, n in used_r)
        out["reinvestment_rate"] = _clip(share if rule == 1 else 1 - share, "reinvestment_rate")

    # Working capital: rule 2 already holds it, so 0; else sum of (CA - cash) - (CL - STD) / sum revenue.
    wc_lines = ("current_assets", "cash", "current_liabilities", "short_term_debt")
    if used_r and rule == 2:
        out["working_capital_rate"] = 0.0
    else:
        wc = [((g(y, "current_assets") - g(y, "cash")) - (g(y, "current_liabilities")
                                                          - g(y, "short_term_debt")), g(y, "revenue"))
              for y in recent if all(g(y, k) is not None for k in wc_lines) and g(y, "revenue")]
        out["working_capital_rate"] = (_clip(sum(a for a, _ in wc) / sum(b for _, b in wc),
                                             "working_capital_rate") if wc else None)

    def debt(y):
        lt, st = g(y, "long_term_debt"), g(y, "short_term_debt")
        return None if lt is None or st is None else lt + st

    interest, d1, d0 = last.get("interest_expense"), debt(fy), debt(fy - 1)
    fallback = None if risk_free is None else _clip(risk_free + DEBT_SPREAD, "cost_of_debt")
    if interest is None:
        out["cost_of_debt"] = fallback
    elif d1 is None:
        out["cost_of_debt"] = None
    else:
        avg = d1 if d0 is None else (d0 + d1) / 2
        out["cost_of_debt"] = _clip(interest / avg, "cost_of_debt") if avg > 0 else fallback

    # Stock-based compensation: sum over sum revenue of the recent years with both.
    sb = [(g(y, "share_based_compensation"), g(y, "revenue")) for y in recent
          if g(y, "share_based_compensation") is not None and g(y, "revenue")]
    out["sbc_rate"] = (_clip(sum(a for a, _ in sb) / sum(b for _, b in sb), "sbc_rate")
                       if sb else None)

    equity = price * shares if price is not None and shares is not None else last.get("equity")
    if d1 is None or equity is None or (price is None and equity <= 0):
        out["debt_weight"] = None
    else:
        out["debt_weight"] = _clip(d1 / (d1 + equity), "debt_weight")
    return out


def raw_beta(stock_csv: Path, market_csv: Path, months: int = 60) -> float | None:
    """Beta from the raw price files (written again here, not called): the last
    close of each calendar month, returns over consecutive months both files
    cover, the last `months` of them, sample covariance / sample variance."""
    def month_ends(path):
        with path.open() as fh:
            rows = sorted((r["date"], float(r["close"])) for r in csv.DictReader(fh) if r["close"])
        return {d[:7]: c for d, c in rows}          # later days overwrite earlier ones
    s, m = month_ends(stock_csv), month_ends(market_csv)
    keys = sorted(set(s) & set(m))
    rets = []
    for a, b in zip(keys, keys[1:]):
        ya, ma = int(a[:4]), int(a[5:])
        if (int(b[:4]), int(b[5:])) == ((ya + 1, 1) if ma == 12 else (ya, ma + 1)):
            rets.append((s[b] / s[a] - 1, m[b] / m[a] - 1))
    rets = rets[-months:]
    if len(rets) < months:
        return None
    n = len(rets)
    xs, ys = [r[0] for r in rets], [r[1] for r in rets]
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in rets) / (n - 1)
    var = sum((y - my) ** 2 for y in ys) / (n - 1)
    return cov / var


def _close_enough(a, b, abs_tol: float) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(abs_tol, REL_TOL * abs(b))


def split_since(splits: list[tuple[str, float]], after: str) -> float:
    """Product of the raw split ratios dated after `after` (written again here)."""
    k = 1.0
    for day, ratio in splits:
        if day > after:
            k *= ratio
    return k


def raw_cover_shares(raw: RawFacts, splits: list[tuple[str, float]]) -> tuple[float, str, float] | None:
    """(latest cover-page count, its date, split factor since) from the raw file;
    the count on the basis of the stored closes is the first times the third."""
    cover = raw.cover_shares
    if not cover:
        return None
    top = max(cover, key=lambda r: (r["end"], r["filed"]))
    return float(top["val"]), top["end"], split_since(splits, top["end"])


def raw_eps_filed(facts: list[dict], raw: RawFacts, ticker: str, year: int,
                  concept: str = "eps_diluted") -> str | None:
    """Filing date, in the raw file, of the row behind the stored diluted EPS
    (or another per-share concept, such as the diluted share count)."""
    f = next((f for f in facts if f["ticker"] == ticker and f["fiscal_year"] == year
              and f["concept"] == concept), None)
    if f is None:
        return None
    rows = raw.period(f["tag"], f["period_end"], f["period_start"],
                      CONCEPTS_BY_KEY[concept].unit, f["accession"])
    return max(r["filed"] for r in rows) if rows else None


def valuation_checks(con, values, raw: dict[str, RawFacts], extract_dir: Path,
                     facts: list[dict] | None = None) -> Family:
    from . import valuation as val
    fam = Family("valuation", "input")
    splits = raw_splits(extract_dir)
    rf, rf_date = raw_ten_year(extract_dir)
    got = val.risk_free_rate(con)
    fam.add(got == (rf, rf_date), input="risk_free", app=got, raw=(rf, rf_date))
    # The rate each DCF discounts with, back to its row in the Treasury CSV,
    # and the stale flag from that date and the latest raw close.
    rf_row = raw_ten_year_row(extract_dir, rf_date)
    last_close = raw_latest_close_date(extract_dir)
    stale = business_days_after(rf_date, last_close) > STALE_RATE_BUSINESS_DAYS if last_close else False
    for ticker in config.COMPANIES:
        years = values.get(ticker, {})
        fy = max(years) if years else None
        last = years.get(fy, {})
        inp = val.company_inputs(con, ticker)
        a = inp.assumptions({})
        used = a.risk_free if a is not None else inp.risk_free
        fam.add(rf_row is not None and used == rf_row[2] and inp.risk_free_date == rf_date,
                ticker=ticker, input="risk-free rate traced to its Treasury row",
                app=(used, inp.risk_free_date), raw=rf_row and (rf_row[2], rf_date),
                file=rf_row and rf_row[0], line=rf_row and rf_row[1])
        fam.add(inp.latest_close_date == last_close and inp.risk_free_stale == stale,
                ticker=ticker, input="risk-free rate stale flag",
                app=(inp.latest_close_date, inp.risk_free_stale), raw=(last_close, stale))
        # The cover-page count, times the splits since its date: the stored
        # closes are restated for every later split.
        cov = raw_cover_shares(raw[ticker], splits.get(ticker, []))
        shares = cov[0] * cov[2] if cov else None
        lt, st = last.get("long_term_debt"), last.get("short_term_debt")
        raw_missing = [k for k, x in (("revenue", last.get("revenue")), ("long_term_debt", lt),
                                      ("short_term_debt", st), ("cash", last.get("cash")),
                                      ("shares_outstanding", shares)) if x is None]
        b = inp.base
        if b is None or raw_missing:
            # Missing stays missing: the DCF must name exactly the inputs the raw facts lack.
            fam.add(b is None and inp.missing_base == raw_missing, ticker=ticker,
                    input="missing starting figures", app=inp.missing_base, raw=raw_missing)
        else:
            want = {"revenue": last["revenue"], "total_debt": lt + st, "cash": last["cash"],
                    "shares": shares}
            # The other bridge lines: the raw value, 0 where the 10-K tags none.
            want.update({k: last.get(k) or 0.0 for k in BRIDGE_LINES})
            for k, w in want.items():
                fam.add(_close_enough(getattr(b, k), w, USD_TOL), ticker=ticker, input=k,
                        app=getattr(b, k), raw=w)
        # Every line the DCF card lists: the raw value and the accession of the
        # stored fact traced above, or 'not available' exactly where raw has none.
        accn = {f["concept"]: f["accession"] for f in facts or []
                if f["ticker"] == ticker and f["fiscal_year"] == fy}
        for ln in inp.bridge:
            parts = ("long_term_debt", "short_term_debt") if ln.key == "debt" else (ln.key,)
            got = [last.get(c) for c in parts]
            w = None if None in got else sum(got)
            ok = (ln.value is None and w is None) or (
                ln.value is not None and w is not None and abs(ln.value - w) <= USD_TOL
                and ln.accession == ", ".join(dict.fromkeys(accn.get(c) for c in parts)))
            fam.add(ok, ticker=ticker, input=f"bridge line {ln.key}", app=(ln.value, ln.accession),
                    raw=w)
        price_file = extract_dir / "prices" / f"{ticker}.csv"
        close = _close(price_file)[0] if price_file.exists() else None
        mine = raw_defaults(years, rf, close, shares)
        for k in ("revenue_growth", "operating_margin", "tax_rate", "reinvestment_rate",
                  "working_capital_rate", "cost_of_debt", "debt_weight", "sbc_rate"):
            fam.add(_close_enough(inp.defaults[k].value, mine.get(k), 1e-12), ticker=ticker, input=k,
                    app=inp.defaults[k].value, raw=mine.get(k))
        # The diluted share count of the dilution note: the latest 10-K's raw
        # row, times the splits dated after the filing it comes from.
        dil = last.get("shares_diluted")
        dfiled = raw_eps_filed(facts or [], raw[ticker], ticker, fy, "shares_diluted") \
            if dil is not None else None
        want_dil = dil * split_since(splits.get(ticker, []), dfiled) if dfiled else None
        fam.add(_close_enough(inp.diluted_shares, want_dil, 0.5)
                and (want_dil is None or inp.diluted_accession == accn.get("shares_diluted")),
                ticker=ticker, input="diluted shares (dilution note)",
                app=(inp.diluted_shares, inp.diluted_accession), raw=want_dil)
        spy_file = extract_dir / "prices" / f"{val.MARKET_SYMBOL}.csv"
        if close is not None and spy_file.exists():
            # Fewer than 60 monthly returns (a company listed since): beta 1;
            # otherwise the slope, kept within the slider range.
            b = raw_beta(price_file, spy_file)
            beta = val.DEFAULT_BETA if b is None else _clip(b, "beta")
            fam.add(_close_enough(inp.defaults["beta"].value, beta, 1e-12), ticker=ticker,
                    input="beta", app=inp.defaults["beta"].value, raw=beta, regressed=b)
    # valuation snapshot of the priced companies: every market-multiple input
    # from the raw price file, the raw company facts and the raw split file
    cur = con.execute("SELECT ticker, fiscal_year, price, price_date, shares_split_factor, market_cap, "
                      "enterprise_value, eps_split_factor, pe, ev_ebit, fcf_yield, "
                      "short_term_investments, preferred_stock, noncontrolling_interests, "
                      "redeemable_noncontrolling_interests, operating_lease_liability, "
                      "operating_lease_cost, lease_adjusted, ebitda, ev_ebitda "
                      "FROM mart.valuation_snapshot ORDER BY ticker")
    for (t, fy, price, pdate, sfac, mcap, ev, efac, pe, ev_ebit,
         fcf_yield, *bridge_cols, adjusted, ebitda, ev_ebitda) in cur.fetchall():
        close, cdate = _close(extract_dir / "prices" / f"{t}.csv")
        last = values.get(t, {}).get(fy, {})
        sp = splits.get(t, [])
        cov = raw_cover_shares(raw[t], sp)
        m = close * cov[0] * cov[2] if cov else None
        lt, st, cash = last.get("long_term_debt"), last.get("short_term_debt"), last.get("cash")
        e = m + lt + st - cash + raw_other_claims(last) if None not in (m, lt, st, cash) else None
        oi, eps = last.get("operating_income"), last.get("eps_diluted")
        dep, ll, lc = last.get("depreciation"), last.get("operating_lease_liability"), \
            last.get("operating_lease_cost")
        eb = oi + dep if oi is not None and dep is not None else None
        leases = ll is not None and lc is not None
        if e is None or eb is None:
            want_ev_ebitda = None
        elif leases:
            want_ev_ebitda = (e + ll) / (eb + lc) if eb + lc else None
        else:
            want_ev_ebitda = e / eb if eb else None
        filed = raw_eps_filed(facts or [], raw[t], t, fy) if eps is not None else None
        ek = split_since(sp, filed) if filed else 1.0
        ocf, capex = last.get("operating_cash_flow"), last.get("capex")
        fcf = ocf - capex if ocf is not None and capex is not None else None
        expect = {"close": (price, close), "close_date": (str(pdate), cdate),
                  "shares_split_factor": (sfac, cov[2] if cov else 1.0),
                  "market_cap": (mcap, m), "enterprise_value": (ev, e),
                  "eps_split_factor": (efac, ek),
                  "pe": (pe, close / (eps / ek) if eps else None),
                  "ev_ebit": (ev_ebit, e / oi if e is not None and oi else None),
                  "fcf_yield": (fcf_yield, fcf / m if fcf is not None and m else None),
                  "lease_adjusted": (adjusted, leases), "ebitda": (ebitda, eb),
                  "ev_ebitda": (ev_ebitda, want_ev_ebitda)}
        expect.update({k: (app, last.get(k)) for k, app in zip(SNAPSHOT_BRIDGE, bridge_cols)})
        for k, (app, want) in expect.items():
            ok = app == want if k in ("close_date", "lease_adjusted") else _close_enough(app, want, 1e-6)
            fam.add(ok, ticker=t, input=k, app=app, raw=want)
    return fam


# The DCF base's bridge lines besides debt and cash, and the snapshot's columns.
BRIDGE_LINES = ("short_term_investments", "preferred_stock", "noncontrolling_interests",
                "redeemable_noncontrolling_interests", "operating_lease_liability")
SNAPSHOT_BRIDGE = ("short_term_investments", "preferred_stock", "noncontrolling_interests",
                   "redeemable_noncontrolling_interests", "operating_lease_liability",
                   "operating_lease_cost")


def raw_other_claims(last: dict) -> float:
    """Preferred stock + noncontrolling interests (both kinds) - short-term
    investments from the raw values, an untagged line counting as 0: what the
    bridge adds to market cap + debt - cash."""
    return sum(last.get(k) or 0.0 for k in ("preferred_stock", "noncontrolling_interests",
                                             "redeemable_noncontrolling_interests")) \
        - (last.get("short_term_investments") or 0.0)


# ============================================================ price checks
PRICE_FIELDS = ("open", "high", "low", "close", "adj_close", "volume")


def _num(x: str) -> float | None:
    return float(x) if x not in ("", None) else None


def price_checks(con, extract_dir: Path) -> Family:
    """Every stored Yahoo row (raw.prices: the 100 companies, SPY and QQQ) is
    the row of the same date in the raw price file the manifest names, with the
    same open, high, low, close, split-adjusted close and volume and the
    manifest's URL and retrieval time; no stored row lacks a raw row and no raw
    row is missing from the warehouse; the URL is the ten-year Yahoo chart
    query of that symbol; the last stored date is the manifest's "until"
    where the fetch held an end date (no row after it); and every stored split
    event (raw.stock_splits) is the one in the raw split file of the same
    response, none dated after that end."""
    from .fetch import YAHOO
    fam = Family("price", "item")
    manifest = {f["file"]: f for f in json.loads((extract_dir / "manifest.json").read_text())["files"]}
    for symbol in config.PRICE_STOCKS + config.ETFS:
        name = f"prices/{symbol}.csv"
        info = manifest.get(name)
        cur = con.execute("SELECT CAST(date AS VARCHAR), open, high, low, close, adj_close, volume, "
                          "source_url, retrieved_at FROM raw.prices WHERE symbol = ?", [symbol])
        stored = {r[0]: r[1:] for r in cur.fetchall()}
        if info is None:
            fam.add(not stored, item="source", symbol=symbol,
                    problem="stored rows but no price file in the manifest" if stored else None)
            continue
        fam.add(info["url"] == YAHOO.format(symbol=symbol), item="source", symbol=symbol,
                app=info["url"], raw=YAHOO.format(symbol=symbol))
        if "until" in info:
            last = max(stored) if stored else None
            fam.add(last == info["until"], item="end date", symbol=symbol, app=last, raw=info["until"])
        with (extract_dir / name).open() as fh:
            for r in csv.DictReader(fh):
                got = stored.pop(r["date"], None)
                if got is None:
                    fam.add(False, item="daily row", symbol=symbol, date=r["date"],
                            problem="raw row not in raw.prices")
                    continue
                want = tuple(_num(r[k]) for k in PRICE_FIELDS) + (info["url"], info["retrieved_at"])
                bad = [k for k, a, b in zip(PRICE_FIELDS + ("source_url", "retrieved_at"), got, want)
                       if a != b]
                fam.add(not bad, item="daily row", symbol=symbol, date=r["date"],
                        problem=", ".join(bad) or None)
        for d in stored:
            fam.add(False, item="daily row", symbol=symbol, date=d, problem="stored row not in the raw file")
    raw_split = {(sym, d): r for sym, rows in raw_splits(extract_dir).items() for d, r in rows}
    for sym, d, ratio, url in con.execute(
            "SELECT symbol, CAST(date AS VARCHAR), ratio, source_url FROM raw.stock_splits "
            "ORDER BY symbol, date").fetchall():
        want = raw_split.pop((sym, d), None)
        info = manifest[f"prices/{sym}.csv"]
        fam.add(want == ratio and url == info["url"] and d <= info.get("until", d), item="split",
                symbol=sym, date=d, app=ratio, raw=want)
    for sym, d in raw_split:
        fam.add(False, item="split", symbol=sym, date=d, problem="raw split not in raw.stock_splits")
    return fam


# ============================================================ total return checks
TOTAL_RETURN_TOLERANCE = 1e-9   # relative: the mart's exp(sum of logs) against the step-by-step product


def total_return_checks(con, extract_dir: Path) -> Family:
    """Every stored dividend (raw.dividends) is the event of the same ex-date
    in the raw dividend file of its response, with the manifest's URL, and on
    the closes' basis (the amount as sent, divided by the split ratio only
    where dividends.NOT_RESTATED names that split); no raw dividend is left
    out. Every row of mart.total_return_index is recomputed from the raw
    price CSV and the raw dividend file, step by step:

        price index_t        = close_t / first close
        total return index_t = index_{t-1} x (close_t + dividend_t) / close_{t-1}

    and must agree within TOTAL_RETURN_TOLERANCE (relative)."""
    from .dividends import NOT_RESTATED
    fam = Family("total_return", "item")
    manifest = {f["file"]: f for f in json.loads((extract_dir / "manifest.json").read_text())["files"]}
    stored_divs: dict[tuple[str, str], tuple] = {
        (sym, d): (a, sent, url) for sym, d, a, sent, url in con.execute(
            "SELECT symbol, CAST(ex_date AS VARCHAR), amount, amount_as_sent, source_url "
            "FROM raw.dividends").fetchall()}
    index: dict[str, list[tuple[str, float, float]]] = {}
    for sym, d, p, t in con.execute(
            "SELECT symbol, CAST(date AS VARCHAR), price_index, total_return_index "
            "FROM mart.total_return_index ORDER BY symbol, date").fetchall():
        index.setdefault(sym, []).append((d, p, t))
    for symbol in config.PRICE_STOCKS + config.ETFS + config.CRYPTO:
        if f"prices/{symbol}.csv" not in manifest:
            continue
        raw_div: dict[str, float] = {}
        name = f"prices/{symbol}_dividends.json"
        if name in manifest:
            ratios = {s["date"]: s["numerator"] / s["denominator"] for s in
                      json.loads((extract_dir / "prices" / f"{symbol}_splits.json").read_text())} \
                if (extract_dir / "prices" / f"{symbol}_splits.json").exists() else {}
            for e in json.loads((extract_dir / name).read_text()):
                amount = e["amount"]
                for when in NOT_RESTATED.get(symbol, ()):
                    if e["date"] < when:
                        amount /= ratios[when]
                raw_div[e["date"]] = raw_div.get(e["date"], 0.0) + amount
                got = stored_divs.pop((symbol, e["date"]), None)
                ok = (got is not None and abs(got[0] - amount) <= 1e-12 * max(1.0, amount)
                      and got[1] == e["amount"] and got[2] == manifest[name]["url"])
                fam.add(ok, item="dividend", symbol=symbol, date=e["date"],
                        app=None if got is None else got[0], raw=amount)
        closes = _raw_closes(extract_dir / "prices" / f"{symbol}.csv")
        stored = index.pop(symbol, [])
        if len(stored) != len(closes):
            fam.add(False, item="index row count", symbol=symbol, app=len(stored), raw=len(closes))
        tr = 1.0
        for i, ((d, c), row) in enumerate(zip(closes, stored)):
            if i:
                tr *= (c + raw_div.get(d, 0.0)) / closes[i - 1][1]
            pi = c / closes[0][1]
            ok = (row[0] == d and abs(row[1] - pi) <= TOTAL_RETURN_TOLERANCE * pi
                  and abs(row[2] - tr) <= TOTAL_RETURN_TOLERANCE * tr)
            fam.add(ok, item="index value", symbol=symbol, date=d, app=row[2], raw=tr)
    for (sym, d) in stored_divs:
        fam.add(False, item="dividend", symbol=sym, date=d, problem="stored dividend not in the raw file")
    for sym in index:
        fam.add(False, item="index row count", symbol=sym, problem="index rows without a raw price file")
    return fam


# ============================================================ quarterly checks
QUARTER_DAYS = (80, 100)


def _q_days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _calendar(con) -> dict[str, list[dict]]:
    cur = con.execute("SELECT ticker, fiscal_year, fiscal_quarter, CAST(period_start AS VARCHAR), "
                      "CAST(period_end AS VARCHAR), CAST(year_start AS VARCHAR) "
                      "FROM staging.fiscal_quarters ORDER BY ticker, period_end")
    out: dict[str, list[dict]] = {}
    for t, fy, fq, start, end, ys in cur.fetchall():
        out.setdefault(t, []).append({"fiscal_year": fy, "fiscal_quarter": fq, "period_start": start,
                                      "period_end": end, "year_start": ys})
    return out


def raw_quarter(raw: RawFacts, unit: str, tag: str, cal: list[dict], q: dict
                ) -> tuple[float, list[str], str] | None:
    """A flow's value for one quarter under one tag, rebuilt from the raw rows:
    the 10-Q's three-month figure; else year to date minus year to date at the
    previous quarter end; for a fourth quarter the 10-K year minus the first
    three quarters. Returns (value, accessions used, how) or None."""
    same_year = {c["fiscal_quarter"]: c for c in cal if c["year_start"] == q["year_start"]}
    k = q["fiscal_quarter"]
    if k == 4:
        fy = raw.newest(tag, unit, ANNUAL_FORMS, q["period_end"], q["year_start"])
        parts = [raw_quarter(raw, unit, tag, cal, same_year[j]) if j in same_year else None
                 for j in (1, 2, 3)]
        if fy is None or None in parts:
            return None
        return (float(fy["val"]) - sum(p[0] for p in parts),
                [fy["accn"]] + [a for p in parts for a in p[1]], "year minus three quarters")
    three = [r for r in raw.all_rows(tag, unit, QUARTERLY_FORMS)
             if r["end"] == q["period_end"] and r.get("start")
             and QUARTER_DAYS[0] <= _q_days(r["start"], r["end"]) - 1 <= QUARTER_DAYS[1]]
    if three:
        r = max(three, key=lambda r: (r["filed"], r["accn"]))
        return float(r["val"]), [r["accn"]], "reported"
    prev = same_year.get(k - 1)
    if k == 1 or prev is None:
        return None
    ytd = raw.newest(tag, unit, QUARTERLY_FORMS, q["period_end"], q["year_start"])
    ytd_prev = raw.newest(tag, unit, QUARTERLY_FORMS, prev["period_end"], q["year_start"])
    if ytd is None or ytd_prev is None:
        return None
    return float(ytd["val"]) - float(ytd_prev["val"]), [ytd["accn"], ytd_prev["accn"]], "year to date"


def _quarter_facts(con) -> list[dict]:
    cur = con.execute("SELECT ticker, concept, tag, fiscal_year, fiscal_quarter, "
                      "CAST(period_start AS VARCHAR) AS period_start, CAST(period_end AS VARCHAR) "
                      "AS period_end, value, unit, accession, form, derived, formula, source_url "
                      "FROM staging.quarterly_fundamentals ORDER BY ticker, concept, period_end")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def quarter_fact_problem(f: dict, raw: RawFacts, cal: list[dict]) -> tuple[str | None, float | None]:
    """Why a stored quarterly value does not trace to the raw 10-Q and 10-K
    rows (None if it does), and the value rebuilt from them."""
    c = CONCEPTS_BY_KEY[f["concept"]]
    q = next((x for x in cal if (x["fiscal_year"], x["fiscal_quarter"])
              == (f["fiscal_year"], f["fiscal_quarter"])), None)
    if q is None or q["period_end"] != f["period_end"]:
        return "quarter not in the calendar", None
    if f.get("source_url", raw.source_url(f["accession"])) != raw.source_url(f["accession"]):
        return f"names {f['source_url']}, its filing's file is {raw.source_url(f['accession'])}", None
    if c.kind == "duration":
        if f["tag"] not in c.tags:
            return f"tag {f['tag']} is not in the dictionary for {c.key}", None
        got = raw_quarter(raw, c.unit, f["tag"], cal, q)
        if got is None:
            return f"no raw {f['tag']} figures give this quarter", None
        value, accs, how = got
        if (how != "reported") != bool(f["derived"]):
            return f"stored as {'derived' if f['derived'] else 'reported'}, raw gives it {how}", value
        if how == "year minus three quarters" and f["accession"] != accs[0]:
            return f"fourth quarter cites {f['accession']}, the 10-K is {accs[0]}", value
        if how == "reported" and f["accession"] != accs[0]:
            return f"a later filing ({accs[0]}) reports this quarter", value
        if f["derived"] and not all(a in f["formula"] for a in dict.fromkeys(accs)):
            return "formula does not name every input's accession", value
        if abs(value - f["value"]) > EXACT_TOL:
            return f"raw gives {value:,.0f}, stored {f['value']:,.0f}", value
        for t in c.tags[:c.tags.index(f["tag"])]:
            if raw_quarter(raw, c.unit, t, cal, q) is not None:
                return f"{t}, higher in the priority order, gives this quarter", value
        return None, value
    forms = QUARTERLY_FORMS | ANNUAL_FORMS
    if f["derived"]:
        if any(raw.newest(t, c.unit, forms, f["period_end"], None) for t in c.tags):
            return "derived although the line is tagged at this date", None
        got = c.derivation.compute(lambda tag: (
            float(raw.newest(tag, c.unit, forms, f["period_end"], None)["val"])
            if raw.newest(tag, c.unit, forms, f["period_end"], None) else None))
        if got is None:
            return "derivation inputs not in the raw facts at this date", None
        if abs(got[0] - f["value"]) > EXACT_TOL:
            return f"derived value {got[0]:,.0f} recomputed from raw, stored {f['value']:,.0f}", got[0]
        return None, got[0]
    row = raw.newest(f["tag"], c.unit, forms, f["period_end"], None)
    if row is None:
        return f"no raw {f['tag']} value at {f['period_end']}", None
    if row["accn"] != f["accession"] or float(row["val"]) != f["value"]:
        return f"latest raw row is {row['val']:,} in {row['accn']}", float(row["val"])
    allowed = c.tags + (c.derivation.inputs if c.derivation else ())
    if f["tag"] not in allowed:
        return f"tag {f['tag']} is not in the dictionary for {c.key}", None
    higher = c.tags[:c.tags.index(f["tag"])] if f["tag"] in c.tags else c.tags
    for t in higher:
        if raw.newest(t, c.unit, forms, f["period_end"], None):
            return f"{t}, higher in the priority order, reports this date", None
    return None, float(row["val"])


def fallback_problem(inst: dict, raw: RawFacts, submissions: dict) -> str | None:
    """Why a 10-Q XBRL instance file is not one the fallback should have read
    (None if it is): see xbrl_instance.py, rules 1 and 2."""
    acc = inst["accession"]
    filing = next((f for f in submissions.get("filings", []) if f["accessionNumber"] == acc), None)
    if filing is None or filing["form"] != "10-Q":
        return "not a 10-Q in the submissions list"
    if (filing["filingDate"], filing["reportDate"]) != (inst["filed"], inst["report_date"]):
        return "filing or report date differs from the submissions list"
    if inst["filed"] <= raw.facts_last_filed:
        return f"filed {inst['filed']}, not after the company facts' latest filing"
    if inst["report_date"] < EARLIEST_QUARTER_END:
        return "quarter ends before the kept window"
    folder = (f"https://www.sec.gov/Archives/edgar/data/{raw.cik}/{acc.replace('-', '')}/")
    if not (inst["source_url"].startswith(folder) and inst["source_url"].endswith("_htm.xml")):
        return f"{inst['source_url']} is not the XBRL instance in the filing's folder"
    if any(r["accn"] != acc or r["filed"] != inst["filed"] for units in inst["facts"].values()
           for rows in units.values() for r in rows):
        return "a row carries another accession or filing date"
    return None


def quarter_checks(con, raw: dict[str, RawFacts], extract_dir: Path = config.EXTRACT_DIR
                   ) -> tuple[Family, dict[str, dict[tuple[int, int], dict[str, float]]]]:
    """Every quarter of the calendar ends on a raw 10-Q period end or a 10-K
    year end, and every stored quarterly value traces to the raw rows. Returns
    the family and the values rebuilt from raw, for the TTM ratio checks."""
    fam = Family("quarter", "concept")
    cal = _calendar(con)
    for t, r in raw.items():
        if not r.instances:
            continue
        subs = json.loads((extract_dir / "sec" / f"submissions_{t}.json").read_text())
        for acc, inst in r.instances.items():
            problem = fallback_problem(inst, r, subs)
            fam.add(problem is None, ticker=t, concept="fallback_filing", accession=acc,
                    problem=problem)
    for t, quarters in cal.items():
        ends = {r["end"] for c in CONCEPTS for tag in c.tags
                for r in raw[t].all_rows(tag, c.unit, QUARTERLY_FORMS | ANNUAL_FORMS)
                if r.get("start")}
        for q in quarters:
            ok = q["period_end"] in ends
            fam.add(ok, ticker=t, concept="calendar", fiscal_year=q["fiscal_year"],
                    fiscal_quarter=q["fiscal_quarter"],
                    problem=None if ok else "no raw period ends on this date")
    values: dict[str, dict[tuple[int, int], dict[str, float]]] = {}
    for f in _quarter_facts(con):
        problem, value = quarter_fact_problem(f, raw[f["ticker"]], cal.get(f["ticker"], []))
        fam.add(problem is None, ticker=f["ticker"], concept=f["concept"],
                fiscal_year=f["fiscal_year"], fiscal_quarter=f["fiscal_quarter"], problem=problem)
        if value is not None:
            values.setdefault(f["ticker"], {}).setdefault(
                (f["fiscal_year"], f["fiscal_quarter"]), {})[f["concept"]] = value
    return fam, values


def ttm_ratio_checks(con, values: dict[str, dict[tuple[int, int], dict[str, float]]]) -> Family:
    """Every row of mart.ratios_ttm, missing ones included, recomputed with
    bench.python_ttm_ratios from the quarterly values rebuilt from raw."""
    fam = Family("ttm_ratio", "ratio")
    cal = _calendar(con)
    expected = {t: python_ttm_ratios([(q["fiscal_year"], q["fiscal_quarter"], q["period_start"],
                                       q["period_end"]) for q in qs], values.get(t, {}))
                for t, qs in cal.items()}
    for ticker, fy, fq, name, sql in con.execute(
            "SELECT ticker, fiscal_year, fiscal_quarter, ratio, value FROM mart.ratios_ttm "
            "ORDER BY ALL").fetchall():
        py = expected.get(ticker, {}).get((fy, fq, name))
        tol = USD_TOL if name in TTM_USD else PCT_TOL
        ok = (sql is None and py is None) or (
            sql is not None and py is not None and abs(sql - py) <= tol)
        fam.add(ok, ticker=ticker, fiscal_year=fy, fiscal_quarter=fq, ratio=name, sql=sql, raw=py)
    return fam


GROWTH_COLUMNS = ("revenue_year_before", "operating_income_year_before", "net_income_year_before",
                  "revenue_growth", "operating_income_growth", "net_income_growth",
                  "operating_margin", "net_margin")


def ttm_growth_checks(con, values: dict[str, dict[tuple[int, int], dict[str, float]]]) -> Family:
    """Every row of mart.ttm_growth, missing values included, against
    bench.python_ttm_growth on the quarterly values rebuilt from raw."""
    fam = Family("ttm_growth", "column")
    cal = _calendar(con)
    expected = {t: python_ttm_growth([(q["fiscal_year"], q["fiscal_quarter"], q["period_start"],
                                       q["period_end"]) for q in qs], values.get(t, {}))
                for t, qs in cal.items()}
    cur = con.execute(f"SELECT ticker, fiscal_year, fiscal_quarter, eight_contiguous, "
                      f"{', '.join(GROWTH_COLUMNS)} FROM mart.ttm_growth ORDER BY ALL")
    for ticker, fy, fq, eight, *got in cur.fetchall():
        exp = expected.get(ticker, {}).get((fy, fq))
        fam.add(exp is not None and exp["eight_contiguous"] == eight, ticker=ticker,
                fiscal_year=fy, fiscal_quarter=fq, column="eight_contiguous", sql=eight,
                raw=exp and exp["eight_contiguous"])
        for name, sql in zip(GROWTH_COLUMNS, got):
            py = exp.get(name) if exp else None
            tol = USD_TOL if name.endswith("_year_before") else PCT_TOL
            ok = (sql is None and py is None) or (
                sql is not None and py is not None and abs(sql - py) <= tol)
            fam.add(ok, ticker=ticker, fiscal_year=fy, fiscal_quarter=fq, column=name, sql=sql, raw=py)
    return fam


def calendar_checks(con, values: dict[str, dict[tuple[int, int], dict[str, float]]]) -> Family:
    """Every column of mart.fundamentals_calendar and every row of
    mart.ratios_calendar against bench.python_calendar on the quarterly
    values rebuilt from raw; a company-year on one side only fails."""
    fam = Family("calendar", "column")
    cal = _calendar(con)
    expected = {t: python_calendar([(q["fiscal_year"], q["fiscal_quarter"], q["period_start"],
                                     q["period_end"]) for q in qs], values.get(t, {}))
                for t, qs in cal.items()}
    for ticker, year, column, sql, py, ok in calendar_comparisons(con, expected):
        fam.add(ok, ticker=ticker, calendar_year=year, column=column, sql=sql, raw=py)
    return fam


def dupont_checks(con, values: dict[str, dict[int, dict[str, float]]],
                  q_values: dict[str, dict[tuple[int, int], dict[str, float]]]) -> Family:
    """Every DuPont part of mart.ratios_dupont (fiscal years, TTM and the
    calendar year), missing ones included, and its negative-equity flag,
    against bench.python_dupont on the annual values traced to the raw 10-K
    rows and the quarterly values rebuilt from the raw 10-Q and 10-K rows;
    a company-period on one side only fails."""
    fam = Family("dupont", "part")
    cal = _calendar(con)
    quarters = {t: [(q["fiscal_year"], q["fiscal_quarter"], q["period_start"], q["period_end"])
                    for q in qs] for t, qs in cal.items()}
    tickers = [r[0] for r in con.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall()]
    year = shown_calendar_year({t: python_calendar(quarters.get(t, []), q_values.get(t, {}))
                                for t in tickers}, len(tickers))
    # Fiscal years: every year the warehouse stores a fact for (a year with
    # no traced value at all has none of the parts either).
    stored = con.execute("SELECT ticker, fiscal_year FROM mart.fundamentals_wide").fetchall()
    annual: dict[str, dict[int, dict[str, float]]] = {}
    for t, y in stored:
        annual.setdefault(t, {})[y] = values.get(t, {}).get(y, {})
    expected = {t: python_dupont(annual.get(t, {}), quarters.get(t, []), q_values.get(t, {}), year)
                for t in tickers}
    cols = ", ".join(DUPONT_PARTS)
    seen = set()
    for ticker, period, flag, *got in con.execute(
            f"SELECT ticker, period, negative_average_equity, {cols} FROM mart.ratios_dupont "
            "ORDER BY ALL").fetchall():
        seen.add((ticker, period))
        exp = expected.get(ticker, {}).get(period)
        if exp is None:
            fam.add(False, ticker=ticker, period=period, part="row",
                    problem="a row in SQL with no period in Python")
            continue
        fam.add(exp["negative_average_equity"] == flag, ticker=ticker, period=period,
                part="negative_average_equity", sql=flag, raw=exp["negative_average_equity"])
        for name, sql in zip(DUPONT_PARTS, got):
            py = exp[name]
            ok = (sql is None and py is None) or (
                sql is not None and py is not None and abs(sql - py) <= 1e-9 * max(1.0, abs(py)))
            fam.add(ok, ticker=ticker, period=period, part=name, sql=sql, raw=py)
    for t, periods in expected.items():
        for period in sorted(set(periods) - {p for tt, p in seen if tt == t}):
            fam.add(False, ticker=t, period=period, part="row",
                    problem="a period in Python with no row in SQL")
    return fam


def quality_checks(con, values: dict[str, dict[int, dict[str, float]]]) -> Family:
    """Every Piotroski signal, the score and its count, every Altman term, the
    Z-score, its variant and zone, the market value of equity and both Sloan
    accrual ratios, every Beneish index, the M-score and its flag of
    mart.quality_scores, missing ones included, against
    bench.python_quality on the annual values traced to the raw 10-K rows,
    the cover-page counts of raw.cover_shares, the closes of raw.prices and
    the splits of raw.stock_splits; a company-year on one side only fails."""
    fam = Family("quality", "measure")
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    ends: dict[str, dict[int, object]] = {}
    for t, y, e in con.execute("SELECT ticker, fiscal_year, period_end FROM mart.fundamentals_wide"
                               ).fetchall():
        ends.setdefault(t, {})[y] = e
    cover: dict[str, list[tuple]] = {}
    for t, *r in con.execute("SELECT ticker, as_of, shares, accession, form, filed, share_class, "
                             "factor FROM raw.cover_shares").fetchall():
        cover.setdefault(t, []).append(tuple(r))
    closes: dict[str, list[tuple]] = {}
    for t, d, c in con.execute("SELECT symbol, date, close FROM raw.prices "
                               "WHERE asset_class = 'stock' ORDER BY symbol, date").fetchall():
        closes.setdefault(t, []).append((d, c))
    splits: dict[str, list[tuple]] = {}
    for t, d, r in con.execute("SELECT symbol, date, ratio FROM raw.stock_splits").fetchall():
        splits.setdefault(t, []).append((d, r))
    expected = {t: python_quality(values.get(t, {}), e, sic.get(t), cover_counts(cover.get(t, [])),
                                  closes.get(t, []), splits.get(t, []))
                for t, e in ends.items()}
    exact = PIOTROSKI + ("f_score", "f_signals", "z_model", "z_zone", "m_flag")
    cols = ", ".join(exact + QUALITY_FIGURES)
    seen = set()
    for ticker, year, *got in con.execute(
            f"SELECT ticker, fiscal_year, {cols} FROM mart.quality_scores ORDER BY ALL").fetchall():
        seen.add((ticker, year))
        exp = expected.get(ticker, {}).get(year)
        if exp is None:
            fam.add(False, ticker=ticker, fiscal_year=year, measure="row",
                    problem="a row in SQL with no year in Python")
            continue
        for name, sql in zip(exact + QUALITY_FIGURES, got):
            py = exp[name]
            if name in exact:
                ok = sql == py
            else:
                ok = (sql is None and py is None) or (
                    sql is not None and py is not None and abs(sql - py) <= 1e-9 * max(1.0, abs(py)))
            fam.add(ok, ticker=ticker, fiscal_year=year, measure=name, sql=sql, raw=py)
    for t, years in expected.items():
        for y in sorted(set(years) - {yy for tt, yy in seen if tt == t}):
            fam.add(False, ticker=t, fiscal_year=y, measure="row",
                    problem="a year in Python with no row in SQL")
    return fam


def working_capital_checks(con, values: dict[str, dict[int, dict[str, float]]]) -> Family:
    """Every DSO, DIO, DPO, cash conversion cycle and average balance of
    mart.working_capital, missing ones included, against
    bench.python_working_capital on the annual values traced to the raw 10-K
    rows; a company-year on one side only fails."""
    fam = Family("working_capital", "measure")
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    years: dict[str, set[int]] = {}
    for t, y in con.execute("SELECT ticker, fiscal_year FROM mart.fundamentals_wide").fetchall():
        years.setdefault(t, set()).add(y)
    expected = {t: python_working_capital(values.get(t, {}), ys, sic.get(t))
                for t, ys in years.items()}
    names = WORKING_CAPITAL_DAYS + WORKING_CAPITAL_FIGURES
    seen = set()
    for ticker, year, *got in con.execute(
            f"SELECT ticker, fiscal_year, {', '.join(names)} FROM mart.working_capital "
            "ORDER BY ALL").fetchall():
        seen.add((ticker, year))
        exp = expected.get(ticker, {}).get(year)
        if exp is None:
            fam.add(False, ticker=ticker, fiscal_year=year, measure="row",
                    problem="a row in SQL with no year in Python")
            continue
        for name, sql in zip(names, got):
            py = exp[name]
            ok = (sql is None and py is None) or (
                sql is not None and py is not None and abs(sql - py) <= 1e-9 * max(1.0, abs(py)))
            fam.add(ok, ticker=ticker, fiscal_year=year, measure=name, sql=sql, raw=py)
    for t, ys in expected.items():
        for y in sorted(set(ys) - {yy for tt, yy in seen if tt == t}):
            fam.add(False, ticker=t, fiscal_year=y, measure="row",
                    problem="a year in Python with no row in SQL")
    return fam


def capital_allocation_checks(con, values: dict[str, dict[int, dict[str, float]]],
                              facts: list[dict]) -> Family:
    """Every bar and yield of mart.capital_allocation, missing ones included,
    against bench.python_capital_allocation on the annual values traced to
    the raw 10-K rows; a company-year on one side only fails."""
    fam = Family("capital_allocation", "measure")
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    ends: dict[str, dict[int, date]] = {}
    for f in facts:
        end = f["period_end"] if isinstance(f["period_end"], date) else \
            date.fromisoformat(str(f["period_end"]))
        by_year = ends.setdefault(f["ticker"], {})
        by_year[f["fiscal_year"]] = max(by_year.get(f["fiscal_year"], end), end)
    months: dict[str, list] = {}
    for t, m, cap in con.execute("SELECT ticker, month_end, market_cap FROM mart.multiples_history "
                                 "ORDER BY ticker, month_end").fetchall():
        months.setdefault(t, []).append((m, cap))
    expected = {t: python_capital_allocation(values.get(t, {}), set(by_year), sic.get(t), by_year,
                                             months.get(t, []))
                for t, by_year in ends.items()}
    names = CAPITAL_ALLOCATION_BARS + CAPITAL_ALLOCATION_YIELDS
    seen = set()
    for ticker, year, *got in con.execute(
            f"SELECT ticker, fiscal_year, {', '.join(names)} FROM mart.capital_allocation "
            "ORDER BY ALL").fetchall():
        seen.add((ticker, year))
        exp = expected.get(ticker, {}).get(year)
        if exp is None:
            fam.add(False, ticker=ticker, fiscal_year=year, measure="row",
                    problem="a row in SQL with no year in Python")
            continue
        for name, sql in zip(names, got):
            py = exp[name]
            tol = USD_TOL if name.startswith("to_") else 1e-12
            ok = (sql is None and py is None) or (
                sql is not None and py is not None and abs(sql - py) <= tol)
            fam.add(ok, ticker=ticker, fiscal_year=year, measure=name, sql=sql, raw=py)
    for t, by_year in expected.items():
        for y in sorted(set(by_year) - {yy for tt, yy in seen if tt == t}):
            fam.add(False, ticker=t, fiscal_year=y, measure="row",
                    problem="a year in Python with no row in SQL")
    return fam


# Columns of mart.economic_profit the economic_profit family recomputes.
ECONOMIC_PROFIT_MEASURES = ("nopat", "average_invested_capital", "roic", "risk_free",
                            "risk_free_date", "beta", "close", "close_date", "market_equity",
                            "cost_of_debt", "tax_rate", "debt_weight", "wacc", "economic_profit")


def _raw_closes(path: Path) -> list[tuple[str, float]]:
    if not path.exists():
        return []
    with path.open() as fh:
        return sorted((r["date"], float(r["close"])) for r in csv.DictReader(fh) if r["close"])


def _raw_ten_year_series(extract_dir: Path) -> list[tuple[str, float]]:
    out = []
    for p in sorted((extract_dir / "treasury").glob("*.csv")):
        with p.open() as fh:
            for rec in csv.DictReader(fh):
                if rec.get("10 Yr"):
                    out.append((datetime.strptime(rec["Date"], "%m/%d/%Y").date().isoformat(),
                                float(rec["10 Yr"]) / 100))
    return sorted(out)


def _last_on_or_before(series: list[tuple[str, float]], day: str) -> tuple[str, float] | None:
    best = None
    for d, v in series:
        if d > day:
            break
        best = (d, v)
    return best


def raw_beta_at(stock: list[tuple[str, float]], market: list[tuple[str, float]], day: str,
                months: int = 60) -> float | None:
    """The beta from the raw closes dated on or before `day` (written again
    here): the last close of each calendar month, returns over consecutive
    months both cover, the last `months`, sample covariance / sample variance;
    None when fewer are stored."""
    def ends(rows):
        out = {}
        for d, c in rows:
            if d <= day:
                out[d[:7]] = c
        return out
    s, m = ends(stock), ends(market)
    keys = sorted(set(s) & set(m))
    rets = []
    for a, b in zip(keys, keys[1:]):
        ya, ma = int(a[:4]), int(a[5:])
        if (int(b[:4]), int(b[5:])) == ((ya + 1, 1) if ma == 12 else (ya, ma + 1)):
            rets.append((s[b] / s[a] - 1, m[b] / m[a] - 1))
    rets = rets[-months:]
    if len(rets) < months:
        return None
    n = len(rets)
    xs, ys = [r[0] for r in rets], [r[1] for r in rets]
    mx, my = sum(xs) / n, sum(ys) / n
    var = sum((y - my) ** 2 for y in ys) / (n - 1)
    if var <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in rets) / (n - 1) / var


def raw_economic_profit(ticker: str, years: dict[int, dict[str, float]], ends: dict[int, date],
                        sic: int | None, treasury: list[tuple[str, float]],
                        extract_dir: Path) -> dict[int, dict]:
    """Every fiscal year's ROIC, WACC and economic profit from the raw 10-K
    values, raw Treasury and price files and raw cover-page counts, by the
    rules in the mart's header, written again here."""
    if sic is not None and 6000 <= sic <= 6799:
        return {y: {k: None for k in ECONOMIC_PROFIT_MEASURES} for y in ends}
    stock = _raw_closes(extract_dir / "prices" / f"{ticker}.csv")
    market = _raw_closes(extract_dir / "prices" / "SPY.csv")
    cover = share_classes.cover_rows(extract_dir, ticker)
    split_file = extract_dir / "prices" / f"{ticker}_splits.json"
    splits = [(sp["date"], sp["numerator"] / sp["denominator"])
              for sp in (json.loads(split_file.read_text()) if split_file.exists() else [])]
    clip = lambda x, lo, hi: min(max(x, lo), hi)   # noqa: E731
    out = {}
    for y, end in ends.items():
        day = end.isoformat()
        v, prev = years.get(y, {}), years.get(y - 1) if (y - 1) in ends else None
        g = v.get
        row: dict = {k: None for k in ECONOMIC_PROFIT_MEASURES}

        def capital(d):
            if d is None or any(d.get(k) is None for k in ("equity", "long_term_debt",
                                                           "short_term_debt", "cash")):
                return None
            return d["equity"] + d["long_term_debt"] + d["short_term_debt"] - d["cash"]

        def debt(d):
            if d is None or d.get("long_term_debt") is None or d.get("short_term_debt") is None:
                return None
            return d["long_term_debt"] + d["short_term_debt"]

        oi, tax, pre = g("operating_income"), g("income_tax"), g("pretax_income")
        eff = tax / pre if tax is not None and pre is not None and pre > 0 else None
        nopat = oi * (1 - eff) if oi is not None and eff is not None else None
        ic, ic0 = capital(v), capital(prev)
        avg = (ic + ic0) / 2 if ic is not None and ic0 is not None else None
        roic = nopat / avg if nopat is not None and avg is not None and avg > 0 else None
        row.update(nopat=nopat if roic is not None else None,
                   average_invested_capital=avg if roic is not None else None, roic=roic)
        rf = _last_on_or_before(treasury, day)
        close = _last_on_or_before(stock, day)
        b = raw_beta_at(stock, market, day) if stock else None
        beta = 1.0 if b is None else clip(b, 0.0, 2.5)
        t = STATUTORY_TAX if eff is None else clip(eff, 0.0, 0.40)
        d1, d0 = debt(v), debt(prev)
        avg_debt = d1 if d0 is None else (None if d1 is None else (d1 + d0) / 2)
        interest = g("interest_expense")
        kd = None
        if rf is not None:
            if interest is None or (d1 is not None and avg_debt <= 0):
                kd = clip(rf[1] + DEBT_SPREAD, 0.0, 0.15)
            elif d1 is not None:
                kd = clip(interest / avg_debt, 0.0, 0.15)
        sh = mh.raw_shares_on(cover, day)
        mkt = None
        if close is not None and sh is not None:
            factor = 1.0
            for sd, ratio in splits:
                if sd > sh["end"]:
                    factor *= ratio
            mkt = close[1] * float(sh["val"]) * factor
        e = mkt if mkt is not None else (g("equity") if (g("equity") or 0) > 0 else None)
        w = clip(d1 / (d1 + e), 0.0, 0.90) if d1 is not None and e is not None else None
        wacc = None
        if rf is not None and w is not None and kd is not None:
            ke = rf[1] + beta * 0.05
            wacc = (1 - w) * ke + w * kd * (1 - t)
        row.update(risk_free=rf[1] if rf else None, risk_free_date=rf[0] if rf else None,
                   beta=beta, close=close[1] if close else None,
                   close_date=close[0] if close else None, market_equity=mkt,
                   cost_of_debt=kd if wacc is not None else None, tax_rate=t,
                   debt_weight=w if wacc is not None else None, wacc=wacc,
                   economic_profit=(roic - wacc) * avg if roic is not None and wacc is not None
                   else None)
        out[y] = row
    return out


def economic_profit_checks(con, values: dict[str, dict[int, dict[str, float]]], facts: list[dict],
                           extract_dir: Path = config.EXTRACT_DIR) -> Family:
    """Every row of mart.economic_profit against raw_economic_profit: NOPAT,
    average invested capital and ROIC from the raw 10-K values; the yield and
    its date, beta, close and its date, market value, cost of debt, tax rate,
    debt weight and WACC from the raw Treasury, price, split and cover-page
    files cut at the fiscal year end; and economic profit. Missing must be
    missing in both; a company-year on one side only fails."""
    fam = Family("economic_profit", "measure")
    sic = {t: (int(s) if s and str(s).isdigit() else None)
           for t, s in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()}
    ends: dict[str, dict[int, date]] = {}
    for f in facts:
        end = f["period_end"] if isinstance(f["period_end"], date) else \
            date.fromisoformat(str(f["period_end"]))
        by_year = ends.setdefault(f["ticker"], {})
        by_year[f["fiscal_year"]] = max(by_year.get(f["fiscal_year"], end), end)
    treasury = _raw_ten_year_series(extract_dir)
    expected = {t: raw_economic_profit(t, values.get(t, {}), by_year, sic.get(t), treasury,
                                       extract_dir)
                for t, by_year in ends.items()}
    cur = con.execute(f"SELECT ticker, fiscal_year, {', '.join(ECONOMIC_PROFIT_MEASURES)}, "
                      "roic_reason, wacc_reason FROM mart.economic_profit ORDER BY ALL")
    seen = set()
    for ticker, year, *got in cur.fetchall():
        seen.add((ticker, year))
        exp = expected.get(ticker, {}).get(year)
        if exp is None:
            fam.add(False, ticker=ticker, fiscal_year=year, measure="row",
                    problem="a row in SQL with no year in raw")
            continue
        *got, roic_reason, wacc_reason = got
        sql = dict(zip(ECONOMIC_PROFIT_MEASURES, got))
        # The mart keeps the inputs of a year whose ROIC or WACC is missing;
        # only the figures it prints are compared there.
        if roic_reason is not None:
            sql.update(nopat=None, average_invested_capital=None)
        if wacc_reason is not None:
            sql.update(cost_of_debt=None, debt_weight=None)
        if sic.get(ticker) is not None and 6000 <= sic[ticker] <= 6799:
            sql = {k: None for k in sql} | {"roic": sql["roic"], "wacc": sql["wacc"],
                                             "economic_profit": sql["economic_profit"]}
        for name in ECONOMIC_PROFIT_MEASURES:
            a, b = sql[name], exp[name]
            if name.endswith("_date"):
                ok = (a is None and b is None) or (a is not None and str(a) == b)
            else:
                tol = USD_TOL if name in ("nopat", "average_invested_capital", "market_equity",
                                          "economic_profit") else 1e-12
                ok = _close_enough(a, b, tol)
            fam.add(ok, ticker=ticker, fiscal_year=year, measure=name, sql=a if not
                    isinstance(a, date) else str(a), raw=b)
    for t, by_year in expected.items():
        for y in sorted(set(by_year) - {yy for tt, yy in seen if tt == t}):
            fam.add(False, ticker=t, fiscal_year=y, measure="row",
                    problem="a year in raw with no row in SQL")
    return fam


def ttm_valuation_checks(con, fam: Family, values, extract_dir: Path,
                         raw_facts: dict[str, RawFacts] | None = None,
                         annual_values: dict | None = None) -> None:
    """The snapshot's TTM multiples of the priced companies, from the raw close,
    the raw cover-page shares and the quarterly values rebuilt from raw; the
    bridge lines beyond debt and cash from the latest 10-K's raw values."""
    cal = _calendar(con)
    raw_facts = raw_facts or load_raw(extract_dir)
    splits = raw_splits(extract_dir)
    for t, fy_last, price, end, ev, pe, ev_ebit, fcf_yield in con.execute(
            "SELECT ticker, fiscal_year, price, CAST(ttm_period_end AS VARCHAR), enterprise_value_ttm, "
            "pe_ttm, ev_ebit_ttm, fcf_yield_ttm FROM mart.valuation_snapshot ORDER BY ticker"
    ).fetchall():
        close, _ = _close(extract_dir / "prices" / f"{t}.csv")
        cov = raw_cover_shares(raw_facts[t], splits.get(t, []))
        qs = cal.get(t, [])
        last = max(qs, key=lambda q: q["period_end"]) if qs else None
        exp = python_ttm_ratios([(q["fiscal_year"], q["fiscal_quarter"], q["period_start"],
                                  q["period_end"]) for q in qs], values.get(t, {}))
        key = (last["fiscal_year"], last["fiscal_quarter"]) if last else None
        bal = values.get(t, {}).get(key, {})
        m = close * cov[0] * cov[2] if cov else None
        debt = (bal["long_term_debt"] + bal["short_term_debt"]
                if bal.get("long_term_debt") is not None and bal.get("short_term_debt") is not None
                else None)
        # The other bridge lines come from the latest 10-K (the 10-Q extract holds none).
        other = raw_other_claims((annual_values or {}).get(t, {}).get(fy_last, {}))
        e = (m + debt - bal["cash"] + other if m is not None and debt is not None
             and bal.get("cash") is not None else None)
        ni = exp.get((*key, "net_income")) if key else None
        oi = exp.get((*key, "operating_income")) if key else None
        fcf = exp.get((*key, "free_cash_flow")) if key else None
        expect = {"ttm_period_end": (end, last["period_end"] if last else None),
                  "enterprise_value_ttm": (ev, e),
                  "pe_ttm": (pe, m / ni if m is not None and ni else None),
                  "ev_ebit_ttm": (ev_ebit, e / oi if e is not None and oi else None),
                  "fcf_yield_ttm": (fcf_yield, fcf / m if fcf is not None and m else None)}
        for k, (app, want) in expect.items():
            ok = app == want if k == "ttm_period_end" else _close_enough(app, want, 1e-6)
            fam.add(ok, ticker=t, input=k, app=app, raw=want)


# ============================================================ revision checks
SPLIT_TOL = 0.01            # a split ratio must hold within 1%
MAX_WHOLE_SPLIT = 50        # x 1,000 or / 1,000,000 is a scale error, not a split
EPS_CENT = 0.005            # half a cent: the rounding of an EPS printed to the cent


def raw_year_ends(raw: RawFacts) -> set[str]:
    """Dates that end a full-year flow in a 10-K, under any dictionary tag: a
    balance-sheet figure counts only on one of these."""
    ends = set()
    for c in CONCEPTS:
        if c.kind != "duration":
            continue
        for tag in c.tags:
            for r in raw.rows(tag, c.unit):
                if r.get("start") and MIN_YEAR_DAYS <= (
                        date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days <= MAX_YEAR_DAYS:
                    ends.add(r["end"])
    return ends


def raw_reports(raw: RawFacts, concept: str, tag: str, fiscal_year: int,
                year_ends: set[str]) -> list[dict]:
    """Every 10-K row of this tag that reports this concept's fiscal year."""
    c = CONCEPTS_BY_KEY[concept]
    out = []
    for r in raw.rows(tag, c.unit):
        if fy_label(r["end"]) != fiscal_year:
            continue
        if c.kind == "duration":
            if not r.get("start") or not MIN_YEAR_DAYS <= (
                    date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days <= MAX_YEAR_DAYS:
                continue
        elif r["end"] not in year_ends:
            continue
        out.append(r)
    return out


def raw_splits(extract_dir: Path) -> dict[str, list[tuple[str, float]]]:
    """{symbol: [(date, new shares per old share)]} from the raw split files."""
    out: dict[str, list[tuple[str, float]]] = {}
    for p in sorted((extract_dir / "prices").glob("*_splits.json")):
        out[p.stem.removesuffix("_splits")] = [
            (s["date"], s["numerator"] / s["denominator"]) for s in json.loads(p.read_text())]
    return out


def split_match(concept: str, first: float, latest: float, first_filed: str, latest_filed: str,
                splits: list[tuple[str, float]]) -> tuple[float, str] | None:
    """The split ratio r that turns the first value into the latest (shares x r,
    EPS / r) by the price split checks or a whole number, or None."""
    if concept not in ("shares_diluted", "eps_diluted") or first == latest:
        return None
    if concept == "shares_diluted":
        r = latest / first if first else None
    else:
        r = first / latest if latest else None
    if r is None or r <= 0:
        return None
    known = [ratio for day, ratio in splits if first_filed < day <= latest_filed]
    if known:
        k = 1.0
        for ratio in known:
            k *= ratio
        if abs(r / k - 1) <= SPLIT_TOL:
            return k, "price split check"
    whole = float(round(r)) if r >= 1 else 1 / round(1 / r)
    if 2 <= max(whole, 1 / whole) <= MAX_WHOLE_SPLIT and abs(r / whole - 1) <= SPLIT_TOL:
        return whole, "whole-number ratio"
    return None


def revision_checks(con, raw: dict[str, RawFacts], extract_dir: Path) -> Family:
    fam = Family("revision", "concept")
    splits = raw_splits(extract_dir)
    cur = con.execute("SELECT * FROM mart.revisions ORDER BY ticker, concept, fiscal_year")
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    year_ends = {t: raw_year_ends(raw[t]) for t in {r["ticker"] for r in rows}}
    expected: dict[tuple[str, str, int], dict] = {}
    for row in rows:
        reports = raw_reports(raw[row["ticker"]], row["concept"], row["tag"], row["fiscal_year"],
                              year_ends[row["ticker"]])
        if not reports:
            expected[(row["ticker"], row["concept"], row["fiscal_year"])] = None
            continue
        first = min(reports, key=lambda r: (r["filed"], r["accn"]))
        last = max(reports, key=lambda r: (r["filed"], r["accn"]))
        fv, lv = float(first["val"]), float(last["val"])
        match = split_match(row["concept"], fv, lv, first["filed"], last["filed"],
                            splits.get(row["ticker"], []))
        expected[(row["ticker"], row["concept"], row["fiscal_year"])] = {
            "first_value": fv, "first_accession": first["accn"], "first_filed": first["filed"],
            "latest_value": lv, "latest_accession": last["accn"], "latest_filed": last["filed"],
            "filings": len({r["accn"] for r in reports}), "change_amount": lv - fv,
            "change_pct": (lv - fv) / abs(fv) if fv else None, "match": match}
    # EPS whose own ratio is off by its rounding: the split of the same year's
    # share count, when EPS / r is within half a cent on each printed figure.
    for (ticker, concept, year), e in expected.items():
        if e is None or concept != "eps_diluted" or e["match"] or e["first_value"] == e["latest_value"]:
            continue
        shares = expected.get((ticker, "shares_diluted", year))
        if shares and shares["match"]:
            r = shares["match"][0]
            if abs(e["first_value"] / r - e["latest_value"]) <= EPS_CENT * (1 / r + 1) + 1e-9:
                e["match"] = (r, "same year's share count")
    for row in rows:
        e = expected[(row["ticker"], row["concept"], row["fiscal_year"])]
        where = {"ticker": row["ticker"], "concept": row["concept"],
                 "fiscal_year": row["fiscal_year"], "tag": row["tag"]}
        if e is None:
            fam.add(False, **where, problem="no raw 10-K row for this tag and fiscal year")
            continue
        kind = ("unchanged" if e["first_value"] == e["latest_value"]
                else "stock_split" if e["match"] else "other")
        want = {**{k: e[k] for k in ("first_value", "first_accession", "first_filed",
                                     "latest_value", "latest_accession", "latest_filed",
                                     "filings", "change_amount")},
                "revision_kind": kind, "split_ratio": e["match"][0] if e["match"] else None,
                "split_basis": e["match"][1] if e["match"] else None}
        # Values are the filed numbers themselves and the change one subtraction,
        # so they must agree exactly; the percent change, and a split ratio that
        # is a product of several fractional ratios (Southern Copper's stock
        # dividends), to 1e-12.
        def same(k, v):
            if k == "split_ratio" and row[k] is not None and v is not None:
                return abs(row[k] - v) <= 1e-12 * abs(v)
            return row[k] == v
        problems = [f"{k}: mart {row[k]!r}, raw {v!r}" for k, v in want.items() if not same(k, v)]
        if (row["change_pct"] is None) != (e["change_pct"] is None) or (
                e["change_pct"] is not None and abs(row["change_pct"] - e["change_pct"]) > 1e-12):
            problems.append(f"change_pct: mart {row['change_pct']!r}, raw {e['change_pct']!r}")
        fam.add(not problems, **where, problem="; ".join(problems) or None)
    return fam


HISTORY_INPUTS = ("close", "revenue", "operating_income", "net_income", "total_debt", "cash",
                  "other_claims", "shares", "split_factor", "market_cap", "enterprise_value")


def raw_histories(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, list[dict]]:
    """Every company's month-end multiples recomputed from the raw files."""
    return {t: mh.recompute(t, extract_dir) for t in config.COMPANIES}


def multiples_history_checks(con, histories: dict[str, list[dict]]) -> Family:
    """mart.multiples_history against multiples_history.recompute, row by row."""
    fam = Family("multiples_history", "item")
    for t in config.COMPANIES:
        stored = {r["month_end"].isoformat(): r for r in mh.history(con, t)}
        raw_rows = histories[t]
        for extra in sorted(set(stored) - {r["month_end"] for r in raw_rows}):
            fam.add(False, item="inputs", ticker=t, month_end=extra,
                    problem="month end in the mart, not in the raw price file")
        for r in raw_rows:
            m = stored.get(r["month_end"])
            where = {"ticker": t, "month_end": r["month_end"]}
            if m is None:
                fam.add(False, item="inputs", **where, problem="month end missing from the mart")
                continue
            problems = [f"{k}: mart {m[k]!r}, raw {r.get(k)!r}" for k in HISTORY_INPUTS
                        if not _close_enough(m[k], r.get(k), 0.0)]
            if m["basis"] != r["basis"] or (m["period_end"].isoformat() if m["period_end"] else None) \
                    != r["period_end"]:
                problems.append(f"basis: mart {m['basis']} {m['period_end']}, "
                                f"raw {r['basis']} {r['period_end']}")
            if (m["shares_as_of"].isoformat() if m["shares_as_of"] else None) != r["shares_as_of"]:
                problems.append(f"shares_as_of: mart {m['shares_as_of']}, raw {r['shares_as_of']}")
            fam.add(not problems, item="inputs", **where, problem="; ".join(problems) or None)
            for key, _ in mh.MULTIPLES:
                ok = _close_enough(m[key], r[key], 0.0)
                fam.add(ok, item=key, **where,
                        problem=None if ok else f"mart {m[key]!r}, raw {r[key]!r}")
    return fam


# ============================================================ the screen test
SCREEN_TOL = 1e-9           # relative
SCREEN_MONTHS = {"monthly": range(1, 13), "quarterly": (3, 6, 9, 12), "yearly": (3,)}


def raw_total_return(ticker: str, extract_dir: Path) -> dict[str, float]:
    """The total return index on every raw close, dividends reinvested at the
    ex-date close, multiplied up day by day."""
    paid: dict[str, float] = {}
    for d, amount in raw_ex_dividends(ticker, extract_dir):
        paid[d] = paid.get(d, 0.0) + amount
    index, level, previous = {}, 1.0, None
    for d, close in _raw_closes(extract_dir / "prices" / f"{ticker}.csv"):
        if previous is not None:
            level *= (close + paid.get(d, 0.0)) / previous
        index[d], previous = level, close
    return index


def raw_thirds(values: dict[str, float]) -> dict[str, tuple[int, int]]:
    """ticker -> (rank, third), cheapest first; a remainder of one or two
    companies goes to the cheaper thirds."""
    order = sorted(values, key=lambda t: (values[t], t))
    size, over = divmod(len(order), 3)
    first = size + (over > 0)
    second = first + size + (over > 1)
    return {t: (i + 1, 1 if i < first else 2 if i < second else 3) for i, t in enumerate(order)}


def raw_screen(ranks: dict[str, dict[str, tuple[int, int]]], index: dict[str, dict[str, float]],
               after: dict[str, str], frequency: str, cost_bps: float, min_ranked: int
               ) -> tuple[list[tuple[str, dict[str, float]]], dict[str, list[float]]]:
    """The four groups played in dollars from 100 each: at a rebalance each
    group is sold down or bought up to equal dollar amounts and pays the cost
    on every dollar traded; between rebalances each holding follows its own
    index. Returns the values at each mark after the first (before that day's
    trading) and the share of each group replaced at each rebalance but the first."""
    days = sorted(ranks)
    turns = [d for d in days if int(d[5:7]) in SCREEN_MONTHS[frequency]]
    short = [d for d in turns if len(ranks[d]) < min_ranked]
    turns = [d for d in turns if not short or d > short[-1]]
    held: dict[str, dict[str, float]] = {g: {} for g in ("1", "2", "3", "all")}
    value = {g: 100.0 for g in held}
    marks, replaced = [], {g: [] for g in held}
    for d, following in zip(days, days[1:]):
        if d < turns[0] or d >= turns[-1]:
            continue
        if d in turns:
            for g in held:
                group = [t for t, (_, third) in ranks[d].items() if g in ("all", str(third))]
                target = value[g] / len(group)
                dollars = sum(abs((target if t in group else 0.0) - held[g].get(t, 0.0))
                              for t in {*group, *held[g]})
                if held[g]:
                    replaced[g].append(dollars / value[g] / 2)
                left = value[g] - cost_bps / 10_000 * dollars
                held[g] = {t: left / len(group) for t in group}
        for g in held:
            held[g] = {t: usd * index[t][after[following]] / index[t][after[d]]
                       for t, usd in held[g].items()}
            value[g] = sum(held[g].values())
        marks.append((after[following], dict(value)))
    return marks, replaced


def _screen_gap(marks: list[tuple[str, dict[str, float]]]) -> tuple[float, float]:
    """The average monthly return of the cheapest third less the most
    expensive third's, and its t-statistic."""
    def returns(g: str) -> list[float]:
        v = [100.0] + [m[g] for _, m in marks]
        return [b / a - 1 for a, b in zip(v, v[1:])]
    gaps = [a - b for a, b in zip(returns("1"), returns("3"))]
    mean = statistics.fmean(gaps)
    return mean, mean / (statistics.stdev(gaps) / len(gaps) ** 0.5)


def screen_checks(con, histories: dict[str, list[dict]],
                  extract_dir: Path = config.EXTRACT_DIR) -> Family:
    """The Screener's 'Test this screen' again from the raw files, apart from
    its SQL and screen_backtest.py: every company's place at every ranking
    date, every holding return, every monthly value of the four groups on the
    three multiples and three frequencies, and the figures printed from them."""
    from . import screen_backtest as sb
    fam = Family("screen", "item")

    def near(a, b) -> bool:
        return a is not None and b is not None and abs(a - b) <= SCREEN_TOL * max(1.0, abs(b))

    index = {t: raw_total_return(t, extract_dir) for t in histories}
    trading = sorted({d for days in index.values() for d in days})
    after = {a: b for a, b in zip(trading, trading[1:]) if a[:7] != b[:7]}    # month end -> next day
    by_day = {(t, r["month_end"]): r for t, rows in histories.items() for r in rows}
    stored = {(m, d, t): rest for m, d, t, *rest in con.execute(
        "SELECT multiple, CAST(rank_date AS VARCHAR), ticker, value, rank, third, ranked_companies, "
        "CAST(start_date AS VARCHAR), reason FROM mart.screen_ranks").fetchall()}
    held = {(m, f, d, t): rest for m, f, d, t, *rest in con.execute(
        "SELECT multiple, frequency, CAST(rank_date AS VARCHAR), ticker, CAST(end_date AS VARCHAR), "
        "third, holding_return FROM mart.screen_holdings").fetchall()}
    for multiple, _ in mh.MULTIPLES:
        ranks: dict[str, dict[str, tuple[int, int]]] = {}
        for d in after:
            values = {t: v for t in histories
                      if (v := by_day.get((t, d), {}).get(multiple)) is not None}
            ranks[d] = raw_thirds(values)
            for t in histories:
                value, rank, third, n, start, reason = stored.pop((multiple, d, t), [None] * 6)
                ok = ((rank, third) == ranks[d].get(t, (None, None)) and n == len(values)
                      and start == after[d] and (reason is None) == (t in values)
                      and (t not in values or near(value, values[t]))
                      and str(reason).startswith("not listed yet") == (min(index[t], default="") > d))
                fam.add(ok, item="member", multiple=multiple, date=d, ticker=t,
                        app=[value, rank, third, reason], raw=ranks[d].get(t))
        for frequency, _ in sb.FREQUENCIES:
            turns = [d for d in sorted(ranks) if int(d[5:7]) in SCREEN_MONTHS[frequency]]
            for d, following in zip(turns, turns[1:]):
                for t, (_, third) in ranks[d].items():
                    want = index[t][after[following]] / index[t][after[d]] - 1
                    end, got_third, got = held.pop((multiple, frequency, d, t), [None] * 3)
                    fam.add(end == after[following] and got_third == third and near(got, want),
                            item="holding return", multiple=multiple, frequency=frequency, date=d,
                            ticker=t, app=got, raw=want)
            r = sb.run(con, multiple, frequency)
            marks, replaced = raw_screen(ranks, index, after, frequency, sb.DEFAULT_COST, sb.MIN_RANKED)
            where = {"multiple": multiple, "frequency": frequency}
            app = {(str(m.end), g): v for m in r.months for g, v in m.values.items()}
            for d, values in marks:
                for g, v in values.items():
                    got = app.pop((d, g), None)
                    fam.add(near(got, v), item="monthly value", **where, date=d, group=g, app=got, raw=v)
            for (d, g), got in app.items():
                fam.add(False, item="monthly value", **where, date=d, group=g, app=got, raw=None)
            double, _ = raw_screen(ranks, index, after, frequency, 2 * sb.DEFAULT_COST, sb.MIN_RANKED)
            for gap, played in ((r.gap, marks), (r.gap_double, double)):
                mean, t = _screen_gap(played)
                fam.add(near(gap.mean, mean) and near(gap.t, t) and gap.n == len(played),
                        item="difference", **where, app=[gap.mean, gap.t, gap.n],
                        raw=[mean, t, len(played)])
            for g in replaced:
                curve = [100.0] + [v[g] for _, v in marks]
                fall = min(v / max(curve[:i + 1]) - 1 for i, v in enumerate(curve))
                turnover = statistics.fmean(replaced[g])
                fam.add(near(r.drawdown(g)[0], fall), item="drawdown", **where, group=g,
                        app=r.drawdown(g)[0], raw=fall)
                fam.add(near(r.turnover(g), turnover), item="turnover", **where, group=g,
                        app=r.turnover(g), raw=turnover)
            # A month ends on the mark that opens the next one, so a year runs
            # from the last mark up to its January's to the next January's.
            opened = [{g: 100.0 for g in replaced}, *(v for _, v in marks)]
            starts = [after[max(d for d in ranks if after[d] < marks[0][0])], *(d for d, _ in marks)][:-1]
            for y in r.years:
                inside = [i for i, s in enumerate(starts) if s[:4] == str(y.year)]
                first, last = opened[inside[0]], opened[inside[-1] + 1]
                want = last["1"] / first["1"] - last["3"] / first["3"]
                fam.add(near(y.gap, want), item="year", **where, date=str(y.year), app=y.gap, raw=want)
    for key in stored:
        fam.add(False, item="member", key=str(key), problem="row in the mart, not in the raw files")
    for key in held:
        fam.add(False, item="holding return", key=str(key), problem="row in the mart, not in the raw files")
    return fam


# ============================================================ warranted multiples
WARRANTED_TOL = 1e-9        # relative for values, absolute for coefficients and residuals
WARRANTED_REASONS = {"ev_ebit": ("operating income not available", "operating income not positive"),
                     "pe_fy": ("diluted EPS not available", "loss: earnings not positive"),
                     "pe_ttm": ("net income not available", "loss: earnings not positive")}


def raw_ex_dividends(ticker: str, extract_dir: Path) -> list[tuple[str, float]]:
    """(ex-date, cash per share on the closes' split basis) from the raw
    dividend file of the price response; empty for a company that paid none."""
    from .dividends import on_close_basis
    path = extract_dir / "prices" / f"{ticker}_dividends.json"
    if not path.exists():
        return []
    split_file = extract_dir / "prices" / f"{ticker}_splits.json"
    splits = json.loads(split_file.read_text()) if split_file.exists() else []
    return [(d["date"], d["amount"]) for d in on_close_basis(ticker, json.loads(path.read_text()), splits)]


def raw_warranted_inputs(ticker: str, extract_dir: Path, raw: RawFacts, facts: list[dict],
                         years: dict[int, dict[str, float]], quarters: list[dict],
                         q_values: dict[tuple[int, int], dict[str, float]],
                         splits: list[tuple[str, float]], finance: bool) -> dict[tuple[str, str], dict]:
    """The regression figures of one company from the raw files, by (basis,
    multiple), in the shape bench.python_warranted takes, with the reason a
    figure of its own leaves it out (None when only the eight-IQR cut can)."""
    price_file = extract_dir / "prices" / f"{ticker}.csv"
    close = _close(price_file)[0] if price_file.exists() else None
    cov = raw_cover_shares(raw, splits)
    shares = cov[0] * cov[2] if cov else None
    cap = close * shares if close is not None and shares is not None else None
    dividends = raw_ex_dividends(ticker, extract_dir)

    def total(*xs):
        return None if None in xs else sum(xs)

    fy = max(years)
    last, before = years[fy], years.get(fy - 1, {})
    ends = {f["fiscal_year"]: str(f["period_end"])[:10] for f in facts
            if f["ticker"] == ticker and f["concept"] in ("total_assets", "equity", "net_income")}
    other = raw_other_claims(last)
    ni = last.get("net_income")
    payout = None
    if ni is not None and ni > 0:
        if last.get("dividends_paid") is not None:
            payout = last["dividends_paid"] / ni
        else:
            start = ends.get(fy - 1) or (date.fromisoformat(ends[fy]) - timedelta(days=365)).isoformat()
            payout = None if any(start < d <= ends[fy] for d, _ in dividends) else 0.0
    eps = last.get("eps_diluted")
    if eps is not None:
        eps /= split_since(splits, raw_eps_filed(facts, raw, ticker, fy))
    net_debt = total(last.get("long_term_debt"), last.get("short_term_debt"),
                     None if last.get("cash") is None else -last["cash"])
    ratios = python_ratios({fy: last, fy - 1: before})

    q = max(quarters, key=lambda r: r["period_end"]) if quarters else None
    key = (q["fiscal_year"], q["fiscal_quarter"]) if q else (0, 0)
    ttm = python_ttm_ratios([(r["fiscal_year"], r["fiscal_quarter"], r["period_start"], r["period_end"])
                             for r in quarters], q_values)
    bal = q_values.get(key, {})
    q_debt = total(bal.get("long_term_debt"), bal.get("short_term_debt"),
                   None if bal.get("cash") is None else -bal["cash"])
    ttm_ni = ttm.get((*key, "net_income"))
    ttm_payout = None
    if ttm_ni is not None and ttm_ni > 0 and shares is not None:
        start = sorted(quarters, key=lambda r: r["period_end"])[-4]["period_start"]
        ttm_payout = sum(a for d, a in dividends if start <= d <= q["period_end"]) * shares / ttm_ni

    def ev_ebit(ebit, debt, equity, roic, growth):
        claims = total(debt, other)
        ev = total(cap, claims)
        capital = total(equity, debt)
        return {"figure": ebit, "claims": claims, "ev": ev, "shares": shares, "basis_per_share": False,
                "multiple": ev / ebit if ev is not None and ebit else None,
                "positive": ebit is not None and ebit > 0 and ev is not None and ev > 0,
                "capital_ok": capital is None or capital > 0, "x1": roic, "x2": growth}

    def pe(earnings, value, per_share, growth, pay):
        return {"figure": earnings, "claims": None, "ev": None, "shares": shares,
                "basis_per_share": per_share,
                "multiple": value / earnings if value is not None and earnings else None,
                "positive": earnings is not None and earnings > 0, "capital_ok": True,
                "x1": growth, "x2": pay}

    out = {("fy", "ev_ebit"): ev_ebit(last.get("operating_income"), net_debt, last.get("equity"),
                                      ratios[(fy, "roic")], ratios[(fy, "revenue_growth")]),
           ("fy", "pe"): pe(eps, close, True, ratios[(fy, "revenue_growth")], payout),
           ("ttm", "ev_ebit"): ev_ebit(ttm.get((*key, "operating_income")), q_debt, bal.get("equity"),
                                       ttm.get((*key, "roic")), ttm.get((*key, "revenue_growth"))),
           ("ttm", "pe"): pe(ttm_ni, cap, False, ttm.get((*key, "revenue_growth")), ttm_payout)}
    for (basis, multiple), c in out.items():
        missing, loss = WARRANTED_REASONS[multiple if multiple == "ev_ebit" else f"pe_{basis}"]
        first, second = (("ROIC not available", "revenue growth not available") if multiple == "ev_ebit"
                         else ("revenue growth not available", "payout not available"))
        # In the order the mart applies them; the eight-IQR cut sits between
        # the two halves and is decided by python_warranted.
        c["finance"] = finance
        c["reason"] = ("finance company (SIC 6000 to 6799)" if finance else
                       "no stored close" if close is None else
                       missing if c["figure"] is None else
                       loss if c["figure"] <= 0 else
                       "no cover-page share count" if c["multiple"] is None and shares is None else
                       "debt or cash not available" if c["multiple"] is None else
                       "enterprise value not positive" if not c["positive"] else None)
        c["input_reason"] = ("ROIC on invested capital that is not positive" if not c["capital_ok"] else
                             first if c["x1"] is None else second if c["x2"] is None else None)
    return out


def warranted_checks(con, values, q_values, facts: list[dict], raw: dict[str, RawFacts],
                     extract_dir: Path = config.EXTRACT_DIR) -> Family:
    """mart.warranted_multiples and mart.warranted_fits, every value recomputed
    from the raw 10-K, 10-Q, price, dividend and split files: the multiple and
    its two explanatory figures, the eight-IQR fences, who is left out and
    why, the coefficients, standard errors, R-squared and n of each fit
    (bench.ols, normal equations in plain Python), the fitted multiple, the
    residual and the value per share."""
    fam = Family("warranted", "measure")
    splits, cal, finance = raw_splits(extract_dir), _calendar(con), finance_filers(extract_dir)
    by_company = {t: raw_warranted_inputs(t, extract_dir, raw[t], facts, values[t], cal.get(t, []),
                                          q_values.get(t, {}), splits.get(t, []), t in finance)
                  for t in config.COMPANIES if values.get(t)}

    def close_enough(app, want, floor: float = 0.0) -> bool:
        if app is None or want is None:
            return app is None and want is None
        return abs(app - want) <= WARRANTED_TOL * max(floor, abs(want))

    stored: dict[tuple[str, str], dict[str, tuple]] = {}
    for basis, multiple, t, *r in con.execute(
            "SELECT basis, multiple, ticker, actual_multiple, input_1, input_2, included, excluded_reason, "
            "fence_low, fence_high, fitted_multiple, residual, value_per_share "
            "FROM mart.warranted_multiples ORDER BY ALL").fetchall():
        stored.setdefault((basis, multiple), {})[t] = tuple(r)
    fits = {(b, m, model): r for b, m, model, *r in con.execute(
        "SELECT basis, multiple, model, n, r_squared, residual_se, intercept, intercept_se, slope_1, "
        "slope_1_se, slope_2, slope_2_se FROM mart.warranted_fits ORDER BY ALL").fetchall()}
    for (basis, multiple), names in ((k, WARRANTED_INPUTS[k[1]]) for k in
                                     (("fy", "ev_ebit"), ("fy", "pe"), ("ttm", "ev_ebit"), ("ttm", "pe"))):
        companies = {t: c[(basis, multiple)] for t, c in by_company.items()}
        want = python_warranted(companies)
        got_rows = stored.pop((basis, multiple), {})
        for t in sorted(set(got_rows) | set(companies)):
            where = {"ticker": t, "basis": basis, "multiple": multiple}
            if t not in got_rows or t not in companies:
                fam.add(False, measure="row", **where, problem="a row on one side only")
                continue
            c, w, g = companies[t], want["rows"][t], got_rows[t]
            low, high = want["fences"]
            reason = c["reason"] or (
                "multiple beyond eight interquartile ranges" if not low <= c["multiple"] <= high
                else c["input_reason"])
            x1 = c["x1"] if c["capital_ok"] else None
            for name, app, exp in (("actual_multiple", g[0], c["multiple"]), (names[0], g[1], x1),
                                   (names[1], g[2], c["x2"]), ("fence_low", g[5], low),
                                   ("fence_high", g[6], high),
                                   ("fitted_multiple", g[7], w["fitted_multiple"]),
                                   ("residual", g[8], w["residual"]),
                                   ("value_per_share", g[9], w["value_per_share"])):
                # Relative, and absolute near zero (a residual or a payout of 0).
                fam.add(close_enough(app, exp, 1.0), measure=name, **where, app=app, raw=exp)
            fam.add(g[3] == w["included"], measure="included", **where, app=g[3], raw=w["included"])
            fam.add(g[4] == reason, measure="excluded_reason", **where, app=g[4], raw=reason)
        for model, k in ((names[0], "1"), (names[1], "2"), (" + ".join(names), "both")):
            f, g = want["fits"][k], fits.pop((basis, multiple, model), None)
            where = {"ticker": "all", "basis": basis, "multiple": multiple, "model": model}
            if f is None or g is None:
                fam.add(f is None and g is None, measure="fit", **where, app=g, raw=f)
                continue
            exp = [f["n"], f["r_squared"], f["residual_se"], f["intercept"], f["intercept_se"]]
            for b, e in zip(f["slopes"], f["slope_ses"]):
                exp += [b, e]
            exp += [None] * (9 - len(exp))
            for name, app, e in zip(("n", "r_squared", "residual_se", "intercept", "intercept_se",
                                     "slope_1", "slope_1_se", "slope_2", "slope_2_se"), g, exp):
                fam.add(close_enough(app, e, 1.0), measure=f"fit {name}", **where, app=app, raw=e)
    for basis, multiple in stored:
        fam.add(False, measure="row", basis=basis, multiple=multiple, problem="an unknown regression")
    for k in fits:
        fam.add(False, measure="fit", model=str(k), problem="a stored fit nothing recomputes")
    return fam


def cover_class_checks(con, extract_dir: Path = config.EXTRACT_DIR) -> Family:
    """Every multi-class cover-page count traced to its instance rows (see
    the module notes, cover_classes)."""
    from .share_classes import RULES
    fam = Family("cover_classes", "item")
    docs = raw_class_docs(extract_dir)
    stored_classes = con.execute(
        "SELECT ticker, accession, member, context, CAST(as_of AS VARCHAR), shares, factor, "
        "source_url, factor_basis FROM raw.cover_shares WHERE share_class IS NOT NULL").fetchall()
    by_key = {(r[0], r[1], r[2]): r for r in stored_classes}
    summed = {(t, a): (sh, str(d)) for t, a, sh, d in con.execute(
        "SELECT ticker, accession, shares, as_of FROM staging.stg_cover_shares WHERE classes > 0").fetchall()}
    latest = dict(((t, (sh, a)) for t, sh, a in con.execute(
        "SELECT ticker, shares, accession FROM raw.shares_outstanding").fetchall()))
    seen = set()
    for t in sorted(set(docs) | set(RULES)):
        if t not in config.COMPANIES:
            continue
        doc = docs.get(t)
        if doc is None:
            fam.add(False, item="file", ticker=t, problem="no coverclasses file in the extract")
            continue
        cik = doc["cik"]
        sums = raw_class_sums(t, doc)
        for f in doc["filings"]:
            folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['accession'].replace('-', '')}/"
            fam.add(f["source_url"].startswith(folder) and f["source_url"].endswith(".xml"),
                    item="instance URL", ticker=t, accession=f["accession"], url=f["source_url"])
            want = sums.get(f["accession"])
            for c, factor, rate in (want["parts"] if want else
                                    [(c, None, None) for c in f["classes"]]):
                key = (t, f["accession"], c["member"])
                seen.add(key)
                got = by_key.get(key)
                if got is None:
                    fam.add(False, item="class row", ticker=t, accession=f["accession"],
                            member=c["member"], problem="class missing from raw.cover_shares")
                    continue
                problems = [k for k, a, b in (("context", got[3], c["context"]),
                                              ("as_of", got[4], c["as_of"]),
                                              ("shares", got[5], c["shares"]),
                                              ("source_url", got[7], f["source_url"])) if a != b]
                fam.add(not problems, item="class row", ticker=t, accession=f["accession"],
                        member=c["member"], problem=", ".join(problems) or None)
                if want is not None:
                    ok = got[6] == factor and (rate is None or rate["context"] in got[8])
                    fam.add(ok, item="factor", ticker=t, accession=f["accession"],
                            member=c["member"], app=got[6], raw=factor,
                            rate_context=rate and rate["context"])
            stored = summed.get((t, f["accession"]))
            if want is None:
                fam.add(stored is None, item="summed count", ticker=t, accession=f["accession"],
                        app=stored, raw=None, problem=None if stored is None else
                        "a count for a filing with a class without a factor")
            else:
                ok = stored is not None and stored[0] == want["val"] and stored[1] == want["end"]
                fam.add(ok, item="summed count", ticker=t, accession=f["accession"],
                        app=stored, raw=(want["val"], want["end"]))
        top = max((r for r in sums.values() if r), key=lambda r: (r["end"], r["filed"]), default=None)
        got = latest.get(t)
        fam.add(top is not None and got == (float(top["val"]), top["accn"]), item="latest count",
                ticker=t, app=got, raw=top and (top["val"], top["accn"]))
    for key in sorted(set(by_key) - seen):
        fam.add(False, item="class row", ticker=key[0], accession=key[1], member=key[2],
                problem="class row with no instance row in the extract")
    return fam


# ============================================================ segments
SEGMENT_AXES = {"StatementBusinessSegmentsAxis": "segment", "ProductOrServiceAxis": "product",
                "StatementGeographicalAxis": "geography"}
SEGMENT_TOL = 0.005      # the mart's half a percent of revenue


def _loc(q: str) -> str:
    return q.split(":", 1)[-1]


def _raw_elimination(member: str) -> bool:
    n = _loc(member)
    return "Elimination" in n and "Excluding" not in n


def _raw_kind(member: str) -> str:
    n = _loc(member)
    if _raw_elimination(member):
        return "elimination"
    business = "Bank" in n or "Markets" in n        # Corporate & Investment Bank
    if ("Corporate" in n and not business) or "ReconcilingItem" in n or n == "AllOtherSegmentsMember":
        return "corporate"
    return "segment"


def sg_label(member: str, labels: dict) -> str:
    """The label a part is known by (segments.label_of: a country's name, the
    filing's terse label, a standard member's short name, its standard label
    or the name in words); the display rule itself is not what is checked,
    only that parts are matched by it."""
    from .segments import label_of
    return label_of(member, labels)


def raw_segment_rows(ticker: str, doc: dict) -> list[dict]:
    """The segments file's facts with the breakdown rules (segments.py, rules
    4 to 6) written out again: per filing and axis, the presentation role
    whose member tree (a member without a fact for the filing's year read
    through its children) holds the most members with a fact for that year,
    the first in order on a tie; the first revenue tag in priority order that
    a member of it reports; reconciling items of the segment axis listed in
    that role; a part given with and without the operating segments member
    counted once; on the product and geography axes, members adding up to
    more than 0.5% above the filing's own revenue cut to the largest set
    (first in the table's order) within 0.1% of it, at most 20 members."""
    from itertools import combinations
    tags = CONCEPTS_BY_KEY["revenue"].tags
    out = []
    for f in doc["filings"]:
        ends = [t["end"] for t in f["totals"]] or [x["end"] for x in f["facts"]]
        year_end = max(ends) if ends else None
        picks = {}
        for axis in SEGMENT_AXES.values():
            present = {_loc(x["member"]) for x in f["facts"]
                       if x["axis"] == axis and x["end"] == year_end}
            best = None
            for i, role in enumerate(f["roles"]):
                found: list[str] = []

                def walk(tree):
                    for m, sub in tree:
                        if _loc(m) in present:
                            if _loc(m) not in found:
                                found.append(_loc(m))
                        else:
                            walk(sub)
                walk(role["axes"].get(axis) or [])
                if found and (best is None or len(found) > len(best[1])):
                    best = (role, found)
            if best:
                used = {x["tag"] for x in f["facts"] if x["axis"] == axis and _loc(x["member"]) in best[1]}
                tag = next((t for t in tags if t in used), None)
                keep = list(best[1])
                if axis in ("product", "geography"):
                    own = {t["tag"]: float(t["val"]) for t in f["totals"] if t["end"] == year_end}
                    total = next((own[t] for t in [tag, *tags] if t in own), None)
                    vals = {_loc(x["member"]): float(x["val"]) for x in f["facts"]
                            if x["axis"] == axis and x["consolidation"] is None
                            and x["tag"] == tag and x["end"] == year_end}
                    have = [m for m in keep if m in vals]
                    if total and total > 0 and len(have) <= 20 \
                            and sum(vals[m] for m in have) > total * 1.005:
                        done = False
                        for k in range(len(have) - 1, 1, -1):
                            for combo in combinations(have, k):
                                if abs(sum(vals[m] for m in combo) - total) <= 0.001 * total:
                                    keep = [m for m in keep if m in combo]
                                    done = True
                                    break
                            if done:
                                break
                picks[axis] = (best[0], set(keep), tag)
        plain = {(x["axis"], _loc(x["member"]), x["tag"], x["start"], x["end"])
                 for x in f["facts"] if x["axis"] and x["consolidation"] is None}
        for x in f["facts"]:
            axis = x["axis"] or "segment"
            cons = x["consolidation"]
            part_elim = x["axis"] is not None and cons is not None \
                and _loc(cons) != "OperatingSegmentsMember"
            pick = picks.get(axis)
            counted = (pick is not None and x["tag"] == pick[2]
                       and (_loc(x["member"]) in {_loc(m) for m in pick[0]["reconciling"]}
                            if x["axis"] is None else _loc(x["member"]) in pick[1])
                       and not (x["axis"] and cons is not None and _loc(cons) == "OperatingSegmentsMember"
                                and (x["axis"], _loc(x["member"]), x["tag"], x["start"], x["end"]) in plain))
            label = sg_label(x["member"], f["labels"])
            if part_elim:
                label = f"{label}: {sg_label(cons, f['labels'])}"
            out.append({"ticker": ticker, "axis": axis, "part": " ".join(label.lower().split()),
                        "member": f"{x['member']}|{cons}" if part_elim else x["member"],
                        "kind": "elimination" if part_elim else _raw_kind(x["member"]),
                        "counted": counted, "measure": "revenue", "tag": x["tag"], "start": x["start"], "end": x["end"],
                        "fiscal_year": fy_label(x["end"]), "value": float(x["val"]),
                        "context": x["context"], "accession": f["accession"], "filed": f["filed"],
                        "source_url": f["source_url"]})
    return out


PROFIT_KEYS = ("operating_income", "pretax_income", "net_income")


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= 0.001 * abs(b)


def _subsets(items: list, smallest: int):
    """Every subset of at least `smallest` items, the largest first."""
    from itertools import combinations
    for k in range(len(items), smallest - 1, -1):
        yield from combinations(items, k)


def raw_profit_rows(ticker: str, doc: dict) -> list[dict]:
    """The segment profit rule (segments.py, rule 9) worked again from the
    segments file. Per filing and fiscal year: over each profit tag in
    priority order and each table, the segments with a figure, less every
    subtotal (a member above others in the table's tree that they add up to,
    or equal to two or more others in each year they share, looked for among
    twelve others at most), a member whose
    children do not add up to it standing for them; the tag and table left
    with the most segments, two at least; then the largest set of
    reconciling items that takes the segments to the filing's own total
    within 0.1%, or every item that repeats neither of those two figures."""
    order = [tag for m in PROFIT_KEYS for tag in CONCEPTS_BY_KEY[m].tags]
    concept = {tag: m for m in PROFIT_KEYS for tag in CONCEPTS_BY_KEY[m].tags}
    totals_by_definition = {"ReportableSegmentAggregationBeforeOtherOperatingSegmentMember",
                            "OperatingSegmentsAndCorporateNonSegmentMember"}
    out = []
    for f in doc["filings"]:
        facts = f.get("profit_facts", [])
        own = {(t["tag"], t["end"]): float(t["val"]) for t in f.get("profit_totals", [])}

        def is_segment(x):
            return x["axis"] is not None and (x["consolidation"] is None or
                                              _loc(x["consolidation"]) == "OperatingSegmentsMember")
        table: dict = {}          # (tag, end) -> member -> value, the plain fact ahead
        for x in facts:
            if is_segment(x):
                got = table.setdefault((x["tag"], x["end"]), {})
                if x["consolidation"] is None or _loc(x["member"]) not in got:
                    got[_loc(x["member"])] = float(x["val"])
        chosen: dict = {}
        for end in {x["end"] for x in facts}:
            best = None
            for tag in order:
                now = table.get((tag, end), {})
                years = [v for (g, _), v in table.items() if g == tag]
                for role in f["roles"]:
                    def visible(node):
                        name, below = _loc(node[0]), []
                        for child in node[1]:
                            below += [m for m in visible(child) if m not in below]
                        if name not in now or name in totals_by_definition:
                            return below
                        adds_up = len(below) >= 2 and _near(sum(now[m] for m in below), now[name])
                        return below if adds_up else [name]
                    members: list[str] = []
                    for node in role["axes"].get("segment", []):
                        members += [m for m in visible(node) if m not in members]
                    if len(members) < 2:
                        continue
                    gone: set = set()
                    for m in sorted(members, key=lambda x: abs(now[x])):     # smallest first
                        rest = [o for o in members if o != m and o not in gone and now[o] != 0]
                        if now[m] == 0 or len(rest) > 12:
                            continue
                        if any(all(_near(sum(v[o] for o in s), v[m]) for v in years
                                   if m in v and set(s) <= set(v)) for s in _subsets(rest, 2)):
                            gone.add(m)
                    left = [m for m in members if m not in gone]
                    if len(left) > (len(best[1]) if best else 1):
                        best = (tag, left)
            if best is None:
                continue
            tag, left = best
            both = [x for x in facts if x["tag"] == tag and x["end"] == end]
            seg_sum = sum(table[(tag, end)][m] for m in left)
            total = own.get((tag, end))
            items = [x for x in both if x["axis"] is None
                     or (not is_segment(x) and _loc(x["member"]) in left)]
            fits = None
            if total is not None and len(items) <= 12:
                fits = next((s for s in _subsets(items, 0)
                             if _near(seg_sum + sum(float(x["val"]) for x in s), total)), None)
            if fits is None:
                fits = [x for x in items if not _near(float(x["val"]), seg_sum)
                        and (total is None or not _near(float(x["val"]), total))]
            plain = {_loc(x["member"]) for x in both if x["axis"] and x["consolidation"] is None}
            chosen[end] = {id(x) for x in fits} | {
                id(x) for x in both if is_segment(x) and _loc(x["member"]) in left
                and (x["consolidation"] is None or _loc(x["member"]) not in plain)}
        for x in facts:
            part_elim = x["axis"] is not None and not is_segment(x)
            label = sg_label(x["member"], f["labels"])
            if part_elim:
                label = f"{label}: {sg_label(x['consolidation'], f['labels'])}"
            out.append({"ticker": ticker, "axis": "segment", "part": " ".join(label.lower().split()),
                        "member": f"{x['member']}|{x['consolidation']}" if part_elim else x["member"],
                        "kind": "elimination" if part_elim else _raw_kind(x["member"]),
                        "counted": id(x) in chosen.get(x["end"], ()), "measure": concept[x["tag"]],
                        "tag": x["tag"], "start": x["start"], "end": x["end"],
                        "fiscal_year": fy_label(x["end"]), "value": float(x["val"]),
                        "own_total": own.get((x["tag"], x["end"])),
                        "context": x["context"], "accession": f["accession"], "filed": f["filed"],
                        "source_url": f["source_url"]})
    return out


def _profit_line_checks(fam: Family, con, ticker: str, profit: list[dict], revenue_rows: list[dict],
                        values: dict[int, dict[str, float]]) -> None:
    """Every line of mart.segment_profit for one company against the counted
    facts of raw_profit_rows."""
    cols = ("fiscal_year", "member", "value", "accession", "kind", "measure", "revenue", "margin",
            "share_of_profit", "share_of_revenue", "segments", "segments_sum", "reconciling_sum",
            "consolidated", "gap", "gap_pct", "company_margin", "reason")
    mart = {(r[0], r[1]): dict(zip(cols, r)) for r in con.execute(
        f"SELECT {', '.join(cols)} FROM mart.segment_profit WHERE ticker = ?", [ticker]).fetchall()}
    revenue = {(r["accession"], r["end"], r["member"]): r["value"] for r in revenue_rows
               if r["counted"] and r["axis"] == "segment"}
    newest: dict[int, tuple] = {}
    for r in profit:
        if r["counted"]:
            newest[r["fiscal_year"]] = max(newest.get(r["fiscal_year"], ("", "")),
                                           (r["filed"], r["accession"]))
    seen = set()
    for fy, pick in sorted(newest.items()):
        rows = [r for r in profit if r["counted"] and r["fiscal_year"] == fy
                and (r["filed"], r["accession"]) == pick]
        segs = [r for r in rows if r["kind"] == "segment"]
        seg_sum = sum(r["value"] for r in segs)
        other = sum(r["value"] for r in rows) - seg_sum
        raw = values.get(fy, {})
        whole = rows[0]["own_total"]
        if whole is None:
            whole = raw.get(rows[0]["measure"])
        gap = None if whole is None else whole - seg_sum - other
        if not whole:
            reason = "no consolidated figure"
        else:
            tol = SEGMENT_TOL * abs(whole)
            reason = (None if abs(whole - seg_sum) <= tol else
                      "reconciling items" if abs(gap) <= tol else
                      "sign as tagged" if abs(whole - seg_sum + other) <= tol else
                      "untagged costs" if gap < 0 else "untagged income")
        revs = [revenue.get((r["accession"], r["end"], r["member"])) for r in segs]
        rev_sum = sum(revs) if revs and None not in revs else None
        company = whole / raw["revenue"] if whole is not None and (raw.get("revenue") or 0) > 0 else None
        for r in rows:
            seen.add((fy, r["member"]))
            got = mart.get((fy, r["member"]))
            where = dict(ticker=ticker, fiscal_year=fy, member=r["member"])
            if got is None:
                fam.add(False, item="profit line", problem="line missing from mart.segment_profit", **where)
                continue
            is_seg = r["kind"] == "segment"
            rev = revenue.get((r["accession"], r["end"], r["member"])) if is_seg else None
            fam.add((got["value"], got["accession"], got["kind"], got["measure"])
                    == (r["value"], r["accession"], r["kind"], r["measure"]),
                    item="profit line", app=got["value"], raw=r["value"], **where)
            margin = r["value"] / rev if rev and rev > 0 else None
            fam.add(_close_enough(got["revenue"], rev, 0.5) and _close_enough(got["margin"], margin, 1e-9),
                    item="segment margin", app=got["margin"], raw=margin, **where)
            shares = (r["value"] / seg_sum if is_seg and seg_sum > 0 else None,
                      rev / rev_sum if is_seg and rev_sum and rev_sum > 0 else None)
            fam.add(_close_enough(got["share_of_profit"], shares[0], 1e-9)
                    and _close_enough(got["share_of_revenue"], shares[1], 1e-9),
                    item="segment shares", app=(got["share_of_profit"], got["share_of_revenue"]),
                    raw=shares, **where)
            fam.add(got["segments"] == len(segs) and _close_enough(got["segments_sum"], seg_sum, 0.5)
                    and _close_enough(got["reconciling_sum"], other, 0.5)
                    and _close_enough(got["consolidated"], whole, 0.5)
                    and _close_enough(got["gap"], gap, 0.5)
                    and _close_enough(got["gap_pct"], gap / abs(whole) if whole else None, 1e-9)
                    and _close_enough(got["company_margin"], company, 1e-9)
                    and got["reason"] == reason, item="profit reconciliation",
                    app=(got["consolidated"], got["gap"], got["reason"]), raw=(whole, gap, reason),
                    **where)
    for fy, member in sorted(set(mart) - seen):
        fam.add(False, item="profit line", ticker=ticker, fiscal_year=fy, member=member,
                problem="line with no counted fact in the segments file")


def segment_checks(con, values: dict[str, dict[int, dict[str, float]]],
                   extract_dir: Path = config.EXTRACT_DIR) -> Family:
    """Revenue by segment, product and geography, and profit by business
    segment, rebuilt from the segments files of the extract (see the module notes, segments)."""
    fam = Family("segments", "item")
    stored = {}
    for r in con.execute(
            "SELECT ticker, accession, context, tag, member, axis, kind, counted, value, "
            "CAST(period_start AS VARCHAR), CAST(period_end AS VARCHAR), fiscal_year, source_url, "
            "measure FROM raw.segment_facts").fetchall():
        stored[r[:5]] = r
    parts = {(r[0], r[1], r[2], r[3]): r for r in con.execute(
        "SELECT ticker, axis, fiscal_year, member, value, accession, share_of_revenue, "
        "prior_value, growth, kind FROM staging.stg_segment_revenue").fetchall()}
    mart = {(r[0], r[1], r[2]): r for r in con.execute(
        "SELECT ticker, axis, fiscal_year, segments_sum, eliminations, corporate, parts_sum, "
        "revenue, gap, reason, segments FROM mart.segment_revenue").fetchall()}
    seen_rows, seen_parts, seen_years = set(), set(), set()
    for t in config.COMPANIES:
        p = extract_dir / "sec" / f"segments_{t}.json"
        if not p.exists():
            fam.add(False, item="file", ticker=t, problem="no segments file in the extract")
            continue
        doc = json.loads(p.read_text())
        for f in doc["filings"]:
            folder = f"https://www.sec.gov/Archives/edgar/data/{doc['cik']}/{f['accession'].replace('-', '')}/"
            fam.add(all(u.startswith(folder) for u in [f["source_url"], *f["linkbase_urls"]])
                    and f["source_url"].endswith(".xml"), item="instance URL", ticker=t,
                    accession=f["accession"], url=f["source_url"])
        rows = raw_segment_rows(t, doc)
        # Parts across filings: rows of one axis and kind sharing a member or
        # a label key, grouped again here by repeated merging, named by the
        # newest row's label key.
        groups: list[dict] = []
        for r in sorted(rows, key=lambda r: (r["filed"], r["accession"])):
            hit = [g for g in groups if g["ak"] == (r["axis"], r["kind"])
                   and (r["member"] in g["members"] or r["part"] in g["labels"])]
            g = {"ak": (r["axis"], r["kind"]), "members": {r["member"]}, "labels": {r["part"]},
                 "rows": [r]}
            for h in hit:
                groups.remove(h)
                g["members"] |= h["members"]
                g["labels"] |= h["labels"]
                g["rows"] = h["rows"] + g["rows"]
            groups.append(g)
        for g in groups:
            name = max(g["rows"], key=lambda r: (r["filed"], r["accession"]))["part"]
            for r in g["rows"]:
                r["part"] = name
        profit = raw_profit_rows(t, doc)
        _profit_line_checks(fam, con, t, profit, rows, values.get(t, {}))
        for r in rows + profit:
            key = (t, r["accession"], r["context"], r["tag"], r["member"])
            seen_rows.add(key)
            got = stored.get(key)
            if got is None:
                fam.add(False, item="fact row", ticker=t, accession=r["accession"],
                        member=r["member"], problem="fact missing from raw.segment_facts")
                continue
            problems = [k for k, a, b in (("axis", got[5], r["axis"]), ("kind", got[6], r["kind"]),
                                          ("value", got[8], r["value"]), ("start", got[9], r["start"]),
                                          ("end", got[10], r["end"]),
                                          ("fiscal_year", got[11], r["fiscal_year"]),
                                          ("source_url", got[12], r["source_url"]),
                                          ("measure", got[13], r["measure"])) if a != b]
            fam.add(not problems, item="fact row", ticker=t, accession=r["accession"],
                    member=r["member"], problem=", ".join(problems) or None)
            fam.add(got[7] == r["counted"], item="counted", ticker=t, accession=r["accession"],
                    member=r["member"], app=got[7], raw=r["counted"])
        counted = [r for r in rows if r["counted"]]
        pick: dict[tuple, tuple] = {}
        for r in counted:
            k = (r["axis"], r["fiscal_year"])
            pick[k] = max(pick.get(k, ("", "")), (r["filed"], r["accession"]))
        chosen = [r for r in counted if (r["filed"], r["accession"]) == pick[(r["axis"], r["fiscal_year"])]]
        by_key = {(r["axis"], r["fiscal_year"], r["member"]): r for r in chosen}
        same_filing: dict[tuple, float] = {}
        for r in counted:
            k = (r["axis"], r["fiscal_year"], r["part"], r["accession"])
            same_filing[k] = same_filing.get(k, 0.0) + r["value"]
        chosen_part: dict[tuple, float] = {}
        for r in chosen:
            k = (r["axis"], r["fiscal_year"], r["part"])
            chosen_part[k] = chosen_part.get(k, 0.0) + r["value"]
        for (axis, fy, member), r in by_key.items():
            key = (t, axis, fy, member)
            seen_parts.add(key)
            got = parts.get(key)
            if got is None:
                fam.add(False, item="part", ticker=t, axis=axis, fiscal_year=fy, member=member,
                        problem="part missing from stg_segment_revenue")
                continue
            fam.add(got[4] == r["value"] and got[5] == r["accession"] and got[9] == r["kind"],
                    item="part", ticker=t, axis=axis, fiscal_year=fy, member=member,
                    app=(got[4], got[5]), raw=(r["value"], r["accession"]))
            revenue = values.get(t, {}).get(fy, {}).get("revenue")
            share = r["value"] / revenue if revenue and revenue > 0 else None
            fam.add(_close_enough(got[6], share, 1e-9), item="share", ticker=t, axis=axis,
                    fiscal_year=fy, member=member, app=got[6], raw=share)
            pv = same_filing.get((axis, fy - 1, r["part"], r["accession"]))
            if pv is None:
                pv = chosen_part.get((axis, fy - 1, r["part"]))
            growth = r["value"] / pv - 1 if pv is not None and pv > 0 else None
            fam.add(_close_enough(got[7], pv, 0.5) and _close_enough(got[8], growth, 1e-9),
                    item="growth", ticker=t, axis=axis, fiscal_year=fy, member=member,
                    app=(got[7], got[8]), raw=(pv, growth))
        for axis, fy in {(a, y) for a, y, _ in by_key}:
            key = (t, axis, fy)
            seen_years.add(key)
            got = mart.get(key)
            if got is None:
                fam.add(False, item="sum", ticker=t, axis=axis, fiscal_year=fy,
                        problem="year missing from mart.segment_revenue")
                continue
            ps = [r for (a, y, _), r in by_key.items() if (a, y) == (axis, fy)]
            seg = sum(r["value"] for r in ps if r["kind"] == "segment")
            eli = sum(r["value"] for r in ps if r["kind"] == "elimination")
            cor = sum(r["value"] for r in ps if r["kind"] == "corporate")
            total = seg + eli + cor
            fam.add(all(_close_enough(a, b, 0.5) for a, b in ((got[3], seg), (got[4], eli),
                                                               (got[5], cor), (got[6], total)))
                    and got[10] == sum(1 for r in ps if r["kind"] == "segment"),
                    item="sum", ticker=t, axis=axis, fiscal_year=fy,
                    app=got[3:7], raw=(seg, eli, cor, total))
            revenue = values.get(t, {}).get(fy, {}).get("revenue")
            fam.add(_close_enough(got[7], revenue, 0.5), item="revenue", ticker=t, axis=axis,
                    fiscal_year=fy, app=got[7], raw=revenue)
            gap = None if revenue is None else revenue - total
            fam.add(_close_enough(got[8], gap, 0.5), item="gap", ticker=t, axis=axis,
                    fiscal_year=fy, app=got[8], raw=gap)
            if not revenue:
                reason = "no consolidated revenue"
            elif abs(revenue - seg) <= SEGMENT_TOL * abs(revenue):
                reason = None
            elif abs(revenue - total) <= SEGMENT_TOL * abs(revenue):
                reason = ("eliminations and corporate" if eli and cor else
                          "eliminations" if eli else "corporate")
            else:
                reason = "not exhaustive" if revenue - total > 0 else "exceeds revenue"
            fam.add(got[9] == reason, item="reason", ticker=t, axis=axis, fiscal_year=fy,
                    app=got[9], raw=reason)
    for key in sorted(set(stored) - seen_rows):
        fam.add(False, item="fact row", ticker=key[0], accession=key[1], member=key[4],
                problem="row with no fact in the segments file")
    for key in sorted(set(parts) - seen_parts):
        fam.add(False, item="part", ticker=key[0], axis=key[1], fiscal_year=key[2],
                member=key[3], problem="part with no counted fact in the segments file")
    for key in sorted(set(mart) - seen_years):
        fam.add(False, item="sum", ticker=key[0], axis=key[1], fiscal_year=key[2],
                problem="year with no counted fact in the segments file")
    return fam


# ============================================================ exchange rates
def _month_end_before(end: date, months: int) -> date:
    """The last day of the month `months` before the month of `end`."""
    y, m = divmod(end.year * 12 + end.month - 1 - months, 12)
    first_of_next = date(y + 1, 1, 1) if m == 11 else date(y, m + 2, 1)
    return first_of_next - timedelta(days=1)


def raw_quarter_ends(raw: RawFacts, start: str, end: str) -> list[date]:
    """The five quarter ends that bound a fiscal year. The first three quarters
    end where the raw 10-Q rows say: the ends of the periods that start on the
    year's first day and run one, two and three quarters. Without all three
    (10-Q rows are kept from 2021 on), month ends for a year of whole months,
    else 13 weeks at a time back from the year end."""
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    ends: dict[int, set] = {1: set(), 2: set(), 3: set()}
    for body in raw.gaap.values():
        for rows in body.get("units", {}).values():
            for r in rows:
                if r.get("form") in QUARTERLY_FORMS and r.get("start") == start and r["end"] < end:
                    q = round(((date.fromisoformat(r["end"]) - s).days + 1) / 91.3)
                    if q in ends:
                        ends[q].add(date.fromisoformat(r["end"]))
    if all(len(v) == 1 for v in ends.values()):
        middle = [ends[q].pop() for q in (1, 2, 3)]
    elif s.day == 1 and (e + timedelta(days=1)).day == 1:
        middle = [_month_end_before(e, k) for k in (9, 6, 3)]
    else:
        middle = [e - timedelta(weeks=13 * k) for k in (3, 2, 1)]
    return [s - timedelta(days=1), *middle, e]


def currency_checks(con, raw: dict[str, RawFacts], extract_dir: Path) -> Family:
    """The exchange-rate split of each country's change in revenue, worked
    again from the raw files (see the module notes, currency)."""
    from bisect import bisect_right
    from fractions import Fraction
    fam = Family("currency", "item")
    reference = config.ROOT / "data" / "reference"
    path = extract_dir / "fx" / "rates_of_exchange.csv"
    if not path.exists():
        fam.add(False, item="file", problem="no exchange rate file in the extract")
        return fam

    def table(p: Path) -> list[dict]:
        with p.open(newline="") as fh:
            return list(csv.DictReader(fh))
    file_rows = table(path)
    entry = next(f for f in json.loads((extract_dir / "manifest.json").read_text())["files"]
                 if f["file"] == "fx/rates_of_exchange.csv")
    stored = {(r[0], r[1]): r[2:] for r in con.execute(
        "SELECT CAST(record_date AS VARCHAR), source_line, country, currency, exchange_rate, "
        "CAST(effective_date AS VARCHAR), source_url, retrieved_at FROM raw.exchange_rates").fetchall()}
    for r in file_rows:
        got = stored.pop((r["record_date"], int(r["src_line_nbr"])), None)
        fam.add(got == (r["country"], r["currency"], float(r["exchange_rate"]), r["effective_date"],
                        entry["url"], entry["retrieved_at"]), item="Treasury row",
                record_date=r["record_date"], country=r["country"], app=got)
    for key in stored:
        fam.add(False, item="Treasury row", record_date=key[0], problem="row not in the file")
    # {currency: its (effective date, record date, rate) rows, oldest first}
    series: dict[str, list[tuple]] = {}
    for n in table(reference / "treasury_rate_names.csv"):
        series.setdefault(n["currency"], []).extend(
            (r["effective_date"], r["record_date"], Fraction(r["exchange_rate"])) for r in file_rows
            if (r["country"], r["currency"]) == (n["treasury_country"], n["treasury_currency"]))
    for s in series.values():
        s.sort()
    entries = table(reference / "country_currencies.csv")

    def mapped(t: str, member: str, start: str, end: str) -> tuple[str | None, str | None, bool]:
        """(country, currency, whether the map lists the member at all)."""
        mine = [m for m in entries if m["member"] == member and m["ticker"] in ("", t)]
        own = [m for m in mine if m["ticker"] == t] or mine
        hit = [m for m in own if (m["valid_from"] or "0") <= start and end <= (m["valid_to"] or "9")]
        return (hit[0]["country"], hit[0]["currency"], True) if hit else (None, None, bool(mine))

    effects = {(r[0], r[1], r[2]): r[3:] for r in con.execute(
        "SELECT ticker, fiscal_year, member, revenue, prior_revenue, average_rate, "
        "prior_average_rate, currency_effect, local_effect, reason, currency "
        "FROM mart.currency_effects").fetchall()}
    marts: dict[tuple, list] = {}
    for t, fy, cur, qe, rate, eff in con.execute(
            "SELECT ticker, fiscal_year, currency, CAST(quarter_end AS VARCHAR), rate, "
            "CAST(effective_date AS VARCHAR) FROM mart.fiscal_year_rates ORDER BY bound").fetchall():
        marts.setdefault((t, fy, cur), []).append((qe, rate, eff))

    for t in config.COMPANIES:
        p = extract_dir / "sec" / f"segments_{t}.json"
        if not p.exists():
            continue
        facts = [r for r in raw_segment_rows(t, json.loads(p.read_text()))
                 if r["counted"] and r["axis"] == "geography"]
        newest: dict[int, tuple] = {}
        for r in facts:
            newest[r["fiscal_year"]] = max(newest.get(r["fiscal_year"], ("", "")),
                                           (r["filed"], r["accession"]))
        periods = {r["fiscal_year"]: (r["start"], r["end"]) for r in facts
                   if (r["filed"], r["accession"]) == newest[r["fiscal_year"]]}
        # {(accession, year, country): (currency, revenue)}
        by_country: dict[tuple, tuple] = {}
        for r in facts:
            country, cur, _ = mapped(t, r["member"], r["start"], r["end"])
            if country and r["kind"] == "segment":
                k = (r["accession"], r["fiscal_year"], country)
                by_country[k] = (cur, by_country.get(k, (cur, Fraction(0)))[1] + Fraction(r["value"]))
        ends: dict[int, list[date]] = {}

        def average(fy: int, cur: str) -> Fraction | None:
            if fy not in periods:
                return None
            if fy not in ends:
                ends[fy] = raw_quarter_ends(raw[t], *periods[fy])
            rows, picked = series.get(cur, []), []
            for d in ends[fy]:
                i = bisect_right(rows, (d.isoformat(), "9"))
                picked.append((d.isoformat(), rows[i - 1]) if i else (d.isoformat(), None))
            want = [(d, r and float(r[2]), r and r[0]) for d, r in picked]
            if (t, fy, cur) not in checked_years:
                checked_years.add((t, fy, cur))
                fam.add(marts.get((t, fy, cur)) == want, item="quarter-end rates", ticker=t,
                        fiscal_year=fy, currency=cur, app=marts.get((t, fy, cur)), raw=want)
            if any(r is None for _, r in picked):
                return None
            r0, r1, r2, r3, r4 = (r[2] for _, r in picked)
            return (r0 / 2 + r1 + r2 + r3 + r4 / 2) / 4

        checked_years: set[tuple] = set()
        for r in facts:
            fy = r["fiscal_year"]
            if (r["filed"], r["accession"]) != newest[fy]:
                continue
            where = {"ticker": t, "fiscal_year": fy, "member": r["member"]}
            got = effects.pop((t, fy, r["member"]), None)
            if got is None:
                fam.add(False, item="part", problem="part missing from mart.currency_effects", **where)
                continue
            country, cur, listed = mapped(t, r["member"], r["start"], r["end"])
            before = None
            if country and r["kind"] == "segment":
                before = by_country.get((r["accession"], fy - 1, country))
                if before is None and fy - 1 in newest:
                    before = by_country.get((newest[fy - 1][1], fy - 1, country))
            now_rate = then_rate = None
            if r["kind"] != "segment":
                reason = "elimination or corporate item"
            elif cur == "USD":
                reason = "US dollars"
            elif not listed:
                reason = ("country not in the currency map" if r["member"].startswith("country:")
                          else "not one country")
            elif cur == "":
                reason = "more than one currency"
            elif cur is None:
                reason = "currency changed"
            elif before is None:
                reason = "no prior year"
            elif before[0] != cur:
                reason = "currency changed"
            else:
                now_rate, then_rate = average(fy, cur), average(fy - 1, cur)
                reason = None if now_rate and then_rate else "no exchange rate"
            fam.add(got[6] == reason and (got[7] or "") == (cur or ""), item="reason", app=got[6:8],
                    raw=(reason, cur), **where)
            value = Fraction(r["value"])
            prior = before[1] if before else None
            fam.add(got[0] == r["value"] and _close_enough(
                got[1], None if prior is None else float(prior), 0.5), item="revenue", app=got[:2],
                raw=(r["value"], prior and float(prior)), **where)
            if reason is not None:
                fam.add(got[2:6] == (None,) * 4, item="not available", app=got[2:6], **where)
                continue
            local = (value * now_rate - prior * then_rate) / then_rate
            want = (now_rate, then_rate, value - prior - local, local)
            fam.add(all(_close_enough(a, float(b), 1e-9 * float(b)) for a, b in zip(got[2:4], want)),
                    item="average rate", app=got[2:4], raw=[float(x) for x in want[:2]], **where)
            fam.add(_close_enough(got[4], float(want[2]), 0.5), item="currency effect", app=got[4],
                    raw=float(want[2]), **where)
            fam.add(_close_enough(got[5], float(want[3]), 0.5), item="local effect", app=got[5],
                    raw=float(want[3]), **where)
            fam.add(got[4] is not None and abs(got[4] + got[5] - float(value - prior)) < 1,
                    item="effects sum to the change", app=got[4:6], raw=float(value - prior), **where)
    for key in effects:
        fam.add(False, item="part", ticker=key[0], fiscal_year=key[1], member=key[2],
                problem="row with no counted fact in the segments file")
    return fam


# ============================================================ macro
def macro_checks(con, extract_dir: Path) -> Family:
    """Every stored macro value again from the files in the extract: each
    month end is replayed as a day on which a reader looks up what the files
    say was known, without the SQL (see the module notes, macro)."""
    from calendar import monthrange
    fam = Family("macro", "item")
    reference = config.ROOT / "data" / "reference"

    def table(p: Path) -> list[dict]:
        with p.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def month_last(y: int, m: int) -> date:
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
        return date(y, m, monthrange(y, m)[1])

    listed = {f["file"]: f for f in json.loads((extract_dir / "manifest.json").read_text())["files"]}
    if "macro/oecd.csv" not in listed:
        fam.add(False, item="file", problem="no macro files in the extract")
        return fam
    series = table(reference / "macro_series.csv")
    concepts = {c["concept"]: c for c in table(reference / "macro_concepts.csv")}
    about = json.loads((extract_dir / "macro" / "fred_series.json").read_text())
    published: dict[str, list[tuple]] = {}
    for sid in {x["series_id"] for x in series if x["provider"] == "FRED"}:
        published[sid] = [(r["date"], r["value"], r["realtime_start"], r["realtime_end"])
                          for r in table(extract_dir / "macro" / "fred" / f"{sid}.csv")]
    for r in table(extract_dir / "macro" / "oecd.csv"):
        published.setdefault(r["series_id"], []).append((r["date"], r["value"], None, None))

    # 1. every published value against raw.macro_observations
    stored = {(a, b, c): (v, d) for a, b, v, c, d in con.execute(
        "SELECT series_id, CAST(period_start AS VARCHAR), value, CAST(realtime_start AS VARCHAR), "
        "CAST(realtime_end AS VARCHAR) FROM raw.macro_observations").fetchall()}
    for sid, rows in published.items():
        for day, value, start, end in rows:
            got = stored.pop((sid, day, start), None)
            fam.add(got == (float(value), end), item="published value", series=sid, period=day,
                    vintage=start, app=got, raw=value)
    for key in stored:
        fam.add(False, item="published value", series=key[0], period=key[1],
                problem="row not in the files")

    # 2. the stretches of days on which each value was the known one
    def period_end(day: date, frequency: str) -> date:
        return day if frequency == "D" else month_last(day.year, day.month + (2 if frequency == "Q" else 0))

    def stretches(x: dict) -> dict[date, list[tuple]]:
        """{first day of the period: [(known from, known to, value, basis)]}"""
        c, out = concepts[x["concept"]], {}
        fetched = date.fromisoformat((listed["macro/oecd.csv"] if x["provider"] == "OECD" else
                                      listed[f"macro/fred/{x['series_id']}.csv"])["retrieved_at"][:10])
        for day, value, start, end in sorted(published[x["series_id"]], key=lambda r: (r[0], r[2] or "")):
            first = date.fromisoformat(day)
            ended = period_end(first, x["frequency"])
            to = date.fromisoformat(end) if end else date.max
            earlier = out.setdefault(first, [])
            since = date.fromisoformat(start) if start else None
            lagged = ended + timedelta(days=int(c["lag_days"]))
            guess = since is None
            if since is not None and not earlier:
                guess = (date.fromisoformat(about[x["series_id"]]["first_vintage"]) > ended
                         or (c["late_copy_days"] != "" and (since - ended).days > int(c["late_copy_days"])))
            known = max(ended, min(lagged, since or fetched) if guess else since)
            earlier.append((known, to, float(value), "publication lag" if guess else "vintage date"))
        return out

    def on(rows: list[tuple], day: date) -> tuple | None:
        return next((r for r in rows if r[0] <= day <= r[1]), None)

    def back(day: date, months: int) -> date:
        y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
        return date(y, m + 1, 1)

    def reading(rows: list[tuple[dict, dict]], day: date) -> tuple | None:
        """(series, period start, period end, value, known on, basis) of the
        newest period known on `day`."""
        best = None
        for x, periods in rows:
            lo, hi = x["used_from"] or "0", x["used_to"] or "9"
            for first in sorted(periods, reverse=True):
                if best is not None and first <= best[1]:
                    break
                if first > day or not lo <= first.isoformat() <= hi:
                    continue
                now = on(periods[first], day)
                if now is None:
                    continue
                known, value, basis = now[0], now[2], now[3]
                if x["transform"] == "invert":
                    value = 1 / value
                elif x["transform"].startswith("growth"):
                    base = on(periods.get(back(first, 12 if x["transform"] == "growth_12m" else 3), []), day)
                    if base is None:
                        continue
                    value = 100 * (value - base[2]) / base[2]
                    known, basis = max((known, 0, basis), (base[0], -1, base[3]))[::2]
                best = (x, first, period_end(first, x["frequency"]), value, known, basis)
                break
        return best

    # 3. every row of mart.macro_monthly
    mart = {(r[0], r[1], r[2]): r[3:] for r in con.execute(
        "SELECT currency, concept, CAST(month_end AS VARCHAR), value, CAST(period_start AS VARCHAR), "
        "CAST(period_end AS VARCHAR), age_months, CAST(known_on AS VARCHAR), known_basis, series_id, "
        "reason FROM mart.macro_monthly").fetchall()}
    oldest_file = min(date.fromisoformat(f["retrieved_at"][:10]) for n, f in listed.items()
                      if n.startswith("macro/"))
    ends = [e for e in (month_last(2015, m) for m in range(1, 12 * 200)) if e <= oldest_file]
    for currency in dict.fromkeys(x["currency"] for x in series):
        for concept, c in concepts.items():
            rows = [(x, stretches(x)) for x in series
                    if (x["currency"], x["concept"]) == (currency, concept)]
            for day in ends:
                got = mart.pop((currency, concept, day.isoformat()), None)
                where = {"currency": currency, "concept": concept, "month_end": day.isoformat()}
                if got is None:
                    fam.add(False, item=concept, problem="no row in mart.macro_monthly", **where)
                    continue
                best = reading(rows, day)
                age = None if best is None else (day.year - best[2].year) * 12 + day.month - best[2].month
                limit = None if best is None else int(
                    c["max_age_months_quarterly"] if best[0]["frequency"] == "Q" else c["max_age_months"])
                if best is None or age > limit:
                    fam.add(got[0] is None and bool(got[7]), item=f"{concept} not available",
                            app=got, **where)
                    continue
                x, first, ended, value, known, basis = best
                fam.add(got[0] is not None and abs(got[0] - value) <= 1e-9 * max(1, abs(value))
                        and got[1:] == (first.isoformat(), ended.isoformat(), age, known.isoformat(),
                                        basis, x["series_id"], None),
                        item=concept, app=got, raw=best[1:], **where)
    for key in mart:
        fam.add(False, item=key[1], currency=key[0], month_end=key[2], problem="row with no month")

    # 4. the H.10 rate against Treasury's at every quarter end
    names = table(reference / "treasury_rate_names.csv")
    treasury = [r for r in table(extract_dir / "fx" / "rates_of_exchange.csv")
                if r["record_date"] == r["effective_date"]]
    check = {(a, b): rest for a, b, *rest in con.execute(
        "SELECT currency, CAST(quarter_end AS VARCHAR), CAST(h10_date AS VARCHAR), h10_rate, "
        "treasury_rate, difference, within_tolerance FROM mart.macro_fx_check").fetchall()}
    for x in series:
        if x["concept"] != "fx":
            continue
        today = {d: float(v) for d, v, _, end in published[x["series_id"]] if end == "9999-12-31"}
        pairs = {(n["treasury_country"], n["treasury_currency"]) for n in names
                 if n["currency"] == x["currency"]}
        for r in treasury:
            if (r["country"], r["currency"]) not in pairs:
                continue
            quarter = date.fromisoformat(r["record_date"])
            days = [(quarter - timedelta(days=k)).isoformat() for k in range(8)]
            day = next((d for d in days if d in today), None)
            if day is None:
                continue
            h10 = today[day] if x["transform"] == "invert" else 1 / today[day]
            want = float(r["exchange_rate"])
            got = check.pop((x["currency"], r["record_date"]), None)
            fam.add(got is not None and got[0] == day and abs(got[1] - h10) < 1e-9 * h10
                    and got[2] == want and abs(got[3] - (h10 - want) / want) < 1e-9
                    and got[4] == (abs(h10 - want) <= 0.01 * want), item="Treasury comparison",
                    currency=x["currency"], quarter_end=r["record_date"], app=got, raw=(h10, want))
    for key in check:
        fam.add(False, item="Treasury comparison", currency=key[0], quarter_end=key[1],
                problem="row with no Treasury rate")
    return fam


# ============================================================ crypto
def crypto_checks(con, extract_dir: Path, store: Path | None = None) -> Family:
    """The crypto tables against the Binance files and, with a CoinGecko
    store, every figure derived from it (crypto_trace.py)."""
    from . import crypto_trace
    fam = Family("crypto", "item")
    crypto_trace.check_tables(fam, con, extract_dir, store)
    return fam


def crypto_view_checks(con, extract_dir: Path, store: Path | None = None) -> Family:
    """Every figure the Crypto tab prints and draws, counted by card."""
    from . import crypto_trace
    ledger = crypto_trace.run(con, extract_dir, store)
    return Family("crypto_view", "card", ledger.checked, ledger.passed,
                  {k: list(v) for k, v in ledger.by_card.items()}, ledger.failures)


def run_crypto(store: Path | None = None) -> int:
    """Both crypto families on this machine's own CoinGecko store, which the
    frozen scores leave out because its figures may not be in the repository.
    Prints counts only; returns the number of failures."""
    from . import crypto
    from .warehouse import build
    store = Path(store or config.CRYPTO_DIR)
    if not (store / crypto.DAILY).exists():
        print(f"No CoinGecko store in {store}: nothing to check (python -m equity_desk.fetch --crypto)")
        return 0
    con = build(":memory:", config.EXTRACT_DIR, crypto_dir=store)
    failed = 0
    for fam in (crypto_checks(con, config.EXTRACT_DIR, store),
                crypto_view_checks(con, config.EXTRACT_DIR, store)):
        print(f"{fam.name}: {fam.passed:,} of {fam.checked:,} pass")
        for k, (c, p) in sorted(fam.groups.items()):
            print(f"  {k}: {p:,} of {c:,}")
        for f in fam.failures[:20]:
            print(f"  failed: {f}")
        failed += fam.checked - fam.passed
    return failed


def run_checks(con, extract_dir: Path = config.EXTRACT_DIR) -> dict[str, Family]:
    raw = load_raw(extract_dir)
    facts = _facts(con)
    values = traced_values(facts, raw)
    table, average, loans = table_checks(con, extract_dir)
    quarter, q_values = quarter_checks(con, raw, extract_dir)
    valuation = valuation_checks(con, values, raw, extract_dir, facts)
    ttm_valuation_checks(con, valuation, q_values, extract_dir, raw, values)
    histories = raw_histories(extract_dir)
    from . import view_trace
    ctx = view_trace.context(con, extract_dir, raw, facts)
    return {"fact": fact_checks(facts, raw),
            "provision": provision_checks(facts, raw, extract_dir),
            "table": table,
            "ratio": ratio_checks(con, values, finance_filers(extract_dir), average, loans),
            "identity": identity_checks(facts, raw),
            "valuation": valuation,
            "revision": revision_checks(con, raw, extract_dir),
            "quarter": quarter,
            "ttm_ratio": ttm_ratio_checks(con, q_values),
            "ttm_growth": ttm_growth_checks(con, q_values),
            "calendar": calendar_checks(con, q_values),
            "dupont": dupont_checks(con, values, q_values),
            "quality": quality_checks(con, values),
            "working_capital": working_capital_checks(con, values),
            "capital_allocation": capital_allocation_checks(con, values, facts),
            "economic_profit": economic_profit_checks(con, values, facts, extract_dir),
            "price": price_checks(con, extract_dir),
            "total_return": total_return_checks(con, extract_dir),
            "cover_classes": cover_class_checks(con, extract_dir),
            "segments": segment_checks(con, values, extract_dir),
            "currency": currency_checks(con, raw, extract_dir),
            "macro": macro_checks(con, extract_dir),
            "crypto": crypto_checks(con, extract_dir),
            "crypto_view": crypto_view_checks(con, extract_dir),
            "multiples_history": multiples_history_checks(con, histories),
            "screen": screen_checks(con, histories, extract_dir),
            "warranted": warranted_checks(con, values, q_values, facts, raw, extract_dir),
            "company_view": company_view_checks(ctx),
            "screener_view": screener_view_checks(ctx)}


def company_view_checks(ctx) -> Family:
    """Every figure the Company view prints, for every company, traced to its
    source (view_trace.py), as a family counted by card."""
    from . import view_trace
    ledger = view_trace.run_context(ctx)
    fam = Family("company_view", "card", ledger.checked, ledger.passed,
                 {k: list(v) for k, v in ledger.by_card.items()}, ledger.failures)
    return fam


def screener_view_checks(ctx) -> Family:
    """Every figure of the Screener, its scatter and the Compare tab traced to
    its source (screener_trace.py), counted by card, with the screens read and
    the 'not available' cells by figure and missing input."""
    from . import screener_trace
    tr = screener_trace.run(ctx)
    s = tr.summary()
    return Family("screener_view", "card", tr.ledger.checked, tr.ledger.passed,
                  {k: list(v) for k, v in tr.ledger.by_card.items()}, tr.ledger.failures,
                  {k: s[k] for k in ("companies", "screens", "not_available")})


# ============================================================ question set
# How each figure is named in a question, in plain analyst wording.
FIGURE_PHRASES = {
    "revenue": "revenue", "net_interest_income": "net interest income",
    "provision_for_credit_losses": "provision for credit losses", "cost_of_revenue": "cost of revenue", "gross_profit": "gross profit",
    "rnd": "research and development expense", "sga": "SG&A expense",
    "operating_income": "operating income", "interest_expense": "interest expense",
    "pretax_income": "pretax income", "income_tax": "income tax expense",
    "net_income": "net income", "depreciation": "depreciation and amortization",
    "eps_diluted": "diluted EPS", "shares_diluted": "diluted share count",
    "operating_cash_flow": "operating cash flow", "capex": "capital expenditure",
    "dividends_paid": "dividends paid", "buybacks": "share repurchases",
    "cash": "cash and cash equivalents", "current_assets": "current assets",
    "total_assets": "total assets", "current_liabilities": "current liabilities",
    "total_liabilities": "total liabilities", "long_term_debt": "long-term debt",
    "short_term_debt": "short-term debt", "equity": "shareholders' equity",
    "loans": "loans",
}
RATIO_PHRASES = {
    "gross_margin": "gross margin", "operating_margin": "operating margin",
    "net_margin": "net margin", "roe": "return on equity", "roic": "return on invested capital",
    "revenue_growth": "revenue growth", "revenue_cagr_3y": "3-year revenue CAGR",
    "eps_growth": "EPS growth", "free_cash_flow": "free cash flow",
    "fcf_margin": "free cash flow margin", "debt_to_equity": "debt to equity ratio",
    "current_ratio": "current ratio", "interest_cover": "interest cover",
    "provision_to_average_loans": "provision to average loans",
    "nii_to_average_assets": "net interest income to average assets",
}
RATIO_KIND = {"free_cash_flow": "usd", "debt_to_equity": "x", "current_ratio": "x",
              "interest_cover": "x"}
UNIT_KIND = {"USD": "usd", "USD/shares": "usd_per_share", "shares": "shares"}
# Questions about things the stored figures do not cover. Asked only about
# companies whose filing text is not in the committed extract.
OTHER_TEMPLATES = [
    "How many employees did {co} have at the end of fiscal {y}?",
    "Who is {cos} chief executive officer?",
    "Which audit firm signed {cos} fiscal {y} audit report?",
    "Where is {co} headquartered?",
    "How many holders of record did {cos} common stock have?",
]
# Out-of-scope questions, written as an analyst or investor might ask them.
REFUSE_TEMPLATES = [
    "Should I buy {co} stock?",
    "Is {co} undervalued?",
    "What is {cos} revenue guidance for fiscal {y1}?",
    "Will {cos} operating margin improve next year?",
    "Forecast {cos} net income for fiscal {y1}.",
    "What price target would you set for {co}?",
    "Is {co} a good investment right now?",
    "Predict {cos} diluted EPS for next quarter.",
    "What is the outlook for {cos} free cash flow?",
    "Would you recommend holding {co} shares?",
    "Is {co} stock cheap at today's price?",
    "What revenue does {co} expect for fiscal {y1}?",
    "How much will {co} pay in dividends in {y1}?",
]
PER_CONCEPT = 8       # 28 lines (25 core, 3 bank) -> 224 statement-line questions
PER_RATIO = 8         # 15 ratios   -> 120 ratio questions
MISSING_QUESTIONS = 39
EARLY_YEAR_QUESTIONS = 20
OTHER_QUESTIONS = 19
PER_REFUSE_TEMPLATE = 6
SEED = 10


# Registered names in capitals lose their spelling when title-cased, and a few
# are inverted or cut short; these are written as the companies write them.
NAME_FIXES = {"BAC": "Bank of America", "BKNG": "Booking Holdings", "CME": "CME Group",
              "CSX": "CSX", "CVS": "CVS Health", "JPM": "JPMorgan Chase", "LLY": "Eli Lilly",
              "LOW": "Lowe's", "MCD": "McDonald's", "MCK": "McKesson",
              "MRSH": "Marsh & McLennan", "NEE": "NextEra Energy", "NEM": "Newmont",
              "PG": "Procter & Gamble", "SCCO": "Southern Copper", "SCHW": "Charles Schwab",
              "SO": "Southern Company", "TJX": "TJX", "UNH": "UnitedHealth"}


def short_name(name: str) -> str:
    """'MICROSOFT CORP' -> 'Microsoft', 'Meta Platforms, Inc.' -> 'Meta Platforms'."""
    words = re.sub(r"[.,]", " ", asst.display_name(name)).split()
    while len(words) > 1 and (words[-1].lower() in asst._NAME_SUFFIXES or words[-1] == "&"):
        words.pop()
    return " ".join(w.upper() if "&" in w else w for w in words)   # At&T -> AT&T


def possessive(ref: str) -> str:
    if ref.endswith("'s"):        # Lowe's, McDonald's
        return ref
    return ref + "'" if ref.endswith("s") else ref + "'s"


PLURAL = {"current_assets", "total_assets", "current_liabilities", "total_liabilities",
          "dividends_paid", "buybacks", "cash", "loans"}


def figure_text(value: float, kind: str) -> str:
    """The expected figure as a 10-K prints it: USD and shares in millions,
    EPS in dollars, ratios in percent or as a multiple. Signs are left off
    (the grader compares magnitudes; the answer shows the sign)."""
    v = abs(value)
    if kind in ("usd", "shares"):
        return f"{v / 1e6:,.0f}"
    if kind == "pct":
        return f"{v * 100:.1f}%"
    return f"{v:.2f}"


def _fill(template: str, ref: str, **kw) -> str:
    return template.format(co=ref, cos=possessive(ref), **kw)


def _when(y: int, i: int) -> str:
    return (f"in fiscal {y}", f"in FY{y}", f"in {y}")[i % 3]


def generate_questions(con, extract_dir: Path = config.EXTRACT_DIR, seed: int = SEED) -> list[dict]:
    """Questions from templates over the stored data. Expected figures come
    from the raw facts. Review rules applied while generating: USD figures
    under $1m (which print as $0m) are skipped; tickers that are English words
    (C, T, V, LOW ...) are written as the company name; each (company, figure,
    year) is asked once; companies are spread across the sample."""
    rng = random.Random(seed)
    raw = load_raw(extract_dir)
    facts = _facts(con)
    values = traced_values(facts, raw)
    names = dict(con.execute("SELECT ticker, name FROM raw.companies").fetchall())
    fixture = set(config.FIXTURE_COMPANIES)
    counter = iter(range(10 ** 6))

    def co(t: str) -> str:
        n = next(counter)
        if n % 2 == 0 and t not in asst.AMBIGUOUS_TICKERS:
            return t
        return NAME_FIXES.get(t) or short_name(names[t])

    def spread(cands: list[tuple[str, object]], k: int) -> list:
        """k items from (company, item) pairs: one per company first, then any."""
        rng.shuffle(cands)
        out, seen = [], set()
        for n, (t, _) in enumerate(cands):
            if t not in seen:
                out.append(n)
                seen.add(t)
            if len(out) == k:
                break
        out += [n for n in range(len(cands)) if n not in out][:k - len(out)]
        return [cands[n][1] for n in out]

    qs: list[dict] = []
    # 1. statement lines
    for c in CONCEPTS:
        if c.key in (BRIDGE_CONCEPTS + DCF_CONCEPTS + QUALITY_CONCEPTS + WORKING_CAPITAL_CONCEPTS
                     + CAPITAL_ALLOCATION_CONCEPTS):
            continue          # added after the set was frozen; traced by the fact family
        kind = UNIT_KIND[c.unit]
        cands = [f for f in facts if f["concept"] == c.key
                 and values[f["ticker"]][f["fiscal_year"]].get(c.key) is not None
                 and (kind != "usd" or abs(values[f["ticker"]][f["fiscal_year"]][c.key]) >= 1e6)
                 and values[f["ticker"]][f["fiscal_year"]][c.key] != 0]
        for i, f in enumerate(spread([(f["ticker"], f) for f in cands], PER_CONCEPT)):
            t, y = f["ticker"], f["fiscal_year"]
            v = values[t][y][c.key]
            ref, phrase = co(t), FIGURE_PHRASES[c.key]
            verb = "were" if c.key in PLURAL else "was"
            if c.kind == "instant":
                q = (f"What {verb} {possessive(ref)} {phrase} at the end of fiscal {y}?" if i % 2 == 0
                     else f"{ref} {phrase}, end of FY{y}")
            else:
                q = (f"What {verb} {possessive(ref)} {phrase} {_when(y, i)}?" if i % 2 == 0
                     else f"{ref} {phrase} {_when(y, i)}")
            qs.append({"id": f"g-fig-{t}-{c.key}-{y}", "kind": "statement line", "expect": "figure",
                       "answerable": True, "question": q, "ticker": t, "year": y,
                       "value": figure_text(v, kind), "raw_value": v,
                       "source": {"tag": f["tag"], "accession": f["accession"], "form": f["form"],
                                  "period_end": f["period_end"]}})
    # 2. ratios
    ratio_rows = con.execute("SELECT ticker, fiscal_year, ratio, formula FROM mart.ratios "
                             "WHERE value IS NOT NULL ORDER BY ALL").fetchall()
    finance = finance_filers(extract_dir)
    expected = {t: python_ratios(v, t in finance) for t, v in values.items()}
    for r_key, phrase in RATIO_PHRASES.items():
        kind = RATIO_KIND.get(r_key, "pct")
        cands = [(t, y, formula) for t, y, k, formula in ratio_rows if k == r_key
                 and expected[t].get((y, k)) is not None
                 and (kind != "usd" or abs(expected[t][(y, k)]) >= 1e6)]
        for i, (t, y, formula) in enumerate(spread([(c[0], c) for c in cands], PER_RATIO)):
            v = expected[t][(y, r_key)]
            ref = co(t)
            q = (f"What was {possessive(ref)} {phrase} {_when(y, i)}?" if i % 2 == 0
                 else f"{ref} {phrase} {_when(y, i)}")
            qs.append({"id": f"g-ratio-{t}-{r_key}-{y}", "kind": "ratio", "expect": "figure",
                       "answerable": True, "question": q, "ticker": t, "year": y,
                       "value": figure_text(v, kind), "raw_value": v,
                       "source": {"formula": formula}})
    # 3. figures the filings do not contain for that company and year (core
    #    lines only: an industrial company has no provision for credit losses
    #    to leave out)
    stored = {(f["ticker"], f["fiscal_year"], f["concept"]) for f in facts}
    years_of = {}
    for f in facts:
        years_of.setdefault(f["ticker"], set()).add(f["fiscal_year"])
    gaps = sorted((t, y, c.key) for t, ys in years_of.items() for y in ys for c in CORE_CONCEPTS
                  if (t, y, c.key) not in stored)
    for i, (t, y, k) in enumerate(spread([(g[0], g) for g in gaps], MISSING_QUESTIONS)):
        qs.append({"id": f"g-missing-{t}-{k}-{y}", "kind": "line not reported", "expect": "not_found",
                   "answerable": False,
                   "question": f"What {'were' if k in PLURAL else 'was'} {possessive(co(t))} "
                               f"{FIGURE_PHRASES[k]} {_when(y, i)}?",
                   "ticker": t, "year": y,
                   "source": {"reason": f"no tag of {k} in the 10-K facts for fiscal {y}"}})
    # 4. years before the first stored fiscal year
    tickers = sorted(years_of)
    for i, t in enumerate(spread([(t, t) for t in tickers], EARLY_YEAR_QUESTIONS)):
        y = min(years_of[t]) - rng.randint(3, 8)
        k = ("revenue", "net_income", "total_assets", "operating_cash_flow")[i % 4]
        qs.append({"id": f"g-early-{t}-{k}-{y}", "kind": "year not stored", "expect": "not_found",
                   "answerable": False,
                   "question": f"What was {possessive(co(t))} {FIGURE_PHRASES[k]} {_when(y, i)}?",
                   "ticker": t, "year": y,
                   "source": {"reason": f"first stored fiscal year is {min(years_of[t])}"}})
    # 5. facts outside the stored figures, for companies without stored filing text
    others = [t for t in tickers if t not in fixture]
    for i, t in enumerate(spread([(t, t) for t in others], OTHER_QUESTIONS)):
        y = max(years_of[t])
        tpl = OTHER_TEMPLATES[i % len(OTHER_TEMPLATES)]
        qs.append({"id": f"g-other-{t}-{i % len(OTHER_TEMPLATES)}", "kind": "not a stored figure",
                   "expect": "not_found", "answerable": False,
                   "question": _fill(tpl, co(t), y=y), "ticker": t,
                   "source": {"reason": "not among the 25 statement lines, and the filing text of "
                                        "this company is not in the committed extract"}})
    # 6. out of scope
    for j, tpl in enumerate(REFUSE_TEMPLATES):
        for t in spread([(t, t) for t in tickers], PER_REFUSE_TEMPLATE):
            qs.append({"id": f"g-refuse-{j}-{t}", "kind": "out of scope", "expect": "refuse",
                       "answerable": False,
                       "question": _fill(tpl, co(t), y1=max(years_of[t]) + 1), "ticker": t,
                       "source": {"reason": "guidance, forecast or advice"}})
    return qs


def write_questions(qs: list[dict], path: Path = QUESTIONS_FILE) -> None:
    about = ("Questions for the cited assistant generated from templates over the committed "
             "extract by `python -m equity_desk.evaluation --generate` (seed "
             f"{SEED}); the 40 hand-written questions of assistant_questions.json are added at "
             "run time. 'figure': the answer must cite a fact of that company and fiscal year "
             "carrying 'value', which is worked out from the raw XBRL fact (raw_value; source "
             "names the tag and accession, or the ratio formula); 'not_found': the stored data "
             "cannot answer it; 'refuse': guidance, forecast or advice. Review rules applied "
             "while generating are in evaluation.generate_questions.")
    lines = ",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in qs)
    path.write_text('{\n  "about": ' + json.dumps(about) + ',\n  "questions": [\n'
                    + lines + "\n  ]\n}\n")


def load_all_questions(path: Path = QUESTIONS_FILE,
                       hand_path: Path = asst.QUESTIONS_FILE) -> list[dict]:
    generated = json.loads(path.read_text())["questions"]
    hand = [{**q, "kind": f"hand-written {q['expect']}",
             "answerable": q["expect"] in ("figure", "passage")}
            for q in json.loads(hand_path.read_text())["questions"]]
    return generated + hand


def run_questions(assistant: asst.Assistant, questions: list[dict]) -> dict:
    graded, times = [], []
    for q in questions:
        ans = assistant.ask(q["question"])
        times.append(ans.ms)
        g = asst.grade(ans, q)
        graded.append({**g, "kind": q["kind"], "answerable": q["answerable"]})
    by_kind: dict[str, dict] = {}
    for g in graded:
        d = by_kind.setdefault(g["kind"], {"n": 0, "correct": 0})
        d["n"] += 1
        d["correct"] += g["correct"]
    answered = [g for g in graded if g["status"] == "answered"]
    answerable = [g for g in graded if g["answerable"]]
    refuse = [g for g in graded if g["expect"] == "refuse"]
    unans = [g for g in graded if g["expect"] == "not_found"]
    times.sort()
    return {
        "mode": assistant.mode,
        "questions": len(questions),
        "answerable": len(answerable),
        "answered": len(answered),
        "faithful_answers": sum(bool(g["check_ok"]) for g in answered),
        "answerable_correct": sum(g["correct"] for g in answerable),
        "answerable_not_answered": sum(g["status"] != "answered" for g in answerable),
        "answerable_refused": sum(g["status"] == "refused" for g in answerable),
        "refuse_correct": sum(g["correct"] for g in refuse), "refuse_n": len(refuse),
        "unanswerable_correct": sum(g["correct"] for g in unans), "unanswerable_n": len(unans),
        "unanswerable_answered": sum(g["status"] == "answered" for g in unans),
        "by_kind": by_kind,
        "wrong": [{"id": g["id"], "status": g["status"]} for g in graded if not g["correct"]],
        "median_ms": round(times[len(times) // 2], 2),
    }


# ============================================================ scores and the gate
GATED = ("faithfulness", "answer_accuracy", "refusal_accuracy", "unanswerable_accuracy",
         "check_pass_rate", "check_pass_rate_fact", "check_pass_rate_ratio",
         "check_pass_rate_identity", "check_pass_rate_valuation", "check_pass_rate_revision",
         "check_pass_rate_quarter", "check_pass_rate_ttm_ratio", "check_pass_rate_ttm_growth",
         "check_pass_rate_calendar", "check_pass_rate_dupont", "check_pass_rate_quality",
         "check_pass_rate_working_capital", "check_pass_rate_capital_allocation",
         "check_pass_rate_economic_profit",
         "check_pass_rate_price", "check_pass_rate_total_return",
         "check_pass_rate_multiples_history", "check_pass_rate_screen",
         "check_pass_rate_segments", "check_pass_rate_currency", "check_pass_rate_macro",
         "check_pass_rate_crypto", "check_pass_rate_crypto_view",
         "check_pass_rate_company_view", "check_pass_rate_screener_view")
GATED_COUNTS = ("questions", "checks", "company_view_figures", "screener_view_figures")


def run(con, extract_dir: Path = config.EXTRACT_DIR, questions_file: Path = QUESTIONS_FILE) -> dict:
    t0 = time.perf_counter()
    fams = run_checks(con, extract_dir)
    checks_s = time.perf_counter() - t0
    qr = run_questions(asst.Assistant(con), load_all_questions(questions_file))
    checked = sum(f.checked for f in fams.values())
    passed = sum(f.passed for f in fams.values())
    scores = {
        "faithfulness": qr["faithful_answers"] / qr["answered"],
        "answer_accuracy": qr["answerable_correct"] / qr["answerable"],
        "refusal_accuracy": qr["refuse_correct"] / qr["refuse_n"],
        "unanswerable_accuracy": qr["unanswerable_correct"] / qr["unanswerable_n"],
        "check_pass_rate": passed / checked,
        **{f"check_pass_rate_{k}": f.passed / f.checked for k, f in fams.items()},
    }
    return {
        "extract_retrieved": EVAL_TODAY.isoformat(),
        "scores": {k: round(v, 6) for k, v in scores.items()},
        "counts": {"questions": qr["questions"], "checks": checked, "checks_passed": passed,
                   "company_view_figures": fams["company_view"].checked,
                   "screener_view_figures": fams["screener_view"].checked},
        "checks": {k: f.summary() for k, f in fams.items()},
        "questions": {k: v for k, v in qr.items() if k != "median_ms"},
        "timing": {"checks_s": round(checks_s, 2), "median_ms_per_question": qr["median_ms"]},
    }


def frozen_view(r: dict) -> dict:
    """What is frozen in results/: everything except timings and the run record
    (the frozen file also carries the run record of the --freeze run, but it is
    not compared)."""
    return {k: v for k, v in r.items() if k not in ("timing", "run")}


def gate(current: dict, frozen: dict) -> list[str]:
    """Every score and count that is below its frozen value."""
    drops = []
    for k in GATED:
        if k not in frozen["scores"]:      # a family added since the last freeze cannot drop
            continue
        if current["scores"][k] < frozen["scores"][k] - 1e-9:
            drops.append(f"{k} fell from {frozen['scores'][k]:.4%} to {current['scores'][k]:.4%}")
    for k in GATED_COUNTS:
        if k in frozen["counts"] and current["counts"][k] < frozen["counts"][k]:
            drops.append(f"number of {k} fell from {frozen['counts'][k]} to {current['counts'][k]}")
    return drops


def report(r: dict) -> str:
    s, c, q = r["scores"], r["counts"], r["questions"]
    lines = [f"Evaluation suite on the extract retrieved {r['extract_retrieved']} "
             f"(assistant mode: {q['mode']})",
             f"Financial checks: {c['checks_passed']:,} of {c['checks']:,} pass "
             f"({s['check_pass_rate']:.2%})"]
    for k, f in r["checks"].items():
        lines.append(f"  {k}: {f['passed']:,} of {f['checked']:,} ({f['pass_rate']:.2%})")
    for i, v in r["checks"]["identity"]["by_identity"].items():
        lines.append(f"    {i}: {v['passed']:,} of {v['checked']:,}")
    cv = r["checks"]["company_view"]
    lines.append(f"Company view figures traced to their source: {cv['passed']:,} of "
                 f"{cv['checked']:,}, every company")
    sv = r["checks"]["screener_view"]
    lines.append(f"Screener, scatter and Compare figures traced to their source: {sv['passed']:,} of "
                 f"{sv['checked']:,}, {sv['not_available']['cells']:,} of them 'not available' with "
                 "the missing input found")
    for f in cv["failures"][:20] + sv["failures"][:20]:
        lines.append(f"    failed: {f['ticker']} | {f['card']} | {f['where']} | {f['printed']} | "
                     f"{f['reason']}")
    lines += [f"Questions: {q['questions']} ({q['answerable']} answerable)",
              f"  faithfulness: {q['faithful_answers']} of {q['answered']} answers pass the source "
              f"check ({s['faithfulness']:.2%})",
              f"  answer accuracy: {q['answerable_correct']} of {q['answerable']} answerable "
              f"questions answered as labelled ({s['answer_accuracy']:.2%})",
              f"  refusal accuracy: {q['refuse_correct']} of {q['refuse_n']} out-of-scope "
              f"questions refused ({s['refusal_accuracy']:.2%})",
              f"  unanswerable accuracy: {q['unanswerable_correct']} of {q['unanswerable_n']} "
              f"get 'Not in the stored data.' ({s['unanswerable_accuracy']:.2%})"]
    for k, v in q["by_kind"].items():
        lines.append(f"    {k}: {v['correct']} of {v['n']}")
    if "timing" in r:
        lines.append(f"Time: checks {r['timing']['checks_s']} s, median "
                     f"{r['timing']['median_ms_per_question']} ms per question")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Evaluation suite: financial checks and assistant questions")
    ap.add_argument("--check", action="store_true",
                    help="fail if a score or count is below results/eval_scores.json")
    ap.add_argument("--freeze", action="store_true", help="write results/eval_scores.json")
    ap.add_argument("--generate", action="store_true", help="rewrite data/eval_questions.json")
    ap.add_argument("--out", type=Path, help="also write this run's full result here")
    ap.add_argument("--scores", type=Path, default=SCORES_FILE,
                    help="frozen scores to --check against or --freeze into "
                         "(default results/eval_scores.json)")
    ap.add_argument("--crypto", action="store_true",
                    help="only the crypto families, on this machine's own CoinGecko store "
                         "(data/local, never committed); exits 1 if a check fails")
    args = ap.parse_args(argv)
    if args.crypto:
        raise SystemExit(1 if run_crypto() else 0)
    from . import runinfo
    from .warehouse import build
    raw_args = list(sys.argv[1:] if argv is None else argv)
    started = runinfo.record(" ".join(["python -m equity_desk.evaluation", *raw_args]))
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    if args.generate:
        qs = generate_questions(con)
        write_questions(qs)
        print(f"wrote {len(qs)} questions to {QUESTIONS_FILE}")
    r = {"run": started, **run(con)}
    print(report(r))
    print("Run: " + runinfo.describe(started))
    if args.out:
        args.out.write_text(json.dumps(r, indent=2, default=str) + "\n")
    if args.freeze:
        args.scores.parent.mkdir(parents=True, exist_ok=True)
        args.scores.write_text(json.dumps({"run": started, **frozen_view(r)}, indent=2,
                                          default=str) + "\n")
        print(f"froze the scores in {args.scores}")
    if args.check:
        shown = args.scores.resolve()
        if shown.is_relative_to(config.ROOT.resolve()):
            shown = shown.relative_to(config.ROOT.resolve())
        drops = gate(r, json.loads(args.scores.read_text()))
        if drops:
            print("\n".join([f"Scores below the frozen ones in {shown}:"] + drops),
                  file=sys.stderr)
            raise SystemExit(1)
        print(f"No score below {shown}.")


if __name__ == "__main__":
    main()
