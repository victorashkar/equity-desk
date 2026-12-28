"""Named watchlists mixing stocks, ETFs and crypto pairs, and the price
changes shown for each entry.

Storage: a small SQLite file (config.WATCHLIST_DB), separate from the DuckDB
warehouse. The warehouse is rebuilt from the extract and the app opens it
read-only; a watchlist is something the user typed and must survive a rebuild.

Price changes are on the stored daily closes (split-adjusted, not
dividend-adjusted, the same closes the chart draws):

  1 day    last close / previous stored close - 1. For stocks and ETFs the
           previous close is the previous trading day; crypto trades every
           day, so it is the previous calendar day.
  1 month  last close / close one calendar month earlier - 1
  1 year   last close / close one calendar year earlier - 1

Beside the 1-month and 1-year price changes, the total return over the same
dates (from the same base close) counts the cash dividends going ex in
between, each reinvested at its ex-date close (mart.total_return_index,
dividends.py):

  total return  index on the last date / index on the base date - 1

For a symbol without dividends (crypto, a stock that pays none) the two are
equal; a day without a stored dividend adds the price return, never a zero.

"One month earlier" is the same day of the month before, moved back to that
month's last day when it does not exist (31 March -> 28 or 29 February). If
markets were closed that day, the last close on or before it is used, so a
Saturday becomes the Friday before. When the stored history does not reach
that far back the change is None and the app shows "not available".
"""

from __future__ import annotations

import calendar
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

MAX_NAME_LENGTH = 40
PERIODS = (("1d", "1 day"), ("1m", "1 month"), ("1y", "1 year"))
# Periods that also get the total return, dividends reinvested.
TOTAL_PERIODS = ("1m", "1y")

SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlists (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watchlist_items (
    watchlist_id INTEGER NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    symbol       TEXT NOT NULL,
    added_at     TEXT NOT NULL,
    position     INTEGER NOT NULL,
    PRIMARY KEY (watchlist_id, symbol)
);
"""


class WatchlistError(ValueError):
    """A request the store refuses, with a message the app shows as is."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WatchlistStore:
    """Create, rename and delete named lists and add or remove symbols.

    Each call opens its own SQLite connection, so the store can be used from
    the app's callback threads. `symbols` is the set a list may hold (the
    symbols with stored prices); None accepts any symbol.
    """

    def __init__(self, path: Path | str, symbols: Iterable[str] | None = None):
        self.path = Path(path)
        self.allowed = None if symbols is None else set(symbols)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA foreign_keys = ON")
        return con

    # ------------------------------------------------------------ reading
    def names(self) -> list[str]:
        """Lists in the order they were created."""
        with closing(self._connect()) as con:
            return [r[0] for r in con.execute("SELECT name FROM watchlists ORDER BY id")]

    def symbols(self, name: str) -> list[str]:
        """Symbols of one list in the order they were added."""
        with closing(self._connect()) as con:
            wid = self._id(con, name)
            return [r[0] for r in con.execute(
                "SELECT symbol FROM watchlist_items WHERE watchlist_id=? ORDER BY position",
                [wid])]

    # ------------------------------------------------------------ lists
    def create(self, name: str) -> str:
        name = self._clean_name(name)
        with closing(self._connect()) as con, con:
            self._refuse_taken(con, name)
            con.execute("INSERT INTO watchlists (name, created_at) VALUES (?, ?)", [name, _now()])
        return name

    def rename(self, old: str, new: str) -> str:
        new = self._clean_name(new)
        with closing(self._connect()) as con, con:
            wid = self._id(con, old)
            if new.lower() != old.strip().lower():
                self._refuse_taken(con, new)
            con.execute("UPDATE watchlists SET name=? WHERE id=?", [new, wid])
        return new

    def delete(self, name: str) -> None:
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM watchlists WHERE id=?", [self._id(con, name)])

    # ------------------------------------------------------------ entries
    def add(self, name: str, symbol: str) -> None:
        symbol = (symbol or "").strip().upper()
        if not symbol:
            raise WatchlistError("Choose a symbol to add.")
        if self.allowed is not None and symbol not in self.allowed:
            raise WatchlistError(f"{symbol} has no stored prices, so it cannot be watched.")
        with closing(self._connect()) as con, con:
            wid = self._id(con, name)
            if con.execute("SELECT 1 FROM watchlist_items WHERE watchlist_id=? AND symbol=?",
                           [wid, symbol]).fetchone():
                raise WatchlistError(f"{symbol} is already in {name}.")
            pos = con.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM watchlist_items "
                              "WHERE watchlist_id=?", [wid]).fetchone()[0]
            con.execute("INSERT INTO watchlist_items VALUES (?, ?, ?, ?)",
                        [wid, symbol, _now(), pos])

    def remove(self, name: str, symbol: str) -> None:
        with closing(self._connect()) as con, con:
            cur = con.execute("DELETE FROM watchlist_items WHERE watchlist_id=? AND symbol=?",
                              [self._id(con, name), symbol])
            if cur.rowcount == 0:
                raise WatchlistError(f"{symbol} is not in {name}.")

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _clean_name(name: str | None) -> str:
        name = " ".join((name or "").split())
        if not name:
            raise WatchlistError("A watchlist needs a name.")
        if len(name) > MAX_NAME_LENGTH:
            raise WatchlistError(f"Keep the name to {MAX_NAME_LENGTH} characters or fewer.")
        return name

    @staticmethod
    def _refuse_taken(con, name: str) -> None:
        # The name column compares without case, so "Crypto" and "crypto" clash.
        if con.execute("SELECT 1 FROM watchlists WHERE name=?", [name]).fetchone():
            raise WatchlistError(f"A watchlist called {name} already exists.")

    @staticmethod
    def _id(con, name: str | None) -> int:
        row = con.execute("SELECT id FROM watchlists WHERE name=?",
                          [(name or "").strip()]).fetchone()
        if row is None:
            raise WatchlistError(f"There is no watchlist called {name}.")
        return row[0]


# ---------------------------------------------------------------- price changes

def months_back(d: date, months: int) -> date:
    """The same day `months` calendar months earlier, clamped to the end of
    the month: months_back(2026-03-31, 1) = 2026-02-28."""
    y, m = divmod(d.year * 12 + (d.month - 1) - months, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


@dataclass(frozen=True)
class Change:
    base_date: date
    base_close: float
    pct: float          # 0.05 = +5%


@dataclass(frozen=True)
class TotalChange:
    base_date: date
    pct: float          # total return, dividends reinvested at the ex-date close
    dividends: float    # cash per share going ex after base_date up to the last date


@dataclass(frozen=True)
class Quote:
    symbol: str
    asset_class: str
    last_date: date
    last_close: float
    changes: dict[str, Change | None]   # keys of PERIODS
    spark_dates: list[date]             # the last year of closes, for the sparkline
    spark_closes: list[float]
    total: dict[str, TotalChange | None] | None = None   # keys of TOTAL_PERIODS


def _close_on_or_before(dates: list[date], closes: list[float], target: date):
    """Index of the last stored close dated on or before target, or None."""
    lo, hi = 0, len(dates)
    while lo < hi:                       # bisect_right on the sorted dates
        mid = (lo + hi) // 2
        if dates[mid] <= target:
            lo = mid + 1
        else:
            hi = mid
    return lo - 1 if lo > 0 else None


def changes_from(dates: list[date], closes: list[float]) -> dict[str, Change | None]:
    """1-day, 1-month and 1-year price change from closes sorted by date."""
    out: dict[str, Change | None] = {k: None for k, _ in PERIODS}
    if not dates:
        return out
    last_d, last_c = dates[-1], closes[-1]

    def change(i):
        if i is None or closes[i] in (None, 0):
            return None
        return Change(dates[i], closes[i], last_c / closes[i] - 1)

    out["1d"] = change(len(dates) - 2 if len(dates) > 1 else None)
    out["1m"] = change(_close_on_or_before(dates, closes, months_back(last_d, 1)))
    out["1y"] = change(_close_on_or_before(dates, closes, months_back(last_d, 12)))
    return out


def total_changes_from(dates: list[date], index: list[float], dividends: list[float],
                       changes: dict[str, Change | None]) -> dict[str, TotalChange | None]:
    """The total return over each of TOTAL_PERIODS, from the same base date
    as the price change: index_last / index_base - 1, with the dividends per
    share going ex after the base date. None where the price change is None."""
    out: dict[str, TotalChange | None] = {}
    for k in TOTAL_PERIODS:
        ch = changes.get(k)
        i = _close_on_or_before(dates, index, ch.base_date) if ch else None
        out[k] = (None if i is None or not index[i] else
                  TotalChange(dates[i], index[-1] / index[i] - 1, sum(dividends[i + 1:])))
    return out


def quote(con, symbol: str) -> Quote | None:
    """Last close, changes (price and total return) and a one-year sparkline
    for one stored symbol."""
    rows = con.execute("SELECT date, close, asset_class, total_return_index, dividend "
                       "FROM mart.total_return_index WHERE symbol=? ORDER BY date",
                       [symbol]).fetchall()
    if not rows:
        return None
    dates = [r[0] for r in rows]
    closes = [r[1] for r in rows]
    start = months_back(dates[-1], 12)
    first = next(i for i, d in enumerate(dates) if d >= start)
    changes = changes_from(dates, closes)
    total = total_changes_from(dates, [r[3] for r in rows], [r[4] for r in rows], changes)
    return Quote(symbol, rows[-1][2], dates[-1], closes[-1], changes,
                 dates[first:], closes[first:], total)
