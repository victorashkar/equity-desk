"""Daily price history for stocks, ETFs and crypto, with data-quality checks.

The checks never change the data. They return a list of issues that the
warehouse stores and the app shows, so a reader can judge the series:

* gap: stocks and ETFs: more than one business day missing between two
  rows, where business days are Monday to Friday less the bond market's
  holidays (bond_calendar.py), so a weekend or a holiday is never a gap. One
  missing day is allowed because the stock exchange closes on a few days the
  bond market opens (Good Friday 2021, 2023 and 2026, 9 January 2025).
  Crypto trades every day, so any missing calendar day counts
* jump: a one-day close move larger than 40 percent that no split explains
* split: a split event, with a check that the stored close is already
  split-adjusted (no step change of the split ratio on that date)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pandas as pd

from . import config
from .bond_calendar import business_days_between

MAX_STOCK_MISSING_BUSINESS_DAYS = 1
MAX_CRYPTO_GAP_DAYS = 1
JUMP_LIMIT = 0.40


@dataclass(frozen=True)
class Issue:
    symbol: str
    date: str
    kind: str
    detail: str


def asset_class(symbol: str) -> str:
    if symbol in config.CRYPTO:
        return "crypto"
    if symbol in config.ETFS:
        return "etf"
    return "stock"


def load_prices(symbol: str, extract_dir: Path = config.EXTRACT_DIR) -> pd.DataFrame:
    df = pd.read_csv(extract_dir / "prices" / f"{symbol}.csv", parse_dates=["date"])
    df.insert(0, "symbol", symbol)
    df["asset_class"] = asset_class(symbol)
    return df.sort_values("date").reset_index(drop=True)


def load_splits(symbol: str, extract_dir: Path = config.EXTRACT_DIR) -> list[dict]:
    p = extract_dir / "prices" / f"{symbol}_splits.json"
    return json.loads(p.read_text()) if p.exists() else []


def load_dividends(symbol: str, extract_dir: Path = config.EXTRACT_DIR) -> list[dict]:
    """Cash dividends of one symbol from prices/{symbol}_dividends.json: ex-date
    and amount per share on the basis of the stored closes (fetch.yahoo_dividends)."""
    p = extract_dir / "prices" / f"{symbol}_dividends.json"
    return json.loads(p.read_text()) if p.exists() else []


def split_factor(splits: list[dict], after: str) -> float:
    """Product of the split ratios dated after `after` (a 3-for-1 split gives 3).

    Yahoo restates every stored close for every later split, so a share count
    or EPS dated before a split is multiplied (EPS divided) by this factor to
    be on the same basis as the close."""
    f = 1.0
    for s in splits:
        if s["date"] > after:
            f *= s["numerator"] / s["denominator"]
    return f


def stored_splits(con, symbol: str) -> list[dict]:
    """The split events of one symbol in the warehouse (raw.stock_splits), in
    the shape of the split files (ratio as numerator, denominator 1)."""
    return [{"date": str(d), "numerator": r, "denominator": 1.0} for d, r in con.execute(
        "SELECT date, ratio FROM raw.stock_splits WHERE symbol = ? ORDER BY date", [symbol]).fetchall()]


def check_series(df: pd.DataFrame, splits: list[dict] | None = None) -> list[Issue]:
    """Return gap, jump and split issues for one symbol's daily rows."""
    if df.empty:
        return []
    splits = splits or []
    symbol = df["symbol"].iloc[0]
    crypto = df["asset_class"].iloc[0] == "crypto"
    issues: list[Issue] = []

    dates = df["date"].reset_index(drop=True)
    close = df["close"].reset_index(drop=True)
    split_dates = {s["date"]: s["numerator"] / s["denominator"] for s in splits}

    for i in range(1, len(df)):
        day = dates[i].strftime("%Y-%m-%d")
        if crypto:
            gap = (dates[i] - dates[i - 1]).days
            if gap > MAX_CRYPTO_GAP_DAYS:
                issues.append(Issue(symbol, day, "gap",
                                    f"{gap} days since {dates[i - 1]:%Y-%m-%d}"))
        else:
            # Business days strictly between the two rows (a row on a bond
            # holiday, such as Columbus Day, is not itself counted).
            missing = business_days_between(dates[i - 1].date(),
                                            dates[i].date() - timedelta(days=1))
            if missing > MAX_STOCK_MISSING_BUSINESS_DAYS:
                issues.append(Issue(symbol, day, "gap",
                                    f"{missing} business days missing since {dates[i - 1]:%Y-%m-%d}"))
        move = close[i] / close[i - 1] - 1
        if day in split_dates:
            ratio = split_dates[day]
            # An unadjusted series would drop to about 1/ratio of the prior close.
            if abs(close[i] / close[i - 1] - 1 / ratio) < 0.05:
                issues.append(Issue(symbol, day, "split",
                                    f"{ratio:g}-for-1 split not adjusted in close"))
            else:
                issues.append(Issue(symbol, day, "split",
                                    f"{ratio:g}-for-1 split, close already adjusted"))
        elif abs(move) > JUMP_LIMIT:
            issues.append(Issue(symbol, day, "jump", f"close moved {move:+.1%} in one day"))
    return issues
