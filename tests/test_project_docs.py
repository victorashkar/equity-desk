"""The README's CI badge, the changelog's structure and the README's closing sections."""

import re
import tomllib
from pathlib import Path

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
    since = section("Unreleased") + section("1.0.0")
    cited = [int(n) for n in re.findall(r"\(\[#(\d+)\]\)", since)]
    assert len(cited) == len(set(cited))
    # pull requests #22 to the latest cited one, with no gap
    assert cited == list(range(22, max(cited) + 1))


def test_closing_sections_exist_in_order():
    i, j = README.index("\n## What I learned\n"), README.index("\n## Next steps\n")
    assert README.index("\n## Limitations\n") < i < j
    learned = README[i:j]
    for topic in ("XBRL tags", "first filing", "missing"):
        assert topic in learned
    assert re.search(r"^1\. ", README[j:], re.M)
