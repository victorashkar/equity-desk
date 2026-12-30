"""Drive the running app in headless Chrome and save the navbar's company
search with its list open, in the dark and the light theme, at 1280 and
375 px.

Each capture types 'bank' into the box after pressing '/', moves the active
option down three times with the arrow key (Citigroup, the third match), and
saves the top of the page with the open list. At each width the script
checks that the page is no wider than the screen and that the list fits
inside it, and fails if not.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/capture_search.py             # needs Google Chrome

Writes docs/search-<theme>-<width>.png.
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
from a11y_check import down, escape, search_state, slash, type_query  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, Page, first_page, start_app, start_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
THEMES = ("dark", "light")
WIDTHS = (1280, 375)
QUERY = "bank"


def shot_path(theme: str, width: int) -> Path:
    return DOCS / f"search-{theme}-{width}.png"


def set_width(page: Page, width: int) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=820,
              deviceScaleFactor=2 if width < 768 else 1, mobile=width < 768)
    time.sleep(1.5)


def set_theme(page: Page, theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                  f"the {theme} theme", 30)
    time.sleep(1.5)


def open_list(page: Page) -> dict:
    page.js("window.scrollTo(0, 0); document.activeElement && document.activeElement.blur();"
            " document.body.focus(); true")
    slash(page)
    page.js("document.getElementById('nav-search').select(); true")
    st = type_query(page, QUERY)
    for _ in range(3):
        down(page)
    time.sleep(0.5)
    return search_state(page)


def region(page: Page, width: int) -> dict:
    bottom = page.js("(() => { const p = document.getElementById('nav-search-panel')"
                     ".getBoundingClientRect(); return p.bottom + window.scrollY; })()")
    return {"x": 0, "y": 0, "width": width, "height": min(bottom + 24, 1200), "scale": 1}


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-search-"))
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    failures = []
    try:
        page = first_page(cdp)
        set_width(page, 1280)
        page.call("Page.navigate", url=f"{base}/")
        page.wait("document.querySelectorAll('#scr-table tbody tr').length > 1", "the screener", 120)
        for theme in THEMES:
            set_theme(page, theme)
            for w in WIDTHS:
                set_width(page, w)
                st = open_list(page)
                print(f"{theme} {w}px: {st['options']}, active {st['active_ticker']}, {st['status']!r}")
                if not st["open"] or st["active_ticker"] != "C":
                    failures.append(f"{theme} {w}: the list is not open on C: {st}")
                fit = page.js("(() => { const p = document.getElementById('nav-search-panel')"
                              ".getBoundingClientRect(); return {left: p.left, right: p.right,"
                              " page: Math.max(document.documentElement.scrollWidth,"
                              " document.body.scrollWidth)}; })()")
                if fit["left"] < 0 or fit["right"] > w or fit["page"] > w:
                    failures.append(f"{theme} {w}: the list or page is wider than the screen: {fit}")
                data = page.call("Page.captureScreenshot", format="png", clip=region(page, w),
                                 captureBeyondViewport=True)["data"]
                path = shot_path(theme, w)
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}; list {fit['left']:.0f} to {fit['right']:.0f} px")
                escape(page)
        for f in failures:
            print(f, file=sys.stderr)
        return 1 if failures else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
