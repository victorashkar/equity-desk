"""Print every company's one-page summary to PDF in headless Chrome and check
that each is one page, on A4 and on Letter.

For each of the stored companies the script opens /summary/<TICKER> on the
running app and asks Chrome for a PDF (Page.printToPDF, the same engine as
the browser's Print dialog) on A4 (210 x 297 mm) and on Letter (8.5 x 11 in),
with 10 mm margins and backgrounds printed, and counts the PDF's pages. It
fails (exit code 1) when any PDF has more than one page. It does so twice per
company: at the default assumptions, and with every slider and switch moved
(views/address.py), when the page also lists each changed assumption.

It also checks, for Coca-Cola and JPMorgan:
- that a page opened in the dark theme prints in the light theme's colours
  (the computed page and card backgrounds under print media are the light
  surface and raised tokens);
- that the page is no wider than the screen at 375, 768 and 1280 px;
- that vendored axe-core finds no serious or critical violation on the page
  in either theme.

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline      # a warehouse with the marts
    python scripts/print_summaries.py            # needs Google Chrome
    python scripts/print_summaries.py --shots    # also rewrites docs/summary-*.png

Writes results/summary_print.json with every page count.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, Page, first_page, start_app, start_chrome  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "results" / "summary_print.json"
AXE = Path(__file__).resolve().parent / "vendor" / "axe-core" / "axe.min.js"
MM = 1 / 25.4                                   # inches per millimetre
PAPERS = {"A4": (210 * MM, 297 * MM), "Letter": (8.5, 11.0)}
MARGIN = 10 * MM
WIDTHS = (375, 768, 1280)
CHECKED = ("KO", "JPM")
THEMES = ("light", "dark")
AT_SLIDERS = "g=0.04&m=0.3&wacc_erp=0.055&mid=1"      # the sliders of the summary-ko-sliders shots
FAILING = ("serious", "critical")


def pdf_page_count(data: bytes) -> int:
    """Pages in a PDF: the /Count of its root page tree (the /Pages object
    with no /Parent), else the number of /Type /Page objects."""
    counts = []
    for obj in re.findall(rb"\d+\s+\d+\s+obj(.*?)endobj", data, re.S):
        if re.search(rb"/Type\s*/Pages\b", obj) and b"/Parent" not in obj:
            c = re.search(rb"/Count\s+(\d+)", obj)
            if c:
                counts.append(int(c.group(1)))
    if counts:
        return max(counts)
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", data))


def tickers() -> list[str]:
    import duckdb
    from equity_desk import config
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    try:
        return [t for (t,) in con.execute("SELECT ticker FROM raw.companies ORDER BY ticker").fetchall()]
    finally:
        con.close()


def moved_everything() -> dict[bool, str]:
    """The longest changed-assumption line: every slider at 45% of its range,
    on its step, and every switch away from its default. By is_financial."""
    from equity_desk import valuation as val
    from equity_desk.views import address
    out = {}
    for financial, keys, specs in ((False, address.DCF_KEYS, val.SPECS_BY_KEY),
                                   (True, address.RI_KEYS, val.RI_SPECS_BY_KEY)):
        parts = []
        for k, name in keys.items():
            s = specs[name]
            v = s.low + s.step * round(0.45 * (s.high - s.low) / s.step)
            parts.append(f"{k}={v:.4f}")
        if not financial:
            parts += [f"{s.key}={int(not s.default)}" for s in address.SWITCHES]
        out[financial] = "&".join(parts)
    return out


def finance_filers() -> set[str]:
    import duckdb
    from equity_desk import config
    from equity_desk.valuation import FINANCE_SIC_PREFIXES
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    try:
        return {t for t, sic in con.execute("SELECT ticker, sic FROM raw.companies").fetchall()
                if (sic or "").startswith(FINANCE_SIC_PREFIXES)}
    finally:
        con.close()


def open_summary(page: Page, base: str, ticker: str, theme: str = "light", query: str = "") -> None:
    url = f"{base}/summary/{ticker}?theme={theme}" + (f"&{query}" if query else "")
    page.call("Page.navigate", url=url)
    try:
        page.wait(f"document.readyState === 'complete' && document.title.startsWith({json.dumps(ticker + ' ')})",
                  f"the {ticker} summary", 60)
    except RuntimeError as e:
        seen = page.js("[location.href, document.readyState, document.title]")
        raise RuntimeError(f"{e} at {url}; the browser has {seen}") from None


def print_pdf(page: Page, paper: str) -> bytes:
    w, h = PAPERS[paper]
    data = page.call("Page.printToPDF", paperWidth=w, paperHeight=h, marginTop=MARGIN,
                     marginBottom=MARGIN, marginLeft=MARGIN, marginRight=MARGIN,
                     printBackground=True, preferCSSPageSize=False,
                     displayHeaderFooter=False)["data"]
    return base64.b64decode(data)


def set_width(page: Page, width: int, scale: int = 1) -> None:
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
              deviceScaleFactor=scale, mobile=width < 768)
    time.sleep(0.3)


def shot(page: Page, path: Path, width: int, scale: int = 1) -> None:
    set_width(page, width, scale)
    height = int(page.js("document.documentElement.scrollHeight"))
    data = page.call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                     clip={"x": 0, "y": 0, "width": width, "height": height, "scale": 1})["data"]
    path.write_bytes(base64.b64decode(data))
    print(f"wrote {path.relative_to(ROOT)} ({width} x {height} CSS px)")


def light_rgb(name: str) -> str:
    from equity_desk.views import theme
    h = theme.tokens()["light"][name].lstrip("#")
    return "rgb({}, {}, {})".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shots", action="store_true", help="rewrite docs/summary-*.png")
    args = ap.parse_args(argv)
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    names = tickers()
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-print-"))
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    report: dict = {"run": None, "pages": {}, "pages_at_sliders": {}, "faults": []}
    faults = report["faults"]
    try:
        page = first_page(cdp)
        report["run"] = {
            "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                     text=True).stdout.strip(),
            "uncommitted_changes": bool(subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                capture_output=True, text=True).stdout.strip()),
            "browser": page.call("Browser.getVersion")["product"],
            "companies": len(names), "papers": list(PAPERS), "margin_mm": 10}
        set_width(page, 1280)

        # 1. Every company on both papers, at the defaults and with every
        # slider and switch moved.
        moved, finance = moved_everything(), finance_filers()
        for key, what in (("pages", "at the defaults"), ("pages_at_sliders", "with every slider moved")):
            for t in names:
                query = moved[t in finance] if key == "pages_at_sliders" else ""
                open_summary(page, base, t, query=query)
                listed = int(page.js("document.querySelectorAll('[data-figure^=\"changed:\"]').length"))
                # A slider whose default is that very position is not a change.
                if (listed < query.count("=") - 2) if query else listed:
                    faults.append(f"{t} {what}: {listed} changed assumptions listed")
                counts = {p: pdf_page_count(print_pdf(page, p)) for p in PAPERS}
                report[key][t] = counts
                if any(n != 1 for n in counts.values()):
                    faults.append(f"{t} {what}: {counts}")
            worst = max(max(c.values()) for c in report[key].values())
            print(f"printed {len(names)} summaries {what} on {', '.join(PAPERS)}: at most {worst} page(s) each")

        # 2. A dark page prints light.
        for t in CHECKED:
            open_summary(page, base, t, "dark")
            page.call("Emulation.setEmulatedMedia", media="print")
            got = page.js("[getComputedStyle(document.body).backgroundColor,"
                          " getComputedStyle(document.querySelector('.sum-card')).backgroundColor]")
            page.call("Emulation.setEmulatedMedia", media="")
            want = [light_rgb("surface"), light_rgb("raised")]
            print(f"{t} dark page under print media: page {got[0]}, card {got[1]}")
            if got != want:
                faults.append(f"{t}: printed backgrounds {got}, expected the light tokens {want}")

        # 3. No sideways scrolling at the three widths, with the longest line.
        widths = {}
        for t in CHECKED:
            open_summary(page, base, t, query=moved[t in finance] + "&growth=0.04")
            for w in WIDTHS:
                set_width(page, w)
                widths[f"{t} {w}"] = int(page.js("Math.max(document.documentElement.scrollWidth,"
                                                 " document.body.scrollWidth)"))
                if widths[f"{t} {w}"] > w:
                    faults.append(f"{t}: the page is {widths[f'{t} {w}']} px wide on a {w} px screen")
        report["widths"] = widths
        print("page width at each screen width:", widths)

        # 4. axe-core in both themes.
        report["axe"] = {}
        set_width(page, 1280)
        for t in CHECKED:
            for th in ("light", "dark"):
                open_summary(page, base, t, th, moved[t in finance] + "&growth=0.04")
                page.js(AXE.read_text(encoding="utf-8") + "\n;true")
                found = page.js("axe.run(document, {resultTypes: ['violations']})"
                                ".then(r => r.violations.map(v => ({id: v.id, impact: v.impact,"
                                " help: v.help, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 5)})))")
                bad = [v for v in found if v["impact"] in FAILING]
                report["axe"][f"{t} {th}"] = {"violations": len(found), "serious_or_critical": len(bad),
                                              "by_rule": {v["id"]: v["impact"] for v in found}}
                print(f"axe {t} {th}: {len(found)} violations, {len(bad)} serious or critical")
                faults += [f"axe {t} {th}: {v['id']}: {v['help']}: {v['nodes']}" for v in bad]

        if args.shots:
            for t, w, th, scale in (("KO", 1280, "light", 1), ("KO", 768, "dark", 1),
                                    ("JPM", 375, "dark", 2), ("JPM", 1280, "dark", 1)):
                open_summary(page, base, t, th)
                shot(page, DOCS / f"summary-{t.lower()}-{w}-{th}.png", w, scale)
            for th in THEMES:
                open_summary(page, base, "KO", th, AT_SLIDERS)
                shot(page, DOCS / f"summary-ko-sliders-1280-{th}.png", 1280)
            # What lands on paper: print media at the width of A4 at 96 px an inch.
            for t in CHECKED:
                open_summary(page, base, t, "dark")
                page.call("Emulation.setEmulatedMedia", media="print")
                shot(page, DOCS / f"summary-{t.lower()}-print.png", 794)
                page.call("Emulation.setEmulatedMedia", media="")
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
    report["passed"] = not faults
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for f in faults:
        print("fault: " + f)
    print(f"wrote {OUT.relative_to(ROOT)}; {'passed' if not faults else 'FAILED'}")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
