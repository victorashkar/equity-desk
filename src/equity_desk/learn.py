"""Learn tab: short lessons with worked examples on the stored data, and
'explain this' for any statement line or ratio.

Lessons
    Six lessons (LESSONS): reading the three statements, margins, ROE against
    ROIC, the DCF, market multiples and the chart indicators. The text of each
    comes from the concept dictionary (concepts.py: each line's plain-English
    meaning and XBRL tags), the ratio formulas (queries.RATIO_LABELS and
    RATIO_MEANING below), the DCF assumption notes (valuation.SPECS) and the
    indicator definitions (indicators.py).

    The worked example of a lesson is computed for one company, by default
    the latest fiscal year, from the warehouse: every input is a stored value
    with its XBRL tag and accession number (or a stored close with its date),
    and every step shows the arithmetic with those numbers. The arithmetic is
    done here, step by step, apart from the SQL and modules the app uses, and
    the example then compares its result with the figure the rest of the app
    shows (mart.ratios, mart.valuation_snapshot, valuation.dcf,
    indicators.py). A lesson whose inputs are missing says which ones and has
    no example; nothing is filled in.

Explainers
    explain() answers 'what is this line or ratio and where does this number
    come from' with the assistant's cited mode (assistant.py): a definition
    source [D1] from the concept dictionary or the ratio formula, the figure
    [F1] with its tag and accession number, for a ratio its inputs [F2 ...],
    and, when the company's stored 10-K prints the figure, the passage where
    it appears [P1]. The answer passes the assistant's check (every sentence
    cited, every number in a cited source) or is not shown. With a local
    Ollama model the model writes the explanation from those sources only and
    falls back to the template answer if its text fails the check.

Run:  python -m equity_desk.learn --lesson roe_roic --ticker AAPL
      python -m equity_desk.learn --check    (every lesson on every company)
"""

from __future__ import annotations

import argparse
import math
import re
import time
import urllib.error
from dataclasses import dataclass, field

from . import assistant as asst
from . import indicators as ind
from . import queries
from . import search as srch
from . import valuation as val
from .concepts import CONCEPTS, CONCEPTS_BY_KEY
from .queries import fmt

# A worked number matches the app's figure when they differ by less than this
# share of the figure (floating point only; both come from the same inputs).
REL_TOL = 1e-9

# Plain-English meaning of each ratio, shown with its formula.
RATIO_MEANING = {
    "gross_margin": "the share of each dollar of sales left after the direct cost of what was sold",
    "operating_margin": "the share of each dollar of sales left as profit from the core business, "
                        "before interest and tax",
    "net_margin": "the share of each dollar of sales left as profit for shareholders after "
                  "every cost and tax",
    "roe": "profit for shareholders as a share of the book value of their equity",
    "roic": "after-tax operating profit as a share of the money invested in the business by "
            "shareholders and lenders, net of cash",
    "revenue_growth": "how much sales grew compared with the year before",
    "revenue_cagr_3y": "the steady yearly growth rate that would take sales from three years "
                       "earlier to this year",
    "eps_growth": "how much diluted earnings per share grew compared with the year before",
    "free_cash_flow": "cash from operations left after spending on long-lived assets",
    "fcf_margin": "free cash flow as a share of sales",
    "debt_to_equity": "borrowings compared with the book value of shareholders' equity",
    "current_ratio": "assets that turn into cash within a year compared with obligations due "
                     "within a year",
    "interest_cover": "how many times operating profit covers the year's interest cost",
    "provision_to_average_loans": "the share of a lender's loans it set aside in the year for "
                                  "losses it expects, negative when it released reserves",
    "nii_to_average_assets": "interest earned minus interest paid, as a share of everything a "
                             "lender owns",
    "net_interest_margin": "interest earned minus interest paid, as a share of the assets that "
                           "earn interest (loans, securities, cash at other banks), the margin "
                           "banks quote",
}


# ---------------------------------------------------------------- data classes

@dataclass(frozen=True)
class Fact:
    concept: str
    year: int
    value: float
    tag: str
    accession: str
    form: str
    derived: bool

    @property
    def label(self) -> str:
        return CONCEPTS_BY_KEY[self.concept].label

    @property
    def cite(self) -> str:
        return f"{self.label} FY{self.year}: {self.tag}, {self.form} {self.accession}"


@dataclass
class Step:
    label: str
    formula: str            # in words
    working: str            # the same with the numbers put in
    value: float
    kind: str               # queries.fmt kind: usd, pct, x, usd_per_share, shares, num
    sources: list[str] = field(default_factory=list)   # tag and accession, or price and date

    @property
    def shown(self) -> str:
        return show(self.value, self.kind)


@dataclass(frozen=True)
class Check:
    what: str               # e.g. "Gross margin in mart.ratios"
    lesson_value: float
    app_value: float | None

    @property
    def ok(self) -> bool:
        return self.app_value is not None and math.isclose(
            self.lesson_value, self.app_value, rel_tol=REL_TOL, abs_tol=1e-12)


@dataclass
class Example:
    ticker: str
    name: str
    period: str             # "fiscal 2026 (year ended 2026-09-26)" or "close of 2026-12-21"
    steps: list[Step] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class Lesson:
    key: str
    title: str
    intro: list[str]
    glossary: list[tuple[str, str, str]]     # (term, meaning, where it comes from)
    example: Example | None
    missing: str | None = None               # why there is no worked example
    takeaways: list[str] = field(default_factory=list)


def show(value: float, kind: str) -> str:
    if kind == "num":
        return f"{value:,.2f}"
    if kind == "price":
        return f"${value:,.2f}"
    if kind == "pct2":
        return f"{value * 100:.2f}%"
    if kind == "pct" and abs(value) < 0.001 and value != 0:
        return f"{value * 100:.3f}%"
    return fmt(value, kind)


# ---------------------------------------------------------------- reading the warehouse

def facts(con, ticker: str, years: list[int]) -> dict[tuple[str, int], Fact]:
    rows = con.execute(
        "SELECT concept, fiscal_year, value, tag, accession, form, derived FROM staging.fundamentals "
        "WHERE ticker = ? AND fiscal_year IN (SELECT unnest(?)) AND value IS NOT NULL",
        [ticker, years]).fetchall()
    return {(c, y): Fact(c, y, v, t, a, f, bool(d)) for c, y, v, t, a, f, d in rows}


def latest_year(con, ticker: str) -> int | None:
    return con.execute("SELECT max(fiscal_year) FROM staging.fundamentals WHERE ticker = ?",
                       [ticker]).fetchone()[0]


def _company(con, ticker: str) -> str:
    row = con.execute("SELECT name FROM raw.companies WHERE ticker = ?", [ticker]).fetchone()
    return asst.display_name(row[0]) if row else ticker


def _period(con, ticker: str, year: int) -> str:
    end = con.execute("SELECT max(period_end) FROM staging.fundamentals WHERE ticker = ? AND "
                      "fiscal_year = ? AND concept = 'revenue'", [ticker, year]).fetchone()[0]
    return f"fiscal {year}" + (f" (year ended {end})" if end else "")


def app_ratio(con, ticker: str, year: int, ratio: str) -> float | None:
    row = con.execute("SELECT value FROM mart.ratios WHERE ticker = ? AND fiscal_year = ? AND "
                      "ratio = ?", [ticker, year, ratio]).fetchone()
    return row[0] if row else None


def _m(f: Fact) -> str:
    return show(f.value, "usd")


def _glossary(keys: list[str]) -> list[tuple[str, str, str]]:
    """Statement lines from the concept dictionary: label, meaning, tags."""
    out = []
    for k in keys:
        c = CONCEPTS_BY_KEY[k]
        where = "XBRL tag " + " or ".join(c.tags[:3]) + (" ..." if len(c.tags) > 3 else "")
        if c.derivation:
            where += f"; if untagged: {c.derivation.rule}"
        out.append((c.label, c.explain, where))
    return out


def _ratio_glossary(keys: list[str]) -> list[tuple[str, str, str]]:
    out = []
    for k in keys:
        label, _ = queries.RATIO_LABELS[k]
        out.append((label, RATIO_MEANING[k][0].upper() + RATIO_MEANING[k][1:] + ".",
                    "Formula " + RATIO_FORMULAS[k]))
    return out


# Same text as the formula column of mart.ratios (ratios.sql).
RATIO_FORMULAS = {
    "gross_margin": "GrossProfit / Revenue (Revenue - CostOfRevenue when gross profit is not tagged)",
    "operating_margin": "OperatingIncomeLoss / Revenue",
    "net_margin": "NetIncomeLoss / Revenue",
    "roe": "NetIncomeLoss / average(StockholdersEquity this year, last year)",
    "roic": "OperatingIncome x (1 - IncomeTax / PretaxIncome) / (Equity + LongTermDebt + "
            "ShortTermDebt - Cash)",
    "revenue_growth": "Revenue / Revenue last year - 1",
    "revenue_cagr_3y": "(Revenue / Revenue three years earlier)^(1/3) - 1",
    "eps_growth": "Diluted EPS / Diluted EPS last year - 1",
    "free_cash_flow": "Operating cash flow - Capital expenditure",
    "fcf_margin": "(Operating cash flow - Capital expenditure) / Revenue",
    "debt_to_equity": "(LongTermDebt + ShortTermDebt) / StockholdersEquity",
    "current_ratio": "AssetsCurrent / LiabilitiesCurrent",
    "interest_cover": "OperatingIncomeLoss / InterestExpense",
    "provision_to_average_loans": "Provision for credit losses / average(Loans this year, last "
                                  "year); finance filers only",
    "nii_to_average_assets": "InterestIncomeExpenseNet / average(Assets this year, last year); "
                             "finance filers only",
    "net_interest_margin": "InterestIncomeExpenseNet / average interest-earning assets (read from "
                           "the average balance table of the 10-K); finance filers only",
}


def _need(f: dict, keys: list[tuple[str, int]]) -> list[str]:
    return [f"{CONCEPTS_BY_KEY[c].label} FY{y}" for c, y in keys if (c, y) not in f]


# ---------------------------------------------------------------- lessons

def lesson_statements(con, ticker: str) -> Lesson:
    intro = [
        "A 10-K has three main statements. The income statement adds up a year of sales and "
        "costs and ends with net income. The balance sheet lists what the company owns (assets) "
        "and owes (liabilities) on the last day of the year; the difference is shareholders' "
        "equity. The cash flow statement shows the cash that actually came in and went out.",
        "Profit and cash are not the same: net income counts sales when they are earned and "
        "spreads the cost of equipment over its life (depreciation), while the cash flow "
        "statement counts the cash on the day it moves. Free cash flow, operating cash flow "
        "minus capital expenditure, is the cash left for lenders and shareholders.",
    ]
    glossary = _glossary(["revenue", "cost_of_revenue", "gross_profit", "operating_income",
                          "pretax_income", "income_tax", "net_income", "total_assets",
                          "total_liabilities", "equity", "operating_cash_flow", "capex"])
    takeaways = ["Assets = liabilities + equity holds on every balance sheet; a gap here means "
                 "part of the balance sheet (for example redeemable or minority interests) sits "
                 "outside the two lines used.",
                 "Operating cash flow above net income usually means non-cash charges such as "
                 "depreciation; well below it can mean profit tied up in receivables or stock."]
    lesson = Lesson("statements", "Reading the three statements", intro, glossary, None,
                    takeaways=takeaways)
    y = latest_year(con, ticker)
    if y is None:
        lesson.missing = f"No fiscal year of {ticker} is stored."
        return lesson
    f = facts(con, ticker, [y])
    need = [("revenue", y), ("net_income", y), ("total_assets", y), ("total_liabilities", y),
            ("equity", y), ("operating_cash_flow", y), ("capex", y)]
    if _need(f, need):
        lesson.missing = "Not available for this company: " + ", ".join(_need(f, need)) + "."
        return lesson
    ex = Example(ticker, _company(con, ticker), _period(con, ticker, y))
    rev = f[("revenue", y)]
    # Income statement
    if ("gross_profit", y) in f:
        gp = f[("gross_profit", y)]
        ex.steps.append(Step("Gross profit (reported)", "gross profit as tagged", _m(gp), gp.value,
                             "usd", [gp.cite]))
        gp_value = gp.value
    elif ("cost_of_revenue", y) in f:
        cor = f[("cost_of_revenue", y)]
        gp_value = rev.value - cor.value
        ex.steps.append(Step("Gross profit", "revenue - cost of revenue",
                             f"{_m(rev)} - {_m(cor)} = {show(gp_value, 'usd')}", gp_value, "usd",
                             [rev.cite, cor.cite]))
        ex.notes.append("Gross profit is not tagged, so it is revenue minus cost of revenue, "
                        "as in the gross margin formula.")
    else:
        gp_value = None
    if gp_value is not None:
        gm = gp_value / rev.value
        ex.steps.append(Step("Gross margin", "gross profit / revenue",
                             f"{show(gp_value, 'usd')} / {_m(rev)} = {show(gm, 'pct')}", gm, "pct",
                             [rev.cite]))
        ex.checks.append(Check("Gross margin in mart.ratios", gm, app_ratio(con, ticker, y, "gross_margin")))
    ni = f[("net_income", y)]
    if ("pretax_income", y) in f and ("income_tax", y) in f:
        pre, tax = f[("pretax_income", y)], f[("income_tax", y)]
        ex.steps.append(Step("Income before tax - income tax", "pretax income - income tax",
                             f"{_m(pre)} - {_m(tax)} = {show(pre.value - tax.value, 'usd')}",
                             pre.value - tax.value, "usd", [pre.cite, tax.cite]))
        gap = ni.value - (pre.value - tax.value)
        ex.steps.append(Step("Net income (reported) minus that", "net income - (pretax - tax)",
                             f"{_m(ni)} - {show(pre.value - tax.value, 'usd')} = {show(gap, 'usd')}",
                             gap, "usd", [ni.cite]))
        if round(gap / 1e6) != 0:
            ex.notes.append(f"Net income differs from pretax income minus tax by {show(gap, 'usd')}: "
                            "items below the tax line, such as minority interests, equity-method "
                            "results or discontinued operations.")
    # Balance sheet
    ta, tl, eq = f[("total_assets", y)], f[("total_liabilities", y)], f[("equity", y)]
    le = tl.value + eq.value
    ex.steps.append(Step("Liabilities + equity", "total liabilities + shareholders' equity",
                         f"{_m(tl)} + {_m(eq)} = {show(le, 'usd')}", le, "usd", [tl.cite, eq.cite]))
    ex.steps.append(Step("Assets minus (liabilities + equity)", "total assets - (liabilities + equity)",
                         f"{_m(ta)} - {show(le, 'usd')} = {show(ta.value - le, 'usd')}",
                         ta.value - le, "usd", [ta.cite]))
    if round((ta.value - le) / 1e6) != 0:
        ex.notes.append(f"The balance sheet identity leaves {show(ta.value - le, 'usd')} outside "
                        "the two lines: minority (noncontrolling) or redeemable interests that "
                        "are neither liabilities nor parent shareholders' equity.")
    # Cash flow
    ocf, capex = f[("operating_cash_flow", y)], f[("capex", y)]
    fcf = ocf.value - capex.value
    ex.steps.append(Step("Free cash flow", "operating cash flow - capital expenditure",
                         f"{_m(ocf)} - {_m(capex)} = {show(fcf, 'usd')}", fcf, "usd",
                         [ocf.cite, capex.cite]))
    ex.checks.append(Check("Free cash flow in mart.ratios", fcf,
                           app_ratio(con, ticker, y, "free_cash_flow")))
    conv = ocf.value / ni.value
    ex.steps.append(Step("Cash conversion", "operating cash flow / net income",
                         f"{_m(ocf)} / {_m(ni)} = {show(conv, 'x')}", conv, "x", [ocf.cite, ni.cite]))
    lesson.example = ex
    return lesson


def lesson_margins(con, ticker: str) -> Lesson:
    intro = [
        "A margin divides a level of profit by revenue, so companies of any size can be "
        "compared: a 30% operating margin means 30 cents of every dollar of sales is left after "
        "running the business.",
        "Read them top down. Gross margin shows pricing power and production cost; the drop "
        "from gross to operating margin is the cost of research, selling and administration; "
        "the drop from operating to net margin is interest, tax and other items. Free cash flow "
        "margin shows how much of the sales turned into spare cash.",
    ]
    lesson = Lesson("margins", "Margins: gross, operating, net and free cash flow", intro,
                    _ratio_glossary(["gross_margin", "operating_margin", "net_margin", "fcf_margin"]),
                    None, takeaways=[
                        "Margins are comparable within an industry; a retailer and a software "
                        "company have very different normal gross margins.",
                        "A margin that is 'not available' means the filing does not tag the "
                        "profit line (Johnson & Johnson reports no operating income line), not "
                        "that the margin is zero."])
    y = latest_year(con, ticker)
    if y is None:
        lesson.missing = f"No fiscal year of {ticker} is stored."
        return lesson
    f = facts(con, ticker, [y])
    if ("revenue", y) not in f:
        lesson.missing = "Not available for this company: " + ", ".join(_need(f, [("revenue", y)])) + "."
        return lesson
    rev = f[("revenue", y)]
    ex = Example(ticker, _company(con, ticker), _period(con, ticker, y))
    lines = [("gross_margin", "Gross margin", "gross_profit"),
             ("operating_margin", "Operating margin", "operating_income"),
             ("net_margin", "Net margin", "net_income")]
    for ratio, label, concept in lines:
        if concept == "gross_profit" and ("gross_profit", y) not in f and ("cost_of_revenue", y) in f:
            cor = f[("cost_of_revenue", y)]
            v = (rev.value - cor.value) / rev.value
            ex.steps.append(Step(label, "(revenue - cost of revenue) / revenue",
                                 f"({_m(rev)} - {_m(cor)}) / {_m(rev)} = {show(v, 'pct')}", v, "pct",
                                 [rev.cite, cor.cite]))
        elif (concept, y) in f:
            p = f[(concept, y)]
            v = p.value / rev.value
            ex.steps.append(Step(label, f"{p.label.lower()} / revenue",
                                 f"{_m(p)} / {_m(rev)} = {show(v, 'pct')}", v, "pct",
                                 [p.cite, rev.cite]))
        else:
            ex.notes.append(f"{label}: not available, {CONCEPTS_BY_KEY[concept].label.lower()} "
                            f"is not tagged for fiscal {y}.")
            continue
        ex.checks.append(Check(f"{label} in mart.ratios", v, app_ratio(con, ticker, y, ratio)))
    if ("operating_cash_flow", y) in f and ("capex", y) in f:
        ocf, capex = f[("operating_cash_flow", y)], f[("capex", y)]
        v = (ocf.value - capex.value) / rev.value
        ex.steps.append(Step("Free cash flow margin", "(operating cash flow - capex) / revenue",
                             f"({_m(ocf)} - {_m(capex)}) / {_m(rev)} = {show(v, 'pct')}", v, "pct",
                             [ocf.cite, capex.cite, rev.cite]))
        ex.checks.append(Check("Free cash flow margin in mart.ratios", v,
                               app_ratio(con, ticker, y, "fcf_margin")))
    if not ex.steps:
        lesson.missing = "Not available for this company: no profit line is tagged."
        return lesson
    lesson.example = ex
    return lesson


def lesson_roe_roic(con, ticker: str) -> Lesson:
    intro = [
        "Return on equity (ROE) asks how much profit the shareholders' book equity earned. "
        "Return on invested capital (ROIC) asks how much after-tax operating profit all the "
        "money tied up in the business earned, whoever provided it: shareholders' equity plus "
        "debt, less the cash the company holds.",
        "The two differ because of financing. Debt and share buybacks shrink equity without "
        "shrinking the business, which lifts ROE but not ROIC. So a very high ROE can come "
        "from a small equity base rather than a better business; ROIC is the cleaner measure "
        "of how well the operations use capital.",
    ]
    lesson = Lesson("roe_roic", "ROE against ROIC", intro,
                    _ratio_glossary(["roe", "roic", "debt_to_equity"]), None, takeaways=[
                        "Compare ROIC with the cost of capital (about the DCF's discount rate): "
                        "a business earning above it creates value as it grows.",
                        "When ROE is far above ROIC, look at debt to equity and buybacks before "
                        "reading it as a sign of quality."])
    y = latest_year(con, ticker)
    if y is None:
        lesson.missing = f"No fiscal year of {ticker} is stored."
        return lesson
    f = facts(con, ticker, [y, y - 1])
    need = [("net_income", y), ("equity", y), ("equity", y - 1), ("operating_income", y),
            ("income_tax", y), ("pretax_income", y), ("long_term_debt", y),
            ("short_term_debt", y), ("cash", y)]
    if _need(f, need):
        lesson.missing = "Not available for this company: " + ", ".join(_need(f, need)) + "."
        return lesson
    ex = Example(ticker, _company(con, ticker), _period(con, ticker, y))
    ni, e1, e0 = f[("net_income", y)], f[("equity", y)], f[("equity", y - 1)]
    avg_e = (e1.value + e0.value) / 2
    ex.steps.append(Step("Average equity", "(equity this year + equity last year) / 2",
                         f"({_m(e1)} + {_m(e0)}) / 2 = {show(avg_e, 'usd')}", avg_e, "usd",
                         [e1.cite, e0.cite]))
    roe = ni.value / avg_e
    ex.steps.append(Step("ROE", "net income / average equity",
                         f"{_m(ni)} / {show(avg_e, 'usd')} = {show(roe, 'pct')}", roe, "pct", [ni.cite]))
    ex.checks.append(Check("ROE in mart.ratios", roe, app_ratio(con, ticker, y, "roe")))
    oi, tax, pre = f[("operating_income", y)], f[("income_tax", y)], f[("pretax_income", y)]
    t = tax.value / pre.value
    ex.steps.append(Step("Effective tax rate", "income tax / income before tax",
                         f"{_m(tax)} / {_m(pre)} = {show(t, 'pct')}", t, "pct", [tax.cite, pre.cite]))
    nopat = oi.value * (1 - t)
    ex.steps.append(Step("After-tax operating profit (NOPAT)", "operating income x (1 - tax rate)",
                         f"{_m(oi)} x (1 - {show(t, 'pct')}) = {show(nopat, 'usd')}", nopat, "usd",
                         [oi.cite]))
    ltd, std, cash = f[("long_term_debt", y)], f[("short_term_debt", y)], f[("cash", y)]
    ic = e1.value + ltd.value + std.value - cash.value
    ex.steps.append(Step("Invested capital", "equity + long-term debt + short-term debt - cash",
                         f"{_m(e1)} + {_m(ltd)} + {_m(std)} - {_m(cash)} = {show(ic, 'usd')}", ic,
                         "usd", [ltd.cite, std.cite, cash.cite]))
    roic = nopat / ic
    ex.steps.append(Step("ROIC", "NOPAT / invested capital",
                         f"{show(nopat, 'usd')} / {show(ic, 'usd')} = {show(roic, 'pct')}", roic, "pct"))
    ex.checks.append(Check("ROIC in mart.ratios", roic, app_ratio(con, ticker, y, "roic")))
    de = (ltd.value + std.value) / e1.value
    ex.steps.append(Step("Debt to equity", "(long-term debt + short-term debt) / equity",
                         f"({_m(ltd)} + {_m(std)}) / {_m(e1)} = {show(de, 'x')}", de, "x",
                         [ltd.cite, std.cite, e1.cite]))
    ex.checks.append(Check("Debt to equity in mart.ratios", de, app_ratio(con, ticker, y, "debt_to_equity")))
    if roe > roic:
        ex.notes.append(f"ROE ({show(roe, 'pct')}) is above ROIC ({show(roic, 'pct')}): equity is "
                        f"{show(e1.value / ic, 'pct')} of invested capital, so profit is spread over "
                        "a smaller base.")
    else:
        ex.notes.append(f"ROIC ({show(roic, 'pct')}) is at or above ROE ({show(roe, 'pct')}): "
                        "net income is below after-tax operating profit or equity is large compared "
                        "with invested capital (for example because cash exceeds debt).")
    lesson.example = ex
    return lesson


def lesson_dcf(con, ticker: str) -> Lesson:
    intro = [
        "A discounted cash flow (DCF) values a company as the cash it will hand out in future, "
        "with each future dollar worth less today. Here the next five years of free cash flow "
        "come from revenue growth, operating margin, tax and reinvestment. The pay the "
        "company hands staff in shares (stock-based compensation) is a real cost even though no "
        "cash leaves, since the new shares dilute today's owners, and it is counted once: the "
        "operating margin is already after it. After year five the business grows at a "
        "constant terminal growth rate forever, and that growth has to be paid for: each year "
        "it reinvests terminal growth / RONIC of its profit, where RONIC is the return it earns "
        "on new capital. RONIC starts at the WACC, where new capital earns exactly what it "
        "costs and growth after year five adds no value.",
        "Free cash flow belongs to lenders and shareholders together, so it is discounted at the "
        "weighted average cost of capital (WACC): the return shareholders ask for (10-year "
        "Treasury yield + beta x equity risk premium) and the after-tax interest rate lenders "
        "charge, weighted by how much each provides. A dollar in year t is worth "
        "1 / (1 + WACC)^t today. The enterprise value is the sum of those present values; "
        "subtracting debt, preferred stock and minority stakes and adding cash and short-term "
        "investments gives the value of the shares.",
    ]
    glossary = [(s.label, s.explain, "DCF assumption (valuation.py)") for s in val.SPECS]
    lesson = Lesson("dcf", "The DCF, one step at a time", intro, glossary, None, takeaways=[
        "The terminal value is usually most of the answer, which is why the sensitivity grid "
        "and 3D view in the Company tab vary the WACC and terminal growth.",
        "A DCF is only as good as its assumptions; the defaults are the company's own recent "
        "history, not a forecast."])
    inputs = val.company_inputs(con, ticker)
    a = inputs.assumptions()
    if inputs.base is None or a is None:
        why = [m.replace("_", " ") for m in inputs.missing_base]
        why += [s.label for s in inputs.missing_assumptions()]
        lesson.missing = ("No default DCF for this company: missing " + ", ".join(why) +
                          ". Set the assumptions in the Company tab to run it.")
        return lesson
    if a.wacc <= a.terminal_growth:
        lesson.missing = "The WACC is not above terminal growth on the defaults."
        return lesson
    b = inputs.base
    y = inputs.fiscal_year
    f = facts(con, ticker, [y])
    ex = Example(ticker, _company(con, ticker), f"defaults from {_period(con, ticker, y)}")
    g, g_t = a.revenue_growth, a.terminal_growth
    w, s = a.working_capital_rate, a.sbc_share
    # Worked here from the inputs and checked against valuation.Assumptions.wacc below.
    ke = a.risk_free + a.beta * a.equity_risk_premium
    kd = a.cost_of_debt * (1 - a.tax_rate)
    r = (1 - a.debt_weight) * ke + a.debt_weight * kd
    ex.steps.append(Step("Cost of equity", "10-year Treasury yield + beta x equity risk premium",
                         f"{show(a.risk_free, 'pct2')} + {a.beta:.2f} x "
                         f"{show(a.equity_risk_premium, 'pct2')} = {show(ke, 'pct2')}", ke, "pct",
                         [f"10-year Treasury par yield on {inputs.risk_free_date}",
                          f"beta: {inputs.defaults['beta'].how}"]))
    ex.steps.append(Step("Cost of debt after tax", "pre-tax cost of debt x (1 - tax rate)",
                         f"{show(a.cost_of_debt, 'pct2')} x (1 - {show(a.tax_rate, 'pct2')}) = "
                         f"{show(kd, 'pct2')}", kd, "pct",
                         [f"cost of debt: {inputs.defaults['cost_of_debt'].how}"]))
    ex.steps.append(Step("Discount rate (WACC)",
                         "(1 - debt weight) x cost of equity + debt weight x cost of debt after tax",
                         f"{show(1 - a.debt_weight, 'pct2')} x {show(ke, 'pct2')} + "
                         f"{show(a.debt_weight, 'pct2')} x {show(kd, 'pct2')} = {show(r, 'pct2')}",
                         r, "pct", [f"debt weight: {inputs.defaults['debt_weight'].how}"]))
    revenue, pv_sum, fcf5, df5, nopat5 = b.revenue, 0.0, 0.0, 0.0, 0.0
    rev_cite = [f[("revenue", y)].cite] if ("revenue", y) in f else []
    for t in range(1, val.YEARS + 1):
        prev = revenue
        revenue = prev * (1 + g)
        nopat = revenue * a.operating_margin * (1 - a.tax_rate)
        fcf = nopat * (1 - a.reinvestment_rate) - w * (revenue - prev) - s * revenue
        df = 1 / (1 + r) ** t
        pv_sum += fcf * df
        if t in (1, val.YEARS):
            ex.steps.append(Step(f"Year {t} revenue", "previous revenue x (1 + growth)",
                                 f"{show(prev, 'usd')} x (1 + {show(g, 'pct2')}) = {show(revenue, 'usd')}",
                                 revenue, "usd", rev_cite if t == 1 else []))
            ex.steps.append(Step(f"Year {t} free cash flow",
                                 "revenue x margin x (1 - tax) x (1 - reinvestment) - "
                                 "working capital share x revenue increase - stock pay line "
                                 "share x revenue (0 when the margin already holds stock pay, "
                                 "negative when it is added back)",
                                 f"{show(revenue, 'usd')} x {show(a.operating_margin, 'pct2')} x "
                                 f"(1 - {show(a.tax_rate, 'pct2')}) x (1 - {show(a.reinvestment_rate, 'pct2')})"
                                 f" - {show(w, 'pct2')} x ({show(revenue, 'usd')} - {show(prev, 'usd')})"
                                 f" - {show(s, 'pct2')} x {show(revenue, 'usd')}"
                                 f" = {show(fcf, 'usd')}", fcf, "usd",
                                 [f"stock pay: {_stock_pay_how(a, inputs)}"]
                                 if t == 1 else []))
            ex.steps.append(Step(f"Year {t} present value", f"FCF / (1 + WACC)^{t}",
                                 f"{show(fcf, 'usd')} / (1 + {show(r, 'pct2')})^{t} = "
                                 f"{show(fcf * df, 'usd')}", fcf * df, "usd"))
        fcf5, df5, nopat5 = fcf, df, nopat
    ex.steps.append(Step("Present value of years 1-5", "sum of the five present values",
                         f"= {show(pv_sum, 'usd')}", pv_sum, "usd"))
    if a.uses_ronic:
        # Year 6 is one more year at the forecast growth; from then on the
        # business reinvests g / RONIC of its NOPAT.
        revenue6 = revenue * (1 + g)
        nopat6 = revenue6 * a.operating_margin * (1 - a.tax_rate)
        fcf6 = nopat6 * (1 - g_t / a.ronic) - s * revenue6
        ex.steps.append(Step("Year 6 NOPAT", "revenue year 5 x (1 + growth) x margin x (1 - tax)",
                             f"{show(revenue, 'usd')} x (1 + {show(g, 'pct2')}) x "
                             f"{show(a.operating_margin, 'pct2')} x (1 - {show(a.tax_rate, 'pct2')})"
                             f" = {show(nopat6, 'usd')}", nopat6, "usd",
                             [f"RONIC: {inputs.defaults['ronic'].how}"]
                             if "ronic" in inputs.defaults else []))
        ex.steps.append(Step("Year 6 free cash flow",
                             "NOPAT year 6 x (1 - g / RONIC) - stock pay line share x revenue year 6",
                             f"{show(nopat6, 'usd')} x (1 - {show(g_t, 'pct2')} / "
                             f"{show(a.ronic, 'pct2')}) - {show(s, 'pct2')} x {show(revenue6, 'usd')}"
                             f" = {show(fcf6, 'usd')}", fcf6, "usd"))
    else:
        fcf6 = ((nopat5 * (1 - a.reinvestment_rate) - s * revenue) * (1 + g_t)
                - w * revenue * g_t)
        ex.steps.append(Step("Year 6 free cash flow",
                             "(NOPAT year 5 x (1 - reinvestment) - stock pay line share x "
                             "revenue year 5) x (1 + g) - working capital share x revenue year 5 x g",
                             f"({show(nopat5, 'usd')} x (1 - {show(a.reinvestment_rate, 'pct2')}) - "
                             f"{show(s, 'pct2')} x {show(revenue, 'usd')}) x (1 + {show(g_t, 'pct2')})"
                             f" - {show(w, 'pct2')} x {show(revenue, 'usd')} x {show(g_t, 'pct2')} = "
                             f"{show(fcf6, 'usd')}", fcf6, "usd"))
    tv = fcf6 / (r - g_t)
    ex.steps.append(Step("Terminal value (end of year 5)", "FCF year 6 / (WACC - g)",
                         f"{show(fcf6, 'usd')} / ({show(r, 'pct2')} - "
                         f"{show(g_t, 'pct2')}) = {show(tv, 'usd')}", tv, "usd"))
    pv_tv = tv * df5
    ex.steps.append(Step("Present value of the terminal value", "terminal value / (1 + WACC)^5",
                         f"{show(tv, 'usd')} / (1 + {show(r, 'pct2')})^5 = {show(pv_tv, 'usd')}",
                         pv_tv, "usd"))
    ev = pv_sum + pv_tv
    ex.steps.append(Step("Enterprise value", "PV of years 1-5 + PV of terminal value",
                         f"{show(pv_sum, 'usd')} + {show(pv_tv, 'usd')} = {show(ev, 'usd')}", ev, "usd"))
    terms, cites = _bridge_terms(f, y)
    equity = ev + sum(sign * v for _, sign, v in terms)
    ex.steps.append(Step("Equity value", "enterprise value - debt - preferred stock - "
                         "noncontrolling interests + cash + short-term investments (the lines the "
                         "10-K tags; leases are already in free cash flow)",
                         f"{show(ev, 'usd')} " + " ".join(f"{'-' if sign < 0 else '+'} "
                                                          f"{show(v, 'usd')}" for _, sign, v in terms)
                         + f" = {show(equity, 'usd')}", equity, "usd", cites))
    per_share = equity / b.shares
    ex.steps.append(Step("Value per share", "equity value / shares outstanding",
                         f"{show(equity, 'usd')} / {show(b.shares, 'shares')} shares = "
                         f"{show(per_share, 'price')}", per_share, "price",
                         [f"cover-page shares outstanding as of {inputs.shares_as_of}"]))
    result = val.dcf(b, a)
    ex.checks.append(Check("WACC from valuation.Assumptions", r, a.wacc))
    ex.checks.append(Check("Enterprise value from valuation.dcf", ev, result.enterprise_value))
    ex.checks.append(Check("Value per share from valuation.dcf", per_share, result.per_share))
    ex.checks.append(Check("Centre of the sensitivity grid", per_share, val.sensitivity(b, a).centre))
    ex.notes.append(f"Terminal value is {show(pv_tv / ev, 'pct')} of the enterprise value.")
    dil = inputs.dilution(equity)
    if dil is not None:
        ex.notes.append(dil.note())
    if inputs.price is not None:
        ex.notes.append(f"The close on {inputs.price_date} was {show(inputs.price, 'price')}; "
                        f"on these defaults the DCF gives {show(per_share, 'price')}.")
    lesson.example = ex
    return lesson


def lesson_multiples(con, ticker: str) -> Lesson:
    intro = [
        "A multiple compares the market's price with one line of the accounts. P/E is the share "
        "price over diluted earnings per share: how many years of this year's profit the market "
        "pays. EV/EBIT compares the whole firm's value, shares plus debt minus cash (enterprise "
        "value), with operating profit, so it is not changed by how the company is financed.",
        "Free cash flow yield turns it around: free cash flow over market value, like an "
        "interest rate on the price. Multiples say what the market pays, not what the company "
        "is worth; compare them with peers and with the DCF.",
    ]
    glossary = [("P/E", "Share price divided by diluted earnings per share.",
                 "close / EarningsPerShareDiluted (latest fiscal year)"),
                ("Market cap", "Share price times shares outstanding.",
                 "close x dei:EntityCommonStockSharesOutstanding (cover page)"),
                ("Enterprise value", "Market cap plus debt minus cash.",
                 "market cap + LongTermDebt + ShortTermDebt - Cash"),
                ("EV/EBIT", "Enterprise value divided by operating income.",
                 "enterprise value / OperatingIncomeLoss"),
                ("Free cash flow yield", "Free cash flow divided by market cap.",
                 "(operating cash flow - capex) / market cap")]
    lesson = Lesson("multiples", "Market multiples: P/E, EV/EBIT and FCF yield", intro, glossary,
                    None, takeaways=[
                        "A high P/E means the market expects profit to grow or to be safe; it "
                        "is not by itself expensive or cheap.",
                        "Multiples use the latest close against the latest fiscal year, so they "
                        "move every day with the price."])
    snap = queries.valuation_snapshot(con, ticker)
    if snap is None:
        lesson.missing = (f"No stored price for {ticker}; prices are stored for "
                          + ", ".join(sorted(r[0] for r in con.execute(
                              "SELECT DISTINCT symbol FROM raw.prices WHERE asset_class='stock'").fetchall()))
                          + ".")
        return lesson
    y = snap["fiscal_year"]
    f = facts(con, ticker, [y])
    need = [("eps_diluted", y), ("long_term_debt", y), ("short_term_debt", y), ("cash", y)]
    if _need(f, need) or snap["shares"] is None:
        lesson.missing = "Not available for this company: " + ", ".join(
            _need(f, need) + (["shares outstanding"] if snap["shares"] is None else [])) + "."
        return lesson
    ex = Example(ticker, _company(con, ticker), f"close of {snap['price_date']}, {_period(con, ticker, y)}")
    price, shares = snap["price"], snap["shares"]
    price_cite = f"close of {ticker} on {snap['price_date']}"
    eps = f[("eps_diluted", y)]
    # The stored closes are restated for every later split; a figure filed
    # before a split is put on the same basis (worked out here from the split
    # events, apart from the SQL).
    splits = [(str(d), r) for d, r in con.execute(
        "SELECT date, ratio FROM raw.stock_splits WHERE symbol = ? ORDER BY date", [ticker]).fetchall()]
    eps_filed = str(con.execute("SELECT filed FROM staging.fundamentals WHERE ticker = ? AND "
                                "concept = 'eps_diluted' AND fiscal_year = ?",
                                [ticker, y]).fetchone()[0])[:10]

    def since(after: str) -> tuple[float, list[str]]:
        k, cites = 1.0, []
        for d, r in splits:
            if d > after:
                k *= r
                cites.append(f"{r:.4g}-for-1 split of {ticker} on {d} (Yahoo chart)")
        return k, cites

    eps_value = eps.value
    k, cites = since(eps_filed)
    if cites:
        eps_value = eps.value / k
        ex.steps.append(Step("Diluted EPS on the close's share basis",
                             "diluted EPS / split ratios after the 10-K was filed",
                             f"{show(eps.value, 'usd_per_share')} / {k:.4g} = "
                             f"{show(eps_value, 'usd_per_share')}",
                             eps_value, "usd_per_share", [eps.cite] + cites))
    pe = price / eps_value
    ex.steps.append(Step("P/E", "close / diluted EPS",
                         f"{show(price, 'price')} / {show(eps_value, 'usd_per_share')} = {show(pe, 'x')}",
                         pe, "x", [price_cite, eps.cite]))
    ex.checks.append(Check("P/E in mart.valuation_snapshot", pe, snap["pe"]))
    k, cites = since(str(snap["shares_as_of"])[:10])
    if cites:
        adjusted = shares * k
        ex.steps.append(Step("Shares on the close's basis",
                             "cover-page shares x split ratios after the cover-page date",
                             f"{show(shares, 'shares')} x {k:.4g} = {show(adjusted, 'shares')}",
                             adjusted, "shares",
                             [f"cover-page shares as of {snap['shares_as_of']}"] + cites))
        shares = adjusted
    mcap = price * shares
    ex.steps.append(Step("Market cap", "close x shares outstanding",
                         f"{show(price, 'price')} x {show(shares, 'shares')} = {show(mcap, 'usd')}",
                         mcap, "usd", [price_cite, f"cover-page shares as of {snap['shares_as_of']}"]))
    terms, bridge_cites = _bridge_terms(f, y)
    ev = mcap - sum(sign * v for _, sign, v in terms)
    ex.steps.append(Step("Enterprise value", "market cap + debt + preferred stock + noncontrolling "
                         "interests - cash - short-term investments (the lines the 10-K tags)",
                         f"{show(mcap, 'usd')} " + " ".join(f"{'+' if sign < 0 else '-'} "
                                                            f"{show(v, 'usd')}" for _, sign, v in terms)
                         + f" = {show(ev, 'usd')}", ev, "usd", bridge_cites))
    ex.checks.append(Check("Enterprise value in mart.valuation_snapshot", ev, snap["enterprise_value"]))
    if ("operating_income", y) in f:
        oi = f[("operating_income", y)]
        ev_ebit = ev / oi.value
        ex.steps.append(Step("EV/EBIT", "enterprise value / operating income",
                             f"{show(ev, 'usd')} / {_m(oi)} = {show(ev_ebit, 'x')}", ev_ebit, "x",
                             [oi.cite]))
        ex.checks.append(Check("EV/EBIT in mart.valuation_snapshot", ev_ebit, snap["ev_ebit"]))
    else:
        ex.notes.append(f"EV/EBIT: not available, operating income is not tagged for fiscal {y}.")
    if ("operating_cash_flow", y) in f and ("capex", y) in f:
        ocf, capex = f[("operating_cash_flow", y)], f[("capex", y)]
        fy = (ocf.value - capex.value) / mcap
        ex.steps.append(Step("Free cash flow yield", "(operating cash flow - capex) / market cap",
                             f"({_m(ocf)} - {_m(capex)}) / {show(mcap, 'usd')} = {show(fy, 'pct')}",
                             fy, "pct", [ocf.cite, capex.cite]))
        ex.checks.append(Check("FCF yield in mart.valuation_snapshot", fy, snap["fcf_yield"]))
    ex.notes.append(f"Earnings yield, the inverse of P/E, is {show(1 / pe, 'pct')}.")
    lesson.example = ex
    return lesson


# The bridge lines in the order of bridge.py, without the leases (the DCF and
# EV/EBIT leave them out): (concept, sign in equity value).
_BRIDGE = (("long_term_debt", -1), ("short_term_debt", -1), ("preferred_stock", -1),
           ("noncontrolling_interests", -1), ("redeemable_noncontrolling_interests", -1),
           ("cash", +1), ("short_term_investments", +1))


def _stock_pay_how(a, inputs) -> str:
    """How stock pay enters this lesson's free cash flow (valuation.Assumptions.sbc_share)."""
    if a.count_sbc and a.sbc_in_margin:
        return ("counted once inside the operating margin (GAAP operating income is after the "
                "expense), so the line is 0; share of revenue " + inputs.defaults["sbc_rate"].how)
    return inputs.defaults["sbc_rate"].how


def _bridge_terms(f: dict, y: int) -> tuple[list[tuple[str, int, float]], list[str]]:
    """(concept, sign, value) of each bridge line the 10-K tags for year y,
    and their citations; an untagged optional line is left out (counts as 0)."""
    got = [(k, sign, f[(k, y)]) for k, sign in _BRIDGE if (k, y) in f]
    return [(k, sign, x.value) for k, sign, x in got], [x.cite for _, _, x in got]


def _wilder(closes: list[float], n: int) -> tuple[float, float, float, float]:
    """Wilder's average gain and loss before and after the last close.
    Returns (avg gain before, avg loss before, avg gain after, avg loss after)."""
    ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    g = sum(max(c, 0.0) for c in ch[:n]) / n
    l_ = sum(max(-c, 0.0) for c in ch[:n]) / n
    g0, l0 = g, l_
    for c in ch[n:]:
        g0, l0 = g, l_
        g = (g * (n - 1) + max(c, 0.0)) / n
        l_ = (l_ * (n - 1) + max(-c, 0.0)) / n
    return g0, l0, g, l_


def _ema_last(values: list[float], n: int) -> float:
    a = 2 / (n + 1)
    e = sum(values[:n]) / n
    for v in values[n:]:
        e = a * v + (1 - a) * e
    return e


def lesson_indicators(con, ticker: str) -> Lesson:
    n_sma, n_bb, n_rsi = ind.SMA_OVERLAY, ind.BOLLINGER_PERIOD, ind.RSI_PERIOD
    intro = [
        "Indicators summarise the price history; they describe the past and do not predict. "
        f"A {n_sma}-day simple moving average (SMA) is the mean of the last {n_sma} closes: a "
        "close above it means the price is above its recent average.",
        f"Bollinger bands put a line {ind.BOLLINGER_K:g} standard deviations above and below the "
        f"{n_bb}-day average, so they widen when prices swing more. The relative strength index "
        f"(RSI, {n_rsi} days) compares average up-moves with average down-moves on a 0 to 100 "
        f"scale; above {ind.RSI_OVERBOUGHT} is called overbought and below {ind.RSI_OVERSOLD} "
        "oversold. MACD is the 12-day minus the 26-day exponential moving average of the close.",
    ]
    glossary = [(f"SMA({n_sma})", f"Mean of the last {n_sma} closes.", "indicators.sma"),
                (f"Bollinger bands({n_bb}, {ind.BOLLINGER_K:g})",
                 f"SMA({n_bb}) plus and minus {ind.BOLLINGER_K:g} population standard deviations.",
                 "indicators.bollinger"),
                (f"RSI({n_rsi})", "100 - 100 / (1 + average gain / average loss), Wilder's smoothing.",
                 "indicators.rsi"),
                ("MACD(12, 26, 9)", "EMA(12) - EMA(26) of the close; signal = EMA(9) of MACD.",
                 "indicators.macd")]
    lesson = Lesson("indicators", "Chart indicators: SMA, Bollinger bands, RSI and MACD", intro,
                    glossary, None, takeaways=[
                        "The research memory's walk-forward check found no predictive edge in "
                        "similar price setups; read indicators as description.",
                        "Every indicator needs a warm-up: the first 49 days have no 50-day SMA."])
    closes = [r[4] for r in queries.price_history(con, ticker)]
    dates = [str(r[0]) for r in queries.price_history(con, ticker)]
    if len(closes) < max(n_sma, ind.MACD_SLOW) + 1:
        lesson.missing = f"No stored price history for {ticker} long enough for the indicators."
        return lesson
    last = dates[-1]
    ex = Example(ticker, _company(con, ticker) if latest_year(con, ticker) else ticker,
                 f"close of {last}")
    cite = [f"{ticker} daily closes {dates[-n_sma]} to {last}"]
    ex.steps.append(Step("Last close", "close on the last stored day", show(closes[-1], "price"),
                         closes[-1], "price", [f"{ticker} close on {last}"]))
    s = sum(closes[-n_sma:]) / n_sma
    ex.steps.append(Step(f"SMA({n_sma})", f"sum of the last {n_sma} closes / {n_sma}",
                         f"{show(sum(closes[-n_sma:]), 'num')} / {n_sma} = {show(s, 'price')}", s,
                         "price", cite))
    ex.checks.append(Check(f"SMA({n_sma}) from indicators.sma", s, ind.sma(closes, n_sma)[-1]))
    w = closes[-n_bb:]
    m = sum(w) / n_bb
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / n_bb)
    ex.steps.append(Step(f"{n_bb}-day mean and standard deviation", "mean; sqrt(mean squared gap)",
                         f"mean {show(m, 'price')}, standard deviation {show(sd, 'price')}", sd, "price",
                         [f"{ticker} daily closes {dates[-n_bb]} to {last}"]))
    up = m + ind.BOLLINGER_K * sd
    lo = m - ind.BOLLINGER_K * sd
    ex.steps.append(Step("Upper Bollinger band", f"mean + {ind.BOLLINGER_K:g} x standard deviation",
                         f"{show(m, 'price')} + {ind.BOLLINGER_K:g} x {show(sd, 'price')} = {show(up, 'price')}",
                         up, "price"))
    ex.steps.append(Step("Lower Bollinger band", f"mean - {ind.BOLLINGER_K:g} x standard deviation",
                         f"{show(m, 'price')} - {ind.BOLLINGER_K:g} x {show(sd, 'price')} = {show(lo, 'price')}",
                         lo, "price"))
    bb = ind.bollinger(closes)
    ex.checks.append(Check("Upper band from indicators.bollinger", up, bb.upper[-1]))
    ex.checks.append(Check("Lower band from indicators.bollinger", lo, bb.lower[-1]))
    g0, l0, g1, l1 = _wilder(closes, n_rsi)
    c = closes[-1] - closes[-2]
    ex.steps.append(Step("Last change", "last close - previous close",
                         f"{show(closes[-1], 'price')} - {show(closes[-2], 'price')} = {c:+.2f}", c,
                         "num", [f"{ticker} closes on {dates[-2]} and {last}"]))
    ex.steps.append(Step("Average gain", f"(previous average x {n_rsi - 1} + gain today) / {n_rsi}",
                         f"({g0:.4f} x {n_rsi - 1} + {max(c, 0.0):.4f}) / {n_rsi} = {g1:.4f}", g1, "num"))
    ex.steps.append(Step("Average loss", f"(previous average x {n_rsi - 1} + loss today) / {n_rsi}",
                         f"({l0:.4f} x {n_rsi - 1} + {max(-c, 0.0):.4f}) / {n_rsi} = {l1:.4f}", l1, "num"))
    rsi = 100 - 100 / (1 + g1 / l1) if l1 else 100.0
    ex.steps.append(Step(f"RSI({n_rsi})", "100 - 100 / (1 + average gain / average loss)",
                         f"100 - 100 / (1 + {g1:.4f} / {l1:.4f}) = {rsi:.2f}", rsi, "num"))
    ex.checks.append(Check(f"RSI({n_rsi}) from indicators.rsi", rsi, ind.rsi(closes)[-1]))
    e12, e26 = _ema_last(closes, ind.MACD_FAST), _ema_last(closes, ind.MACD_SLOW)
    ex.steps.append(Step("MACD line", "EMA(12) - EMA(26)",
                         f"{show(e12, 'price')} - {show(e26, 'price')} = {e12 - e26:.2f}", e12 - e26, "num"))
    ex.checks.append(Check("MACD line from indicators.macd", e12 - e26, ind.macd(closes).macd[-1]))
    ex.notes.append(f"The close is {'above' if closes[-1] > s else 'below'} its {n_sma}-day average "
                    f"and the RSI is {rsi:.1f}"
                    + (" (overbought zone)." if rsi > ind.RSI_OVERBOUGHT else
                       " (oversold zone)." if rsi < ind.RSI_OVERSOLD else "."))
    lesson.example = ex
    return lesson


LESSONS = {
    "statements": lesson_statements,
    "margins": lesson_margins,
    "roe_roic": lesson_roe_roic,
    "dcf": lesson_dcf,
    "multiples": lesson_multiples,
    "indicators": lesson_indicators,
}
LESSON_TITLES = {
    "statements": "1. Reading the three statements",
    "margins": "2. Margins",
    "roe_roic": "3. ROE against ROIC",
    "dcf": "4. The DCF",
    "multiples": "5. Multiples",
    "indicators": "6. Chart indicators",
}


def lesson(con, key: str, ticker: str) -> Lesson:
    return LESSONS[key](con, ticker)


# ---------------------------------------------------------------- explainers

EXPLAIN_PROMPT = """You explain one figure from a company's filings to a business student, using only the numbered sources given.
Rules:
1. Use only what the sources state. Do not use outside knowledge.
2. End every sentence with the id of the source it comes from in square brackets, for example [D1] or [F1].
3. Copy every number exactly as a source writes it. Do not calculate, add, round or convert numbers.
4. Say what the figure means, how it is calculated and where it comes from.
5. Never give forecasts, guidance or investment advice.
Answer in at most five sentences."""


def _definition_source(kind: str, key: str) -> asst.Source:
    if kind == "concept":
        c = CONCEPTS_BY_KEY[key]
        tags = ", ".join(c.tags)
        sentence = (f"{c.label}: {c.explain.rstrip('.')} {{id}}. It is read from the first of "
                    f"these XBRL tags that the filing reports: {tags} {{id}}.")
        if c.derivation:
            sentence += f" When none is tagged it is derived as {c.derivation.rule} {{id}}."
        text = (f"Concept dictionary, {c.label}: {c.explain} XBRL tags in priority order: {tags}."
                + (f" Derivation when untagged: {c.derivation.rule}." if c.derivation else ""))
        title, cite = f"Concept dictionary: {c.label}", f"concepts.py, {c.label}: {tags}"
    else:
        label, _ = queries.RATIO_LABELS[key]
        sentence = (f"{label} is {RATIO_MEANING[key]} {{id}}. It is computed as "
                    f"{RATIO_FORMULAS[key]} {{id}}.")
        text = f"Ratio definition, {label}: {RATIO_MEANING[key]}. Formula: {RATIO_FORMULAS[key]}."
        title, cite = f"Ratio definition: {label}", f"ratios.sql, {label}: {RATIO_FORMULAS[key]}"
    return asst.Source("", "definition", "", "", title, cite, text, None,
                       asst.numbers_in(text), [], sentence)


def _millions(value: float) -> str:
    return f"{abs(value) / 1e6:,.0f}"


def printed_in_filing(con, ticker: str, accession: str, value: float) -> dict | None:
    """The first passage of the stored filing that prints the value in USD
    millions (as 10-Ks do, e.g. '478,834'), preferring Item 8."""
    if abs(value) < 1e8:
        return None
    n = _millions(value)
    pat = r"(?<![\d,.])" + re.escape(n) + r"(?![\d,]|\.\d)"
    rows = con.execute(
        "SELECT p.passage_id, p.ticker, c.name, p.form, p.accession, p.filing_date, p.report_date, "
        "p.section, p.section_label, p.seq, p.text, p.url FROM raw.filing_passages p "
        "LEFT JOIN raw.companies c USING (ticker) WHERE p.ticker = ? AND p.accession = ? "
        "AND contains(p.text, ?) ORDER BY (p.section <> '8'), p.seq", [ticker, accession, n]).fetchall()
    for r in rows:
        if re.search(pat, r[10]):
            return dict(zip(srch.PASSAGE_COLUMNS, r))
    return None



def explain(con, assistant: asst.Assistant, kind: str, key: str, ticker: str,
            year: int | None = None) -> asst.Answer:
    """Explain one statement line (kind 'concept') or ratio (kind 'ratio') of a
    company in one fiscal year (default: the latest) in cited mode."""
    t0 = time.perf_counter()
    year = year or latest_year(con, ticker)
    company = assistant.names.get(ticker, ticker)
    label = (CONCEPTS_BY_KEY[key].label if kind == "concept" else queries.RATIO_LABELS[key][0])
    question = f"Explain {label} for {ticker}, fiscal {year}"
    sources = [_definition_source(kind, key)]
    notes: list[str] = []
    facts_: list[asst.Source] = []
    if kind == "concept":
        main = asst._fact_source(con, ticker, company, key, year)
        if main is None:
            notes.append(f"{label} for {ticker} in fiscal {year} is not available: no matching XBRL "
                         "tag, so only the definition is shown.")
        else:
            facts_.append(main)
    else:
        main = asst._ratio_source(con, ticker, company, key, year)
        if main is None:
            notes.append(f"{label} for {ticker} in fiscal {year} is not available: an input is "
                         "not tagged or the year before is missing, so only the definition is shown.")
        else:
            facts_.append(main)
        years = [year, year - 3] if key == "revenue_cagr_3y" else \
            [year, year - 1] if key in ("revenue_growth", "eps_growth", "roe") else [year]
        for y in years:
            for c in asst.RATIO_INPUTS[key]:
                if key == "gross_margin" and c == "cost_of_revenue" and \
                        asst._fact_source(con, ticker, company, "gross_profit", y) is not None:
                    continue
                if key == "gross_margin" and c == "gross_profit" and y != year:
                    continue
                if y != year and c not in ("equity", "revenue", "eps_diluted"):
                    continue
                s = asst._fact_source(con, ticker, company, c, y)
                if s is not None:
                    facts_.append(s)
    passages: list[asst.Source] = []
    if kind == "concept" and main is not None and CONCEPTS_BY_KEY[key].unit == "USD":
        row = con.execute("SELECT value, accession, derived FROM staging.fundamentals WHERE ticker=? "
                          "AND concept=? AND fiscal_year=?", [ticker, key, year]).fetchone()
        if row and not row[2]:
            p = printed_in_filing(con, ticker, row[1], row[0])
            if p is not None:
                src = asst._passage_source(p, company, None)
                # "Item 8. Financial Statements ..." would end the sentence at "8."
                where = re.sub(r"^Item\s+\w+\.\s*", "", p["section_label"])
                src.sentence = (f"The {p['form']} filed {p['filing_date']} prints it as "
                                f"{_millions(row[0])} (USD millions) in Item {p['section']}, "
                                f"{where} {{id}}.")
                passages.append(src)
    sources[0].id = "D1"
    for i, s in enumerate(facts_, 1):
        s.id = f"F{i}"
    for i, s in enumerate(passages, 1):
        s.id = f"P{i}"
    sources += facts_ + passages
    text = " ".join(s.sentence.format(id=f"[{s.id}]") for s in sources if s.sentence)
    check = asst.check_answer(text, sources)
    if not check.ok:
        return asst.Answer(question, "not_found", "none", asst.NOT_FOUND, sources,
                           notes + ["The explainer failed its own check: " + "; ".join(check.problems)],
                           check, ms=(time.perf_counter() - t0) * 1000)
    mode = "extractive"
    if assistant.llm is not None:
        try:
            out = assistant.llm.generate(EXPLAIN_PROMPT, asst.build_prompt(question, sources))
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            notes.append(f"The local model did not answer ({e}); showing the template explanation.")
        else:
            chk = asst.check_answer(out, sources)
            if chk.ok:
                text, check, mode = out, chk, "ollama"
            else:
                notes.append("The local model's explanation was rejected by the source check ("
                             + "; ".join(chk.problems[:3]) + "); showing the template explanation.")
    return asst.Answer(question, "answered", mode, text, sources, notes, check,
                       ms=(time.perf_counter() - t0) * 1000)


# ---------------------------------------------------------------- check over all companies

def check_all(con) -> dict:
    """Every lesson on every company: how many have a worked example, how many
    comparisons with the app's figures were made and how many matched."""
    tickers = [c["ticker"] for c in queries.companies(con)]
    out = {"companies": len(tickers), "lessons": {}, "failures": []}
    for key, fn in LESSONS.items():
        n_ex = n_checks = n_ok = 0
        for t in tickers:
            ls = fn(con, t)
            if ls.example is None:
                continue
            n_ex += 1
            for c in ls.example.checks:
                n_checks += 1
                if c.ok:
                    n_ok += 1
                else:
                    out["failures"].append({"lesson": key, "ticker": t, "check": c.what,
                                            "lesson_value": c.lesson_value, "app_value": c.app_value})
        out["lessons"][key] = {"examples": n_ex, "checks": n_checks, "matched": n_ok}
    return out


def explain_all(con, assistant: asst.Assistant | None = None,
                tickers: list[str] | None = None) -> dict:
    """The explainer of every statement line and ratio for every company: how
    many explanations pass the source check and how many also cite the filing
    passage that prints the figure (needs the filing text in the warehouse)."""
    assistant = assistant or asst.Assistant(con)
    tickers = tickers or [c["ticker"] for c in queries.companies(con)]
    keys = [("concept", c.key) for c in CONCEPTS] + [("ratio", k) for k in queries.RATIO_LABELS]
    n = passed = with_passage = with_figure = 0
    failures, times = [], []
    for t in tickers:
        for kind, key in keys:
            ans = explain(con, assistant, kind, key, t)
            n += 1
            times.append(ans.ms)
            ok = ans.status == "answered" and ans.check is not None and ans.check.ok
            passed += ok
            with_figure += any(s.id.startswith("F") for s in ans.sources)
            with_passage += any(s.id.startswith("P") for s in ans.sources)
            if not ok:
                failures.append({"ticker": t, "kind": kind, "key": key, "notes": ans.notes})
    times.sort()
    return {"companies": len(tickers), "lines_and_ratios": len(keys), "explanations": n,
            "passing_source_check": passed, "citing_the_figure": with_figure,
            "citing_the_printed_passage": with_passage, "failures": failures[:20],
            "median_ms": round(times[len(times) // 2], 2) if times else None}


def _print_lesson(ls: Lesson) -> None:
    print(ls.title)
    if ls.example is None:
        print("  " + (ls.missing or "no example"))
        return
    ex = ls.example
    print(f"  {ex.name} ({ex.ticker}), {ex.period}")
    for s in ex.steps:
        print(f"  {s.label}: {s.working}" + (f"   [{'; '.join(s.sources)}]" if s.sources else ""))
    for c in ex.checks:
        print(f"  check {c.what}: {'match' if c.ok else 'MISMATCH'} ({c.lesson_value!r} vs {c.app_value!r})")
    for n in ex.notes:
        print(f"  note: {n}")


def main(argv: list[str] | None = None) -> None:
    import duckdb
    from . import config
    ap = argparse.ArgumentParser(description="Lessons with worked examples on the stored data")
    ap.add_argument("--lesson", choices=list(LESSONS))
    ap.add_argument("--ticker", default="AAPL")
    ap.add_argument("--check", action="store_true",
                    help="run every lesson on every company and compare with the app's figures")
    args = ap.parse_args(argv)
    if not config.DB_PATH.exists():
        from .warehouse import build
        build().close()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    if args.check:
        t0 = time.perf_counter()
        r = check_all(con)
        for k, v in r["lessons"].items():
            print(f"{k:11s} examples {v['examples']:3d} of {r['companies']}, "
                  f"checks matched {v['matched']} of {v['checks']}")
        print(f"{len(r['failures'])} mismatches, {time.perf_counter() - t0:.1f} s")
        for f in r["failures"][:20]:
            print("  ", f)
        raise SystemExit(1 if r["failures"] else 0)
    for key in [args.lesson] if args.lesson else LESSONS:
        _print_lesson(lesson(con, key, args.ticker))
        print()


if __name__ == "__main__":
    main()
