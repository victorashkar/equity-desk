"""The DCF and residual income cards show the date of the 10-year yield they
discount with and mark it stale when it is more than 10 business days older
than the latest stored close."""

from __future__ import annotations

import dataclasses

import duckdb
import pytest

from equity_desk import valuation as val


# -- a fixture curve --------------------------------------------------------
def fixture_warehouse(close_date: str):
    """Two curve rows (the later one is used) and closes of a stock, an ETF and
    a crypto pair; only the stock and ETF closes count for the age."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw")
    con.execute("CREATE TABLE raw.treasury_yields (date DATE, tenor VARCHAR, yield_pct DOUBLE)")
    con.execute("INSERT INTO raw.treasury_yields VALUES ('2026-11-30', '10 Yr', 4.10), "
                "('2026-12-01', '10 Yr', 4.15), ('2026-12-01', '30 Yr', 4.60)")
    con.execute("CREATE TABLE raw.prices (symbol VARCHAR, asset_class VARCHAR, date DATE, "
                "close DOUBLE)")
    con.execute("INSERT INTO raw.prices VALUES ('KO', 'stock', '2026-12-10', 70.0), "
                "('SPY', 'etf', ?, 600.0), ('BTCUSDT', 'crypto', '2026-12-20', 90000.0)",
                [close_date])
    return con


# Counted by hand on the December 2026 calendar: after Tuesday 1 December come
# Wed 2, Thu 3, Fri 4 (3), Mon 7 to Fri 11 (8), Mon 14 (9), Tue 15 (10) and
# Wed 16 (11). Saturday 5 and Sunday 6 do not count.
@pytest.mark.parametrize("close_date, age, stale", [("2026-12-15", 10, False),
                                                    ("2026-12-16", 11, True)])
def test_fixture_curve_date_and_stale_flag_at_10_and_11_business_days(close_date, age, stale):
    con = fixture_warehouse(close_date)
    assert val.risk_free_rate(con) == (pytest.approx(0.0415), "2026-12-01")
    # The crypto candle of Sunday 20 December is not a close of the market.
    assert val.latest_close_date(con) == close_date
    assert val.business_days_between("2026-12-01", close_date) == age
    text, flag = val.risk_free_note(0.0415, "2026-12-01", close_date)
    assert flag is stale
    assert text.startswith("Risk-free rate: 10-year Treasury par yield 4.15% of 2026-12-01")
    if stale:
        assert ("Stale: 11 business days older than the latest stored close of 2026-12-16 "
                "(the limit is 10)") in text
    else:
        assert text.endswith("10 business days before the latest stored close of 2026-12-15.")


def test_weekends_and_holidays_do_not_count():
    # Friday 4 December to Monday 7 December is one business day.
    assert val.business_days_between("2026-12-04", "2026-12-07") == 1
    assert val.business_days_between("2026-12-04", "2026-12-04") == 0
    # Wednesday 25 November to Friday 27 November skips Thanksgiving.
    assert val.business_days_between("2026-11-25", "2026-11-27") == 1


# -- the cards --------------------------------------------------------------
def test_dcf_card_shows_the_yield_date_and_marks_it_stale(wh):
    from equity_desk.views.dcf import dcf_panel
    inputs = val.company_inputs(wh, "KO")
    fresh = str(dcf_panel(inputs, {}))
    assert ("10-year Treasury par yield 5.02% of 2026-12-21, 2 business days before the "
            "latest stored close of 2026-12-23.") in fresh
    assert "Stale" not in fresh
    # The same company with closes stored to 2027-01-07: 11 business days
    # (Christmas and New Year's Day are bond market holidays).
    late = dataclasses.replace(inputs, latest_close_date="2027-01-07")
    assert late.risk_free_age == 11 and late.risk_free_stale
    panel = dcf_panel(late, {})
    alert = next(c for c in panel.children if getattr(c, "id", None) == "dcf-risk-free")
    assert type(alert).__name__ == "Alert" and alert.color == "warning"
    assert "Stale: 11 business days older than the latest stored close of 2027-01-07" in str(alert)


def test_residual_income_card_shows_the_yield_date_and_marks_it_stale(wh):
    from equity_desk.views.residual import ri_panel
    inputs = val.company_inputs(wh, "JPM")
    assert "par yield 5.02% of 2026-12-21, 2 business days before" in str(ri_panel(inputs, {}))
    late = dataclasses.replace(inputs, latest_close_date="2026-12-22")
    assert "1 business day before the latest stored close of 2026-12-22" in str(ri_panel(late, {}))
    stale = dataclasses.replace(inputs, latest_close_date="2027-01-07")
    assert "Stale: 11 business days older" in str(ri_panel(stale, {}))
