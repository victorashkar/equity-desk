"""The Watchlist tab and the dark/light theme switch in the Dash app."""

from datetime import date

import pytest

from equity_desk import config
from equity_desk import watchlist as wl
from equity_desk.app import create_app
from equity_desk.views.theme import colour, theme_name
from equity_desk.views.company import price_figure
from equity_desk.views.watchlist import sparkline, watchlist_action, watchlist_table
from equity_desk import queries

from test_app import _find

PRICED = ["AAPL", "MSFT", "KO", "JNJ", "WMT", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"]


@pytest.fixture
def store(tmp_path):
    return wl.WatchlistStore(tmp_path / "w.sqlite", PRICED)


# ---------------------------------------------------------------- theme

def test_theme_switch_is_remembered_in_the_browser(wh):
    switch = _find(create_app(wh).layout, "theme-light")
    assert switch.persistence is True and switch.persistence_type == "local"
    assert switch.value is False                      # dark by default
    assert theme_name(False) == "dark" and theme_name(True) == "light"


def test_page_starts_in_dark_mode_before_the_switch_is_read(wh):
    app = create_app(wh)
    assert '<html lang="en" data-bs-theme="dark">' in app.index_string
    # The navbar has no colour of its own: style.css paints it from the tokens.
    nav = _find(app.layout, "navbar")
    assert nav.color is None and "ed-navbar" in nav.className


def test_page_has_a_viewport_tag_for_phones(wh):
    app = create_app(wh)
    assert {"name": "viewport", "content": "width=device-width, initial-scale=1"} in app.config.meta_tags


def test_theme_switches_the_plotly_template(wh):
    # The figures sit on the page, so their background is the page surface of
    # the theme (tokens.css: #0f1419 dark, #ffffff light).
    rows = queries.price_history(wh, "QQQ")
    assert price_figure(rows, "QQQ", dark=True).layout.template.layout.paper_bgcolor == "#0f1419"
    assert price_figure(rows, "QQQ", dark=False).layout.template.layout.paper_bgcolor == "#ffffff"
    q = wl.quote(wh, "QQQ")
    assert sparkline(q, "light").layout.template.layout.paper_bgcolor == "#ffffff"
    assert sparkline(q, "dark").layout.template.layout.paper_bgcolor == "#0f1419"


def test_screener_table_reads_the_theme_variables(wh):
    table = _find(create_app(wh).layout, "scr-table")
    assert table.style_cell["backgroundColor"] == "var(--ed-surface)"
    assert table.style_header["color"] == "var(--ed-text)"


# ---------------------------------------------------------------- watchlist tab

def test_watchlist_tab_and_controls_in_layout(wh):
    layout = create_app(wh).layout
    assert _find(layout, "watchlist-view") is not None
    for id_ in ("wl-select", "wl-name", "wl-create", "wl-rename", "wl-delete", "wl-symbol",
                "wl-add", "wl-table"):
        assert _find(layout, id_) is not None, id_
    symbols = [o["value"] for o in _find(layout, "wl-symbol").options]
    # every stock of the universe, the two ETFs and the two crypto pairs
    assert sorted(symbols) == sorted(list(config.COMPANIES) + ["SPY", "QQQ", "BTCUSDT", "ETHUSDT"])


def test_actions_through_the_app(store):
    # The button handler: each call is one press, as the callback makes it.
    shown, msg = watchlist_action(store, "wl-create", None, "Mixed", None)
    assert (shown, msg) == ("Mixed", "Created Mixed.")
    for s in ("AAPL", "SPY", "BTCUSDT"):
        assert watchlist_action(store, "wl-add", "Mixed", None, s)[0] == "Mixed"
    assert store.symbols("Mixed") == ["AAPL", "SPY", "BTCUSDT"]
    shown, msg = watchlist_action(store, {"type": "wl-remove", "symbol": "SPY"}, "Mixed", None, None)
    assert msg == "Removed SPY from Mixed." and store.symbols("Mixed") == ["AAPL", "BTCUSDT"]
    shown, msg = watchlist_action(store, "wl-rename", "Mixed", "Core and crypto", None)
    assert (shown, msg) == ("Core and crypto", "Renamed Mixed to Core and crypto.")
    # A refused request keeps the selection and says why.
    shown, msg = watchlist_action(store, "wl-add", "Core and crypto", None, "AAPL")
    assert (shown, msg) == ("Core and crypto", "AAPL is already in Core and crypto.")
    assert watchlist_action(store, "wl-create", "Core and crypto", "", None)[1] == \
        "A watchlist needs a name."
    store.create("Second")
    shown, msg = watchlist_action(store, "wl-delete", "Core and crypto", None, None)
    assert (shown, msg) == ("Second", "Deleted Core and crypto.")
    assert watchlist_action(store, "wl-delete", "Second", None, None)[0] is None
    assert watchlist_action(store, "wl-add", None, None, "KO")[1] == "Create a watchlist first."


def test_table_shows_close_changes_and_sparkline(wh, store):
    store.create("Mixed")
    for s in ("AAPL", "SPY", "BTCUSDT"):
        store.add("Mixed", s)
    table = watchlist_table(wh, store, "Mixed")
    assert [r.children[0].children.children for r in table.children[1].children] == [
        "AAPL", "SPY", "BTCUSDT"]
    # Values from tests/test_watchlist.py, worked out by hand from the CSVs.
    apple, spy, btc = table.children[1].children
    assert apple.children[1].children == "Stock" and spy.children[1].children == "ETF"
    assert btc.children[1].children == "Crypto"
    assert apple.children[2].children[0] == "$342.01"
    assert btc.children[2].children[0] == "45,047.52 USDT"
    assert [c.children for c in apple.children[3:6]] == ["+1.26%", "-0.16%", "+24.97%"]
    assert [c.children for c in spy.children[3:6]] == ["+0.56%", "+6.04%", "+7.48%"]
    assert [c.children for c in btc.children[3:6]] == ["-3.00%", "-25.19%", "-49.19%"]
    assert apple.children[3].title == "Against the close of $337.76 on 2026-12-18"
    assert "text-success" in apple.children[5].className
    assert "text-danger" in btc.children[5].className
    # Sparkline: one year of closes, green when up, red when down.
    spark = apple.children[6].children.figure
    assert spark.data[0].line.color == colour("dark", "positive") == "#26a69a"
    assert spark.data[0].x[0] == date(2025, 12, 22)
    assert btc.children[6].children.figure.data[0].line.color == colour("dark", "negative")
    # Each row has its own Remove button.
    assert apple.children[7].children.id == {"type": "wl-remove", "symbol": "AAPL"}


def test_table_says_what_to_do_when_empty(wh, store):
    assert "Type a name and press Create" in str(watchlist_table(wh, store, None))
    store.create("Empty")
    assert "Empty is empty" in str(watchlist_table(wh, store, "Empty"))


def test_short_history_reads_not_available(wh, store, monkeypatch):
    # A series that started last week has no 1-month or 1-year change.
    def short_quote(con, symbol):
        d = [date(2026, 12, 14), date(2026, 12, 21)]
        return wl.Quote(symbol, "crypto", d[-1], 2.0, wl.changes_from(d, [1.0, 2.0]), d, [1.0, 2.0])
    monkeypatch.setattr(wl, "quote", short_quote)
    store.create("New")
    store.add("New", "ETHUSDT")
    row = watchlist_table(wh, store, "New").children[1].children[0]
    assert [c.children for c in row.children[3:6]] == ["+100.00%", "not available", "not available"]
