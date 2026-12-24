"""Ratios for the five fixture companies, checked against hand calculations.

Every input below was typed from the company's Form 10-K (USD millions) and the
calculation is written out, so a reader can redo it with a calculator. The
test then checks that the warehouse SQL gives the same answer within 0.0001.
"""

import pytest

TOL = 1e-4


def ratio(wh, ticker, year, name):
    row = wh.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=? AND ratio=?",
                     [ticker, year, name]).fetchone()
    assert row is not None, (ticker, year, name)
    return row[0]


# (ticker, FY, gross margin, ROE, free cash flow in USD millions)
HAND_CHECKED_FY2024 = [
    # Apple, year to 28 Sep 2024: gross profit 180,683 / revenue 391,035 = 0.46206
    # ROE: net income 93,736 / ((equity 56,950 + 62,146) / 2 = 59,548) = 1.57412
    # FCF: operating cash flow 118,254 - capex 9,447 = 108,807
    ("AAPL", 2024, 180_683 / 391_035, 93_736 / ((56_950 + 62_146) / 2), 118_254 - 9_447),
    # Microsoft, year to 30 Jun 2024: 171,008 / 245,122 = 0.69764
    # ROE: 88,136 / ((268,477 + 206,223) / 2 = 237,350) = 0.37134;  FCF 118,548 - 44,477 = 74,071
    ("MSFT", 2024, 171_008 / 245_122, 88_136 / ((268_477 + 206_223) / 2), 118_548 - 44_477),
    # Coca-Cola, calendar 2024: 28,737 / 47,061 = 0.61063
    # ROE: 10,631 / ((24,856 + 25,941) / 2 = 25,398.5) = 0.41857;  FCF 6,805 - 2,064 = 4,741
    ("KO", 2024, 28_737 / 47_061, 10_631 / ((24_856 + 25_941) / 2), 6_805 - 2_064),
    # Johnson & Johnson, year to 29 Dec 2024: 61,350 / 88,821 = 0.69072
    # ROE on total equity: 14,066 / ((71,490 + 68,774) / 2 = 70,132) = 0.20057;  FCF 24,266 - 4,424 = 19,842
    ("JNJ", 2024, 61_350 / 88_821, 14_066 / ((71_490 + 68_774) / 2), 24_266 - 4_424),
    # Walmart, fiscal 2024 = year to 31 Jan 2024. Walmart does not tag gross profit, so
    # (revenue 648,125 - cost of sales 490,142) / 648,125 = 157,983 / 648,125 = 0.24375
    # ROE: 15,511 / ((83,861 + 76,693) / 2 = 80,277) = 0.19322;  FCF 35,726 - 20,606 = 15,120
    ("WMT", 2024, (648_125 - 490_142) / 648_125, 15_511 / ((83_861 + 76_693) / 2), 35_726 - 20_606),
]


@pytest.mark.parametrize("ticker,year,gm,roe,fcf", HAND_CHECKED_FY2024)
def test_gross_margin_roe_fcf(wh, ticker, year, gm, roe, fcf):
    assert ratio(wh, ticker, year, "gross_margin") == pytest.approx(gm, abs=TOL)
    assert ratio(wh, ticker, year, "roe") == pytest.approx(roe, abs=TOL)
    assert ratio(wh, ticker, year, "free_cash_flow") == pytest.approx(fcf * 1e6, abs=0.5)


def test_walmart_gross_margin_formula_says_it_is_derived(wh):
    formula = wh.execute("SELECT formula FROM mart.ratios WHERE ticker='WMT' AND fiscal_year=2024 "
                         "AND ratio='gross_margin'").fetchone()[0]
    assert "gross profit not tagged" in formula


# EV/EBIT on the close of 2026-12-21 and the latest fiscal year in the extract.
# Debt = long-term debt + short-term debt, where short-term debt includes
# commercial paper when the company reports it (see concepts.py). The bridge
# (bridge.py) adds preferred stock and noncontrolling interests and takes off
# short-term investments; EV/EBIT leaves the operating leases out.
# Apple FY2026 (10-K filed 2026-11-03): cover shares 14,532,182,000 at 342.01
#   market cap = 4,970,151.7m; debt = 68,208 + (term debt 9,906 + commercial paper 1,997)
#   EV = 4,970,151.7 + 80,111 - cash 36,305 - current marketable securities 20,417
#      = 4,993,540.7m; EBIT 158,063m -> EV/EBIT = 31.592 (31.721 before the bridge)
# Coca-Cola FY2025: 4,301,902,335 shares at 92.78 -> market cap 399,130.5m
#   debt = 42,119 + (1,822 + commercial paper 1,495 + other short-term borrowings 56) = 45,492
#   EV = 399,130.5 + 45,492 + noncontrolling interests 2,106 - 10,270
#      - short-term investments 3,602 = 432,856.5m; EBIT 13,762m -> 31.453 (31.562 before)
@pytest.mark.parametrize("ticker,year,ev_ebit", [("AAPL", 2026, 31.592), ("KO", 2025, 31.453)])
def test_ev_ebit(wh, ticker, year, ev_ebit):
    fy, value = wh.execute("SELECT fiscal_year, ev_ebit FROM mart.valuation_snapshot WHERE ticker=?",
                           [ticker]).fetchone()
    assert fy == year
    assert value == pytest.approx(ev_ebit, abs=1e-3)


def test_jnj_ev_ebit_is_missing_not_zero(wh):
    # J&J's income statement has no operating income line, so OperatingIncomeLoss is not
    # tagged. EV/EBIT must be NULL (shown as "not available"), never 0 or an estimate.
    value = wh.execute("SELECT ev_ebit FROM mart.valuation_snapshot WHERE ticker='JNJ'").fetchone()[0]
    assert value is None
    margin = wh.execute("SELECT value FROM mart.ratios WHERE ticker='JNJ' AND fiscal_year=2024 "
                        "AND ratio='operating_margin'").fetchone()[0]
    assert margin is None


def test_growth_needs_consecutive_years(wh):
    # Apple revenue FY2024 391,035 vs FY2023 383,285 -> +2.022%
    assert ratio(wh, "AAPL", 2024, "revenue_growth") == pytest.approx(391_035 / 383_285 - 1, abs=TOL)
