"""Derived concepts: the rules on toy data, and hand checks against the 10-Ks."""

import pytest

from equity_desk.xbrl_normalise import normalise


def inst(end, val, accn="a1", filed="2025-02-01"):
    return {"end": end, "val": val, "accn": accn, "filed": filed, "form": "10-K"}


def year(val, accn="a1", filed="2025-02-01"):
    return {"start": "2024-01-01", "end": "2024-12-31", "val": val, "accn": accn,
            "filed": filed, "form": "10-K"}


def toy(us_gaap):
    """Synthetic company facts (hand-made for unit tests). Revenue sets the year end."""
    base = {"Revenues": {"units": {"USD": [year(1000)]}}}
    return {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": {**base, **us_gaap}}}


def usd(*rows):
    return {"units": {"USD": list(rows)}}


def chosen(n, concept):
    return next((f for f in n.chosen if f.concept == concept and f.fiscal_year == 2024), None)


def test_total_liabilities_from_the_identity_with_redeemable_equity():
    # 500 total liabilities and equity - 180 total equity - 20 redeemable NCI = 300
    n = normalise(toy({
        "LiabilitiesAndStockholdersEquity": usd(inst("2024-12-31", 500)),
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": usd(inst("2024-12-31", 180)),
        "RedeemableNoncontrollingInterestEquityCarryingAmount": usd(inst("2024-12-31", 20)),
    }), "TOY")
    f = chosen(n, "total_liabilities")
    assert f.value == 300 and f.derived
    assert f.tag == ("derived: LiabilitiesAndStockholdersEquity - "
                     "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest - "
                     "RedeemableNoncontrollingInterestEquityCarryingAmount")


def test_total_liabilities_from_parent_equity_plus_minority_interest():
    # No total-equity tag: 500 - (150 parent equity + 30 minority interest) = 320
    n = normalise(toy({
        "LiabilitiesAndStockholdersEquity": usd(inst("2024-12-31", 500)),
        "StockholdersEquity": usd(inst("2024-12-31", 150)),
        "MinorityInterest": usd(inst("2024-12-31", 30)),
    }), "TOY")
    assert chosen(n, "total_liabilities").value == 320


def test_reported_tag_beats_the_derivation_and_missing_inputs_stay_missing():
    n = normalise(toy({
        "Liabilities": usd(inst("2024-12-31", 310)),
        "LiabilitiesAndStockholdersEquity": usd(inst("2024-12-31", 500)),
        "StockholdersEquity": usd(inst("2024-12-31", 150)),
    }), "TOY")
    f = chosen(n, "total_liabilities")
    assert (f.value, f.tag, f.derived) == (310, "Liabilities", False)

    # Equity not reported: nothing to subtract, so total liabilities is missing, not 500.
    n = normalise(toy({"LiabilitiesAndStockholdersEquity": usd(inst("2024-12-31", 500))}), "TOY")
    assert chosen(n, "total_liabilities") is None
    assert ("total_liabilities", 2024) in n.missing


def test_short_term_debt_parts_and_no_double_count_of_commercial_paper():
    # ShortTermBorrowings already contains commercial paper, so CP is not added: 40 + 25 = 65
    n = normalise(toy({
        "LongTermDebtCurrent": usd(inst("2024-12-31", 40)),
        "ShortTermBorrowings": usd(inst("2024-12-31", 25)),
        "CommercialPaper": usd(inst("2024-12-31", 20)),
    }), "TOY")
    assert chosen(n, "short_term_debt").value == 65
    # Without ShortTermBorrowings, CP and other short-term borrowings are used: 40 + 20 + 5 = 65
    n = normalise(toy({
        "LongTermDebtCurrent": usd(inst("2024-12-31", 40)),
        "CommercialPaper": usd(inst("2024-12-31", 20)),
        "OtherShortTermBorrowings": usd(inst("2024-12-31", 5)),
    }), "TOY")
    assert chosen(n, "short_term_debt").value == 65
    # Only one part reported: that is the reported tag itself, not a derivation.
    n = normalise(toy({"LongTermDebtCurrent": usd(inst("2024-12-31", 40))}), "TOY")
    f = chosen(n, "short_term_debt")
    assert (f.value, f.tag, f.derived) == (40, "LongTermDebtCurrent", False)


def test_sga_needs_both_parts():
    n = normalise(toy({"SellingAndMarketingExpense": usd(year(70)),
                       "GeneralAndAdministrativeExpense": usd(year(30))}), "TOY")
    assert chosen(n, "sga").value == 100 and chosen(n, "sga").derived
    n = normalise(toy({"SellingAndMarketingExpense": usd(year(70))}), "TOY")
    assert chosen(n, "sga") is None


def value(wh, ticker, fy, concept):
    return wh.execute("SELECT value, tag, derived FROM staging.fundamentals WHERE ticker=? "
                      "AND fiscal_year=? AND concept=?", [ticker, fy, concept]).fetchone()


# Hand checks against the balance sheets and income statements (USD millions).
def test_coca_cola_fy2024_total_liabilities(wh):
    # Coca-Cola does not show a total liabilities line. Total liabilities and equity
    # 100,549 - total equity 26,372 (shareowners 24,856 + noncontrolling 1,516) = 74,177
    v, tag, derived = value(wh, "KO", 2024, "total_liabilities")
    assert v == pytest.approx((100_549 - 26_372) * 1e6) and derived
    assert tag.startswith("derived: LiabilitiesAndStockholdersEquity - ")


def test_walmart_fy2026_total_liabilities_takes_out_redeemable_nci(wh):
    # 284,668 - total equity 105,887 - redeemable noncontrolling interest 293 = 178,488
    v, _, derived = value(wh, "WMT", 2026, "total_liabilities")
    assert v == pytest.approx((284_668 - 105_887 - 293) * 1e6) and derived


def test_microsoft_fy2024_sga(wh):
    # Microsoft reports sales and marketing 24,456 and general and administrative 7,609
    v, tag, _ = value(wh, "MSFT", 2024, "sga")
    assert v == pytest.approx((24_456 + 7_609) * 1e6)
    assert tag == "derived: SellingAndMarketingExpense + GeneralAndAdministrativeExpense"


def test_coca_cola_fy2025_short_term_debt_includes_commercial_paper(wh):
    # Current maturities of long-term debt 1,822 + loans and notes payable 1,551
    # (commercial paper 1,495 + other short-term borrowings 56) = 3,373
    v, _, _ = value(wh, "KO", 2025, "short_term_debt")
    assert v == pytest.approx((1_822 + 1_495 + 56) * 1e6)
