"""The residual income model for banks and insurers (valuation.residual_income).

1. A toy bank with constant ROE and growth has the closed form
   value = B x (ROE - g) / (r - g); the model gives it exactly, and a toy with
   a fade is worked by hand.
2. The sensitivity grid's centre is the base case.
3. A missing input reads 'not available' with the reason.
4. JPMorgan Chase's latest year, worked by hand in docs/WORKED_EXAMPLE.md
   (step 12): every input equals the SEC company facts file, the arithmetic
   gives the app's value, and the page prints the app's figures.
5. The Company view swaps the DCF card for this card on finance filers, and
   the benchmark counts how many finance filers get a value.
"""

import json
import statistics
from pathlib import Path

import pytest

from equity_desk import config
from equity_desk import valuation as val
from equity_desk.views.residual import (card_styles, overrides_from_ri_sliders, ri_panel,
                                        ri_slider_state)

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "WORKED_EXAMPLE.md").read_text(encoding="utf-8")
STEP = DOC[DOC.index("## Step 12."):DOC.index("## Where to see")]


# ---------------------------------------------------------------- 1. toy banks

def test_toy_bank_with_constant_roe_and_growth_has_the_closed_form_value():
    # Book equity $1,000 on 10 shares, ROE 12%, half paid out, so book equity
    # grows at g = 12% x 0.5 = 6%; cost of equity 10%, no fade. Residual income
    # is 2% x 1,000 = 20 in year 1 and grows at 6% for ever, so
    # value = 1,000 + 20 / (10% - 6%) = 1,500 = 1,000 x (12% - 6%) / (10% - 6%).
    a = val.RIAssumptions(roe=0.12, payout_ratio=0.5, cost_of_equity=0.10, fade=0.0)
    r = val.residual_income(1_000, 10, a)
    assert a.growth == pytest.approx(0.06)
    assert r.equity_value == pytest.approx(1_000 * (0.12 - 0.06) / (0.10 - 0.06), rel=1e-12)
    assert r.per_share == pytest.approx(150.0, rel=1e-12)
    assert r.book_per_share == 100.0 and r.implied_pb == pytest.approx(1.5, rel=1e-12)
    y1, y2 = r.years[0], r.years[1]
    assert (y1.opening_book, y1.net_income, y1.dividends, y1.closing_book) == \
        pytest.approx((1_000, 120, 60, 1_060))
    assert y1.residual_income == pytest.approx(20) and y2.residual_income == pytest.approx(21.2)
    assert y1.pv == pytest.approx(20 / 1.10)


@pytest.mark.parametrize("roe,payout,r", [(0.15, 0.3, 0.11), (0.08, 0.0, 0.09), (0.20, 1.0, 0.12)])
def test_closed_form_holds_for_other_toy_banks(roe, payout, r):
    g = roe * (1 - payout)
    v = val.residual_income(500, 4, val.RIAssumptions(roe, payout, r, fade=0.0))
    assert v.equity_value == pytest.approx(500 * (roe - g) / (r - g), rel=1e-12)


def test_a_bank_earning_its_cost_of_equity_is_worth_its_book_whatever_it_pays_out():
    # (Payout 0 with no fade is left out: book equity would grow at the cost of
    # equity itself, and a series growing at r has no finite sum to test.)
    for payout, fade in ((0.0, 0.2), (0.4, 0.0), (0.4, 0.2), (1.0, 0.0), (1.0, 0.2)):
        r = val.residual_income(800, 8, val.RIAssumptions(0.10, payout, 0.10, fade))
        assert r.per_share == pytest.approx(100.0) and r.implied_pb == pytest.approx(1.0)


def test_toy_bank_with_a_fade_worked_by_hand():
    # Book 1,000, ROE 12%, payout 50% (g = 6%), cost of equity 10%, fade 50%.
    # Years 1-5: residual income 20 x 1.06^(t-1), each discounted at 10%.
    # After year five it changes by q = 1.06 x 0.5 = 0.53 a year, so the
    # terminal value at the end of year 5 is RI_5 x 0.53 / (1.10 - 0.53).
    a = val.RIAssumptions(0.12, 0.5, 0.10, fade=0.5)
    r = val.residual_income(1_000, 10, a)
    ri = [20 * 1.06 ** (t - 1) for t in range(1, 6)]
    pv = sum(x / 1.10 ** t for t, x in enumerate(ri, start=1))
    tv = ri[-1] * 0.53 / (1.10 - 0.53)
    assert a.persistence == pytest.approx(0.53)
    assert r.pv_residual == pytest.approx(pv, rel=1e-12)
    assert r.terminal_value == pytest.approx(tv, rel=1e-12)
    assert r.equity_value == pytest.approx(1_000 + pv + tv / 1.10 ** 5, rel=1e-12)
    # The fade can only lower a positive spread's value against no fade.
    assert r.per_share < val.residual_income(1_000, 10, val.RIAssumptions(0.12, 0.5, 0.10, 0.0)).per_share


def test_unbounded_terminal_value_and_negative_book_are_refused():
    # ROE 12% kept, cost of equity 5%, no fade: residual income grows at 12%,
    # faster than 5%, so the sum has no limit.
    with pytest.raises(ValueError, match="no limit"):
        val.residual_income(1_000, 10, val.RIAssumptions(0.12, 0.0, 0.05, 0.0))
    with pytest.raises(ValueError, match="book equity must be positive"):
        val.residual_income(-5, 10, val.RIAssumptions(0.12, 0.5, 0.10))


# ---------------------------------------------------------------- 2. the grid

def test_grid_centre_equals_the_base_case_and_rows_and_columns_move_the_right_way():
    a = val.RIAssumptions(0.12, 0.5, 0.10, 0.2)
    g = val.ri_sensitivity(1_000, 10, a)
    assert g.centre == val.residual_income(1_000, 10, a).per_share
    assert g.rates == pytest.approx([0.09, 0.095, 0.10, 0.105, 0.11])
    assert g.growths == pytest.approx([0.10, 0.11, 0.12, 0.13, 0.14])
    for row in g.values:                     # higher ROE, higher value
        assert row == sorted(row)
    for j in range(5):                       # higher cost of equity, lower value
        col = [g.values[i][j] for i in range(5)]
        assert col == sorted(col, reverse=True)
    # A cell without a finite value is None, not a number.
    edge = val.ri_sensitivity(1_000, 10, val.RIAssumptions(0.12, 0.0, 0.125, 0.0))
    assert edge.values[0][2] is None and edge.values[4][0] is not None


# ---------------------------------------------------------------- 3. missing inputs

def test_missing_inputs_read_not_available_with_the_reason(wh):
    # Every finance filer now has a cover-page count (CME's five classes are
    # summed, share_classes.py); without one the model names it and stops.
    cme = val.company_inputs(wh, "CME")
    assert cme.ri_missing == []
    cme.shares = None
    assert cme.ri_missing == ["shares outstanding: no cover-page share count is stored"]
    text = str(ri_panel(cme, {}))
    assert "The residual income value is not available: shares outstanding: no cover-page" in text
    # Berkshire tags no dividends paid: the payout default is missing and says why.
    brk = val.company_inputs(wh, "BRK-B")
    assert brk.ri_defaults["payout_ratio"].value is None
    assert brk.ri_defaults["payout_ratio"].how == (
        "not available: the filings do not tag dividends paid in FY2023-FY2025; set a payout "
        "ratio to run the model")
    # Negative or missing book equity is named, never filled in.
    jpm = val.company_inputs(wh, "JPM")
    for equity, why in ((None, "FY2025 has no shareholders' equity line"),
                        (-1e9, "FY2025 equity is $-1,000m, not positive")):
        jpm.book_equity = equity
        assert why in jpm.ri_missing[0] and "not available" in str(ri_panel(jpm, {}))


def test_a_missing_default_is_asked_for_and_the_slider_fills_it(wh):
    spg = val.company_inputs(wh, "SPG")
    spg.shares = 100_000_000            # a made-up count, as if one were stored
    text = str(ri_panel(spg, {}))
    assert "not available until payout ratio is set (not available: the filings do not tag " \
           "dividends paid" in text
    assert "Residual income value per share" in str(ri_panel(spg, {"payout_ratio": 1.0}))


def test_defaults_without_rows_or_yield_are_missing():
    d = val.ri_defaults_from_filings([])
    assert all(x.value is None for x in d.values())
    rows = [{"fiscal_year": 2025, "roe": None, "net_income": -5e9, "dividends_paid": 1e9}]
    d = val.ri_defaults_from_filings(rows, val.Market())
    assert d["roe"].value is None and d["payout_ratio"].how.startswith(
        "not available: net income $-5,000m is not positive")
    assert d["cost_of_equity"].how == "not available: no 10-year Treasury yield is stored"


# ---------------------------------------------------------------- 4. JPMorgan, worked by hand

TEN_K = "0001628280-26-008131"     # 10-K for 2025, the latest filing of FY2023-FY2025
TEN_Q = "0001628280-26-069523"     # 10-Q whose cover gives the share count
# Each fiscal year's figures come from the latest 10-K that shows them.
ACCESSION = {2016: "0000019617-19-000054", 2017: "0000019617-20-000257",
             2018: "0000019617-21-000236", 2019: "0000019617-22-000272",
             2020: "0000019617-23-000231", 2021: "0000019617-24-000225",
             2022: "0000019617-25-000270", 2023: TEN_K, 2024: TEN_K, 2025: TEN_K}
# USD millions, as typed in step 12 of the page
EQUITY = {2016: 254_190, 2017: 255_693, 2018: 256_515, 2019: 261_330, 2020: 279_354,
          2021: 294_127, 2022: 292_332, 2023: 327_878, 2024: 344_758, 2025: 362_438}
NET_INCOME = {2017: 24_441, 2018: 32_474, 2019: 36_431, 2020: 29_131, 2021: 48_334,
              2022: 37_676, 2023: 49_552, 2024: 58_471, 2025: 57_048}
DIVIDENDS = {2023: 13_463, 2024: 14_783, 2025: 16_625}
BUYBACKS = {2023: 9_824, 2024: 18_830, 2025: 31_591}
SHARES = 2_655_609_509
CLOSE = 308.99
TREASURY_10Y = 0.0502
BETA = 1.04
TAGS = {"equity": ("StockholdersEquity", EQUITY), "net_income": ("NetIncomeLoss", NET_INCOME),
        "dividends_paid": ("PaymentsOfDividends", DIVIDENDS),
        "buybacks": ("PaymentsForRepurchaseOfCommonStock", BUYBACKS)}


@pytest.fixture(scope="module")
def sec():
    return json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_JPM.json").read_text())["facts"]


def filed(sec, tag, year, accession):
    rows = [f for f in sec["us-gaap"][tag]["units"]["USD"]
            if f["accn"] == accession and f["end"] == f"{year}-12-31"
            and (f.get("start") is None or f["start"] == f"{year}-01-01")]
    assert rows, (tag, year, accession)
    assert len({f["val"] for f in rows}) == 1
    return rows[0]["val"]


@pytest.mark.parametrize("concept", list(TAGS))
def test_each_jpm_input_is_the_filed_value(sec, wh, concept):
    tag, values = TAGS[concept]
    for year, millions in values.items():
        assert filed(sec, tag, year, ACCESSION[year]) == millions * 1_000_000, (tag, year)
        row = wh.execute("SELECT value, accession FROM staging.fundamentals WHERE ticker = 'JPM' "
                         "AND concept = ? AND fiscal_year = ?", [concept, year]).fetchone()
        assert row == (millions * 1e6, ACCESSION[year]), (concept, year)


def test_jpm_share_count_close_and_yield_are_the_filed_and_stored_ones(sec, wh):
    shares = [f for f in sec["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"]
              if f["accn"] == TEN_Q]
    assert [(f["val"], f["end"]) for f in shares] == [(SHARES, "2026-09-30")]
    date, close = wh.execute("SELECT max(date), arg_max(close, date) FROM raw.prices "
                             "WHERE symbol = 'JPM'").fetchone()
    assert str(date) == "2026-12-23" and round(close, 2) == CLOSE
    assert val.risk_free_rate(wh)[0] == pytest.approx(TREASURY_10Y)


# The page's arithmetic, from the typed inputs
ROES = {y: NET_INCOME[y] / ((EQUITY[y] + EQUITY[y - 1]) / 2) for y in NET_INCOME}
ROE = statistics.median(ROES.values())
PAYOUT = sum(DIVIDENDS.values()) / sum(NET_INCOME[y] for y in DIVIDENDS)


def test_jpm_by_hand_equals_the_app(wh):
    i = val.company_inputs(wh, "JPM")
    assert ROE == ROES[2019] == pytest.approx(36_431 / 258_922.5)
    assert sorted(ROES, key=ROES.get)[4] == 2019          # the fifth of nine
    assert sum(DIVIDENDS.values()) == 44_871 and sum(NET_INCOME[y] for y in DIVIDENDS) == 165_071
    beta = i.beta_fit.value
    assert round(beta, 2) == BETA
    ke = TREASURY_10Y + beta * 0.05
    a = i.ri_assumptions()
    assert (a.roe, a.payout_ratio, a.cost_of_equity, a.fade) == \
        pytest.approx((ROE, PAYOUT, ke, 0.20), rel=1e-12)
    assert i.book_equity == EQUITY[2025] * 1e6 and i.shares == SHARES
    # Five years by hand, in USD millions.
    g = ROE * (1 - PAYOUT)
    book, pv, ri = EQUITY[2025], 0.0, 0.0
    for t in range(1, 6):
        ri = (ROE - ke) * book
        pv += ri / (1 + ke) ** t
        book *= 1 + g
    q = (1 + g) * 0.8
    tv = ri * q / (1 + ke - q)
    value = EQUITY[2025] + pv + tv / (1 + ke) ** 5
    r = val.residual_income(i.book_equity, i.shares, a)
    assert r.equity_value == pytest.approx(value * 1e6, rel=1e-12)
    assert r.per_share == pytest.approx(value * 1e6 / SHARES, rel=1e-12)
    assert val.ri_sensitivity(i.book_equity, i.shares, a).centre == r.per_share


def test_the_page_prints_the_apps_figures(wh):
    i = val.company_inputs(wh, "JPM")
    a = i.ri_assumptions()
    r = val.residual_income(i.book_equity, i.shares, a)
    printed = [
        f"{ROE:.2%}", f"{ROES[2025]:.2%}", f"{PAYOUT:.2%}", f"{a.cost_of_equity:.2%}",
        f"{a.growth:.2%}", f"{a.persistence:.4f}", f"{(ROE - a.cost_of_equity) * 100:.2f}",
        f"${r.book_per_share:,.2f}", f"${r.per_share:,.2f}", f"{r.implied_pb:.2f}x",
        f"{CLOSE / r.book_per_share:.2f}x", f"{r.per_share / CLOSE - 1:.1%}",
        f"{r.pv_residual / 1e6:,.0f}", f"{r.terminal_value / 1e6:,.0f}",
        f"{r.pv_terminal / 1e6:,.0f}", f"{r.equity_value / 1e6:,.0f}",
        f"{(sum(DIVIDENDS.values()) + sum(BUYBACKS.values())) / 165_071:.1%}",
    ]
    printed += [f"{getattr(y, k) / 1e6:,.0f}" for y in r.years
                for k in ("opening_book", "net_income", "dividends", "residual_income", "pv")]
    printed += [f"{y.discount_factor:.4f}" for y in r.years]
    printed += [f"{ROES[y]:.2%}" for y in ROES]
    grid = val.ri_sensitivity(i.book_equity, i.shares, a)
    printed += [f"${v:,.2f}" for row in grid.values for v in row]
    for s in printed:
        assert s in STEP, s


# ---------------------------------------------------------------- 5. the app and the benchmark

def test_finance_filers_get_the_residual_income_card_instead_of_the_dcf(wh):
    from equity_desk.app import create_app
    jpm, aapl = val.company_inputs(wh, "JPM"), val.company_inputs(wh, "AAPL")
    assert card_styles(jpm) == ({"display": "none"}, {})
    assert card_styles(aapl) == ({}, {"display": "none"})
    # REITs (6798) and insurers (6331) are SIC 60 to 67 as well.
    assert val.company_inputs(wh, "PLD").is_financial and val.company_inputs(wh, "PGR").is_financial
    layout = create_app(wh, llm=None).layout
    ids = []

    def walk(c):
        if hasattr(c, "id"):
            ids.append(c.id)
        kids = getattr(c, "children", None)
        for k in kids if isinstance(kids, (list, tuple)) else [kids] if kids is not None else []:
            walk(k)
    walk(layout)
    assert "ri-result" in ids and "ri-card-box" in ids and "dcf-card-box" in ids
    assert [k for k in ids if isinstance(k, dict) and k.get("type") == "ri"] == \
        [{"type": "ri", "key": s.key} for s in val.RI_SPECS]


def test_ri_panel_shows_value_grid_and_price_to_book(wh):
    i = val.company_inputs(wh, "JPM")
    values, hows = ri_slider_state(i)
    assert values == [round(ROE * 100, 4), round(PAYOUT * 100, 4),
                      round(i.ri_assumptions().cost_of_equity * 100, 4), 20.0]
    assert hows[0] == "Default 14.1%: median of 9 yearly ROEs (net income / average equity), " \
                      "FY2017-FY2025"
    assert "buybacks of $60,245m returned more" in hows[1]
    r = val.residual_income(i.book_equity, i.shares, i.ri_assumptions())
    text = str(ri_panel(i, {}))
    assert f"${r.per_share:,.2f}" in text and f"{r.implied_pb:.2f}x" in text
    assert f"price-to-book {CLOSE / r.book_per_share:.2f}x" in text
    # Moving ROE to 18% on the slider raises the value to the model at 18%.
    o = overrides_from_ri_sliders([18, None, None, None])
    assert o == {"roe": 0.18, "payout_ratio": None, "cost_of_equity": None, "fade": None}
    # Sliders left at the (rounded) defaults are no override: the card shows the
    # defaults to full precision.
    assert overrides_from_ri_sliders(values, i) == {s.key: None for s in val.RI_SPECS}
    assert overrides_from_ri_sliders(values) == {
        s.key: v / 100 for s, v in zip(val.RI_SPECS, values)}
    moved = val.residual_income(i.book_equity, i.shares, i.ri_assumptions(o))
    assert moved.per_share > r.per_share and f"${moved.per_share:,.2f}" in str(ri_panel(i, o))


def test_ri_callback_gives_the_same_panel_as_the_builder(wh):
    from equity_desk.app import create_app
    client = create_app(wh, llm=None).server.test_client()
    client.get("/")
    values = [None, 40, None, None]
    r = client.post("/_dash-update-component", json={
        "output": "..ri-result.children...ri-live.children..",
        "outputs": [{"id": "ri-result", "property": "children"},
                    {"id": "ri-live", "property": "children"}],
        "changedPropIds": ["ticker.value"],
        "inputs": [{"id": "ticker", "property": "value", "value": "BAC"},
                   [{"id": {"type": "ri", "key": s.key}, "property": "value", "value": v}
                    for s, v in zip(val.RI_SPECS, values)]]})
    resp = r.get_json()["response"]
    got = resp["ri-result"]["children"]
    bac = val.company_inputs(wh, "BAC")
    want = ri_panel(bac, overrides_from_ri_sliders(values, bac))
    assert json.loads(json.dumps(want.to_plotly_json(), default=lambda c: c.to_plotly_json())) == got
    from equity_desk.views.residual import ri_live_text
    assert resp["ri-live"]["children"] == ri_live_text(bac, overrides_from_ri_sliders(values, bac))


def test_benchmark_counts_finance_filers_with_a_value(wh):
    from equity_desk.bench import residual_income_summary
    s = residual_income_summary(wh)
    assert (s["finance_filers"], s["valued"], s["grid_centre_equals_base"]) == (24, 22, 22)
    # CME and Interactive Brokers are valued since their classes are summed;
    # Berkshire and Simon have a count but tag no dividends paid (payout missing).
    assert sorted(s["not_valued"]) == ["BRK-B", "SPG"]
    assert s["values"]["JPM"]["per_share"] == round(
        val.residual_income(*(lambda i: (i.book_equity, i.shares, i.ri_assumptions()))(
            val.company_inputs(wh, "JPM"))).per_share, 2)
    committed = json.loads((ROOT / "results" / "benchmark.json").read_text())["residual_income"]
    assert committed == json.loads(json.dumps(s))
