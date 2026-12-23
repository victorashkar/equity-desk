"""The Graph tab: layout, the vendored library loaded from the app only on
that tab, the tour buttons, the legend and the node panel."""

import re

from equity_desk import graph_view as gv
from equity_desk.app import (create_app, graph_details, graph_legend, graph_tour_panel,
                             graph_tour_step)

from test_app import _find
from test_app_library import _text
from test_graph_view import ASSETS, toy


def test_graph_tab_in_layout_and_library_not_on_page_load(wh):
    app = create_app(wh, llm=None)
    for id_ in ("graph-view", "graph-mode", "graph-theme", "graph-kinds", "graph-grow",
                "graph-tour-next", "graph-tour-prev", "graph-canvas", "graph-details",
                "graph-data", "graph-selected"):
        assert _find(app.layout, id_) is not None, id_
    assert [o["value"] for o in _find(app.layout, "graph-mode").options] == ["3d", "2d"]
    assert _find(app.layout, "graph-kinds").value == list(gv.DEFAULT_KINDS)
    page = app.server.test_client().get("/").get_data(as_text=True)
    assert "graph_view.js" in page
    # The vendored library is served from the app, loaded only on the Graph tab,
    # and nothing comes from a CDN.
    assert "3d-force-graph" not in page
    assert "/assets/vendor/3d-force-graph.min.js" in (ASSETS / "graph_view.js").read_text()
    scripts = re.findall(r'<script[^>]+src="([^"]+)"', page)
    assert scripts and all(not s.startswith(("http://", "https://", "//")) for s in scripts)


def test_tour_buttons_step_and_stop_at_the_ends():
    steps = [{"node": None, "title": "a", "text": "x"}, {"node": "n", "title": "b", "text": "y"}]
    assert graph_tour_step(steps, None, "graph-tour-prev") is None
    assert graph_tour_step(steps, None, "graph-tour-next") == 0
    assert graph_tour_step(steps, 0, "graph-tour-next") == 1
    assert graph_tour_step(steps, 1, "graph-tour-next") == 1
    assert graph_tour_step(steps, 1, "graph-tour-prev") == 0
    assert graph_tour_step(steps, 0, "graph-tour-prev") == 0
    assert graph_tour_step([], 0, "graph-tour-next") is None
    assert _text(graph_tour_panel(steps, 1)).startswith("2 of 2: b")
    assert "Press Tour" in _text(graph_tour_panel(steps, None))


def test_legend_shows_labels_and_counts_and_skips_empty_groups():
    out = gv.export(toy(), {"AAA": 31.0}, kinds=None)
    legend = graph_legend(out, "valuation", light=False)
    rows = _find(legend, "graph-legend-list").children
    assert [" ".join(_text(r).split()) for r in rows] == ["P/E 30 to 40 4", "No stored price 7"]
    swatch = rows[0].children[0]
    assert swatch.style["background"] == gv.PE_BANDS[2][4][1]       # the dark-mode step


def test_node_panel_links_to_the_company_view():
    d = gv.node_details(toy(), "filing:a2")
    panel = graph_details(d)
    links = [c for c in _walk(panel) if getattr(c, "href", None)]
    assert links[0].href == "/?ticker=AAA"
    assert "reported in a2" in _text(panel)
    assert "Click a node" in _text(graph_details(None))


def _walk(c):
    yield c
    kids = getattr(c, "children", None)
    if isinstance(kids, (list, tuple)):
        for k in kids:
            yield from _walk(k)
    elif kids is not None and not isinstance(kids, (str, int, float)):
        yield from _walk(kids)
