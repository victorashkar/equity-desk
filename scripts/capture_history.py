"""Drive the running app in headless Chrome and save the Company view's
Valuation history card for Coca-Cola, in the dark and the light theme, on a
1280 px screen and on a 375 px phone.

The card opens on P/E: every month end from December 2016 (the first two
before the first stored 10-K was filed, so gaps), the median and the 25th
to 75th percentile band of Coca-Cola's own month ends, and the latest close
marked with its percentile. In the dark 1280 px capture the hover of the
May 2025 point is open (the TTM to 28 March 2025, filed 1 May 2025); the
light one shows the whole line. Before saving, the script checks that the
page is no wider than the screen at 375, 768 and 1280 px, and fails if it is.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_history.py            # needs Google Chrome

Writes docs/history-<theme>.png and docs/history-phone-<theme>.png.
"""

from __future__ import annotations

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
from capture_trends import CHECK_WIDTHS, DESKTOP, PHONE, PHONE_SCALE, THEMES, save, set_theme, set_width  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CARD = "history-card"
HOVER_DATE = "2025-05-30"


def shot_path(theme: str, phone: bool = False) -> Path:
    return DOCS / f"history-{'phone-' if phone else ''}{theme}.png"


def card_region(page: Page) -> dict:
    r = page.js(f"(() => {{ const b = document.getElementById('{CARD}')"
                ".getBoundingClientRect(); return {x: b.x, y: b.y + window.scrollY,"
                " width: b.width, height: b.height}; })()")
    pad = 8
    return {"x": max(r["x"] - pad, 0), "y": r["y"] - pad, "width": r["width"] + 2 * pad,
            "height": r["height"] + 2 * pad, "scale": 1}


def hover_month(page: Page, day: str) -> str:
    """Open the hover of the multiple's point at `day`."""
    return page.js("""(() => {
        const gd = document.querySelector('#history-chart .js-plotly-plot');
        for (let c = 0; c < gd.data.length; c++) {
            if (!gd.data[c].customdata || gd.data[c].name === 'Latest') continue;
            const i = gd.data[c].x.indexOf(%s);
            if (i >= 0) { Plotly.Fx.hover(gd, [{curveNumber: c, pointNumber: i}]); return gd.data[c].name; }
        }
        return '';
    })()""" % json.dumps(day))


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-history-"))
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
        page.wait("(document.getElementById('company-head') || {}).innerText"
                  " && document.getElementById('company-head').innerText.startsWith('COCA')",
                  "Coca-Cola in the Company view", 120)
        page.wait("(document.getElementById('history-summary').innerText || '').startsWith('P/E')"
                  " && document.querySelectorAll('#history-chart .scatterlayer .trace').length > 0",
                  "the Valuation history card", 60)
        print(page.js("document.getElementById('history-summary').innerText"))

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
            page.js(f"document.getElementById('{CARD}').scrollIntoView()")
            time.sleep(0.5)
            if theme == "dark":
                print("hover:", hover_month(page, HOVER_DATE))
                time.sleep(0.8)
            save(page, shot_path(theme), card_region(page))
            page.js("Plotly.Fx.unhover(document.querySelector('#history-chart .js-plotly-plot'))")
            set_width(page, PHONE, PHONE_SCALE)
            page.js(f"document.getElementById('{CARD}').scrollIntoView()")
            time.sleep(0.5)
            save(page, shot_path(theme, phone=True), card_region(page))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
