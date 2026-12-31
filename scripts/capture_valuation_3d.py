"""Drive the running app in headless Chrome and save the DCF card's 3D view.

Opens Apple in the Company view, moves the equity risk premium slider from
5% to 2% with the keyboard (12 steps of 0.25 point), and saves the WACC by
terminal growth surface and then the revenue growth by margin surface under
docs/, printing the note under each.

    pip install -e ".[shots]"
    python scripts/capture_valuation_3d.py          # needs Google Chrome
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
SHOTS = {"rate_growth": DOCS / "dcf-surface-rate-growth.png",
         "growth_margin": DOCS / "dcf-surface-growth-margin.png"}
NOTE = "(document.getElementById('dcf-surface-note') || {}).innerText"


def clip_of(page: Page, element_id: str) -> dict:
    r = page.js(f"(() => {{ const b = document.getElementById({json.dumps(element_id)})"
                ".getBoundingClientRect(); return {x: b.x, y: b.y + window.scrollY,"
                " width: b.width, height: b.height}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-surface-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "--use-angle=swiftshader",
                                "--enable-unsafe-swiftshader", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker=AAPL"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait(f"({NOTE} || '').includes('Close $')", "the 3D view note", 60)
        print("default:", page.js(NOTE))
        # Equity risk premium 5% -> 2%: focus its handle and press the left arrow 12 times.
        page.js("document.querySelector(\"[id*='equity_risk_premium'][class=dash-slider-container] [role=slider]\").focus()")
        for _ in range(12):
            page.key("ArrowLeft", 37)
            time.sleep(0.15)
        # Apple's WACC at a 2% premium: 98.41% x (5.02% + 1.06 x 2%) + 1.59% x 5.41% = 7.11%.
        page.wait(f"{NOTE}.includes('7.11%')", "the surface at a 7.11% WACC", 30)
        time.sleep(2)
        for view, path in SHOTS.items():
            page.js(f"[...document.querySelectorAll('#dcf-surface-view input')]"
                    f".find(i => i.value === {json.dumps(view)}).click()")
            label = {"rate_growth": "WACC", "growth_margin": "revenue growth"}[view]
            page.wait(f"{NOTE}.includes('current {label}')", f"the {view} view", 30)
            time.sleep(2)
            page.js("document.getElementById('dcf-surface').scrollIntoView()")
            time.sleep(1)
            data = page.call("Page.captureScreenshot", format="png",
                             clip=clip_of(page, "dcf-surface"))["data"]
            path.write_bytes(base64.b64decode(data))
            print(f"wrote {path.relative_to(ROOT)}")
            print(f"{view}:", page.js(NOTE))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
