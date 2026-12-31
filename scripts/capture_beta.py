"""Drive the running app in headless Chrome and save the DCF card's beta
panel for Coca-Cola, in the dark and the light theme, at a phone width
(375 px) and a laptop width (1280 px).

Opens Coca-Cola in the Company view with the default sliders, waits for the
scatter of monthly returns and the table of the DCF at each end of the beta
interval, hovers one month, checks that nothing on the page is wider than
the viewport, and saves docs/dcf-beta-{dark,light}-{375,1280}.png. Then
opens Constellation Energy and checks that the chart is hidden and the
reason shown.

    pip install -e ".[shots]"
    python scripts/capture_beta.py               # needs Google Chrome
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


def section_clip(page: Page) -> dict:
    """The row holding the beta panel: heading, chart, statistics and the DCF at each end."""
    r = page.js("(() => { const row = document.getElementById('dcf-beta').closest('.row');"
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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-beta-"))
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
        url = f"http://127.0.0.1:{app_port}/?ticker=KO"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait("!!document.getElementById('dcf-beta-range') && "
                      "document.querySelectorAll('#dcf-beta .scatterlayer .point').length >= 60",
                      "the beta chart and the table at each end", 120)
            for theme in THEMES:
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('dcf-beta').scrollIntoView()")
                time.sleep(1)
                # hover the month with SPY's largest fall, the leftmost point
                pt = page.js("(() => { const ps = [...document.querySelectorAll("
                             "'#dcf-beta .scatterlayer .trace:last-child .point')];"
                             " const r = ps.map(p => p.getBoundingClientRect())"
                             ".sort((a, b) => a.x - b.x)[0];"
                             " return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
                page.call("Input.dispatchMouseEvent", type="mouseMoved", x=pt["x"], y=pt["y"])
                time.sleep(1)
                if overflow(page) > 0:
                    failed.append(f"{theme} {width}px scrolls sideways by {overflow(page)} px")
                path = DOCS / f"dcf-beta-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png",
                                 clip=section_clip(page), captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print("spread:", page.js("document.getElementById('dcf-beta-spread').innerText"))
        page.call("Page.navigate", url=url.replace("KO", "CEG"))
        page.wait("!!document.getElementById('dcf-beta-reason')", "Constellation's reason", 120)
        hidden = page.js("getComputedStyle(document.getElementById('dcf-beta-chart')).display")
        print("CEG:", page.js("document.getElementById('dcf-beta-reason').innerText"),
              "| chart display:", hidden)
        if hidden != "none":
            failed.append("Constellation Energy's beta chart is shown")
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
