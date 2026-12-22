"""Valuation backtest: the market-implied terminal growth worked out by hand on
the toy company of test_valuation.py, the point-in-time cut on made-up facts,
and one real case (Apple FY2022) checked against its 10-K and the stored data."""

import json
from datetime import date

import pytest

from equity_desk import backtest as bt
from equity_desk import config
from equity_desk import valuation as val

from test_valuation import TOY_BASE, toy


# ------------------------------------------------------------------ implied growth

@pytest.mark.parametrize("price, expected", [
    # The toy DCF (test_valuation.py): discount rate 10%, PV of years 1-5 = 450,
    # FCF_5 x discount factor_5 = 144.9459 / 1.1^5 = 90, debt 300, cash 100,
    # 10 shares. The PV of the terminal value is 90 x (1 + g) / (0.10 - g).
    # At the base case price 139.75 the answer is the base terminal growth, 2%.
    (139.75, 0.02),
    # Price 214: equity 2140, EV 2140 + 300 - 100 = 2340, PV of terminal value
    # 2340 - 450 = 1890 = 90 x (1 + g) / (0.10 - g) -> 189 - 1890g = 90 + 90g
    # -> g = 99 / 1980 = 5%.
    (214.0, 0.05),
    # Price 64: EV 640 + 200 = 840, PV of terminal value 390:
    # 39 - 390g = 90 + 90g -> g = -51 / 480 = -10.625%.
    (64.0, -0.10625),
])
def test_implied_terminal_growth_by_hand(price, expected):
    r = val.dcf(TOY_BASE, toy())
    g = bt.implied_terminal_growth(r, TOY_BASE, price)
    assert g == pytest.approx(expected, abs=1e-12)
    # and the DCF at that growth gives the price back
    assert val.dcf(TOY_BASE, toy(), terminal_growth=g).per_share == pytest.approx(price, rel=1e-12)


def test_no_implied_growth_when_price_is_below_the_forecast_years_plus_net_cash():
    # Price 20: EV 200 + 200 = 400 is below the 450 the five forecast years are
    # worth on their own, so even a terminal value of zero is too much.
    r = val.dcf(TOY_BASE, toy())
    assert bt.implied_terminal_growth(r, TOY_BASE, 20.0) is None


def test_no_implied_growth_when_year5_cash_flow_is_negative():
    r = val.dcf(TOY_BASE, toy(margin=-0.05))
    assert r.years[-1].fcf < 0
    assert bt.implied_terminal_growth(r, TOY_BASE, 50.0) is None


# ------------------------------------------------------------------ point-in-time helpers

def _fact(val_, end, filed, accn, start=None):
    f = {"end": end, "val": val_, "accn": accn, "form": "10-K", "filed": filed}
    if start:
        f["start"] = start
    return f


# Made-up facts (not from any filing): FY2022 revenue is first reported as 100
# in the 10-K filed 2023-02-01, then restated to 90 in the comparative column
# of the 10-K filed 2024-02-01, which also reports FY2023 as 120.
TOY_FACTS = {"cik": 1, "entityName": "Toy Co", "facts": {
    "us-gaap": {"Revenues": {"units": {"USD": [
        _fact(80, "2021-12-31", "2022-02-01", "a21", "2021-01-01"),
        _fact(100, "2022-12-31", "2023-02-01", "a22", "2022-01-01"),
        _fact(80, "2021-12-31", "2023-02-01", "a22", "2021-01-01"),
        _fact(90, "2022-12-31", "2024-02-01", "a23", "2022-01-01"),
        _fact(120, "2023-12-31", "2024-02-01", "a23", "2023-01-01"),
    ]}}},
    "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2023-01-20", "val": 50, "accn": "a22", "form": "10-K", "filed": "2023-02-01"},
        {"end": "2023-04-20", "val": 48, "accn": "q1", "form": "10-Q", "filed": "2023-05-01"},
        {"end": "2024-01-20", "val": 45, "accn": "a23", "form": "10-K", "filed": "2024-02-01"},
    ]}}},
}}


def test_filing_date_is_the_first_annual_report_for_the_year():
    assert bt.filing_dates(TOY_FACTS) == {2021: ("2022-02-01", "a21"), 2022: ("2023-02-01", "a22"),
                                          2023: ("2024-02-01", "a23")}


def test_known_on_uses_the_first_reported_value_and_hides_later_years():
    then = bt.wide_rows(bt.known_on(TOY_FACTS, "2023-02-01"), "TOY")
    assert [(r["fiscal_year"], r["revenue"]) for r in then] == [(2021, 80), (2022, 100)]
    assert then[-1]["revenue_growth"] == pytest.approx(100 / 80 - 1)      # 25%
    now = bt.wide_rows(TOY_FACTS, "TOY")
    assert [(r["fiscal_year"], r["revenue"]) for r in now] == [(2021, 80), (2022, 90), (2023, 120)]


def test_share_count_is_the_latest_filed_by_the_date():
    assert bt.shares_on(TOY_FACTS, "2023-02-01") == (50.0, "2023-01-20")
    assert bt.shares_on(TOY_FACTS, "2023-12-31") == (48.0, "2023-04-20")
    assert bt.shares_on(TOY_FACTS, "2022-12-31") is None


def test_split_factor_and_horizon():
    splits = [{"date": "2024-02-26", "numerator": 3.0, "denominator": 1.0}]
    assert bt.split_factor(splits, "2023-03-10") == 3.0      # count before the split: x3
    assert bt.split_factor(splits, "2024-03-08") == 1.0      # count after the split
    assert bt.two_years_later("2022-10-28") == date(2024, 10, 28)
    assert bt.two_years_later("2024-02-29") == date(2026, 2, 28)


def test_later_price_must_be_within_a_week():
    closes = [("2024-10-25", 10.0), ("2024-11-05", 11.0)]
    assert bt._price_on_or_before(closes, date(2024, 10, 28)) == (10.0, "2024-10-25")
    assert bt._price_on_or_before(closes, date(2024, 11, 4)) is None   # 10 days stale


# ------------------------------------------------------------------ the real extract

@pytest.fixture(scope="module")
def backtest(wh):
    return bt.run(wh)


def test_apple_fy2022_case_uses_only_what_was_public_on_the_filing_date(backtest):
    c = next(c for c in backtest["case_list"] if c["ticker"] == "AAPL" and c["fiscal_year"] == 2022)
    # Apple's FY2022 10-K, accession 0000320193-22-000108, filed 28 Oct 2022.
    assert (c["filed"], c["accession"]) == ("2022-10-28", "0000320193-22-000108")
    # Cover page: 15,908,118,000 shares outstanding on 14 Oct 2022; no split since.
    assert c["shares"] == 15_908_118_000 and c["split_factor"] == 1.0
    # 10-year Treasury par yield on 28 Oct 2022: 4.02%.
    assert c["risk_free"] == pytest.approx(0.0402) and c["risk_free_date"] == "2022-10-28"
    # Revenue growth default: (FY2022 394,328 / FY2019 260,174)^(1/3) - 1 = 14.87%,
    # both figures from the 10-Ks; FY2023 and later did not exist yet.
    assert c["assumptions"]["revenue_growth"] == pytest.approx((394_328 / 260_174) ** (1 / 3) - 1)
    # Operating margin: (66,288 + 108,949 + 119,437) / (274,515 + 365,817 + 394,328)
    # over FY2020-FY2022 = 294,674 / 1,034,660 = 28.48%.
    assert c["assumptions"]["operating_margin"] == pytest.approx(294_674 / 1_034_660)
    # Close on 28 Oct 2024, two years later: $233.40.
    assert c["later_date"] == "2024-10-28" and c["later_price"] == pytest.approx(233.40, abs=0.005)
    assert c["gap"] == pytest.approx(c["dcf_per_share"] / c["later_price"] - 1)
    # The price needs 5.08% terminal growth, above the grid's 1.5% to 3.5%.
    assert c["implied_terminal_growth"] == pytest.approx(0.0508, abs=5e-5)
    assert not c["inside_grid"]


def test_walmart_shares_before_the_2024_split_are_tripled(backtest):
    c = next(c for c in backtest["case_list"] if c["ticker"] == "WMT" and c["fiscal_year"] == 2022)
    assert c["split_factor"] == 3.0
    raw = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_WMT.json").read_text())
    assert c["shares"] == 3 * bt.shares_on(raw, c["filed"])[0]


def test_summary_counts_add_up(backtest):
    cases = backtest["case_list"]
    assert backtest["cases"] == len(cases) > 0
    # Every case has a close two years after a filing, so filings before
    # 22 Dec 2019 (prices start 22 Dec 2021) cannot be cases.
    assert all(c["filed"] >= "2019-12-15" for c in cases)
    assert backtest["inside_grid"] == sum(c["inside_grid"] for c in cases)
    assert sum(v["cases"] for v in backtest["by_filing_year"].values()) == len(cases)
    assert sum(v["inside_grid"] for v in backtest["by_filing_year"].values()) == backtest["inside_grid"]
    assert backtest["median_abs_gap"] == pytest.approx(
        sorted(abs(c["gap"]) for c in cases)[len(cases) // 2] if len(cases) % 2 else
        sum(sorted(abs(c["gap"]) for c in cases)[len(cases) // 2 - 1:len(cases) // 2 + 1]) / 2)
    # J&J has no operating income line, so its cases are skipped with that reason.
    jnj = [s for s in backtest["skipped_list"] if s["ticker"] == "JNJ"]
    assert jnj and all("operating_margin" in s["reasons"][0] for s in jnj)
