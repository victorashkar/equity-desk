"""Recompute what SPY and QQQ hold from the stored filings, and trace every
figure the app prints about them.

Source reads the files themselves (the N-PORT rows in sec/nport_*.csv, the
hand-written map, the raw price files and company facts) and works every
weight, overlap and average out again in Python, apart from the dbt SQL and
funds.py. Two checks use it:

  mart_checks()  every row of the six fund tables against it, for the
                 evaluation suite's `funds` family
  run()          every figure on the Funds tab for both funds at every month
                 end, the fund card of every company and the Watchlist's table,
                 rendered with the functions the app's callbacks call and read
                 back, for the `funds_view` family and `view_trace --funds`

A printed figure passes when it equals its source at the rounding of its own
format (view_trace.FORMATS). Tables, charts and sentences are all matched by
position. The report used at a month end is chosen here again: among those
filed by that day, the one for the latest quarter. A 'not available' passes
only where the source has no value.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import config, nport
from . import view_trace as vt
from .universe import DIVISION_NAMES, sic_division

NA = vt.NA
TOL = 1e-9                     # relative: the same inputs added in another order
TOTAL_TOLERANCE = 0.0001       # a report's holdings against its stated total
MIN_COVERAGE = 0.5
TABLE_ROWS, SHARED_ROWS = 15, 10
NOT_STORED, NO_COMPANY = "Not one of the 100 companies", "Money market funds and futures"


# ------------------------------------------------------------------ the filings read again

@dataclass
class Company:
    """One company in one report, its share classes added up."""
    key: str
    ticker: str | None
    name: str
    lines: list[dict]
    weight: float = 0.0
    value: float = 0.0
    rank: int = 0


@dataclass
class Report:
    fund: str
    accession: str
    report_date: str
    filed: str
    net_assets: float
    stated: float | None
    row: dict
    lines: list[dict]
    companies: list[Company] = field(default_factory=list)       # heaviest first

    def __post_init__(self) -> None:
        self.by_key = {c.key: c for c in self.companies}
        self.stored = [c for c in self.companies if c.ticker]
        self.holdings_total = math.fsum(x["value"] for x in self.lines if x["units"] != "NC")
        self.futures = math.fsum(x["value"] for x in self.lines if x["units"] == "NC")
        self.weight_total = math.fsum(x["weight"] for x in self.lines)
        self.matched = math.fsum(c.weight for c in self.stored)
        self.top_ten = math.fsum(c.weight for c in self.companies[:10])
        self.difference = None if self.stated is None else self.stated / self.holdings_total - 1

    @property
    def problem(self) -> str | None:
        """'none' stated, a different fund 'size', or None within the tolerance;
        'unexplained' when nothing accounts for the difference."""
        if self.difference is None:
            return "none"
        if abs(self.difference) <= TOTAL_TOLERANCE:
            return None
        shares = sum(x["units"] == "NS" for x in self.lines)
        low, high = float(self.row["scale_p05"] or 0), float(self.row["scale_p95"] or 0)
        every_line = int(self.row["scale_lines"] or 0) >= 0.95 * shares
        inside = low - TOTAL_TOLERANCE <= 1 + self.difference <= high + TOTAL_TOLERANCE
        return "size" if every_line and inside else "unexplained"


@dataclass
class Average:
    """A P/E or a margin with the weight it covers, and what it leaves out."""
    value: float | None
    coverage: float
    companies: int
    losses: int
    missing: list[Company]


class Source:
    """The stored filings of both funds and every figure worked out from them."""

    def __init__(self, extract_dir: Path = config.EXTRACT_DIR, histories: dict | None = None) -> None:
        if histories is None:
            from .evaluation import raw_histories
            histories = raw_histories(extract_dir)
        self.names, self.divisions = {}, {}
        for t in config.COMPANIES:
            sub = json.loads((extract_dir / "sec" / f"submissions_{t}.json").read_text())
            self.names[t], self.divisions[t] = sub["name"], sic_division(sub["sic"])
        # A company's month-end row by month; its figures were filed by that day.
        self.figures = {(t, r["month_end"][:7]): r for t, rows in histories.items() for r in rows}
        mapped = {m["isin"]: m for m in nport.read_rows(nport.MAP_FILE)}
        rows = nport.read_rows(extract_dir / nport.REPORTS_FILE)
        self.reports: dict[str, list[Report]] = {}
        for fund in nport.FUNDS:
            lines = defaultdict(list)
            for h in nport.read_rows(extract_dir / nport.holdings_file(fund)):
                lines[h["accession"]].append(h)
            self.reports[fund] = [self._report(r, lines[r["accession"]], mapped)
                                  for r in rows if r["fund"] == fund]
        ends: dict[str, str] = {}
        for p in (extract_dir / "prices").glob("*.csv"):
            if p.stem in self.names or p.stem in nport.FUNDS:
                for line in p.read_text().splitlines()[1:]:
                    day = line[:10]
                    ends[day[:7]] = max(ends.get(day[:7], ""), day)
        self.month_ends = sorted(ends.values())
        self._averages: dict[tuple, Average] = {}

    def _report(self, r: dict, rows: list[dict], mapped: dict) -> Report:
        net = float(r["net_assets"])
        lines, groups = [], defaultdict(list)
        for h in rows:
            m, isin = mapped.get(h["isin"]), h["isin"]
            # One company: the ticker, else the issuer part of a US ISIN, else the ISIN.
            key = m["ticker"] if m else (isin[:8] if isin[:2] == "US" else isin) or None
            x = {**h, "value": float(h["value_usd"]), "weight": float(h["value_usd"]) / net,
                 "printed": float(h["pct_of_net_assets"]) / 100, "key": key,
                 "ticker": m["ticker"] if m else None, "share_class": m["share_class"] if m else ""}
            lines.append(x)
            if key:
                groups[key].append(x)
        companies = []
        for key, xs in groups.items():
            ticker = xs[0]["ticker"]
            heaviest = max(xs, key=lambda x: x["weight"])["name"]
            companies.append(Company(key, ticker, self.names[ticker] if ticker else heaviest,
                                     sorted(xs, key=lambda x: -x["weight"]),
                                     math.fsum(x["weight"] for x in xs), math.fsum(x["value"] for x in xs)))
        companies.sort(key=lambda c: -c.weight)
        for i, c in enumerate(companies, start=1):
            c.rank = i
        return Report(r["fund"], r["accession"], r["report_date"], r["filed"], net,
                      float(r["stated_total"]) if r["stated_total"] else None, r, lines, companies)

    # -------------------------------------------------------------- as known on a day
    def filed_by(self, fund: str, day: str) -> list[Report]:
        return [r for r in self.reports[fund] if r.filed <= day]

    def known(self, fund: str, day: str) -> Report | None:
        """The report for the latest quarter among those filed by `day`."""
        return max(self.filed_by(fund, day), key=lambda r: (r.report_date, r.filed), default=None)

    def months(self, fund: str) -> list[str]:
        return [d for d in self.month_ends if self.known(fund, d)]

    def average(self, fund: str, day: str, which: str) -> Average:
        """'pe': covered weight over the earnings a dollar of the covered part
        buys; 'margin': the operating income it buys over the revenue."""
        key = fund, day, which
        if key not in self._averages:
            top, bottom, weights, missing, losses = [], [], [], [], 0
            for c in self.known(fund, day).stored:
                f = self.figures.get((c.ticker, day[:7]), {})
                cap, ni = f.get("market_cap"), f.get("net_income")
                oi, revenue = f.get("operating_income"), f.get("revenue")
                if which == "pe" and cap and ni is not None:
                    top.append(c.weight)
                    bottom.append(c.weight * ni / cap)
                    losses += ni < 0
                elif which == "margin" and cap and oi is not None and revenue and revenue > 0:
                    top.append(c.weight * oi / cap)
                    bottom.append(c.weight * revenue / cap)
                else:
                    missing.append(c)
                    continue
                weights.append(c.weight)
            coverage, below = math.fsum(weights), math.fsum(bottom)
            value = math.fsum(top) / below if coverage >= MIN_COVERAGE and below > 0 else None
            self._averages[key] = Average(value, coverage, len(weights), losses, missing)
        return self._averages[key]


def overlap(a: Report, b: Report) -> tuple[float, list[tuple[Company, Company]]]:
    """The sum of the smaller weights, and the shared companies, the largest
    contribution first."""
    pairs = [(a.by_key[k], b.by_key[k]) for k in a.by_key.keys() & b.by_key.keys()]
    pairs.sort(key=lambda p: -min(p[0].weight, p[1].weight))
    return math.fsum(min(x.weight, y.weight) for x, y in pairs), pairs


# ------------------------------------------------------------------ the marts

def _near(got, want) -> bool:
    if got is None or want is None:
        return got is None and want is None
    return abs(got - want) <= TOL * max(abs(want), 1e-6)


def mart_checks(con, src: Source, add) -> None:
    """Every stored weight, report check, company figure, average and overlap
    against the filings. `add(ok, item=..., **where)` records one check."""
    def rows(sql):
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    by_acc = {r.accession: r for rs in src.reports.values() for r in rs}

    # 1. every line: its figures as filed, its weight, the filing's own percentage
    stored = {(h["accession"], h["line"]): h for h in rows(
        "SELECT *, CAST(report_date AS VARCHAR) AS day, CAST(filed AS VARCHAR) AS filed_on "
        "FROM staging.stg_fund_holdings")}
    for r in by_acc.values():
        for x in r.lines:
            h = stored.pop((r.accession, int(x["line"])), None)
            add(h is not None and (h["fund"], h["day"], h["filed_on"], h["name"], h["ticker"], h["company_key"])
                == (r.fund, r.report_date, r.filed, x["name"], x["ticker"], x["key"])
                and h["value_usd"] == x["value"] and h["balance"] == float(x["balance"])
                and _near(h["weight"], x["weight"]) and abs(x["weight"] - x["printed"]) <= 1e-9,
                item="holding", accession=r.accession, line=x["line"], name=x["name"])
    # 2. every report: its totals, the difference, and whether that has the right reason
    checks = {c["accession"]: c for c in rows("SELECT * FROM mart.fund_report_checks")}
    for r in by_acc.values():
        c = checks.pop(r.accession, None)
        said = {None: None, "none": "no total", "size": "fund size"}.get(r.problem, "?")
        add(c is not None and _near(c["holdings_total"], r.holdings_total)
            and abs(c["futures_value"] - r.futures) <= 0.01 and _near(c["weight_total"], r.weight_total)
            and _near(c["matched_weight"], r.matched) and c["matched_companies"] == len(r.stored)
            and c["stated_total"] == r.stated
            and (c["difference"] is None) == (r.difference is None)
            and (r.difference is None or abs(c["difference"] - r.difference) <= TOL)
            and c["within_tolerance"] == (r.problem is None)
            and (c["exception_reason"] or "").split(":")[0] == (said or ""),
            item="report", accession=r.accession)
    # 3. every company's weight and rank
    weights = {(w["accession"], w["company_key"]): w for w in rows("SELECT * FROM mart.fund_weights")}
    for r in by_acc.values():
        by_rank = [c.weight for c in r.companies]
        for c in r.companies:
            w = weights.pop((r.accession, c.key), None)
            # Equal weights may swap ranks, so the rank is checked by the weight at it.
            add(w is not None and w["ticker"] == c.ticker and w["lines"] == len(c.lines)
                and w["division"] == (src.divisions[c.ticker] if c.ticker else None)
                and _near(w["weight"], c.weight) and _near(w["value_usd"], c.value)
                and _near(by_rank[w["rank"] - 1], c.weight),
                item="weight", accession=r.accession, company=c.name)
    # 4. every month: the report known then, the ten largest, both averages, each company's yields
    months = {(m["fund"], str(m["month_end"])): m for m in rows("SELECT * FROM mart.fund_months")}
    figures = {(m["fund"], str(m["month_end"]), m["ticker"]): m
               for m in rows("SELECT * FROM mart.fund_month_companies")}
    for fund in src.reports:
        for day in src.months(fund):
            m, r = months.pop((fund, day), None), src.known(fund, day)
            where = {"fund": fund, "month_end": day}
            add(m is not None and (m["accession"], str(m["report_date"]), str(m["filed"]))
                == (r.accession, r.report_date, r.filed) and _near(m["top_ten_weight"], r.top_ten),
                item="ten largest", **where)
            for which, value, n in (("pe", "pe", "pe_companies"),
                                    ("margin", "operating_margin", "margin_companies")):
                a = src.average(fund, day, which)
                add(m is not None and _near(m[value], a.value) and _near(m[which + "_coverage"], a.coverage)
                    and m[n] == a.companies and (m[which + "_reason"] is None) == (a.value is not None)
                    and (which == "margin" or m["loss_companies"] == a.losses), item=which, **where)
            lacks = {w: {c.ticker for c in src.average(fund, day, w).missing} for w in ("pe", "margin")}
            for c in r.stored:
                g, f = figures.pop((fund, day, c.ticker), None), src.figures.get((c.ticker, day[:7]), {})
                cap = f.get("market_cap")
                ratio = {k: None if not cap or f.get(k) is None else f[k] / cap
                         for k in ("net_income", "operating_income")}
                no_pe, no_margin = c.ticker in lacks["pe"], c.ticker in lacks["margin"]
                add(g is not None and g["accession"] == r.accession and _near(g["weight"], c.weight)
                    and _near(g["earnings_yield"], None if no_pe else ratio["net_income"])
                    and _near(g["operating_yield"], None if no_margin else ratio["operating_income"])
                    and (g["earnings_reason"] is not None) == no_pe
                    and (g["margin_reason"] is not None) == no_margin,
                    item="company figures", ticker=c.ticker, **where)
    # 5. the overlap at every month end
    laps = {str(o["month_end"]): o for o in rows("SELECT * FROM mart.fund_overlap")}
    for day in src.month_ends:
        a, b = src.known("QQQ", day), src.known("SPY", day)
        if a and b:
            o, (total, pairs) = laps.pop(day, None), overlap(a, b)
            add(o is not None and (o["accession_a"], o["accession_b"]) == (a.accession, b.accession)
                and _near(o["overlap"], total) and o["companies_in_both"] == len(pairs)
                and o["same_report_date"] == (a.report_date == b.report_date), item="overlap", month_end=day)
    for name, left in (("holding", stored), ("report", checks), ("weight", weights), ("ten largest", months),
                       ("company figures", figures), ("overlap", laps)):
        for key in left:
            add(False, item=name, key=str(key), problem="a row with no source in the filings")


# ------------------------------------------------------------------ the pages

class Reader:
    """One card of one page: what it prints against what it should, in order."""

    def __init__(self, ledger: vt.Ledger, who: str, card: str, page: str) -> None:
        self.ledger, self.who, self.card, self.page = ledger, who, card, page

    def add(self, ok: bool, where: str, printed: str, kind: str, source: str) -> None:
        self.ledger.add(ok, self.who, self.card, f"{self.page}: {where}", printed[:160], kind, source[:200])

    def text(self, got: str, want: str, where: str) -> None:
        self.add(" ".join(got.split()) == want, where, got, "text", f"should read {want!r}")

    def numbers(self, text: str, want: list, where: str) -> None:
        """The numbers in `text` are `want`, in this order and no others. A
        None stands for a 'not available'."""
        found = vt.tokens(text)
        values = [w for w in want if w is not None]
        if len(found) != len(values):
            self.add(False, where, text, "count", f"{len(values)} figures expected: {values!r}")
        for t, w in zip(found, values):
            ok = t.value == w if isinstance(w, str) else not isinstance(t.value, str) \
                and vt.close_to(t.value, float(w), t.tol)
            self.add(ok, where, t.text, t.kind, repr(w))
        gaps = len(want) - len(values)
        if gaps or NA in text:
            self.add(text.count(NA) == gaps, where, text, NA, f"{gaps} without a value")

    def rows(self, table, want: list[list], where: str) -> None:
        """The table's body: a label and figures a row."""
        body = vt.rows_of(table)[1]
        self.add(len(body) == len(want), f"{where} rows", str(len(body)), "count", str(len(want)))
        for cells, (label, *figures) in zip(body, want):
            got = [" ".join(vt.text_of(c).split()) for c in cells]
            self.text(got[0], label, f"{where} row")
            for text, w in zip(got[1:], figures):
                self.numbers(text, w if isinstance(w, list) else [w], f"{where}, {label}")

    def points(self, got, want, where: str, scale: float = 100) -> None:
        got, want = list(got), list(want)
        self.add(len(got) == len(want), f"{where} points", str(len(got)), "count", str(len(want)))
        for i, (g, w) in enumerate(zip(got, want)):
            ok = str(g) == w if isinstance(w, str) else vt.close_to(float(g), w * scale, 1e-9)
            self.add(ok, f"{where} {i}", repr(g), "trace", repr(w))


def _by_id(c, name: str):
    return next((x for x in vt.walk(c) if getattr(x, "id", None) == name), None)


def _label(c: Company) -> str:
    return f"{c.rank}. {c.ticker} {c.name}" if c.ticker else f"{c.rank}. {c.name}"


def check_page(ledger: vt.Ledger, src: Source, fund: str, day: str, panel) -> None:
    """The Funds tab for one fund at one month end."""
    live, top, averages, lap, check, divisions_fig, ten_fig, lap_fig = panel
    r, page = src.known(fund, day), f"{fund} {day}"
    both = {f: src.known(f, day) for f in src.reports}
    shown = [f for f in both if both[f]]

    c = Reader(ledger, fund, "top holdings", page)
    c.numbers(live, [day, r.report_date, r.filed, r.top_ten], "headline")
    c.numbers(vt.text_of(_by_id(top, "fund-source")), [len(r.lines), len(r.stored), r.matched, r.accession],
              "source line")
    want = []
    for co in r.companies[:TABLE_ROWS]:
        want.append([_label(co), co.weight, co.value])
        if len(co.lines) > 1:
            want += [[f"Class {x['share_class']}" if x["share_class"] else " ".join(x["title"].split()),
                      x["weight"], x["value"]] for x in co.lines]
    c.rows(_by_id(top, "fund-top-table"), want, "table")

    c = Reader(ledger, fund, "averages", page)
    cells = {"pe": [], "margin": []}
    for which in cells:
        for f in shown:
            a = src.average(f, day, which)
            losses = [a.losses] if which == "pe" and a.losses else []
            cells[which].append([a.value, a.coverage, a.companies, *losses])
    c.rows(_by_id(averages, "fund-averages"), [
        ["P/E", *cells["pe"]], ["Operating margin", *cells["margin"]],
        ["Report", *([both[f].report_date, both[f].filed] for f in shown)]], "table")
    left = [vt.text_of(x) for x in vt.walk(_by_id(averages, "fund-not-covered")) if type(x).__name__ == "Li"]
    c.numbers(left[0], [r.weight_total - r.matched, 100], "not covered by either")
    for which, label in (("pe", "P/E: "), ("margin", "Operating margin: ")):
        named, total = [], 0.0
        weight = {x.ticker: x.weight for x in src.average(fund, day, which).missing}
        for line in left[1:]:
            if line.startswith(label):
                tickers = line.rstrip(".").rsplit(": ", 1)[1].split(", ")
                named += tickers
                c.numbers(line, [math.fsum(weight.get(t, 0) for t in tickers)], f"{label}not covered")
                total += 1
        c.add(sorted(named) == sorted(weight), f"{label}companies not covered", ", ".join(named), "text",
              ", ".join(sorted(weight)))

    c = Reader(ledger, fund, "divisions", page)
    parts: dict[str, list] = defaultdict(lambda: [0.0, 0])
    for co in r.companies:
        name = DIVISION_NAMES[src.divisions[co.ticker]] if co.ticker else NOT_STORED
        parts[name][0] += co.weight
        parts[name][1] += 1
    for x in r.lines:
        if x["key"] is None:
            parts[NO_COMPANY][0] += x["weight"]
            parts[NO_COMPANY][1] += 1
    ordered = sorted(parts.items(), key=lambda kv: kv[1][0])
    bar = divisions_fig.data[0]
    c.points(bar.y, [k for k, _ in ordered], "bar name")
    c.points(bar.x, [v[0] for _, v in ordered], "bar")
    for text, hover, (k, v) in zip(bar.text, bar.customdata, ordered):
        c.numbers(text, [v[0]], f"{k} label")
        c.numbers(hover[0], [v[1]], f"{k} hover")

    c = Reader(ledger, fund, "ten largest", page)
    c.add(len(ten_fig.data) == len(src.reports), "lines", str(len(ten_fig.data)), "count", "one per fund")
    for line, f in zip(ten_fig.data, src.reports):
        # Each report that was the known one at some month end up to this one.
        seen = list(dict.fromkeys(src.known(f, d).accession for d in src.months(f) if d <= day))
        rs = [x for x in src.reports[f] if x.accession in seen]
        c.points(line.x, [x.report_date for x in rs], f"{f} date")
        c.points(line.y, [x.top_ten for x in rs], f)
        c.points([h[0] for h in line.customdata], [x.filed for x in rs], f"{f} filed")

    c = Reader(ledger, fund, "overlap", page)
    sentence = vt.text_of(_by_id(lap, "fund-overlap-line"))
    if len(shown) < 2:
        c.add(not vt.tokens(sentence) and not lap_fig.data and lap[1] is None, "no overlap yet", sentence,
              "text", "one fund has no report")
    else:
        a, b = both["QQQ"], both["SPY"]
        total, pairs = overlap(a, b)
        c.numbers(sentence, [total, len(pairs), *([a.report_date] if a.report_date == b.report_date
                                                 else [b.report_date, a.report_date])], "sentence")
        c.rows(_by_id(lap, "fund-shared"), [
            [x.ticker or x.name, y.weight, x.weight, min(x.weight, y.weight)] for x, y in pairs[:SHARED_ROWS]],
            "table")
        known = {}
        for d in src.month_ends:
            if d <= day and src.known("QQQ", d) and src.known("SPY", d):
                x, y = src.known("QQQ", d), src.known("SPY", d)
                known.setdefault((x.accession, y.accession), (x, y))
        line, worked = lap_fig.data[0], [(x, y, *overlap(x, y)) for x, y in known.values()]
        c.points(line.x, [max(x.report_date, y.report_date) for x, y, *_ in worked], "date")
        c.points(line.y, [v for *_, v, _ in worked], "point")
        c.points([h[0] for h in line.customdata], [str(len(p)) for *_, p in worked], "companies hover")
        c.points([h[1] for h in line.customdata], [max(x.filed, y.filed) for x, y, *_ in worked], "filed hover")

    c = Reader(ledger, fund, "report checks", page)
    said = [r.holdings_total, *([r.futures] if r.futures else []), r.weight_total, r.net_assets]
    if r.stated is not None:
        said.append(r.stated)
        if r.problem:
            said += [r.difference, float(r.row["scale_median"])]
    c.numbers(vt.text_of(_by_id(check, "fund-check-line")), said, "sentence")
    c.rows(_by_id(check, "fund-checks"), [
        [x.report_date, x.filed, x.holdings_total, x.stated, x.difference,
         [TOTAL_TOLERANCE] if x.problem is None else []]
        for x in sorted(src.filed_by(fund, day), key=lambda x: (x.report_date, x.filed), reverse=True)], "table")


def check_company_card(ledger: vt.Ledger, src: Source, ticker: str, card) -> None:
    """A company's weight in each fund's newest report."""
    c = Reader(ledger, ticker, "company card", ticker)
    want = []
    for f in src.reports:
        r = src.known(f, "9999-12-31")
        co = r.by_key.get(ticker)
        want.append([f, *([co.weight, co.rank] if co else [[], []]), [r.report_date, r.filed]])
        link = next(x for x in vt.walk(card) if type(x).__name__ == "A" and r.accession in (x.title or ""))
        c.add(link.href == r.row["source_url"], f"{f} link", link.href, "text", r.row["source_url"])
    table = _by_id(card, "fund-weights-table")
    c.rows(table, want, "table")
    for cells, w in zip(vt.rows_of(table)[1], want):
        c.add((vt.text_of(cells[1]) == "not held") == (w[1] == []), f"{w[0]} held", vt.text_of(cells[1]),
              "text", "held" if w[1] else "not held")


def check_through(ledger: vt.Ledger, src: Source, tickers: list[str], funds: list[str], box) -> None:
    """The Watchlist's table for a list of `tickers` and `funds`."""
    c = Reader(ledger, "*", "watchlist", " ".join(funds))
    reports = [src.known(f, "9999-12-31") for f in funds]
    table = _by_id(box, "wl-through-table")
    for head in vt.rows_of(table)[0][1:]:
        c.numbers(vt.text_of(head), [100], "column")
    held = [[r.by_key.get(t) for r in reports] for t in tickers]
    c.rows(table, [[t, *([] if x is None else x.weight * 100 for x in xs)] for t, xs in zip(tickers, held)],
           "table")
    for cells, xs in zip(vt.rows_of(table)[1], held):
        for cell, x in zip(cells[1:], xs):
            c.add((vt.text_of(cell) == "not held") == (x is None), "held", vt.text_of(cell), "text", repr(x)[:60])
    note = next(vt.text_of(x) for x in vt.walk(box) if type(x).__name__ == "P")
    c.numbers(note, [100, *(d for r in reports for d in (r.report_date, r.filed))], "note")


def run(con, src: Source, months: list[str] | None = None) -> vt.Ledger:
    """Both funds at every month end (or `months`), then every company's card
    and the Watchlist's table of all of them."""
    from . import funds as fd
    from .views import funds as fv
    ledger = vt.Ledger()
    for fund in src.reports:
        offered = [str(d) for d in fd.months(con, fund)]
        Reader(ledger, fund, "months", fund).add(offered == src.months(fund)[::-1], "months offered",
                                                 str(len(offered)), "count", str(len(src.months(fund))))
        for day in src.months(fund):
            if months is None or day in months:
                check_page(ledger, src, fund, day, fv.fund_panel(con, fund, day))
    for t in src.names:
        check_company_card(ledger, src, t, fv.company_card(con, t))
    tickers, funds = list(src.names), list(src.reports)
    for some in (funds, *([f] for f in funds)):
        check_through(ledger, src, tickers, some, fv.through_funds(con, [*tickers, *some], src.names))
    return ledger


def report(s: dict) -> str:
    lines = [f"Fund figures traced to the N-PORT filings: {s['passed']:,} of {s['checked']:,}"]
    lines += [f"  {k}: {v['passed']:,} of {v['checked']:,}" for k, v in s["by_card"].items()]
    lines += [f"    failed: {f['ticker']} | {f['card']} | {f['where']} | {f['printed']} | {f['reason']}"
              for f in s["failures"]]
    return "\n".join(lines)
