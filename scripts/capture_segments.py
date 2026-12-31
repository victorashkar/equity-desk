"""Drive the running app in headless Chrome and save the Company view's
Segments card for Apple split by product, with its profit by region, in the
dark and the light theme, at 1280 and 375 px.

Opens Apple in the Company view, picks "Product or service" on the card's
axis control, waits for the stacked bars, hovers the iPhone bar of the latest
fiscal year (its share, growth, tag and accession show) and Japan's margin in
the profit block, and saves the card under
docs/segments-{dark,light}-{1280,375}.png. At 375 px the script checks that
the page does not scroll sideways.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_segments.py           # needs Google Chrome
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
AXIS = "product"
READY = ("!!document.querySelector('#seg-chart .main-svg .barlayer .point')"
         " && !!document.querySelector('#seg-margin .main-svg .scatterlayer .point')"
         " && !!document.querySelector('#seg-mix .main-svg .barlayer .point')"
         " && (document.getElementById('segment-summary').innerText || '').length > 0")
PICK = f"""(() => {{
    const i = document.querySelector('#segment-axis input[value="{AXIS}"]');
    if (i && !i.checked) i.click();
    return !!i;
}})()"""
PICKED = ("(document.getElementById('segment-summary').innerText || '')"
          ".includes('products and services')")
# The hover of a part's bar in the last year drawn.
HOVER = """((chart, name) => {
    const gd = document.querySelector('#' + chart + ' .js-plotly-plot');
    for (let c = 0; c < gd.data.length; c++) {
        if (gd.data[c].name === name) {
            const n = (gd.data[c].x || []).length;
            Plotly.Fx.hover(gd, [{curveNumber: c, pointNumber: n - 1}]);
            return name + ' ' + gd.data[c].x[n - 1];
        }
    }
    return '';
})"""


def card_clip(page: Page) -> dict:
    r = page.js("(() => { const a = document.getElementById('seg-card').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-segments-"))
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
        url = f"http://127.0.0.1:{app_port}/?ticker=AAPL"
        wait_http(url, 120)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=url)
            page.wait(READY, "the segment chart", 120)
            page.js(PICK)
            page.wait(PICKED, "the product split", 60)
            for theme in ("dark", "light"):
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('seg-card').scrollIntoView();"
                        " window.scrollBy(0, -40)")
                time.sleep(1)
                if width == 1280:
                    print("hover:", page.js(HOVER + "('seg-chart', 'iPhone')"),
                          "/", page.js(HOVER + "('seg-margin', 'Japan')"))
                    time.sleep(1)
                path = DOCS / f"segments-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=card_clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
            page_wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
            print(f"{width} px: page scrolls sideways {page_wide}")
            failed |= bool(page_wide)
        print("summary:", page.js("document.getElementById('segment-summary').innerText"))
        print("profit:", page.js("document.getElementById('segment-profit-summary').innerText"))
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
