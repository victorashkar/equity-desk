"""The copies of the warehouse the browser checks and the published pictures
of the Crypto tab use (scripts/crypto_warehouse.py): one has no CoinGecko
figure, the other only the made-up ones, even on a computer where a user has
fetched real ones."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity_desk import coingecko as cg
from equity_desk import config
from equity_desk.warehouse import build

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("crypto_warehouse", ROOT / "scripts" / "crypto_warehouse.py")
cw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cw)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A warehouse whose user has figures stored: bitcoin at 1 dollar, 1 coin."""
    at = tmp_path_factory.mktemp("crypto_warehouse")
    db = at / "built.duckdb"
    build(db, today=date(2026, 12, 22)).close()
    con = duckdb.connect(str(db))
    con.execute("INSERT INTO raw.coingecko_supply (coin_id, price_usd, circulating_supply, source_url, retrieved_at)"
                " VALUES ('bitcoin', 1, 1, 'https://example.test', '2026-12-22T00:00:00Z')")
    con.close()
    return db


def test_neither_copy_has_the_figures_of_the_users_warehouse(built, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", built)
    con = duckdb.connect(str(cw.without(tmp_path / "without.duckdb")), read_only=True)
    assert cg.figures(con, "BTCUSDT") == [] and cg.price_checks(con, "BTCUSDT") == []
    con.close()
    con = duckdb.connect(str(cw.made_up(tmp_path / "made_up.duckdb")), read_only=True)
    figures = {f.metric: f.value for f in cg.figures(con, "BTCUSDT")}
    # The made-up file's 50,000 x 20,000,000, not the 1 x 1 stored above.
    assert (figures["price"], figures["market_value"]) == (50_000, 1_000_000_000_000)
    assert len(cg.price_checks(con, "ETHUSDT")) > 30
    con.close()
    # The user's own warehouse is read, not changed.
    con = duckdb.connect(str(built), read_only=True)
    assert con.execute("SELECT count(*) FROM raw.coingecko_supply").fetchone() == (1,)
    con.close()


def test_the_published_pictures_come_from_the_copy_without_figures():
    script = (ROOT / "scripts" / "capture_crypto.py").read_text(encoding="utf-8")
    assert "without(" in script and "made_up" not in script
    assert 'raise RuntimeError("the page shows CoinGecko figures; nothing was saved")' in script
