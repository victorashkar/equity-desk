"""The Treasury curve years follow the run date: 2017 to the year of the
DAG's logical date, or of today in a plain refresh, so the January 2027
refresh fetches the 2027 curve; a year with no file is reported, not fatal."""

from __future__ import annotations

import json
import socket
from datetime import date

import duckdb
import pytest

from equity_desk import config, fetch, pipeline
from equity_desk import valuation as val
from equity_desk.ingest import Fetched
from equity_desk.refresh import refresh

HEADER = "Date,1 Mo,10 Yr,30 Yr\n"


class FakeTreasury:
    """Answers the Treasury URL of each year with one row, or with the header
    only for the years in `empty` (a new year before its first curve)."""

    def __init__(self, empty=()):
        self.years: list[int] = []
        self.empty = set(empty)

    def get(self, url: str, use_cache: bool = True) -> Fetched:
        year = int(url.split("field_tdr_date_value=")[1][:4])
        self.years.append(year)
        body = HEADER if year in self.empty else HEADER + f"12/31/{year},4.00,4.50,4.70\n"
        return Fetched(url=url, retrieved_at="2027-01-04T23:00:00Z", body=body.encode(),
                       from_cache=False)


@pytest.fixture
def january_2027(monkeypatch):
    monkeypatch.setattr(fetch, "_today", lambda: date(2027, 1, 4))


def test_frozen_clock_at_2027_01_04_asks_for_2017_to_2027(january_2027, tmp_path):
    assert fetch.treasury_years() == tuple(range(2017, 2028))
    client = FakeTreasury()
    m = fetch.fetch_treasury(extract_dir=tmp_path, client=client)
    assert client.years == list(range(2017, 2028))
    assert "treasury/yield_curve_2027.csv" in {f["file"] for f in m["files"]}
    stats = json.loads((tmp_path / "fetch_stats.json").read_text())["treasury"]
    assert stats == {"years": list(range(2017, 2028)), "empty": []}


def test_the_run_date_sets_the_last_year():
    assert fetch.treasury_years("2026-12-31") == tuple(range(2017, 2027))
    assert fetch.treasury_years("2027-01-01") == tuple(range(2017, 2028))
    assert fetch.treasury_years(date(2030, 6, 1))[-1] == 2030


def test_a_new_year_with_no_rows_yet_is_reported_not_written(january_2027, tmp_path):
    client = FakeTreasury(empty={2027})
    m = fetch.fetch_treasury(extract_dir=tmp_path, client=client)
    assert not (tmp_path / "treasury" / "yield_curve_2027.csv").exists()
    assert "treasury/yield_curve_2027.csv" not in {f["file"] for f in m["files"]}
    stats = json.loads((tmp_path / "fetch_stats.json").read_text())["treasury"]
    assert stats["empty"] == [2027]


def test_the_market_fetch_of_a_run_asks_for_the_years_of_its_run_date(monkeypatch, tmp_path):
    asked = {}

    def fake_market(extract_dir, raw_dir, years=None, refresh=False, **clients):
        asked["years"] = years
        return {"files": []}

    monkeypatch.setattr(fetch, "fetch_market", fake_market)
    out = pipeline.fetch("market", extract_dir=tmp_path, raw_dir=tmp_path, as_of="2027-01-04")
    assert asked["years"] == tuple(range(2017, 2028))
    assert out["treasury_years"] == [2017, 2027]


def test_offline_run_on_2027_01_04_reports_the_missing_2027_file(tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("offline refresh must not open a socket")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "no-library")
    out = refresh(offline=True, db_path=tmp_path / "wh.duckdb", as_of="2027-01-04")
    v = out["steps"]["validate"]
    assert v["treasury_files"] == 10 and v["treasury_missing_years"] == [2027]
    assert "no Treasury curve file for 2027" in pipeline.format_validation(v)
    # The run went on to the end; on the committed extract (closes to
    # 2026-12-23, yield of 2026-12-21) the yield is 2 business days behind.
    assert out["report"]["tables"]
    con = duckdb.connect(str(tmp_path / "wh.duckdb"), read_only=True)
    inputs = val.company_inputs(con, "KO")
    con.close()
    assert (inputs.risk_free_date, inputs.latest_close_date) == ("2026-12-21", "2026-12-23")
    assert inputs.risk_free_age == 2 and not inputs.risk_free_stale


def test_today_lists_no_missing_year_on_the_committed_extract():
    assert pipeline.validate(as_of="2026-12-24")["treasury_missing_years"] == []
