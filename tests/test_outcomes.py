"""The range of one-year outcomes (outcomes.py)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from equity_desk import chance as ch
from equity_desk import outcomes as oc
from equity_desk import rules_backtest as rb


# ------------------------------------------------------------------ two paths by hand

def test_two_blocks_five_days_worked_by_hand():
    # Five past days changed the equity by +2%, -4%, -5%, +3% and +1%. A year
    # of five days is built from two blocks of three; the second is cut to two.
    # The drawdown limit is 8%.
    #
    # Path A: the block from day 2 (-4%, -5%, +3%), then from day 1 (+2%, -4%).
    #   day 1  10,000.00 x 0.96 = 9,600.00   4.00% under the highest, 10,000.00
    #   day 2   9,600.00 x 0.95 = 9,120.00   8.80% under: at the limit of 8%
    #   days 3 to 5 in cash: the year ends at $9,120.00, worst drawdown -8.80%.
    #   Held on without a limit: 9,120.00 x 1.03 x 1.02 x 0.96 = 9,198.21312,
    #   $9,198.21; the later closes stay above 9,120, so the worst is the same.
    #
    # Path B: the block from day 3 (-5%, +3%, +1%), then from day 1 (+2%, -4%).
    #   9,500.00; 9,785.00; 9,882.85; 10,080.507 (a new high); 9,677.28672.
    #   Worst: 5.00% under 10,000 on day 1 (day 5 is 4.00% under 10,080.51).
    #   The limit is not reached: $9,677.29.
    past = np.array([0.02, -0.04, -0.05, 0.03, 0.01])
    days = np.array([[1, 2, 3, 0, 1], [2, 3, 4, 0, 1]])
    ruled = oc.replay(past[days], 8)
    assert ruled.final.tolist() == [9_120.00, 9_677.29]
    assert ruled.worst == pytest.approx([-0.088, -0.05], abs=1e-12)
    assert ruled.hit.tolist() == [2, 0]
    assert (ruled.losing, ruled.reached) == (1.0, 0.5)
    held = oc.replay(past[days], 8, stops=False)
    assert held.final.tolist() == [9_198.21, 9_677.29]
    assert held.worst == pytest.approx([-0.088, -0.05], abs=1e-12)
    assert held.hit.tolist() == [2, 0]
    # Percentiles of the two ends, 9,120.00 and 9,677.29, lie between them in
    # proportion: the 25th is 9,120 + 0.25 x 557.29 = 9,259.3225.
    assert ruled.dollars()[1:3] == pytest.approx([9_259.3225, 9_398.645])


def test_a_fall_exactly_to_the_limit_counts():
    # 0.9 x 0.9 = 0.81 in binary floats is a hair off; 19% is still reached.
    p = oc.replay(np.array([[-0.1, -0.1, 0.5]]), 19)
    assert p.hit.tolist() == [2] and p.final.tolist() == [8_100.00]
    assert oc.replay(np.array([[-0.1, -0.1, 0.5]]), 19.01).final.tolist() == [12_150.00]


# ------------------------------------------------------------------ the draws

@pytest.mark.parametrize("block, year", [(1, 252), (21, 252), (21, 365), (126, 252), (50, 252)])
def test_a_year_is_whole_blocks_of_consecutive_days_with_the_last_one_cut(block, year):
    order = oc.draw(700, block, year, 2_000)
    assert order.shape == (2_000, year) and order.min() == 0 and order.max() == 699
    inside = np.arange(1, year) % block != 0
    assert (np.diff(order, axis=1)[:, inside] == 1).all()
    starts = order[:, ::block]
    assert starts.max() <= 700 - block
    # Every start is equally likely: the mean of uniform draws, within 4 standard errors.
    span = 700 - block + 1
    assert abs(starts.mean() - (span - 1) / 2) < 4 * span / math.sqrt(12 * starts.size)


def test_a_fixed_seed_gives_the_same_figures_every_time(wh):
    a, b = (oc.run(wh, "KO") for _ in range(2))
    assert (a.ruled.final == b.ruled.final).all() and (a.held.worst == b.held.worst).all()
    bars, dividends = rb.load(wh, "KO")
    c = oc.run_bars(bars, dividends, "KO", 252, seed=1)
    assert (c.ruled.final != a.ruled.final).any()


def test_blocks_of_one_day_match_the_closed_form():
    # Independent days of one volatility. A year's growth is a product of T
    # independent factors 1 + r, where r is one of the past days, drawn evenly.
    # With m and s the mean and standard deviation (/ n) of those days:
    #   mean of the product = (1 + m)^T
    #   its variance        = ((1 + m)^2 + s^2)^T - (1 + m)^(2T)
    # Tolerance: the mean within 4 standard errors, sd / sqrt(10,000) each; the
    # standard deviation within 4% of itself (its own standard error is near
    # 1% here, as the product is a little skewed).
    past = np.random.default_rng(7).normal(0.0005, 0.012, 1_500)
    for year in (252, 365):
        growth = oc.replay(past[oc.draw(len(past), 1, year)], oc.NO_LIMIT).final / 10_000
        m, s = past.mean(), past.std()
        mean = (1 + m) ** year
        sd = math.sqrt(((1 + m) ** 2 + s ** 2) ** year - (1 + m) ** (2 * year))
        assert growth.mean() == pytest.approx(mean, abs=4 * sd / 100)
        assert growth.std() == pytest.approx(sd, rel=0.04)


# ------------------------------------------------------------------ one stored symbol, again in plain Python

def _plain(changes: list[float], order: list[list[int]], limit: float, stops: bool) -> list[tuple]:
    out = []
    for path in order:
        value = peak = 1.0
        worst, hit = 0.0, 0
        for day, i in enumerate(path, start=1):
            value *= 1 + changes[i]
            peak = max(peak, value)
            worst = min(worst, value / peak - 1)
            if not hit and value <= peak * (1 - limit / 100) + 1e-12:
                hit = day
                if stops:
                    break
        out.append((math.floor(value * 10_000 * 100 + 0.5 + 1e-6) / 100, worst, hit))
    return out


def test_all_paths_of_coca_cola_equal_a_plain_loop(wh):
    # A limit of 5%, so that about a third of the rule's paths stop.
    s = rb.Settings(drawdown_pct=5)
    o = oc.run(wh, "KO", settings=s)
    bars, dividends = rb.load(wh, "KO")
    r = rb.simulate(bars, dividends, rb.signals(bars, o.rule, s), rb.Settings(drawdown_pct=100), 49)
    order = oc.draw(len(r.days) - 1, 21, 252).tolist()
    assert len(order) == 10_000 and 0.2 < o.ruled.reached < 0.5
    for p, name, stops in ((o.ruled, "equity", True), (o.held, "hold_equity", False)):
        e = [getattr(d, name) for d in r.days]
        plain = _plain([b / a - 1 for a, b in zip(e, e[1:])], order, 5, stops)
        assert p.final.tolist() == [x[0] for x in plain]
        assert p.worst.tolist() == [x[1] for x in plain]
        assert p.hit.tolist() == [x[2] for x in plain]


def test_the_limit_is_enforced_inside_the_path_and_only_once(wh):
    # The rule test itself is stopped by a 4% limit, and then sits in cash: the
    # daily results drawn from must not hold that stretch.
    s = rb.Settings(drawdown_pct=4)
    assert rb.run(wh, "KO", settings=s).stopped is not None
    tight, loose = oc.run(wh, "KO", settings=s), oc.run(wh, "KO", settings=rb.Settings(drawdown_pct=90))
    assert tight.trades == loose.trades == 63 and loose.ruled.reached == 0
    assert (tight.held.final == loose.held.final).all()
    hit = tight.ruled.hit > 0
    assert (tight.ruled.final[~hit] == loose.ruled.final[~hit]).all()
    assert (tight.ruled.worst[hit] <= -0.04 + 1e-9).all() and (tight.ruled.worst[~hit] > -0.04).all()
    assert tight.ruled.reached == (loose.ruled.worst <= -0.04 + 1e-12).mean()
    shares = [oc.run(wh, "KO", settings=rb.Settings(drawdown_pct=d)).ruled.reached for d in (4, 6, 8, 12)]
    assert shares == sorted(shares, reverse=True)


# ------------------------------------------------------------------ when there is no range

def test_too_little_history_or_too_few_trades_gives_the_reason(wh):
    why = oc.run(wh, "KO", "rsi", period="3y").problem
    assert why.startswith("Too few trades for a range of years: 'RSI(14)") and "made 9 trades on KO" in why
    assert oc.run(wh, "BTCUSDT", period="5y").problem.startswith("Not enough history")
    # 330 closes are enough for a rule test, and for a year of 252 days, but
    # not for crypto's 365.
    bars = ch.simulated_bars(3, 330)
    assert oc.run_bars(bars, {}, "X", 252, paths=10).problem is None
    o = oc.run_bars(bars, {}, "X", 365, paths=10)
    assert o.problem == ("Not enough history for a range of years: the rule test has 280 daily changes of X "
                         "before its holdout, and a year has 365.")
    for bad in (None, 0, 127, 2.5, float("nan"), True):
        assert oc.run(wh, "KO", block=bad).problem == "Block length must be a whole number from 1 to 126 days."
    assert "Cost per side" in oc.run(wh, "KO", settings=rb.Settings(cost_bps=None)).problem
