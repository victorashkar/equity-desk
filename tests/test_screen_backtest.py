"""The Screener's 'Test this screen': mart.screen_ranks, screen_holdings and
screen_months (dbt SQL), screen_backtest.py and its section.

The first tests run the real SQL on six made-up companies whose ranks,
weights, dividend, turnover, cost and values are worked by hand in the
comments; the others use the committed extract.
"""

import csv
import json
import random
import re
from datetime import date

import duckdb
import pytest

from equity_desk import config
from equity_desk import evaluation as E
from equity_desk import screen_backtest as sb
from equity_desk import transform as tf
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import screen_backtest as view
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

# ---------------------------------------------------------------- six companies by hand
#
# Ranking dates: 31 January, 28 February and 31 March 2020 (each the last
# trading day of its month); the purchases follow on the next trading days,
# 3 February, 2 March and 1 April.
DAYS = ("2020-01-31", "2020-02-03", "2020-02-28", "2020-03-02", "2020-03-31", "2020-04-01")
PRICES = {   # close on each day; A halves between the ranking and the purchase
    "A": (20.00, 10.00, 10.00, 11.00, 11.00, 11.00),
    "B": (10.00, 10.00, 10.00, 9.00, 9.00, 9.90),
    "C": (10.00, 10.00, 10.00, 10.00, 10.00, 10.00),
    "D": (10.00, 10.00, 10.00, 10.00, 10.00, 10.00),
    "E": (10.00, 10.00, 10.00, 12.00, 12.00, 12.00),
    "F": (10.00, 10.00, 10.00, 10.00, 10.00, 9.00),
    "G": (10.00, 10.00, 10.00, 10.00, 10.00, 10.00),    # a loss: never ranked
    "H": (None, None, None, 10.00, 10.00, 10.00),       # listed in March
}
DIVIDEND = ("A", "2020-02-28", 0.50)
PE = {       # at the three ranking dates
    "A": (8.0, 13.0, 13.0), "B": (10.0, 9.0, 9.0), "C": (12.0, 11.0, 11.0),
    "D": (15.0, 15.0, 15.0), "E": (20.0, 20.0, 20.0), "F": (40.0, 40.0, 40.0),
    "G": (None, None, None), "H": (None, None, None),
}


@pytest.fixture(scope="module")
def six():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE SCHEMA staging; CREATE SCHEMA mart;
        CREATE TABLE staging.stg_companies (ticker VARCHAR, name VARCHAR);
        CREATE TABLE staging.stg_prices (symbol VARCHAR, asset_class VARCHAR, date DATE, close DOUBLE);
        CREATE TABLE staging.stg_dividends (symbol VARCHAR, ex_date DATE, amount DOUBLE);
        CREATE TABLE mart.multiples_history (ticker VARCHAR, month_end DATE, basis VARCHAR,
            period_end DATE, figures_known_from DATE, shares_filed DATE, pe DOUBLE, ev_ebit DOUBLE,
            ev_revenue DOUBLE, pe_reason VARCHAR, ev_ebit_reason VARCHAR, ev_revenue_reason VARCHAR)""")
    for t, closes in PRICES.items():
        con.execute("INSERT INTO staging.stg_companies VALUES (?, ?)", [t, f"Company {t}"])
        for d, c in zip(DAYS, closes):
            if c is not None:
                con.execute("INSERT INTO staging.stg_prices VALUES (?, 'stock', ?, ?)", [t, d, c])
        for d, pe, close in zip(DAYS[::2], PE[t], closes[::2]):
            if close is not None:
                con.execute("INSERT INTO mart.multiples_history VALUES (?, ?, 'TTM', '2019-12-31', "
                            "'2020-01-30', '2020-01-30', ?, NULL, NULL, ?, 'x', 'x')",
                            [t, d, pe, None if pe else "loss: net income not positive"])
    con.execute("INSERT INTO staging.stg_dividends VALUES (?, ?, ?)", DIVIDEND)
    models = tf.load_models()
    for name in ("total_return_index", "screen_ranks", "screen_holdings", "screen_months"):
        con.execute(f"CREATE TABLE mart.{name} AS {tf.render(models[name], models, {})}")
    yield con
    con.close()


def test_the_ranks_and_who_is_left_out_by_hand(six):
    # 31 January: A 8, B 10 | C 12, D 15 | E 20, F 40. G has a loss, H no close yet.
    rows = six.execute("SELECT ticker, rank, third, reason, ranked_companies, CAST(start_date AS VARCHAR) "
                       "FROM mart.screen_ranks WHERE multiple = 'pe' AND rank_date = '2020-01-31' "
                       "ORDER BY ticker").fetchall()
    start = "2020-02-03"
    assert rows == [("A", 1, 1, None, 6, start), ("B", 2, 1, None, 6, start),
                    ("C", 3, 2, None, 6, start), ("D", 4, 2, None, 6, start),
                    ("E", 5, 3, None, 6, start), ("F", 6, 3, None, 6, start),
                    ("G", None, None, "loss: net income not positive", 6, start),
                    ("H", None, None, "not listed yet: no close by this date", 6, start)]
    # 28 February: A's multiple is now 13, so B 9 and C 11 are the cheapest.
    assert six.execute("SELECT ticker FROM mart.screen_ranks WHERE multiple = 'pe' AND third = 1 "
                       "AND rank_date = '2020-02-28' ORDER BY rank").fetchall() == [("B",), ("C",)]


def test_one_rebalance_by_hand_to_the_cent(six):
    # Cost 10 bps a side = 0.001 of everything bought or sold.
    #
    # 3 February, the cheapest third buys A and B, half each, with $100.00:
    #   traded 1.0 of the value, cost 100.00 x 0.001 = $0.10, invested $99.90.
    #   A's fall from 20 to 10 came before the purchase and is not in the return.
    # To 2 March, dividends reinvested on the ex-date:
    #   A  28 Feb (10.00 + 0.50) / 10.00 = 1.05, then 11.00 / 10.00 = 1.10: 1.155
    #   B  9.00 / 10.00 = 0.90
    #   average (1.155 + 0.90) / 2 = 1.0275
    #   value 99.90 x 1.0275 = 102.64725                        = $102.65
    # 2 March, the new cheapest third is B and C, half each. Weights now:
    #   A 1.155 / 2.055 = 0.562044, B 0.900 / 2.055 = 0.437956, C 0
    #   sell all of A 0.562044, buy B 0.062044 and C 0.5: traded 1.124088
    #   turnover (half of it) 56.2%; cost 102.64725 x 0.001 x 1.124088 = $0.12
    # To 1 April: B 9.90 / 9.00 = 1.10, C 1.00, average 1.05:
    #   (102.64725 - 0.115385) x 1.05 = 107.658459              = $107.66
    r = sb.run(six, "pe", "monthly", 10, min_ranked=6)
    first, second = r.months
    assert (first.start, first.end) == (date(2020, 2, 3), date(2020, 3, 2))
    assert first.traded["1"] == 1.0 and round(100 * 0.001 * first.traded["1"], 2) == 0.10
    assert dict(six.execute("SELECT ticker, holding_return FROM mart.screen_holdings WHERE multiple = 'pe' "
                            "AND frequency = 'monthly' AND rank_date = '2020-01-31' AND third = 1"
                            ).fetchall()) == pytest.approx({"A": 0.155, "B": -0.10}, abs=1e-12)
    assert first.values["1"] == pytest.approx(102.64725, abs=1e-9)
    assert second.traded["1"] == pytest.approx(0.562044 + 0.062044 + 0.5, abs=1e-6)
    assert r.turnover("1") == pytest.approx(0.562044, abs=1e-6)
    assert round(first.values["1"] * 0.001 * second.traded["1"], 2) == 0.12
    assert second.values["1"] == pytest.approx(107.658459, abs=1e-6)
    assert (round(first.values["1"], 2), round(second.values["1"], 2)) == (102.65, 107.66)
    # The most expensive third holds E and F throughout: 99.90 x (1.2 + 1.0) / 2
    # = 109.89. Back to equal weights: E 1.2 / 2.2 = 0.545455, F 0.454545, so
    # 0.045455 of E is sold and as much of F bought: traded 0.090909.
    # Then E 1.0, F 0.9: 109.89 x (1 - 0.0000909) x 0.95 = 104.386.
    assert first.values["3"] == pytest.approx(109.89, abs=1e-9)
    assert second.traded["3"] == pytest.approx(2 * (1.2 / 2.2 - 0.5), abs=1e-12)
    assert second.values["3"] == pytest.approx(104.386, abs=5e-4)
    # All six: 99.90 x (1.155 + 0.9 + 1 + 1 + 1.2 + 1) / 6 = 104.14575.
    assert first.values["all"] == pytest.approx(99.90 * 6.255 / 6, abs=1e-9)


def test_the_gap_its_t_statistic_and_drawdown_by_hand(six):
    # Without costs. Cheapest: +2.75%, +5%; most expensive: +10%, -5%.
    #   gaps -7.25 and +10 points, mean 1.375, sample sd 17.25 / sqrt(2) =
    #   12.1976, standard error 12.1976 / sqrt(2) = 8.625, t = 1.375 / 8.625 = 0.1594
    r = sb.run(six, "pe", "monthly", 0, min_ranked=6)
    assert [m.gap for m in r.months] == pytest.approx([-0.0725, 0.10], abs=1e-12)
    assert r.gap.mean == pytest.approx(0.01375, abs=1e-12)
    assert r.gap.t == pytest.approx(1.375 / 8.625, abs=1e-9) and not r.gap.clear
    assert r.drawdown("3") == (pytest.approx(-0.05, abs=1e-12), date(2020, 4, 1))
    assert r.drawdown("1") == (0.0, date(2020, 2, 3))
    # One calendar year: both months start in 2020.
    (y,) = r.years
    assert (y.year, y.months) == (2020, 2)
    assert y.gap == pytest.approx(1.0275 * 1.05 - 1.1 * 0.95, abs=1e-12)


def test_too_few_companies_are_not_drawn(six):
    r = sb.run(six, "pe", "monthly", 10)          # six ranked, thirty needed
    assert not r.months and "at least 30 companies" in r.problem
    assert r.skipped == [(date(2020, 1, 31), 6), (date(2020, 2, 28), 6)]
    assert sb.run(six, "ev_ebit", "monthly", 10).problem      # nothing ranked at all


def test_a_short_rebalance_restarts_the_test_with_a_full_purchase():
    # Three rebalances with 40, 29 and 40 companies: only the last is drawn,
    # and it buys everything whatever share the mart says was traded.
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA mart; CREATE TABLE mart.screen_months (multiple VARCHAR, "
                "frequency VARCHAR, grp VARCHAR, rank_date DATE, month_start DATE, month_end DATE, "
                "ranked_companies INT, month_return DOUBLE, traded DOUBLE)")
    for m, n in ((1, 40), (2, 29), (3, 40)):
        for g in sb.GROUP_NAMES:
            con.execute("INSERT INTO mart.screen_months VALUES ('pe', 'monthly', ?, ?, ?, ?, ?, 0.0, 0.2)",
                        [g, date(2020, m, 28), date(2020, m + 1, 1), date(2020, m + 2, 1), n])
    r = sb.run(con, "pe", "monthly", 100)
    assert [d for d, _ in r.skipped] == [date(2020, 1, 28), date(2020, 2, 28)]
    assert r.rebalances == [date(2020, 3, 28)] and r.value("1") == pytest.approx(99.0)
    assert r.gap.t is None and view.verdict(r).startswith("One month gives no t-statistic")


@pytest.mark.parametrize("args, words", [
    (("pb", "monthly", 10), "P/E"), (("pe", "daily", 10), "monthly"), (("pe", "monthly", None), "Cost"),
    (("pe", "monthly", -1), "Cost"), (("pe", "monthly", 201), "200")])
def test_a_bad_choice_is_named_not_run(six, args, words):
    r = sb.run(six, *args)
    assert words in r.problem and not r.months


# ---------------------------------------------------------------- the committed extract

def test_every_input_was_filed_by_the_ranking_date_and_the_holding_starts_after_it(wh):
    assert wh.execute("""
        SELECT count(*), count(*) FILTER (WHERE figures_known_from > rank_date OR shares_filed > rank_date
            OR period_end >= rank_date OR start_date <= rank_date)
        FROM mart.screen_ranks WHERE third IS NOT NULL""").fetchone() == (24_120, 0)
    # Coca-Cola on 30 April 2025: the 10-Q filed the next day is not used
    # (tests/test_multiples_history.py works this P/E of 29.35 by hand).
    row = wh.execute("SELECT value, figures_known_from, start_date FROM mart.screen_ranks WHERE ticker = 'KO' "
                     "AND multiple = 'pe' AND rank_date = '2025-04-30'").fetchone()
    assert row == (pytest.approx(29.3517, abs=5e-5), date(2025, 2, 20), date(2025, 5, 1))


def test_companies_without_a_multiple_are_counted_with_the_reason(wh):
    # 29 March 2019: UBER lists in May, CRWD in June ... none of them ranked.
    m = sb.members(wh, "pe", "monthly", date(2019, 3, 29))
    assert len(m.ranked) + len(m.left_out) == 100 and len(m.ranked) == 82
    reasons = {x["ticker"]: x["reason"] for x in m.left_out}
    assert reasons["UBER"].startswith("not listed yet")
    assert all(reasons.values()) and not set(reasons) & {x["ticker"] for x in m.ranked}
    assert [sum(x["third"] == k for x in m.ranked) for k in (1, 2, 3)] == [28, 27, 27]


def test_no_holding_that_is_still_running(wh):
    last = wh.execute("SELECT max(date) FROM raw.prices WHERE asset_class = 'stock'").fetchone()[0]
    for frequency, _ in sb.FREQUENCIES:
        r = sb.run(wh, "pe", frequency)
        assert r.months[-1].end <= last
        ranked = wh.execute("SELECT max(rank_date) FROM mart.screen_ranks").fetchone()[0]
        assert r.rebalances[-1] < ranked and sb.members(wh, "pe", frequency, ranked) is None


def test_later_prices_and_filings_do_not_change_earlier_members(tmp_path, extract_copy, wh):
    """Every price, dividend and filed value after 30 June 2022 is replaced at
    random; the rankings up to that day and the holdings ended by it stay the
    same to the last digit. Splits stay: Yahoo restates every close for them, and
    the marts undo that with the same ratio."""
    cut, rng = "2022-06-30", random.Random(199)
    for path in (extract_copy / "prices").glob("*.csv"):
        with path.open(newline="") as fh:
            reader = csv.DictReader(fh)
            names, rows = reader.fieldnames, list(reader)
        for r in rows:
            if r["date"] > cut and r["close"]:
                k = rng.uniform(0.3, 3.0)
                for c in ("open", "high", "low", "close", "adj_close"):
                    if r.get(c):
                        r[c] = repr(float(r[c]) * k)
        with path.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, names)
            writer.writeheader()
            writer.writerows(rows)
    for path in (extract_copy / "prices").glob("*_dividends.json"):
        path.write_text(json.dumps([{**d, "amount": d["amount"] * rng.uniform(0.3, 3.0)}
                                    if d["date"] > cut else d for d in json.loads(path.read_text())]))
    changed = 0
    for pattern in ("companyfacts_*.json", "xbrl10q_*.json", "xbrl10k_*.json", "coverclasses_*.json"):
        for path in (extract_copy / "sec").glob(pattern):
            doc = json.loads(path.read_text())
            stack = [doc]
            while stack:
                x = stack.pop()
                if isinstance(x, dict):
                    if x.get("filed", "") > cut and isinstance(x.get("val"), (int, float)):
                        x["val"] *= rng.uniform(0.3, 3.0)
                        changed += 1
                    stack.extend(x.values())
                elif isinstance(x, list):
                    stack.extend(x)
            path.write_text(json.dumps(doc))
    assert changed > 10_000
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    ranks = ("SELECT * EXCLUDE (start_index) FROM mart.screen_ranks WHERE rank_date {} ? "
             "ORDER BY multiple, rank_date, ticker")
    before = wh.execute(ranks.format("<="), [cut]).fetchall()
    assert len(before) == 67 * 300 and con.execute(ranks.format("<="), [cut]).fetchall() == before
    held = "SELECT * FROM mart.screen_holdings WHERE end_date <= ? ORDER BY ALL"
    assert con.execute(held, [cut]).fetchall() == wh.execute(held, [cut]).fetchall() != []
    # The change did reach the later rankings.
    later = [c.execute("SELECT ticker FROM mart.screen_ranks WHERE multiple = 'pe' AND third = 1 AND "
                       "rank_date = '2024-06-28' ORDER BY ticker").fetchall() for c in (wh, con)]
    assert later[0] != later[1]
    con.close()


def test_separate_python_from_the_raw_files_agrees_and_catches_a_wrong_mart(wh):
    histories = E.raw_histories()
    fam = E.screen_checks(wh, histories)
    assert (fam.checked, fam.passed) == (73_731, 73_731), fam.failures[:3]
    assert {k: v[0] for k, v in fam.groups.items()} == {
        "member": 36_000, "holding return": 33_483, "monthly value": 4_068, "difference": 18,
        "drawdown": 36, "turnover": 36, "year": 90}
    # One company moved to another third and one return off by a basis point.
    wh.execute("BEGIN")
    try:
        wh.execute("UPDATE mart.screen_ranks SET third = 2 WHERE multiple = 'pe' AND rank = 1 "
                   "AND rank_date = '2020-01-31'")
        wh.execute("UPDATE mart.screen_holdings SET holding_return = holding_return + 0.0001 WHERE "
                   "multiple = 'pe' AND rank = 1 AND frequency = 'yearly' AND rank_date = '2020-03-31'")
        bad = E.screen_checks(wh, histories)
    finally:
        wh.execute("ROLLBACK")
    assert sorted(f["item"] for f in bad.failures) == ["holding return", "member"]


def test_remainders_go_to_the_cheaper_thirds():
    for n, sizes in ((6, [2, 2, 2]), (7, [3, 2, 2]), (8, [3, 3, 2])):
        got = E.raw_thirds({f"T{i}": float(i) for i in range(n)})
        assert [sum(t == k for _, t in got.values()) for k in (1, 2, 3)] == sizes


# ---------------------------------------------------------------- the section

def test_the_section_prints_the_result(wh):
    r = sb.run(wh, "pe", "monthly", 10)
    live, box, values, gap, days = view.screen_panel(wh)
    assert live == view.sentence(r) and days[0] == "2017-02-28" and len(days) == 117
    text = " ".join(vt.text_of(b) for b in box)
    for g in sb.GROUP_NAMES:
        for shown in (f"{r.value(g):,.1f}", f"{r.per_year(g) * 100:.1f}%", f"{r.drawdown(g)[0] * 100:.1f}%",
                      f"{r.turnover(g) * 100:.1f}%"):
            assert shown in text, (g, shown)
    for x in (r.gap, r.gap_double):
        assert f"{x.cost_bps:g} bps per side" in text and f"{x.mean * 100:+.2f} points" in text
        assert f"{x.t:.2f}" in text and str(x.n) in text
    assert "twice the cost" in text and "cannot be told apart from zero" in text
    assert [t.name for t in values.data] == [label for _, label in sb.GROUPS]
    for t, g in zip(values.data, sb.GROUP_NAMES):
        assert list(t.y) == [100.0] + [m.values[g] for m in r.months]
    assert list(gap.data[0].y) == [y.gap * 100 for y in r.years]


def test_the_verdict_follows_the_t_statistic(wh):
    r = sb.run(wh)
    def with_t(t, t2):
        return sb.Result("pe", "monthly", 10.0, None, r.months, [], sb.Gap(10, 117, 0.01, 0.05, t),
                         sb.Gap(20, 117, 0.01, 0.05, t2))
    assert "cannot be told apart from zero" in view.verdict(with_t(-1.99, -1.9))
    clear = view.verdict(with_t(-2.5, -2.4))
    assert "cannot" not in clear and "nine tests" in clear and "hindsight" in clear
    assert "At twice the cost it cannot be told apart from zero" in view.verdict(with_t(2.1, 1.9))


def test_members_show_the_multiple_and_filing_dates_behind_each(wh):
    text = vt.text_of(view.html.Div(view.members_panel(wh, "pe", "monthly", "2025-04-30")))
    assert "bought at the close of 2025-05-01, held to the close of 2025-06-02" in text
    assert re.search(r"KO\s+29\.35x\s+2025-02-20\s+2025-02-20", text)
    assert "Left out: 5 without a P/E" in text and "loss: net income not positive" in text
    assert "No finished holding" in vt.text_of(view.members_panel(wh, "pe", "monthly", None))


def test_the_notice_stands_above_the_chart_and_nothing_is_recommended(wh):
    section = view.screen_section()
    ids = [getattr(c, "id", None) for c in section._traverse()]
    assert ids.index("sb-notice") < ids.index("sb-values") < ids.index("sb-members")
    parts = [section]
    for multiple in sb.LABELS:
        for frequency, _ in sb.FREQUENCIES:
            live, box, *_ = view.screen_panel(wh, multiple, frequency)
            parts += [live, *box, *view.members_panel(wh, multiple, frequency, "2024-03-28")]
    text = " ".join(vt.text_of(p) for p in parts).lower()
    assert "survivorship and selection bias" in text and "chosen in 2026" in text
    for phrase in ("best", "you should", "recommend", "outperform", "beats", "buy now", "currently",
                   "hit rate", "win rate", "winner"):
        assert phrase not in text, phrase
    roadmap = (config.ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    assert "screen_backtest.py" in roadmap[roadmap.index("## Design changes"):]


def test_the_callbacks_answer_and_keep_the_date_when_it_is_still_a_rebalance(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    key = next(k for k in app.callback_map if "sb-live.children" in k)
    outputs = [{"id": i, "property": p} for i, p in re.findall(r"([\w-]+)\.(\w+)", key)]

    def ask(date_shown=None, **change):
        now = {"sb-multiple": "pe", "sb-frequency": "monthly", "sb-cost": 10, "theme-light": True,
               "reduced-motion": True, **change}
        got = client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs, "changedPropIds": ["sb-multiple.value"],
            "inputs": [{"id": i, "property": "data" if i == "reduced-motion" else "value", "value": v}
                       for i, v in now.items()],
            "state": [{"id": "sb-date", "property": "value", "value": date_shown}]})
        assert got.status_code == 200
        return got.get_json()["response"]
    assert ask()["sb-date"]["value"] == "2017-02-28"
    assert ask("2020-03-31", **{"sb-frequency": "yearly"})["sb-date"]["value"] == "2020-03-31"
    assert ask("2020-04-30", **{"sb-frequency": "yearly"})["sb-date"]["value"] == "2017-03-31"
    empty = ask("2020-03-31", **{"sb-cost": None})
    assert empty["sb-live"]["children"].startswith("Cost per side must be")
    assert empty["sb-date"]["value"] is None


def test_readme_and_guide_quote_the_figures_of_this_data(wh):
    readme = (config.ROOT / "README.md").read_text(encoding="utf-8")
    how = " ".join((config.ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    r = sb.run(wh)
    for g in ("1", "3", "all"):
        assert f"{r.value(g):.1f}" in readme and f"{r.value(g):.1f}" in how, g
    ts = [sb.run(wh, m, f).gap.t for m in sb.LABELS for f, _ in sb.FREQUENCIES]
    assert max(abs(t) for t in ts) < sb.T_CLEAR
    for text in (readme, how):
        assert f"from {min(ts):.2f} to {max(ts):.2f}" in text and f"t-statistic of {r.gap.t:.2f}" in text
    # The guide's worked month: P/E known on 30 April 2025, held through May.
    i = next(i for i, m in enumerate(r.months) if m.rebalance == date(2025, 4, 30))
    before, m = r.months[i - 1], r.months[i]
    for g, name in (("1", "Cheapest"), ("3", "Most expensive")):
        gross = (1 + m.returns[g]) / (1 - 0.001 * m.traded[g]) - 1
        assert (f"| {name} | {before.values[g]:.2f} | {m.traded[g] * 100:.2f}% | "
                f"{before.values[g] * 0.001 * m.traded[g]:.2f} | {gross * 100:+.2f}% | "
                f"{m.values[g]:.2f} |") in how
    assert f"{m.gap * 100:.2f} points" in how
