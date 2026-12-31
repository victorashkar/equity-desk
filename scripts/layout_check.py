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
   later) and the view's fade-in animation and the loading skeleton's must be
   off; without it the same link scrolls smoothly (recorded, not a fault);
7. tables: at 1280 px no table may be wider than its box, so no text is cut
   off at a card's edge; at 768 and 375 px a wider one must scroll in a box
   that takes the keyboard focus, has a name and fades the edge with more
   behind it. No cell may cut off its own text, nor be wider than the room
   beside the held first column, at any width;
8. the overview: six tiles and the close, each a link with its source in the
   hover to a section that is shown, inside the overview and in rows of 2, 3
   and 6 at 375, 768 and 1280 px;
9. loading: the height each section's skeleton holds against its height once
   its content is in. They may differ by TOLERANCE (15%) of the height, or
   TOLERANCE_PX (40 px) if that is more: the stored heights are measured with
   one machine's system font (scripts/measure_heights.py), and another's sets
   the same text wider or narrower;
10. the value tile: an arrow key on a DCF (or residual income) slider at 1280
   px must change the tile to the value the card prints, mark it 'Changed'
   and name the default; the browser's Back must restore the default and take the
   mark away.

The Watchlist tab, opened on a list of stocks, ETFs and crypto written
before the app starts, is checked for rules 1 to 3 at the same widths in
both themes, with its Risk card's charts inside the card; and its two
charts must carry the design system's transition, none with
prefers-reduced-motion emulated.

Then, without reloading, each company's page is narrowed from 1280 to 375 px
and widened again, and the charts must still fit their cards (they redraw
at their card's width, assets/charts.js) and lay out compactly at 375 px.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/layout_check.py               # needs Google Chrome
    python scripts/layout_check.py --shots       # also writes docs/screenshots/company-{375,1280}-*.png

Writes results/layout.json with what was measured and prints each fault. The
companies at each width and the Watchlist run side by side, each with its own
app and browser, on a machine with cores to spare (--jobs; one after another
in CI).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import (CHROME_CANDIDATES, WATCHLIST_READY_JS, Page, first_page,  # noqa: E402
                                 open_watchlist_tab, seed_watchlist, start_app,
                                 start_chrome)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "layout.json"
SHOTS = ROOT / "docs" / "screenshots"
TICKERS = ("KO", "JPM", "BRK-B")
WIDTHS = (375, 768, 1280)
THEMES = ("dark", "light")
WATCHLIST = "Watchlist"      # the parts of the run that are not a company
SHOTS_PART = "screenshots"
HEIGHT = 900
SLACK = 1.0          # px: sub-pixel rounding of the layout
TOLERANCE = 0.15     # of a section's height: a skeleton against its content
TOLERANCE_PX = 40.0
TILES_IN_A_ROW = {375: 2, 768: 3, 1280: 6}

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
  if (document.querySelector('[data-dash-is-loading="true"], #company-view [aria-busy="true"]')) return false;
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

# Runs from the start of every page: the last height each section had while
# aria-busy, against its height now (rule 9).
RECORD_JS = r"""(() => {
  const h = window.__edHeights = {};
  const look = () => {
    for (const el of document.querySelectorAll('#company-view [aria-busy]')) {
      if (!el.checkVisibility()) continue;
      const r = h[el.id] = h[el.id] || {skeleton: null, content: null};
      r[el.getAttribute('aria-busy') === 'true' ? 'skeleton' : 'content'] = el.getBoundingClientRect().height;
    }
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
})()"""

TABLES_JS = r"""(() => {
  const out = [];
  for (const t of document.querySelectorAll('#company-view table')) {
    if (!t.checkVisibility({visibilityProperty: true})) continue;
    const box = t.closest('.table-responsive, .chart-data-scroll') || t.parentElement;
    const card = t.closest('.card, .ed-section');
    // A section head may span the whole table (the projection's): not the held column.
    const first = [...t.querySelectorAll('tbody tr > :first-child')].find(c => c.colSpan === 1);
    const held = first && getComputedStyle(first).position === 'sticky' ? first.getBoundingClientRect().width : 0;
    const cut = [], broad = [];
    for (const c of t.querySelectorAll('th, td')) {
      if (c.scrollWidth > c.clientWidth + 1) cut.push(c.innerText.slice(0, 40));
      if (c.colSpan === 1 && c.previousElementSibling && c.getBoundingClientRect().width > box.clientWidth - held + 1)
        broad.push(c.innerText.slice(0, 40));
    }
    out.push({table: t.id || (card && card.id ? card.id + ': ' : '') +
                [...t.querySelectorAll('thead th')].map(h => h.innerText.trim()).join(' | ').slice(0, 60),
              box: box.clientWidth, over: box.scrollWidth - box.clientWidth,
              scrolls: ['auto', 'scroll'].includes(getComputedStyle(box).overflowX),
              focusable: box.tabIndex === 0, name: box.getAttribute('aria-label') || '',
              fades: 'edMore' in box.dataset || box.scrollLeft + box.clientWidth >= box.scrollWidth - 1,
              cut: cut.slice(0, 3), broad: broad.slice(0, 3)});
  }
  return out;
})()"""

OVERVIEW_JS = r"""(() => {
  const o = document.getElementById('overview').getBoundingClientRect();
  return [...document.querySelectorAll('#overview a.ed-jump')].map(a => {
    const r = a.getBoundingClientRect(), t = document.getElementById(a.dataset.target);
    const value = a.querySelector('.ed-tile-value, .ed-close-value'), note = a.querySelector('.ed-tile-note');
    return {tile: a.dataset.tile, target: a.dataset.target, shown: !!t && t.checkVisibility(), title: a.title,
            value: value ? value.innerText : '', note: note ? note.innerText.trim() : '', top: Math.round(r.top),
            inside: r.left >= o.left && r.right <= o.right && r.top >= o.top && r.bottom <= o.bottom,
            cut: a.scrollWidth > a.clientWidth + 1};
  });
})()"""

VALUE_JS = r"""(() => {
  const a = document.querySelector('#overview-value a.ed-tile');
  const dt = [...document.querySelectorAll('#dcf-result dt, #ri-result dt')]
    .find(d => d.checkVisibility() && /^(DCF|Residual income) value per share$/.test(d.innerText.trim()));
  const mark = a.querySelector('.ed-tile-changed');
  return {tile: a.querySelector('.ed-tile-value').innerText.trim(), note: a.querySelector('.ed-tile-note').innerText.trim(),
          mark: mark ? mark.innerText.trim() : '', card: dt ? dt.nextElementSibling.innerText.trim() : null};
})()"""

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


def table_faults(tables: list[dict], width: int) -> list[str]:
    """Part 7: no table text out of reach."""
    out = []
    for t in tables:
        what = f"table '{t['table']}'"
        if t["over"] > SLACK:
            # A scrolled table shows a cell whole only if it fits beside the held first column.
            if width >= 1200:
                out.append(f"{what} is {t['over']} px wider than its {t['box']} px box at {width} px")
            elif not t["scrolls"]:
                out.append(f"{what} is {t['over']} px wider than a box that does not scroll")
            else:
                if not t["focusable"] or not t["name"]:
                    out.append(f"{what} scrolls in a box without keyboard focus or a name")
                if not t["fades"]:
                    out.append(f"{what} hides columns and its edge does not fade")
            out += [f"{what}: the cell '{c}' is wider than the room beside the first column" for c in t["broad"]]
        out += [f"{what} cuts off '{c}'" for c in t["cut"]]
    return out


def overview_faults(tiles: list[dict], width: int) -> list[str]:
    """Part 8: the six tiles and the close."""
    out = []
    keys = [t["tile"] for t in tiles]
    if keys != ["close", "revenue", "margin", "return", "fcf", "pe", "value"]:
        out.append(f"the overview holds {keys}")
    for t in tiles:
        what = f"overview tile '{t['tile']}'"
        if not t["shown"]:
            out.append(f"{what} links to #{t['target']}, which is not shown")
        if not t["title"]:
            out.append(f"{what} has no source in its hover")
        if not t["value"] or (t["value"] == "not available" and not t["note"]):
            out.append(f"{what} prints '{t['value']}' without a reason")
        if not t["inside"] or t["cut"]:
            out.append(f"{what} runs out of the overview or cuts its text")
    rows: dict[int, int] = {}
    for t in tiles[1:]:
        rows[t["top"]] = rows.get(t["top"], 0) + 1
    if width in TILES_IN_A_ROW and set(rows.values()) != {TILES_IN_A_ROW[width]}:
        out.append(f"the tiles sit in rows of {list(rows.values())} at {width} px, not {TILES_IN_A_ROW[width]}")
    return out


def height_faults(heights: dict[str, dict]) -> list[str]:
    """Part 9: what a section moved the page by when its content arrived."""
    out = []
    for name, h in heights.items():
        if h["content"] is None:
            continue
        if h["skeleton"] is None:
            out.append(f"#{name} showed no skeleton")
            continue
        moved, allowed = abs(h["content"] - h["skeleton"]), max(TOLERANCE_PX, TOLERANCE * h["content"])
        if moved > allowed:
            out.append(f"#{name} went from {h['skeleton']:.0f} to {h['content']:.0f} px when its content "
                       f"arrived, more than {allowed:.0f} px")
    return out


def value_faults(before: dict, moved: dict, back: dict) -> list[str]:
    """Part 10: the value tile before a slider moved, after, and back."""
    out = []
    for when, v in (("at the default", before), ("after the slider moved", moved), ("back at the default", back)):
        if v["card"] is not None and v["tile"] != v["card"]:
            out.append(f"value tile {when}: {v['tile']}, the card prints {v['card']}")
    if before["mark"] or back["mark"]:
        out.append("value tile marked as changed at the default assumptions")
    if moved["mark"].lower() != "changed" or f"default {before['tile']}" not in moved["note"]:
        out.append(f"value tile not marked as changed from {before['tile']}: '{moved['mark']}', '{moved['note']}'")
    if moved["tile"] == before["tile"] != "not available" or back["tile"] != before["tile"]:
        out.append(f"value tile went {before['tile']}, {moved['tile']}, {back['tile']}")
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


def arrow(page: Page, key: str) -> None:
    for kind in ("rawKeyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                  windowsVirtualKeyCode={"ArrowLeft": 37, "ArrowRight": 39}[key])


def slider_moves_the_value(page: Page) -> tuple[dict, list[str]]:
    """Part 10: a real key on the first shown slider, then Back (a default
    may lie between two steps, so the opposite key need not restore it)."""
    before = page.js(VALUE_JS)
    out = {"before": before}
    page.js("[...document.querySelectorAll('#dcf-card-box [role=slider], #ri-card-box [role=slider]')]"
            ".find(e => e.checkVisibility()).focus(); true")
    for name, marked in (("moved", True), ("back", False)):
        if marked:
            arrow(page, "ArrowRight")
        else:
            page.wait("/&/.test(location.search)", "the slider in the address", 30)
            page.js("history.back(); true")
        page.wait(f"!!document.querySelector('#overview-value .ed-tile-changed') === {json.dumps(marked)}"
                  " && !document.querySelector('[data-dash-is-loading=\"true\"]')", f"the value tile {name}", 60)
        time.sleep(1.0)
        page.wait("!document.querySelector('[data-dash-is-loading=\"true\"]')", "the card's own value", 60)
        out[name] = page.js(VALUE_JS)
    return out, value_faults(before, out["moved"], out["back"])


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


# The animation a section's skeleton has, read by marking the overview busy.
SKELETON_JS = r"""(() => {
  const el = document.getElementById('overview'), was = el.getAttribute('aria-busy');
  el.setAttribute('aria-busy', 'true');
  const name = getComputedStyle(el, '::after').animationName;
  el.setAttribute('aria-busy', was);
  return name;
})()"""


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
                                               ".animationName"),
                     "skeleton_animation": page.js(SKELETON_JS)}
    page.call("Emulation.setEmulatedMedia", features=[])
    r = out["reduce"]
    if abs(r["scroll_after_50ms"] - r["scroll_settled"]) > SLACK or r["scroll_settled"] == 0:
        faults.append(f"with reduced motion the link to #{target} scrolled from {r['scroll_after_50ms']} "
                      f"to {r['scroll_settled']} px instead of jumping")
    if r["view_animation"] != "none":
        faults.append(f"with reduced motion the view still animates ({r['view_animation']})")
    if r["skeleton_animation"] != "none" or out["no-preference"]["skeleton_animation"] != "ed-wait":
        faults.append(f"the loading skeleton animates with {out['no-preference']['skeleton_animation']}, and "
                      f"with {r['skeleton_animation']} under reduced motion")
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


def check_page(page: Page, key: str, width: int, report: dict,
               view: str = "company-view") -> list[str]:
    m = page.js(f"{MEASURE_JS}({json.dumps(view)})")
    faults = overflow_faults(m) + chart_faults(m) + compact_faults(m, width < 768) + text_faults(m)
    extra = {}
    if view == "company-view":
        tables = page.js(TABLES_JS)
        faults += table_faults(tables, width) + overview_faults(page.js(OVERVIEW_JS), width)
        extra = {"tables": len(tables), "tables_that_scroll": sum(t["over"] > SLACK for t in tables)}
    report[key] = {"texts_checked": m["texts"], "charts": len(m["charts"]), **extra,
                   "widest_chart_px": round(max((c["width"] for c in m["charts"]), default=0)),
                   "scroll_width": m["scroll_width"], "faults": faults}
    return faults


def run_part(part: tuple[str, int | None]) -> tuple[dict, list[str]]:
    """One company at one width, the Watchlist, or the screenshots, with its
    own app and browser: (its part of the report, the lines to print)."""
    name, width = part
    chrome = next(c for c in CHROME_CANDIDATES if c and Path(c).exists())
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-layout-"))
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
    report: dict = {"pages": {}, "links": {}, "sliders": {}, "motion": {}, "resize": {}, "loading": {},
                    "value_tile": {}, "watchlist": {}, "watchlist_motion": None}
    lines: list[str] = []

    def say(text: str, faults: list[str]) -> None:
        lines.append(f"{text}, {len(faults)} faults")
        lines.extend("  fault: " + f for f in faults)

    try:
        page = first_page(cdp)
        page.call("Page.enable")
        page.call("Page.addScriptToEvaluateOnNewDocument", source=RECORD_JS)
        report["browser"] = page.call("Browser.getVersion")["product"]
        if name == WATCHLIST:
            check_watchlist(page, base, report, say)
        elif name == SHOTS_PART:
            screenshots(page, base)
        else:
            check_company(page, base, name, width, report, say)
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
    return report, lines


def check_company(page: Page, base: str, ticker: str, width: int, report: dict, say) -> None:
    set_width(page, width)
    load(page, base, ticker)
    heights = page.js("window.__edHeights")
    faults = height_faults(heights)
    moved = {k: round(abs(h["content"] - h["skeleton"])) for k, h in heights.items()
             if None not in (h["content"], h["skeleton"])}
    report["loading"][f"{ticker} {width}"] = {"sections": len(moved), "moved_px": moved, "faults": faults}
    say(f"{ticker} {width} px: {len(moved)} skeletons, the furthest from its content by "
        f"{max(moved.values(), default=0)} px", faults)
    for theme in THEMES:
        set_theme(page, theme, ticker)
        key = f"{ticker} {width} {theme}"
        faults = check_page(page, key, width, report["pages"])
        r = report["pages"][key]
        say(f"{key:18}: {r['texts_checked']} texts, {r['tables']} tables, {r['charts']} charts "
            f"(widest {r['widest_chart_px']} px)", faults)
    steps, faults = walk_links(page)
    report["links"][f"{ticker} {width}"] = {"steps": steps, "faults": faults}
    say(f"{ticker} {width} px: {len(steps)} section links", faults)
    if width < 768:
        s = page.js(SLIDERS_JS)
        faults = slider_faults(s)
        report["sliders"][f"{ticker} {width}"] = {"sliders": len(s["sliders"]), "faults": faults}
        say(f"{ticker} {width} px: {len(s['sliders'])} sliders", faults)
        motion, faults = motion_check(page)
        report["motion"][f"{ticker} {width}"] = {**motion, "faults": faults}
        say(f"{ticker} {width} px: reduced motion {motion['reduce']}, smooth {motion['no-preference']}", faults)
    if width >= 1200:
        value, faults = slider_moves_the_value(page)
        report["value_tile"][ticker] = {**value, "faults": faults}
        say(f"{ticker} {width} px: value tile {value['before']['tile']}, one step up "
            f"{value['moved']['tile']} ({value['moved']['note']})", faults)
    # The same page made narrow and wide again: the charts follow.
    if width != max(WIDTHS):
        return
    for width in (375, 1280):
        set_width(page, width)
        settle(page, 2.5)
        key = f"{ticker} 1280 -> {width}" if width == 375 else f"{ticker} 375 -> 1280"
        faults = check_page(page, key, width, report["resize"])
        r = report["resize"][key]
        say(f"resized {key}: {r['charts']} charts (widest {r['widest_chart_px']} px)", faults)


def check_watchlist(page: Page, base: str, report: dict, say) -> None:
    """The Watchlist tab with its Risk card, at the same widths and themes."""
    for width in WIDTHS:
        set_width(page, width)
        open_watchlist(page, base)
        for theme in THEMES:
            set_watchlist_theme(page, theme)
            key = f"Watchlist {width} {theme}"
            faults = check_page(page, key, width, report["watchlist"], "watchlist-view")
            r = report["watchlist"][key]
            say(f"{key:22}: {r['texts_checked']} texts, {r['charts']} charts "
                f"(widest {r['widest_chart_px']} px)", faults)
    set_width(page, 375)
    motion, faults = watchlist_motion(page, base)
    report["watchlist_motion"] = {**motion, "faults": faults}
    say(f"Watchlist motion: {motion['no-preference']['transitions']} -> reduced "
        f"{motion['reduce']['transitions']}", faults)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shots", action="store_true", help="also write the screenshots under docs/screenshots")
    ap.add_argument("--tickers", nargs="*", default=list(TICKERS))
    ap.add_argument("--jobs", type=int, default=max(1, min(9, (os.cpu_count() or 1) // 3)),
                    help="parts run side by side (default: a third of the cores, at most 9)")
    args = ap.parse_args()
    if not any(c and Path(c).exists() for c in CHROME_CANDIDATES):
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1

    def git(*cmd: str) -> str:
        return subprocess.run(["git", *cmd], cwd=ROOT, capture_output=True, text=True).stdout.strip()

    run = {"commit": git("rev-parse", "HEAD"),
           "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
           "browser": None, "tickers": args.tickers, "widths": list(WIDTHS), "themes": list(THEMES),
           "tolerance": {"share": TOLERANCE, "px": TOLERANCE_PX}}
    parts = [(t, w) for t in args.tickers for w in WIDTHS] + [(WATCHLIST, None)]
    if args.shots:
        parts.append((SHOTS_PART, None))
    report: dict = {"run": run}
    failed = False
    with ThreadPoolExecutor(args.jobs) as pool:
        for piece, lines in pool.map(run_part, parts):
            run["browser"] = piece.pop("browser")
            for k, v in piece.items():
                if isinstance(v, dict) and k != "watchlist_motion":
                    report.setdefault(k, {}).update(v)
                elif v is not None:
                    report[k] = v
            print("\n".join(lines), flush=True)
            failed = failed or any(x.startswith("  fault: ") for x in lines)
    report["passed"] = not failed
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}; {'passed' if not failed else 'FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
