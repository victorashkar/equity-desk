"""A trading rule written as an English sentence, read by a written grammar.

  buy when the close is above the 100-day average and RSI is below 60,
  sell when MACD falls below its signal

`parse` turns that into a Logic (conditions over the indicators of
indicators.py) or a Refusal. Nothing is guessed: every word has to be one the
grammar knows, and a refusal names the words that are not. The sentence is
never executed as code. It is cut into words, the words are looked up in the
tables below, and the result is plain data that `holds` compares.

The grammar, with [x] optional and | for a choice:

  rule       buy-part  then  sell-part, in either order, each exactly once
  buy-part   buy | enter | go long   [it | the stock | the shares]   when | if | once   conditions
  sell-part  sell | exit | leave | get out   [it | ...]   when | if | once   conditions
             hold until   conditions
  conditions condition, then more joined by "and", or more joined by "or"; not both in one part
  condition  indicator  comparison  indicator or number
             ("it", or nothing, repeats the indicator before it)
  indicator  the close | N-day [simple | exponential] average | SMA(N) | EMA(N) | RSI | MACD |
             its signal | MACD histogram | upper, middle or lower Bollinger band | ATR
  comparison is above | is below | is at or above | is at or below | is not above | ...
             crosses above | rises above | falls below | drops below | ...

"is above" is read at one close. "falls below" and the other words of movement
need two: at or above it at the close before, and below it at this one.

Only like is compared with like: prices with prices and averages, RSI with a
level from 0 to 100, MACD with its signal or zero, the ATR with a percentage of
the close. A close against a number of dollars is a price target, and is
refused: a level picked while looking at the chart fits that chart only.

When the buy part and the sell part both hold at one close, selling wins.

`sentence` writes a Logic back in one fixed form which the grammar reads to the
same Logic, and `code` writes it as the comparisons that are made. A local
model (`propose`) may only suggest a sentence; it goes through the same
grammar and the same confirmation as one typed by hand.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from . import indicators as ind

MAX_CHARS = 400
MAX_CONDITIONS = 4                     # in one part
PERIODS = (2, 250)                     # days of an average or of the RSI

ABOVE, BELOW, AT_ABOVE, AT_BELOW = "above", "below", "at or above", "at or below"
UP, DOWN = "crosses above", "crosses below"
SIGN = {ABOVE: ">", BELOW: "<", AT_ABOVE: ">=", AT_BELOW: "<="}


# ------------------------------------------------------------------ the rule as data

@dataclass(frozen=True)
class Term:
    """An indicator; `n` its days where they can be chosen, else 0."""
    name: str
    n: int = 0


CLOSE, MACD, SIGNAL, HISTOGRAM = Term("close"), Term("macd"), Term("signal"), Term("histogram")
ATR = Term("atr", ind.ATR_PERIOD)
BANDS = tuple(Term(f"{b} band") for b in ("lower", "middle", "upper"))
PRICE, LEVEL, MOMENTUM, HIST, RANGE = "a price", "an RSI", "a MACD", "a MACD histogram", "an ATR"


def kind(t: Term) -> str:
    return {"rsi": LEVEL, "macd": MOMENTUM, "signal": MOMENTUM, "histogram": HIST,
            "atr": RANGE}.get(t.name, PRICE)


@dataclass(frozen=True)
class Cond:
    left: Term
    op: str
    right: Term | float                # for an ATR: % of the close

    @property
    def crossing(self) -> bool:
        return self.op in (UP, DOWN)

    @property
    def upward(self) -> bool:
        return self.op in (ABOVE, AT_ABOVE, UP)


@dataclass(frozen=True)
class Part:
    conds: tuple[Cond, ...]
    join: str = "and"                  # "and" for a single condition


@dataclass(frozen=True)
class Logic:
    buy: Part
    sell: Part


@dataclass(frozen=True)
class Refusal:
    """Why a text is not a rule, and the words that stopped it."""
    kind: str
    message: str
    words: tuple[str, ...] = ()


# ------------------------------------------------------------------ writing it back

def term_text(t: Term) -> str:
    if t.name == "sma":
        return f"the {t.n}-day average"
    if t.name == "ema":
        return f"the {t.n}-day exponential average"
    if t.name in ("rsi", "atr"):
        return f"the {t.name.upper()}({t.n})"
    return {"close": "the close", "macd": "the MACD line", "signal": "the MACD signal line",
            "histogram": "the MACD histogram"}.get(t.name) or f"the {t.name.split()[0]} Bollinger band"


def _right_text(c: Cond) -> str:
    if isinstance(c.right, Term):
        return term_text(c.right)
    if kind(c.left) == RANGE:
        return f"{c.right:g}% of the close"
    return "zero" if c.right == 0 and kind(c.left) != LEVEL else f"{c.right:g}"


def cond_text(c: Cond) -> str:
    return f"{term_text(c.left)} {'' if c.crossing else 'is '}{c.op} {_right_text(c)}"


def part_text(p: Part) -> str:
    return f" {p.join} ".join(cond_text(c) for c in p.conds)


def sentence(r: Logic) -> str:
    return f"Buy when {part_text(r.buy)}; sell when {part_text(r.sell)}."


def _term_code(t: Term) -> str:
    return {"close": "close", "macd": "macd(close)", "signal": "macd_signal(close)",
            "histogram": "macd_histogram(close)", "atr": f"atr(high, low, close, {t.n})"}.get(
        t.name) or (f"bollinger_{t.name.split()[0]}(close)" if t in BANDS else
                    f"{t.name}(close, {t.n})")


def cond_code(c: Cond) -> str:
    left, right = _term_code(c.left), (_term_code(c.right) if isinstance(c.right, Term)
                                       else f"{c.right:g}")
    if kind(c.left) == RANGE:
        right = f"{c.right / 100:g} * close"
    if c.crossing:
        name = "crosses_above" if c.op == UP else "crosses_below"
        return f"{name}({left}, {right})"
    return f"{left} {SIGN[c.op]} {right}"


def code(r: Logic) -> str:
    """The comparisons made at every close, for the reader. Never run: `holds`
    works from the Logic."""
    sell, buy = (f" {p.join} ".join(cond_code(c) for c in p.conds) for p in (r.sell, r.buy))
    if r.buy.join == "or":
        buy = f"({buy})"
    return f"sell = {sell}\nbuy  = {buy} and not sell"


# ------------------------------------------------------------------ reading the indicators

def series(closes: Sequence[float], highs: Sequence[float], lows: Sequence[float]
           ) -> Callable[[Term], ind.Series]:
    """Each indicator at every close, worked out once by indicators.py."""
    kept: dict[Term, ind.Series] = {}

    def of(t: Term) -> ind.Series:
        if t not in kept:
            if t.name == "rsi":
                kept[t] = ind.rsi(closes, t.n)
            elif t.name == "atr":
                kept[t] = percent_of(ind.atr(highs, lows, closes, t.n), closes)
            elif t in BANDS:
                b = ind.bollinger(closes)
                kept.update(zip(BANDS, (b.lower, b.middle, b.upper)))
            else:
                kept[t] = simple_series(t, closes)
        return kept[t]
    return of


def simple_series(t: Term, closes: Sequence) -> ind.Series:
    """The indicators that are sums and products only, so that a close may
    also be a row of many histories (chance.py)."""
    if t.name == "close":
        return list(closes)
    if t.name in ("sma", "ema"):
        return getattr(ind, t.name)(closes, t.n)
    m = ind.macd(closes)
    return {"macd": m.macd, "signal": m.signal, "histogram": m.histogram}[t.name]


def percent_of(values: Sequence, closes: Sequence) -> list:
    return [None if v is None else 100 * v / c for v, c in zip(values, closes)]


def pair(c: Cond, of: Callable[[Term], ind.Series], i: int) -> tuple | None:
    """The two numbers a condition compares at close i; None while either (or,
    for a crossing, either at the close before) is not defined."""
    def at(j: int) -> tuple | None:
        x = of(c.left)[j]
        y = of(c.right)[j] if isinstance(c.right, Term) else c.right
        return None if x is None or y is None else (x, y)
    if c.crossing and (i == 0 or at(i - 1) is None):
        return None
    return at(i)


def holds(c: Cond, of: Callable[[Term], ind.Series], i: int):
    """Whether the condition holds at close i; None when it is not defined.
    Plain numbers give a bool, rows of numbers a row of bools."""
    now = pair(c, of, i)
    if now is None:
        return None
    x, y = now
    if c.op == ABOVE:
        return x > y
    if c.op == BELOW:
        return x < y
    if c.op == AT_ABOVE:
        return x >= y
    if c.op == AT_BELOW:
        return x <= y
    px = of(c.left)[i - 1]
    py = of(c.right)[i - 1] if isinstance(c.right, Term) else c.right
    return (px <= py) & (x > y) if c.op == UP else (px >= py) & (x < y)


def part_holds(p: Part, of: Callable[[Term], ind.Series], i: int):
    got = [holds(c, of, i) for c in p.conds]
    if any(g is None for g in got):
        return None
    out = got[0]
    for g in got[1:]:
        out = out & g if p.join == "and" else out | g
    return out


# ------------------------------------------------------------------ the words

def _phrases(text: str) -> list[tuple[str, ...]]:
    """Longest first, so 'at or above' is tried before 'at'."""
    return sorted((tuple(p.split()) for p in text.split("|")), key=len, reverse=True)


BUY_WORDS = _phrases("buy|enter|go long|get in")
SELL_WORDS = _phrases("sell|exit|leave|get out")
HOLD_UNTIL = _phrases("hold until|hold it until")
OBJECTS = _phrases("it|the stock|the share|the shares|stock|shares")
WHEN = _phrases("when|whenever|if|once")
STATE_VERBS = _phrases("is|are|stays|closes|trades")
STATE = {
    ABOVE: _phrases("above|over|greater than|higher than|more than|>"),
    BELOW: _phrases("below|under|less than|lower than|<"),
    AT_ABOVE: _phrases("at or above|at or over|above or at|above or equal to|greater than or equal to|"
                       "at least|not below|not under|no longer below|no longer under|>="),
    AT_BELOW: _phrases("at or below|at or under|below or at|below or equal to|less than or equal to|"
                       "at most|not above|not over|no longer above|no longer over|<="),
}
CROSS_VERBS = ("crosses",)
UP_VERBS = ("rises", "climbs", "goes", "moves", "breaks", "jumps")
DOWN_VERBS = ("falls", "drops", "goes", "moves", "breaks", "dips", "sinks")
SEPARATORS = (",", ";", ".", "and", "then", "but")
ARTICLES = ("the", "a", "an", "its")
TERM_WORDS = ("close price closing daily day days period average moving simple exponential sma ema rsi "
              "relative strength index macd line signal histogram upper middle lower bollinger band "
              "atr true range of last closes zero back").split()
SYMBOLS = ("(", ")", "%", ":")

_VOCABULARY = {w for table in (BUY_WORDS, SELL_WORDS, HOLD_UNTIL, OBJECTS, WHEN, STATE_VERBS,
                               *STATE.values()) for p in table for w in p} | {
    *CROSS_VERBS, *UP_VERBS, *DOWN_VERBS, *SEPARATORS, *ARTICLES, *TERM_WORDS, *SYMBOLS, "or"}

NOW_WORDS = frozenset("today tomorrow tonight now currently current should will next forecast predict "
                      "prediction signals advice recommend".split())
TARGET_WORDS = frozenset("$ target reaches reach hits hit dollar dollars usd".split())
SHORT_WORDS = frozenset("short cover leverage margin borrow".split())

KNOWN = ("The grammar knows the close, N-day averages (simple or exponential), RSI, MACD and its signal, "
         "the MACD histogram, the Bollinger bands and the ATR as a % of the close.")
NOW = ("This section replays a rule on past prices. It does not say what a rule reads today or what to do "
       "next.")
TARGET = ("A price target is not accepted: a dollar level chosen while looking at the chart fits that chart "
          "only. Compare the close with an average or a Bollinger band.")

_TOKEN = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|[^\W\d_]+(?:'[^\W\d_]+)*|>=|<=|\S")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def tokens(text: str) -> list[str]:
    """Lower-case words, numbers and signs; a hyphen inside a word ('100-day')
    only joins its two halves."""
    flat = text.lower().replace("\u2019", "'").replace("\u2011", "-").replace("\u2013", "-")
    return _TOKEN.findall(re.sub(r"(?<=\w)-(?=\w)", " ", flat))


def _quoted(words: Sequence[str]) -> str:
    return ", ".join(f"'{w}'" for w in words)


class _Stop(Exception):
    def __init__(self, kind: str, message: str, words: Sequence[str] = ()):
        super().__init__(message)
        self.refusal = Refusal(kind, message, tuple(words))


class _Reader:
    """Reads the tokens from left to right; raises _Stop at the first place
    that does not fit."""

    def __init__(self, toks: list[str]):
        self.t, self.i = toks, 0
        self.subject: Term | None = None        # what "it" stands for
        self.several = False                    # the part before compared several indicators

    def peek(self, k: int = 0) -> str:
        return self.t[self.i + k] if self.i + k < len(self.t) else ""

    def take(self, phrases: Sequence[tuple[str, ...]]) -> bool:
        for p in phrases:
            if tuple(self.t[self.i:self.i + len(p)]) == p:
                self.i += len(p)
                return True
        return False

    def word(self, *words: str) -> bool:
        if self.peek() in words:
            self.i += 1
            return True
        return False

    def stop(self, expected: str) -> _Stop:
        if not self.peek():
            return _Stop("unfinished", f"The sentence ends where {expected} was expected.")
        here = " ".join(self.t[max(self.i - 2, 0):self.i])
        return _Stop("not understood", f"Not understood: '{self.peek()}'"
                     f"{f' after {here!r}' if here else ''}. Expected {expected}.", [self.peek()])

    # -- the parts

    def rule(self) -> Logic:
        parts: dict[str, Part] = {}
        while self.peek():
            while self.word(*SEPARATORS):
                pass
            if not self.peek():
                break
            side = self.head()
            if side is None:
                raise self.stop("'buy when' or 'sell when'")
            if side in parts:
                raise _Stop("twice", f"There are two '{side}' parts. Put all its conditions after one "
                            f"'{side} when'.", [side])
            parts[side] = self.conditions(side)
        if "buy" not in parts:
            raise _Stop("no buy", "There is no buy condition. Add 'buy when ...'.")
        if "sell" not in parts:
            raise _Stop("no sell", "There is no sell condition, so the test would never know when to leave. "
                        "Add 'sell when ...'.")
        r = Logic(parts["buy"], parts["sell"])
        if (r.buy.join == "and" or len(r.buy.conds) == 1) and set(r.sell.conds) & set(r.buy.conds) and (
                r.sell.join == "or" or len(r.sell.conds) == 1):
            raise _Stop("never buys", "The sell part holds whenever the buy part does, and selling wins, so "
                        "the rule could never buy.")
        return r

    def head(self) -> str | None:
        """'buy' or 'sell' when a part starts here, else None and no move."""
        at = self.i
        if self.take(HOLD_UNTIL):
            return "sell"
        side = "buy" if self.take(BUY_WORDS) else "sell" if self.take(SELL_WORDS) else None
        if side is None:
            return None
        self.take(OBJECTS)
        if not self.take(WHEN):
            stop = self.stop(f"'when' and a condition after '{side}'")
            self.i = at
            raise stop
        return side

    def starts_part(self) -> bool:
        """Whether, after any separators, the next part begins."""
        at = self.i
        while self.word(*SEPARATORS):
            pass
        rest = self.t[self.i:]
        self.i = at
        return not rest or any(tuple(rest[:len(p)]) == p
                               for p in (*HOLD_UNTIL, *BUY_WORDS, *SELL_WORDS))

    def conditions(self, side: str) -> Part:
        conds, joins = [self.condition()], set()
        self.several = False
        while not self.starts_part():
            comma = self.word(",")
            if self.word("and"):
                joins.add("and")
            elif self.word("or"):
                joins.add("or")
            elif comma:
                raise self.stop("'and' or 'or' between two conditions, or the other part")
            else:
                raise self.stop("'and', 'or' or the other part")
            conds.append(self.condition())
        if len(joins) > 1:
            raise _Stop("and with or", f"The {side} part mixes 'and' with 'or', which can be read in two ways. "
                        "Use one of them.", ["and", "or"])
        if len(conds) > MAX_CONDITIONS:
            raise _Stop("too many", f"The {side} part has {len(conds)} conditions; the most is "
                        f"{MAX_CONDITIONS}.")
        if len({c.left for c in conds}) > 1:         # "it" in the other part could be any of them
            self.subject, self.several = None, True
        return Part(tuple(dict.fromkeys(conds)), joins.pop() if len(set(conds)) > 1 else "and")

    def condition(self) -> Cond:
        start = self.i
        if self.peek() == "it" or self.at_comparison():
            self.word("it")
            if self.subject is None:
                here = self.t[start]
                raise _Stop("not understood",
                            f"Name the indicator instead of '{here}': the part before compares several."
                            if self.several and here == "it" else
                            "'it' has no indicator before it to stand for." if here == "it" else
                            f"Name an indicator before '{here}'.", [here])
            left = self.subject
        else:
            left = self.term()
            if not isinstance(left, Term):
                raise _Stop("not understood", "A condition starts with an indicator, not a number.",
                            [self.t[start]])
        self.subject = left
        op = self.comparison()
        at = self.i
        right = self.term()
        return self.checked(left, op, right, self.t[at:self.i])

    def at_comparison(self) -> bool:
        at, got = self.i, False
        try:
            self.comparison()
            got = True
        except _Stop:
            pass
        self.i = at
        return got

    def comparison(self) -> str:
        at = self.i
        verb = self.peek()
        if verb in (*CROSS_VERBS, *UP_VERBS, *DOWN_VERBS):
            self.i += 1
            self.word("back")
            if (verb in CROSS_VERBS or verb in UP_VERBS) and self.word("above", "over"):
                return UP
            if (verb in CROSS_VERBS or verb in DOWN_VERBS) and self.word("below", "under"):
                return DOWN
            stop = self.stop(f"'above' or 'below' after '{verb}'" if verb in CROSS_VERBS else
                             f"'{'above' if verb in UP_VERBS else 'below'}' after '{verb}'")
            self.i = at
            raise stop
        self.take(STATE_VERBS)
        for p, op in sorted(((p, op) for op, ps in STATE.items() for p in ps),
                            key=lambda x: -len(x[0])):
            if self.take([p]):
                return op
        stop = self.stop("a comparison such as 'is above' or 'falls below'")
        self.i = at
        raise stop

    def term(self) -> Term | float | tuple[float, str]:
        """An indicator, a plain number, or (number, '%') for a percentage of the close."""
        while self.word(*ARTICLES):
            pass
        w = self.peek()
        if _NUMBER.fullmatch(w):
            self.i += 1
            value = float(w.replace(",", ""))
            if self.word("day", "days", "period"):
                return self.averaged(w)
            if self.word("%"):
                if self.take(_phrases("of the close|of close|of the price")):
                    return value, "%"
                raise self.stop("'of the close' after a percentage")
            return value
        if self.word("zero"):
            return 0.0
        if self.take(_phrases("daily close|closing price|close price|close|price")):
            return CLOSE
        if self.take(_phrases("relative strength index|rsi")):
            return Term("rsi", self.period("RSI", self.argument()) if self.has_argument()
                        else ind.RSI_PERIOD)
        if self.take(_phrases("average true range|atr")):
            return self.atr(self.argument() if self.has_argument() else None)
        if self.word("sma", "ema"):
            if not self.has_argument():
                raise self.no_period(w)
            return Term(w, self.period(w.upper(), self.argument()))
        if self.peek() == "macd":
            self.i += 1
            if self.word("signal"):
                self.word("line")
                return SIGNAL
            if self.word("histogram"):
                return HISTOGRAM
            self.word("line")
            return MACD
        if self.word("histogram"):
            return HISTOGRAM
        if self.word("signal"):
            self.word("line")
            return SIGNAL
        if self.word("upper", "middle", "lower"):
            self.word("bollinger")
            if not self.word("band"):
                raise self.stop("'band'")
            return Term(f"{w} band")
        if self.peek() == "bollinger":
            raise _Stop("not understood", "Not understood: 'bollinger' without a band. Say "
                        "which one: upper, middle or lower.", ["bollinger"])
        name = "ema" if self.word("exponential") else "sma"
        self.word("simple")
        if self.take(_phrases("moving average|average")):
            if self.word("of"):
                self.take(_phrases("the last|last"))
                n = self.peek()
                if _NUMBER.fullmatch(n):
                    self.i += 1
                    if self.word("day", "days", "closes"):
                        return Term(name, self.period("average", n))
            raise self.no_period("average")
        raise self.stop("an indicator or a number")

    def no_period(self, word: str) -> _Stop:
        return _Stop("no period", f"Say how many days the {word.upper() if len(word) == 3 else word} "
                     "covers, for example '50-day average'.", [word])

    def has_argument(self) -> bool:
        return (self.peek() == "(" or bool(_NUMBER.fullmatch(self.peek())))

    def argument(self) -> str:
        """N or (N) after SMA, EMA, RSI or ATR."""
        bracket = self.word("(")
        n = self.peek()
        if not _NUMBER.fullmatch(n):
            raise self.stop("a number of days")
        self.i += 1
        if bracket and not self.word(")"):
            raise self.stop("')'")
        return n

    def averaged(self, n: str) -> Term:
        """What follows 'N-day'."""
        if self.take(_phrases("average true range|atr")):
            return self.atr(n)
        if self.take(_phrases("relative strength index|rsi")):
            return Term("rsi", self.period("RSI", n))
        name = "sma"
        if self.word("exponential"):
            name = "ema"
        else:
            self.word("simple")
        if self.word("ema"):
            name = "ema"
        elif not self.word("sma") and not self.take(_phrases("moving average|average")):
            raise self.stop("'average' or 'RSI' after the number of days")
        return Term(name, self.period("average", n))

    def atr(self, n: str | None) -> Term:
        if n is not None and float(n.replace(",", "")) != ind.ATR_PERIOD:
            raise _Stop("fixed period", f"The ATR here always covers {ind.ATR_PERIOD} days, as the stop "
                        "does.", [n])
        return ATR

    def period(self, what: str, n: str) -> int:
        lo, hi = PERIODS
        v = float(n.replace(",", ""))
        if v != int(v) or not lo <= v <= hi:
            raise _Stop("period", f"The {what} needs a whole number of days from {lo} to {hi}, not {n}.", [n])
        return int(v)

    def checked(self, left: Term, op: str, right, words: list[str]) -> Cond:
        """Like with like, or a refusal that says what fits."""
        k = kind(left)
        name = term_text(left)
        if isinstance(right, tuple):
            value = right[0]
            if k == RANGE and 0 < value <= 100:
                return Cond(left, op, value)
            raise _Stop("unlike", f"A percentage of the close is compared with the ATR only, not with {name}."
                        if k != RANGE else "The ATR's percentage must be above 0 and at most 100.", words)
        if isinstance(right, float):
            if k == PRICE:
                raise _Stop("price target", TARGET, words)
            if k == LEVEL:
                if 0 < right < 100:
                    return Cond(left, op, right)
                raise _Stop("level", f"The RSI runs from 0 to 100, so a level of {right:g} tells nothing "
                            "apart.", words)
            if k == RANGE:
                raise _Stop("unlike", "Give the ATR as a percentage, for example 'the ATR is above 3% of the "
                            "close'.", words)
            if right == 0:
                return Cond(left, op, 0.0)
            raise _Stop("unlike", f"{name[0].upper()}{name[1:]} is in dollars, so only zero"
                        f"{' or the signal line' if k == MOMENTUM else ''} can be compared with it on "
                        "every symbol.", words)
        if k != kind(right) or k in (LEVEL, RANGE, HIST):
            raise _Stop("unlike", f"{name[0].upper()}{name[1:]} cannot be compared with {term_text(right)}: "
                        f"one is {k}, the other {kind(right)}." if k != kind(right) else
                        f"Compare {name} with a number.", words)
        if left == right:
            raise _Stop("itself", f"{name[0].upper()}{name[1:]} is compared with itself.", words)
        return Cond(left, op, right)


def parse(text: str | None) -> Logic | Refusal:
    """The rule a sentence states, or why it states none."""
    text = (text or "").strip()
    if not text:
        return Refusal("empty", "Write a rule first, for example: buy when the close is above the 100-day "
                       "average, sell when RSI is above 70.")
    if len(text) > MAX_CHARS:
        return Refusal("too long", f"The text has {len(text):,} characters; the most is {MAX_CHARS}.")
    toks = tokens(text)
    unknown = tuple(dict.fromkeys(t for t in toks if t not in _VOCABULARY and not _NUMBER.fullmatch(t)))
    if unknown:
        said = f"Not understood: {_quoted(unknown)}."
        seen = set(unknown)
        if seen & NOW_WORDS:
            return Refusal("current signal", f"{said} {NOW}", unknown)
        if seen & TARGET_WORDS:
            return Refusal("price target", f"{said} {TARGET}", unknown)
        if seen & SHORT_WORDS:
            return Refusal("short", f"{said} The test is long or in cash, with nothing borrowed.", unknown)
        return Refusal("unknown words", f"{said} {KNOWN}", unknown)
    try:
        return _Reader(toks).rule()
    except _Stop as s:
        return s.refusal


# ------------------------------------------------------------------ an optional local model

PROMPT = """Rewrite the user's trading idea as ONE sentence in exactly this form:
buy when <condition>, sell when <condition>
Join conditions with "and", or with "or", never both in one part. A condition is one of:
- the close is above|below the N-day average (or N-day exponential average)
- the N-day average is above|below the M-day average
- RSI is above|below <0 to 100>
- MACD is above|below its signal, or MACD is above|below zero
- the close is above|below the upper|middle|lower Bollinger band
- the ATR is above|below N% of the close
Instead of "is above" you may write "crosses above", and instead of "is below" "falls below".
Use nothing else: no price levels, no volume, no dates, no advice. Reply with the sentence only."""


def propose(llm, idea: str) -> str:
    """A sentence from the local model (assistant.OllamaClient), as text for the
    text box: first line only, cut to MAX_CHARS. It is not parsed, run or
    trusted here."""
    lines = [x.strip() for x in llm.generate(PROMPT, idea.strip()[:MAX_CHARS]).splitlines() if x.strip()]
    return lines[0].strip("\"'`*- ")[:MAX_CHARS] if lines else ""
