"""mart.multiples_history: each company's P/E, EV/EBIT and EV/revenue at every
month end, from only what had been filed by then.

The Coca-Cola figures are worked by hand from the stored close, the filings
public on the day and the split factor; the KO 10-Q for the quarter to
28 March 2025 (accession 0000021344-25-000029) was filed on 1 May 2025, one
day after the April 2025 month end, which makes it the no-look-ahead case.
"""

import json
from datetime import date

import pytest

from equity_desk import config
from equity_desk import multiples_history as mh
from equity_desk import point_in_time as pit
from equity_desk.warehouse import build
from equity_desk.xbrl_instance import load_annual_facts, load_company_facts

from conftest import FIXED_TODAY

KO_Q1_2025_10Q = "0000021344-25-000029"     # filed 2025-05-01


def row(con, ticker: str, month_end: str) -> dict:
    return next(r for r in mh.history(con, ticker) if r["month_end"] == date.fromisoformat(month_end))


def test_ko_pe_at_april_2025_month_end_by_hand(wh):
    # 30 April 2025, the last close of April: $72.5500030518 (prices/KO.csv).
    # Filed by then: the 10-K for FY2024 (0000021344-25-000011, filed 2025-02-20)
    # and the three 2024 10-Qs. The Q1 2025 10-Q came on 1 May, so the latest
    # four quarters are calendar 2024, each from the filing that first gave it:
    #   Q1 3,177 (10-Q 2024-05-02) + Q2 2,411 (10-Q 2024-07-29)
    #   + Q3 2,848 (10-Q 2024-10-24)
    #   + Q4 2,195 (10-K: FY 10,631 - 3,177 - 2,411 - 2,848)   = $10,631m
    # Shares: the 10-K's cover page, 4,301,000,395 as of 2025-02-18 (filed
    # 2025-02-20). Coca-Cola has not split since 2012: split factor 1.
    #   market cap = 72.5500030518 x 4,301,000,395 x 1 = $312,037,591,783
    #   P/E        = 312,037,591,783 / 10,631,000,000   = 29.3517
    r = row(wh, "KO", "2025-04-30")
    assert r["close"] == pytest.approx(72.5500030518, abs=1e-9)
    assert (r["basis"], r["period_end"]) == ("TTM", date(2024, 12, 31))
    assert r["net_income"] == 3_177e6 + 2_411e6 + 2_848e6 + 2_195e6 == 10_631e6
    assert r["shares"] == 4_301_000_395 and r["shares_filed"] == date(2025, 2, 20)
    assert r["split_factor"] == 1.0
    assert r["market_cap"] == pytest.approx(312_037_591_783, abs=1)
    assert r["pe"] == pytest.approx(29.3517, abs=5e-5)


def test_ko_pe_at_may_2025_month_end_by_hand(wh):
    # 30 May 2025, close $72.0999984741. The Q1 2025 10-Q (filed 2025-05-01)
    # is now public: the four quarters run from Q2 2024 to Q1 2025,
    #   2,411 + 2,848 + 2,195 + 3,330 (10-Q 2025-05-01)        = $10,784m
    # Shares: that 10-Q's cover page, 4,304,266,738 as of 2025-04-29.
    #   market cap = 72.0999984741 x 4,304,266,738 = $310,337,625,242
    #   P/E        = 310,337,625,242 / 10,784,000,000 = 28.7776
    r = row(wh, "KO", "2025-05-30")
    assert (r["basis"], r["period_end"]) == ("TTM", date(2025, 3, 28))
    assert r["net_income"] == 2_411e6 + 2_848e6 + 2_195e6 + 3_330e6 == 10_784e6
    assert r["shares"] == 4_304_266_738 and r["shares_accession"] == KO_Q1_2025_10Q
    assert r["market_cap"] == pytest.approx(310_337_625_242, abs=1)
    assert r["pe"] == pytest.approx(28.7776, abs=5e-5)
    # EV/EBIT on the same day: EV = market cap + debt 48,738 - cash 8,417
    # + other claims (noncontrolling interests 1,516 - short-term investments
    # 2,020 from the FY2024 10-K) = $350,154,625,242; operating income
    # 2,632 + 2,510 + 2,709 + 3,659 = $11,510m; 350,154.6 / 11,510 = 30.4218.
    assert r["total_debt"] == 43_530e6 + 5_208e6
    assert r["other_claims"] == 1_516e6 - 2_020e6
    assert r["operating_income"] == 11_510e6
    assert r["ev_ebit"] == pytest.approx(30.4218, abs=5e-5)


def test_a_filing_one_day_after_a_month_end_is_not_used_then(wh):
    # The Q1 2025 10-Q's figures and share count became public on 1 May 2025.
    vint = wh.execute("SELECT DISTINCT known_from FROM staging.figure_vintages "
                      "WHERE ticker = 'KO' AND accession = ?", [KO_Q1_2025_10Q]).fetchall()
    assert vint == [(date(2025, 5, 1),)]
    april, may = row(wh, "KO", "2025-04-30"), row(wh, "KO", "2025-05-30")
    assert april["period_end"] < date(2025, 3, 28) <= may["period_end"]
    assert april["figures_known_from"] <= date(2025, 4, 30)
    assert april["shares_accession"] != KO_Q1_2025_10Q
    # The stored (latest-filing) TTM to 28 March 2025 exists, but not at that month end.
    assert wh.execute("SELECT count(*) FROM mart.ttm WHERE ticker = 'KO' "
                      "AND period_end = DATE '2025-03-28'").fetchone() == (1,)


def test_the_same_filing_dated_on_the_month_end_is_used(tmp_path, extract_copy):
    # The boundary the other way: with the 10-Q's facts and cover page dated
    # 30 April 2025 (on, not after, the month end), April's row uses them.
    path = extract_copy / "sec" / "companyfacts_KO.json"
    facts = json.loads(path.read_text())
    for tags in facts["facts"].values():
        for body in tags.values():
            for rows in body["units"].values():
                for r in rows:
                    if r["accn"] == KO_Q1_2025_10Q:
                        r["filed"] = "2025-04-30"
    path.write_text(json.dumps(facts))
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    april = row(con, "KO", "2025-04-30")
    assert april["period_end"] == date(2025, 3, 28)
    assert april["net_income"] == 10_784e6
    assert april["shares"] == 4_304_266_738
    # 72.5500030518 x 4,304,266,738 / 10,784,000,000 = 28.9572
    assert april["pe"] == pytest.approx(28.9572, abs=5e-5)
    con.close()


def test_fiscal_year_basis_before_four_quarters_are_filed(wh):
    # 30 April 2018: the extract keeps 10-Q figures only for quarters from
    # 2021, so the multiple is on the latest 10-K, FY2017 (filed 2018-02-23):
    # net income $1,248m (after the US tax reform charge). The 10-Q filed
    # 2018-05-01 is not yet public, so the shares are the 10-K's cover page,
    # 4,265,906,533 as of 2018-02-16.
    #   P/E = 43.2099990845 x 4,265,906,533 / 1,248,000,000 = 147.7002
    r = row(wh, "KO", "2018-04-30")
    assert (r["basis"], r["period_end"]) == ("FY", date(2017, 12, 31))
    assert r["shares"] == 4_265_906_533 and r["shares_filed"] == date(2018, 2, 23)
    assert r["pe"] == pytest.approx(147.7002, abs=5e-5)
    assert row(wh, "KO", "2018-05-31")["shares_filed"] == date(2018, 5, 1)


def test_share_count_filed_before_a_split_is_put_on_the_close_basis(wh):
    # Walmart split 3-for-1 on 26 February 2024; Yahoo's closes are restated
    # for it, so January 2024's close is $55.0833320618, a third of the
    # traded price. The cover page of the 10-Q filed 2023-11-30 gives
    # 2,692,233,703 shares as of 2023-11-28, before the split:
    #   shares on the close's basis = 2,692,233,703 x 3 = 8,076,701,109
    # TTM net income to 31 October 2023, each quarter as first filed:
    #   6,275 (Q4 FY2023, 10-K 2023-03-17) + 1,673 + 7,891 + 453 = $16,292m
    #   P/E = 55.0833320618 x 8,076,701,109 / 16,292,000,000 = 27.3074
    r = row(wh, "WMT", "2024-01-31")
    assert r["split_factor"] == 3.0
    assert r["shares"] == 2_692_233_703
    assert r["net_income"] == (6_275 + 1_673 + 7_891 + 453) * 1e6
    assert r["pe"] == pytest.approx(27.3074, abs=5e-5)
    # After the 10-K filed 2024-03-15 the cover count is post-split: factor 1.
    assert row(wh, "WMT", "2024-03-28")["split_factor"] == 1.0


def test_loss_and_missing_lines_read_not_available(wh):
    rows = wh.execute("SELECT net_income, pe, pe_reason FROM mart.multiples_history "
                      "WHERE net_income <= 0 AND shares IS NOT NULL").fetchall()
    assert rows and all(pe is None and reason == "loss: net income not positive"
                        for _, pe, reason in rows)
    assert wh.execute("SELECT count(*) FROM mart.multiples_history WHERE "
                      "(pe IS NULL) <> (pe_reason IS NOT NULL) OR "
                      "(ev_ebit IS NULL) <> (ev_ebit_reason IS NOT NULL) OR "
                      "(ev_revenue IS NULL) <> (ev_revenue_reason IS NOT NULL)").fetchone() == (0,)


def test_latest_month_matches_the_valuation_snapshot_ttm(wh):
    # At the latest close the filings then public are the latest filings, so
    # P/E and EV/EBIT equal the snapshot's TTM multiples wherever they are positive.
    pairs = wh.execute("""
        SELECT h.ticker, h.pe, v.pe_ttm, h.ev_ebit, v.ev_ebit_ttm
        FROM mart.multiples_history h JOIN mart.valuation_snapshot v USING (ticker)
        WHERE h.month_end = v.price_date""").fetchall()
    assert len(pairs) == 100
    for t, pe, pe_ttm, ev_ebit, ev_ebit_ttm in pairs:
        if pe_ttm is not None and pe_ttm > 0:
            assert pe == pytest.approx(pe_ttm, rel=1e-12), t
        if ev_ebit_ttm is not None and ev_ebit_ttm > 0:
            assert ev_ebit == pytest.approx(ev_ebit_ttm, rel=1e-12), t


def test_vintages_keep_the_first_filed_value_and_its_date():
    # Coca-Cola's Q4 2024 net income is derived from the 10-K (FY - Q1 - Q2 - Q3)
    # and becomes public with it on 2025-02-20.
    v = pit.vintages(load_company_facts(config.EXTRACT_DIR, "KO"),
                     load_annual_facts(config.EXTRACT_DIR, "KO"), "KO")
    q4 = [x for x in v if (x.basis, x.concept, x.period_end) == ("quarter", "net_income", "2024-12-31")]
    assert [(x.value, x.known_from, x.derived) for x in q4] == [(2_195e6, "2025-02-20", True)]
    assert all(x.filed <= x.known_from and x.period_end < x.known_from for x in v)


def test_recompute_from_raw_equals_the_mart_for_coca_cola(wh):
    stored = {r["month_end"].isoformat(): r for r in mh.history(wh, "KO")}
    raw = mh.recompute("KO")
    assert len(raw) == len(stored) == 121
    for r in raw:
        m = stored[r["month_end"]]
        for k in ("pe", "ev_ebit", "ev_revenue", "market_cap", "net_income"):
            assert (m[k] is None) == (r.get(k) is None) and (m[k] is None or m[k] == pytest.approx(r[k], rel=1e-12))


def test_summary_statistics_by_hand():
    # Twelve month ends 10..21 and a latest value of 13 (13 values in all):
    # sorted 10 11 12 13 13 14 ... 21. PERCENTILE.INC: rank (n - 1) x p + 1.
    #   median: rank 7 -> 15;  Q1: rank 4 -> 13;  Q3: rank 10 -> 18
    #   percentile of 13: 3 values below it / (13 - 1) = 0.25
    rows = [{"month_end": date(2020, m, 1), "pe": float(9 + m), "pe_reason": None}
            for m in range(1, 13)]
    rows.append({"month_end": date(2021, 1, 1), "pe": 13.0, "pe_reason": None})
    s = mh.summarise(rows, "pe")
    assert (s.n, s.median, s.q1, s.q3, s.latest) == (13, 15.0, 13.0, 18.0, 13.0)
    assert s.percentile == 0.25
    # A missing latest value: no percentile, and its reason kept.
    rows.append({"month_end": date(2021, 2, 1), "pe": None, "pe_reason": "loss: net income not positive"})
    s = mh.summarise(rows, "pe")
    assert s.latest is None and s.percentile is None and s.n == 13
    assert s.latest_reason.startswith("loss")
    # Fewer than twelve values: no statistics.
    assert mh.summarise(rows[:5], "pe").median is None
