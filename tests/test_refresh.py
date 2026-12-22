import socket

import pytest

from equity_desk.refresh import refresh


def test_offline_refresh_builds_without_network(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("offline refresh must not open a socket")

    monkeypatch.setattr(socket, "create_connection", no_network)
    out = refresh(offline=True, db_path=tmp_path / "wh.duckdb")
    assert "fetch_s" not in out["timings"]
    tables = {name: rows for name, rows, _ in out["freshness"]}
    assert tables["raw.companies"] == 100
    assert tables["raw.prices"] > 10_000
    assert (tmp_path / "wh.duckdb").exists()
