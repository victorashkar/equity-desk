"""Valuation: a five-year free cash flow DCF discounted at a weighted average
cost of capital (WACC), a WACC by terminal growth sensitivity grid, bear,
base and bull scenarios from the company's own filed years and a tornado of
each assumption's effect on value, and a Shapley attribution of the change from
the default value to each moved assumption. The peer multiples are in multiples.py.

The DCF, step by step (year t = 1..5 after the latest fiscal year, year 0):

    revenue_t       = revenue_0 x (1 + g)^t
    NOPAT_t         = revenue_t x operating margin x (1 - tax rate)
    reinvestment_t  = NOPAT_t x reinvestment rate                   (capex beyond depreciation)
                      + w x (revenue_t - revenue_t-1)               (more working capital)
    stock pay_t     = s* x revenue_t                                (the stock pay line, below)
    FCF_t           = NOPAT_t - reinvestment_t - stock pay_t
    cost of equity  = 10-year Treasury yield + beta x equity risk premium
    cost of debt    = pre-tax cost of debt x (1 - tax rate)        (interest is deductible)
                      pre-tax: the slider (interest / average debt by default), or with
                      the synthetic switch on the Treasury + the default spread of the
                      rating the latest interest coverage maps to (credit.py)
    WACC r          = (1 - debt weight) x cost of equity + debt weight x after-tax cost of debt
    PV_t            = FCF_t / (1 + r)^t
    NOPAT_6         = revenue_5 x (1 + g) x operating margin x (1 - tax rate)
    FCF_6           = NOPAT_6 x (1 - g_T / RONIC) - s* x revenue_5 x (1 + g)
    terminal value  = FCF_6 / (r - g_T)                            (at the end of year 5)
    enterprise value = sum of PV_t + terminal value / (1 + r)^5
    equity value    = enterprise value - debt - preferred stock - noncontrolling
                      interests + cash + short-term investments    (bridge.py)
    value per share = equity value / shares outstanding (cover page)

The terminal value: growth has to be paid for (issue 173). After year five
the business grows at g_T for ever, and growth needs new capital. A business
that earns a return RONIC (return on new invested capital) on each new dollar
has to reinvest g_T / RONIC of its after-tax operating profit to grow at g_T,
so only the rest is free cash flow: the value driver formula,
FCF_6 = NOPAT_6 x (1 - g_T / RONIC). Year 6's NOPAT is one more year at the
forecast growth g, which year 5's reinvestment already paid for; the
reinvestment for the growth from year 7 on is the g_T / RONIC share. With
RONIC equal to the WACC (the default: new investment earns exactly what it
costs) the terminal value is NOPAT_6 / r, whatever g_T is: growth adds no
value. Above the WACC growth adds value, below it destroys value. RONIC is a
slider (default: the WACC at the default sliders) and a switch keeps the rule
before issue 173, which kept the year-5 reinvestment rate for ever:

    FCF_6           = (NOPAT_5 x (1 - reinvestment rate) - s* x revenue_5) x (1 + g_T)
                      - w x revenue_5 x g_T                         (switch off)

which lets the perpetuity grow faster than its reinvestment could pay for:
with a low reinvestment rate and a 2.5% growth the implied return on new
capital is often far above anything the company has earned.

The fade (an optional switch, off by default). Instead of jumping from the
forecast growth to g_T at year 6, years 6 to 10 are forecast too, with growth
and operating margin moving in straight lines from the year-5 values to the
terminal ones (k = 1..5, year 5 + k):

    g_5+k           = g + (g_T - g) x k / 5
    m_5+k           = m + (m_T - m) x k / 5                         (m_T: terminal margin slider)

Every other line of years 6 to 10 is built as in years 1 to 5 (reinvestment
rate, working capital, stock pay), the terminal value sits at the end of year
10 and is discounted by (1 + r)^10, and year 11's NOPAT is revenue_10 x
(1 + g_T) x m_T x (1 - tax rate), as year 10 already grows at g_T.

Stock-based compensation is a cost, counted once. Staff paid in new shares
are paid with a slice of the company that today's owners give up, so it is a
wage like any other; dividing by today's cover-page shares and counting the
pay as a cost is the standard analyst treatment. The question is only where
the cost already sits:

  * The operating margin is GAAP operating income / revenue, and GAAP
    operating income is after the stock pay expense. When the reinvestment
    rate comes from capex and depreciation (rule 1 below), NOPAT x (1 -
    reinvestment rate) already carries the expense, so with the switch on
    there is no separate line (s* = 0). With the switch off the expense is
    added back, as the cash flow statement adds it back to net income
    because no cash leaves: s* = -s.
  * When depreciation is not tagged, the reinvestment rate is 1 - free cash
    flow / NOPAT, with free cash flow as reported (operating cash flow -
    capex), which has stock pay added back. Then the switch on subtracts it
    (s* = s) and the switch off leaves it added back (s* = 0).

s is stock-based compensation as a share of revenue: by default the
company's own over the last three fiscal years, 'not available' when the
filings tag neither ShareBasedCompensation nor
AllocatedShareBasedCompensationExpense. The DCF needs s only when the line
is not zero (switch off with rule 1, switch on with rule 2); otherwise an
untagged share does not stop it. The card also gives the diluted weighted
share count of the latest 10-K: the gap between it and the cover-page count
is the options and unvested stock already granted.

Until issue 113 the switch on subtracted s x revenue for every company, so
for those whose reinvestment rate comes from capex and depreciation the
DCF charged stock pay twice: once inside the margin and once as a line. The
three-statement projection (projection.py) exposed it.

The operating lease liability is shown in the bridge but not deducted: the
free cash flow is already after the whole operating lease cost (US GAAP), so
deducting the liability as well would count the rent twice (bridge.py).

w is non-cash working capital as a share of revenue, where non-cash working
capital = (current assets - cash) - (current liabilities - short-term debt):
the money tied up in stock and customer credit, net of what suppliers and
customers lend, with cash and borrowing left out because they are financing.
When revenue grows, w of each extra dollar of revenue is reinvested; a
negative w releases cash. Under the rule before issue 173 revenue grows at
g_T in the terminal years, so working capital grows by w x revenue_5 x g_T in
year 6; with w = 0, FCF_6 is FCF_5 x (1 + g_T). Under the RONIC rule working
capital is part of the new capital g_T / RONIC pays for.

Cash flows are assumed to arrive at the end of each year. With the mid-year
switch on they arrive in the middle of each year instead, as a business
earns its cash through the year: year t is discounted by (1 + r)^(t - 0.5)
and the terminal value, whose cash flows also arrive half a year earlier, by
(1 + r)^4.5. Every present value, and so the enterprise value, is then the
end-of-year one times (1 + r)^0.5. The free cash flow
belongs to lenders and shareholders together, so it is discounted at the
return both ask for, weighted by how much each provides.

Every default comes from the filings (or, for the risk-free rate, beta and
the market value of equity, from the stored Treasury curve and closes) by a
stated rule. When an input the rule needs is missing the default is None, the
app says why, and the DCF runs only once the user sets that assumption.
Nothing is filled with zero or guessed. The stated fallbacks are a beta of 1
when monthly closes are not stored, the Treasury yield plus DEBT_SPREAD when
interest expense is not tagged, and book equity weights when no price is
stored; the line under each slider says when one was used.

Banks, insurers and other finance filers (SIC 60 to 67) are valued with a
residual income model instead (residual_income below): free cash flow and
working capital mean nothing on a balance sheet where lending and borrowing
are the business, but book equity and the return earned on it do.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from . import bond_calendar, bridge, credit
from .prices import split_factor, stored_splits
from .share_classes import RULES

YEARS = 5
FADE_YEARS = 5                  # years 6-10 with the fade switch on
DEFAULT_ERP = 0.05
DEFAULT_TERMINAL_GROWTH = 0.025
STATUTORY_TAX = 0.21            # US federal corporate rate since 2018
HISTORY_YEARS = 3               # margin, reinvestment and working capital use up to the last 3 fiscal years
BETA_MONTHS = 60                # monthly returns in the beta regression
MARKET_SYMBOL = "SPY"           # the market in the beta regression: an S&P 500 index fund
DEFAULT_BETA = 1.0              # average market risk, used when the closes are not stored
BETA_CONFIDENCE = 0.95          # the beta interval: slope +- t(0.975, n - 2) x its standard error
# Blume (1971): betas drift toward 1 over time, so the adjusted beta is
# 0.67 x the regression beta + 0.33 x 1 (an optional switch on the DCF card).
BLUME_WEIGHT = 0.67
BLUME_PRIOR = 0.33
DEBT_SPREAD = 0.015             # added to the Treasury yield when interest expense is not tagged
# The 10-year yield is stale when it is more than this many business days
# (Monday to Friday less the bond market's holidays, bond_calendar.py) older
# than the latest stored stock or ETF close: two weeks of trading without a
# new curve means a Treasury file is missing.
STALE_RATE_BUSINESS_DAYS = 10
# Grid steps around the base case: WACC +-0.5 and +-1 point, terminal growth
# +-0.5 and +-1 point. The centre cell is the base case itself.
RATE_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
GROWTH_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
# SIC major groups 60 to 67: banks, credit, brokers, insurers, real estate and
# holding or investment offices (REITs are 6798).
FINANCE_SIC_PREFIXES = tuple(str(n) for n in range(60, 68))


@dataclass(frozen=True)
class Spec:
    """One assumption: its slider range (fractions) and plain-English meaning."""
    key: str
    label: str
    low: float
    high: float
    step: float
    explain: str
    unit: str = "%"     # "%": shown in percent; "x": a plain number (beta)

    @property
    def scale(self) -> float:
        """Slider value = fraction x scale."""
        return 100.0 if self.unit == "%" else 1.0


SPECS: tuple[Spec, ...] = (
    Spec("revenue_growth", "Revenue growth per year", -0.10, 0.25, 0.005,
         "How fast sales grow in each of the next five years. Default: the company's "
         "revenue growth per year over the last three fiscal years (one year if three "
         "are not available), kept within the slider range."),
    Spec("operating_margin", "Operating margin", -0.20, 0.70, 0.005,
         "Operating income as a share of revenue: profit from the business before "
         "interest and tax. Default: total operating income / total revenue over the "
         "last three fiscal years."),
    Spec("tax_rate", "Tax rate", 0.0, 0.40, 0.005,
         "Share of operating profit paid as income tax; also the tax saved on each dollar "
         "of interest. Default: income tax / income before tax in the latest fiscal year; "
         "the 21% US federal rate if that year had no pre-tax profit or no tax line."),
    Spec("reinvestment_rate", "Reinvestment rate", 0.0, 0.90, 0.01,
         "Share of after-tax operating profit put back into the business (capital "
         "expenditure beyond depreciation) instead of being free cash flow. Default: "
         "(capex - depreciation) / after-tax operating profit over the last three "
         "fiscal years, kept within the slider range."),
    Spec("working_capital_rate", "Working capital to revenue", -0.30, 0.50, 0.005,
         "Money tied up in running the business, as a share of sales: stock and unpaid "
         "customer bills, less unpaid supplier bills and other short-term obligations "
         "(cash and borrowing left out). When sales grow by $100, this share of the $100 "
         "is tied up as well and counts as reinvestment; below zero, suppliers and "
         "customers finance the business and growth releases cash. Default: (current "
         "assets - cash) - (current liabilities - short-term debt), over revenue, for the "
         "last three fiscal years."),
    Spec("beta", "Beta", 0.0, 2.5, 0.05,
         "How much the share price moves with the whole stock market: 1 moves with it, "
         "0.5 half as much, 1.5 half as much again. Investors ask more of a share that "
         "moves more. Default: the slope of the stock's 60 monthly returns on those of "
         "SPY (an S&P 500 fund) from the stored closes, covariance / variance; 1 "
         "(average risk) when those closes are not stored.", unit="x"),
    Spec("equity_risk_premium", "Equity risk premium", 0.02, 0.09, 0.0025,
         "Extra yearly return investors ask for holding the whole stock market instead of "
         "Treasury bonds. It cannot be read from a filing; 5% is a common round "
         "assumption. Cost of equity = 10-year Treasury yield + beta x this premium."),
    Spec("cost_of_debt", "Cost of debt (before tax)", 0.0, 0.15, 0.0025,
         "Interest rate the company pays on what it borrows. Interest is deducted before "
         "tax, so the WACC uses it after tax: x (1 - tax rate). Default: interest expense "
         "/ average total debt over the last two balance sheets; the 10-year Treasury "
         "yield + 1.5 points when interest expense is not tagged."),
    Spec("debt_weight", "Debt weight", 0.0, 0.90, 0.005,
         "Debt as a share of the money financing the firm, debt / (debt + equity); the "
         "rest is equity. Default: debt from the latest balance sheet against the market "
         "value of the shares at the stored close; book equity instead, with a note, when "
         "no price is stored."),
    Spec("terminal_growth", "Terminal growth", 0.0, 0.04, 0.0025,
         "Growth of free cash flow every year after year five, forever. It should not "
         "exceed long-run growth of the economy; default 2.5%. Must be below the WACC."),
    Spec("sbc_rate", "Stock-based compensation to revenue", 0.0, 0.50, 0.0025,
         "Pay to employees in shares and options, as a share of sales. It is a cost, counted "
         "once: the operating margin is already after the stock pay expense, so with the switch "
         "on there is no separate line, and with it off this share is added back, as the cash "
         "flow statement adds it back because no cash leaves. Where depreciation is not tagged "
         "the reinvestment rate comes from reported free cash flow, which has it added back, so "
         "there the switch on subtracts this share instead. Default: stock-based compensation / "
         "revenue over the last three fiscal years; not available when the filings do not tag "
         "it."),
    Spec("ronic", "Return on new capital after year five (RONIC)", 0.02, 0.50, 0.0025,
         "What each new dollar invested after year five earns, after tax. Growth needs new "
         "capital: to grow at the terminal growth rate the business reinvests terminal growth / "
         "RONIC of its after-tax operating profit, and only the rest is free cash flow. At the "
         "WACC new investment earns exactly what it costs, so growth adds no value; above it "
         "growth adds value, below it destroys value. Default: the WACC at the default sliders. "
         "Used only with the RONIC switch on."),
    Spec("terminal_margin", "Operating margin at the end of the fade", -0.20, 0.70, 0.005,
         "The operating margin year 10 reaches when the fade switch is on: from year 6 to 10 "
         "the margin moves in a straight line from the operating margin slider to this one, "
         "as growth moves from the revenue growth slider to terminal growth. Default: the "
         "operating margin default. Used only with the fade switch on."),
)
SPECS_BY_KEY = {s.key: s for s in SPECS}
# The overrides key of the mid-year discounting switch (off by default).
MID_YEAR = "mid_year"
# The overrides key of the stock-based compensation switch (on by default):
# on, stock pay is a cost counted once; off, it is added back as non-cash.
COUNT_SBC = "count_sbc"
# The overrides key of the synthetic cost of debt switch (off by default): on,
# the WACC's cost of debt is the 10-year Treasury plus the default spread of
# the rating the latest interest coverage maps to (credit.py), not the slider.
SYNTHETIC_DEBT = "synthetic_debt"
# The overrides key of the RONIC switch (on by default): on, the terminal
# cash flow is NOPAT_6 x (1 - g_T / RONIC); off, the rule before issue 173,
# the year-5 reinvestment rate kept for ever.
RONIC_RULE = "ronic_rule"
# The overrides key of the fade switch (off by default): on, years 6-10 move
# growth and margin in straight lines to terminal growth and margin.
FADE = "fade"
# Sliders whose value matters only with a switch on, and the switch.
SWITCHED_SPECS = {"ronic": RONIC_RULE, "terminal_margin": FADE}


@dataclass(frozen=True)
class Assumptions:
    """The DCF's assumptions as fractions. The four inputs added with the WACC
    default to an all-equity firm of average risk with no working capital
    (beta 1, debt weight 0, w 0), whose discount rate is the Treasury yield
    plus the equity risk premium."""
    revenue_growth: float
    operating_margin: float
    tax_rate: float
    reinvestment_rate: float
    risk_free: float
    equity_risk_premium: float
    terminal_growth: float
    beta: float = DEFAULT_BETA
    cost_of_debt: float = 0.0
    debt_weight: float = 0.0
    working_capital_rate: float = 0.0
    mid_year: bool = False       # discount each year's cash flow from its middle
    sbc_rate: float = 0.0        # stock-based compensation / revenue
    count_sbc: bool = True       # count stock-based compensation as a cost (once)
    # The operating margin and reinvestment rate already charge the stock pay
    # expense: True when the reinvestment rate comes from capex and
    # depreciation (rule 1), False when it comes from reported free cash flow,
    # which adds stock pay back (rule 2).
    sbc_in_margin: bool = True
    # The cost of debt from the synthetic rating (credit.py): the 10-year
    # Treasury + the default spread of the latest coverage's rating; None
    # when the company has no rating. Used instead of cost_of_debt only with
    # the switch on.
    synthetic_cost_of_debt: float | None = None
    synthetic_debt: bool = False
    # The terminal value (issue 173). A bare Assumptions keeps the rule before
    # it (ronic_rule False); the card's assumptions (Inputs.assumptions) turn
    # it on. ronic None: equal to the discount rate in use (each grid row's
    # and each simulation run's own). terminal_margin None: the operating margin.
    ronic: float | None = None
    terminal_margin: float | None = None
    ronic_rule: bool = False
    fade: bool = False

    def return_on_new_capital(self, rate: float | None = None) -> float:
        """RONIC: the slider, or the discount rate when it has no value."""
        if self.ronic is not None:
            return self.ronic
        return self.discount_rate if rate is None else rate

    @property
    def end_margin(self) -> float:
        """The margin the fade ends at: the terminal margin, or the operating margin."""
        return self.operating_margin if self.terminal_margin is None else self.terminal_margin

    @property
    def uses_ronic(self) -> bool:
        return self.ronic_rule

    @property
    def uses_terminal_margin(self) -> bool:
        return self.fade

    @property
    def uses_synthetic_debt(self) -> bool:
        return self.synthetic_debt and self.synthetic_cost_of_debt is not None

    @property
    def debt_cost(self) -> float:
        """The pre-tax cost of debt the WACC and the projection's interest
        use: the synthetic one with the switch on, else the slider's."""
        return self.synthetic_cost_of_debt if self.uses_synthetic_debt else self.cost_of_debt

    @property
    def sbc_share(self) -> float:
        """s*: the share of revenue the DCF's stock pay line subtracts (negative:
        added back). Stock pay is counted once with the switch on, never with it off."""
        if self.sbc_in_margin:
            return 0.0 if self.count_sbc else -self.sbc_rate
        return self.sbc_rate if self.count_sbc else 0.0

    @property
    def uses_sbc_rate(self) -> bool:
        """Whether the stock pay share changes the value: only when the line is not
        zero by construction (switch off with rule 1, switch on with rule 2)."""
        return self.count_sbc != self.sbc_in_margin

    @property
    def cost_of_equity(self) -> float:
        return self.risk_free + self.beta * self.equity_risk_premium

    @property
    def after_tax_cost_of_debt(self) -> float:
        return self.debt_cost * (1 - self.tax_rate)

    @property
    def wacc(self) -> float:
        return (1 - self.debt_weight) * self.cost_of_equity + self.debt_weight * self.after_tax_cost_of_debt

    @property
    def discount_rate(self) -> float:
        """The rate the DCF discounts at: the WACC."""
        return self.wacc


@dataclass(frozen=True)
class Base:
    """Year-0 figures the DCF starts from, and the bridge from enterprise
    value to equity value (bridge.py). A bridge line the latest 10-K does not
    tag is 0 here and 'not available' on the card; the lease liability is
    kept for the card only, never deducted in the DCF."""
    revenue: float
    total_debt: float
    cash: float
    shares: float
    short_term_investments: float = 0.0
    preferred_stock: float = 0.0
    noncontrolling_interests: float = 0.0
    redeemable_noncontrolling_interests: float = 0.0
    operating_lease_liability: float = 0.0

    @property
    def net_claims(self) -> float:
        """Enterprise value - equity value: debt + preferred stock +
        noncontrolling interests - cash - short-term investments."""
        return (self.total_debt + self.preferred_stock + self.noncontrolling_interests
                + self.redeemable_noncontrolling_interests - self.cash - self.short_term_investments)


def make_base(row: dict, shares: float | None) -> tuple["Base | None", list[str]]:
    """The DCF's starting figures from one fiscal year's row of concept
    values; None and the missing names when revenue, debt, cash or the share
    count is not available. The optional bridge lines count as 0 when untagged."""
    needed = {"revenue": row.get("revenue"), "long_term_debt": row.get("long_term_debt"),
              "short_term_debt": row.get("short_term_debt"), "cash": row.get("cash"),
              "shares_outstanding": shares}
    missing = [k for k, v in needed.items() if v is None]
    if missing:
        return None, missing
    extra = {k: row.get(k) or 0.0 for k in bridge.OPTIONAL}
    return Base(row["revenue"], bridge.line_value(row, "debt"), row["cash"], shares,
                operating_lease_liability=row.get("operating_lease_liability") or 0.0,
                **extra), []


@dataclass(frozen=True)
class Year:
    t: int
    revenue: float
    nopat: float
    reinvestment: float          # capital + working_capital
    fcf: float
    discount_factor: float
    pv: float
    capital: float = 0.0         # NOPAT x reinvestment rate
    working_capital: float = 0.0  # w x (revenue_t - revenue_t-1)
    sbc: float = 0.0             # the stock pay line, s* x revenue_t (negative: added back)
    growth: float = 0.0          # revenue growth of this year (the fade moves it after year 5)
    margin: float = 0.0          # operating margin of this year


@dataclass(frozen=True)
class DCFResult:
    years: list[Year]
    discount_rate: float
    terminal_growth: float
    pv_fcf: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    per_share: float
    # FCF_6 = terminal_cash x (1 + g_T) - terminal_wc x g_T, so the terminal
    # growth a price implies has a closed form (backtest.implied_terminal_growth).
    terminal_cash: float = 0.0   # NOPAT_5 x (1 - reinvestment rate) - s* x revenue_5
    terminal_wc: float = 0.0     # w x revenue_5
    # What the terminal value is multiplied by to bring it to today:
    # 1 / (1 + r)^5, or (1 + r)^0.5 / (1 + r)^5 with the mid-year switch.
    terminal_discount: float = 0.0
    mid_year: bool = False
    # The RONIC rule (issue 173): the year after the last forecast year.
    ronic_rule: bool = False
    ronic: float | None = None           # the RONIC used (None under the old rule)
    terminal_revenue: float = 0.0        # revenue_N x (1 + g_N)
    terminal_nopat: float = 0.0          # terminal revenue x margin_N x (1 - tax rate)
    terminal_reinvestment: float = 0.0   # terminal NOPAT x g_T / RONIC
    terminal_sbc: float = 0.0            # s* x terminal revenue
    terminal_fcf: float = 0.0            # the first terminal year's free cash flow, both rules

    @property
    def terminal_share(self) -> float:
        """Share of enterprise value that comes from after the forecast years."""
        return self.pv_terminal / self.enterprise_value if self.enterprise_value else float("nan")

    @property
    def last_year(self) -> int:
        """The last forecast year: 5, or 10 with the fade."""
        return self.years[-1].t

    @property
    def terminal_base(self) -> float:
        """P in FCF_N+1 = P + Q x g_T: the terminal cash flow at no growth."""
        if self.ronic_rule:
            return self.terminal_nopat - self.terminal_sbc
        return self.terminal_cash

    @property
    def terminal_slope(self) -> float:
        """Q in FCF_N+1 = P + Q x g_T: what each point of terminal growth adds."""
        if self.ronic_rule:
            return -self.terminal_nopat / self.ronic
        return self.terminal_cash - self.terminal_wc

    def growth_for(self, tv: float) -> float | None:
        """The terminal growth at which this result's terminal cash flow gives a
        terminal value of `tv` at its discount rate, the forecast years held
        (closed form; growth_for_terminal)."""
        if not self.ronic_rule:
            return growth_for_terminal_value(tv, self.discount_rate, self.terminal_cash,
                                             self.terminal_wc)
        return growth_for_terminal(tv, self.discount_rate, self.terminal_base, self.terminal_slope)


def dcf(base: Base, a: Assumptions, discount_rate: float | None = None,
        terminal_growth: float | None = None, fade_growth: float | None = None) -> DCFResult:
    """Value the company on these assumptions. discount_rate and terminal_growth
    override the WACC and terminal growth in `a` (the sensitivity grid uses that);
    fade_growth, when given, is the growth the fade runs to instead of the
    terminal growth (the exit-multiple value keeps the slider's fade)."""
    r = a.discount_rate if discount_rate is None else discount_rate
    g_t = a.terminal_growth if terminal_growth is None else terminal_growth
    if r <= g_t:
        raise ValueError(f"discount rate {r:.2%} must be above terminal growth {g_t:.2%}")
    g_end = g_t if fade_growth is None else fade_growth
    years, revenue = [], base.revenue
    shift = 0.5 if a.mid_year else 0.0
    g0, m0, m_end = a.revenue_growth, a.operating_margin, a.end_margin
    last = YEARS + (FADE_YEARS if a.fade else 0)
    for t in range(1, last + 1):
        if t <= YEARS:
            g, m = g0, m0
        else:
            k = t - YEARS
            g = g0 + (g_end - g0) * k / FADE_YEARS
            m = m0 + (m_end - m0) * k / FADE_YEARS
        prev, revenue = revenue, revenue * (1 + g)
        nopat = revenue * m * (1 - a.tax_rate)
        capital = nopat * a.reinvestment_rate
        wc = a.working_capital_rate * (revenue - prev)
        sbc = a.sbc_share * revenue
        fcf = nopat - capital - wc - sbc
        df = 1 / (1 + r) ** (t - shift)
        years.append(Year(t, revenue, nopat, capital + wc, fcf, df, fcf * df, capital, wc, sbc, g, m))
    pv_fcf = sum(y.pv for y in years)
    end = years[-1]
    cash5 = end.nopat * (1 - a.reinvestment_rate) - a.sbc_share * end.revenue
    wc5 = a.working_capital_rate * end.revenue
    ronic = rev_next = nopat_next = reinvest = sbc_next = 0.0
    if a.ronic_rule:
        ronic = a.return_on_new_capital(r)
        if ronic <= 0:
            raise ValueError(f"the return on new capital {ronic:.2%} must be above zero")
        rev_next = end.revenue * (1 + end.growth)
        nopat_next = rev_next * end.margin * (1 - a.tax_rate)
        reinvest = nopat_next * g_t / ronic
        sbc_next = a.sbc_share * rev_next
        fcf_next = nopat_next * (1 - g_t / ronic) - sbc_next
    else:
        fcf_next = cash5 * (1 + g_t) - wc5 * g_t
    tv = fcf_next / (r - g_t)
    tv_df = 1 / (1 + r) ** (last - shift)
    pv_tv = tv * tv_df
    ev = pv_fcf + pv_tv
    equity = ev - base.net_claims
    return DCFResult(years, r, g_t, pv_fcf, tv, pv_tv, ev, equity, equity / base.shares, cash5, wc5,
                     tv_df, a.mid_year, a.ronic_rule, ronic if a.ronic_rule else None, rev_next,
                     nopat_next, reinvest, sbc_next, fcf_next)


@dataclass(frozen=True)
class Grid:
    rates: list[float]
    growths: list[float]
    values: list[list[float | None]]   # values[i][j]: rates[i], growths[j]; None when r <= g

    @property
    def centre(self) -> float | None:
        return self.values[len(self.rates) // 2][len(self.growths) // 2]


def sensitivity(base: Base, a: Assumptions, rate_steps=RATE_STEPS,
                growth_steps=GROWTH_STEPS) -> Grid:
    """Value per share for each WACC (rows) and terminal growth (columns)
    around the base case. A cell where the WACC does not exceed growth is None."""
    rates = [a.discount_rate + s for s in rate_steps]
    growths = [a.terminal_growth + s for s in growth_steps]
    values = [[dcf(base, a, r, g).per_share if r > g else None for g in growths] for r in rates]
    return Grid(rates, growths, values)


# ---------------------------------------------------------------- terminal value cross-check
#
# The perpetuity growth (Gordon) terminal value is most of every DCF here, so
# it is checked against what comparable companies trade at. EBIT and EBITDA
# of year 5 follow the DCF's own assumptions:
#
#     EBIT_5          = revenue_5 x operating margin
#     EBITDA_5        = EBIT_5 + d x revenue_5
#
# where d is depreciation and amortisation / revenue over the last three
# fiscal years (the projection's rule 1; 'not meaningful' when depreciation
# is not tagged). The multiples the Gordon value implies at the end of year 5:
#
#     implied EV/EBITDA = terminal value / EBITDA_5
#     implied EV/EBIT   = terminal value / EBIT_5
#
# The other way round, an exit multiple M (by default the median EV/EBITDA of
# the five nearest peers, multiples.exit_multiple) gives a terminal value of
# M x EBITDA_5, and the terminal growth that value implies is found from
# TV = FCF_6 / (r - g) with FCF_6 = C x (1 + g) - W x g (C the year-5 cash
# before working capital, W the year-5 working capital, as in dcf above):
#
#     TV x (r - g) = C + (C - W) x g   so   g = (TV x r - C) / (TV + C - W)
#
# Under the RONIC rule FCF_6 = P + Q x g with P = NOPAT_6 - s* x revenue_6
# and Q = -NOPAT_6 / RONIC (neither depends on g), so in the same way
#
#     TV x (r - g) = P + Q x g          so   g = (TV x r - P) / (TV + Q)
#
# With RONIC = r and no stock pay line, TV + Q = (TV x r - P) / r, so the
# only solution is g = r: when new capital earns its cost, no terminal growth
# moves the terminal value, and there is no implied growth (None).
#
# Fed back into dcf() as the terminal growth, that g gives the exit-multiple
# terminal value again, to the cent. With the fade on, the terminal value
# sits at the end of year 10 and EBIT and EBITDA are year 10's; the implied
# growth is then the perpetuity's after year 10 with years 6-10 held as the
# sliders fade them. The exit-multiple terminal value is
# discounted by the DCF's own terminal factor (with the mid-year switch,
# (1 + r)^0.5 / (1 + r)^5 as for the Gordon value), so the two methods differ
# only in the terminal value. EXIT_BAND is the gap beyond which the card says
# the two disagree.

EXIT_BAND = 0.20                 # |exit-multiple TV / Gordon TV - 1| above this: they disagree
# Grid columns: the exit multiple x (1 + step), so a column never turns negative.
EXIT_STEPS = (-0.20, -0.10, 0.0, 0.10, 0.20)
NOT_MEANINGFUL = "not meaningful"


def growth_for_terminal_value(tv: float, r: float, cash: float, wc: float) -> float | None:
    """The terminal growth g with (cash x (1 + g) - wc x g) / (r - g) = tv, in
    closed form; None when no g below r gives it (tv not positive, year-5
    cash not positive, or the solved g at or above r)."""
    if tv <= 0 or cash <= 0 or tv + cash - wc <= 0:
        return None
    g = (tv * r - cash) / (tv + cash - wc)
    if g >= r or cash * (1 + g) - wc * g <= 0:
        return None
    return g


def growth_for_terminal(tv: float, r: float, p: float, q: float) -> float | None:
    """The terminal growth g with (p + q x g) / (r - g) = tv, in closed form:
    g = (tv x r - p) / (tv + q); None when no g below r gives it (tv or p not
    positive, tv + q not positive, the solved g at or above r, or a terminal
    cash flow at or below zero). With RONIC = r the solution is g = r, so None."""
    if tv <= 0 or p <= 0 or tv + q <= 0:
        return None
    g = (tv * r - p) / (tv + q)
    # The RONIC = r case solves to g = r up to rounding.
    if g >= r - 1e-12 or p + q * g <= 0:
        return None
    return g


def da_share_default(rows: list[dict]) -> Default:
    """Depreciation and amortisation / revenue over the last three fiscal
    years that tag both (projection.depreciation_rule); None and why when
    none does."""
    if not rows:
        return Default(None, "no fiscal year in the stored data")
    fy = rows[-1]["fiscal_year"]
    recent = [r for r in rows if r["fiscal_year"] > fy - HISTORY_YEARS]
    used = [r for r in recent if r.get("depreciation") is not None and r.get("revenue")]
    if not used:
        return Default(None, "depreciation and amortisation is not tagged in "
                             f"{_span([r['fiscal_year'] for r in recent])}, so there is no EBITDA")
    d, rev = sum(r["depreciation"] for r in used), sum(r["revenue"] for r in used)
    return Default(d / rev, f"depreciation and amortisation {_m(d)} / revenue {_m(rev)}, "
                            f"{_span([r['fiscal_year'] for r in used])}")


@dataclass(frozen=True)
class ExitValue:
    """The DCF with the terminal value at an exit multiple of EBITDA_5."""
    multiple: float
    terminal_value: float            # multiple x EBITDA_5, at the end of year 5
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    per_share: float
    growth: float | None             # the terminal growth this terminal value implies

    @property
    def terminal_share(self) -> float:
        return self.pv_terminal / self.enterprise_value if self.enterprise_value else float("nan")


def year5_ebit(r: DCFResult, a: Assumptions) -> float:
    """EBIT of the last forecast year (year 5, or year 10 with the fade)."""
    return r.years[-1].revenue * r.years[-1].margin


def year5_ebitda(r: DCFResult, a: Assumptions, da_share: float) -> float:
    return year5_ebit(r, a) + da_share * r.years[-1].revenue


def exit_value(base: Base, a: Assumptions, da_share: float, multiple: float,
               discount_rate: float | None = None) -> ExitValue:
    """The DCF's years 1-5 plus an exit-multiple terminal value. The cash
    flows do not depend on the rate, so a grid row only rediscounts them."""
    rate = a.discount_rate if discount_rate is None else discount_rate
    # The years 1-5, the year-5 cash and the terminal discount factor are the
    # DCF's own; the growth passed here only keeps dcf() from refusing a grid
    # rate at or below the slider's terminal growth, and its terminal value
    # is not used.
    r = dcf(base, a, rate, min(a.terminal_growth, rate - 0.01), fade_growth=a.terminal_growth)
    revenue5 = r.years[-1].revenue
    tv = multiple * (revenue5 * r.years[-1].margin + da_share * revenue5)
    pv_tv = tv * r.terminal_discount
    ev = r.pv_fcf + pv_tv
    equity = ev - base.net_claims
    # The growth uses the slider's terminal cash flow (its RONIC and growth
    # path), at this rate.
    g = r.growth_for(tv)
    return ExitValue(multiple, tv, pv_tv, ev, equity, equity / base.shares, g)


@dataclass(frozen=True)
class ExitGrid:
    rates: list[float]
    multiples: list[float]
    values: list[list[float]]        # values[i][j]: rates[i], multiples[j]

    @property
    def centre(self) -> float:
        return self.values[len(self.rates) // 2][len(self.multiples) // 2]


def exit_sensitivity(base: Base, a: Assumptions, da_share: float, multiple: float,
                     rate_steps=RATE_STEPS, exit_steps=EXIT_STEPS) -> ExitGrid:
    """Value per share for each WACC (rows) and exit multiple (columns)."""
    rates = [a.discount_rate + s for s in rate_steps]
    mults = [multiple * (1 + s) for s in exit_steps]
    return ExitGrid(rates, mults, [[exit_value(base, a, da_share, m, r).per_share for m in mults]
                                   for r in rates])


@dataclass(frozen=True)
class TerminalCheck:
    """The perpetuity growth terminal value beside an exit multiple. A
    multiple or value that cannot be computed is None with its reason
    ('not meaningful: ...')."""
    gordon: DCFResult
    ebit5: float
    ebitda5: float | None
    da_share: Default
    implied_ev_ebitda: float | None
    implied_ev_ebitda_reason: str
    implied_ev_ebit: float | None
    implied_ev_ebit_reason: str
    exit_multiple: float | None      # the multiple the exit column uses
    exit_reason: str                 # why there is no exit column, or where the multiple is from
    exit: ExitValue | None
    grid: ExitGrid | None
    band: float = EXIT_BAND

    @property
    def gap(self) -> float | None:
        """Exit-multiple terminal value / Gordon terminal value - 1."""
        if self.exit is None or self.gordon.terminal_value <= 0:
            return None
        return self.exit.terminal_value / self.gordon.terminal_value - 1

    @property
    def differs(self) -> bool:
        return self.gap is not None and abs(self.gap) > self.band

    def sentence(self) -> str:
        """What the comparison says, in one or two sentences."""
        g = self.gordon
        if self.implied_ev_ebitda is not None:
            head = (f"Terminal growth of {_pct2(g.terminal_growth)} at a WACC of "
                    f"{_pct2(g.discount_rate)} values the business at the end of year "
                    f"{g.last_year} at "
                    f"{self.implied_ev_ebitda:.1f}x that year's EBITDA")
        else:
            head = (f"No EV/EBITDA is implied ({self.implied_ev_ebitda_reason})")
        if self.exit is None:
            return head + f"; there is no exit-multiple value to compare ({self.exit_reason})."
        e = self.exit
        flat = g.ronic_rule and abs(g.ronic - g.discount_rate) <= 1e-12
        growth = (f"which implies terminal growth of {_pct2(e.growth)}" if e.growth is not None
                  else "which no terminal growth gives: with RONIC at the WACC, growth does not "
                       "move the terminal value" if flat
                  else "which no terminal growth below the WACC gives")
        text = (f"{head}; the peers' median of {e.multiple:.1f}x gives a terminal value "
                f"{_pct(abs(self.gap))} {'above' if self.gap >= 0 else 'below'} it, {growth}.")
        if self.differs:
            text += (f" The two differ by more than {_pct(self.band)}: either the terminal "
                     "growth or the peers' multiple is out of line with the other years' "
                     "assumptions; check which before relying on the value.")
        else:
            text += f" The two agree within {_pct(self.band)}."
        return text


def terminal_check(base: Base, a: Assumptions, da_share: Default, peer_multiple: float | None,
                   peer_reason: str = "") -> TerminalCheck:
    """Both terminal methods on the same assumptions. peer_multiple is the
    peers' median EV/EBITDA (None: peer_reason says why)."""
    r = dcf(base, a)
    ebit5 = year5_ebit(r, a)
    ebitda5 = None if da_share.value is None else year5_ebitda(r, a, da_share.value)
    if ebitda5 is None:
        im_ebitda, why_ebitda = None, f"{NOT_MEANINGFUL}: {da_share.how}"
    elif ebitda5 <= 0:
        im_ebitda, why_ebitda = None, (f"{NOT_MEANINGFUL}: year-5 EBITDA is {_m(ebitda5)}, not "
                                       "positive, so a multiple of it is not a value")
    elif r.terminal_value <= 0:
        im_ebitda, why_ebitda = None, f"{NOT_MEANINGFUL}: the terminal value is not positive"
    else:
        im_ebitda, why_ebitda = r.terminal_value / ebitda5, ""
    if ebit5 <= 0:
        im_ebit, why_ebit = None, (f"{NOT_MEANINGFUL}: year-5 EBIT is {_m(ebit5)}, not positive, "
                                   "so a multiple of it is not a value")
    elif r.terminal_value <= 0:
        im_ebit, why_ebit = None, f"{NOT_MEANINGFUL}: the terminal value is not positive"
    else:
        im_ebit, why_ebit = r.terminal_value / ebit5, ""
    ex = grid = None
    if ebitda5 is None or ebitda5 <= 0:
        reason = why_ebitda
    elif peer_multiple is None:
        reason = peer_reason or f"{NOT_MEANINGFUL}: no peer EV/EBITDA"
    elif peer_multiple <= 0:
        reason = (f"{NOT_MEANINGFUL}: the peers' EV/EBITDA is {peer_multiple:.1f}x, not positive, "
                  "so it values the business below nothing")
    else:
        reason = peer_reason
        ex = exit_value(base, a, da_share.value, peer_multiple)
        grid = exit_sensitivity(base, a, da_share.value, peer_multiple)
    return TerminalCheck(r, ebit5, ebitda5, da_share, im_ebitda, why_ebitda, im_ebit, why_ebit,
                         peer_multiple, reason, ex, grid)


# ---------------------------------------------------------------- scenarios from the company's own history
#
# Bear, base and bull take revenue growth and operating margin from the
# company's own filed years: the 25th, 50th and 75th percentile of its yearly
# revenue growth (revenue / last year's revenue - 1, for each pair of
# consecutive stored fiscal years) and of its yearly operating margin
# (operating income / revenue), each over every stored year that has the
# lines. Every other assumption stays at the slider. A percentile is the
# straight-line one of a spreadsheet's PERCENTILE.INC: sort the n values,
# go to position (n - 1) x p counted from 0, and interpolate between the two
# values either side. Fewer than SCENARIO_MIN_YEARS values of either and the
# scenarios are not available: a quartile of three numbers says little.

SCENARIOS = (("Bear", 0.25), ("Base", 0.50), ("Bull", 0.75))
SCENARIO_MIN_YEARS = 5


def percentile(values: list[float], p: float) -> float:
    """Straight-line percentile, as PERCENTILE.INC and numpy's default."""
    xs = sorted(values)
    pos = (len(xs) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


@dataclass(frozen=True)
class History:
    """Yearly revenue growth and operating margin from the stored fiscal
    years, as (fiscal year, value), oldest first."""
    growth: list[tuple[int, float]]
    margin: list[tuple[int, float]]


def filed_history(rows: list[dict]) -> History:
    """Growth for each fiscal year whose year before is stored, both with a
    positive revenue; margin for each fiscal year with operating income and a
    positive revenue. Nothing is filled in."""
    by_year = {r["fiscal_year"]: r for r in rows}
    growth, margin = [], []
    for fy in sorted(by_year):
        r, prev = by_year[fy], by_year.get(fy - 1)
        rev = r.get("revenue")
        if rev and rev > 0 and prev and prev.get("revenue") and prev["revenue"] > 0:
            growth.append((fy, rev / prev["revenue"] - 1))
        if rev and rev > 0 and r.get("operating_income") is not None:
            margin.append((fy, r["operating_income"] / rev))
    return History(growth, margin)


@dataclass(frozen=True)
class Scenario:
    name: str
    percentile: float
    revenue_growth: float
    operating_margin: float
    per_share: float | None          # None when the WACC does not exceed terminal growth
    gap: float | None                # value / close - 1; None without a close or a value


@dataclass(frozen=True)
class Scenarios:
    available: bool
    reason: str                      # the rule and sample, or why not available
    growth_years: list[int]
    margin_years: list[int]
    rows: list[Scenario]


def scenarios(history: History | None, base: Base, a: Assumptions,
              price: float | None = None) -> Scenarios:
    """Bear, base and bull DCFs: growth and margin at the 25th, 50th and 75th
    percentile of the company's own years, everything else at `a`."""
    h = history or History([], [])
    gy, my = [y for y, _ in h.growth], [y for y, _ in h.margin]
    if len(h.growth) < SCENARIO_MIN_YEARS or len(h.margin) < SCENARIO_MIN_YEARS:
        return Scenarios(False, f"not available: {len(h.growth)} yearly growth rates and "
                                f"{len(h.margin)} operating margins are stored, at least "
                                f"{SCENARIO_MIN_YEARS} of each are needed", gy, my, [])
    rows = []
    for name, p in SCENARIOS:
        g = percentile([v for _, v in h.growth], p)
        m = percentile([v for _, v in h.margin], p)
        s = replace(a, revenue_growth=g, operating_margin=m)
        v = dcf(base, s).per_share if s.discount_rate > s.terminal_growth else None
        gap = v / price - 1 if v is not None and price else None
        rows.append(Scenario(name, p, g, m, v, gap))
    how = (f"25th, 50th and 75th percentile of {len(h.growth)} yearly revenue growth rates "
           f"({_span(gy)}) and {len(h.margin)} operating margins ({_span(my)}); the other "
           "assumptions at the sliders")
    return Scenarios(True, how, gy, my, rows)


# ---------------------------------------------------------------- reverse DCF: what the price already expects
#
# The DCF turns assumptions into a value; the reverse DCF turns the close into
# an assumption. Holding every other assumption at the slider, it finds the
# five-year revenue growth at which the DCF value per share equals the latest
# close, and separately the operating margin at which it does (growth back at
# the slider). Analysts read a price this way: "to be worth $X the company has
# to grow 9% a year for five years; it grew 5% a year over the last three".
#
# The search is a bracketed bisection over a stated range, wider than the
# sliders because a price often asks for more than a slider allows: revenue
# growth from -50% to +100% a year, operating margin from -100% to +100% (a
# margin above all of revenue is impossible, so a price out of reach there
# cannot be met by margin alone). The range is walked in 1-point steps to find the first step across which value - close
# changes sign (the value rises or falls through the close); bisection then
# halves that bracket until it is narrower than REVERSE_TOLERANCE. Each halving
# keeps the half whose ends still straddle the close, so the answer is always
# inside a bracket that holds a solution. If value - close has the same sign
# at every step the price is out of reach inside the range: 'no solution in
# range', with the value at both ends so the reader sees which way it misses.
# The value is a straight line in the margin and, for a business with positive
# cash flow, rises with growth, so in practice there is one crossing at most;
# where there is more than one (cash-burning or working-capital-heavy cases)
# the lowest is shown and the count is given.

REVERSE_TOLERANCE = 1e-10      # bisection stops when the bracket is narrower than this (a fraction)
# (low, high, scan step) searched for each assumption, as fractions.
REVERSE_RANGES = {"revenue_growth": (-0.50, 1.00, 0.01), "operating_margin": (-1.00, 1.00, 0.01)}


@dataclass(frozen=True)
class Implied:
    """The value of one assumption at which the DCF value per share equals
    the close, with the others held."""
    key: str
    value: float | None              # None: no solution in range, or not computed
    low: float                       # the range searched (REVERSE_RANGES)
    high: float
    value_at_low: float | None       # DCF value per share at each end
    value_at_high: float | None
    crossings: int = 0               # slider steps across which the value passes the close
    steps: int = 0                   # bisection halvings
    reason: str = ""                 # why there is no value

    @property
    def solved(self) -> bool:
        return self.value is not None


def solve_implied(base: Base, a: Assumptions, key: str, price: float,
                  low: float | None = None, high: float | None = None,
                  tol: float = REVERSE_TOLERANCE) -> Implied:
    """The `key` assumption (revenue_growth or operating_margin) at which the
    DCF value per share equals `price`, everything else at `a`; searched over
    [low, high], REVERSE_RANGES by default."""
    r_lo, r_hi, step = REVERSE_RANGES[key]
    lo = r_lo if low is None else low
    hi = r_hi if high is None else high
    if a.discount_rate <= a.terminal_growth:
        return Implied(key, None, lo, hi, None, None,
                       reason=f"the WACC {a.discount_rate:.2%} is not above terminal growth "
                              f"{a.terminal_growth:.2%}")

    def gap(x: float) -> float:
        return dcf(base, replace(a, **{key: x})).per_share - price

    n = max(1, round((hi - lo) / step))
    xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
    gs = [gap(x) for x in xs]
    v_lo, v_hi = gs[0] + price, gs[-1] + price
    brackets = [(xs[i], xs[i + 1], gs[i], gs[i + 1]) for i in range(n)
                if gs[i] == 0 or (gs[i] < 0) != (gs[i + 1] < 0)]
    if gs[-1] == 0:
        brackets.append((xs[-1], xs[-1], 0.0, 0.0))
    if not brackets:
        where = "below" if gs[0] < 0 else "above"
        return Implied(key, None, lo, hi, v_lo, v_hi,
                       reason=f"no solution in range: from {_pct(lo)} to {_pct(hi)} the value "
                              f"runs from {_dollars(v_lo)} to {_dollars(v_hi)} a share, always {where} "
                              f"the close of {_dollars(price)}")
    a_x, b_x, a_g, _ = brackets[0]
    steps = 0
    if a_g == 0:
        b_x = a_x
    while b_x - a_x > tol:
        mid = (a_x + b_x) / 2
        m_g = gap(mid)
        steps += 1
        if m_g == 0:
            a_x = b_x = mid
        elif (m_g < 0) == (a_g < 0):
            a_x, a_g = mid, m_g
        else:
            b_x = mid
    return Implied(key, (a_x + b_x) / 2, lo, hi, v_lo, v_hi, len(brackets), steps)


@dataclass(frozen=True)
class Record:
    """The company's own three-year record the implied values are read
    against: revenue growth per year (compound) and operating margin (total
    operating income / total revenue), each with its span or why missing."""
    growth: float | None
    growth_how: str
    margin: float | None
    margin_how: str


def three_year_record(rows: list[dict]) -> Record:
    """From fiscal-year rows (oldest first, with revenue_cagr_3y): the
    compound revenue growth of the last three fiscal years and the operating
    margin over them, unclipped (the slider defaults keep them within range)."""
    if not rows:
        return Record(None, "no fiscal year is stored", None, "no fiscal year is stored")
    last = rows[-1]
    fy = last["fiscal_year"]
    g = last.get("revenue_cagr_3y")
    g_how = (f"revenue growth per year over FY{fy - 3}-FY{fy}" if g is not None else
             f"not available: revenue for FY{fy - 3} or FY{fy} is not stored")
    recent = [r for r in rows if r["fiscal_year"] > fy - HISTORY_YEARS
              and r.get("operating_income") is not None and r.get("revenue")]
    if len(recent) == HISTORY_YEARS:
        m = sum(r["operating_income"] for r in recent) / sum(r["revenue"] for r in recent)
        m_how = f"operating income / revenue over FY{fy - HISTORY_YEARS + 1}-FY{fy}"
    else:
        m, m_how = None, (f"not available: {len(recent)} of FY{fy - HISTORY_YEARS + 1}-FY{fy} "
                          "have both operating income and revenue")
    return Record(g, g_how, m, m_how)


@dataclass(frozen=True)
class ReverseDCF:
    price: float | None
    growth: Implied | None           # None without a close
    margin: Implied | None
    record: Record
    reason: str = ""                 # why nothing was solved

    def growth_sentence(self) -> str:
        if self.growth is None:
            return self.reason
        if not self.growth.solved:
            head = f"Revenue growth: {self.growth.reason}"
        else:
            head = f"The price implies {_pct(self.growth.value)} revenue growth a year for five years"
        if self.record.growth is None:
            return f"{head}; the company's three-year growth is {self.record.growth_how}."
        return (f"{head}; the company grew {_pct(self.record.growth)} a year over three years "
                f"({self.record.growth_how.removeprefix('revenue growth per year over ')}).")

    def margin_sentence(self) -> str:
        if self.margin is None:
            return self.reason
        if not self.margin.solved:
            head = f"Operating margin: {self.margin.reason}"
        else:
            head = f"The price implies a {_pct(self.margin.value)} operating margin"
        if self.record.margin is None:
            return f"{head}; the company's three-year margin is {self.record.margin_how}."
        return (f"{head}; the company earned {_pct(self.record.margin)} over three years "
                f"({self.record.margin_how.removeprefix('operating income / revenue over ')}).")


def reverse_dcf(base: Base, a: Assumptions, price: float | None,
                record: Record | None = None) -> ReverseDCF:
    """Implied revenue growth (margin at `a`) and implied operating margin
    (growth at `a`) for the close, beside the company's own record."""
    record = record or Record(None, "not available", None, "not available")
    if price is None:
        return ReverseDCF(None, None, None, record,
                          "Not available: no stored close, so there is no price to read back.")
    if price <= 0:
        return ReverseDCF(price, None, None, record, "Not available: the close is not positive.")
    return ReverseDCF(price, solve_implied(base, a, "revenue_growth", price),
                      solve_implied(base, a, "operating_margin", price), record)


# ---------------------------------------------------------------- tornado: one assumption at a time
#
# Each assumption moves by a stated step either side of its slider value
# (kept within the slider's range) while the other ten stay at the sliders.
# The steps are round amounts of a size an analyst would argue about; they
# are not equally likely moves, so a long bar means "this input is worth
# getting right", not "this input is the most uncertain".

TORNADO_STEPS = {
    "revenue_growth": 0.02,         # +-2 points
    "operating_margin": 0.02,       # +-2 points
    "tax_rate": 0.02,               # +-2 points
    "reinvestment_rate": 0.05,      # +-5 points
    "working_capital_rate": 0.02,   # +-2 points
    "beta": 0.20,                   # +-0.2
    "equity_risk_premium": 0.01,    # +-1 point
    "cost_of_debt": 0.01,           # +-1 point
    "debt_weight": 0.05,            # +-5 points
    "terminal_growth": 0.005,       # +-0.5 point
    "sbc_rate": 0.01,               # +-1 point
    "ronic": 0.02,                  # +-2 points
    "terminal_margin": 0.02,        # +-2 points
}


@dataclass(frozen=True)
class Bar:
    key: str
    label: str
    low_input: float
    high_input: float
    low_value: float | None          # value per share with the input at low_input
    high_value: float | None
    reason: str = ""                 # why a value is missing

    @property
    def swing(self) -> float | None:
        if self.low_value is None or self.high_value is None:
            return None
        return abs(self.high_value - self.low_value)


@dataclass(frozen=True)
class Tornado:
    base_value: float
    bars: list[Bar]                  # largest swing first; bars missing a value last


def sbc_unused_reason(a: Assumptions) -> str:
    """Why the stock pay share does not change the value on these assumptions."""
    if a.count_sbc:
        return ("stock pay is already counted once inside the operating margin (GAAP operating "
                "income is after the expense), so no separate line is subtracted")
    return ("the switch is off and reported free cash flow, which the reinvestment rate comes "
            "from, already adds stock pay back")


def _slider_value(a: Assumptions, key: str) -> float:
    """The assumption's value, with RONIC and the terminal margin resolved
    when a bare Assumptions leaves them to follow the WACC and the margin."""
    if key == "ronic":
        return a.return_on_new_capital()
    if key == "terminal_margin":
        return a.end_margin
    return getattr(a, key)


def tornado(base: Base, a: Assumptions, steps: dict[str, float] | None = None) -> Tornado:
    """One-at-a-time sensitivity of value per share to each of the thirteen
    assumptions, sorted by the size of the swing. Where the stock pay share
    does not change the value (Assumptions.uses_sbc_rate), or RONIC or the
    terminal margin has its switch off, the bar has no swing, and says why."""
    steps = steps or TORNADO_STEPS
    base_value = dcf(base, a).per_share
    bars = []
    for s in SPECS:
        x = _slider_value(a, s.key)
        lo, hi = _clip(x - steps[s.key], s), _clip(x + steps[s.key], s)
        vals, why = [], []
        for v, end in ((lo, "low"), (hi, "high")):
            moved = replace(a, **{s.key: v})
            if moved.discount_rate > moved.terminal_growth:
                vals.append(dcf(base, moved).per_share)
            else:
                vals.append(None)
                why.append(f"at the {end} end the WACC {moved.discount_rate:.2%} is not above "
                           f"terminal growth {moved.terminal_growth:.2%}")
        if s.key == "sbc_rate" and not a.uses_sbc_rate:
            why.append(sbc_unused_reason(a))
        if s.key == "cost_of_debt" and a.uses_synthetic_debt:
            why.append("the WACC uses the synthetic cost of debt (switch on), so the slider "
                       "does not change the value")
        if s.key == "ronic" and not a.uses_ronic:
            why.append("the RONIC switch is off: the terminal value keeps the year-5 "
                       "reinvestment rate, so RONIC does not change the value")
        if s.key == "terminal_margin" and not a.uses_terminal_margin:
            why.append("the fade switch is off: there are no years 6 to 10 for the margin to "
                       "fade over, so the terminal margin does not change the value")
        bars.append(Bar(s.key, s.label, lo, hi, vals[0], vals[1], "; ".join(why)))
    bars.sort(key=lambda b: (b.swing is None, -(b.swing or 0.0)))
    return Tornado(base_value, bars)


# ---------------------------------------------------------------- Monte Carlo: the assumptions moving together
#
# The grid, the tornado and the scenarios move one or two assumptions at a
# time. simulate() moves five at once and reads the value as a distribution:
#
#   1. Each of revenue growth, operating margin, reinvestment rate, WACC and
#      terminal growth gets a triangular distribution: lowest value, most
#      likely value (the mode) and highest value. The mode is always the
#      slider (the WACC: the WACC the sliders give). The low and high are
#      the ranges the card already shows (simulation_ranges):
#        growth, margin    the bear and bull scenarios (25th and 75th
#                          percentile of the company's own years), widened
#                          to take in the slider when it lies outside them;
#                          the tornado's +-2 points when the scenarios are
#                          not available (fewer than 5 filed years)
#        reinvestment      the tornado's +-5 points, kept within the slider
#        WACC, terminal    the sensitivity grid's edges, +-1 point each
#        growth
#      The triangle is the simplest distribution with a stated low, mode and
#      high: its mean is (low + mode + high) / 3 and its variance
#      (low^2 + mode^2 + high^2 - low x mode - low x high - mode x high) / 18.
#   2. Growth and margin are drawn together with a rank correlation of
#      SIM_RANK_CORRELATION (+0.5): years of faster growth tend to be years of
#      wider margins, as fixed costs are spread over more sales. A Gaussian
#      copula does it: two standard normals z1 and z2 are mixed into
#      z2' = rho x z1 + sqrt(1 - rho^2) x z2 with rho = 2 sin(pi x r_s / 6),
#      the normal correlation whose rank (Spearman) correlation is r_s; each
#      is turned into a probability u = N(z) and the probability into a draw
#      by the triangle's inverse distribution function
#          x = low + sqrt(u (high - low)(mode - low))       when u < (mode - low) / (high - low)
#          x = high - sqrt((1 - u)(high - low)(high - mode)) otherwise.
#      Ranks survive every step, so the draws' rank correlation is r_s
#      whatever the triangles' shapes. The other three are independent.
#   3. A run whose terminal growth is not below its WACC has no value (the
#      perpetuity would be infinite). It is drawn again, all five inputs,
#      until it is valid, and the redraws are counted and printed.
#   4. Each run is the card's DCF (dcf(), with the WACC and terminal growth
#      overridden) with the other assumptions at the sliders; the runs are
#      computed as arrays in the same order of operations, so a run with the
#      slider's inputs equals the card's value exactly.
#   5. SIM_RUNS (10,000) runs from a generator seeded with SIM_SEED, so the
#      same sliders always give the same distribution. The standard error of
#      the mean is the runs' standard deviation / sqrt(10,000), 1% of it.
#
# The contribution of each input is the rank correlation (Spearman) of its
# draws with the values: +1 if the value always rises with it, 0 if it says
# nothing. Correlated inputs share credit (growth also carries some of
# margin's), so the bars are read as "how closely the value follows this
# input", not as shares that add up.

SIM_RUNS = 10_000
SIM_SEED = 163
SIM_RANK_CORRELATION = 0.5       # Spearman rank correlation of revenue growth and operating margin
SIM_PERCENTILES = (0.10, 0.50, 0.90)
SIM_BINS = 40                    # histogram bins between the 1st and 99th percentile
SIM_TRIM = 0.01                  # share of runs at each end left off the histogram (never off the figures)
SIM_LABELS = {"revenue_growth": "Revenue growth per year", "operating_margin": "Operating margin",
              "reinvestment_rate": "Reinvestment rate", "wacc": "WACC",
              "terminal_growth": "Terminal growth"}
SIM_KEYS = tuple(SIM_LABELS)


@dataclass(frozen=True)
class SimRange:
    """One input's triangular distribution: lowest, most likely and highest value."""
    key: str
    label: str
    low: float
    mode: float
    high: float
    source: str

    @property
    def width(self) -> float:
        return self.high - self.low

    @property
    def mean(self) -> float:
        return (self.low + self.mode + self.high) / 3

    @property
    def variance(self) -> float:
        a, c, b = self.low, self.mode, self.high
        return (a * a + b * b + c * c - a * b - a * c - b * c) / 18


def triangular_inverse(u, low: float, mode: float, high: float):
    """The triangular distribution's inverse CDF at probabilities u (an
    array); exactly `mode` everywhere when the range has no width."""
    import numpy as np
    u = np.asarray(u, dtype=float)
    if high == low:
        return np.full(u.shape, float(mode))
    split = (mode - low) / (high - low)
    left = low + np.sqrt(u * (high - low) * (mode - low))
    right = high - np.sqrt((1 - u) * (high - low) * (high - mode))
    return np.where(u < split, left, right)


def copula_correlation(rank_corr: float) -> float:
    """The normal correlation whose Spearman rank correlation is rank_corr."""
    return 2 * math.sin(math.pi * rank_corr / 6)


def rank_correlation(x, y) -> float | None:
    """Spearman's rank correlation (average ranks for ties); None when
    either series is constant."""
    import numpy as np
    from scipy.stats import rankdata
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if np.all(x == x[0]) or np.all(y == y[0]):
        return None
    return float(np.corrcoef(rankdata(x), rankdata(y))[0, 1])


def simulation_ranges(base: Base, a: Assumptions, history: History | None) -> tuple[SimRange, ...]:
    """The five triangles at these sliders (see the rules above)."""
    s = scenarios(history, base, a)
    out = []
    for key in ("revenue_growth", "operating_margin"):
        x = getattr(a, key)
        if s.available:
            bear, bull = getattr(s.rows[0], key), getattr(s.rows[-1], key)
            n = len(s.growth_years) if key == "revenue_growth" else len(s.margin_years)
            years = s.growth_years if key == "revenue_growth" else s.margin_years
            src = (f"bear and bull scenarios: 25th and 75th percentile of {n} filed years "
                   f"({_span(years)})")
            if x < bear or x > bull:
                src += "; widened to take in the slider"
            out.append(SimRange(key, SIM_LABELS[key], min(bear, x), x, max(bull, x), src))
        else:
            step, spec = TORNADO_STEPS[key], SPECS_BY_KEY[key]
            out.append(SimRange(key, SIM_LABELS[key], _clip(x - step, spec), x,
                                _clip(x + step, spec),
                                f"the tornado's step, {step * 100:g} points either way (scenarios not available: "
                                f"fewer than {SCENARIO_MIN_YEARS} filed years)"))
    step, spec = TORNADO_STEPS["reinvestment_rate"], SPECS_BY_KEY["reinvestment_rate"]
    x = a.reinvestment_rate
    out.append(SimRange("reinvestment_rate", SIM_LABELS["reinvestment_rate"], _clip(x - step, spec),
                        x, _clip(x + step, spec),
                        f"the tornado's step, {step * 100:g} points either way, kept within the slider"))
    out.append(SimRange("wacc", "WACC", a.wacc + RATE_STEPS[0], a.wacc, a.wacc + RATE_STEPS[-1],
                        f"the sensitivity grid's rows, {RATE_STEPS[0] * 100:+g} to "
                        f"{RATE_STEPS[-1] * 100:+g} points"))
    g = a.terminal_growth
    out.append(SimRange("terminal_growth", SIM_LABELS["terminal_growth"], g + GROWTH_STEPS[0], g,
                        g + GROWTH_STEPS[-1],
                        f"the sensitivity grid's columns, {GROWTH_STEPS[0] * 100:+g} to "
                        f"{GROWTH_STEPS[-1] * 100:+g} points"))
    return tuple(out)


def dcf_values(base: Base, a: Assumptions, growth, margin, reinvestment, rate, terminal):
    """dcf(base, a with these growth, margin and reinvestment, rate, terminal).per_share
    for arrays of inputs, in dcf()'s order of operations, so equal inputs give
    equal values. Powers go through Python's own float power, run by run:
    numpy's can differ from it in the last digit, depending on the processor. The
    fade runs to each run's terminal growth; RONIC follows each run's WACC when
    `a` leaves it to the discount rate (a.ronic None)."""
    import numpy as np
    g0, m0, rho = (np.asarray(v, dtype=float) for v in (growth, margin, reinvestment))
    r, g_t = np.asarray(rate, dtype=float), np.asarray(terminal, dtype=float)
    ones = np.ones_like(r)
    py_power = np.frompyfunc(pow, 2, 1)

    def discount(years):
        return 1 / np.asarray(py_power(1 + r, years), dtype=float)

    shift = 0.5 if a.mid_year else 0.0
    m_end = a.end_margin
    revenue = base.revenue * ones
    pv_fcf = 0 * ones
    nopat = revenue
    g, m = g0, m0
    last = YEARS + (FADE_YEARS if a.fade else 0)
    for t in range(1, last + 1):
        if t <= YEARS:
            g, m = g0, m0
        else:
            k = t - YEARS
            g = g0 + (g_t - g0) * k / FADE_YEARS
            m = m0 + (m_end - m0) * k / FADE_YEARS
        prev, revenue = revenue, revenue * (1 + g)
        nopat = revenue * m * (1 - a.tax_rate)
        capital = nopat * rho
        wc = a.working_capital_rate * (revenue - prev)
        sbc = a.sbc_share * revenue
        fcf = nopat - capital - wc - sbc
        df = discount(t - shift)
        pv_fcf = pv_fcf + fcf * df
    if a.ronic_rule:
        ronic = r if a.ronic is None else a.ronic * ones
        rev_next = revenue * (1 + g)
        nopat_next = rev_next * m * (1 - a.tax_rate)
        fcf_next = nopat_next * (1 - g_t / ronic) - a.sbc_share * rev_next
    else:
        cash5 = nopat * (1 - rho) - a.sbc_share * revenue
        wc5 = a.working_capital_rate * revenue
        fcf_next = cash5 * (1 + g_t) - wc5 * g_t
    tv = fcf_next / (r - g_t)
    tv_df = discount(last - shift)
    ev = pv_fcf + tv * tv_df
    return (ev - base.net_claims) / base.shares


@dataclass(frozen=True)
class Contribution:
    key: str
    label: str
    rank_corr: float | None          # Spearman of the input's draws with the value
    reason: str = ""                 # why there is none (a range of no width)


@dataclass(frozen=True)
class Simulation:
    runs: int
    seed: int
    rank_corr_setting: float
    ranges: tuple[SimRange, ...]
    draws: dict                      # key -> array of the runs' inputs
    values: object                   # array of the runs' value per share, in draw order
    base_value: float                # the card's DCF at the sliders
    redraws: int                     # runs drawn again because terminal growth >= WACC
    price: float | None = None

    def percentile(self, p: float) -> float:
        """Straight-line percentile, as PERCENTILE.INC (and percentile() above)."""
        import numpy as np
        return float(np.percentile(self.values, p * 100))

    @property
    def percentiles(self) -> dict[float, float]:
        return {p: self.percentile(p) for p in SIM_PERCENTILES}

    @property
    def mean(self) -> float:
        return float(self.values.mean())

    @property
    def std(self) -> float:
        return float(self.values.std(ddof=1))

    @property
    def std_error(self) -> float:
        """Sampling error of the mean: standard deviation / sqrt(runs)."""
        return self.std / math.sqrt(self.runs)

    @property
    def share_above_close(self) -> float | None:
        if self.price is None:
            return None
        return float((self.values > self.price).mean())

    @property
    def base_percentile(self) -> float:
        """Share of runs at or below the card's value."""
        return float((self.values <= self.base_value).mean())

    @property
    def achieved_rank_corr(self) -> float | None:
        return rank_correlation(self.draws["revenue_growth"], self.draws["operating_margin"])

    @property
    def contributions(self) -> list[Contribution]:
        out = []
        for rg in self.ranges:
            rc = rank_correlation(self.draws[rg.key], self.values)
            out.append(Contribution(rg.key, rg.label, rc, "" if rc is not None else
                                    "held at the slider: its range has no width"))
        out.sort(key=lambda c: (c.rank_corr is None, -abs(c.rank_corr or 0.0)))
        return out

    def histogram(self, bins: int = SIM_BINS, trim: float = SIM_TRIM):
        """(bin edges, runs per bin) over the trim-th to (1 - trim)-th
        percentile; the runs outside are left off the chart only."""
        import numpy as np
        lo, hi = self.percentile(trim), self.percentile(1 - trim)
        if hi <= lo:
            hi = lo + max(abs(lo), 1.0) * 1e-6
        edges = np.linspace(lo, hi, bins + 1)
        inside = self.values[(self.values >= lo) & (self.values <= hi)]
        counts, _ = np.histogram(inside, edges)
        return edges, counts

    def share_at_or_below(self, x) -> object:
        """Share of all runs at or below each x (the cumulative curve)."""
        import numpy as np
        s = np.sort(self.values)
        return np.searchsorted(s, np.asarray(x, dtype=float), side="right") / self.runs


def simulate(base: Base, a: Assumptions, history: History | None = None,
             price: float | None = None, runs: int = SIM_RUNS, seed: int = SIM_SEED,
             rank_corr: float = SIM_RANK_CORRELATION,
             ranges: tuple[SimRange, ...] | None = None) -> Simulation:
    """The Monte Carlo over the five ranges (simulation_ranges by default)."""
    import numpy as np
    from scipy.stats import norm
    if a.discount_rate <= a.terminal_growth:
        raise ValueError(f"discount rate {a.discount_rate:.2%} must be above terminal growth "
                         f"{a.terminal_growth:.2%}")
    ranges = ranges or simulation_ranges(base, a, history)
    by_key = {rg.key: rg for rg in ranges}
    rho = copula_correlation(rank_corr)
    rng = np.random.default_rng(seed)

    def draw(n: int) -> dict:
        z = rng.standard_normal((n, len(SIM_KEYS)))
        z[:, 1] = rho * z[:, 0] + math.sqrt(1 - rho * rho) * z[:, 1]
        u = norm.cdf(z)
        return {k: triangular_inverse(u[:, j], by_key[k].low, by_key[k].mode, by_key[k].high)
                for j, k in enumerate(SIM_KEYS)}

    d = draw(runs)
    redraws = 0
    bad = np.flatnonzero(d["terminal_growth"] >= d["wacc"])
    while bad.size:
        redraws += bad.size
        new = draw(bad.size)
        for k in SIM_KEYS:
            d[k][bad] = new[k]
        bad = bad[d["terminal_growth"][bad] >= d["wacc"][bad]]
    values = dcf_values(base, a, d["revenue_growth"], d["operating_margin"],
                        d["reinvestment_rate"], d["wacc"], d["terminal_growth"])
    return Simulation(runs, seed, rank_corr, tuple(ranges), d, values,
                      dcf(base, a).per_share, redraws, price)


# ---------------------------------------------------------------- residual income: banks and insurers
#
# A bank's balance sheet is its business: deposits and borrowing are its raw
# material, not financing, and its "capex" says little. What a shareholder
# owns is the book equity, and what the bank adds is the return it earns on
# that equity above what shareholders ask for. The residual income model
# values exactly that (year t = 1..5 after the latest fiscal year, year 0):
#
#     B_0             = book equity at the end of the latest fiscal year
#     net income_t    = ROE x B_t-1                       (on opening book equity)
#     dividends_t     = payout ratio x net income_t
#     B_t             = B_t-1 + net income_t - dividends_t  (clean surplus)
#     residual income_t = (ROE - r) x B_t-1               (profit above the shareholders' charge)
#     PV_t            = residual income_t / (1 + r)^t
#     terminal value  = RI_5 x q / (1 + r - q)            (at the end of year 5)
#                       q = (1 + g) x (1 - fade), g = ROE x (1 - payout ratio)
#     equity value    = B_0 + sum of PV_t + terminal value / (1 + r)^5
#     value per share = equity value / shares outstanding (cover page)
#
# After year five book equity keeps growing at g, the rate retained profit
# adds to it, while the spread ROE - r shrinks by `fade` each year, so residual
# income changes by the factor q a year and the sum of its present values is
# the geometric series above (finite while q < 1 + r). With fade = 0 and ROE
# constant, residual income grows at g for ever and the value has the closed
# form B_0 x (ROE - g) / (r - g), which the tests check exactly. A bank that
# earns exactly its cost of equity is worth its book value whatever it pays
# out: value / book (the implied price-to-book) is above 1 only while ROE > r.

RI_YEARS = 5
DEFAULT_FADE = 0.20             # the spread ROE - r loses a fifth a year after year five
# Grid steps around the base case: cost of equity +-0.5 and +-1 point, ROE
# +-1 and +-2 points. The centre cell is the base case itself.
RI_RATE_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
RI_ROE_STEPS = (-0.02, -0.01, 0.0, 0.01, 0.02)

RI_SPECS: tuple[Spec, ...] = (
    Spec("roe", "Return on equity (ROE)", -0.10, 0.40, 0.0025,
         "Net income as a share of the shareholders' book equity: what the bank earns on "
         "the money its owners have in it. Default: the median of the company's yearly ROE "
         "(net income / average equity) over every stored fiscal year, so one very good or "
         "very bad year does not set it."),
    Spec("payout_ratio", "Payout ratio", 0.0, 1.0, 0.01,
         "Share of net income paid out as dividends; the rest is kept and adds to book "
         "equity, so book equity grows at ROE x (1 - payout). Default: dividends paid / "
         "net income over the last three fiscal years. Share buybacks also return money "
         "but are not counted unless you raise the slider."),
    Spec("cost_of_equity", "Cost of equity", 0.04, 0.20, 0.0025,
         "The yearly return shareholders ask for: the charge on every dollar of book "
         "equity. Default: 10-year Treasury yield + beta x 5% equity risk premium, with "
         "beta the slope of 60 monthly returns on SPY (1 when the closes are not stored)."),
    Spec("fade", "Fade of excess returns", 0.0, 0.60, 0.01,
         "After year five, how fast the gap between ROE and the cost of equity closes, per "
         "year: competitors and regulators wear down an above-normal return. 0% keeps the "
         "gap for ever; 20% (the default, a round assumption not from the filings) halves "
         "it in about three years."),
)
RI_SPECS_BY_KEY = {s.key: s for s in RI_SPECS}


@dataclass(frozen=True)
class RIAssumptions:
    roe: float
    payout_ratio: float
    cost_of_equity: float
    fade: float = DEFAULT_FADE

    @property
    def growth(self) -> float:
        """Growth of book equity from retained profit: ROE x (1 - payout)."""
        return self.roe * (1 - self.payout_ratio)

    @property
    def persistence(self) -> float:
        """q: the factor residual income changes by each year after year five."""
        return (1 + self.growth) * (1 - self.fade)


@dataclass(frozen=True)
class RIYear:
    t: int
    opening_book: float
    net_income: float
    dividends: float
    closing_book: float
    residual_income: float
    discount_factor: float
    pv: float


@dataclass(frozen=True)
class RIResult:
    years: list[RIYear]
    cost_of_equity: float
    roe: float
    book_equity: float
    pv_residual: float
    terminal_value: float
    pv_terminal: float
    equity_value: float
    per_share: float
    book_per_share: float

    @property
    def implied_pb(self) -> float:
        """Value per share / book equity per share."""
        return self.per_share / self.book_per_share


def residual_income(book_equity: float, shares: float, a: RIAssumptions,
                    cost_of_equity: float | None = None, roe: float | None = None) -> RIResult:
    """Value per share by residual income on these assumptions. cost_of_equity
    and roe override those in `a` (the sensitivity grid uses that)."""
    r = a.cost_of_equity if cost_of_equity is None else cost_of_equity
    roe = a.roe if roe is None else roe
    if book_equity <= 0:
        raise ValueError("book equity must be positive")
    a = replace(a, roe=roe, cost_of_equity=r)
    q = a.persistence
    if q >= 1 + r:
        raise ValueError(f"residual income grows by {q - 1:.2%} a year after year five, not "
                         f"below the cost of equity {r:.2%}, so the terminal value has no limit")
    years, book = [], book_equity
    for t in range(1, RI_YEARS + 1):
        ni = roe * book
        div = a.payout_ratio * ni
        ri = (roe - r) * book
        df = 1 / (1 + r) ** t
        years.append(RIYear(t, book, ni, div, book + ni - div, ri, df, ri * df))
        book = book + ni - div
    pv = sum(y.pv for y in years)
    tv = years[-1].residual_income * q / (1 + r - q)
    pv_tv = tv * years[-1].discount_factor
    equity = book_equity + pv + pv_tv
    return RIResult(years, r, roe, book_equity, pv, tv, pv_tv, equity, equity / shares,
                    book_equity / shares)


def ri_sensitivity(book_equity: float, shares: float, a: RIAssumptions,
                   rate_steps=RI_RATE_STEPS, roe_steps=RI_ROE_STEPS) -> Grid:
    """Value per share for each cost of equity (rows) and ROE (columns) around
    the base case. A cell whose terminal value has no limit is None. The
    grid's `growths` hold the ROE values."""
    rates = [a.cost_of_equity + s for s in rate_steps]
    roes = [a.roe + s for s in roe_steps]
    values = []
    for r in rates:
        row = []
        for e in roes:
            try:
                row.append(residual_income(book_equity, shares, a, r, e).per_share)
            except ValueError:
                row.append(None)
        values.append(row)
    return Grid(rates, roes, values)


# ---------------------------------------------------------------- attribution: default to the sliders
#
# The value at the sliders differs from the default value because several
# assumptions moved at once, and they interact: a higher margin is worth more
# at a higher growth rate, a lower WACC more at a higher terminal growth.
# Moving them one at a time in some order and crediting each with the change
# it made would give a different split for every order. The Shapley value
# (Shapley, 1953) takes the average over every order instead. For the n moved
# assumptions N, with v(S) the value per share with the assumptions in S at
# their new values and the rest at their defaults:
#
#     effect_i = sum over S in N without i of
#                |S|! (n - |S| - 1)! / n!  x  (v(S + i) - v(S))
#
# exact over the 2^n subsets of the moved assumptions (18 at most: thirteen
# sliders and five switches, 262,144 DCFs). The effects add up to
# v(N) - v({}), the value at the sliders less the default value, whatever the
# order; one moved assumption gets the whole change; two assumptions whose
# effects multiply split their cross term equally (tests/test_attribution.py
# works a toy company by hand). An assumption that changes the value in no
# combination (the stock pay share while it is counted inside the margin)
# gets exactly zero.

SWITCH_LABELS = {MID_YEAR: "Mid-year discounting (switch)",
                 COUNT_SBC: "Count stock pay as a cost (switch)",
                 SYNTHETIC_DEBT: "Synthetic cost of debt (switch)",
                 RONIC_RULE: "Terminal reinvestment from RONIC (switch)",
                 FADE: "Fade over years 6-10 (switch)"}
SWITCHES = tuple(SWITCH_LABELS)


@dataclass(frozen=True)
class Part:
    key: str
    label: str
    old: float | bool               # the default
    new: float | bool               # the value at the slider (or switch)
    effect: float                   # US$ per share: the Shapley value
    unit: str = "%"                 # "%", "x" (beta) or "switch"


@dataclass(frozen=True)
class Attribution:
    start: float | None             # the default value per share
    end: float | None               # the value per share at the sliders
    parts: list[Part]               # one per moved assumption, in slider order
    reason: str = ""                # why the attribution is not available

    @property
    def available(self) -> bool:
        return self.start is not None and self.end is not None

    @property
    def total(self) -> float:
        return self.end - self.start


def shapley(n: int, value) -> tuple[list[float], float, float]:
    """Exact Shapley values of n players: value(mask) is the worth of the
    subset whose bits are set, called once per subset (2^n calls). Returns
    the n values, the worth of no player and the worth of all."""
    v = [value(mask) for mask in range(1 << n)]
    fact = [math.factorial(k) for k in range(n + 1)]
    weight = [fact[k] * fact[n - k - 1] / fact[n] for k in range(n)]
    phi = []
    for i in range(n):
        bit = 1 << i
        phi.append(sum(weight[bin(m).count("1")] * (v[m | bit] - v[m])
                       for m in range(1 << n) if not m & bit))
    return phi, v[0], v[-1]


def _attribute(keys: list[str], labels: dict, units: dict, old: dict, new: dict,
               value) -> Attribution:
    """Shapley split of value(new) - value(old) over the keys whose value
    differs. value(point) is the value per share at a dict of every key, or
    raises ValueError where there is none; then the attribution is not
    available and says which combination failed."""
    moved = [k for k in keys if old[k] != new[k]]
    failed = []

    def worth(mask: int) -> float:
        point = {**old, **{k: new[k] for j, k in enumerate(moved) if mask >> j & 1}}
        try:
            return value(point)
        except ValueError as e:
            failed.append((mask, str(e)))
            return math.nan

    phi, start, end = shapley(len(moved), worth)
    if failed:
        mask, why = failed[0]
        which = [labels[k].lower() for j, k in enumerate(moved) if mask >> j & 1]
        at = ("with " + ", ".join(which) + " moved and the rest at their defaults"
              if which else "at the defaults")
        return Attribution(None, None, [], f"not computed: {at}, {why}, and every combination "
                                           "of the moved assumptions needs a value")
    parts = [Part(k, labels[k], old[k], new[k], e, units[k]) for k, e in zip(moved, phi)]
    return Attribution(start, end, parts)


def attribution(base: Base, default: Assumptions, current: Assumptions) -> Attribution:
    """Split the DCF value per share at `current` less that at `default`
    among the moved sliders and switches by Shapley values."""
    keys = [s.key for s in SPECS] + list(SWITCHES)
    labels = {**{s.key: s.label for s in SPECS}, **SWITCH_LABELS}
    units = {**{s.key: s.unit for s in SPECS}, **{k: "switch" for k in SWITCHES}}

    def value(point: dict) -> float:
        a = replace(default, **point)
        if a.discount_rate <= a.terminal_growth:
            raise ValueError(f"the WACC {a.discount_rate:.2%} is not above terminal growth "
                             f"{a.terminal_growth:.2%}")
        return dcf(base, a).per_share

    return _attribute(keys, labels, units, {k: getattr(default, k) for k in keys},
                      {k: getattr(current, k) for k in keys}, value)


def ri_attribution(book_equity: float, shares: float, default: RIAssumptions,
                   current: RIAssumptions) -> Attribution:
    """The same split of the residual income value over its four sliders."""
    keys = [s.key for s in RI_SPECS]

    def value(point: dict) -> float:
        return residual_income(book_equity, shares, RIAssumptions(**point)).per_share

    return _attribute(keys, {s.key: s.label for s in RI_SPECS}, {k: "%" for k in keys},
                      {k: getattr(default, k) for k in keys},
                      {k: getattr(current, k) for k in keys}, value)


# ---------------------------------------------------------------- beta from stored closes

def month_end_closes(closes) -> dict[str, float]:
    """{'YYYY-MM': last stored close of that calendar month} from (date, close)
    pairs in any order."""
    last: dict[str, tuple[str, float]] = {}
    for d, c in closes:
        d = str(d)
        m = d[:7]
        if m not in last or d > last[m][0]:
            last[m] = (d, c)
    return {m: c for m, (_, c) in sorted(last.items())}


def _next_month(m: str) -> str:
    y, mo = int(m[:4]), int(m[5:7])
    return f"{y + mo // 12}-{mo % 12 + 1:02d}"


def t_critical(df: int, confidence: float = BETA_CONFIDENCE) -> float:
    """The two-sided critical value of Student's t with `df` degrees of
    freedom: 2.0017 for 58 (60 months), 3.1824 for 3. Excel: T.INV.2T(1 -
    confidence, df)."""
    from scipy.stats import t
    return float(t.ppf(1 - (1 - confidence) / 2, df))


def blume(beta: float) -> float:
    """The Blume-adjusted beta: 0.67 x beta + 0.33."""
    return BLUME_WEIGHT * beta + BLUME_PRIOR


@dataclass(frozen=True)
class Beta:
    """The least-squares line of the stock's monthly returns (y) on the
    market's (x): y = intercept + beta x x + residual. Every statistic is
    None when fewer than BETA_MONTHS returns exist."""
    value: float | None          # the slope: sample covariance / sample variance of the market
    months: list[str]            # the month of each return used ('YYYY-MM', return to that month)
    stock_returns: list[float]
    market_returns: list[float]
    covariance: float | None
    variance: float | None
    intercept: float | None = None
    r_squared: float | None = None
    residual_std: float | None = None    # s = sqrt(sum of squared residuals / (n - 2)); Excel STEYX
    std_error: float | None = None       # of the slope: s / sqrt(sum of (x - mean x)^2)
    t_critical: float | None = None      # t(0.975, n - 2)
    low: float | None = None             # slope - t x standard error
    high: float | None = None            # slope + t x standard error
    # (previous month-end close, month-end close) of the stock and the market
    # behind each return, for the workbook's Beta sheet.
    stock_closes: list[tuple[float, float]] = field(default_factory=list)
    market_closes: list[tuple[float, float]] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.months)

    @property
    def mean_market(self) -> float:
        return sum(self.market_returns) / self.n

    @property
    def sxx(self) -> float:
        """Sum of squared deviations of the market's returns from their mean."""
        m = self.mean_market
        return sum((x - m) ** 2 for x in self.market_returns)

    def fitted(self, x: float) -> float:
        return self.intercept + self.value * x

    def band(self, x: float) -> tuple[float, float]:
        """The 95% confidence band of the fitted line at market return x:
        fitted +- t x s x sqrt(1/n + (x - mean x)^2 / Sxx). It is narrowest at
        the mean market return and widens away from it."""
        half = self.t_critical * self.residual_std * math.sqrt(
            1 / self.n + (x - self.mean_market) ** 2 / self.sxx)
        y = self.fitted(x)
        return y - half, y + half

    def reason(self, who: str = "this company") -> str:
        """Why there is no regression, or '' when there is one."""
        if self.value is not None:
            return ""
        if not self.months:
            return (f"no stored monthly closes of {who} and {MARKET_SYMBOL} to estimate a beta "
                    "from")
        if self.variance is not None and self.variance <= 0:
            return f"the {MARKET_SYMBOL} returns do not vary, so no slope can be fitted"
        return (f"only {self.n} monthly returns of {who} and {MARKET_SYMBOL} are stored, "
                f"{BETA_MONTHS} are needed")


def regress(stock_returns: list[float], market_returns: list[float]) -> dict:
    """Ordinary least squares of y (stock) on x (market), with n - 2 degrees
    of freedom for the residuals (two numbers, intercept and slope, are
    estimated from the data):

        slope b     = Sxy / Sxx                 (= sample covariance / sample variance)
        intercept a = mean y - b x mean x
        R-squared   = Sxy^2 / (Sxx x Syy)
        s           = sqrt(sum of (y - a - b x)^2 / (n - 2))
        SE(b)       = s / sqrt(Sxx)
        interval    = b +- t(0.975, n - 2) x SE(b)

    with Sxx, Syy and Sxy the sums of squared and cross deviations from the
    means. Needs n >= 3 and market returns that vary."""
    n = len(market_returns)
    my, mx = sum(stock_returns) / n, sum(market_returns) / n
    sxx = sum((x - mx) ** 2 for x in market_returns)
    syy = sum((y - my) ** 2 for y in stock_returns)
    sxy = sum((x - mx) * (y - my) for x, y in zip(market_returns, stock_returns))
    b = sxy / sxx
    a = my - b * mx
    sse = sum((y - a - b * x) ** 2 for x, y in zip(market_returns, stock_returns))
    s = math.sqrt(sse / (n - 2))
    se = s / math.sqrt(sxx)
    t = t_critical(n - 2)
    return {"value": b, "intercept": a, "r_squared": sxy * sxy / (sxx * syy) if syy > 0 else None,
            "residual_std": s, "std_error": se, "t_critical": t, "low": b - t * se,
            "high": b + t * se, "covariance": sxy / (n - 1), "variance": sxx / (n - 1)}


def estimate_beta(stock_closes, market_closes, months: int = BETA_MONTHS) -> Beta:
    """The regression of the stock's monthly returns on the market's
    (regress). A month's return is its last close over the previous month's
    last close, minus 1, for consecutive calendar months in which both series
    have a close; the last `months` such returns are used. Closes are
    split-adjusted prices without dividends, so these are price returns."""
    s, m = month_end_closes(stock_closes), month_end_closes(market_closes)
    both = [k for k in s if k in m]
    pairs = [(b, s[b] / s[a] - 1, m[b] / m[a] - 1, (s[a], s[b]), (m[a], m[b]))
             for a, b in zip(both, both[1:]) if _next_month(a) == b]
    pairs = pairs[-months:]
    keep = dict(months=[p[0] for p in pairs], stock_returns=[p[1] for p in pairs],
                market_returns=[p[2] for p in pairs], stock_closes=[p[3] for p in pairs],
                market_closes=[p[4] for p in pairs])
    if len(pairs) < max(months, 3):
        return Beta(value=None, covariance=None, variance=None, **keep)
    rm = keep["market_returns"]
    mm = sum(rm) / len(rm)
    var = sum((y - mm) ** 2 for y in rm) / (len(rm) - 1)
    if var <= 0:
        return Beta(value=None, covariance=None, variance=var, **keep)
    return Beta(**regress(keep["stock_returns"], rm), **keep)


@dataclass(frozen=True)
class BetaEnd:
    """The DCF at one beta: the cost of equity, the WACC and the value per
    share (None with the reason when the WACC is not above terminal growth)."""
    label: str
    beta: float
    cost_of_equity: float
    wacc: float
    per_share: float | None
    reason: str = ""


def beta_range(base: Base, a: Assumptions, fit: Beta, adjusted: bool = False) -> list[BetaEnd]:
    """The DCF at the low end, the point and the high end of the beta
    interval, every other assumption as in `a`; with `adjusted`, each beta is
    Blume-adjusted first. Each end is a full valuation.dcf run."""
    out = []
    tail = ", Blume-adjusted" if adjusted else ""
    for label, b in (("Low end of the 95% interval", fit.low), ("Regression beta", fit.value),
                     ("High end of the 95% interval", fit.high)):
        label, b = (label + tail, blume(b)) if adjusted else (label, b)
        at = replace(a, beta=b)
        try:
            v = dcf(base, at).per_share
            why = ""
        except ValueError as e:
            v, why = None, str(e)
        out.append(BetaEnd(label, b, at.cost_of_equity, at.wacc, v, why))
    return out


@dataclass(frozen=True)
class RateValue:
    """The DCF at one 10-year Treasury yield, every other assumption held:
    the cost of equity, the WACC and the value per share (None with the
    reason when the WACC is not above terminal growth)."""
    risk_free: float
    cost_of_equity: float
    wacc: float
    per_share: float | None
    reason: str = ""


def value_at_rates(base: Base, a: Assumptions, rates: list[float]) -> list[RateValue]:
    """A full valuation.dcf run at each risk-free rate (a fraction) with only
    the risk-free rate in `a` replaced: beta, the premium, the cost of debt
    and the weights stay as they are, so the change in value is the rate's."""
    out = []
    for rf in rates:
        at = replace(a, risk_free=rf)
        try:
            v, why = dcf(base, at).per_share, ""
        except ValueError as e:
            v, why = None, str(e)
        out.append(RateValue(rf, at.cost_of_equity, at.wacc, v, why))
    return out


# ---------------------------------------------------------------- inputs from the warehouse

@dataclass(frozen=True)
class Default:
    value: float | None
    how: str            # how it was derived, with the figures used, or why it is missing


@dataclass(frozen=True)
class Market:
    """What the capital-structure defaults need beyond the filings: the
    10-year Treasury yield, the close and share count for the market value of
    equity, and the beta regression. Every field may be missing."""
    ticker: str = ""
    risk_free: float | None = None
    price: float | None = None
    price_date: str | None = None
    shares: float | None = None
    beta: Beta | None = None


@dataclass
class Inputs:
    ticker: str
    name: str
    sic: str
    fiscal_year: int | None
    base: Base | None
    missing_base: list[str]
    shares_as_of: str | None
    price: float | None
    price_date: str | None
    risk_free: float | None
    risk_free_date: str | None
    defaults: dict[str, Default] = field(default_factory=dict)
    beta_fit: Beta | None = None     # the regression behind the beta default, if one ran
    # The same regression on monthly total returns (dividends reinvested,
    # mart.total_return_index), for the DCF card's total return switch; the
    # default stays on price returns so the DCF does not move silently.
    beta_fit_total: Beta | None = None
    # Splits after the cover-page date (prices.split_factor): the share count
    # above is the cover-page count times this, on the basis of the stored close.
    shares_split_factor: float = 1.0
    # Yearly revenue growth and operating margin of every stored fiscal year,
    # for the bear, base and bull scenarios.
    history: History | None = None
    # Residual income (banks and insurers): the latest book equity, the share
    # count on the close's basis and the defaults of RI_SPECS.
    shares: float | None = None
    book_equity: float | None = None
    ri_defaults: dict[str, Default] = field(default_factory=dict)
    # The bridge from enterprise value to equity value, each line with its
    # tag and accession or 'not available' (bridge.lines).
    bridge: list = field(default_factory=list)
    # The latest stored stock or ETF close of any symbol, which the yield's
    # date is measured against (latest_close_date).
    latest_close_date: str | None = None
    # The latest 10-K's diluted weighted average share count, on the close's
    # basis (times the splits after that 10-K was filed), its fiscal year,
    # accession and split factor; None when the 10-K does not tag it.
    diluted_shares: float | None = None
    diluted_fiscal_year: int | None = None
    diluted_accession: str | None = None
    diluted_split_factor: float = 1.0
    # Whether the operating margin and reinvestment rate already hold the
    # stock pay expense (Assumptions.sbc_in_margin): False only when the
    # reinvestment default comes from reported free cash flow (rule 2).
    sbc_in_margin: bool = True
    # The company's own three-year revenue growth and operating margin, which
    # the reverse DCF's implied values are read against.
    record: Record | None = None
    # The classes behind a multi-class company's cover-page count
    # (share_classes.py); empty for a single-class company.
    share_classes: tuple = ()
    # Depreciation and amortisation / revenue (da_share_default): EBITDA_5
    # for the terminal value cross-check.
    da_share: Default = field(default_factory=lambda: Default(None, "not computed"))
    # The latest fiscal year's synthetic rating from mart.credit_metrics
    # (credit.Rating), or None when the company has no row there.
    credit: "credit.Rating | None" = None

    @property
    def synthetic_cost_of_debt(self) -> float | None:
        """10-year Treasury on the DCF's date + the latest rating's default
        spread; None without a rating or a yield."""
        if self.credit is None or self.risk_free is None:
            return None
        return self.credit.cost_of_debt(self.risk_free)

    @property
    def risk_free_age(self) -> int | None:
        """Business days from the yield's date to the latest stored close."""
        if self.risk_free_date is None or self.latest_close_date is None:
            return None
        return business_days_between(self.risk_free_date, self.latest_close_date)

    @property
    def risk_free_stale(self) -> bool:
        age = self.risk_free_age
        return age is not None and age > STALE_RATE_BUSINESS_DAYS

    @property
    def is_financial(self) -> bool:
        return (self.sic or "").startswith(FINANCE_SIC_PREFIXES)

    @property
    def ri_missing(self) -> list[str]:
        """Why the residual income model cannot start: the figures it needs
        that are missing or unusable, each with the reason."""
        out = []
        fy = f"FY{self.fiscal_year}" if self.fiscal_year else "the latest fiscal year"
        if self.book_equity is None:
            out.append(f"book equity: {fy} has no shareholders' equity line")
        elif self.book_equity <= 0:
            out.append(f"book equity: {fy} equity is {_m(self.book_equity)}, not positive, so "
                       "there is no capital to earn a return on")
        if self.shares is None:
            out.append("shares outstanding: no cover-page share count is stored")
        return out

    def ri_assumptions(self, overrides: dict[str, float | None] | None = None) -> RIAssumptions | None:
        """Residual income defaults with the user's values on top; None if any
        is still missing."""
        vals = {k: d.value for k, d in self.ri_defaults.items()}
        vals.update({k: v for k, v in (overrides or {}).items() if v is not None})
        if any(vals.get(s.key) is None for s in RI_SPECS):
            return None
        return RIAssumptions(**{s.key: vals[s.key] for s in RI_SPECS})

    def assumptions(self, overrides: dict[str, float | None] | None = None) -> Assumptions | None:
        """Defaults with the user's values on top; None if any is still missing.
        The stock-based compensation share is needed only where it changes the
        value (Assumptions.uses_sbc_rate); otherwise it counts as 0 if it has
        no value."""
        overrides = overrides or {}
        count = overrides.get(COUNT_SBC) is not False
        vals = {k: d.value for k, d in self.defaults.items()}
        vals.update({k: v for k, v in overrides.items() if v is not None})
        if not self.needs_sbc_rate(overrides) and vals.get("sbc_rate") is None:
            vals["sbc_rate"] = 0.0
        # RONIC and the terminal margin are never missing on their own: with
        # no default or slider value they follow the WACC and the margin.
        if self.risk_free is None or any(vals.get(s.key) is None for s in SPECS
                                         if s.key not in SWITCHED_SPECS):
            return None
        a = Assumptions(risk_free=self.risk_free, mid_year=bool(overrides.get(MID_YEAR)),
                        count_sbc=count, sbc_in_margin=self.sbc_in_margin,
                        synthetic_cost_of_debt=self.synthetic_cost_of_debt,
                        synthetic_debt=bool(overrides.get(SYNTHETIC_DEBT))
                        and self.synthetic_cost_of_debt is not None,
                        ronic_rule=overrides.get(RONIC_RULE) is not False,
                        fade=bool(overrides.get(FADE)),
                        **{s.key: vals.get(s.key) for s in SPECS})
        # Fixed values from here on, so every grid row and simulation run
        # keeps the same RONIC, as the workbook's typed input does.
        return replace(a, ronic=a.return_on_new_capital(), terminal_margin=a.end_margin)

    def needs_sbc_rate(self, overrides: dict[str, float | None] | None = None) -> bool:
        """Whether the stock pay share changes the value with the switch as set."""
        count = (overrides or {}).get(COUNT_SBC) is not False
        return count != self.sbc_in_margin

    def missing_assumptions(self, overrides: dict[str, float | None] | None = None) -> list[Spec]:
        """The assumptions with neither a default nor a slider value, leaving
        out stock-based compensation where it does not change the value."""
        overrides = overrides or {}
        return [s for s in SPECS if s.key not in SWITCHED_SPECS
                and self.defaults[s.key].value is None and overrides.get(s.key) is None
                and not (s.key == "sbc_rate" and not self.needs_sbc_rate(overrides))]

    def dilution(self, equity_value: float) -> "Dilution | None":
        """The value per share on the diluted share count of the latest 10-K
        beside the one on the cover-page count; None without both counts."""
        if self.base is None or self.diluted_shares is None or self.diluted_shares <= 0:
            return None
        return Dilution(self.base.shares, self.shares_as_of, self.diluted_shares,
                        self.diluted_fiscal_year, self.diluted_accession,
                        equity_value / self.base.shares, equity_value / self.diluted_shares)


# A diluted count more than twice or less than half the cover page is not a
# dilution but a tagging error (Dilution.comparable).
DILUTION_SCALE = 2.0


@dataclass(frozen=True)
class ShareClass:
    """One class of common stock on the cover page the value per share
    divides by, with the factor that puts it on the count's basis."""
    ticker: str
    share_class: str
    member: str
    shares: float
    factor: float
    factor_basis: str
    as_of: str
    accession: str
    form: str
    basis: str
    source_url: str


def cover_share_classes(con, ticker: str) -> tuple[ShareClass, ...]:
    """The classes of the latest cover-page count (raw.cover_shares under the
    accession of raw.shares_outstanding); empty for one class."""
    rows = con.execute(
        "SELECT c.ticker, c.share_class, c.member, c.shares, c.factor, c.factor_basis, "
        "CAST(c.as_of AS VARCHAR), c.accession, c.form, c.basis, c.source_url "
        "FROM raw.cover_shares c JOIN raw.shares_outstanding s "
        "ON s.ticker = c.ticker AND s.accession = c.accession "
        "WHERE c.ticker = ? AND c.share_class IS NOT NULL ORDER BY c.share_class",
        [ticker]).fetchall()
    return tuple(ShareClass(*r) for r in rows)


def _factor_text(f: float) -> str:
    return f"{f:,.0f}" if float(f).is_integer() else f"{f:.4f}"


def share_class_note(classes, split_factor: float = 1.0) -> str | None:
    """One sentence giving each class, its factor and the sum, or None."""
    if not classes:
        return None
    c0 = classes[0]
    total = round(sum(c.shares * c.factor for c in classes))
    parts = " + ".join(f"class {c.share_class} {c.shares:,.0f} x {_factor_text(c.factor)}"
                       for c in classes)
    dates = sorted({b.split(" at ")[1].split(" ")[0] for c in classes
                    for b in [c.factor_basis] if b.startswith("CommonStockConversionRate")})
    excluded = [c.share_class for c in classes if c.factor == 0]
    unit = RULES[c0.ticker].unit if c0.ticker in RULES else "shares"
    text = (f"{len(classes)} classes on the {c0.form} cover page ({c0.accession}, {c0.as_of}), "
            f"added {c0.basis}: {parts} = {total:,.0f}, in {unit}.")
    if dates:
        text += (" Each rate is that filing's CommonStockConversionRate fact for the class at "
                 + ", ".join(dates) + ".")
    if excluded:
        text += (" Class " + ", ".join(excluded) + " counts 0: no claim on dividends or "
                 "liquidation proceeds.")
    if split_factor != 1:
        text += f" Times {split_factor:g} for the splits since."
    return text


@dataclass(frozen=True)
class Dilution:
    """Cover-page shares against the latest 10-K's diluted weighted average
    count. The cover page counts shares issued on its date; the diluted count
    adds the options and unvested stock that would be issued, averaged over
    the year, so the gap is those awards plus any buybacks or issues between
    the year and the cover date (Salesforce's FY2026 count is 20% above a
    cover page dated after its buybacks). The DCF divides by the cover-page
    count, as the price does; the note shows the value on the other count."""
    cover_shares: float
    cover_as_of: str | None
    diluted_shares: float
    diluted_fiscal_year: int | None
    diluted_accession: str | None
    per_cover_share: float
    per_diluted_share: float

    @property
    def gap(self) -> float:
        """Diluted count / cover-page count - 1."""
        return self.diluted_shares / self.cover_shares - 1

    @property
    def comparable(self) -> bool:
        """Whether the two counts are on one scale: the diluted count within
        DILUTION_SCALE times the cover page either way. McDonald's FY2025
        10-K tags 716.4 diluted shares, the figure it prints in millions."""
        ratio = self.diluted_shares / self.cover_shares
        return 1 / DILUTION_SCALE <= ratio <= DILUTION_SCALE

    def note(self) -> str:
        if not self.comparable:
            return (f"Value per share uses the {self.cover_shares / 1e6:,.1f}m shares on the cover "
                    f"page ({self.cover_as_of}). The FY{self.diluted_fiscal_year} 10-K tags a diluted "
                    f"weighted average count of {self.diluted_shares:,.0f} ({self.diluted_accession}), "
                    f"not within {DILUTION_SCALE:g} times the cover page either way, so it is taken "
                    "as a tagging error (a figure in millions tagged as units) and no value on it "
                    "is shown.")
        more = "more" if self.gap >= 0 else "fewer"
        return (f"Value per share uses the {self.cover_shares / 1e6:,.1f}m shares on the cover page "
                f"({self.cover_as_of}). The FY{self.diluted_fiscal_year} 10-K's diluted weighted "
                f"average count is {self.diluted_shares / 1e6:,.1f}m ({self.diluted_accession}), "
                f"{abs(self.gap) * 100:.1f}% {more}: options and unvested stock already granted, "
                f"and shares bought back or issued between the year and the cover date. "
                f"On that count the value would be ${self.per_diluted_share:,.2f} a share "
                f"instead of ${self.per_cover_share:,.2f}.")


def _clip(x: float, spec: Spec) -> float:
    return min(max(x, spec.low), spec.high)


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _pct2(x: float) -> str:
    return f"{x * 100:.2f}%"


def _dollars(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def _m(x: float) -> str:
    return f"${x / 1e6:,.0f}m"


def _nopat(r: dict) -> float | None:
    """After-tax operating profit of one fiscal year, at that year's effective tax
    rate. None when a line is missing or there was no pre-tax profit (the
    effective rate of a loss year means nothing)."""
    if None in (r.get("operating_income"), r.get("income_tax"), r.get("pretax_income")) \
            or r["pretax_income"] <= 0:
        return None
    return r["operating_income"] * (1 - r["income_tax"] / r["pretax_income"])


def _span(years: list[int]) -> str:
    return f"FY{years[0]}-FY{years[-1]}" if len(years) > 1 else f"FY{years[0]}"


def _reinvestment_default(recent: list[dict], spec: Spec, span: str) -> tuple[Default, int | None]:
    """Rule 1: (capex - depreciation) / NOPAT over the years that have all four
    lines. Rule 2, only if no year has depreciation tagged: 1 - free cash flow /
    NOPAT, i.e. the part of after-tax operating profit that did not come out
    as free cash flow (this also counts working capital). Returns the default
    and the rule used."""
    rule1 = [(r["fiscal_year"], r["capex"] - r["depreciation"], _nopat(r)) for r in recent
             if r.get("capex") is not None and r.get("depreciation") is not None
             and _nopat(r) is not None]
    rule2 = [(r["fiscal_year"], r["operating_cash_flow"] - r["capex"], _nopat(r)) for r in recent
             if r.get("capex") is not None and r.get("operating_cash_flow") is not None
             and _nopat(r) is not None]
    if rule1:
        used, rule = rule1, 1
    elif rule2:
        used, rule = rule2, 2
    else:
        return Default(None, "not available: needs operating income, tax and capex lines (and "
                             f"depreciation or operating cash flow) in {span}"), None
    amount, nopat = sum(u[1] for u in used), sum(u[2] for u in used)
    if nopat <= 0:
        return Default(None, f"not available: after-tax operating profit {_m(nopat)} is not "
                             f"positive in {_span([u[0] for u in used])}"), rule
    rr = amount / nopat if rule == 1 else 1 - amount / nopat
    note = "" if _clip(rr, spec) == rr else f", {_pct(rr)} kept within the slider range"
    yrs = _span([u[0] for u in used])
    if rule == 1:
        how = f"capex - depreciation {_m(amount)} / after-tax operating profit {_m(nopat)}, {yrs}"
    else:
        how = (f"depreciation not tagged, so 1 - free cash flow {_m(amount)} / after-tax "
               f"operating profit {_m(nopat)}, {yrs}")
    return Default(_clip(rr, spec), how + note), rule


WC_LINES = ("current_assets", "cash", "current_liabilities", "short_term_debt", "revenue")


def working_capital(r: dict) -> float | None:
    """Non-cash working capital of one fiscal year: (current assets - cash) -
    (current liabilities - short-term debt). None when any line is missing."""
    if any(r.get(k) is None for k in WC_LINES[:4]):
        return None
    return (r["current_assets"] - r["cash"]) - (r["current_liabilities"] - r["short_term_debt"])


def _working_capital_default(recent: list[dict], reinvest_rule: int | None, spec: Spec,
                             span: str) -> Default:
    """Total non-cash working capital / total revenue over the years that have
    all five lines. When the reinvestment rate came from rule 2 (1 - free cash
    flow / NOPAT) it already holds the working capital the cash flow statement
    shows, so the default is 0% to avoid counting it twice, and says so."""
    if reinvest_rule == 2:
        return Default(0.0, "0%: depreciation is not tagged, so the reinvestment rate (1 - free "
                            "cash flow / after-tax operating profit) already includes working "
                            "capital; counting it here too would count it twice")
    used = [(r["fiscal_year"], working_capital(r), r["revenue"]) for r in recent
            if working_capital(r) is not None and r.get("revenue")]
    if not used:
        missing = sorted({k.replace("_", " ") for r in recent for k in WC_LINES if r.get(k) is None})
        return Default(None, f"not available: the filings lack {', '.join(missing)} in {span}; "
                             "set a working capital share to run the DCF")
    wc, rev = sum(u[1] for u in used), sum(u[2] for u in used)
    w = wc / rev
    note = "" if _clip(w, spec) == w else f", {_pct(w)} kept within the slider range"
    return Default(_clip(w, spec), f"(current assets - cash) - (current liabilities - short-term "
                                   f"debt) {_m(wc)} / revenue {_m(rev)}, "
                                   f"{_span([u[0] for u in used])}{note}")


def sbc_in_margin(rows: list[dict]) -> bool:
    """Whether the DCF's operating margin and reinvestment rate already hold the
    stock pay expense: True unless the reinvestment default comes from rule 2
    (1 - reported free cash flow / NOPAT, where free cash flow adds stock pay
    back). With no reinvestment default the slider means capex beyond
    depreciation, so True."""
    if not rows:
        return True
    fy = rows[-1]["fiscal_year"]
    recent = [r for r in rows if r["fiscal_year"] > fy - HISTORY_YEARS]
    _, rule = _reinvestment_default(recent, SPECS_BY_KEY["reinvestment_rate"], "")
    return rule != 2


def _sbc_default(recent: list[dict], spec: Spec, span: str) -> Default:
    """Total stock-based compensation / total revenue over the years of the
    last three that have both lines; not available when none has it."""
    used = [r for r in recent if r.get("share_based_compensation") is not None
            and r.get("revenue")]
    if not used:
        return Default(None, "not available: the filings tag no stock-based compensation "
                             f"(ShareBasedCompensation or AllocatedShareBasedCompensationExpense) "
                             f"in {span}; the DCF needs a share only where stock pay is a "
                             "separate line (the switch off, or depreciation untagged)")
    sbc, rev = sum(r["share_based_compensation"] for r in used), sum(r["revenue"] for r in used)
    s = sbc / rev
    note = "" if _clip(s, spec) == s else f", {_pct(s)} kept within the slider range"
    return Default(_clip(s, spec), f"stock-based compensation {_m(sbc)} / revenue {_m(rev)}, "
                                   f"{_span([r['fiscal_year'] for r in used])}{note}")


def _debt(r: dict | None) -> float | None:
    if not r or r.get("long_term_debt") is None or r.get("short_term_debt") is None:
        return None
    return r["long_term_debt"] + r["short_term_debt"]


def _beta_default(m: Market, spec: Spec) -> Default:
    b = m.beta
    who = m.ticker or "this company"
    if b is None or not b.months:
        return Default(DEFAULT_BETA, f"1, average market risk: no stored monthly closes of {who} "
                                     f"and {MARKET_SYMBOL} to estimate it from")
    if b.value is None:
        return Default(DEFAULT_BETA, f"1, average market risk: {b.reason(who)}")
    note = "" if _clip(b.value, spec) == b.value else f", {b.value:.2f} kept within the slider range"
    return Default(_clip(b.value, spec),
                   f"{len(b.months)} monthly returns of {who} on {MARKET_SYMBOL}, "
                   f"{b.months[0]} to {b.months[-1]}: covariance {b.covariance:.6f} / variance "
                   f"{b.variance:.6f} = {b.value:.2f}{note}")


def switched_beta_default(inputs: "Inputs", adjusted: bool = False, total: bool = False) -> Default:
    """The beta slider's default under the DCF card's two beta switches: the
    regression on monthly price returns (the default) or, with `total`, on
    monthly total returns with dividends reinvested at the ex-date close
    (both the stock's and SPY's, from mart.total_return_index); with
    `adjusted`, Blume-adjusted (blume_default)."""
    if not total:
        return blume_default(inputs) if adjusted else inputs.defaults["beta"]
    spec = SPECS_BY_KEY["beta"]
    raw = _beta_default(Market(ticker=inputs.ticker, beta=inputs.beta_fit_total), spec)
    raw = Default(raw.value, "total returns (dividends reinvested): " + raw.how)
    b = inputs.beta_fit_total
    if not adjusted or b is None or b.value is None:
        return raw
    v = blume(b.value)
    note = "" if _clip(v, spec) == v else f", {v:.2f} kept within the slider range"
    return Default(_clip(v, spec),
                   f"Blume-adjusted: {BLUME_WEIGHT:g} x regression beta on total returns "
                   f"{b.value:.2f} + {BLUME_PRIOR:g} = {v:.2f}{note} (the regression: "
                   f"{len(b.months)} monthly total returns of {inputs.ticker} on {MARKET_SYMBOL}, "
                   f"{b.months[0]} to {b.months[-1]})")


def blume_default(inputs: "Inputs") -> Default:
    """The beta default with the DCF card's Blume switch on: 0.67 x the
    regression beta + 0.33, within the slider's range. Without a regression
    the default stays at 1, which the adjustment leaves at 1."""
    raw = inputs.defaults["beta"]
    b = inputs.beta_fit
    if b is None or b.value is None:
        return Default(raw.value, raw.how + "; the Blume adjustment needs a regression and "
                                            "leaves a beta of 1 at 1")
    spec = SPECS_BY_KEY["beta"]
    v = blume(b.value)
    note = "" if _clip(v, spec) == v else f", {v:.2f} kept within the slider range"
    return Default(_clip(v, spec),
                   f"Blume-adjusted: {BLUME_WEIGHT:g} x regression beta {b.value:.2f} + "
                   f"{BLUME_PRIOR:g} = {v:.2f}{note} (the regression: {len(b.months)} monthly "
                   f"returns of {inputs.ticker} on {MARKET_SYMBOL}, {b.months[0]} to "
                   f"{b.months[-1]})")


def _cost_of_debt_default(rows: list[dict], m: Market, spec: Spec) -> Default:
    last = rows[-1]
    fy = last["fiscal_year"]
    interest = last.get("interest_expense")
    if interest is None:
        if m.risk_free is None:
            return Default(None, f"not available: FY{fy} has no interest expense line and no "
                                 "Treasury yield is stored")
        return Default(_clip(m.risk_free + DEBT_SPREAD, spec),
                       f"interest expense not tagged in FY{fy}, so 10-year Treasury "
                       f"{_pct2(m.risk_free)} + {_pct2(DEBT_SPREAD)}, a stated spread not from the "
                       "filings")
    d1 = _debt(last)
    if d1 is None:
        return Default(None, f"not available: FY{fy} has no long-term or short-term debt line")
    prev = next((r for r in rows if r["fiscal_year"] == fy - 1), None)
    d0 = _debt(prev)
    avg = d1 if d0 is None else (d0 + d1) / 2
    if avg <= 0:
        if m.risk_free is None:
            return Default(None, f"not available: no debt in FY{fy} and no Treasury yield stored")
        return Default(_clip(m.risk_free + DEBT_SPREAD, spec),
                       f"no debt on the FY{fy} balance sheet, so 10-year Treasury "
                       f"{_pct2(m.risk_free)} + {_pct2(DEBT_SPREAD)}, a stated spread")
    kd = interest / avg
    over = (f"FY{fy} debt {_m(d1)} (FY{fy - 1} debt not available)" if d0 is None else
            f"average debt {_m(avg)} (FY{fy - 1} {_m(d0)}, FY{fy} {_m(d1)})")
    note = "" if _clip(kd, spec) == kd else f", {_pct(kd)} kept within the slider range"
    return Default(_clip(kd, spec), f"interest expense {_m(interest)} / {over}, FY{fy}{note}")


def _debt_weight_default(last: dict, m: Market, spec: Spec) -> Default:
    fy = last["fiscal_year"]
    d = _debt(last)
    if d is None:
        return Default(None, f"not available: FY{fy} has no long-term or short-term debt line")
    if m.price is not None and m.shares is not None:
        e = m.price * m.shares
        how = (f"debt {_m(d)} / (debt + market value of equity {_m(e)}: {m.shares / 1e6:,.0f}m "
               f"shares x ${m.price:,.2f} close on {m.price_date}), FY{fy} debt")
    else:
        e = last.get("equity")
        if e is None or e <= 0:
            what = "not tagged" if e is None else f"negative ({_m(e)})"
            return Default(None, f"not available: no stored price, and FY{fy} book equity is "
                                 f"{what}; set a debt weight to run the DCF")
        how = (f"no stored price, so book values: debt {_m(d)} / (debt + book equity {_m(e)}), "
               f"FY{fy}")
    w = d / (d + e)
    note = "" if _clip(w, spec) == w else f", {_pct(w)} kept within the slider range"
    return Default(_clip(w, spec), how + note)


def defaults_from_filings(rows: list[dict], market: Market | None = None) -> dict[str, Default]:
    """Default assumptions from a company's fiscal-year rows (mart.fundamentals_wide
    columns plus revenue_growth and revenue_cagr_3y), oldest first, and the
    market data the WACC needs (none given: no price, no closes, no yield)."""
    market = market or Market()
    out: dict[str, Default] = {}
    if not rows:
        return {s.key: Default(None, "no fiscal year in the stored data") for s in SPECS}
    last = rows[-1]
    fy = last["fiscal_year"]
    recent = [r for r in rows if r["fiscal_year"] > fy - HISTORY_YEARS]
    span = f"FY{recent[0]['fiscal_year']}-FY{fy}" if len(recent) > 1 else f"FY{fy}"

    spec = SPECS_BY_KEY["revenue_growth"]
    if last.get("revenue_cagr_3y") is not None:
        g, how = last["revenue_cagr_3y"], f"revenue growth per year over FY{fy - 3}-FY{fy}"
    elif last.get("revenue_growth") is not None:
        g, how = last["revenue_growth"], f"revenue growth in FY{fy} (three-year history not available)"
    else:
        g = how = None
    if g is None:
        out[spec.key] = Default(None, "not available: revenue is missing for FY"
                                      f"{fy} or the year before")
    else:
        note = "" if _clip(g, spec) == g else f", {_pct(g)} kept within the slider range"
        out[spec.key] = Default(_clip(g, spec), f"{how}{note}")

    spec = SPECS_BY_KEY["operating_margin"]
    used = [r for r in recent if r.get("operating_income") is not None and r.get("revenue")]
    if used:
        oi, rev = sum(r["operating_income"] for r in used), sum(r["revenue"] for r in used)
        yrs = f"FY{used[0]['fiscal_year']}-FY{used[-1]['fiscal_year']}" if len(used) > 1 \
            else f"FY{used[0]['fiscal_year']}"
        m = oi / rev
        note = "" if _clip(m, spec) == m else ", kept within the slider range"
        out[spec.key] = Default(_clip(m, spec), f"operating income {_m(oi)} / revenue {_m(rev)}, "
                                                f"{yrs}{note}")
    else:
        out[spec.key] = Default(None, "not available: the filings have no operating income "
                                      f"or revenue line in {span}; set a margin to run the DCF")

    spec = SPECS_BY_KEY["tax_rate"]
    tax, pre = last.get("income_tax"), last.get("pretax_income")
    if tax is not None and pre is not None and pre > 0:
        t = tax / pre
        note = "" if _clip(t, spec) == t else f", {_pct(t)} kept within the slider range"
        out[spec.key] = Default(_clip(t, spec),
                                f"income tax {_m(tax)} / income before tax {_m(pre)}, FY{fy}{note}")
    else:
        out[spec.key] = Default(STATUTORY_TAX, f"21% US federal rate: FY{fy} has no pre-tax "
                                               "profit or no tax line to compute an effective rate")

    spec = SPECS_BY_KEY["reinvestment_rate"]
    out[spec.key], rule = _reinvestment_default(recent, spec, span)
    spec = SPECS_BY_KEY["working_capital_rate"]
    out[spec.key] = _working_capital_default(recent, rule, spec, span)
    out["beta"] = _beta_default(market, SPECS_BY_KEY["beta"])
    out["cost_of_debt"] = _cost_of_debt_default(rows, market, SPECS_BY_KEY["cost_of_debt"])
    out["debt_weight"] = _debt_weight_default(last, market, SPECS_BY_KEY["debt_weight"])

    out["sbc_rate"] = _sbc_default(recent, SPECS_BY_KEY["sbc_rate"], span)
    out["equity_risk_premium"] = Default(DEFAULT_ERP, "5%, a common round assumption (not from "
                                                      "the filings); adjust it")
    out["terminal_growth"] = Default(DEFAULT_TERMINAL_GROWTH, "2.5%, about long-run nominal growth "
                                                              "of the economy; adjust it")
    out["ronic"] = _ronic_default(out, market, SPECS_BY_KEY["ronic"])
    m = out["operating_margin"].value
    out["terminal_margin"] = (
        Default(m, "the operating margin default: the fade holds the margin unless this is moved; "
                   "used only with the fade switch on") if m is not None else
        Default(None, "not available until the operating margin is set; it follows it"))
    return out


def _ronic_default(out: dict[str, Default], m: Market, spec: Spec) -> Default:
    """RONIC = the WACC at the default sliders (synthetic debt switch off):
    new capital after year five earns its cost, so growth adds no value."""
    keys = ("tax_rate", "beta", "equity_risk_premium", "cost_of_debt", "debt_weight")
    need = [SPECS_BY_KEY[k].label.lower() for k in keys if out[k].value is None]
    if m.risk_free is None:
        need.insert(0, "the 10-year Treasury yield")
    if need:
        return Default(None, "the WACC once " + ", ".join(need) + " has a value; until then "
                             "RONIC follows the WACC")
    w = Assumptions(revenue_growth=0.0, operating_margin=0.0, reinvestment_rate=0.0,
                    risk_free=m.risk_free, terminal_growth=0.0,
                    **{k: out[k].value for k in keys}).wacc
    note = "" if _clip(w, spec) == w else f", {_pct(w)} kept within the slider range"
    return Default(_clip(w, spec), f"the WACC at the default sliders, {_pct2(w)}: new capital earns "
                                   f"what it costs, so terminal growth adds no value{note}")


def _median(xs: list[float]) -> float:
    return percentile(xs, 0.5)


def ri_defaults_from_filings(rows: list[dict], market: Market | None = None) -> dict[str, Default]:
    """Residual income defaults from a company's fiscal-year rows (oldest
    first; mart.fundamentals_wide columns plus each year's stored ROE) and the
    market data the cost of equity needs."""
    market = market or Market()
    if not rows:
        return {s.key: Default(None, "no fiscal year in the stored data") for s in RI_SPECS}
    out: dict[str, Default] = {}
    last = rows[-1]
    fy = last["fiscal_year"]

    spec = RI_SPECS_BY_KEY["roe"]
    roes = [(r["fiscal_year"], r["roe"]) for r in rows if r.get("roe") is not None]
    if roes:
        m = _median([v for _, v in roes])
        note = "" if _clip(m, spec) == m else f", {_pct(m)} kept within the slider range"
        out["roe"] = Default(_clip(m, spec), f"median of {len(roes)} yearly ROEs (net income / "
                                             f"average equity), {_span([y for y, _ in roes])}{note}")
    else:
        out["roe"] = Default(None, "not available: no stored year has both net income and two "
                                   "balance sheets of equity; set an ROE to run the model")

    spec = RI_SPECS_BY_KEY["payout_ratio"]
    recent = [r for r in rows if r["fiscal_year"] > fy - HISTORY_YEARS]
    used = [r for r in recent if r.get("dividends_paid") is not None and r.get("net_income") is not None]
    if not used:
        lack = "dividends paid" if all(r.get("net_income") is not None for r in recent) else \
            "dividends paid or net income"
        out["payout_ratio"] = Default(None, f"not available: the filings do not tag {lack} in "
                                            f"{_span([r['fiscal_year'] for r in recent])}; set a "
                                            "payout ratio to run the model")
    else:
        div, ni = sum(r["dividends_paid"] for r in used), sum(r["net_income"] for r in used)
        yrs = _span([r["fiscal_year"] for r in used])
        if ni <= 0:
            out["payout_ratio"] = Default(None, f"not available: net income {_m(ni)} is not "
                                                f"positive in {yrs}; set a payout ratio")
        else:
            p = div / ni
            note = "" if _clip(p, spec) == p else f", {_pct(p)} kept within the slider range"
            how = f"dividends paid {_m(div)} / net income {_m(ni)}, {yrs}{note}"
            bb = [r["buybacks"] for r in used if r.get("buybacks") is not None]
            if len(bb) == len(used) and sum(bb) > 0:
                how += (f"; buybacks of {_m(sum(bb))} returned more, (dividends + buybacks) / net "
                        f"income = {_pct((div + sum(bb)) / ni)}")
            out["payout_ratio"] = Default(_clip(p, spec), how)

    spec = RI_SPECS_BY_KEY["cost_of_equity"]
    beta = _beta_default(market, SPECS_BY_KEY["beta"])
    if market.risk_free is None:
        out["cost_of_equity"] = Default(None, "not available: no 10-year Treasury yield is stored")
    else:
        ke = market.risk_free + beta.value * DEFAULT_ERP
        note = "" if _clip(ke, spec) == ke else f", {_pct(ke)} kept within the slider range"
        out["cost_of_equity"] = Default(
            _clip(ke, spec), f"10-year Treasury {_pct2(market.risk_free)} + beta {beta.value:.2f} x "
                             f"equity risk premium {_pct2(DEFAULT_ERP)} = {_pct2(ke)}{note}. Beta: "
                             f"{beta.how}")
    out["fade"] = Default(DEFAULT_FADE, "20% a year, a round assumption (not from the filings); "
                                        "adjust it")
    return out


_ROWS_SQL = """
SELECT f.*,
       max(r.value) FILTER (WHERE r.ratio = 'revenue_growth')  AS revenue_growth,
       max(r.value) FILTER (WHERE r.ratio = 'revenue_cagr_3y') AS revenue_cagr_3y,
       max(r.value) FILTER (WHERE r.ratio = 'roe')             AS roe
FROM mart.fundamentals_wide f
LEFT JOIN mart.ratios r ON r.ticker = f.ticker AND r.fiscal_year = f.fiscal_year
WHERE f.ticker = ?
GROUP BY ALL
ORDER BY f.fiscal_year
"""


def risk_free_rate(con) -> tuple[float, str] | None:
    """Latest stored 10-year Treasury par yield, as a fraction, and its date."""
    row = con.execute("SELECT arg_max(yield_pct, date), max(date) FROM raw.treasury_yields "
                      "WHERE tenor = '10 Yr'").fetchone()
    if row is None or row[0] is None:
        return None
    return row[0] / 100, str(row[1])


def latest_close_date(con) -> str | None:
    """Date of the latest stored stock or ETF close (crypto trades at weekends
    and on holidays, so it is left out)."""
    row = con.execute("SELECT max(date) FROM raw.prices "
                      "WHERE asset_class IN ('stock', 'etf')").fetchone()
    return str(row[0]) if row and row[0] is not None else None


def business_days_between(earlier: str, later: str) -> int:
    """Bond market business days after `earlier` up to and including `later`
    (Monday to Friday less the SIFMA holidays of bond_calendar.py): Tuesday
    2026-12-01 to Tuesday 2026-12-15 is 10, and Monday 2026-12-21 to
    Wednesday 2027-01-06 is 10 because Christmas and New Year's Day are
    skipped."""
    return bond_calendar.business_days_between(earlier, later)


def risk_free_note(rate: float | None, rate_date: str | None,
                   close_date: str | None) -> tuple[str, bool]:
    """The sentence the DCF and residual income cards show about the
    risk-free rate, and whether the rate is stale."""
    if rate is None or rate_date is None:
        return "No 10-year Treasury yield is stored, so there is no risk-free rate.", False
    head = f"Risk-free rate: 10-year Treasury par yield {rate * 100:.2f}% of {rate_date}"
    if close_date is None:
        return head + " (no stored close to measure its age against).", False
    age = business_days_between(rate_date, close_date)
    days = f"{age} business day{'' if age == 1 else 's'}"
    if age > STALE_RATE_BUSINESS_DAYS:
        return (f"{head}. Stale: {days} older than the latest stored close of {close_date} "
                f"(the limit is {STALE_RATE_BUSINESS_DAYS}), so a Treasury curve file is "
                f"missing; fetch the curves (python -m equity_desk.fetch --treasury-only) "
                "before relying on this value."), True
    return f"{head}, {days} before the latest stored close of {close_date}.", False


def stored_closes(con, symbol: str) -> list[tuple[str, float]]:
    """(ISO date, close) of every stored day of one symbol, oldest first."""
    return [(str(d), c) for d, c in con.execute(
        "SELECT date, close FROM raw.prices WHERE symbol = ? ORDER BY date", [symbol]).fetchall()]


def diluted_shares(con, ticker: str, fiscal_year: int | None) -> tuple[float, str, float] | None:
    """(diluted weighted average shares on the close's basis, accession, split
    factor) of one fiscal year: the stored count times the splits dated after
    the 10-K it comes from was filed, since a 10-K filed after a split
    already reports on the new basis (as the P/E's diluted EPS)."""
    if fiscal_year is None:
        return None
    row = con.execute("SELECT value, accession, filed FROM staging.fundamentals WHERE ticker = ? "
                      "AND fiscal_year = ? AND concept = 'shares_diluted'",
                      [ticker, fiscal_year]).fetchone()
    if row is None or row[0] is None:
        return None
    factor = split_factor(stored_splits(con, ticker), str(row[2]))
    return row[0] * factor, row[1], factor


def company_inputs(con, ticker: str) -> Inputs:
    cur = con.execute(_ROWS_SQL, [ticker])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    name, sic = con.execute("SELECT name, sic FROM raw.companies WHERE ticker = ?", [ticker]).fetchone()
    shares = con.execute("SELECT shares, as_of FROM raw.shares_outstanding WHERE ticker = ?",
                         [ticker]).fetchone()
    price = con.execute("SELECT arg_max(close, date), max(date) FROM raw.prices "
                        "WHERE symbol = ? AND asset_class = 'stock'", [ticker]).fetchone()
    rf = risk_free_rate(con)
    last = rows[-1] if rows else {}
    # The stored closes are restated for every later split, so a cover-page
    # count dated before a split is put on their basis.
    factor = split_factor(stored_splits(con, ticker), str(shares[1])) if shares else 1.0
    if shares:
        shares = (shares[0] * factor, shares[1])
    base, missing = make_base(last, shares[0] if shares else None)
    lines = (bridge.lines(bridge.facts_for(con, ticker, last["fiscal_year"]))
             if last.get("fiscal_year") is not None else [])
    price_value = price[0] if price and price[0] is not None else None
    price_date = str(price[1]) if price and price[1] is not None else None
    stock = stored_closes(con, ticker) if price_value is not None else []
    beta = estimate_beta(stock, stored_closes(con, MARKET_SYMBOL)) if stock else None
    # The month-end value of the total return index stands in for the close,
    # so the same regression gives the beta on total returns.
    from .dividends import stored_index
    stock_tr = stored_index(con, ticker) if stock else []
    beta_total = estimate_beta(stock_tr, stored_index(con, MARKET_SYMBOL)) if stock_tr else None
    diluted = diluted_shares(con, ticker, last.get("fiscal_year"))
    market = Market(ticker=ticker, risk_free=rf[0] if rf else None, price=price_value,
                    price_date=price_date, shares=shares[0] if shares else None, beta=beta)
    return Inputs(ticker=ticker, name=name, sic=sic, fiscal_year=last.get("fiscal_year"),
                  base=base, missing_base=missing,
                  shares_as_of=shares[1] if shares else None,
                  price=price_value, price_date=price_date,
                  risk_free=rf[0] if rf else None, risk_free_date=rf[1] if rf else None,
                  defaults=defaults_from_filings(rows, market), beta_fit=beta,
                  beta_fit_total=beta_total,
                  shares_split_factor=factor, history=filed_history(rows),
                  shares=shares[0] if shares else None, book_equity=last.get("equity"),
                  ri_defaults=ri_defaults_from_filings(rows, market), bridge=lines,
                  latest_close_date=latest_close_date(con),
                  diluted_shares=diluted[0] if diluted else None,
                  diluted_fiscal_year=last.get("fiscal_year") if diluted else None,
                  diluted_accession=diluted[1] if diluted else None,
                  diluted_split_factor=diluted[2] if diluted else 1.0,
                  sbc_in_margin=sbc_in_margin(rows), record=three_year_record(rows),
                  share_classes=cover_share_classes(con, ticker),
                  da_share=da_share_default(rows),
                  credit=credit.latest_rating(con, ticker, last.get("fiscal_year")))
