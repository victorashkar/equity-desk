"""What each reader of the weekly report (weekly_report.py) may see.

A reader never gets the warehouse. It gets a `room`: an empty in-memory DuckDB
database into which only that reader's rows are copied. Three limits are applied
while copying, so no reader can forget one:

  its own tables   price: closes of the watchlist. Fundamentals: figures of
                   10-Ks and 10-Qs. Macro: Treasury yields and the G10 series.
                   A query for another reader's table finds no such table.
  known by then    only rows known by the week's last day (Sunday): a close or a
                   yield of a day up to it, a figure from a filing made by it, a
                   macro value FRED or the OECD's lag dates up to it.
  the seal         no close of the sealed last quarter of a price history
                   (holdout.py). Of the sealed rows only the dates are read, to
                   find where the sealed part starts.

After copying, the room is locked: it can open no file and attach no database.
The skeptic gets no room at all, only what the three readers wrote and the
week's records of the rule log.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import duckdb

from .rules_backtest import open_closes

PRICE, FILINGS, MACRO = "price", "fundamentals", "macro"
# A year of returns is read (risk.py), and a few days for the close before it.
CLOSES_BACK = timedelta(days=400)


@dataclass(frozen=True)
class Week:
    """An ISO week, Monday to Sunday, written 2024-W18."""
    key: str
    start: date
    end: date

    @classmethod
    def parse(cls, key: str) -> Week:
        m = re.fullmatch(r"(\d{4})-W(\d{2})", key or "")
        if not m:
            raise ValueError(f"{key!r} is not a week; write it as 2024-W18")
        try:
            monday = date.fromisocalendar(int(m[1]), int(m[2]), 1)
        except ValueError:
            raise ValueError(f"{key!r} is not a week: {m[1]} has no week {int(m[2])}") from None
        return cls(key, monday, monday + timedelta(days=6))

    @classmethod
    def of(cls, day: date) -> Week:
        year, week, _ = day.isocalendar()
        return cls.parse(f"{year}-W{week:02d}")


# Table of the room: the query that fills it from the warehouse. The price reader's
# are run once a symbol, each up to `last`, so that no sealed row is even scanned.
TABLES: dict[str, dict[str, str]] = {
    PRICE: {
        "mart.total_return_index": """
            SELECT symbol, asset_class, date, total_return_index FROM mart.total_return_index
            WHERE symbol = $symbol AND date <= $last AND date >= $closes_from""",
        # Dates only, so that a reader can say why it has no close.
        "history": """
            SELECT symbol, any_value(asset_class) AS asset_class, $open_through::DATE AS open_through,
                   max(date) AS last_stored, any_value(source_url) AS source_url
            FROM raw.prices WHERE symbol = $symbol AND date <= $end GROUP BY symbol""",
    },
    FILINGS: {
        "companies": "SELECT ticker, name FROM raw.companies",
        "figures": """
            SELECT ticker, basis, concept, fiscal_year, fiscal_quarter, period_end, value, tag,
                   accession, form, filed, known_from
            FROM staging.figure_vintages WHERE known_from <= $end""",
        "filings": "SELECT ticker, accession, url FROM raw.filings WHERE filing_date <= $end_text",
    },
    MACRO: {
        "yields": "SELECT date, tenor, yield_pct FROM raw.treasury_yields WHERE date <= $end",
        "concepts": "SELECT * FROM raw.macro_concepts",
        # As in the macro_monthly mart: the value in force on the last day.
        "series": """
            SELECT currency, concept, provider, series_id, frequency, period_end, value, known_from
            FROM staging.stg_macro_values
            WHERE known_from <= $end AND known_to >= $end""",
    },
}


def open_through(con, symbol: str) -> date | None:
    """The last day before the symbol's holdout, from the dates alone."""
    days = [d for d, in con.execute("SELECT date FROM raw.prices WHERE symbol = ? ORDER BY date",
                                    [symbol]).fetchall()]
    n = open_closes(len(days))
    return days[n - 1] if n else None


def room(con, reader: str, week: Week, symbols: Sequence[str] = ()) -> duckdb.DuckDBPyConnection:
    """A database that holds `reader`'s rows known by the end of `week`, and nothing else."""
    values = {"end": week.end, "end_text": week.end.isoformat(), "closes_from": week.start - CLOSES_BACK}
    fills = [values]
    if reader == PRICE:
        known = [(s, open_through(con, s)) for s in dict.fromkeys(symbols)]
        fills = [{**values, "symbol": s, "open_through": o, "last": min(o or date.min, week.end)}
                 for s, o in known] or [{**values, "symbol": None, "open_through": None, "last": None}]
    own = duckdb.connect(":memory:")
    for table, sql in TABLES[reader].items():
        if "." in table:
            own.execute(f"CREATE SCHEMA IF NOT EXISTS {table.split('.')[0]}")
        for n, fill in enumerate(fills):
            found = con.execute(sql, {k: v for k, v in fill.items() if re.search(rf"\${k}\b", sql)})
            columns = ", ".join(f'"{d[0]}" {d[1]}' for d in found.description)
            if n == 0:
                own.execute(f"CREATE TABLE {table} ({columns})")
            own.register("incoming", found.df())
            own.execute(f"INSERT INTO {table} SELECT * FROM incoming")
            own.unregister("incoming")
    own.execute("SET python_enable_replacements = false")
    own.execute("SET enable_external_access = false")
    own.execute("SET lock_configuration = true")
    return own
