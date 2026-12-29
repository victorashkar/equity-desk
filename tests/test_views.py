"""The views package (one module per tab) and the shared builders that were
written two to four times in app.py before it was split. Expected values are
worked out by hand from the inputs in each test."""

import json
from pathlib import Path

import pytest

from dash import html

from equity_desk import queries
from equity_desk import valuation as val
from equity_desk.app import TABS, create_app
from equity_desk.views.ask import check_and_notes
from equity_desk.views.common import company_options, controls_and_result, definition_list
from equity_desk.views.company import company_meta, filing_links
from equity_desk.views.dcf import dcf_live_text, dcf_panel, overrides_from_sliders
from equity_desk.views.library import EXCERPT_CHARS, excerpt

from test_app import _find

APP_PY = Path(__file__).resolve().parents[1] / "src" / "equity_desk" / "app.py"


def test_app_py_only_lays_out_and_wires():
    # Tables, figures and cards are built in views/; app.py places them and
    # registers the callbacks.
    text = APP_PY.read_text(encoding="utf-8")
    for builder in ("dbc.Table(", "go.Figure(", "make_subplots(", "dbc.Card(", "html.Dl("):
        assert builder not in text, builder
    # 400 lines before the Compare tab added its two callbacks.
    assert len(text.splitlines()) < 450


def test_every_tab_has_one_view_and_the_switch_shows_only_it(wh):
    app = create_app(wh, llm=None)
    for key, _ in TABS:
        assert _find(app.layout, f"{key}-view") is not None, key
    client = app.server.test_client()
    client.get("/")
    switch = next(k for k in app.callback_map if k.startswith("..screener-view.style"))
    outputs = [{"id": f"{k}-view", "property": "style"} for k, _ in TABS]
    r = client.post("/_dash-update-component", json={
        "output": switch, "outputs": outputs, "changedPropIds": ["main-tab.active_tab"],
        "inputs": [{"id": "main-tab", "property": "active_tab", "value": "library"}]})
    styles = {k: v["style"] for k, v in r.get_json()["response"].items()}
    assert styles == {f"{k}-view": (None if k == "library" else {"display": "none"})
                      for k, _ in TABS}


def test_overrides_from_sliders_turns_percent_into_fractions():
    # Slider order is val.SPECS: revenue growth, operating margin, tax rate,
    # reinvestment rate, working capital, beta (a plain number, not a percent),
    # equity risk premium, cost of debt, debt weight, terminal growth,
    # stock-based compensation, RONIC, terminal margin.
    o = overrides_from_sliders([5, 30, None, 40.5, -6, 1.2, 5.5, 4, 25, 2.5, 3.25, 12, None])
    assert o == {"revenue_growth": 0.05, "operating_margin": 0.30, "tax_rate": None,
                 "reinvestment_rate": 0.405, "working_capital_rate": -0.06, "beta": 1.2,
                 "equity_risk_premium": 0.055, "cost_of_debt": 0.04, "debt_weight": 0.25,
                 "terminal_growth": 0.025, "sbc_rate": 0.0325, "ronic": 0.12,
                 "terminal_margin": None, "mid_year": False, "count_sbc": True,
                 "synthetic_debt": False, "ronic_rule": True, "fade": False}
    assert overrides_from_sliders([None] * len(val.SPECS)) == {
        **{s.key: None for s in val.SPECS}, "mid_year": False, "count_sbc": True,
        "synthetic_debt": False, "ronic_rule": True, "fade": False}
    # The RONIC switch counts as on until it has drawn; the fade as off.
    assert overrides_from_sliders([None] * len(val.SPECS), ronic=None)["ronic_rule"] is True
    assert overrides_from_sliders([None] * len(val.SPECS), ronic=False)["ronic_rule"] is False
    assert overrides_from_sliders([None] * len(val.SPECS), fade=True)["fade"] is True
    assert overrides_from_sliders([None] * len(val.SPECS), synthetic=True)["synthetic_debt"] is True
    assert overrides_from_sliders([None] * len(val.SPECS), True)["mid_year"] is True
    assert overrides_from_sliders([None] * len(val.SPECS), False, False)["count_sbc"] is False


@pytest.mark.parametrize("mid_year,count_sbc,synthetic", [(False, True, False), (True, False, True)])
def test_dcf_callback_gives_the_same_panel_as_the_builder(wh, mid_year, count_sbc, synthetic):
    # 7% revenue growth typed on the slider reaches dcf_panel as 0.07, the
    # mid-year switch reaches it under val.MID_YEAR and the stock-based
    # compensation switch under val.COUNT_SBC.
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    values = [7] + [None] * (len(val.SPECS) - 1)
    r = client.post("/_dash-update-component", json={
        "output": "..dcf-result.children...dcf-live.children..",
        "outputs": [{"id": "dcf-result", "property": "children"},
                    {"id": "dcf-live", "property": "children"}],
        "changedPropIds": ["ticker.value"],
        "inputs": [{"id": "ticker", "property": "value", "value": "KO"},
                   [{"id": {"type": "dcf", "key": s.key}, "property": "value", "value": v}
                    for s, v in zip(val.SPECS, values)],
                   {"id": "dcf-mid-year", "property": "value", "value": mid_year},
                   {"id": "dcf-sbc", "property": "value", "value": count_sbc},
                   {"id": "dcf-synthetic", "property": "value", "value": synthetic},
                   {"id": "dcf-ronic", "property": "value", "value": True},
                   {"id": "dcf-fade", "property": "value", "value": False}]})
    resp = r.get_json()["response"]
    got = resp["dcf-result"]["children"]
    overrides = {**{s.key: (0.07 if s.key == "revenue_growth" else None) for s in val.SPECS},
                 val.MID_YEAR: mid_year, val.COUNT_SBC: count_sbc, val.SYNTHETIC_DEBT: synthetic}
    want = dcf_panel(val.company_inputs(wh, "KO"), overrides)
    assert json.loads(json.dumps(want.to_plotly_json(), default=lambda c: c.to_plotly_json())) == got
    # The live region gets the same value in one sentence.
    assert resp["dcf-live"]["children"] == dcf_live_text(val.company_inputs(wh, "KO"), overrides)


def test_excerpt_cuts_after_the_limit_only():
    assert EXCERPT_CHARS == 700
    assert excerpt("a" * 700) == "a" * 700
    assert excerpt("a" * 701) == "a" * 700 + " ..."
    assert excerpt("") == ""


def test_definition_list_alternates_terms_and_values():
    dl = definition_list([("Close", "$1.00"), ("P/E", "20.0x")], "snapshot", id="x")
    assert [type(c).__name__ for c in dl.children] == ["Dt", "Dd", "Dt", "Dd"]
    assert [c.children for c in dl.children] == ["Close", "$1.00", "P/E", "20.0x"]
    assert dl.className == "snapshot" and dl.id == "x"


def test_company_options_and_two_column_tabs():
    opts = company_options([{"ticker": "KO", "name": "Coca Cola Co"}])
    assert opts == [{"label": "KO  Coca Cola Co", "value": "KO"}]
    view = controls_and_result("ask-view", html.P("controls"), "ask-result", 4)
    left, right = view.children.children
    assert (left.lg, right.lg) == (4, 8) and right.children.id == "ask-result"


def test_company_meta_and_filing_links_for_apple(wh):
    apple = next(c for c in queries.companies(wh) if c["ticker"] == "AAPL")
    assert company_meta(apple, [2024, 2025, 2026]) == \
        "Apple Inc. | SIC 3571 Electronic Computers | fiscal years 2024-2026 shown"
    links = filing_links(queries.filings(wh, "AAPL"))
    assert len(links) == len(queries.filings(wh, "AAPL"))
    first = links[0].children
    assert first.children == "10-K filed 2026-11-03 (0000320193-26-000026)"
    assert first.href.endswith("/000032019326000026/aapl-20260926.htm") and first.target == "_blank"


class _Check:
    sentences, numbers_checked = 2, 3


class _Answer:
    def __init__(self, status, check, notes):
        self.status, self.check, self.notes = status, check, notes


def test_check_and_notes_reports_the_check_only_on_an_answer():
    parts = check_and_notes(_Answer("answered", _Check(), ["one note"]))
    assert [p.children for p in parts] == [
        "Source check passed: 2 sentences, each cited; 3 numbers, each found in a cited source.",
        "one note"]
    assert [p.children for p in check_and_notes(_Answer("refused", _Check(), []))] == []
    assert check_and_notes(_Answer("answered", None, [])) == []
