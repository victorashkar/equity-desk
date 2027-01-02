"""CoinGecko's figures for bitcoin and ether: the key, the store, the derived
supply and the two price sources side by side (crypto.py, mart.crypto_*).

Every CoinGecko answer here is made up (crypto_sample.py says how): the terms
do not allow a recorded one in the repository. The Binance closes are the
committed ones. Nothing here touches the network.
"""

from __future__ import annotations

import json
import logging
import shutil
import stat
import subprocess
import traceback
from datetime import date, datetime, timedelta

import crypto_sample as sample
import pytest

from equity_desk import config, crypto, pipeline
from equity_desk.ingest import FetchError, PoliteClient
from equity_desk.warehouse import build

KEY = sample.KEY
KEY_FORMS = (KEY, "CG-made%2Fup%2Bkey0123456789", "key0123456789")


def small_warehouse(wh, store):
    """The crypto tables alone, on the Binance closes of the full warehouse."""
    import duckdb

    from equity_desk.transform import load_models, render
    con = duckdb.connect(":memory:")
    for schema in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {schema}")
    prices = wh.cursor().execute(
        "SELECT symbol, asset_class, date, close, source_url, retrieved_at FROM raw.prices "
        "WHERE asset_class = 'crypto'").df()
    con.register("p", prices)
    con.execute("CREATE TABLE raw.prices AS SELECT * REPLACE (CAST(date AS DATE) AS date) FROM p")
    crypto.load(con, store)
    models = load_models()
    for name in ("stg_crypto_daily", "crypto_daily", "crypto_supply", "crypto_alignment"):
        m = models[name]
        kind = "VIEW" if m.materialized == "view" else "TABLE"
        con.execute(f"CREATE {kind} {m.schema}.{name} AS {render(m, models, {})}")
    return con


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("coingecko")
    return sample.write_store(tmp / "store", tmp / "raw")


@pytest.fixture(scope="module")
def con(wh, store):
    con = small_warehouse(wh, store)
    yield con
    con.close()


# ------------------------------------------------------------ one bitcoin day, by hand
def test_one_bitcoin_day_by_hand(con):
    # The made-up row stamped 22 December 2026, 00:00 UTC (not CoinGecko's):
    #   price 45,000.00, market value 900,450,000,000, volume 18,009,000,000.
    # Supply      900,450,000,000 / 45,000 = 20,010,000 coins.
    # Turnover    18,009,000,000 / 900,450,000,000 = 2.00%.
    # Binance     that moment ends 21 December, whose stored close is 45,047.52:
    #             45,000 / 45,047.52 - 1 = -47.52 / 45,047.52 = -0.10549%.
    # Growth      364 days before, 24 December 2025, the supply is set to
    #             20,010,000 - 364 x 450 = 19,846,200:
    #             20,010,000 / 19,846,200 - 1 = 163,800 / 19,846,200 = 0.82535%.
    row = crypto.daily(con, "BTCUSDT")[-1]
    assert row["stamped_at"] == datetime(2026, 12, 22)
    assert (row["price_usd"], row["market_cap_usd"]) == (45_000.0, 900_450_000_000.0)
    assert row["implied_supply"] == pytest.approx(20_010_000, abs=1e-6)
    assert row["turnover"] == pytest.approx(0.02, abs=1e-12)
    assert (row["binance_date"], row["binance_close"]) == (date(2026, 12, 21), 45047.52)
    assert row["gap"] == pytest.approx(-0.0010549, abs=5e-8) and not row["large_gap"]
    assert row["supply_growth_52w"] == pytest.approx(0.0082535, abs=5e-8)
    # The reading of the same day reports 20,010,450 coins at 50,000 dollars:
    # the derived 20,010,000 is 450 fewer, 450 / 20,010,450 = 0.00225% below,
    # inside the 0.1% tolerance.
    s = crypto.supplies(con, "BTCUSDT")[-1]
    assert s["checked_at"] == row["stamped_at"]
    assert s["supply_difference"] == pytest.approx(-0.0000225, abs=5e-8) and s["within_tolerance"]
    # Issued      20,010,450 / 21,000,000 = 95.2879%.
    # Diluted     50,000 x 21,000,000 = 1,050,000,000,000; the reported
    #             50,000 x 20,010,450 (the total supply) = 1,000,522,500,000.
    assert s["issued_share"] == pytest.approx(0.952879, abs=5e-7)
    assert s["fully_diluted_usd"] == 1_050_000_000_000.0
    assert s["reported_fully_diluted_usd"] == 1_000_522_500_000.0


def test_ether_has_no_maximum(con):
    s = crypto.supplies(con, "ETHUSDT")[-1]
    assert s["no_maximum"] is True and s["max_supply"] is None and s["issued_share"] is None
    # diluted on the total supply, here the circulating one: 1,500 x 120,002,000
    assert s["fully_diluted_usd"] == s["market_cap_usd"] == 180_003_000_000.0


def test_a_maximum_that_is_only_missing_is_not_called_no_maximum(wh, store, tmp_path):
    mine = shutil.copytree(store, tmp_path / "store")
    rows = crypto.read(mine / crypto.SUPPLY)
    for r in rows:
        r.update(max_supply="", max_supply_infinite="false")
    crypto._write_rows(mine / crypto.SUPPLY, crypto.SUPPLY_COLUMNS, rows)
    for symbol in crypto.BY_SYMBOL:
        s = crypto.supplies(small_warehouse(wh, mine), symbol)[-1]
        assert s["no_maximum"] is False and s["fully_diluted_usd"] is None


def test_a_derived_supply_outside_the_tolerance_is_marked(wh, store, tmp_path):
    mine = shutil.copytree(store, tmp_path / "store")
    rows = crypto.read(mine / crypto.SUPPLY)
    rows[0]["circulating_supply"] = repr(20_010_000 * 1.0011)
    crypto._write_rows(mine / crypto.SUPPLY, crypto.SUPPLY_COLUMNS, rows)
    assert crypto.supplies(small_warehouse(wh, mine), "BTCUSDT")[-1]["within_tolerance"] is False


# ------------------------------------------------------------ the two sources
def test_the_sources_are_joined_at_the_same_moment(con):
    for symbol in crypto.BY_SYMBOL:
        close = sample.closes(symbol)
        for r in crypto.daily(con, symbol):
            day = r["stamped_at"].date() - timedelta(days=1)
            assert (r["binance_date"], r["binance_close"]) == (day, close[day])
        got = crypto.alignment(con, symbol)
        assert [o for o, a in got.items() if a["is_smallest"]] == [0]
        assert got[0]["median_gap"] < 0.0011 < 0.005 < min(got[-1]["median_gap"], got[1]["median_gap"])


@pytest.mark.parametrize("shift", [-1, 1])
def test_a_history_shifted_by_a_day_is_caught(wh, tmp_path, shift):
    store = sample.write_store(tmp_path / "store", tmp_path / "raw", shift=shift)
    con = small_warehouse(wh, store)
    for symbol in crypto.BY_SYMBOL:
        got = crypto.alignment(con, symbol)
        # the closes that fit are now a day the other way
        assert [o for o, a in got.items() if a["is_smallest"]] == [-shift]
    failing = con.execute("SELECT count(*) FROM mart.crypto_alignment "
                          "WHERE NOT (is_smallest = (offset_days = 0))").fetchone()[0]
    assert failing == 4          # two coins, two offsets each: the schema test's rows


def test_only_the_far_day_is_a_large_gap(con):
    for symbol in crypto.BY_SYMBOL:
        far = [r for r in crypto.daily(con, symbol) if r["large_gap"]]
        assert [r["stamped_at"].date() for r in far] == [sample.FAR_DAY]
        assert far[0]["gap"] == pytest.approx(0.02, abs=1e-5)


# ------------------------------------------------------------ days and refreshes
def test_the_row_of_now_is_not_a_day():
    doc = sample.history("bitcoin", days=3)
    assert len(doc["prices"]) == 4
    got = crypto.daily_rows("bitcoin", doc, "t")
    assert [r["stamped_at"] for r in got] == [f"2026-12-{d}T00:00:00Z" for d in (20, 21, 22)]


def test_a_day_without_a_figure_is_left_out_and_two_values_are_refused():
    doc = sample.history("bitcoin", days=3)
    doc["market_caps"][1][1] = None
    assert [r["stamped_at"][:10] for r in crypto.daily_rows("bitcoin", doc, "t")] == [
        "2026-12-20", "2026-12-22"]
    doc["prices"].insert(1, [doc["prices"][0][0], 1.0])
    with pytest.raises(FetchError, match="two different prices for bitcoin"):
        crypto.daily_rows("bitcoin", doc, "t")


def _client(tmp_path, **kw):
    return PoliteClient(tmp_path / "raw" / "coingecko", "t", max_per_second=1e6,
                        session=sample.Session(**kw), secret_headers={crypto.KEY_HEADER: KEY})


def test_two_overlapping_answers(tmp_path):
    """The first answer covers 365 days to 20 December, the second 365 to the
    22nd: 363 days in both. The second gives one of them, 19 December, another
    price: the day takes it, and the old value is in changes.csv."""
    store = tmp_path / "store"
    first = crypto.fetch(tmp_path / "raw", store, _client(tmp_path, last=date(2026, 12, 20)))
    before = {(r["coin_id"], r["stamped_at"]): r for r in crypto.read(store / crypto.DAILY)}
    edited = date(2026, 12, 19)
    second = crypto.fetch(tmp_path / "raw", store, _client(tmp_path, edit={edited: 46_000.0}))
    after = crypto.read(store / crypto.DAILY)
    changes = crypto.read(store / crypto.CHANGES)

    assert (first["days"], first["new_days"], first["changed_values"]) == (730, 730, 0)
    assert (second["days"], second["new_days"], second["changed_values"]) == (734, 4, 2)
    keys = [(r["coin_id"], r["stamped_at"]) for r in after]
    assert len(keys) == len(set(keys)) == 734 and keys == sorted(keys)
    # the two oldest days have left the window of the second answer and stay
    assert set(before) < set(keys)
    moved = {k for k in before if before[k] != next(r for r in after if (r["coin_id"], r["stamped_at"]) == k)}
    assert moved == {(c, "2026-12-19T00:00:00Z") for c in ("bitcoin", "ethereum")}
    assert [(c["coin_id"], c["stamped_at"], c["field"]) for c in changes] == [
        (c, "2026-12-19T00:00:00Z", "price_usd") for c in ("bitcoin", "ethereum")]
    for c in changes:
        assert c["old_value"] == before[c["coin_id"], c["stamped_at"]]["price_usd"]
        assert float(c["new_value"]) == 46_000.0

    # the same answer again adds nothing and records nothing
    third = crypto.fetch(tmp_path / "raw", store, _client(tmp_path, edit={edited: 46_000.0}))
    assert (third["days"], third["new_days"], third["changed_values"]) == (734, 0, 0)
    assert crypto.read(store / crypto.DAILY) == after and crypto.read(store / crypto.CHANGES) == changes
    assert len(crypto.read(store / crypto.SUPPLY)) == 2      # one reading per coin and moment


def test_the_request_is_for_365_days():
    assert "days=365&interval=daily" in crypto.history_url("bitcoin")


# ------------------------------------------------------------ the key
def _written(folder) -> str:
    return "\n".join(f"{p.name}\n{p.read_bytes().decode('utf-8', 'replace')}"
                     for p in folder.rglob("*") if p.is_file())


def test_the_key_goes_in_a_header_and_nowhere_else(tmp_path, monkeypatch, caplog, capsys):
    monkeypatch.setenv(crypto.KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)

    class Echo(sample.Session):
        def get(self, url, headers=None, timeout=None, **options):
            logging.getLogger("urllib3.connectionpool").debug("GET %s %s", url, headers)
            answer = super().get(url, headers, timeout, **options)
            # a server that repeats the request in its answer
            answer.content = json.dumps({**json.loads(answer.content), "request": headers}).encode()
            return answer
    session = Echo()
    cg = crypto.client(tmp_path / "raw", session=session, sleep=lambda s: None)
    print(crypto.format_fetch(crypto.fetch(tmp_path / "raw", tmp_path / "store", cg)))
    assert len(session.sent) == 4
    for url, headers, options in session.sent:
        assert headers[crypto.KEY_HEADER] == KEY, "the key must be sent"
        assert options == {"allow_redirects": False}
        assert not any(form in url for form in KEY_FORMS)
    written = _written(tmp_path)                       # cache, store files and manifest
    assert "manifest.json" in written and ".meta.json" in written
    assert "[x-cg-demo-api-key removed]" in written and "GET https://api.coingecko.com" in caplog.text
    said = capsys.readouterr()
    for form in KEY_FORMS:
        assert form not in written and form not in caplog.text and form not in said.out + said.err


@pytest.mark.parametrize("fail", ["exception", "page", "redirect"])
def test_a_failed_request_does_not_show_the_key(tmp_path, monkeypatch, caplog, fail):
    monkeypatch.setenv(crypto.KEY_VARIABLE, KEY)
    caplog.set_level(logging.DEBUG)

    class Failing:
        def get(self, url, headers=None, timeout=None, **options):
            if fail == "exception":
                raise ConnectionError(f"refused: {url} with {headers}")
            return sample.Answer(302 if fail == "redirect" else 401, f"<title>{headers}</title>".encode())
    cg = crypto.client(tmp_path / "raw", session=Failing(), sleep=lambda s: None)
    with pytest.raises(FetchError) as err:
        crypto.fetch(tmp_path / "raw", tmp_path / "store", cg)
    shown = "".join(traceback.format_exception(err.value)) + repr(err.value)
    assert "coins/bitcoin/market_chart" in shown and "[x-cg-demo-api-k" in shown
    for form in KEY_FORMS:
        assert form not in shown and form not in caplog.text and form not in _written(tmp_path)
    assert not (tmp_path / "store").exists()           # a failed fetch leaves the store as it was


def test_a_key_requests_refuses_is_not_quoted(tmp_path, monkeypatch):
    # requests itself rejects a header with a line break and prints its value
    monkeypatch.setenv(crypto.KEY_VARIABLE, "made-up\nkey0123456789")
    cg = crypto.client(tmp_path / "raw", sleep=lambda s: None)
    with pytest.raises(FetchError) as err:
        crypto.fetch(tmp_path / "raw", tmp_path / "store", cg)
    assert "InvalidHeader" in str(err.value) and "key0123456789" not in str(err.value)


def test_without_a_key_nothing_is_asked_and_the_store_stays(store, tmp_path, capsys):
    mine = shutil.copytree(store, tmp_path / "store")
    before = _written(mine)
    assert crypto.fetch(tmp_path / "raw", mine) == {"skipped": True}
    assert "CoinGecko skipped: COINGECKO_API_KEY is not set" in capsys.readouterr().out
    assert _written(mine) == before and not (tmp_path / "raw").exists()


# ------------------------------------------------------------ what the terms ask
def test_no_coingecko_figure_is_in_the_repository():
    """Its terms do not allow passing the data on: the store and the cached
    answers are ignored by git, and the committed manifest lists neither."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=config.ROOT, capture_output=True, text=True)
    for path in ("data/local/coingecko/daily.csv", "data/raw/coingecko/x.body"):
        assert git("check-ignore", path).returncode == 0
    tracked = git("ls-files", "data").stdout
    assert "coingecko" not in tracked.lower() and "data/local" not in tracked
    assert "coingecko" not in (config.EXTRACT_DIR / "manifest.json").read_text().lower()


def test_the_store_is_readable_by_its_owner_only_and_can_be_deleted(store, tmp_path):
    for p in [store, *store.iterdir()]:
        assert stat.S_IMODE(p.stat().st_mode) & 0o077 == 0, p
    mine, raw = shutil.copytree(store, tmp_path / "store"), tmp_path / "raw"
    (raw / "coingecko").mkdir(parents=True)
    (raw / "sec").mkdir()
    assert crypto.delete(raw, mine) == [mine, raw / "coingecko"]
    assert not mine.exists() and (raw / "sec").exists()


def test_a_copy_is_due_a_refresh_after_24_hours():
    at = datetime.fromisoformat("2026-12-23T09:00:00+00:00")
    assert not crypto.refresh_due(sample.RETRIEVED, at)
    assert crypto.refresh_due(sample.RETRIEVED, at + timedelta(seconds=1))


# ------------------------------------------------------------ the warehouse and dbt
def test_a_warehouse_without_a_store_has_empty_tables(wh):
    for table in ("raw.crypto_daily", "raw.crypto_supply", "raw.crypto_changes", "mart.crypto_daily",
                  "mart.crypto_supply", "mart.crypto_alignment"):
        assert wh.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table
    assert wh.execute("SELECT count(*) FROM raw.crypto_coins").fetchone() == (2,)


def test_dbt_passes_on_the_store_and_fails_on_a_broken_one(store, tmp_path):
    """dbt's own schema tests on a warehouse file with the made-up store: they
    pass; then a duplicate day, a negative price, more coins than the maximum
    and a history a day late each fail the test written for it."""
    pytest.importorskip("dbt")
    db = tmp_path / "w.duckdb"
    con = build(db, today=date(2026, 12, 22), crypto_dir=store)
    con.close()
    assert pipeline.schema_tests(db, "2026-12-22", tmp_path / "dbt")["fail"] == 0
    import duckdb
    with duckdb.connect(str(db)) as con:
        con.execute("INSERT INTO raw.crypto_daily SELECT * REPLACE (-1 AS price_usd) FROM raw.crypto_daily "
                    "WHERE coin_id = 'bitcoin' AND stamped_at = TIMESTAMP '2026-12-22'")
        con.execute("UPDATE raw.crypto_supply SET circulating_supply = 21000001 WHERE coin_id = 'bitcoin'")
        con.execute("UPDATE mart.crypto_alignment SET is_smallest = (offset_days = -1)")
    with pytest.raises(pipeline.SchemaTestError) as err:
        pipeline.schema_tests(db, "2026-12-22", tmp_path / "dbt")
    failed = set(err.value.summary["failed"])
    assert {"crypto_daily_one_row_per_coin_and_moment", "crypto_daily_values_are_positive",
            "crypto_supply_is_positive_and_at_or_below_the_maximum",
            "crypto_sources_agree_best_at_the_same_moment"} <= failed
