"""The rule test (rules_backtest.py) and its section (views/rules_backtest.py).

A ten-day series is worked by hand below, to the cent; then the promises the
section makes are tested one by one: no decision uses a later price, a gap
through the stop fills at the open, both limits halt a run, every ledger adds up
to the change in equity, and a symbol with too little history says why.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from equity_desk import indicators as ind
from equity_desk import queries
from equity_desk import rules_backtest as rb
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import rules_backtest as view

ROOT = Path(__file__).resolve().parents[1]
E, L = rb.ENTER, rb.LEAVE

# ------------------------------------------------------------------ ten days by hand
#
# $10,000; cost 10 basis points (0.1%) a side; stop 2 x ATR under the fill;
# risk 1% of equity; daily loss limit 2%; drawdown limit 20%. The signal and the
# ATR at each close are given, so only the simulation is under test.
#
#  day  open   low    close  dividend  signal  ATR
#  D0   50.00  49.50  50.00            enter   1.00
#  D1   51.00  50.50  52.00            enter   1.00
#  D2   52.00  51.00  53.00  0.40      leave   1.00
#  D3   54.00  53.00  53.50            enter   1.25
#  D4   55.10  54.00  56.00            enter   1.25
#  D5   55.50  52.00  53.00            enter   1.50
#  D6   53.20  52.50  54.00            enter   1.50
#  D7   43.00  42.00  43.50            enter   2.00
#  D8   43.50  43.00  44.00            enter   2.00
#  D9   45.00  44.00  46.00            enter   2.00
#
# Trade 1. Signal D0. Size 1% x 10,000 / (2 x 1.00) = 50 units.
#   D1 buys at 51.00: 2,550.00, cost 2.55; cash 7,447.45; stop 49.00.
#      Close: 7,447.45 + 50 x 52 = 10,047.45.
#   D2 dividend 50 x 0.40 = 20.00; cash 7,467.45; close + 2,650.00 = 10,117.45.
#      The rule says leave.
#   D3 sells at the open, 54.00: 2,700.00, cost 2.70; cash 10,164.75.
#      Profit 2,700.00 - 2,550.00 - 5.25 + 20.00 = +164.75.
# Trade 2. Signal D3. Size 101.6475 / 2.50 = 40.659 units.
#   D4 buys at 55.10: 2,240.3109 -> 2,240.31, cost 2.24; cash 7,922.20; stop
#      55.10 - 2.50 = 52.60. Close: + 40.659 x 56 = 2,276.90 -> 10,199.10.
#   D5 the low, 52.00, is under the stop: sold at 52.60: 2,138.6634 -> 2,138.66,
#      cost 2.14; cash 10,058.72. On price alone it lost 101.65, 1% of the
#      10,164.75 at the signal. Profit -101.65 - 4.38 = -106.03.
#      The day: 10,058.72 / 10,199.10 - 1 = -1.38%, inside the 2% limit, so
#      the enter at this close stands.
# Trade 3. Signal D5. Size 100.5872 / 3.00 = 33.529066 units (cut at six decimals).
#   D6 buys at 53.20: 1,783.7463 -> 1,783.75, cost 1.78; cash 8,273.19; stop
#      50.20. Close: + 33.529066 x 54 = 1,810.57 -> 10,083.76.
#   D7 opens at 43.00, under the stop: sold at the open, not at 50.20:
#      1,441.7498 -> 1,441.75, cost 1.44; cash 9,713.50. Profit -342.00 - 3.22
#      = -345.22. The day: 9,713.50 / 10,083.76 - 1 = -3.67%, past the 2%
#      limit, so the enter at this close is refused.
# Trade 4. Signal D8 (a flat day: the limit starts afresh). Size 97.135 / 4.00
#      = 24.28375 units.
#   D9 buys at 45.00: 1,092.76875 -> 1,092.77, cost 1.09; cash 8,619.64. It
#      is the last day: sold at its close, 46.00: 1,117.0525 -> 1,117.05, cost
#      1.12; cash 9,735.57. Profit 24.28 - 2.21 = +22.07.
# Sum: 164.75 - 106.03 - 345.22 + 22.07 = -264.43 = 9,735.57 - 10,000.00.

ROWS = [(50.00, 50.50, 49.50, 50.00), (51.00, 52.50, 50.50, 52.00), (52.00, 53.50, 51.00, 53.00),
        (54.00, 54.50, 53.00, 53.50), (55.10, 56.50, 54.00, 56.00), (55.50, 56.00, 52.00, 53.00),
        (53.20, 54.50, 52.50, 54.00), (43.00, 44.00, 42.00, 43.50), (43.50, 44.50, 43.00, 44.00),
        (45.00, 46.50, 44.00, 46.00)]
DAYS = [date(2026, 3, 2) + timedelta(days=i) for i in range(10)]
BARS = [rb.Bar(d, *r) for d, r in zip(DAYS, ROWS)]
SAYS = [E, E, L, E, E, E, E, E, E, E]
ATRS = [1.00, 1.00, 1.00, 1.25, 1.25, 1.50, 1.50, 2.00, 2.00, 2.00]
DIVIDENDS = {DAYS[2]: 0.40}


def given(says=SAYS, atrs=ATRS) -> rb.Signals:
    return rb.Signals(list(says), [(0.0, 0.0)] * len(says), list(atrs))


def play(bars=BARS, sig=None, settings=rb.Settings(), dividends=DIVIDENDS) -> rb.Result:
    return rb.simulate(bars, dividends, sig or given(), settings, 0)


def test_ten_days_worked_by_hand_to_the_cent():
    r = play()
    got = [(DAYS.index(t.signal_date), DAYS.index(t.fill_date), t.fill_price, t.units, t.entry_value,
            t.entry_cost, t.dividends, DAYS.index(t.exit_date), t.exit_price, t.exit_value,
            t.exit_cost, t.reason, t.profit) for t in r.trades]
    assert got == [
        (0, 1, 51.00, 50.0, 2550.00, 2.55, 20.00, 3, 54.00, 2700.00, 2.70, rb.RULE_EXIT, 164.75),
        (3, 4, 55.10, 40.659, 2240.31, 2.24, 0.00, 5, 52.60, 2138.66, 2.14, rb.STOP, -106.03),
        (5, 6, 53.20, 33.529066, 1783.75, 1.78, 0.00, 7, 43.00, 1441.75, 1.44, rb.STOP_GAP, -345.22),
        (8, 9, 45.00, 24.28375, 1092.77, 1.09, 0.00, 9, 46.00, 1117.05, 1.12, rb.END, 22.07)]
    assert [t.stop for t in r.trades] == pytest.approx([49.00, 52.60, 50.20, 41.00])
    assert [d.equity for d in r.days] == [
        10_000.00, 10_047.45, 10_117.45, 10_164.75, 10_199.10, 10_058.72, 10_083.76, 9_713.50,
        9_713.50, 9_735.57]
    assert r.refused == [DAYS[7]] and r.stopped is None
    assert [d.decision for d in r.days] == [
        rb.BUY, "", rb.SELL, rb.BUY, "", rb.BUY, "", rb.REFUSED, rb.BUY, ""]
    # Price changes 150.00 - 101.65 - 342.00 + 24.28 = -269.37; dividends 20.00;
    # costs 5.25 + 4.38 + 3.22 + 2.21 = 15.06; -269.37 + 20.00 - 15.06 = -264.43.
    assert (r.price_change, r.dividends, r.costs) == (-269.37, 20.00, 15.06)
    assert r.profit == -264.43 and r.gap == 0
    # The worst close is 9,713.50 against the high of 10,199.10: -4.76%.
    assert r.worst.date == DAYS[7]
    assert r.worst.drawdown == pytest.approx(9_713.50 / 10_199.10 - 1)


def test_buy_and_hold_worked_by_hand():
    # 10,000 / (51.00 x 1.001) = 195.882548 units: 9,990.01 and a cost of 9.99,
    # which is every cent. D2: 0.40 reinvested at the close of 53.00, units x
    # 1.00754717 = 197.360907. D9: x 46.00 = 9,078.60, less a cost of 9.08.
    r = play()
    assert rb.affordable(10_000, 51.00, 10) == 195.882548
    held = [d.hold_equity for d in r.days]
    assert held[0] == 10_000.00
    assert held[1] == 10_185.89                      # 195.882548 x 52.00 = 10,185.8925
    assert held[2] == 10_460.13                      # 197.360907 x 53.00 = 10,460.1281
    assert held[9] == 9_069.52 and r.hold_cost == 19.07


def test_a_gap_through_the_stop_fills_at_the_open_and_a_touch_at_the_stop():
    gap = play().trades[2]
    assert (gap.stop, gap.exit_price, gap.reason) == (pytest.approx(50.20), 43.00, rb.STOP_GAP)
    # The same day opening above the stop and trading down through it.
    bars = list(BARS)
    bars[7] = replace(bars[7], open=51.00, high=51.50)
    touched = play(bars).trades[2]
    assert (touched.exit_price, touched.reason) == (pytest.approx(50.20), rb.STOP)
    # Opening exactly on the stop is a fill at that price.
    bars[7] = replace(bars[7], open=gap.stop, high=51.50)
    assert play(bars).trades[2].exit_price == gap.stop
    # A stop can be hit on the day of the purchase.
    bars = list(BARS)
    bars[1] = replace(bars[1], low=48.00)
    first = play(bars).trades[0]
    assert (first.fill_date, first.exit_date, first.exit_price) == (DAYS[1], DAYS[1], 49.00)


def test_the_daily_loss_limit_refuses_the_entry_of_that_day_only():
    # D7 loses 3.67%. At 3.6% the entry is refused, at 3.7% it is taken at D8's open.
    refused = play(settings=rb.Settings(daily_loss_pct=3.6))
    assert refused.refused == [DAYS[7]] and refused.trades[3].fill_date == DAYS[9]
    taken = play(settings=rb.Settings(daily_loss_pct=3.7))
    assert taken.refused == [] and taken.trades[3].fill_date == DAYS[8]
    # A day that keeps losing keeps refusing: D5's -1.38% at a 1% limit.
    assert play(settings=rb.Settings(daily_loss_pct=1.0)).refused == [DAYS[5]]


def test_the_drawdown_limit_ends_the_test():
    # D7 closes 4.76% under the high: a 4.7% limit ends the test there. The
    # stop already sold, so the rest is cash, whatever the rule says.
    r = play(settings=rb.Settings(drawdown_pct=4.7))
    assert r.stopped == DAYS[7] and len(r.trades) == 3
    assert [d.equity for d in r.days[7:]] == [9_713.50] * 3
    assert r.days[7].decision == rb.STOPPED and [d.decision for d in r.days[8:]] == ["", ""]
    assert play(settings=rb.Settings(drawdown_pct=4.8)).stopped is None
    # Reached with a position held: sold at the next open, and never bought again.
    bars = [rb.Bar(d, *([p] * 4)) for d, p in zip(DAYS, (50, 50, 49, 47, 46, 60, 61, 62, 63, 64))]
    r = play(bars, given([E] * 10, [20.0] * 10), rb.Settings(risk_pct=10, drawdown_pct=1), {})
    # 1,000 / 40 = 25 units at 50.00, cost 1.25. D3: 25 x (47 - 50) - 1.25 =
    # -76.25, or -0.76%; D4: -101.25, or -1.01%, past the 1% limit.
    assert r.stopped == DAYS[4]
    (t,) = r.trades
    assert (t.exit_date, t.exit_price, t.reason, t.exit_decided) == (DAYS[5], 60, rb.DRAWDOWN, DAYS[4])
    assert {d.units for d in r.days[5:]} == {0.0} and r.gap == 0


def test_size_never_borrows_and_says_when_cash_was_the_limit():
    # A 10% risk on a stop 1.00 away asks for 1,000 units; cash buys 195.88.
    r = play(settings=rb.Settings(risk_pct=10, stop_atr=1))
    t = r.trades[0]
    assert t.capped and t.units == 195.882548
    assert all(d.cash >= 0 for d in r.days) and r.gap == 0
    assert not play().trades[0].capped
    rng = random.Random(187)
    for _ in range(2000):
        cash, price, bps = rng.uniform(1, 1e6), rng.uniform(0.01, 9e4), rng.uniform(0, 200)
        cash = round(cash, 2)
        units = rb.affordable(cash, price, bps)
        value = rb.cents(units * price)
        assert round(value + rb.cost_of(value, bps), 2) <= cash


def test_a_price_that_never_moves_is_not_bought():
    # Its ATR is 0, so there is no stop distance to size the trade by.
    assert play(sig=given(atrs=[0.0] * 10)).trades == []


# ------------------------------------------------------------------ no later price

def decisions(r: rb.Result, k: int) -> list:
    """What was decided at each close up to the k-th."""
    return [(d.date, d.decision, d.equity) for d in r.days[:k + 1]]


def test_changing_any_later_price_changes_no_decision_on_the_ten_days():
    base = play()
    for k in range(9):                     # D9 is the last close: nothing is after it
        for j in range(k + 1, 10):
            for name, factor in (("open", 0.5), ("low", 0.5), ("close", 1.7), ("close", 0.4)):
                bars = list(BARS)
                b = replace(bars[j], **{name: getattr(bars[j], name) * factor})
                bars[j] = replace(b, high=max(b.open, b.high, b.close), low=min(b.open, b.low, b.close))
                assert decisions(play(bars), k) == decisions(base, k), (k, j, name)


@pytest.mark.parametrize("rule", list(rb.RULES))
@pytest.mark.parametrize("symbol", ["KO", "CVNA", "BTCUSDT"])
def test_changing_later_prices_changes_no_decision_on_stored_prices(wh, symbol, rule):
    """The indicators are in the test here: every price after a close is
    replaced by a random one, and everything decided up to it is the same."""
    bars, dividends = rb.load(wh, symbol)
    base = rb.run_bars(bars, dividends, symbol, rule)
    first = next(i for i, b in enumerate(bars) if b.date == base.days[0].date)
    rng = random.Random(f"{symbol} {rule}")
    ends = set()
    for k in sorted(rng.sample(range(len(base.days) - 2), 8)):
        later = []
        for b in bars[first + k + 1:]:
            o, c, x, y = (b.close * rng.uniform(0.5, 1.8) for _ in range(4))
            later.append(rb.Bar(b.date, o, max(o, c, x, y), min(o, c, x, y), c))
        changed = rb.run_bars(bars[:first + k + 1] + later, dividends, symbol, rule)
        assert decisions(changed, k) == decisions(base, k), k
        ends.add(changed.days[-1].equity)
    assert len(ends) > 1            # the later prices did change what came after


def test_signals_read_the_indicators_the_chart_draws(wh):
    bars, _ = rb.load(wh, "KO")
    closes = [b.close for b in bars]
    s = rb.Settings(rsi_low=35, rsi_high=60)
    sma50, sma20, rsi, macd = (ind.sma(closes, 50), ind.sma(closes, 20), ind.rsi(closes),
                               ind.macd(closes))
    for i in (60, 500, 1500, 1881):
        assert rb.signals(bars, rb.RULES["sma"], s).says[i] == (E if closes[i] > sma50[i] else L)
        assert rb.signals(bars, rb.RULES["cross"], s).says[i] == (E if sma20[i] > sma50[i] else L)
        assert rb.signals(bars, rb.RULES["macd"], s).says[i] == (
            E if macd.macd[i] > macd.signal[i] else L)
    says = rb.signals(bars, rb.RULES["rsi"], s).says
    assert {(E if v < 35 else L if v > 60 else 0) == w for v, w in zip(rsi, says) if v is not None} == {True}
    assert set(says) == {None, E, L, 0}


# ------------------------------------------------------------------ every symbol and rule

def test_every_ledger_adds_up_for_every_symbol_and_rule(wh):
    names = [s for s, _ in queries.symbols(wh)]
    assert len(names) == 104
    runs = 0
    for symbol in names:
        bars, dividends = rb.load(wh, symbol)
        for rule in rb.RULES:
            r = rb.run_bars(bars, dividends, symbol, rule)
            assert r.problem is None, (symbol, rule, r.problem)
            by_hand = sum(round((t.exit_value - t.entry_value + t.dividends - t.entry_cost
                                 - t.exit_cost) * 100) for t in r.trades)
            assert by_hand == round(r.final * 100) - round(r.start * 100), (symbol, rule)
            assert r.gap == 0 and r.profit == round(r.final - r.start, 2)
            # No borrowing, one position at a time, every fill after its signal.
            assert min(d.cash for d in r.days) >= 0
            for a, b in zip(r.trades, r.trades[1:]):
                assert a.exit_date <= b.signal_date < b.fill_date
            # Every stop fill is at the stop or, on a gap, at a lower open.
            for t in r.trades:
                if t.reason == rb.STOP:
                    assert t.exit_price == t.stop
                elif t.reason == rb.STOP_GAP:
                    assert t.exit_price <= t.stop
            runs += 1
    assert runs == 416


def test_buy_and_hold_follows_the_total_return_index(wh):
    for symbol in ("KO", "SPY", "T", "BTCUSDT"):
        r = rb.run(wh, symbol)
        index = dict(wh.execute("SELECT date, total_return_index FROM mart.total_return_index "
                                "WHERE symbol = ?", [symbol]).fetchall())
        first = r.days[1]
        for d in r.days[1:-1]:
            want = first.hold_equity * index[d.date] / index[first.date]
            assert d.hold_equity == pytest.approx(want, rel=1e-5), (symbol, d.date)


def test_the_committed_summary_is_this_code_on_the_committed_extract(wh):
    saved = json.loads((ROOT / "results" / "rules_backtest.json").read_text())
    assert saved["run"]["command"] == "python -m equity_desk.rules_backtest --out results/rules_backtest.json"
    assert saved["run"]["uncommitted_code_or_data"] is False
    now = json.loads(json.dumps(rb.every_symbol(wh)))
    assert {k: v for k, v in saved.items() if k != "run"} == now
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert f"{now['ledgers_that_add_up']} of {now['runs']} ledgers" in readme
    v = now["rules"]["sma"]
    assert (f"ended above buy and hold on {v['ended_above_buy_and_hold']} of {v['symbols']} symbols "
            f"(median return {v['median_return']:.1%} against {v['median_hold_return']:.1%}, median "
            f"worst drawdown {v['median_worst_drawdown']:.1%} against "
            f"{v['median_hold_worst_drawdown']:.1%})") in readme


def test_the_trade_explained_in_how_it_works_is_the_one_in_the_ledger(wh):
    guide = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    text = " ".join(guide[guide.index("### Testing a rule on past prices"):guide.index("## 7. ")].split())
    r = rb.run(wh, "KO")
    t = r.trades[9]
    assert (t.number, t.signal_date, t.fill_date, t.exit_date, t.reason) == (
        10, date(2018, 1, 4), date(2018, 1, 5), date(2018, 2, 5), rb.STOP)
    assert t.units == pytest.approx(0.01 * t.signal_equity / (2 * t.atr), abs=1e-5)
    for figure in (f"close, ${t.signal_close:.2f}", f"average, ${t.reading[1]:.2f}",
                   f"Equity is ${t.signal_equity:,.2f}", f"ATR is ${t.atr:.5f}", f"= {t.units:.3f} units",
                   f"at the open of ${t.fill_price:.2f}", f"= ${t.entry_value:,.2f}",
                   f"a cost of ${t.entry_cost:.2f}", f"= ${t.stop:.2f}",
                   f"sold at ${t.exit_price:.2f}: ${t.exit_value:,.2f}", f"cost of ${t.exit_cost:.2f}",
                   f"-${t.entry_value - t.exit_value:.2f}", f"Costs ${t.cost:.2f}", f"-${-t.profit:.2f}"):
        assert figure in text, figure
    after = next(d for d in r.days if d.date == t.exit_date)
    peak = next(d for d in r.days if d.date == date(2018, 1, 26))
    assert f"= ${after.equity:,.2f}" in text and f"${peak.equity:,.2f}" in text
    assert t.dividends == 0 and f"into ${r.final:,.2f}" in text and f"gave ${r.hold_final:,.2f}" in text
    assert f"over {len(r.trades)} trades" in text


# ------------------------------------------------------------------ too little history

def test_too_little_history_gives_the_reason_and_no_result(wh):
    # Bitcoin's stored prices start on 2024-03-28; 749 of its 999 closes come
    # before the holdout.
    for period, starts in (("5y", "2021-04-15"), ("3y", "2023-04-15")):
        r = rb.run(wh, "BTCUSDT", period=period)
        assert r.days == [] and r.trades == []
        assert r.problem.startswith("Not enough history: BTCUSDT has 749 closes before its holdout, "
                                    "2024-03-28 to 2026-04-15")
        assert starts in r.problem
        live, box, equity, drawdown, ledger = view.rule_test_panel(wh, "BTCUSDT", period=period)
        assert live == r.problem and box is None and ledger is None
        assert len(equity.data) == len(drawdown.data) == 0
    assert rb.run(wh, "BTCUSDT", period="all").problem is None
    # The SMA is defined at the 50th close; a year of closes must follow it.
    bars, dividends = rb.load(wh, "KO")
    assert rb.run_bars(bars[:50 + rb.MIN_DAYS], dividends, "KO").problem is None
    short = rb.run_bars(bars[:50 + rb.MIN_DAYS - 1], dividends, "KO")
    assert "at least 252 more closes" in short.problem and short.days == []
    assert rb.run_bars(bars[:10], dividends, "KO", "rsi").problem.startswith("Not enough history")
    assert rb.run(wh, "").problem.startswith("No stored price")


def test_a_period_starts_on_the_last_close_on_or_before_its_first_day(wh):
    r = rb.run(wh, "KO", period="3y")
    assert r.days[-1].date == date(2024, 6, 20)      # the last close before the holdout
    assert r.days[0].date == date(2021, 6, 18) and r.days[0].equity == rb.START_CASH


def test_settings_out_of_range_or_empty_are_named_not_replaced(wh):
    r = rb.run(wh, "KO", settings=rb.Settings(cost_bps=None, risk_pct=50))
    assert r.days == []
    assert r.problem == ("Cost per side must be a number from 0 to 200 basis points. "
                         "Risk per trade must be a number from 0.1 to 10% of equity.")
    assert rb.Settings(stop_atr=float("nan")).problems() and rb.Settings().problems() == []


# ------------------------------------------------------------------ the section

def _walk(c):
    if c is None:
        return
    yield c
    kids = getattr(c, "children", None)
    for k in kids if isinstance(kids, (list, tuple)) else [kids]:
        if k is not None:
            yield from _walk(k)


def test_the_ledger_table_prints_every_trade(wh):
    r = rb.run(wh, "KO")
    table = view.ledger_table(r).children
    assert vt.text_of(table.children[0]).startswith("Trade Signal Bought Price Size Stop Sold Price "
                                                    "Exit reason Dividends Cost Profit or loss")
    rows = table.children[1].children
    assert len(rows) == len(r.trades) > 20
    t, cells = r.trades[0], [vt.text_of(c) for c in rows[0].children]
    assert cells == ["1", str(t.signal_date), str(t.fill_date), f"${t.fill_price:,.2f}",
                     f"{t.units:,.4f}", f"${t.stop:,.2f}", str(t.exit_date), f"${t.exit_price:,.2f}",
                     t.reason, f"${t.dividends:,.2f}", f"${t.cost:,.2f}", view.usd(t.profit)]
    assert view.usd(-1234.5) == "-$1,234.50"


def test_the_section_shows_no_hit_rate_no_current_signal_and_no_advice(wh):
    """docs/ROADMAP.md, Design changes: what the removed Memory tab did must
    not come back through this section."""
    parts = [view.rule_test_section()]
    for symbol in ("KO", "BTCUSDT", "CVNA"):
        for rule in rb.RULES:
            parts += [p for p in view.rule_test_panel(wh, symbol, rule) if not vt.is_figure(p)]
    text = " ".join(vt.text_of(p) for p in parts).lower()
    for phrase in ("hit rate", "win rate", "winning", "winners", "% of trades", "you should",
                   "recommend", "outperform", "beats", "buy now", "currently", "signal today"):
        assert phrase not in text, phrase
    assert "it is not advice" in text and "not connected to a broker" in text
    # Nothing is decided at the last close, and that is all the data can show.
    for rule in rb.RULES:
        r = rb.run(wh, "KO", rule)
        assert r.days[-1].decision == "" and r.days[-1].units == 0
        assert r.trades[-1].signal_date < r.days[-1].date
    roadmap = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    changes = roadmap[roadmap.index("## Design changes"):]
    assert "rules_backtest.py" in changes and "hit rate" in changes


def test_the_callback_answers_and_shows_the_rsi_levels_with_the_rsi_rule(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    key = next(k for k in app.callback_map if "rb-live.children" in k)
    outputs = [{"id": i, "property": p} for i, p in re.findall(r"([\w-]+)\.(\w+)", key)]
    values = dict(zip(view.INPUT_IDS, (10, 2, 1, 2, 20, 30, 70)))

    def ask(**change):
        now = {"symbol": "KO", "rb-rule": "sma", "rb-period": "all", **values, "theme-light": True,
               "reduced-motion": True, **change}
        inputs = [{"id": i, "property": "data" if i == "reduced-motion" else "value", "value": v}
                  for i, v in now.items()] + [{"id": "wr-last", "property": "data", "value": None}]
        got = client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs, "changedPropIds": ["symbol.value"], "inputs": inputs})
        assert got.status_code == 200
        return got.get_json()["response"]
    out = ask()
    assert out["rb-live"]["children"].startswith("KO on 'Close above its 50-day SMA'")
    assert [t["name"] for t in out["rb-equity"]["figure"]["data"]] == [view.HOLD_TRACE, view.RULE_TRACE]
    assert out["rb-equity"]["figure"]["layout"]["transition"]["duration"] == 0
    assert out["rb-rsi-low-col"]["style"] == {"display": "none"}
    out = ask(**{"rb-rule": "rsi"})
    assert out["rb-rsi-low-col"]["style"] is None and "RSI(14)" in out["rb-live"]["children"]
    assert ask(**{"rb-stop-atr": None})["rb-live"]["children"].startswith("Stop distance must be")
    assert ask(symbol=None)["rb-live"]["children"].startswith("No stored price")


def test_charts_mark_the_limit_and_the_day_it_was_reached(wh):
    r = rb.run(wh, "KO", settings=rb.Settings(drawdown_pct=5))
    assert r.stopped is not None
    fig = view.drawdown_figure(r)
    assert sorted(str(s.x0) for s in fig.layout.shapes if s.x0 == s.x1) == [str(r.stopped)]
    assert [s.y0 for s in fig.layout.shapes if s.y0 == s.y1] == [-5]
    assert len(view.equity_figure(r).layout.shapes) == 1
    assert f"reached at the close of {r.stopped}" in view.limits_sentence(r)


# ------------------------------------------------------------------ the view trace

@pytest.fixture(scope="module")
def ctx(wh):
    return vt.context(wh)


def traced(ctx, symbol: str, panel) -> vt.Ledger:
    ledger = vt.Ledger()
    vt.check_rule_test(vt.Card(ledger, symbol, "rule test"), ctx.sources(symbol), *panel)
    return ledger


@pytest.mark.parametrize("symbol", ["KO", "CVNA", "AMZN"])
def test_the_view_trace_replays_the_default_rule_from_the_raw_file(wh, ctx, symbol):
    panel = view.rule_test_panel(wh, symbol)
    ledger = traced(ctx, symbol, panel)
    assert ledger.failures == []
    assert ledger.checked > 4 * len(panel[2].data[0].x) + 12 * len(rb.run(wh, symbol).trades)


def test_the_view_trace_catches_a_moved_point_and_a_changed_cell(wh, ctx):
    panel = view.rule_test_panel(wh, "KO")
    line = panel[2].data[1]
    ys = list(line.y)
    ys[700] += 0.01
    line.y = ys
    assert [f["where"] for f in traced(ctx, "KO", panel).failures] == [f"rule equity {line.x[700]}"]
    panel = view.rule_test_panel(wh, "KO")
    row = panel[4][1].children.children[1].children[4]
    row.children[-1].children = "$0.01"
    assert [f["where"] for f in traced(ctx, "KO", panel).failures] == ["trade 5 profit or loss"]
