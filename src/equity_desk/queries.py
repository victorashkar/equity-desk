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
}


def fmt(value: float | None, kind: str) -> str:
    """Format a figure for display. Missing values are said to be missing."""
    if value is None:
        return NOT_AVAILABLE
    if kind == "pct":
        return f"{value * 100:.1f}%"
    if kind == "x":
        return f"{value:.2f}x"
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


def companies(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute("SELECT ticker, name, sic, sic_description FROM raw.companies ORDER BY ticker")
    return [dict(zip(("ticker", "name", "sic", "sic_description"), r)) for r in rows.fetchall()]


def fiscal_years(con, ticker: str, last: int = 3) -> list[int]:
    rows = con.execute("SELECT DISTINCT fiscal_year FROM staging.fundamentals WHERE ticker=? "
                       "ORDER BY fiscal_year DESC LIMIT ?", [ticker, last]).fetchall()
    return sorted(r[0] for r in rows)


def statement(con, ticker: str, statement_name: str, years: list[int]) -> list[Line]:
    """The statement's lines for the years shown. A core line the filings do
    not report reads "not available"; a bank line (net interest income,
    provision for credit losses) is left out when none of the years has it."""
    concepts = con.execute(
        "SELECT concept, label, explain, unit, core FROM staging.concepts WHERE statement=? "
        "ORDER BY position", [statement_name]).fetchall()
    facts = con.execute(
        "SELECT concept, fiscal_year, value, tag, accession FROM staging.fundamentals "
        "WHERE ticker=? AND fiscal_year IN (SELECT unnest(?))", [ticker, years]).fetchall()
    by_key = {(c, y): (v, t, a) for c, y, v, t, a in facts}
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
        out.append(Line(concept, label, explain, values, sources))
    return out


def ratios(con, ticker: str, years: list[int]) -> list[dict]:
    rows = con.execute("SELECT ratio, fiscal_year, value, formula FROM mart.ratios "
                       "WHERE ticker=? AND fiscal_year IN (SELECT unnest(?))",
                       [ticker, years]).fetchall()
    by_ratio: dict[str, dict] = {}
    for name, year, value, formula in rows:
        label, kind = RATIO_LABELS[name]
        entry = by_ratio.setdefault(name, {"ratio": name, "label": label, "formula": formula,
                                           "values": {}})
        entry["values"][year] = fmt(value, kind)
    return [by_ratio[k] for k in RATIO_LABELS if k in by_ratio]


def valuation_snapshot(con, ticker: str) -> dict | None:
    cur = con.execute("SELECT * FROM mart.valuation_snapshot WHERE ticker=?", [ticker])
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))


def price_history(con, symbol: str) -> list[tuple]:
    return con.execute("SELECT date, open, high, low, close, volume FROM raw.prices "
                       "WHERE symbol=? ORDER BY date", [symbol]).fetchall()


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

    @property
    def symbols(self) -> int:
        return len(self.priced) + len(self.other_symbols)

    def price_sentence(self) -> str:
        others = ", ".join(f"{s} ({c})" for s, c in self.other_symbols)
        return (f"Daily prices are stored for {len(self.priced)} of the {self.companies} companies "
                f"({', '.join(self.priced)})" + (f" and for {others}" if others else "") + ".")


def coverage(con) -> Coverage:
    priced = con.execute("SELECT DISTINCT c.ticker FROM raw.companies c JOIN raw.prices p "
                         "ON p.symbol = c.ticker ORDER BY 1").fetchall()
    others = con.execute("SELECT DISTINCT symbol, asset_class FROM raw.prices WHERE symbol NOT IN "
                         "(SELECT ticker FROM raw.companies) ORDER BY asset_class DESC, symbol").fetchall()
    text = con.execute("SELECT count(DISTINCT ticker), count(*), coalesce(sum(passages), 0) "
                       "FROM raw.filing_documents").fetchone()
    return Coverage(
        companies=con.execute("SELECT count(*) FROM raw.companies").fetchone()[0],
        priced=tuple(r[0] for r in priced), other_symbols=tuple((s, c) for s, c in others),
        with_text=text[0], text_filings=text[1], passages=int(text[2]))


def has_filing_text(con, ticker: str) -> int:
    """Number of this company's filings whose text is loaded (0 = none)."""
    return con.execute("SELECT count(*) FROM raw.filing_documents WHERE ticker=?",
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
        FROM raw.filings f LEFT JOIN raw.filing_documents d USING (accession)
        {where}
        ORDER BY f.filing_date DESC, f.ticker""", [ticker] if ticker else [])
    return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
