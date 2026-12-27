"""Read-only queries the app uses. Each returns plain Python data with sources."""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

NOT_AVAILABLE = "not available"

RATIO_LABELS = {
    "gross_margin": ("Gross margin", "pct"),
    "operating_margin": ("Operating margin", "pct"),
    "net_margin": ("Net margin", "pct"),
    "roe": ("Return on equity", "pct"),
    "roic": ("Return on invested capital", "pct"),
    "revenue_growth": ("Revenue growth", "pct"),
    "revenue_cagr_3y": ("Revenue CAGR, 3 years", "pct"),
    "eps_growth": ("Diluted EPS growth", "pct"),
    "free_cash_flow": ("Free cash flow", "usd"),
    "fcf_margin": ("Free cash flow margin", "pct"),
    "debt_to_equity": ("Debt to equity", "x"),
    "current_ratio": ("Current ratio", "x"),
    "interest_cover": ("Interest cover", "x"),
    "provision_to_average_loans": ("Provision to average loans", "pct"),
    "nii_to_average_assets": ("Net interest income to average assets", "pct"),
    "net_interest_margin": ("Net interest margin", "pct"),
}
# Ratios of bank lines, computed only for finance, insurance and real-estate
# filers; like a bank line, they are left out of a Company view where none of
# the years shown has a value.
BANK_RATIOS = ("provision_to_average_loans", "nii_to_average_assets", "net_interest_margin")


# The calendar-year rule of mart.fundamentals_calendar, in words, for the
# screener's and the Compare tab's tooltips.
CALENDAR_RULE = ("Calendar year: each company's four contiguous fiscal quarters whose last one "
                 "ends within 46 days of 31 December, so Walmart's year to January and Apple's "
                 "December quarter are matched by one rule (if two quarter ends are that close, "
                 "the nearer). A year with a missing quarter, or four quarters that do not join, "
                 "reads 'not available'.")


def calendar_year(con) -> int | None:
    """The calendar year the screener and the Compare tab show: the latest
    calendar year in mart.fundamentals_calendar for which at least half of the
    companies have calendar-year revenue (a later year has only the few
    companies whose quarter closing it has been filed)."""
    return con.execute(
        "SELECT max(calendar_year) FROM (SELECT calendar_year FROM mart.fundamentals_calendar "
        "GROUP BY calendar_year HAVING count(revenue) * 2 >= "
        "(SELECT count(*) FROM raw.companies))").fetchone()[0]


def quarters_span(first_year: int, first_quarter: int, year: int, quarter: int) -> str:
    """'FY2025 Q2 to FY2026 Q1': the fiscal quarters a calendar year sums."""
    return f"FY{first_year} Q{first_quarter} to FY{year} Q{quarter}"


def fmt(value: float | None, kind: str) -> str:
    """Format a figure for display. Missing values are said to be missing."""
    if value is None:
        return NOT_AVAILABLE
    if kind == "pct":
        return f"{value * 100:.1f}%"
    if kind == "x":
        return f"{value:.2f}x"
    if kind == "days":
        return f"{value:,.1f} days"
    if kind == "usd_per_share":
        return f"${value:.2f}"
    if kind == "shares":
        return f"{value / 1e6:,.0f}m"
    # USD amounts, shown in millions like the filings
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value) / 1e6:,.0f}m"


@dataclass(frozen=True)
class Line:
    concept: str
    label: str
    explain: str
    values: dict[int, str]          # fiscal year -> formatted value
    sources: dict[int, str]         # fiscal year -> "Tag, accession"
    ttm: str | None = None          # TTM (flows) or latest quarter end (balances); None: no TTM figure
    ttm_source: str | None = None   # the four quarters and their accessions, or why not available


def companies(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute("SELECT ticker, name, sic, sic_description FROM raw.companies ORDER BY ticker")
    return [dict(zip(("ticker", "name", "sic", "sic_description"), r)) for r in rows.fetchall()]


def fiscal_years(con, ticker: str, last: int = 3) -> list[int]:
    rows = con.execute("SELECT DISTINCT fiscal_year FROM staging.fundamentals WHERE ticker=? "
                       "ORDER BY fiscal_year DESC LIMIT ?", [ticker, last]).fetchall()
    return sorted(r[0] for r in rows)


def statement(con, ticker: str, statement_name: str, years: list[int],
              ttm: "Ttm | None" = None) -> list[Line]:
    """The statement's lines for the years shown. A core line the filings do
    not report reads "not available"; a bank line (net interest income,
    provision for credit losses) is left out when none of the years has it.
    With `ttm` (latest_ttm), each quarterly concept also gets its trailing
    twelve-month figure, or its value at the latest quarter end for a balance
    sheet line."""
    concepts = con.execute(
        "SELECT concept, label, explain, unit, core FROM staging.concepts WHERE statement=? "
        "ORDER BY position", [statement_name]).fetchall()
    facts = con.execute(
        "SELECT concept, fiscal_year, value, tag, accession FROM staging.fundamentals "
        "WHERE ticker=? AND fiscal_year IN (SELECT unnest(?))", [ticker, years]).fetchall()
    by_key = {(c, y): (v, t, a) for c, y, v, t, a in facts}
    # Loans the company facts lack, read from the Exhibit 13 balance sheet
    # (Wells Fargo): the source names the printed line instead of a tag.
    if any(c[0] == "loans" for c in concepts):
        for y, v, ex, a in con.execute(
                "SELECT fiscal_year, loans, exhibit, accession FROM staging.stg_printed_loans "
                "WHERE ticker=? AND fiscal_year IN (SELECT unnest(?))", [ticker, years]).fetchall():
            by_key.setdefault(("loans", y), (v, f"printed in the {ex} balance sheet ('Loans' line)", a))
    out = []
    for concept, label, explain, unit, core in concepts:
        if not core and not any((concept, y) in by_key for y in years):
            continue
        kind = {"USD": "usd", "USD/shares": "usd_per_share", "shares": "shares"}[unit]
        values, sources = {}, {}
        for y in years:
            got = by_key.get((concept, y))
            values[y] = fmt(got[0] if got else None, kind)
            sources[y] = f"{got[1]}, {got[2]}" if got else "no matching XBRL tag"
        t_value = t_source = None
        if ttm is not None and concept in ttm.values:
            t_value = fmt(ttm.values[concept], kind)
            t_source = ttm.sources[concept]
        out.append(Line(concept, label, explain, values, sources, t_value, t_source))
    return out


TTM_FLOWS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "pretax_income",
             "income_tax", "net_income", "operating_cash_flow", "capex")
TTM_BALANCES = ("cash", "current_assets", "total_assets", "current_liabilities", "long_term_debt",
                "short_term_debt", "equity")


@dataclass(frozen=True)
class Ttm:
    """A company's trailing twelve months to its latest quarter end (mart.ttm)."""
    period_end: str
    window_start: str | None
    contiguous: bool
    values: dict[str, float | None]      # concept -> TTM flow, or balance at period_end
    sources: dict[str, str]              # concept -> quarters and accessions, or why missing
    ratios: dict[str, float | None]      # ratio -> TTM value (mart.ratios_ttm)
    formulas: dict[str, str]

    def header(self, statement_name: str) -> str:
        return (f"At {self.period_end}" if statement_name == "balance"
                else f"TTM to {self.period_end}")


def latest_ttm(con, ticker: str) -> Ttm | None:
    """The TTM to the company's latest quarter end, with each figure's
    quarters and accessions. A flow is None ("not available") when a quarter
    is missing or the four quarters are not contiguous; the reason is in its
    source text. None when no quarter is stored."""
    cur = con.execute("SELECT * FROM mart.ttm WHERE ticker=? AND is_latest", [ticker])
    row = cur.fetchone()
    if row is None:
        return None
    t = dict(zip([d[0] for d in cur.description], row))
    quarters = con.execute(
        "SELECT fiscal_year, fiscal_quarter FROM mart.fundamentals_quarterly WHERE ticker=? "
        "AND period_end <= ? ORDER BY period_end DESC LIMIT 4", [ticker, t["period_end"]]).fetchall()
    facts = con.execute(
        "SELECT concept, fiscal_year, fiscal_quarter, accession, derived, formula "
        "FROM staging.quarterly_fundamentals WHERE ticker=?", [ticker]).fetchall()
    by = {(c, y, q): (a, d, f) for c, y, q, a, d, f in facts}
    values, sources = {}, {}
    for c in TTM_FLOWS:
        values[c] = t[c]
        if not t["contiguous"]:
            sources[c] = ("not available: the four quarters to this date are not all stored "
                          "or not contiguous")
            continue
        parts = []
        for y, q in reversed(quarters):
            got = by.get((c, y, q))
            parts.append(f"FY{y} Q{q} " + ("missing" if got is None else
                                           f"{'derived: ' + got[2] if got[1] else got[0]}"))
        sources[c] = ("sum of four quarters: " if t[c] is not None
                      else "not available, a quarter does not report it: ") + "; ".join(parts)
    end_year, end_q = quarters[0] if quarters else (None, None)
    for c in TTM_BALANCES:
        values[c] = t[c]
        got = by.get((c, end_year, end_q))
        sources[c] = (f"at {t['period_end']}: " + (got[2] if got[1] else got[0])) if got \
            else f"not reported at {t['period_end']}"
    rows = con.execute("SELECT ratio, value, formula FROM mart.ratios_ttm WHERE ticker=? "
                       "AND period_end=?", [ticker, t["period_end"]]).fetchall()
    return Ttm(str(t["period_end"]), str(t["window_start"]) if t["window_start"] else None,
               bool(t["contiguous"]), values, sources,
               {r: v for r, v, _ in rows}, {r: f for r, _, f in rows})


def ratios(con, ticker: str, years: list[int], ttm: Ttm | None = None) -> list[dict]:
    """Each ratio's formatted values by fiscal year; with `ttm`, also its TTM
    value ("ttm", None for a ratio with no TTM version) and TTM formula."""
    rows = con.execute("SELECT ratio, fiscal_year, value, formula FROM mart.ratios "
                       "WHERE ticker=? AND fiscal_year IN (SELECT unnest(?))",
                       [ticker, years]).fetchall()
    by_ratio: dict[str, dict] = {}
    for name, year, value, formula in rows:
        label, kind = RATIO_LABELS[name]
        entry = by_ratio.setdefault(name, {"ratio": name, "label": label, "formula": formula,
                                           "values": {}, "ttm": None, "ttm_formula": None})
        entry["values"][year] = fmt(value, kind)
        if ttm is not None and name in ttm.formulas:
            entry["ttm"] = fmt(ttm.ratios[name], kind)
            entry["ttm_formula"] = ttm.formulas[name]
    def empty(k: str) -> bool:
        return all(v == NOT_AVAILABLE for v in by_ratio[k]["values"].values())

    # Net interest margin is shown wherever net interest income to average
    # assets is, so a bank whose 10-K table was not read (Wells Fargo prints
    # its MD&A in an exhibit) reads "not available" next to the ratio on
    # total assets rather than losing the row.
    return [by_ratio[k] for k in RATIO_LABELS if k in by_ratio
            and not (k in BANK_RATIOS and empty(k)
                     and not (k == "net_interest_margin" and "nii_to_average_assets" in by_ratio
                              and not empty("nii_to_average_assets")))]


def valuation_snapshot(con, ticker: str) -> dict | None:
    cur = con.execute("SELECT * FROM mart.valuation_snapshot WHERE ticker=?", [ticker])
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))


def price_history(con, symbol: str) -> list[tuple]:
    return con.execute("SELECT date, open, high, low, close, volume FROM raw.prices "
                       "WHERE symbol=? ORDER BY date", [symbol]).fetchall()


def latest_closes(con) -> dict[str, tuple]:
    """{symbol: (date, close)}: each stored symbol's last close, as stored
    (the navbar search shows it beside each company)."""
    rows = con.execute("""
        SELECT symbol, date, close FROM raw.prices WHERE close IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) = 1""").fetchall()
    return {s: (d, c) for s, d, c in rows}


def symbols(con) -> list[tuple[str, str]]:
    return con.execute("SELECT DISTINCT symbol, asset_class FROM raw.prices "
                       "ORDER BY asset_class DESC, symbol").fetchall()


@dataclass(frozen=True)
class Coverage:
    """What is stored for how many companies: every company has XBRL
    fundamentals, but prices and filing text exist only for some."""
    companies: int                      # companies with fundamentals
    priced: tuple[str, ...]             # companies with stored daily prices
    other_symbols: tuple[tuple[str, str], ...]   # (symbol, asset class) priced, not a company
    with_text: int                      # companies whose filing text is loaded
    text_filings: int
    passages: int
    unpriced: tuple[str, ...] = ()      # companies without stored daily prices

    @property
    def symbols(self) -> int:
        return len(self.priced) + len(self.other_symbols)

    def price_sentence(self) -> str:
        others = ", ".join(f"{s} ({c})" for s, c in self.other_symbols)
        n = len(self.priced)
        if n == self.companies:
            who = f"all {n} companies"
        elif len(self.unpriced) < n:
            who = f"{n} of the {self.companies} companies (all but {', '.join(self.unpriced)})"
        else:
            who = f"{n} of the {self.companies} companies ({', '.join(self.priced)})"
        return f"Daily prices are stored for {who}" + (f" and for {others}" if others else "") + "."


def coverage(con) -> Coverage:
    priced = con.execute("SELECT DISTINCT c.ticker FROM raw.companies c JOIN raw.prices p "
                         "ON p.symbol = c.ticker ORDER BY 1").fetchall()
    others = con.execute("SELECT DISTINCT symbol, asset_class FROM raw.prices WHERE symbol NOT IN "
                         "(SELECT ticker FROM raw.companies) ORDER BY asset_class DESC, symbol").fetchall()
    text = con.execute("SELECT count(DISTINCT ticker), count(DISTINCT accession), "
                       "coalesce(sum(passages), 0) "
                       "FROM raw.filing_documents").fetchone()
    return Coverage(
        companies=con.execute("SELECT count(*) FROM raw.companies").fetchone()[0],
        priced=tuple(r[0] for r in priced), other_symbols=tuple((s, c) for s, c in others),
        unpriced=tuple(r[0] for r in con.execute(
            "SELECT ticker FROM raw.companies WHERE ticker NOT IN (SELECT symbol FROM raw.prices) "
            "ORDER BY 1").fetchall()),
        with_text=text[0], text_filings=text[1], passages=int(text[2]))


def has_filing_text(con, ticker: str) -> int:
    """Number of this company's filings whose text is loaded (0 = none)."""
    return con.execute("SELECT count(DISTINCT accession) FROM raw.filing_documents WHERE ticker=?",
                       [ticker]).fetchone()[0]


def freshness(con) -> list[tuple]:
    return con.execute("SELECT table_name, row_count, retrieved_at, age_days FROM mart.freshness "
                       "ORDER BY table_name").fetchall()


def filings(con, ticker: str, limit: int = 5) -> list[dict]:
    cur = con.execute("SELECT form, filing_date, report_date, accession, url FROM raw.filings "
                      "WHERE ticker=? ORDER BY filing_date DESC LIMIT ?", [ticker, limit])
    return [dict(zip([d[0] for d in cur.description], r)) for r in cur.fetchall()]


def library_filings(con, ticker: str | None) -> list[dict]:
    """Filings for the Library tab, newest first. With a ticker: every 10-K and
    10-Q in that company's submissions list, with the number of passages when
    its text is in the library. Without one: only the filings whose text is in
    the library."""
    where = "WHERE f.ticker = ?" if ticker else "WHERE d.accession IS NOT NULL"
    cur = con.execute(f"""
        SELECT f.ticker, f.form, f.filing_date, f.report_date, f.accession, f.url,
               d.passages, d.sections
        FROM raw.filings f LEFT JOIN (
            SELECT accession, sum(passages) AS passages,
                   string_agg(sections, ', ' ORDER BY coalesce(exhibit, '')) AS sections
            FROM raw.filing_documents GROUP BY accession) d USING (accession)
        {where}
        ORDER BY f.filing_date DESC, f.ticker""", [ticker] if ticker else [])
    return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]


# ------------------------------------------------------------ revisions
EDGAR_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{accession}-index.htm"
UNIT_KIND = {"USD": "usd", "USD/shares": "usd_per_share", "shares": "shares"}
REVISION_KINDS = {"stock_split": "Stock-split effects", "other": "Other revisions"}


def revisions(con, ticker: str, years: list[int]) -> dict[tuple[str, int], dict]:
    """The revised figures of one company in the years shown, by (concept,
    fiscal year), from mart.revisions. A figure that no later 10-K changed is
    not in the result."""
    cur = con.execute("SELECT * FROM mart.revisions WHERE ticker=? AND revised "
                      "AND fiscal_year IN (SELECT unnest(?))", [ticker, years])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return {(r["concept"], r["fiscal_year"]): r for r in rows}


def revision(con, ticker: str, concept: str, fiscal_year: int) -> dict | None:
    """One row of mart.revisions, with the line's label."""
    cur = con.execute("SELECT r.*, c.label FROM mart.revisions r JOIN staging.concepts c "
                      "USING (concept) WHERE r.ticker=? AND r.concept=? AND r.fiscal_year=?",
                      [ticker, concept, fiscal_year])
    row = cur.fetchone()
    return None if row is None else dict(zip([d[0] for d in cur.description], row))


def revision_filings(con, ticker: str, concept: str, fiscal_year: int, tag: str) -> list[dict]:
    """Every 10-K that reported this figure under this tag, oldest first, with
    the value it printed and a link: the filing's document when the stored
    submissions list has it, otherwise its EDGAR index page."""
    cur = con.execute("""
        SELECT x.accession, x.form, x.filed, x.value, x.period_end, f.url, c.cik
        FROM (SELECT DISTINCT ticker, accession, form, filed, value, period_end
              FROM raw.xbrl_facts WHERE ticker=? AND concept=? AND fiscal_year=? AND tag=?) x
        JOIN raw.companies c USING (ticker)
        LEFT JOIN raw.filings f ON f.accession = x.accession AND f.ticker = x.ticker
        ORDER BY x.filed, x.accession""", [ticker, concept, fiscal_year, tag])
    out = []
    for acc, form, filed, value, end, url, cik in cur.fetchall():
        out.append({"accession": acc, "form": form, "filed": filed, "value": value,
                    "period_end": end,
                    "url": url or EDGAR_INDEX.format(cik=cik, acc_nodash=acc.replace("-", ""),
                                                     accession=acc)})
    return out


def revision_counts(con) -> dict:
    """How many reported figures there are and how many a later 10-K changed,
    in all and by kind."""
    total, revised, companies, split, other = con.execute("""
        SELECT count(*), count(*) FILTER (WHERE revised),
               count(DISTINCT ticker) FILTER (WHERE revised),
               count(*) FILTER (WHERE revision_kind = 'stock_split'),
               count(*) FILTER (WHERE revision_kind = 'other')
        FROM mart.revisions""").fetchone()
    return {"figures": total, "revised": revised, "companies": companies,
            "stock_split": split, "other": other}


def largest_revisions(con, kind: str, limit: int | None = None) -> list[dict]:
    """Revised figures of one kind across every company, the largest relative
    change first (a change from zero, with no percentage, goes last)."""
    if kind not in REVISION_KINDS:
        raise ValueError(f"kind must be one of {sorted(REVISION_KINDS)}, got {kind!r}")
    cur = con.execute(f"""
        SELECT r.*, c.label, co.name
        FROM mart.revisions r JOIN staging.concepts c USING (concept)
        JOIN raw.companies co USING (ticker)
        WHERE r.revision_kind = ?
        ORDER BY abs(r.change_pct) DESC NULLS LAST, abs(r.change_amount) DESC,
                 r.ticker, r.concept, r.fiscal_year
        {'LIMIT ' + str(int(limit)) if limit else ''}""", [kind])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ------------------------------------------------------------------ Treasury yield curves

# The tenors of the Treasury's daily par yield curve file, shortest first:
# (column name in the file, maturity in years, short label). The 2-month
# column starts on 2018-10-16, the 4-month on 2022-10-19 and the 1.5-month
# on 2025-02-18, so an earlier curve has fewer points.
TENORS = (("1 Mo", 1 / 12, "1M"), ("1.5 Month", 1.5 / 12, "6W"), ("2 Mo", 2 / 12, "2M"),
          ("3 Mo", 3 / 12, "3M"), ("4 Mo", 4 / 12, "4M"), ("6 Mo", 0.5, "6M"),
          ("1 Yr", 1.0, "1Y"), ("2 Yr", 2.0, "2Y"), ("3 Yr", 3.0, "3Y"), ("5 Yr", 5.0, "5Y"),
          ("7 Yr", 7.0, "7Y"), ("10 Yr", 10.0, "10Y"), ("20 Yr", 20.0, "20Y"),
          ("30 Yr", 30.0, "30Y"))
TENOR_YEARS = {name: years for name, years, _ in TENORS}


@dataclass(frozen=True)
class CurvePoint:
    tenor: str          # the file's column name, e.g. '10 Yr'
    years: float        # maturity in years
    yield_pct: float    # par yield in percent, as in the file


@dataclass(frozen=True)
class Curve:
    asked: str          # the date asked for
    date: str           # the curve used: the latest stored on or before it
    points: tuple       # CurvePoint, shortest maturity first
    source_url: str

    def at(self, tenor: str) -> float | None:
        return next((p.yield_pct for p in self.points if p.tenor == tenor), None)


def yield_curve(con, day: str) -> Curve | None:
    """The whole stored par yield curve of `day`, or of the latest curve
    date before it when the bond market was closed that day; None before the
    first stored curve."""
    rows = con.execute("""
        SELECT date, tenor, yield_pct, source_url FROM raw.treasury_yields
        WHERE date = (SELECT max(date) FROM raw.treasury_yields WHERE date <= CAST(? AS DATE))
        """, [day]).fetchall()
    if not rows:
        return None
    points = sorted((CurvePoint(t, TENOR_YEARS[t], y) for _, t, y, _ in rows), key=lambda p: p.years)
    return Curve(str(day), str(rows[0][0]), tuple(points), rows[0][3])


def one_year_before(day: str) -> str:
    """The same calendar day a year earlier (28 February for 29 February)."""
    from datetime import date
    d = date.fromisoformat(day)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:
        return d.replace(year=d.year - 1, day=28).isoformat()


@dataclass(frozen=True)
class MonthEnd:
    month: str              # 'YYYY-MM'
    business_end: str       # the last bond market business day of the month
    date: str               # the stored curve used: the last one on a business day of the month
    ten_year: float         # par yields in percent
    two_year: float
    complete: bool          # the curve is the month's last business day

    @property
    def spread(self) -> float:
        """10-year minus 2-year, in percentage points (both are filed to two
        decimals, so the difference is rounded to two); below zero the curve
        is inverted."""
        return round(self.ten_year - self.two_year, 2)

    @property
    def note(self) -> str:
        if self.complete:
            return f"last business day of {self.month}"
        return (f"month to date: the last stored curve, {self.date}; the month ends on "
                f"{self.business_end}")


# Business days come from bond_calendar.py: the holidays are passed in as a
# list, so the SQL and the stale-rate check share one calendar. Calendar days
# from the first stored month to the end of the last are numbered back from
# each month's end among business days (ROW_NUMBER), and so are the stored
# curves on business days; the first of each is the month end.
MONTH_END_SQL = """
WITH bounds AS (
    SELECT date_trunc('month', min(date)) AS first_month,
           last_day(max(date)) AS last_day
    FROM raw.treasury_yields
), business AS (
    SELECT CAST(d AS DATE) AS day
    FROM bounds, generate_series(CAST(first_month AS TIMESTAMP), CAST(last_day AS TIMESTAMP),
                                 INTERVAL 1 DAY) AS g(d)
    WHERE isodow(CAST(d AS DATE)) <= 5 AND NOT list_contains(?::DATE[], CAST(d AS DATE))
), business_end AS (
    SELECT strftime(day, '%Y-%m') AS month, day,
           ROW_NUMBER() OVER (PARTITION BY date_trunc('month', day) ORDER BY day DESC) AS k
    FROM business
), curves AS (
    SELECT y.date,
           max(y.yield_pct) FILTER (WHERE y.tenor = '10 Yr') AS ten_year,
           max(y.yield_pct) FILTER (WHERE y.tenor = '2 Yr') AS two_year
    FROM raw.treasury_yields y JOIN business b ON b.day = y.date
    WHERE y.tenor IN ('10 Yr', '2 Yr')
    GROUP BY y.date
), last_curve AS (
    SELECT strftime(date, '%Y-%m') AS month, date, ten_year, two_year,
           ROW_NUMBER() OVER (PARTITION BY date_trunc('month', date) ORDER BY date DESC) AS k
    FROM curves
    WHERE ten_year IS NOT NULL AND two_year IS NOT NULL
)
SELECT e.month, e.day AS business_end, c.date, c.ten_year, c.two_year, c.date = e.day AS complete
FROM business_end e JOIN last_curve c ON c.month = e.month AND c.k = 1
WHERE e.k = 1
ORDER BY e.month
"""

# Runs of consecutive stored business days on which the 10-year yields less
# than the 2-year: the gaps-and-islands rule, the day's number among all
# curves minus its number among the inverted ones is constant within a run.
INVERTED_SQL = """
WITH curves AS (
    SELECT date,
           max(yield_pct) FILTER (WHERE tenor = '10 Yr') - max(yield_pct) FILTER (WHERE tenor = '2 Yr')
               AS spread
    FROM raw.treasury_yields WHERE tenor IN ('10 Yr', '2 Yr') AND NOT list_contains(?::DATE[], date)
        AND isodow(date) <= 5
    GROUP BY date
), numbered AS (
    SELECT date, spread, spread < 0 AS inverted,
           ROW_NUMBER() OVER (ORDER BY date)
           - ROW_NUMBER() OVER (PARTITION BY spread < 0 ORDER BY date) AS run
    FROM curves WHERE spread IS NOT NULL
)
SELECT min(date) AS first_day, max(date) AS last_day, count(*) AS days,
       round(min(spread), 2) AS deepest, arg_min(date, spread) AS deepest_day
FROM numbered WHERE inverted
GROUP BY run
ORDER BY first_day
"""


def _holidays(con) -> list:
    from . import bond_calendar
    last = con.execute("SELECT max(date) FROM raw.treasury_yields").fetchone()[0]
    return sorted(bond_calendar.holidays(last)) if last is not None else []


def month_end_yields(con) -> list[MonthEnd]:
    """The 10-year and 2-year par yields at every month end of the stored
    curves: the last bond market business day of each month (bond_calendar),
    or for the month still running, its latest stored curve."""
    rows = con.execute(MONTH_END_SQL, [_holidays(con)]).fetchall()
    return [MonthEnd(m, str(e), str(d), y10, y2, bool(full)) for m, e, d, y10, y2, full in rows]


@dataclass(frozen=True)
class Inversion:
    first_day: str
    last_day: str
    days: int           # stored business days in the run
    deepest: float      # the lowest 10-year minus 2-year, percentage points
    deepest_day: str


def inverted_stretches(con) -> list[Inversion]:
    """Every run of business days on which the 10-year yielded less than the
    2-year, oldest first."""
    return [Inversion(str(a), str(b), n, d, str(dd))
            for a, b, n, d, dd in con.execute(INVERTED_SQL, [_holidays(con)]).fetchall()]


def latest_10k(con, ticker: str) -> tuple[str, str] | None:
    """(filing date, accession) of the company's latest stored 10-K."""
    row = con.execute("SELECT filing_date, accession FROM raw.filings WHERE ticker = ? "
                      "AND form = '10-K' ORDER BY filing_date DESC LIMIT 1", [ticker]).fetchone()
    return (str(row[0]), row[1]) if row else None
