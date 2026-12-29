"""Backtest the default DCF on past 10-K filings against the price two years later.

For every company with stored daily prices and every fiscal year:

1. The filing date is the day the 10-K for that fiscal year was filed: the
   earliest filing date of any annual-report fact for a period that ends on
   that fiscal year end.
2. Only what was public on that day is used. Every XBRL fact filed later is
   removed before normalising, so a figure restated in a later 10-K enters
   with the value first reported, and later fiscal years do not exist yet.
   The 10-year Treasury yield is the last one published on or before the
   filing date, and the share count is the latest cover-page count filed on
   or before it (the one on the 10-K itself).
3. The DCF runs with every default assumption from valuation.py, exactly as
   the Company view would have shown it on the filing date: the beta is
   regressed on the 60 monthly returns of the stock and SPY before the filing
   date, from the closes stored up to that day (the filing day's close ends
   the last month). The closes start in December 2016, so a 10-K filed from
   mid-December 2021 has its 60 returns; an earlier one, or one of a company
   listed later, gets beta 1 with the number of returns it had. The debt
   weight uses the close on the filing date (book equity when no close within
   a week before it is stored, which no case needs now that the closes start
   before the first fiscal year kept). A case whose defaults or base figures
   are incomplete is skipped, with the reason.
4. The later price is the last stored close on or before the date two years
   after filing. A case is kept only if such a close exists within a week of
   that date. Stored closes are adjusted for every later split, so the share
   count is multiplied by each split ratio after its cover-page date.

For each case the backtest reports:

  gap = DCF value per share / later price - 1      (negative: DCF below price)

and, since an owner over the two years also received the dividends, the gap
against the later price plus the cash dividends per share going ex after the
filing date up to the later close's date (raw.dividends, on the closes'
split basis), not reinvested:

  gap with dividends = DCF value per share / (later price + dividends) - 1

A DCF values the cash flows to owners, dividends included, so the price
alone understates what the value is compared with by the dividends paid out
in between (issue 161). Both gaps are reported on the same cases.

Each case also keeps the value with the terminal rule before issue 173 (the
RONIC switch off: the year-5 reinvestment rate kept for ever) on the same
inputs, so the report gives the median gap with the old and the new rule.
The default RONIC is the default WACC, so under the new rule growth after
year five adds no value; the old rule lets it add value without paying for it.

and the market-implied terminal growth: the terminal growth rate that, at the
same WACC and the same five forecast years, makes the DCF equal to the later
price. It is read on the old rule's terminal cash flow: under the new rule
with RONIC equal to the WACC terminal growth does not move the value at all,
so no growth reaches any price. Because only the terminal value depends on terminal growth, it has a
closed form. The equity value the price implies is price x shares, so the
terminal value the price needs is

  TV* = (price x shares + net claims - PV of years 1-5) x (1 + r)^5

where net claims are the DCF's bridge, debt + preferred stock +
noncontrolling interests - cash - short-term investments (bridge.py), and
(1 + r)^5 becomes (1 + r)^4.5 with mid-year discounting

On the old rule, with C = NOPAT_5 x (1 - reinvestment rate) - the stock pay line's share s*
x revenue_5 and W = working capital share x revenue_5, year 6 cash flow is C x (1 + g) - W x g, and TV* = that / (r - g)
solves to

  g* = (TV* x r - C) / (TV* + C - W)

which is (TV* x r - FCF_5) / (TV* + FCF_5) when W = 0. When TV* <= 0 (the
price is below the five forecast years plus net cash), C <= 0, or the
solution is not below r or gives a year-6 cash flow at or below zero, no
terminal growth gives the price and g* is None. The case is
"inside the grid" when g* lies within the terminal growth columns of the
sensitivity grid (base terminal growth -1 to +1 point), i.e. when moving
terminal growth inside the grid alone could reach the later price.

Stock-based compensation is a cost counted once, as in the app: inside the
operating margin where the reinvestment rate comes from capex and
depreciation, otherwise subtracted at its default share of revenue (the last
three fiscal years known on the filing date); a case of the second kind
whose filings by then tag no stock-based compensation is skipped with that
reason. Each case also keeps the value with stock pay added back (the switch
off) on the same inputs where stock pay is tagged, so the report compares
the median gap with and without it. The value before the WACC (beta 1, no
debt weight, no working capital) keeps stock pay counted, so it isolates the
WACC.

Each case also keeps the value with the synthetic cost of debt switch on
(credit.py): the interest coverage of the fiscal year, from the facts filed
by then, mapped to its rating and default spread in the committed table,
plus the 10-year Treasury on the filing date. A finance filer (SIC 6000 to
6799) or a year without a coverage has none, and the report compares the
median gap with the switch off and on over the cases that have one. The
table is the one retrieved in 2026 (data as of January 2026); the spreads
of earlier years are not stored, so this measures the rating method, not
what the table said on each filing date.

Run:  python -m equity_desk.backtest
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from . import config
from . import credit
from . import share_classes
from . import valuation as val
from .fetch import ANNUAL_FORMS
from .prices import load_splits, split_factor
from .xbrl_normalise import normalise

HORIZON_YEARS = 2
# Lines the default DCF reads; used to list inputs whose first-reported value
# differs from the value in the latest filings.
DCF_LINES = ("revenue", "operating_income", "income_tax", "pretax_income", "capex",
             "depreciation", "operating_cash_flow", "long_term_debt", "short_term_debt", "cash")
MAX_PRICE_STALENESS_DAYS = 7   # the later close must be within a week of the target date


def known_on(company_facts: dict, as_of: str) -> dict:
    """A copy of the company facts with every fact filed after `as_of` removed."""
    out = {**company_facts, "facts": {}}
    for taxonomy, tags in company_facts.get("facts", {}).items():
        kept = {}
        for tag, body in tags.items():
            units = {u: [r for r in rows if r.get("filed", "") <= as_of]
                     for u, rows in body.get("units", {}).items()}
            units = {u: rows for u, rows in units.items() if rows}
            if units:
                kept[tag] = {**body, "units": units}
        out["facts"][taxonomy] = kept
    return out


def filing_dates(company_facts: dict) -> dict[int, tuple[str, str]]:
    """{fiscal year: (filing date, accession)} of the first annual report that
    covers each fiscal year, read from the full-year facts in the full history."""
    first: dict[int, tuple[str, str]] = {}
    for f in normalise(company_facts, "").history:
        if f.form not in ANNUAL_FORMS:
            continue
        cur = first.get(f.fiscal_year)
        if cur is None or (f.filed, f.accession) < cur:
            first[f.fiscal_year] = (f.filed, f.accession)
    return dict(sorted(first.items()))


def wide_rows(company_facts: dict, ticker: str) -> list[dict]:
    """Rows shaped like mart.fundamentals_wide plus revenue_growth and
    revenue_cagr_3y, oldest first, computed with the same rules as ratios.sql."""
    n = normalise(company_facts, ticker)
    by_year: dict[int, dict] = {}
    for f in n.chosen:
        by_year.setdefault(f.fiscal_year, {"ticker": ticker, "fiscal_year": f.fiscal_year})[f.concept] = f.value
    years = sorted(by_year)
    rows = []
    for i, y in enumerate(years):
        r = by_year[y]
        rev = r.get("revenue")
        prev = by_year.get(y - 1) if i >= 1 and years[i - 1] == y - 1 else None
        prev3 = by_year.get(y - 3) if i >= 3 and years[i - 3] == y - 3 else None
        r["revenue_growth"] = (rev / prev["revenue"] - 1
                               if prev and rev is not None and prev.get("revenue") else None)
        p3 = prev3.get("revenue") if prev3 else None
        r["revenue_cagr_3y"] = ((rev / p3) ** (1 / 3) - 1
                                if p3 is not None and p3 > 0 and rev is not None and rev > 0 else None)
        rows.append(r)
    return rows


def shares_on(company_facts: dict, as_of: str) -> tuple[float, str] | None:
    """Latest cover-page share count filed on or before `as_of`, with its date."""
    rows = (company_facts.get("facts", {}).get("dei", {})
            .get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []))
    rows = [r for r in rows if r.get("filed", "") <= as_of]
    if not rows:
        return None
    r = max(rows, key=lambda r: (r["filed"], r["end"]))
    return float(r["val"]), r["end"]


def two_years_later(d: str) -> date:
    x = date.fromisoformat(d)
    try:
        return x.replace(year=x.year + HORIZON_YEARS)
    except ValueError:          # 29 February
        return x.replace(year=x.year + HORIZON_YEARS, day=28)


def implied_terminal_growth(result: val.DCFResult, base: val.Base, price: float) -> float | None:
    """Terminal growth at the same discount rate that makes the value per share
    equal `price` (closed form, see the module docstring; under the RONIC rule
    g* = (TV* x r - P) / (TV* + Q), DCFResult.growth_for); None if none does.
    With the fade on the forecast years 6-10 are held as the sliders fade them."""
    tv_needed = (price * base.shares + base.net_claims - result.pv_fcf) / result.terminal_discount
    return result.growth_for(tv_needed)


@dataclass
class Case:
    ticker: str
    fiscal_year: int
    filed: str
    accession: str
    risk_free: float
    risk_free_date: str
    wacc: float
    beta_how: str
    debt_weight_how: str
    shares: float              # split-adjusted to the stored price basis
    split_factor: float
    dcf_per_share: float
    weights: str               # "market" (close on the filing date) or "book" (no close stored)
    previous_per_share: float  # before the WACC: beta 1, no debt weight, no working capital (stock pay counted)
    previous_gap: float
    # The terminal rule before issue 173 (RONIC switch off) on the same inputs.
    old_rule_per_share: float
    old_rule_gap: float
    # The same DCF with stock-based compensation added back (switch off);
    # None when the filings by then tag no stock pay to add back.
    no_sbc_per_share: float | None
    no_sbc_gap: float | None
    later_date: str
    later_price: float
    gap: float
    dividends: float             # cash per share going ex after the filing date up to later_date
    dividend_gap: float          # DCF value / (later price + dividends) - 1
    implied_terminal_growth: float | None
    grid_growth_low: float
    grid_growth_high: float
    inside_grid: bool
    price_in_grid_values: bool   # later price between the lowest and highest of the 25 grid cells
    terminal_share: float
    assumptions: dict
    sbc_in_margin: bool          # stock pay inside the margin (rule 1), else a separate line
    # The synthetic cost of debt switch on (credit.py); None for a finance
    # filer or a year without an interest coverage.
    synthetic_rating: str | None
    synthetic_cost_of_debt: float | None
    synthetic_per_share: float | None
    synthetic_gap: float | None
    restated: list[str]          # "FY2021 revenue": first-reported input that differs today


def _yield_on(yields: list[tuple[str, float]], d: str) -> tuple[float, str] | None:
    got = [(day, y) for day, y in yields if day <= d]
    return (got[-1][1] / 100, got[-1][0]) if got else None


def _price_on_or_before(closes: list[tuple[str, float]], d: date) -> tuple[float, str] | None:
    got = [(day, c) for day, c in closes if day <= d.isoformat()]
    if not got or (d - date.fromisoformat(got[-1][0])).days > MAX_PRICE_STALENESS_DAYS:
        return None
    return got[-1][1], got[-1][0]


def run_company(company_facts: dict, ticker: str, closes: list[tuple[str, float]],
                yields: list[tuple[str, float]], splits: list[dict],
                market_closes: list[tuple[str, float]] | None = None,
                financial: bool = False, dividends: list[tuple[str, float]] | None = None
                ) -> tuple[list[Case], list[dict]]:
    """Every backtest case for one company, and the skipped fiscal years with reasons.
    closes, yields and market_closes (SPY, for the beta) are (ISO date, value)
    pairs in date order; dividends are (ex-date, cash per share on the closes'
    basis) pairs."""
    cases, skipped = [], []
    today = {r["fiscal_year"]: r for r in wide_rows(company_facts, ticker)}
    for fy, (filed, accn) in filing_dates(company_facts).items():
        later = _price_on_or_before(closes, two_years_later(filed))
        if later is None:
            # Not a case: no stored price two years after this filing.
            continue
        known = known_on(company_facts, filed)
        rows = [r for r in wide_rows(known, ticker) if r["fiscal_year"] <= fy]
        why = []
        if not rows or rows[-1]["fiscal_year"] != fy:
            why.append(f"FY{fy} not in the facts filed by {filed}")
        sh = shares_on(company_facts, filed)
        rf = _yield_on(yields, filed)
        # The close on the filing date, on the stored (split-adjusted) basis, for the debt weight.
        then = _price_on_or_before(closes, date.fromisoformat(filed))
        factor = split_factor(splits, sh[1]) if sh else 1.0
        beta = val.estimate_beta([c for c in closes if c[0] <= filed],
                                 [c for c in (market_closes or []) if c[0] <= filed])
        market = val.Market(ticker=ticker, risk_free=rf[0] if rf else None,
                            price=then[0] if then else None, price_date=then[1] if then else None,
                            shares=sh[0] * factor if sh else None, beta=beta)
        defaults = val.defaults_from_filings(rows, market) if rows else {}
        in_margin = val.sbc_in_margin(rows)
        # With the switch on the stock pay share is needed only where the
        # reinvestment rate comes from reported free cash flow (rule 2).
        why += [f"{k}: {d.how}" for k, d in defaults.items() if d.value is None
                and not (k == "sbc_rate" and in_margin)]
        last = rows[-1] if rows else {}
        needed = ("revenue", "long_term_debt", "short_term_debt", "cash")
        why += [f"{k} not available for FY{fy}" for k in needed if last.get(k) is None]
        if sh is None:
            why.append(f"no cover-page share count filed by {filed}")
        if rf is None:
            why.append(f"no stored 10-year Treasury yield on or before {filed}")
        if why:
            skipped.append({"ticker": ticker, "fiscal_year": fy, "filed": filed, "reasons": why})
            continue
        base, _ = val.make_base(last, sh[0] * factor)
        sbc_known = defaults["sbc_rate"].value is not None
        a = val.Assumptions(risk_free=rf[0], sbc_in_margin=in_margin, ronic_rule=True,
                            **{s.key: defaults[s.key].value for s in val.SPECS if s.key != "sbc_rate"},
                            sbc_rate=defaults["sbc_rate"].value if sbc_known else 0.0)
        if a.discount_rate <= a.terminal_growth:
            # A perpetuity growing as fast as its discount rate has no finite value.
            skipped.append({"ticker": ticker, "fiscal_year": fy, "filed": filed, "reasons": [
                f"WACC {a.discount_rate:.2%} is not above terminal growth {a.terminal_growth:.2%}, "
                "so the DCF has no finite value"]})
            continue
        res = val.dcf(base, a)
        # The method before the WACC, on the same inputs, for comparison. Stock
        # pay stays counted, so the comparison isolates the WACC.
        # RONIC follows that method's own discount rate, so growth adds no
        # value in either and the comparison stays the WACC's.
        prev = val.dcf(base, replace(a, beta=1.0, debt_weight=0.0, working_capital_rate=0.0,
                                     ronic=None))
        old = val.dcf(base, replace(a, ronic_rule=False))
        # With the switch off an untagged share would add back nothing, so
        # those cases have no value with stock pay added back.
        off = replace(a, count_sbc=False)
        no_sbc = val.dcf(base, off) if sbc_known or not off.uses_sbc_rate else None
        rating = None if financial else credit.rating_from_row(last)
        syn = None
        if rating is not None and rating.available:
            moved = replace(a, synthetic_cost_of_debt=rf[0] + rating.spread, synthetic_debt=True)
            if moved.discount_rate > moved.terminal_growth:
                syn = val.dcf(base, moved)
        grid = val.sensitivity(base, a)
        cells = [v for row in grid.values for v in row if v is not None]
        g_star = implied_terminal_growth(old, base, later[0])
        received = sum(a_ for d, a_ in (dividends or []) if filed < d <= later[1])
        lo, hi = min(grid.growths), max(grid.growths)
        restated = [f"FY{r['fiscal_year']} {k}" for r in rows if r["fiscal_year"] > fy - val.HISTORY_YEARS
                    for k in DCF_LINES if r.get(k) != today.get(r["fiscal_year"], {}).get(k)]
        cases.append(Case(
            ticker=ticker, fiscal_year=fy, filed=filed, accession=accn,
            risk_free=rf[0], risk_free_date=rf[1], wacc=a.wacc, beta_how=defaults["beta"].how,
            debt_weight_how=defaults["debt_weight"].how, shares=base.shares, split_factor=factor,
            dcf_per_share=res.per_share, weights="market" if then else "book",
            previous_per_share=prev.per_share, previous_gap=prev.per_share / later[0] - 1,
            old_rule_per_share=old.per_share, old_rule_gap=old.per_share / later[0] - 1,
            no_sbc_per_share=no_sbc.per_share if no_sbc else None,
            no_sbc_gap=no_sbc.per_share / later[0] - 1 if no_sbc else None,
            later_date=later[1], later_price=later[0],
            gap=res.per_share / later[0] - 1, implied_terminal_growth=g_star,
            dividends=received, dividend_gap=res.per_share / (later[0] + received) - 1,
            grid_growth_low=lo, grid_growth_high=hi,
            inside_grid=g_star is not None and lo - 1e-12 <= g_star <= hi + 1e-12,
            price_in_grid_values=min(cells) <= later[0] <= max(cells),
            terminal_share=res.terminal_share,
            assumptions={s.key: defaults[s.key].value for s in val.SPECS}, restated=restated,
            sbc_in_margin=in_margin,
            synthetic_rating=rating.rating if syn else None,
            synthetic_cost_of_debt=rf[0] + rating.spread if syn else None,
            synthetic_per_share=syn.per_share if syn else None,
            synthetic_gap=syn.per_share / later[0] - 1 if syn else None))
    return cases, skipped


def _by_filing_year(cases: list[Case]) -> dict[str, dict]:
    """Cases grouped by the calendar year of the filing date, with the 10-year
    yield range of that year's filings."""
    out = {}
    for y in sorted({c.filed[:4] for c in cases}):
        cs = [c for c in cases if c.filed[:4] == y]
        out[y] = {"cases": len(cs),
                  "median_abs_gap": statistics.median(abs(c.gap) for c in cs),
                  "median_abs_gap_previous": statistics.median(abs(c.previous_gap) for c in cs),
                  "inside_grid": sum(c.inside_grid for c in cs),
                  "risk_free_low": min(c.risk_free for c in cs),
                  "risk_free_high": max(c.risk_free for c in cs),
                  "wacc_low": min(c.wacc for c in cs),
                  "wacc_high": max(c.wacc for c in cs)}
    return out


def _by_weights(cases: list[Case]) -> dict[str, dict]:
    """Cases grouped by whether the debt weight used the close on the filing
    date (market) or book equity (no close stored that early)."""
    out = {}
    for w in ("market", "book"):
        cs = [c for c in cases if c.weights == w]
        if cs:
            out[w] = {"cases": len(cs),
                      "median_abs_gap": statistics.median(abs(c.gap) for c in cs),
                      "median_abs_gap_previous": statistics.median(abs(c.previous_gap) for c in cs),
                      "debt_weight_low": min(c.assumptions["debt_weight"] for c in cs),
                      "debt_weight_high": max(c.assumptions["debt_weight"] for c in cs),
                      "wacc_low": min(c.wacc for c in cs), "wacc_high": max(c.wacc for c in cs)}
    return out


def _regressed(c) -> bool:
    """Whether a case's beta was regressed (the default's text starts with
    the number of returns), not the average-risk 1 for too few returns."""
    how = c.beta_how if isinstance(c, Case) else c["beta_how"]
    return not how.startswith("1, average market risk")


def _by_beta(cases: list[Case]) -> dict[str, dict]:
    """Cases grouped by whether the beta was regressed on 60 monthly returns
    before the filing date or set to 1 for want of them."""
    out = {}
    for key, cs in (("regressed", [c for c in cases if _regressed(c)]),
                    ("one", [c for c in cases if not _regressed(c)])):
        if cs:
            out[key] = {"cases": len(cs),
                        "first_filed": min(c.filed for c in cs),
                        "last_filed": max(c.filed for c in cs),
                        "beta_low": min(c.assumptions["beta"] for c in cs),
                        "beta_median": statistics.median(c.assumptions["beta"] for c in cs),
                        "beta_high": max(c.assumptions["beta"] for c in cs),
                        "median_abs_gap": statistics.median(abs(c.gap) for c in cs),
                        "median_abs_gap_previous": statistics.median(abs(c.previous_gap) for c in cs),
                        "inside_grid": sum(c.inside_grid for c in cs)}
    return out


def _with_dividends(cases: list[Case]) -> dict:
    """The median gap with and without the dividends received, on the same
    cases: all of them, and the ones that received a dividend."""
    paying = [c for c in cases if c.dividends > 0]
    med = statistics.median
    return {
        "median_abs_gap_with_dividends": med(abs(c.dividend_gap) for c in cases) if cases else None,
        "median_gap_with_dividends": med(c.dividend_gap for c in cases) if cases else None,
        "dcf_below_later_value_with_dividends": sum(c.dividend_gap < 0 for c in cases),
        "cases_paying": len(paying),
        "median_abs_gap_paying": med(abs(c.gap) for c in paying) if paying else None,
        "median_abs_gap_paying_with_dividends": (med(abs(c.dividend_gap) for c in paying)
                                                 if paying else None),
        "median_gap_paying": med(c.gap for c in paying) if paying else None,
        "median_gap_paying_with_dividends": med(c.dividend_gap for c in paying) if paying else None,
        "median_dividends_to_later_price": (med(c.dividends / c.later_price for c in paying)
                                            if paying else None),
    }


def summarise(cases: list[Case], skipped: list[dict]) -> dict:
    n = len(cases)
    abs_gaps = [abs(c.gap) for c in cases]
    implied = [c.implied_terminal_growth for c in cases if c.implied_terminal_growth is not None]
    off = [c for c in cases if c.no_sbc_gap is not None]
    rates = [c.assumptions["sbc_rate"] for c in cases if c.assumptions["sbc_rate"] is not None]
    rated = [c for c in cases if c.synthetic_gap is not None]
    return {
        "horizon_years": HORIZON_YEARS,
        "cases": n,
        "companies": sorted({c.ticker for c in cases}),
        "skipped": len(skipped),
        "median_abs_gap": statistics.median(abs_gaps) if n else None,
        "median_gap": statistics.median(c.gap for c in cases) if n else None,
        "median_abs_gap_previous": statistics.median(abs(c.previous_gap) for c in cases) if n else None,
        "previous_below_later_price": sum(c.previous_gap < 0 for c in cases),
        "median_abs_gap_old_rule": statistics.median(abs(c.old_rule_gap) for c in cases) if n else None,
        "median_gap_old_rule": statistics.median(c.old_rule_gap for c in cases) if n else None,
        "old_rule_below_later_price": sum(c.old_rule_gap < 0 for c in cases),
        "old_rule_above_new": sum(c.old_rule_per_share > c.dcf_per_share for c in cases),
        "cases_no_sbc": len(off),
        "median_abs_gap_no_sbc": statistics.median(abs(c.no_sbc_gap) for c in off) if off else None,
        "median_gap_no_sbc": statistics.median(c.no_sbc_gap for c in off) if off else None,
        "no_sbc_below_later_price": sum(c.no_sbc_gap < 0 for c in off),
        "median_sbc_rate": statistics.median(rates) if rates else None,
        "cases_synthetic": len(rated),
        "median_abs_gap_rated_off": statistics.median(abs(c.gap) for c in rated) if rated else None,
        "median_abs_gap_synthetic": (statistics.median(abs(c.synthetic_gap) for c in rated)
                                     if rated else None),
        "median_gap_rated_off": statistics.median(c.gap for c in rated) if rated else None,
        "median_gap_synthetic": statistics.median(c.synthetic_gap for c in rated) if rated else None,
        "median_cost_of_debt_rated": (statistics.median(c.assumptions["cost_of_debt"] for c in rated)
                                      if rated else None),
        "median_synthetic_cost_of_debt": (statistics.median(c.synthetic_cost_of_debt for c in rated)
                                          if rated else None),
        "synthetic_above_default": sum(c.synthetic_cost_of_debt > c.assumptions["cost_of_debt"]
                                       for c in rated),
        "cases_sbc_in_margin": sum(c.sbc_in_margin for c in cases),
        "dcf_below_later_price": sum(c.gap < 0 for c in cases),
        **_with_dividends(cases),
        "inside_grid": sum(c.inside_grid for c in cases),
        "share_inside_grid": sum(c.inside_grid for c in cases) / n if n else None,
        "price_in_grid_values": sum(c.price_in_grid_values for c in cases),
        "no_implied_growth": n - len(implied),
        "median_implied_terminal_growth": statistics.median(implied) if implied else None,
        "cases_with_restated_inputs": sum(bool(c.restated) for c in cases),
        "by_filing_year": _by_filing_year(cases),
        "by_weights": _by_weights(cases),
        "by_beta": _by_beta(cases),
        "case_list": [c.__dict__ for c in cases],
        "skipped_list": skipped,
    }


def run(con, extract_dir: Path = config.EXTRACT_DIR) -> dict:
    """Backtest every company with stored stock prices, reading prices and yields
    from the warehouse and the facts from the extract."""
    yields = [(str(d), y) for d, y in con.execute(
        "SELECT date, yield_pct FROM raw.treasury_yields WHERE tenor = '10 Yr' ORDER BY date").fetchall()]
    tickers = [t for (t,) in con.execute(
        "SELECT DISTINCT symbol FROM raw.prices WHERE asset_class = 'stock' ORDER BY 1").fetchall()]
    market = val.stored_closes(con, val.MARKET_SYMBOL)
    sic = dict(con.execute("SELECT ticker, sic FROM raw.companies").fetchall())
    cases, skipped = [], []
    for t in tickers:
        closes = val.stored_closes(con, t)
        # A multi-class company's cover counts are its classes summed (share_classes.py).
        facts = share_classes.load_facts(extract_dir, t)
        divs = [(str(d), a) for d, a in con.execute(
            "SELECT ex_date, amount FROM raw.dividends WHERE symbol = ? ORDER BY ex_date", [t]).fetchall()]
        c, s = run_company(facts, t, closes, yields, load_splits(t, extract_dir), market,
                           financial=str(sic.get(t) or "").startswith(val.FINANCE_SIC_PREFIXES),
                           dividends=divs)
        cases += c
        skipped += s
    return summarise(cases, skipped)


def report(b: dict) -> str:
    lines = [f"Valuation backtest, default DCF on each 10-K against the close {b['horizon_years']} "
             f"years after filing: {b['cases']} cases ({', '.join(b['companies'])}), "
             f"{b['skipped']} skipped"]
    if b["cases"]:
        lines += [
            f"  median absolute gap {b['median_abs_gap']:.1%} (median gap {b['median_gap']:+.1%}); "
            f"DCF below the later price in {b['dcf_below_later_price']} of {b['cases']}",
            f"  terminal value with the rule before issue 173 (year-5 reinvestment rate kept for "
            f"ever, RONIC switch off) on the same cases: median absolute gap "
            f"{b['median_abs_gap_old_rule']:.1%} (median gap {b['median_gap_old_rule']:+.1%}) "
            f"against {b['median_abs_gap']:.1%} ({b['median_gap']:+.1%}) with RONIC = WACC; "
            f"below the later price in {b['old_rule_below_later_price']} of {b['cases']}; the old "
            f"rule's value higher in {b['old_rule_above_new']} of {b['cases']}",
            f"  with the dividends received over the {b['horizon_years']} years added to the later "
            f"price: median absolute gap {b['median_abs_gap_with_dividends']:.1%} (median gap "
            f"{b['median_gap_with_dividends']:+.1%}); DCF below in "
            f"{b['dcf_below_later_value_with_dividends']} of {b['cases']}; on the "
            f"{b['cases_paying']} cases that received a dividend {b['median_abs_gap_paying']:.1%} "
            f"without and {b['median_abs_gap_paying_with_dividends']:.1%} with (median gap "
            f"{b['median_gap_paying']:+.1%} and {b['median_gap_paying_with_dividends']:+.1%}), "
            f"dividends a median {b['median_dividends_to_later_price']:.1%} of the later price",
            f"  stock-based compensation counted once: inside the operating margin for "
            f"{b['cases_sbc_in_margin']} of {b['cases']} cases (reinvestment from capex and "
            f"depreciation), a separate line for the rest",
            f"  stock-based compensation added back (switch off) on the {b['cases_no_sbc']} cases "
            f"that tag it: median absolute "
            f"gap {b['median_abs_gap_no_sbc']:.1%} (median gap {b['median_gap_no_sbc']:+.1%}), below "
            f"the later price in {b['no_sbc_below_later_price']} of {b['cases_no_sbc']}; median stock pay "
            f"{b['median_sbc_rate']:.2%} of revenue",
            f"  synthetic cost of debt (switch on) on the {b['cases_synthetic']} cases with an interest "
            f"coverage: median absolute gap {b['median_abs_gap_synthetic']:.1%} (median gap "
            f"{b['median_gap_synthetic']:+.1%}) against {b['median_abs_gap_rated_off']:.1%} "
            f"({b['median_gap_rated_off']:+.1%}) with it off; median cost of debt "
            f"{b['median_synthetic_cost_of_debt']:.2%} synthetic against "
            f"{b['median_cost_of_debt_rated']:.2%} from interest over average debt, the synthetic "
            f"higher in {b['synthetic_above_default']} of {b['cases_synthetic']}",
            f"  before the WACC (beta 1, no debt weight, no working capital, stock pay counted) on "
            f"the same cases: median "
            f"absolute gap {b['median_abs_gap_previous']:.1%}, below the later price in "
            f"{b['previous_below_later_price']} of {b['cases']}",
            f"  market-implied terminal growth (old rule's terminal cash flow) inside the grid: "
            f"{b['inside_grid']} of {b['cases']} "
            f"({b['share_inside_grid']:.0%}); no terminal growth reaches the price in "
            f"{b['no_implied_growth']}; later price within the grid's values in "
            f"{b['price_in_grid_values']} of {b['cases']}",
            f"  cases using a first-reported figure that a later 10-K changed: "
            f"{b['cases_with_restated_inputs']} of {b['cases']}",
        ]
        for w, v in b["by_weights"].items():
            lines.append(f"  {w} weights: {v['cases']} cases, debt weight {v['debt_weight_low']:.1%} to "
                         f"{v['debt_weight_high']:.1%}, WACC {v['wacc_low']:.2%} to {v['wacc_high']:.2%}, "
                         f"median absolute gap {v['median_abs_gap']:.1%} (before the WACC "
                         f"{v['median_abs_gap_previous']:.1%})")
        for k, v in b["by_beta"].items():
            what = ("beta regressed on 60 monthly returns" if k == "regressed"
                    else "beta 1 (fewer than 60 monthly returns before the filing)")
            lines.append(f"  {what}: {v['cases']} cases filed {v['first_filed']} to {v['last_filed']}, "
                         f"beta {v['beta_low']:.2f} to {v['beta_high']:.2f} (median "
                         f"{v['beta_median']:.2f}), median absolute gap {v['median_abs_gap']:.1%} "
                         f"(before the WACC {v['median_abs_gap_previous']:.1%}), inside the grid "
                         f"{v['inside_grid']}")
        for y, v in b["by_filing_year"].items():
            lines.append(f"  filed in {y}: {v['cases']} cases, 10-year yield {v['risk_free_low']:.2%} to "
                         f"{v['risk_free_high']:.2%}, WACC {v['wacc_low']:.2%} to {v['wacc_high']:.2%}, "
                         f"median absolute gap {v['median_abs_gap']:.1%} (before the WACC "
                         f"{v['median_abs_gap_previous']:.1%}), "
                         f"inside the grid {v['inside_grid']}")
    for c in b["case_list"]:
        g = c["implied_terminal_growth"]
        lines.append(f"  {c['ticker']} FY{c['fiscal_year']} filed {c['filed']}: WACC {c['wacc']:.2%}, DCF "
                     f"${c['dcf_per_share']:,.2f} vs ${c['later_price']:,.2f} on {c['later_date']} "
                     f"({c['gap']:+.1%}; with ${c['dividends']:,.2f} of dividends "
                     f"{c['dividend_gap']:+.1%}), implied terminal growth "
                     f"{'none' if g is None else f'{g:.2%}'}")
    for s in b["skipped_list"]:
        lines.append(f"  skipped {s['ticker']} FY{s['fiscal_year']}: {s['reasons'][0]}")
    return "\n".join(lines)


def main() -> None:
    from .warehouse import build
    con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22))
    print(report(run(con)))


if __name__ == "__main__":
    main()
