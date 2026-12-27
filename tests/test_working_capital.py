"""The working capital cycle (mart.working_capital, working_capital.py, the
Company view's ratio rows and Working capital card, the screener's column).

Two companies worked by hand from their 10-Ks, then hand-made companies run
through the mart's own SQL for each rule at the edges.

    DSO = average receivables / revenue x 365
    DIO = average inventory / cost of revenue x 365
    DPO = average payables / cost of revenue x 365
    cycle = DSO + DIO - DPO

Coca-Cola, fiscal 2025, from its 10-K for the year ended 31 December 2025
(accession 0001628280-26-010047), USD millions. The balance sheet prints
"Trade accounts receivable, less allowances of $495 and $506" 3,038 and
3,569 and "Inventories" 4,425 and 4,728; its "Accounts payable and accrued
expenses" line ($14,813m) includes accrued marketing, compensation and other
expenses, so the trade payables come from the note that splits it:
"Accounts payable" 5,649 and 5,468. The income statement prints net
operating revenues of 47,941 and cost of goods sold of 18,397.

    DSO = (3,038 + 3,569) / 2 = 3,303.5;  3,303.5 / 47,941 x 365 =  25.1513
    DIO = (4,425 + 4,728) / 2 = 4,576.5;  4,576.5 / 18,397 x 365 =  90.7986
    DPO = (5,649 + 5,468) / 2 = 5,558.5;  5,558.5 / 18,397 x 365 = 110.2817
    cycle = 25.1513 + 90.7986 - 110.2817 = 5.6682 days

Walmart, fiscal 2025 (the year to 31 January 2025), from its 10-K for that
year (accession 0000104169-25-000021), USD millions: "Receivables, net"
9,975 and 8,796, "Inventories" 56,435 and 54,892, "Accounts payable" 58,666
and 56,812; total revenues 680,985 (net sales plus membership and other
income) and cost of sales 511,753.

    DSO = (9,975 + 8,796) / 2 = 9,385.5;     9,385.5 / 680,985 x 365 =  5.0305
    DIO = (56,435 + 54,892) / 2 = 55,663.5; 55,663.5 / 511,753 x 365 = 39.7011
    DPO = (58,666 + 56,812) / 2 = 57,739;   57,739 / 511,753 x 365   = 41.1815
    cycle = 5.0305 + 39.7011 - 41.1815 = 3.5502 days

Walmart collects in five days and pays its suppliers a day and a half after
the goods are sold: its suppliers fund almost all of its stock. Coca-Cola
sells to bottlers on about 25 days' credit and holds three months of
concentrate and packaging, but pays its own suppliers in 110 days, so its
cycle is under a week too.
"""

import json
from datetime import date

import duckdb
import pytest

from equity_desk import bench, config, screener as scr, transform, view_trace as vt
from equity_desk import working_capital as wc
from equity_desk.concepts import CONCEPTS_BY_KEY, WORKING_CAPITAL_CONCEPTS
from equity_desk.queries import NOT_AVAILABLE, fiscal_years
from equity_desk.views import company as cv
from equity_desk.views import working_capital as wcv

M = 1_000_000

KO_10K = "0001628280-26-010047"
WMT_10K = "0000104169-25-000021"
INPUTS = {   # (ticker, tag, period end, accession): USD millions, as typed above
    ("KO", "AccountsReceivableNetCurrent", "2025-12-31", KO_10K): 3_038,
    ("KO", "AccountsReceivableNetCurrent", "2024-12-31", KO_10K): 3_569,
    ("KO", "InventoryNet", "2025-12-31", KO_10K): 4_425,
    ("KO", "InventoryNet", "2024-12-31", KO_10K): 4_728,
    ("KO", "AccountsPayableTradeCurrent", "2025-12-31", KO_10K): 5_649,
    ("KO", "AccountsPayableTradeCurrent", "2024-12-31", KO_10K): 5_468,
    ("KO", "Revenues", "2025-12-31", KO_10K): 47_941,
    ("KO", "CostOfGoodsAndServicesSold", "2025-12-31", KO_10K): 18_397,
    ("WMT", "ReceivablesNetCurrent", "2025-01-31", WMT_10K): 9_975,
    ("WMT", "ReceivablesNetCurrent", "2024-01-31", WMT_10K): 8_796,
    ("WMT", "InventoryNet", "2025-01-31", WMT_10K): 56_435,
    ("WMT", "InventoryNet", "2024-01-31", WMT_10K): 54_892,
    ("WMT", "AccountsPayableCurrent", "2025-01-31", WMT_10K): 58_666,
    ("WMT", "AccountsPayableCurrent", "2024-01-31", WMT_10K): 56_812,
    ("WMT", "Revenues", "2025-01-31", WMT_10K): 680_985,
    ("WMT", "CostOfRevenue", "2025-01-31", WMT_10K): 511_753,
}
# Worked above, to four decimals.
HAND = {"KO": {"dso": 25.1513, "dio": 90.7986, "dpo": 110.2817, "cash_conversion_cycle": 5.6682},
        "WMT": {"dso": 5.0305, "dio": 39.7011, "dpo": 41.1815, "cash_conversion_cycle": 3.5502}}


def row(con, ticker: str, year: int) -> dict:
    return next(r for r in wc.rows(con, ticker) if r["fiscal_year"] == year)


def test_each_input_is_the_filed_value():
    for (ticker, tag, end, accession), want in INPUTS.items():
        facts = json.loads((config.EXTRACT_DIR / "sec" / f"companyfacts_{ticker}.json").read_text())
        vals = {f["val"] for f in facts["facts"]["us-gaap"][tag]["units"]["USD"]
                if f["accn"] == accession and f["end"] == end and f["form"] == "10-K"
                and (f.get("start") is None or f["start"] < end and
                     (date.fromisoformat(end) - date.fromisoformat(f["start"])).days > 350)}
        assert vals == {want * M}, (ticker, tag, end)


@pytest.mark.parametrize("ticker", ["KO", "WMT"])
def test_fiscal_2025_is_the_hand_worked_cycle(wh, ticker):
    r = row(wh, ticker, 2025)
    for key, want in HAND[ticker].items():
        assert r[key] == pytest.approx(want, abs=5e-5), key
        assert r[f"{'cycle' if key == 'cash_conversion_cycle' else key}_reason"] is None
    # The same from the bench's Python, which reads nothing from the warehouse.
    values = {y: {k: v for k, v in zip(
        ("receivables", "inventory", "payables", "revenue", "cost_of_revenue"),
        wh.execute("SELECT receivables, inventory, payables, revenue, cost_of_revenue "
                   "FROM mart.fundamentals_wide WHERE ticker = ? AND fiscal_year = ?",
                   [ticker, y]).fetchone())} for y in (2024, 2025)}
    py = bench.python_working_capital(values, {2024, 2025}, None)[2025]
    for key, want in HAND[ticker].items():
        assert py[key] == pytest.approx(want, abs=5e-5)


def test_coca_colas_payables_are_trade_payables_not_the_accrued_line(wh):
    """The combined line would make the days payable 2.6 times longer."""
    r = row(wh, "KO", 2025)
    assert (r["payables"], r["payables_prior"]) == (5_649 * M, 5_468 * M)
    tags = dict(wh.execute("SELECT concept, tag FROM staging.fundamentals WHERE ticker = 'KO' "
                           "AND fiscal_year = 2025").fetchall())
    assert tags["payables"] == "AccountsPayableTradeCurrent"
    assert "AccountsPayableAndAccruedLiabilitiesCurrent" not in CONCEPTS_BY_KEY["payables"].tags


def test_concepts_are_not_core_and_keep_their_scanned_order():
    assert WORKING_CAPITAL_CONCEPTS == ("receivables", "inventory", "payables")
    for k in WORKING_CAPITAL_CONCEPTS:
        c = CONCEPTS_BY_KEY[k]
        assert (c.statement, c.kind, c.core) == ("balance", "instant", False)
    assert CONCEPTS_BY_KEY["receivables"].tags == (
        "AccountsReceivableNetCurrent", "ReceivablesNetCurrent",
        "AccountsNotesAndLoansReceivableNetCurrent", "AccountsAndOtherReceivablesNetCurrent")
    assert CONCEPTS_BY_KEY["inventory"].tags == ("InventoryNet", "PublicUtilitiesInventory")
    assert CONCEPTS_BY_KEY["payables"].tags == (
        "AccountsPayableCurrent", "AccountsPayableTradeCurrent",
        "AccountsPayableCurrentAndNoncurrent")
    # Cost of revenue: CostOfRevenue first (Caterpillar's line; see concepts.py).
    assert CONCEPTS_BY_KEY["cost_of_revenue"].tags[:2] == ("CostOfRevenue",
                                                          "CostOfGoodsAndServicesSold")


def test_caterpillars_cost_of_revenue_is_its_cost_of_goods_sold(wh):
    """Before the reorder its 2024 cost of revenue was $33m (gross margin
    99.9%) and its days inventory 184,668. Its 10-K prints cost of goods sold
    of $40,199m for 2024."""
    cost = dict(wh.execute("SELECT fiscal_year, cost_of_revenue FROM mart.fundamentals_wide "
                           "WHERE ticker = 'CAT'").fetchall())
    assert cost[2024] == 40_199 * M
    r = row(wh, "CAT", 2024)
    assert 100 < r["dio"] < 200


def test_every_value_is_in_its_accepted_range(wh):
    lo, hi = wh.execute("SELECT min(least(dso, dio, dpo)), max(greatest(dso, dio, dpo)) "
                        "FROM mart.working_capital").fetchone()
    assert 0 <= lo and hi <= 1000
    lo, hi = wh.execute("SELECT min(cash_conversion_cycle), max(cash_conversion_cycle) "
                        "FROM mart.working_capital").fetchone()
    assert -365 <= lo and hi <= 1000


def test_finance_filers_have_no_cycle_with_the_reason(wh):
    r = row(wh, "JPM", 2025)
    assert (r["dso"], r["dio"], r["dpo"], r["cash_conversion_cycle"]) == (None,) * 4
    assert r["cycle_reason"].startswith("SIC 6021 is finance, insurance or real estate")
    n = wh.execute("SELECT count(*) FROM mart.working_capital WHERE sic BETWEEN 6000 AND 6799 "
                   "AND (dso IS NOT NULL OR dpo IS NOT NULL)").fetchone()[0]
    assert n == 0


# ------------------------------------------------------------------ hand-made companies
COLUMNS = ("revenue", "cost_of_revenue", "receivables", "inventory", "payables")
BASE = {2022: dict(revenue=1000, cost_of_revenue=600, receivables=100, inventory=60, payables=90),
        2023: dict(revenue=1200, cost_of_revenue=730, receivables=140, inventory=86, payables=110)}


def cycle(years=None, sic="2080") -> dict[int, dict]:
    """Run mart.working_capital's SQL on a hand-made company 'FIX', and check
    the bench's Python against it on the same figures."""
    years = BASE if years is None else years
    con = duckdb.connect()
    for s in ("staging", "mart"):
        con.execute(f"CREATE SCHEMA {s}")
    con.execute("CREATE TABLE mart.fundamentals_wide (ticker VARCHAR, fiscal_year INTEGER, "
                "period_end DATE, " + ", ".join(f"{c} DOUBLE" for c in COLUMNS) + ")")
    for y, v in years.items():
        con.execute("INSERT INTO mart.fundamentals_wide VALUES ('FIX', ?, ?, "
                    + ", ".join("?" for _ in COLUMNS) + ")",
                    [y, date(y, 12, 31)] + [v.get(c) for c in COLUMNS])
    con.execute("CREATE TABLE staging.stg_companies AS SELECT 'FIX' AS ticker, ?::VARCHAR AS sic",
                [sic])
    models = transform.load_models()
    cur = con.execute(transform.render(models["working_capital"], models,
                                       {"as_of": "current_date"}) + " ORDER BY fiscal_year")
    cols = [d[0] for d in cur.description]
    out = {r[1]: dict(zip(cols, r)) for r in cur.fetchall()}
    py = bench.python_working_capital(years, set(years), int(sic) if sic else None)
    for y, r in out.items():
        for k in bench.WORKING_CAPITAL_DAYS + bench.WORKING_CAPITAL_FIGURES:
            assert (r[k] is None) == (py[y][k] is None), (y, k)
            if r[k] is not None:
                assert r[k] == pytest.approx(py[y][k], rel=1e-12), (y, k)
    return out


def test_fixture_worked_by_hand():
    """DSO (140 + 100) / 2 / 1,200 x 365 = 36.5; DIO (86 + 60) / 2 / 730 x 365
    = 36.5; DPO (110 + 90) / 2 / 730 x 365 = 50; cycle 36.5 + 36.5 - 50 = 23."""
    r = cycle()[2023]
    assert (r["dso"], r["dio"], r["dpo"]) == pytest.approx((36.5, 36.5, 50.0))
    assert r["cash_conversion_cycle"] == pytest.approx(23.0)
    assert (r["average_receivables"], r["average_inventory"], r["average_payables"]) == (120, 73, 100)


def test_first_year_has_no_opening_balance():
    r = cycle()[2022]
    assert r["dso"] is None
    assert r["dso_reason"] == "no FY2021 balance sheet stored for the opening receivables"
    assert r["cycle_reason"].startswith("needs DSO, DIO and DPO: no FY2021 balance sheet")


def test_a_gap_year_is_not_averaged_across_two_years():
    years = {2021: BASE[2022], 2023: BASE[2023]}
    r = cycle(years)[2023]
    assert r["dso"] is None and r["receivables_prior"] is None
    assert r["dio_reason"] == "no FY2022 balance sheet stored for the opening inventory"


def test_no_inventory_line_leaves_dio_and_the_cycle_missing_never_zero():
    years = {y: {**v, "inventory": None} for y, v in BASE.items()}
    r = cycle(years)[2023]
    assert r["dso"] == pytest.approx(36.5) and r["dpo"] == pytest.approx(50.0)
    assert r["dio"] is None and r["cash_conversion_cycle"] is None
    assert r["dio_reason"] == "no inventory tagged at the end of FY2023"
    assert r["cycle_reason"] == "needs DSO, DIO and DPO: no inventory tagged at the end of FY2023"


def test_a_line_missing_only_last_year():
    years = {2022: {**BASE[2022], "payables": None}, 2023: BASE[2023]}
    r = cycle(years)[2023]
    assert r["dpo"] is None and r["dpo_reason"] == "no accounts payable tagged at the end of FY2022"


@pytest.mark.parametrize("change,key,reason", [
    (dict(revenue=0), "dso", "revenue is not positive in FY2023"),
    (dict(revenue=None), "dso", "no revenue tagged in FY2023"),
    (dict(cost_of_revenue=0), "dio", "cost of revenue is not positive in FY2023"),
    (dict(cost_of_revenue=None), "dpo", "no cost of revenue tagged in FY2023"),
])
def test_a_base_that_is_missing_or_not_positive(change, key, reason):
    years = {2022: BASE[2022], 2023: {**BASE[2023], **change}}
    r = cycle(years)[2023]
    assert r[key] is None and r[f"{key}_reason"] == reason


def test_suppliers_paid_after_customers_gives_a_negative_cycle():
    years = {y: {**v, "payables": v["payables"] * 3} for y, v in BASE.items()}
    r = cycle(years)[2023]
    assert r["dpo"] == pytest.approx(150.0)
    assert r["cash_conversion_cycle"] == pytest.approx(36.5 + 36.5 - 150.0)


@pytest.mark.parametrize("sic", ["6021", "6798", "6000", "6799"])
def test_finance_insurance_and_real_estate_get_no_measure(sic):
    r = cycle(sic=sic)[2023]
    assert all(r[k] is None for k in ("dso", "dio", "dpo", "cash_conversion_cycle"))
    assert r["dso_reason"] == r["cycle_reason"] == (
        f"SIC {sic} is finance, insurance or real estate: its receivables, inventory and "
        "payables are not trade working capital")


@pytest.mark.parametrize("sic", ["5999", "7000", None])
def test_the_finance_rule_stops_at_its_edges(sic):
    assert cycle(sic=sic)[2023]["cash_conversion_cycle"] == pytest.approx(23.0)


# ------------------------------------------------------------------ app
def test_ratio_table_shows_the_days_with_formula_and_sources(wh):
    years = fiscal_years(wh, "KO", 3)
    table = cv.ratios_panel(wh, "KO", years, "Coca-Cola")
    text = str(table)
    for m in wc.MEASURES:
        assert m.label in text and m.formula in text
    assert "'25.2 days'" in text and "'90.8 days'" in text and "'110.3 days'" in text
    assert "'5.7 days'" in text
    assert f"Accounts payable FY2025: AccountsPayableTradeCurrent, {KO_10K}" in text
    assert "25.2 + 90.8 - 110.3 = 5.7 days" in text
    assert "No TTM version: the working capital cycle" in text


def test_ratio_table_says_why_a_bank_has_none(wh):
    years = fiscal_years(wh, "JPM", 3)
    text = str(cv.ratios_panel(wh, "JPM", years, "JPMorgan"))
    assert f"{NOT_AVAILABLE}: SIC 6021 is finance, insurance or real estate" in text


def test_card_draws_every_year_with_payables_below_zero(wh):
    fig, summary = wcv.working_capital_panel(wh, "WMT", True)
    rows = wc.rows(wh, "WMT")
    by_name = {t.name: t for t in fig.data}
    assert set(by_name) == {"DSO", "DIO", "DPO (below zero)", wcv.CYCLE_TRACE}
    assert list(by_name["DSO"].x) == [f"FY{r['fiscal_year']}" for r in rows]
    i = [r["fiscal_year"] for r in rows].index(2025)
    assert by_name["DPO (below zero)"].y[i] == pytest.approx(-HAND["WMT"]["dpo"], abs=5e-5)
    assert by_name[wcv.CYCLE_TRACE].y[i] == pytest.approx(HAND["WMT"]["cash_conversion_cycle"],
                                                          abs=5e-5)
    # Walmart's first stored year has no opening balance: a gap, not a zero.
    assert by_name["DSO"].y[0] is None and by_name[wcv.CYCLE_TRACE].y[0] is None
    assert summary.startswith("FY2026: customers pay in 5.4 days")


def test_card_summary_for_a_negative_cycle_and_a_missing_one(wh):
    _, aapl = wcv.working_capital_panel(wh, "AAPL", True)
    assert "suppliers are paid after customers pay" in aapl
    _, jpm = wcv.working_capital_panel(wh, "JPM", True)
    assert jpm.startswith(f"FY2025 cash conversion cycle: {NOT_AVAILABLE} (SIC 6021")


def test_view_trace_passes_and_catches_a_wrong_day(wh):
    ledger = vt.run(wh, tickers=["KO", "WMT"])
    cards = ledger.summary()["by_card"]
    assert cards["working capital"]["checked"] == cards["working capital"]["passed"] > 0
    assert ledger.passed == ledger.checked
    # One bar a day too long, and one day too many in the sentence: both caught.
    fig, summary = wcv.working_capital_panel(wh, "KO", True)
    dso = next(t for t in fig.data if t.name == "DSO")
    i = list(dso.x).index("FY2025")
    dso.y = tuple(y + 1 if j == i else y for j, y in enumerate(dso.y))
    bad = vt.Ledger()
    src = vt.context(wh).sources("KO")
    vt.check_working_capital(vt.Card(bad, "KO", "working capital"), src, fig,
                             summary.replace("25.2 days", "26.2 days"))
    wheres = [f["where"] for f in bad.failures]
    assert "wc dso FY2025" in wheres and "wc summary" in wheres


def test_the_10k_prints_the_lines_the_test_reads():
    """Coca-Cola's balance sheet line holds accrued expenses; its note gives
    the trade payables the cycle uses."""
    from equity_desk.library import read_passage_file
    _, passages = read_passage_file(config.DATA_DIR / "library" / f"KO_10-K_{KO_10K}.jsonl.gz")
    text = " ".join(" ".join(p["text"].split()) for p in passages)
    assert "Accounts payable and accrued expenses | $14,813 | $21,712" in text
    assert "Accounts payable | $5,649 | $5,468" in text
    assert "Trade accounts receivable, less allowances of $495 and $506, respectively 3,038 | 3,569" in text
    assert "Inventories | 4,425 | 4,728" in text
    assert "Cost of goods sold | 18,397 | 18,324" in text


# ------------------------------------------------------------------ screener
def test_screener_has_the_cycle_column_and_filter(wh):
    assert scr.BY_KEY["cash_conversion_cycle"].kind == "days"
    rows = scr.screen(wh, [scr.Filter("cash_conversion_cycle", None, 0)], exclude_missing=True,
                      sort_by="cash_conversion_cycle")
    got = [r["ticker"] for r in rows]
    assert got[0] == "AAPL" and "KO" not in got and "WMT" not in got
    assert all(r["cash_conversion_cycle"] <= 0 for r in rows)
    ko = next(r for r in scr.universe(wh) if r["ticker"] == "KO")
    assert ko["cash_conversion_cycle"] == pytest.approx(HAND["KO"]["cash_conversion_cycle"],
                                                        abs=5e-5)
    shown = scr.display_rows([ko])[0]["cash_conversion_cycle"]
    assert shown == "5.7 days"


def test_screener_cycle_is_fiscal_year_only(wh):
    for period in ("ttm", "cal"):
        assert all(r["cash_conversion_cycle"] is None for r in scr.universe(wh, period))


def test_a_missing_cycle_stays_unless_dropped(wh):
    keep = scr.screen(wh, [scr.Filter("cash_conversion_cycle", -10, 10)])
    assert "JPM" in [r["ticker"] for r in keep]
    drop = scr.screen(wh, [scr.Filter("cash_conversion_cycle", -10, 10)], exclude_missing=True)
    assert {r["ticker"] for r in drop} >= {"KO", "WMT", "COST"} and "JPM" not in {
        r["ticker"] for r in drop}


# ------------------------------------------------------------------ benchmark
def test_benchmark_reports_coverage_per_concept_and_recomputes_every_value(wh):
    cov = bench.coverage(wh)["working_capital_lines"]
    assert set(cov) == {"receivables", "inventory", "payables"}
    assert cov["inventory"]["companies"] < cov["receivables"]["companies"]
    assert "MSFT" in cov["inventory"]["in"] and "META" not in cov["inventory"]["in"]
    rec = bench.reconcile_working_capital(wh, config.EXTRACT_DIR)
    assert rec["mismatch_count"] == 0 and rec["checked"] > 6_000
    w = bench.working_capital_summary(wh)
    assert w["finance_filers"] == 24 and w["with_cycle"] <= w["with_dio"]
    assert w["shortest_cycles"][0]["ticker"] == "AAPL"


# ------------------------------------------------------------------ docs
ROOT = config.ROOT


def test_worked_example_step_16_prints_the_apps_figures(wh):
    doc = (ROOT / "docs" / "WORKED_EXAMPLE.md").read_text(encoding="utf-8")
    step = " ".join(doc.split("## Step 16")[1].split("## Where to see")[0].split())
    r = row(wh, "KO", 2025)
    for printed in (f"DSO = 3,303.5 / 47,941 x 365 = {r['dso']:.1f} days",
                    f"DIO = 4,576.5 / 18,397 x 365 = {r['dio']:.1f} days",
                    f"DPO = 5,558.5 / 18,397 x 365 = {r['dpo']:.1f} days",
                    f"{r['dso']:.2f} + {r['dio']:.2f} - {r['dpo']:.2f} = "
                    f"{r['cash_conversion_cycle']:.1f} days",
                    "| 3,038 | 3,569 | 3,303.5 |", "| 4,425 | 4,728 | 4,576.5 |",
                    "| 5,649 | 5,468 | 5,558.5 |"):
        assert printed in step, printed
    # The combined line, from the 10-K's printed balance sheet.
    combined = (14_813 + 21_712) / 2 / 18_397 * 365
    assert f"DPO would be {combined:.1f} days and the cycle " \
           f"{r['dso'] + r['dio'] - combined:.1f} days" in step
    w = row(wh, "WMT", 2025)
    assert (f"{w['dso']:.1f} + {w['dio']:.1f} - {w['dpo']:.1f} = "
            f"{w['cash_conversion_cycle']:.1f} days") in step


def test_how_it_works_counts_are_the_mart(wh):
    doc = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    sec = " ".join(doc.split("### Working capital: how long")[1].split("\n## ")[0].split())
    w = bench.working_capital_summary(wh)
    assert (w["with_dso"], w["with_dio"], w["with_dpo"], w["with_cycle"],
            w["finance_filers"]) == (73, 36, 50, 36, 24)
    assert (f"{w['with_dso']} companies have a DSO, {w['with_dio']} a DIO, {w['with_dpo']} a DPO "
            f"and {w['with_cycle']} a cycle") in sec
    latest = ("SELECT * FROM mart.working_capital w WHERE fiscal_year = (SELECT max(fiscal_year) "
              "FROM mart.working_capital x WHERE x.ticker = w.ticker)")
    neg, med = wh.execute(f"SELECT count(*) FILTER (WHERE cash_conversion_cycle < 0), "
                          f"median(cash_conversion_cycle) FROM ({latest})").fetchone()
    assert f"{neg} of the 36 companies with a cycle are below zero" in sec
    assert f"The median is {med:.1f} days" in sec
    no_inv = wh.execute(f"SELECT count(*) FROM ({latest}) WHERE dso IS NOT NULL "
                        "AND dio_reason LIKE 'no inventory%'").fetchone()[0]
    no_cost = wh.execute(f"SELECT count(*) FROM ({latest}) WHERE dio_reason LIKE 'no cost%'"
                         ).fetchone()[0]
    assert f"On the latest year that is {no_inv} companies" in sec
    assert f"{no_cost} more companies hold inventory but do not tag a cost of revenue" in sec
    named = {"AAPL": "Apple", "AMZN": "Amazon", "PG": "Procter & Gamble", "MSFT": "Microsoft",
             "LLY": "Eli Lilly", "ANET": "Arista", "TXN": "Texas Instruments"}
    for t, name in named.items():
        c = wc.latest(wh, t)["cash_conversion_cycle"]
        assert f"{name} {c:.1f}" in sec or f"{name} ({c:.1f}" in sec, t
    a = wc.latest(wh, "AAPL")
    assert (f"customers pay in {a['dso']:.1f}, stock is held {a['dio']:.1f} and suppliers wait "
            f"{a['dpo']:.1f}") in sec
    for t, y, text in (("WMT", 2025, "Walmart's fiscal 2025 cycle is"),
                       ("COST", 2025, "Costco's fiscal 2025"), ("COST", 2026, "")):
        c = row(wh, t, y)["cash_conversion_cycle"]
        assert f"{text} {c:.1f} days".strip() in sec or f"({c:.1f} in fiscal {y})" in sec, (t, y)
