"""Loading and empty states: every part a callback fills starts as a busy box
with a skeleton of a stated size (views/loading.py), the shared empty state
says what, why and what next, and the committed browser run
(scripts/states_check.py) passed."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from dash import dcc, html

from equity_desk import screener as scr
from equity_desk.app import create_app
from equity_desk.views import loading
from equity_desk.views.common import empty_state
from equity_desk.views.screener import screener_empty

from test_app import _find

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import states_check as sc  # noqa: E402

ASSETS = ROOT / "src" / "equity_desk" / "assets"


@pytest.fixture(scope="module")
def app(wh):
    return create_app(wh, llm=None)


def boxes(root) -> dict:
    return {c.children[0].id: c for c in root._traverse()
            if "ed-load" in (getattr(c, "className", None) or "").split()}


def test_every_region_is_in_a_busy_box_with_a_skeleton(app):
    found = boxes(app.layout)
    assert set(found) == set(loading.REGIONS)
    for key, box in found.items():
        props, region = box.to_plotly_json()["props"], loading.REGIONS[key]
        assert props["aria-busy"] == "true" and props["data-load"] == "pending", key
        assert _find(app.layout, props["data-watch"]) is not None, key
        bones = box.children[1]
        assert bones.className == f"ed-skel ed-skel-{region.kind}"
        assert bones.to_plotly_json()["props"]["aria-hidden"] == "true"
        assert region.wide > 0 and region.narrow > 0
        assert box.style == {"--load-wide": f"{region.wide}px", "--load-narrow": f"{region.narrow}px"}


def test_every_chart_and_the_main_parts_have_a_loading_state(app):
    graphs = {c.id for c in app.layout._traverse() if isinstance(c, dcc.Graph)}
    assert graphs <= set(loading.REGIONS)
    assert all(loading.REGIONS[g].kind == "chart" for g in graphs)
    for part in ("company-head", "statement", "ratios", "snapshot", "peers", "scr-table", "rev-table",
                 "compare-table", "wl-table", "lib-results", "ask-result", "learn-content"):
        assert part in loading.REGIONS, part
    # Another company, search or list: the old content is covered.
    assert {k for k, r in loading.REGIONS.items() if r.cover} == {
        "company-head", "statement", "ratios", "snapshot", "filings", "peers", "compare-table",
        "compare-cards", "compare-dcf", "wl-table", "lib-results", "ask-result", "learn-content"}


def test_a_box_takes_over_the_margins_of_its_part():
    part = html.Div(id="statement", className="mt-2 small")
    root = loading.with_skeletons(html.Div([part, html.P("after")]))
    box = root.children[0]
    assert box.children[0] is part and part.className == "small"
    assert box.className == "ed-load ed-load-cover mt-2"
    # A single child is boxed too, and an id that is not a region is left alone.
    one = loading.with_skeletons(html.Div(html.Div(id="ratios")))
    assert one.children.children[0].id == "ratios"
    assert loading.with_skeletons(html.Div(html.Div(id="other"))).children.id == "other"


def test_the_skeleton_moves_on_the_motion_tokens_and_the_script_ends_it():
    css = (ASSETS / "style.css").read_text(encoding="utf-8")
    assert css.count("var(--ed-duration-pulse)") == 2
    js = (ASSETS / "loading.js").read_text(encoding="utf-8")
    for piece in ('data-dash-is-loading="true"', '"aria-busy"', "did not load", "REFRESH_DELAY = 150"):
        assert piece in js, piece


def test_only_the_first_tab_is_shown_until_the_tab_callback_answers(app):
    views = [c for c in app.layout._traverse() if getattr(c, "className", None) == "ed-view"]
    assert len(views) == 8
    assert [v.id for v in views if getattr(v, "style", None) != {"display": "none"}] == ["screener-view"]


# ---------------------------------------------------------------- empty states

def test_the_empty_state_says_what_why_and_next():
    e = empty_state("Nothing here", "None is stored.", "Add one.", html.Button("Add"), id="x")
    assert e.id == "x" and e.className == "ed-empty"
    assert [c.className for c in e.children] == ["ed-empty-what", "ed-empty-why", "ed-empty-next",
                                                 "ed-empty-action"]
    assert len(empty_state("Nothing here", "None is stored.").children) == 2


def test_a_screen_no_company_passes_counts_each_filter(wh):
    n = len(scr.METRICS)
    at = {m.key: i for i, m in enumerate(scr.METRICS)}
    mins, maxs = [None] * n, [None] * n
    assert screener_empty(wh, mins, maxs, []) is None
    mins[at["roe"]], maxs[at["revenue_growth"]] = 99_999, 10
    out = screener_empty(wh, mins, maxs, ["exclude"])
    what, why, step, action = (c.children for c in out.children)
    assert what == "No company passes this screen"
    # Growth of at most 10%, counted here from the mart of the latest years.
    slow = wh.execute(
        "SELECT count(*) FROM (SELECT value, row_number() OVER (PARTITION BY ticker ORDER BY "
        "fiscal_year DESC) AS n FROM mart.ratios WHERE ratio = 'revenue_growth') "
        "WHERE n = 1 AND value <= 0.10").fetchone()[0]
    assert f"Revenue growth at most 10.0% leaves {slow}; ROE at least 99999.0% leaves 0" in why
    assert "are dropped" in why and "Widen" in step
    assert action.id == {"type": "scr-clear", "at": "empty"}


def test_the_clear_button_empties_every_filter(app):
    key = next(k for k in app.callback_map if "scr-exclude-missing.value" in k)
    inputs = app.callback_map[key]["inputs"]
    assert [json.loads(i["id"])["type"] for i in inputs] == ["scr-clear"]
    for part in ("scr-min", "scr-max", "scr-pct-ratio.value", "scr-pct-min.value", "scr-pct-max.value"):
        assert part in key, part


# ---------------------------------------------------------------- the rules of the browser check

def part(**kw):
    return {"part": "statement", "state": "pending", "busy": "true", "skeleton": True,
            "content": False, "filled": False, "text": False, "height": 418, **kw}


def test_rules_of_the_browser_check():
    assert sc.pending_faults([part()]) == []
    assert sc.pending_faults([]) == ["no part of the view has a loading state"]
    for wrong in ({"busy": "false"}, {"skeleton": False}, {"content": True}):
        assert len(sc.pending_faults([part(), part(**wrong)])) == 1, wrong
    done = dict(state="ready", busy="false", skeleton=False, content=True, filled=True)
    assert sc.ready_faults([part(**done)]) == []
    assert len(sc.ready_faults([part(**{**done, "filled": False})])) == 1
    assert sc.ready_faults([part(**{**done, "filled": False, "text": True})]) == []
    assert len(sc.ready_faults([part(**{**done, "busy": "true"})])) == 1
    assert sc.shift_faults(0.1) == [] and len(sc.shift_faults(0.1001)) == 1
    full = {"what": "Nothing", "why": "none", "next": "add", "button": ""}
    assert sc.empty_faults(full, "Nothing") == []
    assert sc.empty_faults({**full, "next": " "}) == ["the empty state has no 'next'"]
    assert len(sc.empty_faults(full, "Something")) == 1 and sc.empty_faults(None) == ["no empty state is shown"]


def test_the_committed_browser_run_passed():
    r = json.loads((ROOT / "results" / "states.json").read_text())
    assert r["passed"] is True
    assert re.fullmatch(r"[0-9a-f]{40}", r["run"]["commit"]) and not r["run"]["uncommitted_changes"]
    assert set(r["loading"]) == set(sc.LOADS)
    for name, run in r["loading"].items():
        assert run["faults"] == [] and run["parts_loading"] > 0, name
        # The layout shift is within the limit, and under the old code's.
        assert run["layout_shift"] <= sc.MAX_SHIFT == 0.1
        assert run["layout_shift"] < r["before"][name]["layout_shift"], name
    assert r["before"]["commit"] == sc.BEFORE_COMMIT
    assert r["refresh"]["faults"] == [] and r["failure"]["faults"] == []
    assert r["refresh"]["skeleton_animation"] == {"no-preference": "ed-pulse", "reduce": "none"}
    assert r["empty"]["faults"] == [] and len(r["empty"]["states"]) == 6


def test_the_docs_quote_the_committed_run():
    r = json.loads((ROOT / "results" / "states.json").read_text())
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    for name in ("KO 1280", "KO 375"):
        was, now = r["before"][name]["layout_shift"], r["loading"][name]["layout_shift"]
        assert f"{was:.2f} to {now:.2f}" in readme, name


def test_ci_runs_the_states_check():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "run: python scripts/states_check.py" in ci and "results/states.json" in ci
