"""Warranted multiples (issue 174): a five-company regression worked by hand
through the SQL models and numpy, the companies left out and why, numpy
against DuckDB, and the figures on the football field, the scatter and the
screener."""

from __future__ import annotations

import json
import math
from dataclasses import replace

import duckdb
import pytest

from equity_desk import bench
from equity_desk import multiples as mu
from equity_desk import scatter as sc
from equity_desk import screener as scr
from equity_desk import transform
from equity_desk.views import football as fv
from equity_desk.views.scatter import scatter_figure, scatter_panel
from equity_desk.views.screener import screener_result

# ------------------------------------------------------------------ five companies by hand
#
#         ROIC  growth  EV/EBIT    ROIC - 20%   growth - 5%   EV/EBIT - 16
#   A      10%     5%       12          -0.10             0             -4
#   B      30%     5%       22          +0.10             0             +6
#   C      20%     0%       13              0         -0.05             -3
#   D      20%    10%       19              0         +0.05             +3
#   E      20%     5%       14              0             0             -2
#
# Means 20%, 5% and 80 / 5 = 16. The two figures are uncorrelated (every
# product of their deviations is 0), so each slope is its own Sxy / Sxx:
#   ROIC:    S11 = 0.01 + 0.01 = 0.02,      S1y = 0.4 + 0.6 = 1.0,   slope 50
#   growth:  S22 = 0.0025 x 2 = 0.005,      S2y = 0.15 + 0.15 = 0.3, slope 60
#   intercept = 16 - 50 x 0.20 - 60 x 0.05 = 3
# Fitted 11, 21, 13, 19, 16; residuals +1, +1, 0, 0, -2; their squares sum to
# 6 of a total 16 + 36 + 9 + 9 + 4 = 74.
TOY = {"A": (0.10, 0.05, 12.0), "B": (0.30, 0.05, 22.0), "C": (0.20, 0.00, 13.0),
       "D": (0.20, 0.10, 19.0), "E": (0.20, 0.05, 14.0)}
FITTED = {"A": 11.0, "B": 21.0, "C": 13.0, "D": 19.0, "E": 16.0}
# Operating income 100, net claims 100 (debt 150 - cash 50) and 50 shares for
# each, so a value per share is (multiple x 100 - 100) / 50.
VALUE = {"A": 20.0, "B": 40.0, "C": 24.0, "D": 36.0, "E": 30.0}

# Left out: F a bank; L an operating loss; M no operating income; O at 200x.
# The positive multiples are 12, 13, 14, 19, 22, 200: quartiles 13.25 (a
# quarter of the way from 13 to 14) and 21.25 (three quarters from 19 to 22),
# range 8, so the fences are 13.25 - 64 = -50.75 and 21.25 + 64 = 85.25.
LEFT_OUT = {"F": "finance company (SIC 6000 to 6799)", "L": "operating income not positive",
            "M": "operating income not available", "O": "multiple beyond eight interquartile ranges"}


def toy_warehouse(extra: dict[str, dict] | None = None) -> duckdb.DuckDBPyConnection:
    """The tables warranted_sample reads, holding the toy companies, and the
    three models and the numpy step run on them as the build runs them."""
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw; CREATE SCHEMA staging; CREATE SCHEMA mart")
    con.execute("CREATE TABLE staging.stg_companies (ticker VARCHAR, sic VARCHAR)")
    con.execute("CREATE TABLE staging.stg_dividends (symbol VARCHAR, ex_date DATE, amount DOUBLE)")
    con.execute("CREATE TABLE mart.ratios (ticker VARCHAR, fiscal_year INTEGER, ratio VARCHAR, value DOUBLE)")
    con.execute("CREATE TABLE mart.ratios_ttm (ticker VARCHAR, period_end DATE, ratio VARCHAR, value DOUBLE)")
    con.execute("CREATE TABLE mart.fundamentals_wide (ticker VARCHAR, fiscal_year INTEGER, period_end DATE, "
                "operating_income DOUBLE, net_income DOUBLE, dividends_paid DOUBLE, equity DOUBLE, "
                "long_term_debt DOUBLE, short_term_debt DOUBLE, cash DOUBLE)")
    con.execute("CREATE TABLE mart.ttm (ticker VARCHAR, is_latest BOOLEAN, window_start DATE, period_end DATE, "
                "operating_income DOUBLE, net_income DOUBLE, equity DOUBLE, long_term_debt DOUBLE, "
                "short_term_debt DOUBLE, cash DOUBLE)")
    con.execute("CREATE TABLE mart.valuation_snapshot (ticker VARCHAR, price DOUBLE, price_date DATE, "
                "market_cap DOUBLE, other_claims DOUBLE, shares DOUBLE, shares_split_factor DOUBLE, "
                "total_debt DOUBLE, eps_diluted_adjusted DOUBLE, enterprise_value DOUBLE, ev_ebit DOUBLE, "
                "pe DOUBLE, enterprise_value_ttm DOUBLE, ev_ebit_ttm DOUBLE, pe_ttm DOUBLE)")
    companies = {t: dict(roic=r, growth=g, multiple=m, ebit=100.0) for t, (r, g, m) in TOY.items()}
    companies["F"] = dict(roic=0.5, growth=0.5, multiple=15.0, ebit=100.0, sic="6022")
    companies["L"] = dict(roic=-0.1, growth=0.1, multiple=-9.0, ebit=-100.0)
    companies["M"] = dict(roic=None, growth=0.1, multiple=None, ebit=None)
    companies["O"] = dict(roic=0.9, growth=0.9, multiple=200.0, ebit=100.0)
    companies.update(extra or {})
    for t, c in companies.items():
        ev = c["multiple"] * c["ebit"] if c["ebit"] is not None else 1000.0
        cap = ev - 100.0
        con.execute("INSERT INTO staging.stg_companies VALUES (?, ?)", [t, c.get("sic", "2000")])
        con.execute("INSERT INTO mart.fundamentals_wide VALUES (?, 2025, '2025-12-31', ?, NULL, NULL, ?, "
                    "150, 0, 50)", [t, c["ebit"], c.get("equity", 400.0)])
        con.execute("INSERT INTO mart.ratios VALUES (?, 2025, 'roic', ?), (?, 2025, 'revenue_growth', ?)",
                    [t, c["roic"], t, c["growth"]])
        con.execute("INSERT INTO mart.valuation_snapshot VALUES (?, ?, '2026-12-21', ?, 0, 50, 1, 150, NULL, "
                    "?, ?, NULL, NULL, NULL, NULL)", [t, cap / 50, cap, ev, c["multiple"]])
    models = transform.load_models()
    for name in ("warranted_sample", "warranted_fits", "warranted_multiples"):
        if name in transform.BEFORE_MODEL:
            transform.BEFORE_MODEL[name](con)
        con.execute(f"CREATE TABLE mart.{name} AS {transform.render(models[name], models, {})}")
    return con


@pytest.fixture(scope="module")
def toy():
    con = toy_warehouse()
    yield con
    con.close()


def fit(con, model, basis="fy", multiple="ev_ebit"):
    cols = ("n", "r_squared", "residual_se", "intercept", "intercept_se", "slope_1", "slope_1_se",
            "slope_2", "slope_2_se", "engine")
    row = con.execute(f"SELECT {', '.join(cols)} FROM mart.warranted_fits WHERE basis = ? AND multiple = ? "
                      "AND model = ?", [basis, multiple, model]).fetchone()
    return dict(zip(cols, row))


def test_two_variable_fit_by_hand(toy):
    f = fit(toy, "roic + revenue_growth")
    assert f["engine"] == "numpy" and f["n"] == 5
    assert (f["intercept"], f["slope_1"], f["slope_2"]) == pytest.approx((3, 50, 60), abs=1e-9)
    # Two degrees of freedom (5 companies, 3 coefficients): s^2 = 6 / 2 = 3.
    assert f["residual_se"] == pytest.approx(math.sqrt(3), abs=1e-12)
    assert f["r_squared"] == pytest.approx(1 - 6 / 74, abs=1e-12)
    assert f["slope_1_se"] == pytest.approx(math.sqrt(3 / 0.02), abs=1e-9)       # 12.25
    assert f["slope_2_se"] == pytest.approx(math.sqrt(3 / 0.005), abs=1e-9)      # 24.49
    # 1/5 + 0.20^2 / 0.02 + 0.05^2 / 0.005 = 0.2 + 2 + 0.5 = 2.7
    assert f["intercept_se"] == pytest.approx(math.sqrt(3 * 2.7), abs=1e-9)      # 2.85


def test_one_variable_fits_by_hand(toy):
    # On ROIC alone: slope 1.0 / 0.02 = 50, intercept 16 - 10 = 6, 50 of the 74
    # explained, s^2 = 24 / 3 = 8, slope error sqrt(8 / 0.02) = 20.
    f = fit(toy, "roic")
    assert f["engine"] == "duckdb" and f["n"] == 5 and f["slope_2"] is None
    assert (f["intercept"], f["slope_1"], f["slope_1_se"]) == pytest.approx((6, 50, 20), abs=1e-9)
    assert f["r_squared"] == pytest.approx(50 / 74, abs=1e-12)
    assert f["intercept_se"] == pytest.approx(math.sqrt(8 * (0.2 + 2)), abs=1e-9)
    # On growth alone: slope 60, intercept 13, 0.3 x 60 = 18 of the 74, s^2 = 56 / 3.
    g = fit(toy, "revenue_growth")
    assert (g["intercept"], g["slope_1"]) == pytest.approx((13, 60), abs=1e-9)
    assert g["r_squared"] == pytest.approx(18 / 74, abs=1e-12)
    assert g["residual_se"] == pytest.approx(math.sqrt(56 / 3), abs=1e-9)


def test_fitted_multiples_residuals_and_values_by_hand(toy):
    rows = {t: r for t, *r in toy.execute(
        "SELECT ticker, actual_multiple, fitted_multiple, residual, value_per_share, price "
        "FROM mart.warranted_multiples WHERE included").fetchall()}
    assert sorted(rows) == sorted(TOY)
    for t, (actual, fitted, residual, value, price) in rows.items():
        assert fitted == pytest.approx(FITTED[t], abs=1e-9)
        assert residual == pytest.approx(TOY[t][2] - FITTED[t], abs=1e-9)
        assert value == pytest.approx(VALUE[t], abs=1e-9)
        # The bridge at the actual multiple gives back the price.
        assert (actual * 100 - 100) / 50 == pytest.approx(price, abs=1e-9)


def test_companies_left_out_by_hand(toy):
    got = dict(toy.execute("SELECT ticker, excluded_reason FROM mart.warranted_multiples WHERE basis = 'fy' "
                           "AND multiple = 'ev_ebit' AND NOT included").fetchall())
    assert got == LEFT_OUT
    low, high = toy.execute("SELECT DISTINCT fence_low, fence_high FROM mart.warranted_multiples "
                            "WHERE basis = 'fy' AND multiple = 'ev_ebit'").fetchone()
    assert (low, high) == (-50.75, 85.25)
    assert toy.execute("SELECT count(fitted_multiple), count(residual), count(value_per_share) "
                       "FROM mart.warranted_multiples WHERE NOT included").fetchone() == (0, 0, 0)
    # No EPS and no quarters: the other three regressions have nobody, and say so.
    assert toy.execute("SELECT count(*) FROM mart.warranted_multiples WHERE included AND "
                       "NOT (basis = 'fy' AND multiple = 'ev_ebit')").fetchone() == (0,)
    assert toy.execute("SELECT count(*) FROM mart.warranted_fits").fetchone() == (3,)


def test_negative_capital_and_a_missing_figure_are_left_out():
    con = toy_warehouse({"N": dict(roic=-3.0, growth=0.1, multiple=13.25, ebit=100.0, equity=-500.0),
                         "R": dict(roic=0.2, growth=None, multiple=21.25, ebit=100.0)})
    got = dict(con.execute("SELECT ticker, excluded_reason FROM mart.warranted_multiples WHERE basis = 'fy' "
                           "AND multiple = 'ev_ebit' AND ticker IN ('N', 'R')").fetchall())
    # N: equity -500 + debt 150 - cash 50 = -400 of invested capital.
    assert got == {"N": "ROIC on invested capital that is not positive",
                   "R": "revenue growth not available"}
    assert fit(con, "roic + revenue_growth")["slope_1"] == pytest.approx(50, abs=1e-9)
    con.close()


def test_least_squares_refuses_what_it_cannot_fit():
    assert mu.least_squares([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], [1.0, 0.0, 1.0]) is None   # no freedom left
    line = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert mu.least_squares([1.0, 2.0, 4.0, 3.0, 5.0], line, [2 * x for x in line]) is None    # collinear
    assert mu.least_squares([7.0] * 5, line) is None                                 # nothing to explain
    f = mu.least_squares([3.0, 5.0, 7.0, 9.0], [1.0, 2.0, 3.0, 4.0])                  # y = 1 + 2x
    assert f.coefficients == pytest.approx((1, 2)) and f.r_squared == pytest.approx(1)


# ------------------------------------------------------------------ the universe

def test_numpy_duckdb_and_plain_python_agree_within_1e_9(wh):
    for basis, multiple, n1, n2 in (("fy", "ev_ebit", "roic", "revenue_growth"),
                                    ("fy", "pe", "revenue_growth", "payout"),
                                    ("ttm", "ev_ebit", "roic", "revenue_growth"),
                                    ("ttm", "pe", "revenue_growth", "payout")):
        y, x1, x2 = zip(*wh.execute(
            "SELECT actual_multiple, input_1, input_2 FROM mart.warranted_sample "
            "WHERE included AND basis = ? AND multiple = ? ORDER BY ticker", [basis, multiple]).fetchall())
        for model, columns in ((n1, [x1]), (n2, [x2]), (f"{n1} + {n2}", [x1, x2])):
            stored = fit(wh, model, basis, multiple)
            ours, plain = mu.least_squares(y, *columns), bench.ols(list(y), [list(c) for c in columns])
            want = [stored["intercept"], stored["slope_1"], stored["slope_2"]][:len(columns) + 1]
            errors = [stored["intercept_se"], stored["slope_1_se"], stored["slope_2_se"]][:len(columns) + 1]
            assert ours.coefficients == pytest.approx(want, abs=1e-9)
            assert [plain["intercept"], *plain["slopes"]] == pytest.approx(want, abs=1e-9)
            assert ours.standard_errors == pytest.approx(errors, abs=1e-9)
            assert ours.r_squared == pytest.approx(stored["r_squared"], abs=1e-9)
            assert ours.n == stored["n"] == len(y)


def test_the_left_out_list_of_the_latest_fiscal_year(wh):
    s = bench.warranted_summary(wh)
    assert s["coefficients_within_1e-9"]
    ev, pe = s["left_out"]["fy"]["ev_ebit"], s["left_out"]["fy"]["pe"]
    assert ev["multiple beyond eight interquartile ranges"] == ["AMD", "TSLA"]
    assert ev["ROIC on invested capital that is not positive"] == ["BKNG"]
    assert pe["multiple beyond eight interquartile ranges"] == ["PANW", "PLTR", "TSLA"]
    assert pe["diluted EPS not available"] == ["ABNB", "V"]
    assert len(ev["finance company (SIC 6000 to 6799)"]) == 24
    fits = s["fits"]["fy"]
    for key, out in (("ev_ebit", ev), ("pe", pe)):
        assert next(iter(fits[key].values()))["n"] + sum(map(len, out.values())) == 100
    assert s["without_extreme_figures"]["fy"]["ev_ebit"]["dropped"] == ["MCK", "MU"]
    assert "R-squared" in bench.warranted_report(s) and "without MCK, MU" in bench.warranted_report(s)


def test_payout_rules(wh):
    got = {t: p for t, p in wh.execute("SELECT ticker, input_2 FROM mart.warranted_sample "
                                       "WHERE basis = 'fy' AND multiple = 'pe'").fetchall()}
    div, ni = wh.execute("SELECT dividends_paid, net_income FROM mart.fundamentals_wide WHERE ticker = 'KO' "
                         "ORDER BY fiscal_year DESC LIMIT 1").fetchone()
    assert got["KO"] == pytest.approx(div / ni, abs=1e-15)
    # Netflix tags no dividends and no ex-date is stored: it paid none.
    assert got["NFLX"] == 0
    # TTM: Coca-Cola's dividends per share over the four quarters x its shares.
    start, end, ttm_ni = wh.execute("SELECT window_start, period_end, net_income FROM mart.ttm "
                                    "WHERE ticker = 'KO' AND is_latest").fetchone()
    dps, count = wh.execute("SELECT sum(amount), count(*) FROM raw.dividends WHERE symbol = 'KO' "
                            "AND ex_date BETWEEN ? AND ?", [start, end]).fetchone()
    shares = wh.execute("SELECT shares FROM raw.shares_outstanding WHERE ticker = 'KO'").fetchone()[0]
    ttm = wh.execute("SELECT input_2 FROM mart.warranted_sample WHERE ticker = 'KO' AND basis = 'ttm' "
                     "AND multiple = 'pe'").fetchone()[0]
    assert count == 4 and ttm == pytest.approx(dps * shares / ttm_ni, rel=1e-12)


def test_value_per_share_goes_through_the_existing_bridge(wh):
    for (t,) in wh.execute("SELECT DISTINCT ticker FROM mart.warranted_multiples WHERE included").fetchall():
        company = mu.financials(wh, t)
        for w in mu.warranted(wh, t):
            if w.value_per_share is not None:
                point = mu.apply(company, mu.BY_KEY[w.multiple], w.fitted_multiple)
                assert w.value_per_share == pytest.approx(point.per_share, rel=1e-9), (t, w.multiple)


def test_no_price_no_warranted_multiple(wh_unpriced):
    reasons = {w.excluded_reason for w in mu.warranted(wh_unpriced, "NVDA")}
    assert reasons == {"no stored close"}


# ------------------------------------------------------------------ football field

def _row(**kw):
    base = dict(multiple="ev_ebit", included=True, excluded_reason=None, actual_multiple=12.0,
                fitted_multiple=11.0, residual=1.0, value_per_share=20.0, value_reason=None,
                input_1_name="roic", input_1=0.1, input_2_name="revenue_growth", input_2=0.05,
                fence_high=85.25, n=5, r_squared=68 / 74, residual_se=math.sqrt(3), intercept=3.0,
                slope_1=50.0, slope_2=-60.0)
    return mu.Warranted(**{**base, **kw})


def test_football_row_spans_the_two_values_or_gives_the_reason():
    pe = _row(multiple="pe", value_per_share=26.0)
    r = mu.warranted_range([_row(), pe])
    assert (r.low, r.high, r.kind) == (20.0, 26.0, "warranted")
    out = _row(multiple="pe", included=False, excluded_reason="loss: earnings not positive",
               fitted_multiple=None, residual=None, value_per_share=None,
               value_reason="loss: earnings not positive")
    r = mu.warranted_range([_row(), out])
    assert r.low == r.high == 20.0 and "P/E: loss: earnings not positive" in r.detail
    assert mu.warranted_range([out]).reason == "not available: loss: earnings not positive"
    fig = fv.football_figure([r], None, None, None)
    assert [t.name for t in fig.data if t.type == "scatter" and t.name] == ["Warranted multiples, one multiple"]


def test_warranted_table_prints_the_equation_with_its_signs():
    text = str(fv.warranted_table([_row()]))
    assert "3.00 + 50.00 x ROIC - 60.00 x revenue growth; n = 5, R-squared 0.919, standard error 1.7x" in text
    assert "ROIC 10.0%, revenue growth 5.0%" in text and "'11.00x'" in text and "'1.00x'" in text


# ------------------------------------------------------------------ scatter and screener

NONE = [None] * len(scr.METRICS)


def test_scatter_line_and_band_by_hand():
    # The toy's one-variable fit on ROIC: 6 + 50 x ROIC, s^2 = 8, slope error 20.
    line = sc.FitLine("ev_ebit", "roic", 5, 50 / 74, math.sqrt(8), 6.0, 50.0, 20.0, 0.10, 0.30, 0.20)
    # t(0.975, 3) = 3.182446. At the mean only the first term: sqrt(8 / 5) = 1.264911.
    low, high = line.band(0.20)
    assert (low, high) == pytest.approx((16 - 3.182446 * 1.264911, 16 + 3.182446 * 1.264911), abs=1e-5)
    # At 30%: sqrt(8 x (1/5 + 0.01 / 0.02)) = sqrt(5.6) = 2.366432.
    assert line.band(0.30)[1] - 21 == pytest.approx(3.182446 * 2.366432, abs=1e-5)
    # Five points to draw it over (evenly spread, so no axis cut).
    rows = [{"ticker": t, "name": t, "sic": "2000", "ev_ebit": m, "roic": r} for t, r, m in
            (("A", 0.10, 12.0), ("C", 0.15, 13.0), ("E", 0.20, 14.0), ("D", 0.25, 19.0), ("B", 0.30, 22.0))]
    plot = sc.plot_data(rows, "ev_ebit", "roic", fit=line)
    assert [round(v, 9) for v in (plot.line()[0][0], plot.line()[-1][0])] == [0.10, 0.30]
    fig = json.loads(scatter_figure(plot).to_json())
    drawn = {t["name"]: t for t in fig["data"]}
    assert drawn["Regression line (5)"]["x"][0] == pytest.approx(11)       # 6 + 50 x 0.10, on the x axis
    assert drawn["Regression line (5)"]["y"][0] == pytest.approx(10)       # percent
    assert drawn["95% band, upper edge"]["fill"] == "tonextx"
    turned = scatter_figure(sc.plot_data(rows, "roic", "ev_ebit", fit=line))
    assert next(t for t in turned.data if t.uid == "fit-upper").fill == "tonexty"
    # A log axis cannot hold an edge at or below zero: those points are not drawn.
    # At 10% the lower edge is 11 - 7.53 > 0; with twice the error it is below.
    wide = sc.FitLine("ev_ebit", "roic", 5, 0.2, 2 * math.sqrt(8), 6.0, 50.0, 40.0, 0.10, 0.30, 0.20)
    log = sc.plot_data(rows, "ev_ebit", "roic", fit=wide, log=True).line()
    assert 0 < len(log) < sc.LINE_POINTS and all(r[2] > 0 for r in log)


def test_scatter_draws_the_stored_fit_only_for_its_axes(wh):
    fig, text, plot = scatter_panel(wh, "ev_ebit", "roic", [], True, False, NONE, NONE, [])
    f = fit(wh, "roic")
    assert (plot.fit.intercept, plot.fit.slope, plot.fit.n) == (f["intercept"], f["slope_1"], f["n"])
    assert f"Regression line over {f['n']} non-finance companies" in text
    assert f"R-squared {f['r_squared']:.3f}" in text
    line = next(t for t in fig.data if t.uid == "fit-line")
    for x, y in zip(line.x, line.y):
        assert x == pytest.approx(f["intercept"] + f["slope_1"] * y / 100, abs=1e-9)
    for x, y, period in (("ev_ebit", "gross_margin", "fy"), ("pe", "roic", "fy"), ("ev_ebit", "roic", "cal")):
        fig, text, plot = scatter_panel(wh, x, y, [], True, False, NONE, NONE, [], period)
        assert plot.fit is None and "Regression line" not in text
        assert not [t for t in fig.data if (t.uid or "").startswith("fit-")]
    # The line follows the period and either orientation.
    _, _, ttm = scatter_panel(wh, "revenue_growth", "pe", [], True, False, NONE, NONE, [], "ttm")
    assert ttm.fit.intercept == fit(wh, "revenue_growth", "ttm", "pe")["intercept"]


def test_residual_column_and_filter(wh):
    for period in ("fy", "ttm"):
        stored = {(t, m): r for t, m, r in wh.execute(
            "SELECT ticker, multiple, residual FROM mart.warranted_multiples WHERE basis = ?",
            [period]).fetchall()}
        rows = scr.universe(wh, period)
        assert all(r["ev_ebit_residual"] == stored[(r["ticker"], "ev_ebit")]
                   and r["pe_residual"] == stored[(r["ticker"], "pe")] for r in rows)
    assert all(r["pe_residual"] is None for r in scr.universe(wh, "cal"))
    # Companies at least 10 turns below their warranted P/E.
    maxs = list(NONE)
    maxs[[m.key for m in scr.METRICS].index("pe_residual")] = -10
    shown, _ = screener_result(wh, NONE, maxs, ["exclude"], [{"column_id": "pe_residual", "direction": "asc"}])
    want = [t for (t,) in wh.execute("SELECT ticker FROM mart.warranted_multiples WHERE basis = 'fy' AND "
                                     "multiple = 'pe' AND residual <= -10 ORDER BY residual").fetchall()]
    assert want and [d["ticker"].split("]")[0][1:] for d in shown] == want
    assert shown[0]["pe_residual"].startswith("-") and shown[0]["pe_residual"].endswith("x")


# ------------------------------------------------------------------ the checks catch a wrong value

def test_the_view_trace_fails_on_a_moved_warranted_bar(wh, monkeypatch):
    from equity_desk import view_trace as vt
    clean = vt.run(wh, tickers=["KO"])
    assert not clean.failures
    real = mu.warranted_range
    monkeypatch.setattr(mu, "warranted_range",
                        lambda rows: replace(real(rows), high=real(rows).high + 1))
    bad = vt.run(wh, tickers=["KO"]).failures
    assert [f["where"] for f in bad] == ["football Warranted (regression) high"]


def test_the_evaluation_family_catches_a_changed_figure(wh):
    from equity_desk import evaluation as E
    raw, facts = E.load_raw(), E._facts(wh)
    values = E.traced_values(facts, raw)
    _, quarters = E.quarter_checks(wh, raw)
    fam = E.warranted_checks(wh, values, quarters, facts, raw)
    # 400 rows x 10 measures + 12 fits x 9 statistics.
    assert (fam.checked, fam.passed) == (4108, 4108)
    wh.execute("CREATE TEMP TABLE kept AS FROM mart.warranted_multiples")
    try:
        wh.execute("UPDATE mart.warranted_multiples SET residual = residual + 0.001 "
                   "WHERE ticker = 'KO' AND basis = 'ttm' AND multiple = 'pe'")
        fam = E.warranted_checks(wh, values, quarters, facts, raw)
        assert fam.checked - fam.passed == 1
        assert (fam.failures[0]["ticker"], fam.failures[0]["measure"]) == ("KO", "residual")
    finally:
        wh.execute("CREATE OR REPLACE TABLE mart.warranted_multiples AS FROM kept")
        wh.execute("DROP TABLE kept")
