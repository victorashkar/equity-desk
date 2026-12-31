"""Loading and empty states in headless Chrome: a delayed callback must show a
skeleton and then the content, and every empty state must show when triggered.

The same harness as scripts/a11y_check.py. Every answer to a Dash callback is
held back HOLD ms in the browser (window.fetch is wrapped before the page's own
scripts run), so what a reader sees on a slow machine can be looked at:

1. loading: the Company view of KO and JPM at 1280 px and KO at 375 px, and
   the Screener. While the answers are held, every shown part a callback fills
   (.ed-load, views/loading.py) must say aria-busy="true", keep its content
   hidden and show a skeleton with a size. Once they are in, every part must
   say aria-busy="false", have content and no skeleton. The layout shift from
   the first paint to the last part is added up as the browser reports it
   (PerformanceObserver, 'layout-shift'): at most MAX_SHIFT, the limit web.dev
   calls good;
2. refresh: with the page loaded, a slow change of the statement tab must
   bring the statement's skeleton back, and a slow change of the indicators
   must keep the old chart on screen, both with aria-busy="true" until the
   answer is in;
3. failure: with the band's callback answered by an error, its box must say
   that the part did not load, and stop saying it is busy;
4. motion: the skeleton moves, and stands still under prefers-reduced-motion;
5. empty states: a header search and a Library search with no hits, a screen no
   company passes (its button must bring all companies back), no watchlist, an
   empty watchlist, and a company without a figure (Berkshire Hathaway's
   operating margin) must each say what is missing, why and what to do next.

    pip install -e ".[shots]"
    python scripts/states_check.py              # needs Google Chrome
    python scripts/states_check.py --before     # and the shift of the code before the redesign

--before also loads the same pages of the commit before the redesign
(capture_redesign.BEFORE_COMMIT, which needs the full git history) under the
same delay, to compare the layout shift. Writes results/states.json.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_redesign import BEFORE_COMMIT, app_env, source_of  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, Page, first_page, start_app, start_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "states.json"
HOLD = 500               # ms each callback's answer is held
MAX_SHIFT = 0.1          # cumulative layout shift: "good" at web.dev/articles/cls
HEIGHT = 900
LOADS = {"KO 1280": ("/?ticker=KO", 1280, "company-view"), "KO 375": ("/?ticker=KO", 375, "company-view"),
         "JPM 1280": ("/?ticker=JPM", 1280, "company-view"), "Screener 1280": ("/", 1280, "screener-view")}
IDLE = "!document.querySelector('[data-dash-is-loading=\"true\"]')"

# Before the page's scripts: hold every callback's answer __hold ms, answer the
# one named in __fail with an error, and add up the layout shifts.
HOOK_JS = """(() => {
  window.__hold = %d; window.__fail = %s; window.__shift = 0; window.__open = 0; window.__last = 0;
  const send = window.fetch;
  window.fetch = function (input, init) {
    const url = String((input && input.url) || input);
    if (!url.includes('_dash-update-component')) return send.apply(this, arguments);
    const body = String((init && init.body) || '');
    window.__open += 1;
    const done = (r) => { window.__open -= 1; window.__last = performance.now(); return r; };
    const answer = window.__fail && body.includes('"output":"' + window.__fail + '"')
      ? Promise.resolve(new Response('{}', {status: 500})) : send.apply(this, arguments);
    return answer.then((r) => new Promise((ok) => setTimeout(() => ok(done(r)), window.__hold)));
  };
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) if (!e.hadRecentInput) window.__shift += e.value;
  }).observe({type: 'layout-shift', buffered: true});
})();"""
# No answer outstanding for a second (a chain of callbacks sends the next at once).
QUIET_JS = f"{IDLE} && window.__open === 0 && window.__last > 0 && performance.now() - window.__last > 1000"

# Every shown part a callback fills, as the page has it now.
PARTS_JS = """((view) => [...document.querySelectorAll('#' + view + ' .ed-load')]
  .filter((b) => b.checkVisibility()).map((b) => {
    const part = b.firstElementChild, bones = b.querySelector(':scope > .ed-skel');
    const r = bones.getBoundingClientRect();
    return {part: part.id, state: b.dataset.load, busy: b.getAttribute('aria-busy'),
            skeleton: bones.checkVisibility() && r.width > 0 && r.height > 0,
            content: getComputedStyle(part).visibility !== 'hidden', filled: part.childNodes.length > 0,
            text: bones.classList.contains('ed-skel-text'),
            height: Math.round(b.getBoundingClientRect().height)};
  }))"""
EMPTY_JS = """((root) => {
  const e = [...document.querySelectorAll(root + ' .ed-empty')].find((x) => x.checkVisibility());
  if (!e) return null;
  const text = (c) => (e.querySelector('.ed-empty-' + c) || {}).innerText || '';
  return {what: text('what'), why: text('why'), next: text('next'), button: text('action')};
})"""


# ------------------------------------------------------------------ the rules, on what was read

def pending_faults(parts: list[dict]) -> list[str]:
    """Part 1 while the answers are held."""
    if not parts:
        return ["no part of the view has a loading state"]
    return [f"#{p['part']} while loading: {p}" for p in parts
            if not (p["busy"] == "true" and p["skeleton"] and not p["content"])]


def ready_faults(parts: list[dict]) -> list[str]:
    """Part 1 once every answer is in. A line of text may stay empty: the
    callback had nothing to note."""
    return [f"#{p['part']} after loading: {p}" for p in parts
            if not (p["state"] == "ready" and p["busy"] == "false" and p["content"]
                    and not p["skeleton"] and (p["filled"] or p["text"]))]


def shift_faults(shift: float) -> list[str]:
    return [] if shift <= MAX_SHIFT else [f"a layout shift of {shift:.4f}, over {MAX_SHIFT}"]


def empty_faults(state: dict | None, *words: str) -> list[str]:
    """Part 5: what, why and next are there, and name what they should."""
    if not state:
        return ["no empty state is shown"]
    text = " ".join(state.values())
    return [f"the empty state has no '{k}'" for k in ("what", "why", "next") if not state[k].strip()] + [
        f"the empty state does not say {w!r}: {text}" for w in words if w not in text]


# ------------------------------------------------------------------ driving the browser

def visit(page: Page, base: str, path: str, width: int, hold: int = HOLD, fail: str | None = None) -> None:
    page.call("Page.enable")
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=HEIGHT, deviceScaleFactor=1,
              mobile=width < 768)
    page.call("Page.addScriptToEvaluateOnNewDocument", source=HOOK_JS % (hold, json.dumps(fail)))
    page.call("Page.navigate", url=base + path)
    page.wait("document.querySelectorAll('#main-tab .nav-link').length > 0", "the app", 60)


def quiet(page: Page) -> None:
    page.wait(QUIET_JS, "the callbacks to finish", 120)


def tab(page: Page, label: str) -> None:
    page.js("[...document.querySelectorAll('#main-tab a, #main-tab button')]"
            f".find(e => e.innerText.trim() === {json.dumps(label)}).click(); true")
    page.wait(f"document.getElementById('{label.lower()}-view').checkVisibility()", f"the {label} tab", 30)


def type_into(page: Page, selector: str, text: str) -> None:
    page.js(f"document.querySelector({json.dumps(selector)}).focus(); true")
    page.call("Input.insertText", text=text)


def press_enter(page: Page) -> None:
    for kind in ("rawKeyDown", "char", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                  windowsVirtualKeyCode=13, **({"text": "\r"} if kind == "char" else {}))


def parts(page: Page, view: str) -> list[dict]:
    return page.js(f"{PARTS_JS}({json.dumps(view)})")


def loading_run(page: Page, base: str, name: str) -> dict:
    """Part 1 for one page."""
    path, width, view = LOADS[name]
    visit(page, base, path, width)
    page.wait(f"{PARTS_JS}({json.dumps(view)}).length > 0", "the view", 30)
    held = parts(page, view)
    faults = pending_faults(held)
    quiet(page)
    page.wait(f"{PARTS_JS}({json.dumps(view)}).every(p => p.state === 'ready')", "every part", 30)
    done = parts(page, view)
    shift = page.js("window.__shift")
    faults += ready_faults(done) + shift_faults(shift)
    before = {p["part"]: p["height"] for p in held}
    moved = {p["part"]: [before[p["part"]], p["height"]] for p in done
             if p["part"] in before and abs(before[p["part"]] - p["height"]) > 1}
    return {"parts_loading": len(held), "parts_ready": len(done), "layout_shift": round(shift, 4),
            "parts_at_their_reserved_height": len(before.keys() & {p["part"] for p in done}) - len(moved),
            "reserved_and_final_height_px": moved, "faults": faults}


def before_run(page: Page, base: str, name: str) -> dict:
    """The same page of the code before the redesign: its layout shift."""
    path, width, _ = LOADS[name]
    visit(page, base, path, width)
    quiet(page)
    return {"layout_shift": round(page.js("window.__shift"), 4)}


def refresh_run(page: Page, base: str) -> dict:
    """Parts 2 and 4, on a loaded Company view."""
    visit(page, base, "/?ticker=KO", 1280, hold=0)
    quiet(page)
    faults, seen = [], {}

    def part(which: str) -> dict:
        return next(p for p in parts(page, "company-view") if p["part"] == which)

    page.js("window.__hold = 1500; document.getElementById('statement-tab-balance').click(); true")
    page.wait(f"{PARTS_JS}('company-view').find(p => p.part === 'statement').state === 'busy'",
              "the statement to be busy", 10)
    s = seen["statement"] = part("statement")
    if not (s["busy"] == "true" and s["skeleton"] and not s["content"]):
        faults.append(f"a slow change of statement: {s}")
    moving = ("getComputedStyle(document.querySelector('.ed-load-cover[data-load=busy] > .ed-skel'))"
              ".animationName")
    motion = {"no-preference": page.js(moving)}
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    motion["reduce"] = page.js(moving)
    page.call("Emulation.setEmulatedMedia", features=[])
    if motion["no-preference"] == "none" or motion["reduce"] != "none":
        faults.append(f"the skeleton's animation is {motion}")
    quiet(page)
    s = seen["statement after"] = part("statement")
    if s["busy"] != "false" or not s["content"] or "Total assets" not in page.js(
            "document.getElementById('statement').innerText"):
        faults.append(f"the balance sheet after its answer: {s}")

    page.js("document.querySelector('#indicators input').click(); true")
    page.wait(f"{PARTS_JS}('company-view').find(p => p.part === 'chart').state === 'busy'",
              "the chart to be busy", 10)
    s = seen["chart"] = part("chart")
    if not (s["busy"] == "true" and s["content"] and not s["skeleton"]):
        faults.append(f"a slow change of the indicators: {s}")
    quiet(page)
    s = seen["chart after"] = part("chart")
    if s["busy"] != "false":
        faults.append(f"the chart after its answer: {s}")
    return {"seen": seen, "skeleton_animation": motion, "faults": faults}


def failure_run(page: Page, base: str) -> dict:
    """Part 3."""
    visit(page, base, "/?ticker=KO", 1280, hold=0, fail="company-head.children")
    page.wait("document.querySelector('.ed-load-failed') !== null", "the failure message", 60)
    got = page.js("(() => { const p = document.querySelector('.ed-load-failed');"
                  " return {text: p.innerText, part: p.parentElement.firstElementChild.id,"
                  " busy: p.parentElement.getAttribute('aria-busy'), role: p.getAttribute('role')}; })()")
    ok = got["part"] == "company-head" and got["busy"] == "false" and "did not load" in got["text"]
    return {"shown": got, "faults": [] if ok else [f"a failed callback shows {got}"]}


def empty_run(page: Page, base: str) -> dict:
    """Part 5. The app starts with no watchlist."""
    out: dict = {"states": {}, "faults": []}

    def see(name: str, root: str, *words: str) -> None:
        try:
            page.wait(f"{EMPTY_JS}({json.dumps(root)}) !== null", name, 20)
        except RuntimeError:
            pass
        state = page.js(f"{EMPTY_JS}({json.dumps(root)})")
        out["states"][name] = state
        out["faults"] += [f"{name}: {f}" for f in empty_faults(state, *words)]

    visit(page, base, "/", 1280, hold=0)
    quiet(page)
    type_into(page, "#nav-search", "qqqq")
    see("header search with no hits", "#nav-search-panel", "No company matches", "qqqq")
    page.js("document.activeElement.blur(); true")

    roe = "[...document.querySelectorAll('#screener-view input')].find(e => e.id.includes('\"roe\"') && e.id.includes('scr-min'))"
    # A missing value never fails a filter unless such companies are dropped.
    page.js("document.querySelector('#scr-exclude-missing input').click(); true")
    page.js(f"{roe}.focus(); true")
    page.call("Input.insertText", text="99999")
    press_enter(page)
    see("a screen no company passes", "#scr-empty", "No company passes", "ROE at least", "Widen")
    if page.js("document.getElementById('scr-found').checkVisibility()"):
        out["faults"].append("the empty screen still shows its scatter and table")
    page.js("(document.querySelector('#scr-empty button') || document.body).click(); true")
    page.wait("document.getElementById('scr-found').checkVisibility()", "the cleared screen", 20)
    count = page.js("document.getElementById('scr-count').innerText")
    out["after_clearing_the_filters"] = count
    if not count.startswith("100 of 100") or page.js(f"{roe}.value") != "":
        out["faults"].append(f"clearing the filters left {count!r}")

    tab(page, "Watchlist")
    see("no watchlist", "#wl-table", "No watchlist yet", "Create")
    type_into(page, "#wl-name", "Mine")
    page.js("document.getElementById('wl-create').click(); true")
    page.wait("document.getElementById('wl-table').innerText.includes('Mine is empty')", "the new list", 20)
    see("an empty watchlist", "#wl-table", "Mine is empty", "press Add")

    tab(page, "Library")
    type_into(page, "#lib-query", "zzzzqqq")
    press_enter(page)
    page.wait("document.getElementById('lib-results').innerText.includes('No passage')", "the search", 20)
    see("a Library search with no hits", "#lib-results", "No passage shares a word", "Try other words")

    # A company without a figure: the band says so and why.
    page.call("Page.navigate", url=base + "/?ticker=BRK-B")
    tile = "document.querySelector('#company-kpis [data-figure=operating_margin]')"
    page.wait(f"{tile} !== null && document.getElementById('company-head').innerText.includes('BERKSHIRE')",
              "Berkshire Hathaway", 60)
    text = page.js(f"{tile}.innerText")
    out["states"]["a company without a figure"] = {"what": text, "why": page.js(f"{tile}.title")}
    if "not available" not in text or "does not tag operating income" not in text:
        out["faults"].append(f"Berkshire Hathaway's operating margin reads {text!r}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--before", action="store_true",
                    help="also measure the layout shift of the commit before the redesign")
    args = ap.parse_args()
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-states-"))
    apps = {}
    try:
        for side in ("after", "before") if args.before else ("after",):
            folder = tmp / side
            folder.mkdir()
            apps[side] = start_app(app_env(source_of(side, tmp), folder), folder / "app.log")

        def job(key: str, side: str, what, *extra) -> tuple[str, dict]:
            browser, cdp = start_chrome(chrome, tmp / f"chrome-{key.replace(' ', '-')}")
            try:
                return key, what(first_page(cdp), apps[side][1], *extra)
            finally:
                browser.terminate()
                browser.wait(10)

        # A few browsers at a time: more would slow the pages being measured.
        with ThreadPoolExecutor(min(4, max(2, (os.cpu_count() or 2) // 4))) as pool:
            jobs = [pool.submit(job, f"load {n}", "after", loading_run, n) for n in LOADS]
            jobs += [pool.submit(job, "refresh", "after", refresh_run),
                     pool.submit(job, "failure", "after", failure_run),
                     pool.submit(job, "empty", "after", empty_run)]
            if args.before:
                jobs += [pool.submit(job, f"before {n}", "before", before_run, n) for n in LOADS]
            done = dict(j.result() for j in jobs)
    finally:
        for app, _ in apps.values():
            app.terminate()
            app.wait(10)

    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()

    report = {
        "run": {"commit": git("rev-parse", "HEAD"),
                "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
                "callback_answers_held_ms": HOLD, "max_layout_shift": MAX_SHIFT},
        "loading": {n: done[f"load {n}"] for n in LOADS}, "refresh": done["refresh"],
        "failure": done["failure"], "empty": done["empty"],
        "before": {"commit": BEFORE_COMMIT, **{n: done[f"before {n}"] for n in LOADS}} if args.before else None}
    for n, r in report["loading"].items():
        was = f" (before the redesign {report['before'][n]['layout_shift']:.4f})" if args.before else ""
        print(f"{n:13}: {r['parts_loading']} parts loading, {r['parts_ready']} ready, "
              f"{r['parts_at_their_reserved_height']} at their reserved height; layout shift "
              f"{r['layout_shift']:.4f}{was}, {len(r['faults'])} faults")
    print(f"refresh: skeleton animation {report['refresh']['skeleton_animation']}, "
          f"{len(report['refresh']['faults'])} faults")
    print(f"failure: {report['failure']['shown']['text']!r}, {len(report['failure']['faults'])} faults")
    for n, s in report["empty"]["states"].items():
        print(f"empty, {n}: {s}")
    faults = [f for r in (*report["loading"].values(), report["refresh"], report["failure"], report["empty"])
              for f in r["faults"]]
    for f in faults:
        print("  fault: " + f)
    report["passed"] = not faults
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}; {'passed' if not faults else 'FAILED'}")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
