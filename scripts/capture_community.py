"""Drive the running app in headless Chrome through the private-beta flow and
save a picture of the Community tab.

Uses a fresh community file in a temporary folder, so no existing account is
touched. Two demo accounts are made (demo_analyst and demo_reader); the
waitlist address is reader@example.com, a reserved example domain. Steps:
join the waitlist, issue a code with `python -m equity_desk.community invite`,
create an account with it, check the page script cannot read the session
cookie, start a thread on Apple, reply, edit the reply, then sign in as a
second account and check it is offered no Edit or Remove on the first
account's posts. Prints what it sees at each step.

    pip install -e ".[shots]"
    python scripts/capture_community.py      # needs Google Chrome
"""

from __future__ import annotations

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

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PW = "demo password only"


def text(element_id: str) -> str:
    return f"((document.getElementById({json.dumps(element_id)}) || {{}}).innerText || '')"


def fill(page: Page, element_id: str, value: str):
    page.js(f"document.getElementById({json.dumps(element_id)}).select && "
            f"document.getElementById({json.dumps(element_id)}).select()")
    page.type_into(f"#{element_id}", value)


def press(page: Page, button: str, message_id: str, expect: str, seconds: float = 30):
    page.click(f"#{button}")
    page.wait(f"{text(message_id)}.includes({json.dumps(expect)})", repr(expect), seconds)
    time.sleep(0.8)
    print(f"  {button}: {page.js(text(message_id))}")


def issue_code(env: dict) -> str:
    out = subprocess.run([sys.executable, "-m", "equity_desk.community", "invite", "--count", "1"],
                         env=env, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    print("  cli:", out.strip().replace("\n", " | "))
    return out.split()[1]


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-community-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_MEMORY": str(tmp / "memory.sqlite"),
           "EQUITY_DESK_COMMUNITY": str(tmp / "community.sqlite"), "EQUITY_DESK_ASSISTANT": "extractive"}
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
        page.call("Page.navigate", url=base)
        page.wait("document.getElementById('cm-status') !== null", "the Community controls", 60)
        tab(page, "Community")
        page.wait(f"{text('cm-status')}.includes('Signed out')", "signed-out status")
        print("1. status:", page.js(text("cm-status")))
        print("   threads:", page.js(text("cm-thread-list")))

        print("2. waitlist")
        fill(page, "cm-wl-email", "reader@example.com")
        press(page, "cm-wl-join", "cm-wl-message", "number 1")
        code = issue_code(env)

        print("3. create an account with the code")
        fill(page, "cm-username", "demo_analyst")
        fill(page, "cm-password", PW)
        fill(page, "cm-invite", code)
        press(page, "cm-register", "cm-account-message", "created")
        page.wait(f"{text('cm-status')}.includes('demo_analyst')", "signed-in status")
        print("   status:", page.js(text("cm-status")))
        print("   document.cookie seen by the page:", repr(page.js("document.cookie")))
        cookies = page.call("Network.getCookies", urls=[base])["cookies"]
        for c in cookies:
            print(f"   cookie {c['name']}: httpOnly={c['httpOnly']} sameSite={c.get('sameSite')} "
                  f"value length {len(c['value'])}")

        print("4. thread on Apple, reply, edit")
        fill(page, "cm-title", "Services share of gross profit")
        fill(page, "cm-body", "Services are about a quarter of revenue but a larger share of gross "
                              "profit. Which 10-K note splits cost of sales by segment?")
        press(page, "cm-new-thread", "cm-post-message", "Thread started.")
        fill(page, "cm-body", "Products and services cost of sales are on the face of the income statement.")
        press(page, "cm-reply", "cm-post-message", "Reply posted.")
        edit = "[...document.querySelectorAll('#cm-thread button')].filter(b => b.innerText === 'Edit')"
        page.wait(f"{edit}.length === 2", "two Edit buttons")
        page.js(f"{edit}[1].click()")
        page.wait(f"{text('cm-post-message')}.includes('Save edit')", "the edit prompt")
        fill(page, "cm-body", "Products and services cost of sales are both on the face of the "
                              "income statement, so no note is needed.")
        press(page, "cm-save-edit", "cm-post-message", "Post edited.")
        page.wait(f"{text('cm-thread')}.includes('edited')", "the edited mark")
        print("   thread:", page.js(text("cm-thread")).replace("\n", " | "))
        page.js("window.scrollTo(0, 0)")
        page.shot(DOCS / "community.png")

        print("5. a second account sees the thread without Edit or Remove")
        press(page, "cm-signout", "cm-account-message", "Signed out.")
        page.wait(f"{text('cm-status')}.includes('Signed out')", "signed out")
        print("   threads when signed out:", page.js(text("cm-thread-list")))
        fill(page, "cm-wl-email", "second.reader@example.com")
        press(page, "cm-wl-join", "cm-wl-message", "number 2")
        code2 = issue_code(env)
        fill(page, "cm-username", "demo_reader")
        fill(page, "cm-password", PW)
        fill(page, "cm-invite", code)
        press(page, "cm-register", "cm-account-message", "already been used")
        fill(page, "cm-password", PW)            # the app clears the box after each try
        fill(page, "cm-invite", code2)
        press(page, "cm-register", "cm-account-message", "created")
        page.wait(f"{text('cm-thread-list')}.includes('Services share')", "the thread list")
        page.js("[...document.querySelectorAll('#cm-thread-list button')][0].click()")
        page.wait(f"{text('cm-thread')}.includes('demo_analyst')", "the open thread")
        buttons = page.js("[...document.querySelectorAll('#cm-thread button')].map(b => b.innerText)")
        print("   buttons offered to demo_reader:", buttons)
        assert buttons == [], buttons
        fill(page, "cm-body", "Thanks, found it.")
        press(page, "cm-reply", "cm-post-message", "Reply posted.")
        page.wait(f"{text('cm-thread')}.includes('Thanks')", "the reply")
        buttons = page.js("[...document.querySelectorAll('#cm-thread button')].map(b => b.innerText)")
        print("   buttons after replying:", buttons)
        out = subprocess.run([sys.executable, "-m", "equity_desk.community", "waitlist"], env=env,
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
        print("6. waitlist:\n" + out.rstrip())
        out = subprocess.run([sys.executable, "-m", "equity_desk.community", "stats"], env=env,
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
        print("   rows:", out.strip())
        return 0
    finally:
        browser.terminate()
        app.terminate()


if __name__ == "__main__":
    sys.exit(main())
