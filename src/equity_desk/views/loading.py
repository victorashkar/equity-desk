"""Loading states: a skeleton of the final size in every part a callback fills.

Dash draws the page's frame first and fills it as its callbacks answer. Until
then a part looked the same as a part with nothing in it. `with_skeletons` puts
each part named in REGIONS inside a box that

- says aria-busy="true" until its content is there (assets/loading.js removes
  it), so a screen reader waits for the content as well;
- holds the height the content will take, so nothing below it moves;
- shows a skeleton of the content's kind: text lines, table rows, a chart's
  frame or the company band's tiles. It is hidden from screen readers.

A later refresh keeps the box's height: a part marked `cover` (its content is
about another company, search or list then) shows its skeleton again when the
answer takes over 150 ms; any other part keeps its content, dimmed, under a
thin moving line. A part still empty when no callback is left running says that
it did not load. Nothing moves under prefers-reduced-motion (style.css).

The heights are measured, not guessed: Coca-Cola (JPMorgan for the residual
income card) at 1280 and 375 px. Another company's tables can be some rows
longer or shorter; scripts/states_check.py measures the layout shift that is
left and results/states.json records it.
"""

from __future__ import annotations

from dataclasses import dataclass

from dash import html


@dataclass(frozen=True)
class Region:
    kind: str            # "text", "table", "chart" or "band"
    wide: int            # height in px from 768 px up
    narrow: int          # height in px on a phone
    cover: bool = False  # a refresh hides the old content behind the skeleton
    watch: str = ""      # the output whose loading flag stands for this part's


REGIONS = {
    "projection-result": Region("table", 2242, 4060),
    "projection-chart": Region("chart", 320, 320),
    "history-chart": Region("chart", 340, 340),
    "history-summary": Region("text", 84, 168),
    "scr-scatter": Region("chart", 440, 440),
    "scr-not-plotted": Region("text", 147, 378),
    "dcf-attribution": Region("chart", 138, 138),
    "dcf-attribution-note": Region("text", 21, 63),
    "ri-attribution": Region("chart", 138, 138),
    "ri-attribution-note": Region("text", 21, 84),
    "dcf-sim-box": Region("table", 771, 955),
    "dcf-sim-hist": Region("chart", 462, 462),
    "dcf-sim-contrib": Region("chart", 280, 280),
    "dcf-sim-note": Region("text", 42, 147),
    "dupont-chart": Region("chart", 740, 740),
    "dupont-attribution": Region("text", 84, 126),
    "dupont-equity": Region("text", 21, 42),
    "dupont-table": Region("table", 273, 328),
    "quality-headline": Region("text", 63, 126),
    "quality-tables": Region("table", 2249, 2657),
    "wc-chart": Region("chart", 300, 300),
    "wc-summary": Region("text", 63, 105),
    "ca-chart": Region("chart", 340, 340),
    "ca-totals": Region("chart", 260, 260),
    "ca-yield": Region("chart", 280, 280),
    "ca-summary": Region("text", 63, 105),
    "ca-totals-text": Region("text", 63, 105),
    "dcf-beta-box": Region("table", 660, 828),
    "dcf-beta": Region("chart", 360, 360),
    "rates-box": Region("table", 323, 826),
    "rates-curve": Region("chart", 380, 380),
    "rates-history": Region("chart", 460, 460),
    "credit-box": Region("table", 981, 1317),
    "credit-chart": Region("chart", 340, 340),
    "ep-chart": Region("chart", 320, 320),
    "ep-box": Region("table", 550, 676),
    "ep-growth-box": Region("table", 380, 569),
    "income-flow": Region("chart", 440, 440),
    "income-flow-note": Region("text", 42, 126),
    "income-flow-title": Region("text", 25, 46),
    "seg-chart": Region("chart", 360, 360),
    "segment-summary": Region("text", 42, 168),
    "segment-table": Region("table", 235, 643),
    "seg-fx": Region("chart", 320, 320),
    "segment-fx-summary": Region("text", 42, 126),
    "segment-fx-table": Region("table", 270, 480),
    "seg-margin": Region("chart", 360, 360),
    "seg-mix": Region("chart", 300, 300),
    "segment-profit-summary": Region("text", 63, 189),
    "segment-profit-table": Region("table", 475, 751),
    "dcf-exit-box": Region("table", 470, 1047),
    "dcf-exit-grid": Region("chart", 320, 320),
    "rb-live": Region("text", 63, 105),
    "rb-box": Region("table", 285, 345),
    "rb-equity": Region("chart", 380, 380),
    "rb-drawdown": Region("chart", 260, 260),
    "rb-ledger": Region("table", 456, 498),
    "rb-verdict": Region("text", 42, 126),
    "rb-chance-box": Region("table", 271, 409),
    "rb-chance": Region("chart", 320, 320),
    "rb-seal": Region("text", 42, 105),
    "compare-table": Region("table", 1473, 1473, cover=True),
    "compare-cards": Region("table", 7023, 7023, cover=True),
    "compare-index-note": Region("text", 42, 105),
    "compare-legend": Region("text", 21, 63),
    "compare-multiples-note": Region("text", 21, 63),
    "compare-dcf": Region("table", 305, 1128, cover=True),
    "cmp-index": Region("chart", 320, 320),
    "cmp-gross_margin": Region("chart", 230, 230),
    "cmp-operating_margin": Region("chart", 230, 230),
    "cmp-net_margin": Region("chart", 230, 230),
    "cmp-roe": Region("chart", 230, 230),
    "cmp-roic": Region("chart", 230, 230),
    "wl-table": Region("table", 334, 334, cover=True),
    "wl-risk-box": Region("table", 321, 489),
    "wl-corr": Region("chart", 456, 456),
    "wl-drawdown": Region("chart", 420, 420),
    "wl-drawdown-note": Region("text", 84, 105),
    "wl-risk-pairs-box": Region("table", 464, 640),
    "lib-filings": Region("table", 448, 448),
    "lib-results": Region("table", 131, 152, cover=True),
    "ask-result": Region("table", 131, 152, cover=True),
    "scr-table": Region("table", 868, 868, watch="scr-count"),
    "rev-table": Region("table", 825, 825, watch="rev-count"),
    "rev-summary": Region("text", 59, 137),
    "company-head": Region("band", 180, 434, cover=True),
    "snapshot": Region("table", 444, 436, cover=True),
    "filings": Region("text", 210, 210, cover=True),
    "peers": Region("table", 306, 317, cover=True),
    "ratios": Region("table", 942, 942, cover=True),
    "dcf-result": Region("table", 1796, 2588),
    "dcf-live": Region("text", 21, 63),
    "ri-result": Region("table", 1075, 1324),
    "ri-live": Region("text", 42, 63),
    "dcf-football": Region("chart", 418, 418),
    "dcf-football-detail": Region("table", 378, 692),
    "dcf-scenarios-box": Region("table", 227, 269),
    "dcf-tornado": Region("chart", 464, 464),
    "dcf-tornado-note": Region("text", 84, 189),
    "dcf-surface": Region("chart", 520, 520),
    "dcf-surface-note": Region("text", 42, 168),
    "statement": Region("table", 418, 652, cover=True),
    "trend-revenue": Region("chart", 240, 240),
    "trend-operating_income": Region("chart", 240, 240),
    "trend-free_cash_flow": Region("chart", 240, 240),
    "trend-margins": Region("chart", 380, 380),
    "trends-note": Region("text", 21, 42),
    "bridge": Region("chart", 634, 634),
    "bridge-check": Region("text", 42, 84),
    "qtrend-revenue": Region("chart", 240, 240),
    "qtrend-operating_income": Region("chart", 240, 240),
    "qtrend-free_cash_flow": Region("chart", 240, 240),
    "qtrend-margins": Region("chart", 380, 380),
    "qtrend-growth": Region("chart", 300, 300),
    "trends-q-note": Region("text", 21, 42),
    "chart": Region("chart", 740, 740),
    "learn-content": Region("table", 3065, 4015, cover=True),
}
KPI_TILES = 6


def skeleton(kind: str) -> html.Div:
    """The placeholder's shapes; style.css draws and moves them."""
    shapes = ([html.Div(className="ed-skel-title"),
               html.Div([html.Div(className="ed-skel-tile") for _ in range(KPI_TILES)],
                        className="ed-kpis")] if kind == "band" else None)
    return html.Div(shapes, className=f"ed-skel ed-skel-{kind}", **{"aria-hidden": "true"})


def loading_box(part, region: Region) -> html.Div:
    """`part` in its box: busy, at its final height, under its skeleton. The
    box takes over the part's outer margins, so they hold while it is empty."""
    names = (getattr(part, "className", None) or "").split()
    outer = [n for n in names if n.startswith(("mt-", "mb-"))]
    if outer:
        part.className = " ".join(n for n in names if n not in outer)
    return html.Div([part, skeleton(region.kind)],
                    className=" ".join(["ed-load", *(["ed-load-cover"] if region.cover else []), *outer]),
                    style={"--load-wide": f"{region.wide}px",
                           "--load-narrow": f"{region.narrow}px"},
                    **{"aria-busy": "true", "data-load": "pending",
                       "data-watch": region.watch or part.id})


def with_skeletons(root):
    """Box every part of the layout named in REGIONS, in place."""
    stack = [root]
    while stack:
        parent = stack.pop()
        kids = getattr(parent, "children", None)
        many = isinstance(kids, (list, tuple))
        out = []
        for kid in (kids if many else [kids]):
            cid = getattr(kid, "id", None)
            if hasattr(kid, "children"):
                stack.append(kid)
            out.append(loading_box(kid, REGIONS[cid])
                       if isinstance(cid, str) and cid in REGIONS else kid)
        if hasattr(parent, "children"):
            parent.children = out if many else out[0]
    return root
