"""Accessibility check of the running app in headless Chrome.

Three parts, each of which fails the run (exit code 1) when it finds a fault:

1. axe-core (vendored in scripts/vendor/axe-core, MPL-2.0, see README there)
   runs over every tab in the dark and the light theme, with every 'Show data'
   table under the charts opened, and any serious or critical violation fails.
   The Watchlist tab opens on a list of stocks, ETFs and crypto written
   before the app starts, so its Risk card (table, correlation heatmap and
   drawdown chart) is checked with the rest.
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
   the live region must change after the move (except for stock pay, which
   Coca-Cola's margin already holds: it must not), and the waterfall from the
   default value must redraw with a bar for that slider. Before that, Enter on the
   skip link must move focus so that the next Tab lands on the active tab.
4. The navbar's company search by keyboard alone: '/' focuses the box from
   the page, typing lists the matches (the combobox says it is expanded and
   the live region gives the count), the down and up arrows move the active
   option (aria-activedescendant), Enter opens it in the Company view with
   ?ticker=<T> in the address, Escape closes the list, a query with no match
   shows its message, and the browser's Back returns to the company before.
   axe-core runs over the navbar with the list open, and with the message,
   in both themes.
5. The sliders' address by keyboard: on a fresh ?ticker=KO, the right arrow
   on the first and then the second DCF slider must each add its key to the
   address as one history entry; the browser's Back must then restore both
   sliders and the value step by step to the loaded defaults, Forward must
   bring the first move back, a reload must keep it, and a move followed at once
   by a click on another tab must not bring the Company tab back, and an
   address with an out-of-range value must show the note and leave the default.
6. The first paint's theme: with the browser's prefers-color-scheme set to
   dark and then light and nothing saved, the page is loaded and, at its
   first animation frame (before anything is painted), <html> must carry
   that theme and the body the theme's surface colour; once the switch is
   used, a reload keeps the switched theme whatever the system says.

7. The overview by keyboard, and its loading: Tab from the last link of the
   section menu must reach the close and then the six tiles in order, each
   with a focus ring; Enter on each must put the focus on the section it
   names, on screen. Then JPM is opened from the navbar search: the sections
   must turn aria-busy, and #company-loading, a polite live region, must say
   'Loading JPM.' and then that the company is loaded, once each.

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
from capture_screenshots import (CHROME_CANDIDATES, WATCHLIST_READY_JS, Page, first_page,  # noqa: E402
                                 seed_watchlist, start_app, start_chrome)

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
                " && document.querySelector('#dcf-result dl') !== null"
                " && document.querySelector('#income-flow .sankey') !== null"
                " && document.querySelector('#seg-chart .main-svg') !== null"
                " && document.querySelector('#seg-margin .main-svg') !== null"
                " && document.querySelector('#seg-mix .main-svg') !== null"),
    ("Compare", "document.querySelectorAll('#cmp-index .point').length > 0"),
    ("Revisions", "document.querySelectorAll('#rev-table tbody tr').length > 1"),
    # A list of stocks, ETFs and crypto is written before the app starts, so
    # the table, the Risk card and its two charts are checked.
    ("Watchlist", WATCHLIST_READY_JS),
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


# Counts the requests Dash's callbacks have open, from before the page's own
# scripts run, and notes when the last one was sent or answered.
CALLBACKS_JS = r"""(() => {
  const net = window.__edCallbacks = {open: 0, last: performance.now()};
  const send = window.fetch;
  window.fetch = function (input) {
    const answer = send.apply(this, arguments);
    if (!String((input && input.url) || input).includes('_dash-update-component')) return answer;
    net.open += 1;
    net.last = performance.now();
    const done = () => { net.open -= 1; net.last = performance.now(); };
    answer.then((r) => r.clone().text()).then(done, done);
    return answer;
  };
})();"""
# Longer than the 350 ms assets/address.js waits before it writes the address.
QUIET_MS = 600


def watch_callbacks(page: Page) -> None:
    """Count callbacks on every page loaded from here on, for settled()."""
    page.call("Page.enable")        # the script below runs only with the Page domain on
    page.call("Page.addScriptToEvaluateOnNewDocument", source=CALLBACKS_JS)


def settled(page: Page, seconds: float = 60) -> None:
    """Wait until every callback is answered and none has started for
    QUIET_MS, so what is read next is the answer to the last key or click. A
    fixed sleep is not enough on a slow machine: the answer to one slider's
    move then arrives while the next slider is being checked."""
    page.wait("window.__edCallbacks.open === 0 && !document.querySelector('#company-view [aria-busy=\"true\"]')"
              f" && performance.now() - window.__edCallbacks.last >= {QUIET_MS}",
              "the callbacks to finish", seconds)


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
    # A click made while a page load's callbacks still run can be undone by
    # them: the address sets the tab.
    settled(page)
    page.js(f"[...document.querySelectorAll('#main-tab a, #main-tab button')]"
            f".find(e => e.innerText.trim() === {json.dumps(label)}).click()")
    # The app hides the other views when the server answers; until then the old
    # tab is still on the page, and a hidden table would already count as ready.
    page.wait("[...document.querySelectorAll('[role=tabpanel]')].filter(e => e.id.endsWith('-view')"
              f" && e.offsetParent !== null).map(e => e.id).join() === '{label.lower()}-view'",
              f"the {label} view alone on the page", 90)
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
# In brackets, so that a comparison with it compares the whole expression.
RESULT_JS = "((document.getElementById('dcf-live') || {}).innerText || '')"


# Coca-Cola's operating margin is already after stock pay, so with its switch
# on (the default) this slider rightly leaves the value alone.
IDLE_SLIDER = "Stock-based compensation to revenue"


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
    settled(page)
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
        label = a["name"].removesuffix(" (percent)")
        if before_value != loaded[len(sliders)]:
            faults.append(f"slider '{a['name']}' was {loaded[len(sliders)]} on load and "
                          f"{before_value} after Tab reached it")
        arrow(page, "ArrowRight")
        time.sleep(0.4)     # the key's own callback has started before settled() looks
        try:
            page.wait(f"document.activeElement.getAttribute('aria-valuenow') !== "
                      f"{json.dumps(before_value)}", "the slider to move", 10)
            if label != IDLE_SLIDER:
                page.wait(f"{RESULT_JS} !== {json.dumps(before_result)}", "the DCF to recompute", 20)
            moved = True
            # The waterfall from the default value redraws with a bar for it.
            try:
                page.wait(waterfall_has_bar(label), "the waterfall to draw its bar", 20)
                waterfall = True
            except RuntimeError as e:
                waterfall = False
                faults.append(f"slider '{a['name']}': {e}")
        except RuntimeError as e:
            moved = waterfall = False
            faults.append(f"slider '{a['name']}': {e}")
        settled(page)
        after, after_result = page.js(ACTIVE_JS) or {}, page.js(RESULT_JS)
        arrow(page, "ArrowLeft")
        # The next slider is compared with the value after this move.
        time.sleep(0.4)
        settled(page)
        back = page.js(ACTIVE_JS) or {}
        if not a["name"]:
            faults.append(f"slider {len(sliders) + 1} has no label")
        # Left moves it back down (onto the step grid, so not always to the
        # loaded value when that is off the grid, as most defaults are).
        if moved and not float(back.get("now")) < float(after.get("now")):
            faults.append(f"slider '{a['name']}' did not move down on the left arrow")
        # Every callback of the move was answered before after_result was read,
        # so an idle slider's value had time to change.
        recomputed = moved and after_result != before_result if label == IDLE_SLIDER else moved
        if label == IDLE_SLIDER and recomputed:
            faults.append(f"slider '{a['name']}' changed the value with stock pay already in the margin")
        sliders.append({"label": a["name"], "value": before_value, "after_right": after.get("now"),
                        "after_left": back.get("now"), "recomputed": recomputed,
                        "waterfall_bar": waterfall, "presses": presses})
    if len(sliders) < n_sliders:
        faults.append(f"Tab reached {len(sliders)} of {n_sliders} DCF sliders")
    live = page.js("(document.getElementById('dcf-live') || {getAttribute: () => null})"
                   ".getAttribute('aria-live')")
    if live != "polite":
        faults.append(f"#dcf-live has aria-live={live!r}, not 'polite'")
    return {"sliders": sliders, "tab_presses": presses, "after_skip_link": after_skip.get("text"),
            "faults": faults}


# ------------------------------------------------------------------ the sliders' address

ADDRESS_STATE_JS = r"""(() => ({
  address: window.location.search, entries: history.length,
  values: [...document.querySelectorAll('#dcf-card-box [role=slider]')].map(e => e.getAttribute('aria-valuenow')),
  result: (document.getElementById('dcf-live') || {}).innerText || '',
  note: (document.getElementById('address-note') || {}).innerText || '',
  summary: (document.getElementById('summary-link') || {getAttribute: () => ''}).getAttribute('href')
}))()"""


def address_walk(page: Page, base: str) -> dict:
    """Part 5 of the module docstring."""
    faults, steps = [], []
    state = lambda: page.js(ADDRESS_STATE_JS)      # noqa: E731

    def settle(address: str, result: str | None) -> dict:
        """Wait for the address and, when known, the value sentence."""
        page.wait(f"window.location.search === {json.dumps(address)}"
                  + (f" && {RESULT_JS} === {json.dumps(result)}" if result else ""),
                  f"the address {address}", 30)
        settled(page)
        return state()

    def expect(ok: bool, what: str, st: dict) -> None:
        steps.append({"step": what, "ok": bool(ok), "address": st["address"], "values": st["values"][:2],
                      "result": st["result"]})
        if not ok:
            faults.append(f"{what}: {st}")

    def load(search: str) -> dict:
        page.call("Page.navigate", url=f"{base}/{search}")
        page.wait(f"{RESULT_JS} !== '' && document.querySelector('#dcf-tornado .main-svg') !== null",
                  "the DCF card", 120)
        settled(page)
        return state()

    start = f"?ticker={TICKER}"
    try:
        s0 = load(start)
        expect(s0["address"] == start, "a load writes nothing into the address", s0)
        shots = [s0]
        for i, k in enumerate(("g", "m")):
            page.js(f"document.querySelectorAll('#dcf-card-box [role=slider]')[{i}].focus(); true")
            arrow(page, "ArrowRight")
            page.wait(f"new URLSearchParams(window.location.search).has({json.dumps(k)})"
                      f" && {RESULT_JS} !== {json.dumps(shots[-1]['result'])}", f"{k} in the address", 30)
            settled(page)
            shots.append(state())
            expect(shots[-1]["entries"] == shots[-2]["entries"] + 1 and k + "=" in shots[-1]["summary"],
                   f"moving slider {i + 1} adds {k} to the address and the summary link, one history entry",
                   shots[-1])
        s1 = shots[1]
        for want, what in ((s1, "Back restores the sliders before the second move"),
                           (s0, "Back again restores the defaults")):
            page.js("history.back(); true")
            st = settle(want["address"], want["result"])
            expect(st["values"] == want["values"], what, st)
        page.js("history.forward(); true")
        st = settle(s1["address"], s1["result"])
        expect(st["values"] == s1["values"], "Forward restores the first move", st)
        st = load(s1["address"])
        expect(st["values"] == s1["values"] and st["result"] == s1["result"] and not st["note"],
               "a reload keeps the valuation", st)
        # A move and at once another tab: the address follows, the tab stays.
        page.js("document.querySelectorAll('#dcf-card-box [role=slider]')[1].focus(); true")
        arrow(page, "ArrowRight")
        page.js("[...document.querySelectorAll('#main-tab a, #main-tab button')]"
                ".find(e => e.innerText.trim() === 'Learn').click(); true")
        page.wait("new URLSearchParams(window.location.search).has('m')", "m in the address", 30)
        settled(page)
        st = state()
        expect(page.js("document.getElementById('learn-view').offsetParent !== null"),
               "a move followed at once by another tab leaves that tab open", st)
        st = load(start + "&g=0.9")
        expect(st["values"] == s0["values"] and "g=0.9" in st["note"] and "range" in st["note"],
               "an out-of-range value is left out with a note", st)
    except RuntimeError as e:
        expect(False, str(e), state())
    return {"steps": steps, "faults": faults}


# ------------------------------------------------------------------ the overview and its loading

TILE_JS = r"""(() => {
  const e = document.activeElement, s = getComputedStyle(e);
  return {tile: e.dataset.tile || null, target: e.dataset.target || null, title: e.title || '',
          text: e.innerText.trim().replace(/\s+/g, ' ').slice(0, 80),
          ring: s.outlineStyle !== 'none' ? parseFloat(s.outlineWidth) : 0};
})()"""

SAID_JS = r"""(() => {
  const live = document.getElementById('company-loading');
  window.__edSaid = []; window.__edBusy = 0;
  new MutationObserver(() => window.__edSaid.push(live.textContent))
    .observe(live, {childList: true, characterData: true, subtree: true});
  new MutationObserver(() => { window.__edBusy = Math.max(window.__edBusy,
      document.querySelectorAll('#company-view [aria-busy="true"]').length); })
    .observe(document.getElementById('company-view'), {subtree: true, attributes: true, attributeFilter: ['aria-busy']});
  return {role: live.getAttribute('role'), live: live.getAttribute('aria-live')};
})()"""


def overview_walk(page: Page) -> dict:
    """Part 7 of the module docstring."""
    faults, tiles = [], []
    page.js("[...document.querySelectorAll('#company-sections a.ed-sections-link')]"
            ".filter(a => a.checkVisibility()).at(-1).focus(); true")
    for want in ("close", "revenue", "margin", "return", "fcf", "pe", "value"):
        tab_key(page)
        t = page.js(TILE_JS)
        if t["tile"] != want:
            faults.append(f"Tab reached {t}, not the tile '{want}'")
            break
        if t["ring"] < 2:
            faults.append(f"the tile '{want}' shows a {t['ring']} px focus ring")
        enter(page)
        time.sleep(1.5)
        there = page.js("(() => { const r = document.activeElement.getBoundingClientRect();"
                        " return {id: document.activeElement.id, top: r.top, bottom: r.bottom}; })()")
        ok = there["id"] == t["target"] and there["top"] < 900 and there["bottom"] > 0
        if not ok:
            faults.append(f"Enter on the tile '{want}' put the focus on #{there['id']} at {there['top']:.0f} px, "
                          f"not #{t['target']}")
        tiles.append({**t, "moved_to": there["id"], "ok": ok})
        page.js(f"document.querySelector('#overview [data-tile={want}]').focus(); true")
    region = page.js(SAID_JS)
    slash(page)
    type_query(page, "JPM")
    down(page)
    enter(page)
    company_shown(page, "JPM", "JPMORGAN")
    said, busy = page.js("window.__edSaid"), page.js("window.__edBusy")
    if region != {"role": "status", "live": "polite"}:
        faults.append(f"#company-loading is {region}, not a polite status")
    if said != ["Loading JPM.", "JPMORGAN CHASE & CO (JPM) is loaded."]:
        faults.append(f"the live region said {said}")
    if not busy:
        faults.append("no section turned aria-busy while JPM loaded")
    return {"tiles": tiles, "said": said, "busy_sections": busy, "faults": faults}


# ------------------------------------------------------------------ the navbar search

SEARCH_STATE_JS = r"""(() => {
  const box = document.getElementById('nav-search');
  const panel = document.getElementById('nav-search-panel');
  const opts = [...document.querySelectorAll('#nav-search-list [role=option]')];
  const active = box.getAttribute('aria-activedescendant');
  return {focused: document.activeElement === box, value: box.value,
          role: box.getAttribute('role'), expanded: box.getAttribute('aria-expanded'),
          controls: box.getAttribute('aria-controls'), active: active,
          active_ticker: active ? JSON.parse(active).ticker : null,
          selected: opts.filter(o => o.getAttribute('aria-selected') === 'true').map(o => JSON.parse(o.id).ticker),
          open: panel.classList.contains('is-open') && getComputedStyle(panel).visibility === 'visible',
          options: opts.map(o => JSON.parse(o.id).ticker),
          status: document.getElementById('nav-search-status').innerText,
          empty: (panel.querySelector('.ed-search-empty:not([hidden])') || {}).innerText || '',
          address: window.location.search,
          tab: (document.querySelector('#main-tab .nav-link.active') || {}).innerText,
          company: (document.getElementById('company-meta') || {}).innerText || ''};
})()"""


def key(page: Page, name: str, code: str, vk: int, text: str | None = None) -> None:
    for kind in ("rawKeyDown", "char", "keyUp") if text else ("rawKeyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=name, code=code, windowsVirtualKeyCode=vk,
                  **({"text": text} if kind == "char" else {}))
    time.sleep(0.15)


def slash(page: Page) -> None:
    key(page, "/", "Slash", 191, "/")


def down(page: Page) -> None:
    key(page, "ArrowDown", "ArrowDown", 40)


def up(page: Page) -> None:
    key(page, "ArrowUp", "ArrowUp", 38)


def enter(page: Page) -> None:
    key(page, "Enter", "Enter", 13, "\r")


def escape(page: Page) -> None:
    key(page, "Escape", "Escape", 27)


def search_state(page: Page) -> dict:
    return page.js(SEARCH_STATE_JS)


def type_query(page: Page, text: str) -> dict:
    """Type into the focused box and wait for the server's answer."""
    page.call("Input.insertText", text=text)
    page.wait("document.getElementById('nav-search-status').innerText.includes("
              f"{json.dumps(text)})", f"the matches for {text!r}", 30)
    time.sleep(0.6)     # the popup's opening transition
    return search_state(page)


def company_shown(page: Page, ticker: str, name_start: str) -> None:
    page.wait(f"window.location.search === {json.dumps('?ticker=' + ticker)}"
              " && (document.getElementById('company-meta') || {}).innerText"
              f" && document.getElementById('company-meta').innerText.toUpperCase().includes({json.dumps(name_start)})",
              f"{ticker} in the Company view", 60)
    settled(page)


def search_walk(page: Page) -> dict:
    """The navbar search by keyboard alone (part 4 of the module docstring)."""
    faults, steps = [], []

    def expect(ok: bool, what: str, state: dict) -> None:
        steps.append({"step": what, "ok": bool(ok), "state": {k: state.get(k) for k in (
            "focused", "expanded", "active_ticker", "options", "status", "address", "tab")}})
        if not ok:
            faults.append(f"{what}: {state}")

    open_tab(page, "Screener", TABS[0][1])
    page.js("document.activeElement && document.activeElement.blur(); document.body.focus(); true")
    slash(page)
    st = search_state(page)
    expect(st["focused"] and st["value"] == "", "'/' on the page focuses the empty search box", st)
    expect(st["role"] == "combobox" and st["controls"] == "nav-search-list" and st["expanded"] == "false",
           "the box is a collapsed combobox controlling the list", st)
    st = type_query(page, "bank")
    expect(st["open"] and st["expanded"] == "true" and st["options"] == ["BAC", "BNY", "C", "COF", "JPM", "WFC"],
           "'bank' opens the list of the six banks", st)
    expect(st["status"] == "6 companies match \u201cbank\u201d.", "the live region gives the count", st)
    expect(st["active"] is None, "no option is active before an arrow key", st)
    for _ in range(3):
        down(page)
    st = search_state(page)
    expect(st["active_ticker"] == "C" and st["selected"] == ["C"], "three down arrows make C active", st)
    up(page)
    st = search_state(page)
    expect(st["active_ticker"] == "BNY", "the up arrow moves back to BNY", st)
    for _ in range(3):
        down(page)
    st = search_state(page)
    expect(st["active_ticker"] == "JPM", "three more down arrows reach JPM", st)
    enter(page)
    try:
        company_shown(page, "JPM", "JPMORGAN")
        st = search_state(page)
        expect(st["tab"] == "Company" and st["address"] == "?ticker=JPM" and not st["open"]
               and st["value"] == "", "Enter opens JPM in the Company view, ?ticker=JPM in the address", st)
    except RuntimeError as e:
        expect(False, f"Enter opens JPM: {e}", search_state(page))

    # Escape closes the list; the down arrow opens it again; Enter takes the
    # first match when none is active.
    slash(page)
    st = type_query(page, "coca")
    expect(st["options"] == ["KO"] and st["open"], "'coca' lists KO", st)
    escape(page)
    time.sleep(0.6)
    st = search_state(page)
    expect(not st["open"] and st["expanded"] == "false" and st["focused"],
           "Escape closes the list and keeps the focus in the box", st)
    down(page)
    time.sleep(0.6)
    st = search_state(page)
    expect(st["open"] and st["active_ticker"] == "KO", "the down arrow opens it again on KO", st)
    enter(page)
    try:
        company_shown(page, "KO", "COCA")
        expect(True, "Enter opens KO, ?ticker=KO", search_state(page))
    except RuntimeError as e:
        expect(False, f"Enter opens KO: {e}", search_state(page))

    # Back returns to the company before (JPM), forward to KO again.
    page.js("history.back(); true")
    try:
        company_shown(page, "JPM", "JPMORGAN")
        expect(True, "Back returns to JPM", search_state(page))
    except RuntimeError as e:
        expect(False, f"Back returns to JPM: {e}", search_state(page))
    page.js("history.forward(); true")
    try:
        company_shown(page, "KO", "COCA")
        expect(True, "Forward returns to KO", search_state(page))
    except RuntimeError as e:
        expect(False, f"Forward returns to KO: {e}", search_state(page))

    # No match: a message in the popup and the live region, no options.
    slash(page)
    st = type_query(page, "qqqq")
    expect(st["options"] == [] and st["expanded"] == "false" and st["open"]
           and st["empty"].startswith("No company matches") and st["status"] == st["empty"],
           "'qqqq' shows the no-match message", st)
    escape(page)
    return {"steps": steps, "faults": faults}


def search_axe(page: Page, theme: str) -> dict:
    """axe-core over the navbar with the list open, then with the message."""
    out = {}
    for query, what in (("bank", "list open"), ("qqqq", "no match")):
        page.js("document.activeElement && document.activeElement.blur(); document.body.focus(); true")
        slash(page)
        page.js("document.getElementById('nav-search').select(); true")
        st = type_query(page, query)
        if not st["open"]:
            raise RuntimeError(f"the search popup did not open for {query!r}: {st}")
        res = page.js("axe.run(document.getElementById('navbar'), {resultTypes: ['violations']})"
                      ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,"
                      " nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 5), count: v.nodes.length})))")
        out[f"{what} {theme}"] = res
        escape(page)
    # Leave a fresh page (empty box, the focus start at the top) for the
    # checks that follow; the theme is kept (the switch saved it).
    page.call("Page.reload")
    page.wait("document.getElementById('main-tab') !== null"
              " && document.documentElement.getAttribute('data-ed-theme-ready') === '1'", "the app", 120)
    time.sleep(2.0)
    return out


# ------------------------------------------------------------------ the first paint's theme

# Runs before any of the page's own scripts: records the theme, the body's
# background and the time at the first animation frame, which comes before
# the first paint, and the first paint's time.
FIRST_FRAME_JS = r"""
window.__edFirst = null;
requestAnimationFrame(() => {
  const d = document.documentElement;
  window.__edFirst = {theme: d.getAttribute('data-bs-theme'),
                      source: d.getAttribute('data-ed-theme-source'),
                      body_background: document.body ? getComputedStyle(document.body).backgroundColor : null,
                      at: performance.now()};
});
"""
FIRST_PAINT_JS = ("(() => { const p = performance.getEntriesByType('paint')"
                  ".find(e => e.name === 'first-paint'); return p ? p.startTime : null; })()")


def rgb(hex_colour: str) -> str:
    h = hex_colour.lstrip("#")
    return "rgb({}, {}, {})".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


def system_theme_check(page: Page, base: str) -> dict:
    """Part 6 of the module docstring."""
    sys.path.insert(0, str(ROOT / "src"))
    from equity_desk.views.theme import colour
    faults, runs = [], {}
    page.call("Page.enable")        # scripts added below run only with the Page domain on
    script = page.call("Page.addScriptToEvaluateOnNewDocument", source=FIRST_FRAME_JS)["identifier"]

    def load(scheme: str) -> dict:
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
        page.call("Page.navigate", url=f"{base}/?ticker={TICKER}")
        page.wait("window.__edFirst && document.getElementById('theme-light') !== null",
                  "the app's first frame", 120)
        page.wait("document.documentElement.getAttribute('data-ed-theme-ready') === '1'", "the switch", 60)
        time.sleep(1.0)
        first = page.js("window.__edFirst")
        first["first_paint"] = page.js(FIRST_PAINT_JS)
        first["switch_light"] = page.js("document.getElementById('theme-light').checked")
        first["theme_after_load"] = page.js("document.documentElement.getAttribute('data-bs-theme')")
        return first

    try:
        page.call("Page.navigate", url=f"{base}/?ticker={TICKER}")
        page.wait("document.getElementById('main-tab') !== null", "the app", 120)
        for scheme in ("dark", "light"):
            page.js("localStorage.clear(); true")
            r = load(scheme)
            runs[f"system {scheme}, nothing saved"] = r
            want_bg = rgb(colour(scheme, "surface"))
            if r["theme"] != scheme or r["source"] != "system":
                faults.append(f"system {scheme}: the first frame had theme {r['theme']} ({r['source']})")
            if r["body_background"] != want_bg:
                faults.append(f"system {scheme}: the first frame's body was {r['body_background']}, not {want_bg}")
            if r["first_paint"] is not None and r["at"] > r["first_paint"]:
                faults.append(f"system {scheme}: the first frame ({r['at']:.0f} ms) came after the first paint")
            if r["switch_light"] != (scheme == "light") or r["theme_after_load"] != scheme:
                faults.append(f"system {scheme}: after load the switch says light={r['switch_light']}, "
                              f"the page {r['theme_after_load']}")
        # The switch wins once used: on a light system, switch to dark and reload.
        page.click("#theme-light")
        page.wait("document.documentElement.getAttribute('data-bs-theme') === 'dark'", "the dark theme", 30)
        saved = page.js("localStorage.getItem('ed-theme')")
        r = load("light")
        r["saved"] = saved
        runs["system light, dark chosen with the switch"] = r
        if saved != "dark" or r["theme"] != "dark" or r["source"] != "saved" or r["switch_light"]:
            faults.append(f"the switch's choice (dark) did not win over a light system on reload: {r}")
        # ... and the other way round.
        page.click("#theme-light")
        page.wait("document.documentElement.getAttribute('data-bs-theme') === 'light'", "the light theme", 30)
        r = load("dark")
        runs["system dark, light chosen with the switch"] = r
        if r["theme"] != "light" or not r["switch_light"]:
            faults.append(f"the switch's choice (light) did not win over a dark system on reload: {r}")
    finally:
        page.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
        page.js("localStorage.clear(); true")
        page.call("Emulation.setEmulatedMedia", features=[])
    return {"runs": runs, "faults": faults}


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-a11y-"))
    seed_watchlist(tmp / "watchlists.sqlite")
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    report: dict = {"run": None, "axe_version": None, "axe": {}, "tab_order": {}, "keyboard_walk": None,
                    "address_walk": None, "overview_walk": None, "search_axe": {}, "search_walk": None, "system_theme": None}
    failed = False
    try:
        url = f"{base}/?ticker={TICKER}"
        page = first_page(cdp)
        watch_callbacks(page)
        set_width(page, 1280)
        theme_check = system_theme_check(page, base)
        report["system_theme"] = theme_check
        for name, r in theme_check["runs"].items():
            print(f"first frame, {name}: {r['theme']} ({r.get('source')}), body {r['body_background']}, "
                  f"frame at {r['at']:.0f} ms, first paint at {r['first_paint']}")
        for f in theme_check["faults"]:
            failed = True
            print("  fault: " + f)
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
            for name, found in search_axe(page, theme).items():
                bad = [v for v in found if v["impact"] in FAILING]
                report["search_axe"][f"navbar search, {name}"] = {
                    "violations": len(found), "serious_or_critical": len(bad),
                    "by_rule": {v["id"]: v["impact"] for v in found}}
                print(f"axe navbar search, {name}: {len(found)} violations, "
                      f"{len(bad)} serious or critical")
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

        owalk = overview_walk(page)
        report["overview_walk"] = owalk
        print(f"overview walk: {sum(t['ok'] for t in owalk['tiles'])} links reached by Tab and followed by Enter; "
              f"{owalk['busy_sections']} sections busy while JPM loaded; the live region said {owalk['said']}")
        for f in owalk["faults"]:
            failed = True
            print("  fault: " + f)

        swalk = search_walk(page)
        report["search_walk"] = swalk
        print(f"search walk: {sum(s['ok'] for s in swalk['steps'])} of {len(swalk['steps'])} steps passed")
        for s in swalk["steps"]:
            print(f"  {'ok  ' if s['ok'] else 'FAIL'} {s['step']}")
        for f in swalk["faults"]:
            failed = True
            print("  fault: " + f)

        awalk = address_walk(page, base)
        report["address_walk"] = awalk
        print(f"address walk: {sum(s['ok'] for s in awalk['steps'])} of {len(awalk['steps'])} steps passed")
        for s in awalk["steps"]:
            print(f"  {'ok  ' if s['ok'] else 'FAIL'} {s['step']}")
        for f in awalk["faults"]:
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
