"""The terminal value cross-check in the DCF card, through the app, in both
themes: the comparison table, the sentence, the grid and the data table
behind it, and 'not meaningful' where EBITDA is missing."""

import pytest

from equity_desk import multiples as mu
from equity_desk import peers as pr
from equity_desk import valuation as val
from equity_desk.app import create_app
from equity_desk.views import chart_data, terminal
from equity_desk.views.theme import scale, theme_tokens

from test_app import _find


def _exit(client, ticker, light):
    r = client.post("/_dash-update-component", json={
        "output": "..dcf-exit-box.children...dcf-exit-grid.figure..",
        "outputs": [{"id": "dcf-exit-box", "property": "children"},
                    {"id": "dcf-exit-grid", "property": "figure"}],
        "changedPropIds": ["ticker.value"],
        "inputs": [{"id": "ticker", "property": "value", "value": ticker},
                   [{"id": {"type": "dcf", "key": s.key}, "property": "value", "value": None}
                    for s in val.SPECS],
                   {"id": "dcf-mid-year", "property": "value", "value": False},
                   {"id": "dcf-sbc", "property": "value", "value": True},
                   {"id": "dcf-synthetic", "property": "value", "value": False},
                   {"id": "dcf-ronic", "property": "value", "value": True},
                   {"id": "dcf-fade", "property": "value", "value": False},
                   {"id": "theme-light", "property": "value", "value": light}]})
    assert r.status_code == 200, r.data
    out = r.get_json()["response"]
    return out["dcf-exit-box"]["children"], out["dcf-exit-grid"]["figure"]


def _text(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(_text(x) for x in c)
    if isinstance(c, dict):
        return _text(c.get("props", {}).get("children", ""))
    return "" if c is None else str(c)


def _by_id(children, i):
    for c in children:
        if isinstance(c, dict) and c.get("props", {}).get("id") == i:
            return c
    raise KeyError(i)


@pytest.fixture(scope="module")
def client(wh):
    app = create_app(wh, llm=None)
    c = app.server.test_client()
    c.get("/")
    return c


@pytest.fixture(scope="module")
def ko(wh):
    inputs = val.company_inputs(wh, "KO")
    peers = [p.ticker for p in pr.load(wh).peers["KO"]]
    em = mu.exit_multiple(mu.value(wh, "KO", peers).peers)
    return val.terminal_check(inputs.base, inputs.assumptions({}), inputs.da_share, em.value, em.reason)


def test_cross_check_is_in_the_dcf_card(wh):
    layout = create_app(wh, llm=None).layout
    assert _find(layout, "dcf-exit-box") is not None
    assert _find(layout, "dcf-exit-grid") is not None
    assert _find(layout, "dcf-exit-grid-details") is not None     # the data table behind it


@pytest.mark.parametrize("light", [False, True])
def test_coca_cola_cross_check_in_both_themes(client, ko, light):
    name = "light" if light else "dark"
    t = theme_tokens(name)
    box, fig = _exit(client, "KO", light)
    table = _text(_by_id(box, "dcf-exit-table"))
    # Both methods side by side, with the share of value in the terminal value.
    for want in (f"{ko.implied_ev_ebitda:.1f}x (implied)", f"{ko.exit.multiple:.1f}x (peers' median)",
                 f"{ko.gordon.terminal_share * 100:.1f}%", f"{ko.exit.terminal_share * 100:.1f}%",
                 f"${ko.gordon.per_share:,.2f}", f"${ko.exit.per_share:,.2f}"):
        assert want in table, want
    assert "13.2x (implied)" in table and "$38.08" in table          # WORKED_EXAMPLE
    # RONIC at the WACC: no growth gives the peers' value, and the row says why.
    assert ko.exit.growth is None
    assert "with RONIC at the WACC, growth does not move the terminal value" in table
    note = _text(_by_id(box, "dcf-exit-note"))
    assert note == ko.sentence() and "differ by more than 20.0%" in note
    # The grid: a heatmap on the sequential scale, in the card's colours,
    # every cell labelled in an ink of at least 4.5:1 against its fill.
    layout = fig["layout"]
    assert layout["template"]["layout"]["paper_bgcolor"] == t["raised"]
    heat = fig["data"][0]
    assert heat["type"] == "heatmap" and heat["colorscale"] == [list(x) for x in scale(name)]
    cells = sum(heat["z"], [])
    assert cells == pytest.approx(sum(ko.grid.values, []))
    labels = layout["annotations"]
    assert len(labels) == 25
    lo, hi = min(cells), max(cells)
    for a, v in zip(labels, cells):
        assert a["text"] == f"${v:,.2f}"
        fill = terminal.scale_colour(scale(name), (v - lo) / (hi - lo))
        assert terminal.contrast(a["font"]["color"], fill) >= 4.5
    assert layout["shapes"][0]["line"]["color"] == t["text"]      # the base cell outlined
    # The data table behind the grid holds the same 25 values.
    html_table = chart_data.figure_tables(fig, chart_data.CHARTS["dcf-exit-grid"])[0]
    for v in cells:
        assert f'data-value="{v!r}">{v:,.2f}</td>' in html_table
    assert "WACC (rows) by Exit multiple of year-5 EBITDA (columns)" in html_table


def test_missing_ebitda_reads_not_meaningful_with_the_reason(client, wh):
    # Microsoft's filings tag no depreciation and amortisation line in the
    # last three years, so there is no EBITDA and no grid.
    inputs = val.company_inputs(wh, "MSFT")
    assert inputs.da_share.value is None
    box, fig = _exit(client, "MSFT", False)
    table = _text(_by_id(box, "dcf-exit-table"))
    assert f"not meaningful: {inputs.da_share.how}" in table
    assert "x (implied)" in table                       # EV/EBIT still implied
    assert "No grid: not meaningful" in _text(box)
    assert not [d for d in fig["data"] if d.get("type") == "heatmap"]
