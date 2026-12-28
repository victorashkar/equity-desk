"""The Watchlist tab's Risk card (risk.py, views/risk.py).

1. A ten-day toy series worked by hand: volatility, the drawdown's peak,
   trough and recovery dates, the correlation and beta of a crypto pair
   whose weekend is dropped for the pairing.
2. The SQL against numpy on three real series (Coca-Cola, a dividend payer;
   SPY; Bitcoin, which trades every day), with numpy rebuilding the total
   return index from the stored closes and dividends itself.
3. A symbol with fewer than 60 returns reads 'not available' with the reason.
4. The heatmap's labels: grey at zero, every label 4.5:1 or more on its cell
   in both themes; the transition is none under reduced motion.
(The 'Show data' tables are checked against the traces, value for value, in
tests/test_chart_data.py with every other chart.)
"""

from __future__ import annotations

import json
import math
from datetime import date, timedelta

import duckdb
import numpy as np
import pytest

from equity_desk import risk as rk
from equity_desk import watchlist as wl
from equity_desk.app import create_app
from equity_desk.queries import NOT_AVAILABLE
from equity_desk.views import theme
from equity_desk.views import risk as rv
from equity_desk.views.terminal import contrast, scale_colour

from test_app import _find


# ------------------------------------------------------------------ the toy warehouse

def toy_warehouse(series: dict[str, tuple[str, list[date], list[float]]]):
    """An in-memory DuckDB with only mart.total_return_index, filled from
    (asset class, dates, daily log returns) per symbol; the index starts at
    100 and multiplies by exp(r) each day."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA mart")
    con.execute("CREATE TABLE mart.total_return_index (symbol VARCHAR, asset_class VARCHAR, "
                "date DATE, total_return_index DOUBLE)")
    for sym, (cls, dates, returns) in series.items():
        assert len(dates) == len(returns) + 1
        idx, rows = 100.0, [(sym, cls, dates[0], 100.0)]
        for d, r in zip(dates[1:], returns):
            idx *= math.exp(r)
            rows.append((sym, cls, d, idx))
        con.executemany("INSERT INTO mart.total_return_index VALUES (?, ?, ?, ?)", rows)
    return con


# Ten US trading days, Monday 5 to Friday 16 January 2026 (the weekend of
# 10 and 11 January closed).
WEEKDAYS = [date(2026, 1, d) for d in (5, 6, 7, 8, 9, 12, 13, 14, 15, 16)]
# Twelve calendar days for the crypto pair, the weekend included.
EVERY_DAY = [date(2026, 1, 5) + timedelta(days=i) for i in range(12)]

# The stock's nine daily log returns (named SPY, so it is also the beta's benchmark).
R = [0.02, -0.01, 0.03, -0.05, 0.01, 0.02, 0.03, -0.01, 0.02]
# The crypto pair's eleven daily log returns: Tue 6 ... Fri 9, Sat 10, Sun 11,
# Mon 12 ... Fri 16. Saturday +0.03, Sunday -0.02, Monday 0.00, so its return
# from Friday's close to Monday's is +0.01.
C = [0.01, 0.00, 0.02, -0.02, 0.03, -0.02, 0.00, 0.01, 0.01, 0.00, 0.01]
# Paired on the stock's dates, the crypto returns are therefore
S = [0.01, 0.00, 0.02, -0.02, 0.01, 0.01, 0.01, 0.00, 0.01]


@pytest.fixture
def toy(monkeypatch):
    # Ten days cannot reach the card's 60-return minimum; the arithmetic is
    # the same at any length, so the minimum is lowered for the toy.
    monkeypatch.setattr(rk, "MIN_RETURNS", 5)
    return toy_warehouse({"SPY": ("etf", WEEKDAYS, R), "BTCUSDT": ("crypto", EVERY_DAY, C)})


def test_volatility_of_the_toy_series_by_hand(toy):
    # Stock: sum r = 0.06, mean 0.06 / 9 = 0.006667. Sum r^2 = 0.0004 + 0.0001
    # + 0.0009 + 0.0025 + 0.0001 + 0.0004 + 0.0009 + 0.0001 + 0.0004 = 0.0058,
    # so the sum of squared deviations is 0.0058 - 9 x 0.006667^2 = 0.0058 -
    # 0.0004 = 0.0054; sample variance 0.0054 / 8 = 0.000675; daily sd
    # 0.025981; x sqrt(252) = 0.025981 x 15.8745 = 0.41243.
    # Crypto: sum c = 0.05, sum c^2 = 0.0025, deviations 0.0025 - 11 x
    # (0.05 / 11)^2 = 0.0025 x 10 / 11 = 0.0022727; variance / 10 =
    # 0.00022727; daily sd 0.015076; x sqrt(365) = 0.015076 x 19.1050 = 0.28802.
    w = rk.window(toy, ["SPY", "BTCUSDT"], "all")
    v = rk.volatilities(toy, ["SPY", "BTCUSDT"], w)
    assert v["SPY"].returns == 9 and v["BTCUSDT"].returns == 11
    assert v["SPY"].daily_sd == pytest.approx(math.sqrt(0.0054 / 8), abs=1e-12)
    assert v["SPY"].value == pytest.approx(0.41243, abs=5e-6)
    assert v["BTCUSDT"].daily_sd == pytest.approx(math.sqrt(0.0025 * 10 / 11 / 10), abs=1e-12)
    assert v["BTCUSDT"].value == pytest.approx(0.28802, abs=5e-6)
    # The rule: 252 for a stock or an ETF, 365 for crypto.
    assert rk.annualised(1.0, "etf") == math.sqrt(252) and rk.annualised(1.0, "crypto") == math.sqrt(365)


def test_drawdown_dates_of_the_toy_series_by_hand(toy):
    # Cumulative log return by day: 0, .02, .01, .04, -.01, 0, .02, .05, .04, .06.
    # Running maximum:               0, .02, .02, .04,  .04, .04, .04, .05, .05, .06.
    # The deepest gap is -.05 on day 5 (Friday 9 January): exp(-0.05) - 1 =
    # -4.877%. The high it is measured from was set on day 4 (Thursday 8
    # January), and the first later close at or above it is day 8 (Wednesday
    # 14 January, cumulative .05).
    w = rk.window(toy, ["SPY"], "all")
    dd = rk.worst_drawdown(toy, "SPY", w)
    assert dd.depth == pytest.approx(math.exp(-0.05) - 1, abs=1e-12)
    assert dd.depth == pytest.approx(-0.048771, abs=5e-7)
    assert (dd.peak_date, dd.trough_date, dd.recovery_date) == \
        (date(2026, 1, 8), date(2026, 1, 9), date(2026, 1, 14))
    assert dd.peak_index == pytest.approx(100 * math.exp(0.04))
    assert (dd.days_to_trough, dd.days_to_recover) == (1, 5)
    series = rk.drawdown_series(toy, "SPY", w)
    assert [round(p.drawdown, 6) for p in series] == [
        0.0, 0.0, round(math.exp(-0.01) - 1, 6), 0.0, round(math.exp(-0.05) - 1, 6),
        round(math.exp(-0.04) - 1, 6), round(math.exp(-0.02) - 1, 6), 0.0,
        round(math.exp(-0.01) - 1, 6), 0.0]


def test_a_drawdown_not_yet_recovered_has_no_recovery_date(monkeypatch):
    monkeypatch.setattr(rk, "MIN_RETURNS", 5)
    # Up 3% then down 1% a day for eight days: the peak is day 2, the trough
    # the last close, and there is no recovery.
    con = toy_warehouse({"KO": ("stock", WEEKDAYS, [0.03] + [-0.01] * 8)})
    dd = rk.worst_drawdown(con, "KO", rk.window(con, ["KO"], "all"))
    assert dd.peak_date == date(2026, 1, 6) and dd.trough_date == date(2026, 1, 16)
    assert dd.recovery_date is None and dd.stretch_end == date(2026, 1, 16)
    assert dd.depth == pytest.approx(math.exp(-0.08) - 1, abs=1e-12)
    assert "had not regained the peak by the last close on 2026-01-16" in \
        rv.drawdown_sentence("KO", dd, rk.window(con, ["KO"], "all"))


def test_correlation_and_beta_drop_the_crypto_weekend(toy):
    # Paired on the stock's ten dates, nine common returns: r as above and
    # s = 0.01, 0, 0.02, -0.02, 0.01 (Friday to Monday: 0.03 - 0.02 + 0),
    # 0.01, 0.01, 0, 0.01. Mean s = 0.05 / 9.
    # S_rr = 0.0054 (above). S_ss = 0.0013 - 9 x (0.05/9)^2 = 0.0010222.
    # S_rs = 0.0026 - 9 x (0.06/9)(0.05/9) = 0.0026 - 0.00033333 = 0.0022667.
    # Correlation = 0.0022667 / sqrt(0.0054 x 0.0010222) = 0.96476.
    # Beta of the crypto pair on SPY = S_rs / S_rr = 0.0022667 / 0.0054 = 0.41975.
    w = rk.window(toy, ["SPY", "BTCUSDT"], "all")
    pairs = rk.correlations(toy, ["SPY", "BTCUSDT"], w)
    p = pairs[("BTCUSDT", "SPY")]
    assert p.returns == 9 and (p.first, p.last) == (date(2026, 1, 6), date(2026, 1, 16))
    assert p.correlation == pytest.approx(0.96476, abs=5e-6)
    assert pairs[("SPY", "BTCUSDT")].correlation == p.correlation
    srs = 0.0026 - 9 * (0.06 / 9) * (0.05 / 9)
    assert p.correlation == pytest.approx(srs / math.sqrt(0.0054 * (0.0013 - 0.0025 / 9)), abs=1e-12)
    b = rk.betas(toy, ["SPY", "BTCUSDT"], w.end)
    assert b["BTCUSDT"].value == pytest.approx(srs / 0.0054, abs=1e-12)
    assert b["BTCUSDT"].value == pytest.approx(0.41975, abs=5e-6)
    assert b["SPY"].value == 1.0 and b["BTCUSDT"].returns == 9
    # Had Monday's own crypto return (0.00) been paired with the stock's
    # Friday-to-Monday return, the correlation would be 0.95057 instead.
    s_wrong = S[:4] + [0.0] + S[5:]
    assert np.corrcoef(R, s_wrong)[0, 1] == pytest.approx(0.95057, abs=5e-6)
    assert np.corrcoef(R, S)[0, 1] == pytest.approx(p.correlation, abs=1e-12)


def test_a_window_counts_returns_after_its_start(toy):
    # The window ends at the latest close of the list (16 January) and a
    # return dated after its start is in it; the first return in the window
    # is measured from the last close on or before the start.
    w = rk.Window("t", "test", date(2026, 1, 9), date(2026, 1, 16))
    v = rk.volatilities(toy, ["SPY"], w)["SPY"]
    assert v.returns == 5 and v.first == date(2026, 1, 12)
    assert v.daily_sd == pytest.approx(float(np.std(R[4:], ddof=1)), abs=1e-12)
    series = rk.drawdown_series(toy, "SPY", w)
    assert series[0].date == date(2026, 1, 9) and series[0].drawdown == 0.0
    assert rk.window(toy, ["SPY"], "1y").start == date(2025, 1, 16)


# ------------------------------------------------------------------ fewer than 60 returns

def test_fewer_than_60_returns_read_not_available_with_the_reason():
    # Thirty stock returns and ninety crypto returns: the stock and the pair
    # (30 common returns) are not available; the crypto pair's own
    # volatility is.
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(91)]
    weekdays = [d for d in days if d.weekday() < 5][:31]
    con = toy_warehouse({"NEW": ("stock", weekdays, [0.01, -0.01] * 15),
                         "ETHUSDT": ("crypto", days, [0.02, -0.01, -0.01] * 30)})
    r = rk.risk(con, ["NEW", "ETHUSDT"], "all")
    new, eth = r.rows
    assert new.volatility.value is None and new.drawdown is None
    assert new.volatility.reason == ("not available: 30 daily returns in the window (2026-01-02 "
                                     "to 2026-02-12); at least 60 are needed")
    assert eth.volatility.value is not None and eth.volatility.returns == 90
    p = r.pair("NEW", "ETHUSDT")
    assert p.correlation is None and p.returns == 30
    assert "30 common daily returns" in p.reason and "at least 60" in p.reason
    # No SPY is stored here, so neither has a beta, and the reason says so.
    assert new.beta.value is None and new.beta.reason == "not available: SPY has no stored closes"
    # On the card: the row reads 'not available' with the reason, the pair's
    # cell is labelled n/a and its hover gives the count.
    table = json.dumps(rv.risk_table(r).to_plotly_json(), default=str)
    assert NOT_AVAILABLE in table and new.volatility.reason in table
    fig = rv.heatmap_figure(r, dark=True)
    labels = {(a.x, a.y): a.text for a in fig.layout.annotations}
    assert labels[("ETHUSDT", "NEW")] == "n/a" and labels[("NEW", "NEW")] == "n/a"
    assert labels[("ETHUSDT", "ETHUSDT")] == "1.00"
    assert "30 common daily returns" in fig.data[0].customdata[0][1]
    # The drawdown chart is of a symbol that has enough returns.
    out = rv.risk_block(con, ["NEW", "ETHUSDT"], "all", "NEW")
    assert [o["value"] for o in out[2]] == ["ETHUSDT"] and out[3] == "ETHUSDT"


# ------------------------------------------------------------------ against numpy on real series

REAL = ["KO", "SPY", "BTCUSDT"]


def numpy_series(wh, symbol: str):
    """Dates and the total return index rebuilt in numpy from the stored
    closes and dividends: index_t = index_{t-1} x (close_t + dividend_t) / close_{t-1}."""
    rows = wh.execute("SELECT date, close, dividend, asset_class FROM mart.total_return_index "
                      "WHERE symbol = ? ORDER BY date", [symbol]).fetchall()
    dates = np.array([r[0] for r in rows])
    close = np.array([r[1] for r in rows])
    div = np.array([r[2] for r in rows])
    growth = (close[1:] + div[1:]) / close[:-1]
    return dates, np.concatenate([[1.0], np.cumprod(growth)]), rows[0][3]


@pytest.mark.parametrize("key", ["1y", "3y", "all"])
def test_sql_matches_numpy_on_three_real_series(wh, key):
    w = rk.window(wh, REAL, key)
    r = rk.risk(wh, REAL, key)
    series = {s: numpy_series(wh, s) for s in REAL}
    for row in r.rows:
        dates, idx, cls = series[row.symbol]
        logr = np.log(idx[1:] / idx[:-1])
        keep = (dates[1:] <= w.end) & ((dates[1:] > w.start) if w.start else True)
        sd = np.std(logr[keep], ddof=1)
        assert row.volatility.returns == int(keep.sum())
        assert row.volatility.value == pytest.approx(sd * math.sqrt(rk.periods_per_year(cls)),
                                                     rel=1e-9)
        # Drawdown: the index from the last close on or before the start (the
        # first stored close when the history begins later, as Bitcoin's
        # does in the 3-year window).
        first = 0 if w.start is None else max(
            0, int(np.searchsorted(dates, w.start, side="right")) - 1)
        last = int(np.searchsorted(dates, w.end, side="right"))
        sub, sub_d = idx[first:last], dates[first:last]
        running = np.maximum.accumulate(sub)
        dd = sub / running - 1
        t = int(np.argmin(dd))
        assert row.drawdown.depth == pytest.approx(dd[t], abs=1e-10)
        assert row.drawdown.trough_date == sub_d[t]
        assert row.drawdown.peak_date == sub_d[int(np.argmax(sub[:t + 1]))]
        after = np.nonzero(sub[t + 1:] >= running[t] * (1 - 1e-12))[0]
        assert row.drawdown.recovery_date == (sub_d[t + 1 + after[0]] if len(after) else None)
    # Correlations on common dates, each return from the previous common date.
    for a in REAL:
        for b in REAL:
            if a >= b:
                continue
            da, ia, _ = series[a]
            db, ib, _ = series[b]
            common, ka, kb = np.intersect1d(da, db, return_indices=True)
            ra, rb = np.log(ia[ka][1:] / ia[ka][:-1]), np.log(ib[kb][1:] / ib[kb][:-1])
            d = common[1:]
            keep = (d <= w.end) & ((d > w.start) if w.start else True)
            p = r.pair(a, b)
            assert p.returns == int(keep.sum())
            assert p.correlation == pytest.approx(np.corrcoef(ra[keep], rb[keep])[0, 1], abs=1e-10)


def test_beta_to_spy_matches_numpy_over_the_last_year(wh):
    r = rk.risk(wh, REAL, "all")              # beta is 1 year whatever the window
    start = wl.months_back(r.window.end, 12)
    ds, i_s, _ = numpy_series(wh, "SPY")
    for sym in ("KO", "BTCUSDT"):
        d, i, _ = numpy_series(wh, sym)
        common, k1, k2 = np.intersect1d(d, ds, return_indices=True)
        y, x = np.log(i[k1][1:] / i[k1][:-1]), np.log(i_s[k2][1:] / i_s[k2][:-1])
        keep = (common[1:] > start) & (common[1:] <= r.window.end)
        slope = np.polyfit(x[keep], y[keep], 1)[0]
        b = next(row.beta for row in r.rows if row.symbol == sym)
        assert b.returns == int(keep.sum()) and b.value == pytest.approx(slope, abs=1e-9)
    assert next(row.beta for row in r.rows if row.symbol == "SPY").value == 1.0


def test_crypto_and_stock_pairs_use_only_their_common_dates(wh):
    r = rk.risk(wh, ["KO", "BTCUSDT"], "1y")
    p = r.pair("KO", "BTCUSDT")
    btc = next(x for x in r.rows if x.symbol == "BTCUSDT").volatility
    ko = next(x for x in r.rows if x.symbol == "KO").volatility
    # Bitcoin has a return every calendar day, Coca-Cola on trading days, and
    # the pair on the days both closed.
    assert btc.returns > ko.returns >= p.returns >= rk.MIN_RETURNS


# ------------------------------------------------------------------ the heatmap and the charts

@pytest.mark.parametrize("name", theme.THEME_NAMES)
def test_heatmap_is_grey_at_zero_and_every_label_reaches_4_5_to_1(name):
    stops = theme.diverging(name)
    t = theme.theme_tokens(name)
    assert stops[1] == [0.5, t["div-mid"]]
    # The ink rule over the whole scale, every thousandth of it.
    from equity_desk.views.terminal import cell_ink
    worst = min(contrast(cell_ink(stops, f / 1000), scale_colour(stops, f / 1000))
                for f in range(1001))
    assert worst >= 4.5
    # 'n/a' sits on the card's surface.
    assert contrast(t["na"], t[rv.GROUND]) >= 4.5


@pytest.mark.parametrize("dark", [True, False])
def test_heatmap_labels_on_real_cells(wh, dark):
    r = rk.risk(wh, ["KO", "JPM", "SPY", "QQQ", "BTCUSDT", "ETHUSDT"], "1y")
    fig = rv.heatmap_figure(r, dark=dark, reduced=True)
    name = theme.figure_theme(dark)
    stops = theme.diverging(name)
    syms, z, _ = rv.correlation_grid(r)
    heat = fig.data[0]
    assert (heat.zmin, heat.zmid, heat.zmax) == (-1, 0, 1)
    assert list(heat.x) == syms and [list(row) for row in heat.z] == z
    labels = {(a.x, a.y): a for a in fig.layout.annotations}
    assert len(labels) == len(syms) ** 2
    for i, a in enumerate(syms):
        for j, b in enumerate(syms):
            ann = labels[(b, a)]
            assert ann.text == f"{z[i][j]:.2f}"
            fill = scale_colour(stops, (z[i][j] + 1) / 2)
            assert contrast(ann.font.color, fill) >= 4.5
            assert ann.font.size >= 12
    assert fig.layout.transition.duration == 0
    assert rv.heatmap_figure(r, dark=dark, reduced=False).layout.transition.duration > 0


def test_drawdown_chart_shades_the_worst_stretch_and_hovers_with_dates(wh):
    r = rk.risk(wh, ["JPM", "SPY"], "1y")
    row = r.rows[0]
    points = rk.drawdown_series(wh, "JPM", r.window)
    fig = rv.drawdown_figure(points, row.drawdown, "JPM", dark=False, reduced=True)
    # One shaded rectangle on each of the two panels, peak to the end of the stretch.
    shades = fig.layout.shapes
    assert len(shades) == 2 and {s.yref for s in shades} == {"y domain", "y2 domain"}
    # JPM had not recovered by the window's end: the shading runs to the last close.
    assert row.drawdown.recovery_date is None
    for shade in shades:
        assert shade.x0 == str(row.drawdown.peak_date)
        assert shade.x1 == str(row.drawdown.last_date + timedelta(days=1))
    dd_trace = fig.data[2]
    assert min(dd_trace.y) == pytest.approx(row.drawdown.depth * 100, abs=1e-4)
    assert fig.layout.hovermode == "x unified" and "%" in dd_trace.hovertemplate
    assert fig.data[0].y[0] == 100.0
    assert fig.layout.transition.duration == 0


def test_the_card_is_on_the_watchlist_tab_and_its_callback_fills_it(wh, tmp_path):
    store = wl.WatchlistStore(tmp_path / "w.sqlite")
    store.create("Mixed")
    for s in ("KO", "SPY", "BTCUSDT"):
        store.add("Mixed", s)
    app = create_app(wh, store, llm=None)
    view = _find(app.layout, "watchlist-view")
    for cid in ("wl-table", "wl-risk", "wl-risk-window", "wl-corr", "wl-drawdown",
                "wl-corr-details", "wl-drawdown-details", "wl-risk-symbol"):
        assert _find(view, cid) is not None, cid
    out = rv.risk_block(wh, store.symbols("Mixed"), "1y", None, dark=True, reduced=False)
    assert out[3] == "KO" and len(out[2]) == 3
    assert "Descriptive statistics of past daily closes only" in rv.NOTICE
    assert "not a signal or advice" in rv.NOTICE
    empty = rv.risk_block(wh, [], "1y", None)
    assert empty[3] is None and empty[2] == []
