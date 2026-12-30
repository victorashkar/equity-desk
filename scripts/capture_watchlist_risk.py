"""Drive the running app in headless Chrome and save the Watchlist tab's
Risk card, in the dark and the light theme, at a phone width (375 px) and a
laptop width (1280 px).

Writes a list of stocks, ETFs and crypto (KO, JPM, SPY, QQQ, BTCUSDT,
ETHUSDT) into a fresh watchlist file, opens the Watchlist tab, waits for the
risk table and both charts, hovers the KO and SPY cell of the correlation
heatmap, checks that nothing on the page is wider than the viewport, and
saves docs/watchlist-risk-{dark,light}-{375,1280}.png.

    pip install -e ".[shots]"
    python scripts/capture_watchlist_risk.py      # needs Google Chrome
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
from capture_screenshots import (CHROME_CANDIDATES, WATCHLIST_READY_JS, Page,  # noqa: E402
                                 first_page, open_watchlist_tab, seed_watchlist, start_app,
                                 start_chrome)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (375, 1280)
THEMES = ("dark", "light")


def card_clip(page: Page) -> dict:
    r = page.js("(() => { const a = document.getElementById('wl-risk').getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def hover_cell(page: Page) -> None:
    """Move the mouse over the heatmap cell of row KO, column SPY (the third
    column of six; the first row)."""
    pt = page.js("(() => { const gd = document.querySelector('#wl-corr .js-plotly-plot');"
                 " const xa = gd._fullLayout.xaxis, ya = gd._fullLayout.yaxis;"
                 " const box = gd.querySelector('.nsewdrag').getBoundingClientRect();"
                 " return {x: box.x + xa.l2p(2), y: box.y + ya.l2p(0)}; })()")
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=pt["x"], y=pt["y"])
    time.sleep(1)


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-risk-"))
    seed_watchlist(tmp / "watchlists.sqlite")
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    failed = []
    try:
        page = first_page(cdp)
        for width in WIDTHS:
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=f"{base}/")
            page.wait("document.getElementById('main-tab') !== null", "the app", 120)
            open_watchlist_tab(page)
            for theme in THEMES:
                light = theme == "light"
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                          f"the {theme} theme", 30)
                time.sleep(3)
                page.wait(WATCHLIST_READY_JS, "the Risk card in the new theme", 60)
                page.js("document.getElementById('wl-risk').scrollIntoView(); true")
                time.sleep(1)
                hover_cell(page)
                gap = page.js("document.documentElement.scrollWidth - window.innerWidth")
                if gap > 0:
                    failed.append(f"{theme} {width}px scrolls sideways by {gap} px")
                path = DOCS / f"watchlist-risk-{theme}-{width}.png"
                data = page.call("Page.captureScreenshot", format="png", clip=card_clip(page),
                                 captureBeyondViewport=True)["data"]
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        print("drawdown:", page.js("document.getElementById('wl-drawdown-note').innerText"))
        for f in failed:
            print("failed:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)


if __name__ == "__main__":
    sys.exit(main())
