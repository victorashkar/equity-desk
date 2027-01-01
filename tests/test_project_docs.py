"""The README's CI badge, the changelog's structure and the README's closing sections."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_badge_points_to_the_ci_workflow_that_runs_on_push_and_pull_request():
    url = "https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml"
    assert f"[![CI]({url}/badge.svg)]({url})" in README.split("\n## ")[0]
    on = CI[CI.index("\non:"):CI.index("\njobs:")]
    assert "push" in on and "pull_request" in on


def test_changelog_has_unreleased_then_dated_versions_in_order():
    headings = re.findall(r"^## \[([^\]]+)\](?: - (\d{4}-\d{2}-\d{2}))?$", CHANGELOG, re.M)
    assert headings[0] == ("Unreleased", "")
    versions = headings[1:]
    assert versions and all(date for _, date in versions)
    # newest first
    keys = [tuple(int(x) for x in v.split(".")) for v, _ in versions]
    assert keys == sorted(keys, reverse=True)
    # the latest released version is the one in pyproject.toml
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert versions[0][0] == project["version"]
    for name, _ in headings:
        assert re.search(rf"^\[{re.escape(name)}\]: https://", CHANGELOG, re.M), name


def section(version: str) -> str:
    start = CHANGELOG.index(f"## [{version}]")
    return CHANGELOG[start:CHANGELOG.index("\n## [", start + 1)]


def test_version_is_one_and_the_same_everywhere():
    from equity_desk import __version__
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert __version__ == project["version"] == "1.0.0"
    assert re.search(r"^## \[1\.0\.0\] - 2026-12-23$", CHANGELOG, re.M)
    assert "[1.0.0]: https://github.com/victorashkar/equity-desk/compare/4006e28...v1.0.0" in CHANGELOG
    assert "[Unreleased]: https://github.com/victorashkar/equity-desk/compare/v1.0.0...HEAD" in CHANGELOG


def test_every_pull_request_since_the_foundation_is_listed_once():
    # 1.0.0 holds every pull request merged after the 0.1.0 foundation; any
    # merged since then sit under Unreleased
    def cited(version):
        return [int(n) for n in re.findall(r"\(\[#(\d+)\]\)", section(version))]

    # 1.0.0 is pull requests #22 to #42, the release itself, with no gap
    assert cited("1.0.0") == list(range(22, 43))
    # GitHub numbers issues and pull requests from one counter, so the
    # pull requests merged after the release need not be consecutive
    # (#43 to #48 are issues); they are listed once each, oldest first
    unreleased = cited("Unreleased")
    assert unreleased == sorted(set(unreleased))
    assert all(n > 42 for n in unreleased)
    # every cited number has its link at the foot of the changelog
    for n in cited("1.0.0") + unreleased:
        assert re.search(rf"^\[#{n}\]: https://github\.com/victorashkar/equity-desk/pull/{n}$", CHANGELOG, re.M), n


def test_closing_sections_exist_in_order():
    i, j = README.index("\n## What I learned\n"), README.index("\n## Next steps\n")
    assert README.index("\n## Limitations\n") < i < j
    learned = README[i:j]
    for topic in ("XBRL tags", "first filing", "missing"):
        assert topic in learned
    assert re.search(r"^1\. ", README[j:], re.M)


def test_readme_summary_names_the_dbt_marts_and_their_tests():
    """The summary above the first heading says where the ratios are computed:
    the dbt project, its marts (each a model file that exists), the number
    of schema tests (counted from the model YAML) and the pipeline step and CI
    step that run them."""
    yaml = pytest.importorskip("yaml")   # comes with dbt-core (the dbt extra)

    summary = README.split("\n## ")[0]
    dbt_dir = ROOT / "src" / "equity_desk" / "dbt"
    assert "dbt-duckdb models in [src/equity_desk/dbt](src/equity_desk/dbt)" in summary
    marts = ("fundamentals_wide", "ratios", "valuation_snapshot", "freshness", "revisions",
             "fundamentals_quarterly", "ttm", "ratios_ttm", "ttm_growth", "ratio_percentiles",
             "multiples_history", "fundamentals_calendar", "ratios_calendar", "ratios_dupont",
             "quality_scores", "working_capital", "capital_allocation", "credit_metrics",
             "economic_profit", "total_return_index", "screen_ranks", "screen_holdings",
             "screen_months", "segment_revenue", "segment_profit",
             "fiscal_year_rates", "currency_effects", "warranted_sample",
             "warranted_fits", "warranted_multiples", "macro_monthly", "macro_fx_check",
             "fund_report_checks", "fund_weights", "fund_month_companies", "fund_months", "fund_overlap")
    for mart in marts:
        assert f"`{mart}`" in summary
        assert (dbt_dir / "models" / "marts" / f"{mart}.sql").exists()
    assert len(list((dbt_dir / "models" / "marts").glob("*.sql"))) == len(marts)
    assert len(list((dbt_dir / "models" / "staging").glob("stg_*.sql"))) == 15
    assert "fifteen staging views and thirty-seven marts" in " ".join(summary.split())

    def count(node: dict) -> int:
        n = len(node.get("data_tests", []))
        return n + sum(len(c.get("data_tests", [])) for c in node.get("columns", []))

    tests = 0
    for yml in (dbt_dir / "models").rglob("*.yml"):
        doc = yaml.safe_load(yml.read_text())
        for model in doc.get("models", []):
            tests += count(model)
        for source in doc.get("sources", []):
            tests += sum(count(t) for t in source.get("tables", []))
    assert tests == 571
    assert f"checked by {tests} dbt schema tests" in summary.replace("\n", " ")
    assert "`schema_tests` step" in summary
    assert "dbt build --project-dir src/equity_desk/dbt" in CI
