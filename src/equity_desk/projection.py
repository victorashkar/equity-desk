"""The three statements projected year by year behind the DCF, linked so that
they must balance.

The DCF (valuation.dcf) shows only free cash flow. This module turns the same
assumptions into an income statement, a cash flow statement and a balance
sheet for each of the five projected years, starting from the latest filed
balance sheet (year 0). Every projected line comes from a DCF slider or one of
three rules read from the filings; nothing is solved for, so the balance
sheet balancing is a real check that every dollar is counted once on each
side.

Year t = 1..5 after the latest fiscal year (year 0):

  Income statement
    revenue_t           = the DCF's revenue_t = revenue_0 x (1 + g)^t
    operating income_t  = revenue_t x operating margin
    interest_t          = cost of debt (before tax) x debt_t-1     (on the opening debt)
    pre-tax income_t    = operating income_t - interest_t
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
    financing cash_t    = new debt_t - dividends_t - stock pay bought back_t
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
                          - stock pay bought back_t

Why it balances: assets move by the change in cash plus the change in working
capital plus capex less depreciation, which is net income + stock pay added
back + new debt - dividends - stock pay bought back; debt + equity move by
exactly the same (shares given to staff raise equity, shares bought back
lower it).

The unlevered free cash flow, the cash the business makes before paying
lenders and shareholders, is

    unlevered FCF_t     = NOPAT_t + depreciation_t + stock pay added back_t - capex_t
                          - change in WC_t - stock pay bought back_t
                        = NOPAT_t - capital_t - change in WC_t - stock pay_t

which is the DCF's free cash flow for that year exactly, since every part is
the DCF's own number. Net income adds back the after-tax interest it paid to
reach NOPAT: change in cash = unlevered FCF - interest x (1 - tax rate) + new
debt - dividends.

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

With the DCF's fade switch on (issue 173) the projection runs over the ten
years the DCF forecasts: years 6 to 10 take the fade's growth and operating
margin for the year (valuation.dcf), every other line as above.

The three rules from the filings (each with its figures in `how`):

  1. D&A share = depreciation and amortisation / revenue over the last three
     fiscal years. Without a depreciation line the DCF's reinvestment rate is
     1 - free cash flow / NOPAT, which nets depreciation and working capital
     together, so capex and depreciation are not shown apart: only their
     difference, which moves net PP&E the same.
  2. Payout ratio = dividends paid / net income over the last three fiscal
     years (net income = income before tax - income tax where net income is
     not tagged, as at Booking). No dividends tag in those years: 0, said so.
  3. Debt to revenue = (long-term + short-term debt) / revenue in year 0, held.

Year 0 shows the latest 10-K's own figures where they are tagged; a line the
projection derives (operating cash flow from its parts, the totals) is
filed only where the 10-K tags it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import valuation as val

YEARS = val.YEARS
BALANCE_TOLERANCE = 1.0       # dollars: assets - (debt + equity) must be within this


@dataclass(frozen=True)
class Driver:
    """An assumption of the projection, its value and where it comes from."""
    key: str
    label: str
    value: float | None
    how: str
    unit: str = "%"           # "%" or "x" (a plain number)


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
    buyback: float | None = None             # projected: stock pay bought back; year 0: filed repurchases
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
    growth: float | None = None              # projected: the DCF's revenue growth of the year
    margin: float | None = None              # projected: the DCF's operating margin of the year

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


# ---------------------------------------------------------------- the three rules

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


# ---------------------------------------------------------------- the projection

def _filed_column(last: dict, prev: dict | None, debt: float, wc: float, ppe: float | None,
                  other: float) -> Column:
    ni, _ = _net_income(last)
    wc_prev = val.working_capital(prev) if prev else None
    cash_prev = prev.get("cash") if prev else None
    dep, capex = last.get("depreciation"), last.get("capex")
    total_assets = last["cash"] + wc + (ppe or 0.0) + other
    return Column(
        0, last["fiscal_year"], True,
        revenue=last.get("revenue"), operating_income=last.get("operating_income"),
        interest=last.get("interest_expense"), pretax_income=last.get("pretax_income"),
        income_tax=last.get("income_tax"), net_income=ni,
        depreciation=dep, capex=capex,
        net_capex=capex - dep if capex is not None and dep is not None else None,
        change_wc=wc - wc_prev if wc_prev is not None else None,
        operating_cash_flow=last.get("operating_cash_flow"),
        investing_cash_flow=None, new_debt=None,
        sbc_addback=last.get("share_based_compensation"),
        dividends=last.get("dividends_paid"), buyback=last.get("buybacks"),
        financing_cash_flow=None,
        change_in_cash=last["cash"] - cash_prev if cash_prev is not None else None,
        cash=last["cash"], working_capital=wc, ppe=ppe, other_net_assets=other,
        total_assets=total_assets, debt=debt, equity=last["equity"],
        total_debt_and_equity=debt + last["equity"],
        stock_pay=last.get("share_based_compensation"))


def project(rows: list[dict], base: val.Base | None, a: val.Assumptions | None) -> Projection:
    """The projected years (five, or ten with the fade) from a company's
    fiscal-year rows (oldest first, mart.fundamentals_wide columns), the DCF's
    starting figures and its assumptions."""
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
    ppe0 = last.get("ppe_net")
    ppe_start = ppe0 if ppe0 is not None else 0.0
    other = last["equity"] + debt0 - last["cash"] - wc0 - ppe_start
    drivers = [dep, payout, debt_ratio,
               Driver("other_net_assets", "Other assets less other liabilities", other,
                      f"held at FY{fy}: equity {_m(last['equity'])} + debt {_m(debt0)} - cash "
                      f"{_m(last['cash'])} - working capital {_m(wc0)} - net PP&E "
                      + (_m(ppe0) if ppe0 is not None else "(not tagged, so inside this line)"),
                      unit="$")]

    cols = [_filed_column(last, prev, debt0, wc0, ppe0, other)]
    result = val.dcf(base, a)
    cash, wc, ppe, debt, equity = last["cash"], wc0, ppe_start, debt0, last["equity"]
    for y in result.years:
        ebit = y.revenue * y.margin          # the slider's margin; with the fade, year t's
        interest = a.debt_cost * debt
        pretax = ebit - interest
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
        financing = new_debt - dividends - bought
        change = ni + added - y.capital - y.working_capital + financing
        opening_equity = equity
        cash, wc, ppe = cash + change, wc + y.working_capital, ppe + y.capital
        debt, equity = new_debt_level, equity + ni + added - dividends - bought
        assets = cash + wc + ppe + other
        ufcf = y.nopat - y.capital - y.working_capital - y.sbc     # the DCF's own order
        col = Column(
            y.t, fy + y.t, False,
            revenue=y.revenue, operating_income=ebit, interest=interest, pretax_income=pretax,
            income_tax=tax, net_income=ni, depreciation=da, capex=capex, net_capex=y.capital,
            change_wc=y.working_capital, sbc_addback=added, operating_cash_flow=ocf,
            investing_cash_flow=-capex if capex is not None else None,
            new_debt=new_debt, dividends=dividends, buyback=bought, financing_cash_flow=financing,
            change_in_cash=change, cash=cash, working_capital=wc,
            ppe=ppe, other_net_assets=other,
            total_assets=assets, debt=debt, equity=equity, total_debt_and_equity=debt + equity,
            nopat=y.nopat, unlevered_fcf=ufcf, dcf_fcf=y.fcf, stock_pay=y.sbc,
            roe=ni / opening_equity if opening_equity > 0 else None,
            growth=y.growth, margin=y.margin)
        cols.append(col)
    return Projection(True, "", cols, drivers, ppe_tagged=ppe0 is not None,
                      depreciation_split=dep.value is not None)


def company_rows(con, ticker: str) -> list[dict]:
    """The fiscal-year rows the DCF defaults read, oldest first."""
    cur = con.execute(val._ROWS_SQL, [ticker])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def company_projection(con, ticker: str, inputs: val.Inputs | None = None,
                       overrides: dict | None = None) -> Projection:
    """The projection of one company on the DCF's defaults with `overrides`
    (the slider values) on top. A finance filer whose DCF defaults are
    complete (UnitedHealth, Marsh, ICE, American Tower) is projected too,
    though the app shows it the residual income card instead."""
    inputs = inputs or val.company_inputs(con, ticker)
    return project(company_rows(con, ticker), inputs.base, inputs.assumptions(overrides))
