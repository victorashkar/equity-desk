"""Import the Airflow DAGs and dry-run them on the committed extract.

Runs only where Apache Airflow is installed (the airflow job in CI, or a local
.venv-airflow, see docs/AIRFLOW.md); elsewhere it is skipped. The dry run
needs an initialised Airflow metadata database (`airflow db migrate`).
"""

import os
import socket
from datetime import datetime, timezone
from pathlib import Path

import pytest

DAGS_DIR = Path(__file__).resolve().parents[1] / "dags"

# `dag.test()` writes the DAG to the metadata database by parsing Airflow's
# configured DAGs folder, not the bag below. Unless that folder is this repo's
# dags/ (the default is $AIRFLOW_HOME/dags), a fresh database never gets the
# DAG and the run fails with "the dag is not serialized". Airflow reads its
# configuration on first import, so set it before that.
os.environ["AIRFLOW__CORE__DAGS_FOLDER"] = str(DAGS_DIR)
os.environ.setdefault("AIRFLOW__CORE__LOAD_EXAMPLES", "False")

pytest.importorskip("airflow")

from airflow.dag_processing.dagbag import DagBag  # noqa: E402


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS_DIR))


def test_dag_file_imports_without_errors(bag):
    assert bag.import_errors == {}
    assert set(bag.dag_ids) == {"equity_desk_fundamentals", "equity_desk_market"}


def _order(dag) -> list[str]:
    """Task ids from the first task, following the single downstream link."""
    roots = [t for t in dag.tasks if not t.upstream_task_ids]
    assert len(roots) == 1
    order, task = [], roots[0]
    while True:
        order.append(task.task_id)
        if not task.downstream_task_ids:
            return order
        (nxt,) = task.downstream_task_ids
        task = dag.get_task(nxt)


def test_task_order_and_schedules(bag):
    fund = bag.get_dag("equity_desk_fundamentals")
    market = bag.get_dag("equity_desk_market")
    assert _order(fund) == ["fetch", "validate", "load", "compute", "schema_tests", "index",
                            "freshness_report"]
    assert _order(market) == ["fetch", "validate", "load", "compute", "schema_tests",
                              "freshness_report"]
    assert fund.timetable.expression == "0 6 * * 0"     # Sundays 06:00
    assert market.timetable.expression == "0 23 * * *"  # every day 23:00
    assert str(fund.timetable.timezone) == str(market.timetable.timezone) == "UTC"
    for dag in (fund, market):
        assert dag.catchup is False and dag.max_active_runs == 1
        assert dag.get_task("fetch").retries == 2
        assert dag.get_task("validate").retries == 0


def test_dag_tasks_call_the_refresh_functions():
    """The DAG and `python -m equity_desk.refresh` share pipeline.py."""
    src = (DAGS_DIR / "equity_desk_dag.py").read_text()
    refresh_src = (Path(__file__).resolve().parents[1] / "src/equity_desk/refresh.py").read_text()
    for step in ("fetch", "validate", "load", "compute", "schema_tests", "index",
                 "freshness_report"):
        assert f"pipeline.{step}(" in src
        assert f"pipeline.{step}(" in refresh_src


@pytest.mark.parametrize("dag_id", ["equity_desk_market", "equity_desk_fundamentals"])
def test_offline_dry_run_on_the_extract(bag, dag_id, tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the dry run must not open a network socket")

    db = tmp_path / "wh.duckdb"
    dag = bag.get_dag(dag_id)
    # Airflow's in-process test run talks to its own API over a local
    # transport, not a socket; the pipeline must not open one either.
    monkeypatch.setattr(socket, "create_connection", refuse)
    run = dag.test(logical_date=datetime(2026, 12, 22, tzinfo=timezone.utc),
                   run_conf={"offline": True, "db_path": str(db)})
    assert run.state == "success"
    states = {ti.task_id: ti.state for ti in run.get_task_instances()}
    assert set(states.values()) == {"success"}, states
    assert db.exists()
    report = (tmp_path / "freshness_report.json").read_text()
    assert '"stale": []' in report


def test_offline_run_without_a_logical_date(bag, tmp_path):
    """A run triggered from the UI or `airflow dags trigger` has no logical
    date; data age is then measured against the time it was triggered."""
    import json

    db = tmp_path / "wh.duckdb"
    run = bag.get_dag("equity_desk_market").test(
        run_after=datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc), logical_date=None,
        run_conf={"offline": True, "db_path": str(db)})
    assert run.state == "success"
    report = json.loads((tmp_path / "freshness_report.json").read_text())
    assert {t["age_days"] for t in report["tables"]} == {0}


def test_offline_run_on_2027_01_04_lists_the_missing_2027_curve(bag, tmp_path):
    """The Treasury years run to the year of the logical date: an offline
    market run for 2027-01-04 on the extract fetched in December 2026 has no
    2027 curve, which validate reports while the run still succeeds."""
    from airflow.models.xcom import XComModel
    from airflow.utils.session import create_session

    db = tmp_path / "wh.duckdb"
    run = bag.get_dag("equity_desk_market").test(
        logical_date=datetime(2027, 1, 4, 23, 0, tzinfo=timezone.utc),
        run_conf={"offline": True, "db_path": str(db)})
    assert run.state == "success"
    with create_session() as session:
        got = session.scalars(XComModel.get_many(
            run_id=run.run_id, dag_ids="equity_desk_market", task_ids="validate",
            key="return_value")).first()
        out = XComModel.deserialize_value(got)
    assert out["treasury_files"] == 10 and out["treasury_missing_years"] == [2027]


def test_the_columns_the_run_script_reads_exist_in_this_airflow():
    """scripts/airflow_run.py reads the metadata database with plain SQL and
    tests/test_airflow_run.py builds one by hand; an Airflow upgrade that
    renames a column fails here."""
    from airflow.utils.session import create_session
    from sqlalchemy import inspect

    wanted = {
        "dag_run": {"dag_id", "run_id", "logical_date", "run_type", "triggered_by", "state",
                    "start_date", "end_date"},
        "task_instance": {"id", "dag_id", "run_id", "task_id", "try_number", "state",
                          "start_date", "end_date", "working_set"},
        "xcom_v2": {"task_instance_id", "key", "value"},
    }
    with create_session() as session:
        db = inspect(session.get_bind())
        for table, columns in wanted.items():
            assert columns <= {c["name"] for c in db.get_columns(table)}, table
