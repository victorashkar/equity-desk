"""Drive the running app in headless Chrome and save the exchange rate block
of the Company view's Segments card for Amazon, in the dark and the light
theme, at 1280 px (with the hover) and 375 px (without it).

Opens Amazon in the Company view, picks "Geography" on the card's axis
control, waits for the paired bars, checks that the block is hidden on the
other splits, hovers Japan's exchange rate bar (the ten quarter-end rates
show) and saves the block under docs/currency-{dark,light}-{1280,375}.png. It
also opens the chart's 'Show data' table and counts its rows. At both widths
and in both themes it runs axe-core on the block, which scripts/a11y_check.py
does not see (its company opens on another split), and checks that the page
does not scroll sideways.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_currency.py           # needs Google Chrome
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
from a11y_check import AXE, FAILING  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, Page, free_port, wait_http  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (1280, 375)
TICKER, AXIS, COUNTRY = "AMZN", "geography", "Japan"
READY = "!!document.querySelector('#seg-chart .main-svg .barlayer .point')"
PICK = """((axis) => {
    const i = document.querySelector(`#segment-axis input[value="${axis}"]`);
    if (i && !i.checked) i.click();
    return !!i;
})"""
DRAWN = ("!!document.querySelector('#seg-fx .main-svg .barlayer .point')"
         " && (document.getElementById('segment-fx-summary').innerText || '').length > 0")
HIDDEN = "document.getElementById('segment-fx').offsetHeight === 0"
HOVER = """((name, country) => {
    const gd = document.querySelector('#seg-fx .js-plotly-plot');
    const c = gd.data.findIndex((t) => t.name === name);
    const y = Array.from(gd.data[c].y), n = y.indexOf(country);
    Plotly.Fx.hover(gd, [{curveNumber: c, pointNumber: n}]);
    return Array.from(document.querySelectorAll('#seg-fx .hoverlayer .hovertext'))
        .map((e) => e.textContent).join(' ');
})"""


def axe_faults(page: Page) -> list[str]:
    """axe-core's serious and critical violations inside the block."""
    if not page.js("typeof window.axe !== 'undefined'"):
        page.js(AXE.read_text(encoding="utf-8") + "\n;true")
    got = page.js("axe.run(document.getElementById('segment-fx'), {resultTypes: ['violations']})"
                  ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length})))")
    return [f"{v['id']} ({v['count']})" for v in got if v["impact"] in FAILING]


def card_clip(page: Page) -> dict:
    r = page.js("(() => { const a = document.getElementById('segment-fx').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth),"
                # The currency risk ahead, in the same block, has its own pictures.
                " height: document.getElementById('segment-exposure').getBoundingClientRect().y - a.y + 8};"
                " })()")
    r["scale"] = 1
    return r


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-currency-"))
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
        url = f"http://127.0.0.1:{app_port}/?ticker={TICKER}"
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
            page.js(PICK + "('segment')")
            page.wait(HIDDEN, "no block on another split", 60)
            page.js(PICK + f"('{AXIS}')")
            page.wait(DRAWN, "the exchange rate bars", 60)
            for theme in ("dark", "light"):
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.js("document.getElementById('segment-fx').scrollIntoView();"
                        " window.scrollBy(0, -40)")
                time.sleep(1)
                print("hover:", page.js(HOVER + f"('Exchange rate', '{COUNTRY}')"))
                time.sleep(1)
                if width < 768:      # the hover would cover the bars
                    page.js("Plotly.Fx.unhover(document.querySelector('#seg-fx .js-plotly-plot'))")
                    time.sleep(1)
                path = DOCS / f"currency-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=card_clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
                faults = axe_faults(page)
                print(f"axe-core, {theme}, {width} px: {', '.join(faults) or 'no serious or critical fault'}")
                failed |= bool(faults)
            page_wide = page.js("document.documentElement.scrollWidth > window.innerWidth")
            print(f"{width} px: page scrolls sideways {page_wide}")
            failed |= bool(page_wide)
        page.js("document.getElementById('seg-fx-summary').click()")
        rows = "document.querySelectorAll('#seg-fx-details tbody tr').length"
        page.wait(rows + " > 0", "the 'Show data' table", 30)
        print("'Show data' rows:", page.js(rows))
        print("summary:", page.js("document.getElementById('segment-fx-summary').innerText"))
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
