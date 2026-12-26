"""The Screener's scatter: the same companies and numbers as the table for the
same filters, a missing value counted under the chart and never drawn at
zero, division medians worked by hand, and the data table equal to the
traces."""

from __future__ import annotations

import json

import pytest

from equity_desk import scatter as sc
from equity_desk import screener as scr
from equity_desk.queries import fmt
from equity_desk.views import chart_data as cd
from equity_desk.views import theme
from equity_desk.views.compare import motion_ms
from equity_desk.views.scatter import (GRAPH_ID, axis_title, clicked_ticker, scatter_figure,
                                       scatter_panel)
from equity_desk.views.screener import screener_result
from equity_desk.warehouse import build

from conftest import FIXED_TODAY
from test_chart_data import Tables, check
from test_missing_data import drop_tag

N = len(scr.METRICS)
KEYS = [m.key for m in scr.METRICS]


def bounds(**ranges):
    """mins and maxs as typed in the app, e.g. operating_margin=(10, None)."""
    mins, maxs = [None] * N, [None] * N
    for key, (lo, hi) in ranges.items():
        mins[KEYS.index(key)], maxs[KEYS.index(key)] = lo, hi
    return mins, maxs


def table_tickers(display_rows):
    return {d["ticker"].split("]")[0][1:] for d in display_rows}


# ------------------------------------------------------------------ the screener's rows

@pytest.mark.parametrize("period", ["fy", "ttm"])
@pytest.mark.parametrize("x,y,ranges", [
    ("ev_ebit", "roic", {}),
    ("pe", "operating_margin", {"operating_margin": (10, None)}),
    ("fcf_yield", "revenue_growth", {"debt_to_equity": (None, 2), "pe": (5, 60)}),
])
def test_every_plotted_point_equals_the_screener_row(wh, period, x, y, ranges):
    mins, maxs = bounds(**ranges)
    shown, _ = screener_result(wh, mins, maxs, [], None, period)
    _, _, plot = scatter_panel(wh, x, y, [], True, False, mins, maxs, [], period)
    # Plotted and not plotted together are exactly the table's companies.
    plotted = {p.ticker for p in plot.points}
    missing = {t for t, _ in plot.not_plotted}
    assert plotted.isdisjoint(missing)
    assert plotted | missing == table_tickers(shown)
    # Each point is the table cell of the same company, unformatted and as shown.
    rows = {r["ticker"]: r for r in scr.screen(wh, [scr.Filter(k, *(
        scr.parse_bound(v, scr.BY_KEY[k].kind) for v in rng)) for k, rng in ranges.items()],
        period=period)}
    cells = {d["ticker"].split("]")[0][1:]: d for d in shown}
    assert plot.points
    for p in plot.points:
        assert (p.x, p.y) == (rows[p.ticker][x], rows[p.ticker][y])
        assert fmt(p.x, scr.BY_KEY[x].kind) == cells[p.ticker][x]
        assert fmt(p.y, scr.BY_KEY[y].kind) == cells[p.ticker][y]
    for t, reason in plot.not_plotted:
        assert "not available" in reason
        assert rows[t][x] is None or rows[t][y] is None


def test_the_figure_draws_the_points_in_percent_and_times(wh):
    fig, _, plot = scatter_panel(wh, "ev_ebit", "roic", [], True, False, *bounds(), [])
    fig = json.loads(fig.to_json())
    drawn = {c[0]: (x, y) for t in fig["data"] if t["mode"] == "markers"
             for x, y, c in zip(t["x"], t["y"], t["customdata"])}
    assert len(drawn) == len(plot.points)
    for p in plot.points:
        assert drawn[p.ticker] == (p.x, pytest.approx(p.y * 100, rel=1e-12))
    assert fig["layout"]["xaxis"]["title"]["text"] == "EV/EBIT (x)" == axis_title("ev_ebit")
    assert fig["layout"]["yaxis"]["title"]["text"] == "ROIC (%)"


def test_hover_carries_both_values_and_formulas(wh):
    _, _, plot = scatter_panel(wh, "ev_ebit", "gross_margin", [], True, False, *bounds(), [])
    aapl = next(p for p in plot.points if p.ticker == "AAPL")
    assert aapl.x_formula == sc.VALUATION_FORMULAS["fy"]["ev_ebit"]
    assert aapl.y_formula == "(GrossProfit) / Revenue"
    fig = scatter_figure(plot)
    trace = next(t for t in fig.data if "AAPL" in [c[0] for c in t.customdata])
    c = next(c for c in trace.customdata if c[0] == "AAPL")
    assert c[2] == fmt(aapl.x, "x") and c[3] == fmt(aapl.y, "pct")
    assert c[4] == aapl.x_formula and c[5] == aapl.y_formula
    assert "%{customdata[4]}" in trace.hovertemplate and "%{customdata[5]}" in trace.hovertemplate
    # A company with no gross profit tag says so in its formula.
    derived = [p for p in plot.points if "not tagged" in p.y_formula]
    assert derived


# ------------------------------------------------------------------ a removed tag

def test_removed_tag_drops_the_company_and_counts_it(wh, extract_copy):
    _, before_text, before = scatter_panel(wh, "ev_ebit", "roic", [], True, False, *bounds(), [])
    assert "AAPL" in {p.ticker for p in before.points}
    drop_tag(extract_copy, "AAPL", "OperatingIncomeLoss")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    _, text, after = scatter_panel(con, "ev_ebit", "roic", [], True, False, *bounds(), [])
    assert "AAPL" not in {p.ticker for p in after.points}
    assert ("AAPL", "EV/EBIT and ROIC not available") in after.not_plotted
    assert len(after.not_plotted) == len(before.not_plotted) + 1
    assert len(after.points) == len(before.points) - 1
    # Nothing at zero: no plotted value is zero, and AAPL's table row still
    # lists it as 'not available'.
    assert all(p.x != 0 and p.y != 0 for p in after.points)
    assert f"{len(after.not_plotted)} not plotted:" in text
    assert f"{len(before.not_plotted)} not plotted:" in before_text


# ------------------------------------------------------------------ medians by hand

def row(ticker, sic, ev_ebit, roic):
    return {"ticker": ticker, "name": ticker, "sic": sic, "ev_ebit": ev_ebit, "roic": roic}


FIXTURE = [
    row("D1", "3571", 10.0, 0.10),
    row("D2", "2834", 40.0, 0.30),
    row("D3", "3674", 20.0, 0.20),
    row("D4", "3711", 30.0, -0.05),
    row("D5", "2080", None, 0.50),          # no EV/EBIT: not plotted
    row("I1", "7372", 15.0, 0.05),
    row("I2", "7370", 25.0, 0.15),
    row("H1", "6022", 12.0, 0.08),          # alone in finance: no median
    row("E1", "4911", -8.0, 0.04),          # negative EV/EBIT: off a log axis
]


def test_division_medians_equal_a_hand_computed_median():
    plot = sc.plot_data(FIXTURE, "ev_ebit", "roic")
    g = {x.division: x for x in plot.groups}
    assert sorted(g) == ["D", "E", "H", "I"]
    # Manufacturing (D, SIC 2000-3999): EV/EBIT 10, 20, 30, 40 -> (20 + 30) / 2 = 25;
    # ROIC -5%, 10%, 20%, 30% -> (10% + 20%) / 2 = 15%. D5 has no EV/EBIT.
    assert [p.ticker for p in g["D"].points] == ["D1", "D2", "D3", "D4"]
    assert g["D"].x_median == 25.0 and g["D"].y_median == pytest.approx(0.15, abs=1e-15)
    # Services (I): EV/EBIT 15, 25 -> 20; ROIC 5%, 15% -> 10%.
    assert g["I"].x_median == 20.0 and g["I"].y_median == pytest.approx(0.10, abs=1e-15)
    # One finance company: no median.
    assert g["H"].x_median is None and g["H"].y_median is None
    assert plot.not_plotted == [("D5", "EV/EBIT not available")]


def test_median_lines_in_the_figure_sit_at_the_hand_computed_values():
    fig = json.loads(scatter_figure(sc.plot_data(FIXTURE, "ev_ebit", "roic")).to_json())
    lines = {t["name"]: t for t in fig["data"] if t["mode"] == "lines"}
    assert sorted(lines) == ["Manufacturing median EV/EBIT", "Manufacturing median ROIC",
                             "Services median EV/EBIT", "Services median ROIC"]
    # Horizontal: the ROIC median (15%) across the division's EV/EBIT range 10 to 40.
    h = lines["Manufacturing median ROIC"]
    assert h["x"] == [10.0, 40.0] and h["y"] == [pytest.approx(15.0)] * 2
    # Vertical: the EV/EBIT median (25x) across its ROIC range -5% to 30%.
    v = lines["Manufacturing median EV/EBIT"]
    assert v["x"] == [25.0, 25.0] and v["y"] == [pytest.approx(-5.0), pytest.approx(30.0)]
    assert lines["Services median EV/EBIT"]["x"] == [20.0, 20.0]
    # Each median line hides with its division's legend entry.
    points = {t["legendgroup"]: t for t in fig["data"] if t["mode"] == "markers"}
    assert h["legendgroup"] == "D" and h["line"]["color"] == points["D"]["marker"]["color"]
    assert all(t.get("showlegend") is False for t in lines.values())


def test_log_axis_drops_values_it_cannot_draw_and_says_why():
    plot = sc.plot_data(FIXTURE, "ev_ebit", "roic", log=True)
    assert plot.log_x and not plot.log_y            # ROIC is a percent, not a multiple
    assert ("E1", "EV/EBIT zero or negative (log axis)") in plot.not_plotted
    assert sc.not_plotted_text(plot) == (
        "7 companies plotted. 2 not plotted: EV/EBIT not available (1), EV/EBIT zero or "
        "negative (log axis) (1). Not plotted: D5, E1.")
    fig = scatter_figure(plot)
    assert fig.layout.xaxis.type == "log" and fig.layout.yaxis.type == "linear"
    # On a linear axis the negative multiple is plotted where it is.
    assert "E1" in {p.ticker for p in sc.plot_data(FIXTURE, "ev_ebit", "roic").points}


# ------------------------------------------------------------------ data table, colours, motion

def test_the_data_table_equals_the_traces():
    fig = json.loads(scatter_figure(sc.plot_data(FIXTURE, "ev_ebit", "roic")).to_json())
    spec = cd.CHARTS[GRAPH_ID]
    # 8 points (D1 to D4, I1, I2, H1, E1) and 4 median lines of 2 ends each:
    # 16 rows of an x and a y, 32 numbers.
    assert check(fig, spec) == 32
    (t,) = Tables("".join(cd.figure_tables(fig, spec))).tables
    assert t["heads"][:4] == ["Series", "Ticker", "EV/EBIT (x)", "ROIC (%)"]
    d1 = next(r for r in t["rows"] if r[1][0] == "D1")
    assert d1[0][0] == "D Manufacturing (4)"
    median = [r for r in t["rows"] if r[0][0] == "Manufacturing median ROIC"]
    assert [r[1][0] for r in median] == ["Manufacturing median ROIC"] * 2
    assert all(r[1][0] for r in t["rows"])
    s1 = next(r for r in t["rows"] if r[1][0] == "I1")
    assert s1[0][0] == "I Services (2)" and s1[4][0] == "I1"
    assert [c[0] for c in d1[2:4]] == ["10.00", "10.00"]


def test_colours_are_the_division_tokens_in_both_themes():
    plot = sc.plot_data(FIXTURE, "ev_ebit", "roic")
    for name in ("dark", "light"):
        fig = scatter_figure(plot, dark=name == "dark")
        t = theme.theme_tokens(name)
        for tr in fig.data:
            if tr.mode == "markers":
                assert tr.marker.color == t[f"division-{tr.legendgroup.lower()}"]
        assert fig.layout.template.layout.paper_bgcolor == t["raised"]


def test_transition_respects_reduced_motion():
    plot = sc.plot_data(FIXTURE, "ev_ebit", "roic")
    assert scatter_figure(plot, reduced=False).layout.transition.duration == motion_ms() == 200
    assert scatter_figure(plot, reduced=True).layout.transition.duration == 0


def test_click_opens_the_company_not_a_median_line():
    assert clicked_ticker({"points": [{"customdata": ["KO", "COCA-COLA CO"]}]}) == "KO"
    assert clicked_ticker({"points": [{"customdata": ["", "median of 4"]}]}) is None
    assert clicked_ticker(None) is None and clicked_ticker({"points": []}) is None


def test_nothing_to_plot_says_so():
    fig = scatter_figure(sc.plot_data([row("X", "3571", None, None)], "ev_ebit", "roic"))
    assert "No company that passes the filters has both EV/EBIT and ROIC" in \
        fig.layout.annotations[0].text


def test_the_app_wires_the_scatter_to_the_filters_and_the_company_view(wh):
    from equity_desk.app import create_app
    app = create_app(wh, llm=None)
    key = next(k for k in app.callback_map if f"{GRAPH_ID}.figure" in k)
    inputs = [i["id"] for i in app.callback_map[key]["inputs"]]
    for i in ("scr-x", "scr-y", "scr-log", "theme-light", "reduced-motion", "scr-period",
              "scr-exclude-missing", "scr-pct-ratio"):
        assert i in inputs, i
    for kind in ("scr-min", "scr-max"):
        assert json.dumps({"metric": ["ALL"], "type": kind}, separators=(",", ":")) in inputs
    click = [k for k in app.callback_map
             if any(i["id"] == GRAPH_ID and i["property"] == "clickData"
                    for i in app.callback_map[k]["inputs"])]
    assert len(click) == 1 and "url.search" in click[0] and "main-tab.active_tab" in click[0]


def test_axis_cut_by_hand():
    # 1, 2, 3, 4, 100: quartiles (inclusive, linear) 2 and 4, IQR 2; fences
    # 2 - 8 x 2 = -14 and 4 + 8 x 2 = 20. 100 lies past the upper one, so the
    # axis stops at the last value inside, 4.
    assert sc.fences([1.0, 2.0, 3.0, 4.0, 100.0]) == (-14.0, 20.0)
    assert sc.axis_range([1.0, 2.0, 3.0, 4.0, 100.0]) == (1.0, 4.0)
    assert sc.axis_range([1.0, 2.0, 3.0, 4.0, 20.0]) is None      # on the fence: kept
    assert sc.axis_range([1.0, 2.0, 100.0]) is None                # too few to cut
    rows = [row(f"D{i}", "3571", x, 0.1 * i) for i, x in enumerate([1.0, 2.0, 3.0, 4.0, 100.0])]
    plot = sc.plot_data(rows, "ev_ebit", "roic")
    assert [(p.ticker, key) for p, key in plot.beyond()] == [("D4", "ev_ebit")]
    assert "D4 EV/EBIT 100.00x" in sc.beyond_text(plot)
    fig = scatter_figure(plot)
    # The cut axis with 6% padding: 1 - 0.18 to 4 + 0.18; the point stays in the trace.
    assert list(fig.layout.xaxis.range) == [pytest.approx(0.82), pytest.approx(4.18)]
    assert 100.0 in fig.data[0].x
    # A log axis is not cut.
    assert sc.plot_data(rows, "ev_ebit", "roic", log=True).beyond() == []


def test_mckesson_is_named_beyond_the_axis_not_dropped(wh):
    # McKesson's FY ROIC (1,348%, from near-zero invested capital) is past the
    # cut on the default axes; it is still a plotted point.
    _, text, plot = scatter_panel(wh, None, None, [], True, False, *bounds(), [])
    assert "MCK" in {p.ticker for p in plot.points}
    assert ("MCK", "roic") in [(p.ticker, k) for p, k in plot.beyond()]
    assert "MCK ROIC 1347.8%" in text
    # Apple's 84% stays on the chart.
    assert "AAPL" not in [p.ticker for p, _ in plot.beyond()]


def test_the_worked_example_in_how_it_works(wh):
    # docs/HOW_IT_WORKS.md, section 7: latest fiscal year, no filter.
    _, text, plot = scatter_panel(wh, None, None, [], True, False, *bounds(), [])
    assert len(plot.points) == 58
    assert "42 not plotted: EV/EBIT and ROIC not available (41), ROIC not available (1)" in text
    g = {x.division: x for x in plot.groups}
    fin = sorted(g["H"].points, key=lambda p: p.x)
    assert [(p.ticker, round(p.x, 2), round(p.y * 100, 2)) for p in fin] == [
        ("MRSH", 18.93, 14.77), ("UNH", 19.41, 10.72), ("ICE", 24.48, 7.84), ("AMT", 28.01, 10.62)]
    # Median of four: the mean of the middle two.
    assert g["H"].x_median == pytest.approx((fin[1].x + fin[2].x) / 2)
    assert round(g["H"].x_median, 2) == 21.95 and round(g["H"].y_median * 100, 2) == 10.67
    ko = next(p for p in plot.points if p.ticker == "KO")
    assert (round(ko.x, 2), round(ko.y * 100, 1)) == (31.45, 16.8)
    assert len(g["D"].points) == 17
    assert (round(g["D"].x_median, 2), round(g["D"].y_median * 100, 1)) == (33.24, 17.5)
    mck = next(p for p in plot.points if p.ticker == "MCK")
    assert round(mck.y * 100) == 1348
    aapl = next(p for p in plot.points if p.ticker == "AAPL")
    assert round(aapl.y * 100) == 84


def test_every_trace_uid_is_a_valid_css_class(wh):
    # Plotly turns a trace's uid into a CSS selector while it animates a
    # change; a uid with a space or slash ('Manufacturing median EV/EBIT')
    # threw in the browser and froze the chart when the points went away
    # (a filter that leaves none, or the calendar period's EV/EBIT).
    import re
    _, _, plot = scatter_panel(wh, "ev_ebit", "roic", [], True, False, *bounds(), [])
    fig = scatter_figure(plot)
    assert len(fig.data) > 10
    for trace in fig.data:
        assert re.fullmatch(r"[A-Za-z0-9-]+", trace.uid), trace.uid
