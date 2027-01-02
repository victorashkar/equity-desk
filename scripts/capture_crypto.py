"""Save the Crypto tab as a fresh clone shows it: bitcoin's price chart with its
indicators and the note on how to get the supply figures. Headless Chrome, in
the dark and the light theme, at a phone (375 px) and a laptop (1280 px) width.

The app runs on a copy of the warehouse without CoinGecko figures
(scripts/crypto_warehouse.py), whatever is in data/local: CoinGecko's terms do
not say its data may be published, so no picture in the repository shows any.
The script stops if the supply table or the gap chart is on the page.

Writes docs/crypto-{dark,light}-{375,1280}.png.

    pip install -e ".[shots]"
    python scripts/capture_crypto.py           # needs Google Chrome
"""

from __future__ import annotations

import base64
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, first_page, start_app, start_chrome  # noqa: E402
from crypto_warehouse import without  # noqa: E402
from layout_check import CRYPTO_READY_JS, THEMES, set_width, settle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WIDTHS = (375, 1280)
READY_JS = CRYPTO_READY_JS["no figures"]


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-crypto-"))
    app = browser = None
    try:
        app, base = start_app({**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
                               "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
                               "EQUITY_DESK_DB": str(without(tmp / "without.duckdb"))}, tmp / "app.log")
        browser, cdp = start_chrome(chrome, tmp / "chrome")
        page = first_page(cdp)
        for width in WIDTHS:
            set_width(page, width)
            page.call("Page.navigate", url=f"{base}/?crypto=BTCUSDT")
            page.wait(READY_JS, "the Crypto tab", 120)
            for theme in THEMES:
                if page.js("document.documentElement.dataset.bsTheme") != theme:
                    page.click("#theme-light")
                    page.wait(f"document.documentElement.dataset.bsTheme === '{theme}'", f"the {theme} theme", 30)
                settle(page, 3.0)
                page.wait(READY_JS, "the chart in the new theme", 60)
                if page.js("document.querySelector('#crypto-supply-table') !== null"
                           " || document.getElementById('crypto-gap-card').checkVisibility()"):
                    raise RuntimeError("the page shows CoinGecko figures; nothing was saved")
                clip = page.js("(() => { const r = document.getElementById('crypto-view').getBoundingClientRect();"
                               " return {x: 0, y: r.y + scrollY - 8, width: innerWidth, height: r.height + 16,"
                               " scale: 1}; })()")
                data = page.call("Page.captureScreenshot", format="png", clip=clip,
                                 captureBeyondViewport=True)["data"]
                path = DOCS / f"crypto-{theme}-{width}.png"
                path.write_bytes(base64.b64decode(data))
                print(f"wrote {path.relative_to(ROOT)}")
        return 0
    finally:
        for p in (browser, app):
            if p is not None:
                p.terminate()
                p.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
