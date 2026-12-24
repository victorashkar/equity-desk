"""The WACC inputs: beta from monthly closes, cost of debt, debt weight and the
working capital share, each worked out by hand on made-up figures, and Coca-
Cola's beta recomputed from the 61 month-end closes in
tests/fixtures/ko_spy_month_end_closes.csv."""

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from equity_desk import config
from equity_desk import valuation as val

FIXTURE = Path(__file__).parent / "fixtures" / "ko_spy_month_end_closes.csv"


# ---------------------------------------------------------------- beta

def _month_end_series(returns: list[float], start: float = 100.0) -> list[tuple[str, float]]:
    """One close on the 28th of each month from December 2020, compounding `returns`."""
    closes, c, d = [("2020-12-28", start)], start, date(2020, 12, 28)
    for r in returns:
        d = (d.replace(day=1) + timedelta(days=32)).replace(day=28)
        c *= 1 + r
        closes.append((d.isoformat(), c))
    return closes


def test_beta_of_a_made_up_stock_is_one_and_a_half():
    # Market returns repeat (2%, -1%, 3%, -2%) fifteen times: 60 months.
    # Stock returns = 1.5 x market + (0.5%, 0.5%, -0.5%, -0.5%), the extra part
    # unrelated to the market:  (3.5%, -1.0%, 4.0%, -3.5%).
    # Means: market (2 - 1 + 3 - 2) / 4 = 0.5%; stock (3.5 - 1 + 4 - 3.5) / 4 = 0.75%.
    # Deviations (points): market (1.5, -1.5, 2.5, -2.5), stock (2.75, -1.75, 3.25, -4.25).
    # Sum of products per block: 1.5 x 2.75 + 1.5 x 1.75 + 2.5 x 3.25 + 2.5 x 4.25
    #   = 4.125 + 2.625 + 8.125 + 10.625 = 25.5;  market squares 2.25 + 2.25 + 6.25 + 6.25 = 17.
    # Over 15 blocks: covariance 15 x 25.5 / 59 and variance 15 x 17 / 59 (points squared),
    # beta = 382.5 / 255 = 1.5.
    market = [0.02, -0.01, 0.03, -0.02] * 15
    stock = [0.035, -0.010, 0.040, -0.035] * 15
    b = val.estimate_beta(_month_end_series(stock), _month_end_series(market))
    assert len(b.months) == 60 and b.months[0] == "2021-01" and b.months[-1] == "2025-12"
    assert b.covariance == pytest.approx(15 * 25.5e-4 / 59, rel=1e-9)
    assert b.variance == pytest.approx(15 * 17e-4 / 59, rel=1e-9)
    assert b.value == pytest.approx(1.5, rel=1e-9)


def test_beta_uses_the_last_close_of_each_month_and_only_the_last_60_returns():
    market = [0.02, -0.01, 0.03, -0.02] * 15
    stock = [0.035, -0.010, 0.040, -0.035] * 15
    s, m = _month_end_series([0.5] + stock), _month_end_series([0.3] + market)
    # an earlier day in the last month does not count; the 28th is the month's last close
    s.insert(-1, (s[-1][0][:8] + "02", 1.0))
    m.insert(-1, (m[-1][0][:8] + "02", 1.0))
    b = val.estimate_beta(s, m)
    assert len(b.months) == 60 and b.value == pytest.approx(1.5, rel=1e-9)


def test_fewer_than_60_returns_gives_no_beta_and_the_default_says_why():
    market = [0.02, -0.01, 0.03, -0.02] * 14
    b = val.estimate_beta(_month_end_series(market), _month_end_series(market))
    assert b.value is None and len(b.months) == 56
    d = val.defaults_from_filings(_rows(), val.Market(ticker="TOY", beta=b))
    assert d["beta"].value == 1.0
    assert d["beta"].how == ("1, average market risk: only 56 monthly returns of TOY and SPY "
                             "are stored, 60 are needed")
    d = val.defaults_from_filings(_rows(), val.Market(ticker="TOY"))
    assert d["beta"].value == 1.0 and "no stored monthly closes of TOY" in d["beta"].how


def _fixture():
    with FIXTURE.open() as fh:
        return list(csv.DictReader(fh))


def test_fixture_holds_the_last_stored_close_of_each_month():
    rows = _fixture()
    assert len(rows) == 61 and rows[0]["month"] == "2021-12" and rows[-1]["month"] == "2026-12"
    for sym, col in (("KO", "ko"), ("SPY", "spy")):
        with (config.EXTRACT_DIR / "prices" / f"{sym}.csv").open() as fh:
            last = {}
            for r in csv.DictReader(fh):
                if r["close"] and r["date"] >= last.get(r["date"][:7], ("",))[0]:
                    last[r["date"][:7]] = (r["date"], r["close"])
        assert [(r[f"{col}_date"], r[f"{col}_close"]) for r in rows] == [last[r["month"]] for r in rows]


def test_coca_cola_beta_by_hand_from_61_month_end_closes(wh):
    # 61 month-end closes (December 2021 to 21 December 2026) give 60 monthly
    # returns. First one: KO 61.01 / 59.21 - 1 = +3.04%, SPY 449.91 / 474.96 - 1 = -5.27%.
    # Over the 60 months:
    #   mean return KO 0.8502%, SPY 0.8218%
    #   sum of (KO deviation x SPY deviation) = 0.028425
    #   sum of (SPY deviation)^2              = 0.119418
    #   covariance = 0.028425 / 59 = 0.000482; variance = 0.119418 / 59 = 0.002024
    #   beta = 0.000482 / 0.002024 = 0.028425 / 0.119418 = 0.238
    # Coca-Cola's monthly price moved about a quarter as much as the market's.
    rows = _fixture()
    ko = [float(r["ko_close"]) for r in rows]
    spy = [float(r["spy_close"]) for r in rows]
    rk = [b / a - 1 for a, b in zip(ko, ko[1:])]
    rs = [b / a - 1 for a, b in zip(spy, spy[1:])]
    assert len(rk) == 60
    assert round(rk[0], 4) == 0.0304 and round(rs[0], 4) == -0.0527
    mk, ms = sum(rk) / 60, sum(rs) / 60
    sxy = sum((x - mk) * (y - ms) for x, y in zip(rk, rs))
    syy = sum((y - ms) ** 2 for y in rs)
    assert (round(mk, 6), round(ms, 6)) == (0.008502, 0.008218)
    assert (round(sxy, 6), round(syy, 6)) == (0.028425, 0.119418)
    assert (round(sxy / 59, 6), round(syy / 59, 6)) == (0.000482, 0.002024)
    beta = sxy / syy
    assert round(beta, 3) == 0.238
    # the app's beta, from the daily closes in the warehouse
    d = val.company_inputs(wh, "KO").defaults["beta"]
    assert d.value == pytest.approx(beta, rel=1e-12)
    assert d.how == ("60 monthly returns of KO on SPY, 2022-01 to 2026-12: covariance 0.000482 / "
                     "variance 0.002024 = 0.24")


def test_companies_without_stored_closes_get_beta_one_with_the_reason(wh_unpriced):
    # NVDA's price file is removed in this warehouse (conftest.UNPRICED).
    d = val.company_inputs(wh_unpriced, "NVDA").defaults["beta"]
    assert d.value == 1.0
    assert d.how == "1, average market risk: no stored monthly closes of NVDA and SPY to estimate it from"


# ---------------------------------------------------------------- filing-based inputs

M = 1e6


def _rows():
    # Three made-up fiscal years, oldest first; amounts typed in USD m, stored in USD.
    base = dict(depreciation=10.0, capex=15.0, income_tax=20.0, pretax_income=100.0,
                operating_income=100.0, operating_cash_flow=90.0)
    rows = [
        dict(base, fiscal_year=2022, revenue=800.0, current_assets=300.0, cash=100.0,
             current_liabilities=150.0, short_term_debt=30.0, long_term_debt=170.0,
             interest_expense=9.0, equity=400.0),
        dict(base, fiscal_year=2023, revenue=900.0, current_assets=320.0, cash=110.0,
             current_liabilities=160.0, short_term_debt=40.0, long_term_debt=160.0,
             interest_expense=10.0, equity=420.0),
        dict(base, fiscal_year=2024, revenue=1300.0, current_assets=380.0, cash=120.0,
             current_liabilities=200.0, short_term_debt=50.0, long_term_debt=250.0,
             interest_expense=15.0, equity=450.0, revenue_cagr_3y=0.10),
    ]
    keep = ("fiscal_year", "revenue_cagr_3y")
    return [{k: (v if k in keep else v * M) for k, v in r.items()} for r in rows]


def test_working_capital_share_by_hand():
    # Non-cash working capital = (current assets - cash) - (current liabilities - short-term debt):
    #   2022: (300 - 100) - (150 - 30) = 200 - 120 = 80
    #   2023: (320 - 110) - (160 - 40) = 210 - 120 = 90
    #   2024: (380 - 120) - (200 - 50) = 260 - 150 = 110
    # Share of revenue over three years: (80 + 90 + 110) / (800 + 900 + 1300) = 280 / 3000 = 9.33%.
    d = val.defaults_from_filings(_rows())["working_capital_rate"]
    assert d.value == pytest.approx(280 / 3000, rel=1e-12)
    assert d.how.endswith("$280m / revenue $3,000m, FY2022-FY2024")


def test_working_capital_share_is_missing_not_zero_when_a_line_is_missing():
    rows = _rows()
    for r in rows:
        r["current_assets"] = None
    d = val.defaults_from_filings(rows)["working_capital_rate"]
    assert d.value is None and d.how.startswith("not available: the filings lack current assets")


def test_cost_of_debt_by_hand():
    # Total debt FY2023 160 + 40 = 200, FY2024 250 + 50 = 300, average 250.
    # Interest expense FY2024 15: 15 / 250 = 6%.
    d = val.defaults_from_filings(_rows())["cost_of_debt"]
    assert d.value == pytest.approx(0.06, rel=1e-12)
    assert d.how == "interest expense $15m / average debt $250m (FY2023 $200m, FY2024 $300m), FY2024"


def test_cost_of_debt_falls_back_to_treasury_plus_the_stated_spread():
    rows = _rows()
    rows[-1]["interest_expense"] = None
    d = val.defaults_from_filings(rows, val.Market(risk_free=0.045))["cost_of_debt"]
    assert d.value == pytest.approx(0.045 + 0.015, abs=1e-15)
    assert d.how.startswith("interest expense not tagged in FY2024, so 10-year Treasury 4.50% + 1.50%")
    # with no yield either, there is no default at all
    d = val.defaults_from_filings(rows)["cost_of_debt"]
    assert d.value is None and d.how.startswith("not available")


def test_debt_weight_market_and_book():
    # Market: 20m shares x $35 = 700 of equity; debt 300; 300 / (300 + 700) = 30%.
    m = val.Market(price=35.0, price_date="2025-03-01", shares=20.0 * M)
    d = val.defaults_from_filings(_rows(), m)["debt_weight"]
    assert d.value == pytest.approx(0.30, rel=1e-12) and "market value of equity" in d.how
    # No price: book equity 450; 300 / (300 + 450) = 40%, and the line says so.
    d = val.defaults_from_filings(_rows())["debt_weight"]
    assert d.value == pytest.approx(0.40, rel=1e-12)
    assert d.how == "no stored price, so book values: debt $300m / (debt + book equity $450m), FY2024"
    # Negative book equity and no price: no weight, never a zero.
    rows = _rows()
    rows[-1]["equity"] = -50.0 * M
    d = val.defaults_from_filings(rows)["debt_weight"]
    assert d.value is None and "book equity is negative" in d.how


def test_toy_company_inputs_give_the_closed_form_wacc():
    # With beta 0.8 and premium 5%, Treasury 4%: cost of equity 4% + 0.8 x 5% = 8%.
    # Tax 20 / 100 = 20%; cost of debt 6% x (1 - 20%) = 4.8% after tax.
    # Market debt weight 30%: WACC = 70% x 8% + 30% x 4.8% = 5.6% + 1.44% = 7.04%.
    market = [0.02, -0.01, 0.03, -0.02] * 15
    stock = [0.8 * x for x in market]
    b = val.estimate_beta(_month_end_series(stock), _month_end_series(market))
    m = val.Market(ticker="TOY", risk_free=0.04, price=35.0, price_date="2025-03-01",
                   shares=20.0 * M, beta=b)
    d = val.defaults_from_filings(_rows(), m)
    vals = {k: x.value for k, x in d.items()}
    a = val.Assumptions(risk_free=0.04, **vals)
    assert a.beta == pytest.approx(0.8, rel=1e-9)
    assert a.wacc == pytest.approx(0.0704, rel=1e-9)
