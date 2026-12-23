import shutil
from datetime import date
from pathlib import Path

import pytest

from equity_desk import config
from equity_desk.warehouse import build

FIXED_TODAY = date(2026, 12, 22)   # the retrieval date of the committed extract


@pytest.fixture(scope="session")
def wh():
    """In-memory warehouse built from the committed extract."""
    con = build(":memory:", config.EXTRACT_DIR, today=FIXED_TODAY)
    yield con
    con.close()


@pytest.fixture
def extract_copy(tmp_path) -> Path:
    """A writable copy of the extract, for tests that remove facts."""
    dst = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, dst)
    return dst


@pytest.fixture(autouse=True)
def _watchlists_in_tmp(tmp_path, monkeypatch):
    """create_app opens the watchlist and memory files at config.WATCHLIST_DB and
    config.MEMORY_DB; keep tests from writing into data/."""
    monkeypatch.setattr(config, "WATCHLIST_DB", tmp_path / "watchlists.sqlite")
    monkeypatch.setattr(config, "MEMORY_DB", tmp_path / "memory.sqlite")
    monkeypatch.setattr(config, "COMMUNITY_DB", tmp_path / "community.sqlite")
