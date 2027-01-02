"""Layout check of the Company view in headless Chrome, at phone, tablet and
desktop widths, in both themes.

The same harness as scripts/a11y_check.py (the app on a free port, headless
Chrome over the DevTools protocol). For KO (a DCF), JPM (a bank: the residual
income card) and BRK-B (an insurer with two share classes) the Company view
is loaded at 375, 768 and 1280 px, and in the dark and the light theme it
fails (exit code 1) on:

1. overflow: any shown element that reaches past the left or right edge of
   the page, unless a box between it and the page clips or scrolls it (a
   wide table scrolls inside its own box; that box itself must fit), or the
   page scrolling sideways at all;
2. a chart wider than its card: every shown Plotly chart's drawing must lie
   inside the card (or the section) that holds it (a chart inside a box
   that scrolls sideways, a watchlist sparkline or the Trends card's income
   flow, is left to rule 1);
3. small text: any shown text, the charts' SVG text included, under the
   --ed-text-xs token (12 px);
4. the section menu: Enter on each of its shown links must move the keyboard
   focus to the section it names, scroll that section to the screen under
   the sticky menu and mark the link aria-current; the menu must stay at the
   top of the screen;
5. touch: at 375 px (touch emulated), every slider of the DCF or residual
   income card must have a track at least --ed-touch-target high and a
   handle at least --ed-touch-thumb wide, and no two sliders' tracks may
   overlap;
6. reduced motion: with prefers-reduced-motion emulated, a section link must
   jump (the page at the section 50 ms after Enter, and still there 600 ms
   later) and the view's fade-in animation must be off; without it the same
   link scrolls smoothly (recorded, not a fault).

The Watchlist tab, opened on a list of stocks, ETFs and crypto written
before the app starts, is checked for rules 1 to 3 at the same widths in
both themes, with its Risk card's charts inside the card; and its two
charts must carry the design system's transition, none with
prefers-reduced-motion emulated.

The Crypto tab is checked for rules 1 to 3 in the same way, twice: without
CoinGecko figures, as on a fresh clone (the chart and the message), and on a
copy of the warehouse with the made-up answers of the tests (the supply table
and the gap chart); scripts/crypto_warehouse.py makes both copies.

Then, without reloading, each company's page is narrowed from 1280 to 375 px
and widened again, and the charts must still fit their cards (they redraw
at their card's width, assets/charts.js) and lay out compactly at 375 px.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/layout_check.py               # needs Google Chrome
    python scripts/layout_check.py --shots       # also writes docs/screenshots/company-{375,1280}-*.png

Writes results/layout.json with what was measured and prints each fault.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import (CHROME_CANDIDATES, WATCHLIST_READY_JS, Page, first_page,  # noqa: E402
                                 open_watchlist_tab, seed_watchlist, start_app,
                                 start_chrome)
from crypto_warehouse import made_up, without  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "layout.json"
SHOTS = ROOT / "docs" / "screenshots"
TICKERS = ("KO", "JPM", "BRK-B")
WIDTHS = (375, 768, 1280)
THEMES = ("dark", "light")
HEIGHT = 900
SLACK = 1.0          # px: sub-pixel rounding of the layout

# True once the Company view of `ticker` has drawn: the view shown, its
# company line written, the valuation card filled and every shown chart drawn,
# with no callback still running.
READY_JS = r"""((ticker) => {
  const view = document.getElementById('company-view');
  if (!view || !view.checkVisibility()) return false;
  if (window.location.search !== '?ticker=' + ticker) return false;
  const meta = document.getElementById('company-meta');
  if (!meta || !meta.innerText) return false;
  if (!document.querySelector('#dcf-result dl, #ri-result p')) return false;
  if (document.querySelector('[data-dash-is-loading="true"]')) return false;
  const graphs = [...view.querySelectorAll('.dash-graph')].filter(g => g.checkVisibility());
  return graphs.length > 0 && graphs.every(g => g.querySelector('.main-svg'));
})"""

# Everything the checks need, measured in one pass. Plotly's text-measuring
# SVG (#js-plotly-tester) is parked off screen by Plotly itself and never
# shown, so it is left out.
MEASURE_JS = r"""((view) => {
  const html = document.documentElement;
  const vw = html.clientWidth;
  const rootPx = parseFloat(getComputedStyle(html).fontSize);
  const tok = n => parseFloat(getComputedStyle(html).getPropertyValue('--ed-' + n)) * rootPx;
  const seen = el => el.checkVisibility({visibilityProperty: true});
  const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  const clipper = el => {
    for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
      if (getComputedStyle(e).overflowX !== 'visible') return e;
    }
    return null;
  };
  const overflow = [];
  for (const el of document.body.querySelectorAll('*')) {
    if (el.closest('#js-plotly-tester') || !seen(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    if (r.right > vw + 1 || r.left < -1) {
      if (clipper(el)) continue;
      overflow.push({el: name(el), left: r.left, right: r.right});
    }
  }
  const charts = [];
  for (const gd of document.querySelectorAll('#' + view + ' .js-plotly-plot')) {
    if (!seen(gd)) continue;
    const svg = gd.querySelector('.main-svg');
    // A chart in a table that scrolls sideways (the watchlist's sparklines),
    // or in the income flow's box that scrolls sideways so the Sankey keeps
    // its labels, is clipped by that box, which rule 1 checks; it is not
    // measured here.
    if (gd.closest('.table-responsive, .income-flow-scroll')) continue;
    const box = gd.closest('.card, .ed-section');
    if (!svg || !box) continue;
    const s = svg.getBoundingClientRect(), b = box.getBoundingClientRect();
    const legend = gd._fullLayout && gd._fullLayout.showlegend ? gd._fullLayout.legend.orientation : null;
    const ticks = gd._fullLayout ? Object.keys(gd._fullLayout).filter(k => /^[xy]axis\d*$/.test(k))
      .map(k => gd._fullLayout[k]).filter(a => a.tickmode === 'auto' && a.type !== 'category')
      .map(a => a.nticks || 0) : [];
    charts.push({chart: (gd.closest('.dash-graph') || gd).id, box: name(box), left: s.left, right: s.right,
                 width: s.width, box_left: b.left, box_right: b.right, legend: legend, nticks: ticks});
  }
  const minText = tok('text-xs');
  const small = {};
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n, texts = 0;
  while ((n = walker.nextNode())) {
    if (!n.nodeValue.trim()) continue;
    const el = n.parentElement;
    if (!el || el.closest('script, style, #js-plotly-tester') || !seen(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    texts += 1;
    const size = parseFloat(getComputedStyle(el).fontSize);
    if (size < minText - 0.01) {
      const key = name(el) + ' in ' + ((el.closest('[id]') || {}).id || 'page') + ' at ' + size + 'px';
      small[key] = small[key] || {el: key, size: size, text: n.nodeValue.trim().slice(0, 40), count: 0};
      small[key].count += 1;
    }
  }
  return {width: vw, scroll_width: html.scrollWidth, min_text_px: minText, texts: texts,
          overflow: overflow, charts: charts, small_text: Object.values(small)};
})"""

SLIDERS_JS = r"""(() => {
  const html = document.documentElement;
  const rootPx = parseFloat(getComputedStyle(html).fontSize);
  const tok = n => parseFloat(getComputedStyle(html).getPropertyValue('--ed-' + n)) * rootPx;
  const out = [];
  for (const thumb of document.querySelectorAll('#dcf-card-box [role=slider], #ri-card-box [role=slider]')) {
    if (!thumb.checkVisibility()) continue;
    const root = thumb.closest('.dash-slider-root');
    const t = thumb.getBoundingClientRect(), r = root.getBoundingClientRect();
    out.push({label: (document.getElementById(thumb.getAttribute('aria-labelledby')) || {}).innerText || '',
              thumb_w: t.width, thumb_h: t.height, track_top: r.top + scrollY,
              track_bottom: r.bottom + scrollY, track_h: r.height,
              touch_action: getComputedStyle(root).touchAction});
  }
  return {sliders: out, target_px: tok('touch-target'), thumb_px: tok('touch-thumb')};
})()"""

LINKS_JS = r"""[...document.querySelectorAll('#company-sections a.ed-sections-link')]
  .filter(a => a.checkVisibility()).map(a => ({target: a.dataset.target, text: a.innerText.trim()}))"""

AFTER_LINK_JS = r"""((target) => {
  const t = document.getElementById(target);
  const menu = document.getElementById('company-sections').getBoundingClientRect();
  const link = document.querySelector('#company-sections a[data-target="' + target + '"]');
  const r = t.getBoundingClientRect();
  return {focused: document.activeElement === t, active: document.activeElement.id || document.activeElement.tagName,
          top: r.top, bottom: r.bottom, menu_top: menu.top, menu_bottom: menu.bottom,
          current: link.getAttribute('aria-current'), viewport: innerHeight,
          at_bottom: Math.ceil(scrollY + innerHeight) >= document.documentElement.scrollHeight - 2,
          address: location.search + location.hash};
})"""


# ------------------------------------------------------------------ the rules, on what was measured

def overflow_faults(m: dict) -> list[str]:
    """Part 1 of the module docstring."""
    faults = []
    if m["scroll_width"] > m["width"] + SLACK:
        faults.append(f"the page scrolls sideways: {m['scroll_width']} px wide in a {m['width']} px window")
    for o in m["overflow"]:
        faults.append(f"{o['el']} runs past the page: {o['left']:.0f} to {o['right']:.0f} px "
                      f"in a {m['width']} px window")
    return faults


def chart_faults(m: dict) -> list[str]:
    """Part 2: every chart inside its card."""
    return [f"chart #{c['chart']} is {c['width']:.0f} px wide, from {c['left']:.0f} to "
            f"{c['right']:.0f} px, outside its {c['box']} ({c['box_left']:.0f} to {c['box_right']:.0f} px)"
            for c in m["charts"]
            if c["left"] < c["box_left"] - SLACK or c["right"] > c["box_right"] + SLACK]


def compact_faults(m: dict, narrow: bool) -> list[str]:
    """At a phone width every legend is in rows and no auto axis has more
    than 5 ticks (assets/charts.js); at a wider one the figure's own layout
    is back (no limit is checked there)."""
    if not narrow:
        return []
    out = []
    for c in m["charts"]:
        if c["legend"] not in (None, "h"):
            out.append(f"chart #{c['chart']} keeps a vertical legend at {m['width']} px")
        if any(t == 0 or t > 5 for t in c["nticks"]):
            out.append(f"chart #{c['chart']} has an axis with nticks {c['nticks']} at {m['width']} px")
    return out


def text_faults(m: dict) -> list[str]:
    """Part 3: no text under the token minimum."""
    return [f"{s['count']} text(s) at {s['size']:g} px, under {m['min_text_px']:g} px: {s['el']} "
            f"('{s['text']}')" for s in m["small_text"]]


def link_faults(link: dict, after: dict) -> list[str]:
    """Part 4, for one link: focus on the section, the section on screen under
    the menu (or the page at its end), the link marked, the menu at the top."""
    out = []
    what = f"section link '{link['text']}'"
    if not after["focused"]:
        out.append(f"{what}: focus went to {after['active']}, not #{link['target']}")
    on_screen = after["top"] < after["viewport"] and after["bottom"] > after["menu_bottom"]
    under_menu = after["top"] >= after["menu_bottom"] - SLACK - 1 and after["top"] <= after["menu_bottom"] + 40
    if not on_screen or not (under_menu or after["at_bottom"]):
        out.append(f"{what}: the section's top is at {after['top']:.0f} px, the menu ends at "
                   f"{after['menu_bottom']:.0f} px")
    if after["current"] != "true":
        out.append(f"{what}: the link is not marked aria-current")
    if abs(after["menu_top"]) > SLACK:
        out.append(f"{what}: the menu is at {after['menu_top']:.0f} px, not stuck to the top")
    if "#" in after["address"]:
        out.append(f"{what}: the address became {after['address']}")
    return out


def slider_faults(s: dict) -> list[str]:
    """Part 5: finger-size tracks and handles, no two tracks overlapping."""
    out = []
    if not s["sliders"]:
        return ["no slider is shown on the DCF or residual income card"]
    for x in s["sliders"]:
        if x["track_h"] < s["target_px"] - SLACK:
            out.append(f"slider '{x['label']}': track {x['track_h']:.0f} px high, under {s['target_px']:g}")
        if min(x["thumb_w"], x["thumb_h"]) < s["thumb_px"] - SLACK:
            out.append(f"slider '{x['label']}': handle {x['thumb_w']:.0f} x {x['thumb_h']:.0f} px, "
                       f"under {s['thumb_px']:g}")
        if x["touch_action"] != "pan-y":
            out.append(f"slider '{x['label']}': touch-action {x['touch_action']}, so a vertical swipe "
                       "on it does not scroll the page")
    ordered = sorted(s["sliders"], key=lambda x: x["track_top"])
    for a, b in zip(ordered, ordered[1:]):
        if b["track_top"] < a["track_bottom"] - SLACK:
            out.append(f"sliders '{a['label']}' and '{b['label']}' overlap")
    return out


# ------------------------------------------------------------------ driving the browser

def set_width(page: Page, width: int) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=HEIGHT,
              deviceScaleFactor=1, mobile=width < 768)
    page.call("Emulation.setTouchEmulationEnabled", enabled=width < 768, maxTouchPoints=5)
    time.sleep(0.5)


def settle(page: Page, seconds: float = 1.5) -> None:
    """Wait for the charts' redraw at a new width (assets/charts.js waits
    120 ms after the last resize) and for any transition."""
    time.sleep(seconds)


def load(page: Page, base: str, ticker: str) -> None:
    page.call("Page.navigate", url=f"{base}/?ticker={ticker}")
    page.wait(f"{READY_JS}({json.dumps(ticker)})", f"the Company view of {ticker}", 180)
    settle(page, 2.5)


def set_theme(page: Page, theme: str, ticker: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}", f"the {theme} theme", 30)
        time.sleep(0.5)
        page.wait(f"{READY_JS}({json.dumps(ticker)})", "the charts in the new theme", 120)
    settle(page, 2.0)


def enter(page: Page) -> None:
    for kind in ("rawKeyDown", "char", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                  windowsVirtualKeyCode=13, **({"text": "\r"} if kind == "char" else {}))


def walk_links(page: Page) -> tuple[list[dict], list[str]]:
    """Enter on each shown section link, as a keyboard user would."""
    steps, faults = [], []
    page.js("window.scrollTo(0, 0); true")
    time.sleep(0.3)
    for link in page.js(LINKS_JS):
        page.js(f"document.querySelector('#company-sections a[data-target=\"{link['target']}\"]').focus(); true")
        enter(page)
        # A smooth scroll takes a few hundred ms; reduced motion none.
        end = time.time() + 5
        while True:
            time.sleep(0.4)
            after = page.js(f"{AFTER_LINK_JS}({json.dumps(link['target'])})")
            f = link_faults(link, after)
            if not f or time.time() > end:
                break
        steps.append({"link": link["text"], "target": link["target"], "top": round(after["top"]),
                      "menu_bottom": round(after["menu_bottom"]), "focused": after["focused"],
                      "current": after["current"]})
        faults += f
    return steps, faults


def motion_check(page: Page) -> tuple[dict, list[str]]:
    """Part 6: the last shown link, without and then with reduced motion."""
    out, faults = {}, []
    target = page.js(LINKS_JS)[-1]["target"]
    for mode in ("no-preference", "reduce"):
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": mode}])
        page.js("window.scrollTo({top: 0, behavior: 'instant'}); true")
        time.sleep(0.5)
        page.js(f"document.querySelector('#company-sections a[data-target=\"{target}\"]').focus(); true")
        enter(page)
        time.sleep(0.05)
        early = page.js("scrollY")
        time.sleep(0.6 if mode == "reduce" else 1.5)
        late = page.js("scrollY")
        out[mode] = {"target": target, "scroll_after_50ms": round(early), "scroll_settled": round(late),
                     "view_animation": page.js("getComputedStyle(document.getElementById('company-view'))"
                                               ".animationName")}
    page.call("Emulation.setEmulatedMedia", features=[])
    r = out["reduce"]
    if abs(r["scroll_after_50ms"] - r["scroll_settled"]) > SLACK or r["scroll_settled"] == 0:
        faults.append(f"with reduced motion the link to #{target} scrolled from {r['scroll_after_50ms']} "
                      f"to {r['scroll_settled']} px instead of jumping")
    if r["view_animation"] != "none":
        faults.append(f"with reduced motion the view still animates ({r['view_animation']})")
    return out, faults


def shot(page: Page, path: Path) -> None:
    data = page.call("Page.captureScreenshot", format="png")["data"]
    path.write_bytes(base64.b64decode(data))
    print(f"  wrote {path.relative_to(ROOT)}")


def screenshots(page: Page, base: str) -> None:
    """KO at 375 px on the DCF card (the menu stuck at the top, DCF marked)
    and at 1280 px on the DuPont and quality cards side by side, both themes."""
    for theme in THEMES:
        for width, target in ((375, "dcf-card"), (1280, "dupont-card")):
            set_width(page, width)
            load(page, base, "KO")
            set_theme(page, theme, "KO")
            page.js(f"document.querySelector('#company-sections a[data-target=\"{target}\"]').click(); true")
            time.sleep(1.5)
            page.js("document.activeElement && document.activeElement.blur(); true")
            time.sleep(0.5)
            shot(page, SHOTS / f"company-{width}-{theme}.png")


def open_watchlist(page: Page, base: str) -> None:
    page.call("Page.navigate", url=f"{base}/")
    page.wait("document.getElementById('main-tab') !== null", "the app", 120)
    open_watchlist_tab(page)
    settle(page, 2.0)


def set_watchlist_theme(page: Page, theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}", f"the {theme} theme", 30)
        time.sleep(0.5)
        page.wait(WATCHLIST_READY_JS, "the risk charts in the new theme", 120)
    settle(page, 2.0)


# The figures' transition as Plotly holds it, for the reduced-motion check.
TRANSITIONS_JS = r"""['wl-corr', 'wl-drawdown'].map(id => {
  const gd = document.querySelector('#' + id + ' .js-plotly-plot');
  return {chart: id, duration: gd && gd.layout.transition ? gd.layout.transition.duration : null};
})"""


def watchlist_motion(page: Page, base: str) -> tuple[dict, list[str]]:
    """The Risk card's charts animate on the design system's duration, and
    not at all with prefers-reduced-motion emulated (set before the page
    loads, when the app reads it)."""
    out, faults = {}, []
    for mode in ("no-preference", "reduce"):
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": mode}])
        open_watchlist(page, base)
        out[mode] = {"transitions": page.js(TRANSITIONS_JS),
                     "view_animation": page.js("getComputedStyle(document.getElementById('watchlist-view'))"
                                               ".animationName")}
    page.call("Emulation.setEmulatedMedia", features=[])
    for t in out["reduce"]["transitions"]:
        if t["duration"] != 0:
            faults.append(f"with reduced motion #{t['chart']} still has a {t['duration']} ms transition")
    for t in out["no-preference"]["transitions"]:
        if not t["duration"]:
            faults.append(f"#{t['chart']} has no transition without reduced motion")
    if out["reduce"]["view_animation"] != "none":
        faults.append(f"with reduced motion the Watchlist view still animates ({out['reduce']['view_animation']})")
    return out, faults


CRYPTO_PAIR = "ETHUSDT"      # the pair with a figure that is not available
# The Crypto tab drawn: without CoinGecko figures the message, with them the
# table and the gap chart.
CRYPTO_READY_JS = {
    "no figures": "document.querySelector('#crypto-chart .main-svg') !== null"
                  " && document.querySelector('#crypto-supply ol') !== null"
                  " && !document.querySelector('[data-dash-is-loading=\"true\"]')",
    "made-up figures": "document.querySelector('#crypto-chart .main-svg') !== null"
                       " && document.querySelector('#crypto-gap .main-svg') !== null"
                       " && document.querySelector('#crypto-supply-table .na-value') !== null"
                       " && !document.querySelector('[data-dash-is-loading=\"true\"]')"}


def crypto_pages(page: Page, base: str, state: str, report: dict) -> list[str]:
    """The Crypto tab in one state at the three widths, in both themes."""
    found, ready = [], CRYPTO_READY_JS[state]
    for width in WIDTHS:
        set_width(page, width)
        page.call("Page.navigate", url=f"{base}/?crypto={CRYPTO_PAIR}")
        page.wait(ready, f"the Crypto tab, {state}", 120)
        settle(page, 2.0)
        for theme in THEMES:
            if page.js("document.documentElement.dataset.bsTheme") != theme:
                page.click("#theme-light")
                page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                          f"the {theme} theme", 30)
                time.sleep(0.5)
                page.wait(ready, "the crypto charts in the new theme", 60)
            settle(page, 2.0)
            key = f"Crypto, {state} {width} {theme}"
            faults = check_page(page, key, width, report, "crypto-view")
            r = report[key]
            print(f"{key:36}: {r['texts_checked']} texts, {r['charts']} charts "
                  f"(widest {r['widest_chart_px']} px), {len(faults)} faults")
            found += faults
    return found


def check_page(page: Page, key: str, width: int, report: dict,
               view: str = "company-view") -> list[str]:
    m = page.js(f"{MEASURE_JS}({json.dumps(view)})")
    faults = overflow_faults(m) + chart_faults(m) + compact_faults(m, width < 768) + text_faults(m)
    report[key] = {"texts_checked": m["texts"], "charts": len(m["charts"]),
                   "widest_chart_px": round(max((c["width"] for c in m["charts"]), default=0)),
                   "scroll_width": m["scroll_width"], "faults": faults}
    return faults


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shots", action="store_true", help="also write the screenshots under docs/screenshots")
    ap.add_argument("--tickers", nargs="*", default=list(TICKERS))
    args = ap.parse_args()
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-layout-"))
    seed_watchlist(tmp / "watchlists.sqlite")
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive",
           "EQUITY_DESK_DB": str(without(tmp / "without.duckdb"))}
    filled_env = {**env, "EQUITY_DESK_DB": str(made_up(tmp / "made_up.duckdb"))}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    report: dict = {"run": None, "pages": {}, "links": {}, "sliders": {}, "motion": {}, "resize": {},
                    "watchlist": {}, "watchlist_motion": None, "crypto": {}}
    failed = False
    filled = None

    def fail(faults: list[str]) -> None:
        nonlocal failed
        for f in faults:
            failed = True
            print("  fault: " + f)

    try:
        page = first_page(cdp)
        report["run"] = {
            "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                     text=True).stdout.strip(),
            "uncommitted_changes": bool(subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                capture_output=True, text=True).stdout.strip()),
            "browser": page.call("Browser.getVersion")["product"],
            "tickers": args.tickers, "widths": list(WIDTHS), "themes": list(THEMES)}
        for ticker in args.tickers:
            for width in WIDTHS:
                set_width(page, width)
                load(page, base, ticker)
                for theme in THEMES:
                    set_theme(page, theme, ticker)
                    key = f"{ticker} {width} {theme}"
                    faults = check_page(page, key, width, report["pages"])
                    r = report["pages"][key]
                    print(f"{key:18}: {r['texts_checked']} texts, {r['charts']} charts "
                          f"(widest {r['widest_chart_px']} px), {len(faults)} faults")
                    fail(faults)
                steps, faults = walk_links(page)
                report["links"][f"{ticker} {width}"] = {"steps": steps, "faults": faults}
                print(f"{ticker} {width} px: {len(steps)} section links, {len(faults)} faults")
                fail(faults)
                if width < 768:
                    s = page.js(SLIDERS_JS)
                    faults = slider_faults(s)
                    report["sliders"][f"{ticker} {width}"] = {"sliders": len(s["sliders"]), "faults": faults}
                    print(f"{ticker} {width} px: {len(s['sliders'])} sliders, {len(faults)} faults")
                    fail(faults)
                    motion, faults = motion_check(page)
                    report["motion"][f"{ticker} {width}"] = {**motion, "faults": faults}
                    print(f"{ticker} {width} px: reduced motion {motion['reduce']}, smooth "
                          f"{motion['no-preference']}, {len(faults)} faults")
                    fail(faults)
            # The same page made narrow and wide again: the charts follow.
            for width in (375, 1280):
                set_width(page, width)
                settle(page, 2.5)
                key = f"{ticker} 1280 -> {width}" if width == 375 else f"{ticker} 375 -> 1280"
                faults = check_page(page, key, width, report["resize"])
                r = report["resize"][key]
                print(f"resized {key}: {r['charts']} charts (widest {r['widest_chart_px']} px), "
                      f"{len(faults)} faults")
                fail(faults)
        # The Watchlist tab with its Risk card, at the same widths and themes.
        for width in WIDTHS:
            set_width(page, width)
            open_watchlist(page, base)
            for theme in THEMES:
                set_watchlist_theme(page, theme)
                key = f"Watchlist {width} {theme}"
                faults = check_page(page, key, width, report["watchlist"], "watchlist-view")
                r = report["watchlist"][key]
                print(f"{key:22}: {r['texts_checked']} texts, {r['charts']} charts "
                      f"(widest {r['widest_chart_px']} px), {len(faults)} faults")
                fail(faults)
        set_width(page, 375)
        motion, faults = watchlist_motion(page, base)
        report["watchlist_motion"] = {**motion, "faults": faults}
        print(f"Watchlist motion: {motion['no-preference']['transitions']} -> reduced "
              f"{motion['reduce']['transitions']}, {len(faults)} faults")
        fail(faults)
        fail(crypto_pages(page, base, "no figures", report["crypto"]))
        filled, filled_base = start_app(filled_env, tmp / "filled.log")
        fail(crypto_pages(page, filled_base, "made-up figures", report["crypto"]))
        if args.shots:
            screenshots(page, base)
    finally:
        browser.terminate()
        for a in (app, filled):
            if a is not None:
                a.terminate()
                a.wait(10)
        browser.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)
    report["passed"] = not failed
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}; {'passed' if not failed else 'FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
