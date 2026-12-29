"""Peer multiples: what the company would be worth per share if it traded at the
multiples of its five nearest peers (peers.py), and the football-field ranges
the DCF card draws.

Four multiples, each the peer's market value over one of its own figures:

    EV/Revenue  = enterprise value / revenue
    EV/EBIT     = enterprise value / operating income
    EV/EBITDA   = enterprise value / EBITDA, where EBITDA is derived here as
                  operating income + depreciation and amortization (it is not
                  a line the filings tag)
    P/E         = close / diluted EPS

    market value     = close x cover-page shares outstanding
    enterprise value = market value + debt + preferred stock + noncontrolling
                       interests - cash - short-term investments   (bridge.py)

EV/EBITDA follows the lease rule of bridge.py: for a company that tags both
its operating lease liability and its operating lease cost, the liability is
added to enterprise value and the cost to EBITDA, so the multiple is taken
before rent on both sides; for any other company it is the plain one. EBIT
and revenue multiples never count the leases (operating income is after the
rent already).

The peer's figures come from its latest 10-K, its close from the last trading
day on or before the company's own close (or the latest stored close when the
company has no price), so every multiple is measured on the same day.

For each multiple the peers' values are sorted and the low, median and high
are applied to the company's own figure. An enterprise multiple gives an
enterprise value, and the bridge to a value per share is the DCF's:

    implied EV        = peer multiple x company figure
    equity value      = implied EV - debt - preferred stock - noncontrolling
                        interests + cash + short-term investments
                        (- lease liabilities for a lease-adjusted EV/EBITDA)
    value per share   = equity value / cover-page shares outstanding

P/E is an equity multiple: peer P/E x the company's diluted EPS is already a
value per share, with no debt or cash step.

A multiple of a loss means nothing: a peer whose figure is missing, zero or
negative is left out of the range and named with the reason, and when the
company's own figure is missing or not positive the method is shown as 'not
meaningful' with the reason, never plotted. Nothing is estimated or filled in.

Warranted multiples (issue 174) set the peers aside and ask what the whole
cross-section of non-finance companies pays for return on capital, growth and
payout: the two-variable least squares fits are computed here
(write_two_variable_fits) and read by the dbt marts warranted_fits and
warranted_multiples; see the section near the end of this file.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np

from . import bridge
from .prices import split_factor, stored_splits

NOT_MEANINGFUL = "not meaningful"
NOT_AVAILABLE = "not available"


@dataclass(frozen=True)
class Method:
    key: str
    label: str
    figure: str            # attribute of Financials the multiple divides by
    figure_label: str
    enterprise: bool       # True: EV multiple, bridged to equity; False: P/E


METHODS = [
    Method("ev_revenue", "EV/Revenue", "revenue", "revenue", True),
    Method("ev_ebit", "EV/EBIT", "operating_income", "operating income (EBIT)", True),
    Method("ev_ebitda", "EV/EBITDA", "ebitda_for_multiple",
           "EBITDA (derived: operating income + depreciation and amortization, plus operating "
           "lease cost where leases are counted)", True),
    Method("pe", "P/E", "eps_diluted", "diluted EPS", False),
]
BY_KEY = {m.key: m for m in METHODS}


@dataclass(frozen=True)
class Financials:
    """One company's latest fiscal year, cover-page shares and close."""
    ticker: str
    fiscal_year: int | None = None
    revenue: float | None = None
    operating_income: float | None = None
    depreciation: float | None = None
    eps_diluted: float | None = None
    long_term_debt: float | None = None
    short_term_debt: float | None = None
    cash: float | None = None
    short_term_investments: float | None = None
    preferred_stock: float | None = None
    noncontrolling_interests: float | None = None
    redeemable_noncontrolling_interests: float | None = None
    operating_lease_liability: float | None = None
    operating_lease_cost: float | None = None
    shares: float | None = None
    shares_as_of: str | None = None
    price: float | None = None
    price_date: str | None = None

    @property
    def ebitda(self) -> float | None:
        if self.operating_income is None or self.depreciation is None:
            return None
        return self.operating_income + self.depreciation

    @property
    def total_debt(self) -> float | None:
        if self.long_term_debt is None or self.short_term_debt is None:
            return None
        return self.long_term_debt + self.short_term_debt

    @property
    def lease_adjusted(self) -> bool:
        """The lease rule: both lease lines tagged (bridge.lease_adjusted)."""
        return bridge.lease_adjusted(vars(self))

    @property
    def ebitda_for_multiple(self) -> float | None:
        """EBITDA, plus the operating lease cost when the leases are counted."""
        if self.ebitda is None:
            return None
        return self.ebitda + (self.operating_lease_cost if self.lease_adjusted else 0.0)

    def counts_leases(self, m: "Method") -> bool:
        return m.key == "ev_ebitda" and self.lease_adjusted

    def claims(self, m: "Method | None" = None) -> float | None:
        """Enterprise value - equity value by the bridge, with the leases for
        a lease-adjusted EV/EBITDA; None when debt or cash is missing."""
        return bridge.claims(vars(self), leases=m is not None and self.counts_leases(m))

    @property
    def market_value(self) -> float | None:
        if self.price is None or self.shares is None:
            return None
        return self.price * self.shares

    @property
    def enterprise_value(self) -> float | None:
        return self.enterprise_value_for(None)

    def enterprise_value_for(self, m: "Method | None") -> float | None:
        c = self.claims(m)
        if self.market_value is None or c is None:
            return None
        return self.market_value + c


def _missing_figure(f: Financials, m: Method) -> str:
    if m.figure in ("ebitda", "ebitda_for_multiple"):
        gone = [n for n, v in (("operating income", f.operating_income),
                               ("depreciation and amortization", f.depreciation)) if v is None]
        return " and ".join(gone) + " not tagged in the latest 10-K"
    return f"{m.figure_label} not tagged in the latest 10-K"


@dataclass(frozen=True)
class PeerMultiple:
    ticker: str
    value: float | None      # the multiple, or None with the reason
    reason: str = ""


def peer_multiple(f: Financials, m: Method) -> PeerMultiple:
    """The peer's multiple, or None and why it is left out."""
    if f.price is None:
        return PeerMultiple(f.ticker, None, "no stored close")
    figure = getattr(f, m.figure)
    if figure is None:
        return PeerMultiple(f.ticker, None, _missing_figure(f, m))
    if figure <= 0:
        return PeerMultiple(f.ticker, None, f"{NOT_MEANINGFUL}: {m.figure_label} is not positive")
    if not m.enterprise:
        return PeerMultiple(f.ticker, f.price / figure)
    if f.shares is None:
        return PeerMultiple(f.ticker, None, "no cover-page share count, so no market value")
    if f.total_debt is None or f.cash is None:
        return PeerMultiple(f.ticker, None, "debt or cash not tagged, so no enterprise value")
    ev = f.enterprise_value_for(m)
    if ev <= 0:
        return PeerMultiple(f.ticker, None, f"{NOT_MEANINGFUL}: enterprise value is not positive")
    return PeerMultiple(f.ticker, ev / figure, "leases counted" if f.counts_leases(m) else "")


@dataclass(frozen=True)
class Point:
    """One multiple applied to the company: the bridge from EV to a share."""
    multiple: float
    enterprise_value: float | None   # None for P/E
    equity_value: float | None       # None for P/E
    per_share: float


@dataclass
class Bar:
    method: Method
    status: str                      # "ok", NOT_MEANINGFUL or NOT_AVAILABLE
    reason: str = ""
    company_figure: float | None = None
    peers: list[PeerMultiple] = field(default_factory=list)
    low: Point | None = None
    median: Point | None = None
    high: Point | None = None
    short: str = ""                  # the reason in a few words, for the chart

    @property
    def used(self) -> list[PeerMultiple]:
        return [p for p in self.peers if p.value is not None]

    @property
    def plotted(self) -> bool:
        return self.status == "ok"


def apply(company: Financials, m: Method, multiple: float) -> Point:
    figure = getattr(company, m.figure)
    if not m.enterprise:
        return Point(multiple, None, None, multiple * figure)
    ev = multiple * figure
    equity = ev - company.claims(m)
    return Point(multiple, ev, equity, equity / company.shares)


def implied_bar(company: Financials, peers: list[Financials], m: Method) -> Bar:
    """One method: the peers' multiples and their low, median and high applied
    to the company, or the reason there is no bar."""
    pm = [peer_multiple(p, m) for p in peers]
    figure = getattr(company, m.figure)
    if figure is None:
        return Bar(m, NOT_MEANINGFUL, f"the company's {_missing_figure(company, m)}, so there is "
                   "nothing to apply a multiple to", None, pm,
                   short=f"{m.figure_label.split(' (')[0]} not tagged")
    if figure <= 0:
        what = "a loss" if m.figure == "eps_diluted" else f"negative {m.figure_label}"
        return Bar(m, NOT_MEANINGFUL, f"the company's {m.figure_label} is {figure:,.2f} "
                   f"{'a share' if m.figure == 'eps_diluted' else 'USD'}: a multiple of {what} "
                   "is not a value", figure, pm,
                   short=f"{m.figure_label.split(' (')[0]} {'is a loss' if m.figure == 'eps_diluted' else 'below zero'}")
    if m.enterprise and (company.total_debt is None or company.cash is None
                         or company.shares is None):
        return Bar(m, NOT_AVAILABLE, "the company's debt, cash or cover-page share count is "
                   "missing, so an enterprise value cannot be turned into a value per share",
                   figure, pm, short="no debt, cash or share count")
    values = sorted(p.value for p in pm if p.value is not None)
    if not values:
        return Bar(m, NOT_AVAILABLE, f"none of the {len(peers)} peers has a usable {m.label}",
                   figure, pm, short="no peer multiple")
    return Bar(m, "ok", "", figure, pm, apply(company, m, values[0]),
               apply(company, m, statistics.median(values)), apply(company, m, values[-1]))


def implied_values(company: Financials, peers: list[Financials]) -> list[Bar]:
    return [implied_bar(company, peers, m) for m in METHODS]


# ---------------------------------------------------------------- exit multiple for the DCF's terminal value
#
# The DCF's terminal value is cross-checked (valuation.terminal_check) against
# the peers' median EV/EBITDA. The DCF's EBITDA_5 and enterprise value do not
# count the leases (free cash flow is after the rent), so the matching peer
# multiple is the plain one, enterprise value / (operating income +
# depreciation and amortization), with no lease adjustment for any peer.

EXIT_METHOD = Method("ev_ebitda_exit", "EV/EBITDA", "ebitda",
                     "EBITDA (operating income + depreciation and amortization)", True)


@dataclass(frozen=True)
class ExitMultiple:
    value: float | None              # the peers' median plain EV/EBITDA
    peers: list[PeerMultiple]
    reason: str                      # where the median is from, or why there is none

    @property
    def used(self) -> list[PeerMultiple]:
        return [p for p in self.peers if p.value is not None]


def exit_multiple(peers: list[Financials]) -> ExitMultiple:
    """The median of the peers' plain EV/EBITDA. A peer with a missing or
    negative EBITDA or enterprise value is left out with its reason; with none
    left the multiple is 'not meaningful' and the reason names each peer."""
    pm = [peer_multiple(p, EXIT_METHOD) for p in peers]
    used = [p for p in pm if p.value is not None]
    if not peers:
        return ExitMultiple(None, pm, f"{NOT_AVAILABLE}: no peers to take a multiple from")
    if not used:
        why = "; ".join(f"{p.ticker} {p.reason}" for p in pm)
        return ExitMultiple(None, pm, f"{NOT_MEANINGFUL}: none of the {len(peers)} peers has a "
                                      f"positive EV/EBITDA ({why})")
    m = statistics.median(p.value for p in used)
    left = [p for p in pm if p.value is None]
    text = (f"median EV/EBITDA of {len(used)} peer{'s' if len(used) != 1 else ''}: "
            + ", ".join(f"{p.ticker} {p.value:.1f}x" for p in used))
    if left:
        text += "; left out: " + "; ".join(f"{p.ticker} ({p.reason})" for p in left)
    return ExitMultiple(m, pm, text)


# ---------------------------------------------------------------- warehouse

_FIN_KEYS = ("fiscal_year", "revenue", "operating_income", "depreciation", "eps_diluted",
             "long_term_debt", "short_term_debt", "cash", "short_term_investments",
             "preferred_stock", "noncontrolling_interests", "redeemable_noncontrolling_interests",
             "operating_lease_liability", "operating_lease_cost")
_FIN_SQL = f"""
SELECT {", ".join(_FIN_KEYS)}
FROM mart.fundamentals_wide WHERE ticker = ? ORDER BY fiscal_year DESC LIMIT 1
"""
def _close_on_or_before(con, ticker: str, as_of: str | None) -> tuple[float, str] | None:
    sql = ("SELECT arg_max(close, date), max(date) FROM raw.prices "
           "WHERE symbol = ? AND asset_class = 'stock'")
    args = [ticker]
    if as_of is not None:
        sql += " AND date <= CAST(? AS DATE)"
        args.append(as_of)
    got = con.execute(sql, args).fetchone()
    return None if not got or got[0] is None else (got[0], str(got[1]))


def financials(con, ticker: str, as_of: str | None = None) -> Financials:
    """The latest fiscal year, cover-page shares and close. The stored closes are
    restated for every later split, so the share count and the diluted EPS are
    put on their basis: shares x the split ratios after the cover-page date,
    EPS / the split ratios after the 10-K's filing date (prices.split_factor)."""
    row = con.execute(_FIN_SQL, [ticker]).fetchone()
    shares = con.execute("SELECT shares, as_of FROM raw.shares_outstanding WHERE ticker = ?",
                         [ticker]).fetchone()
    close = _close_on_or_before(con, ticker, as_of)
    fin = dict(zip(_FIN_KEYS, row)) if row else {}
    splits = stored_splits(con, ticker)
    if splits and fin.get("eps_diluted") is not None:
        filed = con.execute("SELECT CAST(filed AS VARCHAR) FROM staging.fundamentals WHERE ticker = ? "
                            "AND concept = 'eps_diluted' AND fiscal_year = ?",
                            [ticker, fin["fiscal_year"]]).fetchone()[0]
        fin["eps_diluted"] /= split_factor(splits, filed[:10])
    if shares and splits:
        shares = (shares[0] * split_factor(splits, str(shares[1])), shares[1])
    return Financials(ticker, **fin,
                      shares=shares[0] if shares else None,
                      shares_as_of=str(shares[1]) if shares else None,
                      price=close[0] if close else None, price_date=close[1] if close else None)


@dataclass
class Valuation:
    company: Financials
    peers: list[Financials]
    bars: list[Bar]
    as_of: str | None                 # the day every close is taken on or before


def market_date(con) -> str | None:
    """The last stored close of the market fund (SPY): the as-of day for a
    company with no price of its own."""
    d = con.execute("SELECT max(date) FROM raw.prices WHERE symbol = 'SPY'").fetchone()[0]
    return None if d is None else str(d)


def value(con, ticker: str, peer_tickers: list[str]) -> Valuation:
    """The company valued on its peers' multiples, all closes on one day."""
    own = _close_on_or_before(con, ticker, None)
    as_of = own[1] if own else market_date(con)
    company = financials(con, ticker, as_of)
    peers = [financials(con, t, as_of) for t in peer_tickers]
    return Valuation(company, peers, implied_values(company, peers), as_of)


def traded_range(con, ticker: str, weeks: int = 52) -> tuple[float, float, str, str] | None:
    """Lowest low and highest high over the `weeks` weeks to the latest stored
    day (the 52-week range), with the first and last day used."""
    last = con.execute("SELECT max(date) FROM raw.prices WHERE symbol = ? AND asset_class = 'stock'",
                       [ticker]).fetchone()[0]
    if last is None:
        return None
    start = last - timedelta(weeks=weeks) + timedelta(days=1)
    lo, hi, first = con.execute(
        "SELECT min(low), max(high), min(date) FROM raw.prices WHERE symbol = ? "
        "AND asset_class = 'stock' AND date BETWEEN ? AND ?", [ticker, start, last]).fetchone()
    return lo, hi, str(first), str(last)


# ---------------------------------------------------------------- warranted multiples
#
# A peer median gives every company the same multiple whatever its return and
# growth. The regression prices those: across the non-finance companies
#
#     EV/EBIT = a + b1 x ROIC           + b2 x revenue growth
#     P/E     = a + b1 x revenue growth + b2 x payout
#
# on the latest fiscal year and on the trailing twelve months. The sample and
# the one-variable fits are SQL (warranted_sample, warranted_fits); the
# two-variable fits are least squares in numpy, below.

@dataclass(frozen=True)
class Fit:
    """An ordinary least squares fit: the intercept first, then one slope per
    explanatory figure, each with its standard error."""
    n: int
    coefficients: tuple[float, ...]
    standard_errors: tuple[float, ...]
    r_squared: float
    residual_se: float               # sqrt(sum of squared residuals / (n - k - 1))


def least_squares(y: list[float], *xs: list[float]) -> Fit | None:
    """y on an intercept and the columns `xs`. None when there are too few rows
    to leave a degree of freedom, the columns are collinear, or y does not vary."""
    n, k = len(y), len(xs)
    if n < k + 2:
        return None
    target = np.asarray(y, dtype=float)
    columns = np.asarray(xs, dtype=float).T
    means = columns.mean(axis=0)
    # Centred columns keep a constant one exactly zero, and the solve accurate.
    centred = columns - means
    spread = target - target.mean()
    slopes, _, rank, _ = np.linalg.lstsq(centred, spread, rcond=None)
    total = float(spread @ spread)
    if rank < k or total == 0:
        return None
    residuals = spread - centred @ slopes
    sse = float(residuals @ residuals)
    variance = sse / (n - k - 1)
    inverse = np.linalg.inv(centred.T @ centred)
    intercept = float(target.mean() - means @ slopes)
    errors = [math.sqrt(variance * (1 / n + float(means @ inverse @ means)))]
    errors += [math.sqrt(variance * float(v)) for v in np.diag(inverse)]
    return Fit(n, (intercept, *(float(b) for b in slopes)), tuple(errors), 1 - sse / total,
               math.sqrt(variance))


def write_two_variable_fits(con) -> int:
    """Fit every regression of mart.warranted_sample on both of its explanatory
    figures and store the results in staging.two_variable_fits, which
    mart.warranted_fits reads. transform.run_models calls this between the
    two models. Returns the number of fits stored."""
    con.execute("CREATE SCHEMA IF NOT EXISTS staging")
    con.execute("CREATE OR REPLACE TABLE staging.two_variable_fits (basis VARCHAR, multiple VARCHAR, "
                "n INTEGER, r_squared DOUBLE, residual_se DOUBLE, intercept DOUBLE, "
                "intercept_se DOUBLE, input_1_name VARCHAR, slope_1 DOUBLE, slope_1_se DOUBLE, "
                "input_2_name VARCHAR, slope_2 DOUBLE, slope_2_se DOUBLE, "
                "input_1_min DOUBLE, input_1_max DOUBLE, input_1_mean DOUBLE)")
    samples: dict[tuple, list[tuple]] = {}
    for basis, multiple, name_1, name_2, y, x1, x2 in con.execute(
            "SELECT basis, multiple, input_1_name, input_2_name, actual_multiple, input_1, input_2 "
            "FROM mart.warranted_sample WHERE included ORDER BY ALL").fetchall():
        samples.setdefault((basis, multiple, name_1, name_2), []).append((y, x1, x2))
    stored = 0
    for (basis, multiple, name_1, name_2), rows in samples.items():
        y, x1, x2 = zip(*rows)
        fit = least_squares(y, x1, x2)
        if fit is None:
            continue
        (a, b1, b2), (ea, e1, e2) = fit.coefficients, fit.standard_errors
        con.execute("INSERT INTO staging.two_variable_fits VALUES (" + ", ".join("?" * 16) + ")",
                    [basis, multiple, fit.n, fit.r_squared, fit.residual_se, a, ea, name_1, b1, e1,
                     name_2, b2, e2, min(x1), max(x1), math.fsum(x1) / len(x1)])
        stored += 1
    return stored


INPUT_LABELS = {"roic": "ROIC", "revenue_growth": "revenue growth", "payout": "payout"}


@dataclass(frozen=True)
class Warranted:
    """One row of mart.warranted_multiples on the latest fiscal year, with the
    coefficients of its regression."""
    multiple: str                     # "ev_ebit" or "pe"
    included: bool
    excluded_reason: str | None
    actual_multiple: float | None
    fitted_multiple: float | None
    residual: float | None
    value_per_share: float | None
    value_reason: str | None
    input_1_name: str
    input_1: float | None
    input_2_name: str
    input_2: float | None
    fence_high: float | None
    n: int | None
    r_squared: float | None
    residual_se: float | None
    intercept: float | None
    slope_1: float | None
    slope_2: float | None

    @property
    def label(self) -> str:
        return BY_KEY[self.multiple].label


def warranted(con, ticker: str, basis: str = "fy") -> list[Warranted]:
    """The company's EV/EBIT and P/E rows, in that order."""
    return [Warranted(*r) for r in con.execute(
        "SELECT w.multiple, w.included, w.excluded_reason, w.actual_multiple, w.fitted_multiple, "
        "w.residual, w.value_per_share, w.value_reason, w.input_1_name, w.input_1, w.input_2_name, "
        "w.input_2, w.fence_high, w.n, w.r_squared, w.residual_se, f.intercept, f.slope_1, f.slope_2 "
        "FROM mart.warranted_multiples w LEFT JOIN mart.warranted_fits f "
        "ON f.basis = w.basis AND f.multiple = w.multiple AND f.engine = 'numpy' "
        "WHERE w.ticker = ? AND w.basis = ? ORDER BY w.multiple", [ticker, basis]).fetchall()]


# ---------------------------------------------------------------- football field

@dataclass(frozen=True)
class Range:
    """One row of the football field."""
    label: str
    kind: str                         # "dcf", "multiple", "warranted", "traded"
    low: float | None
    high: float | None
    mid: float | None = None          # base DCF or peer median
    reason: str = ""                  # why there is no bar
    detail: str = ""                  # hover text


def dcf_range(grid_values: list[list[float | None]], base: float) -> Range:
    cells = [v for row in grid_values for v in row if v is not None]
    return Range("DCF (sensitivity grid)", "dcf", min(cells), max(cells), base,
                 detail=f"{len(cells)} WACC and terminal growth pairs of the sensitivity grid; "
                        f"base case ${base:,.2f}")


def _x(v: float) -> str:
    return f"{v:,.1f}x"


def multiple_range(bar: Bar) -> Range:
    m = bar.method
    if not bar.plotted:
        return Range(m.label, "multiple", None, None, reason=f"{bar.status}: {bar.short}",
                     detail=f"{bar.status}: {bar.reason}")
    lines = [f"{p.ticker} {_x(p.value)}" + (f" ({p.reason})" if p.reason else "")
             if p.value is not None else f"{p.ticker}: {p.reason}"
             for p in bar.peers]
    return Range(m.label, "multiple", bar.low.per_share, bar.high.per_share, bar.median.per_share,
                 detail=f"Peers' {m.label}:<br>" + "<br>".join(lines)
                        + f"<br>Low {_x(bar.low.multiple)}, median {_x(bar.median.multiple)}, "
                          f"high {_x(bar.high.multiple)}")


WARRANTED_LABEL = "Warranted (regression)"


def warranted_range(rows: list[Warranted]) -> Range:
    """The football field's warranted row: from the lower to the higher of the
    values per share at the warranted EV/EBIT and the warranted P/E; one point
    when only one of them has a value, the reasons when neither has."""
    lines = [f"{w.label}: warranted {_x(w.fitted_multiple)} against {_x(w.actual_multiple)}, "
             f"${w.value_per_share:,.2f} a share" if w.value_per_share is not None
             else f"{w.label}: {w.value_reason}" for w in rows]
    values = [w.value_per_share for w in rows if w.value_per_share is not None]
    detail = "Multiples the regression across the non-finance companies gives this company's " \
             "own figures:<br>" + "<br>".join(lines)
    if not values:
        reasons = list(dict.fromkeys(w.value_reason for w in rows if w.value_reason))
        short = reasons[0] if len(reasons) == 1 else "neither multiple has a warranted value"
        return Range(WARRANTED_LABEL, "warranted", None, None,
                     reason=f"{NOT_AVAILABLE}: {short or 'no regression'}", detail=detail)
    return Range(WARRANTED_LABEL, "warranted", min(values), max(values), detail=detail)


def football_field(bars: list[Bar], dcf: Range | None, traded: tuple | None,
                   warranted_row: Range | None = None) -> list[Range]:
    """Rows top to bottom: DCF, the four multiples, the warranted multiples
    when given, the 52-week traded range."""
    rows = [dcf] if dcf is not None else []
    rows += [multiple_range(b) for b in bars]
    if warranted_row is not None:
        rows.append(warranted_row)
    if traded is not None:
        lo, hi, first, last = traded
        rows.append(Range("52-week traded range", "traded", lo, hi,
                          detail=f"Lowest low and highest high, {first} to {last}"))
    return rows
