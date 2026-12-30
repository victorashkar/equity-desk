"""Technical indicators written from their textbook definitions.

Every function takes a list of closing prices (oldest first) and returns a list
of the same length. Positions where the indicator is not yet defined (not
enough history) hold None, so a chart never draws a made-up warm-up value.

* SMA(n): arithmetic mean of the last n closes.
* EMA(n): exponential moving average with alpha = 2 / (n + 1), seeded with the
  SMA of the first n closes:  EMA_t = alpha * close_t + (1 - alpha) * EMA_t-1.
* RSI(n): J. Welles Wilder's relative strength index (1978). The first average
  gain and loss are simple means of the first n close-to-close changes; after
  that Wilder's smoothing applies, avg_t = (avg_t-1 * (n - 1) + x_t) / n, which
  is an EMA with alpha = 1 / n. RSI = 100 - 100 / (1 + avg gain / avg loss).
  With no losses in the window the RSI is 100; with no change at all it is
  undefined and left as None.
* MACD(12, 26, 9): Gerald Appel's MACD line = EMA(12) - EMA(26); signal line =
  EMA(9) of the MACD line, starting where the MACD line starts; histogram =
  MACD - signal.
* Bollinger bands(20, 2): middle = SMA(20); upper and lower = middle +/- 2
  standard deviations of the same 20 closes. John Bollinger uses the population
  standard deviation (divide by n, not n - 1), and so does this module.
* ATR(n): Wilder's average true range. A day's true range is the largest of
  high - low, |high - previous close| and |low - previous close|, so an
  overnight gap counts. The first ATR is the mean of the first n true ranges
  (it needs a previous close, so it sits at position n), then Wilder's
  smoothing as in the RSI. It needs the highs and lows as well as the closes;
  the rule test (rules_backtest.py) sets its stop from it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

Series = list[float | None]

SMA_OVERLAY = 50
RSI_PERIOD = 14
MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9
BOLLINGER_PERIOD, BOLLINGER_K = 20, 2.0
RSI_OVERBOUGHT, RSI_OVERSOLD = 70, 30
ATR_PERIOD = 14


def _check_period(n: int) -> None:
    if n < 1:
        raise ValueError(f"period must be at least 1, got {n}")


def sma(values: Sequence[float], n: int) -> Series:
    """Simple moving average; None for the first n - 1 positions."""
    _check_period(n)
    out: Series = [None] * len(values)
    window_sum = 0.0
    for i, v in enumerate(values):
        window_sum += v
        if i >= n:
            window_sum -= values[i - n]
        if i >= n - 1:
            out[i] = window_sum / n
    return out


def _ema_from(values: Sequence[float | None], n: int, alpha: float) -> Series:
    """EMA with the given alpha, seeded with the SMA of the first n defined
    values. Leading None values (an input that is itself still warming up) are
    skipped; the input must have no gaps after its first defined value."""
    out: Series = [None] * len(values)
    start = next((i for i, v in enumerate(values) if v is not None), len(values))
    seed_end = start + n - 1
    if seed_end >= len(values):
        return out
    prev = sum(values[start:seed_end + 1]) / n
    out[seed_end] = prev
    for i in range(seed_end + 1, len(values)):
        prev = alpha * values[i] + (1 - alpha) * prev
        out[i] = prev
    return out


def ema(values: Sequence[float | None], n: int) -> Series:
    """Exponential moving average, alpha = 2 / (n + 1), seeded with an SMA."""
    _check_period(n)
    return _ema_from(values, n, 2 / (n + 1))


def rsi(closes: Sequence[float], n: int = RSI_PERIOD) -> Series:
    """Wilder's RSI. The first value appears at position n (it needs n changes)."""
    _check_period(n)
    out: Series = [None] * len(closes)
    if len(closes) <= n:
        return out
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    avg_gain = sum(max(c, 0.0) for c in changes[:n]) / n
    avg_loss = sum(max(-c, 0.0) for c in changes[:n]) / n
    out[n] = _rsi_value(avg_gain, avg_loss)
    for i in range(n, len(changes)):
        c = changes[i]
        avg_gain = (avg_gain * (n - 1) + max(c, 0.0)) / n
        avg_loss = (avg_loss * (n - 1) + max(-c, 0.0)) / n
        out[i + 1] = _rsi_value(avg_gain, avg_loss)
    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float | None:
    if avg_loss == 0:
        return None if avg_gain == 0 else 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


@dataclass(frozen=True)
class Macd:
    macd: Series
    signal: Series
    histogram: Series


def macd(closes: Sequence[float], fast: int = MACD_FAST, slow: int = MACD_SLOW,
         signal: int = MACD_SIGNAL) -> Macd:
    """MACD line, signal line and histogram. With 12/26/9 the MACD line starts
    at position 25 and the signal and histogram at position 33."""
    if fast >= slow:
        raise ValueError("the fast period must be shorter than the slow period")
    fast_ema, slow_ema = ema(closes, fast), ema(closes, slow)
    line: Series = [f - s if f is not None and s is not None else None
                    for f, s in zip(fast_ema, slow_ema)]
    sig = ema(line, signal)
    hist: Series = [m - s if m is not None and s is not None else None
                    for m, s in zip(line, sig)]
    return Macd(line, sig, hist)


@dataclass(frozen=True)
class Bollinger:
    middle: Series
    upper: Series
    lower: Series


def bollinger(closes: Sequence[float], n: int = BOLLINGER_PERIOD,
              k: float = BOLLINGER_K) -> Bollinger:
    """Bollinger bands: SMA(n) +/- k population standard deviations."""
    middle = sma(closes, n)
    upper: Series = [None] * len(closes)
    lower: Series = [None] * len(closes)
    for i, m in enumerate(middle):
        if m is None:
            continue
        window = closes[i - n + 1:i + 1]
        sd = math.sqrt(sum((x - m) ** 2 for x in window) / n)
        upper[i], lower[i] = m + k * sd, m - k * sd
    return Bollinger(middle, upper, lower)


def atr(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float],
        n: int = ATR_PERIOD) -> Series:
    """Wilder's average true range. The first value appears at position n."""
    _check_period(n)
    out: Series = [None] * len(closes)
    if len(closes) <= n:
        return out
    ranges = [max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
              for i in range(1, len(closes))]
    prev = sum(ranges[:n]) / n
    out[n] = prev
    for i in range(n, len(ranges)):
        prev = (prev * (n - 1) + ranges[i]) / n
        out[i + 1] = prev
    return out
