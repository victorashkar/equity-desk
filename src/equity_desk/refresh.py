"""One-command refresh: fetch the public data, then rebuild the warehouse.

  python -m equity_desk.refresh            # fetch (using the raw cache) and build
  python -m equity_desk.refresh --offline  # dry run: build from the committed extract, no network
  python -m equity_desk.refresh --scope market --force   # what the daily DAG does

It runs the steps in pipeline.py in order: fetch, validate, load, compute,
the dbt schema tests (when the dbt extra is installed), index and the
freshness report. The Airflow DAGs in dags/equity_desk_dag.py
run the same functions as separate tasks on a schedule.
"""

from __future__ import annotations

import argparse

from . import config, pipeline


def refresh(offline: bool = False, force: bool = False, db_path=None, scope: str = "all",
            as_of: str | None = None, report_path=None) -> dict:
    db_path = db_path or config.DB_PATH
    timings, steps = {}, {}
    if not offline:
        steps["fetch"] = pipeline.fetch(scope, refresh=force)
        timings["fetch_s"] = steps["fetch"]["seconds"]
    steps["validate"] = pipeline.validate()
    steps["load"] = pipeline.load(db_path)
    steps["compute"] = pipeline.compute(db_path, as_of)
    timings["build_s"] = round(steps["load"]["seconds"] + steps["compute"]["seconds"], 2)
    steps["schema_tests"] = pipeline.schema_tests(db_path, as_of)
    if steps["schema_tests"]["ran"]:
        timings["schema_tests_s"] = steps["schema_tests"]["seconds"]
    steps["index"] = pipeline.index(db_path)
    timings["index_s"] = steps["index"]["seconds"]
    report = pipeline.freshness_report(db_path, report_path)
    fresh = [(t["table"], t["rows"], t["age_days"]) for t in report["tables"]]
    return {"timings": timings, "freshness": fresh, "report": report, "steps": steps}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Fetch public data and rebuild the warehouse")
    ap.add_argument("--offline", action="store_true", help="skip the download step")
    ap.add_argument("--force", action="store_true", help="ignore the raw download cache")
    ap.add_argument("--scope", choices=pipeline.SCOPES, default="all",
                    help="what to download: fundamentals (weekly), market (daily) or all")
    ap.add_argument("--as-of", help="date to measure data age against (YYYY-MM-DD, default today)")
    args = ap.parse_args(argv)
    out = refresh(offline=args.offline, force=args.force, scope=args.scope, as_of=args.as_of)
    v = out["steps"]["validate"]
    print(f"validate: {v['manifest_files']} files, {v['companies']} companies, "
          f"{v['price_rows']:,} price rows; price warnings {v['price_warnings'] or 'none'}")
    print(pipeline.format_schema_tests(out["steps"]["schema_tests"]))
    ix = out["steps"]["index"]
    print(f"index: {ix['passages']:,} passages, {ix['vocabulary']:,} terms"
          + (f", right passage in the top 5 for {ix['retrieval']['hit_at_5']:.0%} of "
             f"{ix['retrieval']['queries']} labelled queries" if "retrieval" in ix else ""))
    print(pipeline.format_report(out["report"]))
    print("timings:", out["timings"])


if __name__ == "__main__":
    main()
