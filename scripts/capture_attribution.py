"""Drive the running app in headless Chrome and save the waterfall from the
default value to the value at the sliders, in the dark and the light theme,
at a phone width (375 px) and a laptop width (1280 px).

Coca-Cola's DCF card: four sliders are moved by the keyboard, as a user
would (revenue growth up 2 points, operating margin up 3, beta up 0.2,
terminal growth down 0.5), the waterfall's 'Show data' table is opened, the
section is checked to be no wider than the page and saved as
docs/attribution-{dark,light}-{375,1280}.png. Then JPMorgan's residual
income card the same way (ROE up 2 points, cost of equity down 1), saved
as docs/attribution-ri-{dark,light}-1280.png.

    pip install -e ".[shots]"
    python scripts/capture_attribution.py        # needs Google Chrome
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
THEMES = ("dark", "light")
# (slider index in the card, arrow key, presses): one press is one slider step.
DCF_MOVES = ((0, "ArrowRight", 4), (1, "ArrowRight", 6), (5, "ArrowRight", 4),
             (9, "ArrowLeft", 2))
RI_MOVES = ((0, "ArrowRight", 8), (2, "ArrowLeft", 4))
CASES = (("KO", "dcf", DCF_MOVES, (375, 1280), "attribution-{theme}-{width}.png"),
         ("JPM", "ri", RI_MOVES, (1280,), "attribution-ri-{theme}-{width}.png"))


def section_clip(page: Page, graph: str) -> dict:
    """The row holding the waterfall: heading, intro, chart, data table, sentence."""
    r = page.js(f"(() => {{ const row = document.getElementById('{graph}').closest('.row');"
                " const a = row.getBoundingClientRect();"
                " return {x: Math.max(a.x - 8, 0), y: a.y + window.scrollY - 8,"
                " width: Math.min(a.width + 16, window.innerWidth), height: a.height + 16}; })()")
    r["scale"] = 1
    return r


def overflow(page: Page) -> int:
    return page.js("document.documentElement.scrollWidth - window.innerWidth")


def press(page: Page, key: str) -> None:
    code = {"ArrowRight": 39, "ArrowLeft": 37}[key]
    for kind in ("rawKeyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                  windowsVirtualKeyCode=code)
    time.sleep(0.15)


def move_sliders(page: Page, box: str, moves) -> None:
    for index, key, n in moves:
        page.js(f"document.querySelectorAll('#{box} [role=slider]')[{index}].focus(); true")
        for _ in range(n):
            press(page, key)
    page.js("document.activeElement.blur(); true")


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-attribution-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failed = []
    try:
        wait_http(f"http://127.0.0.1:{app_port}/")
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        for ticker, prefix, moves, widths, name in CASES:
            graph, box = f"{prefix}-attribution", f"{prefix}-card-box"
            url = f"http://127.0.0.1:{app_port}/?ticker={ticker}"
            for width in widths:
                page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                          deviceScaleFactor=1, mobile=width < 768)
                page.call("Page.navigate", url=url)
                page.wait(f"!!document.querySelector('#{graph} .js-plotly-plot .barlayer')"
                          f" && document.querySelectorAll('#{box} [role=slider]').length > 0",
                          "the waterfall", 120)
                time.sleep(2)
                move_sliders(page, box, moves)
                page.wait(f"document.getElementById('{graph}-note').innerText"
                          f".includes('the {len(moves)} moved assumptions')",
                          "the waterfall with the moved sliders", 60)
                page.js(f"document.getElementById('{graph}-summary').click()")
                page.wait(f"!!document.querySelector('#{graph}-data table')", "the data table", 30)
                for theme in THEMES:
                    light = theme == "light"
                    page.js("(() => { const s = document.getElementById('theme-light');"
                            f" if (s.checked !== {json.dumps(light)}) s.click(); }})()")
                    page.wait(f"document.documentElement.getAttribute('data-bs-theme') === '{theme}'",
                              f"the {theme} theme", 30)
                    time.sleep(3)
                    page.js(f"document.getElementById('{graph}').scrollIntoView()")
                    time.sleep(1)
                    if overflow(page) > 0:
                        failed.append(f"{ticker} {theme} {width}px scrolls sideways by "
                                      f"{overflow(page)} px")
                    path = DOCS / name.format(theme=theme, width=width)
                    data = page.call("Page.captureScreenshot", format="png",
                                     clip=section_clip(page, graph),
                                     captureBeyondViewport=True)["data"]
                    path.write_bytes(base64.b64decode(data))
                    print(f"wrote {path.relative_to(ROOT)}")
            print(f"{ticker} note:", page.js(f"document.getElementById('{graph}-note').innerText"))
        for f in failed:
            print("overflow:", f, file=sys.stderr)
        return 1 if failed else 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
