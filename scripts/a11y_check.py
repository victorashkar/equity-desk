"""Accessibility check of the running app in headless Chrome.

Three parts, each of which fails the run (exit code 1) when it finds a fault:

1. axe-core (vendored in scripts/vendor/axe-core, MPL-2.0, see README there)
   runs over every tab in the dark and the light theme, with every 'Show data'
   table under the charts opened, and any serious or critical violation fails.
2. Tab order: at 375, 768 and 1280 px, on every tab, the elements the Tab key
   reaches are listed in the order the browser visits them. No element may
   have a positive tabindex, at 375 px (one column) each must sit at or below
   the one before it, and on wider screens a step back up the page is allowed
   only into a column to the right (the next column of a two-column row).
3. A keyboard-only walk through the DCF card: from the skip link, Tab is
   pressed until focus reaches the first assumption slider; then each of the
   eleven sliders in turn must take focus by Tab with its value as loaded
   (Tab alone must change nothing), carry a label, move by one
   step on the right arrow key (and down again on the left), the DCF value in
   the live region must change after the move, and the waterfall from the
   default value must redraw with a bar for that slider. Before that, Enter on the
   skip link must move focus so that the next Tab lands on the active tab.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/a11y_check.py                 # needs Google Chrome

Writes results/a11y.json with the counts and prints each fault.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, Page, first_page, start_app, start_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
AXE = Path(__file__).resolve().parent / "vendor" / "axe-core" / "axe.min.js"
OUT = ROOT / "results" / "a11y.json"
THEMES = ("dark", "light")
WIDTHS = (375, 768, 1280)
FAILING = ("serious", "critical")
TICKER = "KO"     # a company with a price chart, trends, a DCF and peers

# Tab label, and a JS condition that is true once that tab has drawn.
TABS = [
    ("Screener", "document.querySelectorAll('#scr-table tbody tr').length > 1"),
    ("Company", "document.querySelector('#chart .main-svg') !== null"
                " && document.querySelector('#dcf-tornado .main-svg') !== null"
                " && document.querySelector('#dcf-result dl') !== null"),
    ("Compare", "document.querySelectorAll('#cmp-index .point').length > 0"),
    ("Revisions", "document.querySelectorAll('#rev-table tbody tr').length > 1"),
    ("Watchlist", "document.getElementById('wl-table').innerText.length > 0"),
    ("Library", "document.getElementById('lib-filings').innerText.length > 0"),
    ("Ask", "document.getElementById('ask-view') !== null"),
    ("Learn", "document.getElementById('learn-content').innerText.length > 0"),
]

# Every element the Tab key can reach, in the order it reaches them (DOM
# order, since a positive tabindex is refused), with its box.
FOCUSABLE_JS = r"""(() => {
  const sel = 'a[href], button, input, select, textarea, summary, [tabindex], [role=slider]';
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (el.disabled || el.closest('[hidden], [inert]')) continue;
    const ti = el.getAttribute('tabindex');
    if (ti !== null && Number(ti) < 0) continue;
    if (el.tagName !== 'SUMMARY' && el.closest('details:not([open])')) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;   // display:none somewhere above
    out.push({tag: el.tagName, id: el.id || '', text: (el.innerText || el.value || '').trim().slice(0, 40),
              tabindex: ti === null ? null : Number(ti),
              top: r.top + window.scrollY, bottom: r.bottom + window.scrollY,
              left: r.left + window.scrollX});
  }
  return out;
})()"""


def order_faults(items: list[dict], width: int) -> list[str]:
    """Steps in the focus order that go against the layout (see the module
    docstring). A step goes up the page when the next element ends above
    the top of the one before, so elements on one line never count."""
    faults = [f"positive tabindex on {i['tag']}#{i['id']}" for i in items
              if (i["tabindex"] or 0) > 0]
    for a, b in zip(items, items[1:]):
        if b["bottom"] <= a["top"]:
            if width < 768 or b["left"] <= a["left"]:
                faults.append(f"{a['tag']}#{a['id']} '{a['text']}' at ({a['left']:.0f}, "
                              f"{a['top']:.0f}) then {b['tag']}#{b['id']} '{b['text']}' at "
                              f"({b['left']:.0f}, {b['top']:.0f})")
    return faults


def set_width(page: Page, width: int) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
              deviceScaleFactor=1, mobile=width < 768)
    time.sleep(1.5)


def set_theme(page: Page, theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                  f"the {theme} theme", 30)
    time.sleep(2.0)


def open_tab(page: Page, label: str, ready: str) -> None:
    page.js(f"[...document.querySelectorAll('#main-tab a, #main-tab button')]"
            f".find(e => e.innerText.trim() === {json.dumps(label)}).click()")
    page.wait(ready, f"the {label} tab", 90)
    time.sleep(1.5)


def run_axe(page: Page) -> list[dict]:
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    # Open every shown chart's data table, by clicking its summary as a user
    # would (the app counts those clicks), so the tables are checked too.
    page.js("document.querySelectorAll('details.chart-data:not([open]) > summary')"
            ".forEach(s => { if (s.offsetParent) s.click(); }); true")
    page.wait("[...document.querySelectorAll('details.chart-data[open] .chart-data-body')]"
              ".every(b => b.children.length > 0)", "the data tables", 120)
    time.sleep(1.0)
    opened = page.js("document.querySelectorAll('details.chart-data[open] table').length")
    res = page.js("axe.run(document, {resultTypes: ['violations']})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,"
                  " nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 5),"
                  " count: v.nodes.length})))")
    page.js("document.querySelectorAll('details.chart-data[open] > summary')"
            ".forEach(s => s.click()); true")
    time.sleep(1.0)
    return res, opened


def tab_key(page: Page, shift: bool = False) -> None:
    for kind in ("rawKeyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab",
                  windowsVirtualKeyCode=9, modifiers=8 if shift else 0)
    time.sleep(0.05)


def arrow(page: Page, key: str) -> None:
    code = {"ArrowRight": 39, "ArrowLeft": 37}[key]
    for kind in ("rawKeyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                  windowsVirtualKeyCode=code)


ACTIVE_JS = r"""(() => {
  const el = document.activeElement;
  if (!el) return null;
  const lab = el.getAttribute('aria-labelledby');
  const name = el.getAttribute('aria-label') ||
    (lab ? lab.split(' ').map(i => (document.getElementById(i) || {}).textContent || '').join(' ') : '');
  return {tag: el.tagName, id: el.id || '', role: el.getAttribute('role') || '',
          cls: el.className || '', name: name.replace(/\s+/g, ' ').trim(), now: el.getAttribute('aria-valuenow'),
          text: (el.innerText || '').trim().slice(0, 40)};
})()"""
# The live region a screen reader announces after each move (views/common.live_region).
RESULT_JS = "(document.getElementById('dcf-live') || {}).innerText || ''"


def waterfall_has_bar(label: str) -> str:
    """JS: true once the DCF card's waterfall (views/attribution.py) draws a
    bar for the assumption named `label` (its row name, line breaks read as
    spaces)."""
    return ("(() => { const gd = document.querySelector('#dcf-attribution .js-plotly-plot');"
            " return !!gd && !!gd.data && gd.data.some(t => t.type === 'bar' && (t.y || []).some("
            f"y => String(y).replace(/<br>/g, ' ') === {json.dumps(label)})); }})()")


def keyboard_walk(page: Page) -> dict:
    """The DCF sliders by keyboard alone; returns what happened and the faults."""
    page.js("window.scrollTo(0, 0); document.activeElement && document.activeElement.blur(); true")
    page.js("document.body.focus(); true")
    presses, faults, sliders = 0, [], []
    # First Tab from the top of the page lands on the skip link.
    tab_key(page)
    presses += 1
    first = page.js(ACTIVE_JS) or {}
    if "skip-link" not in str(first.get("cls")):
        faults.append(f"the first Tab stop is {first}, not the skip link")
    # Enter follows the skip link to <main>; the next Tab is the active tab.
    for kind in ("rawKeyDown", "char", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                  windowsVirtualKeyCode=13, **({"text": "\r"} if kind == "char" else {}))
    time.sleep(0.3)
    tab_key(page)
    presses += 1
    after_skip = page.js(ACTIVE_JS) or {}
    if after_skip.get("role") != "tab" or after_skip.get("text") != "Company":
        faults.append(f"after the skip link, Tab reached {after_skip}, not the Company tab")
    n_sliders = page.js("document.querySelectorAll('#dcf-card-box [role=slider]').length")
    # Each slider's value on load: Tab alone must never change one.
    loaded = page.js("[...document.querySelectorAll('#dcf-card-box [role=slider]')]"
                     ".map(e => e.getAttribute('aria-valuenow'))")
    while len(sliders) < n_sliders and presses < 600:
        tab_key(page)
        presses += 1
        a = page.js(ACTIVE_JS) or {}
        if a.get("role") != "slider" or not page.js(
                "document.getElementById('dcf-card-box').contains(document.activeElement)"):
            continue
        before_value, before_result = a["now"], page.js(RESULT_JS)
        if before_value != loaded[len(sliders)]:
            faults.append(f"slider '{a['name']}' was {loaded[len(sliders)]} on load and "
                          f"{before_value} after Tab reached it")
        arrow(page, "ArrowRight")
        try:
            page.wait(f"document.activeElement.getAttribute('aria-valuenow') !== "
                      f"{json.dumps(before_value)}", "the slider to move", 10)
            page.wait(f"{RESULT_JS} !== {json.dumps(before_result)}", "the DCF to recompute", 20)
            moved = True
            # The waterfall from the default value redraws with a bar for it.
            label = a["name"].removesuffix(" (percent)")
            try:
                page.wait(waterfall_has_bar(label), "the waterfall to draw its bar", 20)
                waterfall = True
            except RuntimeError as e:
                waterfall = False
                faults.append(f"slider '{a['name']}': {e}")
        except RuntimeError as e:
            moved = waterfall = False
            faults.append(f"slider '{a['name']}': {e}")
        after = page.js(ACTIVE_JS) or {}
        arrow(page, "ArrowLeft")
        time.sleep(0.4)
        back = page.js(ACTIVE_JS) or {}
        if not a["name"]:
            faults.append(f"slider {len(sliders) + 1} has no label")
        # Left moves it back down (onto the step grid, so not always to the
        # loaded value when that is off the grid, as most defaults are).
        if moved and not float(back.get("now")) < float(after.get("now")):
            faults.append(f"slider '{a['name']}' did not move down on the left arrow")
        sliders.append({"label": a["name"], "value": before_value, "after_right": after.get("now"),
                        "after_left": back.get("now"), "recomputed": moved,
                        "waterfall_bar": waterfall, "presses": presses})
    if len(sliders) < n_sliders:
        faults.append(f"Tab reached {len(sliders)} of {n_sliders} DCF sliders")
    live = page.js("(document.getElementById('dcf-live') || {getAttribute: () => null})"
                   ".getAttribute('aria-live')")
    if live != "polite":
        faults.append(f"#dcf-live has aria-live={live!r}, not 'polite'")
    return {"sliders": sliders, "tab_presses": presses, "after_skip_link": after_skip.get("text"),
            "faults": faults}


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-a11y-"))
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    report: dict = {"run": None, "axe_version": None, "axe": {}, "tab_order": {}, "keyboard_walk": None}
    failed = False
    try:
        url = f"{base}/?ticker={TICKER}"
        page = first_page(cdp)
        set_width(page, 1280)
        page.call("Page.navigate", url=url)
        page.wait("document.getElementById('main-tab') !== null", "the app", 120)
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
        report["axe_version"] = page.js("axe.version")
        report["run"] = {
            "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                     text=True).stdout.strip(),
            "uncommitted_changes": bool(subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                capture_output=True, text=True).stdout.strip()),
            "browser": page.call("Browser.getVersion")["product"],
            "ticker": TICKER, "themes": list(THEMES), "widths": list(WIDTHS)}

        for theme in THEMES:
            set_theme(page, theme)
            for label, ready in TABS:
                open_tab(page, label, ready)
                found, tables = run_axe(page)
                bad = [v for v in found if v["impact"] in FAILING]
                report["axe"][f"{label} {theme}"] = {
                    "violations": len(found), "serious_or_critical": len(bad),
                    "data_tables_open": tables, "by_rule": {v["id"]: v["impact"] for v in found}}
                print(f"axe {label:9} {theme:5}: {len(found)} violations, "
                      f"{len(bad)} serious or critical, {tables} data tables open")
                for v in bad:
                    failed = True
                    print(f"  {v['impact']}: {v['id']} ({v['count']}): {v['help']}: {v['nodes']}")

        for width in WIDTHS:
            set_width(page, width)
            for label, ready in TABS:
                open_tab(page, label, ready)
                items = page.js(FOCUSABLE_JS)
                faults = order_faults(items, width)
                report["tab_order"][f"{label} {width}"] = {"stops": len(items),
                                                           "faults": faults}
                print(f"tab order {label:9} {width:4} px: {len(items)} stops, "
                      f"{len(faults)} faults")
                for f in faults[:10]:
                    failed = True
                    print("  " + f)

        set_width(page, 1280)
        open_tab(page, "Company", TABS[1][1])
        walk = keyboard_walk(page)
        report["keyboard_walk"] = walk
        print(f"keyboard walk: {len(walk['sliders'])} DCF sliders in {walk['tab_presses']} "
              f"Tab presses")
        for s in walk["sliders"]:
            print(f"  {s['label']}: {s['value']} -> {s['after_right']} -> {s['after_left']} (DCF recomputed: "
                  f"{s['recomputed']}, waterfall bar: {s['waterfall_bar']})")
        for f in walk["faults"]:
            failed = True
            print("  fault: " + f)
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
    report["passed"] = not failed
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}; {'passed' if not failed else 'FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
