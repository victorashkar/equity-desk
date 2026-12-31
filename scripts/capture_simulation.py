"""Drive the running app in headless Chrome and save the DCF card's Monte
Carlo panel for Coca-Cola, in the dark and the light theme, at 1280 and 375 px.

Opens Coca-Cola in the Company view with the default sliders, waits for the
distribution and the contribution chart, hovers the distribution's tallest
bar and saves the panel under docs/dcf-simulation-{dark,light}-{1280,375}.png.

    pip install -e ".[shots]"
    python scripts/capture_simulation.py        # needs Google Chrome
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
WIDTHS = (1280, 375)
PLOT = "document.querySelector('#dcf-sim-hist .js-plotly-plot')"
# Hover the tallest bar of trace 0 (the share of runs per bin).
HOVER = (f"(() => {{ const gd = {PLOT}; const y = gd.data[0].y;"
         " const i = y.indexOf(Math.max(...y));"
         " Plotly.Fx.hover(gd, [{curveNumber: 0, pointNumber: i}]); return i; })()")


def panel_clip(page: Page) -> dict:
    """From the panel's heading to the bottom of the contribution chart."""
    r = page.js("(() => { const h = document.getElementById('dcf-sim-hist').closest('.col, [class*=col-]');"
                " const a = h.getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-simulation-"))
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
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait("!!document.getElementById('dcf-sim-summary') && "
                      "!!document.querySelector('#dcf-sim-hist .js-plotly-plot .bars') && "
                      "!!document.querySelector('#dcf-sim-contrib .js-plotly-plot .bars')",
                      "the Monte Carlo panel", 90)
            for theme in ("dark", "light"):
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('dcf-sim-hist').closest('.col, [class*=col-]')"
                        ".scrollIntoView(); window.scrollBy(0, -160)")
                time.sleep(1)
                page.js(HOVER)
                time.sleep(1)
                path = DOCS / f"dcf-simulation-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=panel_clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print("overflow:", page.js("document.documentElement.scrollWidth > window.innerWidth"))
        print("note:", page.js("document.getElementById('dcf-sim-note').innerText"))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
