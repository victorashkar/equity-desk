"""Drive the running app in headless Chrome and save the DCF card's football
field for Coca-Cola, in the dark and the light theme.

Opens Coca-Cola in the Company view with the default sliders, waits for the
football field and its bridge table, hovers the EV/EBIT bar so the capture
shows the peers and their multiples, and saves the chart with the table under
docs/dcf-football-dark.png and docs/dcf-football-light.png.

    pip install -e ".[shots]"
    python scripts/capture_football.py          # needs Google Chrome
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
SHOTS = {"dark": DOCS / "dcf-football-dark.png", "light": DOCS / "dcf-football-light.png"}
PLOT = "document.querySelector('#dcf-football .js-plotly-plot')"
# Trace 2 is the peer-multiples bar trace; its point 1 is EV/EBIT.
HOVER = f"Plotly.Fx.hover({PLOT}, [{{curveNumber: 2, pointNumber: 1}}])"


def section_clip(page: Page) -> dict:
    """From the football field's heading to the end of its bridge table."""
    r = page.js("(() => { const g = document.getElementById('dcf-football');"
                " const h = [...document.querySelectorAll('h6')].filter(e =>"
                " e.compareDocumentPosition(g) & Node.DOCUMENT_POSITION_FOLLOWING).pop();"
                " const d = document.getElementById('dcf-football-detail');"
                " const a = h.getBoundingClientRect(), b = d.getBoundingClientRect();"
                " return {x: a.x - 8, y: a.y + window.scrollY - 8, width: Math.max(a.width, b.width) + 16,"
                " height: b.bottom - a.y + 16}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-football-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker=KO"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("!!document.getElementById('mult-bridge')", "the bridge table", 90)
        for theme, path in SHOTS.items():
            light = theme == "light"
            page.js("(() => { const s = document.getElementById('theme-light');"
                    f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
            page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                      f"the {theme} theme", 30)
            time.sleep(3)
            page.js("document.getElementById('dcf-football').scrollIntoView({block: 'center'})")
            time.sleep(1)
            page.js(HOVER)
            time.sleep(1)
            data = page.call("Page.captureScreenshot", format="png",
                             clip=section_clip(page), captureBeyondViewport=True)["data"]
            path.write_bytes(base64.b64decode(data))
            print(f"wrote {path.relative_to(ROOT)}")
        print("peers:", page.js("document.getElementById('mult-peers').innerText"))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
