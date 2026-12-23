"""The Community tab: layout, the account, thread and post actions behind its
buttons, what each user is shown, and the session cookie set by a real
request through Dash's callback endpoint."""

import json

import pytest

from equity_desk import community as cm
from equity_desk.app import (SESSION_COOKIE, community_account_action, community_filing_options,
                             community_post_action, community_status, community_target,
                             community_thread_view, community_threads, create_app)

from test_app import _find
from test_app_library import _text

PW = "correct horse battery"


@pytest.fixture
def store(tmp_path, wh):
    return cm.CommunityStore(tmp_path / "c.sqlite", targets=cm.warehouse_targets(wh), iterations=1_000)


def _signed_in(store, name):
    token, msg = community_account_action(store, "cm-register", None, name, PW, store.issue_code())
    assert msg == f"Account {name} created; you are signed in."
    return token, store.session_user(token)


def test_community_tab_and_controls_in_layout(wh, store):
    layout = create_app(wh, llm=None, community=store).layout
    for id_ in ("community-view", "cm-status", "cm-username", "cm-password", "cm-invite", "cm-signin",
                "cm-register", "cm-signout", "cm-wl-email", "cm-wl-join", "cm-company", "cm-kind",
                "cm-filing", "cm-thread-list", "cm-thread", "cm-title", "cm-body", "cm-new-thread",
                "cm-reply", "cm-save-edit", "cm-version", "cm-open", "cm-editing"):
        assert _find(layout, id_) is not None, id_
    assert _find(layout, "cm-password").type == "password"
    note = _text(_find(layout, "cm-local-note"))
    assert "Nothing is sent to any outside service" in note and "no e-mail is sent" in note
    tabs = _find(layout, "main-tab").children
    assert tabs[-1].label == "Community"


def test_filing_picker_lists_the_companys_10k_and_10q(wh):
    opts = community_filing_options(wh, "AAPL")
    assert opts[0]["value"] == "0000320193-26-000026"
    assert opts[0]["label"].startswith("10-K filed ")
    assert all(o["label"][:4] in ("10-K", "10-Q") for o in opts) and len(opts) == 40
    assert community_target("filing", "AAPL", opts[0]["value"]) == ("filing", opts[0]["value"])
    assert community_target("company", "AAPL", opts[0]["value"]) == ("company", "AAPL")
    assert community_target("filing", "AAPL", None) is None


def test_account_actions(store):
    token, user = _signed_in(store, "ana")
    assert "Signed in as ana." in _text(community_status(user))
    assert "Signed out" in _text(community_status(None))
    assert community_account_action(store, "cm-signout", token, None, None, None) == ("", "Signed out.")
    assert store.session_user(token) is None
    assert community_account_action(store, "cm-signin", None, "ana", "wrong password", None) == \
        (None, "Wrong user name or password.")
    new, msg = community_account_action(store, "cm-signin", None, "ana", PW, None)
    assert msg == "Signed in as ana." and store.session_user(new).username == "ana"
    assert community_account_action(store, "cm-register", None, "ben", PW, "") == \
        (None, "An invite code is needed during the private beta.")


def test_signed_out_visitor_sees_no_threads(store):
    assert "Sign in to read" in _text(community_threads(store, None, ("company", "AAPL")))
    assert _text(community_thread_view(store, None, 1)) == ""


def test_thread_flow_and_what_each_user_may_do(store):
    _, ana = _signed_in(store, "ana")
    _, ben = _signed_in(store, "ben")
    target = ("company", "KO")
    tid, msg = community_post_action(store, ana, "cm-new-thread", None, target,
                                     "Bottler refranchising", "Margins rose after the sale.", None)
    assert msg == "Thread started."
    listing = _text(community_threads(store, ben, target))
    assert "Threads on company KO" in listing and "by ana, 1 post," in listing
    assert community_post_action(store, ben, "cm-reply", tid, target, None, "Check the 10-K note.",
                                 None) == (tid, "Reply posted.")
    view = community_thread_view(store, ben, tid)
    ana_post, ben_post = (p["id"] for p in store.thread(ana, tid)["posts"])
    # Ben sees Edit and Remove on his post only.
    assert _find(view, {"type": "cm-edit", "post": ben_post}) is not None
    assert _find(view, {"type": "cm-remove", "post": ben_post}) is not None
    assert _find(view, {"type": "cm-edit", "post": ana_post}) is None
    assert _find(view, {"type": "cm-remove", "post": ana_post}) is None
    # Even if the request is forged, the store refuses it.
    assert community_post_action(store, ben, "cm-save-edit", tid, target, None, "Rewritten.",
                                 ana_post) == (tid, "Only the author can edit a post, and not after it is removed.")
    assert community_post_action(store, ben, {"type": "cm-remove", "post": ana_post}, tid, target,
                                 None, None, None) == (tid, "Only the author or a moderator can remove a post.")
    assert community_post_action(store, ben, "cm-save-edit", tid, target, None, "Check note 7.",
                                 ben_post)[1] == "Post edited."
    assert community_post_action(store, ben, {"type": "cm-remove", "post": ben_post}, tid, target,
                                 None, None, None)[1] == "Post removed."
    shown = _text(community_thread_view(store, ana, tid))
    assert "Removed by the author." in shown and "Check note 7." not in shown
    assert "Margins rose after the sale." in shown


def test_thread_on_a_filing(store):
    _, ana = _signed_in(store, "ana")
    target = ("filing", "0000320193-26-000026")
    tid, msg = community_post_action(store, ana, "cm-new-thread", None, target, "Item 1A",
                                     "Supply chain risk wording changed.", None)
    assert msg == "Thread started."
    assert "About filing 0000320193-26-000026" in _text(community_thread_view(store, ana, tid))
    assert community_post_action(store, ana, "cm-reply", None, target, None, "x", None) == \
        (None, "Open a thread to reply to it.")
    assert community_post_action(store, ana, "cm-new-thread", None, None, "T", "x", None)[1] == \
        "Pick a filing first."


def _call(client, app, output_prefix, inputs, state, changed):
    key = next(k for k in app.callback_map if k.startswith(output_prefix))
    cb = app.callback_map[key]
    outputs = [{"id": o.split(".")[0], "property": o.split(".")[1].split("@")[0]}
               for o in key.strip(".").split("...")]
    payload = {"output": key, "outputs": outputs if len(outputs) > 1 else outputs[0],
               "inputs": inputs, "state": state, "changedPropIds": changed}
    assert [i["id"] for i in cb["inputs"]] == [i["id"] for i in inputs]
    return client.post("/_dash-update-component", data=json.dumps(payload),
                       content_type="application/json")


def test_session_cookie_is_http_only_and_identifies_the_user(wh, store):
    app = create_app(wh, llm=None, community=store)
    client = app.server.test_client()
    code = store.issue_code()
    resp = _call(client, app, "..cm-account-message.children",
                 [{"id": "cm-signin", "property": "n_clicks", "value": None},
                  {"id": "cm-register", "property": "n_clicks", "value": 1},
                  {"id": "cm-signout", "property": "n_clicks", "value": None}],
                 [{"id": "cm-username", "property": "value", "value": "ana"},
                  {"id": "cm-password", "property": "value", "value": PW},
                  {"id": "cm-invite", "property": "value", "value": code},
                  {"id": "cm-version", "property": "data", "value": 0}],
                 ["cm-register.n_clicks"])
    assert resp.status_code == 200
    body = resp.get_json()["response"]
    assert body["cm-account-message"]["children"] == "Account ana created; you are signed in."
    assert body["cm-password"]["value"] == ""                    # the password box is cleared
    assert body["cm-invite"]["value"] == ""                      # and the spent code
    set_cookie = resp.headers["Set-Cookie"]
    assert set_cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie and "Max-Age=1209600" in set_cookie
    token = set_cookie.split(";")[0].split("=", 1)[1]
    assert store.session_user(token).username == "ana"

    # Signing out through the same callback ends the session and expires the cookie.
    signout = _call(client, app, "..cm-account-message.children",
                    [{"id": "cm-signin", "property": "n_clicks", "value": None},
                     {"id": "cm-register", "property": "n_clicks", "value": 1},
                     {"id": "cm-signout", "property": "n_clicks", "value": 1}],
                    [{"id": "cm-username", "property": "value", "value": "ana"},
                     {"id": "cm-password", "property": "value", "value": ""},
                     {"id": "cm-invite", "property": "value", "value": None},
                     {"id": "cm-version", "property": "data", "value": 1}],
                    ["cm-signout.n_clicks"])
    assert signout.status_code == 200
    assert signout.get_json()["response"]["cm-account-message"]["children"] == "Signed out."
    expired = signout.headers["Set-Cookie"]
    assert expired.startswith(f"{SESSION_COOKIE}=;") and "Max-Age=0" in expired
    assert store.session_user(token) is None
    client.set_cookie(SESSION_COOKIE, token)            # an old token no longer works either
    status = [{"id": "cm-version", "property": "data", "value": 2},
              {"id": "main-tab", "property": "active_tab", "value": "community"}]
    resp = _call(client, app, "cm-status.children", status, [], ["cm-version.data"])
    assert "Signed out." in json.dumps(resp.get_json())

    new_token, _ = store.sign_in("ana", PW)
    client.set_cookie(SESSION_COOKIE, new_token)
    status = [{"id": "cm-version", "property": "data", "value": 1},
              {"id": "main-tab", "property": "active_tab", "value": "community"}]
    resp = _call(client, app, "cm-status.children", status, [], ["cm-version.data"])
    assert "Signed in as ana." in json.dumps(resp.get_json())
    client.delete_cookie(SESSION_COOKIE)
    resp = _call(client, app, "cm-status.children", status, [], ["cm-version.data"])
    assert "Signed out." in json.dumps(resp.get_json())


def test_waitlist_callback_records_the_address(wh, store):
    app = create_app(wh, llm=None, community=store)
    client = app.server.test_client()
    resp = _call(client, app, "cm-wl-message.children",
                 [{"id": "cm-wl-join", "property": "n_clicks", "value": 1}],
                 [{"id": "cm-wl-email", "property": "value", "value": "reader@example.com"},
                  {"id": "cm-wl-note", "property": "value", "value": "class project"}],
                 ["cm-wl-join.n_clicks"])
    assert resp.get_json()["response"]["cm-wl-message"]["children"] == \
        "You are number 1 on the waitlist. Your address stays on this machine."
    assert [w["email"] for w in store.waitlist()] == ["reader@example.com"]
