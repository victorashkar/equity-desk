"""Drive the running app in headless Chrome and save the Trends card in its
quarter mode for Walmart, in the dark and the light theme, at 375, 768 and
1280 px.

The page is opened at /?ticker=WMT&trends=q, so the script first checks that
the address alone selects the Quarter switch; then it switches to Fiscal year
and back and checks that the address follows (?ticker=WMT, then
?ticker=WMT&trends=q). Walmart's fourth quarter (November to January) holds
the holiday season, so its hatched, derived bars stand above the three 10-Q
quarters of each year. In the dark 1280 px capture the hover of the latest
derived fourth quarter is open. At each width the script checks that the page
is no wider than the screen, and fails if it is.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_trends_quarters.py    # needs Google Chrome

Writes docs/trends-quarter-<theme>-<width>.png.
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
WIDTHS = (1280, 768, 375)


def shot_path(theme: str, width: int) -> Path:
    return DOCS / f"trends-quarter-{theme}-{width}.png"


def set_width(page: Page, width: int) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
              deviceScaleFactor=2 if width < 768 else 1, mobile=width < 768)
    time.sleep(2.0)     # Plotly redraws at the new width


def set_theme(page: Page, theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                  f"the {theme} theme", 30)
    time.sleep(2.5)


def card_region(page: Page) -> dict:
    r = page.js("(() => { const b = document.getElementById('trends-card')"
                ".getBoundingClientRect(); return {x: b.x, y: b.y + window.scrollY,"
                " width: b.width, height: b.height}; })()")
    pad = 8
    return {"x": max(r["x"] - pad, 0), "y": r["y"] - pad, "width": r["width"] + 2 * pad,
            "height": r["height"] + 2 * pad, "scale": 1}


def search(page: Page) -> str:
    return page.js("window.location.search")


def choose_mode(page: Page, label: str) -> None:
    page.js("""(() => { for (const l of document.querySelectorAll('#trends-mode label'))
        if (l.innerText.trim() === %s) l.click(); })()""" % json.dumps(label))
    time.sleep(1.5)


def hover_last_fourth_quarter(page: Page) -> str:
    return page.js("""(() => {
        const gd = document.querySelector('#qtrend-revenue .js-plotly-plot');
        const xs = gd.data[0].x;
        for (let i = xs.length - 1; i >= 0; i--) {
            if (String(xs[i]).endsWith('Q4')) {
                Plotly.Fx.hover(gd, [{curveNumber: 0, pointNumber: i}]);
                return String(xs[i]);
            }
        }
        return '';
    })()""")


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
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-quarters-"))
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
    failures = []
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker=WMT&trends=q"
        wait_http(f"http://127.0.0.1:{app_port}/", 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        set_width(page, 1280)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('company-meta') || {}).innerText"
                  " && document.getElementById('company-meta').innerText.toUpperCase().startsWith('WALMART')",
                  "Walmart in the Company view", 120)
        page.wait("document.querySelectorAll('#qtrend-revenue .point').length > 0"
                  " && document.querySelectorAll('#qtrend-growth .hm, #qtrend-growth image')"
                  ".length > 0", "the quarter pane", 60)
        checked = page.js("(document.querySelector('#trends-mode input:checked') || {}).value")
        print("opened at", search(page), "with the switch on", checked)
        if checked != "q":
            failures.append(f"the address ?ticker=WMT&trends=q left the switch on {checked}")
        choose_mode(page, "Fiscal year")
        fy = (search(page), page.js("getComputedStyle(document.getElementById("
                                    "'trends-q-pane')).display"))
        choose_mode(page, "Quarter")
        q = (search(page), page.js("getComputedStyle(document.getElementById("
                                   "'trends-fy-pane')).display"))
        print("after Fiscal year:", fy, "after Quarter:", q)
        if fy != ("?ticker=WMT", "none") or q != ("?ticker=WMT&trends=q", "none"):
            failures.append(f"the address or panes did not follow the switch: {fy} {q}")
        print(page.js("document.getElementById('trends-q-note').innerText"))

        widths = {}
        for w in WIDTHS:
            set_width(page, w)
            widths[w] = int(page.js("Math.max(document.documentElement.scrollWidth,"
                                    " document.body.scrollWidth)"))
        print("page width at each screen width:", widths)
        if any(widths[w] > w for w in WIDTHS):
            failures.append("the page scrolls sideways at some width")

        for theme in THEMES:
            for w in WIDTHS:
                set_width(page, w)
                set_theme(page, theme)
                page.js("document.getElementById('trends-card').scrollIntoView()")
                time.sleep(0.5)
                if theme == "dark" and w == 1280:
                    print("hover:", hover_last_fourth_quarter(page))
                    time.sleep(0.8)
                save(page, shot_path(theme, w), card_region(page))
                page.js("Plotly.Fx.unhover(document.querySelector('#qtrend-revenue .js-plotly-plot'))")
        for f in failures:
            print(f, file=sys.stderr)
        return 1 if failures else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
