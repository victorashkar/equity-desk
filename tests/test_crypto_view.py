"""The Crypto tab (views/crypto.py) and the trace of its figures
(crypto_trace.py), on made-up CoinGecko answers (crypto_sample.py) and the
committed Binance closes."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone

import crypto_sample as sample
import pytest
from test_chart_data import as_browser, check
from test_crypto import small_warehouse

from equity_desk import config, crypto, crypto_trace, evaluation
from equity_desk import view_trace as vt
from equity_desk.views import chart_data as cd
from equity_desk.views import crypto as view
from equity_desk.views.navigation import open_from_link

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("coingecko")
    return sample.write_store(tmp / "store", tmp / "raw")


@pytest.fixture(scope="module")
def con(wh, store):
    con = small_warehouse(wh, store)
    yield con
    con.close()


def text(x) -> str:
    return " ".join(vt.text_of(x).split())


# ------------------------------------------------------------ what is printed
def test_bitcoin_key_figures_as_printed(con):
    # 20,010,450 coins x $50,000 = $1,000,522.5m, so $1,000,522m (half to even);
    # over 21,000,000 = 95.29%; x 21,000,000 = $1,050,000m; volume 1/40 = 2.50%.
    notice, shown, style, *_ = view.crypto_panel(con, "BTCUSDT", now=NOW)
    assert notice is None and style == {}
    page = text(shown)
    for printed in ("2026-12-22 08:59 UTC", "Market value $1,000,522m", "Circulating supply 20,010,450 BTC",
                    "Share of maximum issued 95.29%", "maximum supply of 21,000,000 BTC",
                    "Fully diluted value $1,050,000m", "CoinGecko's own figure, $1,000,522m",
                    "Volume over market value 2.50%", "Supply growth, 52 weeks 0.83% Derived:"):
        assert printed in page, printed


def test_ether_reads_no_maximum(con):
    page = text(view.crypto_panel(con, "ETHUSDT", now=NOW)[1])
    assert "Share of maximum issued no maximum" in page and "Price x total supply" in page


def test_the_page_says_why_there_is_no_dcf_and_carries_the_attribution(con):
    page = view.crypto_view()
    assert view.NO_DCF in text(page) and "no cash flows to discount" in view.NO_DCF
    out = view.crypto_panel(con, "BTCUSDT", now=NOW)
    links = [c for c in vt.walk([page, out[1], out[7]])
             if type(c).__name__ == "A"]
    # beside the key figures and on each of the three chart cards
    assert [(a.children, a.href) for a in links] == [
        ("Powered by CoinGecko", "https://www.coingecko.com/en/api")] * 4


def test_the_supply_check_and_the_large_gap_are_printed(con):
    out = view.crypto_panel(con, "BTCUSDT", now=NOW)
    assert ("gives 20,010,000 BTC, -0.0022% from the 20,010,450 BTC reported at 2026-12-22 08:59 UTC, "
            "within the tolerance of 0.1%") in out[5]
    said = text(out[7])
    assert "matched on the right day" in said and "Gaps above 0.5%, largest first (1)" in said
    assert "2026-10-01" in said and "+2.00%" in said


def test_a_shifted_history_is_said_on_the_page(wh, tmp_path):
    late = sample.write_store(tmp_path / "store", tmp_path / "raw", shift=1)
    assert "NOT matched on the right day" in text(
        view.crypto_panel(small_warehouse(wh, late), "BTCUSDT", now=NOW)[7])


def test_an_old_copy_is_marked(con):
    late = view.crypto_panel(con, "BTCUSDT", now=datetime(2026, 12, 23, 10, tzinfo=timezone.utc))[0]
    assert late.id == "cx-stale" and "2026-12-22, more than 24 hours ago" in text(late)


def test_without_a_store_the_page_says_so_and_draws_binance_alone(wh):
    notice, shown, style, value, supply, sentence, price, compare = view.crypto_panel(wh, "ETHUSDT")
    assert notice.id == "cx-empty" and "COINGECKO_API_KEY" in text(notice)
    assert (shown, style, sentence) == ([], {"display": "none"}, "")
    assert not value.data and not supply.data
    (line,) = price.data
    # the last close, of 21 December, stands at the midnight that ends the day
    assert (line.name, len(line.x), line.x[-1]) == ("Binance close", 365, "2026-12-22")
    assert line.y[-1] == sample.closes("ETHUSDT")[max(sample.closes("ETHUSDT"))]
    assert "only one source" in text(compare) and "CoinGecko" not in text(compare)


# ------------------------------------------------------------ the charts
@pytest.mark.parametrize("dark", [True, False])
def test_every_chart_has_its_numbers_as_a_table(con, wh, dark):
    for c, symbol in ((con, "BTCUSDT"), (con, "ETHUSDT")):
        out = view.crypto_panel(c, symbol, dark, now=NOW)
        for gid, fig, points in (("cx-value", out[3], 2), ("cx-supply", out[4], 2), ("cx-price", out[6], 3)):
            assert check(as_browser(fig), cd.CHARTS[gid]) == 365 * points
    assert check(as_browser(view.crypto_panel(wh, "BTCUSDT", dark)[6]), cd.CHARTS["cx-price"]) == 365


def test_the_charts_stand_still_under_reduced_motion(con):
    for reduced in (True, False):
        out = view.crypto_panel(con, "BTCUSDT", True, reduced, NOW)
        for fig in (out[3], out[4], out[6]):
            assert (fig.layout.transition.duration == 0) is reduced


# ------------------------------------------------------------ getting there
def test_an_address_opens_the_tab_on_the_coin():
    assert open_from_link("url", "?crypto=ETHUSDT", [], "fy", "KO", {"KO"})[1] == "crypto"
    assert view.symbol_from_search("?crypto=ETHUSDT") == "ETHUSDT"
    assert view.symbol_from_search("?crypto=DOGE") is None
    assert open_from_link("url", "?crypto=DOGE", [], "fy", "KO", {"KO"})[1] == "screener"


def test_the_price_chart_of_a_coin_links_to_the_tab():
    (link, _) = view.price_chart_note("BTCUSDT")
    assert link.href == "/?crypto=BTCUSDT" and view.price_chart_note("KO") is None


# ------------------------------------------------------------ the evaluation suite
def test_every_figure_is_recomputed_and_traced(con, store):
    tables = evaluation.crypto_checks(con, config.EXTRACT_DIR, store)
    page = evaluation.crypto_view_checks(con, config.EXTRACT_DIR, store)
    assert tables.failures == [] and page.failures == []
    # 2 coins x 365 days x 10 columns, 2 readings x 16
    assert tables.groups["day"] == [7300, 7300] and tables.groups["supply reading"] == [32, 32]
    assert set(page.groups) == {"key figures", "supply check", "value chart", "supply chart",
                                "price chart", "comparison"}
    assert page.groups["value chart"] == [1460, 1460]


def test_without_a_store_the_binance_closes_are_checked(wh):
    tables = evaluation.crypto_checks(wh, config.EXTRACT_DIR)
    page = evaluation.crypto_view_checks(wh, config.EXTRACT_DIR)
    assert tables.failures == [] and page.failures == []
    assert tables.groups["Binance close"][0] == sum(len(sample.closes(s)) for s in crypto.BY_SYMBOL)
    assert page.groups == {"empty state": [2, 2], "price chart": [730, 730]}


@pytest.mark.parametrize("column, table", [
    ("turnover", "crypto_daily"), ("implied_supply", "crypto_daily"), ("supply_growth_52w", "crypto_daily"),
    ("gap", "crypto_daily"), ("fully_diluted_usd", "crypto_supply"), ("issued_share", "crypto_supply"),
    ("median_gap", "crypto_alignment")])
def test_a_spoiled_figure_is_noticed(wh, store, column, table):
    con = small_warehouse(wh, store)
    con.execute(f"UPDATE mart.{table} SET {column} = {column} * 1.1 WHERE symbol = 'BTCUSDT'")
    tables = evaluation.crypto_checks(con, config.EXTRACT_DIR, store)
    page = evaluation.crypto_view_checks(con, config.EXTRACT_DIR, store)
    assert tables.failures and {f["symbol"] for f in tables.failures} == {"BTCUSDT"}
    assert page.failures and {f["ticker"] for f in page.failures} == {"BTCUSDT"}


def test_a_history_shifted_by_a_day_fails_the_suite(wh, tmp_path):
    late = sample.write_store(tmp_path / "store", tmp_path / "raw", shift=-1)
    fam = evaluation.crypto_checks(small_warehouse(wh, late), config.EXTRACT_DIR, late)
    assert [(f["symbol"], f["best"]) for f in fam.failures] == [("BTCUSDT", 1), ("ETHUSDT", 1)]


def test_a_changed_store_file_is_noticed(con, store, tmp_path):
    mine = shutil.copytree(store, tmp_path / "store")
    rows = crypto.read(mine / crypto.DAILY)
    rows[5]["price_usd"] = repr(float(rows[5]["price_usd"]) + 1)
    crypto._write_rows(mine / crypto.DAILY, crypto.DAILY_COLUMNS, rows)
    fam = evaluation.crypto_checks(con, config.EXTRACT_DIR, mine)
    assert {"price_usd", "implied_supply", "gap"} <= {f.get("column") for f in fam.failures}


