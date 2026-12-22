"""Similar past cases: forward returns, outcome statistics and the small-sample
warning checked by hand on small fixtures, and retrieval on the stored prices
(no look-ahead, no near-duplicates, latency)."""

from datetime import date, timedelta

import pytest

from equity_desk import cases as cs

D = date.fromisoformat


# ---------------------------------------------------------------- forward returns, by hand

def test_forward_returns_on_a_hand_made_series():
    dates = [D("2024-01-31"), D("2024-02-29"), D("2024-04-30"), D("2024-07-31"),
             D("2025-01-31"), D("2025-02-03")]
    closes = [100.0, 110.0, 90.0, 120.0, 150.0, 151.0]
    o = cs.forward_outcomes(dates, closes, 0)
    # From 31 Jan 2024 at 100: 3 months -> 30 Apr (no 31 April) at 90 = -10%;
    # 6 months -> 31 Jul at 120 = +20%; 12 months -> 31 Jan 2025 at 150 = +50%.
    assert o["3m"].target == D("2024-04-30") and o["3m"].ret == pytest.approx(-0.10)
    assert o["6m"].end_close == 120.0 and o["6m"].ret == pytest.approx(0.20)
    assert o["12m"].end_date == D("2025-01-31") and o["12m"].ret == pytest.approx(0.50)
    # From 29 Feb at 110: the 3-month end is 29 May, but the last close before it
    # is 30 April, 29 days earlier, so the outcome is unknown, not 90/110 - 1.
    assert cs.forward_outcomes(dates, closes, 1) == {"3m": None, "6m": None, "12m": None}
    # From 31 Jan 2025 the stored prices do not reach 30 April 2025 yet.
    assert cs.forward_outcomes(dates, closes, 4)["3m"] is None


def test_forward_returns_on_apple_closes(wh):
    rows = wh.execute("SELECT date, close FROM raw.prices WHERE symbol='AAPL' ORDER BY date").fetchall()
    dates, closes = [r[0] for r in rows], [r[1] for r in rows]
    o = cs.forward_outcomes(dates, closes, dates.index(D("2024-01-02")))
    # data/extract/prices/AAPL.csv: close 185.64 on 2024-01-02, 168.84 on 2024-04-02,
    # 220.27 on 2024-07-02 and 243.85 on 2025-01-02.
    # 168.84 / 185.64 - 1 = -9.05%; 220.27 / 185.64 - 1 = +18.65%; 243.85 / 185.64 - 1 = +31.36%
    assert o["3m"].end_date == D("2024-04-02") and o["3m"].ret == pytest.approx(-0.0905, abs=5e-5)
    assert o["6m"].end_date == D("2024-07-02") and o["6m"].ret == pytest.approx(0.1865, abs=5e-5)
    assert o["12m"].end_date == D("2025-01-02") and o["12m"].ret == pytest.approx(0.3136, abs=5e-5)


# ---------------------------------------------------------------- statistics and warning, by hand

def test_outcome_statistics_by_hand():
    s = cs.outcome_stats("3m", "3-month", [0.10, -0.05, 0.20, 0.0], ["A", "B", "C", "A"],
                         [0.10, -0.05, 0.20, 0.0, 0.03])
    # average (10 - 5 + 20 + 0) / 4 = 6.25%; median of -5, 0, 10, 20 = (0 + 10) / 2 = 5%;
    # wins: 10% and 20% only (a return of exactly zero is not a win) = 2 of 4
    assert s.n == 4 and s.mean == pytest.approx(0.0625) and s.median == pytest.approx(0.05)
    assert s.win_rate == 0.5 and s.best == 0.20 and s.worst == -0.05 and s.symbols == 3
    # base rate over five cases: (10 - 5 + 20 + 0 + 3) / 5 = 5.6%, 3 of 5 up
    assert s.base_n == 5 and s.base_mean == pytest.approx(0.056) and s.base_win_rate == 0.6
    assert s.warning == ("Only 4 similar past cases have a known 3-month outcome "
                         "(fewer than 30): read it as a lead, not a result.")


def test_small_sample_warning_threshold():
    assert cs.small_sample_warning(29, "12-month").endswith("read it as a lead, not a result.")
    assert cs.small_sample_warning(30, "12-month") is None
    assert cs.small_sample_warning(1, "6-month") == ("Only 1 similar past case has a known 6-month "
                                                     "outcome (fewer than 30): read it as a lead, not a result.")
    assert cs.small_sample_warning(0, "3-month") == "No similar past case has a known 3-month outcome yet."
    empty = cs.outcome_stats("3m", "3-month", [], [], [])
    assert (empty.n, empty.mean, empty.win_rate, empty.base_mean) == (0, None, None, None)
    assert empty.warning.startswith("No similar past case")


def _case(sym, day, feats, outs, kind="valuation"):
    """outs: {horizon: (return, target date)}"""
    o = {h: None for h, _, _ in cs.HORIZONS}
    for h, (ret, target) in outs.items():
        o[h] = cs.Outcome(D(target), D(target), 100 * (1 + ret), ret)
    return cs.Case(kind, sym, D(day), 100.0, feats, o, label=f"{sym} {day}",
                   detail={"fiscal_year": int(day[:4])})


def _f(a, b, c, d, e):
    return dict(zip(["earnings_yield", "fcf_yield", "ev_to_revenue", "operating_margin",
                     "revenue_growth"], [a, b, c, d, e]))


@pytest.fixture
def fixture_index():
    """Six company-years, queried on 2025-01-01. Only A-D are past cases whose
    3-month outcome was known that day."""
    query = _case("Q", "2025-01-01", _f(0.04, 0.05, 5.0, 0.20, 0.05), {})
    past = [
        _case("A", "2023-06-01", _f(0.05, 0.06, 4.0, 0.25, 0.10),
              {"3m": (0.10, "2023-09-01"), "6m": (0.15, "2023-12-01"), "12m": (0.30, "2024-06-01")}),
        _case("B", "2023-12-01", _f(0.03, 0.02, 7.0, 0.10, -0.02),
              {"3m": (-0.05, "2024-03-01"), "12m": (-0.10, "2024-12-01")}),
        _case("C", "2024-03-01", _f(0.06, 0.07, 3.0, 0.30, 0.20),
              # the 12-month window ends 2025-03-01, after the query date: not known yet
              {"3m": (0.20, "2024-06-01"), "6m": (0.08, "2024-09-01"), "12m": (0.05, "2025-03-01")}),
        _case("D", "2024-06-01", _f(0.02, 0.01, 9.0, 0.05, 0.00), {"3m": (0.0, "2024-09-01")}),
        # dated before the query, but its 3-month window ends after it
        _case("E", "2024-11-15", _f(0.04, 0.05, 5.0, 0.20, 0.05), {"3m": (0.50, "2025-02-15")}),
        # after the query
        _case("F", "2025-02-01", _f(0.04, 0.05, 5.0, 0.20, 0.05), {"3m": (0.50, "2025-05-01")}),
    ]
    return cs.CaseIndex(past + [query], "valuation"), query


def test_fixture_statistics_checked_by_hand(fixture_index):
    index, query = fixture_index
    r = index.search(query)
    # E and F share the query's exact numbers but were not known on 2025-01-01.
    assert sorted(n.case.symbol for n in r.neighbours) == ["A", "B", "C", "D"]
    assert r.eligible == 4
    s3, s6, s12 = r.stats["3m"], r.stats["6m"], r.stats["12m"]
    # 3 months: A +10%, B -5%, C +20%, D 0% -> average 6.25%, median 5%, 2 wins of 4
    assert (s3.n, s3.win_rate) == (4, 0.5)
    assert s3.mean == pytest.approx(0.0625) and s3.median == pytest.approx(0.05)
    # 6 months: only A +15% and C +8% have one -> average 11.5%, 2 of 2 up
    assert (s6.n, s6.win_rate) == (2, 1.0) and s6.mean == pytest.approx(0.115)
    # 12 months: A +30% and B -10%; C's window has not ended -> average 10%, 1 of 2
    assert (s12.n, s12.win_rate) == (2, 0.5) and s12.mean == pytest.approx(0.10)
    assert s12.best == 0.30 and s12.worst == -0.10
    # all four eligible cases are neighbours, so the base rate equals the sample here
    assert s3.base_mean == pytest.approx(0.0625) and s3.base_n == 4
    for s in (s3, s6, s12):
        assert s.warning and "read it as a lead, not a result" in s.warning


def test_fixture_distance_and_order(fixture_index):
    index, query = fixture_index
    r = index.search(query, k=2)
    # D's numbers are furthest from the query's on every ratio, A's and C's closest.
    d, _ = index.distances(query)
    by_sym = {index.cases[i].symbol: d[i] for i in range(len(index.cases))}
    assert by_sym["E"] == by_sym["F"] == by_sym["Q"] == 0.0
    assert by_sym["D"] == max(by_sym.values())
    assert [n.case.symbol for n in r.neighbours] == sorted(["A", "B", "C", "D"], key=by_sym.get)[:2]
    assert r.neighbours[0].distance <= r.neighbours[1].distance
    assert r.stats["3m"].n == 2


def test_a_missing_number_is_skipped_not_filled(fixture_index):
    index, query = fixture_index
    a = next(c for c in index.cases if c.symbol == "A")
    a.features["operating_margin"] = None
    index2 = cs.CaseIndex(index.cases, "valuation")
    d, shared = index2.distances(query)
    i = index2.cases.index(a)
    assert shared[i] == 4 and d[i] < float("inf")
    a.features["revenue_growth"] = None              # 3 of 5 left: below the minimum of 4
    index3 = cs.CaseIndex(index.cases, "valuation")
    d, shared = index3.distances(query)
    assert shared[index3.cases.index(a)] == 3 and d[index3.cases.index(a)] == float("inf")


def test_neighbours_of_one_symbol_are_kept_apart():
    base = D("2024-01-01")
    feats = {"ret_1m": 0.0, "ret_3m": 0.0, "rsi_14": 50.0, "sma50_gap": 0.0, "vol_1m": 0.2,
             "boll_pct_b": 0.5}
    past = []
    for i in range(60):            # one symbol, every day, numbers drifting slowly
        f = {k: v + i * 0.001 for k, v in feats.items()}
        day = (base + timedelta(days=i)).isoformat()
        past.append(_case("X", day, f, {"3m": (0.01, "2024-06-01")}, kind="price"))
    past.append(_case("Y", "2024-01-20", {k: v + 0.5 for k, v in feats.items()},
                      {"3m": (0.02, "2024-06-01")}, kind="price"))
    query = _case("X", "2024-07-01", feats, {}, kind="price")
    r = cs.CaseIndex(past + [query], "price").search(query)
    xs = sorted(n.case.date for n in r.neighbours if n.case.symbol == "X")
    # 60 days of X allow two neighbours 30 days apart, the closest first (day 0, then day 30)
    assert xs == [D("2024-01-01"), D("2024-01-31")]
    assert {n.case.symbol for n in r.neighbours} == {"X", "Y"}


# ---------------------------------------------------------------- the stored data

@pytest.fixture(scope="module")
def indexes(wh):
    return cs.build_indexes(wh)


def test_price_cases_cover_every_symbol_without_look_ahead(indexes):
    ix = indexes.price
    assert {c.symbol for c in ix.cases} == {"AAPL", "MSFT", "KO", "JNJ", "WMT", "SPY", "QQQ",
                                             "BTCUSDT", "ETHUSDT"}
    q = ix.latest("MSFT")
    assert q.date == D("2026-12-21") and all(v is None for v in q.outcomes.values())
    r = ix.search(q)
    assert len(r.neighbours) == ix.k
    for n in r.neighbours:
        assert n.case.date < q.date and n.case.outcomes["3m"].target <= q.date
    known12 = [n for n in r.neighbours if n.case.known_by("12m", q.date)]
    assert r.stats["12m"].n == len(known12) <= ix.k
    # one symbol's neighbours at least 30 days apart
    for sym in {n.case.symbol for n in r.neighbours}:
        ds = sorted(n.case.date for n in r.neighbours if n.case.symbol == sym)
        assert all((b - a).days >= cs.MIN_GAP_DAYS for a, b in zip(ds, ds[1:]))


def test_historical_query_sees_only_its_past(indexes):
    ix = indexes.price
    q = ix.on_or_before("SPY", D("2023-06-30"))
    r = ix.search(q)
    assert r.neighbours and all(n.case.outcomes["3m"].target <= q.date for n in r.neighbours)
    for s in r.stats.values():
        assert s.base_n <= r.eligible


def test_price_setup_numbers_match_the_indicators(indexes, wh):
    from equity_desk import indicators as ind
    rows = wh.execute("SELECT date, close FROM raw.prices WHERE symbol='KO' ORDER BY date").fetchall()
    dates, closes = [r[0] for r in rows], [r[1] for r in rows]
    c = indexes.price.on_or_before("KO", D("2025-06-30"))
    i = dates.index(c.date)
    assert c.features["rsi_14"] == pytest.approx(ind.rsi(closes)[i])
    assert c.features["sma50_gap"] == pytest.approx(closes[i] / ind.sma(closes, 50)[i] - 1)
    j = dates.index(D("2025-05-30"))          # 30 May 2025, the last close on or before 30 May
    assert c.features["ret_1m"] == pytest.approx(closes[i] / closes[j] - 1)


def test_valuation_case_checked_by_hand(indexes):
    c = next(c for c in indexes.valuation.cases if c.symbol == "AAPL" and c.detail["fiscal_year"] == 2024)
    # Apple's FY2024 10-K was filed 2024-11-01; close that day 222.91, cover-page
    # shares 15,115,823,000 -> market value 222.91 x 15.115823bn = $3,369.47bn.
    assert c.detail["filed"] == "2024-11-01" and c.close == pytest.approx(222.91, abs=1e-4)
    assert c.detail["market_value"] == pytest.approx(3_369.468e9, rel=1e-6)
    f = c.features
    # net income 93,736m / 3,369,468m = 2.782%
    assert f["earnings_yield"] == pytest.approx(0.027819, abs=1e-6)
    # (operating cash flow 118,254m - capex 9,447m) / 3,369,468m = 3.229%
    assert f["fcf_yield"] == pytest.approx(0.032292, abs=1e-6)
    # (3,369,468m + debt 85,750m + 20,879m - cash 29,943m) / revenue 391,035m = 8.813x
    assert f["ev_to_revenue"] == pytest.approx(8.8129, abs=1e-4)
    # 123,216m / 391,035m and 391,035m / 383,285m - 1
    assert f["operating_margin"] == pytest.approx(0.315102, abs=1e-6)
    assert f["revenue_growth"] == pytest.approx(0.020220, abs=1e-6)
    # 3 months later is Saturday 1 Feb 2025: the close of Friday 31 Jan, 236.00
    assert c.outcomes["3m"].end_date == D("2025-01-31")
    assert c.outcomes["3m"].ret == pytest.approx(236.0 / 222.91 - 1, abs=1e-6)


def test_valuation_sample_is_small_and_says_so(indexes):
    ix = indexes.valuation
    assert {c.symbol for c in ix.cases} == {"AAPL", "MSFT", "KO", "JNJ", "WMT"}
    # J&J tags no operating income, so its cases are compared on four numbers
    jnj = ix.latest("JNJ")
    assert jnj.features["operating_margin"] is None
    r = ix.search(jnj)
    assert r.neighbours and all(n.shared >= 4 for n in r.neighbours)
    for s in r.stats.values():
        assert s.n < cs.MIN_SAMPLE and "read it as a lead, not a result" in s.warning


def test_search_is_well_under_a_second(indexes):
    for kind in ("price", "valuation"):
        ix = indexes[kind]
        times = [ix.search(ix.latest(s)).ms for s in sorted({c.symbol for c in ix.cases})]
        assert max(times) < 100, (kind, times)


def test_measure_reports_latency_and_the_walk_forward_check(wh):
    m = cs.measure(wh, rounds=20)
    assert m["price"]["search_ms"]["n"] == 20 and m["price"]["search_ms"]["p50"] > 0
    assert m["valuation"]["cases"] == 25
    assert m["price"]["walk_forward_3m"]["queries"] > 100
    text = cs.report(m)
    assert "search median" in text and "walk-forward" in text
