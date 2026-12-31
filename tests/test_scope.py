"""The app stays on its problem: tracing a figure to its filing for one person
on one machine. Accounts, sessions and discussion threads, the Graph tab's
3D drawing and grow playback, and the Memory tab's similar past cases with
their win rates were removed after 1.0.0 (docs/ROADMAP.md, "Design changes");
these tests keep them out."""

import importlib.util
import re
from pathlib import Path

from equity_desk.app import create_app

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "equity_desk"


def _ids(layout) -> list[str]:
    return [str(c.id) for c in layout._traverse() if getattr(c, "id", None) is not None]


def test_no_community_module_or_account_code():
    assert importlib.util.find_spec("equity_desk.community") is None
    for py in SRC.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for word in ("pbkdf2", "set_cookie", "session_user", "invite code", "waitlist"):
            assert word not in text.lower(), (py.name, word)


def test_app_has_no_sign_in_threads_or_waitlist(wh):
    app = create_app(wh, llm=None)
    ids = _ids(app.layout)
    assert not [i for i in ids if re.match(r"(cm-|community)", i)]
    outputs = " ".join(app.callback_map)
    assert "cm-" not in outputs and "community" not in outputs


def test_readme_and_how_it_works_describe_no_accounts():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    assert "Community tab" not in readme.split("\n## ")[0]
    assert not re.search(r"^## \d+\. The Community tab", how, re.M)
    assert "no user accounts" in how


def test_no_graph_tab_playback_or_vendored_3d_library(wh):
    assert importlib.util.find_spec("equity_desk.graph_view") is None
    assets = SRC / "assets"
    # Two stylesheets (the design tokens and the styles built on them), the
    # accessibility repairs of assets/a11y.js, the navbar search's keys
    # (assets/company_search.js), the charts' resizing (assets/charts.js), the
    # Company view's section menu (assets/sections.js) and loading skeletons
    # (assets/loading.js) and the sliders' address (assets/address.js).
    assert sorted(p.name for p in assets.iterdir()) == ["a11y.js", "address.js", "charts.js",
                                                        "company_search.js", "loading.js", "sections.js",
                                                        "style.css", "tokens.css"]
    app = create_app(wh, llm=None)
    tabs = next(c for c in app.layout._traverse() if getattr(c, "id", None) == "main-tab")
    assert "graph" not in [t.tab_id for t in tabs.children]
    assert not [i for i in _ids(app.layout) if i.startswith("graph-")]
    # The app's only scripts are those six short files, written for it;
    # nothing like three.js is shipped.
    scripts = sorted(SRC.rglob("*.js"))
    assert [p.name for p in scripts] == ["a11y.js", "address.js", "charts.js", "company_search.js",
                                         "loading.js", "sections.js"]
    for script in scripts:
        text = script.read_text(encoding="utf-8")
        assert len(text.splitlines()) < 250 and "three" not in text.lower()


def test_where_a_number_came_from_is_still_on_screen(wh):
    """What the drawing showed stays next to the figures: a statement line's
    tag and accession, and each peer link's reason."""
    from equity_desk import peers as pr
    from equity_desk import queries

    years = queries.fiscal_years(wh, "AAPL")
    lines = {l.concept: l for l in queries.statement(wh, "AAPL", "income", years)}
    assert lines["revenue"].sources[2024].startswith(
        "RevenueFromContractWithCustomerExcludingAssessedTax, 0000320193-")
    model = pr.load(wh)
    near = pr.peer_table(model, "AAPL")
    assert len(near) == 5 and all(p["reason"] for p in near)


def test_no_similar_past_cases_or_win_rates(wh):
    """The Memory tab showed what followed 'similar' moments with a win rate
    from as few as 8 cases, which reads as a trading signal. It is gone: no
    module, no tab, no saving to it, and no outcome statistic anywhere in the
    app's code or on screen."""
    for name in ("cases", "memory"):
        assert importlib.util.find_spec(f"equity_desk.{name}") is None, name
    app = create_app(wh, llm=None)
    tabs = next(c for c in app.layout._traverse() if getattr(c, "id", None) == "main-tab")
    assert [t.tab_id for t in tabs.children] == [
        "screener", "company", "compare", "revisions", "watchlist", "library", "ask", "learn"]
    ids = _ids(app.layout)
    assert not [i for i in ids if i.startswith("mem-") or i in ("memory-view", "ask-save")]
    assert "mem-" not in " ".join(app.callback_map)
    for py in SRC.rglob("*.py"):
        text = py.read_text(encoding="utf-8").lower()
        for phrase in ("win rate", "win_rate", "similar past case", "what happened next"):
            assert phrase not in text, (py.name, phrase)
    readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()
    assert "win rate" not in readme and "memory tab" not in readme


def test_readme_stays_short_and_points_to_the_long_explanation():
    """The README is a summary: what is stored, the pictures, the measured
    results, how to run it and its limits, after a short statement of the
    problem it addresses and the approach taken. The long walk-through of every
    module lives in docs/HOW_IT_WORKS.md."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(readme.splitlines()) <= 570
    assert "[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)" in readme.split("\n## ")[0]
    headings = re.findall(r"^## (.+)$", readme, re.M)
    assert headings == ["Problem", "Approach", "What is stored for how many companies", "Screenshots", "How it works",
                        "Architecture", "Results", "How to run", "Limitations",
                        "What I learned", "Next steps"]
