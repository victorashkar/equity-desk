"""Keyboard and screen reader support in the layout itself: the page language,
the skip link and main landmark, tab panels, a label on every control and the
live region of the valuation cards.

The browser half (axe-core over every tab in both themes, the tab order at
375, 768 and 1280 px and the keyboard walk through the DCF sliders) runs in
scripts/a11y_check.py, in CI; the last committed run is results/a11y.json.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import dash_bootstrap_components as dbc
import pytest
from dash import dcc, html

from equity_desk import valuation as val
from equity_desk.app import TABS, create_app
from equity_desk.views.common import dom_id
from equity_desk.views.dcf import dcf_live_text
from equity_desk.views.residual import ri_live_text

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "equity_desk" / "assets"


@pytest.fixture(scope="module")
def app(wh):
    return create_app(wh, llm=None)


def walk(c, inside_label=False):
    """(component, whether it sits inside an html.Label) for the whole tree."""
    yield c, inside_label
    kids = getattr(c, "children", None)
    for k in (kids if isinstance(kids, (list, tuple)) else [kids]):
        if hasattr(k, "to_plotly_json"):
            yield from walk(k, inside_label or isinstance(c, html.Label))


def test_page_language_skip_link_and_main(app):
    assert '<html lang="en" ' in app.index_string
    first = app.layout.children[0]
    assert isinstance(first, html.A) and first.href == "#main"
    assert first.children == "Skip to main content" and first.className == "skip-link"
    main = [c for c, _ in walk(app.layout) if isinstance(c, html.Main)]
    assert [m.id for m in main] == ["main"] and main[0].tabIndex == "-1"
    # One h1, the brand.
    h1 = [c for c, _ in walk(app.layout) if isinstance(c, html.H1)]
    assert [h.children for h in h1] == ["equity-desk"]


def test_every_view_is_the_tab_panel_of_its_tab(app):
    nodes = {getattr(c, "id", None): c for c, _ in walk(app.layout)
             if isinstance(getattr(c, "id", None), str)}
    tabs = nodes["main-tab"].children
    assert [t.label_class_name for t in tabs] == [f"ed-tab-{k}" for k, _ in TABS]
    for key, _ in TABS:
        view = nodes[f"{key}-view"]
        assert view.role == "tabpanel"
        assert view.to_plotly_json()["props"]["aria-labelledby"] == f"main-tab-{key}"
    # assets/a11y.js gives tab <key> of #main-tab the id main-tab-<key> and
    # points it at <key>-view.
    js = (ASSETS / "a11y.js").read_text(encoding="utf-8")
    assert '`${list.id || "tabs"}-${key}`' in js
    assert '"main-tab": (key) => key + "-view"' in js


CONTROLS = (dcc.Dropdown, dcc.Slider, dcc.Input, dbc.Input, dbc.Textarea, dbc.Checklist)


def test_every_control_has_a_label(app):
    nodes = list(walk(app.layout))
    label_for = {c.htmlFor for c, _ in nodes if isinstance(c, html.Label) and getattr(c, "htmlFor", None)}
    controls = [(c, inside) for c, inside in nodes if isinstance(c, CONTROLS)]
    unlabelled = []
    for c, inside in controls:
        target = dom_id(c.id) if isinstance(c.id, dict) else c.id
        if not inside and target not in label_for:
            unlabelled.append(target)
    assert unlabelled == []
    # 11 DCF and 4 residual income sliders, 2 x 17 screener bounds and the
    # percentile pair, and the dropdowns of every tab (two for the Screener's
    # scatter axes, one for the symbol the Watchlist's drawdown chart draws,
    # one for the fiscal year of the Segments card's exchange rate block, one
    # for the ranking date of the Screener's screen test).
    kinds = [type(c).__name__ for c, _ in controls]
    assert kinds.count("Slider") == len(val.SPECS) + len(val.RI_SPECS) == 15
    assert kinds.count("Dropdown") == 17


def test_slider_labels_point_at_the_slider_and_say_the_unit(app):
    nodes = [c for c, _ in walk(app.layout)]
    labels = {c.htmlFor: c for c in nodes if isinstance(c, html.Label) and getattr(c, "htmlFor", None)}
    growth = labels['{"key":"revenue_growth","type":"dcf"}']
    assert growth.children[0] == "Revenue growth per year"
    assert growth.children[1].children == " (percent)"
    assert growth.children[1].className == "visually-hidden"
    beta = labels['{"key":"beta","type":"dcf"}']
    assert beta.children[0] == "Beta" and beta.children[1].children == ""
    # No number box beside a valuation slider: Dash committed it rounded to
    # the step when focus left it, so a keyboard user tabbing past changed
    # the value (found by the keyboard walk of scripts/a11y_check.py).
    sliders = [c for c in nodes if isinstance(c, dcc.Slider)]
    assert len(sliders) == 15 and all(c.allow_direct_input is False for c in sliders)
    # The id Dash writes into the page for a dict id: keys sorted, compact JSON.
    assert dom_id({"type": "dcf", "key": "beta"}) == '{"key":"beta","type":"dcf"}'


def test_valuation_cards_have_live_regions(app):
    nodes = {getattr(c, "id", None): c for c, _ in walk(app.layout)
             if isinstance(getattr(c, "id", None), str)}
    for rid in ("dcf-live", "ri-live"):
        props = nodes[rid].to_plotly_json()["props"]
        assert props["role"] == "status"
        assert props["aria-live"] == "polite" and props["aria-atomic"] == "true"
    # The DCF callback fills the panel and the live line together.
    assert any("dcf-result.children" in k and "dcf-live.children" in k for k in app.callback_map)
    assert any("ri-result.children" in k and "ri-live.children" in k for k in app.callback_map)


def test_live_text_hand_checked(wh):
    # Coca-Cola on its defaults: $58.35 at a WACC of 5.88% (docs/HOW_IT_WORKS.md),
    # against the close of $92.78: 58.35 / 92.78 - 1 = -37.1%.
    ko = val.company_inputs(wh, "KO")
    assert dcf_live_text(ko, {}) == ("DCF value $58.35 per share at a WACC of 5.88%, -37.1% "
                                     f"from the close of $92.78 on {ko.price_date}.")
    # A slider move changes the sentence a screen reader hears.
    moved = dcf_live_text(ko, {"terminal_growth": 0.03})
    assert moved != dcf_live_text(ko, {}) and moved.startswith("DCF value $")
    # JPMorgan: no DCF (a bank), $179.34 by residual income (README).
    jpm = val.company_inputs(wh, "JPM")
    assert dcf_live_text(jpm, {}).startswith("DCF not available")
    assert ri_live_text(jpm, {}).startswith("Residual income value $179.34 per share")


def test_the_committed_browser_run_passed():
    r = json.loads((ROOT / "results" / "a11y.json").read_text())
    assert r["passed"] is True
    assert re.fullmatch(r"[0-9a-f]{40}", r["run"]["commit"]) and not r["run"]["uncommitted_changes"]
    assert len(r["axe"]) == 2 * len(TABS) == 18
    assert all(v["serious_or_critical"] == 0 for v in r["axe"].values())
    # The data tables were open, opened by clicking their summaries: the
    # Company tab's 39 (price, the rule test's equity, drawdown and random rules, the segment bars, the segment margins and shares, the DuPont parts, three trends, margins, bridge, the income
    # flow's links and nodes (two tables under one toggle), the Rates
    # section's curves and their 10-year marker and its month-end yields and value, the Credit
    # section's coverage against the rating bands, the beta
    # regression's monthly returns, the waterfall from the default DCF value, football field, WACC by exit multiple grid,
    # tornado, the Monte Carlo's distribution and contributions, the 3D view's two surfaces and two point sets, the
    # projection's cash, debt and equity, and the valuation history's monthly
    # multiple and its latest point, the working capital cycle, and the capital
    # allocation split, its ten-year totals and its yields, ROIC against the WACC, and the Countries
    # block's rates against the United States)
    # and the Compare tab's 6.
    for theme in ("dark", "light"):
        assert r["axe"][f"Company {theme}"]["data_tables_open"] == 39
        assert r["axe"][f"Compare {theme}"]["data_tables_open"] == 6
        # The Watchlist tab opens on a seeded list, so its Risk card's two
        # charts (correlation heatmap, drawdown) have their tables open.
        assert r["axe"][f"Watchlist {theme}"]["data_tables_open"] == 2
        # The Crypto tab without CoinGecko figures has the price chart only.
        assert r["axe"][f"Crypto {theme}"]["data_tables_open"] == 1
    # Then the same tab on the made-up figures: the gap chart's table as well.
    filled = r["crypto_made_up"]
    assert filled["pair"] == "ETHUSDT" and filled["faults"] == []
    assert {t: (v["serious_or_critical"], v["data_tables_open"]) for t, v in filled["axe"].items()} == {
        "dark": (0, 2), "light": (0, 2)}
    assert sorted(filled["tab_order"]) == ["1280", "375", "768"]
    assert all(v["faults"] == [] and v["stops"] > 20 for v in filled["tab_order"].values())
    assert len(r["tab_order"]) == 3 * len(TABS)
    assert all(v["faults"] == [] for v in r["tab_order"].values())
    walk_ = r["keyboard_walk"]
    assert len(walk_["sliders"]) == len(val.SPECS) == 11 and walk_["faults"] == []
    # Each move recomputed the value, except stock pay's: Coca-Cola's margin
    # already holds it, so with the switch on that slider must change nothing.
    assert [s["recomputed"] for s in walk_["sliders"]] == [True] * 10 + [False]
    assert walk_["sliders"][10]["label"].startswith("Stock-based compensation")
    assert all(s["label"] for s in walk_["sliders"])
    # After each move the waterfall drew a bar for that slider.
    assert all(s["waterfall_bar"] for s in walk_["sliders"])
    # Tab alone left Coca-Cola's revenue growth at its default, 3.689%.
    assert walk_["sliders"][0]["label"] == "Revenue growth per year (percent)"
    assert walk_["sliders"][0]["value"] == "3.689"
    assert walk_["after_skip_link"] == "Company"
    # The sliders' address: each move a key and a history entry, Back and
    # Forward restore the sliders, a reload keeps them, a bad value is noted.
    address = r["address_walk"]
    assert address["faults"] == [] and len(address["steps"]) == 9
    assert all(s["ok"] for s in address["steps"])
    back = next(s for s in address["steps"] if s["step"].startswith("Back restores the sliders"))
    assert back["address"] == "?ticker=KO&g=0.04" and back["values"][0] == "4"
    # The navbar search by keyboard alone ('/', the arrows, Enter, Escape,
    # Back), and axe-core on its open list and its no-match message.
    search = r["search_walk"]
    assert search["faults"] == [] and len(search["steps"]) == 16
    assert all(s["ok"] for s in search["steps"])
    back = next(s for s in search["steps"] if s["step"] == "Back returns to JPM")
    assert back["state"]["address"] == "?ticker=JPM" and back["state"]["tab"] == "Company"
    assert sorted(r["search_axe"]) == sorted(f"navbar search, {w} {t}" for w in ("list open", "no match")
                                             for t in ("dark", "light"))
    assert all(v["serious_or_critical"] == 0 for v in r["search_axe"].values())
    # The first animation frame, before the first paint, already has the
    # theme of the emulated prefers-color-scheme; then the switch's choice wins.
    theme = r["system_theme"]
    assert theme["faults"] == []
    for scheme, surface in (("dark", "rgb(15, 20, 25)"), ("light", "rgb(255, 255, 255)")):
        first = theme["runs"][f"system {scheme}, nothing saved"]
        assert (first["theme"], first["source"], first["body_background"]) == (scheme, "system", surface)
        assert first["at"] <= first["first_paint"]
    chosen = theme["runs"]["system light, dark chosen with the switch"]
    assert (chosen["theme"], chosen["source"], chosen["saved"]) == ("dark", "saved", "dark")
    # The licence of the vendored axe-core is kept beside it.
    vendor = ROOT / "scripts" / "vendor" / "axe-core"
    head = (vendor / "axe.min.js").read_text(encoding="utf-8")[:400]
    assert re.search(r"axe v" + re.escape(r["axe_version"]), head)
    assert "Mozilla Public" in head and (vendor / "LICENSE").exists()
    readme = (vendor / "README.md").read_text(encoding="utf-8")
    assert f"axe-core {r['axe_version']}" in readme and "MPL-2.0" in readme
    digest = hashlib.sha256((vendor / "axe.min.js").read_bytes()).hexdigest()
    assert digest in readme


def test_the_browser_walk_waits_longer_than_the_address_does():
    # address.js writes the address WAIT ms after the last move. The walk
    # counts the page as settled after QUIET_MS without a callback; were that
    # shorter, it could read the page before the address is written.
    wait = re.search(r"const WAIT = (\d+);", (ASSETS / "address.js").read_text(encoding="utf-8"))
    quiet = re.search(r"^QUIET_MS = (\d+)$",
                      (ROOT / "scripts" / "a11y_check.py").read_text(encoding="utf-8"), re.M)
    assert int(wait[1]) == 350 and int(quiet[1]) == 600


def test_readme_quotes_the_committed_run():
    r = json.loads((ROOT / "results" / "a11y.json").read_text())
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    section = readme[readme.index("### Accessibility"):readme.index("### Peers")]
    browser = r["run"]["browser"].replace("Chrome/", "Chrome ")
    assert f"commit `{r['run']['commit'][:7]}` with no uncommitted changes" in section
    assert f"in {browser} with axe-core {r['axe_version']}" in section
    runs, moderate = len(r["axe"]), sum(v["violations"] for v in r["axe"].values())
    assert f"0 serious or critical violations in {runs} of {runs} runs; {moderate} moderate" in section
    screener, company, crypto, compare, watch = (r["axe"][f"{t} dark"]["data_tables_open"]
                                         for t in ("Screener", "Company", "Crypto", "Compare", "Watchlist"))
    assert (f"opened by a click ({screener} on Screener, {company} on Company, "
            f"{crypto} on Crypto, {compare} on Compare, {watch} on Watchlist)") in section
    stops = sum(v["stops"] for v in r["tab_order"].values())
    assert f"({len(r['tab_order'])} pages, {stops:,} Tab stops)" in section
    walk_ = r["keyboard_walk"]
    assert f"all {len(walk_['sliders'])} reached" in section
    assert f"in {walk_['tab_presses']} Tab presses" in section

