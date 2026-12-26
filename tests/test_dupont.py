"""Return on equity split into its DuPont parts (mart.ratios_dupont, dupont.py,
the Company view's DuPont card).

Coca-Cola, fiscal 2025, by hand from its 10-K for the year ended 31 December
2025 (accession 0001628280-26-010047, USD millions; the same figures are in
docs/WORKED_EXAMPLE.md step 15):

    revenue                    Revenues                            47,941
    operating income           OperatingIncomeLoss                 13,762
    income before income taxes IncomeLossFromContinuingOperations
                               BeforeIncomeTaxes...                15,998
    net income                 NetIncomeLoss                       13,107
    total assets               Assets          31 Dec 2025 104,816  31 Dec 2024 100,549
    shareholders' equity       StockholdersEquity              32,169              24,856

    average assets = (104,816 + 100,549) / 2 = 102,682.5
    average equity = (32,169 + 24,856) / 2   =  28,512.5

  Three steps
    net margin        = 13,107 / 47,941        = 0.273399  (27.3%)
    asset turnover    = 47,941 / 102,682.5     = 0.466886x
    equity multiplier = 102,682.5 / 28,512.5   = 3.601315x
    ROE = 0.273399 x 0.466886 x 3.601315       = 0.459693  (46.0%)
        = 13,107 / 28,512.5, the ROE of mart.ratios

  Five steps (net margin split in three)
    tax burden        = 13,107 / 15,998        = 0.819290
    interest burden   = 15,998 / 13,762        = 1.162476  (above 1: Coca-Cola's
                        equity income from its bottlers and other non-operating
                        income exceed its interest expense)
    operating margin  = 13,762 / 47,941        = 0.287061  (28.7%)
    0.819290 x 1.162476 x 0.287061             = 0.273399, the net margin
    ROE = 0.819290 x 1.162476 x 0.287061 x 0.466886 x 3.601315 = 0.459693
"""

import json
import math

import pytest

from equity_desk import config, dupont as dp
from equity_desk.queries import NOT_AVAILABLE
from equity_desk.views import dupont as dv
from equity_desk.warehouse import build

from conftest import FIXED_TODAY
from test_transform import needs_dbt

TEN_K = "0001628280-26-010047"
INPUTS = {   # (tag, period end): USD millions, as typed above
    ("Revenues", "2025-12-31"): 47_941,
    ("OperatingIncomeLoss", "2025-12-31"): 13_762,
    ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
     "2025-12-31"): 15_998,
    ("NetIncomeLoss", "2025-12-31"): 13_107,
    ("Assets", "2025-12-31"): 104_816,
    ("Assets", "2024-12-31"): 100_549,
    ("StockholdersEquity", "2025-12-31"): 32_169,
    ("StockholdersEquity", "2024-12-31"): 24_856,
}
BY_HAND = {
    "net_margin": 13_107 / 47_941,
    "asset_turnover": 47_941 / 102_682.5,
    "equity_multiplier": 102_682.5 / 28_512.5,
    "tax_burden": 13_107 / 15_998,
    "interest_burden": 15_998 / 13_762,
    "operating_margin": 13_762 / 47_941,
    "roe_three_step": 13_107 / 28_512.5,
    "roe_five_step": 13_107 / 28_512.5,
}
PRETAX_TAGS = ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic")


def row(con, ticker: str, period: str) -> dict:
    return next(r for r in dp.rows(con, ticker) if r["period"] == period)


@pytest.mark.parametrize("key", list(INPUTS), ids=lambda k: f"{k[0][:30]}-{k[1]}")
def test_each_input_is_the_filed_value(key):
    facts = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_KO.json").read_text())
    tag, end = key
    vals = {f["val"] for f in facts["facts"]["us-gaap"][tag]["units"]["USD"]
            if f["accn"] == TEN_K and f["end"] == end
            and (f.get("start") is None or f["start"][:4] == end[:4])}
    assert vals == {INPUTS[key] * 1_000_000}


def test_coca_cola_fy2025_matches_the_hand_calculation(wh):
    r = row(wh, "KO", "FY2025")
    assert r["average_assets"] == 102_682.5e6 and r["average_equity"] == 28_512.5e6
    for key, want in BY_HAND.items():
        assert r[key] == pytest.approx(want, rel=1e-12), key
    # printed as on the card
    assert [dp.fmt(r[k], dp.PART[k].kind) for k in ("roe_three_step", "net_margin",
                                                     "asset_turnover", "equity_multiplier",
                                                     "tax_burden", "interest_burden",
                                                     "operating_margin")] == \
        ["46.0%", "27.3%", "0.47x", "3.60x", "0.819", "1.162", "28.7%"]
    # the three-step product is mart.ratios' ROE
    roe = wh.execute("SELECT value FROM mart.ratios WHERE ticker='KO' AND fiscal_year=2025 "
                     "AND ratio='roe'").fetchone()[0]
    assert abs(r["roe_three_step"] - roe) < 1e-12
    assert r["negative_average_equity"] is False and r["equity_note"] is None
    assert r["net_margin_formula"] == "NetIncomeLoss / Revenue"


def test_coca_cola_ttm_and_calendar_year(wh):
    # Calendar 2025 is Coca-Cola's fiscal 2025 (a December year end): the
    # same parts. The TTM to 2 October 2026 averages the balance then
    # (assets 107,950, equity 37,372) with the one four quarters earlier,
    # 26 September 2025 (106,045 and 31,247).
    cy, fy = row(wh, "KO", "CY2025"), row(wh, "KO", "FY2025")
    for key in BY_HAND:
        assert cy[key] == pytest.approx(fy[key], rel=1e-12)
    ttm = row(wh, "KO", "TTM")
    assert str(ttm["period_end"]) == "2026-10-02" and str(ttm["year_before_end"]) == "2025-09-26"
    assert ttm["average_assets"] == (107_950e6 + 106_045e6) / 2
    assert ttm["average_equity"] == (37_372e6 + 31_247e6) / 2
    assert ttm["roe_three_step"] == pytest.approx(ttm["net_income"] / ttm["average_equity"],
                                                  rel=1e-12)


def test_one_row_per_company_and_period(wh):
    n, distinct = wh.execute("SELECT count(*), count(DISTINCT (ticker, period)) "
                             "FROM mart.ratios_dupont").fetchone()
    assert n == distinct
    per_type = dict(wh.execute("SELECT period_type, count(*) FROM mart.ratios_dupont "
                               "GROUP BY 1").fetchall())
    fiscal = wh.execute("SELECT count(*) FROM mart.fundamentals_wide").fetchone()[0]
    assert per_type == {"fiscal_year": fiscal, "ttm": 100, "calendar_year": 100}
    assert {r[0] for r in wh.execute("SELECT period FROM mart.ratios_dupont "
                                     "WHERE period_type = 'calendar_year'").fetchall()} == {"CY2025"}


def test_products_hold_everywhere(wh):
    # Three parts = mart.ratios ROE (fiscal years), five parts = three parts.
    worst = wh.execute("""
        SELECT max(abs(d.net_margin * d.asset_turnover * d.equity_multiplier - r.value)),
               count(*)
        FROM mart.ratios_dupont d JOIN mart.ratios r
          ON r.ticker = d.ticker AND r.fiscal_year = d.fiscal_year AND r.ratio = 'roe'
        WHERE d.period_type = 'fiscal_year' AND d.roe_three_step IS NOT NULL""").fetchone()
    assert worst[0] < 1e-9 and worst[1] > 800
    five = wh.execute("SELECT max(abs(roe_five_step - roe_three_step)), count(roe_five_step) "
                      "FROM mart.ratios_dupont").fetchone()
    assert five[0] < 1e-9 and five[1] > 600


def test_missing_and_zero_inputs_are_null_with_a_reason_never_zero(wh):
    bad = wh.execute("""
        SELECT count(*) FROM mart.ratios_dupont
        WHERE (net_margin IS NULL) <> (net_margin_reason IS NOT NULL)
           OR (tax_burden IS NULL) <> (tax_burden_reason IS NOT NULL)
           OR (interest_burden IS NULL) <> (interest_burden_reason IS NOT NULL)
           OR (equity_multiplier IS NULL) <> (equity_multiplier_reason IS NOT NULL)
           OR (roe_five_step IS NULL) <> (roe_five_step_reason IS NOT NULL)""").fetchone()[0]
    assert bad == 0
    # JPMorgan tags no operating income: interest burden and operating
    # margin are missing with that reason, the three steps are there.
    r = row(wh, "JPM", "FY2025")
    assert r["interest_burden"] is None and r["operating_margin"] is None
    assert r["interest_burden_reason"] == "operating income not tagged in FY2025"
    assert r["roe_five_step_reason"] == "operating income not tagged in FY2025"
    assert None not in (r["net_margin"], r["asset_turnover"], r["equity_multiplier"])
    # The first stored year has no opening balance.
    first = dp.rows(wh, "KO")[0]
    assert first["period"] == "FY2016" and first["roe_three_step"] is None
    assert first["asset_turnover_reason"] == "no FY2015 balance sheet stored for the opening balance"
    assert first["net_margin"] is not None


def test_removed_pretax_income_leaves_the_three_steps(extract_copy):
    """Removing Coca-Cola's pre-tax income tags (the one it files and the
    domestic-only one the dictionary would fall back to) makes both burdens
    and the five-step product 'not available'; the three steps stay."""
    p = extract_copy / "sec" / "companyfacts_KO.json"
    data = json.loads(p.read_text())
    removed = [t for t in PRETAX_TAGS if data["facts"]["us-gaap"].pop(t, None) is not None]
    assert removed == [PRETAX_TAGS[0], PRETAX_TAGS[2]]
    p.write_text(json.dumps(data))
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    r = row(con, "KO", "FY2025")
    assert r["pretax_income"] is None
    assert r["tax_burden"] is None and r["interest_burden"] is None and r["roe_five_step"] is None
    assert r["tax_burden_reason"] == "pre-tax income not tagged in FY2025"
    assert r["interest_burden_reason"] == "pre-tax income not tagged in FY2025"
    for key in ("net_margin", "asset_turnover", "equity_multiplier", "roe_three_step",
                "operating_margin"):
        assert r[key] == pytest.approx(BY_HAND[key], rel=1e-12), key
    # On the card: the two burden rows read 'not available' with the
    # reason in the cell's title; the three-step rows keep their figures.
    _, _, _, table = dv.dupont_panel(con, "KO", True)
    body = {tr.children[0].children: tr.children[1:] for tr in table.children[1].children}
    for label in ("Tax burden", "Interest burden", "Return on equity, five-step product"):
        cell = body[label][0]
        assert cell.children == NOT_AVAILABLE
        assert cell.title == "pre-tax income not tagged in FY2025"
    assert [body[k][0].children for k in ("Return on equity", "Net margin", "Asset turnover",
                                          "Equity multiplier")] == ["46.0%", "27.3%", "0.47x",
                                                                    "3.60x"]
    # The chart's burden panels have a gap at FY2025, never a zero.
    fig = dv.dupont_figure(dp.rows(con, "KO"))
    tax = next(t for t in fig.data if t.name == "Tax burden")
    assert tax.y[list(tax.x).index("FY2025")] is None


def test_negative_equity_is_kept_and_flagged(wh):
    # Nine companies end their latest fiscal year on negative equity;
    # McDonald's has been there all the stored years after 2016.
    latest = wh.execute("""
        SELECT ticker FROM mart.ratios_dupont WHERE period_type = 'fiscal_year'
        QUALIFY fiscal_year = max(fiscal_year) OVER (PARTITION BY ticker)
        AND equity < 0 ORDER BY 1""").fetchall()
    assert [t for (t,) in latest] == ["ABBV", "BKNG", "HCA", "LOW", "MAR", "MCD", "MCK", "PM",
                                      "SBUX"]
    r = row(wh, "MCD", "FY2025")
    assert r["negative_average_equity"] is True and r["average_equity"] < 0
    assert r["roe_three_step"] < 0 < r["net_income"]           # a profit, a negative "return"
    assert r["equity_multiplier"] < 0
    assert r["equity_note"].startswith("average equity is negative")
    # AbbVie's 15,367% ROE in FY2025: equity went from +3,325 to -3,270, so
    # the average is 27.5 and the equity multiplier is in the thousands.
    a = row(wh, "ABBV", "FY2025")
    assert a["average_equity"] == 27.5e6 and a["negative_average_equity"] is False
    assert dp.fmt(a["roe_three_step"], "pct") == "15,367.3%"
    assert a["equity_multiplier"] > 1_000
    assert a["equity_note"].startswith("equity is negative at one of the two dates")


def test_log_changes_add_up_to_the_change_in_roe(wh):
    att = dp.attribute(dp.rows(wh, "KO"))
    assert (att.first, att.last, att.steps) == ("FY2017", "FY2025", 5)
    assert sum(c for _, c in att.changes) == pytest.approx(att.total, abs=1e-12)
    assert att.total == pytest.approx(math.log(0.4596931170539238 / att.roe_first), abs=1e-12)
    # 2017 carried the US tax reform charge: net income was 1,248 on pre-tax
    # income of 6,890, so the tax burden moved ROE most.
    assert att.biggest == "tax_burden"
    first = row(wh, "KO", "FY2017")
    assert first["tax_burden"] == pytest.approx(1_248 / 6_890, rel=1e-12)
    assert dict(att.changes)["tax_burden"] == pytest.approx(
        math.log((13_107 / 15_998) / (1_248 / 6_890)), abs=1e-12)
    text = dp.attribution_text(att)
    assert text.startswith("From FY2017 to FY2025 ROE went from 6.2% to 46.0%, a log change "
                           "of +2.000. Tax burden moved it most (+1.509)")
    assert text.endswith("The five log changes add up to the log change of ROE.")
    # Every company with a split: the parts add up.
    for (t,) in wh.execute("SELECT ticker FROM raw.companies").fetchall():
        a = dp.attribute(dp.rows(wh, t))
        if a.reason is None:
            assert sum(c for _, c in a.changes) == pytest.approx(a.total, abs=1e-9), t


def test_a_part_that_changed_sign_is_named_and_not_split():
    mk = lambda period, nm, at, em: {"period": period, "period_type": "fiscal_year",  # noqa: E731
                                     "net_margin": nm, "asset_turnover": at,
                                     "equity_multiplier": em, "roe_three_step": nm * at * em,
                                     "roe_five_step": None}
    att = dp.attribute([mk("FY2020", -0.05, 1.0, 2.0), mk("FY2025", 0.10, 1.0, 2.0)])
    assert att.reason == ("net margin changed sign between the two years, so the change cannot "
                          "be split by logs")
    assert "which part moved it is not available" in dp.attribution_text(att)
    one = dp.attribute([mk("FY2025", 0.1, 1.0, 2.0)])
    assert one.reason == "fewer than two fiscal years have all three parts"


def test_card_table_and_trace(wh):
    fig, att, equity, table = dv.dupont_panel(wh, "KO", True)
    head = [th.children for th in table.children[0].children.children]
    assert head == ["Part", "FY2025", "TTM to 2026-10-02", "CY2025", "Formula"]
    assert {t.name for t in fig.data} == {p.label for p in dp.PARTS}
    roe = next(t for t in fig.data if t.name == "Return on equity")
    assert list(roe.x)[-1] == "TTM" and roe.marker.symbol[-1] == "diamond-open"
    assert roe.y[list(roe.x).index("FY2025")] == pytest.approx(45.96931170539238, rel=1e-12)
    assert "2026-10-02" in equity
    # McDonald's negative-equity years are crosses on ROE and the multiplier.
    mfig = dv.dupont_figure(dp.rows(wh, "MCD"))
    mroe = next(t for t in mfig.data if t.name == "Return on equity")
    assert mroe.marker.symbol[list(mroe.x).index("FY2025")] == "x"


def test_view_trace_covers_the_card(wh):
    from equity_desk import view_trace as vt
    ledger = vt.run(wh, tickers=["KO", "ABBV", "JPM", "MCD"])
    card = ledger.by_card["dupont"]
    assert card[0] > 1000 and card[0] == card[1], ledger.failures[:5]


def test_view_trace_fails_a_wrong_part(wh, tmp_path):
    """A part changed in the mart after the card was drawn no longer traces."""
    from equity_desk import view_trace as vt
    from equity_desk.views import dupont as dpv
    db = tmp_path / "wh.duckdb"
    con = build(db, config.EXTRACT_DIR, today=FIXED_TODAY)
    fig, att, eq, table = dpv.dupont_panel(con, "KO", True)
    con.execute("UPDATE mart.ratios_dupont SET tax_burden = tax_burden + 0.01 "
                "WHERE ticker = 'KO' AND period = 'FY2025'")
    ctx = vt.context(con)
    ledger = vt.Ledger()
    vt.check_dupont(vt.Card(ledger, "KO", "dupont"), ctx.sources("KO"), fig, att, eq, table)
    wrong = {f["where"] for f in ledger.failures}
    assert "dupont tax_burden FY2025" in wrong and "dupont table tax_burden FY2025" in wrong


@needs_dbt
def test_dbt_dupont_tests_catch_a_broken_product_and_a_zero_in_place_of_null(tmp_path):
    # Three tampered rows, each caught by its own schema test:
    #  * Coca-Cola's FY2025 equity multiplier doubled: the three parts no
    #    longer multiply to mart.ratios' ROE (nor to the five-step product);
    #  * JPMorgan's FY2025 interest burden, missing, set to zero with its
    #    reason left: a zero in place of 'not available';
    #  * Microsoft's FY2025 operating margin raised by a point: the three
    #    burdens no longer multiply to the net margin.
    from equity_desk.transform import dbt_build
    import re
    db = tmp_path / "wh.duckdb"
    con = build(db, config.EXTRACT_DIR, today=FIXED_TODAY)
    con.execute("UPDATE mart.ratios_dupont SET equity_multiplier = equity_multiplier * 2 "
                "WHERE ticker='KO' AND period='FY2025'")
    con.execute("UPDATE mart.ratios_dupont SET interest_burden = 0 "
                "WHERE ticker='JPM' AND period='FY2025'")
    con.execute("UPDATE mart.ratios_dupont SET operating_margin = operating_margin + 0.01 "
                "WHERE ticker='MSFT' AND period='FY2025'")
    con.close()
    result = dbt_build(db, as_of=FIXED_TODAY, target_dir=tmp_path, command="test")
    assert result.returncode != 0
    failed = dict((name, int(n)) for n, name in re.findall(r"FAIL (\d+) (\w+)", result.stdout))
    assert failed["dupont_three_step_product_is_mart_ratios_roe"] == 1               # KO
    assert failed["dupont_five_step_product_equals_three_step"] == 2                  # KO, MSFT
    assert failed["dupont_part_null_exactly_when_it_has_a_reason"] == 1               # JPM
    assert failed["dupont_five_step_net_margin_is_the_three_burdens"] == 1            # MSFT


def test_how_it_works_counts_are_the_marts(wh):
    """The counts in HOW_IT_WORKS' DuPont section, from the warehouse."""
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "HOW_IT_WORKS.md").read_text()
    sec = doc.split("### Where the return on equity comes from")[1].split("\n### ")[0]
    sec = " ".join(sec.split())
    fy = wh.execute("""
        SELECT count(*), count(roe_three_step), count(roe_five_step),
               count(*) FILTER (WHERE negative_average_equity),
               count(DISTINCT ticker) FILTER (WHERE negative_average_equity),
               count(*) FILTER (WHERE equity_note IS NOT NULL AND NOT negative_average_equity),
               count(tax_burden), count(*) FILTER (WHERE tax_burden > 1),
               count(*) FILTER (WHERE tax_burden > 1 AND income_tax < 0)
        FROM mart.ratios_dupont d JOIN mart.fundamentals_wide w USING (ticker, fiscal_year)
        WHERE period_type = 'fiscal_year'""").fetchone()
    assert fy == (999, 872, 624, 66, 18, 12, 956, 158, 55)
    for phrase in ("Of 999 fiscal years 872 have the three-step split and 624 the five-step",
                   "Of 999 stored fiscal years 66 (18 companies)", "12 fiscal years",
                   "(158 of 956 fiscal years, 55 of them with a negative tax charge)",
                   "98 have the three steps and 68 the five"):
        assert phrase in sec, phrase
    other = wh.execute("SELECT period_type, count(roe_three_step), count(roe_five_step) "
                       "FROM mart.ratios_dupont WHERE period_type <> 'fiscal_year' "
                       "GROUP BY 1 ORDER BY 1").fetchall()
    assert other == [("calendar_year", 98, 68), ("ttm", 98, 68)]
    domestic = wh.execute("""
        SELECT count(*), count(*) FILTER (WHERE d.tax_burden > 1)
        FROM mart.ratios_dupont d JOIN staging.fundamentals f
          ON f.ticker = d.ticker AND f.fiscal_year = d.fiscal_year AND f.concept = 'pretax_income'
        WHERE d.period_type = 'fiscal_year' AND d.tax_burden IS NOT NULL
          AND f.tag = 'IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic'""").fetchone()
    assert domestic == (32, 31) and "in 31 of those 32 years" in sec
    # the attribution across the companies
    tops, signs, short = {}, 0, 0
    for (t,) in wh.execute("SELECT ticker FROM raw.companies").fetchall():
        a = dp.attribute(dp.rows(wh, t))
        if a.reason is None:
            tops[a.biggest] = tops.get(a.biggest, 0) + 1
        elif "changed sign" in a.reason:
            signs += 1
        else:
            short += 1
    assert sum(tops.values()) == 82 and "Across the 100 companies 82 can be split" in sec
    assert tops == {"equity_multiplier": 21, "operating_margin": 18, "tax_burden": 16,
                    "net_margin": 14, "asset_turnover": 9, "interest_burden": 4}
    assert (signs, short) == (17, 1) and "For 17 a part changed sign" in sec
    mcd = row(wh, "MCD", "FY2025")
    assert (round(mcd["average_equity"] / 1e6), round(mcd["net_income"] / 1e6)) == (-2_794, 8_563)
    assert f"{mcd['equity_multiplier']:.2f}" == "-20.53" and "-20.53" in sec
    assert dp.fmt(mcd["roe_three_step"], "pct") == "-306.5%" and "-306.5%" in sec
    assert f"{mcd['tax_burden']:.2f}" == "2.60" and "McDonald's 2.60 in FY2025" in sec
    abbv = row(wh, "ABBV", "FY2025")
    assert f"{abbv['equity_multiplier']:,.0f}" == "4,893" and "4,893x" in sec
    assert (dp.fmt(abbv["net_margin"], "pct"), dp.fmt(abbv["asset_turnover"], "x")) == \
        ("6.9%", "0.45x")
