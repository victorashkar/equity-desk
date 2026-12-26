"""The bond market holiday calendar (bond_calendar.py), checked against dates
typed by hand from SIFMA's holiday recommendations and against the dates the
Treasury published a par yield curve."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from equity_desk import bond_calendar as bc
from equity_desk.prices import check_series

# SIFMA's recommended full closes, typed by hand, one line a year. The 2026
# line was read from SIFMA's holiday schedule page; 2017 to 2025 were typed
# from the rules and SIFMA's announced exceptions and agree day for day with
# the dates the Treasury published no curve (the test below); the 2027 line
# follows the rules only, since the 2027 tab of SIFMA's page could not be read
# here (its only 2027 row seen, Friday 1 January, matches). Observed
# days of weekend holidays: Independence Day 2020 (Sat -> Fri 3 July) and 2021
# (Sun -> Mon 5 July), Christmas 2021 (Sat -> Fri 24 Dec) and 2022 (Sun -> Mon
# 26 Dec), Veterans Day 2018 (Sun -> Mon 12 Nov), Juneteenth 2022 (Sun -> Mon
# 20 June), New Year's Day 2017 and 2023 (Sun -> Mon 2 Jan), Independence Day
# 2026 (Sat -> Fri 3 July), and in 2027 Juneteenth (Sat -> Fri 18 June),
# Independence Day (Sun -> Mon 5 July) and Christmas (Sat -> Fri 24 Dec).
# Not moved off a Saturday: New Year's Day 2022 (31 Dec 2021 open) and
# Veterans Day 2017 and 2023 (10 November open). Juneteenth only from 2022.
# Good Friday 2021, 2023 and 2026 were early closes (jobs report day), and
# 5 December 2018 (President George H. W. Bush) a full close.
SIFMA = {
    2017: "01-02 01-16 02-20 04-14 05-29 07-04 09-04 10-09 11-23 12-25",
    2018: "01-01 01-15 02-19 03-30 05-28 07-04 09-03 10-08 11-12 11-22 12-05 12-25",
    2019: "01-01 01-21 02-18 04-19 05-27 07-04 09-02 10-14 11-11 11-28 12-25",
    2020: "01-01 01-20 02-17 04-10 05-25 07-03 09-07 10-12 11-11 11-26 12-25",
    2021: "01-01 01-18 02-15 05-31 07-05 09-06 10-11 11-11 11-25 12-24",
    2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 10-10 11-11 11-24 12-26",
    2023: "01-02 01-16 02-20 05-29 06-19 07-04 09-04 10-09 11-23 12-25",
    2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 10-14 11-11 11-28 12-25",
    2025: "01-01 01-20 02-17 04-18 05-26 06-19 07-04 09-01 10-13 11-11 11-27 12-25",
    2026: "01-01 01-19 02-16 05-25 06-19 07-03 09-07 10-12 11-11 11-26 12-25",
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 10-11 11-11 11-25 12-24",
}


def typed(year: int) -> list[date]:
    return [date(year, int(md[:2]), int(md[3:])) for md in SIFMA[year].split()]


@pytest.mark.parametrize("year", sorted(SIFMA))
def test_every_holiday_matches_the_sifma_schedule(year):
    assert list(bc.holidays_of(year)) == typed(year)


def test_the_list_runs_from_2017_to_the_year_of_the_run_date():
    listed = bc.holidays("2027-03-01")
    assert list(listed) == [d for y in range(2017, 2028) for d in typed(y)]
    assert min(listed) == date(2017, 1, 2) and max(listed) == date(2027, 12, 24)
    assert max(bc.holidays("2026-12-26")) == date(2026, 12, 25)
    assert listed[date(2022, 6, 20)] == "Juneteenth"
    assert listed[date(2018, 12, 5)].startswith("National day of mourning")


def test_rules_on_their_own():
    # Easter Sundays from published tables.
    assert [bc.easter(y) for y in (2017, 2021, 2024, 2025, 2027)] == [
        date(2017, 4, 16), date(2021, 4, 4), date(2024, 3, 31), date(2025, 4, 20), date(2027, 3, 28)]
    assert bc.nth_weekday(2026, 11, 3, 4) == date(2026, 11, 26)    # 4th Thursday
    assert bc.nth_weekday(2026, 5, 0, -1) == date(2026, 5, 25)     # last Monday
    assert bc.nth_weekday(2027, 12, 4, -1) == date(2027, 12, 31)   # last Friday, December
    # Juneteenth 2021 (Saturday 19 June, observed Friday 18 June by the federal
    # government) was a normal trading day for bonds.
    assert bc.is_business_day("2021-06-18")


def test_every_stored_treasury_curve_date_is_a_business_day(wh):
    """The warehouse holds the Treasury curves of 2017 to 2026: every date with
    a curve is a business day, and every business day up to the last curve
    has one, so the calendar and the Treasury agree day for day."""
    dates = {d for (d,) in wh.execute("SELECT DISTINCT date FROM raw.treasury_yields").fetchall()}
    assert min(dates) == date(2017, 1, 3) and max(dates) == date(2026, 12, 21)
    assert [d for d in dates if not bc.is_business_day(d)] == []
    d, missing = min(dates), []
    while d <= max(dates):
        if bc.is_business_day(d) and d not in dates:
            missing.append(d)
        d += timedelta(days=1)
    assert missing == []
    assert len(dates) == bc.business_days_between("2017-01-02", "2026-12-21") == 2492


# -- the stale flag across Thanksgiving and Christmas ------------------------
# Thanksgiving: after Friday 20 November 2026 come Mon 23, Tue 24, Wed 25 (3),
# Thursday 26 is Thanksgiving, Fri 27 (4), Mon 30 Nov to Fri 4 Dec (9), Mon 7
# (10) and Tue 8 (11). Christmas: after Monday 21 December come Tue 22, Wed 23,
# Thu 24 (3), Friday 25 is Christmas, Mon 28 to Thu 31 (7), Friday 1 January
# is New Year's Day, Mon 4, Tue 5, Wed 6 (10) and Thu 7 (11). Counting Monday
# to Friday only would make each one a day staler.
@pytest.mark.parametrize("curve, close, age, stale", [
    ("2026-11-20", "2026-12-07", 10, False), ("2026-11-20", "2026-12-08", 11, True),
    ("2026-12-21", "2027-01-06", 10, False), ("2026-12-21", "2027-01-07", 11, True)])
def test_stale_flag_at_10_and_11_business_days_across_holidays(curve, close, age, stale):
    from equity_desk import valuation as val
    assert val.business_days_between(curve, close) == age
    text, flag = val.risk_free_note(0.0502, curve, close)
    assert flag is stale
    if stale:
        assert f"Stale: 11 business days older than the latest stored close of {close}" in text
    else:
        assert text.endswith(f"10 business days before the latest stored close of {close}.")


def test_fixture_curve_across_christmas_on_the_cards(wh):
    """The fixture warehouse's curve is of Monday 21 December 2026."""
    import dataclasses

    from equity_desk import valuation as val
    inputs = val.company_inputs(wh, "KO")
    assert inputs.risk_free_date == "2026-12-21"
    fresh = dataclasses.replace(inputs, latest_close_date="2027-01-06")
    late = dataclasses.replace(inputs, latest_close_date="2027-01-07")
    assert (fresh.risk_free_age, fresh.risk_free_stale) == (10, False)
    assert (late.risk_free_age, late.risk_free_stale) == (11, True)


# -- the price gap check ------------------------------------------------------
def frame(rows):
    """Small hand-made stock series (synthetic, for unit tests only)."""
    df = pd.DataFrame(rows, columns=["date", "close"])
    df["date"] = pd.to_datetime(df["date"])
    df.insert(0, "symbol", "TOY")
    df["asset_class"] = "stock"
    return df


def gaps(rows):
    return [(i.date, i.detail) for i in check_series(frame(rows)) if i.kind == "gap"]


def test_a_holiday_is_not_a_gap():
    # Wednesday 25 November 2026 to Monday 30 November: 5 calendar days, which
    # the old 4-day rule flagged. Thanksgiving is a holiday, so only Friday 27
    # (an early close) is missing: one business day, allowed.
    assert gaps([("2026-11-25", 10), ("2026-11-30", 10)]) == []
    # Thursday 24 December 2026 to Monday 4 January 2027 with every trading day
    # stored in between: Christmas and New Year's Day are not gaps.
    days = ["2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"]
    assert gaps([(d, 10) for d in days]) == []
    # The stock market opens on Columbus Day (a bond holiday): a row on it is
    # fine, and so is the next row.
    assert gaps([("2026-10-09", 10), ("2026-10-12", 10), ("2026-10-13", 10)]) == []


def test_two_missing_business_days_are_a_gap():
    # Monday 7 December to Thursday 10 December 2026: Tuesday and Wednesday
    # missing. Only 3 calendar days, which the old rule let through.
    assert gaps([("2026-12-07", 10), ("2026-12-10", 10)]) == [
        ("2026-12-10", "2 business days missing since 2026-12-07")]
    # Wednesday 23 December 2026 to Tuesday 29 December: Thursday 24 and
    # Monday 28 missing; Christmas is not counted.
    assert gaps([("2026-12-23", 10), ("2026-12-29", 10)]) == [
        ("2026-12-29", "2 business days missing since 2026-12-23")]


def test_no_stored_stock_or_etf_series_has_a_gap(wh):
    """On the stored closes the only missing business days are the stock
    exchange's own closes (Good Friday 2021, 2023 and 2026, 9 January 2025),
    one day each, so no series is flagged."""
    rows = wh.execute("SELECT symbol, date FROM raw.prices WHERE asset_class IN ('stock', 'etf') "
                      "ORDER BY symbol, date").fetchall()
    one_missing, prev = set(), {}
    for symbol, d in rows:
        p = prev.get(symbol)
        if p is not None:
            missing = bc.business_days_between(p, d - timedelta(days=1))
            assert missing <= 1, (symbol, d)
            if missing:
                one_missing.add(d - timedelta(days=1 if d.weekday() else 3))
        prev[symbol] = d
    assert one_missing == {date(2021, 4, 2), date(2023, 4, 7), date(2025, 1, 9), date(2026, 4, 3)}
