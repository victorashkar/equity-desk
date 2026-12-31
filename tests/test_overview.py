"""The overview at the top of the Company view: KO, JPM and BRK-B worked by
hand from their 10-Ks, 'not available' with its reason, the value tile at a
moved slider, the small trends drawn point by point, the one empty state,
and the heights the loading skeletons hold.

That every tile equals the figure in the card it links to is checked for all
100 companies in view_trace.check_overview (tests/test_view_trace.py); here
that check is shown to fail on a tile that is off.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from equity_desk import queries
from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import dcf as dv
from equity_desk.views import overview as ov
from equity_desk.views.common import empty_state
from equity_desk.views.company import SECTIONS, card_heights, snapshot_card
from equity_desk.views.economic_profit import economic_profit_panel
from equity_desk.views.history import history_panel

ASSETS = Path(__file__).resolve().parents[1] / "src" / "equity_desk" / "assets"


def tiles(wh, ticker: str) -> dict[str, ov.Tile]:
    found = [*ov.stored_tiles(wh, ticker), ov.value_tile(val.company_inputs(wh, ticker), {})]
    return {t.key: t for t in found}


def test_ko_by_hand(wh):
    t = tiles(wh, "KO")
    # FY2025 10-K: revenue 47,941 on 47,061 the year before = +1.87%;
    # operating income 13,762 / 47,941 = 28.71%; operating cash flow 7,408 less
    # capital expenditure 2,112 = 5,296.
    assert (t["revenue"].value, t["revenue"].note) == ("$47,941m", "growth 1.9% on FY2024")
    assert (t["margin"].label, t["margin"].value) == ("Operating margin, FY2025", "28.7%")
    assert t["fcf"].value == "$5,296m"
    assert (t["return"].value, t["return"].note) == ("17.9%", "against a WACC of 5.7%")
    # $58.35 / $92.78 - 1 = -37.1%.
    assert (t["value"].value, t["value"].note) == ("$58.35", "-37.1% from the $92.78 close")
    assert not t["value"].changed
    assert [x.target for x in t.values()] == ["statements-section", "ratios-section", "ep-card",
                                              "ratios-section", "history-card", "dcf-card"]
    assert "XBRL tag Revenues, 10-K 0001628280-26-010047" in t["revenue"].hover
    assert "Trend: FY2016 $41,863m to FY2025 $47,941m. Go to Statements." in t["revenue"].hover


def test_a_bank_shows_its_own_figures(wh):
    t = tiles(wh, "JPM")
    assert (t["margin"].label, t["margin"].value) == ("Net interest margin, FY2025", "2.5%")
    assert (t["return"].label, t["return"].value, t["return"].target) == (
        "Return on equity, FY2025", "16.1%", "dupont-card")
    # $179.34 / $308.99 - 1 = -42.0%.
    assert (t["value"].label, t["value"].value, t["value"].target) == (
        "Residual income value", "$179.34", "ri-card")
    assert t["value"].note == "-42.0% from the $308.99 close"
    # An insurer earns no interest margin, so it keeps the operating margin.
    assert tiles(wh, "BRK-B")["margin"].label == "Operating margin, FY2025"


@pytest.mark.parametrize("ticker, key, reason", [
    ("ADP", "margin", "needs Operating income"),
    ("ADP", "fcf", "needs Capital expenditure"),
    ("ADP", "value", "no default for operating margin and reinvestment rate; set it on the slider"),
    ("META", "value", "the latest filing lacks short term debt"),
    ("INTC", "pe", "loss: net income not positive"),
    ("BKNG", "pe", "net income not filed for this period"),
    ("IBKR", "margin", "no average interest-earning assets are stored from its 10-Ks"),
    ("BRK-B", "value", "no default for payout ratio; set it on the slider"),
])
def test_a_missing_figure_says_why(wh, ticker, key, reason):
    t = tiles(wh, ticker)[key]
    assert (t.value, t.note) == ("not available", reason)
    link = ov.tile(t)
    assert "na-value" in link.children[1].className and link.href == f"#{t.target}"


def test_no_price_no_close_and_no_multiple(wh_unpriced):
    company = next(c for c in queries.companies(wh_unpriced) if c["ticker"] == "NVDA")
    text = vt.text_of(ov.head(wh_unpriced, company))
    assert "NVIDIA" in text and "not available no daily price is stored for this company" in text
    t = tiles(wh_unpriced, "NVDA")
    assert (t["pe"].value, t["pe"].note) == ("not available", "no daily price is stored for this company")
    assert "close not available" in t["value"].note or t["value"].value == "not available"


def test_the_head(wh):
    company = next(c for c in queries.companies(wh) if c["ticker"] == "KO")
    text = " ".join(vt.text_of(ov.head(wh, company)).split())
    # The raw file's closes: $92.78 on 2026-12-21 over $70.09 a year earlier.
    assert text == ("COCA COLA CO Beverages Fiscal year 2025, ended 2025-12-31 $92.78 "
                    "close 2026-12-21, +32.4% in 1 year")


# ---------------------------------------------------------------- the value tile and the sliders

def test_a_moved_slider_changes_the_value_and_is_marked(wh):
    inputs = val.company_inputs(wh, "KO")
    values, _ = dv.slider_state(inputs)
    i = [s.key for s in val.SPECS].index("revenue_growth")
    values[i] += 1.0                                            # one percentage point
    over = dv.overrides_from_sliders(values, False, True, inputs, False)
    t = ov.value_tile(inputs, over)
    panel, _ = dv.dcf_outputs(inputs, over)
    assert t.value == dict(vt.definitions(panel))["DCF value per share"] != "$58.35"
    assert t.changed and t.note.endswith("from the $92.78 close; default $58.35")
    link = ov.tile(t)
    assert "Changed" in vt.text_of(link) and "ed-tile-moved" in link.className
    assert "Changed" not in vt.text_of(ov.tile(ov.value_tile(inputs, {})))


@pytest.mark.parametrize("mid, sbc, synth, changed", [
    (False, True, False, False), (True, True, False, True), (False, False, False, True),
    (False, True, True, True)])
def test_a_switch_off_its_default_counts_as_changed(wh, mid, sbc, synth, changed):
    inputs = val.company_inputs(wh, "KO")
    values, _ = dv.slider_state(inputs)
    assert ov.moved(dv.overrides_from_sliders(values, mid, sbc, inputs, synth)) is changed


def test_a_missing_default_filled_on_the_slider_gives_a_value(wh):
    inputs = val.company_inputs(wh, "ADP")
    t = ov.value_tile(inputs, {"operating_margin": 0.25, "reinvestment_rate": 0.2})
    assert t.value.startswith("$") and t.changed and t.note.endswith("default not available")


# ---------------------------------------------------------------- the small trends

def test_a_line_is_drawn_point_by_point_with_its_gaps():
    # A 100 by 28 box with 2 units of padding: 10 is the bottom (y 26), 30 the
    # top (y 2), 20 half way (y 14); three points sit at x 0, 50 and 100.
    assert ov.spark_paths([10, 20, 30], 10, 30) == "M0.00 26.00L50.00 14.00L100.00 2.00"
    # A missing year breaks the line; a point on its own is a short dash.
    assert ov.spark_paths([10, None, 30], 10, 30) == "M0.00 26.00h2M100.00 2.00h2"
    # Bars run from zero (y 14 between -1 and 1): one up, one down.
    assert ov.spark_paths([1, -1], -1, 1, bars=True) == (
        "M7.50 14.00V2.00h35.00V14.00zM57.50 14.00V26.00h35.00V14.00z")


def test_a_trend_needs_two_points_and_the_wacc_is_a_second_dashed_line(wh):
    assert not getattr(ov.spark(None), "children", None)
    one = ov.Trend((("FY2024", None), ("FY2025", 1.0)), "usd")
    assert not getattr(ov.spark(one), "children", None)
    lines = ov.spark(tiles(wh, "KO")["return"].trend).children
    assert [x.className for x in lines] == ["ed-spark-line", "ed-spark-line ed-spark-against"]
    assert "dasharray" not in lines[0].style["maskImage"] and "dasharray" in lines[1].style["maskImage"]


# ---------------------------------------------------------------- the trace fails when a tile is off

def test_the_trace_reports_a_tile_that_differs_from_its_card(wh):
    ctx = vt.context(wh)
    src, inputs = ctx.sources("KO"), val.company_inputs(wh, "KO")
    panel, _ = dv.dcf_outputs(inputs, {})
    good = ov.value_tile(inputs, {})

    def failures(tile):
        ledger = vt.Ledger()
        vt.check_overview_value(vt.Card(ledger, "KO", "overview"), src, tile, inputs, panel, {})
        return [f["where"] for f in ledger.failures]

    assert failures(good) == []
    assert failures(replace(good, value="$58.36")) == ["value against its card", "value"]
    assert failures(replace(good, value="not available")) == ["value against its card", "value"]
    assert failures(replace(good, changed=True)) == ["value marked as changed"]
    assert failures(replace(good, note="-37.2% from the $92.78 close")) == ["value note"]


# ---------------------------------------------------------------- one empty state

def test_every_card_uses_the_one_empty_state(wh, wh_unpriced):
    def empty(c):
        return [x for x in vt.walk(c) if getattr(x, "className", None) == "ed-empty small"]

    one = empty_state("the reason.", "the rest.", "an-id")
    assert one.id == "an-id" and vt.text_of(one) == "Not available the reason. Stored instead: the rest."
    meta = val.company_inputs(wh, "META")
    cases = {"DCF": dv.dcf_outputs(meta, {})[0], "return on capital": economic_profit_panel(wh, "JPM", True)[1],
             "snapshot": snapshot_card(None), "valuation history": history_panel(wh_unpriced, "NVDA", "pe", True)[1]}
    for name, card in cases.items():
        assert len(empty(card)) == 1, name
        assert "Stored instead: " in vt.text_of(card), name


# ---------------------------------------------------------------- the skeletons

def test_every_company_has_a_height_for_every_section(wh):
    t = json.loads(card_heights())
    assert t["widths"] == [375, 768, 1280] and t["sections"] == [s for s, _ in SECTIONS]
    financial = {c["ticker"]: val.company_inputs(wh, c["ticker"]).is_financial for c in queries.companies(wh)}
    assert sorted(t["heights"]) == sorted(financial)
    at = {s: i for i, s in enumerate(t["sections"])}
    for ticker, rows in t["heights"].items():
        assert len(rows) == 3
        for row in rows:
            # Only the valuation card the company does not have is missing.
            missing = {s for s, i in at.items() if row[i] is None}
            assert missing == ({"dcf-card", "projection-card"} if financial[ticker] else {"ri-card"}), ticker
            assert all(h > 100 for h in row if h is not None)


def test_the_loading_script_and_the_page_agree(wh):
    js = (ASSETS / "loading.js").read_text(encoding="utf-8")
    app = create_app(wh, llm=None)
    view = next(c for c in vt.walk(app.layout) if getattr(c, "id", None) == "company-view")
    live = next(c for c in vt.walk(view) if getattr(c, "id", None) == "company-loading")
    props = live.to_plotly_json()["props"]
    assert (props["role"], props["aria-live"]) == ("status", "polite")
    assert "company-loading" in js and "dataset.heights" in js
    assert json.loads(view.to_plotly_json()["props"]["data-heights"])["widths"] == [375, 768, 1280]
    # The one-column and two-column widths the script writes are the tokens'.
    tokens = (ASSETS / "tokens.css").read_text(encoding="utf-8")
    assert re.search(r"--ed-bp-xl: 1200px", tokens) and "w >= 1200" in js
