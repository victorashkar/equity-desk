"""The dbt models: the plain-Python runner, and `dbt build` on the real extract.

The dbt tests are skipped when dbt-duckdb is not installed (pip install -e ".[dbt]");
CI installs it, so they always run there.
"""

import re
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
         "multiples_history", "fundamentals_calendar", "ratios_calendar",
         "ratios_dupont", "quality_scores", "working_capital", "capital_allocation",
         "credit_metrics", "economic_profit", "total_return_index", "screen_ranks",
         "screen_holdings", "screen_months", "segment_revenue",
         "segment_profit", "fiscal_year_rates", "currency_effects",
         "warranted_sample", "warranted_fits", "warranted_multiples",
         "macro_monthly", "macro_fx_check",
         "fund_report_checks", "fund_weights", "fund_month_companies", "fund_months", "fund_overlap"]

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
                          "stg_cover_shares", "stg_dividends", "stg_segment_revenue",
                          "stg_exchange_rates", "stg_macro_observations", "stg_macro_values",
                          "stg_fund_holdings", *MARTS}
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
    # The only findings are the two warn-only review lists: one net margin
    # above 1 (CME 2017, a tax benefit) and one negative buyback line (GE 2016,
    # as filed).
    assert "WARN=2" in result.stdout and "WARN 1 net_margin_above_1_for_review" in result.stdout
    assert "WARN 1 buybacks_negative_for_review" in result.stdout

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


@needs_dbt
def test_dbt_calendar_tests_catch_the_46_day_rule_both_ways_and_a_broken_window(tmp_path):
    # Four tampered calendar rows, each caught by its own schema test:
    #  * Coca-Cola's calendar 2025 moved to close on 31 March 2026 (90 days
    #    after 31 December): the rule one way, a closing quarter beyond 46 days;
    #  * Apple's calendar 2024 deleted: the rule the other way, a quarter
    #    within 46 days of 31 December (28 December 2024) closing no year;
    #  * Microsoft's calendar 2025 starting a week late: the window no longer
    #    starts the day after the quarter four back ends;
    #  * Walmart's calendar 2025 marked contiguous with a refusal reason.
    db = tmp_path / "wh.duckdb"
    con = build(db, config.EXTRACT_DIR, today=FIXED_TODAY)
    con.execute("UPDATE mart.fundamentals_calendar SET period_end = DATE '2026-03-31', "
                "days_from_year_end = 90 WHERE ticker='KO' AND calendar_year=2025")
    con.execute("DELETE FROM mart.ratios_calendar WHERE ticker='AAPL' AND calendar_year=2024")
    con.execute("DELETE FROM mart.fundamentals_calendar WHERE ticker='AAPL' AND calendar_year=2024")
    con.execute("UPDATE mart.fundamentals_calendar SET window_start = window_start + 7 "
                "WHERE ticker='MSFT' AND calendar_year=2025")
    con.execute("UPDATE mart.fundamentals_calendar SET refusal_reason = 'a fiscal quarter is missing' "
                "WHERE ticker='WMT' AND calendar_year=2025")
    con.close()

    result = dbt_build(db, as_of=FIXED_TODAY, target_dir=tmp_path, command="test")
    assert result.returncode != 0
    failed = dict((name, int(n)) for n, name in re.findall(r"FAIL (\d+) (\w+)", result.stdout))
    assert failed["calendar_year_closes_within_46_days_of_31_december"] == 1        # KO
    # Apple's 28 December 2024 quarter, and Coca-Cola's 31 December 2025
    # quarter, which its moved row no longer closes on.
    assert failed["every_quarter_within_46_days_of_31_december_has_a_calendar_year"] == 2
    assert failed["calendar_window_starts_the_day_after_the_quarter_four_back_ends"] == 1
    assert failed["calendar_contiguous_means_four_joined_quarters"] == 1
