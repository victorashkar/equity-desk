"""Valuation: a five-year free cash flow DCF, a discount rate by terminal growth
sensitivity grid, and a peer-multiples cross-check.

The DCF, step by step (year t = 1..5 after the latest fiscal year, year 0):

    revenue_t       = revenue_0 x (1 + g)^t
    NOPAT_t         = revenue_t x operating margin x (1 - tax rate)
    reinvestment_t  = NOPAT_t x reinvestment rate
    FCF_t           = NOPAT_t - reinvestment_t
    discount rate r = 10-year Treasury yield + equity risk premium
    PV_t            = FCF_t / (1 + r)^t
    terminal value  = FCF_5 x (1 + g_T) / (r - g_T)       (at the end of year 5)
    enterprise value = sum of PV_t + terminal value / (1 + r)^5
    equity value    = enterprise value - (long-term + short-term debt) + cash
    value per share = equity value / shares outstanding (cover page)

Cash flows are assumed to arrive at the end of each year. The terminal value
keeps the year-5 reinvestment rate. The discount rate is the cost of equity
of a company with average market risk (beta 1) and is applied to the cash flow
of the whole firm, a simplification stated in docs/HOW_IT_WORKS.md.

Every default comes from the filings (or, for the risk-free rate, from the
stored Treasury curve) by a stated rule. When an input the rule needs is
missing the default is None, the app says why, and the DCF runs only once the
user sets that assumption. Nothing is filled with zero or guessed.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

YEARS = 5
DEFAULT_ERP = 0.05
DEFAULT_TERMINAL_GROWTH = 0.025
STATUTORY_TAX = 0.21            # US federal corporate rate since 2018
HISTORY_YEARS = 3               # margin and reinvestment use up to the last 3 fiscal years
# Grid steps around the base case: discount rate +-0.5 and +-1 point, terminal
# growth +-0.5 and +-1 point. The centre cell is the base case itself.
RATE_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
GROWTH_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
FINANCE_SIC_PREFIXES = ("60", "61", "62", "63", "64", "67")


@dataclass(frozen=True)
class Spec:
    """One assumption: its slider range (fractions) and plain-English meaning."""
    key: str
    label: str
    low: float
    high: float
    step: float
    explain: str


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
         "Share of operating profit paid as income tax. Default: income tax / income "
         "before tax in the latest fiscal year; the 21% US federal rate if that year "
         "had no pre-tax profit or no tax line."),
    Spec("reinvestment_rate", "Reinvestment rate", 0.0, 0.90, 0.01,
         "Share of after-tax operating profit put back into the business (capital "
         "expenditure beyond depreciation) instead of being free cash flow. Default: "
         "(capex - depreciation) / after-tax operating profit over the last three "
         "fiscal years, kept within the slider range."),
    Spec("equity_risk_premium", "Equity risk premium", 0.02, 0.09, 0.0025,
         "Extra yearly return investors ask for holding shares instead of Treasury "
         "bonds. It cannot be read from a filing; 5% is a common round assumption. "
         "Added to the 10-year Treasury yield to give the discount rate."),
    Spec("terminal_growth", "Terminal growth", 0.0, 0.04, 0.0025,
         "Growth of free cash flow every year after year five, forever. It should not "
         "exceed long-run growth of the economy; default 2.5%. Must be below the "
         "discount rate."),
)
SPECS_BY_KEY = {s.key: s for s in SPECS}


@dataclass(frozen=True)
class Assumptions:
    revenue_growth: float
    operating_margin: float
    tax_rate: float
    reinvestment_rate: float
    risk_free: float
    equity_risk_premium: float
    terminal_growth: float

    @property
    def discount_rate(self) -> float:
        return self.risk_free + self.equity_risk_premium


@dataclass(frozen=True)
class Base:
    """Year-0 figures the DCF starts from."""
    revenue: float
    total_debt: float
    cash: float
    shares: float


@dataclass(frozen=True)
class Year:
    t: int
    revenue: float
    nopat: float
    reinvestment: float
    fcf: float
    discount_factor: float
    pv: float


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

    @property
    def terminal_share(self) -> float:
        """Share of enterprise value that comes from after year five."""
        return self.pv_terminal / self.enterprise_value if self.enterprise_value else float("nan")


def dcf(base: Base, a: Assumptions, discount_rate: float | None = None,
        terminal_growth: float | None = None) -> DCFResult:
    """Value the company on these assumptions. discount_rate and terminal_growth
    override the ones in `a` (the sensitivity grid uses that)."""
    r = a.discount_rate if discount_rate is None else discount_rate
    g_t = a.terminal_growth if terminal_growth is None else terminal_growth
    if r <= g_t:
        raise ValueError(f"discount rate {r:.2%} must be above terminal growth {g_t:.2%}")
    years, revenue = [], base.revenue
    for t in range(1, YEARS + 1):
        revenue = revenue * (1 + a.revenue_growth)
        nopat = revenue * a.operating_margin * (1 - a.tax_rate)
        reinvest = nopat * a.reinvestment_rate
        fcf = nopat - reinvest
        df = 1 / (1 + r) ** t
        years.append(Year(t, revenue, nopat, reinvest, fcf, df, fcf * df))
    pv_fcf = sum(y.pv for y in years)
    tv = years[-1].fcf * (1 + g_t) / (r - g_t)
    pv_tv = tv * years[-1].discount_factor
    ev = pv_fcf + pv_tv
    equity = ev - base.total_debt + base.cash
    return DCFResult(years, r, g_t, pv_fcf, tv, pv_tv, ev, equity, equity / base.shares)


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
    """Value per share for each discount rate (rows) and terminal growth (columns)
    around the base case. A cell where the rate does not exceed growth is None."""
    rates = [a.discount_rate + s for s in rate_steps]
    growths = [a.terminal_growth + s for s in growth_steps]
    values = [[dcf(base, a, r, g).per_share if r > g else None for g in growths] for r in rates]
    return Grid(rates, growths, values)


# ---------------------------------------------------------------- inputs from the warehouse

@dataclass(frozen=True)
class Default:
    value: float | None
    how: str            # how it was derived, with the figures used, or why it is missing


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

    @property
    def is_financial(self) -> bool:
        return (self.sic or "").startswith(FINANCE_SIC_PREFIXES)

    def assumptions(self, overrides: dict[str, float | None] | None = None) -> Assumptions | None:
        """Defaults with the user's values on top; None if any is still missing."""
        vals = {k: d.value for k, d in self.defaults.items()}
        vals.update({k: v for k, v in (overrides or {}).items() if v is not None})
        if self.risk_free is None or any(vals.get(s.key) is None for s in SPECS):
            return None
        return Assumptions(risk_free=self.risk_free, **{s.key: vals[s.key] for s in SPECS})


def _clip(x: float, spec: Spec) -> float:
    return min(max(x, spec.low), spec.high)


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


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


def _reinvestment_default(recent: list[dict], spec: Spec, span: str) -> Default:
    """Rule 1: (capex - depreciation) / NOPAT over the years that have all four
    lines. Rule 2, only if no year has depreciation tagged: 1 - free cash flow /
    NOPAT, i.e. the part of after-tax operating profit that did not come out
    as free cash flow (this also counts working capital)."""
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
                             f"depreciation or operating cash flow) in {span}")
    amount, nopat = sum(u[1] for u in used), sum(u[2] for u in used)
    if nopat <= 0:
        return Default(None, f"not available: after-tax operating profit {_m(nopat)} is not "
                             f"positive in {_span([u[0] for u in used])}")
    rr = amount / nopat if rule == 1 else 1 - amount / nopat
    note = "" if _clip(rr, spec) == rr else f", {_pct(rr)} kept within the slider range"
    yrs = _span([u[0] for u in used])
    if rule == 1:
        how = f"capex - depreciation {_m(amount)} / after-tax operating profit {_m(nopat)}, {yrs}"
    else:
        how = (f"depreciation not tagged, so 1 - free cash flow {_m(amount)} / after-tax "
               f"operating profit {_m(nopat)}, {yrs}")
    return Default(_clip(rr, spec), how + note)


def defaults_from_filings(rows: list[dict]) -> dict[str, Default]:
    """Default assumptions from a company's fiscal-year rows (mart.fundamentals_wide
    columns plus revenue_growth and revenue_cagr_3y), oldest first."""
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
    out[spec.key] = _reinvestment_default(recent, spec, span)

    out["equity_risk_premium"] = Default(DEFAULT_ERP, "5%, a common round assumption (not from "
                                                      "the filings); adjust it")
    out["terminal_growth"] = Default(DEFAULT_TERMINAL_GROWTH, "2.5%, about long-run nominal growth "
                                                              "of the economy; adjust it")
    return out


_ROWS_SQL = """
SELECT f.*,
       max(r.value) FILTER (WHERE r.ratio = 'revenue_growth')  AS revenue_growth,
       max(r.value) FILTER (WHERE r.ratio = 'revenue_cagr_3y') AS revenue_cagr_3y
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
    needed = {"revenue": last.get("revenue"), "long_term_debt": last.get("long_term_debt"),
              "short_term_debt": last.get("short_term_debt"), "cash": last.get("cash"),
              "shares_outstanding": shares[0] if shares else None}
    missing = [k for k, v in needed.items() if v is None]
    base = None if missing else Base(needed["revenue"], needed["long_term_debt"] + needed["short_term_debt"],
                                     needed["cash"], needed["shares_outstanding"])
    return Inputs(ticker=ticker, name=name, sic=sic, fiscal_year=last.get("fiscal_year"),
                  base=base, missing_base=missing,
                  shares_as_of=shares[1] if shares else None,
                  price=price[0] if price and price[0] is not None else None,
                  price_date=str(price[1]) if price and price[1] is not None else None,
                  risk_free=rf[0] if rf else None, risk_free_date=rf[1] if rf else None,
                  defaults=defaults_from_filings(rows))


# ---------------------------------------------------------------- peer multiples

@dataclass(frozen=True)
class PeerCheck:
    peers: list[dict]                  # ticker, name, sic, pe, ev_ebit
    basis: str                         # which peers and why
    median_pe: float | None
    median_ev_ebit: float | None
    value_from_pe: float | None        # per share
    value_from_ev_ebit: float | None   # per share


def _median_positive(xs) -> float | None:
    xs = [x for x in xs if x is not None and x > 0]
    return statistics.median(xs) if xs else None


def peer_check(con, inputs: Inputs) -> PeerCheck:
    """Apply the median P/E and EV/EBIT of priced peers to this company's own
    diluted EPS and operating income. Peers are companies with a stored price in
    the same 2-digit SIC group; if there are none, all other priced companies,
    and the basis says they are not industry peers. Negative multiples (losses)
    are left out of the medians."""
    cur = con.execute("SELECT v.ticker, c.name, c.sic, v.pe, v.ev_ebit FROM mart.valuation_snapshot v "
                      "JOIN raw.companies c USING (ticker) WHERE v.ticker <> ? ORDER BY v.ticker",
                      [inputs.ticker])
    priced = [dict(zip(("ticker", "name", "sic", "pe", "ev_ebit"), r)) for r in cur.fetchall()]
    same = [p for p in priced if (p["sic"] or "")[:2] == (inputs.sic or "")[:2]]
    if same:
        peers, basis = same, f"priced companies in SIC group {inputs.sic[:2]} (same industry group)"
    else:
        peers = priced
        basis = (f"no other priced company shares SIC group {(inputs.sic or '')[:2]}, so all "
                 f"{len(priced)} other priced companies are used; they are not industry peers")
    med_pe = _median_positive(p["pe"] for p in peers)
    med_ev = _median_positive(p["ev_ebit"] for p in peers)
    own = con.execute("SELECT eps_diluted, operating_income FROM mart.fundamentals_wide "
                      "WHERE ticker = ? ORDER BY fiscal_year DESC LIMIT 1", [inputs.ticker]).fetchone()
    eps, ebit = own if own else (None, None)
    v_pe = med_pe * eps if med_pe is not None and eps is not None and eps > 0 else None
    v_ev = None
    if med_ev is not None and ebit is not None and ebit > 0 and inputs.base is not None:
        v_ev = (med_ev * ebit - inputs.base.total_debt + inputs.base.cash) / inputs.base.shares
    return PeerCheck(peers, basis, med_pe, med_ev, v_pe, v_ev)

