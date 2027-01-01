"""Drive the running app in headless Chrome and save the 'Test this rule'
section of the Company view for Coca-Cola, in the dark and the light theme,
at 1280 px and 375 px (docs/rule-test-{dark,light}-{1280,375}.png), and its
last block, the range of one-year outcomes, on its own (docs/outcomes-*.png).

On the way it uses the controls and checks what they do: the RSI rule shows its
two level boxes, an emptied box names the setting, another block length and a 5%
drawdown limit redraw the range of outcomes, the 'Show data' tables open
and close, and the holdout opens on the button only, is cleared by another rule
and is labelled as no longer unseen the second time. In both themes it runs axe-core on the section (scripts/a11y_check.py runs it with
the tables open) and it checks that the page does not scroll sideways. The two
widths run side by side. Exits 1 on any fault.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/capture_rules_backtest.py     # needs Google Chrome
"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from a11y_check import AXE, FAILING  # noqa: E402
from capture_screenshots import (CHROME_CANDIDATES, Page, first_page,  # noqa: E402
                                 start_app, start_chrome)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (1280, 375)
TICKER = "KO"
LIVE = "(document.getElementById('rb-live')?.innerText || '')"
DRAWN = "!!document.querySelector('#rb-equity .scatterlayer .trace')"
VERDICT = "(document.getElementById('rb-verdict')?.innerText || '')"
HOLDOUT = "(document.getElementById('rb-holdout')?.innerText || '')"
YEARS = "(document.getElementById('rb-years-live')?.innerText || '')"
YEARS_BOX = "(document.getElementById('rb-years-box')?.innerText || '')"
SEAL = "(document.getElementById('rb-seal')?.innerText || '')"
PICK = """((box, value) => {
    const i = [...document.querySelectorAll(`#${box} input`)].find((e) => e.value === value);
    if (i && !i.checked) i.click();
    return !!i;
})"""

def type_into(page: Page, box: str, text: str) -> None:
    """Replace a box's value with the keyboard and press Enter, which is what
    sends a debounced number box."""
    page.js(f"(() => {{ const i = document.getElementById('{box}'); i.focus(); i.select();"
            " return true; })()")
    if text:
        page.call("Input.insertText", text=text)
    else:
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", type=kind, key="Backspace", code="Backspace",
                      windowsVirtualKeyCode=8)
    for kind in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", text="\r",
                  windowsVirtualKeyCode=13)


def axe_faults(page: Page) -> list[str]:
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    got = page.js("axe.run(document.getElementById('rule-test'), {resultTypes: ['violations']})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length})))")
    return [f"{v['id']} ({v['count']})" for v in got if v["impact"] in FAILING]


def clip(page: Page, part: str) -> dict:
    r = page.js(f"(() => {{ const a = document.getElementById('{part}').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def walk_the_controls(page: Page) -> None:
    """Each wait raises when the section does not answer as it should."""
    hidden = "document.getElementById('rb-rsi-low-col').offsetHeight === 0"
    page.wait(hidden, "no RSI boxes on the SMA rule", 30)
    page.js(PICK + "('rb-rule', 'rsi')")
    page.wait(f"!({hidden}) && {LIVE}.includes('RSI(14)')", "the RSI rule and its boxes", 20)
    page.js(PICK + "('rb-rule', 'sma')")
    page.wait(f"{hidden} && {LIVE}.includes('Close above')", "the SMA rule again", 20)
    type_into(page, "rb-cost-bps", "")
    page.wait(f"{LIVE}.startsWith('Cost per side must be')", "the emptied box named", 20)
    type_into(page, "rb-cost-bps", "10")
    page.wait(f"{LIVE}.includes('after costs') && {DRAWN}", "the result again", 20)
    for g in ("rb-equity", "rb-drawdown"):
        page.js(f"document.getElementById('{g}-summary').click()")
        page.wait(f"document.querySelectorAll('#{g}-details tbody tr').length > 1000",
                  f"the 'Show data' table of {g}", 20)
        page.js(f"document.getElementById('{g}-summary').click()")
    page.wait(f"{VERDICT}.includes('chance') && "
              "!!document.querySelector('#rb-chance .barlayer .trace')", "the chance test", 30)
    page.js("document.getElementById('rb-chance-summary').click()")
    page.wait("document.querySelectorAll('#rb-chance-details tbody tr').length >= 40",
              "the 'Show data' table of rb-chance", 20)
    page.js("document.getElementById('rb-chance-summary').click()")
    page.wait(f"{YEARS}.includes('the 20% drawdown limit') && "
              "document.querySelectorAll('#rb-years .barlayer .trace').length === 2",
              "the range of one-year outcomes", 30)
    first = page.js(YEARS)
    type_into(page, "rb-block", "63")
    page.wait(f"{YEARS_BOX}.includes('in blocks of 63') && {YEARS} !== {json.dumps(first)}",
              "another block length", 20)
    type_into(page, "rb-block", "")
    page.wait(f"{YEARS}.startsWith('Block length must be')", "the emptied block length named", 20)
    type_into(page, "rb-block", "21")
    page.wait(f"{YEARS} === {json.dumps(first)}", "the same figures from the same seed", 20)
    type_into(page, "rb-drawdown-pct", "5")
    page.wait(f"{YEARS}.includes('the 5% drawdown limit')", "another drawdown limit", 20)
    type_into(page, "rb-drawdown-pct", "20")
    page.wait(f"{YEARS} === {json.dumps(first)}", "the 20% limit again", 20)
    page.js("document.getElementById('rb-years-summary').click()")
    page.wait("document.querySelectorAll('#rb-years-details tbody tr').length > 20",
              "the 'Show data' table of rb-years", 20)
    page.js("document.getElementById('rb-years-summary').click()")
    page.wait(f"{SEAL}.includes('They have not been opened')", "the seal", 20)
    # Open it, change the rule (the result goes), come back and open it again.
    page.js("document.getElementById('rb-lock').click()")
    page.wait(f"{HOLDOUT}.startsWith('Unseen until now')", "the first opening", 30)
    page.js(PICK + "('rb-rule', 'macd')")
    page.wait(f"{HOLDOUT} === '' && {SEAL}.includes('opened once')", "the result cleared", 20)
    page.js(PICK + "('rb-rule', 'sma')")
    page.wait(f"{LIVE}.includes('Close above') && {VERDICT}.includes('Close above')",
              "the SMA rule again", 30)
    page.js("document.getElementById('rb-lock').click()")
    page.wait(f"{HOLDOUT}.startsWith('No longer unseen')", "the second opening labelled", 30)
    page.js("document.activeElement.blur()")


def capture(chrome: str, tmp: Path, width: int) -> tuple[bool, list[str]]:
    """One width in its own browser and app, so each starts with a sealed
    holdout: (fault found, what to print)."""
    out, failed = [], False
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / f"watchlists-{width}.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / f"rule_tests-{width}.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / f"app-{width}.log")
    browser, cdp = start_chrome(chrome, tmp / f"chrome-{width}")
    try:
        page = first_page(cdp)
        page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                  deviceScaleFactor=1, mobile=width < 768)
        page.call("Page.navigate", url=f"{base}/?ticker={TICKER}")
        page.wait(f"{LIVE}.startsWith('{TICKER} on') && {DRAWN}", "the rule test", 60)
        time.sleep(1)
        walk_the_controls(page)
        for theme in ("dark", "light"):
            page.js("(() => { const s = document.getElementById('theme-light');"
                    f" if (s.checked !== {json.dumps(theme == 'light')}) s.click(); }})()")
            page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                      f"the {theme} theme", 30)
            time.sleep(2)
            faults = axe_faults(page)
            out.append(f"axe-core, {theme}, {width} px: "
                       f"{', '.join(faults) or 'no serious or critical fault'}")
            failed |= bool(faults)
            for part, name in (("rule-test", "rule-test"), ("rb-outcomes", "outcomes")):
                data = page.call("Page.captureScreenshot", format="png", clip=clip(page, part),
                                 captureBeyondViewport=True)["data"]
                path = DOCS / f"{name}-{theme}-{width}.png"
                path.write_bytes(base64.b64decode(data))
                out.append(f"wrote {path.relative_to(ROOT)}")
        wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
        out += [f"{width} px: page scrolls sideways {wide}", f"result: {page.js(LIVE)}",
                f"chance: {page.js(VERDICT)}", f"outcomes: {page.js(YEARS)}", f"holdout: {page.js(HOLDOUT)[:120]}"]
        return failed or bool(wide), out
    finally:
        browser.terminate()
        browser.wait(10)
        app.terminate()
        app.wait(10)


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-rules-"))
    with ThreadPoolExecutor(len(WIDTHS)) as pool:
        results = list(pool.map(lambda w: capture(chrome, tmp, w), WIDTHS))
    for _, lines in results:
        print("\n".join(lines))
    return 1 if any(failed for failed, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
