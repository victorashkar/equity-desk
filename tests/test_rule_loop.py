"""The skeptic, the critic and the loop of at most three rewrites
(rule_loop.py), its record in the rule log (holdout.py) and its part of the
section (views/written_rule.py)."""

from __future__ import annotations

import json
import re
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from multiprocessing import get_context
from pathlib import Path

import duckdb
import pytest

from equity_desk import chance as ch
from equity_desk import holdout as ho
from equity_desk import rule_loop as loop
from equity_desk import rule_text as rt
from equity_desk import rules_backtest as rb
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import chance as chance_view
from equity_desk.views import rules_backtest as rbv
from equity_desk.views import written_rule as view

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "results" / "rule_loop.json"


def cond(text: str) -> rt.Cond:
    """One condition, read by the grammar."""
    return rt.parse(f"buy when {text}, sell when the close is below the 249-day average").buy.conds[0]


# ------------------------------------------------------------------ the skeptic, by hand

def _result(profits: list[float], final: float, hold: float) -> rb.Result:
    """A result with these trade profits and ends."""
    day = date(2020, 1, 1)
    trades = [rb.Trade(i + 1, day, (0.0, 0.0), 1, 1, 1, day + timedelta(i), 1, 1, False, 1, 100.0, 0.0,
                       exit_value=100.0 + p) for i, p in enumerate(profits)]
    return rb.Result("KO", rb.RULES["sma"], rb.Settings(), "all", trades=trades, days=[
        rb.Day(day, 10_000, 0, 10_000, 0, 10_000, 0), rb.Day(day, final, 0, final, 0, hold, 0)])


def _verdict(passes: bool, stress: bool) -> tuple[ch.Chance, ch.Verdict]:
    import numpy as np
    placed = ch.Placed(10, ch.Moments(0.1, 100, 0, 3), np.zeros(1000), np.zeros(1000))
    return ch.Chance(None, placed, replace(placed, cost_bps=20), None, 1, 1), ch.Verdict(
        2, 0.0, 0.96, 0.95, passes, stress)


def test_each_check_at_its_limit_by_hand():
    c, v = _verdict(True, True)
    thirty = _result([10.0] * 30, 10_300, 10_299.99)

    def failed(r, dear=thirty, c=c, v=v) -> list[str]:
        return [x.key for x in loop.questions(r, dear, c, v) if not x.passed]
    assert failed(thirty) == []
    assert failed(_result([10.0] * 29, 10_290, 10_000)) == [loop.TRADES]          # 29 are too few
    assert failed(_result([10.0] * 30, 10_300, 10_300)) == [loop.HOLD]            # a tie is no better
    assert failed(thirty, v=_verdict(False, True)[1]) == [loop.CHANCE]
    assert failed(thirty, v=_verdict(True, False)[1]) == [loop.COST]
    # At twice the cost it also has to end above buy and hold.
    assert failed(thirty, dear=_result([1.0] * 30, 10_030, 10_031)) == [loop.COST]
    # 290 of 580 is half and may be; 291 of 581 is more than half.
    assert failed(_result([290.0] + [10.0] * 29, 10_580, 10_000)) == []
    assert failed(_result([291.0] + [10.0] * 29, 10_581, 10_000)) == [loop.SINGLE]
    assert failed(_result([-10.0] * 30, 9_700, 9_000)) == [loop.SINGLE]           # nothing to share out
    nothing = _result([], 10_000, 11_000)
    assert failed(nothing, c=None, v=None) == [loop.TRADES, loop.HOLD, loop.CHANCE, loop.COST, loop.SINGLE]
    text = loop.questions(_result([291.0] + [10.0] * 29, 10_581, 10_000), thirty, c, v)[4].text
    assert "made $291.00 and all trades together $581.00, so it made 50.1%" in text


# ------------------------------------------------------------------ the critic's table, by hand

@pytest.mark.parametrize("old, way, new", [
    ("RSI is below 30", loop.QUICKER, "RSI is below 40"),
    ("RSI is below 30", loop.SLOWER, "RSI is below 20"),
    ("RSI is above 70", loop.QUICKER, "RSI is above 60"),
    ("RSI is above 70", loop.SLOWER, "RSI is above 80"),
    ("RSI is below 90", loop.QUICKER, None),
    ("RSI is above 85", loop.SLOWER, None),
    ("RSI rises above 50", loop.QUICKER, "RSI is above 50"),
    ("RSI rises above 50", loop.SLOWER, "RSI rises above 60"),
    ("the close is above the 100-day average", loop.QUICKER, "the close is above the 50-day average"),
    ("the close is above the 100-day average", loop.SLOWER, "the close is above the 200-day average"),
    ("the close is above the 200-day average", loop.SLOWER, None),              # 400 days is over 250
    ("the 20-day average is above the 50-day average", loop.QUICKER, "the 20-day average is above the 25-day average"),
    ("the 20-day average is above the 50-day average", loop.SLOWER, "the 20-day average is above the 100-day average"),
    ("the 50-day average is below the 20-day average", loop.SLOWER, "the 100-day average is below the 20-day average"),
    ("the 20-day average is above the 30-day average", loop.QUICKER, None),     # 15 days would turn it round
    ("the close is above the 3-day average", loop.QUICKER, None),
    ("MACD is above its signal", loop.SLOWER, "MACD is above zero"),
    ("MACD is above its signal", loop.QUICKER, None),
    ("MACD falls below zero", loop.SLOWER, None),
    ("MACD is below zero", loop.QUICKER, "MACD is below its signal"),
    ("the MACD histogram is above zero", loop.SLOWER, "MACD is above zero"),
    ("the close is below the lower Bollinger band", loop.QUICKER, "the close is below the middle Bollinger band"),
    ("the close is below the lower Bollinger band", loop.SLOWER, None),
    ("the close is above the middle Bollinger band", loop.SLOWER, "the close is above the upper Bollinger band"),
    ("the lower Bollinger band is above the close", loop.QUICKER, "the middle Bollinger band is above the close"),
    ("the ATR is below 3% of the close", loop.QUICKER, "the ATR is below 4% of the close"),
    ("the ATR is below 1% of the close", loop.SLOWER, None),
])
def test_one_step_of_the_table(old, way, new):
    assert loop.step(cond(old), way) == (cond(new) if new else None)


IDEA = ("buy when the close is above the 100-day average and RSI is below 40, "
        "sell when RSI is above 60 or MACD falls below its signal")


def _follow(wh, monkeypatch, failures: list[str]) -> loop.Idea:
    """IDEA on Coca-Cola with the skeptic's first failure in each round given."""
    answers = iter(failures)

    def told(r, dear, c, v):
        first = next(answers)
        return [loop.Check(k, k != first, "") for k in loop.LABELS]
    monkeypatch.setattr(loop, "questions", told)
    monkeypatch.setattr(ch, "place", lambda *a, **k: None)
    bars, dividends = rb.load(wh, "KO")
    return loop.pursue(bars, dividends, "KO", rt.parse(IDEA), rb.Settings(), "all", loop.memory_log())


def test_one_idea_followed_by_hand_through_every_failed_check(wh, monkeypatch):
    # On Coca-Cola the trend condition holds at more closes than RSI below 40,
    # and RSI above 60 at more than the crossing of the MACD (at single closes).
    bars, _ = rb.load(wh, "KO")
    first = rb.run(wh, "KO", rb.written(rt.parse(IDEA))).days[0].date
    held = loop.held_at(rt.parse(IDEA), bars, next(i for i, b in enumerate(bars) if b.date == first))
    assert held["buy", 0] > held["buy", 1] and held["sell", 0] > held["sell", 1]

    idea = _follow(wh, monkeypatch, [loop.TRADES, loop.HOLD, loop.CHANCE, loop.COST])
    # 1 too few trades: the rarer buy condition, RSI below 40, a step easier.
    # 2 no better than holding: the commoner sell condition, RSI above 60, a step harder.
    # 3 not told apart from chance: the commoner buy condition, the 100-day average, twice as long.
    assert [v.sentence for v in idea.versions] == [rt.sentence(rt.parse(t)) for t in (
        IDEA,
        IDEA.replace("below 40", "below 50"),
        IDEA.replace("below 40", "below 50").replace("above 60", "above 70"),
        IDEA.replace("below 40", "below 50").replace("above 60", "above 70").replace("100-day", "200-day"))]
    assert [(c.check, c.where, c.old, c.new) for v in idea.versions[1:] for c in [v.change]] == [
        (loop.TRADES, "buy condition", "the RSI(14) is below 40", "the RSI(14) is below 50"),
        (loop.HOLD, "sell condition", "the RSI(14) is above 60", "the RSI(14) is above 70"),
        (loop.CHANCE, "buy condition", "the close is above the 100-day average",
         "the close is above the 200-day average")]
    assert {v.settings for v in idea.versions} == {rb.Settings()}
    # The third rewrite fails too: that is the end, whatever the check.
    assert (idea.status, idea.ended_by) == (loop.DROPPED, loop.COST)
    assert idea.reason.startswith("Three rewrites are the most")

    # 4 fails at twice the cost: the stop, and the sentence stays.
    # 5 one trade earns most: the rarer sell condition, the crossing, becomes "is below".
    idea = _follow(wh, monkeypatch, [loop.COST, loop.SINGLE, loop.SINGLE, loop.SINGLE])
    a, b, c, d = idea.versions
    assert (a.sentence, a.settings.stop_atr) == (b.sentence, 2.0) and b.settings == replace(a.settings, stop_atr=3.0)
    assert (b.change.old, b.change.new) == ("2 ATRs under the purchase", "3 ATRs under the purchase")
    assert c.settings == b.settings and (c.change.old, c.change.new) == (
        "the MACD line crosses below the MACD signal line", "the MACD line is below the MACD signal line")
    assert idea.ended_by == loop.SINGLE and d.number == 4


def test_an_idea_that_fails_nothing_survives_and_one_without_a_step_stops(wh, monkeypatch):
    bars, dividends = rb.load(wh, "KO")
    logic = rt.parse(rb.AS_SENTENCES["sma"])
    monkeypatch.setattr(ch, "place", lambda *a, **k: None)
    monkeypatch.setattr(loop, "questions", lambda *a: [loop.Check(k, True, "") for k in loop.LABELS])
    idea = loop.pursue(bars, dividends, "KO", logic, rb.Settings(), "all", loop.memory_log())
    assert (idea.status, idea.ended_by, len(idea.versions)) == (loop.SURVIVING, None, 1)
    # The widest stop allowed is 10 ATRs: no step is left.
    monkeypatch.setattr(loop, "questions", lambda *a: [loop.Check(k, k != loop.COST, "") for k in loop.LABELS])
    idea = loop.pursue(bars, dividends, "KO", logic, rb.Settings(stop_atr=10), "all", loop.memory_log())
    assert (idea.status, idea.ended_by, len(idea.versions)) == (loop.DROPPED, loop.COST, 1)
    assert idea.reason.startswith("The table has no step left")


def test_the_critic_never_returns_to_a_version_already_tried(wh, monkeypatch):
    # Slower then quicker would bring the first sell condition back.
    monkeypatch.setattr(ch, "place", lambda *a, **k: None)
    answers = iter([loop.HOLD, loop.SINGLE, loop.SINGLE, loop.SINGLE])

    def told(*_):
        first = next(answers)
        return [loop.Check(k, k != first, "") for k in loop.LABELS]
    monkeypatch.setattr(loop, "questions", told)
    bars, dividends = rb.load(wh, "KO")
    logic = rt.parse("buy when RSI is below 40, sell when RSI is above 60")
    idea = loop.pursue(bars, dividends, "KO", logic, rb.Settings(), "all", loop.memory_log())
    assert len({(v.sentence, v.settings) for v in idea.versions}) == len(idea.versions) == 2
    assert idea.reason.startswith("The table has no step left")


# ------------------------------------------------------------------ the whole loop on stored prices, logged

CITI = loop.IDEAS[8]           # RSI rises above 50; sell on RSI falling below 40 or a close below its 50-day average


@pytest.fixture(scope="module")
def citi(wh, tmp_path_factory):
    """Citigroup's run: a real idea that uses all three rewrites."""
    log = ho.RuleLog(tmp_path_factory.mktemp("log") / "log.sqlite")
    log.try_setting(rb.run(wh, "C"))                                # one fixed rule tried before
    return log, loop.run(wh, log, "C", CITI)


def test_a_real_idea_stops_after_the_third_rewrite_with_every_version_logged(wh, citi):
    log, idea = citi
    assert [v.failures[0].key for v in idea.versions] == [loop.HOLD, loop.TRADES, loop.HOLD, loop.CHANCE]
    assert (idea.status, idea.ended_by) == (loop.DROPPED, loop.CHANCE)
    assert [v.number for v in idea.versions] == [1, 2, 3, 4] and loop.MAX_REWRITES == 3
    # Each version differs from the one before in one condition or the stop.
    for a, b in zip(idea.versions, idea.versions[1:]):
        x, y = rt.parse(a.sentence), rt.parse(b.sentence)
        changed = [(p, q) for side in ("buy", "sell") for p, q in zip(getattr(x, side).conds, getattr(y, side).conds)
                   if p != q]
        assert len(changed) + (a.settings != b.settings) == 1
        assert b.change.check == a.failures[0].key
        if changed:
            assert (b.change.old, b.change.new) == tuple(map(rt.cond_text, changed[0]))
    # The log holds the four versions, in the idea and among the settings tried.
    (stored,) = log.ideas()
    assert loop.Idea.read(stored) == idea
    with sqlite3.connect(log.path) as con:
        tried = {s for s, in con.execute("SELECT setting FROM settings_tried WHERE symbol = 'C'")}
        versions = [s for s, in con.execute("SELECT setting FROM idea_versions ORDER BY number")]
    assert len(versions) == 4 and set(versions) < tried and len(tried) == 5
    assert [v.trials for v in idea.versions] == [2, 3, 4, 5]
    # There is no room for a fifth version.
    with pytest.raises(sqlite3.IntegrityError):
        log.add_version(idea.id, 5, "x", {})


def test_the_deflated_sharpe_ratio_counts_every_version(wh, citi):
    log, idea = citi
    last = idea.versions[-1]
    bars, dividends = rb.load(wh, "C")
    r = rb.run_bars(bars, dividends, "C", rb.written(rt.parse(last.sentence)), last.settings)
    sharpes = [ch.sharpe_of(rb.run(wh, "C")), *(v.sharpe for v in idea.versions)]
    m = ch.moments([d.equity for d in r.days])
    var = sum((x - sum(sharpes) / 5) ** 2 for x in sharpes) / 4
    dsr = ch.deflated_sharpe(m, 5, var)
    assert f"deflated Sharpe ratio is {dsr:.1%} for 5 settings tried" in last.checks[2].text
    assert dsr < ch.deflated_sharpe(m, 1, 0)
    # The rest of the section, shown next, counts the same five.
    rule = view.chosen(view.WRITTEN, {"symbol": "C", "sentence": last.sentence}, "C")
    panel = chance_view.chance_panel(wh, "C", rule, last.settings, log=log)
    assert "5 settings have been tried on C" in vt.text_of(panel[1][1])


def test_a_version_without_a_trade_is_counted_too(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    idea = loop.run(wh, log, "KO", "buy when RSI is below 5, sell when RSI is above 70")
    assert idea.versions[0].trades == 0 and idea.versions[0].trials == 1
    assert len(idea.versions[0].failures) == 5 and "made no trade" in idea.versions[0].failures[2].text
    assert idea.versions[-1].trials == len(idea.versions)
    with sqlite3.connect(log.path) as con:
        assert con.execute("SELECT count(*) FROM settings_tried").fetchone() == (len(idea.versions),)


def test_a_version_of_a_dropped_idea_gets_no_new_rewrites(wh, citi):
    log, idea = citi
    again = loop.run(wh, log, "C", idea.versions[-1].sentence, idea.versions[-1].settings)
    assert (again.id, again.again, len(log.ideas())) == (idea.id, 4, 1)
    assert "was already version 4 of idea 1" in vt.text_of(view.idea_panel(again)[0])


def test_a_fixed_rule_written_as_a_sentence_is_the_same_setting(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    for key, text in rb.AS_SENTENCES.items():
        s = rb.Settings(rsi_low=25, rsi_high=65)
        own = rb.written(rt.parse(text.format(low=25, high=65)))
        assert ho.setting_key(own, rb.Settings(), "all") == ho.setting_key(key, s, "all")
        log.try_setting(rb.run(wh, "KO", key, s))
        log.try_setting(rb.run(wh, "KO", own))
    assert len(log.try_setting(rb.run(wh, "KO", "sma"))) == 4
    other = rb.written(rt.parse("buy when RSI is below 30, sell when MACD is below zero"))
    assert json.loads(ho.setting_key(other, rb.Settings(), "all"))["rule"] == other.key


def test_what_cannot_be_run_is_not_logged(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    for symbol, text, s, why in (
            ("KO", "buy when RSI is below 30", rb.Settings(), "There is no sell condition"),
            ("KO", CITI, rb.Settings(cost_bps=None), "Cost per side must be"),
            ("NOPE", CITI, rb.Settings(), "No stored price")):
        got = loop.run(wh, log, symbol, text, s)
        assert got.startswith(why) and log.ideas() == []
    assert log.try_setting(rb.Result("KO", rb.RULES["sma"], rb.Settings(), "all")) == []


def test_an_average_too_long_for_the_history_is_passed_over(wh, monkeypatch):
    # 400 closes: a 200-day average leaves fewer than the 252 closes a test
    # needs, so the next condition in the table's order is changed instead.
    monkeypatch.setattr(ch, "place", lambda *a, **k: None)
    monkeypatch.setattr(loop, "questions", lambda *a: [loop.Check(k, k != loop.CHANCE, "") for k in loop.LABELS])
    bars, dividends = rb.load(wh, "KO")
    text = "buy when the close is above the 100-day average and RSI is below 60, sell when RSI is above 70"
    idea = loop.pursue(bars[:400], dividends, "KO", rt.parse(text), rb.Settings(), "all", loop.memory_log())
    assert idea.versions[1].change.old == "the RSI(14) is below 60"
    assert all("100-day" in v.sentence for v in idea.versions)


# ------------------------------------------------------------------ the seal

@pytest.fixture
def sealed(wh):
    """Citigroup in a warehouse where reading any sealed price or dividend is an
    error raised by the database; the real rows are behind it in `real`."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw; CREATE SCHEMA real")
    last = rb.load(wh, "C")[0][-1].date
    for table, day, values in (("prices", "date", ("open", "high", "low", "close")),
                               ("dividends", "ex_date", ("amount",))):
        con.register("rows_", wh.execute(f"SELECT * FROM raw.{table} WHERE symbol = 'C'").df())
        con.execute(f"CREATE TABLE real.{table} AS SELECT * REPLACE ({day}::DATE AS {day}) FROM rows_")
        con.unregister("rows_")
        guard = ", ".join(f"CASE WHEN {day} > DATE '{last}' THEN error('a sealed price was read')::DOUBLE "
                          f"ELSE {v} END AS {v}" for v in values)
        con.execute(f"CREATE VIEW raw.{table} AS SELECT * REPLACE ({guard}) FROM real.{table}")
    yield con
    con.close()


def test_any_read_of_the_sealed_prices_fails_and_the_loop_makes_none(sealed, wh, citi, tmp_path):
    with pytest.raises(duckdb.Error, match="sealed"):
        rb.load_all(sealed, "C")
    with pytest.raises(duckdb.Error, match="sealed"):
        sealed.execute("SELECT max(close) FROM raw.prices").fetchall()
    log = ho.RuleLog(tmp_path / "log.sqlite")
    log.try_setting(rb.run(sealed, "C"))
    idea = loop.run(sealed, log, "C", CITI)
    assert idea.versions == citi[1].versions and log.openings("C") == []
    # Opening the holdout is another step, and it does read them.
    last = idea.versions[-1]
    with pytest.raises(duckdb.Error, match="sealed"):
        ho.open_holdout(sealed, log, "C", rb.written(rt.parse(last.sentence)), last.settings)


def test_the_holdout_opens_once_as_unseen_for_a_written_rule(wh, citi, tmp_path):
    log, last = ho.RuleLog(tmp_path / "log.sqlite"), citi[1].versions[-1]
    rule = rb.written(rt.parse(last.sentence))
    look = ho.open_holdout(wh, log, "C", rule, last.settings, date(2026, 12, 31))
    assert look.unseen and look.result.gap == 0 and look.result.rule == rule
    second = ho.open_holdout(wh, log, "C", "sma", rb.Settings(), date(2026, 12, 31))
    assert not second.unseen
    text = vt.text_of(chance_view.look_panel(second, 252)[0])
    assert f"first opened on 2026-12-31 with '{rule.label}'" in text
    assert f"with '{rule.label}'" in chance_view.seal_sentence(wh, log, "C")


# ------------------------------------------------------------------ prices without a pattern

def test_at_most_5_percent_of_ideas_pass_on_prices_without_a_pattern():
    saved = json.loads(SAVED.read_text())
    assert saved["run"]["command"] == "python -m equity_desk.rule_loop --workers 24 --out results/rule_loop.json"
    assert saved["run"]["uncommitted_code_or_data"] is False
    assert saved["ideas"] == list(loop.IDEAS) and saved["max_rewrites"] == 3
    for name in ("no_pattern", "planted_trend"):
        part = saved[name]
        again = json.loads(json.dumps(loop.count(part["rows"])))
        assert again == {k: part[k] for k in again}
        assert all(1 <= r["versions"] == len(r["failed"]) <= 4 for r in part["rows"])
    null, trend = saved["no_pattern"], saved["planted_trend"]
    assert null["ideas"] == 1_000 and null["rate"] <= 0.05
    # The loop can pass something: a real trend is found far more often.
    assert trend["rate"] > 10 * null["rate"] and trend["passed"] > 0
    # One series of every idea drawn again, the false passes, and a pass on the trend.
    rows = null["rows"][:len(loop.IDEAS)] + [r for r in null["rows"] if r["status"] == loop.SURVIVING][:2]
    jobs = [(r["seed"], r["idea"], saved["closes"], 0.0) for r in rows]
    found = next(r for r in trend["rows"] if r["status"] == loop.SURVIVING)
    jobs.append((found["seed"], found["idea"], saved["closes"], trend["trend_a_day"]))
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        assert list(pool.map(loop.simulated_idea, jobs)) == [*rows, found]


# ------------------------------------------------------------------ the section

@pytest.fixture
def app_client(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "app.sqlite")
    app = create_app(wh, llm=None, rule_log=log)
    client = app.server.test_client()
    client.get("/")

    def call(output: str, changed: str, **state):
        key = next(k for k in app.callback_map if output in k)
        cb = app.callback_map[key]
        now = {"wr-read.n_clicks": 1, "wr-model.n_clicks": 0, "wr-run.n_clicks": 1, "symbol.value": "C",
               "rb-period.value": "all", "wr-sentence.data": None, "wr-text.value": None,
               **{f"{i}.value": v for i, v in zip(rbv.INPUT_IDS, (10, 2, 1, 2, 20, 30, 70))},
               **{k.replace("__", "."): v for k, v in state.items()}}

        def fill(items):
            return [{**i, "value": now[f"{i['id']}.{i['property']}"]} for i in items]
        got = client.post("/_dash-update-component", json={
            "output": key, "outputs": [{"id": i, "property": p} for i, p in re.findall(r"([\w-]+)\.(\w+)", key)],
            "changedPropIds": [changed], "inputs": fill(cb["inputs"]), "state": fill(cb["state"])})
        assert got.status_code == 200
        return got.get_json()["response"]
    return call, log


def test_nothing_runs_until_the_sentence_read_back_is_confirmed(app_client):
    call, log = app_client
    out = call("wr-reading.children", "wr-read.n_clicks", **{"wr-text__value": CITI})
    said = out["wr-sentence"]["data"]
    assert said == rt.sentence(rt.parse(CITI)) and out["wr-run"]["disabled"] is False
    shown = json.dumps(out["wr-reading"])
    assert "Read as: " in shown and "crosses_above(rsi(close, 14), 50)" in shown and "Reading it back runs nothing" in shown
    assert log.ideas() == [] and log.try_setting(rb.Result("C", rb.RULES["sma"], rb.Settings(), "all")) == []
    # A refusal leaves nothing to run.
    out = call("wr-reading.children", "wr-read.n_clicks", **{"wr-text__value": "buy when VWAP is high"})
    assert out["wr-sentence"]["data"] is None and out["wr-run"]["disabled"] is True
    assert "'vwap'" in json.dumps(out["wr-reading"])
    # Another symbol, or a text changed since, runs nothing.
    out = call("wr-result.children", "symbol.value", **{"wr-text__value": CITI, "wr-sentence__data": said})
    assert out["wr-result"]["children"] is None and "rb-rule" not in out
    out = call("wr-result.children", "wr-run.n_clicks",
               **{"wr-text__value": CITI.replace("50,", "60,"), "wr-sentence__data": said})
    assert "changed after it was read back" in json.dumps(out["wr-result"]) and log.ideas() == []
    # The click runs it, and the last version becomes the section's rule.
    out = call("wr-result.children", "wr-run.n_clicks", **{"wr-text__value": CITI, "wr-sentence__data": said})
    (idea,) = log.ideas()
    assert out["rb-rule"]["value"] == view.WRITTEN and out["rb-stop-atr"]["value"] == 2
    assert out["wr-last"]["data"] == {"symbol": "C", "sentence": idea["versions"][-1]["sentence"]}
    assert len(idea["versions"]) == 4 and log.openings("C") == []


def test_the_idea_shows_old_and_new_side_by_side_and_what_ended_it(citi):
    log, idea = citi
    text = " ".join(vt.text_of(p) for p in view.idea_panel(idea))
    for v in idea.versions:
        assert v.sentence in text
        assert all(c.text in text for c in v.failures)
        if v.change:
            assert f"Before{v.change.old}" in text.replace("Before ", "Before")
            assert f"After{v.change.new}" in text.replace("After ", "After")
    assert "dropped, ended by 'Not told apart from chance'" in text
    table = view.ideas_list(log.ideas())
    listed = vt.text_of(table)
    assert CITI.split(",")[0][:3].capitalize() in listed and "Dropped" in listed
    assert "Not told apart from chance" in listed
    assert "No idea has been run yet." in vt.text_of(view.ideas_list([]))
    won = replace(idea, versions=idea.versions[:1], status=loop.SURVIVING, ended_by=None)
    assert "survives the five checks" in vt.text_of(view.idea_panel(won)[0])


def test_the_section_gives_no_signal_no_advice_and_names_no_broker(wh, citi):
    section = rbv.rule_test_section()
    parts = [section, *view.idea_panel(citi[1]), view.ideas_list(citi[0].ideas()),
             *view.reading(CITI)[0], *view.reading("what should I buy today")[0]]
    text = " ".join(vt.text_of(p) for p in parts).lower()
    for phrase in ("hit rate", "win rate", "you should", "recommend", "outperform", "buy now", "currently",
                   "signal today", "guarantee"):
        assert phrase not in text, phrase
    assert "a simulation on stored past prices" in text and "it is not advice" in text
    for name in ("rule_text.py", "rule_loop.py", "views/written_rule.py"):
        code = (ROOT / "src" / "equity_desk" / name).read_text(encoding="utf-8").lower()
        for word in ("place_order", "submit_order", "alpaca", "ibkr", "api_key", "broker."):
            assert word not in code, (name, word)
    # Nothing is decided at the last close.
    last = citi[1].versions[-1]
    r = rb.run(wh, "C", rb.written(rt.parse(last.sentence)), last.settings)
    assert r.days[-1].decision == "" and r.days[-1].units == 0


def test_your_own_rule_is_shown_only_on_the_symbol_it_was_run_on(wh, citi):
    last = {"symbol": "C", "sentence": citi[1].versions[-1].sentence}
    assert view.chosen("macd", last, "KO") is rb.RULES["macd"]
    assert view.chosen(view.WRITTEN, last, "C").key == last["sentence"]
    for got in (view.chosen(view.WRITTEN, last, "KO"), view.chosen(view.WRITTEN, None, "KO")):
        assert got is None
        assert rbv.rule_test_panel(wh, "KO", got)[0] == view.NO_WRITTEN
        assert chance_view.chance_panel(wh, "KO", got)[0] == view.NO_WRITTEN
    # Its ledger names every number the buy part compares.
    panel = rbv.rule_test_panel(wh, "C", view.chosen(view.WRITTEN, last, "C"), citi[1].versions[-1].settings)
    cell = next(c for c in vt.walk(panel[4][1]) if str(getattr(c, "title", "")).startswith("RSI(14) "))
    assert "level 50.00" in cell.title and "ATR" in cell.title


def test_the_model_button_needs_a_model_and_its_sentence_is_only_proposed(wh):
    def button(section):
        return next(c for c in vt.walk(section) if getattr(c, "id", None) == "wr-model")
    assert button(rbv.rule_test_section()).style == {"display": "none"}
    assert getattr(button(rbv.rule_test_section(True)), "style", None) is None

    class Model:
        model = "fake"

        def __init__(self, reply):
            self.reply = reply

        def generate(self, system, prompt):
            if self.reply is None:
                raise OSError("no server")
            return self.reply
    text, source = view.proposal(Model("buy when RSI is below 30, sell when RSI is above 70"), "buy dips")
    assert text.startswith("buy when RSI") and "Proposed by the local model fake" in source
    assert view.proposal(Model(None), "x") == (None, view.NO_MODEL_ANSWER)
    assert view.proposal(Model(""), "x") == (None, view.NO_MODEL_ANSWER)


def test_the_readme_and_the_guide_quote_this_run_and_this_benchmark(wh, citi):
    readme, guide = (" ".join((ROOT / p).read_text(encoding="utf-8").split())
                     for p in ("README.md", "docs/HOW_IT_WORKS.md"))
    saved = json.loads(SAVED.read_text())
    null, trend = saved["no_pattern"], saved["planted_trend"]
    assert f"{null['passed']} of 1,000 ideas ({null['rate']:.1%}) survives" in readme
    assert f"{null['passed']} of 1,000 survives ({null['rate']:.1%})" in guide
    assert f"{trend['passed']} of {trend['ideas']} survive" in readme
    assert f"{trend['passed']} of {trend['ideas']} survive" in guide
    assert f"At some point {null['passed_the_chance_check_in_some_version']} of them passed the chance" in guide
    for v in citi[1].versions:
        row = re.search(rf"\| {v.number} \|[^|]*\| {v.trades} \| \$([\d,.]+) \| \$([\d,.]+) \|", guide)
        assert row and row.groups() == (f"{v.final:,.2f}", f"{v.hold_final:,.2f}")
    last = citi[1].versions[-1]
    assert f"ended at ${last.final:,.2f} against ${last.hold_final:,.2f} for buy and hold" in readme
    assert "326 of 1,000 random rules" in last.checks[2].text
    from test_rule_text import READ, REFUSED
    assert f"{len(READ) + len(REFUSED)} sentences in `tests/test_rule_text.py`, {len(REFUSED)} of them" in guide
