"""The sealed part of each price history, and the record of who looked.

The last quarter of a symbol's closes (rules_backtest.HOLDOUT_SHARE) plays no
part while a rule is being chosen. It is read only by `open_holdout`, for one
locked rule, and in this order:

  1. the rule must have a result before the holdout, else nothing is opened;
  2. the opening is written to the rule log: symbol, rule, settings, date;
  3. only then are the sealed prices read, and the rule runs on them.

If step 2 fails, step 3 does not happen, so there is no look without a record.
Prices are unseen once. Every later opening on the same symbol, with any rule,
returns the earlier ones and is labelled as no longer unseen: whoever picks a
second rule after seeing how the first one did has used the holdout to choose.

The run starts at the last close before the holdout with $10,000 in cash, so
the first trade can be filled at the first sealed open. The indicators keep
their earlier history. The rule is one setting, fixed beforehand, so its
deflated Sharpe ratio is the probabilistic one against zero (chance.py).

The rule log is a SQLite file of the user's (config.RULE_LOG_DB), never
committed and never sent anywhere. It also counts the settings tried on each
symbol before the holdout, which the deflated Sharpe ratio needs. It knows only
what was tried in this app, and the price chart draws every stored close: the
seal covers the test, not what the reader already knows about the company.

Two more tables hold the ideas written as a sentence (rule_loop.py): one row an
idea and one a version, with what the critic changed. The versions table takes
the numbers 1 to 4 only, so a fourth rewrite cannot be stored. Every version is
a setting tried as well.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from . import chance
from . import rule_text as rt
from . import rules_backtest as rb

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings_tried (
    symbol   TEXT NOT NULL,
    setting  TEXT NOT NULL,           -- rule, period and settings as JSON
    sharpe   REAL NOT NULL,           -- a day, before the holdout
    first_at TEXT NOT NULL,
    PRIMARY KEY (symbol, setting)
);
CREATE TABLE IF NOT EXISTS holdout_openings (
    id        INTEGER PRIMARY KEY,
    symbol    TEXT NOT NULL,
    rule      TEXT NOT NULL,
    settings  TEXT NOT NULL,
    opened_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ideas (
    id         INTEGER PRIMARY KEY,
    symbol     TEXT NOT NULL,
    period     TEXT NOT NULL,
    through    TEXT NOT NULL,         -- the last close before the holdout
    status     TEXT NOT NULL CHECK (status IN ('testing', 'surviving', 'dropped')),
    ended_by   TEXT,                  -- the check that ended a dropped idea
    reason     TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idea_versions (
    idea     INTEGER NOT NULL REFERENCES ideas (id),
    number   INTEGER NOT NULL CHECK (number BETWEEN 1 AND 4),   -- the first and three rewrites
    setting  TEXT NOT NULL,           -- as in settings_tried
    record   TEXT NOT NULL,           -- rule_loop.Version as JSON
    PRIMARY KEY (idea, number)
);
"""


@dataclass(frozen=True)
class Opening:
    symbol: str
    rule: str
    settings: rb.Settings
    opened_on: date


def setting_key(rule: str | rb.Rule, settings: rb.Settings, period: str) -> str:
    """One text per distinct setting. The RSI levels count only for the RSI
    rule. One of the four fixed rules written as a sentence is that rule."""
    chosen = rb.rule_of(rule)
    key, levels = chosen.key, {}
    if chosen.logic is not None:
        key, levels = as_fixed(chosen.logic) or (key, {})
    values = {k: float(v) for k, v in {**asdict(settings), **levels}.items()
              if key == "rsi" or not k.startswith("rsi_")}
    return json.dumps({"rule": key, "period": period, **values}, sort_keys=True)


def as_fixed(logic: rt.Logic) -> tuple[str, dict[str, float]] | None:
    """(key, RSI levels) of the fixed rule a sentence states, if it states one."""
    low, high = (p.conds[0].right for p in (logic.buy, logic.sell))
    for key, text in rb.AS_SENTENCES.items():
        levels = {"low": low, "high": high} if key == "rsi" else {}
        if any(not isinstance(v, float) or v <= 0 for v in levels.values()):
            continue
        if rt.parse(text.format(**levels)) == logic:
            return key, {f"rsi_{k}": v for k, v in levels.items()}
    return None


class RuleLog:
    """The settings tried and the holdouts opened. Each call opens its own
    connection, so the app's callback threads can share a log."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def try_setting(self, r: rb.Result, idle: float | None = None) -> list[float]:
        """Record a result before the holdout; the daily Sharpe ratio of every
        distinct setting tried on its symbol so far, this one included. A
        result without a trade has no Sharpe ratio and is not counted, unless
        `idle` gives the one to count it with."""
        sharpe = chance.sharpe_of(r)
        sharpe = idle if sharpe is None else sharpe
        with closing(self._connect()) as con, con:
            if sharpe is not None:
                con.execute(
                    "INSERT INTO settings_tried VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (symbol, setting) DO UPDATE SET sharpe = excluded.sharpe",
                    [r.symbol, setting_key(r.rule, r.settings, r.period), sharpe,
                     datetime.now().isoformat(timespec="seconds")])
            return [v for v, in con.execute(
                "SELECT sharpe FROM settings_tried WHERE symbol = ? ORDER BY rowid", [r.symbol])]

    def openings(self, symbol: str) -> list[Opening]:
        """Oldest first."""
        with closing(self._connect()) as con:
            return [Opening(s, rule, rb.Settings(**json.loads(text)), date.fromisoformat(day))
                    for s, rule, text, day in con.execute(
                        "SELECT symbol, rule, settings, opened_on FROM holdout_openings "
                        "WHERE symbol = ? ORDER BY id", [symbol])]

    def record_opening(self, o: Opening) -> None:
        with closing(self._connect()) as con, con:
            con.execute("INSERT INTO holdout_openings (symbol, rule, settings, opened_on) "
                        "VALUES (?, ?, ?, ?)", [o.symbol, o.rule, json.dumps(asdict(o.settings)),
                                                o.opened_on.isoformat()])

    # -- the ideas (rule_loop.py)

    def start_idea(self, symbol: str, period: str, through: date) -> int:
        with closing(self._connect()) as con, con:
            return con.execute(
                "INSERT INTO ideas (symbol, period, through, status, started_at) "
                "VALUES (?, ?, ?, 'testing', ?)",
                [symbol, period, through.isoformat(),
                 datetime.now().isoformat(timespec="seconds")]).lastrowid

    def add_version(self, idea: int, number: int, setting: str, record: dict) -> None:
        with closing(self._connect()) as con, con:
            con.execute("INSERT INTO idea_versions VALUES (?, ?, ?, ?)",
                        [idea, number, setting, json.dumps(record)])

    def end_idea(self, idea: int, status: str, ended_by: str | None, reason: str) -> None:
        with closing(self._connect()) as con, con:
            con.execute("UPDATE ideas SET status = ?, ended_by = ?, reason = ? WHERE id = ?",
                        [status, ended_by, reason, idea])

    def ideas(self) -> list[dict]:
        """Every idea, the latest first, with its versions' records in order."""
        with closing(self._connect()) as con:
            con.row_factory = sqlite3.Row
            out = [dict(r) for r in con.execute("SELECT * FROM ideas ORDER BY id DESC")]
            for idea in out:
                idea["versions"] = [json.loads(text) for text, in con.execute(
                    "SELECT record FROM idea_versions WHERE idea = ? ORDER BY number", [idea["id"]])]
            return out

    def idea_with(self, symbol: str, setting: str, through: date) -> tuple[int, int] | None:
        """(idea, version) that already ran this setting on these closes."""
        with closing(self._connect()) as con:
            return con.execute(
                "SELECT i.id, v.number FROM idea_versions v JOIN ideas i ON i.id = v.idea "
                "WHERE i.symbol = ? AND v.setting = ? AND i.through = ? ORDER BY i.id LIMIT 1",
                [symbol, setting, through.isoformat()]).fetchone()


@dataclass(frozen=True)
class Look:
    """What an opening showed."""
    result: rb.Result
    earlier: list[Opening]                # openings of the symbol before this one
    chance: chance.Chance | None          # None when the rule made no trade
    verdict: chance.Verdict | None

    @property
    def unseen(self) -> bool:
        return not self.earlier


def open_holdout(con, log: RuleLog, symbol: str, rule: str | rb.Rule, settings: rb.Settings,
                 today: date | None = None) -> Look | str:
    """Lock the rule, record the opening, then run the rule on the sealed
    closes. The reason, and no opening, when the rule has no result before them."""
    before = rb.run(con, symbol, rule, settings)
    if before.problem:
        return before.problem
    chosen, earlier = rb.rule_of(rule), log.openings(symbol)
    log.record_opening(Opening(symbol, chosen.key, settings, today or date.today()))
    bars, dividends = rb.load_all(con, symbol)
    start = rb.open_closes(len(bars)) - 1
    r = rb.simulate(bars, dividends, rb.signals(bars, chosen, settings), settings, start)
    r.symbol, r.rule, r.period = symbol, chosen, "holdout"
    c = chance.place(bars, dividends, r)
    return Look(r, earlier, c, c and chance.judge(c))
