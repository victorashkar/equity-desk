"""Drive the running app in headless Chrome and save the Compare tab for
Coca-Cola, Philip Morris, Merck and Johnson & Johnson, opened from the
address /?compare=KO,PM,MRK,JNJ, in the dark and the light theme, on a
1280 px screen and on a 375 px phone.

PepsiCo is not one of the 100 stored companies (data/universe_skipped.csv),
so Coca-Cola is set against Philip Morris, the other branded consumer
company in the universe, and its two nearest peers by financial profile.
Philip Morris has negative equity, so its return on equity and debt to
equity are shown but not ranked; Merck and J&J tag no operating income, so
their operating margin, ROIC and interest cover read "not available" and
their default DCF has no value.

Before saving, the script checks that the page is no wider than the screen at
375, 768 and 1280 px, and fails if it is.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_compare.py            # needs Google Chrome

Writes docs/compare-<theme>.png and docs/compare-phone-<theme>.png.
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
TICKERS = ("KO", "PM", "MRK", "JNJ")
DESKTOP, PHONE, PHONE_SCALE = 1280, 375, 2
CHECK_WIDTHS = (375, 768, 1280)
# The phone capture stops after the first two company cards and the revenue
# chart would follow far below; cut it at this many CSS px.
PHONE_MAX_HEIGHT = 1800


def shot_path(theme: str, phone: bool = False) -> Path:
    return DOCS / f"compare-{'phone-' if phone else ''}{theme}.png"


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


def view_region(page: Page, max_height: float | None = None) -> dict:
    r = page.js("(() => { const b = document.getElementById('compare-view')"
                ".getBoundingClientRect(); return {x: b.x, y: b.y + window.scrollY,"
                " width: b.width, height: b.height}; })()")
    pad = 8
    height = r["height"] + 2 * pad
    if max_height:
        height = min(height, max_height)
    return {"x": max(r["x"] - pad, 0), "y": r["y"] - pad, "width": r["width"] + 2 * pad,
            "height": height, "scale": 1}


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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-compare-"))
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
        url = f"http://127.0.0.1:{app_port}/?compare={','.join(TICKERS)}"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        set_width(page, DESKTOP)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('compare-message') || {}).innerText"
                  f" === 'Comparing {', '.join(TICKERS)}.'", "the Compare tab", 120)
        page.wait("document.querySelectorAll('#cmp-index .point').length > 0"
                  " && document.querySelectorAll('#compare-dcf .cmp-card').length === 4",
                  "the charts and DCF cards", 60)
        print("address:", page.js("window.location.search"))
        print(page.js("document.getElementById('compare-index-note').innerText"))
        print(page.js("document.getElementById('compare-multiples-note').innerText"))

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
            page.js("window.scrollTo(0, 0)")
            time.sleep(0.5)
            save(page, shot_path(theme), view_region(page))
            set_width(page, PHONE, PHONE_SCALE)
            page.js("window.scrollTo(0, 0)")
            time.sleep(0.5)
            save(page, shot_path(theme, phone=True), view_region(page, PHONE_MAX_HEIGHT))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
