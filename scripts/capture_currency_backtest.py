"""Drive the running app in headless Chrome and save the 'Test this score'
section of the Currencies tab, in the dark and the light theme, at 1280 px and
375 px (docs/score-test-{dark,light}-{1280,375}.png).

After the pictures it uses the controls and checks what they do: an emptied cost box is
named, another cost redraws the result and counts as another setting, and the
'Show data' tables open and close. It does not open the sealed months. In both
themes it runs axe-core on the section and it checks that the page does not
scroll sideways. The two widths run side by side. Exits 1 on any fault.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/capture_currency_backtest.py   # needs Google Chrome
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
from capture_rules_backtest import PICK, type_into  # noqa: E402
from capture_screenshots import (CHROME_CANDIDATES, Page, first_page,  # noqa: E402
                                 start_app, start_chrome)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (1280, 375)
VERDICT = "(document.getElementById('ct-verdict')?.innerText || '')"
BOX = "(document.getElementById('ct-box')?.innerText || '')"
SEALED = "(document.getElementById('ct-holdout')?.innerText || '')"
GRAPHS = ("ct-equity", "ct-drawdown", "ct-split", "ct-chance")
DRAWN = (f"{json.dumps(GRAPHS)}.every(id => document.querySelector('#' + id + ' .main-svg')) && "
         "document.querySelectorAll('#ct-chance .point').length > 10 && "
         "!!document.getElementById('ct-ledger-table') && "
         "document.getElementById('ct-year')?.offsetHeight > 0")
READY = f"{VERDICT}.startsWith('This result can') && {DRAWN}"


def walk_the_controls(page: Page) -> None:
    """Each wait raises when the section does not answer as it should. The
    sealed months stay sealed: the button is there and is not pressed."""
    type_into(page, "ct-cost-bps", "")
    page.wait(f"{VERDICT}.startsWith('Cost per side must be')", "the emptied box named", 20)
    type_into(page, "ct-cost-bps", "5")
    page.wait(f"{BOX}.includes('5 bps') && {BOX}.includes('10 bps')", "another cost and twice it", 30)
    type_into(page, "ct-cost-bps", "2")
    page.wait(f"{BOX}.includes('2 settings have been tried') && {READY}", "the defaults again", 30)
    for graph in GRAPHS:
        page.js(f"document.getElementById('{graph}-summary').click()")
        page.wait(f"document.querySelectorAll('#{graph}-details tbody tr').length > 8",
                  f"the 'Show data' table of {graph}", 20)
        page.js(f"document.getElementById('{graph}-summary').click()")
    page.wait("document.getElementById('ct-lock').checkVisibility()", "the button of the sealed months", 10)
    if page.js(SEALED):
        raise AssertionError("the sealed months were opened without a click")
    page.js("document.activeElement.blur()")


def axe_faults(page: Page) -> list[str]:
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    got = page.js("axe.run(document.getElementById('score-test'), {resultTypes: ['violations']})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length})))")
    return [f"{v['id']} ({v['count']})" for v in got if v["impact"] in FAILING]


def clip(page: Page) -> dict:
    r = page.js("(() => { const a = document.getElementById('score-test').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    return {**r, "scale": 1}


def capture(chrome: str, tmp: Path, width: int) -> tuple[bool, list[str]]:
    """One width in its own browser and app: (fault found, what to print)."""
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
        page.call("Page.navigate", url=f"{base}/?currency=JPY")
        # The ledger's year picker is drawn once it has been on screen.
        page.wait("!!document.getElementById('ct-ledger')", "the tab", 90)
        page.js("document.getElementById('ct-ledger').scrollIntoView()")
        page.wait(READY, "the score test", 90)
        for theme in ("dark", "light"):
            page.js("(() => { const s = document.getElementById('theme-light');"
                    f" if (s.checked !== {json.dumps(theme == 'light')}) s.click(); }})()")
            page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                      f"the {theme} theme", 30)
            time.sleep(2)
            page.wait(READY, f"the {theme} charts", 30)
            faults = axe_faults(page)
            out.append(f"axe-core, {theme}, {width} px: "
                       f"{', '.join(faults) or 'no serious or critical fault'}")
            failed |= bool(faults)
            data = page.call("Page.captureScreenshot", format="png", clip=clip(page),
                             captureBeyondViewport=True)["data"]
            path = DOCS / f"score-test-{theme}-{width}.png"
            path.write_bytes(base64.b64decode(data))
            out.append(f"wrote {path.relative_to(ROOT)}")
        # Last, since each setting tried changes the deflated ratio on the pictures.
        walk_the_controls(page)
        wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
        out += [f"{width} px: page scrolls sideways {wide}", f"result: {page.js(VERDICT)}"]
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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-score-"))
    with ThreadPoolExecutor(len(WIDTHS)) as pool:
        results = list(pool.map(lambda w: capture(chrome, tmp, w), WIDTHS))
    for _, lines in results:
        print("\n".join(lines))
    return 1 if any(failed for failed, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
