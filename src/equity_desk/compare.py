"""Two to four companies side by side: the Compare tab's figures.

Everything here is read from the marts the Company view already uses, so a
figure in the Compare tab is the same figure as in each company's own view:

- ratio rows: each ratio on each company's latest fiscal year (mart.ratios)
  and latest trailing twelve months (mart.ratios_ttm at the period end that
  mart.ttm marks as latest), and on one calendar year for all of them
  (mart.ratios_calendar at queries.calendar_year: the four fiscal quarters
  whose last one ends within 46 days of 31 December), with the formula text,
  and the best and worst company marked; and the shareholder yield of the
  latest fiscal year (mart.capital_allocation). A missing figure reads "not available" and is never ranked.
  A ratio whose denominator is zero or negative (debt to equity and return on
  equity on negative equity, ROIC on negative invested capital) is shown but
  not ranked, with the reason: a lower debt to equity is not "better" when
  the equity is below zero.
- indexed revenue: fiscal-year revenue divided by the revenue of the first
  fiscal year every selected company reports, times 100.
- margin and return history by fiscal year, for small multiples on shared
  axes; a return on negative equity or capital is left out of the chart for
  the same reason it is not ranked.
- each company's default DCF value per share (valuation.py, every default
  from the filings and prices) against its last stored close.

The selection travels in the URL as ?compare=KO,PM so a comparison can be
shared and reopened (selection_from_search / search_for).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import parse_qs

from . import valuation as val
from .queries import NOT_AVAILABLE, RATIO_LABELS, calendar_year, fmt, quarters_span

MIN_COMPANIES, MAX_COMPANIES = 2, 4
URL_KEY = "compare"

# (ratio, which way is better). Free cash flow in dollars and EPS growth are
# left out: dollars do not compare across company sizes, and EPS growth swings
# on share counts and one-off items.
RATIOS: tuple[tuple[str, str], ...] = (
    ("gross_margin", "higher"),
    ("operating_margin", "higher"),
    ("net_margin", "higher"),
    ("fcf_margin", "higher"),
    ("roe", "higher"),
    ("roic", "higher"),
    ("revenue_growth", "higher"),
    ("debt_to_equity", "lower"),
    ("current_ratio", "higher"),
    ("interest_cover", "higher"),
    ("shareholder_yield", "higher"),
)
# Shown in the Compare tab only (mart.capital_allocation, issue 152): a
# fiscal-year measure with no TTM or calendar version.
YIELD_LABELS = {"shareholder_yield": ("Shareholder yield", "pct")}
YIELD_FORMULA = ("(dividends paid + buybacks - cash from shares issued) / market value of equity "
                 "at the month end nearest the fiscal year end")
BETTER = dict(RATIOS)
EQUITY_RATIOS = ("roe", "debt_to_equity")
MARGINS = ("gross_margin", "operating_margin", "net_margin")
RETURNS = ("roe", "roic")

NEGATIVE_EQUITY = "not ranked: shareholders' equity at the period end is zero or negative"
NEGATIVE_CAPITAL = "not ranked: invested capital (equity + debt - cash) is zero or negative"


# ------------------------------------------------------------------ selection and URL

def clean_selection(tickers, known: set[str]) -> list[str]:
    """Known tickers in the order given, upper-cased, each once, at most four."""
    out: list[str] = []
    for t in tickers or []:
        t = (t or "").strip().upper()
        if t in known and t not in out:
            out.append(t)
    return out[:MAX_COMPANIES]


def selection_from_search(search: str | None, known: set[str]) -> list[str] | None:
    """The companies in a URL query string such as '?compare=KO,PM', or None
    when the query has no compare key. Unknown tickers are dropped."""
    values = parse_qs((search or "").lstrip("?")).get(URL_KEY)
    if values is None:
        return None
    return clean_selection(",".join(values).split(","), known)


def search_for(tickers: list[str]) -> str:
    """The query string that reopens this selection."""
    return f"?{URL_KEY}={','.join(tickers)}"


def peers_link(ticker: str, peer_tickers: list[str]) -> str:
    """The peers card's link: the company and its nearest peers, four in all."""
    return "/" + search_for([ticker, *peer_tickers][:MAX_COMPANIES])


# ------------------------------------------------------------------ ratio rows

@dataclass
class Cell:
    value: float | None
    text: str                 # formatted figure, or "not available"
    period: str               # "FY2025", "TTM to 2026-10-02" or "CY2025: FY2025 Q2 to FY2026 Q1"
    formula: str | None
    note: str | None = None   # why it is not ranked
    mark: str | None = None   # "best", "worst" or None

    @property
    def rankable(self) -> bool:
        return self.value is not None and self.note is None


@dataclass
class Row:
    ratio: str
    label: str
    period: str               # "fy", "ttm" or "cal"
    better: str               # "higher" or "lower"
    cells: dict[str, Cell] = field(default_factory=dict)
    heading: str | None = None   # the Period column's text when not the default ("Calendar 2025")

    @property
    def formulas(self) -> list[str]:
        """The distinct formula texts behind the row's figures, in company order."""
        seen: list[str] = []
        for c in self.cells.values():
            if c.formula and c.formula not in seen:
                seen.append(c.formula)
        return seen


def mark_best_worst(row: Row) -> Row:
    """Mark the best and worst of the rankable cells (a tie marks every tied
    company). Nothing is marked unless at least two companies can be ranked and
    their figures differ; a missing or not-meaningful figure is never marked."""
    for c in row.cells.values():
        c.mark = None
    ranked = [c for c in row.cells.values() if c.rankable]
    if len(ranked) < MIN_COMPANIES:
        return row
    hi, lo = max(c.value for c in ranked), min(c.value for c in ranked)
    if hi == lo:
        return row
    best, worst = (hi, lo) if row.better == "higher" else (lo, hi)
    for c in ranked:
        c.mark = "best" if c.value == best else "worst" if c.value == worst else None
    return row


def _not_meaningful(ratio: str, equity: float | None, capital: float | None) -> str | None:
    if ratio in EQUITY_RATIOS and equity is not None and equity <= 0:
        return NEGATIVE_EQUITY
    if ratio == "roic" and capital is not None and capital <= 0:
        return NEGATIVE_CAPITAL
    return None


def _capital(equity, ltd, std, cash) -> float | None:
    if None in (equity, ltd, std, cash):
        return None
    return equity + ltd + std - cash


def latest_year(con, ticker: str) -> int | None:
    return con.execute("SELECT max(fiscal_year) FROM mart.fundamentals_wide WHERE ticker = ?",
                       [ticker]).fetchone()[0]


def _fy_figures(con, ticker: str) -> tuple[str, dict[str, tuple[float | None, str]], float | None,
                                           float | None]:
    fy = latest_year(con, ticker)
    if fy is None:
        return "no fiscal year", {}, None, None
    rows = con.execute("SELECT ratio, value, formula FROM mart.ratios WHERE ticker = ? "
                       "AND fiscal_year = ?", [ticker, fy]).fetchall()
    eq, ltd, std, cash = con.execute(
        "SELECT equity, long_term_debt, short_term_debt, cash FROM mart.fundamentals_wide "
        "WHERE ticker = ? AND fiscal_year = ?", [ticker, fy]).fetchone()
    got = {r: (v, f) for r, v, f in rows}
    sy = con.execute("SELECT shareholder_yield FROM mart.capital_allocation WHERE ticker = ? "
                     "AND fiscal_year = ?", [ticker, fy]).fetchone()
    got["shareholder_yield"] = (sy[0] if sy else None, YIELD_FORMULA)
    return f"FY{fy}", got, eq, _capital(eq, ltd, std, cash)


def _ttm_figures(con, ticker: str) -> tuple[str, dict[str, tuple[float | None, str]], float | None,
                                            float | None]:
    t = con.execute("SELECT period_end, equity, long_term_debt, short_term_debt, cash "
                    "FROM mart.ttm WHERE ticker = ? AND is_latest", [ticker]).fetchone()
    if t is None:
        return "no TTM", {}, None, None
    end, eq, ltd, std, cash = t
    rows = con.execute("SELECT ratio, value, formula FROM mart.ratios_ttm WHERE ticker = ? "
                       "AND period_end = ?", [ticker, end]).fetchall()
    return f"TTM to {end}", {r: (v, f) for r, v, f in rows}, eq, _capital(eq, ltd, std, cash)


def _calendar_figures(con, ticker: str, year: int | None
                      ) -> tuple[str, dict[str, tuple[float | None, str]], float | None, float | None]:
    """One calendar year's ratios of a company, the period named by the fiscal
    quarters it sums, or why the year is not available."""
    c = None if year is None else con.execute(
        "SELECT first_fiscal_year, first_fiscal_quarter, fiscal_year, fiscal_quarter, contiguous, "
        "refusal_reason, equity, long_term_debt, short_term_debt, cash "
        "FROM mart.fundamentals_calendar WHERE ticker = ? AND calendar_year = ?",
        [ticker, year]).fetchone()
    if c is None:
        return f"CY{year}: no quarter ends within 46 days of 31 December", {}, None, None
    fy0, fq0, fy, fq, contiguous, reason, eq, ltd, std, cash = c
    when = (f"CY{year}: {quarters_span(fy0, fq0, fy, fq)}" if contiguous
            else f"CY{year}: {NOT_AVAILABLE} ({reason})")
    rows = con.execute("SELECT ratio, value, formula FROM mart.ratios_calendar WHERE ticker = ? "
                       "AND calendar_year = ?", [ticker, year]).fetchall()
    return when, {r: (v, f) for r, v, f in rows}, eq, _capital(eq, ltd, std, cash)


def ratio_rows(con, tickers: list[str]) -> list[Row]:
    """One row per ratio and period (latest fiscal year, TTM, then the
    calendar year of queries.calendar_year) with a cell per company, best and
    worst marked. A ratio with no TTM or calendar version (interest cover)
    has only its fiscal-year row."""
    year = calendar_year(con)
    figures = {"fy": {t: _fy_figures(con, t) for t in tickers},
               "ttm": {t: _ttm_figures(con, t) for t in tickers},
               "cal": {t: _calendar_figures(con, t, year) for t in tickers}}
    versions = {p: {r for _, got, _, _ in figures[p].values() for r in got} for p in ("ttm", "cal")}
    out = []
    for ratio, better in RATIOS:
        label, kind = RATIO_LABELS.get(ratio) or YIELD_LABELS[ratio]
        for period in ("fy", "ttm", "cal"):
            if period != "fy" and ratio not in versions[period]:
                continue
            row = Row(ratio, label, period, better,
                      heading=f"Calendar {year}" if period == "cal" else None)
            for t in tickers:
                when, got, equity, capital = figures[period][t]
                value, formula = got.get(ratio, (None, None))
                note = None if value is None else _not_meaningful(ratio, equity, capital)
                row.cells[t] = Cell(value, fmt(value, kind), when, formula, note)
            out.append(mark_best_worst(row))
    return out


# ------------------------------------------------------------------ indexed revenue

@dataclass
class Indexed:
    first_year: int | None
    # ticker -> fiscal year -> (revenue, index); only years from first_year on
    series: dict[str, dict[int, tuple[float, float]]]
    note: str


def revenue_by_year(con, ticker: str) -> dict[int, float]:
    return dict(con.execute("SELECT fiscal_year, revenue FROM mart.fundamentals_wide "
                            "WHERE ticker = ? AND revenue IS NOT NULL ORDER BY fiscal_year",
                            [ticker]).fetchall())


def indexed_revenue(con, tickers: list[str]) -> Indexed:
    """Revenue / revenue in the first fiscal year all of them report x 100. A
    year a company does not report is left out (a gap), never filled."""
    revenue = {t: revenue_by_year(con, t) for t in tickers}
    common = set.intersection(*(set(r) for r in revenue.values())) if revenue else set()
    if not common:
        return Indexed(None, {t: {} for t in tickers},
                       "Not available: the selected companies have no fiscal year of revenue in "
                       "common to index from.")
    first = min(common)
    series = {t: {y: (v, v / revenue[t][first] * 100) for y, v in sorted(revenue[t].items())
                  if y >= first} for t in tickers}
    return Indexed(first, series,
                   f"Revenue by fiscal year, FY{first} = 100 for each company (the first fiscal "
                   "year all of them report). Fiscal years end in different months for some "
                   "companies; a year a company does not report is a gap.")


# ------------------------------------------------------------------ margin and return history

def ratio_history(con, tickers: list[str], ratios: tuple[str, ...],
                  first_year: int | None = None) -> tuple[dict[str, dict[str, dict[int, float | None]]],
                                                          list[str]]:
    """{ratio: {ticker: {year: value}}} from first_year (or each company's
    first year) on, and a note for every value left out because its
    denominator is zero or negative (the same rule as the ranking)."""
    rows = con.execute(
        "SELECT r.ticker, r.ratio, r.fiscal_year, r.value, f.equity, f.long_term_debt, "
        "f.short_term_debt, f.cash FROM mart.ratios r JOIN mart.fundamentals_wide f "
        "USING (ticker, fiscal_year) WHERE r.ticker IN (SELECT unnest(?)) "
        "AND r.ratio IN (SELECT unnest(?)) ORDER BY r.fiscal_year",
        [tickers, list(ratios)]).fetchall()
    out = {r: {t: {} for t in tickers} for r in ratios}
    left_out: dict[tuple[str, str], list[int]] = {}
    for t, r, y, v, eq, ltd, std, cash in rows:
        if first_year is not None and y < first_year:
            continue
        if v is not None and _not_meaningful(r, eq, _capital(eq, ltd, std, cash)):
            left_out.setdefault((t, r), []).append(y)
            v = None
        out[r][t][y] = v
    notes = [f"{t} {RATIO_LABELS[r][0].lower()} left out for FY{_years(ys)}: "
             + ("equity is zero or negative" if r in EQUITY_RATIOS
                else "invested capital is zero or negative")
             for (t, r), ys in sorted(left_out.items(), key=lambda kv: (tickers.index(kv[0][0]),
                                                                         kv[0][1]))]
    return out, notes


def _years(ys: list[int]) -> str:
    return f"{ys[0]}" if len(ys) == 1 else f"{ys[0]}-FY{ys[-1]}" if ys == list(
        range(ys[0], ys[-1] + 1)) else ", FY".join(str(y) for y in ys)


def shared_range(history: dict[str, dict[str, dict[int, float | None]]]) -> tuple[float, float] | None:
    """One y range for every panel of a small-multiple group, padded by 5% of
    the span and always including zero, so the panels can be read across."""
    vals = [v for by_t in history.values() for by_y in by_t.values() for v in by_y.values()
            if v is not None]
    if not vals:
        return None
    lo, hi = min(min(vals), 0.0), max(max(vals), 0.0)
    pad = (hi - lo) * 0.05 or 0.05
    return lo - pad, hi + pad


# ------------------------------------------------------------------ default DCF against the close

@dataclass(frozen=True)
class DcfValue:
    ticker: str
    name: str
    fiscal_year: int | None
    per_share: float | None
    price: float | None
    price_date: str | None
    reason: str | None        # why there is no value, when per_share is None

    @property
    def gap(self) -> float | None:
        """Value / close - 1: above zero, the DCF is above the close."""
        if self.per_share is None or not self.price:
            return None
        return self.per_share / self.price - 1


def default_dcf(con, ticker: str) -> DcfValue:
    """The DCF card's value with every slider at its default."""
    inputs = val.company_inputs(con, ticker)
    a = inputs.assumptions()
    reason = None
    if inputs.base is None:
        reason = "not available: the latest 10-K lacks " + ", ".join(
            k.replace("_", " ") for k in inputs.missing_base)
    elif a is None:
        missing = [s.label.lower() for s in inputs.missing_assumptions()]
        reason = ("not available: no default for " + ", ".join(missing) if missing
                  else "not available: no Treasury yield stored")
    elif a.discount_rate <= a.terminal_growth:
        reason = "not available: the WACC is not above terminal growth"
    value = None if reason else val.dcf(inputs.base, a).per_share
    return DcfValue(ticker, inputs.name, inputs.fiscal_year, value, inputs.price,
                    inputs.price_date, reason)


def dcf_text(d: DcfValue) -> tuple[str, str, str]:
    """(value, close, gap) as shown on the company's card."""
    value = NOT_AVAILABLE if d.per_share is None else f"${d.per_share:,.2f}"
    close = NOT_AVAILABLE if d.price is None else f"${d.price:,.2f} on {d.price_date}"
    gap = d.gap
    gap_text = NOT_AVAILABLE if gap is None else (
        f"{abs(gap) * 100:.1f}% {'above' if gap >= 0 else 'below'} the close")
    return value, close, gap_text
