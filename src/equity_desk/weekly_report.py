"""A report over one week: three readers, a skeptic and the ideas of the week.

  1. Three readers, each in its own room (weekly_inputs.py), write sentences:
       price         what each symbol of the watchlist returned over the week,
                     with dividends, and its volatility and deepest drawdown
                     over the year to then (risk.py)
       fundamentals  revenue, operating income and net income of every 10-K and
                     10-Q filed in the week, against a year earlier
       macro         the Treasury curve and its change over the week, and the
                     rates, growth and inflation that became known in the week
     A reader also says what it does not have, and may point up or down:
       price         up or down when the week moved a symbol by 1% or more
       fundamentals  up when revenue and net income are both above a year
                     earlier, down when both are below
       macro         on the market: down when the 10-year yield rose by 0.10
                     points or more (later cash flows are worth less), up when
                     it fell by as much
  2. The skeptic sees their sentences and the week's records of the rule log, and
     lists objections in a fixed order: small samples, stale data, missing
     data, two readers pointing in opposite directions (price against the filing
     of the same company; SPY against the market), ideas that fail at twice the
     cost, ideas not told apart from chance.
  3. The ideas run in the week (rule_loop.py, holdout.RuleLog), each with the
     same five lines whether it survived or was dropped.

These are written rules over stored figures; no model is needed. Every sentence
with a figure ends in a citation: an accession number, a series or a stored
run. `faults` passes each one through the assistant's source check
(assistant.check_answer), and a report with a fault is neither stored nor shown.
With --reword a local Ollama model may put a reader's sentence in other words.
The rewording is kept beside the original, and thrown away when a number, a
citation or a word of direction differs.

A stored week is a JSON file without a build time, so the same week built again
from the same data is the same file (--check does that for every stored week).
It holds the week's records of the rule log, because that log is the user's own file.

Run:  python -m equity_desk.weekly_report                    (this week)
      python -m equity_desk.weekly_report --week 2024-W18
      python -m equity_desk.weekly_report --check            (rebuild and compare)
then open http://127.0.0.1:8050/weekly in the app.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import assistant as asst
from . import config, risk
from . import rule_loop as loop
from .macro import CURRENCIES
from .queries import NOT_AVAILABLE, fmt
from .watchlist import months_back
from .weekly_inputs import FILINGS, MACRO, PRICE, Week, room

NOTICE = ("This is a study on past prices and published figures. It is not financial advice, and it says "
          "nothing about what comes next.")
DEFAULT_SYMBOLS = (*config.FIXTURE_COMPANIES, *config.ETFS, *config.CRYPTO)
PRICE_MOVE = 0.01             # a week's return from which the price reader points
YIELD_MOVE = 0.10             # points of the 10-year yield from which the macro reader does
MARKET, MARKET_FUND = "the market", "SPY"
SAID, STALE, MISSING = "said", "stale", "missing"
TITLES = {PRICE: "Price", FILINGS: "Fundamentals", MACRO: "Macro"}
SEES = {PRICE: "Sees only the closes of the watchlist before their sealed part.",
        FILINGS: "Sees only the figures of 10-Ks and 10-Qs.",
        MACRO: "Sees only Treasury yields and the G10 rates, growth and inflation."}
LINES = (("revenue", "revenue"), ("operating_income", "operating income"), ("net_income", "net income"))


class ReportError(ValueError):
    """The report holds a figure its source does not, or wording it may not use."""


# ------------------------------------------------------------------ sentences and sources

@dataclass(frozen=True)
class Statement:
    text: str                     # with its citations, such as [F1, F2]
    subject: str = ""             # a symbol, the market, or a series
    state: str = SAID             # or stale, missing
    points: int = 0               # 1 up, -1 down, 0 neither
    clause: str = ""              # what the skeptic repeats: why it points, or what is lacking
    few: str = ""                 # a sample too small, in words
    lacks: tuple[str, ...] = ()   # lines this statement should have and has not


@dataclass(frozen=True)
class Reading:
    reader: str
    statements: tuple[Statement, ...]
    nothing: str = ""             # said instead when there is nothing of this week


def cited(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"F\d+", " ".join(re.findall(r"\[[^\]]*\]", text)))))


def bracket(ids: Sequence[str]) -> str:
    return f"[{', '.join(dict.fromkeys(ids))}]"


class Cites:
    """The sources of one part, numbered from `first`. A source's numbers are
    those of its `text`, which is written from the stored rows."""

    def __init__(self, first: int):
        self.first, self.sources = first, []

    def add(self, kind: str, cite: str, text: str, url: str | None = None) -> str:
        for s in self.sources:
            if (s["cite"], s["text"]) == (cite, text):
                return s["id"]
        self.sources.append({"id": f"F{self.first + len(self.sources)}", "kind": kind, "cite": cite,
                             "text": text, "url": url})
        return self.sources[-1]["id"]


def _names(items: Sequence[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _moved(x: float, shown: str) -> str:
    """'rose 1.2%', from the change and its size as shown."""
    if not re.search(r"[1-9]", shown):
        return "did not change"
    return f"{'rose' if x > 0 else 'fell'} {shown}"


# ------------------------------------------------------------------ the price reader

def price_reader(own, week: Week, symbols: Sequence[str], first: int) -> tuple[Reading, list[dict]]:
    cites, said, without = Cites(first), [], {}
    history = {r[0]: r[1:] for r in own.execute(
        "SELECT symbol, asset_class, open_through, last_stored, source_url FROM history").fetchall()}
    for s in symbols:
        if s not in history:
            without.setdefault(("none", None), []).append(s)
            continue
        kind, open_to, newest, url = history[s]
        closes = own.execute(f"SELECT date, total_return_index FROM {risk.TABLE} WHERE symbol = ? "
                             "ORDER BY date", [s]).fetchall()
        before = [c for c in closes if c[0] < week.start]
        during = [c for c in closes if c[0] >= week.start]
        if not during or not before:
            why = ("old", newest) if newest < week.start else (
                "sealed" if open_to is None or open_to < week.start else "first", None)
            without.setdefault(why, []).append(s)
            continue
        (d0, i0), (d1, i1) = before[-1], during[-1]
        change = i1 / i0 - 1
        moved = _moved(change, f"{abs(change):.1%}")
        w = risk.Window("1y", "1 year", months_back(d1, 12), d1)
        vol = risk.volatilities(own, [s], w)[s]
        few = ""
        if vol.value is None:
            year = (f"its {vol.returns} daily returns stored by then are too few for a volatility or a "
                    f"drawdown, which need {risk.MIN_RETURNS}")
            few = f"{s} has {vol.returns} daily returns, and {risk.MIN_RETURNS} are needed"
        else:
            deepest = abs(risk.worst_drawdown(own, s, w).depth)
            year = (f"over the year to then its volatility was {vol.value:.1%} a year and its deepest "
                    f"drawdown {deepest:.1%}")
        at = cites.add("series", f"series {risk.TABLE}, {s} (Yahoo Finance daily closes)",
                       f"{s}, total return index {i0:.4f} on {d0} and {i1:.4f} on {d1}, {moved}; {year}",
                       url)
        cut = ", the last before its sealed part" if open_to == d1 and newest > d1 else ""
        said.append(Statement(
            f"{s} {moved} over the week{'' if kind == 'crypto' else ' with dividends reinvested'}, from the "
            f"close of {d0} to the close of {d1}{cut}; {year} [{at}].", s, few=few, clause=f"{s} {moved} over the week",
            points=0 if abs(change) < PRICE_MOVE else 1 if change > 0 else -1))
    for (why, day), group in without.items():
        names = _names(group)
        if why == "old":
            at = cites.add("series", f"series raw.prices, {', '.join(group)} (Yahoo Finance daily closes)",
                           f"newest stored close: {day}")
            said.append(Statement(f"No close of this week is stored for {names}; the newest is of {day} [{at}].",
                                  names, STALE, clause=f"the newest close of {names} is of {day}, before the "
                                                       "week began"))
            continue
        text, clause = {
            "sealed": (f"The closes of {names} this week are in the sealed part of their history, so they "
                       "were not read.", f"the week's closes of {names} are sealed and were not read"),
            "first": (f"{names} has no earlier close to measure this week from.",
                      f"{names} has no close from before the week"),
            "none": (f"No close is stored for {names}.", f"no close is stored for {names}")}[why]
        said.append(Statement(text, names, MISSING, clause=clause))
    return Reading(PRICE, tuple(said), "The watchlist is empty, so there is no price to read."), cites.sources


# ------------------------------------------------------------------ the fundamentals reader

FILED = """
WITH latest AS (      -- the newest period of each filing of the week: a 10-K's year, a 10-Q's quarter
    SELECT *, max(period_end) OVER (PARTITION BY ticker, accession) AS newest
    FROM figures
    WHERE filed BETWEEN $start AND $end
      AND basis = CASE WHEN form LIKE '10-K%' THEN 'year' ELSE 'quarter' END
),
earlier AS (          -- each figure as last known by the week's end
    SELECT * FROM figures
    QUALIFY row_number() OVER (PARTITION BY ticker, basis, concept, fiscal_year, fiscal_quarter
                               ORDER BY known_from DESC, filed DESC) = 1
)
SELECT l.ticker, c.name, l.accession, l.form, l.filed, l.period_end, l.concept, l.value,
       e.value, e.accession, e.period_end, f.url, e.form, g.url
FROM latest l
JOIN companies c ON c.ticker = l.ticker
LEFT JOIN earlier e ON e.ticker = l.ticker AND e.basis = l.basis AND e.concept = l.concept
     AND e.fiscal_year = l.fiscal_year - 1 AND e.fiscal_quarter IS NOT DISTINCT FROM l.fiscal_quarter
LEFT JOIN filings f ON f.ticker = l.ticker AND f.accession = l.accession
LEFT JOIN filings g ON g.ticker = e.ticker AND g.accession = e.accession
WHERE l.period_end = l.newest
QUALIFY row_number() OVER (PARTITION BY l.ticker, l.accession, l.concept ORDER BY l.known_from DESC) = 1
ORDER BY l.filed, l.ticker, l.accession, l.concept
"""


def _against(label: str, now: float | None, then: float | None) -> str:
    """'revenue $11,300m, up 2.9% from $10,980m a year earlier'. A change from or
    to a loss has no percentage."""
    if now is None:
        return f"{label} {NOT_AVAILABLE}"
    shown = f"{label} {fmt(now, 'usd')}"
    if then is None:
        return f"{shown} (the year before {NOT_AVAILABLE})"
    if now <= 0 or then <= 0:
        return f"{shown} against {fmt(then, 'usd')}"
    change = now / then - 1
    if f"{abs(change):.1%}" == "0.0%":
        return f"{shown}, level with {fmt(then, 'usd')}"
    return f"{shown}, {'up' if change > 0 else 'down'} {abs(change):.1%} from {fmt(then, 'usd')}"


def filings_reader(own, week: Week, symbols: Sequence[str], first: int) -> tuple[Reading, list[dict]]:
    cites, said, filings = Cites(first), [], {}
    for r in own.execute(FILED, {"start": week.start, "end": week.end}).fetchall():
        filings.setdefault((r[0], r[2]), []).append(r)
    for (ticker, accession), rows in filings.items():
        _, name, _, form, filed, period = rows[0][:6]
        by = {r[6]: r for r in rows}
        now = {k: by[k][7] if k in by else None for k, _ in LINES}
        then = {k: by[k][8] if k in by else None for k, _ in LINES}
        if not any(v is not None for v in now.values()):
            continue
        company = f"{asst.display_name(name)} ({ticker})"
        span = "fiscal year" if form.startswith("10-K") else "quarter"
        parts = [_against(label, now[k], then[k]) for k, label in LINES]
        ids = [cites.add("accession", f"{form} {accession}", f"{company}, filed {filed}, {span} ended "
                         f"{period}: {'; '.join(parts)}", rows[0][11])]
        old: dict[str, list] = {}
        for k, label in LINES:
            if then[k] is not None and by[k][9] != accession:
                old.setdefault((by[k][9], by[k][10], by[k][12], by[k][13]), []).append(f"{label} {fmt(then[k], 'usd')}")
        ids += [cites.add("accession", f"{kind} {acc}", f"{company}, {span} ended {end}: {'; '.join(v)}", url)
                for (acc, end, kind, url), v in old.items()]
        ups = [None if now[k] is None or then[k] is None else now[k] - then[k]
               for k in ("revenue", "net_income")]
        points = 0 if None in ups else 1 if min(ups) > 0 else -1 if max(ups) < 0 else 0
        side = "above" if points > 0 else "below"
        said.append(Statement(
            f"{company}, {form} filed {filed} for the {span} ended {period}, with changes from a year "
            f"earlier: {'; '.join(parts)} {bracket(ids)}.", ticker, points=points,
            clause=f"its filing shows revenue and net income both {side} a year earlier" if points else "",
            lacks=tuple([label for k, label in LINES if now[k] is None]
                        + [f"{label} a year earlier" for k, label in LINES
                           if now[k] is not None and then[k] is None])))
    return Reading(FILINGS, tuple(said), "No stored 10-K or 10-Q was filed in this week."), cites.sources


# ------------------------------------------------------------------ the macro reader

CURVE = (("3 Mo", "3 months"), ("2 Yr", "2 years"), ("10 Yr", "10 years"))


def _curve(own, week: Week, cites: Cites) -> Statement:
    days: dict[date, dict[str, float]] = {}
    for d, tenor, y in own.execute("SELECT date, tenor, yield_pct FROM yields WHERE yield_pct IS NOT NULL "
                                   "AND tenor IN ('3 Mo', '2 Yr', '10 Yr') ORDER BY date").fetchall():
        days.setdefault(d, {})[tenor] = y
    whole = [d for d, v in days.items() if len(v) == len(CURVE)]
    if not whole:
        return Statement("No Treasury curve is stored.", "Treasury curve", MISSING,
                         clause="no Treasury curve is stored")
    day, before = whole[-1], [d for d in whole if d < week.start]
    series = "series raw.treasury_yields (US Treasury daily par yield curve)"
    if day < week.start:
        at = cites.add("series", series, f"newest stored curve: {day}")
        return Statement(f"No Treasury curve of this week is stored; the newest is of {day} [{at}].",
                         "Treasury curve", STALE,
                         clause=f"the newest Treasury curve is of {day}, before the week began")
    now = days[day]
    levels = _names([f"{now[k]:.2f}% for {label}" for k, label in CURVE])
    gap = round(now["10 Yr"] - now["2 Yr"], 2)
    shape = (f"the 10-year yield was {abs(gap):.2f} points {'above' if gap > 0 else 'below'} the 2-year one"
             if gap else "the 10-year and the 2-year yield were equal")
    moved, points, clause = "", 0, ""
    if before:
        change = round(now["10 Yr"] - days[before[-1]]["10 Yr"], 2)
        said = _moved(change, f"{abs(change):.2f} points")
        moved = f"; since {before[-1]} the 10-year yield {said}"
        if abs(change) >= YIELD_MOVE:
            points = -1 if change > 0 else 1
            clause = (f"the 10-year Treasury yield {said}, which {'lowers' if change > 0 else 'raises'} what "
                      "later cash flows are worth today")
    at = cites.add("series", series, f"{day}: {levels}; {shape}{moved}")
    return Statement(f"On {day} the Treasury curve stood at {levels}; {shape}{moved} [{at}].", MARKET,
                     points=points, clause=clause)


def _period(frequency: str, end: date) -> str:
    return f"{'the quarter to ' if frequency == 'Q' else ''}{end:%B %Y}"


def macro_reader(own, week: Week, symbols: Sequence[str], first: int) -> tuple[Reading, list[dict]]:
    cites = Cites(first)
    said, old = [_curve(own, week, cites)], []
    concepts = {c: (label, unit, {"M": months, "Q": quarterly if quarterly is not None else months})
                for c, label, unit, months, quarterly in own.execute(
                    "SELECT concept, label, unit, max_age_months, max_age_months_quarterly FROM concepts "
                    "WHERE concept <> 'fx'").fetchall()}
    held: dict[tuple[str, str], list] = {}
    for r in own.execute("SELECT currency, concept, provider, series_id, frequency, period_end, value, "
                         "known_from FROM series WHERE concept <> 'fx' ORDER BY period_end DESC, "
                         "known_from DESC").fetchall():
        held.setdefault((r[1], r[0]), []).append(r[2:])
    for concept, (label, unit, oldest) in concepts.items():
        for currency, country in CURRENCIES.items():
            rows = held.get((concept, currency))
            what = f"{country}, {label if label[:2].isupper() else label[0].lower() + label[1:]}"
            if not rows:
                old.append(Statement(f"{what}: no value was known.", what, MISSING,
                                     clause=f"no value of {what} was known"))
                continue
            provider, series, frequency, end, value, known = rows[0]
            earlier = next((r for r in rows[1:] if r[3] < end), None)
            per, cite = _period(frequency, end), f"series {provider} {series}"
            # Full months between the end of the period and the week's last day.
            age = (week.end.year - end.year) * 12 + week.end.month - end.month
            if age > oldest[frequency]:
                at = cites.add("series", cite, f"{what}: newest value known is for {per}")
                old.append(Statement(f"{what}: no current value; the newest known is for {per} [{at}].", what,
                                     STALE, clause=f"{what} ({per})"))
            elif known >= week.start:
                before = (f"; for {_period(earlier[2], earlier[3])} it is {earlier[4]:.2f}{unit}"
                          if earlier else "")
                found = f"{value:.2f}{unit} for {per}, known from {known}{before}"
                at = cites.add("series", cite, f"{what}: {found}")
                said.append(Statement(f"{what}: {found} [{at}].", what))
    return Reading(MACRO, tuple(said + old)), cites.sources


READERS = {PRICE: price_reader, FILINGS: filings_reader, MACRO: macro_reader}


# ------------------------------------------------------------------ the week's ideas

# The rule log's words, and the ones this report uses for them.
NEUTRAL = (("no better than buy and hold", "no better than holding"), ("buy and hold", "holding throughout"),
           ("purchases are", "entries are"), ("under the purchase", "under the entry price"),
           ("sold by the stop", "closed by the stop"), ("bought", "opened"), ("buy when", "enter when"),
           ("sell when", "leave when"), ("buy condition", "entry condition"),
           ("sell condition", "exit condition"))


def neutral(text: str) -> str:
    for old, new in NEUTRAL:
        text = re.sub(old, lambda m, new=new: new[0].upper() + new[1:] if m[0][0].isupper() else new, text,
                      flags=re.I)
    return text


def ideas_of(log, week: Week) -> list[dict]:
    """The rule log's records of the ideas started in the week, in the order they were run."""
    return sorted((d for d in log.ideas() if week.start.isoformat() <= d["started_at"][:10]
                   <= week.end.isoformat()), key=lambda d: d["id"])


def _count(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _usd(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.2f}"


def run_source(d: dict) -> tuple[str, str]:
    """(citation, what the stored run says), from the record's own fields."""
    idea = loop.Idea.read(d)
    told = [f"idea {idea.id} on {idea.symbol}, {_count(len(idea.versions), 'version')}, {idea.status}"]
    for v in idea.versions:
        told.append(f"version {v.number}: {v.sentence}; {_count(v.trades, 'trade')}, {_usd(v.final)} against "
                    f"{_usd(v.hold_final)}, {_count(v.trials, 'setting')} tried")
        told += [f"changed: {v.change.old} to {v.change.new}"] if v.change else []
        told += [c.text for c in v.checks]
    return f"stored run: rule log, idea {idea.id} on {idea.symbol}, {idea.started_at[:10]}", neutral(". ".join(told))


def idea_card(d: dict, at: str) -> dict:
    """The same five lines for every idea, surviving or dropped."""
    idea = loop.Idea.read(d)
    fate = {loop.SURVIVING: "surviving", loop.DROPPED: "dropped"}.get(idea.status, "not finished")
    card = {"id": idea.id, "symbol": idea.symbol, "fate": fate, "lines": []}
    if not idea.versions:
        card["lines"].append(["Written", ["No version of it is stored."]])
        return card
    last, written = idea.versions[-1], neutral(idea.versions[0].sentence).rstrip(".")
    changes = [f"For '{neutral(loop.LABELS[v.change.check]).lower()}' the {neutral(v.change.where)} went from "
               f"'{neutral(v.change.old)}' to '{neutral(v.change.new)}' [{at}]."
               for v in idea.versions if v.change]
    if idea.status == loop.SURVIVING:
        ended = f"None: version {last.number} failed none of the five checks [{at}]."
    elif idea.ended_by:
        check = next(c for c in last.checks if c.key == idea.ended_by)
        ended = f"{neutral(loop.LABELS[check.key])}: {cite_each(neutral(check.text), at)}"
    else:
        ended = "None yet: the run did not finish."
    card["lines"] = [
        ["Written", [f"{written[0].upper()}{written[1:]} [{at}]."]],
        ["Versions tried", [f"{_count(len(idea.versions), 'version')}; {_count(last.trials, 'setting')} tried on "
                            f"{idea.symbol} by then [{at}]."]],
        ["What the critic changed", changes or ["Nothing."]],
        ["Last version", [f"{_count(last.trades, 'trade')}; it ended at {_usd(last.final)}, holding throughout at "
                          f"{_usd(last.hold_final)}, both after costs [{at}]."]],
        ["The check that ended it", [ended]]]
    return card


def cite_each(text: str, at: str) -> str:
    """The citation at the end of every sentence."""
    return " ".join(f"{s.rstrip('.')} [{at}]." for s in asst.answer_sentences(text))


# ------------------------------------------------------------------ the skeptic

def skeptic(readings: Sequence[Reading], runs: Sequence[tuple[dict, str]]) -> list[dict]:
    """The objections, in order. It is given the readers' statements and the
    week's stored runs with their citations, and nothing to look anything up in."""
    out: list[dict] = []
    by = {r.reader: r.statements for r in readings}

    def object_(kind: str, text: str, ids: Sequence[str] = ()) -> None:
        text = text[0].upper() + text[1:]
        out.append({"kind": kind, "text": f"{text} {bracket(ids)}." if ids else f"{text}."})

    ideas = [(loop.Idea.read(d), at) for d, at in runs]
    last = [(f"Idea {i.id} on {i.symbol}, version {i.versions[-1].number}",
             {c.key: c for c in i.versions[-1].failures}, at) for i, at in ideas if i.versions]

    def results(kind: str, key: str) -> None:
        for name, failed, at in last:
            if key in failed:
                found = neutral(failed[key].text).rstrip(".")
                object_(kind, f"{name}: {found[0].lower()}{found[1:]}", [at])

    for r in readings:
        for s in r.statements:
            if s.few:
                object_("Small sample", s.few, cited(s.text))
    results("Small sample", loop.TRADES)
    for r in readings:
        stale = [s for s in r.statements if s.state == STALE]
        series = [s for s in stale if r.reader == MACRO and s.subject != "Treasury curve"]
        for s in stale:
            if s not in series:
                object_("Stale data", s.clause, cited(s.text))
        if series:
            object_("Stale data", f"too old to use, with the newest period known: {'; '.join(s.clause for s in series)}",
                    [i for s in series for i in cited(s.text)])
    for r in readings:
        for s in r.statements:
            if s.state == MISSING:
                object_("Missing data", s.clause, cited(s.text))
        lacking: dict[str, list[Statement]] = {}
        for s in r.statements:
            for what in s.lacks:
                lacking.setdefault(what, []).append(s)
        for what, group in lacking.items():
            object_("Missing data", f"no {what} is stored for the filing of {_names([s.subject for s in group])}",
                    [cited(s.text)[0] for s in group])
    for p in by.get(PRICE, ()):
        others = [s for s in by.get(FILINGS, ()) if s.subject == p.subject]
        if p.subject == MARKET_FUND:
            others += [s for s in by.get(MACRO, ()) if s.subject == MARKET]
        for s in others:
            if p.points * s.points < 0:
                object_("Readers disagree", f"{p.clause}, while {s.clause}", [*cited(p.text), *cited(s.text)])
    results("Fails at twice the cost", loop.COST)
    results("Not told apart from chance", loop.CHANCE)
    return out


# ------------------------------------------------------------------ the report

def build(con, week: Week, symbols: Sequence[str], ideas: Sequence[dict]) -> dict:
    """The report of one week. Raises ReportError when its own check fails."""
    sources: list[dict] = []
    readings = []
    for key, read in READERS.items():
        own = room(con, key, week, symbols)
        try:
            reading, found = read(own, week, tuple(symbols), len(sources) + 1)
        finally:
            own.close()
        readings.append(reading)
        sources += found
    cites = Cites(len(sources) + 1)
    runs = [(d, cites.add("run", *run_source(d))) for d in ideas]
    summary = "No idea was run in this week."
    if ideas:
        versions = sum(len(d["versions"]) for d in ideas)
        fates = Counter(d["status"] for d in ideas)
        open_ = len(ideas) - fates[loop.SURVIVING] - fates[loop.DROPPED]
        told = (f"{_count(len(ideas), 'idea')} in {_count(versions, 'version')}: {fates[loop.SURVIVING]} "
                f"surviving, {fates[loop.DROPPED]} dropped{f', {open_} not finished' if open_ else ''}")
        at = cites.add("run", f"stored runs: rule log, {week.start} to {week.end}", told)
        summary = f"{told} [{at}]."
    sources += cites.sources
    report = {
        "week": week.key, "start": week.start.isoformat(), "end": week.end.isoformat(),
        "symbols": list(symbols), "notice": NOTICE,
        "readers": [{"key": r.reader, "nothing": "" if r.statements else r.nothing,
                     "statements": [{"text": s.text, "state": s.state} for s in r.statements]}
                    for r in readings],
        "objections": skeptic(readings, runs),
        "ideas": {"summary": summary, "cards": [idea_card(d, at) for d, at in runs]},
        "sources": sources, "runs": list(ideas)}
    demand(report)
    return report


# ------------------------------------------------------------------ the check

WORDING = re.compile(
    r"\b(?:buy|buys|buying|bought|sell|sells|selling|sold|purchases?|price targets?|target prices?|"
    r"(?:hit|win|success) rates?|recommend\w*|undervalued|overvalued|should|will)\b", re.I)


def sentences(report: dict) -> list[str]:
    """Every sentence the report makes, in the page's order."""
    out = [report["notice"]]
    for r in report["readers"]:
        out += [r["nothing"]] if r["nothing"] else []
        out += [t for s in r["statements"] for t in (s["text"], s.get("reworded")) if t]
    out += [o["text"] for o in report["objections"]] + [report["ideas"]["summary"]]
    return out + [t for c in report["ideas"]["cards"] for _, lines in c["lines"] for t in lines]


def check_sources(sources: Sequence[dict]) -> list[asst.Source]:
    """In the assistant's own form, for its check."""
    return [asst.Source(s["id"], s["kind"], "", "", s["cite"], s["cite"], s["text"], s["url"],
                        asst.numbers_in(s["text"]), []) for s in sources]


# A figure as written: a whole date, or a number with its sign, dollar and unit.
FIGURE = re.compile(r"\d{4}-\d{2}-\d{2}|-?\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:%|m\b)?")


def figures(text: str) -> list[str]:
    return FIGURE.findall(asst._NAMES_WITH_DIGITS.sub(" ", re.sub(r"\[[^\]]*\]", " ", text)))


def text_faults(text: str, sources: list[asst.Source]) -> list[str]:
    """A sentence with a figure or a citation must pass the assistant's source
    check; one with neither ('No idea was run') has nothing to check. That check
    compares bare numbers, so the 04 of a date would vouch for 4.0%: here each
    figure must also stand in a cited source as it is written."""
    by_id, out = {s.id: s for s in sources}, []
    for s in asst.answer_sentences(text):
        if not cited(s) and not figures(s):
            continue
        out += [f"{p} ({s[:60]})" for p in asst.check_answer(s, sources).problems]
        known = {f for i in cited(s) if i in by_id for f in figures(by_id[i].text)}
        out += [f"{f} is not written in {', '.join(cited(s)) or 'any source'} ({s[:60]})"
                for f in figures(s) if f not in known]
    return out


def faults(report: dict) -> list[str]:
    sources = check_sources(report["sources"])
    out = [f for t in sentences(report) for f in text_faults(t, sources)]
    shown = [*sentences(report), *(o["kind"] for o in report["objections"]),
             *(s["cite"] for s in report["sources"])]
    out += [f"wording: {m[0]!r} in {t[:80]}" for t in shown for m in WORDING.finditer(t)]
    return out + ([] if report["notice"] == NOTICE else ["the notice was changed"])


def demand(report: dict) -> None:
    found = faults(report)
    if found:
        raise ReportError(f"the report of {report['week']} fails its check: {'; '.join(found[:5])}")


# ------------------------------------------------------------------ rewording

REWORD_PROMPT = ("You reword one sentence of a research report. Keep every number, date, name and every "
                 "citation in square brackets exactly as it is. Add nothing, leave nothing out, give no "
                 "opinion. Answer with the one sentence only.")
DIRECTION = re.compile(r"\b(?:up|down|rose|fell|above|below|raises|lowers|level|not|no|against|from|to)\b", re.I)


def same_facts(original: str, new: str, sources: list[asst.Source]) -> bool:
    """Whether a rewording says the same: it passes the source check, and has the
    same numbers in the same order, the same citations and the same words of
    direction as often."""
    def words(t: str) -> Counter:
        return Counter(w.lower() for w in DIRECTION.findall(t))
    return (not text_faults(new, sources) and not WORDING.search(new) and figures(new) == figures(original)
            and cited(new) == cited(original) and words(new) == words(original))


def reword(report: dict, llm) -> int:
    """Ask the local model for other words, statement by statement; how many were kept."""
    sources, kept = check_sources(report["sources"]), 0
    for s in (s for r in report["readers"] for s in r["statements"]):
        try:
            new = " ".join(llm.generate(REWORD_PROMPT, s["text"]).split())
        except (OSError, ValueError, KeyError):
            break
        if new != s["text"] and same_facts(s["text"], new, sources):
            s["reworded"] = new
            kept += 1
    if kept:
        report["reworded_by"] = getattr(llm, "model", "a local model")
    return kept


def plain(report: dict) -> dict:
    """The report without any rewording: what the data alone gives."""
    return {**{k: v for k, v in report.items() if k != "reworded_by"},
            "readers": [{**r, "statements": [{k: v for k, v in s.items() if k != "reworded"}
                                             for s in r["statements"]]} for r in report["readers"]]}


# ------------------------------------------------------------------ stored weeks

def dumps(report: dict) -> str:
    return json.dumps(report, indent=1, ensure_ascii=False) + "\n"


def stored() -> dict[str, Path]:
    """Week: file, the newest week first. The user's own weeks come before the
    committed examples of the same week."""
    found: dict[str, Path] = {}
    for folder in (config.WEEKLY_EXAMPLES, config.WEEKLY_DIR):
        found.update({p.stem: p for p in Path(folder).glob("[0-9]*-W[0-9]*.json")})
    return dict(sorted(found.items(), reverse=True))


def read(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rebuilt(con, report: dict) -> dict:
    """The stored week built again: the same symbols and runs, the data of today's warehouse."""
    return build(con, Week.parse(report["week"]), report["symbols"], report["runs"])


def text(report: dict) -> str:
    """The report for a terminal."""
    out = [f"Week {report['week']}, {report['start']} to {report['end']}", report["notice"]]
    for r in report["readers"]:
        out += ["", TITLES[r["key"]], *([f"  {r['nothing']}"] if r["nothing"] else []),
                *(f"  {s['text']}" for s in r["statements"])]
    out += ["", "Skeptic", *(f"  {o['kind']}: {o['text']}" for o in report["objections"])]
    out += ["", "Ideas of the week", f"  {report['ideas']['summary']}"]
    for c in report["ideas"]["cards"]:
        out.append(f"  Idea {c['id']} on {c['symbol']}: {c['fate']}")
        out += [f"    {name}: {t}" for name, lines in c["lines"] for t in lines]
    return "\n".join([*out, "", "Sources", *(f"  {s['id']}: {s['cite']}" for s in report["sources"])])


def watchlist_symbols(name: str | None) -> tuple[str, ...]:
    from .watchlist import WatchlistStore
    store = WatchlistStore(config.WATCHLIST_DB)
    names = store.names()
    if name is None and not names:
        return DEFAULT_SYMBOLS
    return tuple(store.symbols(name or names[0]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the research report of one week")
    ap.add_argument("--week", help="such as 2024-W18; without it, the week of today")
    ap.add_argument("--watchlist", help="the list whose prices are read (default: the one the week was stored "
                                        "with, else your first list, else nine example symbols)")
    ap.add_argument("--reword", action="store_true", help="let a local Ollama model reword the readers")
    ap.add_argument("--out", type=Path, help="the folder to store the week in")
    ap.add_argument("--check", action="store_true", help="build every stored week again and compare")
    args = ap.parse_args(argv)
    from .evaluation import EVAL_TODAY
    from .holdout import RuleLog
    from .warehouse import build as build_warehouse
    try:
        week = Week.parse(args.week) if args.week else Week.of(date.today())
    except ValueError as e:
        raise SystemExit(str(e)) from None
    con = build_warehouse(":memory:", config.EXTRACT_DIR, today=EVAL_TODAY)
    if args.check:
        differ = [k for k, p in stored().items() if dumps(rebuilt(con, read(p))) != dumps(plain(read(p)))]
        print(f"{len(stored())} stored weeks built again: "
              + (f"{', '.join(differ)} differ" if differ else "all the same"))
        return 1 if differ else 0
    before = stored().get(week.key)
    symbols = (read(before)["symbols"] if before and not args.watchlist else watchlist_symbols(args.watchlist))
    report = build(con, week, symbols, ideas_of(RuleLog(config.RULE_LOG_DB), week))
    if args.reword:
        llm = asst.detect_ollama()
        print("No local model is running, so nothing was reworded." if llm is None else
              f"{reword(report, llm)} sentences reworded by {llm.model}; the others stay as written.")
        demand(report)
    folder = args.out or config.WEEKLY_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{week.key}.json"
    path.write_text(dumps(report), encoding="utf-8")
    print(text(report))
    print(f"\nStored in {path}. In the app: /weekly/{week.key}")
    if week.end >= date.today():
        print("This week has not ended. Build it again after Sunday.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
