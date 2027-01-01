"""The currency scores (currencies.py, mart.currency_factor_inputs,
currency_factors and currency_scores) and the Currencies tab.

One month is worked by hand from the published figures; the rest checks that
no score looks ahead, that the parts add up, that a missing input is never a
zero, and what the tab says about itself.
"""

from __future__ import annotations

import random
import re
from math import prod, sqrt

import duckdb
import pytest
from dash import no_update

from equity_desk import config, currencies as cu, currency_trace, macro
from equity_desk import view_trace as vt
from equity_desk.warehouse import _manifest as read_manifest
from equity_desk.transform import load_models, render
from equity_desk.views import address, currencies as view, segments
from equity_desk.views.navigation import open_from_link

DAY = "2026-12-31"
MODELS = ("stg_macro_observations", "stg_macro_values", "macro_monthly", "currency_factor_inputs",
          "currency_factors", "currency_scores")
DESIGN = (config.ROOT / "docs" / "DESIGN.md").read_text(encoding="utf-8")


def compute(con) -> None:
    """The macro and currency models alone, on whatever raw.macro_* holds."""
    models = load_models()
    for name in MODELS:
        m = models[name]
        con.execute(f"CREATE OR REPLACE {'VIEW' if m.materialized == 'view' else 'TABLE'} "
                    f"{m.schema}.{m.name} AS {render(m, models, {})}")


@pytest.fixture
def small():
    """A warehouse with nothing but the macro layer, safe to change."""
    con = duckdb.connect(":memory:")
    for schema in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {schema}")
    macro.load(con, config.EXTRACT_DIR, read_manifest(config.EXTRACT_DIR))
    compute(con)
    yield con
    con.close()


# ------------------------------------------------------------ one month by hand
# 31 December 2026, for the yen, the krone and the pound. Every figure below is
# the file's (data/extract/macro), as FRED or the OECD's lag had it that day.
#
# RATES: (10-year yield, Nov - US, Nov) - (10-year yield, Aug - US, Aug); US 4.97 and 4.68
#   JPY (2.64   - 4.97) - (2.94   - 4.68) = -2.33   - -1.74   = -0.5900
#   NOK (4.1704 - 4.97) - (4.2891 - 4.68) = -0.7996 - -0.3909 = -0.4087
#   GBP (5.1974 - 4.97) - (4.9886 - 4.68) =  0.2274 -  0.3086 = -0.0812
#   the others, the same way: EUR +0.0555, CAD -0.2692, AUD -0.3120, NZD -0.2200,
#   CHF -0.1800, SEK -0.2810
#   mean of nine = -2.2866 / 9 = -0.2541; the squared distances from it add up to
#   0.27344; standard deviation = sqrt(0.27344 / 8) = 0.1849
#   z: JPY (-0.5900 + 0.2541) / 0.1849 = -1.817; NOK -0.837; GBP +0.935
#
# CARRY: 3-month rate, Nov, less the US 4.19
#   JPY 1.8529 - 4.19 = -2.3371; NOK 4.67 - 4.19 = +0.4800
#   GBP: its series ends in February 2026, 10 months earlier: no value
#   EUR -1.4025, CAD -1.5600, AUD +0.7400, NZD -1.0000, CHF -4.2350, SEK -2.0424
#   mean of eight = -11.3570 / 8 = -1.4196; standard deviation = sqrt(17.6246 / 7) = 1.5868
#   z: JPY (-2.3371 + 1.4196) / 1.5868 = -0.578; NOK (0.48 + 1.4196) / 1.5868 = +1.197
#
# GROWTH: four quarterly rates compounded, less the US over the same quarters
#   US to Q3: 1.0537, 0.5505, 0.6172, 0.0519 -> 2.2902; to Q2: 0.5505, 0.6172, 0.0519, 0.9563 -> 2.1916
#   JPY to Q3: -0.1936, 0.5511, 0.4961, 0.2559 -> 1.1124 - 2.2902 = -1.1778
#   NOK to Q2:  0.6709, 0.3519, -0.5799, 1.1578 -> 1.6022 - 2.1916 = -0.5893 (Norway's Q3 is not in FRED yet)
#   GBP to Q3:  0.7450, 0.5326, 0.6412, 0.0110 -> 1.9422 - 2.2902 = -0.3480
#   EUR -1.0236, CAD -0.6676, AUD -0.3810, NZD +0.8138, CHF +0.3126, SEK +0.5278
#   mean = -2.5332 / 9 = -0.2815; standard deviation = sqrt(3.8198 / 8) = 0.6910
#   z: JPY -1.297; NOK -0.445; GBP -0.096
#
# INFLATION: 12-month rate, Sep, less the US 336.94 / 324.80 - 1 = 3.7377%
#   JPY 2.1 - 3.7377 = -1.6377; NOK 3.3797 - 3.7377 = -0.3580; GBP 3.6 - 3.7377 = -0.1377
#   EUR (Nov, when both had published) -0.0430, CAD -0.6449, AUD +0.1830, NZD -0.0227, CHF -2.7476, SEK -2.5892
#   mean = -7.9978 / 9 = -0.8886; standard deviation = sqrt(10.4271 / 8) = 1.1417
#   z: JPY -0.656; NOK +0.465; GBP +0.658. Sign -1, so points +0.656, -0.465, -0.658
#
# TREND: US dollars per unit at the end of November 2026 over the end of December 2025
#   JPY (1 / 159.74) / (1 / 156.80) - 1 = 156.80 / 159.74 - 1 = -1.8405%
#   NOK 10.0816 / 9.8456 - 1 = +2.3970%; GBP 1.3024 / 1.3447 - 1 = -3.1457%
#   EUR -7.3960, CAD -4.0246, AUD -0.9597, NZD -5.7863, CHF -5.8042, SEK -10.5374
#   mean = -37.0974 / 9 = -4.1219; standard deviation = sqrt(116.1420 / 8) = 3.8102
#   z: JPY (-1.8405 + 4.1219) / 3.8102 = +0.599; NOK +1.711; GBP +0.256
#
# No z-score passes the cap of 2. SCORE, the average of the points:
#   JPY (-1.817 - 0.578 - 1.297 + 0.656 + 0.599) / 5 = -2.437 / 5 = -0.4875
#   NOK (-0.837 + 1.197 - 0.445 - 0.465 + 1.711) / 5 =  1.161 / 5 = +0.2322
#   GBP (+0.935 - 0.096 - 0.658 + 0.256) / 4         =  0.437 / 4 = +0.1093 (no carry)
US_Q3 = 100 * (1.010537 * 1.005505 * 1.006172 * 1.000519 - 1)
US_Q2 = 100 * (1.005505 * 1.006172 * 1.000519 * 1.009563 - 1)
HAND = {
    "rates": {"JPY": (2.64 - 4.97) - (2.94 - 4.68), "NOK": (4.1704 - 4.97) - (4.2891 - 4.68),
              "GBP": (5.1974 - 4.97) - (4.9886 - 4.68), "EUR": 0.0555, "CAD": -0.2692, "AUD": -0.3120,
              "NZD": -0.2200, "CHF": -0.1800, "SEK": -0.2810},
    "carry": {"JPY": 1.8529 - 4.19, "NOK": 4.67 - 4.19, "EUR": -1.4025, "CAD": -1.5600, "AUD": 0.7400,
              "NZD": -1.0000, "CHF": -4.2350, "SEK": -2.0424},
    "growth": {"JPY": 100 * (0.998064 * 1.005511 * 1.004961 * 1.002559 - 1) - US_Q3,
               "NOK": 100 * (1.006709 * 1.003519 * 0.994201 * 1.011578 - 1) - US_Q2,
               "GBP": 100 * (1.007450 * 1.005326 * 1.006412 * 1.000110 - 1) - US_Q3,
               "EUR": -1.0236, "CAD": -0.6676, "AUD": -0.3810, "NZD": 0.8138, "CHF": 0.3126, "SEK": 0.5278},
    "inflation": {"JPY": 2.1 - 3.7377, "NOK": 3.3797 - 3.7377, "GBP": 3.6 - 3.7377, "EUR": -0.0430,
                  "CAD": -0.6449, "AUD": 0.1830, "NZD": -0.0227, "CHF": -2.7476, "SEK": -2.5892},
    "trend": {"JPY": 100 * (156.80 / 159.74 - 1), "NOK": 100 * (10.0816 / 9.8456 - 1),
              "GBP": 100 * (1.3024 / 1.3447 - 1), "EUR": -7.3960, "CAD": -4.0246, "AUD": -0.9597,
              "NZD": -5.7863, "CHF": -5.8042, "SEK": -10.5374}}
MEAN_SD = {"rates": (-0.2541, 0.1849), "carry": (-1.4196, 1.5868), "growth": (-0.2815, 0.6910),
           "inflation": (-0.8886, 1.1417), "trend": (-4.1219, 3.8102)}
Z = {"JPY": {"rates": -1.817, "carry": -0.578, "growth": -1.297, "inflation": -0.656, "trend": 0.599},
     "NOK": {"rates": -0.837, "carry": 1.197, "growth": -0.445, "inflation": 0.465, "trend": 1.711},
     "GBP": {"rates": 0.935, "growth": -0.096, "inflation": 0.658, "trend": 0.256}}
SCORE = {"JPY": -0.4875, "NOK": 0.2322, "GBP": 0.1093}


def test_december_2026_by_hand(wh):
    parts = cu.parts(wh, DAY)
    for factor, values in HAND.items():
        mean = sum(values.values()) / len(values)
        sd = sqrt(sum((v - mean) ** 2 for v in values.values()) / (len(values) - 1))
        assert (mean, sd) == (pytest.approx(MEAN_SD[factor][0], abs=1e-4), pytest.approx(MEAN_SD[factor][1], abs=1e-4))
        for code, v in values.items():
            row = parts[code, factor]
            assert row["value"] == pytest.approx(v, abs=2e-4), (code, factor)
            assert row["n"] == len(values)
            assert (row["mean"], row["sd"]) == (pytest.approx(mean, abs=1e-4), pytest.approx(sd, abs=1e-4))
            if code in Z:
                assert (v - mean) / sd == pytest.approx(Z[code][factor], abs=1e-3)
                assert row["z"] == pytest.approx(Z[code][factor], abs=1e-3)
                assert row["points"] == pytest.approx((-1 if factor == "inflation" else 1) * row["z"])
    scores = {r["currency"]: r for r in cu.scores(wh, DAY)}
    for code, want in SCORE.items():
        points = [(-1 if f == "inflation" else 1) * z for f, z in Z[code].items()]
        assert sum(points) / len(points) == pytest.approx(want, abs=5e-4)
        assert scores[code]["score"] == pytest.approx(want, abs=1e-4)
    assert (scores["GBP"]["factors"], scores["GBP"]["missing"]) == (4, "carry")


def test_a_z_score_past_the_cap_stops_there(wh):
    # Nine values: the largest possible z-score is 8 / sqrt(9) = 2.667, so the
    # cap of 2 can bind and a cap of 3 never would.
    top, n = wh.execute("SELECT max(abs(z)), count(*) FILTER (WHERE capped) FROM mart.currency_factors").fetchone()
    assert 2 < top <= 8 / 3 + 1e-9 and n == 136
    assert wh.execute("SELECT count(*) FROM mart.currency_factors WHERE capped AND abs(points) <> 2").fetchone()[0] == 0


def test_the_inflation_sign_turns_the_z_score(wh):
    assert wh.execute("SELECT count(*) FROM mart.currency_factors WHERE factor = 'inflation' AND NOT capped "
                      "AND points <> -z").fetchone()[0] == 0
    assert {f["factor"]: f["sign"] for f in cu.factors(wh)} == {
        "rates": 1, "carry": 1, "growth": 1, "inflation": -1, "trend": 1}


# ------------------------------------------------------------ adding up, and gaps
def test_contributions_add_up_to_the_score(wh):
    rows = wh.execute("SELECT s.score, s.factors, list(f.contribution), list(f.points) FROM mart.currency_scores s "
                      "JOIN mart.currency_factors f USING (month_end, currency) GROUP BY ALL").fetchall()
    scored = [r for r in rows if r[0] is not None]
    assert len(scored) == 1258
    for score, factors, parts, points in scored:
        have = [p for p in points if p is not None]
        assert len(have) == factors >= 4
        assert abs(sum(p for p in parts if p is not None) - score) <= 1e-9
        assert abs(sum(have) / factors - score) <= 1e-9          # every factor the same weight
    assert all(f < 4 and all(p is None for p in parts) for s, f, parts, _ in rows if s is None)


def test_a_missing_input_is_not_available_with_its_reason_and_never_zero(small):
    before = {r["currency"]: r for r in cu.scores(small, DAY)}
    small.execute("DELETE FROM raw.macro_observations WHERE series_id = 'IRLTLT01JPM156N'")
    compute(small)
    gone = cu.parts(small, DAY)["JPY", "rates"]
    assert gone["value"] is gone["points"] is gone["contribution"] is None
    assert gone["reason"] == "no period that both the country and the United States had published"
    assert gone["n"] == 8                       # the others are compared without the yen
    after = {r["currency"]: r for r in cu.scores(small, DAY)}
    # Left out, not counted as zero: the yen's other four points averaged over four.
    rest = [p["points"] for (c, _), p in cu.parts(small, DAY).items() if c == "JPY" and p["points"] is not None]
    assert after["JPY"]["score"] == pytest.approx(sum(rest) / 4) and after["JPY"]["missing"] == "rates"
    assert after["JPY"]["score"] != pytest.approx(before["JPY"]["score"])

    # A second gap leaves three factors: no score, and the page says what is missing.
    small.execute("DELETE FROM raw.macro_observations WHERE series_id = 'IR3TIB01JPM156N'")
    compute(small)
    row = next(r for r in cu.scores(small, DAY) if r["currency"] == "JPY")
    assert (row["score"], row["score_rank"], row["factors"]) == (None, None, 3)
    assert row["reason"] == "only 3 of 5 factors, and a score needs 4" and row["missing"] == "rates, carry"
    heat, rank, missing = view.month_panel(small, DAY, "JPY")
    assert "JPY" not in rank.data[0].y and "JPY" == heat.data[0].y[-1]
    assert "Japanese yen has no score" in vt.text_of(missing)
    panel = vt.text_of(view.detail(small, "JPY", DAY))
    assert "no score, only 3 of 5 factors" in panel and "Missing: rates, carry" in panel
    assert "+0.00" not in vt.text_of(vt.tables(view.detail(small, "JPY", DAY))[0])


def test_too_few_currencies_give_no_z_score(wh):
    # April 2024: FRED's copies of the inflation series were late, and only three
    # currencies had a figure recent enough.
    rows = [p for (c, f), p in cu.parts(wh, "2024-04-30").items() if f == "inflation" and p["value"] is not None]
    assert len(rows) == 3 and all(p["points"] is None for p in rows)
    assert {p["reason"] for p in rows} == {"only 3 currencies have this factor, fewer than 5"}


# ------------------------------------------------------------ nothing from later
def test_every_input_was_known_on_the_month_end(wh):
    late, n = wh.execute("SELECT count(*) FILTER (WHERE known_on > month_end OR period_end > month_end), "
                         "count(value) FROM mart.currency_factor_inputs").fetchone()
    assert late == 0 and n > 22_000


@pytest.mark.parametrize("cutoff", ["2017-08-31", "2021-03-31", "2024-05-31"])
def test_later_values_replaced_at_random_change_no_earlier_score(small, cutoff):
    def rows(where):
        return {t: small.execute(f"SELECT * FROM mart.{t} WHERE month_end {where} CAST(? AS DATE) ORDER BY ALL",
                                 [cutoff]).fetchall()
                for t in ("currency_factor_inputs", "currency_factors", "currency_scores")}

    earlier, later = rows("<="), rows(">")
    # Every stored value a reader did not have on the cutoff: later periods,
    # and later revisions of earlier ones.
    small.execute("CREATE TEMP TABLE late AS SELECT DISTINCT o.series_id, o.period_start, r.realtime_start "
                  "FROM staging.stg_macro_observations o JOIN (SELECT *, row_number() OVER (PARTITION BY series_id, "
                  "period_start ORDER BY realtime_start) AS vintage FROM raw.macro_observations) r "
                  "USING (series_id, period_start, vintage) WHERE o.known_from > CAST(? AS DATE)", [cutoff])
    rng = random.Random(210)
    factors = [(k, rng.uniform(0.3, 3)) for k in range(1000)]
    small.execute("CREATE TEMP TABLE noise (k INTEGER, x DOUBLE)")
    small.executemany("INSERT INTO noise VALUES (?, ?)", factors)
    small.execute("UPDATE raw.macro_observations o SET value = o.value * n.x FROM late l, noise n "
                  "WHERE o.series_id = l.series_id AND o.period_start = l.period_start "
                  "AND o.realtime_start IS NOT DISTINCT FROM l.realtime_start "
                  "AND n.k = hash(o.series_id, o.period_start, o.realtime_start) % 1000")
    assert small.execute("SELECT count(*) FROM late").fetchone()[0] > 5000
    compute(small)
    assert rows("<=") == earlier
    changed = sum(a != b for a, b in zip(rows(">")["currency_scores"], later["currency_scores"]))
    assert changed > 0.9 * len(later["currency_scores"]) - 60      # the noise did reach the later months


def test_both_sides_of_a_comparison_are_of_the_same_period(wh):
    bad = wh.execute("SELECT count(*) FROM mart.currency_factor_inputs o JOIN mart.currency_factor_inputs u "
                     "USING (month_end, currency, factor, months_back) WHERE o.area <> 'USD' AND u.area = 'USD' "
                     "AND o.period_end IS DISTINCT FROM u.period_end").fetchone()[0]
    assert bad == 0


# ------------------------------------------------------------ the second working
def test_the_evaluation_recomputes_every_input_factor_and_score(wh):
    fam = currency_trace.score_checks(wh, currency_trace.recompute())
    counts = [wh.execute(f"SELECT count(*) FROM mart.{t}").fetchone()[0]
              for t in ("currency_factor_inputs", "currency_factors", "currency_scores")]
    assert fam.failures == [] and fam.checked == fam.passed == sum(counts) == 23_328 + 6_480 + 1_296


def test_a_wrong_score_and_a_wrong_figure_on_screen_are_caught(small):
    small.execute("UPDATE mart.currency_factors SET contribution = contribution + 0.01 "
                  "WHERE currency = 'JPY' AND factor = 'rates' AND month_end = CAST(? AS DATE)", [DAY])
    scored = currency_trace.recompute()
    fam = currency_trace.score_checks(small, scored)
    assert [(f["item"], f["currency"], f["month_end"]) for f in fam.failures] == [("rates", "JPY", DAY)]
    ledger = vt.Ledger()
    currency_trace.check_tab(small, scored, ledger, [DAY], ["JPY"])
    assert {f["card"] for f in ledger.failures} == {"ranking", "history", "headline", "working"}


def test_every_figure_of_a_month_traces(wh):
    ledger = vt.Ledger()
    currency_trace.check_tab(wh, currency_trace.recompute(), ledger, [DAY, "2024-04-30"])
    assert ledger.failures == [] and ledger.checked > 9_000


# ------------------------------------------------------------ positioning, as context
def test_positioning_is_context_and_says_when_it_is_missing(small):
    score = cu.scores(small, DAY)
    assert view.positions_sentence(small, "JPY", DAY) == (
        "Futures positioning (CFTC), beside the score and not part of it: not available, "
        "this warehouse holds no CFTC positions.")
    # The columns of mart.futures_positioning read here (pull request #206), with
    # made-up figures: a report published on 4 January is not known on 31 December.
    small.execute("CREATE TABLE mart.futures_positioning AS SELECT currency, report_date, known_date, "
                  "lev_share::DOUBLE AS lev_share, lev_z::DOUBLE AS lev_z, asset_mgr_share::DOUBLE AS asset_mgr_share, "
                  "asset_mgr_z::DOUBLE AS asset_mgr_z, reason FROM (VALUES "
                  "('JPY', DATE '2026-12-21', DATE '2026-12-24', -0.109, 0.19, -0.079, -0.64, NULL), "
                  "('JPY', DATE '2026-12-29', DATE '2027-01-04', 0.5, 3.0, 0.5, 3.0, NULL)) "
                  "t(currency, report_date, known_date, lev_share, lev_z, asset_mgr_share, asset_mgr_z, reason)")
    text = view.positions_sentence(small, "JPY", DAY)
    assert "leveraged funds net -10.9% of open interest, z-score +0.19" in text
    assert "asset managers net -7.9% of open interest, z-score -0.64" in text
    assert "Positions of 21 December 2026, published 24 December 2026" in text
    assert "no report on this currency's futures" in view.positions_sentence(small, "NOK", DAY)
    assert cu.scores(small, DAY) == score
    ledger = vt.Ledger()
    currency_trace.check_tab(small, currency_trace.recompute(), ledger, [DAY], ["JPY", "NOK"])
    assert ledger.failures == [] and ledger.by_card["positioning"][0] == 9


# ------------------------------------------------------------ the tab
TRADE_WORDS = re.compile(r"\b(buy|buys|buying|sell|sells|selling|bought|sold|overweight|underweight|undervalued|"
                         r"overvalued|cheap|attractive|bullish|bearish|target|recommend\w*|outperform\w*|"
                         r"opportunit\w*|signal\w*|go long|go short|will (?:rise|fall|gain|strengthen|weaken))\b", re.I)


def test_the_tab_says_what_it_is_and_has_no_trading_words(wh):
    def everything(c) -> str:
        titles = [str(getattr(x, "title", "") or "") for x in vt.walk(c)]
        return " ".join([vt.text_of(c), *titles])

    shown = [everything(view.currencies_view(wh))]
    assert "describes published data" in shown[0] and "not a forecast and not advice" in shown[0]
    for day in (DAY, "2024-04-30", "2015-01-31"):
        heat, rank, missing = view.month_panel(wh, day, "JPY")
        shown += [everything(missing), str(heat.to_dict()), str(rank.to_dict())]
        for code in cu.CODES:
            fig, sentence, panel = view.currency_panel(wh, day, code)
            shown += [sentence, everything(panel)]
    from equity_desk.views.chart_data import CHARTS
    shown += [f"{CHARTS[k].title} {CHARTS[k].source}" for k in (view.HEAT, view.RANK, view.HISTORY)]
    for text in shown:
        assert TRADE_WORDS.search(text) is None, TRADE_WORDS.search(text)
    assert TRADE_WORDS.search("a good time to buy the yen")       # the test can fail


def test_design_md_records_the_weights_and_every_sign_with_its_reason(wh):
    flat = " ".join(DESIGN.split())
    assert "before any return was looked at" in flat and "same weight" in flat
    for f in cu.factors(wh):
        assert f"{f['label']} ({'+' if f['sign'] > 0 else '-'}): {f['sign_reason']}" in flat, f["factor"]
    for r in macro.read_table(macro.RULES_FILE):
        assert r["reason"] in flat
    roadmap = " ".join((config.ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8").split())
    assert "Why the Currencies tab is in scope" in roadmap


def test_the_company_view_links_a_currency_to_its_row(wh):
    rows = segments.er.effects(wh, "LLY")
    year = max(r["fiscal_year"] for r in rows)
    table = segments.fx_table([r for r in rows if r["fiscal_year"] == year])
    links = {c.href: c.children for c in vt.walk(table) if type(c).__name__ == "Link"}
    assert links["/?currency=JPY"] == "JPY in Currencies"
    assert view.currency_link("CNY") is None and view.currency_link(None) is None
    # The address opens the tab on that currency; an unknown one does not.
    assert open_from_link("url", "?currency=JPY", None, "fy", "LLY", {"LLY"})[1] == "currencies"
    assert open_from_link("url", "?currency=XXX", None, "fy", "LLY", {"LLY"})[1] == "screener"
    assert open_from_link("url", "?ticker=LLY&currency=JPY", None, "fy", "LLY", {"LLY"})[1] == "company"
    assert view.currency_from_search("?currency=jpy") == "JPY" and view.currency_from_search("?ticker=KO") is None
    assert open_from_link("url", "?currency=JPY", None, "fy", "LLY", {"LLY"})[3] is no_update
    # Moved DCF sliders stay where they are while the reader looks at a currency.
    assert address.keeps_sliders("?currency=JPY", {"valuation-address"}, [4.0])


def test_without_macro_files_the_tab_says_so():
    con = duckdb.connect(":memory:")
    for schema in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA {schema}")
    macro.load(con, config.EXTRACT_DIR, {})
    compute(con)
    assert cu.months(con) == []
    _, _, missing = view.month_panel(con, None, "JPY")
    assert "No macro series is stored" in vt.text_of(missing)
    assert view.currencies_view(con) is not None


def test_growth_is_compounded_not_added(wh):
    legs = [i for i in cu.inputs(wh, "JPY", DAY) if i["factor"] == "growth"]
    own, us = ([i["value"] for i in legs if (i["area"] == "USD") is flag] for flag in (False, True))
    want = 100 * (prod(1 + g / 100 for g in own) - prod(1 + g / 100 for g in us))
    assert cu.parts(wh, DAY)["JPY", "growth"]["value"] == pytest.approx(want, abs=1e-12)
    assert abs(want - (sum(own) - sum(us))) > 0.005
