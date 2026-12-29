"""docs/WORKED_EXAMPLE.md, Coca-Cola fiscal 2025, checked three ways.

1. Every input typed on that page equals the value in the original SEC
   company facts file under the stated accession number.
2. The page's arithmetic, redone here from those typed inputs, gives the
   app's own result (mart.ratios, mart.valuation_snapshot, valuation.dcf).
3. Every result printed on the page is the app's result, rounded as printed.
"""

import csv
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from equity_desk import config, valuation

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "WORKED_EXAMPLE.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")

TEN_K = "0001628280-26-010047"      # 10-K for the year ended 2025-12-31
TEN_K_2025 = "0000021344-25-000011"  # 10-K for 2024, the latest one showing FY2022
TEN_Q = "0001628280-26-067844"       # 10-Q whose cover gives the share count

# (tag, period end, accession, USD millions) exactly as typed in step 1 of the page
INPUTS = {
    ("revenue", 2022): ("Revenues", "2022-12-31", TEN_K_2025, 43_004),
    ("revenue", 2023): ("Revenues", "2023-12-31", TEN_K, 45_754),
    ("revenue", 2024): ("Revenues", "2024-12-31", TEN_K, 47_061),
    ("revenue", 2025): ("Revenues", "2025-12-31", TEN_K, 47_941),
    ("gross_profit", 2025): ("GrossProfit", "2025-12-31", TEN_K, 29_544),
    ("operating_income", 2023): ("OperatingIncomeLoss", "2023-12-31", TEN_K, 11_311),
    ("operating_income", 2024): ("OperatingIncomeLoss", "2024-12-31", TEN_K, 9_992),
    ("operating_income", 2025): ("OperatingIncomeLoss", "2025-12-31", TEN_K, 13_762),
    ("pretax_income", 2023): (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "2023-12-31", TEN_K, 12_952),
    ("pretax_income", 2024): (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "2024-12-31", TEN_K, 13_086),
    ("pretax_income", 2025): (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "2025-12-31", TEN_K, 15_998),
    ("income_tax", 2023): ("IncomeTaxExpenseBenefit", "2023-12-31", TEN_K, 2_249),
    ("income_tax", 2024): ("IncomeTaxExpenseBenefit", "2024-12-31", TEN_K, 2_437),
    ("income_tax", 2025): ("IncomeTaxExpenseBenefit", "2025-12-31", TEN_K, 2_861),
    ("net_income", 2025): ("NetIncomeLoss", "2025-12-31", TEN_K, 13_107),
    ("interest_expense", 2025): ("InterestExpense", "2025-12-31", TEN_K, 1_654),
    ("operating_cash_flow", 2025): ("NetCashProvidedByUsedInOperatingActivities", "2025-12-31",
                                    TEN_K, 7_408),
    ("capex", 2023): ("PaymentsToAcquirePropertyPlantAndEquipment", "2023-12-31", TEN_K, 1_852),
    ("capex", 2024): ("PaymentsToAcquirePropertyPlantAndEquipment", "2024-12-31", TEN_K, 2_064),
    ("capex", 2025): ("PaymentsToAcquirePropertyPlantAndEquipment", "2025-12-31", TEN_K, 2_112),
    ("depreciation", 2023): ("DepreciationDepletionAndAmortization", "2023-12-31", TEN_K, 1_128),
    ("depreciation", 2024): ("DepreciationDepletionAndAmortization", "2024-12-31", TEN_K, 1_075),
    ("depreciation", 2025): ("DepreciationDepletionAndAmortization", "2025-12-31", TEN_K, 1_050),
    ("equity", 2024): ("StockholdersEquity", "2024-12-31", TEN_K, 24_856),
    ("equity", 2025): ("StockholdersEquity", "2025-12-31", TEN_K, 32_169),
    ("cash", 2023): ("CashAndCashEquivalentsAtCarryingValue", "2023-12-31", TEN_K, 9_366),
    ("cash", 2024): ("CashAndCashEquivalentsAtCarryingValue", "2024-12-31", TEN_K, 10_828),
    ("cash", 2025): ("CashAndCashEquivalentsAtCarryingValue", "2025-12-31", TEN_K, 10_270),
    ("long_term_debt", 2024): ("LongTermDebtAndCapitalLeaseObligations", "2024-12-31", TEN_K, 42_375),
    ("long_term_debt", 2025): ("LongTermDebtAndCapitalLeaseObligations", "2025-12-31", TEN_K, 42_119),
    ("current_assets", 2023): ("AssetsCurrent", "2023-12-31", TEN_K_2025, 26_732),
    ("current_assets", 2024): ("AssetsCurrent", "2024-12-31", TEN_K, 25_997),
    ("current_assets", 2025): ("AssetsCurrent", "2025-12-31", TEN_K, 31_044),
    ("current_liabilities", 2023): ("LiabilitiesCurrent", "2023-12-31", TEN_K_2025, 23_571),
    ("current_liabilities", 2024): ("LiabilitiesCurrent", "2024-12-31", TEN_K, 25_249),
    ("current_liabilities", 2025): ("LiabilitiesCurrent", "2025-12-31", TEN_K, 21_281),
    ("current_ltd", 2023): ("LongTermDebtAndCapitalLeaseObligationsCurrent", "2023-12-31", TEN_K_2025, 1_960),
    ("current_ltd", 2024): ("LongTermDebtAndCapitalLeaseObligationsCurrent", "2024-12-31", TEN_K, 648),
    ("current_ltd", 2025): ("LongTermDebtAndCapitalLeaseObligationsCurrent", "2025-12-31", TEN_K, 1_822),
    ("commercial_paper", 2023): ("CommercialPaper", "2023-12-31", TEN_K_2025, 4_209),
    ("commercial_paper", 2024): ("CommercialPaper", "2024-12-31", TEN_K, 1_139),
    ("commercial_paper", 2025): ("CommercialPaper", "2025-12-31", TEN_K, 1_495),
    ("other_borrowings", 2023): ("OtherShortTermBorrowings", "2023-12-31", TEN_K_2025, 348),
    ("other_borrowings", 2024): ("OtherShortTermBorrowings", "2024-12-31", TEN_K, 360),
    ("other_borrowings", 2025): ("OtherShortTermBorrowings", "2025-12-31", TEN_K, 56),
    # Stock-based compensation, the cash flow statement's add-back (step 4)
    ("share_based_compensation", 2023): ("ShareBasedCompensation", "2023-12-31", TEN_K, 254),
    ("share_based_compensation", 2024): ("ShareBasedCompensation", "2024-12-31", TEN_K, 286),
    ("share_based_compensation", 2025): ("ShareBasedCompensation", "2025-12-31", TEN_K, 279),
    # The bridge from enterprise value to equity value (step 7)
    ("noncontrolling_interests", 2025): ("MinorityInterest", "2025-12-31", TEN_K, 2_106),
    ("short_term_investments", 2025): ("OtherShortTermInvestments", "2025-12-31", TEN_K, 3_602),
    ("operating_lease_liability", 2025): ("OperatingLeaseLiability", "2025-12-31", TEN_K, 1_722),
}
MONTH_END = Path(__file__).parent / "fixtures" / "ko_spy_month_end_closes.csv"
EPS_2025 = 3.04
DILUTED_SHARES_2025 = 4_313_000_000
SHARES = 4_301_902_335
CLOSE = 92.78
TREASURY_10Y = 0.0502


def x(concept, year):
    return INPUTS[(concept, year)][3]


@pytest.fixture(scope="module")
def sec():
    return json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_KO.json").read_text())["facts"]


def filed_value(sec, taxonomy, tag, end, accession, unit="USD"):
    rows = [f for f in sec[taxonomy][tag]["units"][unit]
            if f["accn"] == accession and f["end"] == end
            and (f.get("start") is None or f["start"][:4] == end[:4])]
    assert rows, (tag, end, accession)
    assert len({f["val"] for f in rows}) == 1, rows
    return rows[0]["val"]


# ---------------------------------------------------------------- 1. inputs against the SEC file

@pytest.mark.parametrize("key", list(INPUTS), ids=lambda k: f"{k[0]}-{k[1]}")
def test_each_input_is_the_filed_value(sec, key):
    tag, end, accession, millions = INPUTS[key]
    assert filed_value(sec, "us-gaap", tag, end, accession) == millions * 1_000_000


def test_eps_and_cover_share_count_are_the_filed_values(sec):
    assert filed_value(sec, "us-gaap", "EarningsPerShareDiluted", "2025-12-31", TEN_K,
                       unit="USD/shares") == EPS_2025
    assert filed_value(sec, "us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding", "2025-12-31",
                       TEN_K, unit="shares") == DILUTED_SHARES_2025
    shares = [f for f in sec["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
              if f["accn"] == TEN_Q]
    assert [f["val"] for f in shares] == [SHARES]
    assert shares[0]["end"] == "2026-10-26"


def test_close_and_treasury_yield_are_the_stored_ones(wh):
    date, close = wh.execute("SELECT max(date), arg_max(close, date) FROM raw.prices "
                             "WHERE symbol = 'KO'").fetchone()
    assert str(date) == "2026-12-21" and round(close, 2) == CLOSE
    assert valuation.risk_free_rate(wh) == (pytest.approx(TREASURY_10Y), "2026-12-21")


def test_the_app_stores_the_same_inputs_from_the_latest_filing(wh):
    for (concept, year), (_tag, _end, accession, millions) in INPUTS.items():
        if concept in ("current_ltd", "commercial_paper", "other_borrowings"):
            continue
        row = wh.execute("SELECT value, accession FROM staging.fundamentals WHERE ticker = 'KO' "
                         "AND concept = ? AND fiscal_year = ?", [concept, year]).fetchone()
        assert row == (millions * 1e6, accession), (concept, year)
    # FY2023 revenue was filed three times; the latest 10-K is the one used
    filings = wh.execute("SELECT accession FROM raw.xbrl_facts WHERE ticker = 'KO' AND tag = 'Revenues' "
                         "AND period_end = '2023-12-31' ORDER BY filed").fetchall()
    assert [a for (a,) in filings] == ["0000021344-24-000009", TEN_K_2025, TEN_K]


# ---------------------------------------------------------------- 2. the arithmetic against the app

def short_term_debt(year):
    return x("current_ltd", year) + x("commercial_paper", year) + x("other_borrowings", year)


SHORT_TERM_DEBT = short_term_debt(2025)
TOTAL_DEBT = x("long_term_debt", 2025) + SHORT_TERM_DEBT
TOTAL_DEBT_2024 = x("long_term_debt", 2024) + short_term_debt(2024)
TAX_2025 = x("income_tax", 2025) / x("pretax_income", 2025)
NOPAT_2025 = x("operating_income", 2025) * (1 - TAX_2025)
FCF_2025 = x("operating_cash_flow", 2025) - x("capex", 2025)
# Enterprise value - equity value: debt + minority interests - cash - short-term
# investments (no preferred stock; the lease liability is not deducted).
NET_CLAIMS = (TOTAL_DEBT + x("noncontrolling_interests", 2025) - x("cash", 2025)
              - x("short_term_investments", 2025))

HAND_RATIOS = {
    "gross_margin": x("gross_profit", 2025) / x("revenue", 2025),
    "operating_margin": x("operating_income", 2025) / x("revenue", 2025),
    "net_margin": x("net_income", 2025) / x("revenue", 2025),
    "revenue_growth": x("revenue", 2025) / x("revenue", 2024) - 1,
    "revenue_cagr_3y": (x("revenue", 2025) / x("revenue", 2022)) ** (1 / 3) - 1,
    "roe": x("net_income", 2025) / ((x("equity", 2025) + x("equity", 2024)) / 2),
    "roic": NOPAT_2025 / (x("equity", 2025) + TOTAL_DEBT - x("cash", 2025)),
    "free_cash_flow": FCF_2025 * 1e6,
    "fcf_margin": FCF_2025 / x("revenue", 2025),
    "debt_to_equity": TOTAL_DEBT / x("equity", 2025),
    "current_ratio": x("current_assets", 2025) / x("current_liabilities", 2025),
    "interest_cover": x("operating_income", 2025) / x("interest_expense", 2025),
}


def test_short_term_debt_is_the_sum_of_its_three_parts(wh):
    assert SHORT_TERM_DEBT == 3_373 and TOTAL_DEBT == 45_492
    assert short_term_debt(2024) == 2_147 and TOTAL_DEBT_2024 == 44_522
    assert short_term_debt(2023) == 6_517
    for year in (2023, 2024, 2025):
        value = wh.execute("SELECT value FROM staging.fundamentals WHERE ticker = 'KO' AND "
                           "concept = 'short_term_debt' AND fiscal_year = ?", [year]).fetchone()[0]
        assert value == short_term_debt(year) * 1e6


@pytest.mark.parametrize("name", list(HAND_RATIOS))
def test_ratio_by_hand_equals_the_app(wh, name):
    app = wh.execute("SELECT value FROM mart.ratios WHERE ticker = 'KO' AND fiscal_year = 2025 "
                     "AND ratio = ?", [name]).fetchone()[0]
    assert app == pytest.approx(HAND_RATIOS[name], rel=1e-9)


def test_multiples_by_hand_equal_the_snapshot(wh):
    snap = wh.execute("SELECT market_cap, enterprise_value, ev_ebit, pe, fcf_yield "
                      "FROM mart.valuation_snapshot WHERE ticker = 'KO'").fetchone()
    market_cap = CLOSE * SHARES / 1e6
    ev = market_cap + NET_CLAIMS
    hand = (market_cap * 1e6, ev * 1e6, ev / x("operating_income", 2025), CLOSE / EPS_2025,
            FCF_2025 / market_cap)
    # the stored close is a 32-bit float (92.779999), hence the relative tolerance
    for app, mine in zip(snap, hand):
        assert app == pytest.approx(mine, rel=1e-7)


def working_capital(year):
    return ((x("current_assets", year) - x("cash", year))
            - (x("current_liabilities", year) - short_term_debt(year)))


def hand_beta():
    """Step 4: covariance / variance of 60 monthly returns from the 61 month-end closes."""
    with MONTH_END.open() as fh:
        rows = list(csv.DictReader(fh))
    ko = [float(r["ko_close"]) for r in rows]
    spy = [float(r["spy_close"]) for r in rows]
    rk = [b / a - 1 for a, b in zip(ko, ko[1:])]
    rs = [b / a - 1 for a, b in zip(spy, spy[1:])]
    mk, ms = sum(rk) / len(rk), sum(rs) / len(rs)
    return (sum((a - mk) * (b - ms) for a, b in zip(rk, rs)) / (len(rk) - 1)
            / (sum((b - ms) ** 2 for b in rs) / (len(rs) - 1)))


MARKET_CAP = CLOSE * SHARES / 1e6


def hand_defaults():
    years = (2023, 2024, 2025)
    nopat = {y: x("operating_income", y) * (1 - x("income_tax", y) / x("pretax_income", y))
             for y in years}
    return {
        "working_capital_rate": sum(working_capital(y) for y in years)
                                / sum(x("revenue", y) for y in years),
        "beta": hand_beta(),
        "cost_of_debt": x("interest_expense", 2025) / ((TOTAL_DEBT_2024 + TOTAL_DEBT) / 2),
        "debt_weight": TOTAL_DEBT / (TOTAL_DEBT + MARKET_CAP),
        "revenue_growth": HAND_RATIOS["revenue_cagr_3y"],
        "operating_margin": sum(x("operating_income", y) for y in years)
                            / sum(x("revenue", y) for y in years),
        "tax_rate": TAX_2025,
        "reinvestment_rate": sum(x("capex", y) - x("depreciation", y) for y in years)
                             / sum(nopat.values()),
        "equity_risk_premium": 0.05,
        "terminal_growth": 0.025,
        "sbc_rate": sum(x("share_based_compensation", y) for y in years)
                    / sum(x("revenue", y) for y in years),
    }


def test_default_assumptions_by_hand_equal_the_app(wh):
    defaults = valuation.company_inputs(wh, "KO").defaults
    for key, mine in hand_defaults().items():
        # the stored close is a 32-bit float, so the debt weight agrees to 1e-7
        tol = 1e-7 if key == "debt_weight" else 1e-12
        assert defaults[key].value == pytest.approx(mine, rel=tol), key


def test_wacc_inputs_by_hand():
    # Step 4: working capital 312 - 7,933 + 2,866 = -4,755 over revenue 140,756.
    assert [working_capital(y) for y in (2023, 2024, 2025)] == [312, -7_933, 2_866]
    assert round(hand_defaults()["working_capital_rate"], 4) == -0.0338
    # Cost of debt: 1,654 / ((44,522 + 45,492) / 2 = 45,007) = 3.67%.
    assert (TOTAL_DEBT_2024 + TOTAL_DEBT) / 2 == 45_007
    assert round(hand_defaults()["cost_of_debt"], 4) == 0.0367
    # Debt weight: 45,492 / (45,492 + 399,130.5) = 10.23%; beta 0.24.
    assert round(hand_defaults()["debt_weight"], 4) == 0.1023
    assert round(hand_beta(), 2) == 0.24


def hand_wacc():
    """Step 5 of the page."""
    d = hand_defaults()
    ke = TREASURY_10Y + d["beta"] * d["equity_risk_premium"]
    kd = d["cost_of_debt"] * (1 - d["tax_rate"])
    return (1 - d["debt_weight"]) * ke + d["debt_weight"] * kd


def test_wacc_by_hand_equals_the_app(wh):
    a = valuation.company_inputs(wh, "KO").assumptions()
    assert a.wacc == pytest.approx(hand_wacc(), rel=1e-7)
    assert round(a.wacc, 4) == 0.0588


def hand_dcf(rate=None, terminal=0.025, added_back=0.0, ronic=None, old_rule=False):
    """Steps 6 and 7 of the page with no code from the project. Coca-Cola's
    reinvestment rate comes from capex and depreciation, and its operating
    margin is already after the stock pay expense, so with the switch on there
    is no stock pay line; with it off `added_back` (0.58%) of revenue is added
    back, as the cash flow statement does. Year 6 is one more year at the
    forecast growth; its NOPAT less the reinvestment g / RONIC of it is the
    terminal cash flow, with RONIC the WACC at the default sliders (fixed when
    the grid moves the rate). `old_rule` is the rule before issue 173: year-5
    cash grown at g less working capital on the growth."""
    d = hand_defaults()
    ronic = hand_wacc() if ronic is None else ronic
    rate = hand_wacc() if rate is None else rate
    revenue, pv, nopat = x("revenue", 2025), 0.0, 0.0
    for t in range(1, 6):
        prev, revenue = revenue, revenue * (1 + d["revenue_growth"])
        nopat = revenue * d["operating_margin"] * (1 - d["tax_rate"])
        fcf = (nopat * (1 - d["reinvestment_rate"]) - d["working_capital_rate"] * (revenue - prev)
               + added_back * revenue)
        pv += fcf / (1 + rate) ** t
    if old_rule:
        fcf6 = ((nopat * (1 - d["reinvestment_rate"]) + added_back * revenue) * (1 + terminal)
                - d["working_capital_rate"] * revenue * terminal)
    else:
        revenue6 = revenue * (1 + d["revenue_growth"])
        nopat6 = revenue6 * d["operating_margin"] * (1 - d["tax_rate"])
        fcf6 = nopat6 * (1 - terminal / ronic) + added_back * revenue6
    tv = fcf6 / (rate - terminal)
    equity = pv + tv / (1 + rate) ** 5 - NET_CLAIMS
    return equity * 1e6 / SHARES


def test_dcf_by_hand_equals_the_app(wh):
    inputs = valuation.company_inputs(wh, "KO")
    result = valuation.dcf(inputs.base, inputs.assumptions())
    # The page's close is $92.78; the stored one is the 32-bit float 92.779999, which
    # moves the debt weight in the 8th digit, hence 1e-6 rather than 1e-9.
    assert result.per_share == pytest.approx(hand_dcf(), rel=1e-6)
    assert round(result.per_share, 2) == 38.08
    # Step 7's year 6: one more year at the forecast growth, reinvesting g / RONIC.
    assert result.ronic == pytest.approx(hand_wacc(), rel=1e-7)
    assert [round(v / 1e6) for v in (result.terminal_nopat, result.terminal_reinvestment,
                                     result.terminal_fcf, result.terminal_value)] == \
        [12_188, 5_179, 7_009, 207_160]
    # At RONIC = WACC the terminal value is NOPAT_6 / WACC whatever the growth.
    assert result.terminal_value == pytest.approx(result.terminal_nopat / result.discount_rate,
                                                  rel=1e-12)
    # The rule before issue 173, the page's $58.35 and 323,193.
    before = valuation.dcf(inputs.base, replace(inputs.assumptions(), ronic_rule=False))
    assert before.per_share == pytest.approx(hand_dcf(old_rule=True), rel=1e-6)
    assert round(before.per_share, 2) == 58.35 and round(before.terminal_value / 1e6) == 323_193
    assert NET_CLAIMS == 33_726
    # Stock pay counted once: inside the margin, no separate line.
    assert inputs.sbc_in_margin and all(y.sbc == 0 for y in result.years)
    # Step 4: 819 / 140,756 = 0.58%; with the switch off it is added back, the page's $40.18.
    assert sum(x("share_based_compensation", y) for y in (2023, 2024, 2025)) == 819
    off = valuation.dcf(inputs.base, inputs.assumptions({valuation.COUNT_SBC: False}))
    assert off.per_share == pytest.approx(hand_dcf(added_back=819 / 140_756), rel=1e-6)
    assert round(off.per_share, 2) == 40.18
    assert round(off.per_share - result.per_share, 2) == 2.09
    # Before issue 113 the switch on subtracted the 0.58% again: the page's $35.99.
    old = valuation.dcf(inputs.base, replace(inputs.assumptions(), sbc_in_margin=False))
    assert old.per_share == pytest.approx(hand_dcf(added_back=-819 / 140_756), rel=1e-6)
    assert round(old.per_share, 2) == 35.99
    # The dilution note: 163,828m / 4,313m diluted shares = $37.98, 0.3% more shares.
    dil = inputs.dilution(result.equity_value)
    assert dil.diluted_shares == DILUTED_SHARES_2025 and dil.diluted_accession == TEN_K
    assert round(result.equity_value / 1e6) == 163_828
    assert round(163_828 / 4_313, 2) == round(dil.per_diluted_share, 2) == 37.98
    assert round(dil.gap, 3) == 0.003


def test_the_10k_puts_stock_pay_inside_operating_income():
    # Step 4 quotes Item 8 of the FY2025 10-K: the expense is in SG&A, so
    # operating income and the margin are already after it.
    import gzip
    path = config.EXTRACT_DIR / "filings" / f"KO_10-K_{TEN_K}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        passages = [json.loads(line) for line in fh][1:]
    quote = ("Stock-based compensation expense in 2025 and 2024 was recorded in the line item "
             "selling, general and administrative expenses in our consolidated statements of income")
    holding = [p for p in passages if quote in " ".join(p["text"].split())]
    assert holding and holding[0]["section"] == "8" and holding[0]["accession"] == TEN_K
    assert " ".join(quote.split()) in " ".join(DOC.split())


def test_sensitivity_grid_by_hand_equals_the_app(wh):
    inputs = valuation.company_inputs(wh, "KO")
    grid = valuation.sensitivity(inputs.base, inputs.assumptions())
    for i, rate in enumerate(grid.rates):
        for j, growth in enumerate(grid.growths):
            assert grid.values[i][j] == pytest.approx(hand_dcf(rate, growth), rel=1e-9)
    assert grid.centre == pytest.approx(hand_dcf(), rel=1e-6)
    assert grid.centre == valuation.dcf(inputs.base, inputs.assumptions()).per_share


# ---------------------------------------------------------------- 3. printed figures against the code

def printed_figures(wh) -> list[str]:
    """Each result as the page prints it, formatted from the app's own values."""
    ratio = dict(wh.execute("SELECT ratio, value FROM mart.ratios WHERE ticker = 'KO' "
                            "AND fiscal_year = 2025").fetchall())
    snap = dict(zip(["market_cap", "ev", "ev_ebit", "pe", "fcf_yield"], wh.execute(
        "SELECT market_cap, enterprise_value, ev_ebit, pe, fcf_yield FROM mart.valuation_snapshot "
        "WHERE ticker = 'KO'").fetchone()))
    inputs = valuation.company_inputs(wh, "KO")
    d = {k: v.value for k, v in inputs.defaults.items()}
    a = inputs.assumptions()
    r = valuation.dcf(inputs.base, a)
    grid = valuation.sensitivity(inputs.base, a)
    m = lambda v: f"{v / 1e6:,.0f}"           # noqa: E731
    out = [
        f"| {ratio['gross_margin']:.1%} |", f"| {ratio['operating_margin']:.1%} |",
        f"| {ratio['net_margin']:.1%} |", f"| {ratio['revenue_growth']:.1%} |",
        f"| {ratio['revenue_cagr_3y']:.2%} |", f"| {ratio['roe']:.1%} |", f"| {ratio['roic']:.1%} |",
        f"| {m(ratio['free_cash_flow'])} |", f"| {ratio['fcf_margin']:.1%} |",
        f"| {ratio['debt_to_equity']:.2f} |", f"| {ratio['current_ratio']:.2f} |",
        f"| {ratio['interest_cover']:.1f} |",
        f"= {NOPAT_2025:,.0f}", f"= {TAX_2025:.2%}",
        f"= ${snap['market_cap'] / 1e6:,.1f}m", f"= ${snap['ev'] / 1e6:,.1f}m",
        f"= {snap['ev_ebit']:.1f}x", f"= {snap['pe']:.1f}x", f"= {snap['fcf_yield']:.2%}",
        f"| {d['revenue_growth']:.2%} |", f"| {d['operating_margin']:.2%} |",
        f"| {d['tax_rate']:.2%} |", f"| {d['reinvestment_rate']:.2%} |",
        f"| {d['working_capital_rate']:.2%} |", f"| {d['beta']:.2f} |",
        f"| {d['cost_of_debt']:.2%} |", f"| {d['debt_weight']:.2%} |",
        f"| {d['sbc_rate']:.2%} |", f"= {d['sbc_rate']:.4%}",
        f"premium 5% = {a.cost_of_equity:.2%}", f"= {a.after_tax_cost_of_debt:.2%}",
        f"equity {1 - a.debt_weight:.2%}, debt {a.debt_weight:.2%}",
        f"10.23% x 3.02% = {a.wacc:.2%}", f"1 / {1 + a.wacc:.4f} ^ year",
        f"= {m(r.terminal_nopat)}", f"x 2.5% / {r.ronic:.2%} = {m(r.terminal_reinvestment)}",
        f"= {m(r.terminal_nopat)} - {m(r.terminal_reinvestment)} = {m(r.terminal_fcf)}",
        f"Present value of years 1 to 5: {m(r.pv_fcf)}.",
        f"= {m(r.terminal_value)}", f"= {m(r.pv_terminal)}", f"({r.terminal_share:.1%} of the total)",
        f"= {m(r.enterprise_value)}", f"= {m(r.equity_value)}", f"= ${r.per_share:.2f}",
        f"{1 - r.per_share / inputs.price:.0%} below the",
    ]
    rows = {"Revenue": "revenue", "NOPAT": "nopat", "Capex beyond depreciation": "capital",
            "Working capital": "working_capital",
            "Free cash flow": "fcf", "Present value": "pv"}
    for label, attr in rows.items():
        out.append(f"| {label} | " + " | ".join(m(getattr(y, attr)) for y in r.years) + " |")
    out.append("| Discount factor | " + " | ".join(f"{y.discount_factor:.4f}" for y in r.years) + " |")
    for rate, values in zip(grid.rates, grid.values):
        cells = [f"{v:.2f}" for v in values]
        cells[2] = f"**{cells[2]}**" if abs(rate - a.wacc) < 1e-12 else cells[2]
        out.append(f"| {rate:.2%} | " + " | ".join(cells) + " |")
    return out


def test_every_printed_figure_is_the_apps(wh):
    missing = [s for s in printed_figures(wh) if s not in DOC]
    assert not missing, missing


def test_doc_names_the_filings_it_uses():
    for accession in (TEN_K, TEN_K_2025, TEN_Q):
        assert f"`{accession}`" in DOC
    assert "ko-20251231.htm" in DOC


def test_readme_links_the_worked_example():
    assert re.search(r"\]\(docs/WORKED_EXAMPLE\.md\)", README)


# ---------------------------------------------------------------- 9. the football field's EV/EBIT

# Step 9 of the page: (10-K, 10-Q with the cover share count, close, shares,
# long-term debt, short-term debt parts, cash, operating income), USD millions.
# Verizon also tags noncontrolling interests (MinorityInterest) of 1,281; Union
# Pacific tags no preferred stock, minority interest or short-term investments.
PEER_NCI = {"UNP": 0, "VZ": 1_281}
PEERS = {
    "UNP": ("0000100885-26-000037", "0000100885-26-000321", 282.65, 594_250_416, 30_294,
            {"LongTermDebtAndCapitalLeaseObligationsCurrent": 1_520, "CommercialPaper": 0},
            1_266, 9_846),
    "VZ": ("0000732712-26-000007", "0000732712-26-000052", 50.18, 4_144_598_336, 139_532,
           {"DebtCurrent": 18_618}, 19_048, 29_259),
}


@pytest.mark.parametrize("ticker", list(PEERS))
def test_peer_inputs_are_the_filed_values(wh, ticker):
    ten_k, ten_q, close, shares, ltd, std, cash, ebit = PEERS[ticker]
    facts = json.loads((config.EXTRACT_DIR / "sec" / f"companyfacts_{ticker}.json").read_text())["facts"]
    end = "2025-12-31"
    assert filed_value(facts, "us-gaap", "OperatingIncomeLoss", end, ten_k) == ebit * 1_000_000
    assert filed_value(facts, "us-gaap", "LongTermDebtAndCapitalLeaseObligations", end, ten_k) == ltd * 1_000_000
    assert filed_value(facts, "us-gaap", "CashAndCashEquivalentsAtCarryingValue", end, ten_k) == cash * 1_000_000
    for tag, millions in std.items():
        assert filed_value(facts, "us-gaap", tag, end, ten_k) == millions * 1_000_000
    if PEER_NCI[ticker]:
        assert filed_value(facts, "us-gaap", "MinorityInterest", end, ten_k) == PEER_NCI[ticker] * 1_000_000
    else:
        assert wh.execute("SELECT count(*) FROM staging.fundamentals WHERE ticker = ? AND fiscal_year = 2025 "
                          "AND concept IN ('noncontrolling_interests', 'redeemable_noncontrolling_interests', "
                          "'preferred_stock', 'short_term_investments')", [ticker]).fetchone()[0] == 0
    cover = [f["val"] for f in facts["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
             if f["accn"] == ten_q]
    assert cover == [shares]
    got = wh.execute("SELECT arg_max(close, date), max(date) FROM raw.prices WHERE symbol = ? "
                     "AND date <= DATE '2026-12-21'", [ticker]).fetchone()
    assert round(got[0], 2) == close and str(got[1]) == "2026-12-21"


def hand_ev_ebit():
    out = {}
    for t, (_, _, close, shares, ltd, std, cash, ebit) in PEERS.items():
        ev = close * shares / 1e6 + ltd + sum(std.values()) + PEER_NCI[t] - cash
        out[t] = ev / ebit
    low, high = sorted(out.values())
    rows = []
    for m in (low, (low + high) / 2, high):
        ev = m * x("operating_income", 2025)
        equity = ev - NET_CLAIMS
        rows.append((m, ev, equity, equity * 1e6 / SHARES))
    return out, rows


def test_ev_ebit_range_by_hand_equals_the_app(wh):
    from equity_desk import multiples as mu
    peers, rows = hand_ev_ebit()
    assert [round(peers[t], 3) for t in ("UNP", "VZ")] == [20.162, 11.906]
    bar = next(b for b in mu.value(wh, "KO", ["MRK", "JNJ", "UNP", "IBM", "VZ"]).bars
               if b.method.key == "ev_ebit")
    for point, (m, ev, equity, per_share) in zip((bar.low, bar.median, bar.high), rows):
        # the stored closes are 32-bit floats (282.649994), hence the tolerance
        assert point.multiple == pytest.approx(m, rel=1e-7)
        assert point.enterprise_value / 1e6 == pytest.approx(ev, rel=1e-7)
        assert point.per_share == pytest.approx(per_share, rel=1e-7)
    printed = [f"| {m:.3f}x | {ev:,.1f} | {eq:,.1f} | ${ps:.2f} |" for m, ev, eq, ps in rows]
    assert all(p in DOC for p in printed), printed


# ---------------------------------------------------------------- 10. scenarios from the filed years

# Step 10 of the page: (10-K accession, revenue, operating income), USD millions,
# for each stored fiscal year, `Revenues` and `OperatingIncomeLoss` ending 31 December.
HISTORY = {
    2016: ("0000021344-19-000014", 41_863, 8_657),
    2017: ("0000021344-20-000006", 36_212, 7_755),
    2018: ("0000021344-21-000008", 34_300, 9_152),
    2019: ("0000021344-22-000009", 37_266, 10_086),
    2020: ("0000021344-23-000011", 33_014, 8_997),
    2021: ("0000021344-24-000009", 38_655, 10_308),
    2022: (TEN_K_2025, 43_004, 10_909),
    2023: (TEN_K, 45_754, 11_311),
    2024: (TEN_K, 47_061, 9_992),
    2025: (TEN_K, 47_941, 13_762),
}


@pytest.mark.parametrize("year", list(HISTORY))
def test_history_inputs_are_the_filed_values(sec, wh, year):
    accession, revenue, oi = HISTORY[year]
    end = f"{year}-12-31"
    assert filed_value(sec, "us-gaap", "Revenues", end, accession) == revenue * 1_000_000
    assert filed_value(sec, "us-gaap", "OperatingIncomeLoss", end, accession) == oi * 1_000_000
    for concept, millions in (("revenue", revenue), ("operating_income", oi)):
        row = wh.execute("SELECT value, accession FROM staging.fundamentals WHERE ticker = 'KO' "
                         "AND concept = ? AND fiscal_year = ?", [concept, year]).fetchone()
        assert row == (millions * 1e6, accession), (concept, year)


def hand_percentile(values, p):
    """PERCENTILE.INC by hand: position (n - 1) x p in the sorted list."""
    xs = sorted(values)
    pos = (len(xs) - 1) * p
    i = int(pos)
    return xs[i] if i == len(xs) - 1 else xs[i] + (pos - i) * (xs[i + 1] - xs[i])


HAND_GROWTH = [HISTORY[y][1] / HISTORY[y - 1][1] - 1 for y in range(2017, 2026)]
HAND_MARGIN = [HISTORY[y][2] / HISTORY[y][1] for y in HISTORY]


def test_scenario_rule_by_hand_equals_the_app(wh):
    assert len(HAND_GROWTH) == 9 and len(HAND_MARGIN) == 10
    # Growth: positions 2, 4, 6 of nine sorted values are 2018, 2024 and 2019.
    assert [round(hand_percentile(HAND_GROWTH, p), 4) for p in (0.25, 0.5, 0.75)] == \
        [-0.0528, 0.0286, 0.0865]
    assert hand_percentile(HAND_GROWTH, 0.25) == 34_300 / 36_212 - 1
    assert hand_percentile(HAND_GROWTH, 0.5) == 47_061 / 45_754 - 1
    assert hand_percentile(HAND_GROWTH, 0.75) == 37_266 / 34_300 - 1
    # Margin, position 2.25: 21.42% + 0.25 x (24.72% - 21.42%) = 22.24%.
    assert hand_percentile(HAND_MARGIN, 0.25) == pytest.approx(
        7_755 / 36_212 + 0.25 * (11_311 / 45_754 - 7_755 / 36_212), rel=1e-15)
    inputs = valuation.company_inputs(wh, "KO")
    a = inputs.assumptions()
    s = valuation.scenarios(inputs.history, inputs.base, a, inputs.price)
    assert s.available
    for r in s.rows:
        g, m = hand_percentile(HAND_GROWTH, r.percentile), hand_percentile(HAND_MARGIN, r.percentile)
        assert (r.revenue_growth, r.operating_margin) == pytest.approx((g, m), rel=1e-12)
        # Steps 6 and 7 of the page with this growth and margin, everything else as step 4.
        d = hand_defaults()
        rate = hand_wacc()
        revenue, pv, nopat = x("revenue", 2025), 0.0, 0.0
        for t in range(1, 6):
            prev, revenue = revenue, revenue * (1 + g)
            nopat = revenue * m * (1 - d["tax_rate"])
            fcf = nopat * (1 - d["reinvestment_rate"]) - d["working_capital_rate"] * (revenue - prev)
            pv += fcf / (1 + rate) ** t
        # Year 6 at the scenario's growth and margin, reinvesting 2.5% / RONIC of NOPAT.
        fcf6 = revenue * (1 + g) * m * (1 - d["tax_rate"]) * (1 - 0.025 / hand_wacc())
        per_share = (pv + fcf6 / (rate - 0.025) / (1 + rate) ** 5 - NET_CLAIMS) \
            * 1e6 / SHARES
        assert r.per_share == pytest.approx(per_share, rel=1e-6), r.name
    assert [round(r.per_share, 2) for r in s.rows] == [17.52, 38.08, 56.22]


def test_tornado_rows_by_hand(wh):
    inputs = valuation.company_inputs(wh, "KO")
    a = inputs.assumptions()
    t = valuation.tornado(inputs.base, a)
    bars = {b.key: b for b in t.bars}
    # Terminal growth 2% and 3% are cells of the grid's middle row (step 8).
    grid = valuation.sensitivity(inputs.base, a)
    assert bars["terminal_growth"].low_value == pytest.approx(grid.values[2][1], rel=1e-12)
    assert bars["terminal_growth"].high_value == pytest.approx(grid.values[2][3], rel=1e-12)
    # Beta 0.44: the page's WACC 6.78%, and steps 6 and 7 at that rate, RONIC held
    # at the default 5.88%, give $29.07.
    d = hand_defaults()
    beta = d["beta"] + 0.2
    ke = TREASURY_10Y + beta * 0.05
    rate = (1 - d["debt_weight"]) * ke + d["debt_weight"] * d["cost_of_debt"] * (1 - d["tax_rate"])
    assert round(rate, 4) == 0.0678
    assert bars["beta"].high_value == pytest.approx(hand_dcf(rate), rel=1e-6)
    assert round(bars["beta"].high_value, 2) == 29.07
    # RONIC 2 points either side of the WACC: $24.31 and $44.87.
    assert bars["ronic"].low_value == pytest.approx(hand_dcf(ronic=hand_wacc() - 0.02), rel=1e-6)
    assert bars["ronic"].high_value == pytest.approx(hand_dcf(ronic=hand_wacc() + 0.02), rel=1e-6)
    assert (round(bars["ronic"].low_value, 2), round(bars["ronic"].high_value, 2)) == (24.31, 44.87)
    # RONIC at the WACC: terminal growth moves nothing, and the fade is off.
    assert bars["terminal_growth"].swing == pytest.approx(0, abs=1e-9)
    assert bars["terminal_margin"].swing == 0 and "fade switch is off" in bars["terminal_margin"].reason
    # Stock pay is counted once inside the margin, so its share moves nothing:
    # both ends are the base value and the row says why.
    assert bars["sbc_rate"].swing == 0
    assert bars["sbc_rate"].low_value == bars["sbc_rate"].high_value == t.base_value
    assert "counted once inside the operating margin" in bars["sbc_rate"].reason
    assert t.bars[0].key == "beta" and t.base_value == valuation.dcf(inputs.base, a).per_share


def printed_scenarios(wh) -> list[str]:
    inputs = valuation.company_inputs(wh, "KO")
    a = inputs.assumptions()
    s = valuation.scenarios(inputs.history, inputs.base, a, inputs.price)
    out = [f"| {r.name} ({r.percentile * 100:.0f}th) | {r.revenue_growth:.2%} | "
           f"{r.operating_margin:.2%} | ${r.per_share:.2f} | {r.gap:.1%} |" for r in s.rows]
    out.append(", ".join(f"{r.operating_margin:.4%}" for r in s.rows[:2]))
    for y, g in inputs.history.growth:
        out.append(f"| {g:.2%} |")
    for y, m in inputs.history.margin:
        out.append(f"| {y} | `{HISTORY[y][0]}` | {HISTORY[y][1]:,} | {HISTORY[y][2]:,} |")
        out.append(f"{m:.2%} |")
    t = valuation.tornado(inputs.base, a)
    for b in t.bars:
        fmt_in = (lambda v: f"{v:.2f}") if b.key == "beta" else (lambda v: f"{v:.2%}")
        out.append(f"| {fmt_in(b.low_input)} | {fmt_in(b.high_input)} | ${b.low_value:.2f} | "
                   f"${b.high_value:.2f} | ${b.swing:.2f} |")
    return out


def test_every_printed_scenario_and_tornado_figure_is_the_apps(wh):
    missing = [s for s in printed_scenarios(wh) if s not in DOC]
    assert not missing, missing


# ---------------------------------------------------------------- 14. the terminal value against an exit multiple

VZ_DA = 18_349     # DepreciationAndAmortization, Verizon's FY2025 10-K 0000732712-26-000007


def test_terminal_cross_check_by_hand_equals_the_app(wh):
    from equity_desk import multiples as mu
    facts = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_VZ.json").read_text())["facts"]
    assert filed_value(facts, "us-gaap", "DepreciationAndAmortization", "2025-12-31",
                       PEERS["VZ"][0]) == VZ_DA * 1_000_000
    for year, da in ((2023, 1_128), (2024, 1_075), (2025, 1_050)):
        assert x("depreciation", year) == da
    # The page's arithmetic from its typed and rounded figures.
    da_share = 3_253 / 140_756
    ebit5 = 57_461 * 0.24912
    ebitda5 = 14_315 + da_share * 57_461
    assert (round(da_share * 100, 3), round(ebit5), round(ebitda5)) == (2.311, 14_315, 15_643)
    assert round(207_160 / 15_643, 1) == 13.2 and round(207_160 / 14_315, 1) == 14.5
    assert round(323_193 / 15_643, 1) == 20.7            # the old rule's terminal value
    _, _, close, shares, ltd, std, cash, ebit = PEERS["VZ"]
    vz_ev = close * shares / 1e6 + ltd + sum(std.values()) + PEER_NCI["VZ"] - cash
    multiple = vz_ev / (ebit + VZ_DA)
    assert round(multiple, 3) == 7.317
    tv = 7.317 * 15_643
    assert round(tv) == 114_460
    c, w = 11_755 * (1 - 0.0964), -0.0338 * 57_461
    assert (round(c), round(w)) == (10_622, -1_942)      # 10,621 and -1,941 unrounded (page)
    g = (114_460 * 0.0588 - 10_621) / (114_460 + 10_621 + 1_941)
    assert round(g * 100, 2) == -3.06                    # the old rule's implied growth
    # The new rule, P = 12,188 and Q = -207,160: the closed form lands on the WACC.
    g = (114_460 * 0.058835 - 12_188) / (114_460 - 207_160)
    assert round(g * 100, 2) == 5.88
    assert round(114_460 * 0.7513783) == 86_003        # the factor of step 6 to 7 places
    per_share = (41_898 + 86_003 - NET_CLAIMS) * 1e6 / SHARES
    assert round(per_share, 2) == 21.89
    # The app's own figures, as printed.
    inputs = valuation.company_inputs(wh, "KO")
    em = mu.exit_multiple(mu.value(wh, "KO", ["MRK", "JNJ", "UNP", "IBM", "VZ"]).peers)
    assert [p.ticker for p in em.used] == ["VZ"]
    assert em.value == pytest.approx(multiple, rel=1e-7)        # 32-bit closes
    ck = valuation.terminal_check(inputs.base, inputs.assumptions(), inputs.da_share, em.value)
    e = ck.exit
    printed = {
        "D&A share": (f"{inputs.da_share.value:.3%}", "2.311%"),
        "EBIT_5": (f"{ck.ebit5 / 1e6:,.0f}", "14,315"),
        "EBITDA_5": (f"{ck.ebitda5 / 1e6:,.0f}", "15,643"),
        "EV/EBITDA": (f"{ck.implied_ev_ebitda:.1f}x", "13.2x"),
        "EV/EBIT": (f"{ck.implied_ev_ebit:.1f}x", "14.5x"),
        "exit TV": (f"{e.terminal_value / 1e6:,.0f}", "114,460"),
        "C": (f"{ck.gordon.terminal_cash / 1e6:,.0f}", "10,621"),
        "W": (f"{ck.gordon.terminal_wc / 1e6:,.0f}", "-1,941"),
        "P": (f"{ck.gordon.terminal_base / 1e6:,.0f}", "12,188"),
        "Q": (f"{ck.gordon.terminal_slope / 1e6:,.0f}", "-207,160"),
        "PV": (f"{e.pv_terminal / 1e6:,.0f}", "86,003"),
        "share": (f"{e.terminal_share:.1%}", "67.2%"),
        "EV": (f"{e.enterprise_value / 1e6:,.0f}", "127,901"),
        "equity": (f"{e.equity_value / 1e6:,.0f}", "94,175"),
        "per share": (f"${e.per_share:.2f}", "$21.89"),
        "gap": (f"{-ck.gap:.1%}", "44.7%"),
        "grid": (f"${min(sum(ck.grid.values, [])):.2f} to ${max(sum(ck.grid.values, [])):.2f}",
                 "$16.89 to $27.33"),
    }
    for name, (got, page) in printed.items():
        assert got == page, name
        assert page in DOC, name
    assert ck.differs
    # With RONIC at the WACC no growth reaches the exit value, and the card says so.
    assert e.growth is None and "no terminal growth gives" in ck.sentence()
    # Under the old rule the growth is -3.06%, and fed back it gives the same terminal value.
    old_a = replace(inputs.assumptions(), ronic_rule=False)
    old = valuation.terminal_check(inputs.base, old_a, inputs.da_share, em.value)
    assert f"{old.exit.growth:.2%}" == "-3.06%" and "-3.06%" in DOC
    back = valuation.dcf(inputs.base, old_a, terminal_growth=old.exit.growth)
    assert back.terminal_value == pytest.approx(old.exit.terminal_value, rel=1e-12)


# ---------------------------------------------------------------- 15. the DuPont parts of ROE

ASSETS = {2024: 100_549, 2025: 104_816}     # Assets, the 2026 10-K's balance sheet


def test_dupont_inputs_are_the_filed_values(sec):
    for year, v in ASSETS.items():
        assert filed_value(sec, "us-gaap", "Assets", f"{year}-12-31", TEN_K) == v * 1_000_000


def test_dupont_by_hand_equals_the_app(wh):
    from equity_desk import dupont as dp
    avg_a = (ASSETS[2025] + ASSETS[2024]) / 2
    avg_e = (x("equity", 2025) + x("equity", 2024)) / 2
    assert (avg_a, avg_e) == (102_682.5, 28_512.5)
    hand = {"net_margin": x("net_income", 2025) / x("revenue", 2025),
            "asset_turnover": x("revenue", 2025) / avg_a,
            "equity_multiplier": avg_a / avg_e,
            "tax_burden": x("net_income", 2025) / x("pretax_income", 2025),
            "interest_burden": x("pretax_income", 2025) / x("operating_income", 2025),
            "operating_margin": x("operating_income", 2025) / x("revenue", 2025)}
    rows = {r["period"]: r for r in dp.rows(wh, "KO")}
    r = rows["FY2025"]
    for k, v in hand.items():
        assert r[k] == pytest.approx(v, rel=1e-12), k
    assert r["roe_three_step"] == pytest.approx(x("net_income", 2025) / avg_e, rel=1e-12)
    assert x("pretax_income", 2025) - x("operating_income", 2025) == 2_236
    # every figure printed in step 15, from the app's values
    printed = {
        "27.3%": dp.fmt(r["net_margin"], "pct"), "0.47x": dp.fmt(r["asset_turnover"], "x"),
        "3.60x": dp.fmt(r["equity_multiplier"], "x"), "0.819": dp.fmt(r["tax_burden"], "ratio"),
        "1.162": dp.fmt(r["interest_burden"], "ratio"), "28.7%": dp.fmt(r["operating_margin"], "pct"),
        "46.0%": dp.fmt(r["roe_three_step"], "pct"), "27.34%": f"{r['net_margin']:.2%}",
        "0.4669": f"{r['asset_turnover']:.4f}", "3.6013": f"{r['equity_multiplier']:.4f}",
        "12.8%": f"{r['net_margin'] * r['asset_turnover']:.1%}",
        "0.181": dp.fmt(rows["FY2017"]["tax_burden"], "ratio"),
        "6.2%": dp.fmt(rows["FY2017"]["roe_three_step"], "pct"),
        "21.4%": dp.fmt(rows["FY2017"]["operating_margin"], "pct"),
        "0.888": dp.fmt(rows["FY2017"]["interest_burden"], "ratio"),
        "4.36": f"{rows['FY2017']['equity_multiplier']:.2f}",
        "0.41": f"{rows['FY2017']['asset_turnover']:.2f}",
    }
    for page, got in printed.items():
        assert got == page and page in DOC.split("## Step 15")[1], page
    att = dp.attribute(list(rows.values()))
    logs = dict(att.changes)
    for key, page in (("tax_burden", "+1.509"), ("operating_margin", "+0.293"),
                      ("interest_burden", "+0.269"), ("equity_multiplier", "-0.192"),
                      ("asset_turnover", "+0.122")):
        assert dp.signed(logs[key]) == page and f"= {page}" in DOC
    assert dp.signed(att.total) == "+2.000" and "= +2.000 = ln(46.0% / 6.2%)" in DOC
    # FY2017's tax burden is 1,248 / 6,890 as filed (the 2019 10-K restated nothing).
    assert rows["FY2017"]["net_income"] == 1_248e6 and rows["FY2017"]["pretax_income"] == 6_890e6


# ---------------------------------------------------------------- 17. return on capital against its cost

def test_economic_profit_by_hand_equals_the_app(wh):
    from equity_desk import economic_profit as ep
    rows = {r["fiscal_year"]: r for r in ep.rows(wh, "KO")}
    r = rows[2025]
    nopat = x("operating_income", 2025) * (1 - x("income_tax", 2025) / x("pretax_income", 2025))
    # Short-term debt is the sum of its three filed parts (step 1).
    std = {y: x("current_ltd", y) + x("commercial_paper", y) + x("other_borrowings", y)
           for y in (2024, 2025)}
    assert std == {2024: 2_147, 2025: 3_373}
    ic = {y: x("equity", y) + x("long_term_debt", y) + std[y] - x("cash", y) for y in (2024, 2025)}
    assert ic == {2024: 58_550, 2025: 67_391}
    avg = (ic[2024] + ic[2025]) / 2
    assert r["roic"] == pytest.approx(nopat / avg, rel=1e-12)
    # The WACC on 31 December 2025's data: step 5's rule with that day's
    # Treasury, beta, close and the last share count filed by then.
    debt = x("long_term_debt", 2025) + std[2025]
    kd = x("interest_expense", 2025) / ((debt + x("long_term_debt", 2024) + std[2024]) / 2)
    tax = x("income_tax", 2025) / x("pretax_income", 2025)
    market = 69.91000366210938 * 4_301_608_845 / 1e6
    w = debt / (debt + market)
    ke = 0.0418 + r["beta"] * 0.05
    wacc = (1 - w) * ke + w * kd * (1 - tax)
    assert r["wacc"] == pytest.approx(wacc, rel=1e-12)
    assert r["economic_profit"] / 1e6 == pytest.approx((nopat / avg - wacc) * avg, rel=1e-12)
    step = DOC.split("## Step 17")[1].split("## Where to see")[0]
    for page, got in {"11,300.9": f"{nopat:,.1f}", "62,970.5": f"{avg:,.1f}",
                      "17.95%": f"{r['roic']:.2%}", "16.77%": f"{nopat / ic[2025]:.2%}",
                      "0.3877": f"{r['beta']:.4f}", "6.12%": f"{r['cost_of_equity']:.2%}",
                      "3.67%": f"{r['cost_of_debt']:.2%}", "3.02%": f"{r['after_tax_cost_of_debt']:.2%}",
                      "300,725": f"{r['market_equity'] / 1e6:,.0f}", "13.14%": f"{r['debt_weight']:.2%}",
                      "86.86%": f"{1 - r['debt_weight']:.2%}", "5.71%": f"{r['wacc']:.2%}",
                      "17.9463%": f"{r['roic']:.4%}", "5.7111%": f"{r['wacc']:.4%}",
                      "12.2352%": f"{r['spread']:.4%}", "7,705": f"{r['economic_profit'] / 1e6:,.0f}",
                      "3,596.3": f"{r['wacc'] * avg:,.1f}", "2.44%": f"{rows[2017]['roic']:.2%}",
                      "6.17%": f"{rows[2017]['wacc']:.2%}"}.items():
        assert got == page and page in step, page
    # The growth check on step 4's defaults.
    inputs = valuation.company_inputs(wh, "KO")
    chk = ep.check(inputs.assumptions(), list(rows.values()))
    n = chk.implied
    for page, got in {"20.46%": f"{n.nopat_margin:.2%}", "-0.59%": f"{n.working_capital_share:.2%}",
                      "9.05%": f"{n.reinvestment_share:.2%}", "40.7%": f"{n.value:.1%}",
                      "14.61%": f"{chk.history.median:.2%}", "2.79": f"{chk.ratio:.2f}",
                      "1.32%": f"{chk.funded_growth():.2%}", "25.3%": f"{chk.needed_reinvestment():.1%}",
                      "3.69%": f"{n.growth:.2%}", "9.64%": f"{n.reinvestment_rate:.2%}"}.items():
        assert got == page and page in step, page
    assert chk.flagged and chk.history.median == rows[2021]["roic"]
