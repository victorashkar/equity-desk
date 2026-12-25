"""The dbt models: the plain-Python runner, and `dbt build` on the real extract.

The dbt tests are skipped when dbt-duckdb is not installed (pip install -e ".[dbt]");
CI installs it, so they always run there.
"""

import shutil
import sys
from pathlib import Path

import duckdb
import pytest

from equity_desk import config
from equity_desk.bench import reconcile
from equity_desk.transform import (MODELS_DIR, Model, build_order, dbt_build, load_models,
                                   render)
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

MARTS = ["fundamentals_wide", "ratios", "valuation_snapshot", "freshness", "revisions",
         "fundamentals_quarterly", "ttm", "ratios_ttm", "ttm_growth", "ratio_percentiles",
         "multiples_history"]

HAS_DBT = bool(shutil.which("dbt") or Path(sys.executable).with_name("dbt").exists())
needs_dbt = pytest.mark.skipif(not HAS_DBT, reason="dbt-duckdb not installed")


def test_render_resolves_ref_source_and_var():
    models = {"stg_a": Model("stg_a", "staging", "view", "select 1"),
              "m": Model("m", "mart", "table",
                         "select * from {{ ref('stg_a') }} join {{ source(\"raw\", \"prices\") }} "
                         "join {{source('normalised','fundamentals')}} where d = {{ var('as_of') }}")}
    sql = render(models["m"], models, {"as_of": "DATE '2026-12-22'"})
    assert sql == ("select * from staging.stg_a join raw.prices join staging.fundamentals "
                   "where d = DATE '2026-12-22'")


def test_render_refuses_jinja_only_dbt_understands():
    m = Model("m", "mart", "table", "select {% if true %}1{% endif %}")
    with pytest.raises(ValueError, match="only dbt"):
        render(m, {"m": m}, {})


def test_build_order_puts_dependencies_first_and_finds_cycles():
    models = load_models()
    order = build_order(models)
    assert set(order) == {"stg_companies", "stg_fundamentals", "stg_prices",
                          "stg_shares_outstanding", "stg_quarterly_fundamentals",
                          "stg_average_balances", "stg_printed_loans", "stg_figure_vintages",
                          "stg_cover_shares", *MARTS}
    for name in order:
        for dep in models[name].refs:
            assert order.index(dep) < order.index(name), (dep, name)
    loop = {"a": Model("a", "mart", "table", "", ["b"]), "b": Model("b", "mart", "table", "", ["a"])}
    with pytest.raises(ValueError, match="cycle"):
        build_order(loop)


def test_every_model_has_a_schema_file_entry():
    yml = "".join(p.read_text() for p in MODELS_DIR.rglob("*.yml"))
    for name in load_models():
        assert f"- name: {name}\n" in yml, name


def _marts(path: Path) -> dict[str, list]:
    con = duckdb.connect(str(path))
    out = {t: con.execute(f"SELECT * FROM mart.{t} ORDER BY ALL").fetchall() for t in MARTS}
    con.close()
    return out


@needs_dbt
def test_dbt_build_passes_and_matches_the_python_build(tmp_path):
    db = tmp_path / "wh.duckdb"
    build(db, config.EXTRACT_DIR, today=FIXED_TODAY).close()
    python_marts = _marts(db)

    result = dbt_build(db, as_of=FIXED_TODAY, target_dir=tmp_path)
    assert result.returncode == 0, result.stdout[-3000:]
    assert "ERROR=0" in result.stdout
    # The only finding is the warn-only review list: one net margin above 1
    # (CME 2017, a tax benefit).
    assert "WARN=1" in result.stdout and "WARN 1 net_margin_above_1_for_review" in result.stdout

    assert _marts(db) == python_marts      # dbt rebuilt the marts: identical rows
    con = duckdb.connect(str(db), read_only=True)
    rec = reconcile(con, config.EXTRACT_DIR)
    con.close()
    # 16 ratios for each of 999 company-years
    assert rec["match_rate"] == 1.0 and rec["checked"] == 15_984


@needs_dbt
def test_dbt_build_fails_on_an_impossible_gross_margin(tmp_path):
    # Simulate a unit error: Apple's FY2024 gross profit (180,683 $m) stored in
    # thousands of dollars too many, so gross profit 180.683 trillion against
    # revenue of 391.035 billion: a gross margin of 462, above the bound of 1.
    db = tmp_path / "wh.duckdb"
    con = build(db, config.EXTRACT_DIR, today=FIXED_TODAY)
    before = con.execute("SELECT value FROM staging.fundamentals WHERE ticker='AAPL' "
                         "AND fiscal_year=2024 AND concept='gross_profit'").fetchone()[0]
    assert before == 180_683_000_000
    con.execute("UPDATE staging.fundamentals SET value = value * 1000 WHERE ticker='AAPL' "
                "AND fiscal_year=2024 AND concept='gross_profit'")
    con.close()

    result = dbt_build(db, as_of=FIXED_TODAY, target_dir=tmp_path)
    assert result.returncode != 0
    assert "FAIL 1 gross_margin_between_minus_1_and_1" in result.stdout
