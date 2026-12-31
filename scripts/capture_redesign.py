"""Before and after captures of the redesigned first screen (issue #198).

The Company (Coca-Cola), Screener and Watchlist tabs at 1280 and 375 px in the
dark and the light theme, cut at the first screen: what a reader sees before
scrolling. The 'before' pictures come from the code at the commit before the
change, the 'after' ones from the working tree, both on the same warehouse and
the same watchlist, so only the interface differs.

    pip install -e ".[shots]"
    python scripts/capture_redesign.py --side before     # needs Google Chrome
    python scripts/capture_redesign.py --side after

--side before writes `git archive <BEFORE_COMMIT> src` into a temporary folder
and starts the app from there; the working tree is not touched. The files are
docs/redesign/<view>-<side>-<width>-<theme>.png. The phone pictures are taken
at 2 device pixels per CSS pixel (750 px wide).
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "redesign"
# The last commit on main before the redesign.
BEFORE_COMMIT = "fd6f36d4a115eca2156889af9020191a0c35b9ab"
SIDES = ("before", "after")
THEMES = ("dark", "light")
# Width: (height, device pixels per CSS pixel). One screen each.
SCREENS = {1280: (900, 1), 375: (812, 2)}
TICKER = "KO"
# View: (address, tab label, JS that is true once the view has drawn).
IDLE = "!document.querySelector('[data-dash-is-loading=\"true\"]')"
VIEWS = {
    "company": (f"/?ticker={TICKER}", "Company",
                "document.querySelector('#chart .main-svg') !== null"
                " && document.querySelector('#statement table') !== null"
                " && document.querySelector('#dcf-result dl') !== null && " + IDLE),
    "screener": ("/", "Screener",
                 "document.querySelectorAll('#scr-table tbody tr').length > 1"
                 " && document.querySelector('#scr-scatter .main-svg') !== null && " + IDLE),
    "watchlist": ("/", "Watchlist",
                  "document.querySelector('#wl-entries .main-svg') !== null"
                  " && document.querySelector('#wl-corr .main-svg') !== null && " + IDLE),
}


def path(view: str, side: str, width: int, theme: str) -> Path:
    return OUT / f"{view}-{side}-{width}-{theme}.png"


def source_of(side: str, tmp: Path) -> Path:
    """The src folder the app runs from: the working tree's, or the one of
    BEFORE_COMMIT unpacked into `tmp`."""
    if side == "after":
        return ROOT / "src"
    tar = subprocess.run(["git", "archive", BEFORE_COMMIT, "src"], cwd=ROOT, check=True,
                         capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(tmp / "before", filter="data")
    return tmp / "before" / "src"


def app_env(src: Path, tmp: Path) -> dict:
    """The app's environment: its code from `src`, the committed warehouse and
    library, a watchlist and rule log of its own, no local model."""
    return {**os.environ, "PYTHONPATH": str(src), "EQUITY_DESK_DATA": str(ROOT / "data"),
            "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
            "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
            "EQUITY_DESK_ASSISTANT": "extractive"}


def capture(chrome: str, base: str, tmp: Path, out: Path, side: str, view: str, width: int) -> list[str]:
    """One view at one width in both themes, in a browser of its own."""
    from capture_screenshots import first_page, start_chrome

    height, scale = SCREENS[width]
    address, tab, ready = VIEWS[view]
    done = []
    browser, cdp = start_chrome(chrome, tmp / f"chrome-{view}-{width}")
    try:
        page = first_page(cdp)
        page.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=scale, mobile=width < 768)
        page.call("Page.navigate", url=base + address)
        page.wait("document.querySelectorAll('#main-tab a, #main-tab button').length > 0", "the app", 60)
        page.wait(IDLE, "the first callbacks", 120)
        time.sleep(1.0)
        page.js("[...document.querySelectorAll('#main-tab a, #main-tab button')]"
                f".find(e => e.innerText.trim() === {json.dumps(tab)}).click(); true")
        for theme in THEMES:
            if page.js("document.documentElement.dataset.bsTheme") != theme:
                page.click("#theme-light")
                time.sleep(0.5)
            page.wait(ready, f"the {tab} tab", 120)
            time.sleep(2.0)      # chart redraw and the 200 ms colour fade
            page.js("document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); true")
            data = page.call("Page.captureScreenshot", format="png")["data"]
            f = out / path(view, side, width, theme).name
            f.write_bytes(base64.b64decode(data))
            done.append(f"wrote {f.name} ({width * scale}x{height * scale})")
    finally:
        browser.terminate()
        browser.wait(10)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--side", choices=SIDES, required=True)
    ap.add_argument("--out", type=Path, default=OUT, help="folder to write to (default docs/redesign)")
    args = ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from capture_screenshots import CHROME_CANDIDATES, SYMBOLS, WATCHLIST, seed_watchlist, start_app

    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-redesign-"))
    seed_watchlist(tmp / "watchlists.sqlite", WATCHLIST, SYMBOLS)
    app, base = start_app(app_env(source_of(args.side, tmp), tmp), tmp / "app.log")
    try:
        # Six pictures at a time: the waits are for the browser, not the app.
        with ThreadPoolExecutor(len(VIEWS) * len(SCREENS)) as pool:
            jobs = [pool.submit(capture, chrome, base, tmp, args.out, args.side, v, w)
                    for w in SCREENS for v in VIEWS]
            for job in jobs:
                print("\n".join(job.result()))
        return 0
    finally:
        app.terminate()
        app.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
