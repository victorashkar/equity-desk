import shutil
from datetime import date
from pathlib import Path

import pytest

from equity_desk import config
from equity_desk.warehouse import build

# Tests see what CI sees: no CoinGecko store, whatever this machine has fetched
# into data/local (its terms keep that data off the repository).
config.CRYPTO_DIR = config.DATA_DIR / "local" / "not-in-tests"

FIXED_TODAY = date(2026, 12, 22)   # the retrieval date of the committed extract


@pytest.fixture(scope="session")
def wh():
    """In-memory warehouse built from the committed extract."""
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    yield con
    con.close()


# Every company in the universe has a stored price. To test what a company
# without one looks like, this warehouse is built from a copy of the extract
# with these companies' price files (and their manifest entries) removed.
UNPRICED = ("GOOGL", "NVDA")


def extract_without_prices(dst: Path, tickers=UNPRICED) -> Path:
    import json
    shutil.copytree(config.EXTRACT_DIR, dst)
    for t in tickers:
        for p in (dst / "prices").glob(f"{t}[._]*"):
            p.unlink()
    path = dst / "manifest.json"
    m = json.loads(path.read_text())
    m["files"] = [f for f in m["files"]
                  if not any(f["file"] in (f"prices/{t}.csv", f"prices/{t}_splits.json",
                                           f"prices/{t}_dividends.json") for t in tickers)]
    path.write_text(json.dumps(m))
    return dst


@pytest.fixture(scope="session")
def wh_unpriced(tmp_path_factory):
    """In-memory warehouse in which GOOGL and NVDA have no stored price."""
    extract = extract_without_prices(tmp_path_factory.mktemp("unpriced") / "extract")
    con = build(":memory:", extract, today=FIXED_TODAY)
    yield con
    con.close()


@pytest.fixture
def extract_copy(tmp_path) -> Path:
    """A writable copy of the extract, for tests that remove facts."""
    dst = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, dst)
    return dst


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """Tests run as CI does, without a key, whatever the machine's environment holds."""
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def _watchlists_in_tmp(tmp_path, monkeypatch):
    """create_app opens the watchlist file at config.WATCHLIST_DB and the rule
    log at config.RULE_LOG_DB; keep tests from writing into data/."""
    monkeypatch.setattr(config, "WATCHLIST_DB", tmp_path / "watchlists.sqlite")
    monkeypatch.setattr(config, "RULE_LOG_DB", tmp_path / "rule_tests.sqlite")
