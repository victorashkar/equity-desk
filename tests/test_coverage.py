"""What is stored for how many companies, and what the app shows for a
company that has fundamentals but no prices.

Counts for the committed extract, checked by listing the files:
data/extract/prices/ holds AAPL, JNJ, KO, MSFT, WMT (companies), QQQ, SPY
(ETFs) and BTCUSDT, ETHUSDT (crypto), 9 symbols; data/universe.csv has 100
companies; data/extract/filings/ holds a 10-K and a 10-Q for each of the five
companies (10 filings), whose passage counts in library_summary.json add up
to 3,708."""

import json

from equity_desk import config, queries
from equity_desk.library import passage_files, read_passage_file
from equity_desk.app import (company_data_line, create_app, dcf_panel, memory_coverage,
                             no_price_figure, snapshot_card)
from equity_desk import cases as cs
from equity_desk import valuation as val

PRICED = ("AAPL", "JNJ", "KO", "MSFT", "WMT")


def test_coverage_of_the_committed_extract(wh):
    cov = queries.coverage(wh)
    assert cov.companies == 100
    assert cov.priced == PRICED
    assert cov.other_symbols == (("QQQ", "etf"), ("SPY", "etf"),
                                 ("BTCUSDT", "crypto"), ("ETHUSDT", "crypto"))
    assert cov.symbols == 9
    assert (cov.with_text, cov.text_filings, cov.passages) == (5, 10, 3708)
    assert cov.price_sentence() == (
        "Daily prices are stored for 5 of the 100 companies (AAPL, JNJ, KO, MSFT, WMT) and for "
        "QQQ (etf), SPY (etf), BTCUSDT (crypto), ETHUSDT (crypto).")


def test_coverage_matches_the_files():
    prices = sorted(p.stem for p in (config.EXTRACT_DIR / "prices").glob("*.csv"))
    assert prices == sorted(PRICED + ("QQQ", "SPY", "BTCUSDT", "ETHUSDT"))
    # The committed library of all 100 companies: two filings each.
    lib = sorted(config.LIBRARY_DIR.glob("*.jsonl.gz"))
    assert len(lib) == 200 and len({p.name.split("_")[0] for p in lib}) == 100


def test_company_data_line_says_what_is_missing(wh):
    cov = queries.coverage(wh)
    assert queries.has_filing_text(wh, "AAPL") == 2
    assert queries.has_filing_text(wh, "NVDA") == 0      # not in the fast extract
    aapl = company_data_line("AAPL", cov, 2)
    assert aapl == ("Stored for AAPL: XBRL fundamentals; daily prices stored; "
                    "filing text of 2 filings in the Library.")
    nvda = company_data_line("NVDA", cov, 0)
    assert "no stored prices (only 5 of the 100 companies have them)" in nvda
    assert "chart, valuation snapshot, price in the DCF and similar past cases are not available" in nvda
    assert "no filing text loaded" in nvda


def test_snapshot_and_chart_without_price(wh):
    cov = queries.coverage(wh)
    assert queries.valuation_snapshot(wh, "NVDA") is None
    text = str(snapshot_card(None, cov).children)
    assert "market cap, P/E, EV/EBIT and free cash flow yield are not available" in text
    assert "5 of the 100 companies (AAPL, JNJ, KO, MSFT, WMT)" in text
    fig = no_price_figure("NVDA", cov)
    assert len(fig.data) == 0                            # no other symbol's candles
    assert fig.layout.annotations[0].text.startswith("No stored price for NVDA.")


def test_dcf_without_price_says_close_not_available(wh):
    inputs = val.company_inputs(wh, "NVDA")
    assert inputs.price is None and inputs.base is not None
    html_text = str(dcf_panel(inputs, {}, None))
    assert "no stored price for this company, so the DCF value is not compared with a price" in html_text
    priced = str(dcf_panel(val.company_inputs(wh, "AAPL"), {}, None))
    assert "Close on 2026-12-21" in priced and "no stored price" not in priced


def test_memory_coverage_names_the_symbols_with_cases(wh):
    note = memory_coverage(cs.build_indexes(wh), 100)
    assert note == (
        "Similar cases exist only where prices are stored: price setups for 9 symbols (AAPL, "
        "BTCUSDT, ETHUSDT, JNJ, KO, MSFT, QQQ, SPY, WMT) and company-year valuations for 5 of "
        "the 100 companies (AAPL, JNJ, KO, MSFT, WMT). The other 95 companies have no cases.")


def _post(client, app, prefix, inputs):
    key = next(k for k in app.callback_map if k.startswith(prefix))
    out = key.strip(".").split("...")
    outputs = [{"id": o.split(".")[0], "property": o.split(".")[1]} for o in out]
    payload = {"output": key, "outputs": outputs if len(outputs) > 1 else outputs[0],
               "inputs": inputs, "state": [], "changedPropIds": [f"{inputs[-1]['id']}.value"]}
    r = client.post("/_dash-update-component", data=json.dumps(payload),
                    content_type="application/json")
    assert r.status_code == 200, r.data
    return r.get_json()["response"]


def test_unpriced_company_clears_the_chart_instead_of_keeping_another_symbol(wh):
    app = create_app(wh, llm=None)
    client = app.server.test_client()
    t = lambda v: {"id": "ticker", "property": "value", "value": v}   # noqa: E731
    assert _post(client, app, "symbol.value", [t("NVDA")])["symbol"]["value"] is None
    assert _post(client, app, "symbol.value", [t("KO")])["symbol"]["value"] == "KO"
    chart = _post(client, app, "chart.figure", [
        {"id": "symbol", "property": "value", "value": None},
        {"id": "indicators", "property": "value", "value": ["sma"]},
        {"id": "theme-light", "property": "value", "value": False}, t("NVDA")])["chart"]["figure"]
    assert chart["data"] == []
    assert chart["layout"]["annotations"][0]["text"].startswith("No stored price for NVDA.")
    data = _post(client, app, "company-data.children", [t("NVDA")])["company-data"]["children"]
    assert data.startswith("Stored for NVDA: XBRL fundamentals; no stored prices")


def _readme_coverage_rows() -> dict[str, str]:
    text = (config.ROOT / "README.md").read_text(encoding="utf-8")
    section = text[text.index("\n## What is stored for how many companies\n"):text.index("\n## Screenshots\n")]
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 2 and not cells[0].startswith("Data or view"):
            rows[cells[0]] = cells[1]
    return rows


def test_readme_coverage_table_matches_the_data(wh):
    rows = _readme_coverage_rows()
    cov = queries.coverage(wh)
    bench = json.loads((config.ROOT / "results" / "benchmark.json").read_text())
    lib = passage_files([config.LIBRARY_DIR])
    passages = sum(len(read_passage_file(p)[1]) for p in lib)
    fund = next(v for k, v in rows.items() if k.startswith("XBRL fundamentals"))
    assert fund == f"{cov.companies} of {cov.companies} companies"
    text = next(v for k, v in rows.items() if k.startswith("Filing text"))
    assert f"100 of 100 companies in `data/library` ({len(lib)} filings, {passages:,} passages)" in text
    assert f"5 hand-checked ones ({cov.text_filings} filings, {cov.passages:,} passages)" in text
    prices = rows["Daily prices"]
    assert prices.startswith(f"{cov.symbols} symbols: {len(cov.priced)} companies ({', '.join(cov.priced)})")
    priced_views = next(v for k, v in rows.items() if k.startswith("Price chart"))
    assert priced_views == f"{len(cov.priced)} of {cov.companies} companies"
    snapshots = wh.execute("SELECT count(*) FROM mart.valuation_snapshot").fetchone()[0]
    assert snapshots == len(cov.priced)
    dcf = bench["dcf"]
    assert next(v for k, v in rows.items() if k.startswith("DCF value")).startswith(
        f"{dcf['complete_defaults']} of {dcf['companies']} companies")
    bt = bench["valuation_backtest"]
    assert rows["Valuation backtest"] == (
        f"{len(bt['companies'])} companies ({', '.join(bt['companies'])}), {bt['cases']} cases")
    sc = bench["memory"]["similar_cases"]
    assert next(v for k, v in rows.items() if k.startswith("Similar past cases")) == (
        f"price setups for the {sc['price']['symbols']} symbols; company-year valuations for "
        f"{sc['valuation']['symbols']} companies ({sc['valuation']['cases']} cases)")
