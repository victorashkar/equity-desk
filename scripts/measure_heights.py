"""Measure how high every section of the Company view is once its figures are
in, for every company at 375, 768 and 1280 px, and store it as
src/equity_desk/views/card_heights.json.

The loading skeletons (src/equity_desk/assets/loading.js) hold a section at
this height until its content arrives, so the page does not jump. The file is
a measurement of the committed page: run this again after a change that makes
a card higher or lower. scripts/layout_check.py loads three companies and
fails when a skeleton and its content differ by more than its tolerance.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/measure_heights.py            # needs Google Chrome; about 2 minutes
    python scripts/measure_heights.py --workers 4 --tickers KO JPM   # prints, writes nothing

The companies are shared between workers, each with its own app and browser.
A page is loaded once at 1280 px and then narrowed: a section's height
depends on its width only, not on how the window came to have it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout_check as lc  # noqa: E402
from capture_screenshots import CHROME_CANDIDATES, first_page, start_app, start_chrome  # noqa: E402

from equity_desk import config, queries  # noqa: E402
from equity_desk.views.company import SECTIONS  # noqa: E402

OUT = lc.ROOT / "src" / "equity_desk" / "views" / "card_heights.json"
IDS = [target for target, _ in SECTIONS]

HEIGHTS_JS = r"""((ids) => ids.map(id => {
  const el = document.getElementById(id);
  return el && el.checkVisibility() ? Math.round(el.getBoundingClientRect().height) : null;
}))"""


def measure(tickers: list[str]) -> dict[str, list[list[int | None]]]:
    """{ticker: one list of section heights per width} with one app and browser."""
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-heights-"))
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"), "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(next(c for c in CHROME_CANDIDATES if c and Path(c).exists()), tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    out: dict[str, list[list[int | None]]] = {}
    try:
        page = first_page(cdp)
        for ticker in tickers:
            rows = {}
            for width in sorted(lc.WIDTHS, reverse=True):
                lc.set_width(page, width)
                if width == max(lc.WIDTHS):
                    lc.load(page, base, ticker)
                else:
                    lc.settle(page, 1.0)
                rows[width] = page.js(f"{HEIGHTS_JS}({json.dumps(IDS)})")
            out[ticker] = [rows[w] for w in lc.WIDTHS]
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=min(9, max(1, (os.cpu_count() or 2) // 3)))
    ap.add_argument("--tickers", nargs="*", help="measure these only and print them")
    args = ap.parse_args()
    if args.tickers:
        tickers = args.tickers
    else:
        with duckdb.connect(str(config.DB_PATH), read_only=True) as con:
            tickers = [c["ticker"] for c in queries.companies(con)]
    workers = min(args.workers, len(tickers))
    with ProcessPoolExecutor(workers) as pool:
        parts = list(pool.map(measure, [tickers[i::workers] for i in range(workers)]))
    heights = {t: v for part in parts for t, v in part.items()}
    if args.tickers:
        for t in tickers:
            for w, row in zip(lc.WIDTHS, heights[t]):
                print(t, w, dict(zip(IDS, row)))
        return 0
    rows = ",\n".join(f'"{t}":' + json.dumps(heights[t], separators=(",", ":")) for t in sorted(heights))
    OUT.write_text(f'{{"widths":{json.dumps(list(lc.WIDTHS))},"sections":{json.dumps(IDS)},\n'
                   f'"heights":{{\n{rows}\n}}}}\n', encoding="utf-8")
    print(f"wrote {OUT.relative_to(lc.ROOT)}: {len(heights)} companies, {len(IDS)} sections, "
          f"{len(lc.WIDTHS)} widths")
    return 0


if __name__ == "__main__":
    sys.exit(main())
