"""The Company view at phone, tablet and desktop widths: the section menu and
card grid in the layout, the breakpoints and sizes in the stylesheet coming
from the tokens, the rules of scripts/layout_check.py on hand-made
measurements, and the committed browser run (results/layout.json) quoted in
the README.

The browser half (KO, JPM and BRK-B at 375, 768 and 1280 px in both themes)
runs in scripts/layout_check.py, in CI.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
from dash import html

from equity_desk.app import create_app
from equity_desk.views.company import SECTIONS, section_menu

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "equity_desk" / "assets"
STYLE = (ASSETS / "style.css").read_text(encoding="utf-8")
TOKENS = (ASSETS / "tokens.css").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("layout_check", ROOT / "scripts" / "layout_check.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def walk(c):
    yield c
    kids = getattr(c, "children", None)
    for k in (kids if isinstance(kids, (list, tuple)) else [kids]):
        if hasattr(k, "to_plotly_json"):
            yield from walk(k)


@pytest.fixture(scope="module")
def app(wh):
    return create_app(wh, llm=None)


# ---------------------------------------------------------------- the layout

def test_section_menu_links_every_section_in_page_order(app):
    view = next(c for c in walk(app.layout) if getattr(c, "id", None) == "company-view")
    ids = [c.id for c in walk(view) if isinstance(getattr(c, "id", None), str)]
    targets = [t for t, _ in SECTIONS]
    assert len(set(targets)) == len(targets) == 15
    # Every link's section is in the Company view, in the menu's order.
    assert all(t in ids for t in targets)
    assert sorted(targets, key=ids.index) == targets
    # The menu comes before the first section, so it is above them all.
    assert ids.index("company-sections") < ids.index(targets[0])


def test_section_menu_is_a_named_nav_of_plain_links():
    nav = section_menu()
    assert isinstance(nav, html.Nav) and nav.id == "company-sections"
    assert nav.to_plotly_json()["props"]["aria-label"] == "Sections of the Company view"
    links = [c for c in walk(nav) if isinstance(c, html.A)]
    assert [(a.href, a.children) for a in links] == [(f"#{t}", label) for t, label in SECTIONS]
    assert all(a.to_plotly_json()["props"]["data-target"] == a.href[1:] for a in links)
    assert [label for _, label in SECTIONS] == [
        "Statements", "Price", "Rule test", "Segments", "DuPont", "Quality", "Working capital", "Capital allocation",
        "Return on capital", "Trends", "Valuation history", "Peers", "DCF",
        "Projection", "Residual income"]


def test_cards_sit_in_the_grid_and_the_wide_ones_span_it(app):
    view = next(c for c in walk(app.layout) if getattr(c, "id", None) == "company-view")
    grid = next(c for c in walk(view) if getattr(c, "className", None) == "ed-cards")
    inside = {c.id for c in walk(grid) if isinstance(getattr(c, "id", None), str)}
    assert {"seg-card", "dupont-card", "quality-card", "trends-card", "history-card", "peers", "dcf-card",
            "projection-card", "ri-card"} <= inside
    wide = [c for c in grid.children if "ed-wide" in (getattr(c, "className", "") or "")]
    wide_ids = [{x.id for x in walk(c) if isinstance(getattr(x, "id", None), str)} for c in wide]
    assert len(wide) == 4
    assert "seg-card" in wide_ids[0] and "trends-card" in wide_ids[1]
    assert wide[2].id == "dcf-card-box" and wide[3].id == "ri-card-box"


# ---------------------------------------------------------------- the stylesheet on the tokens

def root_tokens() -> dict[str, str]:
    root = re.search(r":root\s*\{([^}]*)\}", strip_comments(TOKENS)).group(1)
    return {k: v.strip() for k, v in re.findall(r"--ed-([\w-]+)\s*:\s*([^;]+);", root)}


def test_breakpoint_and_touch_tokens():
    t = root_tokens()
    assert (t["bp-md"], t["bp-lg"], t["bp-xl"]) == ("768px", "992px", "1200px")
    # 2.75rem x 16 px = 44 px; 1.5rem x 16 px = 24 px (WCAG 2.5.8 asks 24).
    assert (t["touch-target"], t["touch-thumb"]) == ("2.75rem", "1.5rem")
    assert t["z-sticky"] == "1020"


def test_every_media_query_width_is_a_breakpoint_token():
    t = root_tokens()
    points = {float(t[k].removesuffix("px")) for k in ("bp-md", "bp-lg", "bp-xl")}
    found = re.findall(r"\((min|max)-width:\s*([\d.]+)px\)", strip_comments(STYLE))
    assert found
    for kind, value in found:
        v = float(value)
        # min-width at a breakpoint, max-width 0.02 px below one.
        assert (v in points) if kind == "min" else (round(v + 0.02, 2) in points), (kind, value)
    # The ones this issue relies on: one column below 768, two from 1200.
    assert ("max", "767.98") in found and ("min", "1200") in found


def rules_between(start: str, end: str) -> str:
    css = strip_comments(STYLE[STYLE.index(start):STYLE.index(end)])
    return css


def test_new_rules_take_their_sizes_from_the_tokens():
    blocks = [rules_between("Company view: section menu and cards", "phone and tablet */"),
              rules_between("On a phone or any touch screen", "keyboard focus, skip link")]
    for css in blocks:
        assert "var(--ed-" in css
        # No rem or em written here; px only for the 1 px rules and 2 px rings
        # the rest of the stylesheet uses, and the breakpoints.
        assert not re.search(r"\d(rem|em)\b", css)
        px = re.findall(r"(?<![\w.-])(-?[\d.]+)px", re.sub(r"@media[^{]*\{", "", css))
        assert set(px) <= {"1", "2", "-2"}, px


def test_reduced_motion_turns_off_every_transition_and_scroll_animation():
    tail = STYLE[STYLE.index("@media (prefers-reduced-motion: reduce)"):]
    rule = tail[:tail.index("}\n}") + 3]
    for prop in ("transition: none !important", "animation: none !important",
                 "scroll-behavior: auto !important"):
        assert prop in rule
    js = (ASSETS / "sections.js").read_text(encoding="utf-8")
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in js


def test_ci_runs_the_layout_check():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert re.search(r"on:\s*\n\s*push:\s*\n\s*pull_request:", ci)
    assert "run: python scripts/layout_check.py" in ci
    assert "results/layout.json" in ci


# ---------------------------------------------------------------- the rules of the browser check

def page(**kw):
    base = {"width": 375, "scroll_width": 375, "min_text_px": 12.0, "texts": 10,
            "overflow": [], "charts": [], "small_text": []}
    return {**base, **kw}


def chart(**kw):
    base = {"chart": "dcf-tornado", "box": "div#dcf-card.card", "left": 24.0, "right": 350.0,
            "width": 326.0, "box_left": 12.0, "box_right": 363.0, "legend": "h", "nticks": [4, 5]}
    return {**base, **kw}


def test_overflow_rule():
    assert lc.overflow_faults(page()) == []
    # Half a pixel of rounding is not a fault; a page 15 px too wide is.
    assert lc.overflow_faults(page(scroll_width=375.5)) == []
    assert lc.overflow_faults(page(scroll_width=390)) == [
        "the page scrolls sideways: 390 px wide in a 375 px window"]
    f = lc.overflow_faults(page(overflow=[{"el": "table.fin-table", "left": 12, "right": 512.4}]))
    assert f == ["table.fin-table runs past the page: 12 to 512 px in a 375 px window"]


def test_chart_rule():
    assert lc.chart_faults(page(charts=[chart()])) == []
    # 1 px of slack each side, then a fault.
    assert lc.chart_faults(page(charts=[chart(right=364.0)])) == []
    f = lc.chart_faults(page(charts=[chart(right=700.0, width=676.0)]))
    assert f == ["chart #dcf-tornado is 676 px wide, from 24 to 700 px, outside its "
                 "div#dcf-card.card (12 to 363 px)"]


def test_compact_rule_applies_only_when_narrow():
    wide = page(width=1280, charts=[chart(legend="v", nticks=[0, 0])])
    assert lc.compact_faults(wide, narrow=False) == []
    narrow = page(charts=[chart(legend="v", nticks=[4, 0])])
    assert lc.compact_faults(narrow, narrow=True) == [
        "chart #dcf-tornado keeps a vertical legend at 375 px",
        "chart #dcf-tornado has an axis with nticks [4, 0] at 375 px"]
    assert lc.compact_faults(page(charts=[chart(legend=None, nticks=[])]), narrow=True) == []


def test_text_rule():
    assert lc.text_faults(page()) == []
    small = {"el": "span.strip-text in ratios at 10px", "size": 10.0, "text": "62nd pct", "count": 3}
    assert lc.text_faults(page(small_text=[small])) == [
        "3 text(s) at 10 px, under 12 px: span.strip-text in ratios at 10px ('62nd pct')"]


def after(**kw):
    base = {"focused": True, "active": "dcf-card", "top": 52.0, "bottom": 2400.0, "menu_top": 0.0,
            "menu_bottom": 40.0, "current": "true", "viewport": 900, "at_bottom": False,
            "address": "?ticker=KO"}
    return {**base, **kw}


def test_link_rule():
    link = {"target": "dcf-card", "text": "DCF"}
    assert lc.link_faults(link, after()) == []
    assert lc.link_faults(link, after(focused=False, active="BODY")) == [
        "section link 'DCF': focus went to BODY, not #dcf-card"]
    # A section that cannot reach the menu because the page has ended is fine.
    assert lc.link_faults(link, after(top=300.0, at_bottom=True)) == []
    assert lc.link_faults(link, after(top=300.0)) == [
        "section link 'DCF': the section's top is at 300 px, the menu ends at 40 px"]
    assert lc.link_faults(link, after(current=None, menu_top=-40.0, address="?ticker=KO#dcf-card")) == [
        "section link 'DCF': the link is not marked aria-current",
        "section link 'DCF': the menu is at -40 px, not stuck to the top",
        "section link 'DCF': the address became ?ticker=KO#dcf-card"]


def test_slider_rule():
    ok = {"label": "Tax rate", "thumb_w": 24, "thumb_h": 24, "track_top": 100, "track_bottom": 144,
          "track_h": 44, "touch_action": "pan-y"}
    s = {"target_px": 44.0, "thumb_px": 24.0}
    assert lc.slider_faults({**s, "sliders": [ok, {**ok, "label": "Beta", "track_top": 200,
                                                    "track_bottom": 244}]}) == []
    small = {**ok, "thumb_w": 16, "thumb_h": 16, "track_h": 34, "touch_action": "none"}
    assert lc.slider_faults({**s, "sliders": [small]}) == [
        "slider 'Tax rate': track 34 px high, under 44",
        "slider 'Tax rate': handle 16 x 16 px, under 24",
        "slider 'Tax rate': touch-action none, so a vertical swipe on it does not scroll the page"]
    assert lc.slider_faults({**s, "sliders": [ok, {**ok, "label": "Beta", "track_top": 120}]}) == [
        "sliders 'Tax rate' and 'Beta' overlap"]
    assert lc.slider_faults({**s, "sliders": []}) == [
        "no slider is shown on the DCF or residual income card"]


# ---------------------------------------------------------------- the committed run

def test_the_committed_browser_run_passed():
    r = json.loads((ROOT / "results" / "layout.json").read_text())
    assert r["passed"] is True
    assert re.fullmatch(r"[0-9a-f]{40}", r["run"]["commit"]) and not r["run"]["uncommitted_changes"]
    assert r["run"]["tickers"] == ["KO", "JPM", "BRK-B"] and r["run"]["widths"] == [375, 768, 1280]
    assert len(r["pages"]) == 3 * 3 * 2
    assert all(p["faults"] == [] and p["charts"] > 0 and p["texts_checked"] > 0 for p in r["pages"].values())
    # Every chart fitted: at 375 px none is wider than the 351 px inside a card.
    assert all(p["widest_chart_px"] <= 375 for k, p in r["pages"].items() if " 375 " in k)
    # KO has the DCF and Projection links, the two finance filers the
    # residual income link instead: 14 and 13 of the 15.
    assert len(r["links"]) == 9
    for key, v in r["links"].items():
        assert v["faults"] == [] and all(s["focused"] and s["current"] == "true" for s in v["steps"])
        targets = [s["target"] for s in v["steps"]]
        if key.startswith("KO"):
            assert "dcf-card" in targets and "ri-card" not in targets and len(targets) == 14
        else:
            assert "ri-card" in targets and "dcf-card" not in targets and len(targets) == 13
    # The 11 DCF sliders and the 4 residual income sliders at touch size.
    assert {k: v["sliders"] for k, v in r["sliders"].items()} == {"KO 375": 11, "JPM 375": 4,
                                                                  "BRK-B 375": 4}
    assert all(v["faults"] == [] for v in r["sliders"].values())
    for v in r["motion"].values():
        assert v["faults"] == [] and v["reduce"]["view_animation"] == "none"
        assert v["reduce"]["scroll_after_50ms"] == v["reduce"]["scroll_settled"] > 0
    assert len(r["resize"]) == 6 and all(v["faults"] == [] for v in r["resize"].values())
    # The Watchlist tab with its Risk card at the three widths in both themes:
    # the heatmap, the drawdown chart and the sparklines inside their cards.
    assert sorted(r["watchlist"]) == sorted(f"Watchlist {w} {t}" for w in (375, 768, 1280)
                                            for t in ("dark", "light"))
    assert all(p["faults"] == [] and p["charts"] >= 2 for p in r["watchlist"].values())
    assert all(p["widest_chart_px"] <= 375 for k, p in r["watchlist"].items() if " 375 " in k)
    # The Crypto tab without CoinGecko figures (the price chart and the
    # message) and on the made-up ones (the gap chart too).
    assert sorted(r["crypto"]) == sorted(f"Crypto, {s} {w} {t}" for s in ("no figures", "made-up figures")
                                         for w in (375, 768, 1280) for t in ("dark", "light"))
    for key, p in r["crypto"].items():
        assert p["faults"] == [] and p["charts"] == (1 if "no figures" in key else 2)
        assert " 375 " not in key or p["widest_chart_px"] <= 375
    motion = r["watchlist_motion"]
    assert motion["faults"] == []
    assert all(t["duration"] == 0 for t in motion["reduce"]["transitions"])
    assert all(t["duration"] > 0 for t in motion["no-preference"]["transitions"])


def test_readme_quotes_the_committed_run():
    r = json.loads((ROOT / "results" / "layout.json").read_text())
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    section = readme[readme.index("### Layout at three widths"):]
    section = section[:section.index("###", 4)]
    texts = sum(p["texts_checked"] for p in r["pages"].values())
    links = sum(len(v["steps"]) for v in r["links"].values())
    assert f"commit `{r['run']['commit'][:7]}` with no uncommitted changes" in section
    assert f"{len(r['pages'])} pages, {texts:,} pieces of text, 0 faults" in section
    assert f"{links} section links" in section
    for name in ("company-375-dark.png", "company-1280-light.png"):
        assert f"docs/screenshots/{name}" in section and (ROOT / "docs" / "screenshots" / name).exists()
