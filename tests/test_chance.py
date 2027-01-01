"""The chance test (chance.py), the sealed holdout (holdout.py) and their
block of the rule test (views/chance.py)."""

from __future__ import annotations

import json
import math
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date
from multiprocessing import get_context
from pathlib import Path

import duckdb
import numpy as np
import pytest

from equity_desk import chance as ch
from equity_desk import holdout as ho
from equity_desk import rules_backtest as rb
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import chance as view
from equity_desk.views import outcomes as years
from equity_desk.views import rules_backtest as rbv

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ the deflated Sharpe ratio by hand

def test_moments_worked_by_hand():
    # Returns +1%, -1%, +2%, 0%: mean 0.5%, deviations 0.5, -1.5, 1.5, -0.5 (%).
    # Squares 0.25 + 2.25 + 2.25 + 0.25 = 5.00; / 3 = 1.6667, root 1.29099%.
    # Sharpe 0.5 / 1.29099 = 0.387298. Cubes cancel: skew 0. Fourth powers
    # 0.0625 + 5.0625 + 5.0625 + 0.0625 = 10.25, / 4 = 2.5625, over (5/4)^2 =
    # 1.5625: kurtosis 1.64.
    m = ch.moments([100, 101, 99.99, 101.9898, 101.9898])
    assert (m.n, m.sharpe, m.skew, m.kurtosis) == (
        4, pytest.approx(0.387298, abs=1e-6), pytest.approx(0, abs=1e-9), pytest.approx(1.64))
    # Against zero: 0.387298 x sqrt(3) = 0.670820; the spread is 1 - 0 +
    # 0.64 / 4 x 0.15 = 1.024, root 1.011929; 0.670820 / 1.011929 = 0.662912,
    # and Z(0.662912) = 0.74631.
    assert ch.probabilistic_sharpe(m) == pytest.approx(0.74631, abs=1e-5)
    assert ch.moments([100, 100, 100]) is None


def test_deflated_sharpe_ratio_worked_by_hand():
    # The example of Bailey and Lopez de Prado (2014): the best of 100 settings
    # has a yearly Sharpe ratio of 2.5 on 1,250 daily returns (250 a year), skew
    # -3, kurtosis 10; the settings' yearly Sharpe ratios have a variance of 1/2.
    #   a day: SR = 2.5 / sqrt(250) = 0.158114, sqrt(V) = sqrt(0.5 / 250) = 0.044721
    #   z(1 - 1/100) = z(0.99) = 2.326348
    #   z(1 - 1/(100 x 2.718282)) = z(0.996321) = 2.680385
    #   SR0 = 0.044721 x (0.422784 x 2.326348 + 0.577216 x 2.680385)
    #       = 0.044721 x (0.983543 + 1.547160) = 0.113177
    #   spread = 1 + 3 x 0.158114 + 9 / 4 x 0.025 = 1.530592, root 1.237171
    #   (0.158114 - 0.113177) x sqrt(1249) / 1.237171 = 1.2837, Z = 0.9004
    m = ch.Moments(2.5 / math.sqrt(250), 1250, -3, 10)
    assert ch.expected_best(100, 0.5 / 250) == pytest.approx(0.11317, abs=1e-5)
    assert ch.deflated_sharpe(m, 100, 0.5 / 250) == pytest.approx(0.9004, abs=5e-5)
    # The paper: with 46 settings instead of 100 it would have reached 95%.
    assert ch.deflated_sharpe(m, 46, 0.5 / 250) == pytest.approx(0.9505, abs=5e-5)


def test_with_one_setting_it_is_the_probabilistic_ratio_against_zero():
    m = ch.Moments(0.05, 900, -0.4, 6)
    assert ch.expected_best(1, 0.3) == 0
    assert ch.deflated_sharpe(m, 1, 0.3) == ch.probabilistic_sharpe(m, 0.0)
    assert ch.deflated_sharpe(m, 2, 0.001) < ch.deflated_sharpe(m, 1, 0.001)
    with pytest.raises(ValueError):
        ch.expected_best(0, 1)


def test_benjamini_hochberg_worked_by_hand():
    # Limits 0.01, 0.02, 0.03, 0.04, 0.05: the third p is above its own limit
    # (0.035 > 0.03), the fourth is not (0.039 <= 0.04), so four pass.
    assert ch.benjamini_hochberg([0.5, 0.039, 0.001, 0.035, 0.019]) == 4
    assert ch.benjamini_hochberg([0.03, 0.04, 0.9]) == 0


# ------------------------------------------------------------------ the fast simulation is the same one

@pytest.mark.parametrize("symbol, s", [
    ("KO", rb.Settings()), ("CVNA", rb.Settings(risk_pct=10, stop_atr=1, drawdown_pct=15)),
    ("BTCUSDT", rb.Settings(cost_bps=37, daily_loss_pct=0.5, rsi_low=45, rsi_high=55))])
def test_many_runs_at_once_equal_the_simulation_to_the_cent(wh, symbol, s):
    bars, dividends = rb.load(wh, symbol)
    prices = ch.Prices.of(bars, dividends)
    for key, rule in rb.RULES.items():
        sig = rb.signals(bars, rule, s)
        start = sig.first_ready()
        said = ch.random_signals(sig.says[start:], 3)
        said[:, 0] = sig.says[start:]
        # Three signal series, the last at its own cost.
        many = ch.simulate_many(prices, said, sig.atr, s, start, np.array([s.cost_bps] * 2 + [90.0]))
        for j in range(3):
            says = [None] * start + said[:, j].tolist()
            one = rb.simulate(bars, dividends, rb.Signals(says, [(0.0, 0.0)] * len(bars), sig.atr),
                              s if j < 2 else replace(s, cost_bps=90.0), start)
            assert many.equity[:, j].tolist() == [d.equity for d in one.days], (key, j)
            assert (many.trades[j], many.held[j]) == (len(one.trades), one.closes_held)
        # Two shuffled histories, each with its own signals and ATR.
        mixed = ch.shuffled_prices(bars, dividends, start, 2)
        said, atr = ch.signals_many(mixed, rule, s, start)
        many = ch.simulate_many(mixed, said, atr, s, start)
        for j in range(2):
            row = [[float(x[i][j]) for x in (mixed.open, mixed.high, mixed.low, mixed.close, mixed.paid)]
                   for i in range(len(bars))]
            again = [rb.Bar(b.date, *x[:4]) for b, x in zip(bars, row)]
            one = rb.simulate(again, {b.date: x[4] for b, x in zip(bars, row)},
                              rb.signals(again, rule, s), s, start)
            assert many.equity[:, j].tolist() == [d.equity for d in one.days], (key, j)


def test_random_rules_keep_the_rules_share_and_trades(wh):
    bars, dividends = rb.load(wh, "KO")
    for key in rb.RULES:
        r = rb.run_bars(bars, dividends, "KO", key)
        c = ch.place(bars, dividends, r)
        assert abs(c.random_trades - c.trades) <= 1
        assert c.signals.shape == (len(r.days), 1_000)
        if key != "rsi":           # the RSI rule's closes in are not all "enter"
            says = rb.signals(bars, r.rule, r.settings).says[-len(r.days):]
            assert set((c.signals == rb.ENTER).sum(axis=0)) == {says.count(rb.ENTER)}
            assert c.random_held == pytest.approx(r.closes_held, rel=0.05)
        assert len({c.signals[:, j].tobytes() for j in range(1_000)}) == 1_000
    # The same seed gives the same draws, another seed others.
    again = ch.place(bars, dividends, r)
    assert (again.base.random == c.base.random).all() and (again.base.shuffled == c.base.shuffled).all()
    assert (ch.place(bars, dividends, r, seed=1).base.random != c.base.random).any()


def test_a_shuffled_history_is_the_same_days_in_another_order(wh):
    bars, dividends = rb.load(wh, "KO")
    p = ch.shuffled_prices(bars, dividends, 49, 2)
    closes = np.array([b.close for b in bars])
    assert (p.close[:50, 0] == closes[:50]).all()                     # before the test: as it was
    moves, mixed = closes[50:] / closes[49:-1], p.close[50:, 0] / p.close[49:-1, 0]
    assert np.sort(mixed) == pytest.approx(np.sort(moves)) and (mixed != moves).any()
    assert p.close[-1] == pytest.approx([closes[-1]] * 2)              # holding ends the same
    assert (p.paid[50:, 0] > 0).sum() == sum(d > bars[49].date for d in dividends)


# ------------------------------------------------------------------ prices with no pattern, and with one

def _most(n: int) -> float:
    """5% of n and two standard errors."""
    return 0.05 * n + 1.96 * math.sqrt(n * 0.05 * 0.95)


def test_on_prices_without_a_pattern_at_most_5_percent_pass():
    # 240 series of 340 closes, 60 for each rule.
    jobs = [(seed, list(rb.RULES)[seed % 4], 340) for seed in range(240)]
    with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
        got = list(pool.map(ch.null_run, jobs, chunksize=15))
    assert len(got) == 240
    assert sum(passed for _, _, passed, _ in got) <= _most(240)
    assert sum(apart for *_, apart in got) <= sum(passed for _, _, passed, _ in got)


def test_a_planted_trend_passes():
    # Up 0.5% a day for 125 days, then down 0.5% a day, and so on.
    bars = ch.simulated_bars(188, 1_000, trend=0.005)
    for rule in ("sma", "cross"):
        c = ch.place(bars, {}, rb.run_bars(bars, {}, "planted", rule))
        v = ch.judge(c)
        assert c.base.in_the_top and c.stress.in_the_top and v.apart, rule
    # The same series with the drift taken out does not.
    flat = ch.simulated_bars(188, 1_000)
    assert not ch.judge(ch.place(flat, {}, rb.run_bars(flat, {}, "flat", "sma"))).apart


# ------------------------------------------------------------------ the seal

@pytest.fixture
def small(wh):
    """KO alone in a warehouse of its own, with writable prices."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw")
    for table in ("prices", "dividends"):
        rows = wh.execute(f"SELECT * FROM raw.{table} WHERE symbol = 'KO'").df()
        con.register("rows_", rows)
        con.execute(f"CREATE TABLE raw.{table} AS SELECT * FROM rows_")
        con.unregister("rows_")
    yield con
    con.close()


def _shown(con, log) -> str:
    """Everything the section prints or draws before the lock."""
    parts = []
    for rule in rb.RULES:
        parts += [*rbv.rule_test_panel(con, "KO", rule), *view.chance_panel(con, "KO", rule, log=log),
                  *years.outcomes_panel(con, "KO", rule)]
    parts.append(view.seal_sentence(con, log, "KO"))
    return json.dumps([p.to_plotly_json() if hasattr(p, "to_plotly_json") else p for p in parts],
                      default=lambda o: o.to_plotly_json() if hasattr(o, "to_plotly_json") else str(o))


def test_no_holdout_price_is_read_before_the_rule_is_locked(small, tmp_path):
    bars, dividends = rb.load(small, "KO")
    total = small.execute("SELECT count(*) FROM raw.prices").fetchone()[0]
    assert (total, len(bars)) == (2510, 1882)           # 75% of 2,510 is 1,882.5
    last = bars[-1].date
    assert max(dividends) <= last
    before = _shown(small, ho.RuleLog(tmp_path / "a.sqlite"))
    # Ruin every sealed price and dividend: nothing shown may change.
    small.execute("UPDATE raw.prices SET open = 1e9, high = 'nan', low = -5, close = NULL "
                  "WHERE date > ?", [last])
    small.execute("UPDATE raw.dividends SET amount = 1e6 WHERE ex_date > ?", [last])
    assert _shown(small, ho.RuleLog(tmp_path / "b.sqlite")) == before
    # And one price before it does change what is shown.
    small.execute("UPDATE raw.prices SET close = close * 1.1, high = high * 1.1 WHERE date = ?", [last])
    assert _shown(small, ho.RuleLog(tmp_path / "c.sqlite")) != before


def test_only_the_holdout_module_can_read_the_sealed_part():
    users = {p.name for p in (ROOT / "src").rglob("*.py") if "load_all(" in p.read_text()}
    assert users == {"rules_backtest.py", "holdout.py"}


def test_the_opening_is_recorded_before_the_sealed_prices_are_read(wh, tmp_path, monkeypatch):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    read = []
    real = rb.load_all

    def spy(con, symbol):
        read.append([o.symbol for o in log.openings(symbol)])
        return real(con, symbol)
    monkeypatch.setattr(rb, "load_all", spy)
    s = rb.Settings(stop_atr=3)
    look = ho.open_holdout(wh, log, "KO", "macd", s, date(2026, 12, 30))
    assert read == [["KO"]] and look.unseen
    assert log.openings("KO") == [ho.Opening("KO", "macd", s, date(2026, 12, 30))]
    assert log.openings("SPY") == []
    # It runs from the last close before the holdout to the last stored one.
    assert look.result.days[0].date == rb.load(wh, "KO")[0][-1].date
    assert len(look.result.days) == 2510 - 1882 + 1 and look.result.gap == 0
    assert look.result.trades[0].fill_date > look.result.days[0].date
    # With any other rule, the same symbol is no longer unseen.
    second = ho.open_holdout(wh, log, "KO", "sma", rb.Settings(), date(2026, 12, 31))
    assert not second.unseen and [o.rule for o in second.earlier] == ["macd"]
    text = vt.text_of(view.look_panel(second, 252)[0])
    assert "No longer unseen: this holdout was first opened on 2026-12-30 with 'MACD above" in text
    assert "Unseen until now." in vt.text_of(view.look_panel(look, 252)[0])
    assert "opened 2 times, first on 2026-12-30" in view.seal_sentence(wh, log, "KO")

    # No record, no look; and a rule without a result opens nothing.
    def refuse(self, o):
        raise OSError("disk full")
    monkeypatch.setattr(ho.RuleLog, "record_opening", refuse)
    with pytest.raises(OSError):
        ho.open_holdout(wh, log, "SPY", "sma", rb.Settings())
    assert len(read) == 2
    assert ho.open_holdout(wh, log, "SPY", "sma", rb.Settings(cost_bps=None)).startswith("Cost per side")
    assert log.openings("SPY") == [] and len(read) == 2


def test_the_log_counts_each_distinct_setting_once(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    r = rb.run(wh, "KO")
    first = log.try_setting(r)
    assert first == [ch.sharpe_of(r)] and log.try_setting(r) == first
    # RSI levels do not make another setting of a rule that ignores them.
    assert log.try_setting(rb.run(wh, "KO", settings=rb.Settings(rsi_low=25))) == first
    assert len(log.try_setting(rb.run(wh, "KO", "rsi"))) == 2
    assert len(log.try_setting(rb.run(wh, "KO", "rsi", rb.Settings(rsi_low=25)))) == 3
    assert len(log.try_setting(rb.run(wh, "SPY"))) == 1
    # The number tried reaches the deflated ratio and the sentence.
    alone = view.chance_panel(wh, "KO")
    tried = view.chance_panel(wh, "KO", log=log)
    assert "One setting has been tried on KO" in vt.text_of(alone[1][1])
    assert "3 settings have been tried on KO" in vt.text_of(tried[1][1])
    last = [vt.text_of(p[1][0].children[1].children[-1].children[1]) for p in (alone, tried)]
    assert float(last[1].rstrip("%")) < float(last[0].rstrip("%"))


# ------------------------------------------------------------------ the block

def test_the_verdict_is_one_sentence_with_the_trades_and_a_warning_below_30(wh):
    r, c = view.chance_of(wh, "KO", "rsi", rb.Settings(), "all")
    text = view.verdict_sentence(c, ch.judge(c))
    assert text.startswith("On its 16 trades before the holdout, 'RSI(14) below one level")
    assert "cannot be told apart from chance" in text and "too few to judge a rule by (below 30)" in text
    r, c = view.chance_of(wh, "KO", "sma", rb.Settings(), "all")
    v = ch.judge(c)
    text = view.verdict_sentence(c, v)
    assert "On its 63 trades" in text and "too few" not in text
    assert f"{c.base.random_as_good} of 1,000 random rules did as well" in text
    best = replace(c, base=replace(c.base, random=np.zeros(1000) - 1, shuffled=np.zeros(1000) - 1))
    says = view.verdict_sentence(best, replace(v, dsr=0.99, passes=True, passes_stress=True))
    assert "can be told apart from chance: 0 of 1,000" in says and "about the past only" in says
    says = view.verdict_sentence(best, replace(v, dsr=0.99, passes=True))
    assert "at the cost set but not at twice the cost, where" in says
    for t in (text, says):
        assert t.count(". ") == 0 and t.endswith(".")


def test_the_chart_splits_exactly_at_the_rule(wh):
    _, c = view.chance_of(wh, "KO", "sma", rb.Settings(), "all")
    fig = view.chance_figure(c, 252)
    (bar,) = fig.data
    assert sum(bar.y) == 1_000
    assert sum(n for n, d in zip(bar.y, bar.customdata) if d[1] == view.AT_LEAST) == c.base.random_as_good
    assert fig.layout.shapes[0].x0 == pytest.approx(c.base.m.sharpe * math.sqrt(252))
    # Draws equal to the rule, and draws that are all the same.
    edges, counts, _ = view.bins(np.array([1.0, 2.0, 2.0, 3.0]), 2.0)
    assert sum(n for e, n in zip(edges, counts) if e >= 2.0) == 3 and sum(counts) == 4
    assert view.bins(np.zeros(5), 0.0)[1] == [0, 5]


def test_a_rule_without_a_result_or_a_trade_says_so(wh):
    live, box, fig = view.chance_panel(wh, "BTCUSDT", period="5y")
    assert live.startswith("Not enough history") and box is None and len(fig.data) == 0
    live, box, _ = view.chance_panel(wh, "KO", "rsi", rb.Settings(rsi_low=1))
    assert "made no trade on KO" in live and box is None
    assert view.chance_panel(wh, None)[0].startswith("No stored price")


def test_the_app_opens_the_holdout_only_on_a_click(wh, tmp_path):
    log = ho.RuleLog(tmp_path / "app.sqlite")
    app = create_app(wh, llm=None, rule_log=log)
    client = app.server.test_client()
    client.get("/")
    key = next(k for k in app.callback_map if "rb-holdout.children" in k)
    outputs = [{"id": i, "property": p} for i, p in re.findall(r"([\w-]+)\.(\w+)", key)]

    def ask(changed: str, clicks: int, rule: str = "sma") -> dict:
        now = {"symbol": "KO", "rb-rule": rule, "rb-period": "all",
               **dict(zip(rbv.INPUT_IDS, (10, 2, 1, 2, 20, 30, 70)))}
        got = client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs, "changedPropIds": [changed],
            "inputs": [{"id": "rb-lock", "property": "n_clicks", "value": clicks},
                       *[{"id": i, "property": "value", "value": v} for i, v in now.items()]]})
        assert got.status_code == 200
        return got.get_json()["response"]
    out = ask("symbol.value", 0)
    assert "They have not been opened." in out["rb-seal"]["children"]
    assert out["rb-holdout"]["children"] is None and log.openings("KO") == []
    out = ask("rb-lock.n_clicks", 1)
    assert "Unseen until now." in json.dumps(out["rb-holdout"]) and len(log.openings("KO")) == 1
    assert "opened once" in out["rb-seal"]["children"]
    # Another rule clears the result, although the button was clicked before.
    out = ask("rb-rule.value", 1, "macd")
    assert out["rb-holdout"]["children"] is None and len(log.openings("KO")) == 1
    out = ask("rb-lock.n_clicks", 2, "macd")
    assert "No longer unseen" in json.dumps(out["rb-holdout"]) and len(log.openings("KO")) == 2


def test_the_block_ends_in_the_verdict_and_gives_no_advice(wh, tmp_path):
    ids = [c.id for c in vt.walk(view.chance_block()) if isinstance(getattr(c, "id", None), str)]
    assert ids[-1] == "rb-verdict"
    look = ho.open_holdout(wh, ho.RuleLog(tmp_path / "l.sqlite"), "KO", "sma", rb.Settings())
    parts = [view.chance_block(), *view.look_panel(look, 252)]
    for rule in rb.RULES:
        live, box, _ = view.chance_panel(wh, "KO", rule)
        parts += [live, *box]
    text = " ".join(vt.text_of(p) for p in parts).lower()
    for phrase in ("hit rate", "win rate", "you should", "recommend", "outperform", "beats", "buy now",
                   "currently", "proves", "guarantee"):
        assert phrase not in text, phrase


# ------------------------------------------------------------------ the view trace

@pytest.mark.parametrize("symbol", ["KO", "CVNA"])
def test_the_view_trace_works_the_block_out_again(wh, symbol):
    src = vt.context(wh).sources(symbol)
    kept = view.chance_of(wh, symbol, rb.DEFAULT_RULE, rb.Settings(), rb.DEFAULT_PERIOD)

    def failures(panel) -> list[str]:
        ledger = vt.Ledger()
        vt.check_chance(vt.Card(ledger, symbol, "chance test"), src, kept[1], *panel)
        assert ledger.checked > 100
        json.dumps(vars(ledger), default=lambda o: pytest.fail(f"{type(o)} in the ledger")
                   if isinstance(o, np.generic) else str(o))
        return [f["where"] for f in ledger.failures]
    panel = view.chance_panel(wh, symbol, of=lambda *_: kept)
    assert failures(panel) == []
    row = panel[1][0].children[1].children[-1]
    row.children[1].children = "99.9%"
    assert failures(panel) == ["chance table Deflated Sharpe ratio"]
    panel = view.chance_panel(wh, symbol, of=lambda *_: kept)
    ys = list(panel[2].data[0].y)
    ys[10] += 5
    panel[2].data[0].y = ys
    assert "chance bin 10 count" in failures(panel)


# ------------------------------------------------------------------ the committed benchmark

SAVED = ROOT / "results" / "chance.json"


def test_the_committed_benchmark_is_this_code_on_the_committed_extract(wh):
    saved = json.loads(SAVED.read_text())
    assert saved["run"]["command"] == "python -m equity_desk.chance --out results/chance.json"
    assert saved["run"]["uncommitted_code_or_data"] is False
    rows = saved["rows"]
    assert len(rows) == saved["summary"]["runs"] == 416
    assert ch.summarise(rows) == saved["summary"]
    # Three symbols drawn again. dsr_all needs every run, so it is left out.
    some = ("KO", "CEG", "ETHUSDT")

    def fixed(rs) -> list:
        return [{k: {a: b for a, b in v.items() if a != "dsr_all"} if isinstance(v, dict) else v
                 for k, v in r.items()} for r in rs]
    assert fixed(ch.rows_of(wh, some)) == fixed(r for r in rows if r["symbol"] in some)
    # On prices without a pattern every rule stays within sampling error of 5%.
    null = saved["no_pattern"]
    assert null["series"] == 400 and set(null["rules"]) == set(rb.RULES)
    assert all(v["passed"] <= _most(400) for v in null["rules"].values())
    # Which the random rules alone would not have achieved for the RSI rule.
    assert null["rules"]["rsi"]["ahead_of_random_rules"] > 2 * _most(400)


def test_the_readme_and_the_guide_give_the_benchmark_whatever_it_says():
    saved = json.loads(SAVED.read_text())
    s = saved["summary"]
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    b, d = s["base"], s["stress"]
    assert (f"{b['passed']} of {s['runs']} runs pass the 5% test (about {s['expected_by_luck']:.0f} would "
            f"by luck alone), {b['after_benjamini_hochberg']} after the correction for {s['runs']} tests; "
            f"at twice the cost {d['passed']} and {d['after_benjamini_hochberg']}") in readme
    guide = " ".join((ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    assert f"{b['passed']} of the {s['runs']} runs pass" in guide
    null = saved["no_pattern"]["rules"]["rsi"]
    assert f"{null['ahead_of_random_rules']} of 400" in guide and f"{null['passed']} of 400" in guide
    assert guide.index("### Could it be luck") < guide.index("**The formulas.**")
