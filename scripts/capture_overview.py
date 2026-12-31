"""The first screen of the Company view before and after the overview, taken
the same way: Coca-Cola, the same window (1280 x 900 px in the dark theme,
375 x 812 px in the light one), the same warehouse.

'Before' is the app of commit BEFORE, the last one without the overview, read
out of git into a temporary directory; 'after' is the working tree.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/capture_overview.py           # needs Google Chrome and the git history

Writes docs/overview-{before,after}-{1280-dark,375-light}.png.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, first_page, start_app, start_chrome  # noqa: E402
from layout_check import ROOT, load, set_theme, set_width, shot  # noqa: E402

BEFORE = "fd6f36d"
TICKER = "KO"
WINDOWS = ((1280, 900, "dark"), (375, 812, "light"))


def capture(which: str) -> None:
    chrome = next(c for c in CHROME_CANDIDATES if c and Path(c).exists())
    with tempfile.TemporaryDirectory(prefix="equity-desk-overview-", ignore_cleanup_errors=True) as d:
        tmp = Path(d)
        env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
               "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"), "EQUITY_DESK_ASSISTANT": "extractive"}
        if which == "before":
            tar = subprocess.run(["git", "archive", BEFORE, "src", "data/reference"], cwd=ROOT,
                                 capture_output=True, check=True).stdout
            with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                t.extractall(tmp / "tree", filter="data")
            env |= {"PYTHONPATH": str(tmp / "tree" / "src"), "EQUITY_DESK_DATA": str(ROOT / "data")}
        app, base = start_app(env, tmp / "app.log")
        try:
            browser, cdp = start_chrome(chrome, tmp / "chrome")
        except BaseException:
            app.terminate()
            raise
        try:
            page = first_page(cdp)
            for width, height, theme in WINDOWS:
                set_width(page, width)
                page.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                          deviceScaleFactor=1, mobile=width < 768)
                load(page, base, TICKER)
                set_theme(page, theme, TICKER)
                has = page.js("!!document.getElementById('overview')")
                if has != (which == "after"):
                    raise RuntimeError(f"the '{which}' app {'has' if has else 'has no'} overview")
                page.js("document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); true")
                shot(page, ROOT / "docs" / f"overview-{which}-{width}-{theme}.png")
        finally:
            browser.terminate()
            app.terminate()
            browser.wait(10)
            app.wait(10)


def main() -> int:
    if not any(c and Path(c).exists() for c in CHROME_CANDIDATES):
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(capture, ("before", "after")))
    print(json.dumps({"before": BEFORE, "ticker": TICKER, "windows": WINDOWS}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
