import socket

from equity_desk import config
from equity_desk.refresh import refresh


def test_offline_refresh_builds_without_network(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("offline refresh must not open a socket")

    monkeypatch.setattr(socket, "create_connection", no_network)
    # Without the full library (data/library), so the run stays quick.
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "no-library")
    out = refresh(offline=True, db_path=tmp_path / "wh.duckdb", as_of="2026-12-22")
    assert "fetch_s" not in out["timings"] and "fetch" not in out["steps"]
    assert list(out["steps"]) == ["validate", "load", "compute", "schema_tests", "index"]
    schema = out["steps"]["schema_tests"]
    if schema["ran"]:          # the dbt extra is installed (CI's test job)
        assert (schema["tests"], schema["fail"], schema["error"]) == (210, 0, 0)
        assert (tmp_path / "dbt_target" / "target" / "run_results.json").exists()
    else:
        assert schema["reason"].startswith("dbt-duckdb is not installed")
    tables = {name: rows for name, rows, _ in out["freshness"]}
    assert tables["raw.companies"] == 100
    assert tables["raw.prices"] == 250_997
    assert out["report"]["stale"] == []
    assert (tmp_path / "wh.duckdb").exists()
