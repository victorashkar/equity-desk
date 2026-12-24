"""The revision history in the app: the marker on a revised statement figure,
the panel it opens (through the real Dash callback), and the Revisions tab."""

import pytest

from equity_desk import queries
from equity_desk.app import create_app
from equity_desk.views.company import statement_table
from equity_desk.views.revisions import (change_text, revision_figure, revision_rows,
                                         revisions_summary)

from test_app import _find


def _ids(component) -> list:
    return [c.id for c in component._traverse() if getattr(c, "id", None) is not None]


def _post(app, output_key, outputs, inputs, changed, state=None):
    client = app.server.test_client()
    client.get("/")
    body = {"output": output_key, "outputs": outputs, "inputs": inputs,
            "changedPropIds": changed}
    if state is not None:
        body["state"] = state
    r = client.post("/_dash-update-component", json=body)
    return r


def test_marker_only_on_revised_figures(wh):
    # Ten years of Microsoft's income statement reach back to FY2017, which the
    # revenue standard restated (tests/test_revisions.py checks it by hand).
    years = queries.fiscal_years(wh, "MSFT", 10)
    assert years[0] == 2017
    revised = queries.revisions(wh, "MSFT", years)
    table = statement_table(queries.statement(wh, "MSFT", "income", years), years, revised)
    markers = [i for i in _ids(table) if isinstance(i, dict) and i.get("type") == "revision"]
    assert {"type": "revision", "concept": "net_income", "year": 2017} in markers
    assert len(markers) == len([k for k in revised if k[0] in
                                {l.concept for l in queries.statement(wh, "MSFT", "income", years)}])
    # The default three years of Microsoft hold no revised figure, so no marker.
    three = queries.fiscal_years(wh, "MSFT")
    plain = statement_table(queries.statement(wh, "MSFT", "income", three), three,
                            queries.revisions(wh, "MSFT", three))
    assert not [i for i in _ids(plain) if isinstance(i, dict) and i.get("type") == "revision"]


def test_marker_click_opens_the_history_through_the_callback(wh):
    app = create_app(wh, llm=None)
    key = next(k for k in app.callback_map if "revision-detail.children" in k)
    outputs = [{"id": "revision-detail", "property": "children"},
               {"id": "revision-open", "property": "data"}]
    marker = {"type": "revision", "concept": "net_income", "year": 2017}
    r = _post(app, key, outputs, [
        [{"id": marker, "property": "n_clicks", "value": 1}],
        {"id": "ticker", "property": "value", "value": "MSFT"},
        {"id": "theme-light", "property": "value", "value": False}],
        ['{"concept":"net_income","type":"revision","year":2017}.n_clicks'],
        [{"id": "revision-open", "property": "data", "value": None}])
    resp = r.get_json()["response"]
    assert resp["revision-open"]["data"] == {"concept": "net_income", "year": 2017}
    text = str(resp["revision-detail"]["children"])
    assert "First filed as $21,204m on 2017-08-02 (0001564590-17-014900)" in text
    assert "+$4,285m (+20.2%)" in text
    assert "000156459017014900/0001564590-17-014900-index.htm" in text
    # A new company closes the panel.
    r = _post(app, key, outputs, [
        [], {"id": "ticker", "property": "value", "value": "KO"},
        {"id": "theme-light", "property": "value", "value": False}],
        ["ticker.value"], [{"id": "revision-open", "property": "data",
                            "value": {"concept": "net_income", "year": 2017}}])
    resp = r.get_json()["response"]
    assert resp["revision-open"]["data"] is None
    assert "Press the marker" in str(resp["revision-detail"]["children"])


def test_step_chart_holds_each_value_until_the_next_filing(wh):
    row = queries.revision(wh, "WMT", "eps_diluted", 2023)
    filings = queries.revision_filings(wh, "WMT", "eps_diluted", 2023, row["tag"])
    fig = revision_figure(row, filings, dark=False)
    (trace,) = fig.data
    assert trace.line.shape == "hv" and trace.line.width == 2 and trace.marker.size >= 8
    assert list(trace.x) == ["2023-03-17", "2024-03-15", "2025-03-14"]
    assert list(trace.y) == [4.27, 1.42, 1.42]
    assert fig.layout.showlegend is False
    assert change_text(row) == "-$2.85 (-66.7%)"


def test_revisions_tab_lists_splits_apart_from_other_revisions(wh):
    layout = create_app(wh, llm=None).layout
    assert _find(layout, "revisions-view") is not None
    kinds = _find(layout, "rev-kind")
    assert [o["value"] for o in kinds.options] == ["stock_split", "other"]
    assert [o["value"] for o in _find(layout, "statement-years").options] == [3, 5, 10]
    splits = revision_rows(queries.largest_revisions(wh, "stock_split"))
    # 78: Southern Copper's FY2024 diluted shares and EPS, restated for its
    # stock dividends (Yahoo records them as splits), are among them.
    assert len(splits) == 78
    # Largest relative change first: Amazon's FY2020 share count, 510m -> 10,198m (20-for-1).
    assert splits[0]["ticker"] == "[AMZN](/?ticker=AMZN)"
    # Amazon's 20-for-1 split of 2022-06-06 is in its own stored prices now.
    assert splits[0]["why"] == "20-for-1 split (price split check)"
    assert any(r["why"] == "1-for-8 split (whole-number ratio)" for r in splits)   # GE
    assert revisions_summary(queries.revision_counts(wh)).startswith(
        "1,577 of 20,279 reported figures (7.8%), in 93 companies")


def test_revisions_tab_callback(wh):
    app = create_app(wh, llm=None)
    key = next(k for k in app.callback_map if "rev-table.data" in k)
    r = _post(app, key, [{"id": "rev-table", "property": "data"},
                         {"id": "rev-count", "property": "children"},
                         {"id": "rev-summary", "property": "children"}],
              [{"id": "rev-kind", "property": "value", "value": "other"}], ["rev-kind.value"])
    resp = r.get_json()["response"]
    assert len(resp["rev-table"]["data"]) == 1_499
    assert resp["rev-count"]["children"] == "1,499 other revisions."
    assert "78 are stock-split effects" in resp["rev-summary"]["children"]


@pytest.mark.parametrize("light", [False, True])
def test_theme_switch_redraws_an_open_panel(wh, light):
    app = create_app(wh, llm=None)
    key = next(k for k in app.callback_map if "revision-detail.children" in k)
    opened = {"concept": "shares_diluted", "year": 2023}
    r = _post(app, key, [{"id": "revision-detail", "property": "children"},
                         {"id": "revision-open", "property": "data"}],
              [[], {"id": "ticker", "property": "value", "value": "WMT"},
               {"id": "theme-light", "property": "value", "value": light}],
              ["theme-light.value"], [{"id": "revision-open", "property": "data", "value": opened}])
    resp = r.get_json()["response"]
    assert resp["revision-open"]["data"] == opened
    assert "3-for-1, found by price split check" in str(resp["revision-detail"]["children"])
