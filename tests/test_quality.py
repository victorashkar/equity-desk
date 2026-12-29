"""Earnings quality and distress scores (mart.quality_scores, quality.py, the
Company view's quality card, the screener's quality columns): Piotroski,
Altman, Sloan and Beneish.

Two companies worked by hand from their 10-Ks, then hand-made fixtures run
through the mart's own SQL for every signal's boundary.

Coca-Cola (SIC 2080, a manufacturer: the original Z), fiscal 2025, from its
10-K for the year ended 31 December 2025 (accession 0001628280-26-010047,
filed 20 February 2026; FY2023 balances from the FY2024 10-K,
0000021344-25-000011). USD millions:

                          FY2025    FY2024    FY2023
    net income            13,107    10,631
    operating cash flow    7,408
    revenue               47,941    47,061
    gross profit          29,544    28,737
    total assets         104,816   100,549    97,703
    long-term debt        42,119    42,375
    current assets        31,044    25,997
    current liabilities   21,281    25,249
    cash                  10,270    10,828
    short-term debt        3,373     2,147   (current part of long-term debt
                                              + commercial paper + other
                                              short-term borrowings)
    depreciation           1,050
    operating income      13,762
    retained earnings     80,382
    total liabilities     70,541   (liabilities and equity - total equity)
    shareholders' equity  32,169

  Piotroski
    1 ROA = 13,107 / 100,549 = 13.04% > 0                                  1
    2 CFO = 7,408 / 100,549 = 7.37% > 0                                    1
    3 ROA last year = 10,631 / 97,703 = 10.88%; 13.04% > 10.88%            1
    4 CFO 7.37% > ROA 13.04%? no (cash flow fell short of earnings)        0
    5 leverage = 42,119 / ((104,816 + 100,549) / 2) = 41.02%,
      last year 42,375 / ((100,549 + 97,703) / 2) = 42.75%: fell           1
    6 current ratio 31,044 / 21,281 = 1.459 against 25,997 / 25,249 = 1.030 1
    7 cover-page shares 4,300,723,069 (18 Feb 2026) against 4,301,000,395
      (18 Feb 2025, FY2024 10-K): not more                                 1
    8 gross margin 29,544 / 47,941 = 61.63% against 28,737 / 47,061 = 61.06% 1
    9 asset turnover 47,941 / 100,549 = 0.477 against 47,061 / 97,703 = 0.482 0
    F-score 7 of 9

  Altman, original Z
    X1 = (31,044 - 21,281) / 104,816        = 0.0931
    X2 = 80,382 / 104,816                   = 0.7669
    X3 = 13,762 / 104,816                   = 0.1313
    X4 = market value of equity / total liabilities:
         4,300,723,069 shares x $79.84 (close on 20 Feb 2026, the filing
         date) = $343,370m; / 70,541 = 4.8677
    X5 = 47,941 / 104,816                   = 0.4574
    Z = 1.2 x 0.0931 + 1.4 x 0.7669 + 3.3 x 0.1313 + 0.6 x 4.8677 + 1.0 x 0.4574
      = 0.1118 + 1.0736 + 0.4333 + 2.9206 + 0.4574 = 4.997: safe (above 2.99)

  Sloan
    balance sheet: (5,047 - (-558)) - (-3,968 - 1,226) - 1,050 = 9,749;
                   / average assets 102,682.5 = 9.49%
    cash flow:     (13,107 - 7,408) / 102,682.5 = 5.55%

  Beneish (1999), from the same 10-K (FY2024 columns as restated there):
                          FY2025    FY2024
    receivables            3,038     3,569   (AccountsReceivableNetCurrent)
    net PP&E               9,613    10,303
    depreciation           1,050     1,075   (DepreciationDepletionAndAmortization)
    SG&A                  14,521    14,582
    current liabilities   21,281    25,249
    long-term debt        42,119    42,375
    DSRI = (3,038 / 47,941) / (3,569 / 47,061) = 0.06337 / 0.07584   = 0.8356
    GMI  = 61.06% / 61.63%                                          = 0.9909
    AQI  = (1 - (31,044 + 9,613) / 104,816) / (1 - (25,997 + 10,303) / 100,549)
         = 0.61211 / 0.63898                                        = 0.9579
    SGI  = 47,941 / 47,061                                          = 1.0187
    DEPI = (1,075 / 11,378) / (1,050 / 10,663) = 0.09448 / 0.09847  = 0.9595
    SGAI = (14,521 / 47,941) / (14,582 / 47,061) = 0.30289 / 0.30985 = 0.9775
    TATA = (13,107 - 7,408) / 104,816                               = 0.0544
    LVGI = ((21,281 + 42,119) / 104,816) / ((25,249 + 42,375) / 100,549)
         = 0.60487 / 0.67255                                        = 0.8994
    M = -4.84 + 0.920 x 0.8356 + 0.528 x 0.9909 + 0.404 x 0.9579 + 0.892 x 1.0187
        + 0.115 x 0.9595 - 0.172 x 0.9775 + 4.679 x 0.0544 - 0.327 x 0.8994
      = -4.84 + 0.7687 + 0.5232 + 0.3870 + 0.9087 + 0.1103 - 0.1681 + 0.2544 - 0.2941
      = -2.35: below -1.78, not flagged. Furthest from 1: DSRI (receivables
      fell 15% while sales rose 2%) and LVGI (current liabilities fell).

Netflix (SIC 7841, a service company: Z''), fiscal 2025, from its 10-K for
the year ended 31 December 2025 (accession 0001065280-26-000034, filed 23
January 2026; FY2023 figures from 0001065280-25-000044). USD thousands as
filed:

                          FY2025        FY2024        FY2023
    net income            10,981,201     8,711,631
    operating cash flow   10,149,273
    revenue               45,183,036    39,000,966
    cost of revenues      23,275,329    21,038,464
    total assets          55,596,993    53,630,374    48,731,992
    long-term debt        13,463,971    13,798,351
    current assets        13,020,191    13,100,379
    current liabilities   10,980,930    10,755,400
    cash                   9,033,681     7,804,733
    short-term debt          998,865     1,784,453
    depreciation             333,389
    operating income      13,326,603
    retained earnings     42,282,118
    total liabilities     28,981,505
    stockholders' equity  26,615,488

  Piotroski
    1 ROA = 10,981,201 / 53,630,374 = 20.48% > 0                           1
    2 CFO = 10,149,273 / 53,630,374 = 18.92% > 0                           1
    3 ROA last year = 8,711,631 / 48,731,992 = 17.88%                      1
    4 CFO 18.92% > ROA 20.48%? no                                          0
    5 leverage 13,463,971 / 54,613,683.5 = 24.65% against
      13,798,351 / 51,181,183 = 26.96%: fell                               1
    6 current ratio 1.186 against 1.218: fell                              0
    7 shares 4,222,162,150 (31 Dec 2025) against 427,757,100 (31 Dec 2024)
      x 10 for the 10-for-1 split of 17 November 2025 = 4,277,571,000:
      fewer                                                                1
      (without the split the count would look ten times larger and the
      signal would wrongly be 0)
    8 gross margin (45,183,036 - 23,275,329) / 45,183,036 = 48.49%
      against 46.06%                                                       1
    9 asset turnover 45,183,036 / 53,630,374 = 0.842 against
      39,000,966 / 48,731,992 = 0.800                                      1
    F-score 7 of 9

  Altman, Z'' (book equity, no sales term)
    X1 = (13,020,191 - 10,980,930) / 55,596,993 = 0.03668
    X2 = 42,282,118 / 55,596,993                = 0.76051
    X3 = 13,326,603 / 55,596,993                = 0.23970
    X4 = 26,615,488 / 28,981,505                = 0.91836
    Z'' = 6.56 x 0.03668 + 3.26 x 0.76051 + 6.72 x 0.23970 + 1.05 x 0.91836
        = 0.2406 + 2.4793 + 1.6108 + 0.9643 = 5.295: safe (above 2.60)

  Sloan
    balance sheet: (-80,188 - 1,228,948) - (225,530 - (-785,588)) - 333,389
                   = -2,653,643; / 54,613,683.5 = -4.86%
    cash flow:     (10,981,201 - 10,149,273) / 54,613,683.5 = 1.52%

  Beneish
                          FY2025        FY2024
    net PP&E               2,004,350     1,593,756
    depreciation             333,389       328,914
    SG&A                   5,189,714     4,619,593   (selling and marketing
                                                      3,301,306 + general and
                                                      administrative 1,888,408;
                                                      2,917,554 + 1,702,039)
    current liabilities   10,980,930    10,755,400
    long-term debt        13,463,971    13,798,351
    Netflix's balance sheet has no receivables line: its trade receivables sit
    in other current assets and are tagged only in a note, as
    TradeReceivablesHeldForSaleAmount, an element the receivables concept
    does not read. So DSRI, and with it the score, is not available, with the
    reason "receivables not tagged in FY2025". The other seven:
    GMI  = 46.06% / 48.49%                                          = 0.9499
    AQI  = (1 - (13,020,191 + 2,004,350) / 55,596,993)
           / (1 - (13,100,379 + 1,593,756) / 53,630,374)
         = 0.72976 / 0.72601                                        = 1.0052
    SGI  = 45,183,036 / 39,000,966                                  = 1.1585
    DEPI = (328,914 / 1,922,670) / (333,389 / 2,337,739)
         = 0.17107 / 0.14261                                        = 1.1996
    SGAI = (5,189,714 / 45,183,036) / (4,619,593 / 39,000,966)
         = 0.11486 / 0.11845                                        = 0.9697
    TATA = (10,981,201 - 10,149,273) / 55,596,993                   = 0.0150
    LVGI = ((10,980,930 + 13,463,971) / 55,596,993)
           / ((10,755,400 + 13,798,351) / 53,630,374)
         = 0.43968 / 0.45783                                        = 0.9604
    Furthest from 1: DEPI (net PP&E grew 26% while depreciation grew 1%) and
    SGI (revenue up 15.9%). The seven weighted terms and the constant sum to
    -3.17, so DSRI would have to exceed (-1.78 + 3.17) / 0.920 = 1.51 for the
    score to cross the cut-off.
"""

import json
from datetime import date

import duckdb
import pytest

from equity_desk import bench, config, quality as qs, screener as scr, transform, view_trace as vt
from equity_desk.queries import NOT_AVAILABLE
from equity_desk.views import quality as qv
from test_transform import needs_dbt

M = 1_000_000
K = 1_000


def row(con, ticker: str, year: int) -> dict:
    return next(r for r in qs.rows(con, ticker) if r["fiscal_year"] == year)


# ------------------------------------------------------------------ the inputs are the filed values
KO_10K, KO_PRIOR = "0001628280-26-010047", "0000021344-25-000011"
KO_INPUTS = {   # (tag, period end, accession): USD millions, as typed above
    ("NetIncomeLoss", "2025-12-31", KO_10K): 13_107,
    ("NetCashProvidedByUsedInOperatingActivities", "2025-12-31", KO_10K): 7_408,
    ("Revenues", "2025-12-31", KO_10K): 47_941,
    ("GrossProfit", "2025-12-31", KO_10K): 29_544,
    ("Assets", "2025-12-31", KO_10K): 104_816,
    ("Assets", "2024-12-31", KO_10K): 100_549,
    ("Assets", "2023-12-31", KO_PRIOR): 97_703,
    ("AssetsCurrent", "2025-12-31", KO_10K): 31_044,
    ("LiabilitiesCurrent", "2025-12-31", KO_10K): 21_281,
    ("OperatingIncomeLoss", "2025-12-31", KO_10K): 13_762,
    ("RetainedEarningsAccumulatedDeficit", "2025-12-31", KO_10K): 80_382,
    ("StockholdersEquity", "2025-12-31", KO_10K): 32_169,
    # Beneish
    ("AccountsReceivableNetCurrent", "2025-12-31", KO_10K): 3_038,
    ("AccountsReceivableNetCurrent", "2024-12-31", KO_10K): 3_569,
    ("PropertyPlantAndEquipmentNet", "2025-12-31", KO_10K): 9_613,
    ("PropertyPlantAndEquipmentNet", "2024-12-31", KO_10K): 10_303,
    ("DepreciationDepletionAndAmortization", "2025-12-31", KO_10K): 1_050,
    ("DepreciationDepletionAndAmortization", "2024-12-31", KO_10K): 1_075,
    ("SellingGeneralAndAdministrativeExpense", "2025-12-31", KO_10K): 14_521,
    ("SellingGeneralAndAdministrativeExpense", "2024-12-31", KO_10K): 14_582,
    ("LiabilitiesCurrent", "2024-12-31", KO_10K): 25_249,
    ("LongTermDebtAndCapitalLeaseObligations", "2025-12-31", KO_10K): 42_119,
    ("LongTermDebtAndCapitalLeaseObligations", "2024-12-31", KO_10K): 42_375,
    ("Revenues", "2024-12-31", KO_10K): 47_061,
    ("GrossProfit", "2024-12-31", KO_10K): 28_737,
    ("AssetsCurrent", "2024-12-31", KO_10K): 25_997,
}
NFLX_10K, NFLX_PRIOR = "0001065280-26-000034", "0001065280-25-000044"
NFLX_INPUTS = {   # USD thousands, as typed above
    ("NetIncomeLoss", "2025-12-31", NFLX_10K): 10_981_201,
    ("NetCashProvidedByUsedInOperatingActivities", "2025-12-31", NFLX_10K): 10_149_273,
    ("Revenues", "2025-12-31", NFLX_10K): 45_183_036,
    ("CostOfRevenue", "2025-12-31", NFLX_10K): 23_275_329,
    ("Assets", "2025-12-31", NFLX_10K): 55_596_993,
    ("Assets", "2023-12-31", NFLX_PRIOR): 48_731_992,
    ("AssetsCurrent", "2025-12-31", NFLX_10K): 13_020_191,
    ("LiabilitiesCurrent", "2025-12-31", NFLX_10K): 10_980_930,
    ("OperatingIncomeLoss", "2025-12-31", NFLX_10K): 13_326_603,
    ("RetainedEarningsAccumulatedDeficit", "2025-12-31", NFLX_10K): 42_282_118,
    ("Liabilities", "2025-12-31", NFLX_10K): 28_981_505,
    ("StockholdersEquity", "2025-12-31", NFLX_10K): 26_615_488,
    # Beneish
    ("PropertyPlantAndEquipmentNet", "2025-12-31", NFLX_10K): 2_004_350,
    ("PropertyPlantAndEquipmentNet", "2024-12-31", NFLX_10K): 1_593_756,
    ("DepreciationDepletionAndAmortization", "2025-12-31", NFLX_10K): 333_389,
    ("DepreciationDepletionAndAmortization", "2024-12-31", NFLX_10K): 328_914,
    ("SellingAndMarketingExpense", "2025-12-31", NFLX_10K): 3_301_306,
    ("SellingAndMarketingExpense", "2024-12-31", NFLX_10K): 2_917_554,
    ("GeneralAndAdministrativeExpense", "2025-12-31", NFLX_10K): 1_888_408,
    ("GeneralAndAdministrativeExpense", "2024-12-31", NFLX_10K): 1_702_039,
    ("LiabilitiesCurrent", "2024-12-31", NFLX_10K): 10_755_400,
    ("LongTermDebtNoncurrent", "2025-12-31", NFLX_10K): 13_463_971,
    ("LongTermDebtNoncurrent", "2024-12-31", NFLX_10K): 13_798_351,
    ("Revenues", "2024-12-31", NFLX_10K): 39_000_966,
    ("CostOfRevenue", "2024-12-31", NFLX_10K): 21_038_464,
    ("Assets", "2024-12-31", NFLX_10K): 53_630_374,
    ("AssetsCurrent", "2024-12-31", NFLX_10K): 13_100_379,
}


@pytest.mark.parametrize("ticker,inputs,unit", [("KO", KO_INPUTS, M), ("NFLX", NFLX_INPUTS, K)])
def test_each_input_is_the_filed_value(ticker, inputs, unit):
    facts = json.loads((config.EXTRACT_DIR / "sec" / f"companyfacts_{ticker}.json").read_text())
    for (tag, end, accession), want in inputs.items():
        vals = {f["val"] for f in facts["facts"]["us-gaap"][tag]["units"]["USD"]
                if f["accn"] == accession and f["end"] == end
                and (f.get("start") is None or f["start"][:4] == end[:4])}
        assert vals == {want * unit}, (tag, end)


# ------------------------------------------------------------------ Coca-Cola, worked by hand
def test_coca_cola_fy2025_matches_the_hand_calculation(wh):
    r = row(wh, "KO", 2025)
    assert r["roa"] == pytest.approx(13_107 / 100_549, rel=1e-12)
    assert r["roa_prior"] == pytest.approx(10_631 / 97_703, rel=1e-12)
    assert r["cfo_to_assets"] == pytest.approx(7_408 / 100_549, rel=1e-12)
    assert r["leverage"] == pytest.approx(42_119 / ((104_816 + 100_549) / 2), rel=1e-12)
    assert r["leverage_prior"] == pytest.approx(42_375 / ((100_549 + 97_703) / 2), rel=1e-12)
    assert r["current_ratio"] == pytest.approx(31_044 / 21_281, rel=1e-12)
    assert r["gross_margin"] == pytest.approx(29_544 / 47_941, rel=1e-12)
    assert r["asset_turnover"] == pytest.approx(47_941 / 100_549, rel=1e-12)
    assert r["asset_turnover_prior"] == pytest.approx(47_061 / 97_703, rel=1e-12)
    assert (r["shares"], r["shares_prior"], r["split_factor_prior"]) == (4_300_723_069, 4_301_000_395, 1.0)
    assert [r[s.key] for s in qs.SIGNALS] == [1, 1, 1, 0, 1, 1, 1, 1, 0]
    assert (r["f_score"], r["f_signals"], r["f_score_text"]) == (7, 9, "7 of 9")
    # Altman, original Z: market value at the close on the filing date
    assert r["z_model"] == "original"
    assert str(r["filing_date"]) == str(r["close_date"]) == "2026-02-20"
    assert r["close"] == pytest.approx(79.84, abs=0.005)
    mve = 4_300_723_069 * r["close"]
    assert r["market_value_equity"] == pytest.approx(mve, rel=1e-12)
    x = [(31_044 - 21_281) / 104_816, 80_382 / 104_816, 13_762 / 104_816,
         mve / (70_541 * M), 47_941 / 104_816]
    for got, want in zip((r["z_x1"], r["z_x2"], r["z_x3"], r["z_x4"], r["z_x5"]), x):
        assert got == pytest.approx(want, rel=1e-12)
    z = 1.2 * x[0] + 1.4 * x[1] + 3.3 * x[2] + 0.6 * x[3] + 1.0 * x[4]
    assert r["z_score"] == pytest.approx(z, rel=1e-12)
    assert round(r["z_score"], 2) == 5.00 and r["z_zone"] == "safe"
    # Sloan
    bs = (31_044 - 25_997) - (10_270 - 10_828) - ((21_281 - 25_249) - (3_373 - 2_147)) - 1_050
    assert bs == 9_749 and r["balance_sheet_accruals"] == pytest.approx(bs * M, abs=1)
    assert r["balance_sheet_accrual_ratio"] == pytest.approx(9_749 / 102_682.5, rel=1e-12)
    assert r["cash_flow_accrual_ratio"] == pytest.approx((13_107 - 7_408) / 102_682.5, rel=1e-12)
    # Beneish
    dsri = (3_038 / 47_941) / (3_569 / 47_061)
    gmi = (28_737 / 47_061) / (29_544 / 47_941)
    aqi = (1 - (31_044 + 9_613) / 104_816) / (1 - (25_997 + 10_303) / 100_549)
    sgi = 47_941 / 47_061
    depi = (1_075 / (1_075 + 10_303)) / (1_050 / (1_050 + 9_613))
    sgai = (14_521 / 47_941) / (14_582 / 47_061)
    tata = (13_107 - 7_408) / 104_816
    lvgi = ((21_281 + 42_119) / 104_816) / ((25_249 + 42_375) / 100_549)
    want = [dsri, gmi, aqi, sgi, depi, sgai, tata, lvgi]
    for i, w in zip(qs.INDICES, want):
        assert r[i.key] == pytest.approx(w, rel=1e-12), i.key
        assert r[f"{i.key}_reason"] is None
    assert [round(r[i.key], 4) for i in qs.INDICES] == [
        0.8356, 0.9909, 0.9579, 1.0187, 0.9595, 0.9775, 0.0544, 0.8994]
    m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi
         - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    assert r["m_score"] == pytest.approx(m, rel=1e-12)
    assert round(r["m_score"], 2) == -2.35 and r["m_flag"] is False and r["m_reason"] is None
    assert qs.furthest_from_one(r) == ["m_dsri", "m_lvgi"]
    assert qs.headline(r) == (
        "FY2025: F-score 7 of 9; original Z (manufacturer) 5.00, safe zone (distress below 1.81, "
        "safe above 2.99); accruals 5.55% of average assets from the cash flow statement, 9.49% "
        "from the balance sheet; Beneish M-score -2.35, below the -1.78 cut-off.")


# ------------------------------------------------------------------ Netflix, worked by hand
def test_netflix_fy2025_matches_the_hand_calculation(wh):
    r = row(wh, "NFLX", 2025)
    assert r["roa"] == pytest.approx(10_981_201 / 53_630_374, rel=1e-12)
    assert r["roa_prior"] == pytest.approx(8_711_631 / 48_731_992, rel=1e-12)
    assert r["leverage"] == pytest.approx(13_463_971 / 54_613_683.5, rel=1e-12)
    assert r["leverage_prior"] == pytest.approx(13_798_351 / 51_181_183, rel=1e-12)
    assert r["current_ratio"] == pytest.approx(13_020_191 / 10_980_930, rel=1e-12)
    assert r["current_ratio_prior"] == pytest.approx(13_100_379 / 10_755_400, rel=1e-12)
    assert r["gross_margin"] == pytest.approx((45_183_036 - 23_275_329) / 45_183_036, rel=1e-12)
    # the 10-for-1 split of November 2025 puts last year's count on this year's basis
    assert (r["shares"], r["shares_prior"], r["split_factor_prior"]) == (4_222_162_150, 427_757_100, 10.0)
    assert r["shares_prior_adjusted"] == 4_277_571_000
    assert [r[s.key] for s in qs.SIGNALS] == [1, 1, 1, 0, 1, 0, 1, 1, 1]
    assert (r["f_score"], r["f_signals"]) == (7, 9)
    # Altman Z'': book equity, no sales term
    assert r["z_model"] == "z_double_prime" and r["z_x5"] is None and r["z_term5"] is None
    x = [(13_020_191 - 10_980_930) / 55_596_993, 42_282_118 / 55_596_993,
         13_326_603 / 55_596_993, 26_615_488 / 28_981_505]
    for got, want in zip((r["z_x1"], r["z_x2"], r["z_x3"], r["z_x4"]), x):
        assert got == pytest.approx(want, rel=1e-12)
    assert r["z_score"] == pytest.approx(6.56 * x[0] + 3.26 * x[1] + 6.72 * x[2] + 1.05 * x[3],
                                         rel=1e-12)
    assert round(r["z_score"], 3) == 5.295 and r["z_zone"] == "safe"
    bs = ((13_020_191 - 13_100_379) - (9_033_681 - 7_804_733)
          - ((10_980_930 - 10_755_400) - (998_865 - 1_784_453)) - 333_389)
    assert bs == -2_653_643
    assert r["balance_sheet_accrual_ratio"] == pytest.approx(bs / 54_613_683.5, rel=1e-12)
    assert r["cash_flow_accrual_ratio"] == pytest.approx(
        (10_981_201 - 10_149_273) / 54_613_683.5, rel=1e-12)
    # Beneish: no receivables line, so no DSRI and no score; the other seven
    assert r["receivables"] is None and r["m_dsri"] is None
    assert r["m_dsri_reason"] == "receivables not tagged in FY2025"
    assert r["m_score"] is None and r["m_flag"] is None
    assert r["m_reason"] == "DSRI: receivables not tagged in FY2025"
    want = {
        "m_gmi": ((39_000_966 - 21_038_464) / 39_000_966) / ((45_183_036 - 23_275_329) / 45_183_036),
        "m_aqi": (1 - (13_020_191 + 2_004_350) / 55_596_993)
                 / (1 - (13_100_379 + 1_593_756) / 53_630_374),
        "m_sgi": 45_183_036 / 39_000_966,
        "m_depi": (328_914 / (328_914 + 1_593_756)) / (333_389 / (333_389 + 2_004_350)),
        "m_sgai": ((3_301_306 + 1_888_408) / 45_183_036) / ((2_917_554 + 1_702_039) / 39_000_966),
        "m_tata": (10_981_201 - 10_149_273) / 55_596_993,
        "m_lvgi": ((10_980_930 + 13_463_971) / 55_596_993)
                  / ((10_755_400 + 13_798_351) / 53_630_374),
    }
    for k, w in want.items():
        assert r[k] == pytest.approx(w, rel=1e-12), k
    assert {k: round(r[k], 4) for k in want} == {
        "m_gmi": 0.9499, "m_aqi": 1.0052, "m_sgi": 1.1585, "m_depi": 1.1996, "m_sgai": 0.9697,
        "m_tata": 0.0150, "m_lvgi": 0.9604}
    assert qs.furthest_from_one(r) == ["m_depi", "m_sgi"]
    # the seven terms and the constant: DSRI would need to exceed 1.51 to cross -1.78
    rest = -4.84 + sum(i.coefficient * r[i.key] for i in qs.INDICES if i.key != "m_dsri")
    assert round(rest, 2) == -3.17 and round((-1.78 - rest) / 0.920, 2) == 1.51


def test_a_finance_filer_gets_no_z_score_with_the_reason(wh):
    r = row(wh, "JPM", 2025)
    assert r["sic"] == 6021 and r["z_model"] is None and r["z_score"] is None
    assert r["z_reason"].startswith("SIC 6021 is finance, insurance or real estate (6000 to 6799)")
    assert all(r[k] is None for k in ("z_x1", "z_x2", "z_x3", "z_x4", "z_x5", "z_zone"))
    # its F-score is still computed, out of the signals a bank's statements allow
    assert r["f_score_text"] == f"{r['f_score']} of {r['f_signals']}" and r["f_signals"] < 9
    n = wh.execute("SELECT count(DISTINCT ticker) FROM mart.quality_scores WHERE sic BETWEEN 6000 "
                   "AND 6799 AND z_score IS NULL AND z_reason LIKE 'SIC %finance%'").fetchone()[0]
    assert n == 24


def test_every_score_is_the_sum_of_its_signals_and_every_zone_matches(wh):
    bad = wh.execute("""
        SELECT count(*) FROM mart.quality_scores WHERE
          coalesce(f_score, -1) <> CASE WHEN f_signals = 0 THEN -1 ELSE
            coalesce(f_roa,0)+coalesce(f_cfo,0)+coalesce(f_delta_roa,0)+coalesce(f_accrual,0)
            +coalesce(f_delta_lever,0)+coalesce(f_delta_liquid,0)+coalesce(f_eq_offer,0)
            +coalesce(f_delta_margin,0)+coalesce(f_delta_turn,0) END
          OR (z_model = 'original' AND z_zone <> CASE WHEN z_score < 1.81 THEN 'distress'
                WHEN z_score > 2.99 THEN 'safe' ELSE 'grey' END)
          OR (z_model = 'z_double_prime' AND z_zone <> CASE WHEN z_score < 1.10 THEN 'distress'
                WHEN z_score > 2.60 THEN 'safe' ELSE 'grey' END)""").fetchone()[0]
    assert bad == 0


# ------------------------------------------------------------------ hand-made fixtures
COLUMNS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income",
           "operating_cash_flow", "depreciation", "cash", "current_assets", "total_assets",
           "current_liabilities", "total_liabilities", "long_term_debt", "short_term_debt",
           "equity", "retained_earnings", "receivables", "ppe_net", "sga")
# Three years of a made-up manufacturer on which every signal is 1: each test
# changes FY2023 (or drops a year) to put one signal on its boundary.
BASE = {
    2021: dict(total_assets=1000, net_income=50, operating_cash_flow=80, revenue=900,
               cost_of_revenue=540, current_assets=400, current_liabilities=200,
               long_term_debt=300, cash=100, short_term_debt=50, depreciation=30,
               operating_income=70, retained_earnings=200, total_liabilities=600, equity=400,
               receivables=90, ppe_net=280, sga=180),
    2022: dict(total_assets=1100, net_income=60, operating_cash_flow=90, revenue=1000,
               cost_of_revenue=590, current_assets=450, current_liabilities=210,
               long_term_debt=290, cash=110, short_term_debt=40, depreciation=32,
               operating_income=80, retained_earnings=240, total_liabilities=650, equity=450,
               receivables=110, ppe_net=320, sga=220),
    2023: dict(total_assets=1200, net_income=80, operating_cash_flow=100, revenue=1150,
               cost_of_revenue=670, current_assets=500, current_liabilities=220,
               long_term_debt=280, cash=120, short_term_debt=45, depreciation=35,
               operating_income=95, retained_earnings=300, total_liabilities=700, equity=500,
               receivables=130, ppe_net=350, sga=240),
}
# The cover page of each year's 10-K: (filed, as_of, shares)
COVERS = {2021: ("2022-02-15", "2022-02-10", 100), 2022: ("2023-02-15", "2023-02-10", 100),
          2023: ("2024-02-15", "2024-02-10", 100)}
CLOSES = [("2021-12-01", 10.0), ("2022-02-15", 10.0), ("2023-02-15", 10.0), ("2024-02-15", 10.0)]


def score(years=None, sic="3571", covers=None, closes=None, splits=()) -> dict[int, dict]:
    """Run mart.quality_scores' SQL on a hand-made company 'FIX'."""
    years = BASE if years is None else years
    covers = COVERS if covers is None else covers
    closes = CLOSES if closes is None else closes
    con = duckdb.connect()
    for s in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {s}")
    con.execute("CREATE TABLE mart.fundamentals_wide (ticker VARCHAR, fiscal_year INTEGER, "
                "period_end DATE, " + ", ".join(f"{c} DOUBLE" for c in COLUMNS) + ")")
    for y, v in years.items():
        con.execute(f"INSERT INTO mart.fundamentals_wide VALUES ('FIX', ?, ?, "
                    + ", ".join("?" for _ in COLUMNS) + ")",
                    [y, date(y, 12, 31)] + [v.get(c) for c in COLUMNS])
    con.execute("CREATE TABLE staging.stg_companies AS SELECT 'FIX' AS ticker, ?::VARCHAR AS sic", [sic])
    con.execute("CREATE TABLE staging.stg_cover_shares (ticker VARCHAR, as_of DATE, shares DOUBLE, "
                "accession VARCHAR, form VARCHAR, filed DATE)")
    for y, (filed, as_of, shares) in covers.items():
        con.execute("INSERT INTO staging.stg_cover_shares VALUES ('FIX', ?, ?, ?, '10-K', ?)",
                    [as_of, shares, f"0000000000-{y % 100:02d}-000001", filed])
    con.execute("CREATE TABLE staging.stg_prices (symbol VARCHAR, asset_class VARCHAR, date DATE, "
                "close DOUBLE)")
    for d, c in closes:
        con.execute("INSERT INTO staging.stg_prices VALUES ('FIX', 'stock', ?, ?)", [d, c])
    con.execute("CREATE TABLE raw.stock_splits (symbol VARCHAR, date DATE, ratio DOUBLE)")
    for d, ratio in splits:
        con.execute("INSERT INTO raw.stock_splits VALUES ('FIX', ?, ?)", [d, ratio])
    models = transform.load_models()
    con.execute("CREATE TABLE mart.quality_scores AS "
                + transform.render(models["quality_scores"], models, {"as_of": "current_date"}))
    cur = con.execute("SELECT * FROM mart.quality_scores ORDER BY fiscal_year")
    cols = [d[0] for d in cur.description]
    out = {r[1]: dict(zip(cols, r)) for r in cur.fetchall()}
    # The evaluation suite's Python recompute agrees on every fixture.
    counts = [{"accession": f"0000000000-{y % 100:02d}-000001", "form": "10-K",
               "filed": date.fromisoformat(f), "as_of": date.fromisoformat(a), "shares": s}
              for y, (f, a, s) in covers.items()]
    py = bench.python_quality(years, {y: date(y, 12, 31) for y in years},
                              int(sic) if sic else None, counts,
                              [(date.fromisoformat(d), c) for d, c in closes],
                              [(date.fromisoformat(d), r) for d, r in splits])
    for y, r in out.items():
        for k in bench.PIOTROSKI + ("f_score", "f_signals", "z_model", "z_zone", "m_flag"):
            assert r[k] == py[y][k], (y, k)
        for k in bench.QUALITY_FIGURES:
            assert (r[k] is None) == (py[y][k] is None), (y, k)
            if r[k] is not None:
                assert r[k] == pytest.approx(py[y][k], rel=1e-12), (y, k)
    return out


def with_2023(**changes) -> dict:
    years = {y: dict(v) for y, v in BASE.items()}
    years[2023].update(changes)
    return years


def signals(r: dict) -> list:
    return [r[s.key] for s in qs.SIGNALS]


def test_fixture_scores_nine_of_nine():
    r = score()[2023]
    assert signals(r) == [1] * 9 and r["f_score_text"] == "9 of 9"


@pytest.mark.parametrize("changes,signal,value", [
    # 1 ROA: net income of exactly zero is not a profit
    (dict(net_income=0), "f_roa", 0),
    # 2 CFO: operating cash flow of exactly zero
    (dict(operating_cash_flow=0), "f_cfo", 0),
    # 3 ROA 66 / 1,100 = 6% exactly last year's 60 / 1,000: no improvement
    (dict(net_income=66), "f_delta_roa", 0),
    # 4 cash flow exactly equal to net income: not above it
    (dict(operating_cash_flow=80), "f_accrual", 0),
    # 5 leverage unchanged: 290 / ((1,000 + 1,100) / 2) = 290 / 1,050, last year's ratio
    (dict(long_term_debt=290, total_assets=1000), "f_delta_lever", 0),
    # 6 current ratio 900 / 420 = 450 / 210: unchanged
    (dict(current_assets=900, current_liabilities=420), "f_delta_liquid", 0),
    # 8 gross margin (2,000 - 1,180) / 2,000 = 41%, last year's (1,000 - 590) / 1,000
    (dict(revenue=2000, cost_of_revenue=1180), "f_delta_margin", 0),
    # 9 turnover 1,100 / 1,100 = 1.0, last year's 1,000 / 1,000
    (dict(revenue=1100), "f_delta_turn", 0),
])
def test_an_exactly_zero_change_scores_zero(changes, signal, value):
    r = score(with_2023(**changes))[2023]
    assert r[signal] == value and r[f"{signal}_reason"] is None
    assert r["f_signals"] == 9 and r["f_score"] == sum(signals(r))


def test_an_unchanged_share_count_is_no_new_shares():
    covers = dict(COVERS)
    assert score(covers=covers)[2023]["f_eq_offer"] == 1           # 100 and 100
    covers[2023] = ("2024-02-15", "2024-02-10", 101)                 # one share more
    assert score(covers=covers)[2023]["f_eq_offer"] == 0


def test_a_split_between_the_two_counts_is_not_new_shares():
    # A 2-for-1 split on 1 June 2023: 200 shares are last year's 100
    covers = dict(COVERS)
    covers[2023] = ("2024-02-15", "2024-02-10", 200)
    r = score(covers=covers, splits=[("2023-06-01", 2.0)])[2023]
    assert (r["split_factor_prior"], r["shares_prior_adjusted"], r["f_eq_offer"]) == (2.0, 200, 1)
    covers[2023] = ("2024-02-15", "2024-02-10", 201)
    assert score(covers=covers, splits=[("2023-06-01", 2.0)])[2023]["f_eq_offer"] == 0
    # with no stored split the same 200 would read as new shares
    covers[2023] = ("2024-02-15", "2024-02-10", 200)
    assert score(covers=covers)[2023]["f_eq_offer"] == 0


def test_a_missing_prior_year_leaves_its_signals_missing_with_the_reason():
    years = {2021: BASE[2021], 2023: BASE[2023]}          # FY2022 not stored
    r = score(years)[2023]
    assert signals(r) == [None] * 9
    assert r["f_score"] is None and r["f_signals"] == 0 and r["f_score_text"] is None
    assert r["f_roa_reason"] == "no FY2022 10-K stored for the beginning assets"
    assert r["f_delta_liquid_reason"] == "no FY2022 10-K stored"
    assert r["f_eq_offer_reason"] == "no cover-page share count from the FY2022 10-K"
    assert r["balance_sheet_accrual_reason"].startswith("no FY2022 10-K stored")
    assert r["balance_sheet_accrual_ratio"] is None and r["cash_flow_accrual_ratio"] is None
    # the Z-score needs only the year's own figures
    assert r["z_score"] is not None


def test_the_second_year_is_scored_out_of_the_six_signals_it_has():
    r = score()[2022]           # FY2021 is stored, FY2020 is not
    assert [s.key for s in qs.SIGNALS if r[s.key] is None] == [
        "f_delta_roa", "f_delta_lever", "f_delta_turn"]
    assert r["f_delta_roa_reason"] == "no FY2020 10-K stored for last year's beginning assets"
    assert r["f_signals"] == 6 and r["f_score_text"] == f"{r['f_score']} of 6"
    assert qs.score_text(r) == f"F-score {r['f_score']} of 6"


def test_a_score_of_six_of_seven_is_printed_as_such():
    # no gross margin (cost of revenue untagged) and no current assets
    years = with_2023(cost_of_revenue=None, current_assets=None, net_income=-5)
    r = score(years)[2023]
    assert r["f_delta_margin"] is None and r["f_delta_liquid"] is None
    assert r["f_delta_margin_reason"].startswith("gross margin not available in FY2023")
    assert r["f_delta_liquid_reason"] == "current assets or liabilities not tagged in FY2023"
    # a loss: ROA and its change are 0; cash flow above the loss is 1
    assert (r["f_roa"], r["f_delta_roa"], r["f_accrual"]) == (0, 0, 1)
    assert (r["f_score"], r["f_signals"], r["f_score_text"]) == (5, 7, "5 of 7")
    row_ = {"f_score": 5, "f_signals": 7, "z_score": None}
    assert scr.metric_text(row_, scr.BY_KEY["f_score"]) == "5 of 7"


def z_only(model_sic: str, **v) -> dict:
    """A year whose Z has one non-zero term: working capital, retained
    earnings and EBIT zero, so the score is the X4 or X5 term exactly."""
    base = dict(total_assets=100, current_assets=50, current_liabilities=50, retained_earnings=0,
                operating_income=0, total_liabilities=100, equity=100, revenue=0)
    base.update(v)
    return score({2023: base}, sic=model_sic, covers={2023: COVERS[2023]},
                 closes=[("2024-02-15", 0.0)])[2023]


@pytest.mark.parametrize("revenue,zone", [(180, "distress"), (181, "grey"), (299, "grey"),
                                          (300, "safe")])
def test_original_z_zones_at_the_cut_offs(revenue, zone):
    # Z = 1.0 x revenue / 100: 1.81 and 2.99 themselves are grey
    r = z_only("3571", revenue=revenue)
    assert r["z_model"] == "original" and r["z_score"] == revenue / 100 and r["z_zone"] == zone


@pytest.mark.parametrize("equity,liabilities,zone", [(110, 105, "grey"), (109, 105, "distress"),
                                                     (260, 105, "grey"), (261, 105, "safe")])
def test_z_double_prime_zones_at_the_cut_offs(equity, liabilities, zone):
    # Z'' = 1.05 x equity / liabilities: 1.05 x 110 / 105 = 1.10, 1.05 x 260 / 105 = 2.60
    r = z_only("7372", equity=equity, total_liabilities=liabilities)
    assert r["z_model"] == "z_double_prime" and r["z_zone"] == zone
    assert r["z_score"] == pytest.approx(1.05 * equity / liabilities, rel=1e-15)


@pytest.mark.parametrize("sic,start", [
    ("6021", "SIC 6021 is finance, insurance or real estate (6000 to 6799)"),
    ("6798", "SIC 6798 is finance, insurance or real estate"),
    ("", "no SIC code on the SEC submissions file"),
])
def test_no_z_for_finance_filers_or_without_a_sic_code(sic, start):
    r = score(sic=sic)[2023]
    assert r["z_model"] is None and r["z_score"] is None and r["z_reason"].startswith(start)
    assert r["f_score_text"] == "9 of 9"          # the F-score does not depend on the SIC code


def test_sic_boundaries_choose_the_variant():
    assert score(sic="1999")[2023]["z_model"] == "z_double_prime"
    assert score(sic="2000")[2023]["z_model"] == "original"
    assert score(sic="3999")[2023]["z_model"] == "original"
    assert score(sic="5999")[2023]["z_model"] == "z_double_prime"
    assert score(sic="6800")[2023]["z_model"] == "z_double_prime"


def test_market_value_uses_the_close_on_the_filing_date_only():
    # the close of the filing date, not the one the day after
    closes = CLOSES + [("2024-02-16", 99.0)]
    r = score(closes=closes)[2023]
    assert (str(r["close_date"]), r["close"], r["market_value_equity"]) == ("2024-02-15", 10.0, 1000)
    # filed on a Saturday: Friday's close
    covers = dict(COVERS)
    covers[2023] = ("2024-02-17", "2024-02-10", 100)
    r = score(covers=covers, closes=CLOSES + [("2024-02-16", 12.0)])[2023]
    assert (str(r["close_date"]), r["market_value_equity"]) == ("2024-02-16", 1200)
    # no close within five days before the filing: no market value, no Z
    r = score(closes=[c for c in CLOSES if c[0] != "2024-02-15"])[2023]
    assert r["market_value_equity"] is None and r["z_score"] is None
    assert r["z_reason"] == ("no stored close within 5 days before the 10-K filing date "
                             "2024-02-15, so no market value of equity (X4)")


def test_the_count_is_put_on_the_close_basis_by_later_splits():
    # a 4-for-1 split after the 10-K: the stored close is on the new basis
    r = score(splits=[("2025-01-10", 4.0)], closes=[(d, c / 4) for d, c in CLOSES])[2023]
    assert r["split_factor"] == 4.0 and r["market_value_equity"] == pytest.approx(1000)


def test_a_10k_filed_too_late_gives_no_count():
    covers = dict(COVERS)
    covers[2023] = ("2024-10-01", "2024-09-20", 100)      # 275 days after the year end
    r = score(covers=covers)[2023]
    assert r["shares"] is None and r["f_eq_offer"] is None
    assert r["f_eq_offer_reason"].startswith("no cover-page share count from a 10-K filed within 270")


def test_sloan_ratios_by_hand_on_the_fixture():
    r = score()[2023]
    # (50 - 10) - (10 - 5) - 35 = 0: balance-sheet accruals of exactly zero
    assert r["balance_sheet_accruals"] == 0 and r["balance_sheet_accrual_ratio"] == 0
    assert r["cash_flow_accrual_ratio"] == pytest.approx((80 - 100) / 1150, rel=1e-15)
    r = score(with_2023(short_term_debt=None))[2023]
    assert r["balance_sheet_accrual_ratio"] is None
    assert r["balance_sheet_accrual_reason"] == "short-term debt not tagged in FY2023"



# ------------------------------------------------------------------ Beneish on the fixture
def with_year(year: int, **changes) -> dict:
    years = {y: dict(v) for y, v in BASE.items()}
    years[year].update(changes)
    return years


def test_beneish_by_hand_on_the_fixture():
    r = score()[2023]
    want = {
        "m_dsri": (130 / 1150) / (110 / 1000),            # 0.11304 / 0.11 = 1.0277
        "m_gmi": 0.41 / (480 / 1150),                      # 0.41 / 0.41739 = 0.9823
        "m_aqi": (1 - 850 / 1200) / (1 - 770 / 1100),      # 0.29167 / 0.3 = 0.9722
        "m_sgi": 1150 / 1000,
        "m_depi": (32 / 352) / (35 / 385),                 # 1/11 over 1/11 = 1
        "m_sgai": (240 / 1150) / (220 / 1000),             # 0.20870 / 0.22 = 0.9486
        "m_tata": (80 - 100) / 1200,                       # -0.0167
        "m_lvgi": (500 / 1200) / (500 / 1100),             # 1,100 / 1,200 = 0.9167
    }
    for k, w in want.items():
        assert r[k] == pytest.approx(w, rel=1e-12), k
    assert r["m_depi"] == pytest.approx(1, rel=1e-15)
    # -4.84 + 0.9455 + 0.5187 + 0.3928 + 1.0258 + 0.1150 - 0.1632 - 0.0780 - 0.2998
    m = -4.84 + sum(i.coefficient * want[i.key] for i in qs.INDICES)
    assert r["m_score"] == pytest.approx(m, rel=1e-12) and round(m, 4) == -2.3832
    assert r["m_flag"] is False and r["m_reason"] is None
    for i in qs.INDICES:
        assert r[qs.term_key(i)] == pytest.approx(i.coefficient * r[i.key], rel=1e-15)
    # SGI 1.15 and LVGI 0.917: the two furthest from 1 (TATA is not ranked)
    assert qs.furthest_from_one(r) == ["m_sgi", "m_lvgi"]


def test_the_cut_off_flags_a_score_above_minus_1_78():
    # Receivables up to 300 raise DSRI to (300 / 1,150) / 0.11 = 2.3715: the
    # score rises by 0.920 x (2.3715 - 1.0277) = 1.2364 to -1.1468, flagged.
    r = score(with_2023(receivables=300))[2023]
    assert r["m_dsri"] == pytest.approx((300 / 1150) / 0.11, rel=1e-12)
    assert round(r["m_score"], 4) == -1.1468 and r["m_flag"] is True
    # The cut-off needs DSRI of 1.0277 + (-1.78 + 2.3832) / 0.920 = 1.6833,
    # receivables of 212.9. 212: DSRI 1.6759, score -1.7868, not flagged
    r = score(with_2023(receivables=212))[2023]
    assert round(r["m_score"], 4) == -1.7868 and r["m_flag"] is False
    assert qs.m_text(r) == "Beneish M-score -1.79, below the -1.78 cut-off"
    # 214: DSRI 1.6917, score -1.7723, flagged
    r = score(with_2023(receivables=214))[2023]
    assert round(r["m_score"], 4) == -1.7723 and r["m_flag"] is True
    assert qs.m_text(r) == "Beneish M-score -1.77, above the -1.78 cut-off, flagged"


@pytest.mark.parametrize("year,changes,index,reason", [
    # DSRI: last year's receivables (the denominator's numerator) zero, this year's missing
    (2022, dict(receivables=0), "m_dsri", "receivables are zero in FY2022 (the denominator)"),
    (2023, dict(receivables=None), "m_dsri", "receivables not tagged in FY2023"),
    (2023, dict(revenue=0), "m_dsri", "revenue is zero in FY2023"),
    # GMI: this year's gross margin zero (revenue all cost), last year's missing
    (2023, dict(cost_of_revenue=1150), "m_gmi", "gross margin is zero in FY2023 (the denominator)"),
    (2022, dict(cost_of_revenue=None), "m_gmi", "gross margin not available in FY2022 (gross "
                                                 "profit or cost of revenue not tagged, or no revenue)"),
    # AQI: last year's assets all current or PP&E, so 1 - 1,100 / 1,100 = 0
    (2022, dict(ppe_net=650), "m_aqi", "assets other than current assets and PP&E are zero in "
                                        "FY2022 (the denominator)"),
    (2023, dict(ppe_net=None), "m_aqi", "net PP&E not tagged in FY2023"),
    (2023, dict(total_assets=0), "m_aqi", "total assets not positive in FY2023"),
    # SGI: last year's revenue zero or missing
    (2022, dict(revenue=0), "m_sgi", "revenue is zero in FY2022 (the denominator)"),
    (2022, dict(revenue=None), "m_sgi", "revenue not tagged in FY2022"),
    # DEPI: this year's depreciation zero (the denominator's rate), last year's base zero
    (2023, dict(depreciation=0), "m_depi", "depreciation is zero in FY2023 (the denominator)"),
    (2022, dict(depreciation=0, ppe_net=0), "m_depi", "depreciation plus net PP&E is zero in FY2022"),
    (2022, dict(depreciation=None), "m_depi", "depreciation not tagged in FY2022"),
    # SGAI: last year's SG&A zero, this year's missing
    (2022, dict(sga=0), "m_sgai", "SG&A is zero in FY2022 (the denominator)"),
    (2023, dict(sga=None), "m_sgai", "SG&A not tagged in FY2023"),
    # TATA: total assets zero, cash flow missing
    (2023, dict(total_assets=0), "m_tata", "total assets not positive in FY2023"),
    (2023, dict(operating_cash_flow=None), "m_tata", "operating cash flow not tagged in FY2023"),
    # LVGI: last year's current liabilities and long-term debt both zero, debt missing
    (2022, dict(current_liabilities=0, long_term_debt=0), "m_lvgi",
     "current liabilities plus long-term debt are zero in FY2022 (the denominator)"),
    (2023, dict(long_term_debt=None), "m_lvgi", "long-term debt not tagged in FY2023"),
    (2022, dict(total_assets=0), "m_lvgi", "total assets not positive in FY2022"),
])
def test_each_index_at_a_zero_or_missing_denominator(year, changes, index, reason):
    r = score(with_year(year, **changes))[2023]
    assert r[index] is None and r[f"{index}_reason"] == reason
    assert r[qs.term_key(qs.INDEX[index])] is None
    # no score, with the first missing index's reason; never a zero in its place
    assert r["m_score"] is None and r["m_flag"] is None
    first = next(i for i in qs.INDICES if r[i.key] is None)
    assert r["m_reason"] == f"{first.short}: {r[first.key + '_reason']}"
    # the indices that do not read the changed figure are still computed
    untouched = {"m_dsri": "m_aqi", "m_gmi": "m_tata", "m_aqi": "m_sgai", "m_sgi": "m_tata",
                 "m_depi": "m_dsri", "m_sgai": "m_aqi", "m_tata": "m_sgai", "m_lvgi": "m_sgai"}
    assert r[untouched[index]] is not None


def test_a_missing_prior_year_leaves_seven_indices_missing_and_tata_computed():
    r = score({2021: BASE[2021], 2023: BASE[2023]})[2023]
    for i in qs.INDICES:
        if i.key == "m_tata":
            assert r[i.key] == pytest.approx((80 - 100) / 1200, rel=1e-15)
        else:
            assert r[i.key] is None and r[f"{i.key}_reason"] == "no FY2022 10-K stored"
    assert r["m_score"] is None and r["m_reason"] == "DSRI: no FY2022 10-K stored"


@pytest.mark.parametrize("sic,start", [
    ("6021", "SIC 6021 is finance, insurance or real estate (6000 to 6799): loans, deposits"),
    ("6798", "SIC 6798 is finance, insurance or real estate"),
    ("", "no SIC code on the SEC submissions file, so a finance filer cannot be ruled out"),
])
def test_no_m_score_for_finance_filers_or_without_a_sic_code(sic, start):
    r = score(sic=sic)[2023]
    assert r["m_score"] is None and r["m_flag"] is None and r["m_reason"].startswith(start)
    for i in qs.INDICES:
        assert r[i.key] is None and r[f"{i.key}_reason"] == r["m_reason"]


def test_sic_boundaries_of_the_finance_exclusion():
    for sic, scored in (("5999", True), ("6000", False), ("6799", False), ("6800", True)):
        assert (score(sic=sic)[2023]["m_score"] is not None) is scored, sic


def test_every_m_score_is_its_terms_and_the_cut_off_holds(wh):
    bad = wh.execute("""
        SELECT count(*) FROM mart.quality_scores WHERE m_score IS NOT NULL AND (
          abs(m_score - (-4.84 + 0.920 * m_dsri + 0.528 * m_gmi + 0.404 * m_aqi + 0.892 * m_sgi
                         + 0.115 * m_depi - 0.172 * m_sgai + 4.679 * m_tata - 0.327 * m_lvgi)) >= 1e-9
          OR m_flag <> (m_score > -1.78))""").fetchone()[0]
    assert bad == 0
    finance = wh.execute("SELECT count(*), count(m_score), count(m_dsri) FROM mart.quality_scores "
                         "WHERE sic BETWEEN 6000 AND 6799").fetchone()
    assert finance[0] > 0 and finance[1:] == (0, 0)
    r = row(wh, "JPM", 2025)
    assert r["m_reason"].startswith("SIC 6021 is finance, insurance or real estate (6000 to 6799)")


@needs_dbt
def test_dbt_catches_an_m_score_off_its_coefficients_and_a_wrong_flag(tmp_path):
    # Coca-Cola's FY2025 M-score moved by 1e-6 (more than the 1e-9 the test
    # allows) and Apple's FY2025 flag inverted: each caught by its own test.
    import re
    from equity_desk.transform import dbt_build
    from equity_desk.warehouse import build
    from conftest import FIXED_TODAY
    db = tmp_path / "wh.duckdb"
    con = build(db, config.EXTRACT_DIR, today=FIXED_TODAY)
    assert con.execute("SELECT m_score IS NOT NULL FROM mart.quality_scores "
                       "WHERE ticker='AAPL' AND fiscal_year=2025").fetchone()[0]
    con.execute("UPDATE mart.quality_scores SET m_score = m_score + 1e-6 "
                "WHERE ticker='KO' AND fiscal_year=2025")
    con.execute("UPDATE mart.quality_scores SET m_flag = NOT m_flag "
                "WHERE ticker='AAPL' AND fiscal_year=2025")
    con.close()
    result = dbt_build(db, as_of=FIXED_TODAY, target_dir=tmp_path, command="test")
    assert result.returncode != 0
    failed = dict((name, int(n)) for n, name in re.findall(r"FAIL (\d+) (\w+)", result.stdout))
    assert failed["m_score_is_the_coefficients_times_the_indices_plus_the_constant"] == 1   # KO
    assert failed["m_flag_is_a_score_above_the_cut_off"] == 1                                # AAPL
    assert len(failed) == 2


# ------------------------------------------------------------------ the screener
def test_screener_has_the_three_quality_columns(wh):
    rows = scr.universe(wh)
    ko = next(r for r in rows if r["ticker"] == "KO")
    assert (ko["f_score"], ko["f_signals"], ko["z_zone"], ko["z_model"]) == (7, 9, "safe", "original")
    d = next(r for r in scr.display_rows([ko]))
    assert (d["f_score"], d["z_score"], d["cash_flow_accrual_ratio"]) == (
        "7 of 9", "5.00 safe, Z", "5.6%")
    jpm = next(r for r in scr.display_rows(rows) if "JPM" in r["ticker"])
    assert jpm["z_score"] == NOT_AVAILABLE
    # no TTM or calendar-year version
    for period in ("ttm", "cal"):
        assert all(r["f_score"] is None and r["z_score"] is None
                   for r in scr.universe(wh, period))


def test_screener_filters_and_sorts_missing_last(wh):
    out = scr.screen(wh, [scr.Filter("z_score", low=1.81, high=2.99)], sort_by="z_score")
    priced = [r for r in out if r["z_score"] is not None]
    assert priced and all(1.81 <= r["z_score"] <= 2.99 for r in priced)
    assert all(r["z_score"] is None for r in out[len(priced):])       # missing last
    strict = scr.screen(wh, [scr.Filter("f_score", low=8)], exclude_missing=True,
                        sort_by="f_score", descending=True)
    assert strict and all(r["f_score"] >= 8 for r in strict)
    both = scr.screen(wh, [], sort_by="cash_flow_accrual_ratio", descending=True)
    vals = [r["cash_flow_accrual_ratio"] for r in both]
    first_missing = vals.index(None)
    assert all(v is None for v in vals[first_missing:])
    assert vals[:first_missing] == sorted(vals[:first_missing], reverse=True)


def test_screener_has_the_m_score_column_and_filter_on_the_fiscal_year_only(wh):
    rows = scr.universe(wh)
    ko = next(r for r in rows if r["ticker"] == "KO")
    assert round(ko["m_score"], 2) == -2.35 and ko["m_flag"] is False
    assert scr.display_rows([ko])[0]["m_score"] == "-2.35 below -1.78"
    low = next(r for r in rows if r["ticker"] == "LOW")
    assert scr.display_rows([low])[0]["m_score"] == "7.25 above -1.78"
    nflx = next(r for r in scr.display_rows(rows) if "NFLX" in r["ticker"])
    assert nflx["m_score"] == NOT_AVAILABLE
    # low -1.78: the flagged companies only (a missing score dropped on request)
    flagged = scr.screen(wh, [scr.Filter("m_score", low=-1.78)], exclude_missing=True,
                         sort_by="m_score", descending=True)
    assert [r["ticker"] for r in flagged] == ["LOW", "MU", "NVDA"]
    assert all(r["m_flag"] for r in flagged)
    # every score the screener shows is the latest fiscal year's mart value
    by_mart = dict(wh.execute(
        "SELECT ticker, m_score FROM mart.quality_scores q WHERE fiscal_year = (SELECT "
        "max(fiscal_year) FROM mart.fundamentals_wide WHERE ticker = q.ticker)").fetchall())
    assert {r["ticker"]: r["m_score"] for r in rows} == by_mart
    for period in ("ttm", "cal"):
        assert all(r["m_score"] is None for r in scr.universe(wh, period))


# ------------------------------------------------------------------ the card
def test_quality_card_lists_each_signal_and_term_with_its_source(wh):
    headline, div = qv.quality_panel(wh, "NFLX")
    assert headline.startswith("FY2025: F-score 7 of 9; Z'' (non-manufacturer) 5.29, safe zone")
    text = vt.text_of(div)
    for s in qs.SIGNALS:
        assert s.label in text
    assert "4,222,162,150 shares on 2025-12-31 (0001065280-26-000034)" in text
    assert "x 10 for the splits between them" in text
    assert "book equity $26,615m / total liabilities $28,982m" in text
    _, jpm = qv.quality_panel(wh, "JPM")
    assert "SIC 6021 is finance, insurance or real estate" in vt.text_of(jpm)
    assert "Beneish M-score: not available (SIC 6021" in " ".join(vt.text_of(jpm).split())
    assert len(vt.tables(jpm)) == 3          # signals, accruals, history: no Z or M table


def _m_rows(div):
    table = vt.tables(div)[2]                # signals, Altman, Beneish
    return [tr for part in vt._children(table) if type(part).__name__ == "Tbody"
            for tr in vt._children(part)]


def test_quality_card_lists_each_beneish_index_and_highlights_the_furthest_from_1(wh):
    headline, div = qv.quality_panel(wh, "KO")
    assert headline.endswith("; Beneish M-score -2.35, below the -1.78 cut-off.")
    trs = _m_rows(div)
    assert len(trs) == 9
    labels = [vt.text_of(vt._children(tr)[0]) for tr in trs[:8]]
    assert labels[0] == "DSRI days sales in receivables index furthest from 1"
    assert labels[7] == "LVGI leverage index furthest from 1"
    marked = [i.short for i, tr in zip(qs.INDICES, trs) if tr.className == "quality-far"]
    assert marked == ["DSRI", "LVGI"]
    cells = [vt.text_of(c) for c in vt._children(trs[0])]
    assert cells[1] == ("(receivables $3,038m / revenue $47,941m) / (FY2024 receivables $3,569m "
                        "/ revenue $47,061m)")
    assert cells[2:] == ["0.836", "0.920", "0.769"]
    assert [vt.text_of(c) for c in vt._children(trs[5])][2:] == ["0.978", "-0.172", "-0.168"]
    assert vt.text_of(vt._children(trs[8])[1]) == "-2.35, below the -1.78 cut-off"
    # Netflix: DSRI not available with its reason, the other seven printed
    _, div = qv.quality_panel(wh, "NFLX")
    trs = _m_rows(div)
    dsri = [vt.text_of(c) for c in vt._children(trs[0])]
    assert dsri[2] == "not available  (receivables not tagged in FY2025)"
    assert dsri[4] == NOT_AVAILABLE
    assert [i.short for i, tr in zip(qs.INDICES, trs) if tr.className == "quality-far"] == [
        "SGI", "DEPI"]
    assert vt.text_of(vt._children(trs[8])[1]).startswith(
        "not available  (DSRI: receivables not tagged in FY2025)")
    # the history table has the M-score of every year
    history = vt.rows_of(vt.tables(div)[-1])
    assert vt.text_of(history[0][-1]) == "M-score"


def test_the_view_trace_catches_a_wrong_beneish_highlight_or_index(wh, monkeypatch):
    ctx = vt.context(wh)
    # quality.py ranking the wrong two: the trace recomputes the ranking itself
    monkeypatch.setattr(qs, "furthest_from_one", lambda r, n=2: ["m_gmi", "m_sgi"])
    led = vt.Ledger()
    vt.check_quality(vt.Card(led, "KO", "quality"), ctx.sources("KO"), *qv.quality_panel(wh, "KO"))
    assert sorted(f["where"] for f in led.failures) == [
        "quality m_dsri highlight", "quality m_gmi highlight", "quality m_lvgi highlight",
        "quality m_sgi highlight"]
    monkeypatch.undo()
    # a printed index that is not the mart's
    headline, div = qv.quality_panel(wh, "KO")
    cell = vt._children(_m_rows(div)[3])[2]
    cell.children = "1.119"                   # SGI is 1.019
    led = vt.Ledger()
    vt.check_quality(vt.Card(led, "KO", "quality"), ctx.sources("KO"), headline, div)
    assert [(f["where"], f["printed"]) for f in led.failures] == [("quality m_sgi", "1.119")]


def test_the_view_trace_reads_every_card_figure_back_and_catches_a_wrong_one(wh):
    ctx = vt.context(wh)
    for ticker in ("KO", "NFLX", "JPM", "ADP"):
        led = vt.Ledger()
        vt.check_quality(vt.Card(led, ticker, "quality"), ctx.sources(ticker),
                         *qv.quality_panel(wh, ticker))
        assert led.checked > 100 and led.failures == [], led.failures[:3]
    # a figure that is not in the mart row fails
    headline, div = qv.quality_panel(wh, "KO")
    led = vt.Ledger()
    vt.check_quality(vt.Card(led, "KO", "quality"), ctx.sources("KO"),
                     headline.replace("7 of 9", "8 of 9"), div)
    assert [f["printed"] for f in led.failures] == ["8"]


# ------------------------------------------------------------------ the docs
def _latest(wh, sql: str):
    return wh.execute(f"""
        WITH l AS (SELECT * FROM mart.quality_scores q WHERE fiscal_year =
                   (SELECT max(fiscal_year) FROM mart.quality_scores WHERE ticker = q.ticker))
        {sql}""").fetchone()


def test_how_it_works_counts_are_the_warehouse_counts(wh):
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "HOW_IT_WORKS.md").read_text()
    sec = " ".join(doc.split("### Earnings quality and distress")[1].split("\n## ")[0].split())
    cov = qs.coverage(wh)
    assert (cov["companies"], cov["f_all_nine"], cov["f_fewer"]) == (100, 45, 55)
    assert "45 of the 100 companies have all nine signals and 55 fewer" in sec
    assert _latest(wh, "SELECT count(*) FILTER (WHERE f_signals = 8), count(*) FILTER (WHERE "
                       "f_signals = 7), count(*) FILTER (WHERE f_signals = 6), count(*) FILTER "
                       "(WHERE f_signals = 5) FROM l") == (34, 14, 6, 1)
    assert "(34 have 8, 14 have 7, 6 have 6 and 1 has 5)" in sec
    assert _latest(wh, "SELECT count(*) - count(f_delta_margin), count(*) - count(f_delta_liquid), "
                       "count(*) - count(f_delta_lever) FROM l") == (46, 18, 14)
    assert "(46 companies), then the current ratio (18) and leverage (14" in sec
    assert (cov["z_original"], cov["z_original_scored"], cov["z_double_prime"],
            cov["z_double_prime_scored"], cov["z_none"]) == (25, 19, 51, 47, 24)
    assert ("25 companies are manufacturers (19 scored), 51 get Z'' (47 scored) and 24 are "
            "finance filers with no Z") in sec
    assert _latest(wh, "SELECT count(*) FROM l WHERE z_model IS NOT NULL AND z_score IS NULL "
                       "AND z_reason LIKE 'operating income (EBIT) not tagged%'") == (10,)
    assert _latest(wh, "SELECT count(*) FILTER (WHERE z_model='original' AND z_zone='safe'), "
                       "count(*) FILTER (WHERE z_model='original' AND z_zone='grey'), "
                       "count(*) FILTER (WHERE z_model='z_double_prime' AND z_zone='safe'), "
                       "count(*) FILTER (WHERE z_model='z_double_prime' AND z_zone='grey'), "
                       "count(*) FILTER (WHERE z_model='z_double_prime' AND z_zone='distress') "
                       "FROM l") == (15, 4, 20, 14, 13)
    assert "15 manufacturers are safe and 4 grey" in sec
    assert "20 are safe, 14 grey and 13 in distress" in sec
    distress = {r[0] for r in wh.execute(
        "SELECT ticker FROM mart.quality_scores q WHERE z_zone = 'distress' AND fiscal_year = "
        "(SELECT max(fiscal_year) FROM mart.quality_scores WHERE ticker = q.ticker)").fetchall()}
    assert {"DUK", "NEE", "SO", "T", "SBUX", "SNOW"} <= distress
    assert round(row(wh, "SBUX", 2026)["z_x2"], 2) == -0.30 and row(wh, "SBUX", 2026)["z_x4"] < 0
    assert round(row(wh, "SNOW", 2026)["z_x2"], 2) == -1.04
    assert round(row(wh, "NVDA", 2026)["z_score"], 2) == 62.25
    assert (cov["bs_accrual"], cov["cf_accrual"]) == (55, 99)
    assert "it exists for 55 of the 100 companies on the latest fiscal year; the cash-flow version for 99" in sec
    top = wh.execute("SELECT ticker FROM mart.quality_scores q WHERE fiscal_year = (SELECT "
                     "max(fiscal_year) FROM mart.quality_scores WHERE ticker = q.ticker) AND "
                     "cash_flow_accrual_ratio IS NOT NULL ORDER BY cash_flow_accrual_ratio DESC "
                     "LIMIT 2").fetchall()
    assert [t for (t,) in top] == ["NVDA", "KO"]
    assert wh.execute("SELECT count(*) FROM mart.quality_scores").fetchone()[0] == 999
    assert "all 999 rows" in sec and "Twenty-seven dbt schema tests" in sec


def test_how_it_works_beneish_counts_are_the_warehouse_counts(wh):
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "HOW_IT_WORKS.md").read_text()
    sec = " ".join(doc.split("**Beneish M-score (1999).**")[1].split("**How it is checked.**")[0]
                   .split())
    cov = qs.coverage(wh)
    assert (cov["m_scored"], cov["m_flagged"], cov["m_excluded"]) == (27, 3, 24)
    assert "27 of the 76 non-finance companies have a score and 3 are flagged" in sec
    flagged = _latest(wh, "SELECT string_agg(ticker || ' ' || round(m_score, 2), ', ' ORDER BY "
                          "m_score DESC) FROM l WHERE m_flag")[0]
    assert flagged == "LOW 7.25, MU 0.48, NVDA -1.15"
    assert "Lowe's (7.25), Micron (0.48) and NVIDIA (-1.15)" in sec
    missing = _latest(wh, "SELECT count(*) - count(m_gmi), count(*) - count(m_depi), "
                          "count(*) - count(m_sgai) FROM l WHERE NOT sic BETWEEN 6000 AND 6799")
    assert missing == (25, 20, 19)
    assert "(25 companies print" in sec and "then depreciation (20," in sec and "SG&A (19)" in sec
    low, low1 = row(wh, "LOW", 2026), row(wh, "LOW", 2025)
    assert (low["receivables"], low["receivables_prior"]) == (1_090 * M, 94 * M)
    assert wh.execute("SELECT acquisitions FROM mart.fundamentals_wide WHERE ticker = 'LOW' "
                      "AND fiscal_year = 2026").fetchone()[0] == 10_088 * M
    soft = [r["total_assets"] - r["current_assets"] - r["ppe_net"] for r in (low1, low)]
    assert soft == [5_095 * M, 14_827 * M]
    assert (round(low["m_dsri"], 2), round(low["m_aqi"], 2)) == (11.24, 2.32)
    assert "from $94m to $1,090m (DSRI 11.24)" in sec and "from $5,095m to $14,827m (AQI 2.32)" in sec
    mu = row(wh, "MU", 2026)
    assert (mu["revenue_prior"], mu["revenue"], round(mu["m_sgi"], 2)) == (37_378 * M, 133_188 * M, 3.56)
    assert round(row(wh, "NVDA", 2026)["m_sgi"], 2) == 1.65
    tjx, cost = row(wh, "TJX", 2020), row(wh, "COST", 2020)
    assert tjx["m_flag"] and cost["m_flag"]
    assert (round(tjx["m_aqi"], 2), round(cost["m_aqi"], 2)) == (9.79, 4.49)
    leases = dict(((t, y), v) for t, y, v in wh.execute(
        "SELECT ticker, fiscal_year, operating_lease_liability FROM mart.fundamentals_wide "
        "WHERE ticker IN ('TJX', 'COST') AND fiscal_year IN (2019, 2020)").fetchall())
    assert leases[("TJX", 2019)] is None and leases[("COST", 2019)] is None
    assert round(leases[("TJX", 2020)] / M) == 9_228 and leases[("COST", 2020)] == 2_789 * M
    assert "$9,228m and $2,789m for fiscal 2020" in sec and "AQI jumped to 9.79 and 4.49" in sec
