"""Indicators against small worked examples computed by hand.

Short periods (3, or 2/3/2 for MACD) keep the arithmetic checkable on paper;
the code path is the same as for the 50/14/12-26-9/20 periods the chart uses.
"""

import math

import pytest

from equity_desk import indicators as ind


def approx(xs, **kw):
    return [None if x is None else pytest.approx(x, **kw) for x in xs]


def test_sma_by_hand():
    # SMA(3) of 2, 4, 6, 8, 10:
    #   day 3: (2 + 4 + 6) / 3 = 4;  day 4: (4 + 6 + 8) / 3 = 6;  day 5: (6 + 8 + 10) / 3 = 8
    assert ind.sma([2, 4, 6, 8, 10], 3) == [None, None, 4, 6, 8]


def test_ema_by_hand_seeded_with_sma():
    # EMA(3): alpha = 2 / (3 + 1) = 0.5, seeded with the SMA of the first 3 closes.
    #   day 3 (seed): (2 + 4 + 6) / 3       = 4
    #   day 4: 0.5 * 8  + 0.5 * 4           = 6
    #   day 5: 0.5 * 10 + 0.5 * 6           = 8
    #   day 6: 0.5 * 9  + 0.5 * 8           = 8.5
    assert ind.ema([2, 4, 6, 8, 10, 9], 3) == approx([None, None, 4, 6, 8, 8.5])


def test_rsi_by_hand_with_wilder_smoothing():
    # Closes 10, 11, 10.5, 12, 11, 11.5, 13; changes +1, -0.5, +1.5, -1, +0.5, +1.5. RSI(3):
    #   first averages, simple means of the first 3 changes:
    #     gain (1 + 0 + 1.5) / 3 = 0.8333,  loss (0 + 0.5 + 0) / 3 = 0.1667
    #     RS = 5,  RSI = 100 - 100 / 6 = 83.333
    #   change -1:   gain (0.8333 * 2 + 0) / 3 = 5/9,   loss (0.1667 * 2 + 1) / 3 = 4/9
    #     RS = 1.25,  RSI = 100 - 100 / 2.25 = 55.556
    #   change +0.5: gain (10/9 + 0.5) / 3 = 14.5/27,  loss (8/9) / 3 = 8/27
    #     RS = 1.8125,  RSI = 100 - 100 / 2.8125 = 64.444
    #   change +1.5: gain (29/27 + 1.5) / 3 = 69.5/81, loss (16/27) / 3 = 16/81
    #     RS = 4.34375, RSI = 100 - 100 / 5.34375 = 81.287
    got = ind.rsi([10, 11, 10.5, 12, 11, 11.5, 13], 3)
    assert got == approx([None, None, None, 83.3333, 55.5556, 64.4444, 81.2865], abs=1e-4)


def test_rsi_edge_cases():
    # Only gains: average loss is 0, RSI is 100 by definition.
    assert ind.rsi([1, 2, 3, 4, 5], 3)[3:] == [100.0, 100.0]
    # No change at all: 0 / 0 is undefined and stays missing, not 50 or 0.
    assert ind.rsi([5, 5, 5, 5], 3) == [None] * 4
    # Fewer than n + 1 closes: no RSI yet.
    assert ind.rsi([1, 2, 3], 3) == [None] * 3


def test_macd_by_hand():
    # Closes 10, 12, 11, 13, 15, 14 with fast 2, slow 3, signal 2.
    # EMA(2), alpha 2/3, seed (10 + 12) / 2 = 11:
    #   day 3: 2/3*11 + 1/3*11 = 11;  day 4: 2/3*13 + 1/3*11 = 37/3 = 12.3333
    #   day 5: 2/3*15 + 1/3*37/3 = 127/9 = 14.1111;  day 6: 2/3*14 + 1/3*127/9 = 379/27 = 14.0370
    # EMA(3), alpha 1/2, seed (10 + 12 + 11) / 3 = 11:
    #   day 4: (13 + 11) / 2 = 12;  day 5: (15 + 12) / 2 = 13.5;  day 6: (14 + 13.5) / 2 = 13.75
    # MACD = EMA(2) - EMA(3):
    #   day 3: 0;  day 4: 1/3 = 0.3333;  day 5: 14.1111 - 13.5 = 0.6111;  day 6: 14.0370 - 13.75 = 0.2870
    # Signal = EMA(2) of MACD from day 3, seed (0 + 0.3333) / 2 = 0.1667:
    #   day 5: 2/3*0.6111 + 1/3*0.1667 = 0.4630;  day 6: 2/3*0.2870 + 1/3*0.4630 = 0.3457
    # Histogram = MACD - signal: 0.1667, 0.1481, -0.0586
    m = ind.macd([10, 12, 11, 13, 15, 14], fast=2, slow=3, signal=2)
    assert m.macd == approx([None, None, 0, 0.3333, 0.6111, 0.2870], abs=1e-4)
    assert m.signal == approx([None, None, None, 0.1667, 0.4630, 0.3457], abs=1e-4)
    assert m.histogram == approx([None, None, None, 0.1667, 0.1481, -0.0586], abs=1e-4)


def test_macd_12_26_9_warm_up():
    # EMA(26) needs 26 closes (first value at position 25); the signal needs 9 MACD
    # values on top (position 25 + 8 = 33).
    closes = [100 + math.sin(i / 3) for i in range(60)]
    m = ind.macd(closes)
    assert m.macd.index(next(x for x in m.macd if x is not None)) == 25
    assert m.signal.index(next(x for x in m.signal if x is not None)) == 33
    with pytest.raises(ValueError):
        ind.macd(closes, fast=26, slow=12)


def test_bollinger_by_hand_population_sigma():
    # Bollinger(3, 2) of 10, 12, 11, 13:
    #   day 3: mean 11, deviations -1, 1, 0, variance (1 + 1 + 0) / 3 = 2/3, sigma 0.8165
    #          upper 11 + 2 * 0.8165 = 12.6330, lower 9.3670
    #   day 4: 12, 11, 13: mean 12, same deviations, upper 13.6330, lower 10.3670
    b = ind.bollinger([10, 12, 11, 13], 3, 2)
    assert b.middle == [None, None, 11, 12]
    assert b.upper == approx([None, None, 12.6330, 13.6330], abs=1e-4)
    assert b.lower == approx([None, None, 9.3670, 10.3670], abs=1e-4)


def test_period_must_be_positive():
    with pytest.raises(ValueError):
        ind.sma([1, 2], 0)


def test_sma50_on_real_closes_matches_sql_window(wh):
    # Independent check on the stored data: DuckDB's own 50-row window average.
    for symbol in ["AAPL", "SPY", "BTCUSDT"]:
        closes = [r[0] for r in wh.execute(
            "SELECT close FROM raw.prices WHERE symbol=? ORDER BY date", [symbol]).fetchall()]
        sql = [r[0] for r in wh.execute(
            "SELECT AVG(close) OVER (ORDER BY date ROWS BETWEEN 49 PRECEDING AND CURRENT ROW) "
            "FROM raw.prices WHERE symbol=? ORDER BY date", [symbol]).fetchall()]
        ours = ind.sma(closes, 50)
        assert ours[:49] == [None] * 49
        assert ours[49:] == pytest.approx(sql[49:], rel=1e-9)
        r = [x for x in ind.rsi(closes) if x is not None]
        assert len(r) == len(closes) - 14 and all(0 <= x <= 100 for x in r)


def test_atr_hand_checked():
    # ATR(3). Bars (high, low, close): (10, 8, 9), (11, 9, 10), (12, 10, 11.5),
    # (14, 13, 13.5), (13, 11, 11), (11.5, 9.5, 10).
    # True range = the largest of high - low, |high - previous close| and
    # |low - previous close|; none for the first bar.
    #   bar 1: 2, |11 - 9| = 2, 0                 -> 2
    #   bar 2: 2, |12 - 10| = 2, 0                -> 2
    #   bar 3: 1, |14 - 11.5| = 2.5, 1.5          -> 2.5   (a gap up)
    #   bar 4: 2, |13 - 13.5| = 0.5, 2.5          -> 2.5   (a fall from the close)
    #   bar 5: 2, |11.5 - 11| = 0.5, 1.5          -> 2
    # ATR at bar 3 = (2 + 2 + 2.5) / 3 = 2.166667; bar 4 = (2 x 2.166667 + 2.5) / 3
    # = 2.277778; bar 5 = (2 x 2.277778 + 2) / 3 = 2.185185.
    h, lo, c = [10, 11, 12, 14, 13, 11.5], [8, 9, 10, 13, 11, 9.5], [9, 10, 11.5, 13.5, 11, 10]
    got = ind.atr(h, lo, c, 3)
    assert got[:3] == [None] * 3
    assert got[3:] == pytest.approx([2.166667, 2.277778, 2.185185], abs=1e-6)
    assert ind.atr(h[:3], lo[:3], c[:3], 3) == [None] * 3
