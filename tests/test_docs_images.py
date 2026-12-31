"""The README's architecture diagram covers every module, and every picture it
shows exists under docs/ and is a real image of the expected kind."""

from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "scripts"))

import capture_redesign  # noqa: E402  (these need no browser driver to import)
import capture_views  # noqa: E402

NODE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s*(?:\[\(|\[|\(\()")
EDGE_SPLIT = re.compile(r"\s*(?:<-->|-->|-\.->|-\. [^.]+ \.->)\s*")


def mermaid_block() -> str:
    start = README.index("## Architecture")
    m = re.search(r"```mermaid\n(.*?)```", README[start:], re.S)
    assert m, "no mermaid block under ## Architecture"
    return m.group(1)


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return struct.unpack(">II", head[16:24])


def test_diagram_names_every_module():
    block = mermaid_block()
    modules = sorted(p.stem for p in (ROOT / "src" / "equity_desk").glob("*.py")
                     if p.stem != "__init__")
    missing = [m for m in modules if not re.search(rf"\[{m}<br/>", block)]
    assert missing == [], f"modules missing from the diagram: {missing}"
    packages = sorted(p.parent.name for p in (ROOT / "src" / "equity_desk").glob("*/__init__.py"))
    assert "views" in packages
    assert [p for p in packages if f"[{p}<br/>" not in block] == []
    for extra in ("dags/equity_desk_dag.py", "dbt/"):
        assert extra in block


def test_diagram_edges_use_defined_nodes_and_subgraphs_close():
    block = mermaid_block()
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    assert lines[0] == "flowchart LR"
    opened = sum(ln.startswith("subgraph ") for ln in lines)
    closed = sum(ln == "end" for ln in lines)
    assert opened == closed == 8
    defined = {m.group(1) for ln in lines if not ln.startswith("subgraph")
               for m in [NODE.match(ln)] if m}
    used = set()
    for ln in lines:
        if "-->" not in ln and ".->" not in ln:
            continue
        for part in EDGE_SPLIT.split(ln):
            used.update(x.strip() for x in part.split("&"))
    undefined = sorted(u for u in used if u not in defined)
    assert undefined == [], f"edges use undefined nodes: {undefined}"
    # Every defined node is connected to something.
    assert sorted(defined - used) == []


def test_edge_parser_on_a_small_example():
    # Hand-checked: three node ids on the left of '&', one dotted labelled edge.
    assert EDGE_SPLIT.split("A & B --> C") == ["A & B", "C"]
    assert EDGE_SPLIT.split("DAG -. runs .-> PIPE") == ["DAG", "PIPE"]
    assert EDGE_SPLIT.split("MEM <--> MDB") == ["MEM", "MDB"]


def test_library_ask_and_learn_in_both_themes_are_committed_and_shown():
    # All six views are measured for overflow; three are captured here.
    assert [v.key for v in capture_views.VIEWS] == [
        "company", "screener", "watchlist", "library", "ask", "learn"]
    assert capture_views.CHECK_WIDTHS == (375, 768, 1280)
    assert capture_views.SHOT_VIEWS == ("library", "ask", "learn")
    assert capture_views.THEMES == ("dark", "light")
    for view in capture_views.VIEWS:
        if view.key not in capture_views.SHOT_VIEWS:
            continue
        for theme in capture_views.THEMES:
            path = capture_views.shot_path(view, theme)
            rel = path.relative_to(ROOT).as_posix()
            assert path.exists(), rel
            w, h = png_size(path)
            assert w == capture_views.WIDTH and 600 <= h <= capture_views.MAX_HEIGHT, (rel, w, h)
            assert rel in README, f"{rel} is not referenced in the README"


def test_the_redesign_is_shown_before_and_after_at_two_widths_in_both_themes():
    # 3 views x 2 sides x 2 widths x 2 themes = 24 pictures, all in the README.
    shown = set(re.findall(r"\((docs/redesign/[^)\s]+\.png)\)", README))
    committed = {p.relative_to(ROOT).as_posix() for p in (ROOT / "docs" / "redesign").glob("*.png")}
    assert shown == committed and len(shown) == 24
    for view in capture_redesign.VIEWS:
        for side in ("before", "after"):
            for theme in ("dark", "light"):
                # The phone pictures have 2 device pixels per CSS pixel.
                for width, pixels in ((1280, 1280), (375, 750)):
                    shot = capture_redesign.path(view, side, width, theme)
                    assert shot.relative_to(ROOT).as_posix() in shown
                    assert png_size(shot)[0] == pixels
    assert f"commit `{capture_redesign.BEFORE_COMMIT[:7]}`" in README


def test_every_image_the_readme_points_to_exists():
    refs = set(re.findall(r"\((docs/[^)\s]+\.(?:png|gif))\)", README))
    assert refs, "no images referenced"
    assert sorted(r for r in refs if not (ROOT / r).exists()) == []
