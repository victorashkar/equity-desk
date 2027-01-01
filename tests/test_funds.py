"""Looking through SPY and QQQ: the fund_* dbt models, funds.py, the Funds tab,
the company card, the Watchlist's table and their trace (fund_trace.py).

The first tests run the real SQL on two made-up funds of three stocks each,
whose weights, overlap, P/E and margin are worked by hand in the comments; the
others use the filings of the committed extract.
"""

import copy
from datetime import date

import duckdb
import pytest

from equity_desk import fund_trace as ft
from equity_desk import funds as fd
from equity_desk import transform as tf
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import funds as view
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

# ---------------------------------------------------------------- two funds of three stocks
#
# Net assets are $1,000 in every report. Stock A has two share classes; A and
# B are stored companies, C and D are not.
#
#   report  for         filed        A              B     C     D
#   X1      2019-09-30  2020-01-15   300 + 200 = 50%  30%   20%
#   X2      2019-12-31  2020-02-27   400 + 200 = 60%  20%   20%
#   Y1      2019-09-30  2020-01-20   40%              10%         50%
#   Y2      2019-12-31  2020-03-02   30%              10%         60%
REPORTS = {  # accession: fund, date, filed, stated total, scale of the exhibit's lines, holdings
    "X1": ("XXX", "2019-09-30", "2020-01-15", 1000.0, 1.0, {"A1": 300, "A2": 200, "B1": 300, "C1": 200}),
    "X2": ("XXX", "2019-12-31", "2020-02-27", 1010.0, 1.01, {"A1": 400, "A2": 200, "B1": 200, "C1": 200}),
    "Y1": ("YYY", "2019-09-30", "2020-01-20", 1010.0, 1.0, {"A1": 400, "B1": 100, "D1": 500}),
    "Y2": ("YYY", "2019-12-31", "2020-03-02", None, None, {"A1": 300, "B1": 100, "D1": 600}),
}
MONTH_ENDS = ("2020-01-31", "2020-02-28", "2020-03-31")
# A: market cap $100, net income $5, revenue $40, operating income $10.
# B: market cap $50, a loss of $2, revenue $30, operating income not filed.
COMPANIES = {"A": (100.0, 5.0, 40.0, 10.0), "B": (50.0, -2.0, 30.0, None)}
FUND_MODELS = ("stg_fund_holdings", "fund_report_checks", "fund_weights", "fund_month_companies",
               "fund_months", "fund_overlap")


@pytest.fixture(scope="module")
def toy():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE SCHEMA raw; CREATE SCHEMA staging; CREATE SCHEMA mart;
        CREATE TABLE raw.fund_reports (fund VARCHAR, accession VARCHAR, form VARCHAR, report_date DATE,
            filed DATE, total_assets DOUBLE, total_liabilities DOUBLE, net_assets DOUBLE, stated_total DOUBLE,
            scale_lines INTEGER, scale_median DOUBLE, scale_p05 DOUBLE, scale_p95 DOUBLE, source_url VARCHAR,
            exhibit_url VARCHAR, retrieved_at VARCHAR);
        CREATE TABLE raw.fund_holdings (fund VARCHAR, accession VARCHAR, line INTEGER, name VARCHAR,
            title VARCHAR, cusip VARCHAR, isin VARCHAR, lei VARCHAR, balance DOUBLE, units VARCHAR,
            value_usd DOUBLE, pct_of_net_assets DOUBLE, payoff VARCHAR, asset_category VARCHAR);
        CREATE TABLE raw.fund_holdings_map (isin VARCHAR, ticker VARCHAR, share_class VARCHAR);
        INSERT INTO raw.fund_holdings_map VALUES ('US00000A1', 'A', '1'), ('US00000A2', 'A', '2'),
            ('US00000B1', 'B', NULL);
        CREATE TABLE staging.stg_companies (ticker VARCHAR, name VARCHAR);
        INSERT INTO staging.stg_companies VALUES ('A', 'Alpha'), ('B', 'Beta');
        CREATE TABLE mart.ratio_percentiles (ticker VARCHAR, division VARCHAR);
        INSERT INTO mart.ratio_percentiles VALUES ('A', 'D'), ('B', 'G');
        CREATE TABLE staging.stg_prices (symbol VARCHAR, asset_class VARCHAR, date DATE, close DOUBLE);
        CREATE TABLE mart.multiples_history (ticker VARCHAR, month_end DATE, basis VARCHAR, shares DOUBLE,
            market_cap DOUBLE, net_income DOUBLE, revenue DOUBLE, operating_income DOUBLE,
            figures_known_from DATE, shares_filed DATE, pe_reason VARCHAR)""")
    for acc, (fund, day, filed, stated, scale, lines) in REPORTS.items():
        con.execute("INSERT INTO raw.fund_reports VALUES (?, ?, 'NPORT-P', ?, ?, 1000, 0, 1000, ?, ?, ?, ?, ?, "
                    "'u', NULL, 'r')", [fund, acc, day, filed, stated, len(lines), scale, scale, scale])
        for i, (key, value) in enumerate(lines.items(), start=1):
            con.execute("INSERT INTO raw.fund_holdings VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, 1, 'NS', ?, ?, "
                        "'Long', 'EC')", [fund, acc, i, key, key, f"US00000{key}", value, value / 10])
    for day in MONTH_ENDS:
        for t, (cap, ni, revenue, oi) in COMPANIES.items():
            con.execute("INSERT INTO staging.stg_prices VALUES (?, 'stock', ?, 1)", [t, day])
            con.execute("INSERT INTO mart.multiples_history VALUES (?, ?, 'TTM', 1, ?, ?, ?, ?, '2020-01-10', "
                        "'2020-01-10', ?)", [t, day, cap, ni, revenue, oi, "loss" if ni <= 0 else None])
    models = tf.load_models()
    for name in FUND_MODELS:
        m = models[name]
        con.execute(f"CREATE TABLE {m.schema}.{name} AS {tf.render(m, models, {})}")
    yield con
    con.close()


def test_share_classes_add_up_to_one_company(toy):
    rows = toy.execute("SELECT name, ticker, lines, weight, rank FROM mart.fund_weights "
                       "WHERE accession = 'X1' ORDER BY rank").fetchall()
    assert rows == [("Alpha", "A", 2, 0.5, 1), ("Beta", "B", 1, 0.3, 2), ("C1", None, 1, 0.2, 3)]


def test_overlap_of_the_three_stock_pair_by_hand(toy):
    """January, X1 and Y1: A is 50% and 40%, B is 30% and 10%, C and D are in
    one fund each. 40% + 10% = 50%.
    February, X2 (filed 27 February) and still Y1: A 60% and 40%, B 20% and
    10%: 40% + 10% = 50%, from reports for different quarters.
    March, X2 and Y2 (filed 2 March): A 60% and 30%, B 20% and 10%: 40%."""
    rows = toy.execute("SELECT CAST(month_end AS VARCHAR), accession_a, accession_b, round(overlap, 12), "
                       "companies_in_both, same_report_date FROM mart.fund_overlap ORDER BY 1").fetchall()
    assert rows == [("2020-01-31", "X1", "Y1", 0.5, 2, True), ("2020-02-28", "X2", "Y1", 0.5, 2, False),
                    ("2020-03-31", "X2", "Y2", 0.4, 2, True)]


def test_fund_pe_counts_a_loss_by_hand(toy):
    """X1 in January holds 50% of A, whose earnings yield is 5 / 100 = 5%, and
    30% of B, which lost 2 on a market value of 50: -4%. C is not stored.
      earnings per dollar  0.5 x 5% + 0.3 x -4% = 2.5% - 1.2% = 1.3%
      covered weight       0.5 + 0.3 = 0.8
      P/E                  0.8 / 0.013 = 61.538...
    Dropping the loss would read 0.5 / 0.025 = 20, as if B cost nothing."""
    pe, coverage, companies, losses, reason = toy.execute(
        "SELECT pe, pe_coverage, pe_companies, loss_companies, pe_reason FROM mart.fund_months "
        "WHERE fund = 'XXX' AND month_end = '2020-01-31'").fetchone()
    assert pe == pytest.approx(0.8 / 0.013) == pytest.approx(61.5384615)
    assert (coverage, companies, losses, reason) == (0.8, 2, 1, None)


def test_operating_margin_covers_only_the_company_that_files_one(toy):
    """B has no operating income, so only A's 50% counts: operating income per
    dollar 0.5 x 10/100 = 5%, revenue 0.5 x 40/100 = 20%, margin 25%."""
    row = toy.execute("SELECT operating_margin, margin_coverage, margin_companies FROM mart.fund_months "
                      "WHERE fund = 'XXX' AND month_end = '2020-01-31'").fetchone()
    assert row == (pytest.approx(0.25), 0.5, 1)
    assert toy.execute("SELECT DISTINCT margin_reason FROM mart.fund_month_companies WHERE ticker = 'B'"
                       ).fetchall() == [("operating income not filed for this period",)]


def test_below_half_of_net_assets_there_is_no_average(toy):
    """Y covers 40% + 10% = 50% of net assets in January and has a P/E:
    0.5 / (0.4 x 5% - 0.1 x 4%) = 0.5 / 0.016 = 31.25. In March it covers 30% +
    10% = 40%: no P/E, with the reason."""
    rows = toy.execute("SELECT pe, round(pe_coverage, 12), pe_reason FROM mart.fund_months WHERE fund = 'YYY' "
                       "ORDER BY month_end").fetchall()
    assert rows[0] == (pytest.approx(31.25), 0.5, None)
    assert rows[2] == (None, 0.4, "less than half of net assets is covered")


def test_a_month_uses_only_reports_filed_by_then(toy):
    """X2 is for December but was filed on 27 February: January uses X1. Y2
    was filed on 2 March: February still uses Y1."""
    rows = toy.execute("SELECT fund, accession FROM mart.fund_months ORDER BY fund, month_end").fetchall()
    assert rows == [("XXX", "X1"), ("XXX", "X2"), ("XXX", "X2"), ("YYY", "Y1"), ("YYY", "Y1"), ("YYY", "Y2")]


def test_a_total_that_differs_needs_its_reason(toy):
    """X1's stated total equals its holdings. X2 states 1% more and every line
    of its schedule is 1.01 times the XML's: the fund's size. Y1 states 1%
    more on equal lines, which nothing explains: no reason, and the schema
    test fund_holdings_add_up_to_the_stated_total_or_say_why would fail."""
    rows = toy.execute("SELECT accession, within_tolerance, split_part(exception_reason, ':', 1) "
                       "FROM mart.fund_report_checks ORDER BY accession").fetchall()
    assert rows == [("X1", True, None), ("X2", False, "fund size"), ("Y1", False, None),
                    ("Y2", False, "no total")]


# ---------------------------------------------------------------- the filings

def test_apple_s_weight_in_both_funds_by_hand(wh):
    """The reports for 2026-09-30:
      SPY  0001410368-26-123764: $59,633,225,360.00 of $809,216,143,062.12 = 7.3693%
      QQQ  0001067839-26-000035: $36,772,207,602.36 of $498,945,995,904.00 = 7.3700%
    which is the percentage each filing prints (7.369258..., 7.369977...)."""
    held = fd.weights_of(wh, ["AAPL"])
    assert held["AAPL", "SPY"]["weight"] == pytest.approx(59_633_225_360 / 809_216_143_062.12, rel=1e-12)
    assert held["AAPL", "QQQ"]["weight"] == pytest.approx(36_772_207_602.36 / 498_945_995_904, rel=1e-12)
    assert [round(held["AAPL", f]["weight"], 8) for f in ("SPY", "QQQ")] == [0.07369258, 0.07369977]
    reports = fd.latest_reports(wh)
    assert [(f, r["accession"], str(r["filed"])) for f, r in reports.items()] == [
        ("SPY", "0001410368-26-123764", "2026-11-25"), ("QQQ", "0001067839-26-000035", "2026-11-30")]


def test_every_report_adds_up_or_says_why(wh):
    rows = wh.execute("SELECT split_part(coalesce(exception_reason, 'within'), ':', 1), count(*) "
                      "FROM mart.fund_report_checks GROUP BY 1 ORDER BY 1").fetchall()
    assert rows == [("fund size", 20), ("no total", 30), ("within", 8)]


def test_a_past_month_shows_the_report_filed_by_then(wh):
    """The report for 30 September 2026 came out on 25 November: at the end of
    October the page still shows the one for June."""
    october = next(m for m in fd.months(wh, "SPY") if str(m)[:7] == "2026-10")
    p = fd.page(wh, "SPY", october)
    assert str(p.month["report_date"]) == "2026-06-30" and p.month["filed"] <= october
    assert max(c["filed"] for c in p.checks) <= october
    assert max(r["filed"] for r in p.history) <= october
    assert all(max(r["filed_a"], r["filed_b"]) <= october for r in p.overlaps)
    assert fd.page(wh, "SPY", date(2019, 10, 31)) is None     # the first was filed in November 2019


def test_what_is_not_matched_is_counted_as_not_covered(wh):
    p = fd.page(wh, "SPY", fd.months(wh, "SPY")[0])
    names = {d["name"]: d["weight"] for d in p.divisions}
    assert sum(names.values()) == pytest.approx(p.check["weight_total"])
    outside = names[fd.OTHER_COMPANIES] + names.get(fd.NO_COMPANY, 0)
    missing = sum(r["weight"] for r in p.not_covered if r["earnings_reason"])
    assert p.month["pe_coverage"] + missing + outside == pytest.approx(p.check["weight_total"])


# ---------------------------------------------------------------- the page

def test_an_average_never_stands_without_its_coverage(wh):
    """In November 2019 SPY's operating margin covers 41.9%: 'not available'."""
    p = fd.page(wh, "SPY", date(2019, 11, 29))
    body = vt.rows_of(view.averages_table(p))[1]
    pe, margin = (" ".join(vt.text_of(body[i][1]).split()) for i in (0, 1))
    assert pe == "23.6x covers 53.3% of net assets, 83 companies, 3 with a loss"
    assert margin == ("not available covers 41.9% of net assets, 63 companies; "
                      "less than half of net assets is covered")
    for month in fd.months(wh, "SPY")[::12]:
        for row in vt.rows_of(view.averages_table(fd.page(wh, "SPY", month)))[1][:2]:
            assert all("of net assets" in vt.text_of(cell) for cell in row[1:])


def test_the_company_card_and_the_watchlist_table(wh):
    text = " ".join(vt.text_of(view.company_card(wh, "SNOW")).split())
    assert text.count("not held") == 2
    names = {"AAPL": "Apple Inc.", "KO": "COCA COLA CO"}
    box = view.through_funds(wh, ["AAPL", "KO", "QQQ", "BTCUSDT"], names)
    rows = [
        [vt.text_of(c) for c in r] for r in vt.rows_of(vt.tables(box)[0])[1]]
    assert rows == [["AAPL", "$7.37"], ["KO", "not held"]]
    assert "QQQ report 2026-09-30, filed 2026-11-30" in vt.text_of(box)
    assert view.through_funds(wh, ["AAPL"], names) is None       # no fund on the list
    assert view.through_funds(wh, ["SPY", "QQQ"], names) is None  # no stock


def test_the_page_says_so_when_no_report_is_stored(wh, tmp_path, extract_copy):
    assert view.fund_panel(wh, "SPY", "2019-10-31")[0] == "No N-PORT report is stored for this fund and month."
    import json
    path = extract_copy / "manifest.json"
    m = json.loads(path.read_text())
    m["files"] = [f for f in m["files"] if not f["file"].startswith("sec/nport_")]
    path.write_text(json.dumps(m))
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    create_app(con)
    assert fd.months(con, "SPY") == []
    assert "No N-PORT report" in vt.text_of(view.company_card(con, "AAPL"))
    assert view.fund_panel(con, "SPY", None)[0].startswith("No N-PORT report")
    con.close()


def test_choosing_a_fund_keeps_the_month_and_fills_the_tab(wh):
    app = create_app(wh, llm=None)
    fn = next(c["callback"].__wrapped__ for k, c in app.callback_map.items() if "fund-month.options" in k)
    days, chosen = fn("QQQ", "2024-05-31")
    assert chosen == "2024-05-31" and days[0] == "2026-12-23"
    assert fn("QQQ", None)[1] == "2026-12-23"
    fill = next(c["callback"].__wrapped__ for k, c in app.callback_map.items() if "fund-live" in k)
    assert fill("QQQ", chosen, False, True)[0].startswith("QQQ as known on 2024-05-31")


# ---------------------------------------------------------------- the trace

@pytest.fixture(scope="module")
def source():
    return ft.Source()


def _marts(con, src):
    bad, n = [], 0

    def add(ok, **where):
        nonlocal n
        n += 1
        if not ok:
            bad.append(where)
    ft.mart_checks(con, src, add)
    return n, bad


def test_every_stored_row_equals_the_filings_and_a_changed_one_fails(wh, source):
    n, bad = _marts(wh, source)
    # 17,579 lines, 58 reports, 17,425 company weights, 86 month ends of two
    # funds x (ten largest, P/E, margin), 10,209 company figures, 86 overlaps.
    assert n == 17_579 + 58 + 17_425 + 86 * 2 * 3 + 10_209 + 86 and bad == []
    # Apple's newest SPY line read $1m higher than the warehouse has it.
    changed = copy.copy(source)
    changed._averages = {}
    changed.reports = {f: list(rs) for f, rs in source.reports.items()}
    r = copy.deepcopy(source.reports["SPY"][-1])
    apple = r.by_key["AAPL"]
    apple.lines[0]["value"] += 1e6
    apple.value += 1e6
    apple.weight += 1e6 / r.net_assets
    r.top_ten += 1e6 / r.net_assets
    changed.reports["SPY"][-1] = r
    _, bad = _marts(wh, changed)
    assert {b["item"] for b in bad} == {"holding", "weight", "ten largest", "pe", "margin",
                                        "company figures", "overlap"}


def test_every_printed_figure_is_traced_and_a_wrong_one_fails(wh, source):
    """Both funds at the first month, a month whose reports are for different
    quarters or not, and the newest; the evaluation suite runs all 86."""
    ledger = ft.run(wh, source, ["2019-11-29", "2024-05-31", "2026-12-23"])
    assert ledger.failures == [] and ledger.checked > 4_000
    assert set(ledger.by_card) == {"top holdings", "averages", "divisions", "ten largest", "overlap",
                                   "report checks", "months", "company card", "watchlist"}

    def check(edit):
        panel, seen = list(view.fund_panel(wh, "SPY", "2026-12-23")), vt.Ledger()
        edit(panel)
        ft.check_page(seen, source, "SPY", "2026-12-23", panel)
        return {f["card"] for f in seen.failures}

    def swap(panel, i, table, row, col, text):
        vt.rows_of(ft._by_id(panel[i], table))[1][row][col].children = text
    assert check(lambda p: None) == set()
    assert check(lambda p: swap(p, 1, "fund-top-table", 1, 1, "7.38%")) == {"top holdings"}
    assert check(lambda p: swap(p, 2, "fund-averages", 0, 1, "22.1x covers 70.1% of net assets, 96 companies, "
                                                             "1 with a loss")) == {"averages"}
    assert check(lambda p: swap(p, 2, "fund-averages", 0, 1, "not available covers 70.1% of net assets, "
                                                             "96 companies, 1 with a loss")) == {"averages"}
    assert check(lambda p: swap(p, 2, "fund-averages", 2, 1, "2026-09-30 filed 2026-11-26")) == {"averages"}
    assert check(lambda p: swap(p, 3, "fund-shared", 0, 3, "8.38%")) == {"overlap"}
    assert check(lambda p: swap(p, 4, "fund-checks", 1, 4, "not available")) == {"report checks"}
    assert check(lambda p: p[5].data[0].update(x=[x + 0.01 for x in p[5].data[0].x])) == {"divisions"}
    assert check(lambda p: p[6].data[1].update(y=list(p[6].data[1].y[:-1]))) == {"ten largest"}
    assert check(lambda p: p.__setitem__(0, p[0].replace("2026-11-25", "2026-11-24"))) == {"top holdings"}


def test_a_company_shown_as_held_or_not_by_mistake_fails(wh, source):
    ledger = vt.Ledger()
    ft.check_company_card(ledger, source, "KO", view.company_card(wh, "SNOW"))
    ft.check_company_card(ledger, source, "SNOW", view.company_card(wh, "KO"))
    assert {(f["ticker"], f["printed"]) for f in ledger.failures} >= {("KO", "not held"), ("SNOW", "0.51%")}
