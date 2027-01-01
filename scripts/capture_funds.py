"""Drive the running app in headless Chrome and save the Funds tab
(views/funds.py), in the dark and the light theme, at a phone width (375 px)
and a laptop width (1280 px).

Opens the tab, chooses QQQ and waits for its table and three charts, checks
that nothing on the page is wider than the viewport, and saves
docs/funds-{dark,light}-{375,1280}.png, cut at 2,600 px.

    pip install -e ".[shots]"
    python scripts/capture_funds.py           # needs Google Chrome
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
from a11y_check import FUNDS_READY_JS, open_tab, settled, watch_callbacks  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, Page, free_port, wait_http  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (375, 1280)
THEMES = ("dark", "light")
MAX_HEIGHT = 2600


def clip(page: Page) -> dict:
    r = page.js("(() => { const r = document.getElementById('funds-view').getBoundingClientRect();"
                " return {x: 0, y: r.y + window.scrollY - 8, width: window.innerWidth, height: r.height + 16}; })()")
    return {**r, "height": min(r["height"], MAX_HEIGHT), "scale": 1}


def overflow(page: Page) -> int:
    """How far the page scrolls sideways (0: nothing is wider than the viewport)."""
    return page.js("document.documentElement.scrollWidth - window.innerWidth")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-funds-"))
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
        url = f"http://127.0.0.1:{app_port}/"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        watch_callbacks(page)
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait("document.getElementById('main-tab') !== null", "the app", 120)
            open_tab(page, "Funds", FUNDS_READY_JS)
            page.js("document.querySelectorAll('#fund-select input')[1].click()")
            page.wait("document.getElementById('fund-live').textContent.startsWith('QQQ')", "QQQ", 30)
            settled(page)
            for theme in THEMES:
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                if overflow(page) > 0:
                    failed.append(f"{theme} {width}px scrolls sideways by {overflow(page)} px")
                path = DOCS / f"funds-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print(page.js("document.getElementById('fund-live').innerText"))
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
