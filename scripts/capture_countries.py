"""Drive the running app in headless Chrome and save the Countries block of the
DCF card's Rates section (views/countries.py), in the dark and the light
theme, at a phone width (375 px) and a laptop width (1280 px).

Opens Apple in the Company view, waits for the two sets of bars, hovers
Japan's 10-year bar, checks that nothing on the page is wider than the
viewport, and saves docs/countries-{dark,light}-{375,1280}.png.

    pip install -e ".[shots]"
    python scripts/capture_countries.py           # needs Google Chrome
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
from capture_screenshots import CHROME_CANDIDATES, Page, free_port, wait_http  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (375, 1280)
THEMES = ("dark", "light")
TICKER = "AAPL"


def section_clip(page: Page) -> dict:
    """From the block's heading to its last sentence."""
    r = page.js("(() => { const box = document.getElementById('countries-box');"
                " const row = box.closest('.row').getBoundingClientRect();"
                " const head = [...document.querySelectorAll('#dcf-card h6')].find("
                "h => h.textContent.startsWith('Countries:')).getBoundingClientRect();"
                " return {x: Math.max(row.x - 8, 0), y: head.y + window.scrollY - 8,"
                " width: Math.min(row.width + 16, window.innerWidth),"
                " height: box.getBoundingClientRect().bottom - head.y + 16}; })()")
    r["scale"] = 1
    return r


def overflow(page: Page) -> int:
    """How far the page scrolls sideways (0: nothing is wider than the viewport)."""
    return page.js("document.documentElement.scrollWidth - window.innerWidth")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-countries-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failed = []
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker={TICKER}"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait("!!document.getElementById('countries-us') && "
                      "document.querySelectorAll('#countries-chart .barlayer .trace').length === 2",
                      "the bars and the text", 120)
            for theme in THEMES:
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('countries-chart').scrollIntoView({block: 'center'})")
                time.sleep(1)
                # hover Japan's 10-year bar (the second trace's second bar)
                pt = page.js("(() => { const p = document.querySelector("
                             "'#countries-chart .barlayer .trace:last-child .point:nth-child(2) path');"
                             " const r = p.getBoundingClientRect();"
                             " return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
                page.call("Input.dispatchMouseEvent", type="mouseMoved", x=pt["x"], y=pt["y"])
                time.sleep(1)
                if overflow(page) > 0:
                    failed.append(f"{theme} {width}px scrolls sideways by {overflow(page)} px")
                path = DOCS / f"countries-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png",
                                 clip=section_clip(page), captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print(page.js("document.getElementById('countries-box').innerText"))
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
