"""The three statements projected year by year behind the DCF, linked so that
they must balance.

The DCF (valuation.dcf) shows only free cash flow. This module turns the same
assumptions into an income statement, a cash flow statement and a balance
sheet for each of the five projected years, starting from the latest filed
balance sheet (year 0). Every projected line comes from a DCF slider or one of
six rules read from the filings; nothing is solved for, so the balance
sheet balancing is a real check that every dollar is counted once on each
side.

Year t = 1..5 after the latest fiscal year (year 0):

  Income statement
    revenue_t           = the DCF's revenue_t = revenue_0 x (1 + g)^t
    operating income_t  = revenue_t x operating margin
    interest_t          = cost of debt (before tax) x debt_t-1     (on the opening debt)
    interest income_t   = i x (cash_t-1 + short-term investments_0)  (rule 4; on the opening
                                                                    balance)
    other income_t      = o x revenue_t                            (rule 5; 0 with the switch off)
    pre-tax income_t    = operating income_t + interest income_t - interest_t + other income_t
    income tax_t        = tax rate x pre-tax income_t             (a loss gives a tax credit,
                                                                    as the DCF's NOPAT does)
    net income_t        = pre-tax income_t - income tax_t

  Cash flow statement
    depreciation_t      = D&A share x revenue_t                     (rule 1 below)
    capex_t             = depreciation_t + the DCF's capital_t      (capital_t = NOPAT_t x
                                                                     reinvestment rate)
    change in WC_t      = the DCF's working capital_t = w x (revenue_t - revenue_t-1)
    stock pay added back_t = - the DCF's stock pay line, when it is negative (switch off
                          with the margin after the expense: the shares are issued to staff)
    operating cash_t    = net income_t + depreciation_t + stock pay added back_t - change in WC_t
    investing cash_t    = - capex_t
    new debt_t          = debt_t - debt_t-1,  debt_t = debt-to-revenue x revenue_t  (rule 3)
    dividends_t         = payout ratio x net income_t (0 in a loss year)            (rule 2)
    stock pay bought back_t = the DCF's stock pay line, when it is positive (s x revenue_t)
    repurchases_t       = b x net income_t (0 in a loss year) - stock pay already charged_t,
                          not below 0 and not more than the cash there is    (rule 6)
    financing cash_t    = new debt_t - dividends_t - stock pay bought back_t - repurchases_t
    change in cash_t    = operating + investing + financing cash_t

  Balance sheet (net: operating liabilities such as supplier bills are set
  against the assets they fund, so the only liabilities left are the debt)
    cash_t              = cash_t-1 + change in cash_t               (the plug from the cash flow)
    working capital_t   = working capital_t-1 + change in WC_t
    net PP&E_t          = net PP&E_t-1 + capex_t - depreciation_t
    other net assets    = held at year 0: equity_0 + debt_0 - cash_0 - working capital_0
                          - net PP&E_0 (goodwill, intangibles, investments, leases and
                          other liabilities, minority interests)
    debt_t              = debt-to-revenue x revenue_t
    equity_t            = equity_t-1 + net income_t + stock pay added back_t - dividends_t
                          - stock pay bought back_t - repurchases_t

  Per share
    dividend a share_t  = dividends_t / shares_t-1
    price_t             = price_t-1 x (1 + cost of equity) - dividend a share_t
                          (price_0: the latest stored close; what a holder must earn, less
                          what was paid out)
    shares_t            = shares_t-1 - repurchases_t / price_t + shares issued to staff_t
    EPS_t               = net income_t / average(shares_t-1, shares_t)
    enterprise value_t  = enterprise value_t-1 x (1 + WACC) - the DCF's FCF_t x (1 + WACC)^shift
                          (what the DCF's later years are worth at the end of year t; shift
                          is 0.5 with mid-year discounting, else 0)
    equity value_t      = enterprise value_t - debt_t - preferred and minority interests_0
                          + cash_t + short-term investments_0
    value per share_t   = equity value_t / shares_t            (year 0: the DCF's own)

No circular references. Interest is earned on the cash and paid on the debt
the year opened with. On the average balance, interest would depend on the
closing cash, the closing cash on net income and net income on interest: a
loop a spreadsheet must iterate and may not settle. Every line here reads
only lines above it or the year before, so the statements are worked in one
pass. The cost is small: interest on the cash that arrives during a year
starts the year after.

Why it balances: assets move by the change in cash plus the change in working
capital plus capex less depreciation, which is net income + stock pay added
back + new debt - dividends - stock pay bought back - repurchases; debt +
equity move by exactly the same (shares given to staff raise equity, shares
bought back lower it). Interest income and other income reach both sides
through net income.

The unlevered free cash flow, the cash the business makes before paying
lenders and shareholders, is

    unlevered FCF_t     = NOPAT_t + depreciation_t + stock pay added back_t - capex_t
                          - change in WC_t - stock pay bought back_t
                        = NOPAT_t - capital_t - change in WC_t - stock pay_t

which is the DCF's free cash flow for that year exactly, since every part is
the DCF's own number. Net income adds back the after-tax interest it paid to
reach NOPAT: change in cash = unlevered FCF + (interest income + other income -
interest) x (1 - tax rate) + new debt - dividends - repurchases. The lines of
rules 4 to 6 are non-operating or financing, so they never touch the free
cash flow or the DCF value of today.

Stock pay. The operating income projected is GAAP's, after the stock pay
expense. With the DCF's switch on (stock pay a cost, counted once) and the
reinvestment rate from capex and depreciation, that expense is the whole
charge: no stock pay line, as if the shares given to staff were bought back
with the cash, so the share count stays flat as the DCF's division by today's
shares assumes. With the switch off the expense is added back to operating
cash flow, as a filed cash flow statement does, and equity rises by the
shares issued. Where depreciation is not tagged the reinvestment rate comes
from reported free cash flow, which already adds stock pay back; there the
switch on shows it as shares bought back in financing, and the switch off
shows nothing. Before issue 113 the DCF, and so this projection, charged
stock pay twice where the margin already held it.

Stock pay and repurchases. The filed repurchases first undo the shares given
to staff; only the rest shrinks the count. With the stock pay switch on, the
statements already charge stock pay as if it were cash spent buying those
shares back, so rule 6 takes it off and the count falls by the rest. With the
switch off nothing has been charged: all of b x net income is spent, and the
shares issued to staff (the slider's share of revenue / price_t) are added to
the count. Both ways the count moves by (b x net income - stock pay) /
price_t, except that with the switch on it never rises.

The six rules from the filings (each with its figures in `how`):

  1. D&A share = depreciation and amortisation / revenue over the last three
     fiscal years. Without a depreciation line the DCF's reinvestment rate is
     1 - free cash flow / NOPAT, which nets depreciation and working capital
     together, so capex and depreciation are not shown apart: only their
     difference, which moves net PP&E the same.
  2. Payout ratio = dividends paid / net income over the last three fiscal
     years (net income = income before tax - income tax where net income is
     not tagged, as at Booking). No dividends tag in those years: 0, said so.
  3. Debt to revenue = (long-term + short-term debt) / revenue in year 0, held.
  4. Interest rate on cash i = the median over the last three fiscal years of
     interest income / average (cash + short-term investments), the average
     of the opening and closing balance. Short-term investments are counted
     because the interest line covers them: Alphabet's interest over cash
     alone would be 16%. A year that tags them at only one end is skipped.
     No interest income tagged (Apple since fiscal 2024): the 3-month
     Treasury bill yield. An insurer that books investment income in revenue
     (INCOME_IN_REVENUE): 0, since operating income already holds it.
  5. Other income share o = (income before tax - operating income + interest
     expense - interest income) / revenue over the last three fiscal years
     that tag all of them, sums over sums. Where interest income or expense is not
     tagged the two cannot be taken out, and holding the lump would count
     interest twice, so o is 0 and says so.
  6. Buyback share b = share repurchases (mart.capital_allocation) / net
     income over the last three fiscal years; 0 when none is tagged.

Year 0 shows the latest 10-K's own figures where they are tagged; a line the
projection derives (operating cash flow from its parts, the totals) is
filed only where the 10-K tags it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from statistics import median

from . import valuation as val
from .prices import split_factor, stored_splits

YEARS = val.YEARS
BALANCE_TOLERANCE = 1.0       # dollars: assets - (debt + equity) must be within this
HIGH_RATE = 2.0               # a filed rate above this many times the bill yield is flagged
# The key of the switch in the overrides (views/address.py): project other
# non-operating income (on, the default) or hold it at zero.
OTHER_INCOME = val.OTHER_INCOME
# Companies whose tagged investment income is part of revenue, and so of
# operating income (read in the 10-K's income statement: "Revenues: ... Net
# investment income ... Total revenues" at CVS, "Investment and other income"
# at UnitedHealth). Adding interest below operating income would count it twice.
INCOME_IN_REVENUE = ("CVS", "UNH")


@dataclass(frozen=True)
class Driver:
    """An assumption of the projection, its value and where it comes from."""
    key: str
    label: str
    value: float | None
    how: str
    unit: str = "%"           # "%", "x" (a plain number) or "$" (dollars)


@dataclass(frozen=True)
class Terms:
    """What the projection needs beyond the filings and the DCF's assumptions:
    the Treasury bill yield, the close the price path starts from and the
    other income switch. Without a close there are no per-share lines."""
    bill_yield: float | None = None
    bill_date: str | None = None
    price: float | None = None
    price_date: str | None = None
    other_income: bool = True
    income_in_revenue: bool = False      # INCOME_IN_REVENUE names the company


@dataclass(frozen=True)
class Column:
    """One year of the three statements. Year 0 is the latest 10-K (filed);
    a value the filing does not give, or the projection cannot split, is None."""
    t: int
    fiscal_year: int
    filed: bool
    # income statement
    revenue: float | None = None
    operating_income: float | None = None
    interest: float | None = None
    interest_income: float | None = None
    other_income: float | None = None        # year 0: derived from the filed lines
    pretax_income: float | None = None
    income_tax: float | None = None
    net_income: float | None = None
    # cash flow statement
    depreciation: float | None = None
    capex: float | None = None
    net_capex: float | None = None           # capex - depreciation
    change_wc: float | None = None
    operating_cash_flow: float | None = None
    investing_cash_flow: float | None = None
    new_debt: float | None = None
    dividends: float | None = None
    sbc_addback: float | None = None         # projected: stock pay added back; year 0: filed
    buyback: float | None = None             # projected: stock pay bought back
    repurchases: float | None = None         # projected: bought back beyond stock pay; year 0: all, filed
    financing_cash_flow: float | None = None
    change_in_cash: float | None = None
    # balance sheet
    cash: float | None = None
    working_capital: float | None = None
    ppe: float | None = None
    other_net_assets: float | None = None
    total_assets: float | None = None
    debt: float | None = None
    equity: float | None = None
    total_debt_and_equity: float | None = None
    # the link to the DCF
    nopat: float | None = None
    unlevered_fcf: float | None = None
    dcf_fcf: float | None = None
    stock_pay: float | None = None           # projected: the DCF's stock pay line (negative: added back)
    roe: float | None = None                 # net income / opening equity (None if not positive)
    # per share (year 0: the cover-page count, filed diluted EPS, the close, the DCF's value)
    shares: float | None = None
    eps: float | None = None
    dividend_per_share: float | None = None
    price: float | None = None
    enterprise_value: float | None = None    # the DCF's, at the end of the year
    equity_value: float | None = None
    value_per_share: float | None = None
    cash_limited: bool = False               # rule 6 asked for more than the cash there was

    @property
    def label(self) -> str:
        return f"FY{self.fiscal_year}" + ("" if self.filed else "P")

    @property
    def balance_gap(self) -> float | None:
        """Assets - (debt + equity); 0 within BALANCE_TOLERANCE when the statements link."""
        if self.total_assets is None or self.total_debt_and_equity is None:
            return None
        return self.total_assets - self.total_debt_and_equity

    @property
    def debt_to_equity(self) -> float | None:
        if self.debt is None or self.equity is None or self.equity <= 0:
            return None
        return self.debt / self.equity

    @property
    def cash_to_revenue(self) -> float | None:
        if self.cash is None or not self.revenue:
            return None
        return self.cash / self.revenue


@dataclass(frozen=True)
class Projection:
    available: bool
    reason: str                              # why not, when not available
    columns: list[Column] = field(default_factory=list)   # year 0 first
    drivers: list[Driver] = field(default_factory=list)
    ppe_tagged: bool = True                  # year 0 net PP&E is tagged
    depreciation_split: bool = True          # capex and depreciation shown apart
    terms: Terms = field(default_factory=Terms)

    def driver(self, key: str) -> Driver:
        return next(d for d in self.drivers if d.key == key)

    @property
    def projected(self) -> list[Column]:
        return [c for c in self.columns if not c.filed]

    @property
    def max_balance_gap(self) -> float | None:
        gaps = [abs(c.balance_gap) for c in self.projected if c.balance_gap is not None]
        return max(gaps) if gaps else None

    @property
    def balances(self) -> bool:
        g = self.max_balance_gap
        return g is not None and g <= BALANCE_TOLERANCE

    @property
    def cash_links(self) -> bool:
        """Each year's cash = last year's cash + the cash flow statement's total."""
        cols = self.columns
        return all(abs(cols[i].cash - (cols[i - 1].cash + cols[i].change_in_cash)) <= BALANCE_TOLERANCE
                   for i in range(1, len(cols)))

    @property
    def fcf_matches_dcf(self) -> bool:
        """The unlevered free cash flow equals the DCF's, year by year, exactly."""
        return all(c.unlevered_fcf == c.dcf_fcf for c in self.projected)


# ---------------------------------------------------------------- the six rules

def _span(rows: list[dict]) -> str:
    years = [r["fiscal_year"] for r in rows]
    return f"FY{years[0]}-FY{years[-1]}" if len(years) > 1 else f"FY{years[0]}"


def _m(x: float) -> str:
    return f"-${-x / 1e6:,.0f}m" if x < 0 else f"${x / 1e6:,.0f}m"


def _net_income(r: dict) -> tuple[float | None, bool]:
    """Net income, or income before tax - income tax when net income is not
    tagged (the second value says it was derived)."""
    if r.get("net_income") is not None:
        return r["net_income"], False
    if r.get("pretax_income") is not None and r.get("income_tax") is not None:
        return r["pretax_income"] - r["income_tax"], True
    return None, False


def depreciation_rule(recent: list[dict]) -> Driver:
    used = [r for r in recent if r.get("depreciation") is not None and r.get("revenue")]
    if not used:
        return Driver("depreciation_rate", "Depreciation to revenue", None,
                      "not tagged in " + _span(recent) + ", so capex and depreciation are shown "
                      "only as their difference (the DCF's capex beyond depreciation, which "
                      "moves net PP&E the same)")
    d, rev = sum(r["depreciation"] for r in used), sum(r["revenue"] for r in used)
    return Driver("depreciation_rate", "Depreciation to revenue", d / rev,
                  f"depreciation and amortisation {_m(d)} / revenue {_m(rev)}, {_span(used)}")


def payout_rule(recent: list[dict]) -> Driver:
    label = "Payout ratio"
    paid = [r for r in recent if r.get("dividends_paid") is not None]
    if not paid:
        return Driver("payout_ratio", label, 0.0,
                      f"0%: no dividends paid are tagged in {_span(recent)}, so none are projected")
    used = [(r, *_net_income(r)) for r in paid]
    used = [(r, ni, derived) for r, ni, derived in used if ni is not None]
    if not used:
        return Driver("payout_ratio", label, 0.0,
                      f"0%: net income is not tagged in {_span(paid)} and cannot be derived, so "
                      "no dividends are projected")
    div = sum(r["dividends_paid"] for r, _, _ in used)
    ni = sum(n for _, n, _ in used)
    if ni <= 0:
        return Driver("payout_ratio", label, 0.0,
                      f"0%: net income {_m(ni)} over {_span([r for r, _, _ in used])} is not "
                      "positive, so a payout ratio means nothing; no dividends are projected")
    note = (" (net income = income before tax - income tax, as net income is not tagged)"
            if any(d for _, _, d in used) else "")
    return Driver("payout_ratio", label, div / ni,
                  f"dividends paid {_m(div)} / net income {_m(ni)}, "
                  f"{_span([r for r, _, _ in used])}{note}")


def debt_rule(last: dict, debt: float) -> Driver:
    return Driver("debt_to_revenue", "Debt to revenue", debt / last["revenue"],
                  f"(long-term + short-term debt) {_m(debt)} / revenue {_m(last['revenue'])}, "
                  f"FY{last['fiscal_year']}, held as revenue grows")


def liquid(r: dict) -> float:
    """Cash + short-term investments (0 when untagged): what interest is earned on."""
    return r["cash"] + (r.get("short_term_investments") or 0.0)


def interest_rate_rule(rows: list[dict], recent: list[dict], terms: Terms) -> Driver:
    key, label = "interest_rate", "Interest rate on cash and short-term investments"
    if terms.income_in_revenue:
        return Driver(key, label, 0.0, "0%: the company books its investment income in revenue, so "
                                       "operating income already holds it")
    by = {r["fiscal_year"]: r for r in rows}
    rates = []
    for r in recent:
        p = by.get(r["fiscal_year"] - 1)
        if r.get("interest_income") is None or r.get("cash") is None or not p or p.get("cash") is None:
            continue
        a, b = p.get("short_term_investments"), r.get("short_term_investments")
        if (a is None and b) or (b is None and a):
            continue             # tagged at one end only: the average would mix two things
        avg = (liquid(p) + liquid(r)) / 2
        if avg > 0:
            rates.append((r["fiscal_year"], r["interest_income"], avg, r["interest_income"] / avg))
    if rates:
        parts = "; ".join(f"FY{y} {_m(i)} / {_m(avg)} = {x * 100:.2f}%" for y, i, avg, x in rates)
        v = median(x for *_, x in rates)
        what = f"median of {len(rates)} years of" if len(rates) > 1 else "one year of"
        return Driver(key, label, v, f"{what} interest income / average cash and short-term "
                                     f"investments: {parts}")
    tagged = any(r.get("interest_income") is not None for r in recent)
    why = ("interest income has no opening and closing balance to divide by in " if tagged else
           "interest income is not tagged in ") + _span(recent)
    if terms.bill_yield is None:
        return Driver(key, label, 0.0, f"0%: {why} and no Treasury bill yield is stored")
    return Driver(key, label, terms.bill_yield,
                  f"{why}, so the 3-month Treasury bill yield of {terms.bill_date}")


def _other_income(r: dict, in_revenue: bool = False) -> float | None:
    """Income before tax - operating income + interest expense - interest
    income of one filed year; None when a line is missing. Interest expense
    counts by its size (Disney tags it as a negative number). A net income
    above the income before tax in a year with a tax charge means the tagged
    income before tax is only a part of it (McDonald's tags its US part)."""
    keys = ("pretax_income", "operating_income", "interest_expense")
    if any(r.get(k) is None for k in keys) or (not in_revenue and r.get("interest_income") is None):
        return None
    if (r.get("income_tax") or 0) > 0 and (r.get("net_income") or 0) > r["pretax_income"]:
        return None
    earned = 0.0 if in_revenue else r["interest_income"]
    return r["pretax_income"] - r["operating_income"] + abs(r["interest_expense"]) - earned


def other_income_rule(recent: list[dict], terms: Terms) -> Driver:
    key, label = "other_income_rate", "Other non-operating income to revenue"
    got = [(r, _other_income(r, terms.income_in_revenue)) for r in recent if r.get("revenue")]
    got = [(r, x) for r, x in got if x is not None]
    if not got:
        return Driver(key, label, 0.0, "0%: " + _span(recent) + " tag no year with income before "
                      "tax, operating income, interest expense and interest income together, so "
                      "what is left after interest is not known")
    x, rev = sum(v for _, v in got), sum(r["revenue"] for r, _ in got)
    less = "" if terms.income_in_revenue else " - interest income"
    how = (f"(income before tax - operating income + interest expense{less}) {_m(x)} / revenue "
           f"{_m(rev)}, {_span([r for r, _ in got])}")
    if not terms.other_income:
        return Driver(key, label, 0.0, f"0%: the switch is off; the filings give {x / rev * 100:.2f}%: "
                                       + how)
    return Driver(key, label, x / rev, how)


def filed_other_income(rows: list[dict], terms: Terms) -> Driver:
    """Rule 5 as if the switch were on: the workbook types the filed share
    in and multiplies it by the switch."""
    fy = rows[-1]["fiscal_year"]
    return other_income_rule([r for r in rows if r["fiscal_year"] > fy - val.HISTORY_YEARS],
                             replace(terms, other_income=True))


def buyback_rule(recent: list[dict]) -> Driver:
    key, label = "buyback_ratio", "Buybacks to net income"
    used = [(r, _net_income(r)[0]) for r in recent if r.get("buybacks") is not None]
    used = [(r, ni) for r, ni in used if ni is not None]
    if not used:
        return Driver(key, label, 0.0, f"0%: no share repurchases are tagged in {_span(recent)}, so "
                                       "none are projected")
    spent, ni = sum(r["buybacks"] for r, _ in used), sum(n for _, n in used)
    span = _span([r for r, _ in used])
    if ni <= 0 or spent < 0:
        return Driver(key, label, 0.0, f"0%: share repurchases {_m(spent)} against net income "
                                       f"{_m(ni)}, {span}, give no usable share; none are projected")
    return Driver(key, label, spent / ni, f"share repurchases {_m(spent)} / net income {_m(ni)}, {span}")


# ---------------------------------------------------------------- the projection

def _filed_column(last: dict, prev: dict | None, debt: float, wc: float, ppe: float | None,
                  other: float, base: val.Base, result: val.DCFResult, terms: Terms) -> Column:
    ni, _ = _net_income(last)
    wc_prev = val.working_capital(prev) if prev else None
    cash_prev = prev.get("cash") if prev else None
    dep, capex = last.get("depreciation"), last.get("capex")
    total_assets = last["cash"] + wc + (ppe or 0.0) + other
    eps = last.get("eps_diluted")
    return Column(
        0, last["fiscal_year"], True,
        revenue=last.get("revenue"), operating_income=last.get("operating_income"),
        interest=last.get("interest_expense"), interest_income=last.get("interest_income"),
        other_income=_other_income(last, terms.income_in_revenue),
        pretax_income=last.get("pretax_income"),
        income_tax=last.get("income_tax"), net_income=ni,
        depreciation=dep, capex=capex,
        net_capex=capex - dep if capex is not None and dep is not None else None,
        change_wc=wc - wc_prev if wc_prev is not None else None,
        operating_cash_flow=last.get("operating_cash_flow"),
        investing_cash_flow=None, new_debt=None,
        sbc_addback=last.get("share_based_compensation"),
        dividends=last.get("dividends_paid"), repurchases=last.get("buybacks"),
        financing_cash_flow=None,
        change_in_cash=last["cash"] - cash_prev if cash_prev is not None else None,
        cash=last["cash"], working_capital=wc, ppe=ppe, other_net_assets=other,
        total_assets=total_assets, debt=debt, equity=last["equity"],
        total_debt_and_equity=debt + last["equity"],
        stock_pay=last.get("share_based_compensation"),
        shares=base.shares, eps=eps / (last.get("eps_split_factor") or 1.0) if eps is not None else None,
        price=terms.price, enterprise_value=result.enterprise_value,
        equity_value=result.equity_value, value_per_share=result.per_share)


def project(rows: list[dict], base: val.Base | None, a: val.Assumptions | None,
            terms: Terms | None = None) -> Projection:
    """The five projected years from a company's fiscal-year rows (oldest
    first, company_rows), the DCF's starting figures, its assumptions and the
    market terms (bill yield, close, other income switch)."""
    terms = terms or Terms()
    if base is None or a is None:
        return Projection(False, "the DCF has no value yet (an assumption or a starting figure "
                                 "is missing), so there is nothing to project")
    if not rows:
        return Projection(False, "no fiscal year is stored")
    last = rows[-1]
    fy = last["fiscal_year"]
    prev = next((r for r in rows if r["fiscal_year"] == fy - 1), None)
    recent = [r for r in rows if r["fiscal_year"] > fy - val.HISTORY_YEARS]
    wc0 = val.working_capital(last)
    missing = [k for k, v in (("shareholders' equity", last.get("equity")),
                              ("working capital (current assets, cash, current liabilities "
                               "and short-term debt)", wc0)) if v is None]
    if missing:
        return Projection(False, f"FY{fy} has no {' or '.join(missing)}, so the balance sheet "
                                 "cannot start")
    debt0 = val._debt(last)
    if debt0 is None or not last.get("revenue") or last["revenue"] <= 0:
        return Projection(False, f"FY{fy} has no debt line or no positive revenue")

    dep = depreciation_rule(recent)
    payout = payout_rule(recent)
    debt_ratio = debt_rule(last, debt0)
    earned = interest_rate_rule(rows, recent, terms)
    other_rate = other_income_rule(recent, terms)
    buybacks = buyback_rule(recent)
    ppe0 = last.get("ppe_net")
    ppe_start = ppe0 if ppe0 is not None else 0.0
    other = last["equity"] + debt0 - last["cash"] - wc0 - ppe_start
    drivers = [dep, payout, debt_ratio,
               Driver("other_net_assets", "Other assets less other liabilities", other,
                      f"held at FY{fy}: equity {_m(last['equity'])} + debt {_m(debt0)} - cash "
                      f"{_m(last['cash'])} - working capital {_m(wc0)} - net PP&E "
                      + (_m(ppe0) if ppe0 is not None else "(not tagged, so inside this line)"),
                      unit="$"),
               earned, other_rate, buybacks]

    result = val.dcf(base, a)
    cols = [_filed_column(last, prev, debt0, wc0, ppe0, other, base, result, terms)]
    cash, wc, ppe, debt, equity = last["cash"], wc0, ppe_start, debt0, last["equity"]
    invested = last.get("short_term_investments") or 0.0      # held, inside working capital
    shares, price, ev = base.shares, terms.price, result.enterprise_value
    growth, shift = 1 + result.discount_rate, 0.5 if a.mid_year else 0.0
    for y in result.years:
        ebit = y.revenue * a.operating_margin
        interest = a.debt_cost * debt
        income = earned.value * (cash + invested)
        extra = other_rate.value * y.revenue
        pretax = ebit + income - interest + extra
        tax = a.tax_rate * pretax
        ni = pretax - tax
        da = dep.value * y.revenue if dep.value is not None else None
        capex = da + y.capital if da is not None else None
        new_debt_level = debt_ratio.value * y.revenue
        new_debt = new_debt_level - debt
        dividends = payout.value * ni if ni > 0 else 0.0
        # The DCF's stock pay line: bought back when subtracted, added back when negative.
        bought, added = max(0.0, y.sbc), max(0.0, -y.sbc)
        ocf = ni + da + added - y.working_capital if da is not None else None
        # Rule 6: the filed share of net income, less the stock pay the
        # statements already charge, out of the cash there is.
        staff = a.sbc_rate * y.revenue
        want = buybacks.value * max(ni, 0.0) - (staff if a.count_sbc else 0.0)
        before = ni + added - y.capital - y.working_capital + new_debt - dividends - bought
        repurchases = max(0.0, min(want, cash + before))
        financing = new_debt - dividends - bought - repurchases
        change = ni + added - y.capital - y.working_capital + financing
        opening_equity = equity
        cash, wc, ppe = cash + change, wc + y.working_capital, ppe + y.capital
        debt, equity = new_debt_level, equity + ni + added - dividends - bought - repurchases
        dps, price, shares, eps = _per_share(dividends, repurchases, 0.0 if a.count_sbc else staff,
                                             ni, price, shares, a.cost_of_equity)
        ev = ev * growth - y.fcf * growth ** shift
        value = ev - (debt + base.preferred_stock + base.noncontrolling_interests
                      + base.redeemable_noncontrolling_interests - cash - base.short_term_investments)
        assets = cash + wc + ppe + other
        ufcf = y.nopat - y.capital - y.working_capital - y.sbc     # the DCF's own order
        col = Column(
            y.t, fy + y.t, False,
            revenue=y.revenue, operating_income=ebit, interest=interest, interest_income=income,
            other_income=extra, pretax_income=pretax,
            income_tax=tax, net_income=ni, depreciation=da, capex=capex, net_capex=y.capital,
            change_wc=y.working_capital, sbc_addback=added, operating_cash_flow=ocf,
            investing_cash_flow=-capex if capex is not None else None,
            new_debt=new_debt, dividends=dividends, buyback=bought, repurchases=repurchases,
            financing_cash_flow=financing,
            change_in_cash=change, cash=cash, working_capital=wc,
            ppe=ppe, other_net_assets=other,
            total_assets=assets, debt=debt, equity=equity, total_debt_and_equity=debt + equity,
            nopat=y.nopat, unlevered_fcf=ufcf, dcf_fcf=y.fcf, stock_pay=y.sbc,
            roe=ni / opening_equity if opening_equity > 0 else None,
            shares=shares, eps=eps, dividend_per_share=dps, price=price, enterprise_value=ev,
            equity_value=value, value_per_share=value / shares if shares is not None else None,
            cash_limited=want > max(cash + repurchases, 0.0) + BALANCE_TOLERANCE)
        cols.append(col)
    return Projection(True, "", cols, drivers, ppe_tagged=ppe0 is not None,
                      depreciation_split=dep.value is not None, terms=terms)


def _per_share(dividends: float, repurchases: float, issued: float, net_income: float,
               price: float | None, shares: float | None, cost_of_equity: float) -> tuple:
    """(dividend a share, price, shares, EPS) of one year from last year's
    price and count; `issued` is the stock pay paid in new shares, in dollars.
    None from the year the price or the count is no longer positive (sliders
    at their ends can pay out more than the company is worth)."""
    if price is None or shares is None:
        return None, None, None, None
    dps = dividends / shares
    new_price = price * (1 + cost_of_equity) - dps
    if new_price <= 0:
        return dps, None, None, None
    closing = shares - repurchases / new_price + issued / new_price
    if closing <= 0:
        return dps, new_price, None, None
    return dps, new_price, closing, net_income / ((shares + closing) / 2)


def company_rows(con, ticker: str) -> list[dict]:
    """The fiscal-year rows the DCF defaults read, oldest first, with share
    repurchases from the capital allocation mart and, on the latest, the
    split factor that puts its filed EPS on the stored close's basis."""
    cur = con.execute(val._ROWS_SQL, [ticker])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    spent = dict(con.execute("SELECT fiscal_year, buybacks FROM mart.capital_allocation "
                             "WHERE ticker = ?", [ticker]).fetchall())
    for r in rows:
        r["buybacks"] = spent.get(r["fiscal_year"])
    if rows and rows[-1].get("eps_diluted") is not None:
        filed = con.execute("SELECT CAST(filed AS VARCHAR) FROM staging.fundamentals WHERE ticker = ? "
                            "AND concept = 'eps_diluted' AND fiscal_year = ?",
                            [ticker, rows[-1]["fiscal_year"]]).fetchone()
        if filed and filed[0]:
            rows[-1]["eps_split_factor"] = split_factor(stored_splits(con, ticker), filed[0][:10])
    return rows


def terms_for(inputs: val.Inputs, overrides: dict | None = None) -> Terms:
    """The market terms of one company; the switch from `overrides` (on when absent)."""
    return Terms(inputs.bill_yield, inputs.bill_date, inputs.price, inputs.price_date,
                 (overrides or {}).get(OTHER_INCOME) is not False,
                 inputs.ticker in INCOME_IN_REVENUE)


def for_inputs(inputs: val.Inputs, rows: list[dict], overrides: dict | None = None) -> Projection:
    """The projection at these slider and switch values."""
    return project(rows, inputs.base, inputs.assumptions(overrides), terms_for(inputs, overrides))


def company_projection(con, ticker: str, inputs: val.Inputs | None = None,
                       overrides: dict | None = None) -> Projection:
    """The projection of one company on the DCF's defaults with `overrides`
    (the slider values) on top. A finance filer whose DCF defaults are
    complete (UnitedHealth, Marsh, ICE, American Tower) is projected too,
    though the app shows it the residual income card instead."""
    inputs = inputs or val.company_inputs(con, ticker)
    return for_inputs(inputs, company_rows(con, ticker), overrides)
