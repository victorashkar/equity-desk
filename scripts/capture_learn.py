"""Drive the running app in headless Chrome and save pictures of the Learn tab
and of the 'explain' action in the Company view.

Opens the Learn tab, picks the ROE against ROIC lesson for Apple, presses
Explain for return on invested capital and saves the page; then opens Apple
in the Company view, presses 'explain' next to Revenue and saves the
statement column with the cited explanation.

    pip install -e ".[shots]"
    python scripts/capture_learn.py          # needs Google Chrome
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
from capture_screenshots import CHROME_CANDIDATES, Page, free_port, tab, wait_http  # noqa: E402
from capture_valuation_3d import clip_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TEXT = "(document.getElementById({}) || {{}}).innerText || ''"


def text(element_id: str) -> str:
    return TEXT.format(json.dumps(element_id))


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-learn-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite"), "EQUITY_DESK_ASSISTANT": "extractive"}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{app_port}/"
        wait_http(base)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)

        # 1. Learn tab: ROE against ROIC on Apple, then Explain ROIC.
        page.call("Page.navigate", url=base)
        page.wait("document.getElementById('learn-lesson') !== null", "the Learn controls", 60)
        tab(page, "Learn")
        page.js("[...document.querySelectorAll('#learn-lesson input')]"
                ".find(i => i.value === 'roe_roic').click()")
        page.wait(f"{text('learn-content')}.includes('ROE against ROIC') && "
                  f"{text('learn-content')}.includes('checks match the app')", "the lesson", 30)
        page.click("#learn-explain-go")
        page.wait(f"{text('learn-explain-result')}.includes('Source check passed')", "the explainer", 30)
        print("lesson:", page.js(f"{text('learn-checks')}"))
        print("explainer:", page.js(f"{text('learn-explain-result')}").split("\n")[0])
        page.shot(DOCS / "learn-roe-roic.png")

        # 2. Company view: explain Apple's revenue line.
        page.call("Page.navigate", url=base + "?ticker=AAPL")
        btn = ("[...document.querySelectorAll('button.explain-btn')]"
               ".find(b => JSON.parse(b.id).key === 'revenue')")
        page.wait(f"{btn} !== undefined && {text('company-head')}.startsWith('Apple')",
                  "Apple's statements", 60)
        time.sleep(3)   # let the link's ticker change and its reset of the panel finish
        page.js(f"{btn}.click()")
        page.wait(f"{text('explain-result')}.includes('prints it as')", "the revenue explainer", 30)
        time.sleep(1)
        shown = page.js(text("explain-result"))
        assert "prints it as" in shown, shown
        print("company explainer:", shown.split("\n")[0])
        col = "document.getElementById('explain-result').parentElement"
        page.js(f"{col}.id = 'statement-column'")
        page.js(f"{col}.scrollIntoView()")
        time.sleep(0.5)
        data = page.call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                         clip=clip_of(page, "statement-column"))["data"]
        path = DOCS / "explain-revenue.png"
        path.write_bytes(base64.b64decode(data))
        print(f"wrote {path.relative_to(ROOT)}")
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
