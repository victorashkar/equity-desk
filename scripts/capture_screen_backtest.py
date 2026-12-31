"""Drive the running app in headless Chrome and save the 'Test this screen'
section of the Screener tab, in the dark and the light theme, at 1280 px and
375 px (docs/screen-test-{dark,light}-{1280,375}.png).

On the way it uses the controls and checks what they do: another multiple and
another frequency redraw the curves, an emptied cost box is named, the 'Show
data' tables open and close, and a chosen date fills the three thirds. In both
themes it runs axe-core on the section and it checks that the page does not
scroll sideways. The two widths run side by side. Exits 1 on any fault.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/capture_screen_backtest.py     # needs Google Chrome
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
LIVE = "(document.getElementById('sb-live')?.innerText || '')"
DRAWN = ("document.querySelectorAll('#sb-values .scatterlayer .trace').length === 4 && "
         "!!document.querySelector('#sb-gap .barlayer .trace')")
MEMBERS = "(document.getElementById('sb-members-line')?.innerText || '')"


def walk_the_controls(page: Page) -> None:
    """Each wait raises when the section does not answer as it should."""
    page.js(PICK + "('sb-multiple', 'ev_revenue')")
    page.wait(f"{LIVE}.startsWith('Ranked on EV/revenue, monthly')", "another multiple", 20)
    page.js(PICK + "('sb-frequency', 'yearly')")
    page.wait(f"{LIVE}.startsWith('Ranked on EV/revenue, yearly') && "
              f"{MEMBERS}.includes('2017-03-31')", "another frequency and its first date", 20)
    page.js(PICK + "('sb-multiple', 'pe')")
    page.js(PICK + "('sb-frequency', 'monthly')")
    page.wait(f"{LIVE}.startsWith('Ranked on P/E, monthly')", "the defaults again", 20)
    type_into(page, "sb-cost", "")
    page.wait(f"{LIVE}.startsWith('Cost per side must be')", "the emptied box named", 20)
    type_into(page, "sb-cost", "10")
    page.wait(f"{LIVE}.includes('after costs') && {DRAWN}", "the result again", 20)
    for graph, rows in (("sb-values", 118), ("sb-gap", 10)):
        page.js(f"document.getElementById('{graph}-summary').click()")
        page.wait(f"document.querySelectorAll('#{graph}-details tbody tr').length === {rows}",
                  f"the 'Show data' table of {graph}", 20)
        page.js(f"document.getElementById('{graph}-summary').click()")
    page.wait("document.querySelectorAll('#sb-members .ed-scroll-table').length === 3 && "
              "!!document.getElementById('sb-left-out')", "the three thirds", 20)
    page.js("document.activeElement.blur()")


def axe_faults(page: Page) -> list[str]:
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    got = page.js("axe.run(document.getElementById('screen-test'), {resultTypes: ['violations']})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length})))")
    return [f"{v['id']} ({v['count']})" for v in got if v["impact"] in FAILING]


def clip(page: Page) -> dict:
    r = page.js("(() => { const a = document.getElementById('screen-test').getBoundingClientRect();"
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
        page.call("Page.navigate", url=base)
        page.wait(f"{LIVE}.startsWith('Ranked on P/E') && {DRAWN}", "the screen test", 60)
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
            data = page.call("Page.captureScreenshot", format="png", clip=clip(page),
                             captureBeyondViewport=True)["data"]
            path = DOCS / f"screen-test-{theme}-{width}.png"
            path.write_bytes(base64.b64decode(data))
            out.append(f"wrote {path.relative_to(ROOT)}")
        wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
        out += [f"{width} px: page scrolls sideways {wide}", f"result: {page.js(LIVE)}"]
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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-screen-"))
    with ThreadPoolExecutor(len(WIDTHS)) as pool:
        results = list(pool.map(lambda w: capture(chrome, tmp, w), WIDTHS))
    for _, lines in results:
        print("\n".join(lines))
    return 1 if any(failed for failed, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
