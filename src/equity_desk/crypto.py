"""Bitcoin and ether: market value, supply and turnover from CoinGecko, and
CoinGecko's price against the stored Binance close.

Source: the CoinGecko API with a free Demo key, read from COINGECKO_API_KEY and
nowhere else and sent as a request header (ingest.PoliteClient's
secret_headers), never in an address. Without a key the fetch is skipped.

What may be kept (CoinGecko API terms, version of 5 September 2025, read on
1 January 2027; docs/DATA.md quotes them): an application may keep a copy,
refreshed at least every 24 hours and kept secure, but may not pass the data
on. So nothing from CoinGecko is committed: the store is config.CRYPTO_DIR,
ignored by git and readable by its owner only, and the repository's own
warehouse, tests and frozen scores are built without it.

The rules, in order (the arithmetic is SQL, in the dbt models named here):

1. Day. CoinGecko's daily row stamped 00:00 UTC on day D is the price at that
   moment, the one at which day D-1 ends. Only rows stamped exactly midnight
   are days; the last row of an answer is the price 'now' and is left out.
2. History (merge). The free key reaches back 365 days, so every refresh asks
   for all of them and adds the new ones; a day that has left the window stays.
   CoinGecko still corrects its last days: a stored day that comes back
   different takes the new value and the old one goes to changes.csv with both
   retrieval times. Nothing changes without a line there.
3. Supply (stg_crypto_daily). Market value / price of the same row: the
   circulating supply CoinGecko used that day, which the free key does not
   give as a history of its own. Marked derived. mart.crypto_supply checks it
   against the circulating supply reported on the same day, within
   SUPPLY_TOLERANCE.
4. Growth (mart.crypto_daily). That supply over the one 52 weeks (364 days)
   earlier, minus 1. Not 365 days: 365 midnights span 364 days, so this is
   the longest growth a first fetch can give.
5. Two sources (mart.crypto_daily). Binance's candle of day D-1 closes at
   00:00 UTC of day D, so that close belongs beside CoinGecko's row of day D.
   Joining on the dates as printed would be a day off; mart.crypto_alignment
   measures the median gap at this alignment and one day either way, and a
   schema test fails when this one is not the smallest.

Run:  python -m equity_desk.fetch --crypto     (then python -m equity_desk.refresh --offline)
      python -m equity_desk.crypto --delete    removes every CoinGecko file and cached answer
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config
from .ingest import FetchError, PoliteClient

KEY_VARIABLE = "COINGECKO_API_KEY"
KEY_HEADER = "x-cg-demo-api-key"
API = "https://api.coingecko.com/api/v3/"
# A Demo key allows 100 calls a minute; one refresh makes four.
PER_SECOND = 1.0
DAYS = 365                       # the furthest back a free key reaches
REFRESH_HOURS = 24               # the terms: refresh a stored copy at least this often
SKIPPED = (f"CoinGecko skipped: {KEY_VARIABLE} is not set, so the crypto page keeps what it has "
           "(a free key: https://www.coingecko.com/en/api)")

SUPPLY_TOLERANCE = 0.001         # mart.crypto_supply; bitcoin issues about 0.002% of its supply a day
LARGE_GAP = 0.005                # mart.crypto_daily
GROWTH_DAYS = 364                # mart.crypto_daily


@dataclass(frozen=True)
class Coin:
    coin_id: str                 # CoinGecko's
    symbol: str                  # the Binance pair stored in raw.prices
    name: str
    unit: str


COINS = (Coin("bitcoin", "BTCUSDT", "Bitcoin", "BTC"), Coin("ethereum", "ETHUSDT", "Ether", "ETH"))
BY_SYMBOL = {c.symbol: c for c in COINS}

DAILY, SUPPLY, CHANGES, MANIFEST = "daily.csv", "supply.csv", "changes.csv", "manifest.json"
VALUES = ("price_usd", "market_cap_usd", "volume_usd")
DAILY_COLUMNS = ("coin_id", "stamped_at", *VALUES, "retrieved_at")
SUPPLY_COLUMNS = ("coin_id", "as_of", "circulating_supply", "total_supply", "max_supply",
                  "max_supply_infinite", *VALUES, "fully_diluted_usd", "retrieved_at")
CHANGE_COLUMNS = ("coin_id", "stamped_at", "field", "old_value", "new_value", "old_retrieved_at",
                  "retrieved_at")


# ------------------------------------------------------------ download
def client(raw_dir: Path, session=None, **kw) -> PoliteClient | None:
    """The CoinGecko client, or None without a key in the environment."""
    key = os.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        return None
    return PoliteClient(raw_dir / "coingecko", "equity-desk research script",
                        max_per_second=PER_SECOND, session=session,
                        secret_headers={KEY_HEADER: key}, **kw)


def history_url(coin_id: str) -> str:
    return f"{API}coins/{coin_id}/market_chart?vs_currency=usd&days={DAYS}&interval=daily"


def coin_url(coin_id: str) -> str:
    return (f"{API}coins/{coin_id}?localization=false&tickers=false&market_data=true"
            "&community_data=false&developer_data=false&sparkline=false")


def _stamp(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _positive(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < float("inf")


def daily_rows(coin_id: str, doc: dict, retrieved_at: str) -> list[dict]:
    """The rows of one market_chart answer stamped midnight UTC (rule 1),
    oldest first. A day on which one of the three values is missing or not
    positive is left out: it is a day CoinGecko has no figure for."""
    series = []
    for name in ("prices", "market_caps", "total_volumes"):
        got: dict[int, float] = {}
        for ms, value in doc[name]:
            if ms % 86_400_000:
                continue
            if got.setdefault(ms, value) != value:
                raise FetchError(f"CoinGecko sent two different {name} for {coin_id} on one day")
        series.append(got)
    out = []
    for ms in sorted(set(series[0]) & set(series[1]) & set(series[2])):
        values = [s[ms] for s in series]
        if all(_positive(v) for v in values):
            out.append({"coin_id": coin_id,
                        "stamped_at": _stamp(datetime.fromtimestamp(ms / 1000, timezone.utc)),
                        **{k: repr(float(v)) for k, v in zip(VALUES, values)},
                        "retrieved_at": retrieved_at})
    return out


def supply_row(coin_id: str, doc: dict, retrieved_at: str) -> dict:
    """The current supply and the price, market value and volume of the same
    moment. An empty max_supply with max_supply_infinite true is a coin
    without a maximum; without that flag the maximum is not known."""
    m = doc["market_data"]

    def number(v) -> str:
        return repr(float(v)) if _positive(v) else ""
    row = {"coin_id": coin_id,
           "as_of": _stamp(datetime.fromisoformat(m["last_updated"].replace("Z", "+00:00"))),
           **{k: number(m.get(k)) for k in ("circulating_supply", "total_supply", "max_supply")},
           "max_supply_infinite": "true" if m.get("max_supply_infinite") is True else "false",
           "price_usd": number(m["current_price"].get("usd")),
           "market_cap_usd": number(m["market_cap"].get("usd")),
           "volume_usd": number(m["total_volume"].get("usd")),
           "fully_diluted_usd": number(m.get("fully_diluted_valuation", {}).get("usd")),
           "retrieved_at": retrieved_at}
    missing = [k for k in ("circulating_supply", *VALUES) if not row[k]]
    if missing:
        raise FetchError(f"CoinGecko sent no {', '.join(missing)} for {coin_id}")
    return row


# ------------------------------------------------------------ the store
def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _write(path: Path, text: str) -> None:
    """Replace a file of the store in one step, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".part")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
                   newline="", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _write_rows(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    import io
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    _write(path, out.getvalue())


def merge(stored: list[dict], fresh: list[dict]) -> tuple[list[dict], list[dict]]:
    """(every day once, the changes) after adding `fresh` to `stored` (rule 2).
    A day that comes back the same keeps its row, first retrieval time and
    all; one that differs takes the new row and gives a change per value."""
    rows = {(r["coin_id"], r["stamped_at"]): r for r in stored}
    changes = []
    for new in fresh:
        key = (new["coin_id"], new["stamped_at"])
        old = rows.get(key)
        if old is not None:
            moved = [f for f in VALUES if float(old[f]) != float(new[f])]
            if not moved:
                continue
            changes += [{"coin_id": key[0], "stamped_at": key[1], "field": f, "old_value": old[f],
                         "new_value": new[f], "old_retrieved_at": old["retrieved_at"],
                         "retrieved_at": new["retrieved_at"]} for f in moved]
        rows[key] = new
    return [rows[k] for k in sorted(rows)], changes


def fetch(raw_dir: Path = config.RAW_DIR, store: Path | None = None,
          cg: PoliteClient | None = None) -> dict:
    """Ask CoinGecko for the last 365 days and the current supply of each coin
    and add them to the store. Always from the network: a cached answer would
    be older than the terms allow. Without a key nothing is touched."""
    store = Path(store or config.CRYPTO_DIR)
    cg = cg or client(raw_dir)
    if cg is None:
        print(SKIPPED)
        return {"skipped": True}
    daily, supply = read(store / DAILY), read(store / SUPPLY)
    before = len(daily)
    changes: list[dict] = []
    files = []
    for coin in COINS:
        got = cg.get(history_url(coin.coin_id), use_cache=False)
        daily, moved = merge(daily, daily_rows(coin.coin_id, got.json(), got.retrieved_at))
        changes += moved
        files.append({"file": DAILY, "url": got.url, "retrieved_at": got.retrieved_at})
        got = cg.get(coin_url(coin.coin_id), use_cache=False)
        row = supply_row(coin.coin_id, got.json(), got.retrieved_at)
        if not any((r["coin_id"], r["as_of"]) == (row["coin_id"], row["as_of"]) for r in supply):
            supply.append(row)
        files.append({"file": SUPPLY, "url": got.url, "retrieved_at": got.retrieved_at})
    os.chmod(cg.cache_dir, 0o700)
    # The changes are written first: a run cut short can then repeat a line of
    # changes.csv, but never leave a changed day without one.
    _write_rows(store / CHANGES, CHANGE_COLUMNS, read(store / CHANGES) + changes)
    _write_rows(store / DAILY, DAILY_COLUMNS, daily)
    _write_rows(store / SUPPLY, SUPPLY_COLUMNS,
                sorted(supply, key=lambda r: (r["coin_id"], r["as_of"])))
    _write(store / MANIFEST, json.dumps(
        {"licence": "CoinGecko API terms: local copy only, not to be passed on", "files": files},
        indent=1) + "\n")
    return {"skipped": False, "coins": len(COINS), "days": len(daily),
            "new_days": len(daily) - before, "changed_values": len(changes),
            "requests": cg.network_calls}


def format_fetch(s: dict) -> str:
    if s["skipped"]:
        return "CoinGecko: skipped"
    return (f"CoinGecko: {s['coins']} coins, {s['days']:,} days stored, {s['new_days']:,} of them new, "
            f"{s['changed_values']} stored values changed (each in {CHANGES}), {s['requests']} requests")


def delete(raw_dir: Path = config.RAW_DIR, store: Path | None = None) -> list[Path]:
    """Remove the store and the cached answers (the terms ask for this when the
    licence ends). The warehouse drops them at its next rebuild."""
    gone = [p for p in (Path(store or config.CRYPTO_DIR), Path(raw_dir) / "coingecko") if p.exists()]
    for p in gone:
        shutil.rmtree(p)
    return gone


# ------------------------------------------------------------ the warehouse
def load(con, store: Path | None) -> None:
    """raw.crypto_coins (the two coins and their Binance pairs) and the three
    files of the store: raw.crypto_daily, raw.crypto_supply and
    raw.crypto_changes, without rows where there is no store. Moments are
    UTC, in columns without a time zone."""
    import pandas as pd
    con.register("crypto_coins_df", pd.DataFrame([vars(c) for c in COINS]))
    con.execute("CREATE OR REPLACE TABLE raw.crypto_coins AS SELECT * FROM crypto_coins_df")
    types = {"coin_id": "VARCHAR", "field": "VARCHAR", "max_supply_infinite": "BOOLEAN",
             "stamped_at": "TIMESTAMP", "as_of": "TIMESTAMP", "retrieved_at": "VARCHAR",
             "old_retrieved_at": "VARCHAR"}
    for name, columns in ((DAILY, DAILY_COLUMNS), (SUPPLY, SUPPLY_COLUMNS), (CHANGES, CHANGE_COLUMNS)):
        rows = read(Path(store) / name) if store else []
        table = f"crypto_{Path(name).stem}"
        con.register(f"{table}_df", pd.DataFrame(rows, columns=columns, dtype=object))
        # strptime, so the 'Z' never moves a moment into the session's time zone
        cast = ", ".join(
            f"strptime(CAST({c} AS VARCHAR), '%Y-%m-%dT%H:%M:%SZ') AS {c}" if types.get(c) == "TIMESTAMP"
            else f"CAST(nullif(CAST({c} AS VARCHAR), '') AS {types.get(c, 'DOUBLE')}) AS {c}"
            for c in columns)
        con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT {cast} FROM {table}_df")


def rows(con, sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def daily(con, symbol: str) -> list[dict]:
    return rows(con, "SELECT * FROM mart.crypto_daily WHERE symbol = ? ORDER BY stamped_at", [symbol])


def supplies(con, symbol: str) -> list[dict]:
    """Every stored supply reading of a coin, oldest first; the last is the
    one the page's key figures come from."""
    return rows(con, "SELECT * FROM mart.crypto_supply WHERE symbol = ? ORDER BY as_of", [symbol])


def alignment(con, symbol: str) -> dict[int, dict]:
    return {r["offset_days"]: r for r in rows(
        con, "SELECT * FROM mart.crypto_alignment WHERE symbol = ? ORDER BY offset_days", [symbol])}


def closes(con, symbol: str) -> dict[datetime, float]:
    """{the moment a Binance candle closes: its close}: 00:00 UTC of the next day."""
    return {datetime.combine(d, datetime.min.time()) + timedelta(days=1): c for d, c in con.execute(
        "SELECT date, close FROM raw.prices WHERE symbol = ? ORDER BY date", [symbol]).fetchall()}


def refresh_due(retrieved_at: str, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    got = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
    return now - got > timedelta(hours=REFRESH_HOURS)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="The local CoinGecko store")
    ap.add_argument("--delete", action="store_true", required=True,
                    help="remove every stored CoinGecko figure and cached answer")
    ap.parse_args(argv)
    gone = delete()
    print("\n".join(f"removed {p}" for p in gone) or "nothing stored")
    print("Rebuild the warehouse to drop them there too: python -m equity_desk.refresh --offline")


if __name__ == "__main__":
    main()
