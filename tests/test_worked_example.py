"""docs/WORKED_EXAMPLE.md, Coca-Cola fiscal 2025, checked three ways.

1. Every input typed on that page equals the value in the original SEC
   company facts file under the stated accession number.
2. The page's arithmetic, redone here from those typed inputs, gives the
   app's own result (mart.ratios, mart.valuation_snapshot, valuation.dcf).
3. Every result printed on the page is the app's result, rounded as printed.
"""

import json
import re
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
    ("cash", 2025): ("CashAndCashEquivalentsAtCarryingValue", "2025-12-31", TEN_K, 10_270),
    ("long_term_debt", 2025): ("LongTermDebtAndCapitalLeaseObligations", "2025-12-31", TEN_K, 42_119),
    ("current_assets", 2025): ("AssetsCurrent", "2025-12-31", TEN_K, 31_044),
    ("current_liabilities", 2025): ("LiabilitiesCurrent", "2025-12-31", TEN_K, 21_281),
    ("current_ltd", 2025): ("LongTermDebtAndCapitalLeaseObligationsCurrent", "2025-12-31", TEN_K, 1_822),
    ("commercial_paper", 2025): ("CommercialPaper", "2025-12-31", TEN_K, 1_495),
    ("other_borrowings", 2025): ("OtherShortTermBorrowings", "2025-12-31", TEN_K, 56),
}
EPS_2025 = 3.04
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

SHORT_TERM_DEBT = x("current_ltd", 2025) + x("commercial_paper", 2025) + x("other_borrowings", 2025)
TOTAL_DEBT = x("long_term_debt", 2025) + SHORT_TERM_DEBT
TAX_2025 = x("income_tax", 2025) / x("pretax_income", 2025)
NOPAT_2025 = x("operating_income", 2025) * (1 - TAX_2025)
FCF_2025 = x("operating_cash_flow", 2025) - x("capex", 2025)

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
    value = wh.execute("SELECT value FROM staging.fundamentals WHERE ticker = 'KO' AND "
                       "concept = 'short_term_debt' AND fiscal_year = 2025").fetchone()[0]
    assert value == SHORT_TERM_DEBT * 1e6


@pytest.mark.parametrize("name", list(HAND_RATIOS))
def test_ratio_by_hand_equals_the_app(wh, name):
    app = wh.execute("SELECT value FROM mart.ratios WHERE ticker = 'KO' AND fiscal_year = 2025 "
                     "AND ratio = ?", [name]).fetchone()[0]
    assert app == pytest.approx(HAND_RATIOS[name], rel=1e-9)


def test_multiples_by_hand_equal_the_snapshot(wh):
    snap = wh.execute("SELECT market_cap, enterprise_value, ev_ebit, pe, fcf_yield "
                      "FROM mart.valuation_snapshot WHERE ticker = 'KO'").fetchone()
    market_cap = CLOSE * SHARES / 1e6
    ev = market_cap + TOTAL_DEBT - x("cash", 2025)
    hand = (market_cap * 1e6, ev * 1e6, ev / x("operating_income", 2025), CLOSE / EPS_2025,
            FCF_2025 / market_cap)
    # the stored close is a 32-bit float (92.779999), hence the relative tolerance
    for app, mine in zip(snap, hand):
        assert app == pytest.approx(mine, rel=1e-7)


def hand_defaults():
    years = (2023, 2024, 2025)
    nopat = {y: x("operating_income", y) * (1 - x("income_tax", y) / x("pretax_income", y))
             for y in years}
    return {
        "revenue_growth": HAND_RATIOS["revenue_cagr_3y"],
        "operating_margin": sum(x("operating_income", y) for y in years)
                            / sum(x("revenue", y) for y in years),
        "tax_rate": TAX_2025,
        "reinvestment_rate": sum(x("capex", y) - x("depreciation", y) for y in years)
                             / sum(nopat.values()),
        "equity_risk_premium": 0.05,
        "terminal_growth": 0.025,
    }


def test_default_assumptions_by_hand_equal_the_app(wh):
    defaults = valuation.company_inputs(wh, "KO").defaults
    for key, mine in hand_defaults().items():
        assert defaults[key].value == pytest.approx(mine, rel=1e-12), key


def hand_dcf(rate=TREASURY_10Y + 0.05, terminal=0.025):
    """Steps 5 and 6 of the page with no code from the project."""
    d = hand_defaults()
    revenue, pv, fcf = x("revenue", 2025), 0.0, 0.0
    for t in range(1, 6):
        revenue *= 1 + d["revenue_growth"]
        nopat = revenue * d["operating_margin"] * (1 - d["tax_rate"])
        fcf = nopat * (1 - d["reinvestment_rate"])
        pv += fcf / (1 + rate) ** t
    tv = fcf * (1 + terminal) / (rate - terminal)
    equity = pv + tv / (1 + rate) ** 5 - TOTAL_DEBT + x("cash", 2025)
    return equity * 1e6 / SHARES


def test_dcf_by_hand_equals_the_app(wh):
    inputs = valuation.company_inputs(wh, "KO")
    result = valuation.dcf(inputs.base, inputs.assumptions())
    assert result.per_share == pytest.approx(hand_dcf(), rel=1e-9)
    assert round(result.per_share, 2) == 21.34


def test_sensitivity_grid_by_hand_equals_the_app(wh):
    inputs = valuation.company_inputs(wh, "KO")
    grid = valuation.sensitivity(inputs.base, inputs.assumptions())
    for i, rate in enumerate(grid.rates):
        for j, growth in enumerate(grid.growths):
            assert grid.values[i][j] == pytest.approx(hand_dcf(rate, growth), rel=1e-9)
    assert grid.centre == pytest.approx(hand_dcf(), rel=1e-12)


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
        f"| {a.discount_rate:.2%} |",
        f"Present value of years 1 to 5: {m(r.pv_fcf)}.",
        f"= {m(r.terminal_value)}", f"= {m(r.pv_terminal)}", f"({r.terminal_share:.1%} of the total)",
        f"= {m(r.enterprise_value)}", f"= {m(r.equity_value)}", f"= ${r.per_share:.2f}",
        f"{1 - r.per_share / inputs.price:.0%} below the",
    ]
    rows = {"Revenue": "revenue", "NOPAT": "nopat", "Reinvestment": "reinvestment",
            "Free cash flow": "fcf", "Present value": "pv"}
    for label, attr in rows.items():
        out.append(f"| {label} | " + " | ".join(m(getattr(y, attr)) for y in r.years) + " |")
    out.append("| Discount factor | " + " | ".join(f"{y.discount_factor:.4f}" for y in r.years) + " |")
    for rate, values in zip(grid.rates, grid.values):
        cells = [f"{v:.2f}" for v in values]
        cells[2] = f"**{cells[2]}**" if abs(rate - a.discount_rate) < 1e-12 else cells[2]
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
