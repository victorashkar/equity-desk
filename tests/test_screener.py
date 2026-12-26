"""Screener filter and sort logic on hand-made rows, then on the real universe."""

import pytest

from equity_desk import screener as scr


def row(ticker, **values):
    r = {"ticker": ticker, "name": ticker, "industry": "test", "fiscal_year": 2025}
    r.update({m.key: None for m in scr.METRICS})
    r.update(values)
    return r


# Five made-up companies. Margins and yields are fractions (0.20 = 20%).
AAA = row("AAA", operating_margin=0.20, roe=0.15, pe=12.0, debt_to_equity=0.5)
BBB = row("BBB", operating_margin=0.05, roe=0.30, pe=30.0, debt_to_equity=2.0)
CCC = row("CCC", operating_margin=None, roe=0.10, pe=None, debt_to_equity=0.0)
DDD = row("DDD", operating_margin=-0.10, roe=-0.05, pe=-8.0, debt_to_equity=1.0)
EEE = row("EEE", operating_margin=0.20, roe=None, pe=20.0, debt_to_equity=None)
ROWS = [AAA, BBB, CCC, DDD, EEE]


def tickers(rows):
    return [r["ticker"] for r in rows]


def test_no_filter_keeps_everyone():
    assert tickers(scr.apply_filters(ROWS, [])) == ["AAA", "BBB", "CCC", "DDD", "EEE"]
    # A filter with both bounds blank is inactive, even with exclude_missing.
    assert len(scr.apply_filters(ROWS, [scr.Filter("roe")], exclude_missing=True)) == 5


def test_bounds_are_inclusive():
    # Operating margin in [5%, 20%]: AAA (20%) and EEE (20%) sit on the upper
    # bound, BBB (5%) on the lower bound, DDD (-10%) is below. CCC is missing
    # and stays because the user has not asked to drop missing values.
    f = [scr.Filter("operating_margin", 0.05, 0.20)]
    assert tickers(scr.apply_filters(ROWS, f)) == ["AAA", "BBB", "CCC", "EEE"]


def test_open_bounds():
    # Only a minimum: P/E >= 15 keeps BBB (30) and EEE (20), not AAA (12) or DDD (-8).
    assert tickers(scr.apply_filters(ROWS, [scr.Filter("pe", low=15)], True)) == ["BBB", "EEE"]
    # Only a maximum: P/E <= 15 keeps AAA (12) and DDD (-8); a negative P/E is
    # below 15, so a user who wants profitable cheap stocks also sets low=0.
    assert tickers(scr.apply_filters(ROWS, [scr.Filter("pe", high=15)], True)) == ["AAA", "DDD"]
    assert tickers(scr.apply_filters(ROWS, [scr.Filter("pe", 0, 15)], True)) == ["AAA"]


def test_missing_is_kept_unless_user_asks_and_never_read_as_zero():
    # Operating margin between -1% and +1%. No company has that margin, so a
    # missing value read as zero would let CCC through when missing values are
    # dropped. Kept: CCC shown as not available. Dropped: nobody.
    f = [scr.Filter("operating_margin", -0.01, 0.01)]
    assert tickers(scr.apply_filters(ROWS, f)) == ["CCC"]
    assert tickers(scr.apply_filters(ROWS, f, exclude_missing=True)) == []


def test_exclude_missing_only_applies_to_filtered_metrics():
    # CCC lacks P/E and EEE lacks ROE. A filter on ROE alone drops EEE but not
    # CCC, whose missing P/E is not being filtered.
    f = [scr.Filter("roe", low=0.0)]
    assert tickers(scr.apply_filters(ROWS, f, exclude_missing=True)) == ["AAA", "BBB", "CCC"]


def test_filters_combine_with_and():
    # Debt to equity <= 1.0 (AAA 0.5, CCC 0.0, DDD 1.0; BBB 2.0 out; EEE missing)
    # and ROE >= 12% (AAA 15%, BBB 30%; CCC 10% and DDD -5% out; EEE missing).
    f = [scr.Filter("debt_to_equity", high=1.0), scr.Filter("roe", low=0.12)]
    assert tickers(scr.apply_filters(ROWS, f)) == ["AAA", "EEE"]
    assert tickers(scr.apply_filters(ROWS, f, exclude_missing=True)) == ["AAA"]


def test_zero_is_a_value_not_a_missing_one():
    # CCC has debt to equity of exactly 0.0 (no debt), which is a real figure.
    f = [scr.Filter("debt_to_equity", high=0.0)]
    assert tickers(scr.apply_filters(ROWS, f, exclude_missing=True)) == ["CCC"]


def test_sort_puts_missing_last_in_both_directions():
    # Operating margin: AAA 0.20, EEE 0.20 (tie, by ticker), BBB 0.05, DDD -0.10, CCC missing.
    assert tickers(scr.sort_rows(ROWS, "operating_margin", descending=True)) == \
        ["AAA", "EEE", "BBB", "DDD", "CCC"]
    assert tickers(scr.sort_rows(ROWS, "operating_margin")) == ["DDD", "BBB", "AAA", "EEE", "CCC"]
    assert tickers(scr.sort_rows(ROWS, "pe", descending=True)) == ["BBB", "EEE", "AAA", "DDD", "CCC"]
    assert tickers(scr.sort_rows(list(reversed(ROWS)))) == ["AAA", "BBB", "CCC", "DDD", "EEE"]


def test_parse_bound_takes_percent_for_ratios_and_multiples_as_typed():
    assert scr.parse_bound(15, "pct") == pytest.approx(0.15)
    assert scr.parse_bound("-2.5", "pct") == pytest.approx(-0.025)
    assert scr.parse_bound(20, "x") == 20.0
    assert scr.parse_bound(None, "x") is None and scr.parse_bound(" ", "pct") is None


def test_display_shows_not_available_and_links_to_company_view():
    out = {r["ticker"]: r for r in scr.display_rows([AAA, CCC])}
    ccc = out["[CCC](/?ticker=CCC)"]
    assert ccc["operating_margin"] == "not available" and ccc["pe"] == "not available"
    assert ccc["debt_to_equity"] == "0.00x" and ccc["roe"] == "10.0%"
    assert out["[AAA](/?ticker=AAA)"]["operating_margin"] == "20.0%"


# ---- the real universe (committed extract) ----

def test_universe_has_one_row_per_company_on_its_latest_year(wh):
    rows = {r["ticker"]: r for r in scr.universe(wh)}
    assert len(rows) == 100
    aapl = rows["AAPL"]
    assert aapl["fiscal_year"] == 2026
    # The screener reads the same marts as the Company view.
    for key in ("operating_margin", "roe", "roic", "revenue_cagr_3y"):
        expected = wh.execute("SELECT value FROM mart.ratios WHERE ticker='AAPL' AND fiscal_year=2026 "
                              "AND ratio=?", [key]).fetchone()[0]
        assert aapl[key] == pytest.approx(expected)
    # EV/EBIT 31.6x as worked out by hand in docs/HOW_IT_WORKS.md.
    assert aapl["ev_ebit"] == pytest.approx(31.59, abs=0.01)
    # J&J has no operating income line, so no EV/EBIT but a P/E. Alphabet's
    # cover page counts three classes, which the SEC company facts drop; their
    # sum (share_classes.py) gives it a market cap, so EV/EBIT and FCF yield.
    assert rows["JNJ"]["operating_margin"] is None and rows["JNJ"]["ev_ebit"] is None
    assert rows["JNJ"]["pe"] is not None
    assert rows["GOOGL"]["pe"] is not None and rows["GOOGL"]["ev_ebit"] == pytest.approx(26.97, abs=0.01)
    assert rows["GOOGL"]["fcf_yield"] == pytest.approx(0.0206, abs=0.0001)


def test_valuation_filter_with_and_without_missing(wh):
    rows = scr.universe(wh)
    f = [scr.Filter("pe", 0, 30)]
    # Every company has a price; 97 have a P/E (Airbnb, Berkshire Hathaway and
    # Visa have no diluted EPS for their latest year). 49 are in [0, 30], among
    # them JNJ 23.1 and MSFT 25.6, and Booking 22.8 on EPS restated for its
    # 25-for-1 split; AAPL 38.1, KO 30.5 and WMT 44.6 are among the 48 outside.
    passed = tickers(scr.apply_filters(rows, f, exclude_missing=True))
    assert len(passed) == 49 and {"JNJ", "MSFT", "BKNG"} <= set(passed)
    assert not {"AAPL", "KO", "WMT"} & set(passed)
    kept = scr.apply_filters(rows, f)
    assert len(kept) == 49 + 3       # the three without a P/E stay, as 'not available'
    assert {"ABNB", "BRK-B", "V"} <= set(tickers(kept))


def test_screener_callback_body(wh):
    from equity_desk.views.screener import screener_result

    n = len(scr.METRICS)
    mins, maxs = [None] * n, [None] * n
    mins[[m.key for m in scr.METRICS].index("operating_margin")] = 30      # percent
    data, summary = screener_result(wh, mins, maxs, ["exclude"],
                                    [{"column_id": "operating_margin", "direction": "desc"}])
    margins = [float(d["operating_margin"].rstrip("%")) for d in data]
    assert margins == sorted(margins, reverse=True) and min(margins) >= 30
    assert summary.startswith(f"{len(data)} of 100 companies pass 1 filter; 0 of them lack")
    data2, summary2 = screener_result(wh, mins, maxs, [], None)
    assert len(data2) > len(data)
    assert any(d["operating_margin"] == "not available" for d in data2)


def test_price_note_names_what_the_market_columns_need(wh, wh_unpriced):
    from equity_desk import queries
    from equity_desk.views.screener import price_note

    note = price_note(queries.coverage(wh))
    assert "Daily prices are stored for all 100 companies" in note
    assert "For the other" not in note           # no "other 0 companies"
    assert "cover-page share count" in note and "split basis" in note
    note = price_note(queries.coverage(wh_unpriced))
    assert note.endswith("For the other 2 companies these three columns read 'not available'.")
