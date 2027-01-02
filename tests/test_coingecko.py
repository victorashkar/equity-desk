"""CoinGecko's supply figures (coingecko.py, mart.crypto_supply,
mart.crypto_price_check) on a made-up answer whose results are worked by hand,
and the key, which must reach no file, log or message.

The answers in tests/fixtures/coingecko_made_up are MADE UP (see make.py
there); none of their figures came from CoinGecko, whose data may not be
passed on."""

from __future__ import annotations

import json
import logging
import traceback
from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity_desk import coingecko as cg
from equity_desk import config, fetch, pipeline
from equity_desk.ingest import FetchError
from equity_desk.transform import load_models, render

MADE_UP = Path(__file__).resolve().parent / "fixtures" / "coingecko_made_up"
KEY = "CG-made+up/key0123456789abcdef"
KEY_FORMS = (KEY, "CG-made%2Bup%2Fkey0123456789abcdef", "0123456789abcdef")


class _Answer:
    def __init__(self, status_code=200, content=b"{}"):
        self.status_code, self.content = status_code, content


class MadeUp:
    """Answers each address with the made-up file for it, and keeps what was
    asked. `change` edits an answer before it is sent; `fail` makes every
    request go wrong in a way that repeats the key back."""

    def __init__(self, change=None, fail=None):
        self.asked, self.change, self.fail = [], change, fail

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        self.asked.append((url, dict(headers), allow_redirects))
        logging.getLogger("urllib3.connectionpool").debug("sent %s with %s", url, headers)
        if self.fail == "exception":
            raise ConnectionError(f"could not send {headers} to {url}")
        if self.fail == "page":
            return _Answer(401, f"<title>Invalid key {headers[cg.KEY_HEADER]}</title>".encode())
        if self.fail == "redirect":
            return _Answer(302, b"")
        coin = url.split("/coins/")[1].split("?")[0].split("/")[0]
        doc = json.loads((MADE_UP / f"{coin}{'_market_chart' if 'market_chart' in url else ''}.json").read_text())
        doc["you_sent"] = str(headers)          # an answer that echoes the request
        if self.change:
            self.change(url, doc)
        return _Answer(200, json.dumps(doc).encode())


def made_up_client(raw_dir, session=None):
    return cg.client(raw_dir, session=session or MadeUp(), sleep=lambda s: None)


def small_warehouse(local_dir) -> duckdb.DuckDBPyConnection:
    """Only what the crypto models read: the pairs' stored Binance prices from
    the committed extract, the made-up files, and the four models."""
    con = duckdb.connect(":memory:")
    for schema in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {schema}")
    con.execute("CREATE TABLE raw.prices AS " + " UNION ALL ".join(
        f"SELECT '{s}' AS symbol, CAST(date AS DATE) AS date, open, high, low, close, volume, "
        f"'2026-12-22T10:12:20Z' AS retrieved_at FROM read_csv('{config.EXTRACT_DIR}/prices/{s}.csv')"
        for s in config.CRYPTO))
    cg.load(con, local_dir)
    models = load_models()
    for name in ("stg_coingecko_supply", "stg_coingecko_daily", "crypto_supply", "crypto_price_check"):
        con.execute(f"CREATE TABLE {models[name].schema}.{name} AS {render(models[name], models, {})}")
    return con


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv(cg.KEY_VARIABLE, KEY)


@pytest.fixture
def made_up(tmp_path, key):
    """The warehouse after a fetch of the made-up answers."""
    cg.fetch(tmp_path / "local", tmp_path / "raw", made_up_client(tmp_path / "raw"))
    return small_warehouse(tmp_path / "local")


def by_metric(con, symbol):
    return {f.metric: f for f in cg.figures(con, symbol)}


# ---------------------------------------------------------------- the figures by hand

def test_every_answer_in_the_fixture_says_it_is_made_up():
    files = sorted(MADE_UP.glob("*.json"))
    assert len(files) == 4
    assert all(json.loads(p.read_text())["note"].startswith("MADE UP") for p in files)


def test_bitcoin_worked_by_hand(made_up):
    f = by_metric(made_up, "BTCUSDT")
    assert f["price"].value == 50_000
    assert f["circulating_supply"].value == f["total_supply"].value == 20_000_000
    assert f["max_supply"].value == 21_000_000
    # Market value: 50,000 x 20,000,000 = 1,000,000,000,000.
    assert f["market_value"].value == 1_000_000_000_000
    # Fully diluted: 50,000 x 21,000,000 = 1,050,000,000,000. CoinGecko's own
    # figure (the fixture repeats the market cap, as the real one does) is not used.
    assert f["fully_diluted_value"].value == 1_050_000_000_000
    # Issued: 20 of 21 million = 0.952380...
    assert f["issued_share"].value == pytest.approx(0.9523809523809523, abs=1e-15)
    # Dilution: 21 / 20 - 1 = 0.05, which is also 1,050 / 1,000 - 1.
    assert f["dilution"].value == pytest.approx(0.05, abs=1e-15)
    # Volume: the last 30 days at 10 billion = 300 billion, over 1,000 billion
    # = 0.3. The ten days at 99 billion before them are not in it.
    assert f["volume_to_market_value"].value == pytest.approx(0.3, abs=1e-15)
    assert all(x.reason is None and x.formula for x in f.values())


def test_ether_has_no_maximum_so_three_figures_are_not_available(made_up):
    f = by_metric(made_up, "ETHUSDT")
    # 2,000 x 120,000,000 = 240,000,000,000; volume 30 x 4 = 120 billion, half of it.
    assert f["market_value"].value == 240_000_000_000
    assert f["volume_to_market_value"].value == pytest.approx(0.5, abs=1e-15)
    for metric in ("max_supply", "fully_diluted_value", "issued_share", "dilution"):
        assert f[metric].value is None
        assert f[metric].reason == ("Ether has no maximum supply: its rules set no limit on the number of coins")


def test_each_figure_has_its_retrieval_time_and_address(made_up):
    for symbol, coin in cg.COINS.items():
        figures = cg.figures(made_up, symbol)
        assert len(figures) == 9
        assert all(len(f.retrieved_at) == 20 and f.retrieved_at.endswith("Z") for f in figures)
        assert all(f"/coins/{coin.coin_id}" in f.source_url for f in figures)
        assert "market_chart" in figures[-1].source_url


def test_the_binance_close_is_compared_with_the_price_at_the_end_of_that_day(made_up):
    checks = cg.price_checks(made_up, "BTCUSDT")
    # 40 midnights, 13 November to 22 December: each ends the day before, so
    # 12 November to 21 December, all stored from Binance.
    assert len(checks) == 40 and (checks[0].day, checks[-1].day) == ("2026-11-12", "2026-12-21")
    # The midnight that ends 21 December is the 40th: 50,000 + 39 x 10 = 50,390.
    # Binance closed that day at 45,047.52 (prices/BTCUSDT.csv), and
    # 45,047.52 / 50,390 - 1 = -5,342.48 / 50,390 = -0.106023.
    last = checks[-1]
    assert (last.binance_close, last.coingecko_price) == (45047.52, 50390)
    assert last.gap == pytest.approx(-0.106023, abs=5e-7)
    # Ether: 2,000 + 39 = 2,039 against 1,487.46: -551.54 / 2,039 = -0.270495.
    assert cg.price_checks(made_up, "ETHUSDT")[-1].gap == pytest.approx(-0.270495, abs=5e-7)


# ---------------------------------------------------------------- what is missing

def reasons(tmp_path, change, symbol="BTCUSDT"):
    cg.fetch(tmp_path / "local", tmp_path / "raw", made_up_client(tmp_path / "raw", MadeUp(change)))
    return by_metric(small_warehouse(tmp_path / "local"), symbol)


def test_a_zero_is_missing_not_a_figure(tmp_path, key):
    def no_supply(url, doc):
        if "market_data" in doc:
            doc["market_data"]["circulating_supply"] = 0
    f = reasons(tmp_path, no_supply)
    for metric in ("circulating_supply", "market_value", "dilution", "volume_to_market_value"):
        assert f[metric].value is None
        assert f[metric].reason == "CoinGecko gives no circulating supply for Bitcoin"
    assert f["issued_share"].value is not None            # needs the total and the maximum only


def test_a_maximum_that_is_only_missing_is_not_called_unlimited(tmp_path, key):
    def unknown(url, doc):
        if "market_data" in doc:
            doc["market_data"].update(max_supply=None, max_supply_infinite=False)
    assert reasons(tmp_path, unknown)["dilution"].reason == "CoinGecko gives no maximum supply for Bitcoin"


def test_thirty_daily_volumes_are_needed(tmp_path, key):
    def short(url, doc):
        for name in ("prices", "market_caps", "total_volumes"):
            if name in doc:
                doc[name] = doc[name][-30:]               # 29 midnights and the last point
    f = reasons(tmp_path, short)["volume_to_market_value"]
    assert f.value is None and f.reason == "only 29 of the last 30 daily volumes are stored"


def test_old_daily_volumes_are_not_set_against_a_new_market_value(tmp_path, key):
    def later(url, doc):
        if "market_data" in doc:
            doc["market_data"]["last_updated"] = "2026-12-27T09:30:00.000Z"
    f = reasons(tmp_path, later)["volume_to_market_value"]
    assert f.value is None and f.reason == "the stored daily volumes end before the supply figures"


def test_an_answer_without_market_data_writes_nothing(tmp_path, key):
    def empty(url, doc):
        if "ethereum" in url and "market_data" in doc:
            del doc["market_data"]
    with pytest.raises(FetchError, match="no market data for ethereum"):
        cg.fetch(tmp_path / "local", tmp_path / "raw", made_up_client(tmp_path / "raw", MadeUp(empty)))
    assert not (tmp_path / "local").exists()              # bitcoin's two answers had come


def test_without_files_the_marts_are_empty(wh):
    # The committed extract alone, as in CI.
    for table in ("raw.coingecko_supply", "raw.coingecko_daily", "mart.crypto_supply",
                  "mart.crypto_price_check"):
        assert wh.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


# ---------------------------------------------------------------- the key

def everything_written(folder: Path) -> str:
    return "\n".join(f"{p.name}\n{p.read_bytes().decode('utf-8', 'replace')}"
                     for p in folder.rglob("*") if p.is_file())


def test_the_key_reaches_no_file_log_or_message(tmp_path, key, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    session = MadeUp()
    print(cg.format_fetch(cg.fetch(tmp_path / "local", tmp_path / "raw",
                                   made_up_client(tmp_path / "raw", session))))
    # Sent four times as a header, in no address, and never on to another host.
    assert len(session.asked) == 4
    for url, headers, allow_redirects in session.asked:
        assert headers[cg.KEY_HEADER] == KEY and allow_redirects is False
        assert url.startswith(cg.API) and not any(form in url for form in KEY_FORMS)
    written, said = everything_written(tmp_path), capsys.readouterr()
    assert "manifest.json" in written and "you_sent" in written and "sent https" in caplog.text
    for form in KEY_FORMS:
        assert form not in written
        assert form not in caplog.text
        assert form not in said.out + said.err


@pytest.mark.parametrize("fail", ["exception", "page", "redirect"])
def test_a_failed_request_does_not_show_the_key(tmp_path, key, caplog, fail):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(FetchError) as err:
        cg.fetch(tmp_path / "local", tmp_path / "raw", made_up_client(tmp_path / "raw", MadeUp(fail=fail)))
    shown = "".join(traceback.format_exception(err.value)) + repr(err.value)
    assert "/coins/bitcoin" in shown
    for form in KEY_FORMS:
        assert form not in shown and form not in caplog.text and form not in everything_written(tmp_path)


def test_without_a_key_the_step_is_one_line_and_touches_nothing(tmp_path, capsys):
    kept = tmp_path / "local" / "coingecko" / "supply.csv"
    kept.parent.mkdir(parents=True)
    kept.write_text("as it was")
    assert cg.client(tmp_path / "raw") is None
    assert cg.fetch(tmp_path / "local", tmp_path / "raw") == {"skipped": True}
    said = capsys.readouterr().out
    assert said == cg.SKIPPED + "\n" and "COINGECKO_API_KEY is not set" in said
    assert kept.read_text() == "as it was" and not (tmp_path / "raw").exists()


# ---------------------------------------------------------------- the commands

def test_the_fetch_command_writes_to_the_local_folder(tmp_path, key, monkeypatch, capsys):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    real = cg.client
    monkeypatch.setattr(cg, "client", lambda raw: real(raw, session=MadeUp(), sleep=lambda s: None))
    fetch.main(["--coingecko"])
    assert "2 coins, 80 daily prices, 4 network requests" in capsys.readouterr().out
    assert sorted(p.name for p in (config.LOCAL_DIR / "coingecko").iterdir()) == [
        "daily.csv", "manifest.json", "supply.csv"]
    manifest = json.loads((config.LOCAL_DIR / "coingecko" / "manifest.json").read_text())
    assert "not to be passed on" in manifest["licence"] and len(manifest["files"]) == 4


def test_the_daily_pipeline_fetches_the_coins_and_the_weekly_one_does_not(tmp_path, key, monkeypatch):
    asked = []
    monkeypatch.setattr(cg, "fetch", lambda local, raw, get: asked.append((local, get)) or {"skipped": get is None})
    monkeypatch.setattr(fetch, "fetch_market", lambda *a, **k: {"files": []})
    out = pipeline.fetch("market", tmp_path / "extract", tmp_path / "raw")
    assert out["coingecko"] == {"skipped": False} and asked[0][0] == config.LOCAL_DIR
    monkeypatch.delenv(cg.KEY_VARIABLE)
    assert pipeline.fetch("market", tmp_path / "extract", tmp_path / "raw")["coingecko"] == {"skipped": True}


def test_the_load_reads_the_local_folder(tmp_path, key):
    from equity_desk.warehouse import build
    cg.fetch(config.LOCAL_DIR, tmp_path / "raw", made_up_client(tmp_path / "raw"))
    con = build(":memory:", today=date(2026, 12, 22), local_dir=config.LOCAL_DIR)
    assert by_metric(con, "BTCUSDT")["market_value"].value == 1_000_000_000_000
    con.close()
