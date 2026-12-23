"""Record the Graph tab's 'grow' playback as docs/graph-grow.gif.

Starts the app on an empty research memory in a temporary folder, opens the
Graph tab in headless Chrome, checks that the vendored library drew the graph,
presses Grow and captures the canvas while the nodes are added in the order
they entered the memory, then steps through the guided tour once and saves
stills of the finished graph in 3D and 2D. The frames are joined into a GIF with ffmpeg.

    pip install -e ".[shots]"
    python scripts/capture_graph_gif.py      # needs Google Chrome and ffmpeg
"""

from __future__ import annotations

import base64
import json
import os
import shutil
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
GIF = DOCS / "graph-grow.gif"
STILL = DOCS / "graph-3d.png"
STILL_2D = DOCS / "graph-2d.png"
FPS = 8


def canvas_clip(page: Page) -> dict:
    r = page.js("(() => { const b = document.getElementById('graph-canvas').getBoundingClientRect();"
                " return {x: b.x, y: b.y + window.scrollY, width: b.width, height: b.height}; })()")
    r["scale"] = 1
    return r


def shoot(page: Page, clip: dict, path: Path) -> None:
    data = page.call("Page.captureScreenshot", format="png", clip=clip)["data"]
    path.write_bytes(base64.b64decode(data))


def main() -> int:
    chrome = next((c for c in CHROME_CANDIDATES if c and Path(c).exists()), None)
    ffmpeg = shutil.which("ffmpeg")
    if chrome is None or ffmpeg is None:
        print("needs Google Chrome (set CHROME) and ffmpeg", file=sys.stderr)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="equity-desk-graph-"))
    frames = tmp / "frames"
    frames.mkdir()
    app_port, cdp_port = free_port(), free_port()
    env = {**os.environ, "EQUITY_DESK_WATCHLISTS": str(tmp / "watchlists.sqlite"),
           "EQUITY_DESK_MEMORY": str(tmp / "memory.sqlite")}
    app = subprocess.Popen([sys.executable, "-m", "equity_desk.app", "--port", str(app_port)],
                           env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = subprocess.Popen([chrome, "--headless=new", f"--remote-debugging-port={cdp_port}",
                                f"--user-data-dir={tmp / 'chrome'}", "--no-first-run",
                                "--hide-scrollbars", "--use-angle=swiftshader",
                                "--enable-unsafe-swiftshader", "about:blank"],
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
        # The library must come from the app itself, never from a CDN.
        assert page.js("[...document.scripts].every(s => !s.src || s.src.startsWith("
                       f"{json.dumps(url[:-1])}))"), "a script is loaded from outside the app"
        tab(page, "Graph")
        page.wait("window.ForceGraph3D !== undefined", "the vendored library", 60)
        page.wait("document.querySelector('#graph-canvas canvas') !== null", "the canvas", 60)
        page.wait("document.getElementById('graph-legend-list') !== null", "the legend", 60)
        src = page.js("[...document.scripts].map(s => s.src).find(s => s.includes('force-graph'))")
        print("library loaded from", src)
        print("clock:", page.js("document.getElementById('graph-clock').innerText"))
        time.sleep(6)                     # let the layout settle once
        page.js("document.getElementById('graph-canvas').scrollIntoView()")
        clip = canvas_clip(page)
        page.js("window.equityGraph.fit(0)")
        time.sleep(1)

        # Grow: 120 steps, slow enough to capture each one.
        page.js("window.equityGraph.grow(120, 250)")
        n, end = 0, time.time() + 120
        while time.time() < end:
            shoot(page, clip, frames / f"f{n:04d}.png")
            n += 1
            if page.js("window.equityGraph.state().timer === null"):
                break
            time.sleep(0.05)
        time.sleep(3)
        for _ in range(FPS * 2):          # hold the finished graph for two seconds
            shoot(page, clip, frames / f"f{n:04d}.png")
            n += 1
        print("grow finished:", page.js("document.getElementById('graph-clock').innerText"),
              f"({n} frames)")

        # The guided tour, read back from the page.
        steps = page.js("document.getElementById('graph-tour').innerText")
        print("tour:", steps)
        for _ in range(5):
            page.click("#graph-tour-next")
            time.sleep(1.6)
            print("  ", page.js("document.getElementById('graph-tour').innerText").replace("\n", " | "))
        page.js("window.equityGraph.focus(null)")
        time.sleep(1.5)
        shoot(page, clip, STILL)
        print(f"wrote {STILL.relative_to(ROOT)}")
        # The same graph in 2D, coloured by industry.
        page.js("[...document.querySelectorAll('#graph-mode input')].find(i => i.value === '2d').click()")
        page.wait("window.equityGraph.state().mode === '2d'", "2D mode")
        time.sleep(8)
        page.js("window.equityGraph.fit(0)")
        time.sleep(1)
        shoot(page, clip, STILL_2D)
        print(f"wrote {STILL_2D.relative_to(ROOT)}")

        # Click-through: the node handler the canvas calls on a click, then the
        # link from the node panel to the Company view.
        page.js("(() => { const g = window.equityGraph.state().graph;"
                " g.onNodeClick()(g.graphData().nodes.find(n => n.id === 'company:VZ')); })()")
        page.wait("(document.getElementById('graph-node') || {}).innerText?.includes('VERIZON')",
                  "the node panel")
        panel = page.js("document.getElementById('graph-node').innerText").splitlines()
        print("node panel:", " | ".join(panel[:6]))
        page.js("[...document.querySelectorAll('#graph-node a')]"
                ".find(a => a.innerText === 'Open in the Company view').click()")
        page.wait("document.getElementById('company-view').style.display !== 'none'", "Company view")
        page.wait("document.getElementById('company-meta').innerText.includes('VERIZON')",
                  "VZ in the Company view")
        print("company view:", page.js("document.getElementById('company-meta').innerText")[:80])

        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
                        "-i", str(frames / "f%04d.png"), "-vf",
                        "scale=640:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];"
                        "[b][p]paletteuse=dither=bayer:bayer_scale=4",
                        "-loop", "0", str(GIF)], check=True)
        print(f"wrote {GIF.relative_to(ROOT)} ({GIF.stat().st_size / 1e6:.1f} MB, {n} frames "
              f"at {FPS} fps)")
        return 0
    finally:
        browser.terminate()
        app.terminate()
        browser.wait(10)
        app.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
