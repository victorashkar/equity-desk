"""Airflow DAGs that refresh the equity-desk warehouse on a schedule.

Two DAGs, built by the same function, run the steps in equity_desk/pipeline.py,
the functions `python -m equity_desk.refresh` also calls:

  equity_desk_fundamentals  weekly, Sunday 06:00 UTC
      fetch (SEC company facts, submissions, latest 10-K and 10-Q text, CFTC futures positions)
      >> validate >> load >> compute >> schema_tests >> index >> freshness_report
  equity_desk_market        daily, 23:00 UTC (after the US close)
      fetch (Treasury yield curves and exchange rates, stock, ETF and crypto prices)
      >> validate >> load >> compute >> schema_tests >> freshness_report

schema_tests runs dbt's schema tests on the marts compute built and fails
the run on a failed test; without the dbt extra installed it logs that it
was skipped.

The market DAG has no index task: prices do not change the filing passages.

Each run can be given two parameters (Trigger DAG w/ config, or
`airflow dags test <dag> <date> -c '{"offline": true}'`):
  offline   skip the download and run the rest on the extract as it is
            (the CI dry run). Defaults to true when EQUITY_DESK_OFFLINE=1.
  db_path   warehouse file to write; empty means data/equity_desk.duckdb.

Data age is measured against today (UTC) after a download, and against the
run's logical date in an offline run, so a dry run for 2026-12-22 on the
extract retrieved that day reports every table 0 days old, whenever it runs.
The Treasury curves fetched run from 2017 to the year of the logical date;
validate lists a year in that range with no curve file (an offline run for
2027-01-04 on this extract lists 2027) without failing the run.

Setup and a local standalone run are explained in docs/AIRFLOW.md.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

OFFLINE_DEFAULT = os.environ.get("EQUITY_DESK_OFFLINE", "") == "1"


def _db_path(params) -> str:
    from equity_desk import config
    return params.get("db_path") or str(config.DB_PATH)


def _as_of(offline: bool) -> str:
    """The date data age is measured against. A run that downloads measures
    against today (UTC): a weekly run that starts late has still just fetched.
    An offline run replays the extract as of the run's logical date (or the
    time it was triggered, when it has none), so a dry run is repeatable."""
    if not offline:
        return datetime.now(timezone.utc).date().isoformat()
    return _run_date()


def _run_date() -> str:
    """The run's logical date (or the time it was triggered, when it has
    none): the Treasury curves fetched and expected run from 2017 to its
    year, so the first run of January fetches the new year's curve."""
    ctx = get_current_context()
    when = ctx.get("logical_date") or ctx["dag_run"].run_after
    return when.astimezone(timezone.utc).date().isoformat()


def make_dag(dag_id: str, scope: str, schedule: str, with_index: bool, description: str):
    @dag(
        dag_id=dag_id,
        description=description,
        schedule=schedule,
        start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
        catchup=False,
        # One run at a time per DAG; the two DAGs share the warehouse file and
        # pipeline.py takes a file lock around every write to it.
        max_active_runs=1,
        default_args={"owner": "equity-desk", "retries": 0,
                      "execution_timeout": timedelta(hours=1)},
        params={
            "offline": Param(OFFLINE_DEFAULT, type="boolean",
                             description="Skip the download and use the extract as it is"),
            "db_path": Param("", type="string",
                             description="Warehouse file; empty for data/equity_desk.duckdb"),
        },
        tags=["equity-desk", scope],
        doc_md=__doc__,
    )
    def pipeline_dag():
        # Network calls fail now and then; the other steps work on local files
        # and fail for a reason a retry would not fix.
        @task(retries=2, retry_delay=timedelta(minutes=15))
        def fetch(params=None) -> dict:
            from equity_desk import pipeline
            return pipeline.fetch(scope, refresh=True, offline=bool(params["offline"]),
                                  as_of=_run_date())

        @task
        def validate() -> dict:
            from equity_desk import pipeline
            out = pipeline.validate(as_of=_run_date())
            print(pipeline.format_validation(out))
            return out

        @task
        def load(params=None) -> dict:
            from equity_desk import pipeline
            return pipeline.load(_db_path(params))

        @task
        def compute(params=None) -> dict:
            from equity_desk import pipeline
            return pipeline.compute(_db_path(params), _as_of(bool(params["offline"])))

        @task
        def schema_tests(params=None) -> dict:
            # dbt test on the marts compute just wrote; a failed test fails the
            # run here, before the index and the freshness report.
            from pathlib import Path

            from equity_desk import pipeline
            db = _db_path(params)
            out = pipeline.schema_tests(db, _as_of(bool(params["offline"])),
                                        Path(db).resolve().parent / "dbt_target")
            print(pipeline.format_schema_tests(out))
            return out

        @task
        def index(params=None) -> dict:
            from equity_desk import pipeline
            return pipeline.index(_db_path(params))

        @task
        def freshness_report(params=None) -> dict:
            from pathlib import Path

            from equity_desk import pipeline
            db = _db_path(params)
            report = pipeline.freshness_report(db, Path(db).with_name("freshness_report.json"))
            print(pipeline.format_report(report))
            if report["stale"]:
                print("stale:", ", ".join(report["stale"]))
            return report

        steps = [fetch(), validate(), load(), compute(), schema_tests()]
        if with_index:
            steps.append(index())
        steps.append(freshness_report())
        for upstream, downstream in zip(steps, steps[1:]):
            upstream >> downstream

    return pipeline_dag()


fundamentals = make_dag(
    "equity_desk_fundamentals", "fundamentals", "0 6 * * 0", with_index=True,
    description="Weekly: SEC facts, submissions, filing text and CFTC positions, then rebuild and re-index")
market = make_dag(
    "equity_desk_market", "market", "0 23 * * *", with_index=False,
    description="Daily: Treasury yields and exchange rates, stock, ETF and crypto prices, then rebuild")
