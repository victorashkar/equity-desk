"""Drive the running app in headless Chrome and save the Company view's
Projection card for Coca-Cola, in the dark and the light theme, on a 1280 px
screen and on a 375 px phone.

The card sits under the DCF and follows its sliders: on the defaults it shows
Coca-Cola's FY2025 10-K beside five projected years, the check line (net
assets equal debt + equity in every year, the unlevered free cash flow equal
to the DCF's), the assumptions with their sources and the chart of cash, debt
and equity. Before saving, the script checks that the page is no wider than
the screen at 375, 768 and 1280 px, and fails if it is.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_projection.py         # needs Google Chrome

Writes docs/projection-<theme>.png and docs/projection-phone-<theme>.png.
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
THEMES = ("dark", "light")
DESKTOP, PHONE, PHONE_SCALE = 1280, 375, 2
CHECK_WIDTHS = (375, 768, 1280)


def shot_path(theme: str, phone: bool = False) -> Path:
    return DOCS / f"projection-{'phone-' if phone else ''}{theme}.png"


def set_width(page: Page, width: int, scale: int = 1) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
              deviceScaleFactor=scale, mobile=width < 768)
    time.sleep(2.0)     # Plotly redraws at the new width


def set_theme(page: Page, theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                  f"the {theme} theme", 30)
    time.sleep(2.5)


def card_region(page: Page) -> dict:
    r = page.js("(() => { const b = document.getElementById('projection-card')"
                ".getBoundingClientRect(); return {x: b.x, y: b.y + window.scrollY,"
                " width: b.width, height: b.height}; })()")
    pad = 8
    return {"x": max(r["x"] - pad, 0), "y": r["y"] - pad, "width": r["width"] + 2 * pad,
            "height": r["height"] + 2 * pad, "scale": 1}


def save(page: Page, path: Path, region: dict) -> None:
    data = page.call("Page.captureScreenshot", format="png", clip=region,
                     captureBeyondViewport=True)["data"]
    path.write_bytes(base64.b64decode(data))
    print(f"wrote {path.relative_to(ROOT)} ({region['width']:.0f} x {region['height']:.0f} CSS px)")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-projection-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker=KO"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        set_width(page, DESKTOP)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('company-meta') || {}).innerText"
                  " && document.getElementById('company-meta').innerText.startsWith('COCA')",
                  "Coca-Cola in the Company view", 120)
        page.wait("(document.getElementById('projection-check') || {}).innerText"
                  " && document.querySelectorAll('#projection-chart .point').length > 0",
                  "the Projection card", 120)
        print(page.js("document.getElementById('projection-check').innerText"))

        widths = {}
        for w in CHECK_WIDTHS:
            set_width(page, w)
            widths[w] = int(page.js("Math.max(document.documentElement.scrollWidth,"
                                    " document.body.scrollWidth)"))
        print("page width at each screen width:", widths)
        if any(widths[w] > w for w in CHECK_WIDTHS):
            print("the page scrolls sideways at some width", file=sys.stderr)
            return 1

        for theme in THEMES:
            set_width(page, DESKTOP)
            set_theme(page, theme)
            page.js("document.getElementById('projection-card').scrollIntoView()")
            time.sleep(0.5)
            save(page, shot_path(theme), card_region(page))
            set_width(page, PHONE, PHONE_SCALE)
            page.js("document.getElementById('projection-card').scrollIntoView()")
            time.sleep(0.5)
            save(page, shot_path(theme, phone=True), card_region(page))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
