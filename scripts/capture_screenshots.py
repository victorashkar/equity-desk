"""Drive the running app in headless Chrome and save screenshots of both themes.

It uses the real buttons: creates a watchlist, adds stocks, ETFs and crypto
pairs, renames, removes and deletes, switches the theme, reloads the page to
check the theme is remembered, and writes PNGs under docs/.

    pip install -e ".[shots]"
    python scripts/capture_screenshots.py            # needs Google Chrome

The app runs on a fresh, empty watchlist file in a temporary folder, so the
user's own watchlists are not touched.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CHROME_CANDIDATES = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "",
]
WATCHLIST = "Core and crypto"
SYMBOLS = ["AAPL", "MSFT", "KO", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"]
# The list the accessibility and layout runs open, so the Watchlist tab's
# Risk card is drawn: stocks, ETFs and crypto together.
RISK_LIST = "Risk check"
RISK_SYMBOLS = ["KO", "JPM", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"]
# True once the Watchlist tab shows the list's table and both risk charts.
WATCHLIST_READY_JS = ("document.getElementById('watchlist-view').checkVisibility()"
                      " && document.getElementById('wl-entries') !== null"
                      " && document.querySelector('#wl-corr .main-svg') !== null"
                      " && document.querySelector('#wl-drawdown .main-svg') !== null"
                      " && document.getElementById('wl-risk-table') !== null"
                      " && !document.querySelector('[data-dash-is-loading=\"true\"]')")


def open_watchlist_tab(page: "Page", attempts: int = 6) -> None:
    """Click the Watchlist tab until the Risk card is drawn. A click made
    while the page's start-up callbacks still run can be undone by them (the
    address sets the tab), so it is repeated."""
    click = ("[...document.querySelectorAll('#main-tab a, #main-tab button')]"
             ".find(e => e.innerText.trim() === 'Watchlist').click(); true")
    for i in range(attempts):
        page.js(click)
        try:
            page.wait(WATCHLIST_READY_JS, "the Watchlist tab and its Risk card", 20)
            return
        except RuntimeError:
            if i == attempts - 1:
                raise


def seed_watchlist(path: Path, name: str = RISK_LIST, symbols=RISK_SYMBOLS) -> None:
    """Write one list into a fresh watchlist file before the app starts."""
    from equity_desk.watchlist import WatchlistStore
    store = WatchlistStore(path)
    store.create(name)
    for s in symbols:
        store.add(name, s)


# True once the Crypto tab shows its figures, its three charts and the gaps.
CRYPTO_READY_JS = ("document.getElementById('crypto-view').checkVisibility()"
                   " && document.getElementById('cx-tiles') !== null"
                   " && ['cx-value', 'cx-supply', 'cx-price'].every("
                   "id => document.querySelector('#' + id + ' .main-svg') !== null)"
                   " && document.getElementById('cx-gaps') !== null"
                   " && !document.querySelector('[data-dash-is-loading=\"true\"]')")


def seed_crypto(folder: Path) -> Path:
    """A copy of the warehouse whose crypto tables hold the made-up answers of
    tests/crypto_sample.py, so the browser checks see the Crypto tab filled.
    CoinGecko's own figures are not in the repository (docs/DATA.md), and a
    check must not depend on whose machine it runs on. No picture is taken of
    the made-up figures."""
    import duckdb

    from equity_desk import config, crypto
    from equity_desk.transform import load_models, render
    sys.path.insert(0, str(ROOT / "tests"))
    import crypto_sample
    db = folder / "equity_desk.duckdb"
    shutil.copyfile(config.DB_PATH, db)
    con = duckdb.connect(str(db))
    crypto.load(con, crypto_sample.write_store(folder / "coingecko", folder / "raw"))
    models = load_models()
    for name in ("crypto_daily", "crypto_supply", "crypto_alignment"):
        con.execute(f"CREATE OR REPLACE TABLE mart.{name} AS {render(models[name], models, {})}")
    con.close()
    return db


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, seconds: float = 60) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not answer")


def start_app(env: dict, log: Path, seconds: float = 180, attempts: int = 3):
    """Start the app on a free port and wait until it is this process that
    answers there. Returns (process, base URL).

    free_port() only says a port was free a moment ago. The app takes some
    seconds to import before it binds, and if another program takes the port
    in that time the app exits with "Address already in use" while the other
    program keeps answering, so the browser would load someone else's pages.
    The app is taken to be up only once its own log says it is running on
    the port (Werkzeug writes that line after the bind) and the port answers.
    A lost port is retried on a new one; any other exit raises with the log.
    """
    for _ in range(attempts):
        port = free_port()
        with open(log, "wb") as out:
            app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(port)],
                                   env=env, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        base = f"http://127.0.0.1:{port}"
        end = time.time() + seconds
        while time.time() < end and app.poll() is None:
            if f"Running on {base}" in log.read_text(encoding="utf-8", errors="replace"):
                wait_http(f"{base}/", max(end - time.time(), 5))
                return app, base
            time.sleep(0.3)
        text = log.read_text(encoding="utf-8", errors="replace")
        if app.poll() is None:
            app.terminate()
            app.wait(10)
            raise RuntimeError(f"the app did not start within {seconds:.0f} s:\n{text[-3000:]}")
        if "Address already in use" not in text:
            raise RuntimeError(f"the app exited with code {app.returncode}:\n{text[-3000:]}")
        print(f"port {port} was taken before the app could bind it; trying another")
    raise RuntimeError(f"the app could not bind a free port in {attempts} tries")


def start_chrome(chrome: str, profile: Path, seconds: float = 60):
    """Start headless Chrome with its DevTools server on a port Chrome picks
    itself. Returns (process, DevTools base URL).

    --remote-debugging-port=0 lets Chrome bind any free port, and Chrome
    writes the port it bound as the first line of DevToolsActivePort in its
    profile folder, so no other program can take the port between choosing
    it and binding it (the same race start_app guards against for the app).
    """
    active = profile / "DevToolsActivePort"
    active.unlink(missing_ok=True)
    browser = subprocess.Popen([chrome, "--headless=new", "--remote-debugging-port=0",
                                f"--user-data-dir={profile}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + seconds
    while time.time() < end and browser.poll() is None:
        lines = active.read_text().splitlines() if active.exists() else []
        if lines and lines[0].strip().isdigit():
            cdp = f"http://127.0.0.1:{lines[0].strip()}"
            wait_http(f"{cdp}/json/version", max(end - time.time(), 5))
            return browser, cdp
        time.sleep(0.2)
    if browser.poll() is None:
        browser.terminate()
        browser.wait(10)
    raise RuntimeError(f"Chrome did not open its DevTools port within {seconds:.0f} s "
                       f"(exit code {browser.returncode})")


def first_page(cdp: str) -> "Page":
    """A DevTools connection to the browser's first tab."""
    target = next(t for t in json.loads(urllib.request.urlopen(f"{cdp}/json").read())
                  if t["type"] == "page")
    return Page(target["webSocketDebuggerUrl"])


class Page:
    """The few DevTools protocol calls this script needs."""

    def __init__(self, ws_url: str):
        # Imported here, not at the top, so the other capture scripts and the
        # tests can read this module's constants without websocket-client
        # (the "shots" extra) installed.
        import websocket  # websocket-client

        self.ws = websocket.create_connection(ws_url, timeout=60, suppress_origin=True)
        self.n = 0

    def call(self, method: str, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def js(self, expr: str):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"{expr}: {r['exceptionDetails']}")
        return r["result"].get("value")

    def wait(self, expr: str, what: str, seconds: float = 20):
        end = time.time() + seconds
        while time.time() < end:
            v = self.js(expr)
            if v:
                return v
            time.sleep(0.2)
        raise RuntimeError(f"timed out waiting for {what}")

    def click(self, selector: str):
        self.js(f"document.querySelector({json.dumps(selector)}).click()")

    def type_into(self, selector: str, text: str):
        self.js(f"document.querySelector({json.dumps(selector)}).focus()")
        self.call("Input.insertText", text=text)

    def key(self, key: str, code: int):
        for kind in ("rawKeyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                      windowsVirtualKeyCode=code)

    def message(self) -> str:
        return self.js("document.getElementById('wl-message').innerText") or ""

    def press(self, button: str, expect: str):
        self.click(f"#{button}")
        self.wait(f"document.getElementById('wl-message').innerText === {json.dumps(expect)}",
                  f"message {expect!r}")
        time.sleep(0.6)    # let the table redraw

    def pick_symbol(self, symbol: str):
        # Open the dropdown and click the option labelled "SYMBOL (class)".
        self.click("#wl-symbol")
        pick = (f"[...document.querySelectorAll('[role=option]')]"
                f".find(o => o.innerText.trim().startsWith({json.dumps(symbol + ' (')}))")
        self.wait(f"{pick} !== undefined", f"option {symbol}")
        self.js(f"{pick}.click()")
        self.wait(f"document.getElementById('wl-symbol-value').innerText.startsWith("
                  f"{json.dumps(symbol)})", f"{symbol} chosen")
        if self.js("document.getElementById('wl-symbol').getAttribute('aria-expanded')") == "true":
            self.key("Escape", 27)

    def shot(self, path: Path, width: int = 1440):
        height = int(self.js("document.documentElement.scrollHeight"))
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)
        data = self.call("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"]
        import base64
        path.write_bytes(base64.b64decode(data))
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=900,
                  deviceScaleFactor=1, mobile=False)
        print(f"wrote {path.relative_to(ROOT)} ({width}x{height})")


def tab(page: Page, label: str):
    page.js(f"[...document.querySelectorAll('#main-tab a, #main-tab button')]"
            f".find(e => e.innerText.trim() === {json.dumps(label)}).click()")
    time.sleep(1.0)


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    if chrome is None:
        print("Google Chrome not found; set CHROME to its path", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-shots-"))
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_RULE_LOG": str(tmp / "rule_tests.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{app_port}/"
        wait_http(url)
        wait_http(f"http://127.0.0.1:{cdp_port}/json/version")
        target = next(t for t in json.loads(urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json").read()) if t["type"] == "page")
        page = Page(target["webSocketDebuggerUrl"])
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                  deviceScaleFactor=1, mobile=False)
        page.call("Page.navigate", url=url)
        page.wait("document.getElementById('scr-table') !== null", "the app")
        assert page.js("document.documentElement.dataset.bsTheme") == "dark"

        tab(page, "Watchlist")
        page.wait("document.getElementById('wl-table').innerText.includes('No watchlist yet')",
                  "empty watchlist hint")
        # Add, rename, remove and delete on a scratch list.
        page.type_into("#wl-name", "Scratch")
        page.press("wl-create", "Created Scratch.")
        page.pick_symbol("KO")
        page.press("wl-add", "Added KO to Scratch.")
        page.js("document.getElementById('wl-name').select()")
        page.type_into("#wl-name", "Staples")
        page.press("wl-rename", "Renamed Scratch to Staples.")
        page.click("[id*='wl-remove']")
        page.wait("document.getElementById('wl-message').innerText === 'Removed KO from Staples.'",
                  "remove")
        time.sleep(0.6)
        assert "Staples is empty" in page.js("document.getElementById('wl-table').innerText")
        page.press("wl-delete", "Deleted Staples.")
        # The list in the screenshots.
        page.js("document.getElementById('wl-name').select()")
        page.type_into("#wl-name", WATCHLIST)
        page.press("wl-create", f"Created {WATCHLIST}.")
        for s in SYMBOLS:
            page.pick_symbol(s)
            page.press("wl-add", f"Added {s} to {WATCHLIST}.")
        page.press("wl-add", f"ETHUSDT is already in {WATCHLIST}.")
        rows = page.js("[...document.querySelectorAll('#wl-entries tbody tr')]"
                       ".map(r => [...r.cells].slice(0, 6).map(c => c.innerText.replace(/\\n/g, ' ')))")
        for r in rows:
            print("  " + " | ".join(r))
        page.shot(DOCS / "watchlist-dark.png")

        page.click("#theme-light")
        page.wait("document.documentElement.dataset.bsTheme === 'light'", "light theme")
        time.sleep(1.0)
        page.shot(DOCS / "watchlist-light.png")

        # Reload: the theme comes back from localStorage.
        page.call("Page.reload")
        time.sleep(1.0)
        page.wait("document.getElementById('scr-table') !== null", "the app after reload")
        page.wait("document.documentElement.dataset.bsTheme === 'light'", "remembered theme")
        print("theme after reload:", page.js("document.documentElement.dataset.bsTheme"))
        tab(page, "Company")
        page.wait("document.querySelector('#chart .main-svg') !== null", "chart")
        time.sleep(1.5)
        page.shot(DOCS / "company-view-light.png")
        page.click("#theme-light")
        page.wait("document.documentElement.dataset.bsTheme === 'dark'", "dark theme")
        time.sleep(1.5)
        page.shot(DOCS / "company-view-dark.png")
        return 0
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
