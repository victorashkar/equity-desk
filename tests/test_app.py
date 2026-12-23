import pytest

from equity_desk import indicators as ind
from equity_desk import queries
from equity_desk.app import (DEFAULT_INDICATORS, INDICATOR_OPTIONS, create_app, price_figure,
                             snapshot_card, statement_table)


def test_fmt_says_missing_instead_of_zero():
    assert queries.fmt(None, "pct") == "not available"
    assert queries.fmt(0.46206, "pct") == "46.2%"
    assert queries.fmt(391_035_000_000, "usd") == "$391,035m"
    assert queries.fmt(-1_500_000, "usd") == "-$2m"
    assert queries.fmt(31.7086, "x") == "31.71x"


def test_statement_lines_carry_tag_and_accession(wh):
    years = queries.fiscal_years(wh, "AAPL")
    assert years == [2024, 2025, 2026]
    lines = {l.concept: l for l in queries.statement(wh, "AAPL", "income", years)}
    assert lines["revenue"].values[2024] == "$391,035m"
    assert lines["revenue"].sources[2024].startswith("RevenueFromContractWithCustomerExcludingAssessedTax, 0000320193-")
    assert "earned" in lines["revenue"].explain


def test_missing_line_reads_not_available(wh):
    years = queries.fiscal_years(wh, "JNJ")
    lines = {l.concept: l for l in queries.statement(wh, "JNJ", "income", years)}
    assert set(lines["operating_income"].values.values()) == {"not available"}
    assert lines["operating_income"].sources[years[0]] == "no matching XBRL tag"


def test_ratio_rows_have_formulas(wh):
    rows = queries.ratios(wh, "MSFT", [2024])
    gm = next(r for r in rows if r["ratio"] == "gross_margin")
    assert gm["values"][2024] == "69.8%" and "Revenue" in gm["formula"]


def test_layout_and_callbacks_build(wh):
    app = create_app(wh)
    assert app.layout is not None
    years = queries.fiscal_years(wh, "KO")
    table = statement_table(queries.statement(wh, "KO", "balance", years), years)
    assert table is not None
    fig = price_figure(queries.price_history(wh, "BTCUSDT"), "BTCUSDT")
    assert fig.data[0].type == "candlestick" and len(fig.data[0].x) == 999


def test_company_without_prices_still_shows_statements(wh):
    # Alphabet is in the universe but prices are stored only for the five fixture companies.
    assert queries.valuation_snapshot(wh, "GOOGL") is None
    assert "No price" in str(snapshot_card(None).children)
    years = queries.fiscal_years(wh, "GOOGL")
    lines = {l.concept: l for l in queries.statement(wh, "GOOGL", "income", years)}
    assert lines["sga"].sources[years[-1]].startswith(
        "derived: SellingAndMarketingExpense + GeneralAndAdministrativeExpense")


def _find(component, id_):
    """Depth-first search of a Dash layout for the component with this id."""
    if getattr(component, "id", None) == id_:
        return component
    children = getattr(component, "children", None)
    for child in children if isinstance(children, list) else [children]:
        if hasattr(child, "children") or hasattr(child, "id"):
            found = _find(child, id_)
            if found is not None:
                return found
    return None


def test_indicator_toggles_in_layout(wh):
    toggles = _find(create_app(wh).layout, "indicators")
    assert [o["value"] for o in toggles.options] == ["sma", "bollinger", "rsi", "macd"]
    assert toggles.value == DEFAULT_INDICATORS == ["sma", "rsi", "macd"]
    assert [o["label"] for o in INDICATOR_OPTIONS][0] == "50-day SMA"


def test_default_figure_has_sma_overlay_rsi_and_macd_panels(wh):
    rows = queries.price_history(wh, "AAPL")
    closes = [r[4] for r in rows]
    fig = price_figure(rows, "AAPL")
    by_name = {t.name: t for t in fig.data}
    assert list(by_name) == ["AAPL", "SMA 50", "RSI 14", "Histogram", "MACD", "Signal"]
    # Overlay on the price panel, RSI on the second panel, MACD on the third.
    assert by_name["SMA 50"].yaxis == "y" and by_name["RSI 14"].yaxis == "y2"
    assert {by_name[n].yaxis for n in ("Histogram", "MACD", "Signal")} == {"y3"}
    assert fig.layout.height == 420 + 2 * 160
    # The plotted values are the module's: last SMA 50 = mean of the last 50 closes.
    assert by_name["SMA 50"].y[-1] == pytest.approx(sum(closes[-50:]) / 50)
    assert by_name["SMA 50"].y[48] is None and by_name["SMA 50"].y[49] is not None
    assert by_name["RSI 14"].y[13] is None and 0 <= by_name["RSI 14"].y[14] <= 100
    assert by_name["Signal"].y[32] is None and by_name["Signal"].y[33] is not None
    assert fig.layout.yaxis2.range == (0, 100)
    # 30 and 70 guide lines on the RSI panel.
    assert sorted(s.y0 for s in fig.layout.shapes) == [30, 70]


@pytest.mark.parametrize("symbol", ["SPY", "ETHUSDT"])
def test_toggles_switch_panels_for_etf_and_crypto(wh, symbol):
    rows = queries.price_history(wh, symbol)
    bare = price_figure(rows, symbol, show=[])
    assert [t.type for t in bare.data] == ["candlestick"] and bare.layout.height == 420
    only_bands = price_figure(rows, symbol, show=["bollinger"])
    names = [t.name for t in only_bands.data]
    assert names == [symbol, "Upper band", "Lower band", "SMA 20"]
    b = ind.bollinger([r[4] for r in rows])
    assert only_bands.data[1].y[-1] == pytest.approx(b.upper[-1])
    only_macd = price_figure(rows, symbol, show=["macd"])
    assert {t.yaxis for t in only_macd.data if t.name != symbol} == {"y2"}
    assert only_macd.layout.height == 420 + 160


def test_screener_tab_in_layout(wh):
    layout = create_app(wh).layout
    tabs = _find(layout, "main-tab")
    assert [t.tab_id for t in tabs.children] == ["screener", "company", "watchlist", "library", "ask",
                                                "memory", "graph"]
    table = _find(layout, "scr-table")
    assert table.sort_action == "custom"
    assert [c["id"] for c in table.columns][:4] == ["ticker", "name", "industry", "fiscal_year"]
    assert table.columns[0]["presentation"] == "markdown"
    assert _find(layout, "url") is not None and _find(layout, "company-view") is not None


def test_dcf_card_in_company_view(wh):
    from equity_desk import valuation as val
    layout = create_app(wh).layout
    assert _find(layout, "dcf-result") is not None
    for s in val.SPECS:
        slider = _find(layout, {"type": "dcf", "key": s.key})
        assert slider.updatemode == "drag"         # recompute while the handle moves
        assert slider.min == round(s.low * 100, 2) and slider.max == round(s.high * 100, 2)


def _text(component) -> str:
    return str(component)


def test_sliders_reset_to_company_defaults_and_recompute(wh):
    from equity_desk import valuation as val
    from equity_desk.app import dcf_panel, slider_state
    inputs = val.company_inputs(wh, "AAPL")
    values, hows = slider_state(inputs)
    # Percent on the slider: growth 7.70%, margin 32.22%, tax 16.99%, reinvestment 0, ERP 5, g 2.5.
    assert values == [7.7013, 32.2177, 16.9948, 0.0, 5.0, 2.5]
    assert hows[1].startswith("Default 32.2%: operating income $414,329m / revenue $1,286,030m")
    base = val.dcf(inputs.base, inputs.assumptions())
    panel = _find(dcf_panel(inputs, {}, wh), "dcf-summary")
    assert f"${base.per_share:,.2f}" in _text(panel)
    # The grid's centre cell shows the same value as the summary.
    grid = _find(dcf_panel(inputs, {}, wh), "dcf-grid")
    centre = grid.children[1].children[2].children[3]
    assert centre.children == f"${base.per_share:,.2f}" and "fw-bold" in centre.className
    # Moving the margin slider to 40% changes the value to the DCF at 40%.
    moved = val.dcf(inputs.base, inputs.assumptions({"operating_margin": 0.40}))
    assert moved.per_share > base.per_share
    assert f"${moved.per_share:,.2f}" in _text(dcf_panel(inputs, {"operating_margin": 0.40}, wh))


def test_dcf_panel_explains_why_it_cannot_run(wh):
    from equity_desk import valuation as val
    from equity_desk.app import dcf_panel
    jnj = _text(dcf_panel(val.company_inputs(wh, "JNJ"), {}, wh))
    assert "Set operating margin, reinvestment rate with the slider" in jnj
    googl = _text(dcf_panel(val.company_inputs(wh, "GOOGL"), {}, wh))
    assert "lacks shares outstanding" in googl
    jpm = _text(dcf_panel(val.company_inputs(wh, "JPM"), {}, wh))
    assert "does not suit it" in jpm


def test_peers_card_lists_peers_with_reasons(wh):
    from equity_desk import peers as pr
    from equity_desk.app import peers_card
    model = pr.load(wh)
    card = str(peers_card(model, "MSFT"))
    first = model.peers["MSFT"][0]
    assert first.ticker in card and "cosine similarity" in card
    # Goldman Sachs reports too few of the ratios to be compared; the card says why
    assert "No peers" in str(peers_card(model, "GS"))
