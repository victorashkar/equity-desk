"""Drive the running app in headless Chrome and save the Currencies tab
(views/currencies.py) in the dark and the light theme, at a phone width
(375 px) and a laptop width (1280 px).

Opens a company's view and follows its table's link to the yen's row, as a
reader would, checks that the yen is chosen and that nothing on the page is
wider than the viewport, and saves docs/currencies-{dark,light}-{375,1280}.png.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline        # a warehouse with the marts
    python scripts/capture_currencies.py           # needs Google Chrome
"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, first_page, start_app, start_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (375, 1280)
THEMES = ("dark", "light")
TICKER = "LLY"           # its 10-K tags revenue in Japan
LINK = "#segment-fx-table a[href='/?currency=JPY']"
READY = ("['cur-heat', 'cur-rank', 'cur-history'].every(id => "
         "document.querySelector('#' + id + ' .main-svg')) && "
         "(document.getElementById('cur-headline') || {innerText: ''}).innerText.startsWith('Japanese yen')"
         " && !document.querySelector('#currencies-view [data-dash-is-loading=\"true\"]')")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-currencies-"))
    app, base = start_app({**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
                           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
                           "EQUITY_DESK_ASSISTANT": "extractive"}, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    failed = []
    try:
        page = first_page(cdp)
        page.call("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=f"{base}/?ticker={TICKER}")
        page.wait("[...document.querySelectorAll('#segment-axis input')].length === 3", "the Segments card", 180)
        time.sleep(3)
        page.js("[...document.querySelectorAll('#segment-axis input')].at(-1).click()")
        page.wait(f"document.querySelector(\"{LINK}\") !== null", "the yen's link", 60)
        page.js(f"document.querySelector(\"{LINK}\").click()")
        page.wait(f"document.getElementById('currencies-view').checkVisibility() && {READY}", "the Currencies tab", 60)
        if page.js("location.search") != "?currency=JPY":
            failed.append("the link did not open /?currency=JPY")
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            for theme in THEMES:
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(theme == 'light')}) s.click(); }})()")
                time.sleep(3)
                page.wait(READY, f"the {theme} charts", 60)
                wide = page.js("document.documentElement.scrollWidth - window.innerWidth")
                if wide > 0:
                    failed.append(f"{theme} {width} px scrolls sideways by {wide} px")
                page.js("window.scrollTo(0, 0)")
                clip = page.js("(() => { const r = document.getElementById('currencies-view').getBoundingClientRect();"
                               " const end = document.getElementById('cur-detail-card').getBoundingClientRect();"
                               " return {x: 0, y: r.y + scrollY - 8, width: innerWidth,"
                               " height: end.bottom - r.y + 16, scale: 1}; })()")
                data = page.call("Page.captureScreenshot", format="png", clip=clip,
                                 captureBeyondViewport=True)["data"]
                path = DOCS / f"currencies-{theme}-{width}.png"
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
