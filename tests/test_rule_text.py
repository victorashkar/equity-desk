"""The grammar that reads a rule written in plain English (rule_text.py)."""

from __future__ import annotations

import ast
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from equity_desk import chance as ch
from equity_desk import indicators as ind
from equity_desk import queries
from equity_desk import rule_text as rt
from equity_desk import rules_backtest as rb

SRC = Path(rt.__file__).parent
SELL = ", sell when RSI is above 70"
BUY = "buy when RSI is below 30, "

# (what is typed, the fixed sentence it must be read as)
READ = [
    ("buy when the close is above the 100-day average and RSI is below 60, sell when MACD falls below its signal",
     "Buy when the close is above the 100-day average and the RSI(14) is below 60; sell when the MACD line "
     "crosses below the MACD signal line."),
    ("Buy if RSI < 30; sell if RSI > 70.",
     "Buy when the RSI(14) is below 30; sell when the RSI(14) is above 70."),
    ("buy when RSI is below 30 and hold until it is above 70",
     "Buy when the RSI(14) is below 30; sell when the RSI(14) is above 70."),
    ("sell when RSI is above 70, buy when it is below 30",
     "Buy when the RSI(14) is below 30; sell when the RSI(14) is above 70."),
    ("enter when the 20-day SMA crosses above the 50-day SMA and exit when it crosses below the 50-day SMA",
     "Buy when the 20-day average crosses above the 50-day average; sell when the 20-day average crosses "
     "below the 50-day average."),
    ("go long when EMA(12) is over EMA(26), get out when EMA(12) is at or under EMA(26)",
     "Buy when the 12-day exponential average is above the 26-day exponential average; sell when the 12-day "
     "exponential average is at or below the 26-day exponential average."),
    ("buy the stock when the closing price rises above the upper Bollinger band, sell it when the price drops "
     "below the middle band",
     "Buy when the close crosses above the upper Bollinger band; sell when the close crosses below the middle "
     "Bollinger band."),
    ("buy when MACD is above zero and the ATR is below 3% of the close, sell when MACD is at most 0",
     "Buy when the MACD line is above zero and the ATR(14) is below 3% of the close; sell when the MACD line is "
     "at or below zero."),
    ("buy when the MACD histogram is above 0 or RSI is below 25.5, sell when the histogram is no longer above zero",
     "Buy when the MACD histogram is above zero or the RSI(14) is below 25.5; sell when the MACD histogram is at "
     "or below zero."),
    ("buy when the 7-day RSI is at least 50, sell when the 7 day relative strength index is not above 45",
     "Buy when the RSI(7) is at or above 50; sell when the RSI(7) is at or below 45."),
    ("buy when RSI is above 30 and below 60, sell when MACD crosses back below the signal line",
     "Buy when the RSI(14) is above 30 and the RSI(14) is below 60; sell when the MACD line crosses below the "
     "MACD signal line."),
    ("buy when the price is greater than the moving average of the last 200 days, sell when the price is less than "
     "the 200-day simple moving average",
     "Buy when the close is above the 200-day average; sell when the close is below the 200-day average."),
    ("buy when the lower Bollinger band is above the close, sell when close >= sma 20",
     "Buy when the lower Bollinger band is above the close; sell when the close is at or above the 20-day "
     "average."),
    ("BUY WHEN THE CLOSE IS ABOVE THE 50-DAY EXPONENTIAL MOVING AVERAGE" + SELL.upper(),
     "Buy when the close is above the 50-day exponential average; sell when the RSI(14) is above 70."),
    ("buy when RSI is below 30 or RSI is below 30, sell when RSI(14) goes above 70",
     "Buy when the RSI(14) is below 30; sell when the RSI(14) crosses above 70."),
    ("buy when the average true range is under 2 % of the close" + SELL,
     "Buy when the ATR(14) is below 2% of the close; sell when the RSI(14) is above 70."),
]

# (what is typed, the kind of refusal, the words it must name)
REFUSED = [
    # an unknown indicator
    ("buy when VWAP is above the close" + SELL, "unknown words", ("vwap",)),
    ("buy when the stochastic is below 20" + SELL, "unknown words", ("stochastic",)),
    ("buy when volume is above average volume" + SELL, "unknown words", ("volume",)),
    ("buy when the P/E is below 15" + SELL, "unknown words", ("p", "/", "e")),
    # no sell condition, or no buy condition
    ("buy when RSI is below 30", "no sell", ()),
    ("buy when the close is above the 50-day average and MACD is above zero.", "no sell", ()),
    ("sell when RSI is above 70", "no buy", ()),
    # a price target
    (BUY + "sell when the close is above 200", "price target", ("200",)),
    (BUY + "sell when the price reaches $1,250.50", "price target", ("reaches", "$")),
    (BUY + "sell at my target", "price target", ("my", "target")),
    # a request for a current signal or for advice
    ("should I buy KO today?", "current signal", ("should", "i", "ko", "today", "?")),
    ("what does the RSI rule say now", "current signal", ("what", "does", "rule", "say", "now")),
    ("buy tomorrow when RSI is below 30" + SELL, "current signal", ("tomorrow",)),
    # short selling
    ("short when RSI is above 70, cover when RSI is below 30", "short", ("short", "cover")),
    # words that leave something open
    ("buy when the close is above the moving average" + SELL, "no period", ("average",)),
    ("buy when the close is above the SMA" + SELL, "no period", ("sma",)),
    ("buy when the close is near the 50-day average" + SELL, "unknown words", ("near",)),
    ("buy when RSI is low" + SELL, "unknown words", ("low",)),
    ("buy when the close crosses the 50-day average" + SELL, "not understood", ("the",)),
    ("buy when the close is above the Bollinger band" + SELL, "not understood", ("bollinger",)),
    ("buy when RSI is below 30 and MACD is above zero or the close is above the 50-day average" + SELL,
     "and with or", ("and", "or")),
    ("buy when RSI is below 30 and the close is above the 50-day average, sell when it is below the 20-day average",
     "not understood", ("it",)),
    ("buy when it is above 70" + SELL, "not understood", ("it",)),
    ("buy when RSI is below thirty" + SELL, "unknown words", ("thirty",)),
    ("buy when RSI is below 30, RSI is above 20" + SELL, "not understood", ("rsi",)),
    ("buy the close" + SELL, "not understood", ("the",)),
    # comparisons that mean nothing
    ("buy when RSI is above the close" + SELL, "unlike", ("the", "close")),
    ("buy when MACD is above 1.5" + SELL, "unlike", ("1.5",)),
    ("buy when the ATR is above 3" + SELL, "unlike", ("3",)),
    ("buy when RSI is below 130" + SELL, "level", ("130",)),
    ("buy when the close is above the close" + SELL, "itself", ("the", "close")),
    ("buy when the close is above the 1-day average" + SELL, "period", ("1",)),
    ("buy when the close is above the 20.5-day average" + SELL, "period", ("20.5",)),
    ("buy when the close is above the 1,000-day average" + SELL, "period", ("1,000",)),
    ("buy when the 20-day ATR is above 3% of the close" + SELL, "fixed period", ("20",)),
    ("buy when RSI is above 70 and MACD is above zero" + SELL, "never buys", ()),
    ("buy when RSI is below 30, buy when MACD is above zero" + SELL, "twice", ("buy",)),
    # not a sentence, or something that looks like code
    ("", "empty", ()),
    ("buy when", "unfinished", ()),
    ("buy when RSI is below 30" + SELL + " " * 400 + "x" * 400, "too long", ()),
    ("__import__('os').system('echo hacked')", "unknown words",
     ("_", "import", "'", "os", "system", "echo", "hacked")),
    ("buy when close > sma(close, 50); sell when eval(1)", "unknown words", ("eval",)),
]


def test_at_least_40_sentences_are_tested():
    assert len({t for t, *_ in (*READ, *REFUSED)}) >= 40
    assert len(READ) + len(REFUSED) == len({t for t, *_ in (*READ, *REFUSED)})


@pytest.mark.parametrize("text, fixed", READ)
def test_a_sentence_is_read_and_written_back(text, fixed):
    logic = rt.parse(text)
    assert isinstance(logic, rt.Logic), logic
    assert rt.sentence(logic) == fixed
    # The fixed form is itself a sentence of the grammar, with the same meaning.
    assert rt.parse(fixed) == logic and rb.written(logic).key == fixed


@pytest.mark.parametrize("text, kind, words", REFUSED)
def test_a_refusal_names_the_words_and_guesses_nothing(text, kind, words):
    got = rt.parse(text)
    assert isinstance(got, rt.Refusal), got
    assert (got.kind, got.words) == (kind, words)
    if kind in ("unknown words", "current signal", "not understood"):
        assert all(f"'{w}'" in got.message for w in words)
    assert got.message.endswith(".")


def test_the_code_shows_the_comparisons_made():
    logic = rt.parse(READ[0][0])
    assert rt.code(logic) == (
        "sell = crosses_below(macd(close), macd_signal(close))\n"
        "buy  = close > sma(close, 100) and rsi(close, 14) < 60 and not sell")
    logic = rt.parse("buy when RSI is below 30 or the ATR is above 2.5% of the close, sell when close < ema 20")
    assert rt.code(logic) == (
        "sell = close < ema(close, 20)\n"
        "buy  = (rsi(close, 14) < 30 or atr(high, low, close, 14) > 0.025 * close) and not sell")


def test_no_text_is_ever_executed():
    """No module a sentence passes through can turn text into code or a command."""
    for name in ("rule_text.py", "rule_loop.py", "views/written_rule.py"):
        tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                called = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                module = getattr(getattr(node.func, "value", None), "id", "")
                assert called not in ("eval", "exec", "__import__", "system", "popen", "Popen", "import_module"), name
                assert called != "compile" or module == "re", name
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
                assert not {"subprocess", "ctypes", "pickle", "importlib"} & set(names), name


# ------------------------------------------------------------------ what a condition means

def _says(text: str, closes: list[float]) -> list:
    bars = [rb.Bar(date(2020, 1, 1) + timedelta(i), c, c + 1, c - 1, c) for i, c in enumerate(closes)]
    return rb.signals(bars, rb.written(rt.parse(text)), rb.Settings()).says


def test_is_and_crosses_worked_by_hand():
    # closes       10  12  11  13  12   9   9  14
    # 2-day mean    -  11 11.5 12 12.5 10.5 9  11.5
    # above it      -   Y   N   Y   N   N   N   Y     (9 is not above 9)
    # crosses above -   -   N   Y   N   N   N   Y     (needs the close before)
    # crosses below -   -   Y   N   Y   N   N   N     (day 5 was below already)
    closes = [10, 12, 11, 13, 12, 9, 9, 14]
    E, L = rb.ENTER, rb.LEAVE
    assert _says("buy when the close is above the 2-day average, sell when the close is below the 2-day average",
                 closes) == [None, E, L, E, L, L, 0, E]
    assert _says("buy when the close crosses above the 2-day average, sell when it crosses below the 2-day average",
                 closes) == [None, None, L, E, L, 0, 0, E]
    # Both parts hold on day 1, 3 and 7: selling wins.
    assert _says("buy when the close is above the 2-day average, sell when the close is at or above the 2-day average "
                 "or the close is below the 3-day average", closes)[3] == L


def test_and_or_and_the_percentage_of_the_close_worked_by_hand():
    # A close that never moves with highs and lows one dollar away: the ATR is 2
    # dollars, 4% of a close of 50 and no more.
    flat = [50.0] * 20
    sell = ", sell when the close is below the 2-day average"
    assert _says("buy when the ATR is at least 4% of the close" + sell, flat)[14:] == [1] * 6
    assert _says("buy when the ATR is above 4% of the close" + sell, flat)[14:] == [0] * 6
    both = "buy when the ATR is at least 4% of the close {} the close is above the 2-day average" + sell
    assert _says(both.format("and"), flat)[14:] == [0] * 6
    assert _says(both.format("or"), flat)[14:] == [1] * 6


# ------------------------------------------------------------------ the four fixed rules as sentences

def test_the_four_rules_as_sentences_give_todays_ledgers_on_every_symbol(wh):
    s, runs = rb.Settings(), 0
    for symbol, _ in queries.symbols(wh):
        bars, dividends = rb.load(wh, symbol)
        for key, text in rb.AS_SENTENCES.items():
            logic = rt.parse(text.format(low=s.rsi_low, high=s.rsi_high))
            fixed = rb.run_bars(bars, dividends, symbol, key)
            own = rb.run_bars(bars, dividends, symbol, rb.written(logic))
            assert own.problem == fixed.problem
            # Every trade with its reading, sizes, prices, costs and reason, and
            # every day of both curves.
            assert own.trades == fixed.trades and own.days == fixed.days, (symbol, key)
            assert (own.refused, own.stopped) == (fixed.refused, fixed.stopped)
            runs += bool(fixed.trades)
    assert runs == 416


@pytest.mark.parametrize("text", [t for t, _ in READ])
def test_many_histories_at_once_read_the_same(wh, text):
    """chance.py reads a written rule on 1,000 shuffled histories at once; it must
    say what rules_backtest.signals says on each."""
    bars, dividends = rb.load(wh, "KO")
    bars = bars[:600]
    rule, s = rb.written(rt.parse(text)), rb.Settings()
    start = rb.signals(bars, rule, s).first_ready()
    mixed = ch.shuffled_prices(bars, dividends, start, 2)
    said, atr = ch.signals_many(mixed, rule, s, start)
    for j in range(2):
        again = [rb.Bar(b.date, *(float(x[i][j]) for x in (mixed.open, mixed.high, mixed.low, mixed.close)))
                 for i, b in enumerate(bars)]
        one = rb.signals(again, rule, s)
        assert said[:, j].tolist() == one.says[start:]
        assert [float(a[j]) for a in atr[start:]] == pytest.approx(one.atr[start:], rel=1e-12)
    assert len(set(np.unique(said))) > 1


def test_no_decision_uses_a_later_price(wh):
    bars, _ = rb.load(wh, "KO")
    cut = 700
    for text, _fixed in READ:
        rule = rb.written(rt.parse(text))
        later = bars[:cut] + [replace(b, close=b.close * 3, high=b.high * 3) for b in bars[cut:]]
        a, b = (rb.signals(x, rule, rb.Settings()).says for x in (bars, later))
        assert a[:cut] == b[:cut]


def test_the_indicators_are_those_of_the_chart(wh):
    bars, _ = rb.load(wh, "KO")
    closes = [b.close for b in bars]
    of = rt.series(closes, [b.high for b in bars], [b.low for b in bars])
    bands = ind.bollinger(closes)
    assert of(rt.Term("sma", 50)) == ind.sma(closes, 50) and of(rt.Term("rsi", 14)) == ind.rsi(closes)
    assert [of(t) for t in rt.BANDS] == [bands.lower, bands.middle, bands.upper]
    assert of(rt.HISTOGRAM) == ind.macd(closes).histogram


# ------------------------------------------------------------------ the optional model

class FakeModel:
    model = "fake"

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def generate(self, system, prompt):
        self.asked.append((system, prompt))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_a_model_only_proposes_text_for_the_same_grammar():
    llm = FakeModel('"buy when RSI is below 30, sell when RSI is above 70"\nThis will make money.')
    text = rt.propose(llm, "  buy the dip  ")
    assert text == "buy when RSI is below 30, sell when RSI is above 70"
    assert llm.asked == [(rt.PROMPT, "buy the dip")]
    # What it makes up is refused like anything typed by hand.
    bad = rt.propose(FakeModel("buy when sentiment is strong, sell at $90"), "x")
    assert rt.parse(bad).kind == "price target" and "sentiment" in rt.parse(bad).words
    assert rt.propose(FakeModel(" \n "), "x") == ""
    assert len(rt.propose(FakeModel("a" * 9_999), "x")) == rt.MAX_CHARS
