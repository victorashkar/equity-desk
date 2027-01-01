"""scripts/airflow_run.py against a metadata database written by hand, and the
README and docs/AIRFLOW.md against results/airflow_run.json."""

import json
import sqlite3
import sys

import pytest

from equity_desk import config

sys.path.insert(0, str(config.ROOT / "scripts"))
import airflow_run  # noqa: E402

DAG = "equity_desk_fundamentals"
# The columns the script reads, as Airflow 3.4.1 names them (tests/test_dag.py
# checks them against the installed Airflow).
SCHEMA = """
CREATE TABLE dag_run (id INTEGER PRIMARY KEY, dag_id TEXT, run_id TEXT, logical_date TIMESTAMP,
    run_type TEXT, triggered_by TEXT, state TEXT, start_date TIMESTAMP, end_date TIMESTAMP);
CREATE TABLE task_instance (id TEXT PRIMARY KEY, dag_id TEXT, run_id TEXT, task_id TEXT,
    try_number INTEGER, state TEXT, start_date TIMESTAMP, end_date TIMESTAMP, working_set BOOLEAN);
CREATE TABLE xcom_v2 (id TEXT PRIMARY KEY, task_instance_id TEXT, key TEXT, value JSON);
"""


@pytest.fixture
def home(tmp_path):
    """Two runs of one DAG. The scheduled one of Sunday 6 December: fetch is
    refused after 2.5 s, waits 15 minutes, then takes 60 s; validate takes 4 s;
    load fails after 10.25 s, so compute never starts. A later run started by
    hand must not be read."""
    con = sqlite3.connect(tmp_path / "airflow.db")
    con.executescript(SCHEMA)
    run = "scheduled__2026-12-06T06:00:00+00:00"
    con.executemany("INSERT INTO dag_run VALUES (?,?,?,?,?,?,?,?,?)", [
        (1, DAG, run, "2026-12-06 06:00:00.000000", "scheduled", "TIMETABLE", "failed",
         "2026-12-06 06:00:01.000000", "2026-12-06 06:16:21.000000"),
        (2, DAG, "manual__x", "2026-12-07 09:00:00.000000", "manual", "CLI", "success",
         "2026-12-07 09:00:00.000000", "2026-12-07 09:00:05.000000")])
    con.executemany("INSERT INTO task_instance VALUES (?,?,?,?,?,?,?,?,?)", [
        ("f2", DAG, run, "fetch", 2, "success",
         "2026-12-06 06:15:05.500000", "2026-12-06 06:16:05.500000", 1),
        ("f1", DAG, run, "fetch", 1, "failed",
         "2026-12-06 06:00:02.000000", "2026-12-06 06:00:04.500000", None),
        ("c1", DAG, run, "compute", 0, "upstream_failed",
         "2026-12-06 06:16:20.900000", "2026-12-06 06:16:20.900000", 1),
        ("v1", DAG, run, "validate", 1, "success",
         "2026-12-06 06:16:06.000000", "2026-12-06 06:16:10.000000", 1),
        ("l1", DAG, run, "load", 1, "failed",
         "2026-12-06 06:16:10.500000", "2026-12-06 06:16:20.750000", 1),
        ("m1", DAG, "manual__x", "fetch", 1, "success",
         "2026-12-07 09:00:00.000000", "2026-12-07 09:00:05.000000", 1)])
    con.execute("INSERT INTO xcom_v2 VALUES ('x', 'f2', 'return_value', ?)", (json.dumps(
        {"scope": "fundamentals", "requests": {"network": 7, "failed": 1, "cached": 3}}),))
    con.commit()
    con.close()
    return tmp_path


REFUSED = "GET https://www.sec.gov/files/company_tickers.json failed: HTTP 403"


def _log(home, n, requests, error=None):
    """The log of one try of fetch, in the shape Airflow 3.4.1 writes."""
    f = (home / "logs" / f"dag_id={DAG}" / "run_id=scheduled__2026-12-06T06:00:00+00:00"
         / "task_id=fetch" / f"attempt={n}.log")
    f.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"level": "info", "event": "::group::Pre Execute"},
             {"level": "info", "logger": "task.stdout",
              "event": "requests: a sentence; " + json.dumps(requests)}]
    if error:
        lines.append({"level": "error", "event": "Task failed with exception", "error_detail": [
            {"exc_type": "FetchError", "exc_value": error, "is_cause": False}]})
    f.write_text("".join(json.dumps(x) + "\n" for x in lines))


def test_requests_of_every_try_and_the_reason_of_a_refusal(home):
    """1 request refused in the first try, 7 sent (1 failed) and 3 read from
    the cache in the second: 8 sent, 2 failed, 3 cached."""
    sec = "www.sec.gov"
    _log(home, 1, {"by_host": {sec: {"network": 1, "failed": 1, "cached": 0}},
                   "network": 1, "failed": 1, "cached": 0, "max_in_any_second": 1}, REFUSED)
    _log(home, 2, {"by_host": {sec: {"network": 7, "failed": 1, "cached": 3}},
                   "network": 7, "failed": 1, "cached": 3, "max_in_any_second": 5})
    r = airflow_run.read_run(home / "airflow.db", DAG)
    assert r["requests"] == {"by_host": {sec: {"network": 8, "failed": 2, "cached": 3}},
                             "network": 8, "failed": 2, "cached": 3, "max_in_any_second": 5}
    first, second = r["tasks"][0]["tries"]
    assert first["error"] == f"FetchError: {REFUSED}" and "error" not in second
    assert r["error"] is None      # fetch recovered; load is what failed, and it left no log


def test_a_download_refused_on_every_try_is_the_reason_of_the_run(home):
    con = sqlite3.connect(home / "airflow.db")
    con.execute("UPDATE task_instance SET state = 'failed' WHERE id = 'f2'")
    con.commit()
    con.close()
    count = {"by_host": {"www.sec.gov": {"network": 1, "failed": 1, "cached": 0}},
             "network": 1, "failed": 1, "cached": 0, "max_in_any_second": 1}
    for n in (1, 2):
        _log(home, n, count, REFUSED)
    r = airflow_run.read_run(home / "airflow.db", DAG)
    assert r["error"] == f"FetchError: {REFUSED}"
    assert (r["requests"]["network"], r["requests"]["failed"]) == (2, 2)


def test_durations_of_a_retried_and_a_failed_task(home):
    r = airflow_run.read_run(home / "airflow.db", DAG)
    assert (r["logical_date"], r["run_type"], r["triggered_by"], r["state"]) == (
        "2026-12-06T06:00:00Z", "scheduled", "timetable", "failed")
    tasks = {t["task"]: t for t in r["tasks"]}
    assert [t["task"] for t in r["tasks"]] == ["fetch", "validate", "load", "compute"]
    # 2.5 s refused + 60 s downloading; the 15 minutes between are not task time.
    assert tasks["fetch"]["seconds"] == 62.5 and tasks["fetch"]["state"] == "success"
    assert [(t["try"], t["state"], t["seconds"]) for t in tasks["fetch"]["tries"]] == [
        (1, "failed", 2.5), (2, "success", 60.0)]
    assert tasks["validate"]["seconds"] == 4.0
    assert (tasks["load"]["state"], tasks["load"]["seconds"]) == ("failed", 10.2)
    assert tasks["compute"] == {"task": "compute", "state": "upstream_failed", "seconds": None,
                                "tries": []}
    # 06:00:01 to 06:16:21 is 980 s; 62.5 + 4 + 10.2 = 76.7 s of it in tasks.
    assert (r["wall_seconds"], r["task_seconds"], r["between_tasks_seconds"]) == (980.0, 76.7, 903.3)
    assert r["requests"] == {"network": 7, "failed": 1, "cached": 3}
    assert r["offline"] is False and r["rows_loaded"] is None


def test_a_run_started_by_hand_is_not_read(home):
    con = sqlite3.connect(home / "airflow.db")
    con.execute("DELETE FROM dag_run WHERE run_type = 'scheduled'")
    con.commit()
    con.close()
    assert airflow_run.read_run(home / "airflow.db", DAG) is None


def test_the_contact_is_found_in_a_log_by_name_or_address(tmp_path):
    parts = airflow_run.contact_parts("Jane Doe <jane@example.com>")
    (tmp_path / "a.log").write_text("GET https://www.sec.gov/ 200\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.log").write_text("headers: contact jane@example.com\n")
    assert airflow_run.files_with_contact(tmp_path, parts) == (2, ["sub/b.log"])


def _extract(folder, closes, filings, curve_days):
    """A three-file extract: one price series, one filing list, one curve."""
    for kind in ("prices", "sec", "treasury"):
        (folder / kind).mkdir(parents=True)
    (folder / "prices" / "TOY.csv").write_text(
        "date,close\n" + "".join(f"{d},{c}\n" for d, c in closes))
    (folder / "sec" / "submissions_TOY.json").write_text(json.dumps({"filings": [
        {"accessionNumber": a, "form": f, "filingDate": d} for a, f, d in filings]}))
    (folder / "treasury" / "yield_curve_2026.csv").write_text(
        "Date,10 Yr\n" + "".join(f"{d},4.0\n" for d in curve_days))
    names = ["prices/TOY.csv", "sec/submissions_TOY.json", "treasury/yield_curve_2026.csv"]
    (folder / "manifest.json").write_text(json.dumps({"files": [{"file": n} for n in names]}))


def test_what_changed_between_two_extracts(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    _extract(old, [("2026-12-21", 100), ("2026-12-22", 102)],
             [("a1", "10-Q", "2026-11-01")], ["12/21/2026", "12/18/2026"])
    # One more day; the close of the 21st restated for a 2-for-1 split; a new
    # 10-K, and one older than the list reached before, which is not news.
    _extract(new, [("2026-12-21", 50), ("2026-12-22", 102), ("2026-12-23", 103)],
             [("a2", "10-K", "2026-12-23"), ("a1", "10-Q", "2026-11-01"),
              ("a0", "10-K", "2016-02-01")], ["12/23/2026", "12/21/2026", "12/18/2026"])
    c = airflow_run.compare(old, new)
    assert c["prices"] == {"rows_before": 2, "rows_after": 3, "rows_added": 1,
                           "rows_dropped": 0, "closes_restated": 1,
                           "restated_symbols": ["TOY"],
                           "latest_close": {"before": "2026-12-22", "after": "2026-12-23"}}
    assert c["new_filings"] == [{"ticker": "TOY", "form": "10-K", "filed": "2026-12-23",
                                 "accession": "a2"}]
    assert c["latest_treasury_curve"] == {"before": "2026-12-21", "after": "2026-12-23"}
    assert {k: v["changed"] for k, v in c["files"].items()} == {"prices": 1, "treasury": 1, "sec": 1}


def test_the_replay_counts_what_a_weekly_fetch_asks_for(tmp_path, monkeypatch):
    """The toy company of test_fundamentals_refresh.py with every response
    stored: the ticker map, facts, filing list and its older page are asked
    for, and nothing else; the stored files keep their retrieval dates."""
    from test_fundamentals_refresh import _Sec
    from test_positioning import cftc_client
    from test_segments import CIK

    from equity_desk import fetch, library
    from equity_desk.ingest import PoliteClient
    monkeypatch.setattr(config, "COMPANIES", {"TOY": CIK})
    raw, extract = tmp_path / "raw", tmp_path / "extract"
    client = PoliteClient(raw / "sec", "test", max_per_second=1000, session=_Sec())
    fetch.fetch_fundamentals(extract, raw, refresh=True, sec=client,
                             other=cftc_client(raw / "other"))
    library.build_library(extract_dir=extract, library_dir=tmp_path / "library", client=client)
    stored = {p.name: p.read_bytes() for p in (raw / "sec").iterdir()}

    r = airflow_run.replay_weekly(raw)
    assert (r["network"], r["failed"]) == (4, 0)
    assert r["by_host"]["data.sec.gov"]["network"] == 3
    assert r["cached"] > 0 and r["seconds_at_8_per_second"] == 0.5
    assert {p.name: p.read_bytes() for p in (raw / "sec").iterdir()} == stored


# ------------------------------------- the committed run against the documents
RUN = json.loads((config.ROOT / "results" / "airflow_run.json").read_text())
MARKET, WEEKLY = (RUN["runs"][d] for d in airflow_run.DAGS)
README = (config.ROOT / "README.md").read_text(encoding="utf-8")
DOC = (config.ROOT / "docs" / "AIRFLOW.md").read_text(encoding="utf-8")


def test_the_committed_run_is_a_scheduled_run_with_downloads():
    for run in (MARKET, WEEKLY):
        assert (run["run_type"], run["triggered_by"], run["offline"]) == (
            "scheduled", "timetable", False)
        assert run["requests"]["network"] > 0
    assert MARKET["state"] == "success" and MARKET["rows_loaded"]["raw.prices"] > 200_000
    assert RUN["run"]["machine"]["cpu"] and RUN["run"]["commit"]
    assert RUN["sec_contact"]["log_files_with_it"] == 0
    assert "@" not in json.dumps(RUN)          # no contact address of any kind


def test_readme_quotes_the_committed_run():
    limits = README[README.index("\n## Limitations\n"):README.index("\n## What I learned\n")]
    fetch = MARKET["tasks"][0]
    q, replay = MARKET["requests"], RUN["weekly_fetch_replay"]
    assert (f"took {MARKET['wall_seconds']:.1f} s, {fetch['seconds']:.1f} s of it downloading "
            f"({q['network']} requests, {q['failed']} failed)") in limits
    assert (f"asks the SEC for {replay['network']} documents, at least "
            f"{replay['seconds_at_8_per_second']:.0f} s at 8 a second") in limits
    steps = README[README.index("\n## Next steps\n"):]
    # The item is open for as long as the weekly run has not succeeded.
    assert (WEEKLY["state"] != "success") == ("Time the weekly Airflow run" in steps)
    assert "The weekly fundamentals run for 2026-12-27 06:00 UTC failed" in limits
    assert WEEKLY["logical_date"] == "2026-12-27T06:00:00Z"
    tries = WEEKLY["tasks"][0]["tries"]
    assert "all three tries" in limits and len(tries) == 3
    assert all("HTTP 403" in t["error"] and "Request Rate Threshold Exceeded" in t["error"]
               for t in tries)


def test_the_timing_table_matches_the_committed_run():
    lines = {}
    for line in DOC[DOC.index("## A scheduled run with real downloads"):].splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 3:
            lines[cells[0]] = cells[1:]
    for i, run in enumerate((MARKET, WEEKLY)):
        assert lines["Logical date (UTC)"][i] == run["logical_date"]
        assert (lines["Trigger"][i], lines["State"][i]) == (run["run_type"], run["state"])
        r = run["requests"]
        assert lines["Requests sent"][i] == f"{r['network']} ({r['failed']} failed)"
        assert lines["Documents from the cache"][i] == str(r["cached"])
        assert lines["Wall time"][i].startswith(f"{run['wall_seconds']:,.1f} s")
        for t in run["tasks"]:
            want = "not started" if t["seconds"] is None else f"{t['seconds']:.1f}"
            assert lines[t["task"]][i].split(" (")[0] == want, t["task"]
    p, rows = RUN["changes"]["prices"], MARKET["rows_loaded"]
    text = " ".join(DOC.split())
    assert f"{p['rows_added']} price rows were added and {p['rows_dropped']} dropped" in text
    assert (f"`raw.prices` went from {RUN['rows_before']['raw.prices']:,} to "
            f"{rows['raw.prices']:,} rows") in text
    replay = RUN["weekly_fetch_replay"]
    assert f"and {replay['network']} now" in text and f"{replay['cached']:,} reads" in text
