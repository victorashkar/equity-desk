"""Check the weekly report pages in headless Chrome, and print them.

For every stored week, and the list of weeks:
- vendored axe-core finds no serious or critical violation in either theme;
- the page is no wider than the screen at 375, 768 and 1280 px;
- a page opened in the dark theme prints on the light theme's colours, without
  its controls, and the PDF's pages are counted on A4 and Letter (a report runs over
  as many as it needs).

    pip install -e ".[shots]"
    python -m equity_desk.refresh --offline
    python scripts/check_weekly.py            # needs Google Chrome
    python scripts/check_weekly.py --shots    # also rewrites docs/weekly-*.png

Writes results/weekly_page.json and exits with 1 on a fault.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_screenshots import CHROME_CANDIDATES, Page, first_page, start_app, start_chrome  # noqa: E402
from print_summaries import (AXE, DOCS, FAILING, PAPERS, ROOT, THEMES, WIDTHS, light_rgb,  # noqa: E402
                             pdf_page_count, print_pdf, set_width, shot)

OUT = ROOT / "results" / "weekly_page.json"
EXAMPLE, IDEAS = "2024-W18", "2026-W53"


def open_page(page: Page, base: str, path: str, theme: str) -> None:
    page.call("Page.navigate", url=f"{base}{path}?theme={theme}")
    page.wait(f"document.readyState === 'complete' && location.pathname === {json.dumps(path)} && "
              f"document.documentElement.dataset.bsTheme === '{theme}'", path, 60)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shots", action="store_true", help="rewrite docs/weekly-*.png")
    args = ap.parse_args(argv)
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    weeks = sorted(p.stem for p in (ROOT / "results" / "weekly").glob("*.json"))
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-weekly-"))
    # Only the committed weeks: an empty folder stands in for the user's own.
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"), "EQUITY_DESK_WEEKLY": str(tmp / "weekly"),
           "EQUITY_DESK_ASSISTANT": "extractive"}
    app, base = start_app(env, tmp / "app.log")
    try:
        browser, cdp = start_chrome(chrome, tmp / "chrome")
    except BaseException:
        app.terminate()
        raise
    faults: list[str] = []
    report: dict = {"weeks": weeks, "axe": {}, "widths": {}, "pages": {}, "faults": faults}
    try:
        page = first_page(cdp)
        report["run"] = {
            "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                     text=True).stdout.strip(),
            "uncommitted_changes": bool(subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                capture_output=True, text=True).stdout.strip()),
            "browser": page.call("Browser.getVersion")["product"]}
        for path in ["/weekly", *(f"/weekly/{w}" for w in weeks)]:
            for theme in THEMES:
                set_width(page, 1280)
                open_page(page, base, path, theme)
                page.js(AXE.read_text(encoding="utf-8") + "\n;true")
                found = page.js("axe.run(document, {resultTypes: ['violations']}).then(r => r.violations.map(v => "
                                "({id: v.id, impact: v.impact, nodes: v.nodes.map(n => n.target.join(' '))"
                                ".slice(0, 5)})))")
                bad = [v for v in found if v["impact"] in FAILING]
                report["axe"][f"{path} {theme}"] = {"violations": len(found), "serious_or_critical": len(bad)}
                faults += [f"axe {path} {theme}: {v['id']} {v['nodes']}" for v in bad]
            for w in WIDTHS:
                set_width(page, w)
                wide = int(page.js("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)"))
                report["widths"][f"{path} {w}"] = wide
                if wide > w:
                    faults.append(f"{path}: {wide} px wide on a {w} px screen")
        set_width(page, 1280)
        for w in weeks:
            open_page(page, base, f"/weekly/{w}", "dark")
            page.call("Emulation.setEmulatedMedia", media="print")
            got = page.js("[getComputedStyle(document.body).backgroundColor, getComputedStyle("
                          "document.querySelector('.wk-card')).backgroundColor, getComputedStyle("
                          "document.querySelector('.wk-controls')).display]")
            page.call("Emulation.setEmulatedMedia", media="")
            if got != [light_rgb("surface"), light_rgb("raised"), "none"]:
                faults.append(f"{w} in print: {got}")
            report["pages"][w] = {p: pdf_page_count(print_pdf(page, p)) for p in PAPERS}
        print(json.dumps({k: report[k] for k in ("axe", "widths", "pages")}, indent=1))
        if args.shots:
            for theme in THEMES:
                open_page(page, base, f"/weekly/{EXAMPLE}", theme)
                shot(page, DOCS / f"weekly-{theme}-1280.png", 1280)
                open_page(page, base, f"/weekly/{IDEAS}", theme)
                shot(page, DOCS / f"weekly-ideas-{theme}-375.png", 375, 2)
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
