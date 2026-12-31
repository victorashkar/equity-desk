"""The band at the top of the Company view (headline.py, views/headline.py):
Coca-Cola's six figures worked by hand from its FY2025 10-K and closes, a
missing figure's reason for each way one can be missing, and view_trace's
header check shown to fail on a wrong figure. tests/test_view_trace.py runs
that check on all 100 companies."""

from __future__ import annotations

import pytest
from dash import html

from equity_desk import headline as hd
from equity_desk import queries
from equity_desk import valuation as val
from equity_desk import view_trace as vt
from equity_desk.app import create_app
from equity_desk.views import headline as view

from test_app import _find


def by_key(h: hd.Headline) -> dict[str, hd.Figure]:
    return {f.key: f for f in h.figures}


def test_coca_cola_worked_by_hand(wh):
    h = hd.headline(wh, "KO")
    assert (h.name, h.sic, h.sic_description) == ("COCA COLA CO", "2080", "Beverages")
    # The last two rows of data/extract/prices/KO.csv: 93.38 on Friday the
    # 18th, 92.78 on Monday the 21st: 92.78 / 93.38 - 1 = -0.64%.
    assert (round(h.close, 2), h.close_date) == (92.78, "2026-12-21")
    assert (round(h.previous_close, 2), h.previous_date) == (93.38, "2026-12-18")
    assert h.change == pytest.approx(92.78 / 93.38 - 1, abs=1e-6)
    f = by_key(h)
    assert list(f) == ["market_cap", "revenue_growth", "operating_margin", "roic", "pe", "dcf"]
    # 10-K lines in $m: revenue 47,941 (47,061 the year before), operating
    # income 13,762; diluted EPS $3.04.
    assert f["revenue_growth"].value == pytest.approx(47_941 / 47_061 - 1, abs=1e-9)
    assert f["operating_margin"].value == pytest.approx(13_762 / 47_941, abs=1e-9)
    assert f["pe"].value == pytest.approx(92.78 / 3.04, abs=1e-4)
    assert [x.text for x in h.figures] == ["$399,130m", "1.9%", "28.7%", "16.8%", "30.52x", "$58.35"]
    assert [x.period for x in h.figures] == ["at the 2026-12-21 close", "FY2025 on FY2024", "FY2025",
                                             "FY2025", "FY2025 EPS", "default assumptions"]
    # The DCF value against the close: 58.35 / 92.78 - 1 = -37.1%.
    assert f["dcf"].gap == pytest.approx(58.35 / 92.78 - 1, abs=1e-4)
    assert view.period_text(f["dcf"]) == "37.1% below the close, default assumptions"
    # Each hover holds the formula and the 10-K behind it.
    for key in ("revenue_growth", "operating_margin", "roic", "pe"):
        assert "10-K 0001628280-26-010047" in view.hover(f[key]), key
    assert "OperatingIncomeLoss / Revenue" in view.hover(f["operating_margin"])


def test_the_figures_are_the_ones_the_cards_show(wh):
    for t in ("AAPL", "NVDA", "JPM"):
        f = by_key(hd.headline(wh, t))
        snap = queries.valuation_snapshot(wh, t)
        assert f["market_cap"].value == snap["market_cap"] and f["pe"].value == snap["pe"]
        year = queries.fiscal_years(wh, t, 1)[-1]
        marts = dict(wh.execute("SELECT ratio, value FROM mart.ratios WHERE ticker = ? AND "
                                "fiscal_year = ?", [t, year]).fetchall())
        for key in ("revenue_growth", "operating_margin", "roic"):
            assert f[key].value == marts[key], (t, key)


def test_a_bank_gets_its_residual_income_value_under_that_name(wh):
    h = hd.headline(wh, "JPM")
    last = h.figures[-1]
    # $179.34 by hand in tests/test_residual_income.py.
    assert (last.key, last.label, last.text) == ("ri", "Residual income value", "$179.34")
    f = by_key(h)
    assert f["operating_margin"].reason == "the FY2025 10-K does not tag operating income"
    assert f["roic"].reason == "the FY2025 10-K does not tag operating income and long-term debt"


def test_every_figure_has_a_value_or_a_reason_for_every_company(wh):
    missing = 0
    for (t,) in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall():
        h = hd.headline(wh, t)
        assert len(h.figures) == 6 and h.close is not None
        for f in h.figures:
            assert (f.value is None) == bool(f.reason), (t, f)
            assert f.value is None or f.source, (t, f)
            missing += f.value is None
    assert missing > 0


def test_reasons_when_a_company_has_no_price_or_one_year(wh):
    con = wh.cursor()
    con.execute("CREATE OR REPLACE TEMP TABLE one AS SELECT 1")
    # No row in the snapshot: the two figures on the close say why.
    assert hd._market_cap(None).reason == hd._pe(con, "KO", None, 2025).reason == \
        "no price is stored for this company"
    snap = dict(queries.valuation_snapshot(wh, "KO"))
    assert hd._market_cap({**snap, "market_cap": None}).reason == \
        "the filings tag no cover-page share count"
    assert hd._pe(con, "KO", {**snap, "pe": None, "eps_diluted": None}, 2025).reason == \
        "the FY2025 10-K does not tag diluted earnings per share"
    # Coca-Cola's first stored year has no year before it.
    first = queries.fiscal_years(wh, "KO", 50)[0]
    f = hd._ratio(con, "KO", first, "revenue_growth", "Revenue growth", ("revenue",),
                  {"revenue": 1.0}, {})
    assert f.value is None and f.reason == f"no FY{first - 1} revenue to compare with"


def test_the_band_without_a_price_or_a_figure():
    gone = hd.Figure("roic", "ROIC", None, "pct", "FY2025", "", "the FY2025 10-K does not tag cash")
    h = hd.Headline("XYZ", "Xyz Inc", None, None, None, None, None, None, None, (gone,))
    top, tiles = view.band(h)
    text = vt.text_of(html.Div([top, tiles]))
    assert "SIC code not available" in text and "No price is stored for this company" in text
    tile = tiles.children[0]
    assert vt.text_of(tile.children[1]) == "not available" and "na-value" in tile.children[1].className
    assert vt.text_of(tile.children[2]) == "The FY2025 10-K does not tag cash"
    assert tile.title == "ROIC: not available, the FY2025 10-K does not tag cash."


def test_the_band_opens_the_company_view(wh):
    layout = create_app(wh, llm=None).layout
    children = _find(layout, "company-view").children
    # First the band, then the company dropdown, then the section menu.
    order = [next((i for i, c in enumerate(children) if _find(c, x) is not None), None)
             for x in (view.BAND_ID, "ticker", "company-sections", "statement")]
    assert order == sorted(order) and order[0] == 0


# ---------------------------------------------------------------- the trace

@pytest.fixture(scope="module")
def ctx(wh):
    return vt.context(wh)


def checked(ctx, ticker, change=None) -> vt.Ledger:
    ledger = vt.Ledger()
    inputs = val.company_inputs(ctx.con, ticker)
    comp = html.Div(view.band(hd.headline(ctx.con, ticker, inputs)))
    if change:
        change(comp)
    vt.check_header(vt.Card(ledger, ticker, "header"), ctx.sources(ticker), inputs, comp)
    return ledger


def tile_of(comp, key):
    return next(c for c in vt.walk(comp) if getattr(c, "className", None) == "ed-kpi"
                and c.to_plotly_json()["props"]["data-figure"] == key)


def test_the_header_check_passes_and_catches_a_wrong_figure(ctx):
    for t in ("KO", "JPM", "BRK-B"):
        assert checked(ctx, t).failures == [], t

    def value(key, text):
        return lambda comp: setattr(tile_of(comp, key).children[1], "children", text)

    def failures(ticker, change):
        return [(f["where"], f["printed"]) for f in checked(ctx, ticker, change).failures]

    assert failures("KO", value("roic", "16.9%")) == [("header roic", "16.9%")]
    assert failures("KO", value("dcf", "$58.36")) == [("header dcf", "$58.36")]
    # 'Not available' where the mart has a value, and a value where it has none.
    assert failures("KO", value("pe", "not available")) == [("header pe", "not available")]
    assert failures("JPM", value("operating_margin", "28.7%")) == [("header operating_margin", "28.7%")]

    def wrong_reason(comp):
        tile_of(comp, "roic").children[2].children = "The FY2025 10-K does not tag operating income"

    # JPMorgan's 10-K lacks long-term debt as well, and the reason must say so.
    assert [w for w, _ in failures("JPM", wrong_reason)] == ["header roic reason"]

    def wrong_close(comp):
        next(c for c in vt.walk(comp) if getattr(c, "className", None) == "ed-band-close").children = "$92.79"

    assert failures("KO", wrong_close) == [("header close", "$92.79")]
