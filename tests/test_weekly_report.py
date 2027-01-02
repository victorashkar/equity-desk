"""The weekly report (weekly_report.py): a week made by hand with its exact list
of objections, each reader's own room, what was known by the week's end, the
seal, the source check, the wording, and the page."""

from __future__ import annotations

import copy
import json
from dataclasses import asdict
from datetime import date, timedelta

import duckdb
import pytest

from equity_desk import assistant as asst
from equity_desk import config
from equity_desk import holdout as ho
from equity_desk import rule_loop as loop
from equity_desk import rules_backtest as rb
from equity_desk import weekly_inputs as wi
from equity_desk import weekly_report as wr
from equity_desk.views import weekly as view

WEEK = wi.Week.parse("2024-W18")          # Monday 29 April to Sunday 5 May 2024
SYMBOLS = ("AAA", "SPY", "NEW")
MONDAY_AFTER = date(2024, 5, 6)


# ------------------------------------------------------------------ a week made by hand

def _index(days: list[date], last_week: float) -> list[float]:
    """100 before the week, alternating with 101 so that there is a volatility;
    the last close before the week is 100 and the week's last is 100 x (1 + last_week)."""
    before = [d for d in days if d < WEEK.start]
    values = {d: 100.0 + (len(before) - 1 - i) % 2 for i, d in enumerate(before)}
    return [values.get(d, 100.0 * (1 + last_week)) for d in days]


def hand_made() -> duckdb.DuckDBPyConnection:
    """AAA fell 4% in the week its filing showed growth; SPY rose 1.5%; NEW has
    20 returns. The sealed quarter starts long after the week. The Canadian
    inflation figure stopped in October 2023."""
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE SCHEMA raw; CREATE SCHEMA staging; CREATE SCHEMA mart;
        CREATE TABLE raw.prices (symbol VARCHAR, asset_class VARCHAR, date DATE, close DOUBLE, source_url VARCHAR);
        CREATE TABLE mart.total_return_index (symbol VARCHAR, asset_class VARCHAR, date DATE, total_return_index DOUBLE);
        CREATE TABLE raw.companies (ticker VARCHAR, name VARCHAR);
        CREATE TABLE raw.filings (ticker VARCHAR, accession VARCHAR, url VARCHAR, filing_date VARCHAR);
        CREATE TABLE staging.figure_vintages (ticker VARCHAR, basis VARCHAR, concept VARCHAR, fiscal_year BIGINT,
            fiscal_quarter INTEGER, period_end DATE, value DOUBLE, tag VARCHAR, accession VARCHAR, form VARCHAR,
            filed DATE, known_from DATE);
        CREATE TABLE raw.treasury_yields (date DATE, tenor VARCHAR, yield_pct DOUBLE);
        CREATE TABLE raw.macro_concepts (concept VARCHAR, label VARCHAR, unit VARCHAR, max_age_months INTEGER,
            max_age_months_quarterly INTEGER);
        CREATE TABLE staging.stg_macro_values (currency VARCHAR, concept VARCHAR, provider VARCHAR, series_id VARCHAR,
            frequency VARCHAR, period_end DATE, value DOUBLE, known_from DATE, known_to DATE);
        INSERT INTO raw.companies VALUES ('AAA', 'AAA INC'), ('BBB', 'BBB CORP');
        INSERT INTO raw.macro_concepts VALUES ('inflation', 'Consumer price inflation', '% on a year earlier', 3, 5)""")
    for symbol, first, change in (("AAA", date(2022, 1, 3), -0.04), ("SPY", date(2022, 1, 3), 0.015),
                                  ("NEW", date(2024, 4, 15), 0.0)):
        days = [first + timedelta(days=i) for i in range((date(2025, 12, 31) - first).days + 1)]
        days = [d for d in days if d.weekday() < 5]
        rows = [(symbol, "stock", d, x) for d, x in zip(days, _index(days, change))]
        con.executemany("INSERT INTO mart.total_return_index VALUES (?, ?, ?, ?)", rows)
        con.executemany("INSERT INTO raw.prices VALUES (?, ?, ?, ?, 'https://prices.example')", rows)
    con.executemany("INSERT INTO staging.figure_vintages VALUES (?, 'quarter', ?, ?, 1, ?, ?, 'Tag', ?, '10-Q', ?, ?)", [
        ("AAA", "revenue", 2023, date(2023, 3, 31), 200e6, "0000000001-23-000001", date(2023, 5, 2), date(2023, 5, 2)),
        ("AAA", "operating_income", 2023, date(2023, 3, 31), 50e6, "0000000001-23-000001", date(2023, 5, 2), date(2023, 5, 2)),
        ("AAA", "net_income", 2023, date(2023, 3, 31), 40e6, "0000000001-23-000001", date(2023, 5, 2), date(2023, 5, 2)),
        ("AAA", "revenue", 2024, date(2024, 3, 31), 250e6, "0000000001-24-000001", date(2024, 5, 1), date(2024, 5, 1)),
        ("AAA", "operating_income", 2024, date(2024, 3, 31), 40e6, "0000000001-24-000001", date(2024, 5, 1), date(2024, 5, 1)),
        ("AAA", "net_income", 2024, date(2024, 3, 31), 44e6, "0000000001-24-000001", date(2024, 5, 1), date(2024, 5, 1)),
        # Filed on the Monday after the week.
        ("BBB", "revenue", 2024, date(2024, 3, 31), 777e6, "0000000002-24-000002", MONDAY_AFTER, MONDAY_AFTER)])
    con.execute("INSERT INTO raw.filings VALUES ('AAA', '0000000001-24-000001', 'https://filing.example', '2024-05-01')")
    con.executemany("INSERT INTO raw.treasury_yields VALUES (?, ?, ?)", [
        (d, tenor, y) for d, ys in ((date(2024, 4, 26), (5.4, 5.0, 4.6)), (date(2024, 5, 3), (5.4, 4.9, 4.55)),
                                    (MONDAY_AFTER, (9.9, 9.9, 9.9)))
        for tenor, y in zip(("3 Mo", "2 Yr", "10 Yr"), ys)])
    forever = date(9999, 12, 31)
    con.executemany("INSERT INTO staging.stg_macro_values VALUES (?, 'inflation', 'FRED', ?, 'M', ?, ?, ?, ?)", [
        *[(c, f"CPI{c}", date(2024, 3, 31), 2.0, date(2024, 4, 20), forever)
          for c in wr.CURRENCIES if c not in ("EUR", "CAD")],
        ("EUR", "CPIEUR", date(2024, 3, 31), 2.43, date(2024, 4, 18), forever),
        ("EUR", "CPIEUR", date(2024, 4, 30), 2.38, date(2024, 5, 2), MONDAY_AFTER),
        ("EUR", "CPIEUR", date(2024, 4, 30), 8.88, MONDAY_AFTER, forever),        # revised on the Monday
        ("CAD", "CPICAD", date(2023, 10, 31), 3.1, date(2023, 11, 21), forever)])
    return con


BUY = "Buy when the close is above the 50-day average; sell when the close is below the 50-day average."
OTHER = "Buy when the close is above the 100-day average; sell when the close is below the 50-day average."


def record(number: int, failed: dict[str, str], sentence: str = BUY, change=None, trades: int = 44) -> dict:
    checks = tuple(loop.Check(k, k not in failed, failed.get(k, "Passed.")) for k in loop.LABELS)
    return json.loads(json.dumps(asdict(loop.Version(
        number, sentence, "code", rb.Settings(), change, checks, trades, 12_000.0, 11_000.0, 0.05, number))))


def idea(i: int, symbol: str, versions: list[dict], status: str, ended: str | None, at="2024-05-02T10:00:00") -> dict:
    return {"id": i, "symbol": symbol, "period": "all", "through": "2024-01-31", "status": status, "ended_by": ended,
            "reason": "", "started_at": at, "versions": versions}


CHANGE = loop.Change(loop.CHANCE, "buy condition", "the close is above the 50-day average",
                     "the close is above the 100-day average", loop.WHY[loop.CHANCE])
RUNS = [
    idea(1, "AAA", [record(1, {loop.CHANCE: "90 of 1,000 random rules did as well."}),
                    record(2, {}, OTHER, CHANGE)], loop.SURVIVING, None),
    idea(2, "SPY", [record(1, {loop.TRADES: "12 trades; at least 30 are needed."}, trades=12)], loop.DROPPED,
         loop.TRADES),
    idea(3, "AAA", [record(1, {loop.CHANCE: "400 of 1,000 random rules did as well.",
                               loop.COST: "At 20 basis points a side the rule ended at $9,000.00, buy and hold at "
                                          "$10,900.00."})], loop.DROPPED, loop.CHANCE)]


@pytest.fixture
def made():
    con = hand_made()
    yield con
    con.close()


@pytest.fixture
def report(made) -> dict:
    return wr.build(made, WEEK, SYMBOLS, RUNS)


def statements(report: dict, reader: str) -> list[str]:
    return [s["text"] for r in report["readers"] if r["key"] == reader for s in r["statements"]]


def test_the_hand_made_week_gives_exactly_these_objections(report):
    """NEW: 10 closes before the week and 5 in it, so 14 returns. AAA: 100 to 96
    while revenue went from 200 to 250 and net income from 40 to 44. SPY and the
    10-year yield (4.60 to 4.55, under the 0.10 that counts) do not disagree."""
    assert [(o["kind"], o["text"]) for o in report["objections"]] == [
        ("Small sample", "NEW has 14 daily returns, and 60 are needed [F3]."),
        ("Small sample", "Idea 2 on SPY, version 1: 12 trades; at least 30 are needed [F10]."),
        ("Stale data", "Too old to use, with the newest period known: Canada, consumer price inflation "
                       "(October 2023) [F8]."),
        ("Readers disagree", "AAA fell 4.0% over the week, while its filing shows revenue and net income both above "
                             "a year earlier [F1, F4, F5]."),
        ("Fails at twice the cost", "Idea 3 on AAA, version 1: at 20 basis points a side the rule ended at "
                                    "$9,000.00, holding throughout at $10,900.00 [F11]."),
        ("Not told apart from chance", "Idea 3 on AAA, version 1: 400 of 1,000 random rules did as well [F11].")]


def test_the_readers_sentences_by_hand(report):
    assert statements(report, wi.FILINGS) == [
        "Aaa Inc (AAA), 10-Q filed 2024-05-01 for the quarter ended 2024-03-31, with changes from a year earlier: "
        "revenue $250m, up 25.0% from $200m; operating income $40m, down 20.0% from $50m; net income $44m, up 10.0% "
        "from $40m [F4, F5]."]
    price = statements(report, wi.PRICE)
    assert price[0].startswith("AAA fell 4.0% over the week with dividends reinvested, from the close of 2024-04-26 "
                               "to the close of 2024-05-03; over the year to then its volatility was ")
    assert price[1].startswith("SPY rose 1.5% over the week")
    assert price[2].endswith("its 14 daily returns stored by then are too few for a volatility or a drawdown, which "
                             "need 60 [F3].")
    assert statements(report, wi.MACRO) == [
        "On 2024-05-03 the Treasury curve stood at 5.40% for 3 months, 4.90% for 2 years and 4.55% for 10 years; the "
        "10-year yield was 0.35 points below the 2-year one; since 2024-04-26 the 10-year yield fell 0.05 points "
        "[F6].",
        "Euro area, consumer price inflation: 2.38% on a year earlier for April 2024, known from 2024-05-02; for "
        "March 2024 it is 2.43% on a year earlier [F7].",
        "Canada, consumer price inflation: no current value; the newest known is for October 2023 [F8]."]
    kinds = {s["id"]: (s["kind"], s["cite"]) for s in report["sources"]}
    assert kinds["F4"] == ("accession", "10-Q 0000000001-24-000001")
    assert kinds["F7"] == ("series", "series FRED CPIEUR") and kinds["F8"] == ("series", "series FRED CPICAD")
    assert kinds["F11"] == ("run", "stored run: rule log, idea 3 on AAA, 2024-05-02")


def test_the_market_and_the_macro_reader_can_disagree(made):
    """A rise of 0.20 points points down, SPY's 1.5% up; the reverse for a fall of SPY."""
    made.execute("UPDATE raw.treasury_yields SET yield_pct = 4.80 WHERE date = DATE '2024-05-03' AND tenor = '10 Yr'")
    found = [o["text"] for o in wr.build(made, WEEK, ("SPY",), [])["objections"] if o["kind"] == "Readers disagree"]
    assert found == ["SPY rose 1.5% over the week, while the 10-year Treasury yield rose 0.20 points, which lowers what "
                     "later cash flows are worth today [F1, F4]."]


def test_surviving_and_dropped_ideas_get_the_same_lines(report):
    ideas = report["ideas"]
    assert ideas["summary"] == "3 ideas in 4 versions: 1 surviving, 2 dropped [F12]."
    assert [c["fate"] for c in ideas["cards"]] == ["surviving", "dropped", "dropped"]
    names = ["Written", "Versions tried", "What the critic changed", "Last version", "The check that ended it"]
    assert all([name for name, _ in c["lines"]] == names for c in ideas["cards"])
    lines = [dict(c["lines"]) for c in ideas["cards"]]
    assert lines[0]["Written"] == ["Enter when the close is above the 50-day average; leave when the close is below "
                                   "the 50-day average [F9]."]
    assert lines[0]["Versions tried"] == ["2 versions; 2 settings tried on AAA by then [F9]."]
    assert lines[0]["What the critic changed"] == [
        "For 'not told apart from chance' the entry condition went from 'the close is above the 50-day average' to "
        "'the close is above the 100-day average' [F9]."]
    assert lines[0]["The check that ended it"] == ["None: version 2 failed none of the five checks [F9]."]
    assert lines[1]["What the critic changed"] == ["Nothing."]
    assert lines[1]["The check that ended it"] == ["Too few trades: 12 trades; at least 30 are needed [F10]."]


# ------------------------------------------------------------------ each reader's own inputs

def _tables(own) -> set[str]:
    return {f"{s}.{t}" for s, t in own.execute("SELECT table_schema, table_name FROM information_schema.tables")
            .fetchall()}


def test_a_room_holds_its_readers_tables_and_nothing_else(made, tmp_path):
    other = tmp_path / "other.csv"
    other.write_text("a\n1\n")
    outside = made.execute("SELECT 1 AS a").df()      # a variable DuckDB could otherwise read  # noqa: F841
    want = {wi.PRICE: {"mart.total_return_index", "main.history"},
            wi.FILINGS: {"main.companies", "main.figures", "main.filings"},
            wi.MACRO: {"main.yields", "main.concepts", "main.series"}}
    for key, tables in want.items():
        own = wi.room(made, key, WEEK, SYMBOLS)
        assert _tables(own) == tables
        for theirs in set().union(*want.values()) - tables | {"raw.prices", "staging.figure_vintages"}:
            with pytest.raises(duckdb.CatalogException):
                own.execute(f"SELECT * FROM {theirs}")
        for sql in (f"SELECT * FROM '{other}'", "SELECT * FROM outside", f"ATTACH '{tmp_path / 'x.duckdb'}'",
                    "SET enable_external_access = true"):
            with pytest.raises(duckdb.Error):
                own.execute(sql)
        own.close()


def test_a_reader_says_the_same_whatever_the_others_data_say(made, report):
    """Change every other reader's figures: only the changed reader's sentences move."""
    def bodies(r, key):
        return [asst._CITATION.sub("", t) for t in statements(r, key)]
    for key, change in ((wi.PRICE, "UPDATE mart.total_return_index SET total_return_index = total_return_index "
                                   "* (1 + 0.3 * (date >= DATE '2024-04-29')::INT)"),
                        (wi.FILINGS, "UPDATE staging.figure_vintages SET value = value * 3 WHERE fiscal_year = 2024"),
                        (wi.MACRO, "UPDATE raw.treasury_yields SET yield_pct = yield_pct + 1")):
        con = hand_made()
        con.execute(change)
        got = wr.build(con, WEEK, SYMBOLS, RUNS)
        con.close()
        assert [k for k in wr.READERS if bodies(got, k) != bodies(report, k)] == [key]


def test_the_skeptic_is_given_sentences_and_runs_only(made, monkeypatch):
    seen = []
    real = wr.skeptic
    monkeypatch.setattr(wr, "skeptic", lambda *args: seen.append(args) or real(*args))
    wr.build(made, WEEK, SYMBOLS, RUNS)
    (readings, runs), = seen
    assert all(type(r) is wr.Reading and all(type(s) is wr.Statement for s in r.statements) for r in readings)
    assert [d for d, _ in runs] == RUNS and all(isinstance(at, str) for _, at in runs)


# ------------------------------------------------------------------ known by the week's end

def test_what_came_on_the_monday_after_does_not_appear(made, report):
    text = wr.dumps(report)
    assert "BBB" not in text and "777" not in text and "8.88" not in text and "9.90" not in text
    assert MONDAY_AFTER.isoformat() not in text
    # In the next week it does, with the revised figure.
    later = wr.dumps(wr.build(made, wi.Week.parse("2024-W19"), SYMBOLS, []))
    assert "$777m" in later and "8.88%" in later
    # Without the later rows the week is the same to the byte, and so is a second build.
    made.execute("""DELETE FROM staging.figure_vintages WHERE known_from > DATE '2024-05-05';
                    DELETE FROM raw.treasury_yields WHERE date > DATE '2024-05-05';
                    DELETE FROM staging.stg_macro_values WHERE known_from > DATE '2024-05-05'""")
    assert wr.dumps(wr.build(made, WEEK, SYMBOLS, RUNS)) == text == wr.dumps(wr.build(made, WEEK, SYMBOLS, RUNS))


def test_an_idea_belongs_to_the_week_it_was_run_in(tmp_path):
    log = ho.RuleLog(tmp_path / "log.sqlite")
    with log._connect() as con:
        for day in ("2024-04-28T23:59:59", "2024-04-29T00:00:00", "2024-05-05T23:59:59", "2024-05-06T00:00:00"):
            con.execute("INSERT INTO ideas (symbol, period, through, status, started_at) VALUES "
                        "('KO', 'all', '2024-01-31', 'testing', ?)", [day])
    assert [d["id"] for d in wr.ideas_of(log, WEEK)] == [2, 3]


def test_weeks_are_iso_weeks():
    assert (WEEK.start, WEEK.end) == (date(2024, 4, 29), date(2024, 5, 5))
    assert wi.Week.of(date(2027, 1, 1)).key == "2026-W53"        # a Friday in the last week of 2026
    for bad in ("2024-18", "2025-W53", "2024-W00", "../2024-W18", "", None):
        with pytest.raises(ValueError):
            wi.Week.parse(bad)


# ------------------------------------------------------------------ the seal

def test_no_sealed_price_is_read(wh):
    """The stored KO and SPY behind views in which reading a sealed price is an
    error of the database. A week that ends inside the sealed part, one across its
    start and one before it are all built."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw; CREATE SCHEMA mart; CREATE SCHEMA real")
    last = wi.open_through(wh, "KO")
    assert last == rb.load(wh, "KO")[0][-1].date == wi.open_through(wh, "SPY")
    for table, columns in (("raw.prices", ("open", "high", "low", "close", "adj_close")),
                           ("mart.total_return_index", ("close", "price_index", "total_return_index"))):
        name = table.split(".")[1]
        con.register("rows_", wh.execute(f"SELECT * FROM {table} WHERE symbol IN ('KO', 'SPY')").df())
        con.execute(f"CREATE TABLE real.{name} AS SELECT * REPLACE (date::DATE AS date) FROM rows_")
        con.unregister("rows_")
        guard = ", ".join(f"CASE WHEN date > DATE '{last}' THEN error('a sealed price was read')::DOUBLE ELSE {c} "
                          f"END AS {c}" for c in columns)
        con.execute(f"CREATE VIEW {table} AS SELECT * REPLACE ({guard}) FROM real.{name}")
    with pytest.raises(duckdb.Error, match="sealed"):
        con.execute("SELECT max(total_return_index) FROM mart.total_return_index").fetchall()
    said = {}
    for key in ("2024-W18", "2024-W25", "2024-W40"):
        week = wi.Week.parse(key)
        own = wi.room(con, wi.PRICE, week, ("KO", "SPY"))
        said[key] = wr.price_reader(own, week, ("KO", "SPY"), 1)[0].statements
        own.close()
    con.close()
    assert "sealed" not in said["2024-W18"][0].text
    assert f"to the close of {last}, the last before its sealed part" in said["2024-W25"][0].text
    assert [s.text for s in said["2024-W40"]] == [
        "The closes of KO and SPY this week are in the sealed part of their history, so they were not read."]


# ------------------------------------------------------------------ the source check

def test_a_changed_number_or_citation_fails_the_report(report):
    assert wr.faults(report) == []
    places = {
        "a reader": lambda r: r["readers"][1]["statements"][0], "the skeptic": lambda r: r["objections"][3]}
    for name, place in places.items():
        for old, new in (("4.0%", "4.1%"), ("$250m", "$251m"), ("[F1, F4, F5]", "[F2]"), ("[F4, F5]", "")):
            changed = copy.deepcopy(report)
            s = place(changed)
            if old not in s["text"]:
                continue
            s["text"] = s["text"].replace(old, new)
            assert wr.faults(changed), (name, old)
            with pytest.raises(wr.ReportError):
                wr.demand(changed)
    for path in ("summary", "card"):
        changed = copy.deepcopy(report)
        if path == "summary":
            changed["ideas"]["summary"] = changed["ideas"]["summary"].replace("1 surviving", "2 surviving")
            changed["ideas"]["summary"] = changed["ideas"]["summary"].replace("3 ideas", "5 ideas")
        else:
            changed["ideas"]["cards"][1]["lines"][3][1][0] = "13 trades [F10]."
        assert wr.faults(changed), path


def test_every_figure_has_a_citation_and_every_source_is_named(report):
    for t in wr.sentences(report):
        for s in asst.answer_sentences(t):
            if asst.numbers_in(asst._NAMES_WITH_DIGITS.sub(" ", s)):
                assert wr.cited(s), s
    assert {s["kind"] for s in report["sources"]} == {"accession", "series", "run"}
    used = {i for t in wr.sentences(report) for i in wr.cited(t)}
    assert used == {s["id"] for s in report["sources"]}


class Model:
    """A local model that answers each sentence with `change(sentence)`."""
    model = "test-model"

    def __init__(self, change):
        self.change = change

    def generate(self, system, prompt):
        return self.change(prompt)


@pytest.mark.parametrize("change", [
    lambda t: t.replace("4.0%", "4.5%"), lambda t: t.replace("[F1]", "[F2]"), lambda t: t.replace(" [F1]", ""),
    lambda t: t.replace("fell", "rose"), lambda t: t.replace("AAA fell", "Time to sell: AAA fell"),
    lambda t: t.replace("2024-04-26", "x").replace("2024-05-03", "2024-04-26").replace("x", "2024-05-03"),
    lambda t: f"{t} It was the 3rd fall.", lambda t: ""])
def test_a_rewording_that_changes_a_fact_is_thrown_away(report, change):
    before = report["readers"][0]["statements"][0]["text"]
    wr.reword(report, Model(lambda t: change(t) if t == before else t))
    assert report["readers"][0]["statements"][0] == {"text": before, "state": "said"}
    assert "reworded_by" not in report


def test_a_rewording_with_the_same_facts_is_kept_beside_the_original(report):
    original = wr.dumps(report)
    assert wr.reword(report, Model(lambda t: t.replace("over the week", "during the week"))) == 3
    s = report["readers"][0]["statements"][0]
    assert "during the week" in s["reworded"] and "over the week" in s["text"]
    assert wr.faults(report) == [] and wr.dumps(wr.plain(report)) == original
    html = view.page(report)
    assert "AAA fell 4.0% during the week" in html and "reworded by the local model test-model" in html
    s["reworded"] = s["reworded"].replace("4.0%", "4.5%")
    assert "Report not shown" in view.page(report)


def test_a_model_that_is_gone_changes_nothing(report):
    def gone(_):
        raise OSError("connection refused")
    original = wr.dumps(report)
    assert wr.reword(report, Model(gone)) == 0 and wr.dumps(report) == original


# ------------------------------------------------------------------ empty weeks

def test_an_empty_week_says_so_and_is_not_padded(made):
    r = wr.build(made, wi.Week.parse("2021-W10"), (), [])
    price, filings, macro = r["readers"]
    assert (price["statements"], price["nothing"]) == ([], "The watchlist is empty, so there is no price to read.")
    assert (filings["statements"], filings["nothing"]) == ([], "No stored 10-K or 10-Q was filed in this week.")
    assert {s["state"] for s in macro["statements"]} == {"missing"}
    assert r["ideas"] == {"summary": "No idea was run in this week.", "cards": []}
    assert r["sources"] == []
    html = view.page(r)
    assert "No idea was run in this week." in html and "wk-idea\"" not in html


def test_a_week_with_nothing_to_object_to_says_that(made):
    made.execute("DELETE FROM staging.stg_macro_values WHERE currency = 'CAD'")
    made.execute("INSERT INTO staging.stg_macro_values VALUES ('CAD', 'inflation', 'FRED', 'CPICAD', 'M', "
                 "'2024-03-31', 2.9, '2024-04-16', '9999-12-31')")
    r = wr.build(made, WEEK, ("SPY",), [])
    assert r["objections"] == [] and view.NO_OBJECTION in view.page(r).replace("&#x27;", "'")


# ------------------------------------------------------------------ the stored weeks

EXAMPLES = sorted(config.WEEKLY_EXAMPLES.glob("*.json"))


def test_the_examples_are_committed():
    assert [p.stem for p in EXAMPLES] == ["2024-W18", "2026-W53"]


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_a_stored_week_is_the_same_when_built_again(wh, path):
    assert wr.dumps(wr.rebuilt(wh, wr.read(path))) == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_stored_week_is_a_study_and_gives_no_advice(path):
    import re
    html = view.page(wr.read(path))
    assert "Report not shown" not in html
    body = re.sub(r"<[^>]+>", " ", html[html.index("<body"):])
    assert "study on past prices" in body and "not financial advice" in body
    # Written out here rather than taken from the module.
    for word in ("buy", "sell", "bought", "sold", "purchase", "price target", "target price", "hit rate", "win rate",
                 "recommend", "undervalued", "overvalued"):
        assert not re.search(rf"\b{word}", body, re.I), word


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_the_stored_runs_are_what_the_loop_finds(wh, path, tmp_path):
    """The ideas of an example week, run again on the committed prices."""
    from equity_desk import rule_text as rt
    stored = wr.read(path)["runs"]
    log = ho.RuleLog(tmp_path / "log.sqlite")
    for d in stored:
        again = loop.run(wh, log, d["symbol"], rt.sentence(rt.parse(d["versions"][0]["sentence"])))
        assert again.versions == loop.Idea.read(d).versions and again.status == d["status"]


def test_an_apple_filing_of_the_example_against_the_stored_facts(wh):
    """Apple's quarter to 30 March 2024: $90,753m against $94,836m (10-Q of 3 May 2024)."""
    r = wr.read(config.WEEKLY_EXAMPLES / "2024-W18.json")
    apple = next(t for t in statements(r, wi.FILINGS) if "(AAPL)" in t)
    assert "revenue $90,753m, down 4.3% from $94,836m" in apple and round(1 - 90753 / 94836, 3) == 0.043
    (now,), (then,) = (wh.execute("SELECT value FROM staging.quarterly_fundamentals WHERE ticker = 'AAPL' AND concept = "
                                  "'revenue' AND fiscal_quarter = 2 AND fiscal_year = ?", [y]).fetchone()
                       for y in (2024, 2023))
    assert (now, then) == (90_753e6, 94_836e6)
    closes = dict(wh.execute("SELECT date, close FROM raw.prices WHERE symbol = 'AAPL' AND date IN "
                             "('2024-04-26', '2024-05-03')").fetchall())
    assert f"rose {closes[date(2024, 5, 3)] / closes[date(2024, 4, 26)] - 1:.1%}" in statements(r, wi.PRICE)[0]


# ------------------------------------------------------------------ the command and the page

def test_the_command_stores_a_week_and_keeps_its_symbols(made, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "WEEKLY_DIR", tmp_path / "weekly")
    monkeypatch.setattr(config, "WEEKLY_EXAMPLES", tmp_path / "none")
    monkeypatch.setattr("equity_desk.warehouse.build", lambda *a, **k: made)
    from equity_desk.watchlist import WatchlistStore
    lists = WatchlistStore(config.WATCHLIST_DB)
    lists.create("Mine")
    lists.add("Mine", "AAA")
    assert wr.main(["--week", "2024-W18"]) == 0
    path = tmp_path / "weekly" / "2024-W18.json"
    first = path.read_bytes()
    assert wr.read(path)["symbols"] == ["AAA"] and "Stored in" in capsys.readouterr().out
    lists.add("Mine", "SPY")
    assert wr.main(["--week", "2024-W18"]) == 0 and path.read_bytes() == first
    assert wr.main(["--check"]) == 0 and "all the same" in capsys.readouterr().out
    path.write_text(path.read_text().replace("4.0%", "4.1%"))
    assert wr.main(["--check"]) == 1
    with pytest.raises(SystemExit, match="is not a week"):
        wr.main(["--week", "May"])


def test_the_page_has_an_address_by_week(wh, tmp_path, monkeypatch, report):
    from equity_desk.app import create_app
    monkeypatch.setattr(config, "WEEKLY_DIR", tmp_path)
    (tmp_path / "2024-W19.json").write_text(wr.dumps({**report, "week": "2024-W19"}))
    web = create_app(wh, llm=None).server.test_client()
    home = web.get("/weekly").get_data(as_text=True)
    assert home.index("2026-W53") < home.index("2024-W19") < home.index("2024-W18")
    got = web.get("/weekly/2024-W19?theme=dark")
    html = got.get_data(as_text=True)
    assert got.status_code == 200 and 'data-bs-theme="dark"' in html
    assert "/weekly/2024-W18?theme=dark" in html and "/weekly/2026-W53?theme=dark" in html
    assert web.get("/weekly/2024-W20").status_code == 404
    assert web.get("/weekly/2024-W19.json").status_code == 404
    assert "<script>" not in web.get("/weekly/<script>").get_data(as_text=True)
    assert 'href="/weekly"' in json.dumps(create_app(wh, llm=None).layout.to_plotly_json(), default=str) \
        or any(getattr(c, "id", None) == "weekly-link" for c in create_app(wh, llm=None).layout._traverse())


def test_every_citation_on_the_page_leads_to_its_source(report):
    import re
    html = view.page(report)
    targets = set(re.findall(r'href="#(F\d+)"', html))
    assert targets and targets == set(re.findall(r'<li id="(F\d+)">', html))


def test_the_stylesheet_uses_defined_tokens_and_prints_light():
    import re
    from equity_desk.views import theme
    css = view.WEEKLY_CSS.read_text(encoding="utf-8")
    names = {**theme.tokens()["root"], **theme.tokens()["light"]}
    assert set(re.findall(r"var\(--ed-([\w-]+)\)", css)) <= set(names)
    printed = view.stylesheet().rsplit("@media print", 1)[1]
    assert f"--ed-surface: {theme.tokens()['light']['surface']}" in printed


def test_the_readme_and_the_guide_quote_the_stored_weeks():
    root = config.ROOT
    guide = " ".join((root / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    w18, w53 = (wr.read(config.WEEKLY_EXAMPLES / f"{k}.json") for k in ("2024-W18", "2026-W53"))
    assert len(statements(w18, wi.FILINGS)) == 41 and "41 filings came in" in guide
    assert len(w18["objections"]) == 7 and "seven objections" in readme and "other six objections" in guide
    apple = next(t for t in statements(w18, wi.FILINGS) if "(AAPL)" in t)
    assert "net income $23,636m, down 2.2%" in apple and "net income of $23,636m, down 2.2%" in guide
    assert any(o["text"].startswith("AAPL rose 8.3% over the week, while its filing") for o in w18["objections"])
    assert "AAPL rose 8.3% over the week" in guide and "Apple, up 8.3% in the week" in readme
    operating = next(o["text"] for o in w18["objections"] if "No operating income" in o["text"])
    assert len(wr.cited(operating)) == 18 and "18 of them operating income" in guide
    assert w18["ideas"]["cards"] == []
    assert w53["ideas"]["summary"].startswith("3 ideas in 10 versions: 0 surviving, 3 dropped")
    assert "in 10 versions. All three were dropped" in guide and "all three dropped" in readme
    spy = dict(w53["ideas"]["cards"][1]["lines"])["Last version"][0]
    for shown in ("$12,143.07", "$23,915.26"):
        assert shown in spy and shown in guide
