"""Drive the running app in headless Chrome and save the 'Test this rule'
section of the Company view for Coca-Cola, in the dark and the light theme,
at 1280 px and 375 px (docs/rule-test-{dark,light}-{1280,375}.png). Then it
writes a rule in plain English for Citigroup, reads it back, runs it and saves
the top of the section down to the list of ideas (docs/own-rule-*.png): a refused
text names its word and cannot be run, and the run ends as version 4 of 4.

On the way it uses the controls and checks what they do: the RSI rule shows its
two level boxes, an emptied box names the setting, the 'Show data' tables open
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
OWN = ("C", "buy when RSI rises above 50, sell when RSI falls below 40 or the close is below the 50-day average")
READING = "(document.getElementById('wr-reading')?.innerText || '')"
IDEA = "(document.getElementById('wr-result')?.innerText || '')"
LIVE = "(document.getElementById('rb-live')?.innerText || '')"
DRAWN = "!!document.querySelector('#rb-equity .scatterlayer .trace')"
VERDICT = "(document.getElementById('rb-verdict')?.innerText || '')"
HOLDOUT = "(document.getElementById('rb-holdout')?.innerText || '')"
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


def clip(page: Page, last: str = "rule-test") -> dict:
    """The section from its top to the end of the element `last`."""
    r = page.js("(() => { const a = document.getElementById('rule-test').getBoundingClientRect();"
                f" const b = document.getElementById('{last}').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: b.bottom - a.y + 16}; })()")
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


def write_a_rule(page: Page, base: str) -> None:
    """The reader's own rule, from a refusal to the dropped idea."""
    symbol, text = OWN
    page.call("Page.navigate", url=f"{base}/?ticker={symbol}")
    page.wait(f"{LIVE}.startsWith('{symbol} on') && {DRAWN}", "the rule test", 60)

    def read(words: str) -> None:
        page.js("(() => { const i = document.getElementById('wr-text'); i.focus(); i.select(); return true; })()")
        page.call("Input.insertText", text=words)
        page.js("document.getElementById('wr-read').click()")
    off = "document.getElementById('wr-run').disabled"
    read("buy when VWAP is above the close, sell when RSI is above 70")
    page.wait(f"{READING}.includes(\"'vwap'\") && {off}", "the refusal", 20)
    read(text)
    page.wait(f"{READING}.startsWith('Read as:') && !{off}", "the sentence read back", 20)
    page.js("document.getElementById('wr-run').click()")
    page.wait(f"{IDEA}.includes('4 versions: dropped') && "
              "document.querySelectorAll('#wr-ideas-table tbody tr').length === 1", "the idea", 60)
    page.wait(f"{LIVE}.includes('Buy when the RSI(14)') && {VERDICT}.includes('Buy when the RSI(14)')",
              "the last version in the charts", 30)
    page.js("document.activeElement.blur()")


def shoot(page: Page, theme: str, width: int, name: str, last: str) -> tuple[bool, list[str]]:
    """One theme: axe-core on the section, then its picture."""
    page.js("(() => { const s = document.getElementById('theme-light');"
            f" if (s.checked !== {json.dumps(theme == 'light')}) s.click(); }})()")
    page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
              f"the {theme} theme", 30)
    time.sleep(2)
    faults = axe_faults(page)
    data = page.call("Page.captureScreenshot", format="png", clip=clip(page, last),
                     captureBeyondViewport=True)["data"]
    path = DOCS / f"{name}-{theme}-{width}.png"
    path.write_bytes(base64.b64decode(data))
    return bool(faults), [f"axe-core, {name}, {theme}, {width} px: "
                          f"{', '.join(faults) or 'no serious or critical fault'}",
                          f"wrote {path.relative_to(ROOT)}"]


WIDE = "document.documentElement.scrollWidth > window.innerWidth"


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
            bad, lines = shoot(page, theme, width, "rule-test", "rule-test")
            failed, out = failed or bad, out + lines
        wide = page.js(WIDE)
        out += [f"{width} px: page scrolls sideways {wide}", f"result: {page.js(LIVE)}",
                f"chance: {page.js(VERDICT)}", f"holdout: {page.js(HOLDOUT)[:120]}"]
        write_a_rule(page, base)
        for theme in ("dark", "light"):
            bad, lines = shoot(page, theme, width, "own-rule", "wr-block")
            failed, out = failed or bad, out + lines
        wider = page.js(WIDE)
        out += [f"{width} px, own rule: page scrolls sideways {wider}", f"idea: {page.js(IDEA)[:200]}"]
        return failed or bool(wide) or bool(wider), out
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
