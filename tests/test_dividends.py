"""Dividends from the price source and the total return index (issue 161),
worked by hand on Coca-Cola from the committed files:

  data/extract/prices/KO_dividends.json   ex-date and amount per share
  data/extract/prices/KO.csv              daily closes (column 5)

Coca-Cola has no split in the stored ten years, so its amounts are as paid.
"""

import json
import shutil
from datetime import date

import duckdb
import pytest

from equity_desk import config
from equity_desk import dividends as dv
from equity_desk import watchlist as wl
from equity_desk.fetch import YAHOO, yahoo_dividends
from equity_desk.warehouse import build

from conftest import FIXED_TODAY


# ---------------------------------------------------------------- the stored events

def test_coca_cola_last_four_ex_dates_by_hand(wh):
    # KO_dividends.json, last four events (the 2026 quarterly dividend of $0.53):
    #   2026-03-13  0.53   close that day 77.33999633789062 (a Friday)
    #   2026-06-15  0.53   close 80.91000366210938          (a Monday)
    #   2026-09-15  0.53   close 88.70999908447266          (a Tuesday)
    #   2026-12-01  0.53   close 93.98000335693360          (a Tuesday)
    # Each ex-date is a trading day with a stored close, and the year's four
    # sum to 4 x 0.53 = $2.12 a share, against 4 x 0.51 = $2.04 in 2025.
    rows = wh.execute("SELECT ex_date, amount, amount_as_sent, restated_by, source_url "
                      "FROM raw.dividends WHERE symbol = 'KO' ORDER BY ex_date DESC LIMIT 4").fetchall()
    assert [(str(d), a) for d, a, *_ in rows][::-1] == [
        ("2026-03-13", 0.53), ("2026-06-15", 0.53), ("2026-09-15", 0.53), ("2026-12-01", 0.53)]
    assert all(r[2] == r[1] and r[3] == 1.0 for r in rows)          # no split, no restatement
    assert {r[4] for r in rows} == {YAHOO.format(symbol="KO")}
    closes = dict(wh.execute("SELECT CAST(date AS VARCHAR), close FROM raw.prices "
                             "WHERE symbol = 'KO' AND date IN ('2026-03-13', '2026-06-15', "
                             "'2026-09-15', '2026-12-01')").fetchall())
    assert closes == {"2026-03-13": pytest.approx(77.34, abs=0.005),
                      "2026-06-15": pytest.approx(80.91, abs=0.005),
                      "2026-09-15": pytest.approx(88.71, abs=0.005),
                      "2026-12-01": pytest.approx(93.98, abs=0.005)}
    assert sum(r[1] for r in rows) == pytest.approx(2.12)
    assert "events=div|split" in YAHOO      # one request carries the splits and the dividends


def test_coca_cola_total_return_over_one_quarter_by_hand(wh):
    # From the close of 2026-08-31 to the close of 2026-11-30, one dividend:
    #   close 2026-08-31            88.66999816894531
    #   close 2026-11-30            95.94000244140625
    #   ex-date 2026-09-15, $0.53, close that day 88.70999908447266
    # Each day's factor is (close_t + dividend_t) / close_{t-1}
    #   = close_t / close_{t-1} x (1 + dividend_t / close_t),
    # so over the quarter the closes telescope and
    #   price return = 95.94000 / 88.67000 - 1           = 1.0819894 - 1 = +8.1989%
    #   total return = 1.0819894 x (1 + 0.53 / 88.71000) = 1.0819894 x 1.0059745
    #                = 1.0884538 - 1                     = +8.8454%
    # The dividend adds 0.53 / 88.71 = 0.597% of the ex-date price, reinvested,
    # 0.646 points of return over the quarter.
    idx = dict(wh.execute("SELECT CAST(date AS VARCHAR), total_return_index FROM "
                          "mart.total_return_index WHERE symbol = 'KO' AND date IN "
                          "('2026-08-31', '2026-11-30')").fetchall())
    price = 95.94000244140625 / 88.66999816894531
    assert price - 1 == pytest.approx(0.081989, abs=1e-6)
    assert price * (1 + 0.53 / 88.70999908447266) - 1 == pytest.approx(0.088454, abs=1e-6)
    assert idx["2026-11-30"] / idx["2026-08-31"] == pytest.approx(
        price * (1 + 0.53 / 88.70999908447266), rel=1e-12)
    # Day by day on the ex-date: (88.71 + 0.53) / 89.35 - 1 against 88.71 / 89.35 - 1.
    row = wh.execute("SELECT previous_close, dividend, price_return, total_return FROM "
                     "mart.total_return_index WHERE symbol = 'KO' AND date = '2026-09-15'").fetchone()
    assert row[0] == pytest.approx(89.3499984741211) and row[1] == 0.53
    assert row[3] == pytest.approx((88.70999908447266 + 0.53) / 89.3499984741211 - 1)
    assert row[3] - row[2] == pytest.approx(0.53 / 89.3499984741211)


def test_coca_cola_one_year_on_the_watchlist_by_hand(wh):
    # Watchlist 1 year: last close 2026-12-21 92.77999877929688 against the
    # close of 2025-12-19 (2025-12-21 is a Sunday) 70.05999755859375:
    #   price return = 92.78000 / 70.06000 - 1 = +32.429%
    # The four 2026 dividends above went ex in between, each reinvested:
    #   1 + 0.53 / 77.34 = 1.0068529   1 + 0.53 / 80.91 = 1.0065505
    #   1 + 0.53 / 88.71 = 1.0059745   1 + 0.53 / 93.98 = 1.0056395
    #   total return = 1.3242935 x 1.0068529 x 1.0065505 x 1.0059745 x 1.0056395 - 1
    #                = +35.774%, with $2.12 a share of dividends
    q = wl.quote(wh, "KO")
    assert q.changes["1y"].base_date == date(2025, 12, 19)
    assert q.changes["1y"].pct == pytest.approx(0.324293, abs=1e-6)
    assert q.total["1y"].base_date == date(2025, 12, 19)
    assert q.total["1y"].pct == pytest.approx(0.357735, abs=1e-6)
    assert q.total["1y"].dividends == pytest.approx(2.12)
    # 1 month (2026-11-21 is a Saturday -> 2026-11-20): the 2026-12-01 dividend is inside.
    assert q.total["1m"].dividends == pytest.approx(0.53)
    assert q.total["1m"].pct > q.changes["1m"].pct


def test_no_dividend_symbols_have_equal_price_and_total_return(wh):
    # Bitcoin pays nothing: its total return equals its price return.
    btc = wl.quote(wh, "BTCUSDT")
    assert btc.total["1y"].pct == pytest.approx(btc.changes["1y"].pct, abs=1e-12)
    assert btc.total["1y"].dividends == 0


# ---------------------------------------------------------------- the rule

def test_total_return_index_toy():
    # closes 10, 11, 10.5 with a 0.5 dividend going ex on the third day:
    #   day 2: 11 / 10 = 1.1
    #   day 3: 1.1 x (10.5 + 0.5) / 11 = 1.1 x 1 = 1.1  (the price fell by the dividend)
    out = dv.total_return_index([("d1", 10.0), ("d2", 11.0), ("d3", 10.5)], {"d3": 0.5})
    assert out == [("d1", 1.0, 1.0), ("d2", pytest.approx(1.1), pytest.approx(1.1)),
                   ("d3", pytest.approx(1.05), pytest.approx(1.1))]


def test_a_removed_dividend_row_gives_the_price_return_not_zero(tmp_path):
    # Delete Coca-Cola's 2026-09-15 row from raw.dividends and rebuild the
    # marts: that day's total return is then the price return
    # 88.71 / 89.35 - 1 = -0.716%, never -100% or missing, and the index
    # keeps every row; the quarter above then gives exactly the price return.
    db = tmp_path / "w.duckdb"
    con = build(str(db), config.EXTRACT_DIR, today=FIXED_TODAY)
    n = con.execute("SELECT count(*) FROM mart.total_return_index WHERE symbol = 'KO'").fetchone()[0]
    con.execute("DELETE FROM raw.dividends WHERE symbol = 'KO' AND ex_date = '2026-09-15'")
    from equity_desk.warehouse import compute
    compute(con, FIXED_TODAY)
    row = con.execute("SELECT dividend, price_return, total_return, total_return_index FROM "
                      "mart.total_return_index WHERE symbol = 'KO' AND date = '2026-09-15'").fetchone()
    assert row[0] == 0
    assert row[2] == row[1] == pytest.approx(88.70999908447266 / 89.3499984741211 - 1)
    assert row[3] > 0
    assert con.execute("SELECT count(*) FROM mart.total_return_index WHERE symbol = 'KO'"
                       ).fetchone()[0] == n
    idx = dict(con.execute("SELECT CAST(date AS VARCHAR), total_return_index FROM "
                           "mart.total_return_index WHERE symbol = 'KO' AND date IN "
                           "('2026-08-31', '2026-11-30')").fetchall())
    assert idx["2026-11-30"] / idx["2026-08-31"] == pytest.approx(
        95.94000244140625 / 88.66999816894531, rel=1e-12)
    con.close()


def test_a_symbol_without_a_dividend_file_has_the_price_index(tmp_path):
    # Without KO_dividends.json (file and manifest entry gone) every KO row's
    # total return index equals its price index.
    extract = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, extract)
    (extract / "prices" / "KO_dividends.json").unlink()
    m = json.loads((extract / "manifest.json").read_text())
    m["files"] = [f for f in m["files"] if f["file"] != "prices/KO_dividends.json"]
    (extract / "manifest.json").write_text(json.dumps(m))
    con = build(":memory:", extract, today=FIXED_TODAY)
    worst = con.execute("SELECT max(abs(total_return_index / price_index - 1)) FROM "
                        "mart.total_return_index WHERE symbol = 'KO'").fetchone()[0]
    assert worst < 1e-12
    con.close()


def test_yahoo_dividends_reads_the_events():
    raw = {"chart": {"result": [{"events": {"dividends": {
        "1757943000": {"amount": 0.51, "date": 1757943000},     # 2025-09-15 13:30 UTC
        "1764599400": {"amount": 0.51, "date": 1764599400},     # 2025-12-01 14:30 UTC
        "1": {"amount": 0, "date": 1}}}}]}}                      # no amount: left out
    assert yahoo_dividends(raw) == [{"date": "2025-09-15", "amount": 0.51},
                                    {"date": "2025-12-01", "amount": 0.51}]
    assert yahoo_dividends({"chart": {"result": [{}]}}) == []


def test_amounts_are_on_the_close_basis():
    # Apple paid $0.82 a share in May 2020, before the 4-for-1 split of
    # 2020-08-31; Yahoo sends 0.205 = 0.82 / 4, on the basis of the closes,
    # which it restates for the split too.
    divs = json.loads((config.EXTRACT_DIR / "prices" / "AAPL_dividends.json").read_text())
    assert {"date": "2020-05-08", "amount": 0.205} in divs
    # AT&T is the stated exception: Yahoo sends the 2021 dividends as paid
    # ($0.52) while its closes before 2022-04-11 are divided by 1.324, so the
    # warehouse divides them: 0.52 / 1.324 = 0.39275.
    splits = [{"date": "2022-04-11", "numerator": 1.324, "denominator": 1.0}]
    got = dv.on_close_basis("T", [{"date": "2021-10-07", "amount": 0.52},
                                  {"date": "2022-04-13", "amount": 0.278}], splits)
    assert got[0]["amount"] == pytest.approx(0.52 / 1.324) and got[0]["amount_as_sent"] == 0.52
    assert got[1]["amount"] == 0.278 and got[1]["restated_by"] == 1.0


# ---------------------------------------------------------------- the 10-K check

def test_coca_cola_fy2025_against_its_10k_by_hand(wh):
    # Coca-Cola FY2025, PaymentsOfDividends $8,779m (10-K 0001628280-26-010047).
    # Four ex-dates of $0.51, each times the cover-page count dated on or before it:
    #   2025-03-14  0.51 x 4,301,000,395 (10-K cover, 2025-02-18)
    #   2025-06-13  0.51 x 4,304,266,738 (10-Q cover, 2025-04-29)
    #   2025-09-15  0.51 x 4,303,667,252 (10-Q cover, 2025-07-22)
    #   2025-12-01  0.51 x 4,301,608,845 (10-Q cover, 2025-10-21)
    #   sum = 0.51 x 17,210,543,230 = $8,777,377,047, or -0.018% of $8,779m
    r = next(c for c in dv.check_company(wh, "KO") if c.fiscal_year == 2025)
    assert r.ex_dates == 4 and r.per_share == pytest.approx(2.04)
    assert r.estimate == pytest.approx(0.51 * 17_210_543_230)
    assert r.gap == pytest.approx(8_777_377_047.3 / 8_779e6 - 1, abs=1e-9)
    assert r.within and r.reason == ""


def test_every_mismatch_has_a_reason(wh):
    checks = dv.check_all(wh)
    s = dv.summarise(checks)
    assert s["years_checked"] > 600 and s["within"] / s["years_checked"] > 0.8
    assert all(m["reason"] for m in s["mismatches"])
    # The tolerance is stated and every year inside it carries no reason.
    assert all(abs(c.gap) <= dv.TOLERANCE and not c.reason for c in checks if c.within)
    # Coca-Cola's whole stored history lands inside it.
    assert all(c.within for c in checks if c.ticker == "KO")
    # JPMorgan's tag is the total including preferred dividends.
    jpm = [c for c in checks if c.ticker == "JPM" and not c.within]
    assert jpm and all(c.reason.startswith("preferred dividends") for c in jpm)


# ---------------------------------------------------------------- beta switch

def test_total_return_beta_is_a_switch_and_price_stays_the_default(wh):
    from equity_desk import valuation as val
    inputs = val.company_inputs(wh, "KO")
    price = val.switched_beta_default(inputs)
    total = val.switched_beta_default(inputs, total=True)
    assert price.value == inputs.defaults["beta"].value          # the DCF default is unchanged
    assert inputs.beta_fit_total is not None and inputs.beta_fit_total.value is not None
    assert total.value == pytest.approx(inputs.beta_fit_total.value)
    assert total.how.startswith("total returns (dividends reinvested)")
    # Same 60 months, returns from the index instead of the close.
    assert inputs.beta_fit_total.months == inputs.beta_fit.months
    tr = dict(val.month_end_closes(dv.stored_index(wh, "KO")))
    m0, m1 = inputs.beta_fit_total.months[-2:]
    assert inputs.beta_fit_total.stock_returns[-1] == pytest.approx(tr[m1] / tr[m0] - 1)


def test_backtest_reports_the_gap_with_and_without_dividends(wh):
    from equity_desk import backtest as bt
    b = bt.run(wh)
    assert b["cases"] > 300
    cases = b["case_list"]
    # Same cases both ways; a case's gap with dividends uses the later price
    # plus the dividends that went ex after the filing date.
    for c in cases:
        assert c["dividend_gap"] == pytest.approx(
            c["dcf_per_share"] / (c["later_price"] + c["dividends"]) - 1)
        # A positive value sits further below price plus dividends than below
        # the price alone (a negative DCF value moves the other way).
        if c["dcf_per_share"] > 0:
            assert (c["dividends"] > 0) == (c["dividend_gap"] < c["gap"])
    ko = next(c for c in cases if c["ticker"] == "KO" and c["fiscal_year"] == 2023)
    # Filed 2024-02-20, later close 2026-02-20. The ex-dates after the filing
    # date up to the later close are the four of 2024 at $0.485 and the four
    # of 2025 at $0.51: 4 x 0.485 + 4 x 0.51 = $3.98 a share.
    assert ko["dividends"] == pytest.approx(3.98)
