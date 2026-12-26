"""The US government securities market's holiday calendar.

The Treasury publishes a par yield curve on every day the bond market is open,
and the bond market follows the holiday recommendations of SIFMA (the
Securities Industry and Financial Markets Association). Its recommended full
closes are made by stated rules:

  New Year's Day     1 January; on a Sunday the Monday after; on a Saturday
                     not moved (31 December stays open)
  Martin Luther King third Monday of January
  Presidents' Day    third Monday of February
  Good Friday        two days before Easter Sunday (Gregorian computus)
  Memorial Day       last Monday of May
  Juneteenth         19 June, from 2022; Saturday to Friday, Sunday to Monday
  Independence Day   4 July; Saturday to Friday, Sunday to Monday
  Labor Day          first Monday of September
  Columbus Day       second Monday of October
  Veterans Day       11 November; on a Sunday the Monday after; on a
                     Saturday not moved (10 November stays open)
  Thanksgiving       fourth Thursday of November
  Christmas Day      25 December; Saturday to Friday, Sunday to Monday

and the exceptions SIFMA announced:

  Good Friday 2021, 2023 and 2026 fell on the day of the monthly jobs report,
  and SIFMA recommended an early close (noon) instead of a full close; the
  Treasury published a curve on each of those days.
  Wednesday 5 December 2018, the national day of mourning for President
  George H. W. Bush, was a full close. (The day of mourning for President
  Carter, 9 January 2025, was an early close, so it stays a business day.)

A business day is a Monday to Friday that is not one of these holidays. The
stock market keeps a different calendar (NYSE opens on Columbus and Veterans
Day and closes on every Good Friday), which is why the price gap check in
prices.py allows one missing business day.
"""

from __future__ import annotations

from datetime import date, timedelta

FIRST_YEAR = 2017      # the first year of Treasury curves the project stores
JUNETEENTH_FROM = 2022  # SIFMA's first full close for Juneteenth

# Good Fridays with an early close instead of a full close (jobs report day).
GOOD_FRIDAY_OPEN = {2021, 2023, 2026}
# Full closes outside the rules, with the reason.
SPECIAL_CLOSES = {date(2018, 12, 5): "National day of mourning (George H. W. Bush)"}


def easter(year: int) -> date:
    """Easter Sunday of the Gregorian calendar (the anonymous Gregorian
    algorithm, also called Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """The nth (1-based) given weekday (Monday 0) of a month; n = -1 is the last."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day: date, saturday_to_friday: bool = True) -> date | None:
    """The weekday a fixed-date holiday is kept on, or None when it is not
    moved off a Saturday."""
    if day.weekday() == 6:
        return day + timedelta(days=1)
    if day.weekday() == 5:
        return day - timedelta(days=1) if saturday_to_friday else None
    return day


def holidays_of(year: int) -> dict[date, str]:
    """The bond market's full closes of one year, date -> name."""
    out: dict[date, str] = {}

    def add(day: date | None, name: str) -> None:
        if day is not None:
            out[day] = name

    add(_observed(date(year, 1, 1), saturday_to_friday=False), "New Year's Day")
    add(nth_weekday(year, 1, 0, 3), "Martin Luther King Jr. Day")
    add(nth_weekday(year, 2, 0, 3), "Presidents' Day")
    if year not in GOOD_FRIDAY_OPEN:
        add(easter(year) - timedelta(days=2), "Good Friday")
    add(nth_weekday(year, 5, 0, -1), "Memorial Day")
    if year >= JUNETEENTH_FROM:
        add(_observed(date(year, 6, 19)), "Juneteenth")
    add(_observed(date(year, 7, 4)), "Independence Day")
    add(nth_weekday(year, 9, 0, 1), "Labor Day")
    add(nth_weekday(year, 10, 0, 2), "Columbus Day")
    add(_observed(date(year, 11, 11), saturday_to_friday=False), "Veterans Day")
    add(nth_weekday(year, 11, 3, 4), "Thanksgiving Day")
    add(_observed(date(year, 12, 25)), "Christmas Day")
    out.update({d: n for d, n in SPECIAL_CLOSES.items() if d.year == year})
    return dict(sorted(out.items()))


def holidays(as_of: str | date | None = None) -> dict[date, str]:
    """Every full close from FIRST_YEAR to the year of `as_of` (the run
    date, today when not given)."""
    last = (date.fromisoformat(as_of) if isinstance(as_of, str) else as_of or date.today()).year
    out: dict[date, str] = {}
    for y in range(FIRST_YEAR, last + 1):
        out.update(holidays_of(y))
    return out


_CACHE: dict[int, frozenset[date]] = {}


def _closed(year: int) -> frozenset[date]:
    if year not in _CACHE:
        _CACHE[year] = frozenset(holidays_of(year))
    return _CACHE[year]


def _day(d: str | date) -> date:
    return date.fromisoformat(d) if isinstance(d, str) else d


def is_business_day(d: str | date) -> bool:
    """Monday to Friday and not a bond market holiday."""
    d = _day(d)
    return d.weekday() < 5 and d not in _closed(d.year)


def business_days_between(earlier: str | date, later: str | date) -> int:
    """Business days d with earlier < d <= later: from Friday 20 November 2026
    to Monday 7 December 2026 is 10 (Thanksgiving, 26 November, is skipped)."""
    d, end = _day(earlier), _day(later)
    n = 0
    while d < end:
        d += timedelta(days=1)
        n += is_business_day(d)
    return n
