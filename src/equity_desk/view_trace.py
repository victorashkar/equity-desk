"""Trace every figure the Company view prints back to its source.

For each company the Company view is rendered with the same view functions
the app's callbacks call (views/company.py, dcf.py, scenarios.py,
football.py, projection.py, history.py, residual.py, attribution.py, dupont.py,
quality.py, beta.py, simulation.py, rules_backtest.py), at the default
sliders, with every stored fiscal year shown, the percentile strips on both
bases and the valuation history on all three multiples. Every number in the
rendered text (visible text and hover titles) and in the chart traces is
read back and matched to the record it came from:

  statements   each cell to the raw SEC 10-K value behind the stored fact
               (evaluation.traced_values) by line and fiscal year; the TTM
               column to its mart.ttm row; each revision marker to its
               mart.revisions row
  ratios       each cell to its mart.ratios row, the TTM column to
               mart.ratios_ttm; every percentile strip (rank, count, median,
               each company's dot) to mart.ratio_percentiles, the median
               recomputed in Python
  overview     each tile's figure, word for word, to the cell or sentence of
               the card it links to, and to the raw 10-K values, the mart row
               or the valuation behind that; every point of its trend; 'not
               available' with a reason exactly where the source has none; the
               close and its 1-year change to the raw price file and the
               snapshot; the value tile again after each slider is moved
  snapshot     to mart.valuation_snapshot, the close to the raw Yahoo file
  dcf          the cash flow table, sensitivity grid and reverse DCF by
               position to valuation.dcf, sensitivity and reverse_dcf; the
               bridge lines to the raw 10-K values; every other number to
               the valuation function, the raw Treasury and price rows or a
               sum of raw 10-K values over the years the text names
  scenarios    the table to valuation.scenarios, the tornado's bars to
               valuation.tornado
  simulation   the Monte Carlo panel: the 10,000 runs drawn again with the
               stated seed and every statistic recomputed here in plain
               Python (PERCENTILE.INC, mean, sample standard deviation, the
               share above the close, Spearman's rank correlation written
               again); each range to the scenarios, the tornado's steps and
               the grid's edges; each histogram bar and cumulative point to
               the runs counted in its bin; each marker to its value and its
               two lines; each contribution bar to its rank correlation
  beta         the regression's statistics and the DCF at each end of the
               beta interval by position to valuation.estimate_beta and
               beta_range (Blume switch off and on); every scatter point to
               the month's two returns, the fitted line and its band to the
               regression; no chart and the reason where it has no value
  terminal     the terminal value cross-check's table by position and its
               WACC by exit multiple grid to valuation.terminal_check and
               exit_sensitivity; the exit multiple to multiples.exit_multiple
  football     the bars to multiples.value, mart.warranted_multiples (with its
               table by position), the DCF grid and the 52-week
               range recomputed from the raw price file; the bridge table to
               the peers' points; each peer's close to its raw price file
  projection   the statements, per-share lines and chart to
               projection.project, the assumptions to the defaults and their
               raw 10-K inputs; the interest rate on cash, the other income
               share and the buyback share worked out again here from the raw
               10-K values, and each year's enterprise value as the present
               value of the DCF's later years
  quality      the headline and each signal, Altman term, accrual ratio and
               history cell by position to its mart.quality_scores row; the
               source figures to the same row; the weights and cut-offs to
               the published constants
  working     the ratio table's days rows (DSO, DIO, DPO, cash conversion
  capital      cycle) by fiscal year and the card's bars, cycle points, hovers
               and sentence to the company's mart.working_capital rows; each
               value's title to the same row and the accessions of the 10-K
               facts behind it
  capital      the Capital allocation card's stacked bars, operating cash flow
  allocation   diamonds and yield points by fiscal year to the company's
               mart.capital_allocation rows, the ten-year shares to sums of
               the same rows, every hover and both sentences to those rows,
               the 10-K accessions behind them and the market value's close,
               date and shares
  credit       the DCF card's Credit section: every coverage point (drawn at
               the axis edge when beyond it) and history table cell by fiscal
               year to the company's mart.credit_metrics rows, the band
               bounds to raw.coverage_ratings, the synthetic cost of debt to
               the raw 10-year Treasury yield plus the spread, the default to
               the cost of debt slider's default, every hover and sentence to
               those sources
  economic     the Return on capital card: every ROIC and WACC point and table
  profit       cell by fiscal year to the company's mart.economic_profit rows,
               every vertex of the green and red shading to the year's two
               values or the crossing recomputed here, every hover and
               sentence to the same rows (the WACC's yield, beta, close, dates
               and weights); the DCF card's growth check to the sliders'
               assumptions, the return on new capital (g / R) and the median
               ROIC recomputed here
  dupont       each chart point and table cell by position to its
               mart.ratios_dupont row; the line naming the part that moved
               ROE most to the log changes recomputed here
  history      every point to its mart.multiples_history row; the median,
               quartiles (PERCENTILE.INC) and the latest value's percentile
               (PERCENT_RANK) recomputed here in Python
  residual     (finance filers, instead of the DCF card) the table and grid
               to valuation.residual_income and ri_sensitivity
  quarterly    the Trends card's quarter mode: every bar, margin point and
  trends       growth heat cell by its quarter to mart.fundamentals_quarterly,
               recomputed here without trends_quarterly.py (free cash flow =
               operating cash flow - capex, margins over the quarter's
               revenue, growth on the same quarter a year earlier); the
               quarters on the axis, the hatched fourth quarters, each hover's
               figures, accessions and lengths, and 'not available' (n/a in a
               heat cell) exactly where the mart has no figure
  income flow  the Trends card's Sankey for the year it opens on (the latest
               fiscal year): every stored node to the raw 10-K value of its
               line, every derived node to its formula worked again from the
               raw values, every link's amount and ends to its hover and to
               the nodes it joins (each node's inflows and outflows add up to
               its own amount within $1m), the node and link counts, every
               label, hover and the sentence under it to those values; the
               reason, and no chart, where the flow is not drawn
  segments     the Segments card on each axis the company has: every bar by
               fiscal year to the sum of the stg_segment_revenue parts it
               draws (read again here), each consolidated revenue diamond to
               the raw 10-K revenue, the gap line to that revenue less every
               part, every hover's value, share, growth, tag and accession,
               the sentence and the latest year's table by position. Under
               it, segment profit against raw.segment_facts read here (the
               counted profit and revenue facts of the latest 10-K giving
               each year): every margin point, the whole company's margin
               from the raw 10-K revenue, both bars of the share chart, every
               hover, the sentence, the note and the table by position; no
               chart exactly where there is no margin or no share to draw
               The exchange rate block, on the geography axis for every year
               it offers: both effects worked again here from the parts'
               revenue in stg_segment_revenue and raw.segment_facts and the
               rate rows of raw.exchange_rates in force on each quarter end,
               every bar, hover, average and quarter-end rate, the sentence
               and the table by position; 'not available' with its reason
               exactly where the map gives no single currency
  rule test    the 'Test this rule' section at its defaults: the rule played
               again here from the raw price file and the stored dividends by
               a second simulation (replay_rule: the 50-day mean and Wilder's
               ATR written again, whole cents), then every point of both
               equity curves and drawdowns, every decision, the table and
               every ledger cell by position, every hover and sentence. All
               of it on the closes before the holdout, the raw file's first
               three quarters
  chance test  the block under it: the rule and two of its 1,000 random rules
               played again by replay_rule at both costs, their Sharpe ratios
               and the rule's moments and deflated ratio worked out again
               with scipy, the counts of random rules from the chart's bars,
               every bar, table cell and sentence. The shuffled orders are
               recounted from their Sharpe ratios, not played again (the tests
               hold them equal to rules_backtest.simulate)
  waterfall    on either card, each bar's start and end to
               valuation.attribution or ri_attribution (the default value
               and the value at the sliders) and its labels and sentence to
               the card's sources

A number passes when it equals its source at the rounding of its printed
format (FORMATS). A number with no source fails, as does 'not available'
where the source has a value or a value where the source has none. Fixed
wording that holds digits ("10-K", "52-week", "(1 + WACC)^t") is listed in
STATIC and removed before reading; nothing else is skipped. Table cells and
chart points are matched by position; a number in a sentence is matched to
any source of its card of the same kind, which shows it has a source but not
that it sits in the right place in the sentence. Line explanations and
ratio formulas are definitions, not figures, and are not read. Not covered:
the price chart, the Trends card's fiscal-year mode (tests/test_trends.py
checks it against the marts) apart from its income flow, the flow for the
TTM and for earlier years (tests/test_income_flow.py checks those), the peers table, the filings list and the
DCF card's Rates section (tests/test_rates.py checks its yields against the
raw Treasury files and its values against full DCF runs).

Run:  python -m equity_desk.view_trace            (all 100 companies)
      python -m equity_desk.view_trace --tickers KO JPM
      python -m equity_desk.view_trace --screener   (the Screener, its scatter and Compare:
                                                     screener_trace.py)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import time
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, timedelta
from pathlib import Path

from . import config
from . import multiples as mu
from . import segments as sgm
from . import multiples_history as mh
from . import peers as pr
from . import projection as pj
from . import queries
from . import surface as sf
from . import trends as trends_mod
from . import valuation as val
from . import watchlist
from . import working_capital as wc
from . import capital_allocation as ca
from . import credit as cr
from . import economic_profit as ep

NA = queries.NOT_AVAILABLE

# ------------------------------------------------------------------ formats and rounding
# How each printed format is read back, and the rounding it states: a printed
# number passes when |printed - source| <= half a unit of its last digit
# (plus 1e-9 of the value, for binary floating point).
FORMATS = {
    "usd_m": "'$1,234m' or '1,234' under a 'USD m' head: dollars, to the nearest $1m (+-$0.5m)",
    "usd": "'$12.34': dollars, to the cent (+-$0.005); '$0.0000' to 0.00005",
    "pct": "'12.3%' or '12.34%': a fraction, +-0.05 or +-0.005 percentage points",
    "x": "'1.23x' or '1.2x': a multiple, +-0.005 or +-0.05",
    "shares": "'4,302m' or '4,301.9m': shares, +-0.5m or +-0.05m",
    "ordinal": "'38th': a 0 to 1 percentile x 100, rounded to a whole number (+-0.5)",
    "number": "'0.24', '0.000482', '716': as printed, +- half the last digit; '10-for-1' a split ratio",
    "date": "'2026-12-21', '2022-01', 'Feb 2017': the same day or month",
    "fy": "'FY2025': a fiscal year the company or its projection has",
    "accession": "'0000021344-19-000014': an accession of the company's (or a peer's) filings",
}

# Fixed wording with digits, removed before the numbers are read: not figures.
STATIC = [
    r"10-year", r"\b3-month\b", r"\b10-[KQ]s?\b", r"\b10-K's\b", r"52-week", r"\b8-K\b",
    r"\(1 \+ WACC\)\^\(t - 0\.5\)", r"\(1 \+ WACC\)\^t", r"\(1 \+ WACC\)\^0\.5",
    r"years 1-5", r"\bYear [1-5]\b", r"0 = lowest value, 100 = highest",
    r"0 the lowest month end, 100 the highest", r"ASC 842", r"section 8",
    r"Revenue CAGR, 3 years", r"revenue cagr, 3 years", r"\bQ[1-4]\b", r"Exhibit 13",
    r"\b[369] months to date\b", r"\bEX-13\b",
    r"\bclass [A-Z]-[1-9]\b",          # share class names (Visa's B-1, CME's B-3)
    r"\b[Yy]ear-5\b", r"\byear 5\b",   # the terminal value cross-check's year-5 EBIT(DA)
]
_STATIC = re.compile("|".join(STATIC))

MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
                                      "Sep", "Oct", "Nov", "Dec"), start=1)}
_TOKEN = re.compile(r"""
    (?P<accession>\b\d{10}-\d{2}-\d{6}\b)
  | (?P<split>\b\d+(?:\.\d+)?-for-\d+\b)
  | (?P<date>\b\d{4}-\d{2}-\d{2}\b)
  | (?P<fy>\bFY\d{4}P?\b)
  | (?P<ym>\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])\b)
  | (?P<mon>\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\ \d{4}\b)
  | (?P<usd>-?\$-?\d[\d,]*(?:\.\d+)?m?)
  | (?P<pct>-?\d[\d,]*(?:\.\d+)?%)
  | (?P<x>-?\d[\d,]*(?:\.\d+)?x\b|\bx-?\d+\.\d+)
  | (?P<shares>-?\b\d(?:[\d,]*\d)?(?:\.\d+)?m\b)
  | (?P<ordinal>\b\d+(?:st|nd|rd|th)\b)
  | (?P<number>-?\b\d(?:[\d,]*\d)?(?:\.\d+)?(?:e-?\d+)?\b)
""", re.VERBOSE)


@dataclass(frozen=True)
class Token:
    kind: str          # a FORMATS key
    text: str
    value: object      # float, or str for dates and accessions, int for FY
    tol: float = 0.0


def _decimals(s: str) -> int:
    return len(s.split(".")[1]) if "." in s else 0


def tokens(text: str) -> list[Token]:
    """Every number in a piece of printed text, with its kind and rounding."""
    text = _STATIC.sub(" ", text)
    out = []
    for m in _TOKEN.finditer(text):
        kind, s = m.lastgroup, m.group()
        if kind == "accession":
            out.append(Token("accession", s, s))
        elif kind == "date":
            out.append(Token("date", s, s))
        elif kind == "split":
            new, _, old = s.partition("-for-")
            out.append(Token("number", s, float(new) / float(old),
                             0.5 * 10 ** -_decimals(new) / float(old)))
        elif kind == "ym":
            out.append(Token("date", s, s))
        elif kind == "mon":
            mon, year = s.split()
            out.append(Token("date", s, f"{year}-{MONTHS[mon]:02d}"))
        elif kind == "fy":
            out.append(Token("fy", s, int(s[2:6])))
        elif kind == "usd":
            neg = s.count("-") % 2 == 1
            body = s.replace("-", "").replace("$", "")
            millions = body.endswith("m")
            num = body.rstrip("m").replace(",", "")
            d = _decimals(num)
            v = float(num) * (1e6 if millions else 1)
            tol = 0.5 * 10 ** -d * (1e6 if millions else 1)
            out.append(Token("usd_m" if millions else "usd", s, -v if neg else v, tol))
        elif kind == "pct":
            num = s[:-1].replace(",", "")
            out.append(Token("pct", s, float(num) / 100, 0.5 * 10 ** -_decimals(num) / 100))
        elif kind == "x":
            num = s.replace("x", "").replace(",", "")
            out.append(Token("x", s, float(num), 0.5 * 10 ** -_decimals(num)))
        elif kind == "shares":
            num = s[:-1].replace(",", "")
            out.append(Token("shares", s, float(num) * 1e6, 0.5 * 10 ** -_decimals(num) * 1e6))
        elif kind == "ordinal":
            out.append(Token("ordinal", s, float(re.match(r"\d+", s).group()), 0.5))
        else:
            num = s.replace(",", "")
            d = 0 if "e" in num else _decimals(num)
            tol = 0.0 if "e" in num else 0.5 * 10 ** -d
            out.append(Token("number", s, float(num), tol))
    return out


def close_to(value: float, source: float, tol: float) -> bool:
    return abs(value - source) <= tol + 1e-9 * abs(source) + 1e-12


# Which kinds of source a printed kind may match.
MATCHES = {"usd_m": ("usd",), "usd": ("usd",), "pct": ("pct",), "x": ("x", "number"),
           "shares": ("shares",), "ordinal": ("ordinal",), "number": ("number", "count"),
           "date": ("date",), "fy": ("fy",), "accession": ("accession",)}


class Pool:
    """Source values a card may print, each with the record it came from."""

    def __init__(self) -> None:
        self.entries: dict[str, list[tuple[object, str]]] = {}

    def add(self, kind: str, value, label: str) -> None:
        if value is None or isinstance(value, bool):
            return
        if kind in ("date", "accession"):
            value = str(value)
        elif kind == "fy":
            value = int(value)
        else:
            value = float(value)
            if value != value:            # NaN
                return
        self.entries.setdefault(kind, []).append((value, label))

    def extend(self, other: "Pool") -> "Pool":
        for k, rows in other.entries.items():
            self.entries.setdefault(k, []).extend(rows)
        return self

    def find(self, t: Token) -> str | None:
        for kind in MATCHES[t.kind]:
            for value, label in self.entries.get(kind, ()):
                if isinstance(t.value, str) or t.kind == "fy":
                    if value == t.value:
                        return label
                elif close_to(t.value, value, t.tol):
                    return label
        return None


# ------------------------------------------------------------------ the ledger
@dataclass
class Ledger:
    """Every figure checked: counted by card and by format, failures kept with
    the company, card, where it was printed, the printed value and the reason."""
    checked: int = 0
    passed: int = 0
    by_card: dict[str, list[int]] = field(default_factory=dict)
    by_kind: dict[str, list[int]] = field(default_factory=dict)
    companies: set = field(default_factory=set)
    failures: list[dict] = field(default_factory=list)

    def add(self, ok: bool, ticker: str, card: str, where: str, printed: str, kind: str,
            source: str) -> None:
        self.checked += 1
        self.companies.add(ticker)
        for d, k in ((self.by_card, card), (self.by_kind, kind)):
            c = d.setdefault(k, [0, 0])
            c[0] += 1
            c[1] += ok
        if ok:
            self.passed += 1
        else:
            self.failures.append({"ticker": ticker, "card": card, "where": where,
                                  "printed": printed, "reason": source})

    def summary(self, max_failures: int = 60) -> dict:
        return {"checked": self.checked, "passed": self.passed,
                "pass_rate": self.passed / self.checked if self.checked else None,
                "companies": len(self.companies),
                "by_card": {k: {"checked": c, "passed": p} for k, (c, p) in sorted(self.by_card.items())},
                "by_format": {k: {"checked": c, "passed": p} for k, (c, p) in sorted(self.by_kind.items())},
                "failures": self.failures[:max_failures]}


class Card:
    """The checks of one card of one company."""

    def __init__(self, ledger: Ledger, ticker: str, card: str) -> None:
        self.ledger, self.ticker, self.card = ledger, ticker, card

    def prose(self, text: str, pool: Pool, where: str) -> None:
        """Every number in `text` must match a source in `pool`."""
        if not text:
            return
        for t in tokens(text):
            label = pool.find(t)
            self.ledger.add(label is not None, self.ticker, self.card, where, t.text, t.kind,
                            label or f"no source for {t.text} in: {text[:160]}")

    def cell(self, text: str, source, label: str, where: str, kind: str | None = None) -> None:
        """A table cell that prints one figure: it must hold `source` at its
        printed rounding, 'not available' exactly where `source` is None."""
        text = text.strip()
        if source is None:
            self.ledger.add(text.startswith(NA) or text == "", self.ticker, self.card, where,
                            text, "not available", f"{label} has no value, the page prints {text!r}")
            return
        ts = tokens(text)
        if not ts:
            self.ledger.add(False, self.ticker, self.card, where, text, kind or "?",
                            f"{label} is {source!r}, the page prints {text!r}")
            return
        t = ts[0]
        if isinstance(source, str):
            ok = t.value == source
        elif t.kind == "fy":
            ok = t.value == int(source)
        else:
            ok = close_to(t.value, float(source), t.tol)
        self.ledger.add(ok and (kind is None or t.kind == kind), self.ticker, self.card, where,
                        t.text, t.kind, label if ok else f"{label} is {source!r}")
        # Anything else printed in the cell is a figure too.
        for extra in ts[1:]:
            self.ledger.add(False, self.ticker, self.card, where, extra.text, extra.kind,
                            f"a second number in a one-figure cell: {text!r}")

    def value(self, got, source, tol: float, label: str, where: str, kind: str = "trace") -> None:
        """A number in a chart trace against its source (None: a gap)."""
        if source is None or got is None:
            ok = source is None and got is None
        else:
            ok = close_to(float(got), float(source), tol)
        self.ledger.add(ok, self.ticker, self.card, where, repr(got), kind,
                        label if ok else f"{label} is {source!r}")


# ------------------------------------------------------------------ reading a component tree
def _children(c) -> list:
    ch = getattr(c, "children", None)
    if ch is None:
        return []
    return list(ch) if isinstance(ch, (list, tuple)) else [ch]


def is_figure(c) -> bool:
    return type(c).__name__ == "Figure"


def walk(c):
    """Every component and string under `c`, depth first."""
    if c is None:
        return
    if isinstance(c, (list, tuple)):
        for x in c:
            yield from walk(x)
        return
    yield c
    if isinstance(c, (str, int, float)) or is_figure(c):
        return
    for x in _children(c):
        yield from walk(x)


def text_of(c) -> str:
    """The visible text of a component (strings under it, joined)."""
    return " ".join(str(x) for x in walk(c) if isinstance(x, (str, int, float))).strip()


def own_text(c) -> str:
    """The strings directly in a component, not in its child components
    (a statement cell's figure without its revision marker)."""
    return "".join(str(x) for x in _children(c) if isinstance(x, (str, int, float)))


def texts(c, skip: set[int]) -> list[tuple[str, str]]:
    """(where, text) of every visible string and hover title under `c`, except
    under the components in `skip` (cells checked by position)."""
    out = []

    def go(x, path):
        if x is None or id(x) in skip:
            return
        if isinstance(x, (list, tuple)):
            for y in x:
                go(y, path)
            return
        if isinstance(x, (str, int, float)):
            out.append((path, str(x)))
            return
        if is_figure(x):
            return
        name = type(x).__name__
        title = getattr(x, "title", None)
        if isinstance(title, str):
            out.append((f"{path}/{name}@title", title))
        for y in _children(x):
            go(y, f"{path}/{name}" if path.count("/") < 3 else path)
    go(c, "")
    return out


def tables(c) -> list:
    return [x for x in walk(c) if type(x).__name__ == "Table"]


def rows_of(table) -> tuple[list, list[list]]:
    """(header cells, body rows of cells) of a dbc.Table."""
    head, body = [], []
    for x in _children(table):
        kind = type(x).__name__
        for tr in _children(x):
            cells = _children(tr)
            (head if kind == "Thead" else body).append(cells)
    return (head[0] if head else []), body


def definitions(c) -> list[tuple[str, str]]:
    """(term, definition) text pairs of every html.Dl under `c`."""
    out = []
    for dl in (x for x in walk(c) if type(x).__name__ == "Dl"):
        ch = _children(dl)
        out += [(text_of(t), text_of(d)) for t, d in zip(ch[::2], ch[1::2])]
    return out


def first_number(text: str) -> Token | None:
    ts = tokens(text)
    return ts[0] if ts else None


# ------------------------------------------------------------------ sources read again
def raw_close_on_or_before(extract_dir: Path, ticker: str, day: str | None) -> tuple[float, str] | None:
    path = extract_dir / "prices" / f"{ticker}.csv"
    if not path.exists():
        return None
    best = None
    with path.open() as fh:
        for r in csv.DictReader(fh):
            if r["close"] and (day is None or r["date"] <= day) and (best is None or r["date"] > best[1]):
                best = (float(r["close"]), r["date"])
    return best


def raw_year_change(extract_dir: Path, ticker: str) -> tuple[float, float, str] | None:
    """(change, earlier close, its date): the latest raw close over the raw
    close on or before the same day a year earlier; None when there is none."""
    last = raw_close_on_or_before(extract_dir, ticker, None)
    if last is None:
        return None
    y, m, d = (int(x) for x in last[1].split("-"))
    day = f"{y - 1}-{m:02d}-{28 if (m, d) == (2, 29) else d:02d}"
    base = raw_close_on_or_before(extract_dir, ticker, day)
    return None if base is None else (last[0] / base[0] - 1, base[0], base[1])


def raw_range(extract_dir: Path, ticker: str, weeks: int = 52) -> tuple[float, float, str, str] | None:
    """Lowest low and highest high over the `weeks` weeks to the file's last
    day (written again from multiples.traded_range's rule)."""
    path = extract_dir / "prices" / f"{ticker}.csv"
    if not path.exists():
        return None
    with path.open() as fh:
        rows = [r for r in csv.DictReader(fh) if r["low"] and r["high"]]
    last = max(r["date"] for r in rows)
    start = (date.fromisoformat(last) - timedelta(weeks=weeks) + timedelta(days=1)).isoformat()
    inside = [r for r in rows if start <= r["date"] <= last]
    return (min(float(r["low"]) for r in inside), max(float(r["high"]) for r in inside),
            min(r["date"] for r in inside), last)


def percentile_inc(values: list[float], p: float) -> float:
    """PERCENTILE.INC written again: straight line between the sorted values."""
    xs = sorted(values)
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


COMPOSITES = {
    "debt": lambda v: _sum(v, "long_term_debt", "short_term_debt"),
    "capex less depreciation": lambda v: _diff(v, "capex", "depreciation"),
    "free cash flow": lambda v: _diff(v, "operating_cash_flow", "capex"),
    "working capital": lambda v: (None if any(v.get(k) is None for k in
                                              ("current_assets", "cash", "current_liabilities",
                                               "short_term_debt"))
                                  else (v["current_assets"] - v["cash"])
                                  - (v["current_liabilities"] - v["short_term_debt"])),
    "after-tax operating profit": lambda v: (
        None if any(v.get(k) is None for k in ("operating_income", "income_tax", "pretax_income"))
        or v["pretax_income"] <= 0
        else v["operating_income"] * (1 - v["income_tax"] / v["pretax_income"])),
    "dividends + buybacks": lambda v: _sum(v, "dividends_paid", "buybacks"),
    "income before tax - income tax": lambda v: _diff(v, "pretax_income", "income_tax"),
}
# Ratios of sums over a run of years that the default assumptions print
# (before they are kept within a slider's range).
RATIOS_OF_SUMS = (("capex less depreciation", "after-tax operating profit"),
                  ("free cash flow", "after-tax operating profit"),
                  ("working capital", "revenue"), ("operating_income", "revenue"),
                  ("share_based_compensation", "revenue"), ("depreciation", "revenue"),
                  ("dividends_paid", "net_income"), ("dividends + buybacks", "net_income"),
                  ("dividends_paid", "income before tax - income tax"),
                  ("income_tax", "pretax_income"))


def _sum(v, a, b):
    return None if v.get(a) is None or v.get(b) is None else v[a] + v[b]


def _diff(v, a, b):
    return None if v.get(a) is None or v.get(b) is None else v[a] - v[b]


def filing_pool(years: dict[int, dict[str, float]]) -> Pool:
    """The raw 10-K values of one company, each line and each composite the
    valuation rules use, alone and summed over every run of 2 to 5 fiscal
    years (the defaults' texts print such sums), and two-year average debt."""
    p = Pool()
    lines: dict[str, dict[int, float]] = {}
    for y, v in years.items():
        p.add("fy", y, "a fiscal year in the raw 10-K facts")
        for k, x in v.items():
            lines.setdefault(k, {})[y] = x
        for k, f in COMPOSITES.items():
            x = f(v)
            if x is not None:
                lines.setdefault(k, {})[y] = x
    for k, by_year in lines.items():
        kind = "usd"
        if k in ("shares_diluted",):
            kind = "shares"
        for y, x in by_year.items():
            p.add(kind, x, f"raw 10-K {k} FY{y}")
        ys = sorted(by_year)
        for n in range(2, 6):
            for i in range(len(ys)):
                run = [y for y in ys if ys[i] <= y < ys[i] + n]
                if len(run) >= 2 and run[0] == ys[i]:
                    p.add(kind, sum(by_year[y] for y in run),
                          f"raw 10-K {k}, sum FY{run[0]}-FY{run[-1]}")
    for n in range(1, 6):
        for end in years:
            run = [y for y in range(end - n + 1, end + 1) if y in years]
            if len(run) != n:
                continue
            for num, den in RATIOS_OF_SUMS:
                # The rules sum the years of the run that report both lines.
                used = [y for y in run if lines.get(num, {}).get(y) is not None
                        and lines.get(den, {}).get(y) is not None]
                if not used:
                    continue
                a = sum(lines[num][y] for y in used)
                b = sum(lines[den][y] for y in used)
                span = f"FY{used[0]}-FY{used[-1]}"
                p.add("usd", a, f"raw 10-K {num}, summed over the years of {span} with {den}")
                p.add("usd", b, f"raw 10-K {den}, summed over the years of {span} with {num}")
                if b:
                    p.add("pct", a / b, f"raw 10-K {num} / {den}, summed {span}")
                    p.add("pct", 1 - a / b, f"1 - raw 10-K {num} / {den}, summed {span}")
    debt = lines.get("debt", {})
    for y in debt:
        if y - 1 in debt:
            p.add("usd", (debt[y] + debt[y - 1]) / 2, f"average raw 10-K debt FY{y - 1}-FY{y}")
    return p


def add_object(p: Pool, obj, label: str, depth: int = 0) -> None:
    """Every number on a valuation result (a dataclass, list or dict), with
    its path as the label: money as usd, fractions as pct, any float also as
    a plain number."""
    if obj is None or depth > 6:
        return
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        p.add("usd", obj, label)
        p.add("pct", obj, label)
        p.add("x", obj, label)
        p.add("number", obj, label)
        p.add("shares", obj, label)
        if isinstance(obj, int):
            p.add("count", obj, label)
        return
    if isinstance(obj, str):
        if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", obj):
            p.add("date", obj, label)
        elif re.fullmatch(r"\d{10}-\d{2}-\d{6}", obj):
            p.add("accession", obj, label)
        return
    if isinstance(obj, date):
        p.add("date", obj.isoformat(), label)
        return
    if is_dataclass(obj):
        for f in fields(obj):
            add_object(p, getattr(obj, f.name), f"{label}.{f.name}", depth + 1)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            add_object(p, v, f"{label}[{k}]", depth + 1)
        return
    if isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            add_object(p, v, f"{label}[{i}]", depth + 1)


# ------------------------------------------------------------------ the company's sources
@dataclass
class Sources:
    """What every card of one company is checked against."""
    ticker: str
    con: object
    extract_dir: Path
    years: dict[int, dict[str, float]]          # raw 10-K values (evaluation.traced_values)
    accessions: set[str]
    risk_free: tuple[float, str]                 # raw Treasury 10-year yield and date
    latest_close: str | None                     # latest close date across the raw price files

    def base_pool(self) -> Pool:
        p = filing_pool(self.years)
        for a in self.accessions:
            p.add("accession", a, "an accession of the company's filings")
        rf, rf_date = self.risk_free
        p.add("pct", rf, "raw Treasury CSV, 10-year par yield")
        p.add("date", rf_date, "raw Treasury CSV, date of the 10-year yield")
        if self.latest_close:
            p.add("date", self.latest_close, "latest close date in the raw price files")
        close = raw_close_on_or_before(self.extract_dir, self.ticker, None)
        if close:
            p.add("usd", close[0], "raw Yahoo price file, latest close")
            p.add("date", close[1], "raw Yahoo price file, latest close date")
        cik = self.con.execute("SELECT sic FROM raw.companies WHERE ticker=?",
                               [self.ticker]).fetchone()
        if cik and cik[0]:
            p.add("count", int(cik[0]), "SIC code in the SEC submissions file")
        return p


def _fy_pool(p: Pool, years) -> None:
    for y in years:
        p.add("fy", y, "a fiscal year shown")


# ------------------------------------------------------------------ cards
def check_statements(card: Card, src: Sources, tab: str, table, years: list[int],
                     ttm_row: dict | None, revisions: dict) -> None:
    """Each line by fiscal year against the raw value behind its stored fact,
    the TTM column against mart.ttm, each revision marker against its row."""
    con, t = src.con, src.ticker
    head, body = rows_of(table)
    concepts = con.execute("SELECT concept, label, unit, core FROM staging.concepts "
                           "WHERE statement = ? ORDER BY position", [tab]).fetchall()
    stored = {(c, y): (v, d) for c, y, v, d in con.execute(
        "SELECT concept, fiscal_year, value, derived FROM staging.fundamentals WHERE ticker = ?",
        [t]).fetchall()}
    printed_loans = {y: v for y, v in con.execute(
        "SELECT fiscal_year, loans FROM staging.stg_printed_loans WHERE ticker = ?", [t]).fetchall()}
    by_label = {row[0] and text_of(row[0]).replace("explain", "").strip(): row for row in body}
    shown = [c for c in concepts if c[3] or any((c[0], y) in stored or
                                                (c[0] == "loans" and y in printed_loans)
                                                for y in years)]
    card.ledger.add(len(shown) == len(body), t, card.card, f"{tab}: lines",
                    str(len(body)), "number", f"{len(shown)} lines in staging.concepts")
    heads = [text_of(h) for h in head]
    for i, y in enumerate(years):
        card.cell(heads[i + 1], y, "fiscal year of the column", f"{tab} head", "fy")
    pool = Pool()
    _fy_pool(pool, years)
    for a in src.accessions:
        pool.add("accession", a, "an accession of the company's filings")
    for concept, label, unit, core in shown:
        row = by_label.get(label)
        if row is None:
            card.ledger.add(False, t, card.card, f"{tab}: {label}", "", "line",
                            "line missing from the table")
            continue
        kind = {"USD": "usd_m", "USD/shares": "usd", "shares": "shares"}[unit]
        for i, y in enumerate(years):
            cell = row[i + 1]
            raw = src.years.get(y, {}).get(concept)
            label_src = f"raw 10-K {concept} FY{y}"
            if raw is None and concept == "loans" and y in printed_loans:
                raw, label_src = printed_loans[y], f"loans printed in the Exhibit 13 balance sheet FY{y}"
            if (concept, y) in stored and raw is None:
                label_src = f"stored {concept} FY{y} with no raw 10-K row"
            card.cell(own_text(cell), raw, label_src, f"{tab}: {label} FY{y}", kind)
            rev = revisions.get((concept, y))
            # A revised figure carries its marker, an unrevised one none.
            marked = any(not isinstance(x, str) and x is not cell and isinstance(getattr(x, "title", None), str)
                         for x in walk(cell))
            card.ledger.add(marked == (rev is not None), t, card.card, f"{tab}: {label} FY{y} marker",
                            "marker" if marked else "no marker", "revision",
                            "mart.revisions row" if rev is not None else "no mart.revisions row")
            for x in walk(cell):
                tt = getattr(x, "title", None) if not isinstance(x, str) else None
                if not isinstance(tt, str):
                    continue
                if x is cell:
                    card.prose(tt, pool, f"{tab}: {label} FY{y} source")
                elif rev is not None:
                    rp = Pool().extend(pool)
                    for k in ("first_value", "latest_value", "change_amount"):
                        rp.add("usd" if unit != "shares" else "shares", rev.get(k), f"mart.revisions.{k}")
                        rp.add("usd", rev.get(k), f"mart.revisions.{k}")
                    rp.add("pct", rev.get("change_pct"), "mart.revisions.change_pct")
                    rp.add("count", rev.get("filings"), "mart.revisions.filings")
                    for k in ("first_filed", "latest_filed"):
                        rp.add("date", rev.get(k), f"mart.revisions.{k}")
                    for k in ("first_accession", "latest_accession"):
                        rp.add("accession", rev.get(k), f"mart.revisions.{k}")
                    rp.add("x", rev.get("split_ratio"), "mart.revisions.split_ratio")
                    rp.add("number", rev.get("split_ratio"), "mart.revisions.split_ratio")
                    card.prose(tt, rp, f"{tab}: {label} FY{y} revision")
                else:
                    card.ledger.add(False, t, card.card, f"{tab}: {label} FY{y}", tt[:40],
                                    "revision", "a revision marker with no mart.revisions row")
        if ttm_row is not None:
            cell = row[len(years) + 1]
            text = own_text(cell)
            if concept in queries.TTM_FLOWS or concept in queries.TTM_BALANCES:
                card.cell(text, ttm_row.get(concept), f"mart.ttm.{concept}", f"{tab}: {label} TTM", kind)
                tp = Pool().extend(pool)
                tp.add("date", ttm_row["period_end"], "mart.ttm.period_end")
                for q in src.con.execute(
                        "SELECT accession FROM staging.quarterly_fundamentals WHERE ticker=?",
                        [t]).fetchall():
                    tp.add("accession", q[0], "staging.quarterly_fundamentals.accession")
                for y in range(min(years) - 1, max(years) + 3):
                    tp.add("fy", y, "a fiscal year of the quarters")
                card.prose(getattr(cell, "title", "") or "", tp, f"{tab}: {label} TTM source")
            else:
                card.cell(text or "", None, "no TTM figure for this line", f"{tab}: {label} TTM")
    if ttm_row is not None:
        card.prose(text_of(head[-1]), _date_pool(ttm_row["period_end"], "mart.ttm.period_end"),
                   f"{tab}: TTM head")


def _date_pool(d, label: str) -> Pool:
    p = Pool()
    p.add("date", str(d), label)
    return p


def latest_ttm_row(con, ticker: str) -> dict | None:
    cur = con.execute("SELECT * FROM mart.ttm WHERE ticker = ? AND is_latest", [ticker])
    row = cur.fetchone()
    return None if row is None else dict(zip([d[0] for d in cur.description], row))


def check_ratios(card: Card, src: Sources, table, years: list[int], ttm_row: dict | None,
                 basis: str, cells: bool) -> None:
    """Each ratio by fiscal year against mart.ratios and its TTM against
    mart.ratios_ttm (when `cells`); every strip against mart.ratio_percentiles."""
    con, t = src.con, src.ticker
    head, body = rows_of(table)
    mart = {(r, y): v for r, y, v in con.execute(
        "SELECT ratio, fiscal_year, value FROM mart.ratios WHERE ticker = ?", [t]).fetchall()}
    ttm = {} if ttm_row is None else dict(con.execute(
        "SELECT ratio, value FROM mart.ratios_ttm WHERE ticker = ? AND period_end = ?",
        [t, ttm_row["period_end"]]).fetchall())
    label_to_ratio = {lab: (k, kind) for k, (lab, kind) in queries.RATIO_LABELS.items()}
    fmt_kind = {"pct": "pct", "x": "x", "usd": "usd_m"}
    pct_rows = {r[0]: r for r in con.execute(
        "SELECT ratio, period, division, value, unranked_reason, division_rank, "
        "division_percentile, all_percentile, all_ranked FROM mart.ratio_percentiles "
        "WHERE ticker = ? AND basis = ?", [t, basis]).fetchall()}
    wc_labels = {m.label: m.key for m in wc.MEASURES}
    wc_rows = {r["fiscal_year"]: r for r in wc.rows(con, t)}
    for row in body:
        label = text_of(row[0]).replace("explain", "").strip()
        if label in wc_labels:
            check_working_capital_row(card, src, row, wc_labels[label], years, wc_rows,
                                      ttm_row is not None, cells)
            continue
        ratio, kind = label_to_ratio[label]
        if cells:
            for i, y in enumerate(years):
                card.cell(text_of(row[i + 1]), mart.get((ratio, y)), f"mart.ratios {ratio} FY{y}",
                          f"ratios: {label} FY{y}", fmt_kind[kind])
            if ttm_row is not None:
                cell = row[len(years) + 1]
                if ratio in ttm:
                    card.cell(text_of(cell), ttm[ratio], f"mart.ratios_ttm {ratio}",
                              f"ratios: {label} TTM", fmt_kind[kind])
                else:
                    card.cell(text_of(cell), None, "no TTM version of this ratio",
                              f"ratios: {label} TTM")
        check_strip(card, src, row[-1], ratio, kind, basis, pct_rows.get(ratio))


def _wc_pool(r: dict | None, src: Sources) -> Pool:
    """A mart.working_capital row's own figures for the text around them:
    its days, its fiscal year and the year before, the SIC code a finance
    filer's reason names, the 365 of the formulas, and the accessions of the
    10-K facts behind it."""
    p = Pool()
    p.add("number", 365, "the days in the formulas")
    if r is None:
        return p
    for k in ("dso", "dio", "dpo", "cash_conversion_cycle"):
        p.add("number", r[k], f"mart.working_capital.{k}")
    p.add("number", r["sic"], "mart.working_capital.sic")
    for d in (0, 1):
        p.add("fy", r["fiscal_year"] - d, "mart.working_capital.fiscal_year" + (" - 1" if d else ""))
    for (concept, y), (_, acc) in wc.sources(src.con, src.ticker).items():
        if y in (r["fiscal_year"], r["fiscal_year"] - 1):
            p.add("accession", acc, f"staging.fundamentals {concept} FY{y}")
    return p


def check_working_capital_row(card: Card, src: Sources, row, key: str, years: list[int],
                              by_year: dict[int, dict], ttm: bool, cells: bool) -> None:
    """A days row of the ratio table: each fiscal year's cell to its
    mart.working_capital value, its title (formula, sources or reason) to
    the same row; the TTM and strip cells empty."""
    where = f"ratios: {wc.BY_KEY[key].label}"
    if cells:
        for i, y in enumerate(years):
            r = by_year.get(y)
            cell = row[i + 1]
            card.cell(text_of(cell), None if r is None else r[key],
                      f"mart.working_capital {key} FY{y}", f"{where} FY{y}", "number")
            card.prose(getattr(cell, "title", "") or "", _wc_pool(r, src), f"{where} FY{y} title")
        if ttm:
            cell = row[len(years) + 1]
            card.ledger.add(text_of(cell) == "", src.ticker, card.card, f"{where} TTM",
                            text_of(cell), "not available", "no TTM version of the cycle")
    card.ledger.add(text_of(row[-1]) == "", src.ticker, card.card, f"{where} strip",
                    text_of(row[-1]), "strip", "the cycle is not ranked")


def check_working_capital(card: Card, src: Sources, fig, summary: str) -> None:
    """The Working capital card against mart.working_capital: every bar and
    cycle point by fiscal year (payables below zero), every hover's text,
    and the sentence on the latest fiscal year."""
    from .views import working_capital as wcv
    rows = wc.rows(src.con, src.ticker)
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    names = {name: (key, sign) for key, name, _, sign in wcv.TRACES}
    names[wcv.CYCLE_TRACE] = ("cash_conversion_cycle", 1)
    drawn = set()
    for tr in fig.data:
        key, sign = names.get(tr.name, (None, 1))
        card.ledger.add(key is not None, src.ticker, card.card, "wc trace", str(tr.name), "trace",
                        "a column of mart.working_capital" if key else f"unknown trace {tr.name!r}")
        if key is None:
            continue
        drawn.add(tr.name)
        card.ledger.add(list(tr.x) == periods, src.ticker, card.card, f"wc {key} periods",
                        str(list(tr.x)), "fy", "the company's fiscal years")
        for r, x, y, cd in zip(rows, tr.x, tr.y, tr.customdata):
            v = r[key]
            card.value(y, None if v is None else sign * v, 1e-9,
                       f"mart.working_capital {x} {key}", f"wc {key} {x}")
            card.prose(" ".join(str(c) for c in cd), _wc_pool(r, src), f"wc {key} {x} hover")
    card.ledger.add(drawn == set(names), src.ticker, card.card, "wc traces", str(sorted(drawn)),
                    "trace", "DSO, DIO, DPO and the cycle")
    card.prose(summary, _wc_pool(rows[-1] if rows else None, src), "wc summary")


def _ca_pool(r: dict | None, src: Sources) -> Pool:
    """A mart.capital_allocation row's own figures for the text around them:
    its bars, lines, yields and market value (close, date, shares), the sums
    the sentence prints (capex + acquisitions, dividends + buybacks, the six
    named lines, and their shares of operating cash flow), its fiscal year,
    the SIC code a reason names, the 31 days of the month-end rule and the
    accessions of the 10-K facts and the cover page behind it."""
    p = Pool()
    p.add("number", 31, "the month-end rule's 31 days")
    if r is None:
        return p
    for k in ("operating_cash_flow", "capex", "acquisitions", "dividends_paid", "buybacks",
              "net_debt_issued", "cash_change", "shares_issued", "market_cap", "close",
              *(b.key for b in ca.BARS)):
        p.add("usd", r[k], f"mart.capital_allocation.{k}")
    for y in ca.YIELDS:
        p.add("pct", r[y.key], f"mart.capital_allocation.{y.key}")
    p.add("number", r["sic"], "mart.capital_allocation.sic")
    if r["untagged"]:
        p.add("usd", 0.0, f"an untagged line counted as $0 ({r['untagged']})")
    p.add("fy", r["fiscal_year"], "mart.capital_allocation.fiscal_year")
    if r["month_end"] is not None:
        p.add("date", r["month_end"].isoformat(), "mart.capital_allocation.month_end")
    if r["shares"] is not None:
        p.add("shares", r["shares"] * r["split_factor"], "mart.capital_allocation shares x split_factor")
        p.add("accession", r["shares_accession"], "mart.capital_allocation.shares_accession")
    if r["split_reason"] is None:
        named = sum(r[b.key] for b in ca.BARS if b.concept)
        p.add("usd", named, "sum of the six named bars")
        ocf = r["operating_cash_flow"]
        for label, v in (("capex + acquisitions", r["to_capex"] + r["to_acquisitions"]),
                         ("dividends + buybacks", r["to_dividends"] + r["to_buybacks"])):
            p.add("usd", v, label)
            if ocf:
                p.add("pct", v / ocf, f"{label} / operating cash flow")
    for (concept, y), (_, acc) in ca.sources(src.con, src.ticker).items():
        if y == r["fiscal_year"]:
            p.add("accession", acc, f"staging.fundamentals {concept} FY{y}")
    return p


def _ca_totals_pool(totals: dict, last: dict | None, src: Sources) -> Pool:
    """The ten-year totals: each sum, its share, the span and the reason."""
    p = _ca_pool(last, src) if last and last["split_reason"] else Pool()
    p.add("usd", totals["operating_cash_flow"], "ten-year operating cash flow")
    for b in ca.BARS:
        p.add("usd", totals["totals"][b.key], f"ten-year total of {b.key}")
        p.add("pct", totals["shares"][b.key], f"ten-year share of {b.key}")
    for y in totals["years"]:
        p.add("fy", y, "a fiscal year of the ten-year span")
    p.add("number", len(totals["years"]), "years in the span")
    return p


def check_capital_allocation(card: Card, src: Sources, split_fig, totals_fig, yield_fig,
                             summary: str, totals_text: str) -> None:
    """The Capital allocation card against mart.capital_allocation: every bar
    and operating cash flow diamond by fiscal year (US$ millions), every
    ten-year share against the sums of the same rows recomputed here, every
    yield point (issuance below zero), every hover and both sentences."""
    from .views import capital_allocation as cav
    rows = ca.rows(src.con, src.ticker)
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    # The stacked bars and the diamonds.
    names = {b.label: (b.key, 1e-6, 1) for b in ca.BARS}
    names[cav.OCF_TRACE] = ("operating_cash_flow", 1e-6, 1)
    drawn = set()
    for tr in split_fig.data:
        key, scale, sign = names.get(tr.name, (None, 1, 1))
        card.ledger.add(key is not None, src.ticker, card.card, "ca trace", str(tr.name), "trace",
                        "a column of mart.capital_allocation" if key else f"unknown trace {tr.name!r}")
        if key is None:
            continue
        drawn.add(tr.name)
        card.ledger.add(list(tr.x) == periods, src.ticker, card.card, f"ca {key} periods",
                        str(list(tr.x)), "fy", "the company's fiscal years")
        for r, x, y, cd in zip(rows, tr.x, tr.y, tr.customdata):
            v = r[key]
            if key == "operating_cash_flow" and r["split_reason"] is not None:
                v = None
            card.value(y, None if v is None else v * scale, 1e-9,
                       f"mart.capital_allocation {x} {key}", f"ca {key} {x}")
            card.prose(" ".join(str(c) for c in cd), _ca_pool(r, src), f"ca {key} {x} hover")
    card.ledger.add(drawn == set(names), src.ticker, card.card, "ca traces", str(sorted(drawn)),
                    "trace", "the seven parts and operating cash flow")
    # The ten-year shares, summed again here from the rows.
    split = [r for r in rows if r["split_reason"] is None][-ca.TOTAL_YEARS:]
    ocf = sum(r["operating_cash_flow"] for r in split)
    totals = ca.ten_year(rows)
    tr = totals_fig.data[0]
    card.ledger.add(list(tr.x) == [b.label for b in ca.BARS], src.ticker, card.card,
                    "ca totals bars", str(list(tr.x)), "trace", "the seven parts in order")
    for b, y, cd in zip(ca.BARS, tr.y, tr.customdata):
        want = (sum(r[b.key] for r in split) / ocf * 100) if split and ocf > 0 else None
        card.value(y, want, 1e-9, f"sum of {b.key} / sum of operating cash flow over "
                   f"{len(split)} fiscal years", f"ca totals {b.key}")
        card.prose(" ".join(str(c) for c in cd), _ca_totals_pool(totals, rows[-1] if rows else None,
                                                                   src), f"ca totals {b.key} hover")
    card.prose(totals_text, _ca_totals_pool(totals, rows[-1] if rows else None, src),
               "ca totals sentence")
    # The yields.
    ynames = {name: (key, sign) for key, name, _, sign in cav.YIELD_TRACES}
    seen = set()
    for tr in yield_fig.data:
        key, sign = ynames.get(tr.name, (None, 1))
        card.ledger.add(key is not None, src.ticker, card.card, "ca yield trace", str(tr.name),
                        "trace", "a yield of mart.capital_allocation" if key
                        else f"unknown trace {tr.name!r}")
        if key is None:
            continue
        seen.add(tr.name)
        for r, x, y, cd in zip(rows, tr.x, tr.y, tr.customdata):
            v = r[key]
            card.value(y, None if v is None else sign * v * 100, 1e-9,
                       f"mart.capital_allocation {x} {key}", f"ca {key} {x}")
            card.prose(" ".join(str(c) for c in cd), _ca_pool(r, src), f"ca {key} {x} hover")
    card.ledger.add(seen == set(ynames), src.ticker, card.card, "ca yield traces", str(sorted(seen)),
                    "trace", "the four yields")
    card.prose(summary, _ca_pool(rows[-1] if rows else None, src), "ca summary")


def _credit_pool(rows: list[dict], inputs: val.Inputs) -> Pool:
    """What the Credit section may print: every year's measures and their
    inputs, the band bounds and spreads of the rating table, its dates, the
    Treasury yield and date, the synthetic and default costs of debt and
    their gap, the axis edges and the SIC code a reason names."""
    p = Pool()
    for r in rows:
        p.add("fy", r["fiscal_year"], "mart.credit_metrics.fiscal_year")
        for k in ("ebit", "interest_expense", "ebitda", "net_debt", "total_debt", "equity"):
            p.add("usd", r[k], f"mart.credit_metrics.{k} FY{r['fiscal_year']}")
        for k in ("interest_coverage", "net_debt_to_ebitda"):
            p.add("x", r[k], f"mart.credit_metrics.{k} FY{r['fiscal_year']}")
        for k in ("default_spread", "debt_to_capital"):
            p.add("pct", r[k], f"mart.credit_metrics.{k} FY{r['fiscal_year']}")
        p.add("number", r["sic"], "mart.credit_metrics.sic")
    t = cr.table()
    for b in t.bands:
        p.add("x", b.greater_than, f"raw.coverage_ratings {b.rating} lower bound")
        p.add("pct", b.spread, f"raw.coverage_ratings {b.rating} spread")
    p.add("number", int(t.data_as_of.split()[-1]), "raw.coverage_ratings.data_as_of year")
    p.add("date", t.retrieved, "raw.coverage_ratings.retrieved")
    for edge in (cr_view_edges()):
        p.add("x", edge, "the chart's axis edge")
        p.add("number", edge, "the chart's axis edge")
    chk = cr.check(inputs)
    p.add("pct", chk.risk_free, "raw.treasury_yields 10 Yr on the DCF's date")
    p.add("date", chk.risk_free_date, "the DCF's Treasury date")
    p.add("pct", chk.synthetic, "10-year Treasury + the rating's spread")
    p.add("pct", chk.default, "the cost of debt slider's default")
    if chk.gap is not None:
        p.add("number", chk.gap * 100, "synthetic less default, in points")
        p.add("number", abs(chk.gap) * 100, "synthetic less default, in points")
    return p


def cr_view_edges() -> tuple[float, float]:
    from .views import credit as crv
    return crv.CAP, crv.FLOOR


def check_credit(card: Card, src: Sources, inputs: val.Inputs, box, fig, dcf: Pool) -> None:
    """The Credit section against mart.credit_metrics: each point by fiscal
    year (the coverage, or the axis edge beyond it, a gap where there is
    none), each history cell by position, every hover and sentence."""
    from .views import credit as crv
    rows = cr.rows(src.con, src.ticker)
    pool = _credit_pool(rows, inputs).extend(dcf)
    shown = [r for r in rows if r["excluded_reason"] is None]
    if shown:
        tr = fig.data[0]
        card.ledger.add(tr.name == crv.TRACE and list(tr.x) == [f"FY{r['fiscal_year']}" for r in shown],
                        src.ticker, card.card, "credit trace", str(tr.name), "trace",
                        "the company's fiscal years in mart.credit_metrics")
        for r, x, y, cd in zip(shown, tr.x, tr.y, tr.customdata):
            c = r["interest_coverage"]
            want = None if c is None else min(max(c, crv.FLOOR), crv.CAP)
            card.value(y, want, 1e-12, f"mart.credit_metrics {x} interest_coverage (axis-clipped)",
                       f"credit {x}")
            card.prose(" ".join(str(v) for v in cd), pool, f"credit {x} hover")
    skip = set()
    for table in tables(box):
        skip.add(id(table))
        _, body = rows_of(table)
        for r, cells in zip(reversed(rows), body):
            fy = r["fiscal_year"]
            card.cell(text_of(cells[0]), fy, "mart.credit_metrics.fiscal_year", f"credit FY{fy}", "fy")
            for cell, key in ((cells[1], "interest_coverage"), (cells[3], "default_spread"),
                              (cells[4], "net_debt_to_ebitda"), (cells[5], "debt_to_capital")):
                card.cell(text_of(cell), r[key], f"mart.credit_metrics FY{fy} {key}",
                          f"credit FY{fy} {key}")
                card.prose(getattr(cell, "title", None) or "", pool, f"credit FY{fy} {key} title")
            card.ledger.add(text_of(cells[2]) == (r["rating"] or NA), src.ticker, card.card,
                            f"credit FY{fy} rating", text_of(cells[2]), "rating",
                            f"mart.credit_metrics FY{fy} rating {r['rating']!r}")
        card.ledger.add(len(body) == len(rows), src.ticker, card.card, "credit table rows",
                        str(len(body)), "rows", "one row per fiscal year")
    for where, text in texts(box, skip):
        card.prose(text, pool, f"credit{where}")


def _ep_pool(rows: list[dict]) -> Pool:
    """What the Return on capital card may print: every year's ROIC, WACC and
    their inputs, spread, invested capital and economic profit, the dates of
    the WACC's market inputs, the fallbacks the WACC text names, the count of
    years above the WACC and the SIC code a reason names."""
    p = Pool()
    shown = [r for r in rows if r["excluded_reason"] is None]
    for r in rows:
        fy = r["fiscal_year"]
        lab = f"mart.economic_profit FY{fy}"
        p.add("fy", fy, "mart.economic_profit.fiscal_year")
        p.add("fy", fy - 1, "the year before, which invested capital is averaged with")
        for k in ("roic", "wacc", "cost_of_equity", "risk_free", "cost_of_debt", "tax_rate",
                  "debt_weight", "equity_risk_premium"):
            p.add("pct", r[k], f"{lab} {k}")
        if r["debt_weight"] is not None:
            p.add("pct", 1 - r["debt_weight"], f"{lab} 1 - debt_weight")
        if r["spread"] is not None:
            p.add("number", r["spread"] * 100, f"{lab} spread, in points")
            p.add("number", abs(r["spread"]) * 100, f"{lab} spread, in points")
        for k in ("economic_profit", "average_invested_capital", "market_equity", "total_debt",
                  "close"):
            p.add("usd", r[k], f"{lab} {k}")
        p.add("number", r["beta"], f"{lab} beta")
        p.add("number", r["beta_months"], f"{lab} beta_months")
        for k in ("risk_free_date", "close_date", "shares_filed", "period_end", "beta_first_month",
                  "beta_last_month"):
            p.add("date", r[k], f"{lab} {k}")
        p.add("number", r["sic"], "mart.economic_profit.sic")
    p.add("number", 60, "the 60 monthly returns of the beta rule")
    p.add("number", 1, "the DCF's fallback beta")
    p.add("number", 1.5, "the DCF's Treasury + 1.5 points fallback")
    both = [r for r in shown if r["economic_profit"] is not None]
    p.add("number", len(both), "fiscal years with both ROIC and WACC")
    p.add("number", sum(r["economic_profit"] > 0 for r in both), "fiscal years with ROIC above WACC")
    return p


def check_economic_profit(card: Card, src: Sources, fig, box) -> None:
    """The Return on capital card against mart.economic_profit: each ROIC and
    WACC point by fiscal year (percent, a gap where the mart has none), each
    vertex of the shading, each table cell by position, every hover and
    sentence."""
    from .views import economic_profit as epv
    rows = ep.rows(src.con, src.ticker)
    shown = [r for r in rows if r["excluded_reason"] is None]
    pool = _ep_pool(rows)
    by_year = {r["fiscal_year"]: r for r in shown}
    years = [r["fiscal_year"] for r in shown]
    lines = {epv.ROIC_TRACE: "roic", epv.WACC_TRACE: "wacc"}
    drawn = set()
    if shown and any(r["roic"] is not None or r["wacc"] is not None for r in shown):
        for tr in fig.data:
            if tr.name in lines:
                key = lines[tr.name]
                drawn.add(tr.name)
                card.ledger.add(list(tr.x) == years, src.ticker, card.card, f"ep {key} years",
                                str(list(tr.x)), "fy", "the company's fiscal years")
                for r, y, cd in zip(shown, tr.y, tr.customdata):
                    v = r[key]
                    card.value(y, None if v is None else v * 100, 1e-9,
                               f"mart.economic_profit FY{r['fiscal_year']} {key}",
                               f"ep {key} FY{r['fiscal_year']}")
                    card.prose(" ".join(str(c) for c in cd), pool,
                               f"ep {key} FY{r['fiscal_year']} hover")
                continue
            up = tr.name == epv.ABOVE
            card.ledger.add(tr.name in (epv.ABOVE, epv.BELOW), src.ticker, card.card,
                            "ep shading", str(tr.name), "trace", "the green or red shading")
            for x, y in zip(tr.x, tr.y):
                if x is None:
                    continue
                if float(x).is_integer():
                    r = by_year.get(int(x))
                    ok = r is not None and r["spread"] is not None and (
                        close_to(y, r["roic"] * 100, 1e-9) or close_to(y, r["wacc"] * 100, 1e-9)) \
                        and (r["spread"] >= 0) == up or (r is not None and r["spread"] == 0)
                    card.ledger.add(ok, src.ticker, card.card, f"ep shading FY{int(x)}", repr(y),
                                    "trace", f"FY{int(x)} ROIC or WACC on its side")
                    continue
                a, b = by_year.get(int(x)), by_year.get(int(x) + 1)
                if a is None or b is None or None in (a["spread"], b["spread"]):
                    card.ledger.add(False, src.ticker, card.card, f"ep crossing {x}", repr(y),
                                    "trace", "a crossing between two years with both values")
                    continue
                d0, d1 = a["spread"] * 100, b["spread"] * 100
                t = d0 / (d0 - d1)
                card.value(x, a["fiscal_year"] + t, 1e-9, "where the lines cross", f"ep crossing x {x}")
                card.value(y, a["roic"] * 100 + t * (b["roic"] - a["roic"]) * 100, 1e-9,
                           "the lines' value where they cross", f"ep crossing y {x}")
        card.ledger.add(drawn == set(lines), src.ticker, card.card, "ep traces", str(sorted(drawn)),
                        "trace", "ROIC and WACC")
    skip = set()
    for table in tables(box):
        skip.add(id(table))
        _, body = rows_of(table)
        for r, cells in zip(reversed(shown), body):
            fy = r["fiscal_year"]
            card.cell(text_of(cells[0]), fy, "mart.economic_profit.fiscal_year", f"ep FY{fy}", "fy")
            spread = None if r["spread"] is None else r["spread"] * 100
            for cell, v, key in ((cells[1], r["roic"], "roic"), (cells[2], r["wacc"], "wacc"),
                                 (cells[3], spread, "spread"),
                                 (cells[4], r["average_invested_capital"], "average_invested_capital"),
                                 (cells[5], r["economic_profit"], "economic_profit")):
                card.cell(text_of(cell), v, f"mart.economic_profit FY{fy} {key}", f"ep FY{fy} {key}")
                card.prose(getattr(cell, "title", None) or "", pool, f"ep FY{fy} {key} title")
        card.ledger.add(len(body) == len(shown), src.ticker, card.card, "ep table rows",
                        str(len(body)), "rows", "one row per fiscal year")
    for where, text in texts(box, skip):
        card.prose(text, pool, f"ep{where}")


def check_growth(card: Card, src: Sources, inputs: val.Inputs, ov: dict, box, dcf: Pool) -> None:
    """The DCF card's growth check: every number against the sliders'
    assumptions, the return on new capital g / R and the median ROIC
    recomputed here from mart.economic_profit."""
    a = inputs.assumptions(ov)
    p = Pool().extend(dcf)
    if a is not None:
        g, nm = a.revenue_growth, a.operating_margin * (1 - a.tax_rate)
        for v, label in ((g, "revenue growth"), (a.reinvestment_rate, "reinvestment rate"),
                         (nm, "operating margin x (1 - tax rate)")):
            p.add("pct", v, label)
            p.add("pct", -v, label + ", sign turned")
        if nm > 0:
            wc = a.working_capital_rate * g / ((1 + g) * nm)
            r_share = a.reinvestment_rate + wc
            p.add("pct", wc, "w x g / ((1 + g) x NOPAT margin)")
            p.add("pct", r_share, "R = reinvestment rate + working capital share")
            if r_share != 0:
                p.add("pct", g / r_share, "g / R, the implied return on new capital")
        roics = [(r["fiscal_year"], r["roic"]) for r in ep.rows(src.con, src.ticker)
                 if r["roic"] is not None]
        if roics:
            med = statistics.median(v for _, v in roics)
            p.add("pct", med, "median ROIC of mart.economic_profit")
            p.add("pct", roics[-1][1], "latest ROIC of mart.economic_profit")
            p.add("number", len(roics), "years with a ROIC")
            for y, _ in roics:
                p.add("fy", y, "a year with a ROIC")
            if nm > 0:
                p.add("pct", r_share * med, "R x median ROIC")
                if med > 0:
                    p.add("pct", g / med, "g / median ROIC")
                    if r_share != 0:
                        p.add("x", g / r_share / med, "implied / median ROIC")
                        p.add("number", g / r_share / med, "implied / median ROIC")
    p.add("number", ep.FLAG_HIGH, "the flag's upper multiple")
    p.add("number", ep.FLAG_LOW, "the flag's lower multiple")
    for where, text in texts(box, set()):
        card.prose(text, p, f"growth{where}")


def check_strip(card: Card, src: Sources, cell, ratio: str, kind: str, basis: str, own) -> None:
    con, t = src.con, src.ticker
    where = f"strip {basis}: {ratio}"
    if own is None:
        card.ledger.add(text_of(cell) == "", t, card.card, where, text_of(cell), "strip",
                        "no mart.ratio_percentiles row")
        return
    _, period, division, value, reason, rank, pctl, all_pct, all_ranked = own
    others = con.execute(
        "SELECT ticker, value FROM mart.ratio_percentiles WHERE basis = ? AND ratio = ? "
        "AND division = ? AND unranked_reason IS NULL", [basis, ratio, division]).fetchall()
    if not others:
        card.ledger.add(text_of(cell) == "", t, card.card, where, text_of(cell), "strip",
                        "the division ranks no company")
        return
    by = dict(others)
    p = Pool()
    fk = {"pct": "pct", "x": "x", "usd": "usd"}[kind]
    p.add(fk, value, f"mart.ratio_percentiles value ({t})")
    p.add(fk, statistics.median(by.values()), "median of the division's ranked values, recomputed")
    p.add("count", len(others), "number of ranked companies in the division")
    p.add("count", rank, "mart.ratio_percentiles.division_rank")
    p.add("count", all_ranked, "mart.ratio_percentiles.all_ranked")
    for x, lab in ((pctl, "division_percentile"), (all_pct, "all_percentile")):
        if x is not None:
            p.add("ordinal", round(x * 100), f"mart.ratio_percentiles.{lab} x 100")
    m = re.search(r"FY(\d{4})", period or "")
    if m:
        p.add("fy", int(m.group(1)), "mart.ratio_percentiles.period")
    for d in re.findall(r"\d{4}-\d{2}-\d{2}", period or ""):
        p.add("date", d, "mart.ratio_percentiles.period")
    for x in walk(cell):
        if isinstance(x, str):
            continue
        title = getattr(x, "title", None)
        cls = getattr(x, "className", "") or ""
        if "strip-dot" in cls and "strip-self" not in cls and isinstance(title, str):
            tick, _, rest = title.partition(" ")
            tok = first_number(rest)
            card.cell(rest.replace(" (beyond the strip's end)", ""), by.get(tick),
                      f"mart.ratio_percentiles value ({tick})", f"{where} dot {tick}", tok and tok.kind)
        elif isinstance(title, str):
            card.prose(title, p, f"{where} title")
    for x in _children(cell):
        if type(x).__name__ == "Div" and "strip-text" in (getattr(x, "className", "") or ""):
            card.prose(text_of(x), p, f"{where} text")


def check_snapshot(card: Card, src: Sources, comp) -> None:
    con, t = src.con, src.ticker
    cur = con.execute("SELECT * FROM mart.valuation_snapshot WHERE ticker = ?", [t])
    row = cur.fetchone()
    p = Pool()
    if row is not None:
        snap = dict(zip([d[0] for d in cur.description], row))
        for k in ("market_cap", "enterprise_value", "price"):
            p.add("usd", snap[k], f"mart.valuation_snapshot.{k}")
        for k in ("pe", "ev_ebit"):
            p.add("x", snap[k], f"mart.valuation_snapshot.{k}")
        p.add("pct", snap["fcf_yield"], "mart.valuation_snapshot.fcf_yield")
        p.add("shares", snap["shares"], "mart.valuation_snapshot.shares")
        for k in ("shares_split_factor", "eps_split_factor"):
            p.add("number", snap[k], f"mart.valuation_snapshot.{k}")
        p.add("date", snap["shares_as_of"], "mart.valuation_snapshot.shares_as_of")
        p.add("date", snap["price_date"], "mart.valuation_snapshot.price_date")
        p.add("fy", snap["fiscal_year"], "mart.valuation_snapshot.fiscal_year")
        year = raw_year_change(src.extract_dir, t)
        if year:
            p.add("pct", year[0], "1-year change recomputed from the raw Yahoo file")
            p.add("usd", year[1], "raw Yahoo close one calendar year earlier")
            p.add("date", year[2], "date of the raw Yahoo close one calendar year earlier")
        close = raw_close_on_or_before(src.extract_dir, t, str(snap["price_date"]))
        if close is None or abs(close[0] - snap["price"]) > 1e-9 or close[1] != str(snap["price_date"]):
            card.ledger.add(False, t, card.card, "snapshot close", str(snap["price"]), "usd",
                            f"raw Yahoo file close {close}")
    shown = bool(definitions(comp))
    card.ledger.add(shown == (row is not None), t, card.card, "snapshot", "", "not available",
                    "mart.valuation_snapshot row" if row is not None else "no snapshot row")
    for where, text in texts(comp, set()):
        card.prose(text, p, f"snapshot{where}")


def _printed(table, label: str, column: str) -> str | None:
    """The figure a table prints in the row `label` under the head `column`."""
    head, body = rows_of(table)
    at = [text_of(h) for h in head].index(column)
    for cells in body:
        if re.sub(r" explain$", "", text_of(cells[0])) == label:
            return own_text(cells[at]) or text_of(cells[at])
    return None


def check_overview(card: Card, src: Sources, head, tiles: list, value, shown: dict,
                   inputs: val.Inputs, panel) -> None:
    """The overview against the rendered cards it links to (`shown`, `panel`)
    and against the sources behind them."""
    con, t = src.con, src.ticker
    by = {x.key: x for x in [*tiles, value]}
    last = con.execute("SELECT max(fiscal_year) FROM mart.ratios WHERE ticker = ?", [t]).fetchone()[0]
    fy = f"FY{last}"
    raw = {y: src.years.get(y, {}) for y in range(last - 60, last + 1)}

    def over(y, a, b, sign=None):
        x, z = raw[y].get(a), raw[y].get(b)
        if x is None or z is None:
            return None
        return x - z if sign else (x / z if z else None)

    def same(key: str, where: str, printed: str | None) -> None:
        """The tile prints exactly what its card prints."""
        tile = by[key]
        ok = printed is not None and tile.value == (printed or NA)
        card.ledger.add(ok, t, card.card, f"{key} against {where}", tile.value, "same text",
                        f"{where} prints it" if ok else f"{where} prints {printed!r}")

    def figure(key: str, source, label: str) -> None:
        """The tile holds `source`; a missing one says why."""
        tile = by[key]
        card.cell(tile.value, source, label, key)
        card.ledger.add(source is not None or (tile.value == NA and bool(tile.note.strip())), t, card.card,
                        f"{key} reason", tile.note[:80], "not available", f"{label}: a reason where it is missing")

    def trend(key: str, source: dict, against: dict | None = None) -> None:
        """Every point of the drawn history, its gaps included."""
        tr_ = by[key].trend
        if tr_ is None:
            return
        for i, (period, v) in enumerate(tr_.points):
            card.value(v, source.get(period), 1e-9 * abs(v or 1), f"{key} of {period}", f"{key} trend {period}")
            if tr_.against:
                w = tr_.against[i]
                card.value(w, against.get(period), 1e-9, f"WACC of {period}", f"{key} trend {period} WACC")

    # The two raw-value tiles, the margin and the free cash flow.
    figure("revenue", raw[last].get("revenue"), f"raw 10-K revenue {fy}")
    same("revenue", "Statements", _printed(shown["income"], "Revenue", fy))
    trend("revenue", {f"FY{y}": v.get("revenue") for y, v in raw.items()})
    growth = _printed(shown["ratios"], "Revenue growth", fy)
    note = by["revenue"].note
    ok = note == f"growth {growth} on FY{last - 1}" if growth != NA else note.startswith(f"growth {NA}: ")
    card.ledger.add(ok, t, card.card, "revenue growth against Ratios", note, "same text",
                    f"Ratios prints {growth!r}")
    r0, r1 = raw[last - 1].get("revenue"), raw[last].get("revenue")
    pool = Pool()
    pool.add("pct", r1 / r0 - 1 if r0 and r1 is not None and r0 > 0 else None, "raw revenue growth")
    _fy_pool(pool, (last - 1, last))
    card.prose(note, pool, "revenue growth")

    nim = by["margin"].label.startswith("Net interest margin")
    if nim:
        marts = dict(con.execute("SELECT 'FY' || fiscal_year, value FROM mart.ratios WHERE ticker = ? "
                                 "AND ratio = 'net_interest_margin'", [t]).fetchall())
        card.ledger.add(inputs.is_financial, t, card.card, "margin", by["margin"].label, "not available",
                        "a net interest margin is shown for finance filers only")
    else:
        marts = {f"FY{y}": over(y, "operating_income", "revenue") for y in raw}
    figure("margin", marts.get(fy), f"{'mart.ratios net interest' if nim else 'raw 10-K operating'} margin {fy}")
    same("margin", "Ratios", _printed(shown["ratios"], by["margin"].label.split(",")[0], fy))
    trend("margin", marts)

    cash = {f"FY{y}": over(y, "operating_cash_flow", "capex", "-") for y in raw}
    figure("fcf", cash[fy], f"raw 10-K operating cash flow less capex {fy}")
    same("fcf", "Ratios", _printed(shown["ratios"], "Free cash flow", fy))
    trend("fcf", cash)

    # Return on capital, or a finance filer's return on equity.
    if inputs.is_financial:
        roe = dict(con.execute("SELECT period, roe_three_step FROM mart.ratios_dupont WHERE ticker = ? "
                               "AND period_type = 'fiscal_year'", [t]).fetchall())
        figure("return", roe.get(fy), f"mart.ratios_dupont ROE {fy}")
        same("return", "DuPont", _printed(tables(shown["dupont"])[0], "Return on equity", fy))
        trend("return", roe)
    else:
        rows = {f"FY{y}": (a, b) for y, a, b in con.execute(
            "SELECT fiscal_year, roic, wacc FROM mart.economic_profit WHERE ticker = ?", [t]).fetchall()}
        roic, wacc = rows[fy]
        figure("return", roic, f"mart.economic_profit ROIC {fy}")
        table = next((x for x in tables(shown["ep"]) if x.id == "ep-history"), None)
        cells = ((_printed(table, fy, "ROIC"), _printed(table, fy, "WACC")) if table is not None else (NA, NA))
        same("return", "Return on capital", cells[0])
        note = by["return"].note
        ok = f"against a WACC of {cells[1]}" in note if wacc is not None else f"WACC {NA}: " in note
        card.ledger.add(ok, t, card.card, "WACC against Return on capital", note, "same text",
                        f"Return on capital prints {cells[1]!r}")
        pool = Pool()
        pool.add("pct", wacc, "mart.economic_profit.wacc")
        _fy_pool(pool, raw)
        card.prose(note, pool, "return note")
        trend("return", {k: v[0] for k, v in rows.items()}, {k: v[1] for k, v in rows.items()})

    # P/E and its place in the company's own month ends.
    hist = con.execute("SELECT month_end, pe FROM mart.multiples_history WHERE ticker = ? ORDER BY month_end",
                       [t]).fetchall()
    pe, vals = hist[-1][1] if hist else None, [v for _, v in hist if v is not None]
    figure("pe", pe, "mart.multiples_history latest P/E")
    sentence, note = shown["history"], by["pe"].note
    if pe is not None:
        ok = f"P/E {by['pe'].value} at the latest close" in sentence
        card.ledger.add(ok, t, card.card, "pe against Valuation history", by["pe"].value, "same text", sentence[:120])
        pool = Pool()
        pool.add("count", len(vals), "month ends with a P/E in mart.multiples_history")
        if len(vals) >= mh.MIN_POINTS:
            below = sum(v < pe for v in vals)
            pool.add("ordinal", 100 * below / (len(vals) - 1), "PERCENT_RANK of the latest P/E, recomputed")
            place = note.split(" percentile")[0]
            card.ledger.add(f"the {place} percentile of its own history" in sentence, t, card.card,
                            "pe percentile against Valuation history", place, "same text", sentence[:160])
        card.prose(note, pool, "pe percentile")
    else:
        card.ledger.add(note in sentence, t, card.card, "pe reason against Valuation history", note,
                        "same text", sentence[:160])
    trend("pe", {d.strftime("%b %Y"): v for d, v in hist})

    # The value per share, at the default and with every slider moved.
    check_overview_value(card, src, value, inputs, panel, {})

    # The head: name, industry, year end, close and 1-year change.
    name, industry = con.execute("SELECT name, sic_description FROM raw.companies WHERE ticker = ?", [t]).fetchone()
    text = text_of(head)
    card.ledger.add(name in text and (industry or "") in text, t, card.card, "head", text[:80], "same text",
                    "name and industry in raw.companies")
    pool = src.base_pool()
    _fy_pool(pool, (last,))
    pool.add("number", last, "the latest fiscal year")
    pool.add("date", con.execute("SELECT max(period_end) FROM mart.economic_profit WHERE ticker = ? "
                                 "AND fiscal_year = ?", [t, last]).fetchone()[0], "its period end")
    pool.add("number", 1, "one year")
    year = raw_year_change(src.extract_dir, t)
    if year:
        pool.add("pct", year[0], "1-year change recomputed from the raw Yahoo file")
        pool.add("usd", year[1], "raw Yahoo close a year earlier")
        pool.add("date", year[2], "its date")
    for where, piece in texts(head, set()):
        if piece not in (name, industry):
            card.prose(piece, pool, f"head{where}")
    snap = dict(definitions(shown["snapshot"]))
    link = next((x for x in walk(head) if type(x).__name__ == "A"), None)
    prints = text_of(link) if link is not None else ""
    ok = "Close" in snap and all(x in prints for x in (snap["Close"].split(" on ")[0], snap["Close"].split(" on ")[1]))
    card.ledger.add(ok, t, card.card, "close against the snapshot", prints, "same text", snap.get("Close", NA))
    change = snap.get("Change in 1 year", NA).split(" from ")[0]
    card.ledger.add(change in prints, t, card.card, "1-year change against the snapshot", prints, "same text", change)

    # Each hover: the tag, accession, formula and the trend's two ends.
    for x in by.values():
        pool = src.base_pool()
        _fy_pool(pool, raw)
        if x.trend is not None:
            for period, v in x.trend.points:
                pool.add({"usd": "usd", "pct": "pct", "times": "x"}[x.trend.kind], v, f"{x.key} of {period}")
                if re.fullmatch(r"\w{3} \d{4}", period):
                    d = next(m for m, _ in hist if m.strftime("%b %Y") == period)
                    pool.add("date", d.strftime("%Y-%m"), "a month end in mart.multiples_history")
        for (d,) in con.execute("SELECT DISTINCT period_end FROM mart.multiples_history WHERE ticker = ? AND "
                                "period_end IS NOT NULL UNION SELECT period_end FROM mart.economic_profit "
                                "WHERE ticker = ?", [t, t]).fetchall():
            pool.add("date", d, "a period end")
        card.prose(x.hover, pool, f"{x.key} hover")


def check_overview_value(card: Card, src: Sources, tile, inputs: val.Inputs, panel, ov: dict) -> None:
    """The value tile against the definition the DCF (or residual income)
    card prints at the same sliders, and against the valuation."""
    t = src.ticker
    term = "Residual income value per share" if inputs.is_financial else "DCF value per share"
    printed = dict(definitions(panel)).get(term)
    card.ledger.add(tile.value == (printed or NA), t, card.card, "value against its card", tile.value,
                    "same text", f"{term} prints {printed or NA!r}")

    def worth(o: dict) -> float | None:
        if inputs.is_financial:
            a = None if inputs.ri_missing else inputs.ri_assumptions(o)
            return None if a is None else val.residual_income(inputs.book_equity, inputs.shares, a).per_share
        a = None if inputs.base is None else inputs.assumptions(o)
        return None if a is None else val.dcf(inputs.base, a).per_share

    value, default = worth(ov), worth({})
    card.cell(tile.value, value, "the valuation's value per share", "value")
    card.ledger.add(value is not None or bool(tile.note.strip()), t, card.card, "value reason", tile.note[:80],
                    "not available", "a reason where it is missing")
    off = any(v is not None for k, v in ov.items() if k not in (val.MID_YEAR, val.COUNT_SBC, val.SYNTHETIC_DEBT))
    card.ledger.add(tile.changed == off and (not off or "; default " in tile.note), t, card.card,
                    "value marked as changed", str(tile.changed), "same text", f"a slider is off its default: {off}")
    close = raw_close_on_or_before(src.extract_dir, t, None)
    pool = Pool()
    pool.add("usd", default, "the default value per share")
    if close:
        pool.add("usd", close[0], "raw Yahoo price file, latest close")
        if value is not None:
            pool.add("pct", value / close[0] - 1, "the value over the raw close, less one")
    card.prose(tile.note, pool, "value note")


def add_class_rows(p: Pool, src: Sources) -> None:
    """A multi-class company's latest cover-page count, summed again from the
    raw instance rows of the extract (evaluation.raw_class_sums): each class's
    shares and factor, the sum, its accession and date."""
    from .evaluation import raw_class_sums
    from .share_classes import RULES, load
    doc = load(src.extract_dir, src.ticker) if src.ticker in RULES else None
    if not doc:
        return
    sums = [r for r in raw_class_sums(src.ticker, doc).values() if r]
    if not sums:
        return
    top = max(sums, key=lambda r: (r["end"], r["filed"]))
    where = f"raw instance rows of {top['accn']}"
    for c, factor, rate in top["parts"]:
        add_object(p, c["shares"], f"{where}: class {c['share_class']} shares")
        add_object(p, int(factor) if float(factor).is_integer() else factor,
                   f"{where}: class {c['share_class']} factor")
        if rate:
            p.add("date", rate["date"], f"{where}: class {c['share_class']} rate date")
    add_object(p, int(top["val"]), f"{where}: sum of shares x factor")
    p.add("count", len(top["parts"]), f"{where}: number of classes")
    p.add("accession", top["accn"], where)
    p.add("date", top["end"], f"{where}: cover date")


def dcf_pool(src: Sources, inputs: val.Inputs, a: val.Assumptions | None, ov: dict) -> Pool:
    """The DCF card's sources: the raw filings, Treasury and price rows, the
    inputs and defaults, and every result of the valuation functions at these
    assumptions, with the few quantities the card derives from them."""
    p = src.base_pool()
    add_object(p, inputs.base, "valuation.company_inputs.base")
    for k in ("price", "shares", "risk_free", "book_equity", "diluted_shares",
              "shares_split_factor", "diluted_split_factor"):
        add_object(p, getattr(inputs, k), f"valuation.company_inputs.{k}")
    for k in ("price_date", "risk_free_date", "shares_as_of", "latest_close_date", "diluted_accession"):
        add_object(p, getattr(inputs, k), f"valuation.company_inputs.{k}")
    p.add("fy", inputs.fiscal_year, "valuation.company_inputs.fiscal_year")
    p.add("fy", inputs.diluted_fiscal_year, "valuation.company_inputs.diluted_fiscal_year")
    if inputs.price is not None and inputs.shares is not None:
        p.add("usd", inputs.price * inputs.shares, "market value of equity: cover-page shares x close")
    add_class_rows(p, src)
    roes = src.con.execute("SELECT count(*) FROM mart.ratios WHERE ticker = ? AND ratio = 'roe' "
                           "AND value IS NOT NULL", [src.ticker]).fetchone()[0]
    p.add("count", roes, "years with an ROE in mart.ratios")
    roe_values = [r[0] for r in src.con.execute(
        "SELECT value FROM mart.ratios WHERE ticker = ? AND ratio = 'roe' AND value IS NOT NULL",
        [src.ticker]).fetchall()]
    if roe_values:
        p.add("pct", statistics.median(roe_values), "median of the yearly ROEs in mart.ratios")
    for k, d in {**inputs.defaults, **inputs.ri_defaults}.items():
        add_object(p, d.value, f"default {k}")
    if inputs.beta_fit is not None:
        b = inputs.beta_fit
        p.add("count", len(b.months), "beta regression: monthly returns")
        if b.months:
            p.add("date", b.months[0], "beta regression: first month")
            p.add("date", b.months[-1], "beta regression: last month")
        add_object(p, b.covariance, "beta regression covariance")
        add_object(p, b.variance, "beta regression variance")
        add_object(p, b.value, "beta regression slope")
    if inputs.record is not None:
        add_object(p, inputs.record, "valuation.three_year_record")
    if inputs.risk_free_date and inputs.latest_close_date:
        p.add("count", val.business_days_between(inputs.risk_free_date, inputs.latest_close_date),
              "business days from the Treasury date to the latest close")
    p.add("count", val.STALE_RATE_BUSINESS_DAYS, "valuation.STALE_RATE_BUSINESS_DAYS")
    p.add("count", val.BETA_MONTHS, "valuation.BETA_MONTHS")
    for k, v in vars(val).items():
        if k.isupper() and isinstance(v, (int, float)) and not isinstance(v, bool):
            add_object(p, v, f"valuation.{k}")
    for k, (lo, hi, step) in val.REVERSE_RANGES.items():
        add_object(p, [lo, hi, step], f"valuation.REVERSE_RANGES[{k}]")
    for s in list(val.SPECS) + list(val.RI_SPECS):
        add_object(p, [s.low, s.high, s.step], f"slider range of {s.key}")
        add_object(p, val.TORNADO_STEPS.get(s.key), f"valuation.TORNADO_STEPS[{s.key}]")
        if s.key in val.TORNADO_STEPS:
            p.add("number", val.TORNADO_STEPS[s.key] * (100 if s.unit == "%" else 1),
                  f"valuation.TORNADO_STEPS[{s.key}] as printed")
    # The WACC sentence reads the sliders even when another assumption is
    # still missing and the DCF cannot run.
    v = {k: ov.get(k) if ov.get(k) is not None else inputs.defaults[k].value
         for k in ("beta", "equity_risk_premium", "cost_of_debt", "tax_rate", "debt_weight")}
    for k, x in v.items():
        add_object(p, x, f"slider {k}")
    if None not in v.values() and inputs.risk_free is not None:
        ke = inputs.risk_free + v["beta"] * v["equity_risk_premium"]
        kd = v["cost_of_debt"] * (1 - v["tax_rate"])
        w = v["debt_weight"]
        p.add("pct", ke, "cost of equity = Treasury + beta x premium (sliders)")
        p.add("pct", kd, "cost of debt x (1 - tax) (sliders)")
        p.add("pct", 1 - w, "equity weight = 1 - debt weight (sliders)")
        p.add("pct", (1 - w) * ke + w * kd, "WACC from the sliders")
    if a is None:
        return p
    add_object(p, a, "valuation.Assumptions")
    for k in ("cost_of_equity", "wacc", "discount_rate"):
        add_object(p, getattr(a, k), f"valuation.Assumptions.{k}")
    if hasattr(a, "after_tax_cost_of_debt"):
        add_object(p, a.after_tax_cost_of_debt, "valuation.Assumptions.after_tax_cost_of_debt")
    p.add("pct", a.cost_of_debt * (1 - a.tax_rate), "cost of debt x (1 - tax)")
    p.add("pct", 1 - a.debt_weight, "equity weight = 1 - debt weight")
    if a.reinvestment_rate > 0:
        p.add("pct", a.revenue_growth / a.reinvestment_rate, "growth / reinvestment rate")
    if inputs.base is None:
        return p
    try:
        r = val.dcf(inputs.base, a)
    except ValueError:
        return p
    add_object(p, r, "valuation.dcf")
    p.add("pct", r.pv_terminal / r.enterprise_value, "terminal value share of enterprise value")
    if inputs.price:
        p.add("pct", r.per_share / inputs.price - 1, "DCF value / close - 1")
    dil = inputs.dilution(r.equity_value)
    if dil is not None:
        add_object(p, dil, "valuation.Dilution")
        p.add("pct", abs(dil.gap), "dilution gap")
    add_object(p, val.sensitivity(inputs.base, a), "valuation.sensitivity")
    rec = inputs.record or val.Record(None, NA, None, NA)
    add_object(p, val.reverse_dcf(inputs.base, a, inputs.price, rec), "valuation.reverse_dcf")
    return p


def check_dcf(card: Card, src: Sources, inputs: val.Inputs, ov: dict, panel, live: str,
              hows: list[str]) -> Pool:
    a = inputs.assumptions(ov)
    p = dcf_pool(src, inputs, a, ov)
    skip: set[int] = set()
    r = None
    if a is not None and inputs.base is not None:
        try:
            r = val.dcf(inputs.base, a)
        except ValueError:
            r = None
    for tbl in tables(panel):
        head, body = rows_of(tbl)
        heads = [text_of(h) for h in head]
        tid = getattr(tbl, "id", None)
        if heads and heads[0] == "USD m" and r is not None:
            attrs = {"Revenue": "revenue", "After-tax operating profit": "nopat",
                     "Capex beyond depreciation": "capital",
                     "Increase in working capital": "working_capital", "Free cash flow": "fcf",
                     "Present value": "pv"}
            for row in body:
                label = text_of(row[0])
                attr = attrs.get(label, "sbc")
                for i, y in enumerate(r.years):
                    # 'USD m' head: '41,899' is read as $41,899m
                    card.cell(text_of(row[i + 1]) + "m", getattr(y, attr),
                              f"valuation.dcf year {y.t} {attr}", f"dcf table: {label} year {y.t}",
                              "shares")
                    skip.add(id(row[i + 1]))
        elif tid == "dcf-grid" and r is not None:
            g = val.sensitivity(inputs.base, a)
            for j, gr in enumerate(g.growths):
                card.cell(heads[j + 1], gr, "valuation.sensitivity growth", "grid head", "pct")
            for i, row in enumerate(body):
                card.cell(text_of(row[0]), g.rates[i], "valuation.sensitivity rate", "grid rate", "pct")
                for j, v in enumerate(g.values[i]):
                    text = text_of(row[j + 1])
                    if v is None:
                        card.ledger.add(text == "rate <= growth", src.ticker, card.card, "grid",
                                        text, "usd", "valuation.sensitivity has no value")
                    else:
                        card.cell(text, v, f"valuation.sensitivity [{i}][{j}]", f"grid [{i}][{j}]", "usd")
                    skip.add(id(row[j + 1]))
                skip.add(id(row[0]))
            skip.update(id(h) for h in head)
        elif tid == "dcf-bridge" and r is not None:
            fy = inputs.fiscal_year
            last = src.years.get(fy, {})
            card.cell(text_of(body[0][1]), r.enterprise_value, "valuation.dcf enterprise value",
                      "bridge: EV", "usd_m")
            for ln, row in zip(inputs.bridge, body[1:-1]):
                parts = ("long_term_debt", "short_term_debt") if ln.key == "debt" else (ln.key,)
                got = [last.get(c) for c in parts]
                want = None if None in got else sum(got)
                # '-$45,492m' for a claim deducted, '+$10,270m' for cash added,
                # '(not deducted) $1,722m' for the leases listed only (bridge.py)
                text = text_of(row[1])
                if want is not None:
                    sign = ("-" if ln.sign < 0 else "+") if ln.counted else "(not deducted) "
                    card.ledger.add(text.startswith(sign), src.ticker, card.card,
                                    f"bridge: {ln.key} sign", text, "usd_m",
                                    f"bridge.py: {'deducted' if ln.sign < 0 else 'added'}"
                                    + ("" if ln.counted else ", listed only"))
                    text = text.removeprefix(sign)
                card.cell(text, want, f"raw 10-K {'+'.join(parts)} FY{fy}", f"bridge: {ln.key}", "usd_m")
                acc = text_of(row[3])
                if want is None:
                    card.cell(acc, None, "no accession: line not tagged", f"bridge: {ln.key} accession")
                else:
                    for tok in tokens(acc):
                        card.ledger.add(tok.value in src.accessions, src.ticker, card.card,
                                        f"bridge: {ln.key} accession", tok.text, "accession",
                                        "an accession of the company's 10-K facts")
                skip.update({id(row[1]), id(row[3])})
            card.cell(text_of(body[-1][1]), r.equity_value, "valuation.dcf equity value",
                      "bridge: equity", "usd_m")
            skip.update({id(body[0][1]), id(body[-1][1])})
        elif tid == "dcf-reverse-table" and r is not None:
            rec = inputs.record or val.Record(None, NA, None, NA)
            rv = val.reverse_dcf(inputs.base, a, inputs.price, rec)
            for key, im, own, row in (("revenue_growth", rv.growth, rec.growth, body[0]),
                                      ("operating_margin", rv.margin, rec.margin, body[1])):
                text = text_of(row[1])
                if im is None or im.solved:
                    card.cell(text, None if im is None else im.value, f"valuation.reverse_dcf {key}",
                              f"reverse: {key} implied", "pct")
                else:
                    card.ledger.add(text == "no solution in range", src.ticker, card.card,
                                    f"reverse: {key}", text, "pct", "valuation.reverse_dcf: no solution")
                card.cell(text_of(row[2]), getattr(a, key), f"slider {key}", f"reverse: {key} slider", "pct")
                card.cell(text_of(row[3]), inputs.defaults[key].value, f"default {key}",
                          f"reverse: {key} default", "pct")
                card.cell(text_of(row[4]), own, f"three-year record {key}", f"reverse: {key} own", "pct")
                skip.update(id(c) for c in row[1:])
    # 'not available' in the summary exactly where the source has no value
    for dt, dd in definitions(panel):
        if dt == "Diluted share count (latest 10-K)":
            card.ledger.add(dd.startswith(NA) == (inputs.diluted_shares is None), src.ticker,
                            card.card, "dcf: diluted share count", dd[:40], "not available",
                            "valuation.company_inputs.diluted_shares")
        elif dt.startswith("Close"):
            card.ledger.add(dd.startswith(NA) == (inputs.price is None), src.ticker, card.card,
                            "dcf: close", dd[:40], "not available", "raw Yahoo price file")
    for where, text in texts(panel, skip):
        card.prose(text, p, f"dcf{where}")
    card.prose(live, p, "dcf live region")
    for spec, how in zip(val.SPECS, hows):
        card.prose(how, p, f"slider default: {spec.key}")
    return p


def check_scenarios(card: Card, src: Sources, inputs: val.Inputs, ov: dict, box, fig, note: str,
                    pool: Pool) -> None:
    a = inputs.assumptions(ov)
    skip: set[int] = set()
    p = Pool().extend(pool)
    if a is not None and inputs.base is not None and a.discount_rate > a.terminal_growth:
        s = val.scenarios(inputs.history, inputs.base, a, inputs.price)
        add_object(p, s, "valuation.scenarios")
        for sc in s.rows:
            p.add("ordinal", sc.percentile * 100, "valuation.scenarios percentile")
        p.add("count", len(s.growth_years), "number of yearly growth rates")
        p.add("count", len(s.margin_years), "number of operating margins")
        _fy_pool(p, s.growth_years + s.margin_years)
        for tbl in tables(box):
            _, body = rows_of(tbl)
            for sc, row in zip(s.rows, body):
                card.cell(text_of(row[1]), sc.revenue_growth, f"{sc.name} growth", f"scenario {sc.name}", "pct")
                card.cell(text_of(row[2]), sc.operating_margin, f"{sc.name} margin", f"scenario {sc.name}", "pct")
                card.cell(text_of(row[3]), sc.per_share, f"{sc.name} value", f"scenario {sc.name}", "usd")
                if sc.gap is not None or inputs.price is not None:
                    card.cell(text_of(row[4]), sc.gap, f"{sc.name} gap", f"scenario {sc.name}", "pct")
                    skip.add(id(row[4]))
                skip.update(id(c) for c in row[1:4])
        tor = val.tornado(inputs.base, a)
        add_object(p, tor, "valuation.tornado")
        bars = [b for b in fig.data if type(b).__name__ == "Bar"]
        for trace, end in zip(bars, ("low", "high")):
            drawn = [b for b in tor.bars if getattr(b, f"{end}_value") is not None]
            for b, x, base, y in zip(drawn, trace.x, trace.base, trace.y):
                card.value(base + x, getattr(b, f"{end}_value"), 1e-9,
                           f"valuation.tornado {b.key} {end}", f"tornado {b.key} {end}", "usd")
                card.value(base, tor.base_value, 1e-9, "valuation.tornado base",
                           f"tornado {b.key} base", "usd")
                card.prose(y, p, f"tornado label {b.key}")
            card.ledger.add(len(drawn) == len(trace.x), src.ticker, card.card, f"tornado {end}",
                            str(len(trace.x)), "count", f"{len(drawn)} bars in valuation.tornado")
        for ann in fig.layout.annotations:
            card.prose(ann.text, p, "tornado annotation")
    for where, text in texts(box, skip):
        card.prose(text, p, f"scenarios{where}")
    card.prose(note, p, "tornado note")


def spearman(x: list[float], y: list[float]) -> float | None:
    """Spearman's rank correlation written again: average ranks for ties,
    then Pearson's correlation of the ranks; None for a constant series."""
    def ranks(v):
        order = sorted(range(len(v)), key=lambda k: v[k])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in order[i:j + 1]:
                r[k] = (i + j) / 2 + 1
            i = j + 1
        return r
    if len(set(x)) == 1 or len(set(y)) == 1:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    return sxy / (sxx * syy) ** 0.5


def expected_ranges(inputs: val.Inputs, a: val.Assumptions) -> dict[str, tuple[float, float, float]]:
    """Each input's (low, mode, high) by the rules HOW_IT_WORKS states,
    from the scenarios table, the tornado's steps and the grid's edges."""
    s = val.scenarios(inputs.history, inputs.base, a)
    out = {}
    for key in ("revenue_growth", "operating_margin"):
        x = getattr(a, key)
        if s.available:
            out[key] = (min(getattr(s.rows[0], key), x), x, max(getattr(s.rows[2], key), x))
        else:
            spec = val.SPECS_BY_KEY[key]
            out[key] = (max(spec.low, x - 0.02), x, min(spec.high, x + 0.02))
    x, spec = a.reinvestment_rate, val.SPECS_BY_KEY["reinvestment_rate"]
    out["reinvestment_rate"] = (max(spec.low, x - 0.05), x, min(spec.high, x + 0.05))
    out["wacc"] = (a.wacc - 0.01, a.wacc, a.wacc + 0.01)
    out["terminal_growth"] = (a.terminal_growth - 0.01, a.terminal_growth, a.terminal_growth + 0.01)
    return out


def check_simulation(card: Card, src: Sources, inputs: val.Inputs, ov: dict, box, hist, contrib,
                     note: str, pool: Pool) -> None:
    """The Monte Carlo panel: the runs are drawn once more with the stated
    seed, and every printed statistic is recomputed here in plain Python from
    the runs (PERCENTILE.INC, mean, sample standard deviation, the count
    above the close, Spearman written again); the ranges to the scenarios,
    the tornado's steps and the grid's edges; each bar and the cumulative
    curve to the runs counted in each bin."""
    a = inputs.assumptions(ov)
    p = Pool().extend(pool)
    if inputs.base is None or a is None or a.discount_rate <= a.terminal_growth:
        for where, text in texts(box, set()):
            card.prose(text, p, f"simulation{where}")
        return
    sim = val.simulate(inputs.base, a, inputs.history, inputs.price)
    values = [float(v) for v in sim.values]
    n = len(values)
    base = val.dcf(inputs.base, a).per_share
    pcts = {q: percentile_inc(values, q) for q in val.SIM_PERCENTILES}
    mean, sd = statistics.fmean(values), statistics.stdev(values)
    price = inputs.price
    above = None if price is None else sum(v > price for v in values) / n
    draws = {k: [float(x) for x in sim.draws[k]] for k in val.SIM_KEYS}
    achieved = spearman(draws["revenue_growth"], draws["operating_margin"])
    corr = {k: spearman(draws[k], values) for k in val.SIM_KEYS}
    rows = {
        "Runs": [("count", n, "runs"), ("count", val.SIM_SEED, "seed")],
        "Base case": [("usd", base, "valuation.dcf at the sliders"),
                      ("ordinal", 100 * sum(v <= base for v in values) / n, "share of runs at or below the base")],
        "10th percentile": [("usd", pcts[0.10], "PERCENTILE.INC of the runs, 0.10"), ("ordinal", 10, "")],
        "50th percentile": [("usd", pcts[0.50], "PERCENTILE.INC of the runs, 0.50"), ("ordinal", 50, "")],
        "90th percentile": [("usd", pcts[0.90], "PERCENTILE.INC of the runs, 0.90"), ("ordinal", 90, "")],
        "Mean": [("usd", mean, "mean of the runs"), ("usd", sd, "sample standard deviation"),
                 ("usd", sd / n ** 0.5, "standard deviation / sqrt(runs)")],
        "Share of runs above": [("pct", above, "runs above the close / runs"),
                                ("usd", price, "the close"), ("date", inputs.price_date, "close date")],
        "Redrawn": [("count", sim.redraws, "runs drawn again")],
        "Rank correlation": [("number", val.SIM_RANK_CORRELATION, "the stated setting"),
                             ("number", achieved, "Spearman of the growth and margin draws")],
    }
    for term, text in definitions(box):
        key = next((k for k in rows if term.startswith(k)), None)
        if key is None:
            card.ledger.add(False, src.ticker, card.card, f"simulation {term}", term, "?",
                            "a line the trace does not know")
            continue
        rp = Pool()
        for kind, v, label in rows[key]:
            rp.add(kind, v, label)
            if kind == "usd" and price is not None and key.startswith("Share"):
                rp.add("pct", above, "runs above the close / runs")
        card.prose(term, rp, f"simulation term {key}")
        card.prose(text, rp, f"simulation {key}")
    skip: set[int] = set()
    want = expected_ranges(inputs, a)
    for tbl in tables(box):
        _, body = rows_of(tbl)
        for key, row in zip(val.SIM_KEYS, body):
            for cell, x, end in zip(row[1:4], want[key], ("low", "mode", "high")):
                card.cell(text_of(cell), x, f"{key} {end} by the stated rule", f"range {key} {end}", "pct")
                skip.add(id(cell))
        card.ledger.add(len(body) == len(val.SIM_KEYS), src.ticker, card.card, "range rows",
                        str(len(body)), "count", "five ranges")
    sp = Pool().extend(p)
    sc = val.scenarios(inputs.history, inputs.base, a)
    sp.add("count", len(sc.growth_years), "yearly growth rates")
    sp.add("count", len(sc.margin_years), "operating margins")
    _fy_pool(sp, sc.growth_years + sc.margin_years)
    for o in (25, 75):
        sp.add("ordinal", o, "the bear and bull percentiles")
    for step in (5, 2, 1, -1):
        sp.add("number", step, "a stated step in points")
    sp.add("count", val.SCENARIO_MIN_YEARS, "years the scenarios need")
    for where, text in texts(box, skip | {id(x) for x in walk(box) if type(x).__name__ == "Dl"}):
        card.prose(text, sp, f"simulation{where}")
    # The distribution: bins between the 1st and 99th percentile of the runs.
    lo, hi = percentile_inc(values, val.SIM_TRIM), percentile_inc(values, 1 - val.SIM_TRIM)
    k = val.SIM_BINS
    edges = [lo + (hi - lo) * i / k for i in range(k + 1)]
    srt = sorted(values)
    import bisect
    inside = [v for v in values if lo <= v <= hi]
    counts = [0] * k
    for v in inside:
        counts[min(int((v - lo) / (hi - lo) * k), k - 1)] += 1
    bars = [t for t in hist.data if type(t).__name__ == "Bar"]
    lines = [t for t in hist.data if type(t).__name__ == "Scatter"]
    ep = Pool()
    for e in edges:
        ep.add("usd", e, "a bin edge")
    if bars:
        b = bars[0]
        card.ledger.add(len(b.y) == k, src.ticker, card.card, "distribution bins", str(len(b.y)),
                        "count", f"{k} bins")
        for i, (x, y) in enumerate(zip(b.x, b.y)):
            # A run on an edge may fall either side by floating point: allow one run.
            card.value(y, 100 * counts[i] / n, 100 / n + 1e-9, f"runs in bin {i} / runs", f"bin {i}", "pct")
            card.value(x, (edges[i] + edges[i + 1]) / 2, 0.005, f"centre of bin {i}", f"bin {i} centre", "usd")
            card.prose(b.customdata[i][0], ep, f"bin {i} range")
    if lines:
        c = lines[0]
        for i, y in enumerate(c.y):
            want_c = 100 * bisect.bisect_right(srt, edges[i + 1]) / n
            card.value(y, want_c, 100 / n + 1e-9, f"runs at or below the top of bin {i}",
                       f"cumulative {i}", "pct")
    marks = {"Close": price, "Base case": base, "P10": pcts[0.10], "P50": pcts[0.50], "P90": pcts[0.90]}
    shapes = [s for s in hist.layout.shapes]
    anns = [x for x in hist.layout.annotations]
    for ann in anns:
        want_x = marks.get(ann.text)
        card.value(ann.x, want_x, 1e-9, f"{ann.text} marker", f"marker {ann.text}", "usd")
        hits = sum(abs(float(s.x0) - want_x) < 1e-9 for s in shapes) if want_x is not None else 0
        card.ledger.add(hits == 2, src.ticker, card.card, f"marker {ann.text} lines", str(hits), "count",
                        "a line through both panels")
    card.ledger.add(len(anns) == (5 if price is not None else 4), src.ticker, card.card,
                    "markers", str(len(anns)), "count", "close, base case and three percentiles")
    # The contribution chart.
    cp = Pool()
    for key, (l, _, h) in want.items():
        cp.add("pct", l, f"{key} low")
        cp.add("pct", h, f"{key} high")
    cb = [t for t in contrib.data if type(t).__name__ == "Bar"]
    labels = {val.SIM_LABELS[k]: k for k in val.SIM_KEYS}
    if cb:
        b = cb[0]
        drawn = [k for k in val.SIM_KEYS if corr[k] is not None]
        card.ledger.add(len(b.x) == len(drawn), src.ticker, card.card, "contribution bars",
                        str(len(b.x)), "count", f"{len(drawn)} inputs with a range")
        for y, x, text, cd in zip(b.y, b.x, b.text, b.customdata):
            key = labels.get(y)
            card.value(x, corr.get(key), 1e-9, f"Spearman of {key} with the value", f"contribution {y}", "number")
            rp = Pool()
            rp.add("number", corr.get(key), f"Spearman of {key} with the value")
            card.prose(text, rp, f"contribution label {y}")
            card.prose(cd[0], cp, f"contribution range {y}")
    for ann in contrib.layout.annotations:
        card.prose(ann.text, Pool(), "contribution annotation")
    np_ = Pool().extend(ep)
    for kind, v, label in (("usd", pcts[0.10], "P10"), ("usd", pcts[0.90], "P90"),
                           ("pct", above, "share above the close"),
                           ("count", n - len(inside), "runs beyond the chart"),
                           ("ordinal", 1, "the 1st percentile"), ("ordinal", 99, "the 99th percentile")):
        np_.add(kind, v, label)
    top = max((k for k in val.SIM_KEYS if corr[k] is not None), key=lambda k: abs(corr[k]), default=None)
    if top is not None:
        np_.add("number", corr[top], f"Spearman of {top}, the largest")
    card.prose(note, np_, "simulation note")


def check_warranted(card: Card, src: Sources, detail, pool: Pool) -> list[float]:
    """The warranted multiples table under the football field: the fit, the
    company's figures, the multiples, the residual and the value per share by
    position against mart.warranted_multiples and mart.warranted_fits read
    here, or the reason exactly where the mart leaves the company out. Adds
    the figures to `pool` for the row's hover and returns the values per share
    the chart's row must span."""
    rows = {r[0]: r[1:] for r in src.con.execute(
        "SELECT w.multiple, w.input_1, w.input_2, w.actual_multiple, w.fitted_multiple, w.residual, "
        "w.value_per_share, w.excluded_reason, w.fence_high, f.n, f.r_squared, f.residual_se, "
        "f.intercept, f.slope_1, f.slope_2 FROM mart.warranted_multiples w "
        "LEFT JOIN mart.warranted_fits f ON f.basis = w.basis AND f.multiple = w.multiple "
        "AND f.engine = 'numpy' WHERE w.ticker = ? AND w.basis = 'fy'", [src.ticker]).fetchall()}
    pool.add("number", 6000, "SIC code, the first of the finance filers")
    pool.add("number", 6799, "SIC code, the last of the finance filers")
    pool.add("pct", 0.10, "the example of a ratio as a fraction")
    pool.add("number", 0.10, "the example of a ratio as a fraction")
    table = next((c for c in walk(detail) if getattr(c, "id", None) == "warranted-table"), None)
    if table is None:            # a company without peers has no football field
        return []
    _, body = rows_of(table)
    card.ledger.add(len(body) == len(rows) == 2, src.ticker, card.card, "warranted rows",
                    str(len(body)), "count", "EV/EBIT and P/E in mart.warranted_multiples")
    values = []
    for cells, key in zip(body, ("ev_ebit", "pe")):
        x1, x2, actual, fitted, residual, value, reason, fence, n, r2, se, a, b1, b2 = rows[key]
        where = f"warranted {key}"
        for kind, v, name in (("number", n, "n"), ("number", r2, "r_squared"), ("x", se, "residual_se"),
                              ("number", a, "intercept"), ("number", None if b1 is None else abs(b1), "slope_1"),
                              ("number", None if b2 is None else abs(b2), "slope_2")):
            pool.add(kind, v, f"mart.warranted_fits.{name} ({key})")
        for kind, v, name in (("x", actual, "actual_multiple"), ("x", fitted, "fitted_multiple"),
                              ("x", fence, "fence_high"), ("usd", value, "value_per_share")):
            pool.add(kind, v, f"mart.warranted_multiples.{name} ({key})")
        fit = tokens(text_of(cells[1]))
        for t, v, name in zip(fit, (a, abs(b1), abs(b2), n, r2, se),
                              ("intercept", "slope_1", "slope_2", "n", "r_squared", "residual_se")):
            card.ledger.add(close_to(t.value, v, t.tol), src.ticker, card.card, f"{where} {name}",
                            t.text, t.kind, f"mart.warranted_fits.{name} is {v!r}")
        signs = [b < 0 for b in (b1, b2)]
        card.ledger.add(len(fit) == 6 and [s == "-" for s in re.findall(r" ([+-]) [0-9.]+ x ",
                                                                      text_of(cells[1]))] == signs,
                        src.ticker, card.card, f"{where} signs", text_of(cells[1]), "sign",
                        "the signs of the two slopes in mart.warranted_fits")
        if reason is not None:
            text = text_of(cells[2])
            card.ledger.add(text.startswith(f"{NA}: {reason}"), src.ticker, card.card, f"{where} reason",
                            text, "not available", f"mart.warranted_multiples gives {reason!r}")
            continue
        for t, v in zip(tokens(text_of(cells[2])), (x1, x2)):
            card.ledger.add(close_to(t.value, v, t.tol), src.ticker, card.card, f"{where} figures",
                            t.text, t.kind, f"mart.warranted_multiples input is {v!r}")
        for cell, v, name in zip(cells[3:], (fitted, actual, residual, value),
                                 ("fitted_multiple", "actual_multiple", "residual", "value_per_share")):
            card.cell(text_of(cell), v, f"mart.warranted_multiples.{name}", f"{where} {name}")
        pool.add("x", residual, f"mart.warranted_multiples.residual ({key})")
        pool.add("pct", x1, f"mart.warranted_multiples.input_1 ({key})")
        pool.add("pct", x2, f"mart.warranted_multiples.input_2 ({key})")
        if value is not None:
            values.append(value)
    return values


def check_football(card: Card, src: Sources, inputs: val.Inputs, ov: dict, peers: list[str],
                   fig, detail, pool: Pool) -> None:
    con = src.con
    p = Pool().extend(pool)
    v = mu.value(con, inputs.ticker, peers)
    add_object(p, v, "multiples.value")
    for b in v.bars:
        for pt in (b.low, b.median, b.high):
            if pt is not None:
                p.add("x", pt.multiple, f"multiples.value {b.method.key} multiple")
        if b.company_figure is not None:
            p.add("usd", b.company_figure, f"multiples.value {b.method.key} company figure")
        if b.method.enterprise and b.plotted:
            claims = v.company.claims(b.method)
            p.add("usd", -claims, f"multiples bridge: less net claims ({b.method.key})")
    for f in v.peers:
        got = raw_close_on_or_before(src.extract_dir, f.ticker, v.as_of)
        if got is not None:
            p.add("usd", got[0], f"raw Yahoo price file of {f.ticker}, close on or before {v.as_of}")
        for a in src.con.execute("SELECT DISTINCT accession FROM staging.fundamentals WHERE ticker=?",
                                 [f.ticker]).fetchall():
            p.add("accession", a[0], f"an accession of {f.ticker}")
    p.add("date", v.as_of, "multiples.value as of")
    warranted = check_warranted(card, src, detail, p)
    a = inputs.assumptions(ov)
    want: dict[str, tuple] = {}
    if inputs.base is not None and a is not None and a.discount_rate > a.terminal_growth:
        g = val.sensitivity(inputs.base, a)
        cells = [x for row in g.values for x in row if x is not None]
        want["DCF (sensitivity grid)"] = (min(cells), max(cells), "valuation.sensitivity min and max")
        p.add("count", len(cells), "cells of the sensitivity grid")
    for b in v.bars:
        if b.plotted:
            want[b.method.label] = (b.low.per_share, b.high.per_share, f"multiples.value {b.method.key}")
    if warranted:
        want[mu.WARRANTED_LABEL] = (min(warranted), max(warranted),
                                    "mart.warranted_multiples.value_per_share, fiscal year")
    rng = raw_range(src.extract_dir, inputs.ticker)
    if rng is not None:
        want["52-week traded range"] = (rng[0], rng[1], "raw Yahoo price file, 52-week low and high")
        p.add("date", rng[2], "first day of the 52 weeks")
        p.add("date", rng[3], "last day of the 52 weeks")
        add_object(p, rng[:2], "raw 52-week range")
    if fig is not None and fig.data:
        seen = set()
        for trace in fig.data:
            if type(trace).__name__ == "Bar":
                for y, x, base in zip(trace.y, trace.x, trace.base):
                    w = want.get(y)
                    card.value(base, w and w[0], 1e-6, w[2] if w else "no source", f"football {y} low", "usd")
                    card.value(base + x, w and w[1], 1e-6, w[2] if w else "no source", f"football {y} high", "usd")
                    seen.add(y)
            elif trace.name and trace.name.endswith((", one peer", ", one multiple")):
                for y, x in zip(trace.y, trace.x):
                    w = want.get(y)
                    card.value(x, w and w[0], 1e-6, w[2] if w else "no source", f"football {y} point", "usd")
                    seen.add(y)
            elif trace.name and trace.name.startswith("Median"):
                for y, x in zip(trace.y, trace.x):
                    mid = (val.dcf(inputs.base, a).per_share if y == "DCF (sensitivity grid)"
                           else next(b.median.per_share for b in v.bars if b.method.label == y))
                    card.value(x, mid, 1e-6, "base DCF or peer median", f"football {y} median", "usd")
        for y, w in want.items():
            if y not in seen:
                card.ledger.add(False, src.ticker, card.card, f"football {y}", "", "usd",
                                f"{w[2]} has a value the chart does not draw")
        for ann in fig.layout.annotations:
            card.prose(ann.text or "", p, "football annotation")
            card.prose(getattr(ann, "hovertext", None) or "", p, "football annotation hover")
        for trace in fig.data:
            for row in (trace.customdata or ()):
                card.prose(str(row[2]) if len(row) > 2 else "", p, "football hover")
    for where, text in texts(detail, set()):
        card.prose(text, p, f"football{where}")


def check_terminal(card: Card, src: Sources, inputs: val.Inputs, ov: dict, peers: list[str],
                   box, fig, pool: Pool) -> None:
    """The terminal value cross-check: the comparison table by position to
    valuation.terminal_check, every grid cell and its label to
    valuation.exit_sensitivity, every other number to those results, the
    peers' exit multiple (multiples.exit_multiple) or the filings."""
    a = inputs.assumptions(ov)
    p = Pool().extend(pool)
    if inputs.base is not None and a is not None and a.discount_rate > a.terminal_growth:
        em = mu.exit_multiple(mu.value(src.con, inputs.ticker, peers).peers) if peers else None
        c = val.terminal_check(inputs.base, a, inputs.da_share, em.value if em else None,
                               em.reason if em else "")
        add_object(p, c, "valuation.terminal_check")
        add_object(p, em, "multiples.exit_multiple")
        add_object(p, [1 + min(val.EXIT_STEPS), 1 + max(val.EXIT_STEPS)], "valuation.EXIT_STEPS")
        if c.gap is not None:
            add_object(p, abs(c.gap), "valuation.terminal_check gap")
        add_object(p, [c.gordon.terminal_share, c.exit and c.exit.terminal_share],
                   "terminal shares of enterprise value")
        if c.exit is not None and c.ebit5 > 0:
            p.add("x", c.exit.terminal_value / c.ebit5, "exit terminal value / year-5 EBIT")
        e = c.exit
        want = [("terminal value", c.gordon.terminal_value, e and e.terminal_value),
                ("terminal growth", c.gordon.terminal_growth, e and e.growth),
                ("EV/EBITDA", c.implied_ev_ebitda, e and e.multiple),
                ("EV/EBIT", c.implied_ev_ebit,
                 e.terminal_value / c.ebit5 if e is not None and c.ebit5 > 0 else None),
                ("terminal value today", c.gordon.pv_terminal, e and e.pv_terminal),
                ("terminal share", c.gordon.terminal_share, e and e.terminal_share),
                ("enterprise value", c.gordon.enterprise_value, e and e.enterprise_value),
                ("value per share", c.gordon.per_share, e and e.per_share)]
        table = next((t for t in tables(box) if getattr(t, "id", None) == "dcf-exit-table"), None)
        if table is not None:
            _, body = rows_of(table)
            for (label, left, right), row in zip(want, body):
                for col, source in ((1, left), (2, right)):
                    text = text_of(row[col])
                    if source is None:
                        card.ledger.add(text.startswith((val.NOT_MEANINGFUL, NA)), src.ticker,
                                        card.card, f"terminal table: {label}", text[:40],
                                        "not meaningful", "valuation.terminal_check has no value")
                    else:
                        card.cell(text.split(" (")[0], source, f"valuation.terminal_check {label}",
                                  f"terminal table: {label}")
        heat = [tr for tr in (fig.data if fig is not None else ()) if type(tr).__name__ == "Heatmap"]
        if c.grid is not None:
            if not heat:
                card.ledger.add(False, src.ticker, card.card, "terminal grid", "", "trace",
                                "valuation.exit_sensitivity has values the page does not draw")
            else:
                anns = list(fig.layout.annotations)
                k = 0
                for i, row in enumerate(c.grid.values):
                    for j, x in enumerate(row):
                        card.value(heat[0].z[i][j], x, 1e-9, f"valuation.exit_sensitivity [{i}][{j}]",
                                   f"terminal grid [{i}][{j}]", "usd")
                        card.cell(anns[k].text, x, f"valuation.exit_sensitivity [{i}][{j}]",
                                  f"terminal grid label [{i}][{j}]", "usd")
                        k += 1
                for lab in list(heat[0].x) + list(heat[0].y):
                    card.prose(str(lab), p, "terminal grid axis")
        elif heat:
            card.ledger.add(False, src.ticker, card.card, "terminal grid", "", "trace",
                            "a grid is drawn where valuation.terminal_check has none")
    skip = set()
    for where, text in texts(box, skip):
        card.prose(text, p, f"terminal{where}")


def check_beta(card: Card, src: Sources, inputs: val.Inputs, ov: dict, adjusted: bool, box, fig,
               style: dict, pool: Pool) -> None:
    """The beta panel: the statistics table by position to
    valuation.estimate_beta, the table at each end of the interval by
    position to valuation.beta_range, every point of the scatter to the
    month's two returns, the fitted line and band to the regression at each
    drawn market return; with no regression, no chart and the reason."""
    from .views import beta as bv
    fit = inputs.beta_fit
    p = Pool().extend(pool)
    add_object(p, [val.BETA_MONTHS, val.DEFAULT_BETA, val.BETA_CONFIDENCE, val.BLUME_WEIGHT,
                   val.BLUME_PRIOR], "valuation constants")
    skip: set[int] = set()
    if fit is None or fit.value is None:
        if fit is not None:
            add_object(p, fit, "valuation.estimate_beta")
        card.ledger.add(style == {"display": "none"} and not (fig is not None and fig.data),
                        src.ticker, card.card, "beta chart", str(style), "trace",
                        "no regression, so no chart is drawn")
    else:
        add_object(p, fit, "valuation.estimate_beta")
        p.add("count", fit.n - 2, "degrees of freedom n - 2")
        p.add("number", fit.sxx, "sum of squared deviations of SPY's returns")
        table = next((t for t in tables(box) if getattr(t, "id", None) == "dcf-beta-stats"), None)
        _, body = rows_of(table)
        want = [(fit.value, "slope"), (fit.std_error, "standard error"), (None, "interval"),
                (fit.intercept, "intercept"), (fit.r_squared, "R-squared"), (fit.n, "months")]
        for (source, label), row in zip(want, body):
            text = text_of(row[1])
            if label == "interval":
                lo, hi = text.split(" to ")
                card.cell(lo, fit.low, "valuation.estimate_beta low", "beta stats: low end", "number")
                card.cell(hi, fit.high, "valuation.estimate_beta high", "beta stats: high end", "number")
            else:
                card.cell(text, source, f"valuation.estimate_beta {label}", f"beta stats: {label}")
            skip.add(id(row[1]))
        card.ledger.add(len(body) == len(want), src.ticker, card.card, "beta stats rows",
                        str(len(body)), "count", f"{len(want)} statistics")
        a = inputs.assumptions(ov)
        if inputs.base is not None and a is not None:
            ends = val.beta_range(inputs.base, a, fit, adjusted)
            add_object(p, ends, "valuation.beta_range")
            add_object(p, a.beta, "beta slider")
            lo, mid, hi = ends
            if None not in (lo.per_share, mid.per_share, hi.per_share):
                spread = lo.per_share - hi.per_share
                p.add("usd", spread, "value at the low end - value at the high end")
                p.add("pct", spread / mid.per_share, "spread / value at the regression beta")
            table = next((t for t in tables(box) if getattr(t, "id", None) == "dcf-beta-range"), None)
            _, body = rows_of(table)
            for e, row in zip(ends, body):
                for col, (source, kind) in enumerate(((e.beta, "number"), (e.cost_of_equity, "pct"),
                                                      (e.wacc, "pct"), (e.per_share, "usd")), 1):
                    text = text_of(row[col])
                    if source is None:
                        card.ledger.add(text.startswith("not computed"), src.ticker, card.card,
                                        f"beta range: {e.label}", text[:40], "not available",
                                        "valuation.beta_range has no value")
                    else:
                        card.cell(text, source, f"valuation.beta_range {e.label} [{col}]",
                                  f"beta range: {e.label}", kind)
                    skip.add(id(row[col]))
            card.ledger.add(len(body) == 3, src.ticker, card.card, "beta range rows",
                            str(len(body)), "count", "3 rows of valuation.beta_range")
        traces = {t.name: t for t in fig.data}
        pts = traces.get("Monthly returns")
        card.ledger.add(pts is not None and len(pts.x) == fit.n and style == {}, src.ticker,
                        card.card, "beta points", str(len(pts.x) if pts else 0), "count",
                        f"{fit.n} months of valuation.estimate_beta")
        if pts is not None:
            for k, (x, y, cd) in enumerate(zip(pts.x, pts.y, pts.customdata)):
                card.value(x, fit.market_returns[k] * 100, 1e-9, f"SPY return {fit.months[k]}",
                           f"beta point {k} x")
                card.value(y, fit.stock_returns[k] * 100, 1e-9, f"stock return {fit.months[k]}",
                           f"beta point {k} y")
                card.ledger.add(cd[0] == fit.months[k], src.ticker, card.card, f"beta point {k} month",
                                str(cd[0]), "date", f"month {fit.months[k]}")
        xs = bv.band_xs(fit)
        for name, f in (("Fitted line", fit.fitted), ("95% band, lower edge", lambda x: fit.band(x)[0]),
                        ("95% band, upper edge", lambda x: fit.band(x)[1])):
            tr = traces.get(name)
            card.ledger.add(tr is not None and len(tr.x) == len(xs), src.ticker, card.card,
                            f"beta {name}", name, "count", f"{len(xs)} points of the regression")
            if tr is None:
                continue
            for k, (gx, gy) in enumerate(zip(tr.x, tr.y)):
                card.value(gx, xs[k] * 100, 1e-9, "valuation.estimate_beta range of SPY returns",
                           f"beta {name} x[{k}]")
                card.value(gy, f(xs[k]) * 100, 1e-9, f"valuation.Beta {name}", f"beta {name} y[{k}]")
        for t in fig.data:
            card.prose(t.name, p, "beta trace name")
    for where, text in texts(box, skip):
        card.prose(text, p, f"beta{where}")


def check_surface(card: Card, src: Sources, inputs: val.Inputs, ov: dict, view: str, fig,
                  note: str, pool: Pool) -> None:
    a = inputs.assumptions(ov)
    p = Pool().extend(pool)
    if inputs.base is not None and a is not None and a.discount_rate > a.terminal_growth:
        s = sf.build(view, inputs.base, a, inputs.price)
        add_object(p, s, "surface.build")
        cells = s.cells()
        add_object(p, [min(cells), max(cells)], "surface.build min and max")
        p.add("count", len(cells), "points of the surface")
        if s.price is not None:
            p.add("count", sum(x >= s.price for x in cells), "points worth at least the price")
            p.add("pct", s.share_above_price, "surface.share_above_price")
        surf = [tr for tr in fig.data if type(tr).__name__ == "Surface"]
        if surf:
            z = surf[0].z
            for i, row in enumerate(s.values):
                for j, x in enumerate(row):
                    got = z[i][j] if i < len(z) and j < len(z[i]) else "missing"
                    if got == "missing":
                        card.ledger.add(False, src.ticker, card.card, f"surface {view} [{i}][{j}]",
                                        "", "trace", "surface.build has a value the chart lacks")
                    else:
                        card.value(got, x, 1e-9, f"surface.build [{i}][{j}]",
                                   f"surface {view} [{i}][{j}]", "usd")
    card.prose(note, p, f"surface note {view}")


def below_operating_income(years: dict[int, dict[str, float]], in_revenue: bool,
                           bill: float | None) -> tuple[dict[str, float], Pool]:
    """The projection's interest rate on cash, other income share and buyback
    share worked out from the raw 10-K values (written again from the rules in
    projection.py, sharing none of its code), and the figures their sentences
    print. `bill` is the Treasury bill yield used where no year gives a rate."""
    p, fy = Pool(), max(years)
    last3 = [y for y in (fy - 2, fy - 1, fy) if y in years]
    rates, other, spent = [], [], []
    for y in last3:
        v, o = years[y], years.get(y - 1, {})
        income = v.get("interest_income")
        st, st0 = v.get("short_term_investments"), o.get("short_term_investments")
        one_end = (st is None and bool(st0)) or (st0 is None and bool(st))
        if income is not None and v.get("cash") is not None and o.get("cash") is not None and not one_end:
            average = (v["cash"] + (st or 0) + o["cash"] + (st0 or 0)) / 2
            rates.append(income / average)
            p.add("usd", average, f"raw 10-K average cash and short-term investments FY{y}")
            p.add("pct", income / average, f"raw 10-K interest income / that average FY{y}")
        need = [v.get(k) for k in ("pretax_income", "operating_income", "interest_expense")]
        part = (v.get("income_tax") or 0) > 0 and (v.get("net_income") or 0) > (need[0] or 0)
        if None not in need and (in_revenue or income is not None) and v.get("revenue") and not part:
            other.append((need[0] - need[1] + abs(need[2]) - (0 if in_revenue else income), v["revenue"]))
        ni = v.get("net_income")
        if ni is None and need[0] is not None and v.get("income_tax") is not None:
            ni = need[0] - v["income_tax"]
        if v.get("buybacks") is not None and ni is not None:
            spent.append((v["buybacks"], ni))
    want = {"interest_rate": 0.0 if in_revenue else (percentile_inc(rates, 0.5) if rates else bill or 0.0)}
    for key, pairs in (("other_income_rate", other), ("buyback_ratio", spent)):
        a, b = sum(x for x, _ in pairs), sum(x for _, x in pairs)
        usable = bool(pairs) and b > 0 and (key == "other_income_rate" or a >= 0)
        want[key] = a / b if usable else 0.0
        p.add("usd", a, f"raw 10-K numerator of the {key} rule")
        p.add("usd", b, f"raw 10-K denominator of the {key} rule")
        p.add("pct", want[key], f"raw 10-K {key}")
    p.add("count", len(rates), "years with a filed interest rate on cash")
    p.add("pct", 0, "a rule with nothing to read: 0%")
    return want, p


def check_projection(card: Card, src: Sources, inputs: val.Inputs, ov: dict, body, fig,
                     pool: Pool) -> None:
    from .views import projection as pv
    if inputs.is_financial:
        return
    con = src.con
    a = inputs.assumptions(ov)
    proj = pj.for_inputs(inputs, pj.company_rows(con, src.ticker), ov)
    p = Pool().extend(pool)
    add_object(p, proj, "projection.project")
    p.add("usd", proj.max_balance_gap, "projection.project largest balance gap")
    for c in proj.columns:
        p.add("fy", c.fiscal_year, "projection column")
    p.add("usd", 1, "the balance check's limit, $1 (projection.py)")
    skip: set[int] = set()
    if proj.available:
        bill = con.execute("SELECT yield_pct / 100, date FROM raw.treasury_yields WHERE tenor = '3 Mo' "
                           "ORDER BY date DESC LIMIT 1").fetchone()
        if bill:
            p.add("pct", bill[0], "raw.treasury_yields, 3-month par yield")
            p.add("date", bill[1], "raw.treasury_yields, date of the 3-month yield")
        want, rule_pool = below_operating_income(src.years, src.ticker in pj.INCOME_IN_REVENUE,
                                                 bill[0] if bill else None)
        p.extend(rule_pool)
        for key, v in want.items():
            if key == "other_income_rate" and not proj.terms.other_income:
                v = 0.0
            card.value(proj.driver(key).value, v, 1e-12, f"raw 10-K {key}", f"projection rule {key}", "pct")
        r, half = val.dcf(inputs.base, a), 0.5 if a.mid_year else 0.0
        for c in proj.columns:
            left = sum(y.fcf / (1 + r.discount_rate) ** (y.t - c.t - half) for y in r.years if y.t > c.t)
            left += r.terminal_value / (1 + r.discount_rate) ** (val.YEARS - c.t - half)
            card.value(c.enterprise_value, left, 1.0, f"present value at the end of year {c.t} of the "
                       "DCF's later cash flows", f"projection enterprise value year {c.t}", "usd")
        for tbl in tables(body):
            if getattr(tbl, "id", None) != "projection-table":
                continue
            head, rows = rows_of(tbl)
            for i, c in enumerate(proj.columns):
                card.prose(text_of(head[i + 1]), p, "projection head")
            rows_by = {label: (attr, how) for label, attr, how in pv.ROWS if attr}
            for row in rows:
                label = text_of(row[0])
                if label not in rows_by:
                    continue
                attr, how = rows_by[label]
                kind = {"m": "shares", "m2": "shares", "n": "shares", "d": "usd", "pct": "pct",
                        "x": "x"}[how]
                for c, cell in zip(proj.columns, row[1:]):
                    text = text_of(cell)
                    if how in ("m", "m2", "n") and text != NA:
                        text = text + "m"
                    card.cell(text, getattr(c, attr), f"projection.project FY{c.fiscal_year} {attr}",
                              f"projection: {label} FY{c.fiscal_year}", kind)
                    skip.add(id(cell))
            skip.update(id(h) for h in head)
        series = {name: attr for name, attr, _ in pv.SERIES}
        for trace in fig.data:
            attr = series.get(trace.name)
            if attr is None:
                continue
            for x, y in zip(trace.x, trace.y):
                col = next((c for c in proj.columns if c.label == x), None)
                want = None if col is None else getattr(col, attr)
                card.value(None if y is None else y * 1e6, want, 0.5,
                           f"projection.project {x} {attr}", f"projection chart {trace.name} {x}", "usd")
    for where, text in texts(body, skip):
        card.prose(text, p, f"projection{where}")


def check_history(card: Card, src: Sources, multiple: str, fig, summary: str) -> None:
    """Every point against its mart.multiples_history row; the summary
    sentence against a median, quartiles and percent rank computed here."""
    con, t = src.con, src.ticker
    cols = ("month_end", "basis", "period_end", "figures_known_from", "shares_as_of",
            "split_factor", multiple, f"{multiple}_reason")
    rows = [dict(zip(cols, r)) for r in con.execute(
        f"SELECT {', '.join(cols)} FROM mart.multiples_history WHERE ticker = ? ORDER BY month_end",
        [t]).fetchall()]
    p = Pool()
    if rows:
        vals = [r[multiple] for r in rows if r[multiple] is not None]
        dated = [r["month_end"] for r in rows if r[multiple] is not None]
        p.add("count", len(vals), "month ends with a value in mart.multiples_history")
        p.add("count", len(rows), "month ends in mart.multiples_history")
        p.add("count", mh.MIN_POINTS, "multiples_history.MIN_POINTS")
        last = rows[-1]
        p.add("x", last[multiple], "mart.multiples_history latest value")
        p.add("date", last["month_end"].isoformat(), "mart.multiples_history latest month end")
        if last["period_end"]:
            p.add("date", last["period_end"].isoformat(), "mart.multiples_history.period_end")
        if dated:
            for d in (dated[0], dated[-1]):
                p.add("date", d.strftime("%Y-%m"), "first or last month end with a value")
        if len(vals) >= mh.MIN_POINTS:
            for q in (0.25, 0.5, 0.75):
                p.add("x", percentile_inc(vals, q), f"PERCENTILE.INC {q} of the month ends, recomputed")
            if last[multiple] is not None:
                rank = sum(x < last[multiple] for x in vals) / (len(vals) - 1)
                p.add("ordinal", round(rank * 100), "PERCENT_RANK of the latest value, recomputed")
            q1, q3 = percentile_inc(vals, 0.25), percentile_inc(vals, 0.75)
            top = max(q3 + 3 * (q3 - q1), last[multiple] or 0.0)
            above = [r for r in rows if r[multiple] is not None and r[multiple] > top]
            if above:
                p.add("count", len(above), "month ends above the axis, recomputed")
                p.add("x", max(r[multiple] for r in above), "highest month end above the axis")
                for d in (above[0]["month_end"], above[-1]["month_end"]):
                    p.add("date", d.strftime("%Y-%m"), "first or last month end above the axis")
        line = [tr for tr in fig.data if tr.name == mh.LABELS[multiple]]
        if vals:
            by_month = {r["month_end"].isoformat(): r for r in rows}
            ys = list(line[0].y) if line else []
            xs = list(line[0].x) if line else []
            card.ledger.add(len(xs) == len(rows), t, card.card, f"history {multiple} points",
                            str(len(xs)), "count", f"{len(rows)} rows in mart.multiples_history")
            for x, y in zip(xs, ys):
                r = by_month.get(x)
                card.value(y, r and r[multiple], 1e-9, f"mart.multiples_history {x} {multiple}",
                           f"history {multiple} {x}", "x")
            for x, cd in zip(xs, line[0].customdata or ()):
                r = by_month.get(x)
                hp = Pool()
                if r:
                    for k in ("period_end", "figures_known_from", "shares_as_of"):
                        if r[k]:
                            hp.add("date", r[k].isoformat(), f"mart.multiples_history.{k}")
                    hp.add("number", r["split_factor"], "mart.multiples_history.split_factor")
                card.prose(" ".join(str(c) for c in cd), hp, f"history {multiple} {x} hover")
            for tr in fig.data:
                if tr.name in ("25th percentile", "Median", "75th percentile"):
                    q = {"25th percentile": 0.25, "Median": 0.5, "75th percentile": 0.75}[tr.name]
                    want = percentile_inc(vals, q)
                    for y in set(tr.y):
                        card.value(y, want, 1e-9, f"PERCENTILE.INC {q}, recomputed",
                                   f"history {multiple} {tr.name}", "x")
                elif tr.name == "Latest":
                    card.value(tr.y[0], last[multiple], 1e-9, "mart.multiples_history latest",
                               f"history {multiple} latest", "x")
        for ann in fig.layout.annotations:
            card.prose(ann.text or "", p, f"history {multiple} annotation")
    card.prose(summary, p, f"history {multiple} summary")


DUPONT_PARTS = {"roe_three_step": "pct", "net_margin": "pct", "asset_turnover": "x",
                "equity_multiplier": "x", "tax_burden": "number", "interest_burden": "number",
                "operating_margin": "pct", "roe_five_step": "pct"}


def _dupont_row_pool(r: dict) -> Pool:
    """A mart.ratios_dupont row's own figures: its fiscal year, its two
    balance sheet dates and, for a reason naming the missing opening year,
    the year before."""
    p = Pool()
    if r["period_type"] == "fiscal_year":
        p.add("fy", r["fiscal_year"], "mart.ratios_dupont.fiscal_year")
        p.add("fy", r["fiscal_year"] - 1, "the year before, named as missing")
    for k in ("period_end", "year_before_end"):
        if r[k] is not None:
            p.add("date", r[k].isoformat(), f"mart.ratios_dupont.{k}")
    for key, kind in DUPONT_PARTS.items():
        p.add(kind, r[key], f"mart.ratios_dupont.{key} {r['period']}")
    return p


def check_dupont(card: Card, src: Sources, fig, attribution: str, equity: str, table) -> None:
    """The DuPont card against mart.ratios_dupont: each chart point by
    position, each table cell by position, the attribution sentence against
    the log changes recomputed here from the earliest and latest fiscal years
    with all three parts."""
    import math
    con, t = src.con, src.ticker
    cur = con.execute("SELECT * FROM mart.ratios_dupont WHERE ticker = ? ORDER BY "
                      "CASE period_type WHEN 'fiscal_year' THEN 0 WHEN 'ttm' THEN 1 ELSE 2 END, "
                      "fiscal_year", [t])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    by_period = {r["period"]: r for r in rows}
    chart = [r for r in rows if r["period_type"] in ("fiscal_year", "ttm")]
    labels = {"Return on equity": "roe_three_step", "Net margin": "net_margin",
              "Asset turnover": "asset_turnover", "Equity multiplier": "equity_multiplier",
              "Tax burden": "tax_burden", "Interest burden": "interest_burden",
              "Operating margin": "operating_margin"}
    drawn = set()
    for tr in fig.data:
        key = labels.get(tr.name)
        card.ledger.add(key is not None, t, card.card, "dupont trace", str(tr.name), "trace",
                        "a part of mart.ratios_dupont" if key else f"unknown trace {tr.name!r}")
        if key is None:
            continue
        drawn.add(key)
        xs = list(tr.x)
        card.ledger.add(xs == [r["period"] for r in chart], t, card.card, f"dupont {key} periods",
                        str(len(xs)), "count", f"{len(chart)} fiscal years and TTM in the mart")
        scale = 100 if DUPONT_PARTS[key] == "pct" else 1
        for x, y, cd in zip(xs, tr.y, tr.customdata):
            r = by_period.get(x)
            want = r and r[key]
            card.value(y, None if want is None else want * scale, 1e-9,
                       f"mart.ratios_dupont {x} {key}", f"dupont {key} {x}", DUPONT_PARTS[key])
            if r:
                card.prose(" ".join(str(c) for c in cd), _dupont_row_pool(r), f"dupont {key} {x} hover")
    card.ledger.add(drawn == set(labels.values()) or not rows, t, card.card, "dupont traces",
                    str(len(drawn)), "count", "all seven parts drawn")
    reasons = Pool()
    for r in rows:
        reasons.extend(_dupont_row_pool(r))
    for ann in fig.layout.annotations:
        card.prose(ann.text or "", reasons, "dupont annotation")

    # the table: the latest fiscal year, the TTM and the calendar year
    fiscal = [r for r in rows if r["period_type"] == "fiscal_year"]
    shown = ([fiscal[-1]] if fiscal else []) + [r for r in rows if r["period_type"] != "fiscal_year"]
    tabs = tables(table)
    if shown:
        head, body = rows_of(tabs[0]) if tabs else ([], [])
        for cell, r in zip(head[1:], shown):
            card.prose(text_of(cell), _dupont_row_pool(r), "dupont table head")
        keys = list(DUPONT_PARTS)
        card.ledger.add(len(body) == len(keys), t, card.card, "dupont table rows", str(len(body)),
                        "count", f"{len(keys)} parts")
        for key, cells in zip(keys, body):
            for cell, r in zip(cells[1:1 + len(shown)], shown):
                card.cell(text_of(cell), r[key], f"mart.ratios_dupont {r['period']} {key}",
                          f"dupont table {key} {r['period']}", DUPONT_PARTS[key])
                if r[key] is None:
                    card.prose(getattr(cell, "title", "") or "", _dupont_row_pool(r),
                               f"dupont table {key} {r['period']} reason")

    # the attribution, recomputed
    p = Pool()
    have = [r for r in fiscal if r["roe_three_step"] is not None]
    if len(have) >= 2:
        a, b = have[0], have[-1]
        for r in (a, b):
            p.add("fy", r["fiscal_year"], "earliest or latest fiscal year with all three parts")
            p.add("pct", r["roe_three_step"], f"mart.ratios_dupont {r['period']} ROE")
        p.add("number", math.log(b["roe_three_step"] / a["roe_three_step"])
              if a["roe_three_step"] * b["roe_three_step"] > 0 else None, "ln(ROE latest / earliest)")
        for key in ("tax_burden", "interest_burden", "operating_margin", "net_margin",
                    "asset_turnover", "equity_multiplier"):
            if a[key] is not None and b[key] is not None and a[key] * b[key] > 0:
                p.add("number", math.log(b[key] / a[key]), f"ln({key} latest / earliest)")
    card.prose(attribution, p, "dupont attribution")
    q = Pool()
    for r in rows:
        if r["negative_average_equity"] or r["equity_note"]:
            q.add("fy", r["fiscal_year"], f"mart.ratios_dupont {r['period']} flagged")
        if r["period_type"] == "ttm":
            q.add("date", r["period_end"].isoformat(), "mart.ratios_dupont TTM period end")
    card.prose(equity, q, "dupont equity note")


QUALITY_USD = ("net_income", "net_income_prior", "operating_cash_flow", "revenue", "revenue_prior",
               "total_assets", "total_assets_prior", "total_assets_prior2", "average_assets",
               "long_term_debt", "long_term_debt_prior", "current_assets", "current_liabilities",
               "current_assets_prior", "current_liabilities_prior", "cash", "cash_prior",
               "short_term_debt", "short_term_debt_prior", "depreciation", "operating_income",
               "retained_earnings", "total_liabilities", "equity", "market_value_equity", "close",
               "receivables", "receivables_prior", "ppe_net", "ppe_net_prior", "depreciation_prior",
               "sga", "sga_prior")
QUALITY_PCT = ("roa", "roa_prior", "cfo_to_assets", "leverage", "leverage_prior", "gross_margin",
               "gross_margin_prior", "balance_sheet_accrual_ratio", "cash_flow_accrual_ratio")
QUALITY_NUMBER = ("current_ratio", "current_ratio_prior", "asset_turnover", "asset_turnover_prior",
                  "z_x1", "z_x2", "z_x3", "z_x4", "z_x5", "z_term1", "z_term2", "z_term3",
                  "z_term4", "z_term5", "z_score", "shares", "shares_prior",
                  "shares_prior_adjusted", "split_factor", "split_factor_prior", "f_score",
                  "f_signals", "sic", "m_dsri", "m_gmi", "m_aqi", "m_sgi", "m_depi", "m_sgai",
                  "m_tata", "m_lvgi", "m_term_dsri", "m_term_gmi", "m_term_aqi", "m_term_sgi",
                  "m_term_depi", "m_term_sgai", "m_term_tata", "m_term_lvgi", "m_score")
# Figures the card prints that are not a company's: the published weights and
# cut-offs, the years of the four papers, the rules' zero, the nine signals,
# the 270-day and 5-day windows, the SIC range of finance filers and Beneish's
# constant, coefficients (also unsigned, as the formula prints them after a
# minus) and cut-off.
QUALITY_CONSTANTS = (0, 1, 9, 270, 5, 1968, 1995, 1996, 1999, 2000, 3999, 6000, 6799,
                     1.2, 1.4, 3.3, 0.6, 1.0, 6.56, 3.26, 6.72, 1.05, 1.81, 2.99, 1.10, 2.60,
                     -4.84, 0.920, 0.528, 0.404, 0.892, 0.115, -0.172, 4.679, -0.327, -1.78,
                     0.172, 0.327)


def _quality_pool(r: dict, constants: bool = True) -> Pool:
    """A mart.quality_scores row's own figures (and, for the text, the
    published constants)."""
    p = Pool()
    for k in QUALITY_USD:
        p.add("usd", r[k], f"mart.quality_scores.{k}")
    for k in ("current_assets", "cash", "current_liabilities", "short_term_debt"):
        if r[k] is not None and r[f"{k}_prior"] is not None:
            p.add("usd", r[k] - r[f"{k}_prior"], f"change in mart.quality_scores.{k}")
    for k in QUALITY_PCT:
        p.add("pct", r[k], f"mart.quality_scores.{k}")
    for k in QUALITY_NUMBER:
        p.add("number", r[k], f"mart.quality_scores.{k}")
    for k in ("period_end", "shares_as_of", "shares_as_of_prior", "filing_date", "close_date"):
        if r[k] is not None:
            p.add("date", r[k].isoformat(), f"mart.quality_scores.{k}")
    for k in ("shares_accession", "shares_accession_prior"):
        p.add("accession", r[k], f"mart.quality_scores.{k}")
    for d in (0, 1, 2):
        p.add("fy", r["fiscal_year"] - d, "mart.quality_scores.fiscal_year" + (f" - {d}" if d else ""))
    if constants:
        for c in QUALITY_CONSTANTS:
            p.add("number", c, "a published weight, cut-off, year or rule constant")
    return p


def check_quality(card: Card, src: Sources, headline: str, tables_div) -> None:
    """The quality card against mart.quality_scores: the headline and every
    source-figure text against the latest row's figures, each signal, term,
    ratio and history cell by position against its column."""
    from . import quality as qs
    rows = qs.rows(src.con, src.ticker)
    card.ledger.add(bool(rows) or "No fiscal year" in headline, src.ticker, card.card,
                    "quality rows", str(len(rows)), "count", "a row per stored fiscal year")
    if not rows:
        return
    r = rows[-1]
    pool = _quality_pool(r)
    card.prose(headline, pool, "quality headline")
    tabs = tables(tables_div)
    signals, rest = tabs[0], tabs[1:]
    _, body = rows_of(signals)
    card.ledger.add(len(body) == len(qs.SIGNALS), src.ticker, card.card, "quality signal rows",
                    str(len(body)), "count", "nine signals")
    for s, cells in zip(qs.SIGNALS, body):
        own = Pool()
        own.add("pct" if s.kind == "pct" else "number", r[s.measure], f"{s.measure}")
        if s.prior:
            own.add("pct" if s.kind == "pct" else "number", r[s.prior], f"{s.prior}")
        card.prose(text_of(cells[1]), pool, f"quality {s.key} rule")
        card.prose(text_of(cells[2]), own, f"quality {s.key} compared")
        card.prose(text_of(cells[3]), _quality_pool(r, False), f"quality {s.key} source figures")
        result = text_of(cells[4])
        card.cell(result.split(" (")[0], r[s.key], f"mart.quality_scores.{s.key}",
                  f"quality {s.key} signal")
        if r[s.key] is None:
            card.prose(result, pool, f"quality {s.key} reason")
    m_shown = r["m_score"] is not None or any(r[i.key] is not None for i in qs.INDICES)
    if m_shown:
        m_tab, rest = rest[-3], rest[:-3] + rest[-2:]
    if r["z_model"] is not None:
        weights = qs.CUTOFFS[r["z_model"]][0]
        z, accruals, history = rest
        _, body = rows_of(z)
        terms = [(k, w, n) for (k, _), w, n in zip(qs.TERMS, weights, range(1, 6)) if w is not None]
        for (key, w, n), cells in zip(terms, body):
            card.prose(text_of(cells[1]), _quality_pool(r, False), f"quality {key} source figures")
            card.cell(text_of(cells[2]), r[key], f"mart.quality_scores.{key}", f"quality {key}")
            card.cell(text_of(cells[3]), w, "the published weight", f"quality {key} weight")
            card.cell(text_of(cells[4]), r[f"z_term{n}"], f"mart.quality_scores.z_term{n}",
                      f"quality {key} weighted")
        last = body[len(terms)]
        card.prose(text_of(last[0]), pool, "quality z formula")
        card.cell(text_of(last[1]).split(" (")[0], r["z_score"], "mart.quality_scores.z_score",
                  "quality z score")
        card.prose(text_of(last[1]), pool, "quality z total")
    else:
        accruals, history = rest
        card.prose(headline, pool, "quality z reason")
    if m_shown:
        _check_beneish(card, src, r, m_tab, pool)
    _, body = rows_of(accruals)
    for key, cells in zip(("balance_sheet_accrual_ratio", "cash_flow_accrual_ratio"), body):
        card.prose(text_of(cells[1]), _quality_pool(r, False), f"quality {key} source figures")
        value = text_of(cells[2])
        card.cell(value.split(" (")[0], r[key], f"mart.quality_scores.{key}", f"quality {key}")
        if r[key] is None:
            card.prose(value, pool, f"quality {key} reason")
    _, body = rows_of(history)
    card.ledger.add(len(body) == len(rows), src.ticker, card.card, "quality history rows",
                    str(len(body)), "count", f"{len(rows)} fiscal years")
    for row, cells in zip(reversed(rows), body):
        y = row["fiscal_year"]
        card.cell(text_of(cells[0]), y, "mart.quality_scores.fiscal_year", f"quality history FY{y}")
        score = Pool()
        score.add("number", row["f_score"], "mart.quality_scores.f_score")
        score.add("number", row["f_signals"], "mart.quality_scores.f_signals")
        f = text_of(cells[1])
        card.ledger.add((f == NA) == (row["f_score"] is None), src.ticker, card.card,
                        f"quality history FY{y} F-score", f, "not available",
                        "F-score missing exactly when no signal is available")
        card.prose(f, score, f"quality history FY{y} F-score")
        card.cell(text_of(cells[2]), row["z_score"], "mart.quality_scores.z_score",
                  f"quality history FY{y} Z")
        card.ledger.add(text_of(cells[3]) == (row["z_zone"] or NA), src.ticker, card.card,
                        f"quality history FY{y} zone", text_of(cells[3]), "zone",
                        "mart.quality_scores.z_zone")
        card.cell(text_of(cells[4]), row["cash_flow_accrual_ratio"],
                  "mart.quality_scores.cash_flow_accrual_ratio", f"quality history FY{y} cf accruals")
        card.cell(text_of(cells[5]), row["balance_sheet_accrual_ratio"],
                  "mart.quality_scores.balance_sheet_accrual_ratio",
                  f"quality history FY{y} bs accruals")
        card.cell(text_of(cells[6]), row["m_score"], "mart.quality_scores.m_score",
                  f"quality history FY{y} M-score")


def _check_beneish(card: Card, src: Sources, r: dict, table, pool: Pool) -> None:
    """The Beneish table: each index, its published coefficient and weighted
    term by position against the mart row, its source figures and reason as
    prose, the highlighted rows exactly the year-on-year indices furthest
    from 1 (recomputed here from the row, not read from quality.py), and the
    score with its side of the cut-off."""
    from . import quality as qs
    trs = [tr for part in _children(table) if type(part).__name__ == "Tbody"
           for tr in _children(part)]
    card.ledger.add(len(trs) == len(qs.INDICES) + 1, src.ticker, card.card, "quality m rows",
                    str(len(trs)), "count", "eight indices and the score")
    ranked = sorted(((abs(r[k] - 1), -n, k) for n, k in enumerate(
        ("m_dsri", "m_gmi", "m_aqi", "m_sgi", "m_depi", "m_sgai", "m_tata", "m_lvgi"))
        if k != "m_tata" and r[k] is not None), reverse=True)
    far = {k for _, _, k in ranked[:2]}
    for i, tr in zip(qs.INDICES, trs):
        cells = _children(tr)
        marked = "quality-far" in (getattr(tr, "className", None) or "")
        worded = "furthest from 1" in text_of(cells[0])
        card.ledger.add(marked == worded == (i.key in far), src.ticker, card.card,
                        f"quality {i.key} highlight", text_of(cells[0]), "highlight",
                        "the two year-on-year indices furthest from 1 in mart.quality_scores")
        card.prose(text_of(cells[0]), pool, f"quality {i.key} label")
        card.prose(text_of(cells[1]), _quality_pool(r, False), f"quality {i.key} source figures")
        value = text_of(cells[2])
        card.cell(value.split(" (")[0], r[i.key], f"mart.quality_scores.{i.key}", f"quality {i.key}")
        if r[i.key] is None:
            card.prose(value, pool, f"quality {i.key} reason")
        card.cell(text_of(cells[3]), i.coefficient, "the published coefficient",
                  f"quality {i.key} coefficient")
        card.cell(text_of(cells[4]), r[qs.term_key(i)], f"mart.quality_scores.{qs.term_key(i)}",
                  f"quality {i.key} weighted")
    last = _children(trs[-1])
    card.prose(text_of(last[0]), pool, "quality m formula")
    total = text_of(last[1])
    card.cell(total.split(",")[0].split(" (")[0], r["m_score"], "mart.quality_scores.m_score",
              "quality m score")
    if r["m_score"] is not None:
        side = "above" if r["m_score"] > -1.78 else "below"
        card.ledger.add(f"{side} the -1.78 cut-off" in total and bool(r["m_flag"]) == (side == "above"),
                        src.ticker, card.card, "quality m side", total, "cut-off",
                        "mart.quality_scores.m_score against -1.78 and m_flag")
    card.prose(total, pool, "quality m total")


def check_residual(card: Card, src: Sources, inputs: val.Inputs, ov: dict, panel, live: str,
                   hows: list[str]) -> None:
    p = dcf_pool(src, inputs, None, {})
    add_object(p, inputs.book_equity, "valuation.company_inputs.book_equity")
    a = inputs.ri_assumptions(ov)
    skip: set[int] = set()
    if a is not None and not inputs.ri_missing:
        add_object(p, a, "valuation.RIAssumptions")
        for k in ("growth", "persistence"):
            add_object(p, getattr(a, k), f"valuation.RIAssumptions.{k}")
        try:
            r = val.residual_income(inputs.book_equity, inputs.shares, a)
        except ValueError:
            r = None
        if r is not None:
            add_object(p, r, "valuation.residual_income")
            add_object(p, r.implied_pb, "valuation.residual_income implied P/B")
            if inputs.price:
                p.add("x", inputs.price / r.book_per_share, "close / book per share")
                p.add("pct", r.per_share / inputs.price - 1, "value / close - 1")
            g = val.ri_sensitivity(inputs.book_equity, inputs.shares, a)
            for tbl in tables(panel):
                head, body = rows_of(tbl)
                heads = [text_of(h) for h in head]
                if heads and heads[0] == "USD m":
                    attrs = {"Opening book equity": "opening_book", "Net income": "net_income",
                             "Dividends": "dividends", "Closing book equity": "closing_book",
                             "Residual income": "residual_income", "Present value": "pv"}
                    for row in body:
                        attr = attrs[text_of(row[0])]
                        for y, cell in zip(r.years, row[1:]):
                            card.cell(text_of(cell) + "m", getattr(y, attr),
                                      f"valuation.residual_income year {y.t} {attr}",
                                      f"ri table {attr} year {y.t}", "shares")
                            skip.add(id(cell))
                elif getattr(tbl, "id", None) == "ri-grid":
                    for j, e in enumerate(g.growths):
                        card.cell(heads[j + 1], e, "valuation.ri_sensitivity ROE", "ri grid head", "pct")
                    for i, row in enumerate(body):
                        card.cell(text_of(row[0]), g.rates[i], "valuation.ri_sensitivity rate",
                                  "ri grid rate", "pct")
                        for j, x in enumerate(g.values[i]):
                            text = text_of(row[j + 1])
                            if x is None:
                                card.ledger.add(text == "no limit", src.ticker, card.card, "ri grid",
                                                text, "usd", "valuation.ri_sensitivity has no value")
                            else:
                                card.cell(text, x, f"valuation.ri_sensitivity [{i}][{j}]",
                                          f"ri grid [{i}][{j}]", "usd")
                            skip.add(id(row[j + 1]))
                        skip.add(id(row[0]))
                    skip.update(id(h) for h in head)
    for where, text in texts(panel, skip):
        card.prose(text, p, f"residual{where}")
    card.prose(live, p, "residual live region")
    for spec, how in zip(val.RI_SPECS, hows):
        card.prose(how, p, f"slider default: {spec.key}")
    return p


def check_attribution(card: Card, src: Sources, att: val.Attribution | None, fig, note: str,
                      pool: Pool) -> None:
    """The waterfall from the default value to the sliders: every bar's start
    and end against the attribution (totals from zero to the default value
    and to the value at the sliders, each step from the running total by its
    Shapley value), the bar count, the hover and amount labels and the
    sentence under it against the card's sources."""
    p = Pool().extend(pool)
    if att is not None and att.available:
        add_object(p, att, "valuation.attribution")
        add_object(p, att.total, "valuation.attribution total")
        want = {"start": (0.0, att.start), "end": (0.0, att.end)}
        run = att.start
        for part in att.parts:
            want[part.key] = (run, run + part.effect)
            p.add("usd", run + part.effect, f"valuation.attribution after {part.key}")
            run += part.effect
        bars = [t for t in fig.data if type(t).__name__ == "Bar"]
        drawn = 0
        for t in bars:
            for y, base, x, cd in zip(t.y, t.base, t.x, t.customdata):
                lo, hi = want[cd[3]]
                card.value(base, lo, 1e-9, f"valuation.attribution {cd[3]} start",
                           f"waterfall {cd[3]} start", "usd")
                card.value(base + x, hi, 1e-9, f"valuation.attribution {cd[3]} end",
                           f"waterfall {cd[3]} end", "usd")
                for text in (y, *cd[:3]):
                    card.prose(str(text), p, f"waterfall label {cd[3]}")
                drawn += 1
        card.ledger.add(drawn == len(want), src.ticker, card.card, "waterfall bars", str(drawn),
                        "count", f"{len(want)} bars in valuation.attribution")
        for t in fig.data:
            if type(t).__name__ == "Scatter":
                for text in t.text:
                    card.prose(text, p, "waterfall amount")
    card.prose(note, p, "waterfall note")


# ------------------------------------------------------------------ quarterly trends
QUARTER_FLOWS = {"Revenue": "revenue", "Operating income": "operating_income",
                 "Free cash flow": "free_cash_flow"}
QUARTER_MARGINS = {"Gross margin": "gross_margin", "Operating margin": "operating_margin",
                   "Net margin": "net_margin"}
_ACCESSION = re.compile(r"\b\d{10}-\d{2}-\d{6}\b")


def quarter_source(con, ticker: str) -> tuple[list[tuple[int, int]], dict, dict]:
    """The quarter mode's figures recomputed here from mart.fundamentals_quarterly
    (and the tag and accession of each value from staging.quarterly_fundamentals),
    without trends_quarterly.py: every quarter from the first stored since
    fiscal 2021 to the last, holes included, each flow, margin and growth on
    the same fiscal quarter a year earlier."""
    cols = ("fiscal_year", "fiscal_quarter", "period_start", "period_end", "revenue",
            "cost_of_revenue", "gross_profit", "operating_income", "net_income",
            "operating_cash_flow", "capex")
    rows = {(r[0], r[1]): dict(zip(cols, r)) for r in con.execute(
        f"SELECT {', '.join(cols)} FROM mart.fundamentals_quarterly WHERE ticker = ? "
        "AND fiscal_year >= 2021", [ticker]).fetchall()}
    idx = sorted(y * 4 + q for y, q in rows)
    order = [((i - 1) // 4, (i - 1) % 4 + 1) for i in range(idx[0], idx[-1] + 1)] if idx else []
    fig: dict[tuple[int, int], dict] = {}
    for k in order:
        r = rows.get(k) or {}
        rev, oi, ni = r.get("revenue"), r.get("operating_income"), r.get("net_income")
        ocf, capex = r.get("operating_cash_flow"), r.get("capex")
        gp = r.get("gross_profit")
        if gp is None and rev is not None and r.get("cost_of_revenue") is not None:
            gp = rev - r["cost_of_revenue"]
        ok = rev is not None and rev > 0
        fig[k] = {"revenue": rev, "operating_income": oi,
                  "free_cash_flow": ocf - capex if ocf is not None and capex is not None else None,
                  "gross_margin": gp / rev if ok and gp is not None else None,
                  "operating_margin": oi / rev if ok and oi is not None else None,
                  "net_margin": ni / rev if ok and ni is not None else None,
                  "row": r}
    for (y, q), f in fig.items():
        prior = fig.get((y - 1, q))
        for key in ("revenue", "operating_income", "free_cash_flow"):
            pv = prior[key] if prior else None
            f[f"{key}_growth"] = (f[key] / pv - 1 if f[key] is not None and pv is not None
                                  and pv > 0 else None)
            f[f"{key}_prior"] = pv
    facts: dict[tuple[int, int], set[str]] = {}
    for y, q, acc, formula in con.execute(
            "SELECT fiscal_year, fiscal_quarter, accession, formula FROM "
            "staging.quarterly_fundamentals WHERE ticker = ? AND fiscal_year >= 2021",
            [ticker]).fetchall():
        facts.setdefault((y, q), set()).update([acc, *_ACCESSION.findall(formula or "")])
    return order, fig, facts


def _quarter_key(label: str) -> tuple[int, int]:
    fy, q = label.split()
    return int(fy[2:]), int(q[1:])


def _quarter_pool(k: tuple[int, int], fig: dict, facts: dict) -> Pool:
    """What the hover of one quarter may print: its own and the year-earlier
    quarter's figures, margins and growth, their accessions, dates and lengths."""
    p = Pool()
    y, q = k
    for kk in (k, (y - 1, q)):
        f = fig.get(kk)
        p.add("fy", kk[0], "the fiscal year of the quarter or of the year-earlier quarter")
        for a in facts.get(kk, ()):
            p.add("accession", a, f"staging.quarterly_fundamentals FY{kk[0]} Q{kk[1]}")
        if not f:
            continue
        r = f["row"]
        for c in ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income",
                  "operating_cash_flow", "capex"):
            p.add("usd", r.get(c), f"mart.fundamentals_quarterly.{c} FY{kk[0]} Q{kk[1]}")
        p.add("usd", f["free_cash_flow"], "operating cash flow - capex, recomputed")
        if f["gross_margin"] is not None:
            p.add("usd", f["gross_margin"] * f["revenue"], "gross profit, recomputed")
        for c in ("gross_margin", "operating_margin", "net_margin", "revenue_growth",
                  "operating_income_growth", "free_cash_flow_growth"):
            p.add("pct", f.get(c), f"{c} FY{kk[0]} Q{kk[1]}, recomputed")
        if r.get("period_start") and r.get("period_end"):
            p.add("count", (r["period_end"] - r["period_start"]).days + 1, "days in the quarter")
    p.add("count", 2021, "the first fiscal year shown")
    p.add("count", 1, "the 1 of the growth formula (this quarter / a year earlier - 1)")
    return p


def check_quarters(card: Card, con, figs, note: str) -> None:
    """The Trends card's quarter mode against mart.fundamentals_quarterly,
    recomputed here: every bar, point and heat cell by position (its quarter
    on the axis), each hover's numbers to that quarter's sources, and the
    note's quarters."""
    t = card.ticker
    order, fig, facts = quarter_source(con, t)
    labels = [f"FY{y} Q{q}" for y, q in order]
    *flows, margins, growth = figs
    for f in flows:
        bar = f.data[0]
        key = QUARTER_FLOWS[bar.name]
        card.ledger.add(list(bar.x) == labels, t, card.card, f"quarters {key} axis",
                        str(len(bar.x)), "count", f"{len(labels)} quarters from the mart")
        for x, y, cd in zip(bar.x, bar.y, bar.customdata):
            k = _quarter_key(x)
            want = fig[k][key]
            card.value(None if y is None else y * 1e6, want, 0.5,
                       f"mart.fundamentals_quarterly {x} {key}", f"quarters {key} {x}", "usd_m")
            card.cell(cd[1], want, f"mart.fundamentals_quarterly {x} {key}",
                      f"quarters {key} {x} hover value", "usd_m")
            card.prose(cd[2], _quarter_pool(k, fig, facts), f"quarters {key} {x} hover")
        shapes = list(bar.marker.pattern.shape)
        card.ledger.add(shapes == ["/" if q == 4 else "" for _, q in order], t, card.card,
                        f"quarters {key} hatching", str(shapes.count("/")), "count",
                        "the fourth quarters, hatched")
    for tr_ in margins.data:
        key = QUARTER_MARGINS[tr_.name]
        for x, y, cd in zip(tr_.x, tr_.y, tr_.customdata):
            k = _quarter_key(x)
            want = fig[k][key]
            card.value(None if y is None else y / 100, want, 1e-12,
                       f"recomputed {key} {x}", f"quarters {key} {x}", "pct")
            card.cell(cd[1], want, f"recomputed {key} {x}", f"quarters {key} {x} hover value",
                      "pct")
            card.prose(cd[2], _quarter_pool(k, fig, facts), f"quarters {key} {x} hover")
    hm = growth.data[0]
    years = sorted({y for y, _ in order})
    card.ledger.add(list(hm.x) == [f"FY{y}" for y in years], t, card.card, "growth columns",
                    str(len(hm.x)), "count", f"{len(years)} fiscal years")
    cells = {(a.x, a.y): a.text for a in growth.layout.annotations}
    for i, qlab in enumerate(hm.y):
        for j, ylab in enumerate(hm.x):
            k = (int(ylab[2:]), int(qlab[1:]))
            on_axis = k in fig
            want = fig[k]["revenue_growth"] if on_axis else None
            got = hm.z[i][j]
            card.value(None if got is None else got / 100, want, 1e-12,
                       f"recomputed revenue growth {ylab} {qlab}", f"growth {ylab} {qlab}", "pct")
            text = cells.get((ylab, qlab))
            if not on_axis:
                card.ledger.add(text is None, t, card.card, f"growth {ylab} {qlab} text",
                                str(text), "not available", "no quarter on the axis, no text")
                continue
            card.cell(NA if text == "n/a" else (text or ""), want,
                      f"recomputed revenue growth {ylab} {qlab}", f"growth {ylab} {qlab} text",
                      "pct")
            card.prose(hm.customdata[i][j], _quarter_pool(k, fig, facts),
                       f"growth {ylab} {qlab} hover")
    np_ = Pool()
    for y, q in order:
        np_.add("fy", y, "a fiscal year on the axis")
    card.prose(note, np_, "quarters note")


# ------------------------------------------------------------------ segments
def _in_group(q: dict, g: dict) -> bool:
    """A part drawn in a series: same label key and kind ('All other' holds segments)."""
    return q["part"] in g["parts"] and q["kind"] == ("segment" if g["kind"] == "other" else g["kind"])


def _segment_profit_rows(con, ticker: str) -> dict[int, list[dict]]:
    """{fiscal year: its segments and reconciling items} from the counted
    facts of raw.segment_facts, with the shares worked here."""
    cols = ("fiscal_year", "part", "label", "kind", "measure", "tag", "value", "filing_total",
            "accession", "revenue")
    rows = [dict(zip(cols, r)) for r in con.execute(
        "WITH p AS (SELECT * FROM raw.segment_facts WHERE ticker = ? AND counted "
        "AND measure <> 'revenue' QUALIFY RANK() OVER (PARTITION BY fiscal_year "
        "ORDER BY filed DESC, accession DESC) = 1) "
        "SELECT p.fiscal_year, p.part, p.label, p.kind, p.measure, p.tag, p.value, p.filing_total, "
        "p.accession, r.value FROM p LEFT JOIN raw.segment_facts r ON r.counted "
        "AND r.measure = 'revenue' AND r.axis = 'segment' AND r.ticker = p.ticker "
        "AND r.accession = p.accession AND r.member = p.member AND r.period_end = p.period_end "
        "AND p.kind = 'segment' "
        "ORDER BY p.fiscal_year, p.kind <> 'segment', p.value DESC, p.member", [ticker]).fetchall()]
    out: dict[int, list[dict]] = {}
    for q in rows:
        out.setdefault(q["fiscal_year"], []).append(q)
    for got in out.values():
        segs = [q for q in got if q["kind"] == "segment"]
        profit = sum(q["value"] for q in segs)
        revs = [q["revenue"] for q in segs]
        revenue = sum(revs) if None not in revs else None
        for q in got:
            seg = q["kind"] == "segment"
            q["margin"] = q["value"] / q["revenue"] if q["revenue"] and q["revenue"] > 0 else None
            q["share_of_profit"] = q["value"] / profit if seg and profit > 0 else None
            q["share_of_revenue"] = q["revenue"] / revenue if seg and revenue and revenue > 0 else None
    return out


def check_segment_profit(card: Card, src: Sources, margins, margin_style, mix, mix_style,
                         summary: str, note: str, table) -> None:
    """The Segments card's profit block against the counted facts of
    raw.segment_facts and the raw 10-K revenue."""
    from .views import segments as sgv
    t, con = src.ticker, src.con
    hidden = {"display": "none"}
    by_year = _segment_profit_rows(con, t)
    every = [q for got in by_year.values() for q in got]
    last = max(by_year, default=None)
    p = Pool()
    _fy_pool(p, sorted(set(by_year) | set(src.years)))
    p.add("pct", 0.005, "the half-percent rule")
    p.add("pct", 1.0, "the margin chart's limit")
    whole: dict[int, tuple] = {}
    for y, got in by_year.items():
        q0, revenue = got[0], src.years.get(y, {}).get("revenue")
        total = q0["filing_total"]
        if total is None:
            total = src.years.get(y, {}).get(q0["measure"])
        margin = total / revenue if total is not None and revenue and revenue > 0 else None
        whole[y] = (total, margin)
        segs = [q for q in got if q["kind"] == "segment"]
        seg_sum, lines_sum = sum(q["value"] for q in segs), sum(q["value"] for q in got)
        p.add("number", len(segs), f"segments with a profit FY{y}")
        for v, what in ((seg_sum, "segments"), (lines_sum - seg_sum, "reconciling items"),
                        (lines_sum, "every line"), (total, "consolidated figure")):
            p.add("usd", v, f"{what} FY{y}")
        p.add("pct", margin, f"company margin FY{y}")
        if total is not None:
            p.add("usd", total - lines_sum, f"profit gap FY{y}")
            if total:
                p.add("pct", (total - lines_sum) / abs(total), f"profit gap over the figure FY{y}")
        for q in got:
            p.add("usd", q["value"], f"raw.segment_facts {q['label']} profit FY{y}")
            p.add("usd", q["revenue"], f"raw.segment_facts {q['label']} revenue FY{y}")
            for k in ("margin", "share_of_profit", "share_of_revenue"):
                p.add("pct", q[k], f"{q['label']} {k} FY{y}")
    for a in src.accessions:
        p.add("accession", a, "an accession of the company's filings")
    for q in every:
        p.add("accession", q["accession"], "raw.segment_facts accession")
    with_margin = {q["part"] for q in every if q["margin"] is not None}
    card.ledger.add((margin_style == hidden) == (not with_margin), t, card.card, "margin chart shown",
                    str(margin_style), "count", "shown exactly when a segment has a margin")
    drawn = [tr for tr in margins.data if tr.name != sgv.COMPANY_TRACE] if with_margin else []
    p.add("number", len(drawn), "segments drawn on the margin chart")
    p.add("number", len(with_margin) - len(drawn), "segments left out of the margin chart")
    if with_margin:
        card.ledger.add(len(drawn) == min(len(with_margin), sgv.MAX_DRAWN), t, card.card,
                        "margin chart segments", str(len(drawn)), "count",
                        "every segment with a margin, six at most")
        names: dict[str, str] = {}      # a part's newest label with a margin
        for q in every:
            if q["margin"] is not None:
                names[q["part"]] = q["label"]
        parts_of = {v: k for k, v in names.items()}
        for tr in margins.data:
            card.ledger.add([int(x[2:]) for x in tr.x] == sorted(by_year), t, card.card,
                            "margin chart years", str(list(tr.x)), "fy", "the years with a split")
            for x, y_, cd in zip(tr.x, tr.y, tr.customdata):
                fy = int(x[2:])
                if tr.name == sgv.COMPANY_TRACE:
                    want = whole[fy][1]
                else:
                    want = next((q["margin"] for q in by_year[fy] if q["kind"] == "segment"
                                 and q["part"] == parts_of.get(tr.name)), None)
                card.value(y_, None if want is None else want * 100, 1e-9,
                           f"profit over revenue {x}", f"segment margin {tr.name} {x}")
                card.prose(" ".join(str(c) for c in cd), p, f"segment margin {tr.name} {x} hover")
    now = [q for q in by_year.get(last, []) if q["kind"] == "segment"]
    comparable = bool(now) and all(q["share_of_profit"] is not None and q["share_of_revenue"] is not None
                                   for q in now)
    card.ledger.add((mix_style == hidden) == (not comparable), t, card.card, "share chart shown",
                    str(mix_style), "count", "shown exactly when every segment has both shares")
    if comparable:
        rows = sorted(now, key=lambda q: (q["share_of_revenue"], q["part"]))
        keys = {sgv.PROFIT_SHARE: "share_of_profit", sgv.REVENUE_SHARE: "share_of_revenue"}
        card.ledger.add({tr.name for tr in mix.data} == set(keys), t, card.card, "share chart bars",
                        str([tr.name for tr in mix.data]), "trace", "revenue and profit shares")
        for tr in mix.data:
            card.ledger.add([" ".join(n.split("<br>")) for n in tr.y] == [q["label"] for q in rows],
                            t, card.card, f"{tr.name} labels", str(list(tr.y)), "trace",
                            "the latest year's segments by share of revenue")
            for q, x_, cd in zip(rows, tr.x, tr.customdata):
                card.value(x_, q[keys[tr.name]] * 100, 1e-9, f"{q['label']} {tr.name} FY{last}",
                           f"{tr.name} {q['label']}")
                card.prose(" ".join(str(c) for c in cd), p, f"{tr.name} {q['label']} hover")
    else:
        card.ledger.add(bool(note) == bool(now), t, card.card, "share chart note", note, "count",
                        "a missing share chart says why")
    card.prose(summary, p, "segment profit sentence")
    card.prose(note, p, "segment share note")
    if not by_year:
        card.ledger.add(summary == sgv.NO_PROFIT, t, card.card, "segment profit sentence", summary,
                        "count", "a company without a split says so")
        return
    _, body = rows_of(table)
    got, (total, margin) = by_year[last], whole[last]
    gap = None if total is None else total - sum(q["value"] for q in got)
    has_gap = gap is not None and abs(gap) >= 0.5e6
    card.ledger.add(len(body) == len(got) + 1 + has_gap, t, card.card, "segment profit table rows",
                    str(len(body)), "count", f"{len(got)} lines, the gap and the consolidated figure")
    for q, cells in zip(got, body):
        where = f"segment profit table {q['label']}"
        card.cell(text_of(cells[1]), q["value"], f"{q['label']} profit", f"{where} profit", "usd_m")
        for i, key, kind in ((2, "revenue", "usd_m"), (3, "margin", "pct"),
                             (4, "share_of_revenue", "pct"), (5, "share_of_profit", "pct")):
            card.cell(text_of(cells[i]), q[key], f"{q['label']} {key}", f"{where} {key}", kind)
        card.prose(text_of(cells[7]), p, f"{where} source")
    if has_gap:
        card.cell(text_of(body[-2][1]), gap, "profit gap", "segment profit table gap", "usd_m")
    card.cell(text_of(body[-1][1]), total, "consolidated figure", "segment profit table total", "usd_m")
    card.cell(text_of(body[-1][3]), margin, "company margin", "segment profit table margin", "pct")
    card.prose(text_of(body[-1][7]), p, "segment profit table total source")


def check_segments(card: Card, src: Sources, axis: str, fig, style, summary: str, table) -> None:
    """The Segments card on one axis against stg_segment_revenue, read here
    with its own SQL, and the raw 10-K revenue: every bar by fiscal year to
    the sum of the parts it draws, each diamond to the raw consolidated
    revenue, the gap line to revenue less every part, every hover, the
    sentence and the latest year's table (value, share, growth by position)."""
    from .views import segments as sgv
    t, con = src.ticker, src.con
    rows = con.execute(
        "SELECT fiscal_year, member, part, label, kind, value, share_of_revenue, prior_value, "
        "growth, accession, tag FROM staging.stg_segment_revenue WHERE ticker = ? AND axis = ? "
        "ORDER BY fiscal_year, value DESC, member", [t, axis]).fetchall()
    if not rows:
        card.ledger.add(style == {"display": "none"}, t, card.card, f"segments {axis}", "no chart",
                        "count", "no chart where no part is stored")
        card.prose(summary, Pool(), f"segments {axis} sentence")
        return
    cols = ("fiscal_year", "member", "part", "label", "kind", "value", "share_of_revenue",
            "prior_value", "growth", "accession", "tag")
    parts = [dict(zip(cols, r)) for r in rows]
    groups = sgv.series(parts)
    years = sorted({q["fiscal_year"] for q in parts})
    periods = [f"FY{y}" for y in years]
    revenue = {y: src.years.get(y, {}).get("revenue") for y in years}
    p = Pool()
    _fy_pool(p, years)
    for q in parts:
        p.add("usd", q["value"], f"stg_segment_revenue {q['label']} FY{q['fiscal_year']}")
        p.add("usd", q["prior_value"], f"stg_segment_revenue {q['label']} prior value")
        p.add("pct", q["growth"], f"stg_segment_revenue {q['label']} growth")
        p.add("pct", q["share_of_revenue"], f"stg_segment_revenue {q['label']} share")
        p.add("accession", q["accession"], "stg_segment_revenue accession")
    for y in years:
        got = [q for q in parts if q["fiscal_year"] == y]
        total = sum(q["value"] for q in got)
        p.add("usd", total, f"sum of the parts FY{y}")
        p.add("usd", sum(q["value"] for q in got if q["kind"] == "segment"), f"segments FY{y}")
        for kind in ("elimination", "corporate"):
            p.add("usd", sum(q["value"] for q in got if q["kind"] == kind), f"{kind}s FY{y}")
        p.add("number", sum(1 for q in got if q["kind"] == "segment"), f"segments counted FY{y}")
        if revenue[y] is not None:
            p.add("usd", revenue[y], f"raw 10-K revenue FY{y}")
            p.add("usd", revenue[y] - total, f"raw revenue less the parts FY{y}")
            if revenue[y]:
                p.add("pct", (revenue[y] - total) / revenue[y], f"gap over raw revenue FY{y}")
        for g in groups:
            mine = [q["value"] for q in got if _in_group(q, g)]
            if mine:
                p.add("usd", sum(mine), f"{g['name']} FY{y}")
                p.add("number", len(mine), f"{g['name']} parts FY{y}")
                if revenue[y]:
                    p.add("pct", sum(mine) / revenue[y], f"{g['name']} share FY{y}")
    p.add("pct", 0.005, "the half-percent rule")
    for a in src.accessions:
        p.add("accession", a, "an accession of the company's filings")
    names = {g["name"]: g for g in groups}
    drawn = 0
    for tr in fig.data:
        card.ledger.add(list(tr.x) == periods, t, card.card, f"segments {axis} periods",
                        str(list(tr.x)), "fy", "the fiscal years with parts")
        known = tr.name in names or tr.name in (sgv.REVENUE_TRACE, sgv.GAP_TRACE)
        card.ledger.add(known, t, card.card, f"segments {axis} trace", str(tr.name), "trace",
                        "a part, the revenue or the gap" if known else f"unknown trace {tr.name!r}")
        if not known:
            continue
        for x, y_, cd in zip(tr.x, tr.y, tr.customdata):
            fy = int(x[2:])
            got = [q for q in parts if q["fiscal_year"] == fy]
            if tr.name == sgv.REVENUE_TRACE:
                want = revenue[fy]
            elif tr.name == sgv.GAP_TRACE:
                want = None if revenue[fy] is None else revenue[fy] - sum(q["value"] for q in got)
            else:
                mine = [q["value"] for q in got if _in_group(q, names[tr.name])]
                want = sum(mine) if mine else None
            card.value(y_, None if want is None else want / 1e6, 1e-6,
                       f"stg_segment_revenue / raw revenue {x}", f"segments {axis} {tr.name} {x}")
            card.prose(" ".join(str(c) for c in cd), p, f"segments {axis} {tr.name} {x} hover")
            drawn += 1
    card.ledger.add(drawn > 0, t, card.card, f"segments {axis} drawn", str(drawn), "count",
                    "bars and points drawn")
    card.prose(summary, p, f"segments {axis} sentence")
    _, body = rows_of(table)
    last = [q for q in parts if q["fiscal_year"] == years[-1]]
    card.ledger.add(len(body) == len(last) + 1, t, card.card, f"segments {axis} table rows",
                    str(len(body)), "count", f"{len(last)} parts and the revenue row")
    for q, cells in zip(last, body):
        card.cell(text_of(cells[1]), q["value"], f"stg_segment_revenue {q['label']}",
                  f"segments {axis} table {q['label']} value", "usd_m")
        card.cell(text_of(cells[2]), q["share_of_revenue"], f"{q['label']} share",
                  f"segments {axis} table {q['label']} share", "pct")
        card.cell(text_of(cells[3]), q["growth"], f"{q['label']} growth",
                  f"segments {axis} table {q['label']} growth", "pct")
        card.prose(text_of(cells[5]), p, f"segments {axis} table {q['label']} source")
    if body:
        card.cell(text_of(body[-1][1]), revenue[years[-1]], "raw 10-K revenue",
                  f"segments {axis} table revenue", "usd_m")
        card.prose(text_of(body[-1][5]), p, f"segments {axis} table revenue source")


def _currency_rows(con, ticker: str) -> tuple[list[dict], dict]:
    """(every geography part with its change split here, {(year, currency):
    [(quarter end, rate, effective date)]}). Revenue is read from
    stg_segment_revenue and, for the year before, raw.segment_facts; each rate
    is looked up in raw.exchange_rates on the stored quarter ends."""
    names: dict[str, list[tuple]] = {}
    for cur, day, rec, rate in con.execute(
            "SELECT n.currency, CAST(r.effective_date AS VARCHAR), CAST(r.record_date AS VARCHAR), "
            "r.exchange_rate FROM raw.exchange_rates r JOIN raw.treasury_rate_names n "
            "ON n.treasury_country = r.country AND n.treasury_currency = r.currency").fetchall():
        names.setdefault(cur, []).append((day, rec, rate))
    quarters: dict[tuple, list] = {}
    for fy, cur, day in con.execute(
            "SELECT fiscal_year, currency, CAST(quarter_end AS VARCHAR) FROM mart.fiscal_year_rates "
            "WHERE ticker = ? ORDER BY bound", [ticker]).fetchall():
        got = max((x for x in names.get(cur, ()) if x[0] <= day), default=None)
        quarters.setdefault((fy, cur), []).append((day, got and got[2], got and got[0]))

    def average(fy, cur):
        rates = [r for _, r, _ in quarters.get((fy, cur), [])]
        if len(rates) != 5 or None in rates:
            return None
        return (rates[0] / 2 + rates[1] + rates[2] + rates[3] + rates[4] / 2) / 4
    cols = ("fiscal_year", "member", "label", "kind", "value", "accession", "start", "end")
    sql = ("SELECT fiscal_year, member, label, kind, value, accession, CAST(period_start AS VARCHAR), "
           "CAST(period_end AS VARCHAR) FROM {} WHERE ticker = ? AND axis = 'geography' "
           "ORDER BY fiscal_year, value DESC, member")
    parts = [dict(zip(cols, r)) for r in con.execute(
        sql.format("staging.stg_segment_revenue"), [ticker]).fetchall()]
    filed = [dict(zip(cols, r)) for r in con.execute(sql.format(
        "(SELECT * FROM raw.segment_facts WHERE counted AND measure = 'revenue')"),
        [ticker]).fetchall()]
    places = con.execute(
        "SELECT ticker, member, country, currency, CAST(valid_from AS VARCHAR), "
        "CAST(valid_to AS VARCHAR) FROM raw.country_currencies WHERE ticker IS NULL OR ticker = ? "
        "ORDER BY ticker IS NULL", [ticker]).fetchall()

    def place(q):
        return next(((c, cur) for _, m, c, cur, a, b in places
                     if m == q["member"] and a <= q["start"] and q["end"] <= b), (None, None))
    for q in parts + filed:
        q["country"], q["currency"] = place(q) if q["kind"] == "segment" else (None, None)
    for q in parts:
        q["prior"] = q["currency_effect"] = q["local_effect"] = q["now"] = q["then"] = None
        if q["country"] is None:
            continue
        before = [x for rows in ([x for x in filed if x["accession"] == q["accession"]], parts)
                  for x in rows if (x["fiscal_year"], x["country"]) == (q["fiscal_year"] - 1, q["country"])]
        if not before:
            continue
        q["prior"], q["prior_accession"] = before[0]["value"], before[0]["accession"]
        if q["currency"] in (None, "USD") or before[0]["currency"] != q["currency"]:
            continue
        q["now"], q["then"] = (average(q["fiscal_year"] - k, q["currency"]) for k in (0, 1))
        if q["now"] and q["then"]:
            q["local_effect"] = (q["value"] * q["now"] - q["prior"] * q["then"]) / q["then"]
            q["currency_effect"] = q["value"] - q["prior"] - q["local_effect"]
    return parts, quarters


def check_currency(card: Card, src: Sources, style, options, year, control, fig, box, summary: str,
                   table, rows: tuple | None = None) -> None:
    """The Segments card's exchange rate block for one year against
    _currency_rows: every bar, hover, the sentence and the table by position."""
    from .views import segments as sgv
    t = src.ticker
    parts, quarters = rows or _currency_rows(src.con, t)
    hide = {"display": "none"}
    if not parts:
        card.ledger.add(style == hide, t, card.card, "exchange rate block", "hidden", "count",
                        "no block where no geography part is stored")
        return
    split_years = sorted({q["fiscal_year"] for q in parts if q["local_effect"] is not None}, reverse=True)
    card.ledger.add(style != hide and [o["value"] for o in options] == split_years, t, card.card,
                    "exchange rate years", str(options), "fy", "the years with a country to split")
    fy = year if split_years else max(q["fiscal_year"] for q in parts)
    now = [q for q in parts if q["fiscal_year"] == fy]
    got = [q for q in now if q["local_effect"] is not None]
    card.ledger.add((box == hide) == (not got) and (control == hide) == (not got), t, card.card,
                    "exchange rate chart shown", str(box), "count", "shown exactly when a country is split")
    where = f"exchange rate FY{fy}"
    p = Pool()
    _fy_pool(p, [fy, fy - 1])
    p.add("number", len(got), "countries split")
    p.add("number", len(now) - len(got), "parts not available")
    keys = ("change", "currency_effect", "local_effect")
    for q in now:
        q["change"] = None if q["prior"] is None else q["value"] - q["prior"]
    for k in keys if got else ():
        p.add("usd", sum(q[k] for q in got), f"{k} of the countries split")
        for q in got:
            p.add("usd", q[k], f"{q['country']} {k}")
    card.prose(summary, p, f"{where} sentence")
    order = sorted(got, key=lambda q: (q["value"], q["member"]))
    for tr in fig.data:
        key = {sgv.CURRENCY_TRACE: "currency_effect", sgv.LOCAL_TRACE: "local_effect"}.get(tr.name)
        card.ledger.add(key is not None and len(tr.x) == len(order), t, card.card, f"{where} trace",
                        str(tr.name), "trace", "one bar per country split")
        for q, label, x, cd in zip(order, tr.y, tr.x, tr.customdata):
            at = f"{where} {tr.name} {q['country']}"
            card.ledger.add(label.replace("<br>", " ") == q["country"], t, card.card, f"{at} label",
                            label, "trace", "the map's country")
            card.value(x, q[key] / 1e6, 1e-6, f"{key} worked again", at)
            h = Pool()
            _fy_pool(h, [fy, fy - 1])
            for v, what in ((q[key], key), (q["change"], "change"), (q["value"], "revenue"),
                            (q["prior"], "prior revenue")):
                h.add("usd", v, what)
            h.add("number", q["now"], "average rate")
            h.add("number", q["then"], "average rate, year before")
            for a in (q["accession"], q["prior_accession"]):
                h.add("accession", a, "the 10-K")
            card.prose(" ".join(str(c) for c in (*cd[:4], cd[6])).replace("<br>", " "), h, f"{at} hover")
            card.ledger.add(cd[7].replace("<br>", " ").replace(",", "") == " ".join(
                [cd[3].replace(": ", " "), cd[4], cd[5]]).replace(",", ""), t, card.card, f"{at} hover rates", cd[7],
                "number", "the average and quarter-end rates checked beside it")
            for cell, y in ((cd[4], fy - 1), (cd[5], fy)):
                want = f"FY{y}: " + ", ".join(f"{r:g} ({d})" for _, r, d in quarters[(y, q["currency"])])
                card.ledger.add(cell == want, t, card.card, f"{at} quarter-end rates FY{y}", cell,
                                "number", "raw.exchange_rates rows in force" if cell == want else want)
    _, body = rows_of(table)
    card.ledger.add(len(body) == len(now), t, card.card, f"{where} table rows", str(len(body)),
                    "count", "every geography part of the year")
    for q, cells in zip(now, body):
        at = f"{where} table {q['country'] or q['label']}"
        card.ledger.add(text_of(cells[0]) == (q["country"] or q["label"]), t, card.card, f"{at} name",
                        text_of(cells[0]), "count", "the part of this row")
        for i, k in enumerate(("value", *keys), start=1):
            card.cell(text_of(cells[i]), q[k], k, f"{at} {k}", "usd_m")
        last = text_of(cells[5])
        if q["local_effect"] is None:
            card.ledger.add(len(last) > 10 and "per US$" not in last, t, card.card, f"{at} reason",
                            last[:60], "not available", "a reason is printed")
        else:
            h = Pool()
            _fy_pool(h, [fy, fy - 1])
            h.add("number", q["now"], "average rate")
            h.add("number", q["then"], "average rate, year before")
            card.prose(last, h, f"{at} rates")


# ------------------------------------------------------------------ income flow
def check_income_flow(card: Card, src: Sources, period: str | None, fig, note: str) -> None:
    """The Trends card's income flow for `period` against the raw 10-K values:
    each stored node to its line, each derived node to its formula worked
    again from the raw values (the lines it names come from income_flow's
    structure, every number from the raw file), each link's amount to its
    hover and to the balance of the two nodes it joins, the counts, labels,
    hovers and the sentence."""
    from . import income_flow as inf
    t = card.ticker
    if period is None:
        card.ledger.add(fig is None or not fig.data, t, card.card, "income flow", "no period",
                        "count", "no fiscal year stored, no chart")
        return
    year = int(period.removeprefix("FY"))
    raw = src.years.get(year, {})
    flow = inf.income_flow(src.con, t, period)
    p = Pool()
    p.add("fy", year, "the fiscal year of the flow")
    for a in src.accessions:
        p.add("accession", a, "an accession of the company's filings")
    for k, v in raw.items():
        p.add("usd", v, f"raw 10-K {k} FY{year}")
        p.add("usd", -v, f"raw 10-K {k} FY{year}, negated (a loss)")
    p.add("usd", inf.TOLERANCE, "the $1m tolerance the lines must add up within")
    sankeys = [tr_ for tr_ in (fig.data if fig is not None else ()) if tr_.type == "sankey"]
    if not flow.drawn:
        card.ledger.add(not sankeys, t, card.card, "income flow", str(len(sankeys)), "count",
                        "no chart where the flow is not drawn")
        if "lines do not add up" in note and "cost_of_revenue" in raw and "gross_profit" in raw:
            p.add("usd", raw["cost_of_revenue"] + raw["gross_profit"],
                  "raw cost of revenue + gross profit")
        card.prose(note, p, "income flow reason")
        return
    s = sankeys[0] if sankeys else None
    card.ledger.add(s is not None, t, card.card, "income flow", str(len(sankeys)), "count",
                    "one Sankey where the flow is drawn")
    if s is None:
        return
    want: dict[str, float] = {}
    parts = {n.key: n.parts for n in flow.nodes}
    for cdata in s.node.customdata:
        key = cdata[4]
        if parts.get(key):
            vals = [raw.get(c) for c, _ in parts[key]]
            want[key] = (None if any(v is None for v in vals) else
                         sum(sign * v for (_, sign), v in zip(parts[key], vals)))
            label = f"raw 10-K {' '.join(('+ ' if sg > 0 else '- ') + c for c, sg in parts[key])}"
        else:
            want[key] = raw.get(key)
            label = f"raw 10-K {key} FY{year}"
        if want[key] is not None:
            p.add("usd", want[key], label)
            p.add("usd", abs(want[key]), label + ", drawn size")
    cost = sum(abs(want[n.key] or 0) for n in flow.nodes if n.role == "cost")
    inflow = sum(abs(want[n.key] or 0) for n in flow.nodes if n.role == "inflow")
    p.add("usd", cost, "the costs, summed from the raw values")
    p.add("usd", inflow, "the inflows, summed from the raw values")
    if raw.get("revenue") and raw.get("net_income") is not None:
        p.add("pct", raw["net_income"] / raw["revenue"], "raw net income / revenue")
    keys = [c[4] for c in s.node.customdata]
    card.ledger.add(len(keys) == len(flow.nodes), t, card.card, "income flow nodes",
                    str(len(keys)), "count", f"{len(flow.nodes)} nodes in income_flow")
    card.ledger.add(len(s.link.value) == len(flow.links), t, card.card, "income flow links",
                    str(len(s.link.value)), "count", f"{len(flow.links)} links in income_flow")
    for label, cdata in zip(s.node.label, s.node.customdata):
        key = cdata[4]
        w = want.get(key)
        card.value(cdata[1] * 1e6, None if w is None else abs(w), 0.5,
                   f"raw 10-K {key} FY{year}", f"income flow node {key}", "usd_m")
        card.cell(cdata[3], w, f"raw 10-K {key} FY{year}", f"income flow node {key} amount",
                  "usd_m")
        card.prose(label, p, f"income flow node {key} label")
        card.prose(cdata[2], p, f"income flow node {key} hover")
    inflows: dict[int, float] = {}
    outflows: dict[int, float] = {}
    for src_i, dst_i, v, cdata in zip(s.link.source, s.link.target, s.link.value,
                                      s.link.customdata):
        where = f"income flow link {keys[src_i]} to {keys[dst_i]}"
        card.ledger.add(v > 0, t, card.card, where, repr(v), "usd_m", "a positive amount")
        card.cell(cdata[2], v * 1e6, "the link's drawn amount", where + " hover", "usd_m")
        ok = (cdata[0] == s.node.customdata[src_i][0] and cdata[1] == s.node.customdata[dst_i][0])
        card.ledger.add(ok, t, card.card, where + " ends", f"{cdata[0]} to {cdata[1]}", "count",
                        "the hover names the two nodes the link joins")
        outflows[src_i] = outflows.get(src_i, 0.0) + v * 1e6
        inflows[dst_i] = inflows.get(dst_i, 0.0) + v * 1e6
    for i, key in enumerate(keys):
        w = want.get(key)
        i_, o_ = inflows.get(i), outflows.get(i)
        where = f"income flow balance {key}"
        if i_ is not None and o_ is not None:
            card.value(i_, o_, inf.TOLERANCE, f"outflows of {key}", where, "usd_m")
        card.value(i_ if i_ is not None else o_, None if w is None else abs(w), inf.TOLERANCE,
                   f"raw 10-K {key} FY{year}", where + " to its amount", "usd_m")
    card.prose(note, p, "income flow note")


# ------------------------------------------------------------------ one company, all companies
def raw_bars(extract_dir: Path, ticker: str) -> list[tuple[str, float, float, float, float]]:
    """(date, open, high, low, close) of every row of the raw price file."""
    path = extract_dir / "prices" / f"{ticker}.csv"
    if not path.exists():
        return []
    with path.open() as fh:
        return sorted((r["date"], *(float(r[k]) for k in ("open", "high", "low", "close")))
                      for r in csv.DictReader(fh) if r["close"])


def open_bars(extract_dir: Path, ticker: str) -> list[tuple[str, float, float, float, float]]:
    """The raw rows before the holdout: the first three quarters, cut down."""
    bars = raw_bars(extract_dir, ticker)
    return bars[:len(bars) * 3 // 4]


def replay_rule(bars, dividends: dict[str, float], bps: float = 10, says=None) -> dict | None:
    """The default rule test played again, apart from rules_backtest.py: the
    close against the mean of the last 50 closes, 10 basis points a side, a stop
    2 x ATR(14) under the fill, 1% of equity at risk, a 2% daily loss limit and a
    20% drawdown limit on $10,000, in whole cents. None with under 302 closes.
    `says` (1 in, -1 out, from the 50th close on) replaces the comparison with
    the mean for a random rule."""
    if len(bars) < 302:
        return None
    day, opens, highs, lows, closes = map(list, zip(*bars))
    true = [None] + [max(highs[i], closes[i - 1]) - min(lows[i], closes[i - 1])
                     for i in range(1, len(bars))]
    atr = [None] * len(bars)
    atr[14] = statistics.fmean(true[1:15])
    for i in range(15, len(bars)):
        atr[i] = (13 * atr[i - 1] + true[i]) / 14
    mean = [None] * 49 + [statistics.fmean(closes[i - 49:i + 1]) for i in range(49, len(bars))]

    def c(x: float) -> int:             # cents, half a cent up
        return int(x * 100 + 0.500001)

    def six(n: float) -> float:         # cut to six decimals
        return int(n * 1e6 + 1e-6) / 1e6

    def fee(amount: int) -> int:
        return c(amount / 100 * bps / 10_000)

    def most(cash: int, price: float) -> float:
        n = six(cash / 100 / (price * (1 + bps / 10_000)))
        if c(n * price) + fee(c(n * price)) > cash:
            n = six((cash - 1) / 100 / (price * (1 + bps / 10_000)))
        return n

    end = len(bars) - 1
    cash = equity = top = 1_000_000
    held = most(cash, opens[50])
    hold_in = c(held * opens[50])
    left = cash - hold_in - fee(hold_in)
    hold_top, hold_fee = cash, fee(hold_in)
    units, open_trade, wants = 0.0, None, None
    out = {"days": [], "trades": [], "refused": [], "stopped": None}
    for i in range(49, end + 1):
        before = equity
        if i > 49:
            paid = dividends.get(day[i], 0.0)
            if i > 50:
                held *= 1 + paid / closes[i]
            exit_price = reason = None
            if open_trade:
                got = c(units * paid)
                open_trade["dividends"] += got
                cash += got
                if wants:
                    exit_price, reason, open_trade["decided"] = opens[i], wants, day[i - 1]
            elif wants == "in":
                a = 2 * atr[i - 1]
                price = opens[i]
                risk, room = six(equity / 100 * 0.01 / a), most(cash, price)
                units = min(risk, room)
                value = c(units * price)
                open_trade = {"signal": day[i - 1], "close": closes[i - 1], "mean": mean[i - 1],
                              "atr": atr[i - 1], "equity": equity, "bought": day[i], "price": price,
                              "units": units, "value": value, "fee_in": fee(value), "stop": price - a,
                              "dividends": 0, "decided": None}
                cash -= value + fee(value)
            if open_trade and reason is None:
                if opens[i] <= open_trade["stop"]:
                    exit_price, reason = opens[i], "Stop, gapped open"
                elif lows[i] <= open_trade["stop"]:
                    exit_price, reason = open_trade["stop"], "Stop"
                elif i == end:
                    exit_price, reason = closes[i], "End of the test"
            if reason:
                value = c(units * exit_price)
                cash += value - fee(value)
                t = open_trade
                out["trades"].append({**t, "sold": day[i], "exit": exit_price, "reason": reason,
                                      "value_out": value, "fee_out": fee(value),
                                      "profit": value - t["value"] - t["fee_in"] - fee(value)
                                      + t["dividends"]})
                units, open_trade = 0.0, None
        equity = cash + c(units * closes[i])
        top = max(top, equity)
        hold = 1_000_000 if i == 49 else c(left / 100 + held * closes[i])
        if i == end:
            last = fee(c(held * closes[i]))
            hold, hold_fee = hold - last, hold_fee + last
        hold_top = max(hold_top, hold)
        wants, said = None, ""
        enter = closes[i] > mean[i] if says is None else says[i - 49] == 1
        if i < end and out["stopped"] is None:
            if equity <= 0.8 * top:
                out["stopped"], said = day[i], "test stopped: drawdown limit"
                wants = "Drawdown limit" if open_trade else None
            elif open_trade and not enter:
                wants, said = "Rule says leave", "sell at the next open"
            elif not open_trade and enter:
                if equity <= 0.98 * before:
                    out["refused"].append(day[i])
                    said = "entry refused: daily loss limit"
                else:
                    wants, said = "in", "buy at the next open"
        out["days"].append({"date": day[i], "equity": equity / 100, "drawdown": equity / top - 1,
                            "hold": hold / 100, "hold_drawdown": hold / hold_top - 1, "said": said,
                            "in": units > 0, "share": (equity - cash) / equity})
    out["hold_fee"] = hold_fee / 100
    return out


def check_rule_test(card: Card, src: Sources, live: str, box, equity, drawdown, ledger) -> None:
    """The 'Test this rule' section at its defaults against replay_rule."""
    t_, dollars = src.ticker, 100
    bars = open_bars(src.extract_dir, t_)
    paid = dict(src.con.execute("SELECT CAST(ex_date AS VARCHAR), sum(amount) FROM raw.dividends "
                                "WHERE symbol = ? GROUP BY ex_date", [t_]).fetchall())
    w = replay_rule(bars, paid)
    card.ledger.add((w is None) == (box is None), t_, card.card, "rule test", live[:60], "not available",
                    "a result exactly where there are 302 closes")
    if w is None or box is None:
        return
    days, trades = w["days"], w["trades"]
    final, hold = days[-1]["equity"], days[-1]["hold"]
    fees = sum(t["fee_in"] + t["fee_out"] for t in trades) / dollars
    divs = sum(t["dividends"] for t in trades) / dollars
    moves = sum(t["value_out"] - t["value"] for t in trades) / dollars
    base = Pool()
    for n, label in ((50, "the SMA's days"), (len(days), "closes"), (len(trades), "trades")):
        base.add("count", n, label)
    base.add("usd", 10_000, "starting cash")
    # Both charts, day by day.
    lines = {"Buy and hold, total return": ("hold", "hold_drawdown"), "The rule": ("equity", "drawdown")}
    for fig, k, scale, tol in ((equity, 0, 1, 0.0), (drawdown, 1, 100, 1e-9)):
        what = ("equity", "drawdown")[k]
        card.ledger.add([t.name for t in fig.data] == list(lines), t_, card.card, f"{what} traces",
                        str(len(fig.data)), "trace", "the rule and buy and hold")
        for tr in fig.data:
            who = "hold" if tr.name.startswith("Buy") else "rule"
            key = lines[tr.name][k]
            card.ledger.add(list(tr.x) == [d["date"] for d in days], t_, card.card,
                            f"{who} {what} dates", str(len(tr.x)), "date", "the raw file's dates")
            for x, y, d in zip(tr.x, tr.y, days):
                card.value(y, d[key] * scale, tol, f"replayed {key} {x}", f"{who} {what} {x}")
            if tr.customdata is not None:
                for x, cd, d in zip(tr.x, tr.customdata, days):
                    if d["said"] or cd[0]:
                        card.ledger.add(cd[0] == d["said"], t_, card.card, f"decision {x}", cd[0],
                                        "trace", d["said"] or "nothing decided")
    # The table by position.
    worst = min(days, key=lambda d: (d["drawdown"], d["date"]))
    hold_worst = min(days, key=lambda d: (d["hold_drawdown"], d["date"]))
    want = {
        "Equity at the end": ([("usd", final)], [("usd", hold)]),
        "Total return": ([("pct", final / 10_000 - 1)], [("pct", hold / 10_000 - 1)]),
        "Worst drawdown": ([("pct", worst["drawdown"]), ("date", worst["date"])],
                           [("pct", hold_worst["hold_drawdown"]), ("date", hold_worst["date"])]),
        "Costs paid": ([("usd", fees)], [("usd", w["hold_fee"])]),
        "Dividends": ([("usd", divs)], []),
        "Closes with a position": ([("count", sum(d["in"] for d in days)), ("count", len(days))], []),
        "Average share invested": ([("pct", statistics.fmean(d["share"] for d in days))], [])}
    skip: set[int] = set()
    (table,) = tables(box)
    _, body = rows_of(table)
    card.ledger.add([text_of(r[0]) for r in body] == list(want), t_, card.card, "table rows",
                    str(len(body)), "count", "the seven measures")
    for row in body:
        label = text_of(row[0])
        for cell, sources in zip(row[1:], want.get(label, ([], []))):
            pool = Pool()
            for kind, v in sources:
                pool.add(kind, v, f"replayed {label}")
            card.ledger.add(len(tokens(text_of(cell))) == len(sources), t_, card.card,
                            f"table {label}", text_of(cell), "count", "one number per figure")
            card.prose(text_of(cell), pool, f"table {label}")
            skip.add(id(cell))
    # The sentences.
    sp = Pool().extend(base)
    sp.add("date", days[0]["date"], "first close")
    sp.add("date", days[-1]["date"], "last close")
    sp.add("usd", final, "the rule's equity at the end")
    sp.add("usd", hold, "buy and hold at the end")
    card.prose(live, sp, "sentence")
    lp = Pool()
    lp.add("count", len(w["refused"]) or None, "entries refused")
    lp.add("date", w["refused"][-1] if w["refused"] else None, "last entry refused")
    lp.add("date", w["stopped"], "the close at the drawdown limit")
    limits = " ".join(text for _, text in texts(box, skip))
    card.prose(limits, lp, "limits")
    card.ledger.add(("limit refused no entry" in limits) == (not w["refused"])
                    and ("was not reached" in limits) == (w["stopped"] is None), t_, card.card,
                    "limits said", limits[:60], "not available", "what the two limits did")
    # The ledger by position.
    head, *rest = ledger
    card.prose(text_of(head), base, "ledger heading")
    if trades:
        (table,) = tables(rest[0])
        _, body = rows_of(table)
        card.ledger.add(len(body) == len(trades), t_, card.card, "ledger rows", str(len(body)), "count",
                        "one row per replayed trade")
        for n, (row, t) in enumerate(zip(body, trades), start=1):
            cells = (("number", n), ("signal", t["signal"]), ("bought", t["bought"]),
                     ("buy price", t["price"]), ("size", t["units"]), ("stop", t["stop"]),
                     ("sold", t["sold"]), ("sell price", t["exit"]), ("exit reason", None),
                     ("dividends", t["dividends"] / dollars), ("cost", (t["fee_in"] + t["fee_out"]) / dollars),
                     ("profit or loss", t["profit"] / dollars))
            for cell, (label, v) in zip(row, cells):
                if label == "exit reason":
                    card.ledger.add(text_of(cell) == t["reason"], t_, card.card, f"trade {n} {label}",
                                    text_of(cell), "trace", t["reason"])
                else:
                    card.cell(text_of(cell), v, f"replayed {label}", f"trade {n} {label}")
            tp = Pool().extend(base)
            for kind, v in (("number", t["close"]), ("number", t["mean"]), ("number", t["atr"]),
                            ("usd", t["equity"] / dollars), ("usd", t["value"] / dollars),
                            ("usd", t["fee_in"] / dollars), ("usd", t["fee_out"] / dollars),
                            ("date", t["decided"])):
                tp.add(kind, v, f"replayed trade {n}")
            for cell in row:
                card.prose(getattr(cell, "title", None) or "", tp, f"trade {n} hover")
    ap = Pool()
    for v, label in ((moves, "price changes"), (divs, "dividends"), (fees, "costs"),
                     (final - 10_000, "the change in equity")):
        ap.add("usd", v, label)
    card.prose(text_of(rest[-1]), ap, "ledger sum")


def check_chance(card: Card, src: Sources, chance, live: str, box, fig) -> None:
    """The chance test at its defaults, one setting tried. `chance` holds the
    draws the panel was made from."""
    import numpy as np
    from scipy import stats
    t_ = src.ticker
    bars = open_bars(src.extract_dir, t_)
    paid = dict(src.con.execute("SELECT CAST(ex_date AS VARCHAR), sum(amount) FROM raw.dividends "
                                "WHERE symbol = ? GROUP BY ex_date", [t_]).fetchall())

    def returns(bps: float, says=None):
        w = replay_rule(bars, paid, bps, says)
        e = np.array([d["equity"] for d in w["days"]])
        return w, np.diff(e) / e[:-1]

    w, r = returns(10)
    _, dear = returns(20)
    year = 252 ** 0.5
    sharpes, deflated, counts, shuffled = [], [], [], []
    for x, placed, bps in ((r, chance.base, 10), (dear, chance.stress, 20)):
        sr = float(x.mean() / x.std(ddof=1))
        sharpes.append(sr)
        deflated.append(float(stats.norm.cdf(sr * (len(x) - 1) ** 0.5 / (
            1 - stats.skew(x) * sr + (stats.kurtosis(x, fisher=False) - 1) / 4 * sr ** 2) ** 0.5)))
        for j in (0, 500):
            _, y = returns(bps, chance.signals[:, j])
            card.value(placed.random[j], y.mean() / y.std(ddof=1) if y.any() else 0.0, 1e-12,
                       f"replayed random rule {j}", f"random rule {j} at {bps} bps")
        counts.append(int((placed.random >= sr - 1e-12).sum()))
        shuffled.append(int((placed.shuffled >= sr - 1e-12).sum()))
    # The chart: 1,000 rules in its bars, those from the rule's line on as many
    # as the table counts, each bar the draws between its edges.
    (bar,) = fig.data
    width = bar.width / 0.92
    drawn = sorted((chance.base.random * year).tolist())
    line = sharpes[0] * year
    card.value(sum(bar.y), len(drawn), 0, "the random rules", "chance chart total")
    card.value(sum(y for y, cd in zip(bar.y, bar.customdata) if cd[1].startswith("at or above")),
               counts[0], 0, "random rules at or above the rule", "chance chart at or above")
    first = round((bar.x[0] - width / 2 - line) / width)
    for i, (x, y, cd) in enumerate(zip(bar.x, bar.y, bar.customdata)):
        low = line + (first + i) * width
        card.value(x, low + width / 2, 1e-4, "the bin's centre", f"chance bin {i}")
        near = [sum(low - e <= v < low + width - e for v in drawn) for e in (1e-9, 0.0, -1e-9)]
        card.ledger.add(min(near) <= y <= max(near), t_, card.card, f"chance bin {i} count", str(y),
                        "trace", f"{near[1]} random rules between its edges")
        bp = Pool()
        bp.add("number", low, "the bin's lower edge")
        bp.add("number", low + width, "the bin's upper edge")
        card.prose(cd[0], bp, f"chance bin {i} range")
    (mark,) = [s.x0 for s in fig.layout.shapes]
    card.value(mark, line, 1e-9, "the rule's Sharpe ratio", "chance chart line")
    lp = Pool()
    lp.add("number", line, "the rule's Sharpe ratio")
    card.prose(fig.layout.annotations[0].text, lp, "chance chart label")
    # The table by position.
    table, note = box
    _, body = rows_of(table)
    middle = [statistics.median(p.random) * year for p in (chance.base, chance.stress)]
    want = {"Cost per side": (10, 20), "Sharpe ratio, a year": [s * year for s in sharpes],
            "Middle random rule": middle, "Random rules that did as well": counts,
            "Shuffled orders in which it did as well": shuffled, "Deflated Sharpe ratio": deflated}
    card.ledger.add([text_of(row[0]) for row in body] == list(want), t_, card.card, "chance rows",
                    str(len(body)), "count", "the six measures")
    for row in body:
        label = text_of(row[0])
        for cell, v in zip(row[1:], want.get(label, (None, None))):
            pool = Pool()
            for kind in ("number", "count"):
                pool.add(kind, v, label)
                pool.add(kind, 1_000, "draws")
            pool.add("pct", v, label)
            card.prose(text_of(cell), pool, f"chance table {label}")
    tp = Pool()
    for v, label in ((len(w["trades"]), "trades"), (sum(d["in"] for d in w["days"]), "closes held"),
                     (chance.random_trades, "the middle random rule's trades"),
                     (chance.random_held, "the middle random rule's closes"), (30, "the warning's limit"),
                     (counts[0], "random rules"), (counts[1], "random rules at twice the cost"),
                     (shuffled[0], "orders"), (shuffled[1], "orders at twice the cost"),
                     (1_000, "draws"), (50, "the SMA's days")):
        tp.add("count", v, label)
        tp.add("number", v, label)
    for v in deflated:
        tp.add("pct", v, "deflated Sharpe ratio")
    tp.add("pct", 0.95, "the level")
    card.prose(text_of(note), tp, "chance note")
    card.prose(live, tp, "chance sentence")
    passes = [max(1 + a, 1 + b) / 1_001 <= 0.05 and d >= 0.95
              for a, b, d in zip(counts, shuffled, deflated)]
    says = ("cannot be told apart" not in live, "but not at twice the cost" not in live)
    card.ledger.add(says[0] == passes[0] and (not passes[0] or says[1] == passes[1]), t_, card.card,
                    "chance verdict", live[:60], "not available", f"passes at each cost: {passes}")
    card.ledger.add(("too few" in live) == (len(w["trades"]) < 30), t_, card.card, "few trades",
                    live[-60:], "not available", "the warning under 30 trades")


@dataclass
class Context:
    """What the checks of every company share: the raw 10-K values traced
    by the evaluation suite, each company's accessions, the raw Treasury
    yield, the latest raw close date and the peer model the app fits."""
    con: object
    extract_dir: Path
    values: dict
    accessions: dict
    risk_free: tuple[float, str]
    latest_close: str | None
    peer_model: pr.PeerModel

    def sources(self, ticker: str) -> Sources:
        return Sources(ticker, self.con, self.extract_dir, self.values.get(ticker, {}),
                       self.accessions.get(ticker, set()), self.risk_free, self.latest_close)


def context(con, extract_dir: Path = config.EXTRACT_DIR, raw=None, facts=None) -> Context:
    from . import evaluation as ev
    raw = raw if raw is not None else ev.load_raw(extract_dir)
    facts = facts if facts is not None else ev._facts(con)
    accessions: dict[str, set[str]] = {}
    for f in facts:
        accessions.setdefault(f["ticker"], set()).add(f["accession"])
    for t, a in con.execute("SELECT ticker, accession FROM raw.filings").fetchall():
        accessions.setdefault(t, set()).add(a)
    return Context(con, extract_dir, ev.traced_values(facts, raw), accessions,
                   ev.raw_ten_year(extract_dir), ev.raw_latest_close_date(extract_dir), pr.load(con))


def check_company(ledger: Ledger, ctx: Context, ticker: str) -> None:
    """Render the Company view of one company as the app's callbacks do and
    check every figure on it."""
    from .views import company as cv
    from .views import attribution as av
    from .views import beta as bev
    from .views import dcf as dv
    from .views import dupont as dpv
    from .views import quality as qv
    from .views import football as fv
    from .views import history as hv
    from .views import overview as ovv
    from .views import projection as pv
    from .views import residual as rv
    from .views import scenarios as sv
    from .views import terminal as tv

    con = ctx.con
    src = ctx.sources(ticker)
    years = queries.fiscal_years(con, ticker, len(src.years) + 10)    # every stored year
    ttm = queries.latest_ttm(con, ticker)
    ttm_row = latest_ttm_row(con, ticker)
    revs = queries.revisions(con, ticker, years)
    shown: dict = {}                     # the rendered cards the overview links to
    st = Card(ledger, ticker, "statements")
    for tab, _ in cv.STATEMENTS:
        tt = ttm if tab != "per_share" else None
        table = cv.statement_table(queries.statement(con, ticker, tab, years, tt), years, revs,
                                   tt.header(tab) if tt else None)
        check_statements(st, src, tab, table, years, ttm_row if tt else None, revs)
        shown.setdefault("income", table)
    name = con.execute("SELECT name FROM raw.companies WHERE ticker = ?", [ticker]).fetchone()[0]
    for basis in ("fy", "ttm"):
        table = cv.ratios_panel(con, ticker, years, name, basis)
        shown.setdefault("ratios", tables(table)[0])
        check_ratios(Card(ledger, ticker, "ratios" if basis == "fy" else "percentiles"),
                     src, table, years, ttm_row, basis, cells=basis == "fy")
    quote = watchlist.quote(con, ticker)
    shown["snapshot"] = cv.snapshot_card(queries.valuation_snapshot(con, ticker),
                                         year=quote.changes["1y"] if quote else None)
    check_snapshot(Card(ledger, ticker, "snapshot"), src, shown["snapshot"])
    inputs = val.company_inputs(con, ticker)
    peers = [p.ticker for p in ctx.peer_model.peers.get(ticker, [])]
    # A finance filer gets the residual income card instead of the DCF card
    # (views/residual.card_styles), so that is the card it is checked on.
    if inputs.is_financial:
        values, hows = rv.ri_slider_state(inputs)
        ov = rv.overrides_from_ri_sliders(values, inputs)
        panel, live = rv.ri_outputs(inputs, ov)
        pool = check_residual(Card(ledger, ticker, "residual income"), src, inputs, ov, panel,
                              live, hows)
        default, current = inputs.ri_assumptions({}), inputs.ri_assumptions(ov)
        att = (val.ri_attribution(inputs.book_equity, inputs.shares, default, current)
               if default is not None and current is not None and not inputs.ri_missing else None)
        check_attribution(Card(ledger, ticker, "waterfall"), src, att,
                          *av.ri_attribution(inputs, values), pool)
    else:
        values, hows = dv.slider_state(inputs)
        ov = dv.overrides_from_sliders(values, inputs=inputs)
        panel, live = dv.dcf_outputs(inputs, ov)
        pool = check_dcf(Card(ledger, ticker, "dcf"), src, inputs, ov, panel, live, hows)
        default, current = inputs.assumptions({}), inputs.assumptions(ov)
        att = (val.attribution(inputs.base, default, current)
               if inputs.base is not None and default is not None and current is not None else None)
        check_attribution(Card(ledger, ticker, "waterfall"), src, att,
                          *av.dcf_attribution(inputs, values, False, True), pool)
        box, tfig, tnote = sv.dcf_scenarios(inputs, ov)
        check_scenarios(Card(ledger, ticker, "scenarios"), src, inputs, ov, box, tfig, tnote, pool)
        from .views import simulation as simv
        check_simulation(Card(ledger, ticker, "simulation"), src, inputs, ov,
                         *simv.dcf_simulation(inputs, ov), pool)
        ffig, detail = fv.football(con, inputs, ov, peers)
        check_football(Card(ledger, ticker, "football field"), src, inputs, ov, peers,
                       ffig if peers else None, detail, pool)
        for adjusted in (False, True):
            bbox, bfig, bstyle = bev.beta_block(inputs, ov, adjusted)
            check_beta(Card(ledger, ticker, "beta"), src, inputs, ov, adjusted, bbox, bfig, bstyle,
                       pool)
        tbox, tfig = tv.terminal_block(con, inputs, ov, peers)
        check_terminal(Card(ledger, ticker, "terminal value"), src, inputs, ov, peers, tbox, tfig, pool)
        for view in ("rate_growth", "growth_margin"):
            sfig, note = dv.dcf_surface(inputs, ov, view)
            check_surface(Card(ledger, ticker, "dcf 3d view"), src, inputs, ov, view, sfig, note, pool)
        from .views import credit as crv
        check_credit(Card(ledger, ticker, "credit"), src, inputs,
                     *crv.credit_block(con, inputs, False), pool)
        from .views import economic_profit as epv
        check_growth(Card(ledger, ticker, "growth check"), src, inputs, ov,
                     epv.growth_block(con, inputs, ov), pool)
        body, pfig = pv.projection_outputs(inputs, pj.company_rows(con, ticker), ov)
        check_projection(Card(ledger, ticker, "projection"), src, inputs, ov, body, pfig, pool)
    from .views import trends as trv
    from .views import income_flow as ifv
    ffig_, fstyle, fnote, _ = ifv.flow_panel(con, ticker, None, True)
    fperiod = next((p for p in trends_mod.bridge_periods(con, ticker) if p != "TTM"), None)
    check_income_flow(Card(ledger, ticker, "income flow"), src, fperiod,
                      ffig_ if fstyle != {"display": "none"} else None, fnote)
    from .views import segments as sgv
    # Each axis the company has; with none, the card's empty state on the first.
    for axis in sgm.axes_of(con, ticker) or ["segment"]:
        sfig, sstyle, stext, stable = sgv.segment_panel(con, ticker, axis, True)
        check_segments(Card(ledger, ticker, "segments"), src, axis, sfig, sstyle, stext, stable)
    # The exchange rate block opens on the latest year with a split; then every other.
    fx_rows = _currency_rows(con, ticker)
    first = sgv.fx_panel(con, ticker, "geography", None, True)
    check_currency(Card(ledger, ticker, "exchange rate"), src, *first, fx_rows)
    for o in first[1][1:]:
        check_currency(Card(ledger, ticker, "exchange rate"), src,
                       *sgv.fx_panel(con, ticker, "geography", o["value"], True), fx_rows)
    check_segment_profit(Card(ledger, ticker, "segments"), src, *sgv.profit_panel(con, ticker, True))
    *qfigs, qnote = trv.quarter_panel(con, ticker, True)
    check_quarters(Card(ledger, ticker, "quarterly trends"), con, qfigs, qnote)
    dfig, datt, deq, dtable = dpv.dupont_panel(con, ticker, True)
    check_dupont(Card(ledger, ticker, "dupont"), src, dfig, datt, deq, dtable)
    shown["dupont"] = dtable
    check_quality(Card(ledger, ticker, "quality"), src, *qv.quality_panel(con, ticker))
    from .views import working_capital as wcv
    check_working_capital(Card(ledger, ticker, "working capital"), src,
                          *wcv.working_capital_panel(con, ticker, True))
    from .views import capital_allocation as cav
    check_capital_allocation(Card(ledger, ticker, "capital allocation"), src,
                             *cav.capital_allocation_panel(con, ticker, True))
    from .views import economic_profit as epv
    efig, shown["ep"] = epv.economic_profit_panel(con, ticker, True)
    check_economic_profit(Card(ledger, ticker, "economic profit"), src, efig, shown["ep"])
    for multiple, _ in mh.MULTIPLES:
        fig, text = hv.history_panel(con, ticker, multiple, True)
        text = text_of(text)             # a sentence, or the empty state
        check_history(Card(ledger, ticker, "valuation history"), src, multiple, fig, text)
        shown.setdefault("history", text)
    overview = Card(ledger, ticker, "overview")
    company = next(c for c in queries.companies(con) if c["ticker"] == ticker)
    check_overview(overview, src, ovv.head(con, company), ovv.stored_tiles(con, ticker),
                   ovv.value_tile(inputs, ov), shown, inputs, panel)
    # Each slider moved one step up in turn, as the app reads it.
    for i, spec in enumerate(val.RI_SPECS if inputs.is_financial else val.SPECS):
        if values[i] is None:
            continue
        there = [*values]
        up = values[i] + spec.step * spec.scale
        there[i] = up if up <= spec.high * spec.scale else values[i] - spec.step * spec.scale
        if inputs.is_financial:
            o = rv.overrides_from_ri_sliders(there, inputs)
            moved = rv.ri_outputs(inputs, o)[0]
        else:
            o = dv.overrides_from_sliders(there, inputs=inputs)
            moved = dv.dcf_outputs(inputs, o)[0]
        check_overview_value(overview, src, ovv.value_tile(inputs, o), inputs, moved, o)
    from .views import rules_backtest as rbv
    check_rule_test(Card(ledger, ticker, "rule test"), src, *rbv.rule_test_panel(con, ticker))
    from .views import chance as chv
    kept = chv.chance_of(con, ticker, rbv.rb.DEFAULT_RULE, rbv.rb.Settings(), rbv.rb.DEFAULT_PERIOD)
    if kept[1] is not None:
        check_chance(Card(ledger, ticker, "chance test"), src, kept[1],
                     *chv.chance_panel(con, ticker, of=lambda *_: kept))


def run(con, extract_dir: Path = config.EXTRACT_DIR, tickers: list[str] | None = None,
        raw=None, facts=None) -> Ledger:
    """Check the Company view of every company (or `tickers`)."""
    return run_context(context(con, extract_dir, raw, facts), tickers)


def run_context(ctx: Context, tickers: list[str] | None = None) -> Ledger:
    ledger = Ledger()
    for t in tickers or [r[0] for r in ctx.con.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall()]:
        check_company(ledger, ctx, t)
    return ledger


def report(s: dict) -> str:
    lines = [f"Company view figures traced to their source: {s['passed']:,} of {s['checked']:,} "
             f"({(s['pass_rate'] or 0):.2%}) over {s['companies']} companies"]
    for k, v in s["by_card"].items():
        lines.append(f"  {k}: {v['passed']:,} of {v['checked']:,}")
    lines.append("By printed format:")
    for k, v in s["by_format"].items():
        lines.append(f"  {k}: {v['passed']:,} of {v['checked']:,}")
    if s["failures"]:
        lines.append(f"Failures (first {len(s['failures'])}):")
        for f in s["failures"]:
            lines.append(f"  {f['ticker']} | {f['card']} | {f['where']} | {f['printed']} | {f['reason']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Trace every figure of the Company view to its source")
    ap.add_argument("--tickers", nargs="*", help="only these companies (default: all)")
    ap.add_argument("--screener", action="store_true",
                    help="trace the Screener, its scatter and the Compare tab instead (screener_trace.py)")
    ap.add_argument("--out", type=Path, help="write the full result as JSON here")
    ap.add_argument("--max-failures", type=int, default=60)
    args = ap.parse_args(argv)
    from .evaluation import EVAL_TODAY
    from .warehouse import build
    con = build(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    t0 = time.perf_counter()
    if args.screener:
        from . import screener_trace
        result = screener_trace.run(context(con))
        text = screener_trace.report(result.summary(args.max_failures))
    else:
        result = run(con, tickers=args.tickers)
        text = report(result.summary(args.max_failures))
    print(text)
    print(f"Time: {time.perf_counter() - t0:.1f} s")
    s = result.summary(10 ** 6)
    if args.out:
        args.out.write_text(json.dumps(s, indent=2, default=str) + "\n")
    if s["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
