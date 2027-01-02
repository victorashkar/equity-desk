"""Save the Crypto tab as a clone of this repository shows it: no CoinGecko
store, so the empty state and the Binance closes alone, in both themes at 375
and 1280 px (docs/crypto-{dark,light}-{375,1280}.png).

CoinGecko's terms do not allow passing its data on (docs/DATA.md), so the
script refuses a warehouse that holds any. Build one without a store first:

    export EQUITY_DESK_CRYPTO=/nonexistent EQUITY_DESK_DB=/tmp/no-store.duckdb
    python -m equity_desk.refresh --offline
    python scripts/capture_crypto.py             # needs Google Chrome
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

DOCS = Path(__file__).resolve().parents[1] / "docs"


def main() -> int:
    import duckdb

    from equity_desk import config
    with duckdb.connect(str(config.DB_PATH), read_only=True) as con:
        held = con.execute("SELECT (SELECT count(*) FROM raw.crypto_daily) + "
                           "(SELECT count(*) FROM raw.crypto_supply)").fetchone()[0]
    if held:
        print("this warehouse holds CoinGecko data, which may not be published; see the top of this "
              "script", file=sys.stderr)
        return 1
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-crypto-"))
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app, base = start_app(env, tmp / "app.log")
    browser = None
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
        page = first_page(cdp)
        for width in (375, 1280):
            page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                      deviceScaleFactor=1, mobile=width < 768)
            page.call("Page.navigate", url=f"{base}/?crypto=BTCUSDT")
            page.wait("document.querySelector('#cx-price .main-svg') !== null"
                      " && document.getElementById('cx-empty') !== null"
                      " && document.getElementById('crypto-view').checkVisibility()", "the Crypto tab", 120)
            for theme in ("dark", "light"):
                light = json.dumps(theme == "light")
                page.js("(() => { const s = document.getElementById('theme-light');"
                        f" if (s.checked !== {light}) s.click(); }})()")
                time.sleep(3)
                height = page.js("Math.ceil(document.getElementById('crypto-view').getBoundingClientRect()"
                                 ".bottom + window.scrollY) + 8")
                data = page.call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                                 clip={"x": 0, "y": 0, "width": width, "height": height, "scale": 1})["data"]
                path = DOCS / f"crypto-{theme}-{width}.png"
                path.write_bytes(base64.b64decode(data))
                print(f"wrote docs/{path.name}")
        return 0
    finally:
        if browser:
            browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
