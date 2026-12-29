"""The football field in the DCF card, through the app, in both themes."""

import pytest

from equity_desk import valuation as val
from equity_desk.app import create_app
from equity_desk.views.theme import theme_tokens

from test_app import _find


def _football(client, ticker, light):
    r = client.post("/_dash-update-component", json={
        "output": "..dcf-football.figure...dcf-football-detail.children..",
        "outputs": [{"id": "dcf-football", "property": "figure"},
                    {"id": "dcf-football-detail", "property": "children"}],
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
    return out["dcf-football"]["figure"], out["dcf-football-detail"]["children"]


@pytest.fixture(scope="module")
def client(wh):
    app = create_app(wh, llm=None)
    c = app.server.test_client()
    c.get("/")
    return c


def test_football_field_is_in_the_dcf_card(wh):
    layout = create_app(wh, llm=None).layout
    assert _find(layout, "dcf-football") is not None
    assert _find(layout, "dcf-football-detail") is not None


@pytest.mark.parametrize("light", [False, True])
def test_football_field_in_both_themes(client, light):
    t = theme_tokens("light" if light else "dark")
    fig, detail = _football(client, "KO", light)
    layout = fig["layout"]
    # The figure sits in the card, so its ground is the raised surface.
    assert layout["template"]["layout"]["paper_bgcolor"] == t["raised"]
    bars = {tr["name"]: tr for tr in fig["data"] if tr["type"] == "bar"}
    assert bars["DCF"]["marker"]["color"] == t["accent"]
    assert bars["Peer multiples"]["marker"]["color"] == t["chart-1"]
    assert bars["Traded price"]["marker"]["color"] == t["chart-band"]
    # One row per method, DCF on top and the traded range last.
    assert layout["yaxis"]["categoryarray"] == [
        "DCF (sensitivity grid)", "EV/Revenue", "EV/EBIT", "EV/EBITDA", "P/E", "52-week traded range"]
    assert layout["yaxis"]["autorange"] == "reversed"
    # Base DCF dashed in the accent, the close solid in the text colour.
    lines = {s["line"]["color"]: s for s in layout["shapes"]}
    assert lines[t["accent"]]["line"]["dash"] == "dash"
    assert lines[t["text"]]["x0"] == pytest.approx(92.77999877929688)
    assert any(a["text"] == "Close $92.78 (2026-12-21)" for a in layout["annotations"])
    # The hover names every peer and its multiple, or why it has none.
    hover = {y: c[2] for y, c in zip(bars["Peer multiples"]["y"], bars["Peer multiples"]["customdata"])}
    assert "UNP 20.2x" in hover["EV/EBIT"] and "VZ 11.9x" in hover["EV/EBIT"]
    assert "MRK: operating income (EBIT) not tagged in the latest 10-K" in hover["EV/EBIT"]
    assert "mult-bridge" in str(detail) and "MRK (close $" in str(detail)


def test_bars_run_from_low_to_high_value_per_share(client):
    fig, _ = _football(client, "KO", False)
    mult = next(tr for tr in fig["data"] if tr.get("name") == "Peer multiples")
    i = mult["y"].index("EV/EBIT")
    low, high = mult["base"][i], mult["base"][i] + mult["x"][i]
    assert (round(low, 2), round(high, 2)) == (30.25, 56.66)    # test_multiples.py, by hand


def test_company_without_a_price_has_no_close_line(wh_unpriced):
    # NVDA's price file is removed in this warehouse (conftest.UNPRICED).
    app = create_app(wh_unpriced, llm=None)
    c = app.server.test_client()
    c.get("/")
    fig, detail = _football(c, "NVDA", True)
    assert not [tr for tr in fig["data"] if tr.get("name") == "Traded price"]
    assert "No stored price for this company" in str(detail)
