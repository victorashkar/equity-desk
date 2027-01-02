"""Run the dbt models, with or without dbt.

The staging and mart SQL lives once, as dbt models under src/equity_desk/dbt.
Two ways execute it:

* ``run_models(con)`` (used by warehouse.build): reads each model file, resolves
  the three dbt expressions the models use, ``{{ ref('m') }}``,
  ``{{ source('s', 't') }}`` and ``{{ var('v') }}``, and creates the views and
  tables in dependency order. Any other template syntax is refused, so a model
  that only dbt could run fails here instead of silently differing.
* ``dbt_build(db_path)``: runs ``dbt build`` (models plus schema tests) on a
  warehouse file the Python build has written. Needs the ``dbt`` extra.
* ``dbt_build(db_path, command="test")``: runs only the schema tests on the
  tables already in the file; the refresh and the Airflow DAGs do this right
  after the compute step (pipeline.schema_tests), and
  ``summarise_run_results`` reads dbt's run_results.json into counts.

Run:  python -m equity_desk.transform [--db data/equity_desk.duckdb]
      builds the warehouse from the extract, then runs ``dbt build`` on it;
      exits non-zero if any model or test fails.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DBT_DIR = Path(__file__).resolve().parent / "dbt"
MODELS_DIR = DBT_DIR / "models"

# Folder under models/ -> (schema, materialisation); mirrors dbt_project.yml.
LAYERS = {"staging": ("staging", "view"), "marts": ("mart", "table")}

# Where each dbt source lives; mirrors models/sources.yml.
SOURCE_SCHEMAS = {"raw": "raw", "normalised": "staging"}

_EXPR = re.compile(r"\{\{\s*(ref|source|var)\(\s*([^)]*?)\s*\)\s*\}\}")
_ARG = re.compile(r"""^'([^']*)'$|^"([^"]*)"$""")


@dataclass
class Model:
    name: str
    schema: str
    materialized: str
    sql: str
    refs: list[str] = field(default_factory=list)


def _args(raw: str) -> list[str]:
    out = []
    for part in raw.split(","):
        m = _ARG.match(part.strip())
        if not m:
            raise ValueError(f"model arguments must be quoted strings, got {raw!r}")
        out.append(m.group(1) if m.group(1) is not None else m.group(2))
    return out


def load_models(models_dir: Path = MODELS_DIR) -> dict[str, Model]:
    models = {}
    for layer, (schema, materialized) in LAYERS.items():
        for path in sorted((models_dir / layer).glob("*.sql")):
            sql = path.read_text()
            refs = [_args(a)[0] for kind, a in _EXPR.findall(sql) if kind == "ref"]
            models[path.stem] = Model(path.stem, schema, materialized, sql, refs)
    return models


def render(model: Model, models: dict[str, Model], variables: dict[str, str]) -> str:
    """Replace ref/source/var with plain DuckDB names and values."""
    def sub(m: re.Match) -> str:
        kind, args = m.group(1), _args(m.group(2))
        if kind == "ref":
            target = models[args[0]]
            return f"{target.schema}.{target.name}"
        if kind == "source":
            return f"{SOURCE_SCHEMAS[args[0]]}.{args[1]}"
        return variables[args[0]]

    sql = _EXPR.sub(sub, model.sql)
    if "{{" in sql or "{%" in sql:
        raise ValueError(f"model {model.name} uses template syntax only dbt can run")
    return sql


def build_order(models: dict[str, Model]) -> list[str]:
    """Models sorted so every model comes after the models it refs."""
    order, state = [], {}

    def visit(name: str) -> None:
        if state.get(name) == "done":
            return
        if state.get(name) == "visiting":
            raise ValueError(f"cycle through model {name}")
        state[name] = "visiting"
        for dep in models[name].refs:
            visit(dep)
        state[name] = "done"
        order.append(name)

    for name in sorted(models):
        visit(name)
    return order


def _two_variable_fits(con) -> None:
    from .multiples import write_two_variable_fits
    write_two_variable_fits(con)


# Python that runs just before a model, once the models it refs exist: the
# numpy least squares between warranted_sample and warranted_fits. dbt reads
# the table it writes as a source (models/sources.yml).
BEFORE_MODEL = {"warranted_fits": _two_variable_fits}


def run_models(con, as_of: date) -> list[str]:
    """Create every staging view and mart table on an open DuckDB connection."""
    models = load_models()
    variables = {"as_of": f"DATE '{as_of.isoformat()}'"}
    order = build_order(models)
    for name in order:
        m = models[name]
        if name in BEFORE_MODEL:
            BEFORE_MODEL[name](con)
        kind = "VIEW" if m.materialized == "view" else "TABLE"
        con.execute(f"CREATE OR REPLACE {kind} {m.schema}.{m.name} AS\n"
                    f"{render(m, models, variables)}")
    return order


def dbt_executable() -> str | None:
    """Path of the dbt command (the ``dbt`` extra), or None when it is not installed."""
    exe = shutil.which("dbt")
    if exe:
        return exe
    beside = Path(sys.executable).with_name("dbt")
    return str(beside) if beside.exists() else None


def dbt_build(db_path: Path | str, as_of: date | None = None,
              target_dir: Path | None = None,
              command: str = "build") -> subprocess.CompletedProcess:
    """Run ``dbt build`` (models, then their tests) against a warehouse file,
    or ``dbt test`` (tests only, on the tables already there) with command="test"."""
    if command not in ("build", "test"):
        raise ValueError(f"command must be 'build' or 'test', got {command!r}")
    exe = dbt_executable() or str(Path(sys.executable).with_name("dbt"))
    cmd = [exe, command, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    if as_of is not None:
        cmd += ["--vars", f"{{as_of: \"DATE '{as_of.isoformat()}'\"}}"]
    if target_dir is not None:
        cmd += ["--target-path", str(target_dir / "target"), "--log-path", str(target_dir / "logs")]
    env = {**os.environ, "EQUITY_DESK_DB": str(Path(db_path).resolve()),
           "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def summarise_run_results(path: Path | str) -> dict:
    """Count dbt's results by status from a run_results.json: how many schema
    tests ran, passed, warned, failed or errored, with the names of the ones
    that did not pass (a warn-only test is listed but does not stop a run)."""
    results = json.loads(Path(path).read_text())["results"]
    tests = [r for r in results if r["unique_id"].startswith("test.")]
    counts = {status: sum(r["status"] == status for r in tests)
              for status in ("pass", "warn", "fail", "error")}

    def name(r: dict) -> str:
        return r["unique_id"].split(".")[2]

    return {"tests": len(tests), **counts,
            "failed": sorted(name(r) for r in tests if r["status"] in ("fail", "error")),
            "warned": sorted(f"{name(r)} ({r.get('failures') or 0} rows)"
                             for r in tests if r["status"] == "warn")}


def main(argv: list[str] | None = None) -> int:
    from . import config
    from .warehouse import build

    ap = argparse.ArgumentParser(description="Build the warehouse, then run dbt build on it")
    ap.add_argument("--db", type=Path, default=config.DB_PATH)
    ap.add_argument("--as-of", type=date.fromisoformat, default=None,
                    help="date to measure table age against (default: today)")
    args = ap.parse_args(argv)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    build(args.db, today=args.as_of, crypto_dir=config.CRYPTO_DIR).close()
    result = dbt_build(args.db, as_of=args.as_of)
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
