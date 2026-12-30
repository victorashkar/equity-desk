"""Bank and broker income lines: net revenue, net interest income and the
provision for credit losses for Goldman Sachs, Morgan Stanley and Wells Fargo,
fiscal 2025, checked three ways.

1. Against the figures printed in the 10-K (USD millions), typed by hand:
   - Goldman Sachs, 10-K for 2025 (accession 0000886982-26-000091, filed
     2026-02-25), page 138, Consolidated Statements of Earnings: total
     non-interest revenues 44,724; interest income 80,373 - interest expense
     66,814 = net interest income 13,559; total net revenues 44,724 + 13,559
     = 58,283; provision for credit losses (1,113); net earnings 17,176.
   - Morgan Stanley, 10-K for 2025 (accession 0000895421-26-000086, filed
     2026-02-19), page 80, Consolidated Income Statement: total non-interest
     revenues 60,599; interest income 59,063 - interest expense 49,017 = net
     interest 10,046; net revenues 60,599 + 10,046 = 70,645; provision for
     credit losses 349; net income applicable to Morgan Stanley 16,861.
   - Wells Fargo's 10-K for 2025 (accession 0000072971-26-000133) prints no
     income statement itself: Item 8 incorporates the financial statements of
     the 2025 Annual Report to Shareholders, filed as Exhibit 13, which was not
     downloaded. Its figures are checked against the SEC JSON only (2. and 3.),
     not against a printed page.
   The 10-K text of Goldman Sachs and Morgan Stanley is in the committed
   filing library (data/library), so the test also finds each printed figure
   in the statement's passage.
2. Against the SEC company facts JSON in the committed extract
   (data/extract/sec/companyfacts_*.json): the 10-K row of the tag for the
   year to 2025-12-31 holds the same value and accession.
3. Against the full SEC response cached in data/raw, when it is present (it
   is not committed, so CI skips that test).
"""

from __future__ import annotations

import gzip
import hashlib
import json

import pytest

from equity_desk import config, queries
from equity_desk.concepts import CONCEPTS_BY_KEY, CORE_CONCEPTS
from equity_desk.fetch import SEC_FACTS

M = 1e6
FY = 2025
PERIOD = ("2025-01-01", "2025-12-31")

# ticker: (10-K accession, {concept: (tag, USD millions as printed)})
BANKS = {
    "GS": ("0000886982-26-000091", {
        "revenue": ("RevenuesNetOfInterestExpense", 58_283),
        "net_interest_income": ("InterestIncomeExpenseNet", 13_559),
        "provision_for_credit_losses": ("ProvisionForLoanLeaseAndOtherLosses", -1_113),
        "net_income": ("NetIncomeLoss", 17_176),
    }),
    "MS": ("0000895421-26-000086", {
        "revenue": ("RevenuesNetOfInterestExpense", 70_645),
        "net_interest_income": ("InterestIncomeExpenseNet", 10_046),
        "net_income": ("NetIncomeLoss", 16_861),
    }),
    # Not printed in the 10-K document itself (Exhibit 13); values as tagged.
    "WFC": ("0000072971-26-000133", {
        "revenue": ("RevenuesNetOfInterestExpense", 83_699),
        "net_interest_income": ("InterestIncomeExpenseNet", 47_484),
        "provision_for_credit_losses": ("ProvisionForLoanLeaseAndOtherLosses", 3_658),
        "net_income": ("NetIncomeLoss", 21_338),
    }),
}


def stored(wh, ticker, concept, year=FY):
    return wh.execute("SELECT value, tag, accession, derived FROM staging.fundamentals "
                      "WHERE ticker=? AND concept=? AND fiscal_year=?", [ticker, concept, year]).fetchone()


def ratio(wh, ticker, name, year=FY):
    return wh.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=? AND ratio=?",
                      [ticker, year, name]).fetchone()[0]


def raw_rows(facts: dict, tag: str, accession: str) -> list[float]:
    rows = facts["facts"]["us-gaap"][tag]["units"]["USD"]
    return [r["val"] for r in rows if (r.get("start"), r["end"]) == PERIOD
            and r["accn"] == accession and r["form"] == "10-K"]


# ------------------------------------------------------------ 1. the warehouse
@pytest.mark.parametrize("ticker", BANKS)
def test_stored_figures_match_the_hand_checked_values(wh, ticker):
    accession, lines = BANKS[ticker]
    for concept, (tag, printed) in lines.items():
        value, got_tag, got_accession, derived = stored(wh, ticker, concept)
        assert (got_tag, got_accession, derived) == (tag, accession, False), concept
        assert value == printed * M, concept


def test_morgan_stanley_provision_is_derived_from_its_two_tagged_parts(wh):
    # Morgan Stanley prints "Provision for credit losses 349" (10-K page 80) but
    # tags no total: credit loss expense on loans 230 + on lending commitments
    # 119 = 349, the printed figure. The source says it is derived. Every
    # other filer's provision is checked in tests/test_provision_rule.py.
    value, tag, accession, derived = stored(wh, "MS", "provision_for_credit_losses")
    assert value == (230 + 119) * M == 349 * M
    assert derived and tag == ("derived: FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal"
                               " + OffBalanceSheetCreditLossLiabilityCreditLossExpenseReversal")
    assert accession == BANKS["MS"][0]


def test_net_margin_exists_and_gross_margin_stays_not_available(wh):
    # Net margin = net income / net revenue:
    #   GS 17,176 / 58,283 = 0.29470;  MS 16,861 / 70,645 = 0.23867;  WFC 21,338 / 83,699 = 0.25494
    for ticker, (ni, rev) in {"GS": (17_176, 58_283), "MS": (16_861, 70_645),
                              "WFC": (21_338, 83_699)}.items():
        assert ratio(wh, ticker, "net_margin") == pytest.approx(ni / rev, abs=1e-9)
        # Net revenue is already after interest expense, the bank's main cost of
        # funds; there is no cost of revenue line to subtract, so no gross margin.
        assert ratio(wh, ticker, "gross_margin") is None
    # The same holds for every company-year whose revenue is net of interest expense.
    rows = wh.execute("""
        SELECT f.ticker, f.fiscal_year, r.value FROM staging.fundamentals f
        JOIN mart.ratios r ON r.ticker = f.ticker AND r.fiscal_year = f.fiscal_year
        WHERE f.concept = 'revenue' AND f.tag = 'RevenuesNetOfInterestExpense'
          AND r.ratio = 'gross_margin'""").fetchall()
    assert len(rows) > 0 and all(v is None for _, _, v in rows)


def test_goldman_and_morgan_stanley_print_these_figures_in_the_10k():
    # Rows of the income statement (2025, 2024, 2023) as the filing library
    # stores them; one passage of each 10-K must hold all of them.
    printed = {
        "GS": ["Net interest income | 13,559 | 8,056 | 6,351",          # page 138
               "Total net revenues | 58,283 | 53,512 | 46,254",
               "Provision for credit losses", "(1,113) | 1,348 | 1,028"],
        "MS": ["Net interest | 10,046 | 8,611 | 8,230",                 # page 80
               "Net revenues | 70,645 | 61,761 | 54,143",
               "Provision for credit losses | 349 | 264 | 532"],
    }
    for ticker, rows in printed.items():
        accession = BANKS[ticker][0]
        path = config.ROOT / "data" / "library" / f"{ticker}_10-K_{accession}.jsonl.gz"
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            passages = [json.loads(line) for line in fh][1:]   # the first line describes the filing
        holding = [p for p in passages if set(rows) <= set(p["text"].split("\n"))]
        assert len(holding) == 1, ticker
        assert holding[0]["accession"] == accession


# ------------------------------------------------------------ 2. the SEC JSON
@pytest.mark.parametrize("ticker", BANKS)
def test_the_sec_json_in_the_extract_holds_the_same_values(ticker):
    accession, lines = BANKS[ticker]
    facts = json.loads((config.EXTRACT_DIR / "sec" / f"companyfacts_{ticker}.json").read_text())
    for concept, (tag, printed) in lines.items():
        assert raw_rows(facts, tag, accession) == [printed * M], (ticker, concept)


def test_the_full_sec_response_in_the_cache_agrees_with_the_extract():
    for ticker, (accession, lines) in BANKS.items():
        url = SEC_FACTS.format(cik=config.COMPANIES[ticker])
        body = config.RAW_DIR / "sec" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".body")
        if not body.exists():
            pytest.skip("data/raw is not committed; this check runs where the cache exists")
        full = json.loads(body.read_bytes())
        for concept, (tag, printed) in lines.items():
            assert set(raw_rows(full, tag, accession)) == {printed * M}, (ticker, concept)


# ------------------------------------------------------------ the dictionary and the view
def test_bank_lines_are_not_core_and_revenue_tags_keep_their_order():
    assert [c.key for c in CONCEPTS_BY_KEY.values() if not c.core] == [
        "net_interest_income", "provision_for_credit_losses", "interest_income", "operating_lease_cost",
        "share_based_compensation", "acquisitions", "net_debt_issued", "shares_issued",
        "cash_change", "short_term_investments", "ppe_net", "loans", "operating_lease_liability", "preferred_stock",
        "redeemable_noncontrolling_interests", "retained_earnings", "receivables", "inventory",
        "payables", "noncontrolling_interests"]
    assert len(CORE_CONCEPTS) == 25
    # Revenues first (JPMorgan tags it with the same value as its net revenue);
    # net of interest expense before the customer-contract tags, which at
    # American Express and Interactive Brokers hold only part of the fees.
    assert CONCEPTS_BY_KEY["revenue"].tags[:3] == (
        "Revenues", "RevenuesNetOfInterestExpense",
        "RevenueFromContractWithCustomerExcludingAssessedTax")


def test_american_express_revenue_is_the_net_total_not_the_fee_part(wh):
    # AXP FY2025: "Total revenues net of interest expense 72,229", as printed in
    # Item 8 of its 10-K (the customer-contract tag holds 41,304, part of the
    # fee income, and is no longer read).
    value, tag, _, _ = stored(wh, "AXP", "revenue")
    assert (value, tag) == (72_229 * M, "RevenuesNetOfInterestExpense")


def test_income_statement_shows_bank_lines_only_where_reported(wh):
    years = [2023, 2024, 2025]
    gs = {line.concept: line for line in queries.statement(wh, "GS", "income", years)}
    assert gs["net_interest_income"].values[2025] == queries.fmt(13_559 * M, "usd")
    assert gs["provision_for_credit_losses"].values[2025] == queries.fmt(-1_113 * M, "usd")
    assert gs["net_interest_income"].explain == CONCEPTS_BY_KEY["net_interest_income"].explain
    # Apple reports neither bank line, so neither is shown; a core line Apple
    # does not tag (interest expense) still reads "not available".
    aapl = {line.concept: line for line in queries.statement(wh, "AAPL", "income", [2024, 2025, 2026])}
    assert "net_interest_income" not in aapl and "provision_for_credit_losses" not in aapl
    assert aapl["interest_expense"].values[2026] == queries.NOT_AVAILABLE
