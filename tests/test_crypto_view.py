"""The Crypto tab (views/crypto.py): the chart and a plain message without
CoinGecko's files, as in CI, and the supply table and the gap with the made-up
ones; how a pair is opened from the Watchlist, the navbar search and the
address."""

from __future__ import annotations

import json

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from equity_desk import coingecko as cg
from equity_desk import company_search as cs
from equity_desk import queries
from equity_desk.app import create_app
from equity_desk.views import chart_data, company_search, crypto
from equity_desk.views import watchlist as wl_view
from equity_desk.views.address import keeps_sliders
from equity_desk.views.navigation import open_from_link
from equity_desk.watchlist import WatchlistStore

from test_app import _find
from test_coingecko import key, made_up  # noqa: F401  (fixtures: the warehouse on the made-up answers)


def text_of(component) -> str:
    """Every string in a component tree, in order."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return str(component)
    if isinstance(component, (list, tuple)):
        return " ".join(text_of(c) for c in component)
    return text_of(getattr(component, "children", None))


# ---------------------------------------------------------------- without the files

def test_without_the_files_the_tab_says_how_to_get_them(wh):
    for symbol, coin in cg.COINS.items():
        said = text_of(crypto.supply_body(wh, symbol))
        assert f"The supply and market value of {coin.name} are not stored on this computer" in said
        for needed in ("free API key", cg.KEY_VARIABLE, cg.FETCH_COMMAND, cg.LOAD_COMMAND):
            assert needed in said
        # No figure is claimed, and the gap card stays hidden.
        assert cg.ATTRIBUTION not in said
        sentence, _, style = crypto.gap_parts(wh, symbol, True, False)
        assert sentence is None and style == {"display": "none"}


def test_the_app_draws_the_chart_without_the_files(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    r = client.post("/_dash-update-component", json={
        "output": "crypto-chart.figure", "outputs": {"id": "crypto-chart", "property": "figure"},
        "changedPropIds": ["crypto-symbol.data"],
        "inputs": [{"id": "crypto-symbol", "property": "data", "value": "ETHUSDT"},
                   {"id": "crypto-indicators", "property": "value", "value": ["sma", "rsi"]},
                   {"id": "theme-light", "property": "value", "value": False}]})
    traces = r.get_json()["response"]["crypto-chart"]["figure"]["data"]
    assert [t["name"] for t in traces] == ["ETHUSDT", "SMA 50", "RSI 14"]
    closes = [row[4] for row in queries.price_history(wh, "ETHUSDT")]
    assert list(traces[0]["close"]) == closes and len(closes) > 900
    for id_ in ("crypto-chart", "crypto-gap"):
        assert _find(app.layout, f"{id_}-details") is not None      # the 'Show data' table


def test_the_line_over_the_chart_is_the_last_stored_close(wh):
    day, close = queries.latest_closes(wh)["BTCUSDT"]
    assert f"{close:,.2f} USDT on {day}" in crypto.close_line(wh, "BTCUSDT")


# ---------------------------------------------------------------- with the made-up files

def rows(con, symbol) -> dict[str, list[str]]:
    table = next(c for c in crypto.supply_body(con, symbol) if getattr(c, "id", None) == "crypto-supply-table")
    return {tr.children[0].children[0]: [text_of(tr.children[0].children[1]), text_of(tr.children[1]),
                                         text_of(tr.children[2])]
            for tr in table.children[1].children}


def test_the_table_prints_bitcoin_as_worked_by_hand(made_up):  # noqa: F811
    got = rows(made_up, "BTCUSDT")
    # The values are worked in tests/test_coingecko.py.
    assert {k: v[1] for k, v in got.items()} == {
        "Price": "$50,000.00", "Circulating supply": "20,000,000 BTC", "Total supply": "20,000,000 BTC",
        "Maximum supply": "21,000,000 BTC", "Market value": "$1,000.0 billion",
        "Fully diluted value": "$1,050.0 billion", "Share of the maximum already issued": "95.2%",
        "Dilution still to come": "5.0%", "30-day volume over market value": "30.0%"}
    assert got["Market value"][0] == "price x circulating supply"
    assert all(v[2].endswith(" UTC") for v in got.values())
    said = text_of(crypto.supply_body(made_up, "BTCUSDT"))
    assert "95.2% of all the BTC that can ever exist has been issued" in said
    assert "would add 5.0% to the coins in circulation" in said
    assert "market cap in the same answer is $1,000.0 billion" in said and "by +0.00%" in said
    assert cg.ATTRIBUTION in said


def test_ether_shows_the_reason_in_the_table_not_only_on_hover(made_up):  # noqa: F811
    got = rows(made_up, "ETHUSDT")
    for name in ("Maximum supply", "Fully diluted value", "Share of the maximum already issued",
                 "Dilution still to come"):
        assert got[name][1] == queries.NOT_AVAILABLE
        assert got[name][0].startswith("not available: Ether has no maximum supply")
    assert got["Market value"][1] == "$240.0 billion"
    assert "nobody can say what share" in text_of(crypto.supply_body(made_up, "ETHUSDT"))


def test_the_gap_sentence_and_its_data_table(made_up):  # noqa: F811
    sentence, fig, style = crypto.gap_parts(made_up, "BTCUSDT", True, False)
    assert style is None
    # 45,047.52 / 50,390 - 1 = -10.60% (tests/test_coingecko.py).
    assert sentence.startswith("2026-12-21, the last day both have: Binance close 45,047.52 USDT, "
                               "CoinGecko $50,390.00, gap -10.60%. Over 40 days the median size")
    (table,) = chart_data.figure_tables(fig.to_plotly_json(), chart_data.CHARTS["crypto-gap"])
    for head in ("Gap (%)", "Binance close (USDT)", "CoinGecko price (US$)"):
        assert head in table
    assert "45,047.52" in table and "50,390.00" in table and "-10.60" in table


# ---------------------------------------------------------------- opening a pair

def test_a_pair_in_the_watchlist_opens_it(wh, tmp_path):
    store = WatchlistStore(tmp_path / "w.sqlite")
    store.create("L")
    for s in ("KO", "BTCUSDT"):
        store.add("L", s)
    table = wl_view.watchlist_table(wh, store, "L")
    button = _find(table, {"type": "wl-open", "symbol": "BTCUSDT"})
    assert button.children == "BTCUSDT" and "Crypto tab" in button.title
    assert _find(table, {"type": "wl-open", "symbol": "KO"}) is None
    picked, _ = company_search.pick(button.id, [{"prop_id": "x", "value": 1}], None)
    assert picked == {"ticker": "BTCUSDT", "n": 1}
    # A redrawn table brings a button nobody has clicked.
    with pytest.raises(PreventUpdate):
        company_search.pick(button.id, [{"prop_id": "x", "value": 0}], None)


def test_the_address_of_a_pair():
    known = {"KO"}
    opened = (no_update, "crypto", no_update, "?crypto=ETHUSDT", no_update)
    assert open_from_link("nav-pick", "?ticker=KO", None, "fy", "KO", known, {"ticker": "ETHUSDT"}) == opened
    # The same pair again, from another tab: the tab opens although the address stays.
    assert open_from_link("nav-pick", "?crypto=ETHUSDT", None, "fy", "KO", known, {"ticker": "ETHUSDT"}) == opened
    for trigger in ("url", None):
        assert open_from_link(trigger, "?crypto=ethusdt", None, "fy", "KO", known) == (
            no_update, "crypto", no_update, no_update, no_update)
    # A pair that is not stored is no pair: a changed address goes to the Screener.
    assert crypto.pair_from_search("?crypto=DOGEUSDT") is None
    assert open_from_link("url", "?crypto=DOGEUSDT", None, "fy", "KO", known)[1] == "screener"
    # The company's moved sliders stay as they are behind the Crypto tab.
    assert keeps_sliders("?crypto=BTCUSDT", {"valuation-address"}, [5.0])


def test_the_tab_follows_the_address_through_the_app(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")

    def shown(search, before):
        r = client.post("/_dash-update-component", json={
            "output": "crypto-symbol.data", "outputs": {"id": "crypto-symbol", "property": "data"},
            "changedPropIds": ["url.search"], "inputs": [{"id": "url", "property": "search", "value": search}],
            "state": [{"id": "crypto-symbol", "property": "data", "value": before}]})
        return r.get_json()["response"]["crypto-symbol"]["data"] if r.status_code == 200 else before
    assert shown("?crypto=ETHUSDT", "BTCUSDT") == "ETHUSDT"
    assert shown("?ticker=KO", "ETHUSDT") == "ETHUSDT"      # another tab's address keeps the pair
    links = crypto.pair_links("ETHUSDT")
    assert [a.href for a in links] == ["/?crypto=BTCUSDT", "/?crypto=ETHUSDT"]
    assert ["shown now" in text_of(a) for a in links] == [False, True]


def test_the_navbar_search_finds_the_pairs(wh):
    finder = cs.CompanyFinder(queries.companies(wh), queries.latest_closes(wh), cs.crypto_pairs())

    def found(q):
        return [m.ticker for m in finder.search(q).matches]
    assert found("btc") == found("bitcoin") == ["BTCUSDT"]
    assert found("ether") == found("ethereum") == found("ETHUSDT") == ["ETHUSDT"]
    assert found("crypto") == ["BTCUSDT", "ETHUSDT"]
    assert finder.search("bitcoin").message == "1 crypto pair matches “bitcoin”."
    assert finder.search("crypto").message == "2 crypto pairs match “crypto”."
    # Companies and pairs together; a company search reads as before.
    assert cs.count_message("x", 3, 3, 1) == "3 companies and crypto pairs match “x”."
    assert finder.search("coca").message == "1 company matches “coca”."
    listbox = company_search.search_update(finder, "btc")[0][1]
    assert "USDT" in text_of(listbox) and "$" not in text_of(listbox)
    assert json.loads(json.dumps(listbox.children[0].id)) == {"type": "nav-option", "ticker": "BTCUSDT"}
