"""Drive the running app in headless Chrome and save the DCF card's Rates
section for Apple, in the dark and the light theme, at a phone width (375
px) and a laptop width (1280 px).

Opens Apple in the Company view with the default sliders, waits for the
three yield curves, the month-end yields and the value per share, hovers
the 10-year point the cost of equity uses, checks that nothing on the page
is wider than the viewport, and saves docs/rates-{dark,light}-{375,1280}.png.

    pip install -e ".[shots]"
    python scripts/capture_rates.py               # needs Google Chrome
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
    """The row holding the Rates section: heading, both charts and the text."""
    r = page.js("(() => { const row = document.getElementById('rates-curve').closest('.row');"
                " const a = row.getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-rates-"))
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
            page.wait("!!document.getElementById('rates-curves') && "
                      "document.querySelectorAll('#rates-curve .scatterlayer .trace').length === 4 && "
                      "document.querySelectorAll('#rates-history .scatterlayer .trace').length === 4",
                      "the curves, the month-end yields and the value", 120)
            for theme in THEMES:
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('rates-curve').scrollIntoView()")
                time.sleep(1)
                # hover the marked 10-year point (the last trace's only point)
                pt = page.js("(() => { const p = document.querySelector("
                             "'#rates-curve .scatterlayer .trace:last-child .point');"
                             " const r = p.getBoundingClientRect();"
                             " return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
                page.call("Input.dispatchMouseEvent", type="mouseMoved", x=pt["x"], y=pt["y"])
                time.sleep(1)
                if overflow(page) > 0:
                    failed.append(f"{theme} {width}px scrolls sideways by {overflow(page)} px")
                path = DOCS / f"rates-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png",
                                 clip=section_clip(page), captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print("history:", page.js("document.getElementById('rates-history-note').innerText"))
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
