"""Made-up answers in the shape of CoinGecko's, for the tests of the crypto page.

NOT CoinGecko's figures. Its API terms do not allow its data to be passed on,
so no recorded answer is committed; every value here is worked out from the
stored Binance closes and round numbers by the rules below, and the page is
checked on them exactly as it is on a real store.

Bitcoin's supply is set to 20,010,000 coins on 22 December 2026 and 450 fewer
each day before; ether's to 120,000,000, 2,000 fewer each day before.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from equity_desk import config, crypto

KEY = "CG-made/up+key0123456789"
LAST = date(2026, 12, 22)        # the last midnight of the first answer
RETRIEVED = "2026-12-22T09:00:00Z"
SUPPLY = {"bitcoin": (20_010_000.0, 450.0), "ethereum": (120_000_000.0, 2_000.0)}
# The one day worked by hand in test_crypto.py, and one day the two sources
# are set 2% apart.
HAND_PRICE = 45_000.0
FAR_DAY = date(2026, 10, 1)


def closes(symbol: str) -> dict[date, float]:
    with (config.EXTRACT_DIR / "prices" / f"{symbol}.csv").open() as fh:
        return {date.fromisoformat(r["date"]): float(r["close"]) for r in csv.DictReader(fh)}


def ms(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp() * 1000)


def price(coin_id: str, day: date, close: dict[date, float]) -> float:
    """Binance's close of the day that ends at this midnight, 0.05% or 0.1% up
    or down in turn; 2% up on FAR_DAY; a round 45,000 for bitcoin on LAST."""
    if coin_id == "bitcoin" and day == LAST:
        return HAND_PRICE
    off = 0.02 if day == FAR_DAY else (0.0005, -0.001, 0.001, -0.0005)[day.toordinal() % 4]
    return round(close[day - timedelta(days=1)] * (1 + off), 2)


def history(coin_id: str, last: date = LAST, days: int = 365, shift: int = 0,
            edit: dict[date, float] | None = None) -> dict:
    """A market_chart answer: `days` midnights up to `last`, then the row of
    'now'. `shift` stamps every row that many days late; `edit` gives other
    prices for some days, their market value left as it was."""
    symbol = next(c.symbol for c in crypto.COINS if c.coin_id == coin_id)
    close = closes(symbol)
    supply, step = SUPPLY[coin_id]
    doc = {"prices": [], "market_caps": [], "total_volumes": []}
    for back in range(days - 1, -1, -1):
        day = last - timedelta(days=back)
        p = price(coin_id, day, close)
        cap = p * (supply + step * (day - LAST).days)
        at = ms(day + timedelta(days=shift))
        doc["prices"].append([at, (edit or {}).get(day, p)])
        doc["market_caps"].append([at, cap])
        doc["total_volumes"].append([at, cap / 50])
    now = ms(last) + 9 * 3_600_000 + 17
    for name, v in (("prices", 1.0), ("market_caps", 2.0), ("total_volumes", 3.0)):
        doc[name].append([now, v])
    return doc


def coin(coin_id: str, circulating: float | None = None, as_of: str = "2026-12-22T08:59:00.000Z") -> dict:
    """A /coins/{id} answer. Bitcoin: 20,010,450 coins at 50,000 dollars."""
    c = circulating or {"bitcoin": 20_010_450.0, "ethereum": 120_002_000.0}[coin_id]
    p = {"bitcoin": 50_000.0, "ethereum": 1_500.0}[coin_id]
    btc = coin_id == "bitcoin"
    return {"id": coin_id, "market_data": {
        "circulating_supply": c, "total_supply": c, "max_supply": 21_000_000.0 if btc else None,
        "max_supply_infinite": not btc, "last_updated": as_of, "current_price": {"usd": p},
        "market_cap": {"usd": c * p}, "fully_diluted_valuation": {"usd": c * p},
        "total_volume": {"usd": c * p / 40}}}


class Answer:
    def __init__(self, status_code=200, content=b"{}"):
        self.status_code, self.content = status_code, content


class Session:
    """Answers like the CoinGecko API and keeps what it was sent."""

    def __init__(self, **kw):
        self.sent, self.kw = [], kw

    def get(self, url, headers=None, timeout=None, **options):
        self.sent.append((url, dict(headers or {}), options))
        cid = url.removeprefix(crypto.API + "coins/").split("/")[0].split("?")[0]
        doc = history(cid, **self.kw) if "market_chart" in url else coin(cid)
        return Answer(200, json.dumps(doc).encode())


def write_store(store: Path, raw: Path, **kw) -> Path:
    """A store as crypto.fetch writes it, from the made-up answers."""
    from equity_desk.ingest import PoliteClient
    cg = PoliteClient(raw / "coingecko", "t", max_per_second=1e6, session=Session(**kw),
                      secret_headers={crypto.KEY_HEADER: KEY})
    crypto.fetch(raw, store, cg)
    # the clock of the made-up fetch
    for name in (crypto.DAILY, crypto.SUPPLY):
        rows = crypto.read(store / name)
        columns = crypto.DAILY_COLUMNS if name == crypto.DAILY else crypto.SUPPLY_COLUMNS
        crypto._write_rows(store / name, columns, [{**r, "retrieved_at": RETRIEVED} for r in rows])
    return store
