"""Drive the running app in headless Chrome and save a revised figure's
history, in the dark and the light theme.

Opens Microsoft in the Company view, shows the last 10 fiscal years, presses
the marker on FY2017 net income (first filed as $21,204m, restated to
$25,489m by the revenue standard) and saves the statement with the open
panel under docs/revision-history-dark.png and docs/revision-history-light.png.

    pip install -e ".[shots]"
    python -m equity_desk.warehouse              # a warehouse with mart.revisions
    python scripts/capture_revisions.py          # needs Google Chrome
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
SHOTS = {"dark": DOCS / "revision-history-dark.png", "light": DOCS / "revision-history-light.png"}
# Dash writes a dict id as JSON with its keys sorted.
MARKER = json.dumps(json.dumps({"concept": "net_income", "type": "revision", "year": 2017},
                               separators=(",", ":"), sort_keys=True))


def clip(page: Page) -> dict:
    """From the statement tabs to the end of the revision panel."""
    r = page.js("(() => { const a = document.getElementById('statement-tab').getBoundingClientRect();"
                " const b = document.getElementById('revision-panel').getBoundingClientRect();"
                " return {x: a.x - 8, y: a.y + window.scrollY - 8,"
                " width: Math.max(a.width, b.width) + 16, height: b.bottom - a.y + 16}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-revisions-"))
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
        url = f"http://127.0.0.1:{app_port}/?ticker=MSFT"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("(document.getElementById('company-head') || {}).innerText"
                  " && document.getElementById('company-head').innerText.startsWith('MICROSOFT')",
                  "Microsoft in the Company view", 90)
        page.js("document.querySelector('#statement-years input[value=\"10\"]').click()")
        page.wait(f"!!document.getElementById({MARKER})", "the FY2017 net income marker", 30)
        page.js(f"document.getElementById({MARKER}).click()")
        page.wait("!!document.querySelector('#revision-panel .js-plotly-plot')", "the panel", 30)
        for theme, path in SHOTS.items():
            light = theme == "light"
            page.js("(() => { const s = document.getElementById('theme-light');"
                    f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
            page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                      f"the {theme} theme", 30)
            time.sleep(3)
            page.js("document.getElementById('statement-tab').scrollIntoView()")
            time.sleep(1)
            data = page.call("Page.captureScreenshot", format="png", clip=clip(page),
                             captureBeyondViewport=True)["data"]
            path.write_bytes(base64.b64decode(data))
            print(f"wrote {path.relative_to(ROOT)}")
        print(page.js("document.getElementById('revision-panel').innerText.slice(0, 400)"))
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
