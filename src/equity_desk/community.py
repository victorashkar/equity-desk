"""Local accounts, discussion threads on companies and filings, and the
private-beta waitlist with single-use invite codes.

Everything lives in one SQLite file (config.COMMUNITY_DB), apart from the
warehouse, like the watchlists and the research memory. Nothing here talks to
the network: no e-mail is sent, and invite codes are printed by the command
line for the person running the app to hand out themselves.

Passwords
    PBKDF2-HMAC-SHA256 (RFC 8018) with a random 16-byte salt per account and
    600,000 iterations, the figure OWASP's password storage cheat sheet gives
    for this function. The salt, the iteration count and the 32-byte result are
    stored; the password itself never is. Checking a password recomputes the
    hash with the stored salt and count and compares in constant time
    (hmac.compare_digest), so a later change of the default still accepts old
    accounts.

Sessions
    Signing in creates a random 256-bit token (secrets.token_urlsafe). The
    browser keeps the token in an HttpOnly cookie; the file keeps only its
    SHA-256, so a copy of the file cannot be replayed as a session. A session
    ends after SESSION_DAYS days or when the user signs out.

Invites
    A waitlist sign-up records an e-mail address and the date. The operator
    issues codes to the oldest sign-ups first (`python -m equity_desk.community
    invite`). A code is 12 characters from a 31-letter alphabet without 0/O,
    1/I/L (about 59 bits), stored as its SHA-256, valid for INVITE_DAYS days
    and spent by a single UPDATE ... WHERE redeemed_at IS NULL, so two
    registrations cannot both use it. The account and the redemption are one
    transaction: a refused registration (name taken, weak password) leaves the
    code unspent.

Permissions
    Reading and writing discussions need a signed-in account (the beta is
    private). Only the author may edit a post. The author or a moderator may
    remove one; removal keeps the row and the thread's order but blanks the
    text and says who removed it. Removed posts cannot be edited. A moderator
    is made from the command line, never from the app.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

PBKDF2_ITERATIONS = 600_000
SALT_BYTES = 16
HASH_BYTES = 32
SESSION_DAYS = 14
INVITE_DAYS = 30
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L
CODE_LENGTH = 12

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 256
MAX_TITLE, MAX_BODY = 120, 5000
TARGET_KINDS = ("company", "filing")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_salt       BLOB NOT NULL,
    pw_iterations INTEGER NOT NULL,
    pw_hash       BLOB NOT NULL,
    role          TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'moderator')),
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_sha256 TEXT PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS waitlist (
    id         INTEGER PRIMARY KEY,
    email      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    note       TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
    id          INTEGER PRIMARY KEY,
    code_sha256 TEXT NOT NULL UNIQUE,
    waitlist_id INTEGER REFERENCES waitlist(id),
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    redeemed_at TEXT,
    redeemed_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS threads (
    id          INTEGER PRIMARY KEY,
    target_kind TEXT NOT NULL CHECK (target_kind IN ('company', 'filing')),
    target_id   TEXT NOT NULL,
    title       TEXT NOT NULL,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS threads_target ON threads(target_kind, target_id);
CREATE TABLE IF NOT EXISTS posts (
    id         INTEGER PRIMARY KEY,
    thread_id  INTEGER NOT NULL REFERENCES threads(id),
    user_id    INTEGER NOT NULL REFERENCES users(id),
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    edited_at  TEXT,
    removed_at TEXT,
    removed_by TEXT CHECK (removed_by IN ('author', 'moderator'))
);
"""


class CommunityError(ValueError):
    """A request the rules refuse; the message is shown to the user as is."""


class PermissionDenied(CommunityError):
    pass


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str

    @property
    def is_moderator(self) -> bool:
        return self.role == "moderator"


# ---------------------------------------------------------------- hashing

def hash_password(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """PBKDF2-HMAC-SHA256 of the UTF-8 password, 32 bytes."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, HASH_BYTES)


def verify_password(password: str, salt: bytes, iterations: int, expected: bytes) -> bool:
    return hmac.compare_digest(hash_password(password, salt, iterations), expected)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalise_code(code: str) -> str:
    """Upper case, without the dashes and spaces people type or paste."""
    return re.sub(r"[\s-]", "", code or "").upper()


def format_code(raw: str) -> str:
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CommunityStore:
    """Accounts, sessions, waitlist, invites and discussions in one SQLite file.

    `targets` checks that a thread's company ticker or filing accession exists
    in the warehouse: a function (kind, id) -> bool. `now` is the clock, so
    tests can move time forward to expire sessions and invites."""

    def __init__(self, path: Path | str, targets: Callable[[str, str], bool] | None = None,
                 iterations: int = PBKDF2_ITERATIONS, now: Callable[[], datetime] = _utcnow):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.targets = targets
        self.iterations = iterations
        self.now = now
        with self._connect() as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        # One short-lived connection per call: Dash callbacks run on several
        # threads, and SQLite connections must not cross threads.
        con = sqlite3.connect(self.path, isolation_level=None)
        con.execute("PRAGMA foreign_keys = ON")
        con.row_factory = sqlite3.Row
        return con

    # ------------------------------------------------------------ accounts

    @staticmethod
    def check_new_credentials(username: str, password: str) -> None:
        if not USERNAME_RE.match(username or ""):
            raise CommunityError("A user name is 3 to 30 letters, digits, dots, dashes or underscores.")
        if not (MIN_PASSWORD <= len(password or "") <= MAX_PASSWORD):
            raise CommunityError(f"A password needs {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
        if password.lower() == username.lower():
            raise CommunityError("The password cannot be the user name.")

    def register(self, username: str, password: str, invite_code: str) -> User:
        """Create an account with a valid unspent invite code, spending it."""
        username = (username or "").strip()
        self.check_new_credentials(username, password)
        code = normalise_code(invite_code)
        if not code:
            raise CommunityError("An invite code is needed during the private beta.")
        salt = secrets.token_bytes(SALT_BYTES)
        digest = hash_password(password, salt, self.iterations)
        now = _iso(self.now())
        with closing(self._connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                invite = con.execute("SELECT id, expires_at, redeemed_at FROM invites "
                                     "WHERE code_sha256 = ?", [sha256_hex(code)]).fetchone()
                if invite is None:
                    raise CommunityError("That invite code is not valid.")
                if invite["redeemed_at"] is not None:
                    raise CommunityError("That invite code has already been used.")
                if invite["expires_at"] <= now:
                    raise CommunityError("That invite code has expired.")
                try:
                    cur = con.execute(
                        "INSERT INTO users (username, pw_salt, pw_iterations, pw_hash, created_at) "
                        "VALUES (?, ?, ?, ?, ?)", [username, salt, self.iterations, digest, now])
                except sqlite3.IntegrityError:
                    raise CommunityError(f"The user name {username} is taken.") from None
                user_id = cur.lastrowid
                spent = con.execute("UPDATE invites SET redeemed_at = ?, redeemed_by = ? "
                                    "WHERE id = ? AND redeemed_at IS NULL",
                                    [now, user_id, invite["id"]]).rowcount
                if spent != 1:
                    raise CommunityError("That invite code has already been used.")
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        return User(user_id, username, "member")

    def authenticate(self, username: str, password: str) -> User:
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM users WHERE username = ?", [(username or "").strip()]).fetchone()
        if row is None:
            # Spend the same time as a real check so timing does not reveal
            # which user names exist.
            hash_password(password or "", b"\0" * SALT_BYTES, self.iterations)
            raise CommunityError("Wrong user name or password.")
        if not verify_password(password or "", row["pw_salt"], row["pw_iterations"], row["pw_hash"]):
            raise CommunityError("Wrong user name or password.")
        return User(row["id"], row["username"], row["role"])

    def set_role(self, username: str, role: str) -> None:
        if role not in ("member", "moderator"):
            raise CommunityError("A role is member or moderator.")
        with closing(self._connect()) as con:
            if con.execute("UPDATE users SET role = ? WHERE username = ?", [role, username]).rowcount != 1:
                raise CommunityError(f"No user {username}.")

    def users(self) -> list[dict]:
        with closing(self._connect()) as con:
            return [dict(r) for r in con.execute(
                "SELECT id, username, role, created_at FROM users ORDER BY id")]

    # ------------------------------------------------------------ sessions

    def sign_in(self, username: str, password: str) -> tuple[str, User]:
        """Check the password and open a session; returns (token, user)."""
        user = self.authenticate(username, password)
        token = secrets.token_urlsafe(32)
        now = self.now()
        with closing(self._connect()) as con:
            con.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                        [sha256_hex(token), user.id, _iso(now), _iso(now + timedelta(days=SESSION_DAYS))])
        return token, user

    def session_user(self, token: str | None) -> User | None:
        """The signed-in user for a session token, or None when it is unknown,
        signed out or expired."""
        if not token:
            return None
        with closing(self._connect()) as con:
            row = con.execute(
                "SELECT u.id, u.username, u.role, s.expires_at FROM sessions s "
                "JOIN users u ON u.id = s.user_id WHERE s.token_sha256 = ?", [sha256_hex(token)]).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= _iso(self.now()):
                con.execute("DELETE FROM sessions WHERE token_sha256 = ?", [sha256_hex(token)])
                return None
        return User(row["id"], row["username"], row["role"])

    def sign_out(self, token: str | None) -> None:
        if token:
            with closing(self._connect()) as con:
                con.execute("DELETE FROM sessions WHERE token_sha256 = ?", [sha256_hex(token)])

    # ------------------------------------------------------------ waitlist and invites

    def join_waitlist(self, email: str, note: str | None = None) -> int:
        """Record a sign-up; returns its place in the queue (1 = first)."""
        email = (email or "").strip()
        if not EMAIL_RE.match(email) or len(email) > 254:
            raise CommunityError("That does not look like an e-mail address.")
        note = (note or "").strip()[:280] or None
        with closing(self._connect()) as con:
            try:
                cur = con.execute("INSERT INTO waitlist (email, note, created_at) VALUES (?, ?, ?)",
                                  [email, note, _iso(self.now())])
            except sqlite3.IntegrityError:
                raise CommunityError("That address is already on the waitlist.") from None
            return con.execute("SELECT COUNT(*) FROM waitlist WHERE id <= ?", [cur.lastrowid]).fetchone()[0]

    def waitlist(self) -> list[dict]:
        """Every sign-up in order, with whether it has a code and whether it was used."""
        with closing(self._connect()) as con:
            return [dict(r) for r in con.execute("""
                SELECT w.id, w.email, w.note, w.created_at, i.created_at AS invited_at,
                       i.redeemed_at
                FROM waitlist w LEFT JOIN invites i ON i.waitlist_id = w.id
                ORDER BY w.id""")]

    def _new_code(self, con: sqlite3.Connection, waitlist_id: int | None) -> str:
        now = self.now()
        while True:
            raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
            try:
                con.execute("INSERT INTO invites (code_sha256, waitlist_id, created_at, expires_at) "
                            "VALUES (?, ?, ?, ?)",
                            [sha256_hex(raw), waitlist_id, _iso(now), _iso(now + timedelta(days=INVITE_DAYS))])
                return format_code(raw)
            except sqlite3.IntegrityError:   # a repeat of an earlier code: draw again
                continue

    def issue_invites(self, count: int) -> list[tuple[str, str]]:
        """Codes for the `count` oldest sign-ups without one, as (email, code).
        The codes are returned once and only their hashes are kept."""
        out = []
        with closing(self._connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                rows = con.execute("SELECT id, email FROM waitlist WHERE id NOT IN "
                                   "(SELECT waitlist_id FROM invites WHERE waitlist_id IS NOT NULL) "
                                   "ORDER BY id LIMIT ?", [max(0, int(count))]).fetchall()
                for r in rows:
                    out.append((r["email"], self._new_code(con, r["id"])))
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        return out

    def issue_code(self) -> str:
        """One code not tied to a sign-up (for the operator's own first account)."""
        with closing(self._connect()) as con:
            return self._new_code(con, None)

    # ------------------------------------------------------------ discussions

    def _require(self, user: User | None) -> User:
        if user is None:
            raise PermissionDenied("Sign in to read and write discussions during the private beta.")
        return user

    def _check_target(self, kind: str, target_id: str) -> None:
        if kind not in TARGET_KINDS:
            raise CommunityError("A discussion is about a company or a filing.")
        if not target_id or (self.targets is not None and not self.targets(kind, target_id)):
            raise CommunityError(f"No {kind} {target_id} in the stored data.")

    @staticmethod
    def _clean_body(body: str | None) -> str:
        body = (body or "").strip()
        if not body:
            raise CommunityError("Write something first.")
        if len(body) > MAX_BODY:
            raise CommunityError(f"A post is at most {MAX_BODY} characters.")
        return body

    def create_thread(self, user: User | None, kind: str, target_id: str, title: str, body: str) -> int:
        user = self._require(user)
        self._check_target(kind, target_id)
        title = (title or "").strip()
        if not (3 <= len(title) <= MAX_TITLE):
            raise CommunityError(f"A title is 3 to {MAX_TITLE} characters.")
        body = self._clean_body(body)
        now = _iso(self.now())
        with closing(self._connect()) as con:
            con.execute("BEGIN")
            tid = con.execute("INSERT INTO threads (target_kind, target_id, title, user_id, created_at) "
                              "VALUES (?, ?, ?, ?, ?)", [kind, target_id, title, user.id, now]).lastrowid
            con.execute("INSERT INTO posts (thread_id, user_id, body, created_at) VALUES (?, ?, ?, ?)",
                        [tid, user.id, body, now])
            con.execute("COMMIT")
        return tid

    def reply(self, user: User | None, thread_id: int, body: str) -> int:
        user = self._require(user)
        body = self._clean_body(body)
        with closing(self._connect()) as con:
            if con.execute("SELECT 1 FROM threads WHERE id = ?", [thread_id]).fetchone() is None:
                raise CommunityError("That thread does not exist.")
            return con.execute("INSERT INTO posts (thread_id, user_id, body, created_at) VALUES (?, ?, ?, ?)",
                               [thread_id, user.id, body, _iso(self.now())]).lastrowid

    def _post(self, con, post_id: int) -> sqlite3.Row:
        row = con.execute("SELECT * FROM posts WHERE id = ?", [post_id]).fetchone()
        if row is None:
            raise CommunityError("That post does not exist.")
        return row

    @staticmethod
    def can_edit(user: User | None, post: dict) -> bool:
        return user is not None and post["user_id"] == user.id and post["removed_at"] is None

    @staticmethod
    def can_remove(user: User | None, post: dict) -> bool:
        return (user is not None and post["removed_at"] is None
                and (post["user_id"] == user.id or user.is_moderator))

    def edit_post(self, user: User | None, post_id: int, body: str) -> None:
        user = self._require(user)
        body = self._clean_body(body)
        with closing(self._connect()) as con:
            post = dict(self._post(con, post_id))
            if not self.can_edit(user, post):
                raise PermissionDenied("Only the author can edit a post, and not after it is removed.")
            con.execute("UPDATE posts SET body = ?, edited_at = ? WHERE id = ?",
                        [body, _iso(self.now()), post_id])

    def remove_post(self, user: User | None, post_id: int) -> None:
        user = self._require(user)
        with closing(self._connect()) as con:
            post = dict(self._post(con, post_id))
            if not self.can_remove(user, post):
                raise PermissionDenied("Only the author or a moderator can remove a post.")
            by = "author" if post["user_id"] == user.id else "moderator"
            con.execute("UPDATE posts SET body = '', removed_at = ?, removed_by = ? WHERE id = ?",
                        [_iso(self.now()), by, post_id])

    def threads(self, user: User | None, kind: str, target_id: str) -> list[dict]:
        """Threads about one company or filing, newest activity first."""
        self._require(user)
        with closing(self._connect()) as con:
            return [dict(r) for r in con.execute("""
                SELECT t.id, t.title, t.created_at, u.username AS author,
                       COUNT(p.id) AS posts, MAX(p.created_at) AS last_post
                FROM threads t JOIN users u ON u.id = t.user_id
                LEFT JOIN posts p ON p.thread_id = t.id
                WHERE t.target_kind = ? AND t.target_id = ?
                GROUP BY t.id ORDER BY last_post DESC, t.id DESC""", [kind, target_id])]

    def thread(self, user: User | None, thread_id: int) -> dict:
        """A thread and its posts in order, each with what `user` may do to it."""
        self._require(user)
        with closing(self._connect()) as con:
            t = con.execute("SELECT t.*, u.username AS author FROM threads t JOIN users u "
                            "ON u.id = t.user_id WHERE t.id = ?", [thread_id]).fetchone()
            if t is None:
                raise CommunityError("That thread does not exist.")
            posts = [dict(r) for r in con.execute(
                "SELECT p.*, u.username AS author FROM posts p JOIN users u ON u.id = p.user_id "
                "WHERE p.thread_id = ? ORDER BY p.id", [thread_id])]
        for p in posts:
            p["can_edit"] = self.can_edit(user, p)
            p["can_remove"] = self.can_remove(user, p)
        return {**dict(t), "posts": posts}

    def counts(self) -> dict[str, int]:
        with closing(self._connect()) as con:
            return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("users", "waitlist", "invites", "threads", "posts")}


def warehouse_targets(con) -> Callable[[str, str], bool]:
    """A target check against the warehouse's companies and filings."""
    tickers = {r[0] for r in con.execute("SELECT ticker FROM raw.companies").fetchall()}
    accessions = {r[0] for r in con.execute("SELECT accession FROM raw.filings").fetchall()}
    return lambda kind, tid: tid in (tickers if kind == "company" else accessions)


def main(argv: Iterable[str] | None = None) -> None:
    from . import config
    ap = argparse.ArgumentParser(
        description="Operate the local private beta: list the waitlist, issue invite codes, "
                    "make moderators. Nothing is sent anywhere; hand the codes out yourself.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("waitlist", help="list sign-ups in order")
    inv = sub.add_parser("invite", help="issue codes to the oldest sign-ups without one")
    inv.add_argument("--count", type=int, default=1)
    sub.add_parser("code", help="issue one code not tied to a sign-up")
    role = sub.add_parser("role", help="set a user's role")
    role.add_argument("username")
    role.add_argument("role", choices=["member", "moderator"])
    sub.add_parser("stats", help="row counts")
    args = ap.parse_args(list(argv) if argv is not None else None)
    store = CommunityStore(config.COMMUNITY_DB)
    if args.cmd == "waitlist":
        for i, w in enumerate(store.waitlist(), 1):
            state = ("used " + w["redeemed_at"]) if w["redeemed_at"] else \
                ("invited " + w["invited_at"]) if w["invited_at"] else "waiting"
            print(f"{i:>4}  {w['created_at']}  {w['email']}  {state}")
    elif args.cmd == "invite":
        issued = store.issue_invites(args.count)
        for email, code in issued:
            print(f"{email}  {code}")
        print(f"{len(issued)} code(s) issued; they are shown only now. Valid {INVITE_DAYS} days.")
    elif args.cmd == "code":
        print(store.issue_code())
    elif args.cmd == "role":
        store.set_role(args.username, args.role)
        print(f"{args.username} is now a {args.role}.")
    else:
        print(store.counts())


if __name__ == "__main__":
    main()
