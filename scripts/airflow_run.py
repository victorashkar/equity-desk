"""Read a scheduled run of both DAGs from Airflow's metadata database.

Writes results/airflow_run.json: for the latest scheduled run of each DAG its
logical date, trigger type and state, the seconds each try of each task took,
the requests the fetch task sent and the documents it read from the cache, the
rows the load task wrote, and what the download changed against the committed
extract. docs/AIRFLOW.md ("A scheduled run with real downloads") has the
commands that produce the run this script reads.

Run:  python scripts/airflow_run.py --home .airflow/live/home --data .airflow/live/data

Where the figures come from:
  times     task_instance.start_date and end_date, the time the task process
            ran. Airflow 3.4 keeps every try of a task as a row of its own;
            the earlier ones have working_set NULL. A task's seconds are the
            sum over its tries; the pause before a retry is not in it but is
            in the run's wall time.
  requests  the line the fetch task prints, one per try, read from the task's
            log and added up, so a refused download is counted too; without a
            log, the "requests" part of what the task returned (its XCom)
  error     the exception of a failed try, from the same log: the database
            keeps the state of a try but not its reason
  rows      the "tables" part of what the load task returned
  changes   the files of the run's extract against --baseline

The database is SQLite and is opened read-only. The SEC contact is read from
SEC_USER_AGENT only to check that it is in no log of the run and not in the
result; the script stops without writing if it is.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

DAGS = ("equity_desk_market", "equity_desk_fundamentals")


# -- Airflow's metadata database ---------------------------------------------
def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _seconds(start: str | None, end: str | None) -> float | None:
    a, b = _time(start), _time(end)
    return round((b - a).total_seconds(), 1) if a and b else None


def _utc(value: str | None) -> str | None:
    """Airflow stores UTC without saying so; the result says so."""
    t = _time(value)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def read_try_log(path: Path) -> dict:
    """The request counts and the exception in the log of one try (one JSON
    object per line, as Airflow 3 writes them)."""
    out: dict = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        event = str(entry.get("event", ""))
        if event.startswith("requests: ") and "{" in event:
            out["requests"] = json.loads(event[event.index("{"):])
        for e in entry.get("error_detail") or []:
            if not e.get("is_cause"):
                out["error"] = f"{e['exc_type']}: {e['exc_value']}"
    return out


def add_requests(counts: list[dict]) -> dict | None:
    """The requests of several tries together."""
    if not counts:
        return None
    hosts: dict[str, dict[str, int]] = {}
    for c in counts:
        for host, n in c["by_host"].items():
            row = hosts.setdefault(host, dict.fromkeys(n, 0))
            for k in n:
                row[k] += n[k]
    return {"by_host": hosts, **{k: sum(c[k] for c in counts) for k in ("network", "failed", "cached")},
            "max_in_any_second": max(c["max_in_any_second"] for c in counts)}


def _task_rows(con: sqlite3.Connection, dag_id: str, run_id: str, logs: Path) -> list[dict]:
    """One entry per task, in the order the tasks first started."""
    tasks: dict[str, dict] = {}
    for ti_id, task, n, state, start, end, live in con.execute(
            "SELECT id, task_id, try_number, state, start_date, end_date, working_set "
            "FROM task_instance WHERE dag_id = ? AND run_id = ? "
            "ORDER BY start_date IS NULL, start_date, try_number", (dag_id, run_id)):
        t = tasks.setdefault(task, {"task": task, "state": None, "seconds": None, "tries": []})
        # A task whose upstream failed never ran: Airflow stamps it with one
        # moment as start and end and leaves its try number at 0.
        if start and n > 0:
            t["tries"].append({"try": n, "state": state, "started_at": _utc(start),
                               "seconds": _seconds(start, end),
                               **read_try_log(logs / f"task_id={task}" / f"attempt={n}.log")})
        if live:
            t["state"], t["_id"] = state, ti_id
    for t in tasks.values():
        done = [x["seconds"] for x in t["tries"] if x["seconds"] is not None]
        t["seconds"] = round(sum(done), 1) if done else None
    return list(tasks.values())


def _returned(con: sqlite3.Connection, ti_id: str | None) -> dict:
    row = con.execute("SELECT value FROM xcom_v2 WHERE task_instance_id = ? "
                      "AND key = 'return_value'", (ti_id,)).fetchone()
    value = json.loads(row[0]) if row and row[0] else {}
    return value if isinstance(value, dict) else {}


def read_run(db_path: Path, dag_id: str) -> dict | None:
    """The latest scheduled run of one DAG, or None when there is none. Runs
    started by hand (`airflow dags trigger`, the UI) are never read."""
    con = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT run_id, logical_date, run_type, triggered_by, state, start_date, end_date "
            "FROM dag_run WHERE dag_id = ? AND run_type = 'scheduled' "
            "ORDER BY logical_date DESC LIMIT 1", (dag_id,)).fetchone()
        if row is None:
            return None
        run_id, logical, run_type, triggered_by, state, start, end = row
        logs = Path(db_path).parent / "logs" / f"dag_id={dag_id}" / f"run_id={run_id}"
        tasks = _task_rows(con, dag_id, run_id, logs)
        returned = {t["task"]: _returned(con, t.pop("_id", None)) for t in tasks}
    finally:
        con.close()
    wall = _seconds(start, end)
    in_tasks = round(sum(t["seconds"] or 0 for t in tasks), 1)
    fetch, load = returned.get("fetch", {}), returned.get("load", {})
    tries = [x for t in tasks for x in t["tries"]]
    # Of a task that ended failed; a try that a retry made good is not the reason.
    errors = [t["tries"][-1]["error"] for t in tasks
              if t["state"] == "failed" and t["tries"] and t["tries"][-1].get("error")]
    out = {
        "dag": dag_id, "logical_date": _utc(logical), "run_type": run_type,
        "triggered_by": (triggered_by or "").lower() or None, "state": state,
        "error": errors[-1] if errors else None,
        "started_at": _utc(start), "ended_at": _utc(end), "wall_seconds": wall,
        "task_seconds": in_tasks,
        # Scheduling between tasks, and the pause before a retry.
        "between_tasks_seconds": None if wall is None else round(wall - in_tasks, 1),
        "tasks": tasks,
        "offline": "skipped" in fetch,
        "requests": (add_requests([x.pop("requests") for x in tries if "requests" in x])
                     or fetch.get("requests")),
        "rows_loaded": load.get("tables"),
    }
    for task, key, keep in (("schema_tests", "schema_tests", None),
                            ("freshness_report", "stale_tables", "stale"),
                            ("fetch", "library", "library")):
        value = returned.get(task) or {}
        if value:
            out[key] = value if keep is None else value.get(keep)
    return out


# -- what changed ------------------------------------------------------------
def _csv_by_date(path: Path, column: str) -> dict[str, float]:
    with path.open(newline="") as fh:
        return {r["date"]: float(r[column]) for r in csv.DictReader(fh)}


def _filings(extract: Path) -> dict[str, tuple[str, str, str]]:
    out = {}
    for p in sorted((extract / "sec").glob("submissions_*.json")):
        ticker = p.stem.split("_", 1)[1]
        for f in json.loads(p.read_text())["filings"]:
            out[f["accessionNumber"]] = (ticker, f["form"], f["filingDate"])
    return out


def _manifest(extract: Path) -> set[str]:
    return {f["file"] for f in json.loads((extract / "manifest.json").read_text())["files"]}


def _treasury_last(extract: Path) -> str | None:
    days = []
    for p in (extract / "treasury").glob("yield_curve_*.csv"):
        with p.open(newline="") as fh:
            days += [datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat()
                     for r in csv.DictReader(fh)]
    return max(days, default=None)


def compare(before: Path, after: Path) -> dict:
    """The files, filings and prices of one extract against an earlier one."""
    old, new = _manifest(before), _manifest(after)
    files = {}
    for kind in ("prices/", "treasury/", "sec/"):
        a, b = ({n for n in s if n.startswith(kind)} for s in (old, new))
        files[kind.rstrip("/")] = {
            "before": len(a), "after": len(b), "added": sorted(b - a), "removed": sorted(a - b),
            "changed": sum((before / n).read_bytes() != (after / n).read_bytes() for n in a & b)}
    was, now = _filings(before), _filings(after)
    added = sorted((t, form, day, acc) for acc, (t, form, day) in now.items() if acc not in was)
    first_day = min((d for _, _, d in was.values()), default="")
    prices = {"rows_before": 0, "rows_after": 0, "rows_added": 0,
              "rows_dropped": 0, "closes_restated": 0, "restated_symbols": []}
    last_before, last_after = [], []
    for p in sorted((after / "prices").glob("*.csv")):
        b = _csv_by_date(p, "close")
        q = before / "prices" / p.name
        a = _csv_by_date(q, "close") if q.exists() else {}
        prices["rows_before"] += len(a)
        prices["rows_after"] += len(b)
        prices["rows_added"] += len(b.keys() - a.keys())
        prices["rows_dropped"] += len(a.keys() - b.keys())   # the ten-year window moves on
        moved = sum(abs(b[d] / a[d] - 1) > 1e-4 for d in a.keys() & b.keys())
        if moved:
            prices["closes_restated"] += moved
            prices["restated_symbols"].append(p.stem)
        last_after.append(max(b))
        last_before += [max(a)] if a else []
    prices["latest_close"] = {"before": max(last_before, default=None), "after": max(last_after)}
    return {"files": files,
            "new_filings": [{"ticker": t, "form": f, "filed": d, "accession": a}
                            for t, f, d, a in added if d >= first_day],
            "prices": prices,
            "latest_treasury_curve": {"before": _treasury_last(before),
                                      "after": _treasury_last(after)}}


def baseline_rows(extract: Path, library: Path) -> dict[str, int]:
    """Rows per table when the load step runs on the extract before the run."""
    from equity_desk import pipeline
    with tempfile.TemporaryDirectory() as tmp:
        return pipeline.load(Path(tmp) / "before.duckdb", extract, library)["tables"]


# -- the weekly fetch from the stored responses --------------------------------
def replay_weekly(raw_dir: Path) -> dict:
    """What the weekly fetch asks the SEC for, counted without asking: the same
    code runs on a client whose "network" is the stored responses in raw_dir.
    The seconds are the work around the requests (reading and trimming the
    documents); at 8 requests a second the requests take network / 8 more, or
    longer when the server is slower than that. Not a download, and not a run."""
    import time

    from equity_desk import fetch, library
    from equity_desk.ingest import PoliteClient

    class Stored(PoliteClient):
        def _write_cache(self, fetched, status):
            """The stored responses keep their retrieval dates."""

        def get_stored(self, url, headers=None, timeout=None):
            body = self._cache_paths(url)[0]

            class R:
                status_code = 200 if body.exists() else 404
                content = body.read_bytes() if body.exists() else b""
            return R()

    def stored(part: str) -> Stored:
        c = Stored(raw_dir / part, "replay", max_per_second=1e9, session=object())
        c.session = type("S", (), {"get": staticmethod(c.get_stored)})()
        return c

    # The CFTC's positions are read from their stored response too, but are
    # not among the requests counted, which are the SEC's.
    client = stored("sec")
    with tempfile.TemporaryDirectory() as tmp:
        extract, t = Path(tmp) / "extract", time.perf_counter()
        fetch.fetch_fundamentals(extract, raw_dir, refresh=True, sec=client,
                                 other=stored("other"))
        library.build_library(extract_dir=extract, library_dir=Path(tmp) / "library",
                              raw_dir=raw_dir, client=client)
        seconds = round(time.perf_counter() - t, 1)
    total = {k: sum(h[k] for h in client.by_host.values()) for k in ("network", "failed", "cached")}
    return {"by_host": client.by_host, **total, "seconds_without_network": seconds,
            "seconds_at_8_per_second": round(total["network"] / 8, 1)}


# -- the SEC contact ---------------------------------------------------------
def contact_parts(user_agent: str | None) -> list[str]:
    """The contact and its e-mail address, both to be looked for."""
    if not user_agent:
        return []
    return [user_agent] + [w.strip("<>()") for w in user_agent.split() if "@" in w]


def files_with_contact(folder: Path, parts: list[str]) -> tuple[int, list[str]]:
    """How many log files were read, and which of them hold the contact."""
    logs = sorted(p for p in folder.rglob("*.log") if p.is_file())
    held = [str(p.relative_to(folder)) for p in logs
            if any(s.encode() in p.read_bytes() for s in parts)]
    return len(logs), held


def main(argv: list[str] | None = None) -> None:
    from equity_desk import config, runinfo
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", type=Path, required=True, help="AIRFLOW_HOME of the run")
    ap.add_argument("--data", type=Path, required=True, help="EQUITY_DESK_DATA of the run")
    ap.add_argument("--baseline", type=Path, default=config.ROOT / "data",
                    help="data directory the run started from (default: data/)")
    ap.add_argument("--replay", action="store_true",
                    help="also count the weekly fetch's requests from the stored responses in "
                         "the baseline's raw folder, no network")
    ap.add_argument("--out", type=Path, default=config.ROOT / "results" / "airflow_run.json")
    args = ap.parse_args(argv)

    parts = contact_parts(os.environ.get("SEC_USER_AGENT"))
    if not parts:
        raise SystemExit("set SEC_USER_AGENT as it was for the run: its value is looked for in the logs")
    runs = {d: read_run(args.home / "airflow.db", d) for d in DAGS}
    missing = [d for d, r in runs.items() if r is None]
    if missing:
        raise SystemExit(f"no scheduled run of {', '.join(missing)} in {args.home}")
    logs, held = files_with_contact(args.home, parts)
    if held:
        raise SystemExit("the SEC contact is in these logs: " + ", ".join(held))
    out = {
        "run": runinfo.record("python scripts/airflow_run.py"),
        "runs": runs,
        "rows_before": baseline_rows(args.baseline / "extract", args.baseline / "library"),
        "changes": compare(args.baseline / "extract", args.data / "extract"),
        "sec_contact": {"log_files_checked": logs, "log_files_with_it": 0},
    }
    if args.replay:
        out["weekly_fetch_replay"] = replay_weekly(args.baseline / "raw")
    text = json.dumps(out, indent=1) + "\n"
    if any(p in text for p in parts):
        raise SystemExit("the SEC contact is in the result; nothing written")
    args.out.write_text(text)
    for d, r in runs.items():
        q = r["requests"] or {}
        print(f"{d}: {r['run_type']} for {r['logical_date']}, {r['state']}, {r['wall_seconds']} s; "
              f"{q.get('network')} requests, {q.get('cached')} from the cache"
              + (f"; {r['error']}" if r["error"] else ""))


if __name__ == "__main__":
    main()
