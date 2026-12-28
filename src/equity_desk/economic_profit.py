"""Return on capital against the cost of capital (mart.economic_profit, issue 154).

Growth adds value only when the capital it needs earns more than it costs.
Two measures say whether it does:

    ROIC             = NOPAT / average invested capital
                       NOPAT = operating income x (1 - income tax / income before tax)
                       invested capital = equity + long-term debt + short-term debt - cash
    economic profit  = (ROIC - WACC) x average invested capital
                     = NOPAT - WACC x average invested capital

The WACC of each fiscal year is the one the DCF (valuation.py) would have
taken by default at that year end, from data dated on or before it: the
10-year Treasury of that day or the last before, the beta of the 60 monthly
returns up to it (1 when fewer are stored), interest over average debt, the
year's tax rate and the debt weight on the close and cover-page count known
by then. The mart's header lists the rules; `dcf_wacc_at` reruns them through
the DCF's own functions so the tests can hold the two together.

The DCF card's growth check turns the sliders into the return on new capital
they imply. In every explicit year the DCF reinvests

    reinvestment_t = NOPAT_t x reinvestment rate + w x (revenue_t - revenue_t-1)

and NOPAT grows with revenue at g, so next year's NOPAT is higher by
g x NOPAT_t. Dividing the two:

    return on new capital = (NOPAT_t+1 - NOPAT_t) / reinvestment_t = g / R
    R = reinvestment rate + w x g / ((1 + g) x operating margin x (1 - tax rate))

R is the share of NOPAT reinvested (capex beyond depreciation, plus working
capital), the same in every year because revenue and NOPAT grow together.
This is the identity growth = reinvestment rate x return on new capital,
solved for the return. A DCF asking for 10% growth on 15% reinvestment says
each new dollar earns 67% a year; if the company's own ROIC has been 12%, the
sliders ask for growth its returns cannot fund. The card says so when the
implied return is more than twice or less than half the company's median
ROIC (`FLAG_HIGH`, `FLAG_LOW`).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from . import valuation as val

# The implied return on new capital is flagged when it is more than FLAG_HIGH
# times or less than FLAG_LOW times the company's median ROIC.
FLAG_HIGH = 2.0
FLAG_LOW = 0.5
# Within this of zero the reinvestment share counts as zero (no new capital).
ZERO = 1e-12

COLUMNS = (
    "ticker", "fiscal_year", "period_end", "sic",
    "operating_income", "income_tax", "pretax_income", "effective_tax_rate", "nopat",
    "equity", "long_term_debt", "short_term_debt", "cash", "total_debt",
    "invested_capital", "invested_capital_prev", "average_invested_capital",
    "roic", "roic_reason", "risk_free", "risk_free_date",
    "beta", "beta_source", "beta_regression", "beta_months", "beta_first_month",
    "beta_last_month", "beta_last_close", "equity_risk_premium", "cost_of_equity",
    "interest_expense", "average_debt", "cost_of_debt", "cost_of_debt_source", "tax_rate",
    "after_tax_cost_of_debt", "close", "close_date", "shares", "shares_as_of", "shares_filed",
    "shares_accession", "split_factor", "market_equity", "equity_basis", "debt_weight",
    "wacc", "wacc_reason", "spread", "economic_profit", "economic_profit_reason",
    "excluded_reason",
)


def rows(con, ticker: str) -> list[dict]:
    """Every fiscal year of mart.economic_profit for one company, oldest first;
    empty when the table is not built."""
    try:
        cur = con.execute(f"SELECT {', '.join(COLUMNS)} FROM mart.economic_profit "
                          "WHERE ticker = ? ORDER BY fiscal_year", [ticker])
    except Exception:            # a warehouse built before mart.economic_profit existed
        return []
    return [dict(zip(COLUMNS, r)) for r in cur.fetchall()]


def fmt_pct(x: float | None, digits: int = 1) -> str:
    return "not available" if x is None else f"{x * 100:.{digits}f}%"


def fmt_usd(x: float | None) -> str:
    if x is None:
        return "not available"
    sign = "-" if x < 0 else ""
    return f"{sign}${abs(x) / 1e6:,.0f}m"


def span(years: list[int]) -> str:
    return f"FY{years[0]}-FY{years[-1]}" if len(years) > 1 else f"FY{years[0]}"


# ---------------------------------------------------------------- the company's own record

@dataclass(frozen=True)
class Record:
    """The company's historical ROIC: the median of every stored year that has
    one, and the latest such year."""
    median: float | None
    years: tuple[int, ...]
    latest: float | None
    latest_year: int | None
    reason: str = ""            # why there is no median


def record(rs: list[dict]) -> Record:
    have = [(r["fiscal_year"], r["roic"]) for r in rs if r["roic"] is not None]
    if not have:
        why = next((r["roic_reason"] for r in reversed(rs) if r["roic_reason"]), None)
        return Record(None, (), None, None,
                      why or "no fiscal year in mart.economic_profit")
    return Record(statistics.median(v for _, v in have), tuple(y for y, _ in have),
                  have[-1][1], have[-1][0])


# ---------------------------------------------------------------- the DCF's implied return

@dataclass(frozen=True)
class NewCapital:
    """The return on new capital the DCF's assumptions imply (g / R), or None
    with the reason."""
    growth: float                       # g, revenue growth per year
    nopat_margin: float                 # operating margin x (1 - tax rate)
    reinvestment_rate: float            # the slider: capex beyond depreciation / NOPAT
    working_capital_share: float | None  # w x g / ((1 + g) x NOPAT margin)
    reinvestment_share: float | None    # R: everything reinvested / NOPAT
    value: float | None                 # g / R
    reason: str = ""
    unbounded: bool = False             # growth with no (or negative) reinvestment


def implied_return(a: val.Assumptions) -> NewCapital:
    """The return on each new dollar the DCF reinvests: next year's NOPAT
    increase over this year's reinvestment, which is g / R in every explicit
    year (module notes)."""
    g = a.revenue_growth
    nm = a.operating_margin * (1 - a.tax_rate)
    if nm <= 0:
        return NewCapital(g, nm, a.reinvestment_rate, None, None, None,
                          f"the after-tax operating margin is {fmt_pct(nm)}, not positive, so "
                          "there is no NOPAT for growth to add to")
    wc = a.working_capital_rate * g / ((1 + g) * nm)
    r = a.reinvestment_rate + wc
    if abs(r) <= ZERO:
        if abs(g) <= ZERO:
            return NewCapital(g, nm, a.reinvestment_rate, wc, 0.0, None,
                              "no growth and nothing reinvested: there is no new capital to "
                              "earn a return on")
        if g > 0:
            return NewCapital(g, nm, a.reinvestment_rate, wc, 0.0, None,
                              f"{fmt_pct(g)} growth with nothing reinvested: NOPAT would grow "
                              "with no new capital, an unbounded return", unbounded=True)
        return NewCapital(g, nm, a.reinvestment_rate, wc, 0.0, None,
                          f"NOPAT shrinks {fmt_pct(-g)} a year with nothing reinvested or "
                          "released: the fall is not tied to any capital")
    if r < 0 and g > 0:
        return NewCapital(g, nm, a.reinvestment_rate, wc, r, None,
                          f"{fmt_pct(g)} growth while capital is taken out ({fmt_pct(r)} of "
                          "NOPAT released): growth with less capital has no finite return",
                          unbounded=True)
    return NewCapital(g, nm, a.reinvestment_rate, wc, r, g / r)


def year_by_year(base: val.Base, a: val.Assumptions) -> list[float]:
    """(NOPAT_t+1 - NOPAT_t) / reinvestment_t for t = 1..4 of a full DCF run,
    the definition the closed form g / R is tested against."""
    ys = val.dcf(base, a).years
    return [(ys[i + 1].nopat - ys[i].nopat) / ys[i].reinvestment for i in range(len(ys) - 1)]


# ---------------------------------------------------------------- the card's check

@dataclass(frozen=True)
class Check:
    implied: NewCapital
    history: Record

    @property
    def ratio(self) -> float | None:
        """Implied return / median ROIC, when both exist and the median is positive."""
        m, v = self.history.median, self.implied.value
        if m is None or v is None or m <= 0:
            return None
        return v / m

    @property
    def flagged(self) -> bool:
        """The sliders ask for growth the company's own returns cannot fund,
        or reinvest far more than the growth needs."""
        if self.implied.unbounded:
            return self.history.median is not None and self.history.median > 0
        q = self.ratio
        return q is not None and (q > FLAG_HIGH or q < FLAG_LOW)

    def funded_growth(self) -> float | None:
        """The growth the same reinvestment would fund at the median ROIC:
        R x median ROIC."""
        r, m = self.implied.reinvestment_share, self.history.median
        return None if r is None or m is None else r * m

    def needed_reinvestment(self) -> float | None:
        """The share of NOPAT the growth needs at the median ROIC: g / median."""
        m = self.history.median
        return None if m is None or m <= 0 else self.implied.growth / m

    def sentence(self) -> str:
        n, h = self.implied, self.history
        if h.median is None:
            med = f"No historical ROIC to compare with: {h.reason}."
        else:
            med = (f"The company's median ROIC is {fmt_pct(h.median)} over {len(h.years)} "
                   f"fiscal year{'s' if len(h.years) != 1 else ''} ({span(list(h.years))}).")
        if n.value is None:
            head = f"No implied return on new capital: {n.reason}."
            if self.flagged:
                return (f"{head} {med} Growth = reinvestment rate x return on new capital, so "
                        f"at {fmt_pct(h.median)} the growth needs {fmt_pct(self.needed_reinvestment())} "
                        "of NOPAT reinvested: the sliders ask for growth the company's own "
                        "returns cannot fund.")
            return f"{head} {med}"
        head = (f"Revenue growth of {fmt_pct(n.growth)} on {fmt_pct(n.reinvestment_share)} of "
                f"NOPAT reinvested implies a return on new capital of {fmt_pct(n.value)} "
                f"({fmt_pct(n.growth)} / {fmt_pct(n.reinvestment_share)}).")
        if h.median is None:
            return f"{head} {med}"
        if h.median <= 0:
            return (f"{head} {med} With a median ROIC that is not positive the company has not "
                    "earned a return on its capital, so there is no ratio to judge the sliders "
                    "by.")
        q = self.ratio
        identity = (f"Growth = reinvestment rate x return on new capital, so at "
                    f"{fmt_pct(h.median)} this reinvestment funds about "
                    f"{fmt_pct(self.funded_growth())} growth, and {fmt_pct(n.growth)} growth "
                    f"needs {fmt_pct(self.needed_reinvestment())} of NOPAT reinvested.")
        if n.value < 0:
            return (f"{head} {med} The sliders reinvest while NOPAT shrinks, so each new dollar "
                    f"loses money, far below what the company earns on its capital. {identity}")
        if q > FLAG_HIGH:
            return (f"{head} {med} That is {q:.1f} times the median, more than {FLAG_HIGH:g}: "
                    f"the sliders ask for growth the company's own returns cannot fund. "
                    f"{identity}")
        if q < FLAG_LOW:
            return (f"{head} {med} That is {q:.2f} times the median, less than {FLAG_LOW:g}: "
                    f"the sliders reinvest far more than the growth needs at the company's own "
                    f"returns. {identity}")
        return (f"{head} {med} That is {q:.2f} times the median, within {FLAG_LOW:g} to "
                f"{FLAG_HIGH:g}: growth and reinvestment are consistent with the company's own "
                "returns.")


def check(a: val.Assumptions, rs: list[dict]) -> Check:
    return Check(implied_return(a), record(rs))


# ---------------------------------------------------------------- the DCF's own rules

def dcf_wacc_at(con, ticker: str, fiscal_year: int) -> float | None:
    """The WACC valuation.defaults_from_filings gives on the data dated on or
    before the fiscal year end: the fiscal-year rows up to it, the 10-year
    yield, close, cover-page count and the beta regression cut at that day.
    The mart's WACC is tested against this."""
    cur = con.execute(val._ROWS_SQL, [ticker])
    cols = [d[0] for d in cur.description]
    rows_ = [dict(zip(cols, r)) for r in cur.fetchall() if r[cols.index("fiscal_year")] <= fiscal_year]
    if not rows_ or rows_[-1]["fiscal_year"] != fiscal_year:
        return None
    end = rows_[-1]["period_end"]
    rf = con.execute("SELECT arg_max(yield_pct, date) FROM raw.treasury_yields WHERE tenor = '10 Yr' "
                     "AND date <= ?", [end]).fetchone()[0]
    price = con.execute("SELECT arg_max(close, date) FROM raw.prices WHERE symbol = ? AND "
                        "asset_class = 'stock' AND date <= ?", [ticker, end]).fetchone()[0]
    sh = con.execute("SELECT shares, as_of FROM staging.stg_cover_shares WHERE ticker = ? AND "
                     "filed <= ? ORDER BY filed DESC, as_of DESC, accession DESC LIMIT 1",
                     [ticker, end]).fetchone()
    shares = None
    if sh is not None:
        from .prices import split_factor, stored_splits
        shares = sh[0] * split_factor(stored_splits(con, ticker), str(sh[1]))
    cut = str(end)
    stock = [c for c in val.stored_closes(con, ticker) if c[0] <= cut] if price is not None else []
    beta = val.estimate_beta(stock, [c for c in val.stored_closes(con, val.MARKET_SYMBOL)
                                     if c[0] <= cut]) if stock else None
    market = val.Market(ticker=ticker, risk_free=None if rf is None else rf / 100, price=price,
                        shares=shares, beta=beta)
    d = val.defaults_from_filings(rows_, market)
    need = ("beta", "cost_of_debt", "debt_weight", "tax_rate", "equity_risk_premium")
    if market.risk_free is None or any(d[k].value is None for k in need):
        return None
    a = val.Assumptions(revenue_growth=0.0, operating_margin=0.0, reinvestment_rate=0.0,
                        risk_free=market.risk_free, terminal_growth=0.0,
                        **{k: d[k].value for k in need})
    return a.wacc
