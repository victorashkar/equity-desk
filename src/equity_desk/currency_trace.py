"""The currency scores worked out a second time, without their SQL, and every
figure of the Currencies tab traced to that second working.

recompute() replays each month end as a day on which a reader looks up what the
FRED and OECD files say was known (evaluation.RawMacro), forms the five factors
in plain Python and scores them with the statistics module. The signs and
limits come from the written tables in data/reference.

score_checks() compares the three marts with it row by row. view_checks()
renders the tab as its callbacks do, for every month end and currency, and reads
back every cell, bar, hover and sentence: numbers must match at the rounding
they are printed with, names, periods, dates and reasons word for word.

Run:  python -m equity_desk.view_trace --currencies
"""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import config, currencies as cu, macro
from . import evaluation as ev
from . import view_trace as vt

# factor: (concept, months back of the currency's figures, months back of the US ones)
SHAPES = {"rates": ("yield_10y", (0, 3), (0, 3)), "carry": ("rate_3m", (0,), (0,)),
          "growth": ("gdp_growth", (0, 3, 6, 9), (0, 3, 6, 9)),
          "inflation": ("inflation", (0,), (0,)), "trend": ("fx", (1, 12), ())}
# The order the inputs are listed in: (own figure, months back).
ORDER = {"rates": ((True, 0), (False, 0), (True, 3), (False, 3)),
         "carry": ((True, 0), (False, 0)), "inflation": ((True, 0), (False, 0)),
         "growth": tuple((own, k) for own in (True, False) for k in (0, 3, 6, 9)),
         "trend": ((True, 1), (True, 12))}


@dataclass
class Input:
    area: str
    concept: str
    period_end: date | None
    value: float | None = None
    published: float | None = None
    known: date | None = None
    basis: str | None = None
    provider: str | None = None
    series: str | None = None
    quarterly: bool = False
    reason: str | None = None


@dataclass
class Factor:
    value: float | None
    inputs: list[Input]
    reason: str | None
    n: int = 0
    mean: float | None = None
    sd: float | None = None
    z: float | None = None
    points: float | None = None
    part: float | None = None


@dataclass
class Month:
    factors: dict[tuple[str, str], Factor]
    scores: dict[str, float | None] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def missing(self, code: str, order: list[str]) -> str | None:
        return ", ".join(f for f in order if self.factors[code, f].points is None) or None

    def rank(self, code: str) -> int | None:
        s = self.scores[code]
        return None if s is None else 1 + sum(o is not None and o > s + 1e-12 for o in self.scores.values())

    @property
    def scored(self) -> int:
        return sum(s is not None for s in self.scores.values())


@dataclass
class Scored:
    facts: list[dict]            # data/reference/currency_factors.csv
    rules: dict[str, float]
    months: dict[str, Month]

    @property
    def order(self) -> list[str]:
        return [f["factor"] for f in self.facts]


def _long(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _value(factor: str, own: list[float], us: list[float]) -> float:
    if factor == "rates":
        return (own[0] - own[1]) - (us[0] - us[1])
    if factor == "growth":
        return 100 * (math.prod(1 + g / 100 for g in own) - math.prod(1 + g / 100 for g in us))
    if factor == "trend":
        return 100 * (own[0] - own[1]) / own[1]
    return own[0] - us[0]


def recompute(extract_dir: Path = config.EXTRACT_DIR) -> Scored:
    files = ev.RawMacro(extract_dir)
    facts = sorted(ev._csv_rows(macro.FACTORS_FILE), key=lambda f: int(f["position"]))
    rules = {r["rule"]: float(r["value"]) for r in ev._csv_rows(macro.RULES_FILE)}
    out = Scored(facts, rules, {})
    if not files.present:
        return out
    held = [(x, files.stretches(x)) for x in files.series]
    days: dict[tuple[str, int, int], list[date]] = {}
    for x, periods in held:
        if x["concept"] == "fx":
            for d in sorted(periods, reverse=True):
                days.setdefault((x["currency"], d.year, d.month), []).append(d)

    def known_on(day: date) -> dict[tuple[str, str], dict[date, Input]]:
        """{(area, concept): {period end: the figure in force that day}}"""
        known: dict = {}
        for x, periods in held:
            if x["concept"] == "fx":
                continue
            lo, hi = x["used_from"] or "0", x["used_to"] or "9"
            for first in periods:
                if first > day or not lo <= first.isoformat() <= hi:
                    continue
                got = ev.macro_reading(x, periods, first, day)
                if got is not None:
                    end = ev._period_end(first, x["frequency"])
                    known.setdefault((x["currency"], x["concept"]), {})[end] = Input(
                        x["currency"], x["concept"], end, *got, x["provider"], x["series_id"],
                        x["frequency"] == "Q")
        return known

    rates = {x["currency"]: (x, periods) for x, periods in held if x["concept"] == "fx"}

    def rate(code: str, day: date, back: int) -> Input:
        month = ev._month_first(day, back)
        x, periods = rates[code]
        for d in days.get((code, month.year, month.month), []):
            got = ev.macro_reading(x, periods, d, day)
            if got is not None:
                return Input(code, "fx", d, *got, x["provider"], x["series_id"])
        end = ev._month_last(month.year, month.month)
        return Input(code, "fx", end, reason=f"no figure for {end:%B %Y} was known")

    def one(code: str, factor: str, day: date, known: dict) -> Factor:
        concept, own_back, us_back = SHAPES[factor]
        if concept == "fx":
            legs = [rate(code, day, k) for _, k in ORDER[factor]]
        else:
            own, us = known.get((code, concept), {}), known.get(("USD", concept), {})
            shared = [e for e in own if e in us]
            if not shared:
                why = "no period that both the country and the United States had published"
                return Factor(None, [Input(code if mine else "USD", concept, None, reason=why)
                                     for mine, _ in ORDER[factor]], why)
            newest = max(shared)
            age = (day.year - newest.year) * 12 + day.month - newest.month
            c = files.concepts[concept]
            limit = int(c["max_age_months_quarterly"] if own[newest].quarterly else c["max_age_months"])
            legs = []
            for mine, k in ORDER[factor]:
                first = ev._month_first(newest, k)
                end = ev._month_last(first.year, first.month)
                found = (own if mine else us).get(end)
                why = (f"the newest period both had published is {newest:%B %Y}, {age} months old, more "
                       f"than the {limit} allowed" if age > limit else
                       f"no figure for {end:%B %Y} was known" if found is None else None)
                legs.append(found if why is None else Input(code if mine else "USD", concept, end, reason=why))
        why = next((i.reason for i in legs if i.reason), None)
        if why:
            return Factor(None, legs, why)
        pick = {m: i.value for m, i in zip(ORDER[factor], legs)}
        return Factor(_value(factor, [pick[True, k] for k in own_back], [pick[False, k] for k in us_back]),
                      legs, None)

    cap, fewest, needed = rules["cap"], rules["min_currencies"], rules["min_factors"]
    for day in files.month_ends:
        known = known_on(day)
        m = Month({(c, f["factor"]): one(c, f["factor"], day, known) for c in cu.CODES for f in facts})
        for f in facts:
            column = [m.factors[c, f["factor"]] for c in cu.CODES]
            values = [x.value for x in column if x.value is not None]
            mean = statistics.fmean(values) if values else None
            sd = statistics.stdev(values) if len(values) > 1 else None
            for x in column:
                x.n, x.mean, x.sd = len(values), mean, sd
                if x.value is None:
                    continue
                if len(values) < fewest:
                    x.reason = f"only {len(values)} currencies have this factor, fewer than {fewest:g}"
                elif sd == 0:
                    x.reason = "every currency has the same value"
                else:
                    x.z = (x.value - mean) / sd
                    x.points = min(cap, max(-cap, int(f["sign"]) * x.z))
        for c in cu.CODES:
            mine = [m.factors[c, f["factor"]] for f in facts]
            got = [x.points for x in mine if x.points is not None]
            m.counts[c] = len(got)
            m.scores[c] = statistics.fmean(got) if len(got) >= needed else None
            for x in mine:
                if x.points is not None and len(got) >= needed:
                    x.part = x.points / len(got)
        out.months[day.isoformat()] = m
    return out


def _same(a, b, tol: float = 1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1, abs(b))


# ------------------------------------------------------------------ the marts
def score_checks(con, scored: Scored) -> ev.Family:
    """Every row of the three marts against recompute()."""
    fam = ev.Family("currency_scores", "item")
    inputs = {tuple(r[:4]): r[4:] for r in con.execute(
        "SELECT CAST(month_end AS VARCHAR), currency, factor, leg_order, area, period_end, value, "
        "published_value, known_on, known_basis, provider, series_id, reason "
        "FROM mart.currency_factor_inputs").fetchall()}
    factors = {tuple(r[:3]): r[3:] for r in con.execute(
        "SELECT CAST(month_end AS VARCHAR), currency, factor, value, n, mean, sd, z, points, contribution, "
        "reason FROM mart.currency_factors").fetchall()}
    totals = {tuple(r[:2]): r[2:] for r in con.execute(
        "SELECT CAST(month_end AS VARCHAR), currency, score, factors, missing, score_rank, out_of, reason "
        "FROM mart.currency_scores").fetchall()}
    for day, m in scored.months.items():
        for (code, factor), x in m.factors.items():
            where = {"month_end": day, "currency": code}
            for i, leg in enumerate(x.inputs, start=1):
                got = inputs.pop((day, code, factor, i), None)
                want = (leg.area, leg.period_end, leg.value, leg.published, leg.known, leg.basis,
                        leg.provider, leg.series, leg.reason)
                fam.add(got is not None and _same(got[2], want[2]) and got[:2] + got[3:] == want[:2] + want[3:],
                        item=f"{factor} input", app=got, raw=want, **where)
            got = factors.pop((day, code, factor), None)
            want = (x.value, x.n, x.mean, x.sd, x.z, x.points, x.part, x.reason)
            fam.add(got is not None and got[1] == want[1] and got[-1] == want[-1]
                    and all(_same(a, b) for a, b in zip((got[0], *got[2:-1]), (want[0], *want[2:-1]))),
                    item=factor, app=got, raw=want, **where)
        for code, s in m.scores.items():
            got = totals.pop((day, code), None)
            why = None if s is not None else (f"only {m.counts[code]} of 5 factors, and a score needs "
                                              f"{scored.rules['min_factors']:g}")
            want = (s, m.counts[code], m.missing(code, scored.order), m.rank(code), m.scored, why)
            fam.add(got is not None and _same(got[0], s) and got[1:] == want[1:], item="score",
                    month_end=day, currency=code, app=got, raw=want)
    for rest, name in ((inputs, "input"), (factors, "factor"), (totals, "score")):
        for key in rest:
            fam.add(False, item=name, month_end=key[0], currency=key[1], problem="row not expected")
    return fam


# ------------------------------------------------------------------ the tab
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


class Reader:
    """Adds one check per printed or drawn figure to a ledger."""

    def __init__(self, ledger: vt.Ledger, where: str) -> None:
        self.ledger, self.where = ledger, where

    def add(self, ok: bool, card: str, at: str, got, want, kind: str) -> None:
        self.ledger.add(bool(ok), self.where, card, at, str(got), kind, f"should be {want!r}")

    def words(self, card: str, at: str, got, want) -> None:
        self.add(got == want, card, at, got, want, "text")

    def printed(self, card: str, at: str, text: str, want: float | None, sign: bool = True,
                digits: int = 2, tail: str = "") -> None:
        """One figure at its printed rounding, its sign shown, or 'not available'."""
        if want is None:
            self.words(card, at, text, vt.NA)
            return
        m = re.fullmatch(r"([+-]?)(\d+(?:\.(\d+))?)" + re.escape(tail), text)
        ok = (m is not None and len(m[3] or "") == digits and (bool(m[1]) or not sign)
              and vt.close_to(float(m[1] + m[2]), want, 0.5 * 10 ** -digits))
        self.add(ok, card, at, text, want, "number")

    def numbers(self, card: str, at: str, text: str, want: list[tuple[float, float]]) -> None:
        """Every number of a sentence in order, each (value, tolerance)."""
        got = [float(x) for x in NUMBER.findall(text)]
        self.add(len(got) == len(want), card, f"{at}: how many", len(got), len(want), "count")
        for g, (w, tol) in zip(got, want):
            self.add(vt.close_to(g, w, tol), card, at, g, w, "number")

    def point(self, card: str, at: str, got, want) -> None:
        self.add(_same(got, want), card, at, got, want, "trace")


CENT = 0.005


def _hover_numbers(x: Factor) -> list[tuple[float, float]]:
    return [(v, t) for v, t in ((x.value, CENT), (x.n, 0), (x.mean, CENT), (x.sd, CENT), (x.z, CENT),
                                (x.points, CENT))]


def _check_hover(r: Reader, card: str, at: str, text: str, code: str, fact: dict, x: Factor) -> None:
    head, _, rest = text.partition("<br>")
    r.words(card, f"{at} hover name", head, f"<b>{cu.NAMES[code]}, {fact['label']}</b>")
    if x.points is None:
        r.words(card, f"{at} hover", rest, f"{vt.NA}: {x.reason}")
    else:
        r.numbers(card, f"{at} hover", rest, _hover_numbers(x))


def _check_month(r: Reader, scored: Scored, m: Month, panel: tuple, chosen: str) -> None:
    heat, rank, missing = panel
    codes = sorted(cu.CODES, key=lambda c: (m.scores[c] is None, -(m.scores[c] or 0), c))
    (grid,) = heat.data
    r.words("heat map", "order", list(grid.y), codes)
    r.words("heat map", "factors", list(grid.x), [f["label"] for f in scored.facts])
    notes = iter(heat.layout.annotations)
    for i, c in enumerate(codes):
        for j, f in enumerate(scored.facts):
            x, at = m.factors[c, f["factor"]], f"{c} {f['factor']}"
            r.point("heat map", at, grid.z[i][j], x.points)
            _check_hover(r, "heat map", at, grid.customdata[i][j], c, f, x)
            note = next(notes)
            r.words("heat map", f"{at} label place", (note.y, note.x), (c, f["label"]))
            if x.points is None:
                r.words("heat map", f"{at} label", note.text, "n/a")
            else:
                r.printed("heat map", f"{at} label", note.text, x.points)
    r.words("heat map", "outlined row", heat.layout.shapes[0].y0 + 0.5, codes.index(chosen))
    shown = [c for c in codes if m.scores[c] is not None]
    if not shown:
        r.words("ranking", "no score", len(rank.data), 0)
    else:
        *bars, total = rank.data
        r.words("ranking", "parts", [b.name for b in bars], [f["label"] for f in scored.facts])
        for b, f in zip(bars, scored.facts):
            r.words("ranking", f"{b.name} order", list(b.y), shown)
            for c, v, cd in zip(shown, b.x, b.customdata):
                x = m.factors[c, f["factor"]]
                r.point("ranking", f"{c} {f['factor']}", v, x.part)
                _check_hover(r, "ranking", f"{c} {f['factor']}", cd[0], c, f, x)
        for c, v, cd, tick in zip(shown, total.x, total.customdata, rank.layout.yaxis.ticktext):
            r.point("ranking", f"{c} score", v, m.scores[c])
            r.words("ranking", f"{c} factors", cd[0], f"{m.counts[c]} of 5 factors")
            name, _, value = tick.partition(" ")
            r.words("ranking", f"{c} tick", name, c)
            r.printed("ranking", f"{c} tick score", value, m.scores[c])
    want = []
    for f in scored.facts:
        gone = [(c, m.factors[c, f["factor"]].reason) for c in codes if m.factors[c, f["factor"]].points is None]
        if len(gone) == len(codes) and len({w for _, w in gone}) == 1:
            want.append(f"Every currency, {f['label'].lower()}: {vt.NA}, {gone[0][1]}.")
        else:
            want += [f"{cu.NAMES[c]}, {f['label'].lower()}: {vt.NA}, {w}." for c, w in gone]
    want += [f"{cu.NAMES[c]} has no score: only {m.counts[c]} of 5 factors, and a score needs "
             f"{scored.rules['min_factors']:g}. Missing: {m.missing(c, scored.order)}."
             for c in codes if m.scores[c] is None]
    got = [vt.text_of(p) for p in missing]
    r.words("what is missing", "how many sentences", len(got), len(want))
    for g, w in zip(got, want):
        r.words("what is missing", "sentence", g, w)


def _check_history(r: Reader, scored: Scored, code: str, fig, sentence: str) -> None:
    days = list(scored.months)
    *bars, line = fig.data
    for tr, key in zip(fig.data, [*scored.order, None]):
        r.words("history", f"{tr.name} months", list(tr.x), days)
        for d, v in zip(days, tr.y):
            m = scored.months[d]
            r.point("history", f"{d} {tr.name}", v, m.scores[code] if key is None else m.factors[code, key].part)
    got = {d: m.scores[code] for d, m in scored.months.items() if m.scores[code] is not None}
    low, high = min(got, key=got.get), max(got, key=got.get)
    r.numbers("history", "sentence", sentence, [
        (len(got), 0), (len(days), 0), (got[low], CENT), (int(low[:4]), 0), (got[high], CENT), (int(high[:4]), 0)])
    r.words("history", "months named", re.findall(r"\((\w+ \d{4})\)", sentence),
            [f"{date.fromisoformat(d):%B %Y}" for d in (low, high)])


def _check_headline(r: Reader, scored: Scored, m: Month, day: str, code: str, text: str) -> None:
    names = {f["factor"]: f["label"].lower() for f in scored.facts}
    start = f"{cu.NAMES[code]} ({code}) on {_long(date.fromisoformat(day))}: "
    missing = m.missing(code, scored.order)
    if m.scores[code] is None:
        r.words("headline", "no score", text, f"{start}no score, only {m.counts[code]} of 5 factors, and a score "
                f"needs {scored.rules['min_factors']:g}. Missing: {missing}.")
        return
    r.words("headline", "currency and day", text[:len(start)], start)
    got = [(names[f], m.factors[code, f].part) for f in scored.order if m.factors[code, f].part is not None]
    sides = [sorted((p for p in got if keep(p[1])), key=lambda p: -abs(p[1]))
             for keep in (lambda v: v > 0, lambda v: v < 0)]
    want = [(m.scores[code], CENT), (m.rank(code), 0), (m.scored, 0), (m.counts[code], 0), (5, 0)]
    for side in sides:
        if side:
            want += [(v, CENT) for _, v in side] + [(sum(v for _, v in side), CENT)]
    rest = text[len(start):]
    r.numbers("headline", "sentence", rest, want)
    r.words("headline", "factors named", re.findall(r"(\w+) [+-]\d", rest),
            ["score", *[n for side in sides if side for n in [*[x for x, _ in side], "together"]]])
    r.words("headline", "missing", rest.partition("Missing: ")[2], f"{missing}." if missing else "")


def _check_working(r: Reader, scored: Scored, m: Month, code: str, table) -> None:
    _, body = vt.rows_of(table)
    r.words("working", "rows", len(body), len(scored.facts) + 1)
    for f, row in zip(scored.facts, body):
        x, cells = m.factors[code, f["factor"]], [vt.text_of(c) for c in row]
        r.words("working", "factor", cells[0], f["label"])
        if x.points is None:
            r.words("working", f"{f['factor']} reason", cells[1], f"{vt.NA}: {x.reason}")
            continue
        at = f"{code} {f['factor']}"
        r.printed("working", f"{at} value", cells[1], x.value, tail="%" if f["unit"] == "%" else " points")
        r.printed("working", f"{at} average", cells[2], x.mean)
        r.printed("working", f"{at} standard deviation", cells[3], x.sd, sign=False)
        r.printed("working", f"{at} currencies", cells[4], x.n, sign=False, digits=0)
        r.printed("working", f"{at} z-score", cells[5], x.z)
        r.words("working", f"{at} sign", cells[6], "+" if int(f["sign"]) > 0 else "-")
        r.printed("working", f"{at} points", cells[7], x.points,
                  tail=" (capped)" if abs(x.z) > scored.rules["cap"] else "")
        r.printed("working", f"{at} part", cells[8], x.part, digits=3)
    r.printed("working", f"{code} score", vt.text_of(body[-1][-1]), m.scores[code], digits=3)


CONCEPT_WORDS = {"yield_10y": "10-year government yield", "rate_3m": "3-month interest rate",
                 "gdp_growth": "real GDP growth on the quarter before",
                 "inflation": "consumer price inflation over 12 months", "fx": "US dollars per unit"}


def _check_inputs(r: Reader, scored: Scored, m: Month, code: str, table) -> None:
    _, body = vt.rows_of(table)
    want = [(f, i) for f in scored.facts for i in m.factors[code, f["factor"]].inputs]
    r.words("inputs", "rows", len(body), len(want))
    for (f, i), row in zip(want, body):
        cells, at = [" ".join(vt.text_of(c).split()) for c in row], f"{code} {f['factor']} {i.area}"
        r.words("inputs", f"{at} name", cells[0],
                f"{f['label']}: {macro.CURRENCIES[i.area]}, {CONCEPT_WORDS[i.concept]}")
        if i.value is None:
            r.words("inputs", f"{at} figure", cells[2], vt.NA)
            r.words("inputs", f"{at} reason", cells[3], i.reason)
            continue
        quarter = i.concept == "gdp_growth" or i.quarterly
        r.words("inputs", f"{at} period", cells[1], _long(i.period_end) if i.concept == "fx" else
                f"{'quarter to ' if quarter else ''}{i.period_end:%B %Y}")
        if i.concept == "fx":      # five significant digits
            r.add(math.isclose(float(cells[2]), i.value, rel_tol=0.5e-4), "inputs", f"{at} figure", cells[2],
                  i.value, "number")
        else:
            r.printed("inputs", f"{at} figure", cells[2], i.value, sign=False, tail="%")
        r.words("inputs", f"{at} known since", cells[3],
                _long(i.known) + (" (by the stated lag)" if i.basis == "publication lag" else ""))
        r.words("inputs", f"{at} series", cells[4], f"{i.provider} {i.series}")


def _check_positions(r: Reader, con, code: str, day: str, text: str) -> None:
    start = "Futures positioning (CFTC), beside the score and not part of it: "
    r.words("positioning", "start", text[:len(start)], start)
    table = con.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'mart' "
                        "AND table_name = 'futures_positioning'").fetchone()[0]
    rows = con.execute("SELECT report_date, known_date, lev_share, lev_z, asset_mgr_share, asset_mgr_z "
                       "FROM mart.futures_positioning WHERE currency = ? AND known_date <= CAST(? AS DATE) "
                       "ORDER BY report_date", [code, day]).fetchall() if table else []
    rest = text[len(start):]
    if not rows:
        r.words("positioning", "why not", rest, f"{vt.NA}, " + (
            "no report on this currency's futures had been published." if table else f"{cu.NO_POSITIONS}."))
        return
    about, known, *figures = rows[-1]
    r.words("positioning", "dates", (_long(about) in rest, f"published {_long(known)}" in rest), (True, True))
    want = [w for s, z in (figures[:2], figures[2:]) for w in ((s * 100, 0.05), (z, CENT)) if w[0] is not None]
    r.numbers("positioning", "figures", rest.partition(". Positions")[0], want)


def check_tab(con, scored: Scored, ledger: vt.Ledger, days: list[str] | None = None,
              codes: list[str] | None = None) -> None:
    """Render the tab on each month end and currency and check what it shows."""
    from .views import currencies as view
    facts = cu.factors(con)
    offered = cu.months(con)
    top = Reader(ledger, "all")
    top.words("controls", "month ends offered", offered,
              [d for d in reversed(scored.months) if scored.months[d].scored])
    limits = [scored.rules[k] for k in ("cap", "min_currencies", "min_factors")]
    top.numbers("method", "limits", vt.text_of(view.method(con)[1]), [(v, 0) for v in limits])
    for f, line in zip(scored.facts, vt._children(view.method(con)[0])):
        top.words("method", f["factor"], " ".join(vt.text_of(line).split()),
                  f"{f['label']} ({'+' if int(f['sign']) > 0 else '-'}): {f['measure']}. {f['sign_reason']}")
    for code in codes or cu.CODES:
        rows = cu.history(con, code)
        _check_history(Reader(ledger, code), scored, code, view.history_figure(rows, facts),
                       view.history_sentence(rows, code))
    for day in days or offered:
        m = scored.months[day]
        first = (codes or cu.CODES)[0]
        _check_month(Reader(ledger, day), scored, m, view.month_panel(con, day, first), first)
        for code in codes or cu.CODES:
            r = Reader(ledger, f"{code} {day}")
            panel = view.detail(con, code, day)
            by_id = {getattr(c, "id", None): c for c in panel}
            working, inputs = vt.tables(panel)
            _check_headline(r, scored, m, day, code, vt.text_of(by_id["cur-headline"]))
            _check_working(r, scored, m, code, working)
            _check_inputs(r, scored, m, code, inputs)
            _check_positions(r, con, code, day, vt.text_of(by_id["cur-positions"]))


def run(con, scored: Scored) -> vt.Ledger:
    ledger = vt.Ledger()
    check_tab(con, scored, ledger)
    return ledger


def view_checks(con, scored: Scored) -> ev.Family:
    ledger = run(con, scored)
    return ev.Family("currencies_view", "card", ledger.checked, ledger.passed,
                     {k: list(v) for k, v in ledger.by_card.items()}, ledger.failures)


def report(s: dict) -> str:
    lines = [f"Currencies tab figures traced to the FRED and OECD files: {s['passed']:,} of {s['checked']:,}, "
             "every month end and currency"]
    lines += [f"  {k}: {v['passed']:,} of {v['checked']:,}" for k, v in s["by_card"].items()]
    lines += [f"    failed: {f['ticker']} | {f['card']} | {f['where']} | {f['printed'][:160]} | {f['reason'][:300]}"
              for f in s["failures"]]
    return "\n".join(lines)
