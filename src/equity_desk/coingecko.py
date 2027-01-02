"""Supply, market value and daily prices of the two crypto coins, from CoinGecko.

Supply is to a coin what the share count is to a stock, and no exchange
publishes it, so it comes from CoinGecko's API: two requests per coin, one for
the coin's current supply and market figures, one for a year of daily prices
and volumes.

Rules:

1. The key is read from the environment variable COINGECKO_API_KEY only and
   sent as a header. No address, cached file, manifest, log line or error
   message holds it (ingest.PoliteClient, secret_headers). Without the key the
   step is skipped with one line.
2. CoinGecko's terms do not allow its data to be passed on (docs/DATA.md), so
   the files go to data/local/coingecko, which git ignores, and not to the
   committed extract. Its terms also ask that a stored copy be refreshed at
   least every 24 hours, so this step always downloads and never answers from
   the raw cache.
3. Nothing is written until every answer has arrived and been read.
4. CoinGecko writes 0 or nothing for a figure it does not have. Both are
   stored as missing.
5. A daily price is stamped 00:00 UTC. It is the price at the end of the day
   before, which is when Binance closes that day's candle, so the two are
   compared on the day that ended (stg_coingecko_daily.close_date). The last
   point of the answer is the price of the moment, not of a midnight, and is
   left out.

The figures worked out from these files are in mart.crypto_supply and
mart.crypto_price_check.

Run:  COINGECKO_API_KEY=... python -m equity_desk.fetch --coingecko
      python -m equity_desk.refresh --offline       # load them into the warehouse
"""

from __future__ import annotations

import csv
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .ingest import FetchError, PoliteClient

KEY_VARIABLE = "COINGECKO_API_KEY"
KEY_HEADER = "x-cg-demo-api-key"
API = "https://api.coingecko.com/api/v3/"
# The free (Demo) plan allows 100 requests a minute; four are sent.
PER_SECOND = 1
FETCH_COMMAND = "python -m equity_desk.fetch --coingecko"
LOAD_COMMAND = "python -m equity_desk.refresh --offline"
SKIPPED = (f"CoinGecko skipped: {KEY_VARIABLE} is not set, so supply and market value read "
           "not available unless they were fetched before (a free key: "
           "https://www.coingecko.com/en/api)")
LICENCE = ("CoinGecko API terms (https://www.coingecko.com/en/api_terms): local copy only, "
           "not to be passed on")
# The words the terms ask to be shown with the data, and where they lead.
ATTRIBUTION, ATTRIBUTION_URL = "Powered by CoinGecko", "https://www.coingecko.com/en/api"

FOLDER = "coingecko"
SUPPLY_FILE, DAILY_FILE, MANIFEST_FILE = "supply.csv", "daily.csv", "manifest.json"
SUPPLY_FIGURES = ("circulating_supply", "total_supply", "max_supply", "price_usd", "market_cap_usd",
                  "volume_usd", "fully_diluted_usd")
SUPPLY_COLUMNS = ("coin_id", "as_of", "circulating_supply", "total_supply", "max_supply",
                  "max_supply_infinite", "price_usd", "market_cap_usd", "volume_usd",
                  "fully_diluted_usd", "retrieved_at")
DAILY_COLUMNS = ("coin_id", "stamped_at", "price_usd", "market_cap_usd", "volume_usd", "retrieved_at")


@dataclass(frozen=True)
class Coin:
    coin_id: str        # CoinGecko's name for it
    name: str
    unit: str           # what one coin is called in a supply figure


# The Binance pairs the project stores, and the coin each one prices.
COINS = {"BTCUSDT": Coin("bitcoin", "Bitcoin", "BTC"), "ETHUSDT": Coin("ethereum", "Ether", "ETH")}


# ------------------------------------------------------------ download
def client(raw_dir: Path = config.RAW_DIR, session=None, **kw) -> PoliteClient | None:
    """The CoinGecko client, or None without a key in the environment."""
    key = os.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        return None
    return PoliteClient(raw_dir / FOLDER, "equity-desk research script", max_per_second=PER_SECOND,
                        session=session, secret_headers={KEY_HEADER: key}, **kw)


def supply_url(coin_id: str) -> str:
    return (f"{API}coins/{coin_id}?localization=false&tickers=false&market_data=true"
            "&community_data=false&developer_data=false&sparkline=false")


def daily_url(coin_id: str) -> str:
    # 365 days is as far back as the free plan reaches.
    return f"{API}coins/{coin_id}/market_chart?vs_currency=usd&days=365&interval=daily"


def figure(value) -> float | None:
    """A positive, finite number, or None (rule 4)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def supply_row(doc: dict, coin_id: str, retrieved_at: str) -> dict:
    """The one row of supply.csv for a coin, from the /coins/{id} answer."""
    market = doc.get("market_data")
    if doc.get("id") != coin_id or not isinstance(market, dict) or not market.get("last_updated"):
        raise FetchError(f"{supply_url(coin_id)}: the answer has no market data for {coin_id}")

    def usd(name: str) -> float | None:
        return figure((market.get(name) or {}).get("usd"))

    as_of = datetime.fromisoformat(market["last_updated"].replace("Z", "+00:00"))
    return {"coin_id": coin_id, "as_of": _stamp(as_of),
            "circulating_supply": figure(market.get("circulating_supply")),
            "total_supply": figure(market.get("total_supply")),
            "max_supply": figure(market.get("max_supply")),
            "max_supply_infinite": str(market.get("max_supply_infinite") is True).lower(),
            "price_usd": usd("current_price"), "market_cap_usd": usd("market_cap"),
            "volume_usd": usd("total_volume"), "fully_diluted_usd": usd("fully_diluted_valuation"),
            "retrieved_at": retrieved_at}


def _stamp(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def daily_rows(doc: dict, coin_id: str, retrieved_at: str) -> list[dict]:
    """The rows of daily.csv for a coin, from the market_chart answer: one
    per midnight, oldest first (rule 5)."""
    by_stamp: dict[int, dict] = {}
    for name, column in (("prices", "price_usd"), ("market_caps", "market_cap_usd"),
                         ("total_volumes", "volume_usd")):
        for ms, value in doc.get(name) or []:
            if ms % 86_400_000 == 0:
                by_stamp.setdefault(ms, {})[column] = figure(value)
    rows = [{"coin_id": coin_id, "stamped_at": _stamp(datetime.fromtimestamp(ms / 1000, timezone.utc)),
             "price_usd": r["price_usd"], "market_cap_usd": r.get("market_cap_usd"),
             "volume_usd": r.get("volume_usd"), "retrieved_at": retrieved_at}
            for ms, r in sorted(by_stamp.items()) if r.get("price_usd") is not None]
    if not rows:
        raise FetchError(f"{daily_url(coin_id)}: the answer has no daily price")
    return rows


def folder(local_dir: Path) -> Path:
    return Path(local_dir) / FOLDER


def fetch(local_dir: Path = config.LOCAL_DIR, raw_dir: Path = config.RAW_DIR,
          get: PoliteClient | None = None) -> dict:
    """Download both coins and write the three files. Without a key nothing is
    touched and one line says so. Returns the download figures."""
    get = get or client(raw_dir)
    if get is None:
        print(SKIPPED)
        return {"skipped": True}
    supply, daily, files = [], [], []
    for coin in COINS.values():
        for name, url in ((SUPPLY_FILE, supply_url(coin.coin_id)), (DAILY_FILE, daily_url(coin.coin_id))):
            got = get.get(url, use_cache=False)
            if name == SUPPLY_FILE:
                supply.append(supply_row(got.json(), coin.coin_id, got.retrieved_at))
            else:
                daily += daily_rows(got.json(), coin.coin_id, got.retrieved_at)
            files.append({"file": name, "coin_id": coin.coin_id, "url": url,
                          "retrieved_at": got.retrieved_at})
    out = folder(local_dir)
    out.mkdir(parents=True, exist_ok=True)
    _write(out / SUPPLY_FILE, SUPPLY_COLUMNS, supply)
    _write(out / DAILY_FILE, DAILY_COLUMNS, daily)
    (out / MANIFEST_FILE).write_text(json.dumps({"licence": LICENCE, "files": files}, indent=1) + "\n")
    return {"skipped": False, "coins": len(supply), "daily_rows": len(daily),
            "requests": get.network_calls, "max_requests_in_any_second": get.max_requests_in_any_second()}


def _write(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def format_fetch(stats: dict) -> str:
    """One line on a download that ran, for the fetch command and the task log."""
    return (f"CoinGecko: {stats['coins']} coins, {stats['daily_rows']} daily prices, "
            f"{stats['requests']} network requests, at most {stats['max_requests_in_any_second']} "
            "in any one second")


# ------------------------------------------------------------ the warehouse
def load(con, local_dir: Path | None) -> None:
    """raw.crypto_coins (COINS), raw.coingecko_supply and raw.coingecko_daily.
    Without files (no key, CI, `local_dir` None) the two have no rows."""
    import pandas as pd
    supply, daily = [], []
    at = folder(local_dir) if local_dir else None
    if at and (at / MANIFEST_FILE).exists():
        urls = {(f["file"], f["url"].split("/coins/")[1].split("?")[0].split("/")[0]): f["url"]
                for f in json.loads((at / MANIFEST_FILE).read_text())["files"]}
        for name, rows in ((SUPPLY_FILE, supply), (DAILY_FILE, daily)):
            with (at / name).open(newline="") as fh:
                rows += [{**r, "source_url": urls[name, r["coin_id"]]} for r in csv.DictReader(fh)]

    con.register("crypto_coins_df", pd.DataFrame(
        [{"symbol": s, "coin_id": c.coin_id, "name": c.name, "unit": c.unit} for s, c in COINS.items()]))
    con.execute("CREATE OR REPLACE TABLE raw.crypto_coins AS SELECT * FROM crypto_coins_df")
    for table, rows, columns, stamp in (("coingecko_supply", supply, SUPPLY_COLUMNS, "as_of"),
                                        ("coingecko_daily", daily, DAILY_COLUMNS, "stamped_at")):
        con.register(f"{table}_df", pd.DataFrame(rows, columns=[*columns, "source_url"], dtype=object))
        casts = []
        for c in (*columns, "source_url"):
            if c == stamp:
                casts.append(f"strptime(CAST({c} AS VARCHAR), '%Y-%m-%dT%H:%M:%SZ') AS {c}")
            elif c == "max_supply_infinite":
                casts.append(f"CAST({c} AS BOOLEAN) AS {c}")
            elif c in SUPPLY_FIGURES:
                casts.append(f"CAST(nullif(CAST({c} AS VARCHAR), '') AS DOUBLE) AS {c}")
            else:
                casts.append(f"CAST({c} AS VARCHAR) AS {c}")
        con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT {', '.join(casts)} FROM {table}_df")


# ------------------------------------------------------------ what the view reads
@dataclass(frozen=True)
class Figure:
    """One row of mart.crypto_supply."""

    metric: str
    label: str
    unit: str               # "usd", "coins", "pct"
    value: float | None
    formula: str
    reason: str | None
    as_sent: float | None   # CoinGecko's own figure for the same thing, where it sends one
    retrieved_at: str
    source_url: str


@dataclass(frozen=True)
class DayCheck:
    """One row of mart.crypto_price_check."""

    day: str
    binance_close: float
    coingecko_price: float
    gap: float
    binance_retrieved_at: str
    coingecko_retrieved_at: str


def figures(con, symbol: str) -> list[Figure]:
    return [Figure(*r) for r in con.execute(
        "SELECT metric, label, unit, value, formula, reason, as_sent, retrieved_at, source_url "
        "FROM mart.crypto_supply WHERE symbol = ? ORDER BY position", [symbol]).fetchall()]


def price_checks(con, symbol: str) -> list[DayCheck]:
    return [DayCheck(*r) for r in con.execute(
        "SELECT CAST(date AS VARCHAR), binance_close, coingecko_price, gap, binance_retrieved_at, "
        "coingecko_retrieved_at FROM mart.crypto_price_check WHERE symbol = ? ORDER BY date",
        [symbol]).fetchall()]
