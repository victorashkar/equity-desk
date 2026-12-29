"""Valuation backtest: the market-implied terminal growth worked out by hand on
the toy company of test_valuation.py, the point-in-time cut on made-up facts,
one real case (Apple FY2022) checked against its 10-K and the stored data, and
the beta of the earliest case with 60 monthly returns before its filing
(Synopsys FY2021) worked by hand from the 61 month-end closes in
tests/fixtures/beta_snps_fy2021.csv."""

import csv
import json
from pathlib import Path
import statistics
from datetime import date

import pytest

from equity_desk import backtest as bt
from equity_desk import config
from equity_desk import valuation as val

from test_valuation import TOY_BASE, toy, toy_wacc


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


def test_implied_terminal_growth_with_working_capital_by_hand():
    # toy_wacc with no growth in years 1-5: WACC 9%, FCF 112.5 a year, NOPAT_5 150,
    # reinvestment 25%, working capital 15% of revenue 1000.
    #   C = 150 x 75% = 112.5, W = 15% x 1000 = 150; year 6 cash flow = 112.5 (1 + g) - 150 g.
    # Pick g = 3%: year 6 = 115.875 - 4.5 = 111.375, terminal value 111.375 / 6% = 1856.25.
    # Solving back: g = (1856.25 x 9% - 112.5) / (1856.25 + 112.5 - 150) = 54.5625 / 1818.75 = 3%.
    a = toy_wacc(growth=0.0, tg=0.02)
    r = val.dcf(TOY_BASE, a)
    price = val.dcf(TOY_BASE, a, terminal_growth=0.03).per_share
    tv = (price * 10 + 300 - 100 - r.pv_fcf) / r.years[-1].discount_factor
    assert tv == pytest.approx(1856.25, rel=1e-12)
    assert (tv * 0.09 - 112.5) / (tv + 112.5 - 150) == pytest.approx(0.03, rel=1e-12)
    assert bt.implied_terminal_growth(r, TOY_BASE, price) == pytest.approx(0.03, rel=1e-12)
    # and with growth and working capital together, the DCF at g* gives the price back
    a = toy_wacc(growth=0.06, tg=0.02)
    r = val.dcf(TOY_BASE, a)
    for price in (150.0, 250.0, 400.0):
        g = bt.implied_terminal_growth(r, TOY_BASE, price)
        assert val.dcf(TOY_BASE, a, terminal_growth=g).per_share == pytest.approx(price, rel=1e-12)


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
    # WACC inputs as known that day. Beta: the 60 monthly returns of AAPL on
    # SPY from November 2017 to October 2022 (the 28 Oct 2022 close ends the
    # last month): covariance 0.003530 / variance 0.002864 = 1.23.
    assert c["assumptions"]["beta"] == pytest.approx(1.2323, abs=5e-5)
    assert c["beta_how"] == ("60 monthly returns of AAPL on SPY, 2017-11 to 2022-10: covariance "
                             "0.003530 / variance 0.002864 = 1.23")
    # Market weights at the $155.74 close of the filing day: debt 98,959 long-term +
    # 11,128 term debt due within a year + 9,982 commercial paper = 120,069;
    # equity 15,908,118,000 x 155.74 = 2,477,530m; 120,069 / 2,597,599 = 4.62%.
    assert c["weights"] == "market"
    assert c["assumptions"]["debt_weight"] == pytest.approx(0.0462, abs=5e-5)
    # Interest expense FY2022 2,931 / average debt (124,719 + 120,069) / 2 = 2.39%.
    assert c["assumptions"]["cost_of_debt"] == pytest.approx(2_931 / ((124_719 + 120_069) / 2), rel=1e-4)
    # Cost of equity 4.02% + 1.2323 x 5% = 10.18%;
    # WACC = 95.38% x 10.18% + 4.62% x 2.39% x (1 - 16.20%) = 9.71% + 0.09% = 9.80%
    # (8.70% with beta 1, when only 10 monthly returns were stored).
    assert c["wacc"] == pytest.approx(0.0980, abs=5e-5)
    # Stock-based compensation as known that day: (6,829 + 7,906 + 9,038) /
    # 1,034,660 = 23,773 / 1,034,660 = 2.30% of revenue, from the FY2022 10-K's
    # cash flow statement (ShareBasedCompensation).
    assert c["assumptions"]["sbc_rate"] == pytest.approx(23_773 / 1_034_660, rel=1e-12)
    # Depreciation is tagged, so the operating margin already holds the stock pay
    # expense and the DCF counts it once there (issue 113): no separate line.
    assert c["sbc_in_margin"]
    # The price needs 5.93% terminal growth under the old rule, above the grid's
    # 1.5% to 3.5% (6.35% under the double count, 5.96% before the bridge added
    # the $24,658m of current marketable securities on the FY2022 balance sheet).
    # With RONIC at the WACC no growth moves the value, so the growth is read on
    # the old rule's terminal cash flow.
    assert c["implied_terminal_growth"] == pytest.approx(0.0593, abs=5e-5)
    assert not c["inside_grid"]
    # With the switch off the 2.2977% of revenue is added back. On revenue
    # 394,328m growing 14.87% for six years, then 2.5%, discounted at the
    # 9.80% WACC, that is worth sum of s x revenue_t / 1.098^t plus the
    # perpetuity s x revenue_6 / (9.80% - 2.5%) / 1.098^5, over
    # 15,908,118,000 shares: the gap between the two values.
    s, g, r = c["assumptions"]["sbc_rate"], c["assumptions"]["revenue_growth"], c["wacc"]
    stock_pay = sum(s * 394_328e6 * (1 + g) ** t / (1 + r) ** t for t in range(1, 6))
    stock_pay += s * 394_328e6 * (1 + g) ** 6 / (r - 0.025) / (1 + r) ** 5
    assert c["no_sbc_per_share"] - c["dcf_per_share"] == pytest.approx(stock_pay / 15_908_118_000,
                                                                       rel=1e-9)
    # The DCF before the WACC (beta 1, no debt weight, no working capital), stock
    # pay counted once, RONIC at that run's own rate: $128.01 ($150.95 under the
    # old terminal rule).
    assert round(c["previous_per_share"], 2) == 128.01
    # The value under each terminal rule: $116.56 with RONIC at the 9.80% WACC,
    # $133.91 under the old rule, against the $233.40 later close.
    assert (round(c["dcf_per_share"], 2), round(c["old_rule_per_share"], 2)) == (116.56, 133.91)
    assert c["old_rule_gap"] == pytest.approx(c["old_rule_per_share"] / c["later_price"] - 1)


def test_walmart_shares_before_the_2024_split_are_tripled(backtest):
    c = next(c for c in backtest["case_list"] if c["ticker"] == "WMT" and c["fiscal_year"] == 2022)
    assert c["split_factor"] == 3.0
    raw = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_WMT.json").read_text())
    assert c["shares"] == 3 * bt.shares_on(raw, c["filed"])[0]


def test_summary_counts_add_up(backtest):
    cases = backtest["case_list"]
    assert backtest["cases"] == len(cases) > 0
    # Every case has a close two years after a filing and closes start on
    # 27 Dec 2016; the first fiscal year kept is 2016, filed in 2017.
    assert min(c["filed"] for c in cases) >= "2017-01-01"
    assert backtest["inside_grid"] == sum(c["inside_grid"] for c in cases)
    assert sum(v["cases"] for v in backtest["by_filing_year"].values()) == len(cases)
    assert sum(v["inside_grid"] for v in backtest["by_filing_year"].values()) == backtest["inside_grid"]
    assert backtest["median_abs_gap"] == pytest.approx(
        sorted(abs(c["gap"]) for c in cases)[len(cases) // 2] if len(cases) % 2 else
        sum(sorted(abs(c["gap"]) for c in cases)[len(cases) // 2 - 1:len(cases) // 2 + 1]) / 2)
    assert backtest["median_abs_gap_previous"] == pytest.approx(
        statistics.median(abs(c["previous_gap"]) for c in cases))
    # Issue 173: the same cases under the old terminal rule and the RONIC one.
    assert backtest["median_abs_gap_old_rule"] == pytest.approx(
        statistics.median(abs(c["old_rule_gap"]) for c in cases))
    assert backtest["median_gap_old_rule"] == pytest.approx(
        statistics.median(c["old_rule_gap"] for c in cases))
    assert backtest["old_rule_below_later_price"] == sum(c["old_rule_gap"] < 0 for c in cases)
    # On the committed extract: 53.6% with RONIC at the WACC against 50.8% under the
    # old rule, whose value is higher in 292 of the 356 cases.
    assert (len(cases), round(backtest["median_abs_gap"] * 100, 1),
            round(backtest["median_abs_gap_old_rule"] * 100, 1),
            backtest["old_rule_above_new"]) == (356, 53.6, 50.8, 292)
    assert sum(v["cases"] for v in backtest["by_weights"].values()) == len(cases)
    # Every filing date has a close within a week before it, so every case
    # weights debt against the market value of equity.
    assert all(c["weights"] == "market" for c in cases) and list(backtest["by_weights"]) == ["market"]
    # A case gets a regressed beta exactly when 60 monthly returns end by its
    # filing date: never before mid-December 2021 (61 month-ends from December 2016).
    for c in cases:
        if bt._regressed(c):
            assert c["beta_how"].startswith("60 monthly returns of ")
        else:
            assert c["assumptions"]["beta"] == 1.0
            assert int(c["beta_how"].split("only ")[1].split(" ")[0]) < 60
    assert min(c["filed"] for c in cases if bt._regressed(c)) == "2021-12-13"
    assert sum(v["cases"] for v in backtest["by_beta"].values()) == len(cases)
    assert backtest["by_beta"]["regressed"]["median_abs_gap"] == pytest.approx(
        statistics.median(abs(c["gap"]) for c in cases if bt._regressed(c)))
    # J&J has no operating income line, so its cases are skipped with that reason
    # (its FY2015 10-K, now with a close two years later, also lacks growth history).
    jnj = [s for s in backtest["skipped_list"] if s["ticker"] == "JNJ"]
    assert jnj and all(any("operating_margin" in r for r in s["reasons"]) for s in jnj)


# ------------------------------------------------------------------ a beta worked by hand

BETA_FIXTURE = Path(__file__).parent / "fixtures" / "beta_snps_fy2021.csv"


def _beta_rows():
    with BETA_FIXTURE.open() as fh:
        return list(csv.DictReader(fh))


def test_beta_fixture_holds_the_last_close_of_each_month_up_to_the_filing_date():
    # Synopsys's FY2021 10-K (accession 0000883241-21-000022) was filed on
    # 13 Dec 2021; only closes up to that day count, so December 2021 ends
    # with the 13 December close.
    rows = _beta_rows()
    assert len(rows) == 61 and rows[0]["month"] == "2016-12" and rows[-1]["month"] == "2021-12"
    assert rows[-1]["snps_date"] == rows[-1]["spy_date"] == "2021-12-13"
    for sym, col in (("SNPS", "snps"), ("SPY", "spy")):
        last = {}
        with (config.EXTRACT_DIR / "prices" / f"{sym}.csv").open() as fh:
            for r in csv.DictReader(fh):
                if r["date"] <= "2021-12-13":
                    last[r["date"][:7]] = (r["date"], r["close"])
        assert [(r[f"{col}_date"], r[f"{col}_close"]) for r in rows] == [last[r["month"]] for r in rows]


def test_synopsys_fy2021_beta_by_hand_from_61_month_end_closes(backtest):
    # 61 month-end closes, December 2016 to 13 December 2021, give 60 monthly
    # returns, January 2017 to December 2021. First one:
    #   SNPS 62.89 / 58.86 - 1 = +6.85%, SPY 227.53 / 223.53 - 1 = +1.79%.
    # Last one: SNPS 362.23 / 341.00 - 1 = +6.23%, SPY 466.57 / 455.56 - 1 = +2.42%.
    # Over the 60 months:
    #   mean return SNPS 3.3015%, SPY 1.3326%
    #   sum of (SNPS deviation x SPY deviation) = 0.131750
    #   sum of (SPY deviation)^2                = 0.117338
    #   covariance = 0.131750 / 59 = 0.002233; variance = 0.117338 / 59 = 0.001989
    #   beta = 0.131750 / 0.117338 = 1.123
    rows = _beta_rows()
    snps = [float(r["snps_close"]) for r in rows]
    spy = [float(r["spy_close"]) for r in rows]
    rs = [b / a - 1 for a, b in zip(snps, snps[1:])]
    rm = [b / a - 1 for a, b in zip(spy, spy[1:])]
    assert len(rs) == 60
    assert (round(rs[0], 4), round(rm[0], 4)) == (0.0685, 0.0179)
    assert (round(rs[-1], 4), round(rm[-1], 4)) == (0.0623, 0.0242)
    ms, mm = sum(rs) / 60, sum(rm) / 60
    assert (round(ms, 6), round(mm, 6)) == (0.033015, 0.013326)
    sxy = sum((x - ms) * (y - mm) for x, y in zip(rs, rm))
    syy = sum((y - mm) ** 2 for y in rm)
    assert (round(sxy, 6), round(syy, 6)) == (0.131750, 0.117338)
    assert (round(sxy / 59, 6), round(syy / 59, 6)) == (0.002233, 0.001989)
    beta = sxy / syy
    assert round(beta, 3) == 1.123

    # The backtest case uses this beta, from the daily closes in the warehouse.
    c = next(c for c in backtest["case_list"] if c["ticker"] == "SNPS" and c["fiscal_year"] == 2021)
    assert (c["filed"], c["accession"]) == ("2021-12-13", "0000883241-21-000022")
    assert c["assumptions"]["beta"] == pytest.approx(beta, rel=1e-12)
    assert c["beta_how"] == ("60 monthly returns of SNPS on SPY, 2017-01 to 2021-12: covariance "
                             "0.002233 / variance 0.001989 = 1.12")
    # And the WACC with it: 10-year yield 1.42% on 13 Dec 2021, debt $100m against
    # 153,438,336 shares x $362.23 = $55,580m of equity (debt weight 0.18%),
    # cost of debt 2.95%, tax rate 6.10%:
    #   cost of equity = 1.42% + 1.1228 x 5% = 7.03%
    #   WACC = 99.82% x 7.03% + 0.18% x 2.95% x (1 - 6.10%) = 7.03%
    assert c["weights"] == "market" and c["risk_free"] == pytest.approx(0.0142)
    assert c["assumptions"]["debt_weight"] == pytest.approx(100e6 / (100e6 + 153_438_336 * 362.2300109863281),
                                                            rel=1e-3)
    coe = 0.0142 + beta * 0.05
    w = c["assumptions"]["debt_weight"]
    assert c["wacc"] == pytest.approx((1 - w) * coe + w * c["assumptions"]["cost_of_debt"]
                                      * (1 - c["assumptions"]["tax_rate"]), rel=1e-9)
    assert round(c["wacc"], 4) == 0.0703
