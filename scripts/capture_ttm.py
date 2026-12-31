"""Drive the running app in headless Chrome and save the trailing twelve-month
(TTM) column and the screener's TTM mode, in the dark and the light theme.

Opens Coca-Cola in the Company view (fiscal year to 31 December 2025, TTM to
2 October 2026) and saves its income statement and ratios with the TTM column
as docs/ttm-company-<theme>.png; then switches the Screener to "Trailing
twelve months" and saves the first rows as docs/ttm-screener-<theme>.png.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with mart.ttm
    python scripts/capture_ttm.py                # needs Google Chrome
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


def clip(page: Page, first: str, last: str, pad: int = 8) -> dict:
    """From the top of element `first` to the bottom of element `last`."""
    r = page.js("(() => { const a = document.getElementById(" + json.dumps(first) + ")"
                ".getBoundingClientRect(); const b = document.getElementById(" + json.dumps(last)
                + ").getBoundingClientRect(); return {x: Math.min(a.x, b.x) - " + str(pad)
                + ", y: a.y + window.scrollY - " + str(pad) + ", width: Math.max(a.right, b.right)"
                " - Math.min(a.x, b.x) + " + str(2 * pad) + ", height: b.bottom - a.y + "
                + str(2 * pad) + "}; })()")
    r["scale"] = 1
    return r


def set_theme(page: Page, theme: str) -> None:
    light = theme == "light"
    page.js("(() => { const s = document.getElementById('theme-light');"
            f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
    page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
              f"the {theme} theme", 30)
    time.sleep(2)


def save(page: Page, path: Path, region: dict) -> None:
    data = page.call("Page.captureScreenshot", format="png", clip=region,
                     captureBeyondViewport=True)["data"]
    path.write_bytes(base64.b64decode(data))
    print(f"wrote {path.relative_to(ROOT)}")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-ttm-"))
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
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('company-head') || {}).innerText"
                  " && document.getElementById('company-head').innerText.startsWith('COCA')",
                  "Coca-Cola in the Company view", 120)
        page.wait("(document.getElementById('statement').innerText || '').includes('TTM to')"
                  " && (document.getElementById('ratios').innerText || '').includes('TTM to')",
                  "the TTM column", 30)
        for theme in ("dark", "light"):
            set_theme(page, theme)
            page.js("document.getElementById('statement-tab').scrollIntoView()")
            # The statement scrolls sideways in its column, its line names held
            # in place; scroll it to the TTM column at the right.
            page.js("document.querySelectorAll('#statement .table-responsive, #ratios "
                    ".table-responsive').forEach(d => { d.scrollLeft = d.scrollWidth; })")
            time.sleep(1)
            save(page, DOCS / f"ttm-company-{theme}.png", clip(page, "statement-tab", "ratios"))
        print(page.js("document.getElementById('ratios').innerText.slice(0, 300)"))

        page.js("document.querySelector('#main-tab a, #main-tab button') && "
                "[...document.querySelectorAll('#main-tab .nav-link')]"
                ".find(a => a.innerText.trim() === 'Screener').click()")
        page.wait("document.getElementById('screener-view').style.display !== 'none'",
                  "the Screener", 30)
        page.js("document.querySelector('#scr-period input[value=\"ttm\"]').click()")
        page.wait("(document.getElementById('scr-count').innerText || '')"
                  ".includes('trailing twelve months')", "the TTM screen", 30)
        time.sleep(1)
        for theme in ("dark", "light"):
            set_theme(page, theme)
            page.js("window.scrollTo(0, 0)")
            time.sleep(1)
            region = clip(page, "screener-view", "scr-table")
            region["height"] = min(region["height"], 900)
            save(page, DOCS / f"ttm-screener-{theme}.png", region)
        print(page.js("document.getElementById('scr-count').innerText"))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
