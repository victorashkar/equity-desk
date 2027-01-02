"""Check the crypto page against the files it came from, without the SQL.

raw_coin reads the local CoinGecko store (crypto.py) and the committed Binance
file and works every derived figure out again in plain Python. Two families of
the evaluation suite use it:

  crypto       every stored row of raw.crypto_daily and raw.crypto_supply and
               every Binance close against its file; then each column of
               mart.crypto_daily, mart.crypto_supply and mart.crypto_alignment
               against the figure worked out here
  crypto_view  every figure the Crypto tab prints and every point its three
               charts draw (views/crypto.crypto_panel) against the same; in
               the other direction, each large gap is in the table once

CoinGecko's figures may not be in the repository, so the frozen scores and CI
run without a store: there the families check the Binance closes, their chart
and that the page shows its empty state. On a machine with a store

      python -m equity_desk.evaluation --crypto

builds a warehouse with it and runs both families on the real figures.
tests/test_crypto_view.py runs them on made-up ones, and on spoiled ones.
"""

from __future__ import annotations

import csv
import json
import re
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config, crypto
from . import view_trace as vt

DAY = timedelta(days=1)
REL = 1e-12            # the same arithmetic on the same doubles
MATCHED = (-1, 0, 1)   # days the Binance close is moved for the alignment check
MIN_DAYS = 30


def _table(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _num(text: str) -> float | None:
    return float(text) if text else None


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def raw_closes(extract_dir: Path, symbol: str) -> dict[date, float]:
    return {date.fromisoformat(r["date"]): float(r["close"])
            for r in _table(extract_dir / "prices" / f"{symbol}.csv") if r["close"]}


def raw_coin(coin: crypto.Coin, extract_dir: Path, store: Path | None) -> dict:
    """{daily: {moment: figures}, supply: {moment of the reading: figures},
    alignment: {days moved: (pairs, median gap)}, closes: {day: close}}."""
    closes = raw_closes(extract_dir, coin.symbol)
    rows = {_moment(r["stamped_at"]): r for r in _table(store / crypto.DAILY)
            if r["coin_id"] == coin.coin_id} if store else {}
    price = {at: float(r["price_usd"]) for at, r in rows.items()}
    cap = {at: float(r["market_cap_usd"]) for at, r in rows.items()}
    daily = {}
    for at, r in rows.items():
        ended = (at - DAY).date()                # the Binance day that ends at this moment
        close, before = closes.get(ended), at - 364 * DAY
        gap = None if close is None else (price[at] - close) / close
        daily[at] = {
            "price_usd": price[at], "market_cap_usd": cap[at], "volume_usd": float(r["volume_usd"]),
            "turnover": float(r["volume_usd"]) / cap[at], "implied_supply": cap[at] / price[at],
            "supply_growth_52w": ((cap[at] / price[at]) / (cap[before] / price[before]) - 1
                                  if before in rows else None),
            "binance_date": ended if close is not None else None, "binance_close": close, "gap": gap,
            "large_gap": None if gap is None else abs(gap) > crypto.LARGE_GAP}
    supply = {}
    for r in _table(store / crypto.SUPPLY) if store else []:
        if r["coin_id"] != coin.coin_id:
            continue
        at = _moment(r["as_of"])
        p, circ = float(r["price_usd"]), float(r["circulating_supply"])
        total, top = _num(r["total_supply"]), _num(r["max_supply"])
        endless = top is None and r["max_supply_infinite"] == "true"
        whole = total if endless else top
        midnight = datetime(at.year, at.month, at.day)
        implied = daily[midnight]["implied_supply"] if midnight in daily else None
        supply[at] = {
            "price_usd": p, "market_cap_usd": float(r["market_cap_usd"]),
            "volume_usd": float(r["volume_usd"]), "circulating_supply": circ, "total_supply": total,
            "max_supply": top, "no_maximum": endless,
            "issued_share": None if top is None else circ / top, "diluted_supply": whole,
            "fully_diluted_usd": None if whole is None else p * whole,
            "reported_fully_diluted_usd": _num(r["fully_diluted_usd"]),
            "turnover": float(r["volume_usd"]) / float(r["market_cap_usd"]),
            "checked_at": midnight if implied is not None else None, "implied_supply": implied,
            "supply_difference": None if implied is None else (implied - circ) / circ,
            "within_tolerance": None if implied is None else
            abs((implied - circ) / circ) <= crypto.SUPPLY_TOLERANCE}
    alignment = {}
    for moved in MATCHED:
        sizes = [abs(p / closes[d] - 1) for at, p in price.items()
                 if (d := (at - DAY).date() + moved * DAY) in closes]
        if len(sizes) >= MIN_DAYS:
            alignment[moved] = (len(sizes), statistics.median(sizes))
    return {"daily": daily, "supply": supply, "alignment": alignment, "closes": closes}


def same(got, want) -> bool:
    """Equal, or within 1e-9 of a share and REL of a larger figure."""
    if isinstance(got, float) and isinstance(want, (int, float)) and not isinstance(want, bool):
        return abs(got - want) <= 1e-9 + REL * abs(want)
    return got == want


# ------------------------------------------------------------------ the tables
def check_tables(fam, con, extract_dir: Path, store: Path | None) -> None:
    """Every row of the crypto tables into `fam` (evaluation.Family)."""
    from .fetch import BINANCE
    listed = {f["file"]: f for f in json.loads((extract_dir / "manifest.json").read_text())["files"]}
    for coin in crypto.COINS:
        raw, sym = raw_coin(coin, extract_dir, store), coin.symbol
        info = listed[f"prices/{sym}.csv"]
        fam.add(info["url"] == BINANCE.format(symbol=sym), item="Binance source", symbol=sym)
        stored = {d: c for d, c in con.execute(
            "SELECT date, close FROM raw.prices WHERE symbol = ? AND source_url = ? AND retrieved_at = ?",
            [sym, info["url"], info["retrieved_at"]]).fetchall()}
        for d in sorted(set(stored) | set(raw["closes"])):
            fam.add(stored.get(d) == raw["closes"].get(d), item="Binance close", symbol=sym, date=str(d))

        for item, table, key, want in (
                ("day", "crypto_daily", "stamped_at", raw["daily"]),
                ("supply reading", "crypto_supply", "as_of", raw["supply"])):
            got = crypto.rows(con, f"SELECT * FROM mart.{table} WHERE symbol = ?", [sym])
            by_key = {r[key]: r for r in got}
            fam.add(len(by_key) == len(got), item=f"{item}, once", symbol=sym)
            for at in sorted(set(by_key) | set(want)):
                a, b = by_key.get(at), want.get(at)
                bad = (["row"] if a is None or b is None else
                       [k for k in b if not same(a[k], b[k])])
                for k in (b or {"row": None}):
                    fam.add(k not in bad and bad != ["row"], item=item, symbol=sym, at=str(at), column=k)
        got = crypto.alignment(con, sym)
        for moved in sorted(set(got) | set(raw["alignment"])):
            a, b = got.get(moved), raw["alignment"].get(moved)
            ok = a is not None and b is not None and a["days"] == b[0] and same(a["median_gap"], b[1])
            fam.add(ok, item="alignment", symbol=sym, offset=moved)
        if raw["alignment"]:
            best = min(raw["alignment"], key=lambda m: raw["alignment"][m][1])
            fam.add(best == 0, item="matched on the right day", symbol=sym, best=best)


# ------------------------------------------------------------------ the page
_UTC = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) UTC")
_WORDS = re.compile(r"00:00 UTC|52 weeks|the same 364 days|364 days|last 24 hours|more than 24 hours|minus 1")


def _prose(card: vt.Card, text: str, pool: vt.Pool, where: str, moments: set[str]) -> None:
    """Every number of a sentence; a 'date hh:mm UTC' as one figure."""
    for m in _UTC.finditer(text):
        if m.group(2) == "00:00":
            continue
        ok = m.group() in moments
        card.ledger.add(ok, card.ticker, card.card, where, m.group(), "date",
                        "moment of the reading" if ok else "no reading at this moment")
    text = _UTC.sub(lambda m: m.group(1) if m.group(2) == "00:00" else " ", text)
    card.prose(_WORDS.sub(" ", text), pool, where)


def _trace(card: vt.Card, fig, name: str) -> dict:
    """{x: y} of the figure's trace of that name."""
    t = next((t for t in fig.data if t.name == name), None)
    return {} if t is None else dict(zip(t.x, t.y))


def _points(card: vt.Card, fig, name: str, want: dict, scale: float) -> None:
    """A trace holds exactly the wanted points, each the source times `scale`."""
    got = _trace(card, fig, name)
    for x in sorted(set(got) | set(want)):
        v = want.get(x)
        if x not in got:
            card.ledger.add(v is None, card.ticker, card.card, f"{name} {x}", "", "trace", "point missing")
            continue
        card.value(got[x], None if v is None else v * scale, 1e-9, f"{name} on {x}", f"{name} {x}")


def check_page(ledger: vt.Ledger, con, symbol: str, extract_dir: Path, store: Path | None,
               now: datetime | None = None) -> None:
    from .views import crypto as view
    coin = crypto.BY_SYMBOL[symbol]
    raw = raw_coin(coin, extract_dir, store)
    notice, shown, style, value, supply, check, price, compare = view.crypto_panel(con, symbol, now=now)
    daily = raw["daily"]
    ends = {datetime(d.year, d.month, d.day) + DAY: c for d, c in raw["closes"].items()}
    label = "{:%Y-%m-%d}".format

    if not raw["supply"]:
        card = vt.Card(ledger, symbol, "empty state")
        ok = vt.text_of(notice).startswith("CoinGecko's figures are not stored") and shown == [] \
            and check == "" and style == {"display": "none"} and not value.data and not supply.data
        ledger.add(ok, symbol, "empty state", "page", "", "not available", "figures shown without a store")
        last = sorted(ends)[-view.SHOWN_WITHOUT_STORE:]
        _points(vt.Card(ledger, symbol, "price chart"), price, "Binance close",
                {label(m): ends[m] for m in last}, 1)
        card.prose(vt.text_of(compare), vt.Pool(), "comparison")
        return

    at = max(raw["supply"])
    s, newest = raw["supply"][at], daily[max(daily)]
    moments = {f"{m:%Y-%m-%d %H:%M} UTC" for m in raw["supply"]}
    growth = newest["supply_growth_52w"]
    card = vt.Card(ledger, symbol, "key figures")
    tiles = next(c for c in vt.walk(shown) if type(c).__name__ == "Dl")
    wanted = [("Market value", s["market_cap_usd"]), ("Circulating supply", s["circulating_supply"]),
              ("Share of maximum issued", s["issued_share"]),
              ("Fully diluted value", s["fully_diluted_usd"]),
              ("Volume over market value", s["turnover"]), ("Supply growth, 52 weeks", growth)]
    pool = vt.Pool()
    for kind, v, name in (("usd", s["price_usd"], "price"), ("usd", s["volume_usd"], "volume"),
                          ("usd", s["reported_fully_diluted_usd"], "reported diluted value"),
                          ("count", s["max_supply"], "maximum supply")):
        pool.add(kind, v, name)
    got = [(vt.text_of(dt), vt._children(dd)) for dt, dd in
           (vt._children(tile) for tile in vt._children(tiles))]
    ledger.add([n for n, _ in got] == [n for n, _ in wanted], symbol, "key figures", "names", "", "text",
               "the six key figures in their order")
    for (name, (figure, how)), (_, want) in zip(got, wanted):
        text = vt.text_of(figure)
        if name == "Share of maximum issued" and s["no_maximum"]:
            ledger.add(text == "no maximum", symbol, "key figures", name, text, "text",
                       "a coin without a maximum reads 'no maximum'")
        else:
            card.cell(text, want, name, name)
        _prose(card, vt.text_of(how), pool, f"{name}, how", moments)
    _prose(card, vt.text_of(vt._children(shown[0])), pool, "reading", moments)

    card = vt.Card(ledger, symbol, "supply check")
    pool = vt.Pool()
    for kind, v, name in (("count", s["implied_supply"], "derived supply"),
                          ("count", s["circulating_supply"], "reported supply"),
                          ("pct", s["supply_difference"], "difference"),
                          ("pct", crypto.SUPPLY_TOLERANCE, "stated tolerance"),
                          ("date", s["checked_at"] and label(s["checked_at"]), "day of the check")):
        pool.add(kind, v, name)
    _prose(card, check.replace("+", ""), pool, "sentence", moments)
    if s["within_tolerance"] is not None:
        ledger.add(("OUTSIDE" in check) is not s["within_tolerance"], symbol, "supply check", "verdict",
                   check[-60:], "text", "the verdict follows the tolerance")

    days = sorted(daily)
    card = vt.Card(ledger, symbol, "value chart")
    _points(card, value, "Market value", {label(m): daily[m]["market_cap_usd"] for m in days}, 1e-9)
    _points(card, value, "Volume over market value", {label(m): daily[m]["turnover"] for m in days}, 100)
    card = vt.Card(ledger, symbol, "supply chart")
    _points(card, supply, "Derived: market value / price",
            {label(m): daily[m]["implied_supply"] for m in days}, 1e-6)
    _points(card, supply, "Reported circulating supply",
            {label(r["checked_at"]): r["circulating_supply"] for _, r in sorted(raw["supply"].items())
             if r["checked_at"]}, 1e-6)
    card = vt.Card(ledger, symbol, "price chart")
    _points(card, price, "CoinGecko price", {label(m): daily[m]["price_usd"] for m in days}, 1)
    _points(card, price, "Binance close",
            {label(m): c for m, c in ends.items() if days[0] <= m <= days[-1]}, 1)
    _points(card, price, "Gap", {label(m): daily[m]["gap"] for m in days}, 100)

    card = vt.Card(ledger, symbol, "comparison")
    large = sorted((m for m in days if daily[m]["large_gap"]), key=lambda m: -abs(daily[m]["gap"]))
    pool = vt.Pool()
    for moved, (n, median) in raw["alignment"].items():
        pool.add("pct", median, f"median gap, close moved {moved} days")
        if moved == 0:
            pool.add("count", n, "shared moments")
    pool.add("pct", crypto.LARGE_GAP, "stated limit")
    pool.add("count", len(large), "large gaps")
    found = vt.tables(compare)
    rows = vt.rows_of(found[0])[1] if found else []
    for x in compare:
        if x not in found:
            _prose(card, vt.text_of(x), pool, "sentence", moments)
    ledger.add(len(rows) == len(large), symbol, "comparison", "rows", str(len(rows)), "count",
               f"{len(large)} gaps are above the limit")
    for cells, m in zip(rows, large):
        want = daily[m]
        for cell, source, what in zip(cells, (label(m), want["price_usd"], want["binance_close"],
                                              want["gap"]), ("day", "CoinGecko", "Binance", "gap")):
            card.cell(vt.text_of(cell).replace("+", ""), source, what, f"{label(m)} {what}")


def run(con, extract_dir: Path = config.EXTRACT_DIR, store: Path | None = None,
        now: datetime | None = None) -> vt.Ledger:
    ledger = vt.Ledger()
    for coin in crypto.COINS:
        check_page(ledger, con, coin.symbol, extract_dir, store, now)
    return ledger
