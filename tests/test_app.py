from equity_desk import queries
from equity_desk.app import create_app, price_figure, snapshot_card, statement_table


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
