"""The navbar company search in the app: the popup's markup (the ARIA
combobox), the layout, and the Dash callbacks that turn a pick into the
Company view and the address, and the browser's Back button into the
previous company."""

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from equity_desk import company_search as cs
from equity_desk.app import create_app
from equity_desk.views import company_search as view
from equity_desk.views.navigation import open_from_link, trigger_of

from test_app import _find
from test_company_search import CLOSES, TOY


@pytest.fixture
def toy():
    return cs.CompanyFinder(TOY, CLOSES)


# ---------------------------------------------------------------- the popup's markup

def test_the_popup_follows_the_combobox_pattern(toy):
    children, live = view.search_update(toy, "bank")
    count, listbox, empty = children
    assert count.to_plotly_json()["props"]["data-state"] == "matches" and count.children == "3 matches"
    assert listbox.id == view.LIST_ID and listbox.role == "listbox" and not listbox.hidden
    first = listbox.children[0]
    assert first.role == "option" and first.id == {"type": view.OPTION, "ticker": "BAC"}
    assert getattr(first, "aria-selected") == "false"
    assert empty.hidden and live == "3 companies match “bank”."
    # Each option: ticker and name, then the SIC division and the latest close.
    ko = view.search_update(toy, "coca")[0][1].children[0]
    line, meta = ko.children
    assert [c.children for c in line.children] == ["KO", "COCA COLA CO"]
    assert meta.children[0].children == "Manufacturing"
    assert meta.children[2].children == "$92.78" and meta.children[2].title == "Latest stored close, 2026-12-21"
    # A company without a stored price says so.
    jpm = view.search_update(toy, "jpm")[0][1].children[0]
    assert jpm.children[1].children[2].children == "no stored price"


def test_no_match_shows_the_message_and_hides_the_listbox(toy):
    (count, listbox, empty), live = view.search_update(toy, "pepsi")
    assert count.to_plotly_json()["props"]["data-state"] == "none"
    assert listbox.hidden and listbox.children == []
    assert not empty.hidden and live.startswith("No company matches")
    # The shared empty state: what is missing, why, what to try.
    state = empty.children
    assert state.className == "ed-empty"
    what, why, step = (p.children for p in state.children)
    assert live == f"{what} {step}" and "business line" in why
    (count, listbox, empty), live = view.search_update(toy, "")
    assert count.to_plotly_json()["props"]["data-state"] == "idle" and live == ""


def test_more_than_eight_reads_n_of_total():
    many = [{"ticker": f"B{i:02d}", "name": f"Bank {i}", "sic": "6021",
             "sic_description": None} for i in range(11)]
    (count, listbox, _), _ = view.search_update(cs.CompanyFinder(many), "bank")
    assert count.children == "8 of 11 matches" and len(listbox.children) == 8


def test_the_navbar_holds_the_search_on_every_tab(wh):
    layout = create_app(wh, llm=None).layout
    nav = _find(layout, "navbar")
    for id_ in (view.BOX_ID, view.PANEL_ID, view.STATUS_ID, view.PICK_ID):
        assert _find(nav, id_) is not None, id_
    box = _find(nav, view.BOX_ID)
    assert box.debounce is False and box.autoComplete == "off"
    status = _find(nav, view.STATUS_ID)
    assert status.role == "status"                    # a polite live region
    # The label names the box; the search comes after the theme switch.
    labels = [c for c in _find(nav, "nav-search-box").children if getattr(c, "htmlFor", None)]
    assert labels[0].htmlFor == view.BOX_ID and labels[0].children == view.LABEL
    order = str(nav)
    assert order.index("theme-light") < order.index(view.BOX_ID)


# ---------------------------------------------------------------- the callbacks

def test_pick_ignores_redrawn_options_and_counts_picks():
    with pytest.raises(PreventUpdate):
        view.pick({"type": view.OPTION, "ticker": "KO"}, [{"prop_id": "x", "value": 0}], None)
    with pytest.raises(PreventUpdate):
        view.pick(None, [{"prop_id": ".", "value": None}], None)
    data, box = view.pick({"type": view.OPTION, "ticker": "KO"}, [{"prop_id": "x", "value": 1}], None)
    assert data == {"ticker": "KO", "n": 1} and box == ""
    data, _ = view.pick({"type": view.OPTION, "ticker": "KO"}, [{"prop_id": "x", "value": 2}], data)
    assert data == {"ticker": "KO", "n": 2}           # the same company again is still a change


def test_a_pick_opens_the_company_and_writes_the_address():
    known = {"KO", "JPM", "WMT"}
    out = open_from_link("nav-pick", "", None, "fy", "WMT", known, {"ticker": "KO", "n": 1})
    assert out == ("KO", "company", no_update, "?ticker=KO", no_update)
    # The Trends mode is kept; the current company only switches the tab.
    out = open_from_link("nav-pick", "?ticker=KO&trends=q", None, "q", "WMT", known,
                         {"ticker": "JPM", "n": 2})
    assert out[3] == "?ticker=JPM&trends=q"
    out = open_from_link("nav-pick", "?ticker=KO", None, "fy", "KO", known, {"ticker": "KO", "n": 3})
    assert out == (no_update, "company", no_update, "?ticker=KO", no_update)
    assert all(v is no_update for v in open_from_link("nav-pick", "", None, "fy", "KO", known,
                                                       {"ticker": "XYZ", "n": 4}))
    assert all(v is no_update for v in open_from_link("nav-pick", "", None, "fy", "KO", known, None))


def test_back_returns_to_the_previous_company_or_the_screener():
    known = {"KO", "JPM"}
    # Back from ?ticker=JPM to ?ticker=KO: the address changes, KO opens.
    out = open_from_link("url", "?ticker=KO", None, "fy", "JPM", known)
    assert out[:2] == ("KO", "company")
    # Back to the bare address the app opened on: the Screener tab.
    out = open_from_link("url", "", None, "fy", "KO", known)
    assert out == (no_update, "screener", no_update, no_update, no_update)
    # On first load (no trigger) a bare address changes nothing.
    assert all(v is no_update for v in open_from_link(None, "", None, "fy", "KO", known))


def test_an_empty_pick_never_decides_the_trigger():
    # What Dash sent on loading /?ticker=KO in Chrome: the empty pick first.
    # Taken as the trigger, it left the page on the default company (AAPL)
    # instead of opening KO, which the accessibility run caught.
    on_load = [{"prop_id": "nav-pick.data", "value": None},
               {"prop_id": "url.search", "value": "?ticker=KO"}]
    assert trigger_of(on_load) == "url"
    out = open_from_link(trigger_of(on_load), "?ticker=KO", None, "fy", "AAPL", {"KO", "AAPL"})
    assert out[:2] == ("KO", "company")
    assert trigger_of([{"prop_id": "nav-pick.data", "value": {"ticker": "KO", "n": 1}}]) == "nav-pick"
    assert trigger_of([{"prop_id": ".", "value": None}]) is None and trigger_of([]) is None
    assert trigger_of([{"prop_id": "trends-mode.value", "value": "q"}]) == "trends-mode"


def _clients(wh):
    """The app's own callbacks, called the way the browser calls them."""
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    nav = next(k for k in app.callback_map if k.startswith("..ticker.value...main-tab"))
    outputs = [{"id": i, "property": p} for i, p in (
        ("ticker", "value"), ("main-tab", "active_tab"), ("compare-select", "value"),
        ("url", "search"), ("trends-mode", "value"))]

    def address(changed, search, ticker, picked=None, mode="fy"):
        r = client.post("/_dash-update-component", json={
            "output": nav, "outputs": outputs, "changedPropIds": [changed],
            "inputs": [{"id": "url", "property": "search", "value": search},
                       {"id": "compare-select", "property": "value", "value": None},
                       {"id": "trends-mode", "property": "value", "value": mode},
                       {"id": "ticker", "property": "value", "value": ticker},
                       {"id": "nav-pick", "property": "data", "value": picked}],
            "state": [{"id": "valuation-own", "property": "data", "value": None}]})
        return r.get_json().get("response", {}) if r.status_code == 200 else r.status_code

    def typed(text):
        key = "..nav-search-panel.children...nav-search-status.children.."
        r = client.post("/_dash-update-component", json={
            "output": key, "outputs": [{"id": view.PANEL_ID, "property": "children"},
                                       {"id": view.STATUS_ID, "property": "children"}],
            "changedPropIds": ["nav-search.value"],
            "inputs": [{"id": view.BOX_ID, "property": "value", "value": text}]})
        return r.get_json()["response"]

    def clicked(options, which, last=None):
        ids = [{"type": view.OPTION, "ticker": t} for t in options]
        prop = '{"ticker":"%s","type":"nav-option"}.n_clicks' % which
        r = client.post("/_dash-update-component", json={
            "output": "..nav-pick.data...nav-search.value..",
            "outputs": [{"id": view.PICK_ID, "property": "data"}, {"id": view.BOX_ID, "property": "value"}],
            "changedPropIds": [prop],
            "inputs": [[{"id": i, "property": "n_clicks", "value": 1 if i["ticker"] == which else 0}
                        for i in ids]],
            "state": [{"id": view.PICK_ID, "property": "data", "value": last}]})
        return r.get_json()["response"] if r.status_code == 200 else r.status_code
    return typed, clicked, address


def test_typing_selecting_the_address_and_back_through_the_app(wh):
    typed, clicked, address = _clients(wh)
    out = typed("coca")
    assert out[view.STATUS_ID]["children"] == "1 company matches “coca”."
    listbox = out[view.PANEL_ID]["children"][1]["props"]
    assert [o["props"]["id"]["ticker"] for o in listbox["children"]] == ["KO"]
    out = typed("bank")
    shown = [o["props"]["id"]["ticker"] for o in out[view.PANEL_ID]["children"][1]["props"]["children"]]
    assert shown == ["BAC", "BNY", "C", "COF", "JPM", "WFC"]
    assert out[view.STATUS_ID]["children"] == "6 companies match “bank”."
    assert typed("qqqq")[view.STATUS_ID]["children"].startswith("No company matches “qqqq”.")

    # Picking JPM (the fifth bank) stores the pick and clears the box ...
    out = clicked(shown, "JPM")
    assert out == {view.PICK_ID: {"data": {"ticker": "JPM", "n": 1}}, view.BOX_ID: {"value": ""}}
    # ... and the address callback opens it, writing ?ticker=JPM (a history entry).
    out = address("nav-pick.data", "?ticker=KO", "KO", {"ticker": "JPM", "n": 1})
    assert out == {"ticker": {"value": "JPM"}, "main-tab": {"active_tab": "company"},
                   "url": {"search": "?ticker=JPM"}}
    # The browser's Back button sets the address back to ?ticker=KO: KO again.
    out = address("url.search", "?ticker=KO", "JPM")
    assert out["ticker"]["value"] == "KO" and out["main-tab"]["active_tab"] == "company"
    # And Back to the bare address the app opened on shows the Screener.
    assert address("url.search", "", "KO") == {"main-tab": {"active_tab": "screener"}}
    # A redrawn list (no click) picks nothing.
    assert clicked(["KO"], "none") == 204


def test_screenshots_of_the_open_list():
    # scripts/capture_search.py: the list for "bank" open on Citigroup at
    # 1280 px (scale 1) and 375 px (scale 2), in both themes.
    import struct
    from pathlib import Path
    docs = Path(__file__).resolve().parents[1] / "docs"
    for theme in ("dark", "light"):
        for width, pixels in ((1280, 1280), (375, 750)):
            head = (docs / f"search-{theme}-{width}.png").read_bytes()[:24]
            assert head[:8] == b"\x89PNG\r\n\x1a\n"
            assert struct.unpack(">II", head[16:24])[0] == pixels
