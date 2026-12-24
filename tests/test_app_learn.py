"""The Learn tab and the 'explain' action, through the layout and through
Dash's own callback endpoint (the request a browser sends on a click)."""

import json

from equity_desk import learn, queries
from equity_desk.app import create_app
from equity_desk.views.company import ratio_table, statement_table
from equity_desk.views.learn import explain_result, learn_content

from test_app import _find
from test_app_library import _text


def test_learn_tab_and_controls_in_layout(wh):
    layout = create_app(wh, llm=None).layout
    for id_ in ("learn-view", "learn-lesson", "learn-ticker", "learn-content", "learn-explain-key",
                "learn-explain-go", "learn-explain-result", "explain-result"):
        assert _find(layout, id_) is not None, id_
    assert [o["value"] for o in _find(layout, "learn-lesson").options] == list(learn.LESSONS)


def test_every_statement_line_and_ratio_has_an_explain_button(wh):
    years = queries.fiscal_years(wh, "AAPL")
    lines = queries.statement(wh, "AAPL", "income", years)
    table = statement_table(lines, years)
    rows = table.children[1].children
    ids = [r.children[0].children[1].id for r in rows]
    assert ids == [{"type": "explain", "kind": "concept", "key": l.concept} for l in lines]
    ratios = queries.ratios(wh, "AAPL", years)
    rtable = ratio_table(ratios, years)
    assert [r.children[0].children[1].id["key"] for r in rtable.children[1].children] == \
        [r["ratio"] for r in ratios]


def test_lesson_shows_steps_sources_and_the_check(wh):
    out = learn_content(learn.lesson(wh, "roe_roic", "AAPL"))
    shown = _text(out)
    assert "Worked example: Apple Inc. (AAPL), fiscal 2026 (year ended 2026-09-26)" in shown
    assert "$132,175m / $92,913m = 142.3%" in shown
    assert "3 of 3 checks match the app" in shown
    assert "NetIncomeLoss, 10-K 0000320193-26-000026" in shown
    assert len(_find(out, "learn-steps").children[1].children) == 7
    # Alphabet has a price but no single cover-page share count (two share classes).
    missing = learn_content(learn.lesson(wh, "multiples", "GOOGL"))
    assert "Not available for this company: shares outstanding." in _text(
        _find(missing, "learn-missing"))


def test_explain_result_lists_its_sources(wh):
    assert "Press 'explain'" in _text(explain_result(None, "Press 'explain' next to a line"))
    from equity_desk import assistant as asst
    ans = learn.explain(wh, asst.Assistant(wh), "ratio", "gross_margin", "KO")
    shown = _text(explain_result(ans))
    assert "explained" in shown and "Source check passed" in shown
    assert "Coca Cola Co's gross margin was 61.6% in fiscal 2025" in shown
    assert "ratios.sql, Gross margin" in shown


def _post(client, output, inputs, changed, state=None):
    body = {"output": output, "outputs": {"id": output.split(".")[0], "property": output.split(".")[1]},
            "inputs": inputs, "changedPropIds": changed, "state": state or []}
    r = client.post("/_dash-update-component", json=body)
    assert r.status_code in (200, 204), r.data[:300]
    return r


def test_explain_button_click_goes_through_the_callback(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    btn = {"type": "explain", "kind": "concept", "key": "net_income"}
    key = json.dumps(btn, sort_keys=True, separators=(",", ":"))
    r = _post(client, "explain-result.children",
              [[{"id": btn, "property": "n_clicks", "value": 1}],
               {"id": "ticker", "property": "value", "value": "MSFT"}],
              [f"{key}.n_clicks"])
    text = json.dumps(r.get_json())
    assert "Microsoft Corp reported net income of $133,749m for fiscal 2026" in text
    assert "NetIncomeLoss, 10-K 0001193125-26-323660" in text
    # a re-drawn table brings a button with no clicks: nothing happens
    r = _post(client, "explain-result.children",
              [[{"id": btn, "property": "n_clicks", "value": 0}],
               {"id": "ticker", "property": "value", "value": "MSFT"}],
              [f"{key}.n_clicks"])
    assert r.status_code == 204


def test_lesson_callback_renders_the_chosen_lesson(wh):
    client = create_app(wh, llm=None).server.test_client()
    client.get("/")
    r = _post(client, "learn-content.children",
              [{"id": "learn-lesson", "property": "value", "value": "multiples"},
               {"id": "learn-ticker", "property": "value", "value": "KO"}],
              ["learn-lesson.value"])
    text = json.dumps(r.get_json())
    assert "Market multiples" in text and "Coca Cola Co (KO)" in text
    assert "4 of 4 checks match the app" in text
