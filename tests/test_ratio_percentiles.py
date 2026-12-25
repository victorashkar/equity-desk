"""mart.ratio_percentiles: ranks worked by hand on a five-company fixture, the
benchmark's separate Python recomputation on the same fixture and on all 100
companies, and the strip chart and screener filter built on it.

The fixture runs the real model file (transform.render) against small tables
that stand in for the marts it reads.
"""

from __future__ import annotations

import duckdb
import pytest

from equity_desk import bench
from equity_desk import percentiles as pct
from equity_desk import screener as scr
from equity_desk import transform
from equity_desk.views.company import ratio_table, strip_cell
from equity_desk.views.screener import screener_result

# Five companies. AAA, BBB, CCC and DDD are manufacturers (SIC 2000 to 3999,
# division D); EEE is a software company (SIC 7372, division I).
#
# Latest fiscal year (FY2025; AAA's FY2024 is there to show older years are
# not ranked), operating margin:
#   AAA 0.10   BBB 0.20   CCC 0.20 (tied with BBB)   DDD missing   EEE 0.30
# Return on equity: AAA 0.15, BBB 0.40 on negative equity (-50), CCC 0.05,
# DDD 0.10, EEE 0.25.
COMPANIES = [("AAA", "2834"), ("BBB", "3711"), ("CCC", "3571"), ("DDD", "2080"), ("EEE", "7372")]
FY = [  # ticker, fiscal year, equity, long-term debt, short-term debt, cash
    ("AAA", 2024, 100.0, 50.0, 0.0, 10.0),
    ("AAA", 2025, 100.0, 50.0, 0.0, 10.0),
    ("BBB", 2025, -50.0, 200.0, 0.0, 20.0),
    ("CCC", 2025, 80.0, 10.0, 0.0, 5.0),
    ("DDD", 2025, 60.0, 0.0, 0.0, 5.0),
    ("EEE", 2025, 90.0, 0.0, 0.0, 30.0),
]
FY_RATIOS = [
    ("AAA", 2024, "operating_margin", 0.90),
    ("AAA", 2025, "operating_margin", 0.10), ("AAA", 2025, "roe", 0.15),
    ("BBB", 2025, "operating_margin", 0.20), ("BBB", 2025, "roe", 0.40),
    ("CCC", 2025, "operating_margin", 0.20), ("CCC", 2025, "roe", 0.05),
    ("DDD", 2025, "operating_margin", None), ("DDD", 2025, "roe", 0.10),
    ("EEE", 2025, "operating_margin", 0.30), ("EEE", 2025, "roe", 0.25),
    ("AAA", 2025, "free_cash_flow", 1e9),   # dollars: not ranked at all
]
# TTM: only the latest window counts; AAA has an earlier one too.
TTM = [  # ticker, fy, fq, period_end, is_latest, equity, ltd, std, cash
    ("AAA", 2025, 3, "2025-09-30", False, 100.0, 50.0, 0.0, 10.0),
    ("AAA", 2025, 4, "2025-12-31", True, 100.0, 50.0, 0.0, 10.0),
    ("BBB", 2025, 4, "2025-12-31", True, 10.0, 0.0, 0.0, 50.0),
    ("CCC", 2025, 4, "2025-12-31", True, 80.0, 10.0, 0.0, 5.0),
    ("EEE", 2025, 4, "2025-12-31", True, 90.0, 0.0, 0.0, 30.0),
]
TTM_RATIOS = [
    ("AAA", 2025, 3, "roic", 0.99),
    ("AAA", 2025, 4, "roic", 0.12), ("BBB", 2025, 4, "roic", 0.50),
    ("CCC", 2025, 4, "roic", 0.08), ("EEE", 2025, 4, "roic", 0.30),
    ("AAA", 2025, 4, "revenue", 1e9),
]


def _fixture_con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA fx")
    con.execute("CREATE TABLE fx.stg_companies (ticker VARCHAR, sic VARCHAR)")
    con.executemany("INSERT INTO fx.stg_companies VALUES (?, ?)", COMPANIES)
    con.execute("CREATE TABLE fx.fundamentals_wide (ticker VARCHAR, fiscal_year INTEGER, "
                "period_end DATE, equity DOUBLE, long_term_debt DOUBLE, short_term_debt DOUBLE, "
                "cash DOUBLE)")
    con.executemany("INSERT INTO fx.fundamentals_wide VALUES (?, ?, make_date(?, 12, 31), ?, ?, ?, ?)",
                    [(t, y, y, *rest) for t, y, *rest in FY])
    con.execute("CREATE TABLE fx.ratios (ticker VARCHAR, fiscal_year INTEGER, ratio VARCHAR, "
                "value DOUBLE)")
    con.executemany("INSERT INTO fx.ratios VALUES (?, ?, ?, ?)", FY_RATIOS)
    con.execute("CREATE TABLE fx.ttm (ticker VARCHAR, fiscal_year INTEGER, fiscal_quarter INTEGER, "
                "period_end DATE, is_latest BOOLEAN, equity DOUBLE, long_term_debt DOUBLE, "
                "short_term_debt DOUBLE, cash DOUBLE)")
    con.executemany("INSERT INTO fx.ttm VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", TTM)
    con.execute("CREATE TABLE fx.ratios_ttm (ticker VARCHAR, fiscal_year INTEGER, "
                "fiscal_quarter INTEGER, ratio VARCHAR, value DOUBLE)")
    con.executemany("INSERT INTO fx.ratios_ttm VALUES (?, ?, ?, ?, ?)", TTM_RATIOS)

    models = transform.load_models()
    model = models["ratio_percentiles"]
    stand_ins = {name: transform.Model(name, "fx", "table", "") for name in model.refs}
    con.execute("CREATE SCHEMA mart")
    con.execute("CREATE TABLE mart.ratio_percentiles AS "
                + transform.render(model, {**models, **stand_ins}, {}))
    return con


@pytest.fixture(scope="module")
def fx():
    con = _fixture_con()
    yield con
    con.close()


def _row(con, ticker, basis, ratio) -> dict:
    cur = con.execute("SELECT * FROM mart.ratio_percentiles WHERE ticker=? AND basis=? AND ratio=?",
                      [ticker, basis, ratio])
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


def test_three_ranks_worked_by_hand(fx):
    # Operating margin, latest fiscal year. Ranked in division D: AAA 0.10,
    # BBB 0.20, CCC 0.20 (DDD is missing), so 3 companies.
    # AAA: no value below it -> rank 1, percentile (1-1)/(3-1) = 0.
    a = _row(fx, "AAA", "fy", "operating_margin")
    assert (a["fiscal_year"], a["value"]) == (2025, 0.10)     # FY2024's 0.90 is not used
    assert (a["division"], a["division_rank"], a["division_ranked"]) == ("D", 1, 3)
    assert a["division_percentile"] == 0.0
    # Across all four ranked (AAA, BBB, CCC, EEE): still lowest, 0.
    assert (a["all_rank"], a["all_ranked"], a["all_percentile"]) == (1, 4, 0.0)

    # BBB ties CCC at 0.20: one value (AAA) below -> rank 2 for both, so
    # (2-1)/(3-1) = 0.5 in D, (2-1)/(4-1) = 1/3 across all. The tie shares the
    # lower rank: neither is put above the other.
    b = _row(fx, "BBB", "fy", "operating_margin")
    c = _row(fx, "CCC", "fy", "operating_margin")
    for r in (b, c):
        assert (r["division_rank"], r["division_percentile"]) == (2, 0.5)
        assert (r["all_rank"], r["all_ranked"]) == (2, 4)
        assert r["all_percentile"] == pytest.approx(1 / 3)
    # The division median is the middle of 0.10, 0.20, 0.20 = 0.20; across all,
    # the mean of the middle two of 0.10, 0.20, 0.20, 0.30 = 0.20.
    assert b["division_median"] == pytest.approx(0.20)
    assert b["all_median"] == pytest.approx(0.20)

    # EEE is the only division I company: counted (1 ranked) but no percentile
    # in its division; across all it is the highest of 4, (4-1)/(4-1) = 1.
    e = _row(fx, "EEE", "fy", "operating_margin")
    assert (e["division"], e["division_rank"], e["division_ranked"]) == ("I", 1, 1)
    assert e["division_percentile"] is None
    assert (e["all_rank"], e["all_percentile"]) == (4, 1.0)


def test_missing_value_is_kept_but_not_ranked(fx):
    d = _row(fx, "DDD", "fy", "operating_margin")
    assert d["value"] is None and d["unranked_reason"] == "not available"
    assert (d["division_rank"], d["division_ranked"], d["division_percentile"],
            d["all_percentile"]) == (None, None, None, None)


def test_negative_equity_and_capital_are_not_ranked(fx):
    # ROE: BBB's equity is -50, so its 0.40 is left out. Division D ranks
    # CCC 0.05, DDD 0.10, AAA 0.15: AAA is rank 3 of 3 -> 1.0.
    assert _row(fx, "BBB", "fy", "roe")["unranked_reason"] == "equity zero or negative"
    a = _row(fx, "AAA", "fy", "roe")
    assert (a["division_rank"], a["division_ranked"], a["division_percentile"]) == (3, 3, 1.0)
    # TTM ROIC: BBB's invested capital is 10 + 0 + 0 - 50 = -40, left out.
    # Division D ranks CCC 0.08, AAA 0.12 (AAA's older 0.99 window is not
    # latest): AAA (2-1)/(2-1) = 1.
    assert _row(fx, "BBB", "ttm", "roic")["unranked_reason"] == "invested capital zero or negative"
    a = _row(fx, "AAA", "ttm", "roic")
    assert (a["period"], a["division_rank"], a["division_ranked"], a["division_percentile"]) == (
        "TTM to 2025-12-31", 2, 2, 1.0)


def test_dollar_amounts_are_not_ranked(fx):
    ratios = {r for (r,) in fx.execute("SELECT DISTINCT ratio FROM mart.ratio_percentiles").fetchall()}
    assert ratios == {"operating_margin", "roe", "roic"}


def _fixture_records(con) -> list[dict]:
    """The fixture's inputs, read back from the stand-in tables."""
    from equity_desk.universe import sic_division
    division = {t: sic_division(s) for t, s in COMPANIES}
    fy = {(t, y): (eq, eq + ltd + std - cash) for t, y, eq, ltd, std, cash in FY}
    latest_fy = {t: max(y for tt, y, *_ in FY if tt == t) for t, _ in COMPANIES}
    records = [{"ticker": t, "basis": "fy", "ratio": r, "value": v, "equity": fy[t, y][0],
                "capital": fy[t, y][1], "division": division[t]}
               for t, y, r, v in FY_RATIOS
               if y == latest_fy[t] and r not in bench.PERCENTILE_SKIP]
    latest = {(t, y, q): (eq, eq + ltd + std - cash) for t, y, q, _, is_latest, eq, ltd, std, cash
              in TTM if is_latest}
    records += [{"ticker": t, "basis": "ttm", "ratio": r, "value": v,
                 "equity": latest[t, y, q][0], "capital": latest[t, y, q][1],
                 "division": division[t]}
                for t, y, q, r, v in TTM_RATIOS
                if (t, y, q) in latest and r not in bench.PERCENTILE_SKIP]
    return records


def test_python_recomputation_matches_the_fixture(fx):
    expected = bench.python_percentiles(_fixture_records(fx))
    rows = fx.execute("SELECT ticker, basis, ratio, unranked_reason, division_rank, "
                      "division_ranked, division_percentile, all_rank, all_ranked, all_percentile "
                      "FROM mart.ratio_percentiles").fetchall()
    assert len(rows) == len(expected) == 14
    for t, b, r, reason, drank, dn, dp, arank, an, ap in rows:
        e = expected[(t, b, r)]
        assert (reason, drank, dn, arank, an) == (e["reason"], e["division_rank"],
                                                  e["division_ranked"], e["all_rank"],
                                                  e["all_ranked"])
        assert dp == pytest.approx(e["division_percentile"])
        assert ap == pytest.approx(e["all_percentile"])


# ------------------------------------------------------------------ the real warehouse

def test_benchmark_recomputes_every_percentile_on_the_extract(wh):
    from equity_desk import config
    p = bench.reconcile_percentiles(wh, config.EXTRACT_DIR)
    assert p["rows"] == p["python_rows"] == 2600       # 100 x (15 FY + 11 TTM ratios)
    assert p["mismatch_count"] == 0, p["mismatches"]
    assert p["ranked"] > 1800


def test_every_division_covers_the_universe(wh):
    n = wh.execute("SELECT count(DISTINCT ticker) FROM mart.ratio_percentiles").fetchone()[0]
    assert n == 100
    # every ranked count equals the rows ranked in its group
    bad = wh.execute("""
        SELECT count(*) FROM mart.ratio_percentiles p
        WHERE unranked_reason IS NULL AND division_ranked <> (
            SELECT count(*) FROM mart.ratio_percentiles o WHERE o.unranked_reason IS NULL
            AND o.basis = p.basis AND o.ratio = p.ratio AND o.division = p.division)
    """).fetchone()[0]
    assert bad == 0


def test_strip_places_every_ranked_company(wh):
    strips = pct.strips(wh, "KO", "fy")
    s = strips["operating_margin"]
    assert s.division == "D" and s.ranked == len(s.others)
    assert s.position(min(v for _, v in s.others)) == 0
    assert s.position(max(v for _, v in s.others)) == 100
    html_ = str(strip_cell(s, "Coca-Cola"))
    assert html_.count("strip-dot") == s.ranked          # the others, plus KO's own dot
    assert "strip-self" in html_ and "strip-median" in html_
    assert f"of {s.ranked} Manufacturing companies" in s.sentence("Coca-Cola")
    # Bank ratios have no ranked manufacturer, so no strip.
    assert "provision_to_average_loans" not in strips


def test_unranked_company_has_no_own_dot(wh):
    neg = wh.execute("SELECT ticker FROM mart.ratio_percentiles WHERE basis='fy' AND "
                     "ratio='roe' AND unranked_reason = 'equity zero or negative' "
                     "ORDER BY ticker LIMIT 1").fetchone()[0]
    s = pct.strips(wh, neg, "fy")["roe"]
    assert s.summary() == "not ranked: equity zero or negative"
    assert "strip-self" not in str(strip_cell(s))


def test_ratio_table_gains_a_strip_column(wh):
    from equity_desk import queries
    years = queries.fiscal_years(wh, "KO", 3)
    rows = queries.ratios(wh, "KO", years)
    table = str(ratio_table(rows, years, strips=pct.strips(wh, "KO", "ttm"), name="Coca-Cola"))
    assert "In its industry" in table and "strip-self" in table
    assert "In its industry" not in str(ratio_table(rows, years))


def test_ordinals():
    assert [pct.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 100, 101)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "100th", "101st"]


def test_screener_percentile_filter(wh):
    rows = scr.universe(wh, "fy", "operating_margin", "division")
    ranks = dict(wh.execute("SELECT ticker, division_percentile FROM mart.ratio_percentiles "
                            "WHERE basis='fy' AND ratio='operating_margin'").fetchall())
    assert {r["ticker"]: r["percentile"] for r in rows} == ranks
    top = scr.screen(wh, [scr.Filter(scr.PERCENTILE, 0.75, None)], exclude_missing=True,
                     percentile_ratio="operating_margin")
    assert top and all(r["percentile"] >= 0.75 for r in top)
    assert len(top) == sum(v is not None and v >= 0.75 for v in ranks.values())
    # Without dropping missing values, unranked companies stay in the list.
    kept = scr.screen(wh, [scr.Filter(scr.PERCENTILE, 0.75, None)],
                      percentile_ratio="operating_margin")
    assert len(kept) == len(top) + sum(v is None for v in ranks.values())


def test_screener_callback_takes_the_percentile_range(wh):
    n = len(scr.METRICS)
    data, summary = screener_result(wh, [None] * n, [None] * n, ["exclude"], None, "ttm",
                                    "net_margin", "all", 90, None)
    assert "net margin across all companies" in summary
    assert data and all(int(r["percentile"]) >= 90 for r in data)


def test_strip_ends_stop_at_tukeys_fences():
    # Values 1, 2, 3, 4, 100: quartiles (inclusive) 2 and 4, IQR 2, fences
    # 2 - 3 = -1 and 4 + 3 = 7. The strip runs from 1 (the lowest value, inside
    # the fence) to 7; 100 is beyond and sits at the right end as a ring.
    others = tuple((f"T{i}", float(v)) for i, v in enumerate((1, 2, 3, 4, 100)))
    s = pct.Strip("T0", "current_ratio", "fy", "FY2025", "D", 1.0, None, 1, 5, 0.0, 3.0,
                  0.0, 5, others)
    assert s.scale == (1.0, 7.0)
    assert s.position(4.0) == pytest.approx(50.0)
    assert s.position(100.0) == 100.0 and s.beyond(100.0) and not s.beyond(4.0)
    assert str(strip_cell(s)).count("strip-beyond") == 1


def test_ratios_panel_ranks_the_chosen_basis(wh):
    from equity_desk import queries
    from equity_desk.views.company import ratios_panel
    years = queries.fiscal_years(wh, "KO", 3)
    fy, ttm = str(ratios_panel(wh, "KO", years, "Coca-Cola", "fy")), str(
        ratios_panel(wh, "KO", years, "Coca-Cola", "ttm"))
    assert "operating margin, FY" in fy and "operating margin, TTM to" in ttm
