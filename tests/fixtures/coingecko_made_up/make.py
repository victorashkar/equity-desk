"""Writes the two answers per coin that stand in for CoinGecko in the tests.

EVERY FIGURE IS MADE UP: round numbers chosen so the results can be worked by
hand (tests/test_coingecko.py). None of it came from CoinGecko, whose data may
not be passed on. Only the shape of the answers (the field names) is its.

  bitcoin   price 50,000; 20,000,000 circulating and issued; 21,000,000 maximum
  ethereum  price 2,000; 120,000,000 circulating and issued; no maximum
  both      40 midnights to 2026-12-22, prices that start at the price above and
            rise by 10 (bitcoin) or 1 (ethereum) a day; a volume of 10 billion
            a day for bitcoin and 4 billion for ethereum on the last 30, and
            99 billion on the 10 before them, which must not be counted; then
            one point that is not at a midnight, as the real answer ends with

Run:  python tests/fixtures/coingecko_made_up/make.py
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTE = "MADE UP for the tests. Not CoinGecko data."
LAST = datetime(2026, 12, 22, tzinfo=timezone.utc)
COINS = {
    "bitcoin": dict(price=50_000, supply=20_000_000, maximum=21_000_000, step=10, volume=10_000_000_000),
    "ethereum": dict(price=2_000, supply=120_000_000, maximum=None, step=1, volume=4_000_000_000),
}


def coin(name: str) -> dict:
    c = COINS[name]
    cap = c["price"] * c["supply"]
    return {"note": NOTE, "id": name, "market_data": {
        "current_price": {"usd": c["price"]}, "market_cap": {"usd": cap},
        "fully_diluted_valuation": {"usd": cap}, "total_volume": {"usd": c["volume"]},
        "circulating_supply": c["supply"], "total_supply": c["supply"], "max_supply": c["maximum"],
        "max_supply_infinite": c["maximum"] is None, "last_updated": "2026-12-22T09:30:00.000Z"}}


def chart(name: str) -> dict:
    c = COINS[name]
    days = [LAST - timedelta(days=39 - i) for i in range(40)]
    ms = [int(d.timestamp() * 1000) for d in days]
    prices = [c["price"] + c["step"] * i for i in range(40)]
    volumes = [99_000_000_000] * 10 + [c["volume"]] * 30
    now = ms[-1] + 34_200_000            # 09:30 on the last day
    return {"note": NOTE, "prices": [*map(list, zip(ms, prices)), [now, 1]],
            "market_caps": [*([m, p * c["supply"]] for m, p in zip(ms, prices)), [now, 1]],
            "total_volumes": [*map(list, zip(ms, volumes)), [now, 1]]}


if __name__ == "__main__":
    for name in COINS:
        (HERE / f"{name}.json").write_text(json.dumps(coin(name), indent=1) + "\n")
        (HERE / f"{name}_market_chart.json").write_text(json.dumps(chart(name)) + "\n")
