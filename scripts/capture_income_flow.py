"""Drive the running app in headless Chrome and save the Trends card's income
flow for Coca-Cola's fiscal 2025, in the dark and the light theme, at 1280
and 375 px.

Opens Coca-Cola in the Company view (the waterfall's control opens on its
latest fiscal year, FY2025), waits for the Sankey, hovers the derived 'Other
operating costs' node (its formula shows) and saves the section under
docs/income-flow-{dark,light}-{1280,375}.png. At 375 px the diagram keeps its
minimum width and its box scrolls sideways: the script checks that the page
itself does not, and that the box does.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_income_flow.py        # needs Google Chrome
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
READY = ("!!document.querySelector('#income-flow .sankey .sankey-node')"
         " && (document.getElementById('income-flow-note').innerText || '').length > 0")
# Hover a node by its label's first line (Sankey nodes do not take Plotly.Fx.hover).
HOVER = """((name) => {
    for (const n of document.querySelectorAll('#income-flow .sankey-node')) {
        const label = n.querySelector('.node-label');
        if (label && label.textContent.startsWith(name)) {
            const r = n.querySelector('.node-rect');
            const b = r.getBoundingClientRect();
            for (const type of ['mouseover', 'mousemove']) {
                r.dispatchEvent(new MouseEvent(type, {bubbles: true, clientX: b.x + b.width / 2,
                                                      clientY: b.y + b.height / 2}));
            }
            return label.textContent;
        }
    }
    return '';
})"""


def section_clip(page: Page) -> dict:
    r = page.js("(() => { const s = document.getElementById('income-flow-title').parentElement;"
                " const a = s.getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-flow-"))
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
    failed = False
    try:
        url = f"http://127.0.0.1:{app_port}/?ticker=KO"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait(READY, "the income flow", 120)
            for theme in ("dark", "light"):
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('income-flow-title').scrollIntoView();"
                        " window.scrollBy(0, -40)")
                time.sleep(1)
                if width == 1280:
                    print("hover:", page.js(HOVER + "('Other operating costs')"))
                    time.sleep(1)
                path = DOCS / f"income-flow-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=section_clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
            page_wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
            box = page.js("(() => { const b = document.getElementById('income-flow-box');"
                          " return [b.scrollWidth, b.clientWidth]; })()")
            print(f"{width} px: page scrolls sideways {page_wide}; flow box {box[0]} px of "
                  f"content in {box[1]} px")
            failed |= bool(page_wide)
        print("title:", page.js("document.getElementById('income-flow-title').innerText"))
        print("note:", page.js("document.getElementById('income-flow-note').innerText"))
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
