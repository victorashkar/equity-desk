"""The Compare tab: ratio table, indexed revenue, best and worst marks, the
URL, the peers card link, motion and theme colours.

PepsiCo is not one of the 100 stored companies: the universe rule keeps at
most 25 companies per SIC division and division D was full when PepsiCo came
up (data/universe_skipped.csv). Coca-Cola is therefore checked against Philip
Morris International, the other branded consumer company in the universe.
Every expected figure below is worked by hand from the mart rows in the
comments (USD millions, mart.fundamentals_wide and mart.ttm); none is read
back from compare.py.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

from equity_desk import compare as cmp
from equity_desk import peers as pr
from equity_desk.app import create_app
from equity_desk.views import theme
from equity_desk.views.company import peers_card
from equity_desk.views.compare import (COMPARE_FIGURES, compare_panel, company_cards, motion_ms,
                                       ratio_table, transition)

from test_app import _find

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "src" / "equity_desk" / "assets" / "style.css").read_text(encoding="utf-8")


def cells(rows, ratio, period):
    return next(r for r in rows if r.ratio == ratio and r.period == period).cells


def test_pepsico_is_not_stored_and_is_dropped_from_a_link(wh):
    skipped = {r["ticker"]: r for r in csv.DictReader(open(ROOT / "data" / "universe_skipped.csv"))}
    assert "already has 25" in skipped["PEP"][list(skipped["PEP"])[-1]]
    known = {t for (t,) in wh.execute("SELECT ticker FROM raw.companies").fetchall()}
    assert "PEP" not in known and {"KO", "PM"} <= known
    assert cmp.selection_from_search("?compare=KO,PEP,PM", known) == ["KO", "PM"]


# ------------------------------------------------------------------ the table, by hand

def test_coca_cola_against_philip_morris_latest_fiscal_year(wh):
    rows = cmp.ratio_rows(wh, ["KO", "PM"])
    got = {r.ratio: r.cells for r in rows if r.period == "fy"}
    # KO FY2025: revenue 47,941, gross profit 29,544, operating income 13,762,
    #   net income 13,107, OCF 7,408, capex 2,112, equity 32,169 (FY2024 24,856),
    #   LTD 42,119, STD 3,373, cash 10,270, CA 31,044, CL 21,281, interest 1,654,
    #   tax 2,861, pretax 15,998; FY2024 revenue 47,061.
    ko = {
        "gross_margin": 29_544 / 47_941,                                   # 0.61626
        "operating_margin": 13_762 / 47_941,                               # 0.28706
        "net_margin": 13_107 / 47_941,                                     # 0.27340
        "fcf_margin": (7_408 - 2_112) / 47_941,                            # 0.11047
        "roe": 13_107 / ((24_856 + 32_169) / 2),                           # 0.45969
        "roic": 13_762 * (1 - 2_861 / 15_998) / (32_169 + 42_119 + 3_373 - 10_270),  # 0.16769
        "revenue_growth": 47_941 / 47_061 - 1,                             # 0.01870
        "debt_to_equity": (42_119 + 3_373) / 32_169,                       # 1.41416
        "current_ratio": 31_044 / 21_281,                                  # 1.45876
        "interest_cover": 13_762 / 1_654,                                  # 8.32044
    }
    # PM FY2025: revenue 40,648 (FY2024 37,878), gross profit 27,282, operating
    #   income 14,892, net income 11,348, OCF 12,233, capex 1,569, equity -9,994
    #   (FY2024 -11,750), LTD 45,134, STD 3,701, cash 4,872, CA 24,363, CL 25,427,
    #   interest 1,587, tax 2,737, pretax 13,880.
    pm = {
        "gross_margin": 27_282 / 40_648,                                   # 0.67118
        "operating_margin": 14_892 / 40_648,                               # 0.36636
        "net_margin": 11_348 / 40_648,                                     # 0.27918
        "fcf_margin": (12_233 - 1_569) / 40_648,                           # 0.26235
        "roe": 11_348 / ((-11_750 - 9_994) / 2),                           # -1.04378
        "roic": 14_892 * (1 - 2_737 / 13_880) / (-9_994 + 45_134 + 3_701 - 4_872),  # 0.35195
        "revenue_growth": 40_648 / 37_878 - 1,                             # 0.07313
        "debt_to_equity": (45_134 + 3_701) / -9_994,                       # -4.88643
        "current_ratio": 24_363 / 25_427,                                  # 0.95815
        "interest_cover": 14_892 / 1_587,                                  # 9.38374
    }
    for ratio in ko:
        assert got[ratio]["KO"].value == pytest.approx(ko[ratio], rel=1e-9), ratio
        assert got[ratio]["PM"].value == pytest.approx(pm[ratio], rel=1e-9), ratio
        assert got[ratio]["KO"].period == got[ratio]["PM"].period == "FY2025"
    assert got["operating_margin"]["KO"].text == "28.7%"
    assert got["operating_margin"]["KO"].formula == "OperatingIncomeLoss / Revenue"
    assert got["debt_to_equity"]["PM"].text == "-4.89x"
    # Best and worst, two companies: the higher wins except for debt to equity.
    marks = {r: (got[r]["KO"].mark, got[r]["PM"].mark) for r in ko}
    assert marks == {
        "gross_margin": ("worst", "best"), "operating_margin": ("worst", "best"),
        "net_margin": ("worst", "best"),            # 27.3% against 27.9%
        "fcf_margin": ("worst", "best"), "roic": ("worst", "best"),
        "revenue_growth": ("worst", "best"), "current_ratio": ("best", "worst"),
        "interest_cover": ("worst", "best"),
        # PM's equity is negative: its ROE and debt to equity are shown, not
        # ranked, which leaves one rankable company and so no mark at all.
        "roe": (None, None), "debt_to_equity": (None, None),
    }
    assert got["roe"]["PM"].note == got["debt_to_equity"]["PM"].note == cmp.NEGATIVE_EQUITY


def test_coca_cola_against_philip_morris_ttm(wh):
    rows = cmp.ratio_rows(wh, ["KO", "PM"])
    # KO TTM to 2026-10-02: revenue 51,054, operating income 15,337, net income
    #   14,629, OCF 16,227, capex 1,945, equity 37,372, CA 33,326, CL 24,209.
    # PM TTM to 2026-09-30: revenue 43,138, operating income 16,662, net income
    #   10,709, OCF 15,154, capex 1,559, equity -7,937, CA 25,788, CL 25,195.
    want = {
        "operating_margin": (15_337 / 51_054, 16_662 / 43_138, ("worst", "best")),   # 30.0 / 38.6%
        "net_margin": (14_629 / 51_054, 10_709 / 43_138, ("best", "worst")),         # 28.7 / 24.8%
        "fcf_margin": ((16_227 - 1_945) / 51_054, (15_154 - 1_559) / 43_138, ("worst", "best")),
        "current_ratio": (33_326 / 24_209, 25_788 / 25_195, ("best", "worst")),      # 1.38 / 1.02
        "roe": (14_629 / 37_372, 10_709 / -7_937, (None, None)),                    # PM not ranked
    }
    for ratio, (ko, pm, marks) in want.items():
        c = cells(rows, ratio, "ttm")
        assert c["KO"].value == pytest.approx(ko, rel=1e-9), ratio
        assert c["PM"].value == pytest.approx(pm, rel=1e-9), ratio
        assert (c["KO"].mark, c["PM"].mark) == marks, ratio
        assert (c["KO"].period, c["PM"].period) == ("TTM to 2026-10-02", "TTM to 2026-09-30")
    # Interest cover has no TTM version: a fiscal-year line only.
    assert [r.period for r in rows if r.ratio == "interest_cover"] == ["fy"]


def test_revenue_indexed_to_the_first_common_year(wh):
    ix = cmp.indexed_revenue(wh, ["KO", "PM"])
    assert ix.first_year == 2016
    # KO revenue FY2016 41,863, FY2020 33,014, FY2025 47,941;
    # PM FY2016 26,685, FY2017 28,748, FY2025 40,648.
    assert ix.series["KO"][2016] == (41_863e6, 100.0)
    assert ix.series["KO"][2020][1] == pytest.approx(33_014 / 41_863 * 100)   # 78.86
    assert ix.series["KO"][2025][1] == pytest.approx(47_941 / 41_863 * 100)   # 114.52
    assert ix.series["PM"][2017][1] == pytest.approx(28_748 / 26_685 * 100)   # 107.73
    assert ix.series["PM"][2025][1] == pytest.approx(40_648 / 26_685 * 100)   # 152.33
    assert sorted(ix.series["PM"]) == list(range(2016, 2026))
    fig = compare_panel(wh, ["KO", "PM"], {})[7]
    assert list(fig.data[0].x)[-1] == "FY2025" and fig.data[0].y[-1] == pytest.approx(114.519, abs=1e-3)


def test_index_has_no_common_year_when_none_is_shared():
    class Con:                      # two companies with no fiscal year in common
        def execute(self, sql, params):
            data = {"A": [(2019, 10.0), (2020, 11.0)], "B": [(2022, 5.0)]}
            return type("R", (), {"fetchall": lambda _: data[params[0]]})()
    ix = cmp.indexed_revenue(Con(), ["A", "B"])
    assert ix.first_year is None and ix.note.startswith("Not available")


# ------------------------------------------------------------------ missing figures

def test_a_missing_figure_reads_not_available_and_is_never_ranked(wh):
    # J&J tags no operating income in any year (README, Problem): its operating
    # margin, ROIC and interest cover are missing.
    rows = cmp.ratio_rows(wh, ["KO", "PM", "JNJ"])
    for ratio, period in (("operating_margin", "fy"), ("operating_margin", "ttm"),
                          ("roic", "fy"), ("interest_cover", "fy")):
        c = cells(rows, ratio, period)
        assert c["JNJ"].value is None and c["JNJ"].text == "not available"
        assert c["JNJ"].mark is None and not c["JNJ"].rankable
        assert (c["KO"].mark, c["PM"].mark) == ("worst", "best")
    # With KO and J&J alone, one rankable figure: no best, no worst.
    alone = cells(cmp.ratio_rows(wh, ["KO", "JNJ"]), "operating_margin", "fy")
    assert alone["KO"].mark is None and alone["JNJ"].mark is None
    html_ = str(ratio_table(rows, ["KO", "PM", "JNJ"], {}))
    assert "not available" in html_ and "na-value" in html_
    assert "not available" in str(company_cards(rows, ["KO", "PM", "JNJ"], {}))
    # J&J's default DCF has no operating margin default, so no value either.
    d = cmp.default_dcf(wh, "JNJ")
    assert d.per_share is None and d.gap is None and "operating margin" in d.reason


def test_mark_best_worst_on_made_up_rows():
    def row(better, **vals):
        r = cmp.Row("x", "X", "fy", better)
        r.cells = {k: cmp.Cell(v, str(v), "FY1", None) for k, v in vals.items()}
        return cmp.mark_best_worst(r)
    r = row("higher", A=3.0, B=1.0, C=None, D=2.0)
    assert {k: c.mark for k, c in r.cells.items()} == {"A": "best", "B": "worst", "C": None, "D": None}
    r = row("lower", A=3.0, B=1.0)
    assert (r.cells["A"].mark, r.cells["B"].mark) == ("worst", "best")
    r = row("higher", A=2.0, B=2.0, C=1.0)                 # a tie marks both
    assert [c.mark for c in r.cells.values()] == ["best", "best", "worst"]
    r = row("higher", A=2.0, B=2.0)                        # all equal: nothing marked
    assert [c.mark for c in r.cells.values()] == [None, None]


def test_negative_equity_returns_are_left_out_of_the_chart(wh):
    hist, notes = cmp.ratio_history(wh, ["KO", "PM"], cmp.RETURNS, 2016)
    assert all(v is None for v in hist["roe"]["PM"].values())
    assert hist["roe"]["KO"][2025] == pytest.approx(13_107 / ((24_856 + 32_169) / 2))
    assert notes == ["PM return on equity left out for FY2017-FY2025: equity is zero or negative"]


# ------------------------------------------------------------------ the URL

def _client(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    client.get("/")
    nav = next(k for k in app.callback_map if k.startswith("..ticker.value...main-tab"))
    outputs = [{"id": "ticker", "property": "value"}, {"id": "main-tab", "property": "active_tab"},
               {"id": "compare-select", "property": "value"}, {"id": "url", "property": "search"},
               {"id": "trends-mode", "property": "value"}]

    def post(changed, search, chosen, mode="fy", ticker=None):
        r = client.post("/_dash-update-component", json={
            "output": nav, "outputs": outputs, "changedPropIds": [changed],
            "inputs": [{"id": "url", "property": "search", "value": search},
                       {"id": "compare-select", "property": "value", "value": chosen},
                       {"id": "trends-mode", "property": "value", "value": mode},
                       {"id": "ticker", "property": "value", "value": ticker},
                       {"id": "nav-pick", "property": "data", "value": None}],
            "state": [{"id": "valuation-own", "property": "data", "value": None}]})
        return r.get_json().get("response", {})
    return app, post


def test_the_url_round_trips_the_selection(wh):
    _, post = _client(wh)
    # Picking companies writes them into the address ...
    out = post("compare-select.value", "", ["KO", "PM", "MRK"])
    assert out == {"url": {"search": "?compare=KO,PM,MRK"}}
    # ... and opening that address picks them again in the Compare tab.
    out = post("url.search", "?compare=KO,PM,MRK", None)
    assert out["main-tab"]["active_tab"] == "compare"
    assert out["compare-select"]["value"] == ["KO", "PM", "MRK"]
    # A fifth pick is dropped; one pick leaves the address alone.
    out = post("compare-select.value", "", ["KO", "PM", "MRK", "JNJ", "AAPL"])
    assert out["compare-select"]["value"] == ["KO", "PM", "MRK", "JNJ"]
    assert out["url"]["search"] == "?compare=KO,PM,MRK,JNJ"
    assert post("compare-select.value", "", ["KO"]) == {}
    # Screener links still open the Company tab.
    out = post("url.search", "?ticker=KO", None)
    assert out["ticker"]["value"] == "KO" and out["main-tab"]["active_tab"] == "company"


def test_selection_helpers():
    known = {"KO", "PM", "MRK", "JNJ", "AAPL"}
    assert cmp.search_for(["KO", "PM"]) == "?compare=KO,PM"
    assert cmp.selection_from_search(cmp.search_for(["KO", "PM"]), known) == ["KO", "PM"]
    assert cmp.selection_from_search("?compare=ko,KO,XYZ,pm", known) == ["KO", "PM"]
    assert cmp.selection_from_search("?ticker=KO", known) is None
    assert cmp.clean_selection(["AAPL", "KO", "PM", "MRK", "JNJ"], known) == ["AAPL", "KO", "PM", "MRK"]


def test_peers_card_link_opens_the_tab_with_the_company_and_its_peers(wh):
    model = pr.load(wh)
    # Coca-Cola's five nearest peers: Merck, J&J, Union Pacific, IBM, Verizon.
    assert [p.ticker for p in model.peers["KO"]] == ["MRK", "JNJ", "UNP", "IBM", "VZ"]
    link = _find(peers_card(model, "KO"), "peers-compare-link")
    assert link.href == "/?compare=KO,MRK,JNJ,UNP"
    assert link.children == "Compare KO with MRK, JNJ, UNP"
    _, post = _client(wh)
    out = post("url.search", link.href.lstrip("/"), None)
    assert out["main-tab"]["active_tab"] == "compare"
    assert out["compare-select"]["value"] == ["KO", "MRK", "JNJ", "UNP"]


# ------------------------------------------------------------------ the tab

def test_compare_callback_fills_every_part(wh):
    app = create_app(wh, llm=None)
    assert _find(app.layout, "compare-view") is not None
    key = next(k for k in app.callback_map if k.startswith("..compare-message.children"))
    assert all(f"{f}.figure" in key for f in COMPARE_FIGURES)
    out = compare_panel(wh, ["KO", "PM"], {"KO": "COCA COLA CO"})
    assert out[0] == "Comparing KO, PM."
    dcf = str(out[6])
    # KO's default DCF is $58.35 against the $92.78 close (docs/WORKED_EXAMPLE.md):
    # 58.35 / 92.78 - 1 = -37.1%. PM tags no stock-based compensation, but its
    # operating margin already holds the expense, so with the switch on its
    # default DCF runs without it (issue 113).
    assert "$58.35" in dcf and "$92.78 on 2026-12-21" in dcf and "37.1% below the close" in dcf
    assert "$232.69" in dcf and "no default for" not in dcf
    # J&J tags no operating income in its latest 10-K, so its DCF waits.
    jnj = str(compare_panel(wh, ["KO", "JNJ"], {})[6])
    assert "no default for operating margin, reinvestment rate" in jnj
    short = compare_panel(wh, ["KO"], {})
    assert short[0] == "Pick at least 2 companies to compare (KO is picked)."


# ------------------------------------------------------------------ motion and theme

def test_reduced_motion_stops_the_chart_transitions(wh):
    # --ed-duration is 200ms in tokens.css; the CSS rule stops the table and
    # card fade, and the charts read the same media query through a store.
    assert motion_ms() == 200
    assert transition(False) == {"duration": 200, "easing": "cubic-out"}
    assert transition(True) == {"duration": 0}
    moving = compare_panel(wh, ["KO", "PM"], {}, reduced=False)
    still = compare_panel(wh, ["KO", "PM"], {}, reduced=True)
    for fig in moving[7:]:
        assert fig.layout.transition.duration == 200
    for fig in still[7:]:
        assert fig.layout.transition.duration == 0
    app = create_app(wh, llm=None)
    app.server.test_client().get("/")          # Dash registers callbacks on the first request
    assert "reduced-motion.data" in app.callback_map
    assert any("matchMedia('(prefers-reduced-motion: reduce)')" in js for js in app._inline_scripts)
    # The fade uses the motion tokens, and the reduced-motion rule overrides it.
    assert re.search(r"\.cmp-cell, \.cmp-card, \.cmp-dl dd \{ animation: ed-fade-in "
                     r"var\(--ed-duration\) var\(--ed-ease\); \}", STYLE)
    assert re.search(r"@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after "
                     r"\{\s*transition: none !important;\s*animation: none !important;", STYLE)


@pytest.mark.parametrize("name", ["dark", "light"])
def test_theme_colours_come_from_the_tokens(wh, name):
    t = theme.tokens()[name]
    out = compare_panel(wh, ["KO", "PM", "MRK", "JNJ"], {}, dark=name == "dark")
    for fig in out[7:]:
        assert fig.layout.template.layout.paper_bgcolor == t["raised"]
        assert [d.line.color for d in fig.data] == [t[f"series-{i}"] for i in (1, 2, 3, 4)]
    # The four company colours differ, and the swatch classes use the same tokens.
    assert len({t[f"series-{i}"] for i in (1, 2, 3, 4)}) == 4
    for i in (1, 2, 3, 4):
        assert f".cmp-s{i} {{ background: var(--ed-series-{i}); }}" in STYLE
    # Best and worst read in words and in the positive and negative tokens.
    assert ".cmp-best { box-shadow: inset 3px 0 0 var(--ed-positive); }" in STYLE
    assert ".cmp-worst { box-shadow: inset 3px 0 0 var(--ed-negative); }" in STYLE
    table = str(out[1])
    assert "'best'" in table and "'worst'" in table


def test_layout_reflows_to_cards_on_a_phone():
    # Below 768 px the table is hidden and the cards are shown.
    m = re.search(r"@media \(max-width: 767\.98px\) \{\s*\.cmp-wide \{ display: none; \}\s*"
                  r"\.cmp-narrow \{ display: block; \}", STYLE)
    assert m and ".cmp-narrow { display: none; }" in STYLE


def test_screenshots_at_375_and_1280_px_in_both_themes_are_committed_and_shown():
    import struct
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import capture_compare
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert capture_compare.TICKERS == ("KO", "PM", "MRK", "JNJ")
    assert (capture_compare.DESKTOP, capture_compare.PHONE) == (1280, 375)
    for name in ("dark", "light"):
        for phone in (False, True):
            path = capture_compare.shot_path(name, phone)
            head = path.read_bytes()[:24]
            assert head[:8] == b"\x89PNG\r\n\x1a\n", path.name
            w, _ = struct.unpack(">II", head[16:24])
            # the capture is the view's box: the screen width less the page padding
            assert w == (367 * capture_compare.PHONE_SCALE if phone else 1272), (path.name, w)
            assert path.relative_to(ROOT).as_posix() in readme
