"""The Rates card: the stored Treasury curve behind the discount rate.

The raw Treasury files (data/extract/treasury/yield_curve_<year>.csv) are
read here with the csv module, not through the warehouse, and every yield
the two charts plot is looked up in them. The month ends are worked out here
day by day with bond_calendar.is_business_day, and three inverted-curve dates
are checked by hand against the files' own rows (quoted in the comments).
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from equity_desk import bond_calendar, config, queries
from equity_desk import valuation as val
from equity_desk.views import rates as rv
from equity_desk.views.compare import motion_ms
from equity_desk.views.dcf import dcf_live_text

TREASURY = config.EXTRACT_DIR / "treasury"


@pytest.fixture(scope="module")
def raw() -> dict[str, dict[str, float]]:
    """{ISO date: {column: yield}} from every committed Treasury CSV; an
    empty cell (a tenor not yet issued) is left out."""
    out = {}
    for p in sorted(TREASURY.glob("yield_curve_*.csv")):
        with p.open(newline="") as fh:
            for rec in csv.DictReader(fh):
                d = datetime.strptime(rec.pop("Date"), "%m/%d/%Y").date().isoformat()
                out[d] = {k: float(v) for k, v in rec.items() if v}
    return out


def as_browser(fig) -> dict:
    return json.loads(fig.to_json())


@pytest.fixture(scope="module")
def ko(wh):
    return val.company_inputs(wh, "KO")


@pytest.fixture(scope="module")
def aapl(wh):
    return val.company_inputs(wh, "AAPL")


# ------------------------------------------------------------------ every plotted yield against the CSV

@pytest.mark.parametrize("ticker,earlier", [("KO", 1), ("AAPL", 3), ("AAPL", 5), ("MSFT", 1)])
def test_every_curve_point_equals_its_csv_row(wh, raw, ticker, earlier):
    inputs = val.company_inputs(wh, ticker)
    _, curve, _ = rv.rates_block(wh, inputs, {}, earlier)
    fig = as_browser(curve)
    curves = [t for t in fig["data"] if t["name"] != "10-year yield in the cost of equity"]
    assert len(curves) == 3
    names = {}
    years = {n: y for n, y, _ in queries.TENORS}
    for t in curves:
        label, day = t["name"].rsplit(", ", 1)
        names[label] = day
        row = raw[day]
        # Every tenor the file has that day is drawn, shortest first, and nothing else.
        assert [c[0] for c in t["customdata"]] == sorted(row, key=years.get)
        for x, y, (tenor,) in zip(t["x"], t["y"], t["customdata"]):
            assert y == row[tenor], (day, tenor)
            assert x == round(years[tenor], 4)
    # The DCF's curve is the date of its 10-year yield; the earlier and the
    # 10-K curves are the latest file row on or before the date asked.
    assert names["Date the DCF uses"] == inputs.risk_free_date
    asked_earlier = date.fromisoformat(inputs.risk_free_date).replace(
        year=int(inputs.risk_free_date[:4]) - earlier).isoformat()
    filed = queries.latest_10k(wh, ticker)[0]
    for label, asked in ((f"{earlier} year{'s' if earlier > 1 else ''} earlier", asked_earlier),
                         ("10-K filing date", filed)):
        assert names[label] == max(d for d in raw if d <= asked), label
    # The marked point is the 10-year yield the cost of equity uses.
    (mark,) = [t for t in fig["data"] if t["name"] == "10-year yield in the cost of equity"]
    assert mark["x"] == [10.0] and mark["y"] == [raw[inputs.risk_free_date]["10 Yr"]]
    assert mark["y"][0] / 100 == inputs.risk_free


def test_every_history_point_equals_its_csv_row(wh, raw, aapl):
    _, _, hist = rv.rates_block(wh, aapl, {}, 1)
    fig = as_browser(hist)
    by_name = {t["name"]: t for t in fig["data"]}
    ten, two, spread = (by_name["10-year"], by_name["2-year"],
                        by_name["Spread, 10-year minus 2-year"])
    assert ten["x"] == two["x"] == spread["x"]
    assert len(ten["x"]) == 120          # January 2017 to December 2026
    for i, d in enumerate(ten["x"]):
        assert ten["y"][i] == raw[d]["10 Yr"]
        assert two["y"][i] == raw[d]["2 Yr"]
        assert spread["y"][i] == round(raw[d]["10 Yr"] - raw[d]["2 Yr"], 2)


# ------------------------------------------------------------------ month ends by bond_calendar

def last_business_day(year: int, month: int) -> date:
    d = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    while not bond_calendar.is_business_day(d):
        d -= timedelta(days=1)
    return d


def test_month_ends_are_the_last_business_day_of_each_month(wh, raw):
    months = queries.month_end_yields(wh)
    last_stored = max(raw)
    assert [m.month for m in months][:2] == ["2017-01", "2017-02"] and months[-1].month == "2026-12"
    for m in months:
        y, mo = map(int, m.month.split("-"))
        end = last_business_day(y, mo)
        assert m.business_end == end.isoformat()
        assert bond_calendar.is_business_day(m.date)
        if end.isoformat() <= last_stored:
            assert m.complete and m.date == m.business_end, m
        else:
            # December 2026 is still running: its latest stored curve, 21 December.
            assert not m.complete and m.date == last_stored == "2026-12-21"
            assert m.business_end == "2026-12-31"
    assert sum(not m.complete for m in months) == 1


def test_a_month_ending_on_a_holiday_takes_the_business_day_before():
    # Worked by hand: Monday 31 May 2021 was Memorial Day, so May 2021 ends
    # on Friday 28 May. The file's row: 05/28/2021 ... 2 Yr 0.14 ... 10 Yr
    # 1.58, a spread of 1.44 points. Counting Monday to Friday alone would
    # pick 31 May, a day with no curve.
    assert not bond_calendar.is_business_day("2021-05-31")
    assert last_business_day(2021, 5) == date(2021, 5, 28)


def test_may_2021_month_end_row(wh):
    m = next(m for m in queries.month_end_yields(wh) if m.month == "2021-05")
    assert (m.date, m.ten_year, m.two_year, m.spread) == ("2021-05-28", 1.58, 0.14, 1.44)
    # Thanksgiving does not end a month, but Christmas 2020 was a Friday:
    # December 2020 still ends on Thursday 31 December.
    d = next(m for m in queries.month_end_yields(wh) if m.month == "2020-12")
    assert d.date == "2020-12-31"


# ------------------------------------------------------------------ inverted curves by hand

# Three inverted dates, with the file's own 2-year and 10-year yields:
#   08/28/2019  2 Yr 1.50, 10 Yr 1.47  ->  -0.03 points
#   04/01/2022  2 Yr 2.44, 10 Yr 2.39  ->  -0.05 points
#   07/03/2023  2 Yr 4.94, 10 Yr 3.86  ->  -1.08 points (the deepest stored)
HAND_INVERTED = {"2019-08-28": (1.50, 1.47, -0.03), "2022-04-01": (2.44, 2.39, -0.05),
                 "2023-07-03": (4.94, 3.86, -1.08)}
# The edges of the long inversion: 07/05/2022 2 Yr 2.82, 10 Yr 2.82 (flat,
# not inverted), 07/06/2022 2.97 and 2.93 (inverted); 08/26/2024 3.91 and
# 3.82 (inverted), 08/27/2024 3.83 and 3.83 (flat).
EDGES = {"2022-07-05": False, "2022-07-06": True, "2024-08-26": True, "2024-08-27": False}


def test_three_inverted_dates_by_hand(wh, raw):
    stretches = queries.inverted_stretches(wh)
    for day, (two, ten, spread) in HAND_INVERTED.items():
        assert (raw[day]["2 Yr"], raw[day]["10 Yr"]) == (two, ten)
        assert round(ten - two, 2) == spread < 0
        assert any(s.first_day <= day <= s.last_day for s in stretches), day
    for day, inverted in EDGES.items():
        assert (raw[day]["10 Yr"] < raw[day]["2 Yr"]) is inverted
        assert any(s.first_day <= day <= s.last_day for s in stretches) is inverted
    long = next(s for s in stretches if s.first_day == "2022-07-06")
    assert (long.last_day, long.deepest, long.deepest_day) == ("2024-08-26", -1.08, "2023-07-03")


def test_stretches_are_every_inverted_business_day_of_the_files(wh, raw):
    """Recomputed from the CSV rows: the inverted days, grouped into runs of
    consecutive stored days."""
    days = sorted(raw)
    runs, cur = [], []
    for d in days:
        if raw[d]["10 Yr"] < raw[d]["2 Yr"]:
            cur.append(d)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    got = queries.inverted_stretches(wh)
    assert [(s.first_day, s.last_day, s.days) for s in got] == [(r[0], r[-1], len(r)) for r in runs]
    assert sum(s.days for s in got) == 544 and len(got) == 5


def test_inverted_stretches_are_shaded(wh, aapl):
    _, _, hist = rv.rates_block(wh, aapl, {}, 1)
    shapes = as_browser(hist)["layout"]["shapes"]
    stretches = queries.inverted_stretches(wh)
    # One rectangle per stretch on each of the two panels.
    assert len(shapes) == 2 * len(stretches)
    starts = sorted({s["x0"][:10] for s in shapes})
    assert starts == [s.first_day for s in stretches]


# ------------------------------------------------------------------ the value at each month end

@pytest.mark.parametrize("month", ["2020-07", "2023-10", "2026-12"])
def test_value_at_a_month_end_equals_a_full_dcf_run(wh, raw, aapl, month):
    """At three month ends (the lowest 10-year, 0.55% on 2020-07-31; 2023-10-31;
    and the latest, 2026-12-21) the plotted value equals the whole DCF run
    as the card runs it, on inputs whose 10-year yield is that day's file
    row: the live region's sentence and valuation.dcf."""
    _, _, hist = rv.rates_block(wh, aapl, {}, 1)
    fig = as_browser(hist)
    trace = next(t for t in fig["data"] if t["name"] == "DCF value per share of AAPL")
    m = next(m for m in queries.month_end_yields(wh) if m.month == month)
    i = trace["x"].index(m.date)
    rf = raw[m.date]["10 Yr"] / 100
    at = replace(aapl, risk_free=rf, risk_free_date=m.date)
    full = val.dcf(at.base, at.assumptions({}))
    assert trace["y"][i] == pytest.approx(full.per_share, rel=1e-12)
    live = dcf_live_text(at, {})
    assert f"${full.per_share:,.2f} per share" in live
    assert trace["customdata"][i] == [f"WACC {full.discount_rate * 100:.2f}%"]
    # The WACC by hand from the defaults: only the risk-free rate differs.
    a = at.assumptions({})
    ke = rf + a.beta * a.equity_risk_premium
    wacc = (1 - a.debt_weight) * ke + a.debt_weight * a.cost_of_debt * (1 - a.tax_rate)
    assert full.discount_rate == pytest.approx(wacc, abs=1e-15)


def test_the_latest_month_is_the_cards_own_value(wh, aapl):
    values = rv.history_values(aapl, {}, queries.month_end_yields(wh))
    base = val.dcf(aapl.base, aapl.assumptions({})).per_share
    assert values[-1].per_share == base             # 2026-12-21 is the DCF's own date


def test_gaps_where_the_wacc_is_not_above_terminal_growth(wh, ko):
    """Coca-Cola's beta of 0.24 puts its WACC below the 2.5% terminal growth
    at the lowest yields: those month ends are gaps, never zero."""
    months = queries.month_end_yields(wh)
    values = rv.history_values(ko, {}, months)
    a = ko.assumptions({})
    for m, v in zip(months, values):
        assert (v.per_share is None) == (v.wacc <= a.terminal_growth)
        if v.per_share is None:
            assert "must be above terminal growth" in v.reason
    gaps = sum(v.per_share is None for v in values)
    assert gaps == 13
    text = rv.history_sentence(months, values, a.terminal_growth)
    assert "At 13 month ends the WACC is not above terminal growth" in text


def test_sliders_move_the_history_value(wh, aapl):
    """Everything else is held at the sliders: a 6% equity premium lowers
    every value, and the yields do not move."""
    months = queries.month_end_yields(wh)
    base = rv.history_values(aapl, {}, months)
    moved = rv.history_values(aapl, {"equity_risk_premium": 0.06}, months)
    assert all(b.per_share > m.per_share for b, m in zip(base, moved))


# ------------------------------------------------------------------ the 10-year label, stale flag, motion

def test_marker_label_has_the_date_and_the_stale_flag(wh, aapl):
    _, curve, _ = rv.rates_block(wh, aapl, {}, 1)
    (note,) = curve.layout.annotations
    assert note.text == "10-year 5.02%<br>2026-12-21, current"
    mark = curve.data[-1]
    assert mark.hovertemplate.endswith("current: 2 business days before the latest close"
                                       "<extra></extra>")
    # 22, 23, 24, 28 to 31 December, 4 to 7 January: Christmas and New
    # Year's Day skipped, Thursday 7 January 2027 is 11 business days later.
    stale = replace(aapl, latest_close_date="2027-01-07")
    _, curve, _ = rv.rates_block(wh, stale, {}, 1)
    assert curve.layout.annotations[0].text == "10-year 5.02%<br>2026-12-21, stale"
    assert "stale: 11 business days before the latest close" in curve.data[-1].hovertemplate


def test_transition_is_the_design_systems_and_none_under_reduced_motion(wh, aapl):
    for fig in rv.rates_block(wh, aapl, {}, 1)[1:]:
        assert fig.layout.transition.duration == motion_ms() == 200
    for fig in rv.rates_block(wh, aapl, {}, 1, reduced=True)[1:]:
        assert fig.layout.transition.duration == 0


def test_card_text(wh, aapl):
    box, _, _ = rv.rates_block(wh, aapl, {}, 1)
    text = " ".join(p.children for p in box if isinstance(getattr(p, "children", None), str))
    assert "10-year Treasury par yield 5.02% of 2026-12-21" in text
    assert ("on 544 business days in 5 stretches: 2019-08-27 to 2019-08-29 (3 business days, "
            "deepest -0.04 points on 2019-08-27)") in text
    assert "the 10-year yield ran from 0.55% (2020-07-31) to 5.29% (2026-09-30)" in text
    table = next(p for p in box if getattr(p, "id", None) == "rates-curves")
    rows = table.children[1].children
    first = [c.children for c in rows[0].children]
    assert first == ["Date the DCF uses", "2026-12-21", "2026-12-21", "4.45%", "4.86%", "5.02%",
                     "5.41%", "+0.16 pts", "upward sloping"]


def test_layout_and_callback(wh):
    from equity_desk.app import create_app
    app = create_app(wh, llm=None)
    cb = app.callback_map["..rates-box.children...rates-curve.figure...rates-history.figure.."]
    ids = [i["id"] for i in cb["inputs"]]
    assert {"ticker", "rates-earlier", "theme-light", "reduced-motion"} <= set(ids)
    assert re.search(r"\bdcf\b", json.dumps(ids))           # the sliders
