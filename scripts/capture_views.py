"""Capture the Company, Screener, Watchlist, Library, Ask, Graph and Learn
views in the dark and the light theme, as docs/screenshots/<view>-<theme>.png.

Each view is opened in headless Chrome on the running app, filled through its
own controls (a search in the Library, a question in the Ask tab, a lesson in
the Learn tab), and waited on until its content has drawn. Then the theme
switch is pressed and the same view is captured again.

    pip install -e ".[shots]"
    python scripts/capture_views.py          # needs Google Chrome

The app runs on a temporary watchlist and research-memory file, with the
assistant in its extractive mode, so the pictures do not depend on a local
model or on the user's own lists and notes. The watchlist in the pictures is
created with the app's WatchlistStore before the app starts.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
WIDTH = 1440
MAX_HEIGHT = 1700          # long pages are cut here so every picture stays readable
THEMES = ("dark", "light")
WATCHLIST = "Core and crypto"
WATCHLIST_SYMBOLS = ["AAPL", "MSFT", "KO", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"]
LIBRARY_QUERY = "talc litigation"
ASK_QUESTION = "Compare the operating margin of Microsoft and Coca-Cola"
TEXT = "(document.getElementById({}) || {{}}).innerText || ''"


def text(element_id: str) -> str:
    return TEXT.format(json.dumps(element_id))


@dataclass(frozen=True)
class View:
    key: str        # file name stem
    tab: str        # label of the tab in the app
    ready: str      # JS expression true once the view has drawn its content


VIEWS = [
    View("company", "Company",
         "document.querySelector('#chart .main-svg') !== null && "
         f"{text('company-meta')}.length > 0"),
    View("screener", "Screener", f"{text('scr-count')}.length > 0"),
    View("watchlist", "Watchlist",
         "document.querySelectorAll('#wl-entries tbody tr').length === "
         f"{len(WATCHLIST_SYMBOLS)}"),
    View("library", "Library", f"{text('lib-count')}.length > 0"),
    View("ask", "Ask", f"{text('ask-answer')}.length > 0"),
    View("graph", "Graph", "document.querySelector('#graph-canvas canvas') !== null"),
    View("learn", "Learn", f"{text('learn-checks')}.includes('checks match the app')"),
]


def shot_path(view: View, theme: str) -> Path:
    return OUT / f"{view.key}-{theme}.png"


def capture(page: "Page", path: Path) -> tuple[int, int]:
    height = min(int(page.js("document.documentElement.scrollHeight")), MAX_HEIGHT)
    page.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=height,
              deviceScaleFactor=1, mobile=False)
    time.sleep(1.0)
    data = page.call("Page.captureScreenshot", format="png",
                     clip={"x": 0, "y": 0, "width": WIDTH, "height": height, "scale": 1})["data"]
    path.write_bytes(base64.b64decode(data))
    page.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=900,
              deviceScaleFactor=1, mobile=False)
    return WIDTH, height


def set_theme(page: "Page", theme: str) -> None:
    if page.js("document.documentElement.dataset.bsTheme") != theme:
        page.click("#theme-light")
        page.wait(f"document.documentElement.dataset.bsTheme === {json.dumps(theme)}",
                  f"{theme} theme")


def fill(page: "Page", view: View) -> None:
    """Use the view's own controls so it shows a result, not an empty form."""
    if view.key == "library":
        page.js("document.getElementById('lib-query').value = ''")
        page.type_into("#lib-query", LIBRARY_QUERY)
        page.js("document.getElementById('lib-query').blur()")   # the input is debounced
        page.click("#lib-go")
    elif view.key == "ask":
        page.js("document.getElementById('ask-query').value = ''")
        page.type_into("#ask-query", ASK_QUESTION)
        page.click("#ask-go")
    elif view.key == "learn":
        page.js("[...document.querySelectorAll('#learn-lesson input')]"
                ".find(i => i.value === 'roe_roic').click()")


def summary(page: "Page", view: View) -> str:
    """One line read back from the page, printed so the run shows what was drawn."""
    ids = {"company": "company-meta", "screener": "scr-count", "watchlist": "wl-message",
           "library": "lib-count", "ask": "ask-status", "graph": "graph-clock",
           "learn": "learn-checks"}
    if view.key == "watchlist":
        rows = page.js("[...document.querySelectorAll('#wl-entries tbody tr')]"
                       ".map(r => r.cells[0].innerText.split('\\n')[0])")
        return ", ".join(rows)
    return page.js(text(ids[view.key])).replace("\n", " ")[:110]


def seed_watchlist(path: Path) -> None:
    from equity_desk.watchlist import WatchlistStore
    store = WatchlistStore(path)
    store.create(WATCHLIST)
    for s in WATCHLIST_SYMBOLS:
        store.add(WATCHLIST, s)


def main() -> int:
    # Imported here so the view list can be read (by the tests) without the
    # browser driver installed.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from capture_screenshots import CHROME_CANDIDATES, Page, free_port, tab, wait_http

    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-views-"))
    seed_watchlist(tmp / "watchlists.sqlite")
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_MEMORY": str(tmp / "memory.sqlite"),
           "EQUITY_DESK_COMMUNITY": str(tmp / "community.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "--use-angle=swiftshader",
                                "--enable-unsafe-swiftshader", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{app_port}/"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("document.getElementById('scr-table') !== null", "the app", 60)
        for view in VIEWS:
            tab(page, view.tab)
            fill(page, view)
            page.wait(view.ready, f"the {view.tab} view", 90)
            if view.key == "graph":
                time.sleep(6)                          # let the force layout settle
                page.js("window.equityGraph.fit(0)")
            for theme in THEMES:
                set_theme(page, theme)
                time.sleep(2.5 if view.key == "graph" else 1.5)
                page.js("window.scrollTo(0, 0)")
                w, h = capture(page, shot_path(view, theme))
                print(f"wrote {shot_path(view, theme).relative_to(ROOT)} ({w}x{h}): "
                      f"{summary(page, view)}")
            set_theme(page, "dark")
        return 0
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
