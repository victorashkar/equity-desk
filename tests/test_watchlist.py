"""Watchlists: the SQLite store (create, rename, delete, add, remove) and the
1-day, 1-month and 1-year changes, checked by hand against the stored closes
in data/extract/prices/*.csv."""

from datetime import date

import pytest

from equity_desk import watchlist as wl
from equity_desk.watchlist import WatchlistError, WatchlistStore

PRICED = {"AAPL", "MSFT", "KO", "JNJ", "WMT", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"}


@pytest.fixture
def store(tmp_path):
    return WatchlistStore(tmp_path / "watchlists.sqlite", PRICED)


# ---------------------------------------------------------------- store

def test_create_add_and_order(store):
    assert store.names() == []
    store.create("Core")
    store.create("  Crypto   and   funds ")           # spaces are tidied
    assert store.names() == ["Core", "Crypto and funds"]
    for s in ("AAPL", "spy", "BTCUSDT"):              # a stock, an ETF and a crypto pair
        store.add("Core", s)
    assert store.symbols("Core") == ["AAPL", "SPY", "BTCUSDT"]
    assert store.symbols("Crypto and funds") == []


def test_lists_survive_a_new_store_on_the_same_file(tmp_path):
    path = tmp_path / "w.sqlite"
    first = WatchlistStore(path, PRICED)
    first.create("Kept")
    first.add("Kept", "ETHUSDT")
    again = WatchlistStore(path, PRICED)
    assert again.names() == ["Kept"] and again.symbols("Kept") == ["ETHUSDT"]


def test_remove_keeps_the_others_in_order(store):
    store.create("Mixed")
    for s in ("KO", "QQQ", "ETHUSDT", "WMT"):
        store.add("Mixed", s)
    store.remove("Mixed", "QQQ")
    assert store.symbols("Mixed") == ["KO", "ETHUSDT", "WMT"]
    # Added again, it goes to the end.
    store.add("Mixed", "QQQ")
    assert store.symbols("Mixed") == ["KO", "ETHUSDT", "WMT", "QQQ"]
    with pytest.raises(WatchlistError, match="SPY is not in Mixed"):
        store.remove("Mixed", "SPY")


def test_rename_keeps_entries_and_refuses_a_taken_name(store):
    store.create("Tech")
    store.create("Staples")
    store.add("Tech", "MSFT")
    assert store.rename("Tech", "Software") == "Software"
    assert store.names() == ["Software", "Staples"]
    assert store.symbols("Software") == ["MSFT"]
    with pytest.raises(WatchlistError, match="no watchlist called Tech"):
        store.symbols("Tech")
    with pytest.raises(WatchlistError, match="already exists"):
        store.rename("Software", "staples")           # names compare without case
    # Changing only the case of its own name is allowed.
    assert store.rename("Software", "SOFTWARE") == "SOFTWARE"
    assert store.names() == ["SOFTWARE", "Staples"]


def test_delete_removes_the_list_and_its_entries(store):
    store.create("Temp")
    store.add("Temp", "AAPL")
    store.delete("Temp")
    assert store.names() == []
    # A new list with the same name starts empty (the entries were cascaded away).
    store.create("Temp")
    assert store.symbols("Temp") == []
    with pytest.raises(WatchlistError):
        store.delete("Gone")


@pytest.mark.parametrize("name, message", [
    ("", "needs a name"), ("   ", "needs a name"), (None, "needs a name"),
    ("x" * 41, "40 characters"),
])
def test_bad_names_are_refused(store, name, message):
    with pytest.raises(WatchlistError, match=message):
        store.create(name)
    assert store.names() == []


def test_duplicate_list_and_entry_are_refused(store):
    store.create("Core")
    with pytest.raises(WatchlistError, match="already exists"):
        store.create("core")
    store.add("Core", "AAPL")
    with pytest.raises(WatchlistError, match="AAPL is already in Core"):
        store.add("Core", "aapl")
    with pytest.raises(WatchlistError, match="no stored prices"):
        store.add("Core", "GOOGL")                    # in the universe, but not priced
    with pytest.raises(WatchlistError, match="Choose a symbol"):
        store.add("Core", None)
    with pytest.raises(WatchlistError, match="no watchlist called Other"):
        store.add("Other", "KO")
    assert store.symbols("Core") == ["AAPL"]


# ---------------------------------------------------------------- dates

@pytest.mark.parametrize("d, months, expected", [
    (date(2026, 12, 21), 1, date(2026, 11, 21)),
    (date(2026, 12, 21), 12, date(2025, 12, 21)),
    (date(2026, 3, 31), 1, date(2026, 2, 28)),        # no 31 February: month end
    (date(2024, 3, 30), 1, date(2024, 2, 29)),        # leap year
    (date(2024, 2, 29), 12, date(2023, 2, 28)),
    (date(2026, 1, 15), 1, date(2025, 12, 15)),       # across the year end
])
def test_months_back(d, months, expected):
    assert wl.months_back(d, months) == expected


def test_changes_on_a_made_up_series():
    # Closes: 1 Jan 100, 2 Jan 110, 1 Feb 120, 2 Feb 132.
    # 1 day:   132 / 120 - 1 = 10%.
    # 1 month: target 2 Jan -> close 110, 132 / 110 - 1 = 20%.
    # 1 year:  target 2 Feb of the year before, before the first close -> None.
    dates = [date(2026, 1, 1), date(2026, 1, 2), date(2026, 2, 1), date(2026, 2, 2)]
    ch = wl.changes_from(dates, [100.0, 110.0, 120.0, 132.0])
    assert ch["1d"].pct == pytest.approx(0.10) and ch["1d"].base_date == date(2026, 2, 1)
    assert ch["1m"].pct == pytest.approx(0.20) and ch["1m"].base_date == date(2026, 1, 2)
    assert ch["1y"] is None
    one = wl.changes_from([date(2026, 1, 1)], [5.0])
    assert one == {"1d": None, "1m": None, "1y": None}
    assert wl.changes_from([], []) == {"1d": None, "1m": None, "1y": None}


# ---------------------------------------------------------------- stored prices

def test_apple_changes_by_hand(wh):
    # data/extract/prices/AAPL.csv, last row 2026-12-21 close 342.010009765625.
    # 1 day:   previous trading day 2026-12-18 close 337.760009765625
    #          342.01001 / 337.76001 - 1 = 4.25 / 337.76001 = +1.2583%
    # 1 month: target 2026-11-21 is a Saturday -> Friday 2026-11-20 close 342.55999755859375
    #          342.01001 / 342.56000 - 1 = -0.54999 / 342.56000 = -0.1606%
    # 1 year:  target 2025-12-21 is a Sunday -> Friday 2025-12-19 close 273.6700134277344
    #          342.01001 / 273.67001 - 1 = 68.34000 / 273.67001 = +24.972%
    q = wl.quote(wh, "AAPL")
    assert (q.asset_class, q.last_date, q.last_close) == ("stock", date(2026, 12, 21),
                                                          pytest.approx(342.010009765625))
    assert q.changes["1d"].base_date == date(2026, 12, 18)
    assert q.changes["1d"].pct == pytest.approx(4.25 / 337.760009765625)
    assert q.changes["1d"].pct == pytest.approx(0.012583, abs=1e-6)
    assert q.changes["1m"].base_date == date(2026, 11, 20)
    assert q.changes["1m"].pct == pytest.approx(-0.0016055, abs=1e-6)
    assert q.changes["1y"].base_date == date(2025, 12, 19)
    assert q.changes["1y"].pct == pytest.approx(0.249717, abs=1e-6)
    # The sparkline covers the same year: from the first close on or after 2025-12-21.
    assert q.spark_dates[0] == date(2025, 12, 22) and q.spark_dates[-1] == date(2026, 12, 21)
    assert q.spark_closes[-1] == q.last_close


def test_spy_changes_by_hand(wh):
    # data/extract/prices/SPY.csv, last close 2026-12-21 731.47998046875.
    # 1 day:   2026-12-18 727.3900146484375 -> 4.08997 / 727.39001 = +0.5623%
    # 1 month: 2026-11-20 689.8099975585938 -> 41.66998 / 689.81000 = +6.0408%
    # 1 year:  2025-12-19 680.5900268554688 -> 50.88995 / 680.59003 = +7.4773%
    q = wl.quote(wh, "SPY")
    assert q.asset_class == "etf"
    assert q.changes["1d"].pct == pytest.approx(0.0056228, abs=1e-6)
    assert q.changes["1m"].pct == pytest.approx(0.0604079, abs=1e-6)
    assert q.changes["1y"].pct == pytest.approx(0.0747733, abs=1e-6)


def test_bitcoin_changes_use_calendar_days(wh):
    # Crypto trades every day, so the base dates are exact calendar dates.
    # data/extract/prices/BTCUSDT.csv, last close 2026-12-21 45047.52.
    # 1 day:   2026-12-20 46442.97 -> -1395.45 / 46442.97 = -3.0047%
    # 1 month: 2026-11-21 60215.77 -> -15168.25 / 60215.77 = -25.190%
    # 1 year:  2025-12-21 88658.86 -> -43611.34 / 88658.86 = -49.190%
    q = wl.quote(wh, "BTCUSDT")
    assert q.asset_class == "crypto" and q.last_close == pytest.approx(45047.52)
    assert [q.changes[k].base_date for k in ("1d", "1m", "1y")] == [
        date(2026, 12, 20), date(2026, 11, 21), date(2025, 12, 21)]
    assert q.changes["1d"].pct == pytest.approx(-1395.45 / 46442.97)
    assert q.changes["1m"].pct == pytest.approx(-15168.25 / 60215.77)
    assert q.changes["1y"].pct == pytest.approx(-43611.34 / 88658.86)
    # 366 calendar days from 2025-12-21 to 2026-12-21 inclusive, every one a close.
    assert len(q.spark_closes) == 366


def test_unknown_symbol_has_no_quote(wh, wh_unpriced):
    assert wl.quote(wh, "NOSUCH") is None
    assert wl.quote(wh_unpriced, "GOOGL") is None
