"""Drive the running app in headless Chrome and save the 'Currency risk ahead'
block of the Company view's Segments card for Amazon, in the dark and the light
theme, at 1280 and 375 px, as docs/positioning-{dark,light}-{1280,375}.png.

Picks "Geography" on the card's axis control, waits for both tables and the
chart, moves the slider with the keyboard (Right from 10% to 11%) and checks
that the table's column follows, chooses the yen and checks that the chart
does, and opens 'Show data'. At both widths and in both themes it runs
axe-core on the block and checks that the page does not scroll sideways.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_positioning.py        # needs Google Chrome
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from a11y_check import AXE, FAILING  # noqa: E402
from capture_currency import PICK, READY  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, Page, free_port, wait_http  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (1280, 375)
TICKER = "AMZN"
BLOCK = "document.getElementById('segment-exposure')"
DRAWN = ("!!document.querySelector('#seg-positions .main-svg .scatterlayer .trace')"
         " && !!document.querySelector('#segment-exposure-table tbody tr')"
         " && !!document.querySelector('#segment-positions-table tbody tr')")
MOVE_HEAD = "document.querySelector('#segment-exposure-table thead th:nth-child(4)').innerText"
SAID = "document.getElementById('segment-positions-summary').innerText"


def axe_faults(page: Page) -> list[str]:
    """axe-core's serious and critical violations inside the block."""
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    got = page.js(f"axe.run({BLOCK}, {{resultTypes: ['violations']}})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length})))")
    return [f"{v['id']} ({v['count']})" for v in got if v["impact"] in FAILING]


def press(page: Page, key: str, code: int) -> None:
    for kind in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=code)


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-positioning-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"), "EQUITY_DESK_ASSISTANT": "extractive"}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failed = False
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker={TICKER}"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait(READY, "the segment chart", 120)
            page.js(PICK + "('geography')")
            page.wait(DRAWN, "both tables and the chart", 60)
            page.wait(f"!!{BLOCK}.querySelector('[role=slider]')", "the slider", 30)
            for theme in ("dark", "light"):
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(theme == 'light')}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                page.js("window.scrollTo(0, 0)")      # the section bar would cover the block
                time.sleep(2)
                clip = page.js(f"(() => {{ const a = {BLOCK}.getBoundingClientRect();"
                               " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY,"
                               " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 8,"
                               " scale: 1}; })()")
                path = DOCS / f"positioning-{theme}-{width}.png"
                path.write_bytes(base64.b64decode(page.call(
                    "Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)["data"]))
                faults = axe_faults(page)
                print(f"wrote {path.relative_to(ROOT)}; axe-core: "
                      f"{', '.join(faults) or 'no serious or critical fault'}")
                failed |= bool(faults)
            wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
            print(f"{width} px: page scrolls sideways {wide}")
            failed |= bool(wide)
        label = page.js("(() => { const t = document.querySelector('#segment-exposure [role=slider]');"
                        " t.focus(); const l = document.getElementById(t.getAttribute('aria-labelledby'));"
                        " return l && l.innerText; })()")
        press(page, "ArrowRight", 39)
        page.wait(MOVE_HEAD + ".includes('11%')", "the slider's move in the table", 30)
        print(f"slider '{label}': the table reads '{page.js(MOVE_HEAD)}'")
        failed |= not label
        page.js("document.getElementById('segment-positions-currency').click()")
        page.wait("!!Array.from(document.querySelectorAll('[role=option], .dash-dropdown-option'))"
                  ".find((o) => o.innerText.trim() === 'Yen')", "the yen in the list", 30)
        page.js("Array.from(document.querySelectorAll('[role=option], .dash-dropdown-option'))"
                ".find((o) => o.innerText.trim() === 'Yen').click()")
        page.wait(SAID + ".startsWith('Yen')", "the yen's sentence", 30)
        print(page.js(SAID))
        page.js("document.getElementById('seg-positions-summary').click()")
        rows = "document.querySelectorAll('#seg-positions-details tbody tr').length"
        page.wait(rows + " > 0", "the 'Show data' table", 30)
        print("'Show data' rows:", page.js(rows))
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
