"""Accounts, sessions, invites, the waitlist and discussion permissions
(community.py), on a fresh SQLite file per test."""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest

from equity_desk import community as cm
from equity_desk.community import CommunityError, CommunityStore, PermissionDenied

T0 = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
PW = "correct horse battery"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    # A low iteration count keeps the tests fast; the default is tested below.
    known = {("company", "AAPL"), ("company", "KO"), ("filing", "0000320193-26-000026")}
    return CommunityStore(tmp_path / "c.sqlite", targets=lambda k, i: (k, i) in known,
                          iterations=1_000, now=clock)


def _member(store, name="ana", pw=PW):
    return store.register(name, pw, store.issue_code())


# ---------------------------------------------------------------- hashing

def test_pbkdf2_matches_the_published_test_vectors():
    # RFC 7914 section 11, PBKDF2-HMAC-SHA256 with a 64-byte output; our
    # stored hash is the first 32 bytes of the same function.
    v1 = bytes.fromhex("55ac046e56e3089fec1691c22544b605f94185216dde0465e68b9d57c20dacbc"
                       "49ca9cccf179b645991664b39d77ef317c71b845b1e30bd509112041d3a19783")
    v2 = bytes.fromhex("4ddcd8f60b98be21830cee5ef22701f9641a4418d04c0414aeff08876b34ab56"
                       "a1d425a1225833549adb841b51c9b3176a272bdebba1d078478f62b397f33c8d")
    assert cm.hash_password("passwd", b"salt", 1) == v1[:32]
    assert cm.hash_password("Password", b"NaCl", 80_000) == v2[:32]


def test_stored_hash_is_salted_and_never_the_password(store, tmp_path):
    a = _member(store, "ana")
    b = _member(store, "ben")
    con = sqlite3.connect(tmp_path / "c.sqlite")
    rows = con.execute("SELECT username, pw_salt, pw_iterations, pw_hash FROM users ORDER BY id").fetchall()
    (_, salt_a, it_a, hash_a), (_, salt_b, _, hash_b) = rows
    # Same password, different salts, so different hashes.
    assert len(salt_a) == 16 and salt_a != salt_b and hash_a != hash_b
    assert it_a == 1_000 and len(hash_a) == 32
    assert hash_a == cm.hash_password(PW, salt_a, 1_000)
    raw = (tmp_path / "c.sqlite").read_bytes()
    assert PW.encode() not in raw
    assert a.username == "ana" and b.role == "member"


def test_default_iterations_and_old_counts_still_verify(tmp_path, clock):
    assert cm.PBKDF2_ITERATIONS == 600_000
    old = CommunityStore(tmp_path / "c.sqlite", iterations=1_000, now=clock)
    _member(old, "ana")
    # The default changes later: the account keeps its own stored count.
    new = CommunityStore(tmp_path / "c.sqlite", now=clock)
    assert new.authenticate("ana", PW).username == "ana"


def test_wrong_password_and_unknown_user_give_the_same_message(store):
    _member(store, "ana")
    with pytest.raises(CommunityError) as e1:
        store.authenticate("ana", PW + "x")
    with pytest.raises(CommunityError) as e2:
        store.authenticate("nobody", PW)
    assert str(e1.value) == str(e2.value) == "Wrong user name or password."
    # User names compare without case, passwords with it.
    assert store.authenticate("ANA", PW).username == "ana"
    with pytest.raises(CommunityError):
        store.authenticate("ana", PW.upper())


@pytest.mark.parametrize("name, pw, msg", [
    ("ab", PW, "3 to 30"),
    ("has space", PW, "3 to 30"),
    ("ana", "short", "10 to 256"),
    ("ana", "x" * 257, "10 to 256"),
    ("analystone", "AnalystOne", "cannot be the user name"),
])
def test_registration_rules(store, name, pw, msg):
    code = store.issue_code()
    with pytest.raises(CommunityError, match=msg):
        store.register(name, pw, code)
    # A refused registration leaves the code unspent.
    assert store.register("valid_name", PW, code).username == "valid_name"


# ---------------------------------------------------------------- sessions

def test_session_round_trip_and_sign_out(store, tmp_path):
    _member(store, "ana")
    token, user = store.sign_in("ana", PW)
    assert len(token) >= 43                                  # 32 random bytes, base64url
    assert store.session_user(token) == user
    # Only the token's SHA-256 is stored.
    stored = sqlite3.connect(tmp_path / "c.sqlite").execute("SELECT token_sha256 FROM sessions").fetchall()
    assert stored == [(cm.sha256_hex(token),)]
    assert token.encode() not in (tmp_path / "c.sqlite").read_bytes()
    store.sign_out(token)
    assert store.session_user(token) is None
    assert store.session_user(None) is None and store.session_user("made-up") is None


def test_sessions_expire_after_fourteen_days(store, clock):
    _member(store, "ana")
    token, _ = store.sign_in("ana", PW)
    clock.t = T0 + timedelta(days=14) - timedelta(seconds=1)
    assert store.session_user(token) is not None
    clock.t = T0 + timedelta(days=14)
    assert store.session_user(token) is None
    clock.t = T0                                           # the expired row was deleted
    assert store.session_user(token) is None


def test_two_sessions_are_independent(store):
    _member(store, "ana")
    t1, _ = store.sign_in("ana", PW)
    t2, _ = store.sign_in("ana", PW)
    assert t1 != t2
    store.sign_out(t1)
    assert store.session_user(t1) is None and store.session_user(t2).username == "ana"


# ---------------------------------------------------------------- waitlist and invites

def test_waitlist_records_sign_ups_in_order(store):
    assert store.join_waitlist("first@example.com", "student") == 1
    assert store.join_waitlist("second@example.com") == 2
    with pytest.raises(CommunityError, match="already on the waitlist"):
        store.join_waitlist("FIRST@example.com")
    with pytest.raises(CommunityError, match="e-mail address"):
        store.join_waitlist("not-an-address")
    rows = store.waitlist()
    assert [r["email"] for r in rows] == ["first@example.com", "second@example.com"]
    assert rows[0]["note"] == "student" and rows[0]["invited_at"] is None


def test_invites_go_to_the_oldest_sign_ups_once(store):
    for i in range(3):
        store.join_waitlist(f"p{i}@example.com")
    first = store.issue_invites(2)
    assert [e for e, _ in first] == ["p0@example.com", "p1@example.com"]
    second = store.issue_invites(5)
    assert [e for e, _ in second] == ["p2@example.com"]
    assert store.issue_invites(5) == []
    code = first[0][1]
    assert len(code) == 14 and code.count("-") == 2
    assert set(code.replace("-", "")) <= set(cm.CODE_ALPHABET)
    assert not set("01OIL") & set(code)


def test_invite_code_is_single_use_and_stored_hashed(store, tmp_path):
    store.join_waitlist("p@example.com")
    [(_, code)] = store.issue_invites(1)
    assert code.replace("-", "").encode() not in (tmp_path / "c.sqlite").read_bytes()
    # Typed in lower case with spaces instead of dashes: still the same code.
    user = store.register("ana", PW, code.lower().replace("-", " "))
    with pytest.raises(CommunityError, match="already been used"):
        store.register("ben", PW, code)
    w = store.waitlist()[0]
    assert w["redeemed_at"] == "2026-12-22T09:00:00+00:00"
    assert user.username == "ana" and len(store.users()) == 1


def test_bad_missing_and_expired_codes(store, clock):
    with pytest.raises(CommunityError, match="invite code is needed"):
        store.register("ana", PW, "")
    with pytest.raises(CommunityError, match="not valid"):
        store.register("ana", PW, "AAAA-BBBB-CCCC")
    code = store.issue_code()
    clock.t = T0 + timedelta(days=30)
    with pytest.raises(CommunityError, match="expired"):
        store.register("ana", PW, code)
    assert store.users() == []


def test_taken_name_does_not_spend_the_code(store):
    _member(store, "ana")
    code = store.issue_code()
    with pytest.raises(CommunityError, match="taken"):
        store.register("Ana", PW, code)
    assert store.register("ben", PW, code).username == "ben"


def test_one_code_raced_by_many_registrations_makes_one_account(store):
    code = store.issue_code()
    results = []

    def go(i):
        try:
            store.register(f"user{i}", PW, code)
            results.append("ok")
        except CommunityError as e:
            results.append(str(e))
        except sqlite3.OperationalError as e:   # "database is locked" counts as refused
            results.append(str(e))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1
    assert len(store.users()) == 1


# ---------------------------------------------------------------- discussions and permissions

def test_signed_out_visitors_cannot_read_or_write(store):
    for call in (lambda: store.threads(None, "company", "AAPL"),
                 lambda: store.thread(None, 1),
                 lambda: store.create_thread(None, "company", "AAPL", "Title", "Body"),
                 lambda: store.reply(None, 1, "Body"),
                 lambda: store.edit_post(None, 1, "Body"),
                 lambda: store.remove_post(None, 1)):
        with pytest.raises(PermissionDenied, match="Sign in"):
            call()


def test_threads_attach_to_known_companies_and_filings_only(store):
    ana = _member(store, "ana")
    t1 = store.create_thread(ana, "company", "AAPL", "Services margin", "Services gross margin is high.")
    t2 = store.create_thread(ana, "filing", "0000320193-26-000026", "Risk factors", "Item 1A is long.")
    with pytest.raises(CommunityError, match="No company ZZZZ"):
        store.create_thread(ana, "company", "ZZZZ", "Title", "Body")
    with pytest.raises(CommunityError, match="No filing"):
        store.create_thread(ana, "filing", "0000000000-00-000000", "Title", "Body")
    with pytest.raises(CommunityError, match="company or a filing"):
        store.create_thread(ana, "person", "AAPL", "Title", "Body")
    with pytest.raises(CommunityError, match="3 to 120"):
        store.create_thread(ana, "company", "AAPL", "Hi", "Body")
    with pytest.raises(CommunityError, match="Write something"):
        store.create_thread(ana, "company", "AAPL", "Title", "   ")
    assert [t["id"] for t in store.threads(ana, "company", "AAPL")] == [t1]
    assert [t["id"] for t in store.threads(ana, "filing", "0000320193-26-000026")] == [t2]
    assert store.threads(ana, "company", "KO") == []


def test_only_the_author_edits(store, clock):
    ana, ben = _member(store, "ana"), _member(store, "ben")
    tid = store.create_thread(ana, "company", "AAPL", "Buybacks", "First version.")
    pid = store.thread(ana, tid)["posts"][0]["id"]
    with pytest.raises(PermissionDenied, match="Only the author can edit"):
        store.edit_post(ben, pid, "Changed by someone else.")
    clock.t = T0 + timedelta(minutes=5)
    store.edit_post(ana, pid, "Second version.")
    p = store.thread(ana, tid)["posts"][0]
    assert p["body"] == "Second version." and p["edited_at"] == "2026-12-22T09:05:00+00:00"
    assert p["can_edit"] and p["can_remove"]
    seen_by_ben = store.thread(ben, tid)["posts"][0]
    assert not seen_by_ben["can_edit"] and not seen_by_ben["can_remove"]


def test_author_or_moderator_removes_and_removed_posts_stay_removed(store):
    ana, ben, mod = _member(store, "ana"), _member(store, "ben"), _member(store, "mod")
    store.set_role("mod", "moderator")
    mod = store.authenticate("mod", PW)
    assert mod.is_moderator
    tid = store.create_thread(ana, "company", "KO", "Concentrate model", "Opening post.")
    r1 = store.reply(ben, tid, "A reply by ben.")
    r2 = store.reply(ben, tid, "Another reply by ben.")
    with pytest.raises(PermissionDenied, match="author or a moderator"):
        store.remove_post(ana, r1)                          # not her post, not a moderator
    store.remove_post(ben, r1)                              # his own
    store.remove_post(mod, r2)                              # a moderator's removal
    posts = store.thread(ana, tid)["posts"]
    assert [p["removed_by"] for p in posts] == [None, "author", "moderator"]
    assert posts[1]["body"] == "" and posts[2]["body"] == ""
    with pytest.raises(PermissionDenied):
        store.edit_post(ben, r1, "Bring it back.")
    with pytest.raises(PermissionDenied):
        store.remove_post(ben, r1)
    # A moderator may remove, never edit, someone else's post.
    with pytest.raises(PermissionDenied, match="Only the author can edit"):
        store.edit_post(mod, posts[0]["id"], "Rewritten by a moderator.")
    assert [t["posts"] for t in store.threads(ana, "company", "KO")] == [3]


def test_reply_to_missing_thread_and_edit_missing_post(store):
    ana = _member(store, "ana")
    with pytest.raises(CommunityError, match="thread does not exist"):
        store.reply(ana, 99, "Hello there.")
    with pytest.raises(CommunityError, match="post does not exist"):
        store.edit_post(ana, 99, "Hello there.")
    with pytest.raises(CommunityError, match="at most 5000"):
        store.reply(ana, store.create_thread(ana, "company", "AAPL", "Long", "ok"), "x" * 5001)


def test_roles_are_set_only_to_known_values(store):
    _member(store, "ana")
    with pytest.raises(CommunityError):
        store.set_role("ana", "admin")
    with pytest.raises(CommunityError, match="No user"):
        store.set_role("nobody", "moderator")


def test_warehouse_targets(wh):
    check = cm.warehouse_targets(wh)
    assert check("company", "AAPL") and not check("company", "ZZZZ")
    assert check("filing", "0000320193-26-000026")
    assert not check("filing", "AAPL")


def test_command_line_issues_codes_and_lists_the_waitlist(tmp_path, monkeypatch, capsys):
    from equity_desk import config
    monkeypatch.setattr(config, "COMMUNITY_DB", tmp_path / "cli.sqlite")
    s = CommunityStore(tmp_path / "cli.sqlite")
    s.join_waitlist("p@example.com")
    cm.main(["invite", "--count", "3"])
    out = capsys.readouterr().out
    assert "p@example.com  " in out and "1 code(s) issued" in out
    cm.main(["waitlist"])
    assert "invited" in capsys.readouterr().out


def test_the_module_has_no_way_to_send_anything():
    # The README says the data stays local: no network or mail library is imported.
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(cm))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not imported & {"socket", "smtplib", "urllib", "http", "requests", "email", "ssl"}
