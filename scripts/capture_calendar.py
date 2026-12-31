"""Drive the running app in headless Chrome and save the screener on the
Calendar 2025 period, in the dark and the light theme.

Switches the Screener to "Calendar 2025", sorts by revenue growth (highest
first), opens the period label's tooltip (the 46-day rule) and saves the
filters and the first rows of the table as docs/calendar-screener-<theme>.png.
The Period column names the fiscal quarters each company's calendar year sums.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with mart.fundamentals_calendar
    python scripts/capture_calendar.py           # needs Google Chrome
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
from capture_ttm import clip, save, set_theme  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def open_tooltip(page: Page) -> None:
    """Hover the Calendar 2025 label so its tooltip (the rule) is drawn."""
    r = page.js("(() => { const b = document.getElementById('scr-period-cal-label')"
                ".getBoundingClientRect(); return {x: b.x + b.width / 2, y: b.y + b.height / 2}; })()")
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=r["x"], y=r["y"])
    page.wait("!!document.querySelector('.tooltip.show')", "the tooltip", 30)
    time.sleep(1)


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-calendar-"))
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
        url = f"http://127.0.0.1:{app_port}/"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('scr-count') || {}).innerText"
                  " && document.getElementById('scr-count').innerText.includes('companies')",
                  "the Screener", 120)
        page.js("document.querySelector('#scr-period input[value=\"cal\"]').click()")
        page.wait("(document.getElementById('scr-count').innerText || '').includes('calendar 2025')",
                  "the calendar screen", 30)
        # Sort by revenue growth, highest first: two clicks on the column's sort arrow.
        for _ in range(2):
            page.js("[...document.querySelectorAll('#scr-table th')].find(th => "
                    "th.innerText.trim().startsWith('Revenue growth'))"
                    ".querySelector('.column-header--sort').click()")
            time.sleep(1.5)
        for theme in ("dark", "light"):
            set_theme(page, theme)
            page.js("window.scrollTo(0, 0)")
            time.sleep(1)
            open_tooltip(page)
            region = clip(page, "screener-view", "scr-table")
            region["height"] = min(region["height"], 900)
            save(page, DOCS / f"calendar-screener-{theme}.png", region)
            page.call("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5)
        print(page.js("document.getElementById('scr-count').innerText"))
        print(page.js("document.querySelector('.tooltip') ? "
                      "document.querySelector('.tooltip').innerText : 'no tooltip'"))
        print(page.js("[...document.querySelectorAll('#scr-table tbody tr')].slice(0, 5)"
                      ".map(r => r.innerText.replace(/\\s+/g, ' ')).join('\\n')"))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
