"""The one-page company summary: every figure the printable Summary view
shows, gathered from the marts and the valuation modules (views/summary.py
lays it out).

Only stored, sourced figures go in. A figure the warehouse does not hold is
None here and prints "not available"; nothing is estimated or filled in.

- Business line: the SEC's SIC code and description from the company's
  submissions file, and the SIC division the industry percentiles use.
- Five fiscal years: revenue (mart.fundamentals_wide), gross, operating and
  net margin, free cash flow and its margin (mart.ratios), with the filings
  behind each year's lines (staging.fundamentals).
- Key ratios of the latest fiscal year, each with its percentile, rank count
  and median within the SIC division (mart.ratio_percentiles).
- The DCF at the default assumptions derived from the filings
  (valuation.company_inputs), or at the slider positions an address carries
  (views/address.py), with the low and high of its sensitivity grid
  and the bear, base and bull scenarios; for a bank, insurer or other finance
  filer also the residual income value the Company view shows instead.
- The football field: the DCF grid, the four peer multiples of the five
  nearest peers (multiples.py) and the 52-week traded range.
- Data age: each raw table's retrieval date and age (mart.freshness), the
  close and the Treasury yield used, and their dates.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import multiples as mu
from . import valuation as val
from .universe import DIVISION_NAMES, sic_division

YEARS = 5
# The ratios of the key-ratio table, in this order. The three bank ratios are
# listed only where the company's division ranks them (finance filers).
KEY_RATIOS = ("gross_margin", "operating_margin", "net_margin", "roe", "roic", "revenue_growth",
              "revenue_cagr_3y", "fcf_margin", "debt_to_equity", "current_ratio",
              "interest_cover")
BANK_RATIOS = ("net_interest_margin", "nii_to_average_assets", "provision_to_average_loans")
# (row key, label, unit) of the five-year table; unit as queries.fmt.
HISTORY_ROWS = (("revenue", "Revenue", "usd"), ("gross_margin", "Gross margin", "pct"),
                ("operating_margin", "Operating margin", "pct"),
                ("net_margin", "Net margin", "pct"), ("free_cash_flow", "Free cash flow", "usd"),
                ("fcf_margin", "Free cash flow margin", "pct"))
# The concepts behind those rows, whose filings the sources list names.
HISTORY_CONCEPTS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income",
                    "operating_cash_flow", "capex")


@dataclass(frozen=True)
class Company:
    ticker: str
    name: str
    cik: int
    sic: str
    sic_description: str
    division: str | None
    fiscal_year_end: str | None       # MMDD from the submissions file

    @property
    def division_name(self) -> str | None:
        return DIVISION_NAMES.get(self.division) if self.division else None


@dataclass(frozen=True)
class Filing:
    accession: str
    form: str
    filed: str
    fiscal_years: tuple[int, ...]     # the years of the five whose lines it supplies


@dataclass(frozen=True)
class KeyRatio:
    ratio: str
    label: str
    unit: str
    period: str | None
    value: float | None
    percentile: float | None          # 0 to 1 within the SIC division
    ranked: int | None                # companies ranked in the division
    median: float | None              # the division median
    reason: str | None                # why the company is not ranked


@dataclass(frozen=True)
class Scenario:
    name: str                         # Bear, Base, Bull
    percentile: float
    revenue_growth: float
    operating_margin: float
    per_share: float | None


@dataclass(frozen=True)
class Valuation:
    fiscal_year: int | None
    price: float | None
    price_date: str | None
    risk_free: float | None
    risk_free_date: str | None
    dcf: float | None                 # value per share at the assumptions given
    dcf_reason: str | None            # why there is no DCF value
    wacc: float | None
    terminal_growth: float | None
    revenue_growth: float | None
    operating_margin: float | None
    grid_low: float | None
    grid_high: float | None
    scenarios: tuple[Scenario, ...]   # empty when not available
    scenarios_reason: str | None
    is_financial: bool
    ri: float | None = None           # residual income value per share (finance filers)
    ri_reason: str | None = None
    ri_grid_low: float | None = None
    ri_grid_high: float | None = None
    cost_of_equity: float | None = None
    roe: float | None = None
    # Reverse DCF at the default assumptions: the growth and margin the close
    # implies (None: no close, or no solution in range, see the Implied) and
    # the company's own last three years.
    implied_growth: val.Implied | None = None
    implied_margin: val.Implied | None = None
    own_growth: float | None = None
    own_margin: float | None = None
    # The EV/EBITDA and EV/EBIT the perpetuity growth terminal value implies at
    # the end of year 5 (valuation.terminal_check); None with a short reason.
    implied_ev_ebitda: float | None = None
    implied_ev_ebit: float | None = None
    implied_multiple_reason: str | None = None

    @property
    def gap(self) -> float | None:
        """DCF value / close - 1."""
        return self.dcf / self.price - 1 if self.dcf is not None and self.price else None


@dataclass(frozen=True)
class Freshness:
    table: str
    rows: int
    retrieved: str
    age_days: int


@dataclass(frozen=True)
class Summary:
    company: Company
    years: tuple[int, ...]
    history: dict[str, dict[int, float | None]]   # row key -> year -> value
    filings: tuple[Filing, ...]
    ratios: tuple[KeyRatio, ...]
    valuation: Valuation
    football: tuple[mu.Range, ...]
    peers: tuple[str, ...]
    peers_as_of: str | None
    freshness: tuple[Freshness, ...] = field(default_factory=tuple)


def company(con, ticker: str) -> Company | None:
    row = con.execute("SELECT ticker, name, cik, sic, sic_description, fiscal_year_end "
                      "FROM raw.companies WHERE ticker = ?", [ticker]).fetchone()
    if row is None:
        return None
    t, name, cik, sic, desc, fye = row
    return Company(t, name, int(cik), sic, desc, sic_division(sic), fye)


def history(con, ticker: str, years: int = YEARS) -> tuple[tuple[int, ...], dict]:
    """The latest `years` fiscal years and, for each row of HISTORY_ROWS, the
    value per year (None where the mart has none)."""
    fys = tuple(sorted(r[0] for r in con.execute(
        "SELECT fiscal_year FROM mart.fundamentals_wide WHERE ticker = ? "
        "ORDER BY fiscal_year DESC LIMIT ?", [ticker, years]).fetchall()))
    out: dict[str, dict[int, float | None]] = {k: {y: None for y in fys} for k, _, _ in HISTORY_ROWS}
    for y, rev in con.execute("SELECT fiscal_year, revenue FROM mart.fundamentals_wide "
                              "WHERE ticker = ? AND fiscal_year IN (SELECT unnest(?))",
                              [ticker, list(fys)]).fetchall():
        out["revenue"][y] = rev
    for ratio, y, v in con.execute(
            "SELECT ratio, fiscal_year, value FROM mart.ratios WHERE ticker = ? "
            "AND fiscal_year IN (SELECT unnest(?)) AND ratio IN (SELECT unnest(?))",
            [ticker, list(fys), [k for k, _, _ in HISTORY_ROWS if k != "revenue"]]).fetchall():
        out[ratio][y] = v
    return fys, out


def filings(con, ticker: str, years: tuple[int, ...]) -> tuple[Filing, ...]:
    """The filings that supplied the five years' revenue, cost, profit and cash
    flow lines (latest filing wins per figure), newest first."""
    rows = con.execute(
        "SELECT accession, any_value(form), max(filed), list(DISTINCT fiscal_year) "
        "FROM staging.fundamentals WHERE ticker = ? AND fiscal_year IN (SELECT unnest(?)) "
        "AND concept IN (SELECT unnest(?)) GROUP BY accession ORDER BY max(filed) DESC",
        [ticker, list(years), list(HISTORY_CONCEPTS)]).fetchall()
    return tuple(Filing(a, f, str(d), tuple(sorted(fy))) for a, f, d, fy in rows)


def key_ratios(con, ticker: str) -> tuple[KeyRatio, ...]:
    """The latest fiscal year's key ratios with their place in the SIC division."""
    from .percentiles import LABELS
    rows = {r[0]: r for r in con.execute(
        "SELECT ratio, period, value, division_percentile, division_ranked, division_median, "
        "unranked_reason FROM mart.ratio_percentiles WHERE ticker = ? AND basis = 'fy'",
        [ticker]).fetchall()}
    wanted = list(KEY_RATIOS) + [r for r in BANK_RATIOS if r in rows and rows[r][4]]
    out = []
    for k in wanted:
        label, unit = LABELS[k]
        r = rows.get(k)
        if r is None:
            out.append(KeyRatio(k, label, unit, None, None, None, None, None, "not stored"))
            continue
        _, period, value, pct, ranked, median, reason = r
        out.append(KeyRatio(k, label, unit, period, value, pct, ranked, median, reason))
    return tuple(out)


def _grid_range(grid: val.Grid) -> tuple[float | None, float | None]:
    cells = [v for row in grid.values for v in row if v is not None]
    return (min(cells), max(cells)) if cells else (None, None)


def _models(inputs: val.Inputs, overrides: dict | None) -> tuple[dict, dict]:
    """(DCF overrides, residual income overrides): a finance filer's sliders
    are the residual income card's, so its DCF stays at the defaults."""
    return ({}, overrides or {}) if inputs.is_financial else (overrides or {}, {})


def valuation(inputs: val.Inputs, overrides: dict | None = None) -> Valuation:
    """The DCF, its grid and scenarios, and the residual income value for a
    finance filer, at the default assumptions with `overrides` on top (as the
    Company view's sliders give them)."""
    dcf_over, ri_over = _models(inputs, overrides)
    a = inputs.assumptions(dcf_over)
    dcf = reason = wacc = tg = growth = margin = lo = hi = implied_g = implied_m = None
    scen: tuple[Scenario, ...] = ()
    scen_reason = None
    if inputs.base is None:
        reason = "the latest 10-K lacks " + ", ".join(m.replace("_", " ")
                                                      for m in inputs.missing_base)
    elif a is None:
        reason = "no default for " + ", ".join(s.label.lower()
                                                for s in inputs.missing_assumptions(dcf_over))
    elif a.discount_rate <= a.terminal_growth:
        reason = "the WACC is not above terminal growth"
    else:
        dcf = val.dcf(inputs.base, a).per_share
        wacc, tg, growth, margin = a.discount_rate, a.terminal_growth, a.revenue_growth, a.operating_margin
        lo, hi = _grid_range(val.sensitivity(inputs.base, a))
        rv = val.reverse_dcf(inputs.base, a, inputs.price, inputs.record)
        implied_g, implied_m = rv.growth, rv.margin
        s = val.scenarios(inputs.history, inputs.base, a, inputs.price)
        if s.available:
            scen = tuple(Scenario(r.name, r.percentile, r.revenue_growth, r.operating_margin,
                                  r.per_share) for r in s.rows)
        else:
            scen_reason = s.reason.removeprefix("not available: ")
    if reason is not None:
        scen_reason = "the DCF cannot run"
    ri = ri_reason = ri_lo = ri_hi = coe = roe = None
    if inputs.is_financial:
        ra = inputs.ri_assumptions(ri_over)
        if inputs.ri_missing:
            ri_reason = "; ".join(inputs.ri_missing)
        elif ra is None:
            ri_reason = "an assumption has no default"
        else:
            try:
                ri = val.residual_income(inputs.book_equity, inputs.shares, ra).per_share
                coe, roe = ra.cost_of_equity, ra.roe
                ri_lo, ri_hi = _grid_range(val.ri_sensitivity(inputs.book_equity, inputs.shares, ra))
            except ValueError as e:
                ri_reason = str(e)
    ev_ebitda = ev_ebit = multiple_reason = None
    if dcf is not None:
        tc = val.terminal_check(inputs.base, a, inputs.da_share, None)
        ev_ebitda, ev_ebit = tc.implied_ev_ebitda, tc.implied_ev_ebit
        if ev_ebitda is None:
            multiple_reason = ("no EBITDA: depreciation is not tagged" if tc.ebitda5 is None
                               else "EBITDA in year five is not positive")
    return Valuation(inputs.fiscal_year, inputs.price, inputs.price_date, inputs.risk_free,
                     inputs.risk_free_date, dcf, reason, wacc, tg, growth, margin, lo, hi, scen,
                     scen_reason, inputs.is_financial, ri, ri_reason, ri_lo, ri_hi, coe, roe,
                     implied_g, implied_m,
                     inputs.record.growth if inputs.record else None,
                     inputs.record.margin if inputs.record else None,
                     ev_ebitda, ev_ebit, multiple_reason)


def football(con, inputs: val.Inputs, v: Valuation, peer_tickers: list[str],
             overrides: dict | None = None) -> tuple[tuple[mu.Range, ...], str | None]:
    """The football field's rows (as the DCF card draws them, at the same
    assumptions as `v`), with a residual income row for a finance filer, and the
    day the peers' closes are taken on."""
    dcf_row = None
    if v.dcf is not None:
        a = inputs.assumptions(_models(inputs, overrides)[0])
        dcf_row = mu.dcf_range(val.sensitivity(inputs.base, a).values, v.dcf)
    if peer_tickers:
        m = mu.value(con, inputs.ticker, peer_tickers)
        bars, as_of = m.bars, m.as_of
    else:
        bars, as_of = [], None
    rows = mu.football_field(bars, dcf_row, mu.traded_range(con, inputs.ticker))
    if dcf_row is None:
        rows.insert(0, mu.Range("DCF (sensitivity grid)", "dcf", None, None,
                                reason="not available: the DCF cannot run"))
    if not peer_tickers:
        rows[1:1] = [mu.Range(m.label, "multiple", None, None,
                              reason="not available: no peers") for m in mu.METHODS]
    if v.is_financial:
        ri_row = (mu.Range("Residual income (sensitivity grid)", "dcf", v.ri_grid_low,
                           v.ri_grid_high, v.ri) if v.ri is not None and v.ri_grid_low is not None
                  else mu.Range("Residual income (sensitivity grid)", "dcf", None, None,
                                reason="not available"))
        rows.insert(1, ri_row)
    return tuple(rows), as_of


def freshness(con) -> tuple[Freshness, ...]:
    return tuple(Freshness(t, n, str(r)[:10], a) for t, n, r, a in con.execute(
        "SELECT table_name, row_count, retrieved_at, age_days FROM mart.freshness "
        "ORDER BY table_name").fetchall())


def build(con, ticker: str, peer_tickers: list[str], overrides: dict | None = None) -> Summary | None:
    """Everything the summary page prints for one company, valued at the
    defaults with `overrides` on top; None for a ticker that is not stored."""
    c = company(con, ticker)
    if c is None:
        return None
    years, hist = history(con, ticker)
    inputs = val.company_inputs(con, ticker)
    v = valuation(inputs, overrides)
    rows, as_of = football(con, inputs, v, peer_tickers, overrides)
    return Summary(c, years, hist, filings(con, ticker, years), key_ratios(con, ticker), v, rows,
                   tuple(peer_tickers), as_of, freshness(con))
