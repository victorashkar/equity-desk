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
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from . import chance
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
"""


@dataclass(frozen=True)
class Opening:
    symbol: str
    rule: str
    settings: rb.Settings                 # or the settings of the test that keeps the log
    opened_on: date


def setting_key(rule: str, settings: rb.Settings, period: str) -> str:
    """One text per distinct setting. The RSI levels count only for the RSI rule."""
    values = {k: float(v) for k, v in asdict(settings).items()
              if rule == "rsi" or not k.startswith("rsi_")}
    return json.dumps({"rule": rule, "period": period, **values}, sort_keys=True)


class RuleLog:
    """The settings tried and the holdouts opened. Each call opens its own
    connection, so the app's callback threads can share a log."""

    settings_type = rb.Settings           # what an opening's settings are read back as

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con:
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def try_setting(self, r: rb.Result) -> list[float]:
        """Record a result before the holdout; the daily Sharpe ratio of every
        distinct setting tried on its symbol so far, this one included. A
        result without a trade has no Sharpe ratio and is not counted."""
        return self.note(r.symbol, setting_key(r.rule.key, r.settings, r.period), chance.sharpe_of(r))

    def note(self, symbol: str, key: str, sharpe: float | None) -> list[float]:
        """The same for any test: `key` is one text per distinct setting."""
        with closing(self._connect()) as con, con:
            if sharpe is not None:
                con.execute(
                    "INSERT INTO settings_tried VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (symbol, setting) DO UPDATE SET sharpe = excluded.sharpe",
                    [symbol, key, sharpe,
                     datetime.now().isoformat(timespec="seconds")])
            return [v for v, in con.execute(
                "SELECT sharpe FROM settings_tried WHERE symbol = ? ORDER BY rowid", [symbol])]

    def openings(self, symbol: str) -> list[Opening]:
        """Oldest first."""
        with closing(self._connect()) as con:
            return [Opening(s, rule, self.settings_type(**json.loads(text)), date.fromisoformat(day))
                    for s, rule, text, day in con.execute(
                        "SELECT symbol, rule, settings, opened_on FROM holdout_openings "
                        "WHERE symbol = ? ORDER BY id", [symbol])]

    def record_opening(self, o: Opening) -> None:
        with closing(self._connect()) as con, con:
            con.execute("INSERT INTO holdout_openings (symbol, rule, settings, opened_on) "
                        "VALUES (?, ?, ?, ?)", [o.symbol, o.rule, json.dumps(asdict(o.settings)),
                                                o.opened_on.isoformat()])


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


def open_holdout(con, log: RuleLog, symbol: str, rule: str, settings: rb.Settings,
                 today: date | None = None) -> Look | str:
    """Lock the rule, record the opening, then run the rule on the sealed
    closes. The reason, and no opening, when the rule has no result before them."""
    before = rb.run(con, symbol, rule, settings)
    if before.problem:
        return before.problem
    earlier = log.openings(symbol)
    log.record_opening(Opening(symbol, rule, settings, today or date.today()))
    bars, dividends = rb.load_all(con, symbol)
    start = rb.open_closes(len(bars)) - 1
    r = rb.simulate(bars, dividends, rb.signals(bars, rb.RULES[rule], settings), settings, start)
    r.symbol, r.rule, r.period = symbol, rb.RULES[rule], "holdout"
    c = chance.place(bars, dividends, r)
    return Look(r, earlier, c, c and chance.judge(c))
