"""The synthetic credit rating (credit.py, mart.credit_metrics) and the
synthetic cost of debt switch of the DCF.

Worked by hand from the 10-Ks: Coca-Cola (FY2025, 10-K accession
0001628280-26-010047) and CVS Health, a highly levered company (net debt
over six times EBITDA; FY2025, 10-K accession 0000064803-26-000010). The
10-year Treasury on the DCF's date is the stored par yield of 2026-12-21,
5.02%.
"""

import csv
import statistics
from dataclasses import replace
from pathlib import Path

import pytest

from equity_desk import backtest, config, credit
from equity_desk import projection as pj
from equity_desk import valuation as val
from equity_desk import workbook as xw
from equity_desk.views import attribution as av
from equity_desk.views import credit as cv
from equity_desk.views import dcf as dv

N = len(val.SPECS)
TABLE = credit.table()
# The bands as the page prints them: (greater than, <= to, rating, spread in %).
PRINTED = [
    (-100000, 0.199999, "D2/D", 19.00), (0.2, 0.649999, "C2/C", 16.00),
    (0.65, 0.799999, "Ca2/CC", 12.61), (0.8, 1.249999, "Caa/CCC", 8.85),
    (1.25, 1.499999, "B3/B-", 5.09), (1.5, 1.749999, "B2/B", 3.21),
    (1.75, 1.999999, "B1/B+", 2.75), (2, 2.2499999, "Ba2/BB", 1.84),
    (2.25, 2.49999, "Ba1/BB+", 1.38), (2.5, 2.999999, "Baa2/BBB", 1.11),
    (3, 4.249999, "A3/A-", 0.89), (4.25, 5.499999, "A2/A", 0.78),
    (5.5, 6.499999, "A1/A+", 0.70), (6.5, 8.499999, "Aa2/AA", 0.55),
    (8.5, 100000, "Aaa/AAA", 0.40),
]


def sql_rating(wh, coverage: float):
    """The band mart.credit_metrics' join gives a coverage, run on one value."""
    return wh.execute("""
        WITH bands AS (
            SELECT position, rating, spread,
                   CASE WHEN position = min(position) OVER () THEN -1e300
                        ELSE coverage_greater_than END AS band_from,
                   coalesce(lead(coverage_greater_than) OVER (ORDER BY position), 1e300) AS band_to
            FROM raw.coverage_ratings)
        SELECT rating, spread FROM bands WHERE ? >= band_from AND ? < band_to""",
                      [coverage, coverage]).fetchall()


# ---------------------------------------------------------------- the table

def test_the_committed_table_is_the_published_one_with_its_source():
    rows = list(csv.DictReader(config.RATINGS_FILE.open()))
    assert [(float(r["coverage_greater_than"]), float(r["coverage_up_to"]), r["rating"],
             float(r["spread_pct"])) for r in rows] == PRINTED
    assert {r["source_url"] for r in rows} == {
        "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html"}
    assert {(r["data_as_of"], r["retrieved"]) for r in rows} == {("January 2026", "2026-12-27")}
    # Each printed upper bound sits just under the next band's lower bound.
    for (_, up, _, _), (lo, _, _, _) in zip(PRINTED, PRINTED[1:]):
        assert 0 < lo - up <= 0.0000101   # 2.49999 to 2.5 is the widest
    # Higher coverage, lower spread, all the way up.
    spreads = [b.spread for b in TABLE.bands]
    assert spreads == sorted(spreads, reverse=True)


EDGES = [b.greater_than for b in TABLE.bands[1:]]


@pytest.mark.parametrize("i,edge", list(enumerate(EDGES, start=1)))
def test_every_band_edge_at_and_either_side(wh, i, edge):
    """At an edge the coverage takes the band above it; just under, the one
    below; just over, the one above. SQL and Python agree at all three."""
    below, above = TABLE.bands[i - 1], TABLE.bands[i]
    for coverage, want in ((edge - 1e-9, below), (edge, above), (edge + 1e-9, above),
                           (below.up_to, below)):
        got = credit.rate(coverage)
        assert got.rating == want.rating, coverage
        assert sql_rating(wh, coverage) == [(want.rating, pytest.approx(want.spread))]


def test_the_open_ends():
    assert credit.rate(-1e9).rating == "D2/D"        # far below the printed -100000
    assert credit.rate(-2.03).rating == "D2/D"       # an operating loss
    assert credit.rate(0.0).rating == "D2/D"
    assert credit.rate(1e9).rating == "Aaa/AAA"
    assert credit.rate(8.5).spread == pytest.approx(0.004)


def test_python_and_sql_agree_on_every_stored_row(wh):
    rows = wh.execute("SELECT interest_coverage, rating, default_spread FROM mart.credit_metrics "
                      "WHERE interest_coverage IS NOT NULL").fetchall()
    assert len(rows) == 561
    for cov, rating, spread in rows:
        b = credit.rate(cov)
        assert (b.rating, b.spread) == (rating, pytest.approx(spread))


# ---------------------------------------------------------------- worked by hand

def test_coca_cola_fy2025_by_hand(wh):
    # Operating income $13,762m / interest expense $1,654m = 8.3204x: at or
    # above 6.5 and below 8.5, so Aa2/AA with a 0.55% default spread.
    r = {x["fiscal_year"]: x for x in credit.rows(wh, "KO")}[2025]
    assert (r["ebit"], r["interest_expense"]) == (13_762e6, 1_654e6)
    assert r["interest_coverage"] == pytest.approx(13_762 / 1_654) == pytest.approx(8.32044, abs=5e-6)
    assert (r["rating"], r["default_spread"]) == ("Aa2/AA", pytest.approx(0.0055))
    # Net debt: $42,119m + $3,373m debt - $10,270m cash = $35,222m; EBITDA
    # $13,762m + $1,050m depreciation = $14,812m; 2.378x.
    assert r["net_debt"] == 35_222e6 and r["ebitda"] == 14_812e6
    assert r["net_debt_to_ebitda"] == pytest.approx(2.37794, abs=5e-6)
    # Debt / capital: $45,492m / ($45,492m + $32,169m equity) = 58.58%.
    assert r["debt_to_capital"] == pytest.approx(45_492 / 77_661)
    assert round(r["debt_to_capital"], 4) == 0.5858
    # FY2024 was A1/A+: $9,992m / $1,656m = 6.03x.
    assert {x["fiscal_year"]: x for x in credit.rows(wh, "KO")}[2024]["rating"] == "A1/A+"

    inputs = val.company_inputs(wh, "KO")
    assert (inputs.risk_free, inputs.risk_free_date) == (pytest.approx(0.0502), "2026-12-21")
    # Synthetic: 5.02% + 0.55% = 5.57%. Default: $1,654m / average debt
    # (($42,375m + $2,147m) + $45,492m) / 2 = $45,007m = 3.675%.
    assert inputs.synthetic_cost_of_debt == pytest.approx(0.0557)
    assert inputs.defaults["cost_of_debt"].value == pytest.approx(1_654 / 45_007)
    chk = credit.check(inputs)
    assert chk.gap == pytest.approx(0.0557 - 1_654 / 45_007)
    assert round(chk.gap * 100, 2) == 1.90 and chk.differs
    text = chk.sentence()
    assert "8.32x maps to Aa2/AA" in text and "5.57%, 1.90 points above the 3.67%" in text
    assert "fixed-rate" in text and "capitalised" in text and "late in the year" in text


def test_cvs_highly_levered_by_hand(wh):
    # Operating income $4,660m / interest expense $3,119m = 1.494x: at or
    # above 1.25 and below 1.5, so B3/B-, a 5.09% default spread.
    r = {x["fiscal_year"]: x for x in credit.rows(wh, "CVS")}[2025]
    assert (r["ebit"], r["interest_expense"]) == (4_660e6, 3_119e6)
    assert r["interest_coverage"] == pytest.approx(1.49407, abs=5e-6)
    assert (r["rating"], r["default_spread"]) == ("B3/B-", pytest.approx(0.0509))
    # Net debt $60,502m + $4,068m - $8,453m = $56,117m over EBITDA $4,660m +
    # $4,606m = $9,266m: 6.056x. Debt / capital $64,570m / $139,784m = 46.19%.
    assert r["net_debt_to_ebitda"] == pytest.approx(56_117 / 9_266)
    assert round(r["net_debt_to_ebitda"], 3) == 6.056
    assert r["debt_to_capital"] == pytest.approx(64_570 / 139_784)
    # A year earlier coverage was $8,516m / $2,958m = 2.88x, Baa2/BBB.
    assert {x["fiscal_year"]: x for x in credit.rows(wh, "CVS")}[2024]["rating"] == "Baa2/BBB"

    inputs = val.company_inputs(wh, "CVS")
    # 5.02% + 5.09% = 10.11%, against $3,119m / (($66,270m + $64,570m) / 2 =
    # $65,420m) = 4.768%: 5.34 points apart.
    assert inputs.synthetic_cost_of_debt == pytest.approx(0.1011)
    assert inputs.defaults["cost_of_debt"].value == pytest.approx(3_119 / 65_420)
    chk = credit.check(inputs)
    assert round(chk.gap * 100, 2) == 5.34
    assert "10.11%, 5.34 points above the 4.77%" in chk.sentence()

    # The switch: after-tax 10.11% x (1 - tax) in the WACC instead of 4.77%.
    off = inputs.assumptions(dv.overrides_from_sliders([None] * N, inputs=inputs))
    on = inputs.assumptions(dv.overrides_from_sliders([None] * N, inputs=inputs, synthetic=True))
    assert on.uses_synthetic_debt and not off.uses_synthetic_debt
    assert on.debt_cost == pytest.approx(0.1011) and off.debt_cost == off.cost_of_debt
    w, ke, t = on.debt_weight, on.cost_of_equity, on.tax_rate
    assert on.wacc == pytest.approx((1 - w) * ke + w * 0.1011 * (1 - t))
    assert round(on.wacc, 4) == 0.0793 and round(off.wacc, 4) == 0.0625
    assert round(val.dcf(inputs.base, off).per_share, 2) == 105.47
    assert round(val.dcf(inputs.base, on).per_share, 2) == 63.70
    # RONIC stays at the default 6.25% WACC, so at the 7.93% WACC new capital
    # earns less than it costs; under the old terminal rule $181.08 and $112.00.
    assert on.ronic == off.ronic == pytest.approx(off.wacc, rel=1e-12)
    assert round(val.dcf(inputs.base, replace(off, ronic_rule=False)).per_share, 2) == 181.08
    assert round(val.dcf(inputs.base, replace(on, ronic_rule=False)).per_share, 2) == 112.00


# ---------------------------------------------------------------- exclusions and gaps

@pytest.mark.parametrize("ticker,words", [
    ("JPM", "is a bank or lender"), ("WFC", "is a bank or lender"),
    ("PGR", "is an insurer"), ("BRK-B", "is an insurer"), ("UNH", "is an insurer"),
    ("GS", "is a broker, exchange or asset manager"), ("PLD", "is real estate"),
])
def test_banks_and_insurers_get_the_reason_they_are_excluded(wh, ticker, words):
    rows = credit.rows(wh, ticker)
    assert rows
    for r in rows:
        assert r["interest_coverage"] is None and r["rating"] is None
        assert r["net_debt_to_ebitda"] is None and r["debt_to_capital"] is None
        assert words in r["excluded_reason"] and r["coverage_reason"] == r["excluded_reason"]
    box, _ = cv.credit_block(wh, val.company_inputs(wh, ticker))
    assert words in str(box)


def test_missing_zero_and_negative_interest_have_reasons(wh):
    latest = {t: credit.rows(wh, t)[-1] for t in ("AAPL", "PANW", "DIS", "JNJ")}
    assert latest["AAPL"]["coverage_reason"] == "no interest expense tagged in FY2026"
    assert "is $0 in FY2026" in latest["PANW"]["coverage_reason"]
    assert "tagged as negative in FY2026" in latest["DIS"]["coverage_reason"]
    assert latest["JNJ"]["coverage_reason"] == "no operating income (EBIT) tagged in FY2025"
    # No rating, so the switch changes nothing and says so nowhere it cannot.
    a = val.company_inputs(wh, "AAPL")
    on = a.assumptions(dv.overrides_from_sliders([None] * N, inputs=a, synthetic=True))
    assert not on.synthetic_debt and on.debt_cost == on.cost_of_debt
    assert "no interest expense tagged" in credit.check(a).sentence()


def test_a_negative_equity_has_no_debt_to_capital(wh):
    # Debt lines tagged and book equity not positive (buybacks beyond
    # retained profit, as at McDonald's and Starbucks): no ratio, the reason.
    rows = wh.execute("SELECT debt_to_capital, debt_capital_reason FROM mart.credit_metrics "
                      "WHERE equity <= 0 AND total_debt IS NOT NULL AND excluded_reason IS NULL"
                      ).fetchall()
    assert len(rows) == 64
    assert all(d is None and why.startswith("book equity is not positive") for d, why in rows)
    assert "MCD" in {t for (t,) in wh.execute("SELECT ticker FROM mart.credit_metrics WHERE "
                                               "debt_capital_reason LIKE 'book equity%'").fetchall()}


# ---------------------------------------------------------------- the switch everywhere

def test_the_waterfall_gives_the_switch_the_whole_change(wh):
    ko = val.company_inputs(wh, "KO")
    values, _ = dv.slider_state(ko)
    default = ko.assumptions({})
    on = ko.assumptions(dv.overrides_from_sliders(values, False, True, ko, True))
    att = val.attribution(ko.base, default, on)
    assert [p.key for p in att.parts] == [val.SYNTHETIC_DEBT]
    assert att.parts[0].effect == pytest.approx(val.dcf(ko.base, on).per_share
                                                - val.dcf(ko.base, default).per_share)
    assert round(att.parts[0].effect, 2) == -1.93
    fig, note = av.dcf_attribution(ko, values, False, True, synthetic=True)
    assert "Synthetic cost of debt" in str(fig.to_dict())
    # Moved with the cost of debt slider, the slider's own effect is halved
    # by Shapley (it matters only while the switch is off).
    moved = list(values)
    moved[[s.key for s in val.SPECS].index("cost_of_debt")] = 6.0
    cur = ko.assumptions(dv.overrides_from_sliders(moved, False, True, ko, True))
    parts = {p.key: p.effect for p in val.attribution(ko.base, default, cur).parts}
    alone = val.dcf(ko.base, replace(default, cost_of_debt=0.06)).per_share \
        - val.dcf(ko.base, default).per_share
    assert parts["cost_of_debt"] == pytest.approx(alone / 2)
    assert sum(parts.values()) == pytest.approx(val.dcf(ko.base, cur).per_share
                                                - val.dcf(ko.base, default).per_share)


def test_the_tornado_says_the_slider_is_unused_with_the_switch_on(wh):
    ko = val.company_inputs(wh, "KO")
    on = ko.assumptions(dv.overrides_from_sliders([None] * N, inputs=ko, synthetic=True))
    bar = next(b for b in val.tornado(ko.base, on).bars if b.key == "cost_of_debt")
    assert bar.swing == 0 and "synthetic cost of debt (switch on)" in bar.reason


def test_the_projection_charges_interest_at_the_synthetic_rate(wh):
    ko = val.company_inputs(wh, "KO")
    on = ko.assumptions(dv.overrides_from_sliders([None] * N, inputs=ko, synthetic=True))
    p = pj.project(pj.company_rows(wh, "KO"), ko.base, on)
    first = p.projected[0]
    assert first.interest == pytest.approx(0.0557 * ko.base.total_debt)


def test_the_workbook_with_the_switch_on_equals_the_app(wh, tmp_path):
    from test_workbook import LINES, dcf_matches, evaluated_without_error, no_typed_results, recalc
    for ticker in ("KO", "CVS"):
        inputs = val.company_inputs(wh, ticker)
        values, _ = dv.slider_state(inputs)
        over = dv.overrides_from_sliders(values, False, True, inputs, True)
        calc = recalc(xw.company_dcf_xlsx(wh, ticker, over), tmp_path, f"{ticker}.xlsx")
        evaluated_without_error(calc)
        no_typed_results(calc)
        a = inputs.assumptions(over)
        assert dcf_matches(calc, inputs.base, a, pj.company_rows(wh, ticker)) == LINES
        assert calc.get("UseSyntheticDebt") == 1
        assert calc.get("Coverage") == pytest.approx(inputs.credit.coverage)
        assert calc.get("SyntheticRating") == inputs.credit.rating
        assert calc.get("SyntheticSpread") == pytest.approx(inputs.credit.spread)
        assert calc.get("DebtCost") == pytest.approx(inputs.synthetic_cost_of_debt)
    assert round(calc.get("ValuePerShare"), 2) == 63.70             # CVS
    # Off: DebtCost is the slider's cost of debt.
    over = dv.overrides_from_sliders(values, False, True, inputs, False)
    calc = recalc(xw.company_dcf_xlsx(wh, "CVS", over), tmp_path, "off.xlsx")
    assert calc.get("UseSyntheticDebt") == 0
    assert calc.get("DebtCost") == pytest.approx(inputs.assumptions(over).cost_of_debt)
    assert round(calc.get("ValuePerShare"), 2) == 105.47


# ---------------------------------------------------------------- the card

def test_the_credit_section_shows_the_history_and_both_costs(wh):
    ko = val.company_inputs(wh, "KO")
    box, fig = cv.credit_block(wh, ko, synthetic_on=False)
    text = str(box)
    for part in ("8.32x", "Aa2/AA", "0.55%", "5.57%", "3.67%", "+1.90 points", "2.38x",
                 "58.6%", "the cost of debt slider (switch off)", "January 2026", "2026-12-27"):
        assert part in text, part
    rows = credit.rows(wh, "KO")
    tr = fig.data[0]
    assert list(tr.x) == [f"FY{r['fiscal_year']}" for r in rows]
    assert list(tr.y) == [cv.drawn(r["interest_coverage"]) for r in rows]
    assert "synthetic (switch on)" in str(cv.credit_block(wh, ko, synthetic_on=True)[0])


def test_a_coverage_off_the_axis_is_drawn_at_its_edge(wh):
    rows = credit.rows(wh, "NVDA")
    _, fig = cv.credit_block(wh, val.company_inputs(wh, "NVDA"))
    tr = fig.data[0]
    big = [i for i, r in enumerate(rows) if (r["interest_coverage"] or 0) > cv.CAP]
    assert big
    for i in big:
        assert tr.y[i] == cv.CAP and tr.marker.symbol[i] == "triangle-up"
        assert tr.customdata[i][1] == cv.fmt_x(rows[i]["interest_coverage"])
        assert "drawn at the 12x edge" in tr.customdata[i][3]


# ---------------------------------------------------------------- the backtest

def test_the_backtest_reports_the_gap_with_the_switch_on_and_off(wh):
    b = backtest.run(wh)
    rated = [c for c in b["case_list"] if c["synthetic_gap"] is not None]
    assert b["cases_synthetic"] == len(rated) == 287
    assert b["median_abs_gap_synthetic"] == statistics.median(abs(c["synthetic_gap"]) for c in rated)
    assert b["median_abs_gap_rated_off"] == statistics.median(abs(c["gap"]) for c in rated)
    assert round(b["median_abs_gap_synthetic"], 3) == 0.578
    assert round(b["median_abs_gap_rated_off"], 3) == 0.568
    # No finance filer gets a synthetic rating.
    fin = {t for (t, sic) in wh.execute("SELECT ticker, sic FROM raw.companies").fetchall()
           if str(sic).startswith(val.FINANCE_SIC_PREFIXES)}
    assert not {c["ticker"] for c in rated} & fin
    for c in rated:
        assert c["synthetic_cost_of_debt"] == pytest.approx(
            c["risk_free"] + {x.rating: x for x in TABLE.bands}[c["synthetic_rating"]].spread)
    assert "synthetic cost of debt (switch on) on the 287 cases" in backtest.report(b)
