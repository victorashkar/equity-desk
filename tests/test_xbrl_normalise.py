import json
from pathlib import Path

from equity_desk.xbrl_normalise import fiscal_year_label, normalise

EXTRACT = Path(__file__).resolve().parents[1] / "data" / "extract" / "sec"


def fact(start, end, val, accn, filed, form="10-K"):
    row = {"end": end, "val": val, "accn": accn, "filed": filed, "form": form}
    if start:
        row["start"] = start
    return row


def toy(us_gaap):
    """Hand-made company facts in the SEC JSON shape (synthetic, for unit tests only)."""
    return {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": us_gaap}}


def test_fiscal_year_labels():
    assert fiscal_year_label("2024-09-28") == 2024   # Apple
    assert fiscal_year_label("2025-01-31") == 2025   # Walmart names this fiscal 2025
    assert fiscal_year_label("2026-01-03") == 2025   # 52/53-week year ending early January


def test_only_full_year_durations_are_kept():
    n = normalise(toy({"NetIncomeLoss": {"units": {"USD": [
        fact("2024-01-01", "2024-12-31", 100, "a1", "2025-02-01"),
        fact("2024-10-01", "2024-12-31", 30, "a1", "2025-02-01"),   # fourth quarter inside a 10-K
        fact("2024-01-01", "2024-12-31", 999, "q1", "2025-02-01", form="10-Q"),
    ]}}}), "TOY")
    assert [(f.fiscal_year, f.value) for f in n.chosen if f.concept == "net_income"] == [(2024, 100.0)]


def test_latest_filing_wins_and_history_keeps_the_old_value():
    n = normalise(toy({"Revenues": {"units": {"USD": [
        fact("2023-01-01", "2023-12-31", 500, "0001-24-000001", "2024-02-10"),
        # Same year shown again as the comparative column of the next 10-K, restated
        fact("2023-01-01", "2023-12-31", 480, "0001-25-000001", "2025-02-12"),
    ]}}}), "TOY")
    assert n.value("revenue", 2023) == 480.0
    chosen = [f for f in n.chosen if f.concept == "revenue"][0]
    assert chosen.accession == "0001-25-000001"
    assert [(h.value, h.accession) for h in n.history if h.concept == "revenue"] == [
        (500.0, "0001-24-000001"), (480.0, "0001-25-000001")]


def test_tag_priority_and_missing_concepts():
    n = normalise(toy({
        "Revenues": {"units": {"USD": [fact("2024-01-01", "2024-12-31", 10, "a", "2025-02-01")]}},
        "SalesRevenueNet": {"units": {"USD": [
            fact("2024-01-01", "2024-12-31", 11, "a", "2025-02-01"),
            fact("2023-01-01", "2023-12-31", 9, "a", "2025-02-01")]}},
    }), "TOY")
    assert n.value("revenue", 2024) == 10.0           # 'Revenues' is listed before 'SalesRevenueNet'
    assert n.value("revenue", 2023) == 9.0            # older year only has the old tag
    assert n.value("net_income", 2024) is None        # no tag at all: missing, not zero
    assert ("net_income", 2024) in n.missing


def test_balance_items_only_on_fiscal_year_ends():
    n = normalise(toy({
        "Revenues": {"units": {"USD": [fact("2024-01-01", "2024-12-31", 10, "a", "2025-02-01")]}},
        "Assets": {"units": {"USD": [
            fact(None, "2024-12-31", 70, "a", "2025-02-01"),
            fact(None, "2024-06-30", 65, "a", "2025-02-01"),          # mid-year balance
        ]}},
    }), "TOY")
    assert [(f.period_end, f.value) for f in n.chosen if f.concept == "total_assets"] == [
        ("2024-12-31", 70.0)]


def test_apple_fy2024_matches_the_10k():
    """Figures typed from Apple's FY2024 Form 10-K (year ended 28 September 2024),
    income statement, balance sheet and cash flow statement, in USD millions."""
    raw = json.loads((EXTRACT / "companyfacts_AAPL.json").read_text())
    n = normalise(raw, "AAPL")
    expected = {
        "revenue": 391_035, "cost_of_revenue": 210_352, "gross_profit": 180_683,
        "operating_income": 123_216, "net_income": 93_736,
        "operating_cash_flow": 118_254, "capex": 9_447,
        "cash": 29_943, "equity": 56_950,
    }
    for concept, millions in expected.items():
        assert n.value(concept, 2024) == millions * 1_000_000, concept
    revenue = next(f for f in n.chosen if f.concept == "revenue" and f.fiscal_year == 2024)
    assert revenue.period_start == "2023-10-01" and revenue.period_end == "2024-09-28"
    assert revenue.source_url == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
