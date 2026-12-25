"""What is stored for how many companies, and what the app shows for a
company that has fundamentals but no prices.

Counts for the committed extract, checked by listing the files:
data/extract/prices/ holds ten years of daily prices for all 100 companies of
data/universe.csv, QQQ and SPY (ETFs) and BTCUSDT, ETHUSDT (crypto), 104
symbols; data/extract/filings/ holds a 10-K and a 10-Q for each of the five
fixture companies (10 filings), whose passage counts in library_summary.json
add up to 3,708. A company without a price is tested on the warehouse of
conftest.wh_unpriced, where GOOGL's and NVDA's price files are removed."""

import json

from equity_desk import config, queries
from equity_desk.library import passage_files, read_passage_file
from equity_desk.app import create_app
from equity_desk.views.company import company_data_line, no_price_figure, snapshot_card
from equity_desk.views.dcf import dcf_panel
from equity_desk import valuation as val

PRICED = tuple(sorted(config.COMPANIES))


def test_coverage_of_the_committed_extract(wh):
    cov = queries.coverage(wh)
    assert cov.companies == 100
    assert cov.priced == PRICED and cov.unpriced == ()
    assert cov.other_symbols == (("QQQ", "etf"), ("SPY", "etf"),
                                 ("BTCUSDT", "crypto"), ("ETHUSDT", "crypto"))
    assert cov.symbols == 104
    assert (cov.with_text, cov.text_filings, cov.passages) == (5, 10, 3708)
    assert cov.price_sentence() == (
        "Daily prices are stored for all 100 companies and for "
        "QQQ (etf), SPY (etf), BTCUSDT (crypto), ETHUSDT (crypto).")


def test_coverage_matches_the_files():
    prices = sorted(p.stem for p in (config.EXTRACT_DIR / "prices").glob("*.csv"))
    assert prices == sorted(PRICED + ("QQQ", "SPY", "BTCUSDT", "ETHUSDT"))
    # The committed library of all 100 companies: two filings each, and the
    # Exhibit 13 of four of the 10-Ks (Wells Fargo, BNY, Progressive, IBM).
    lib = sorted(config.LIBRARY_DIR.glob("*.jsonl.gz"))
    assert len(lib) == 204 and len({p.name.split("_")[0] for p in lib}) == 100
    assert sorted(p.name.split("_")[0] for p in lib if p.name.endswith("_EX-13.jsonl.gz")) == [
        "BNY", "IBM", "PGR", "WFC"]


def test_company_data_line_says_what_is_missing(wh, wh_unpriced):
    cov = queries.coverage(wh_unpriced)
    assert cov.unpriced == ("GOOGL", "NVDA") and len(cov.priced) == 98
    assert queries.has_filing_text(wh, "AAPL") == 2
    assert queries.has_filing_text(wh, "NVDA") == 0      # not in the fast extract
    aapl = company_data_line("AAPL", cov, 2)
    assert aapl == ("Stored for AAPL: XBRL fundamentals; daily prices stored; "
                    "filing text of 2 filings in the Library.")
    nvda = company_data_line("NVDA", cov, 0)
    assert "no stored prices (98 of the 100 companies have them)" in nvda
    assert "chart, valuation snapshot and price in the DCF are not available" in nvda
    assert "no filing text loaded" in nvda


def test_snapshot_and_chart_without_price(wh_unpriced):
    cov = queries.coverage(wh_unpriced)
    assert queries.valuation_snapshot(wh_unpriced, "NVDA") is None
    text = str(snapshot_card(None, cov).children)
    assert "market cap, P/E, EV/EBIT and free cash flow yield are not available" in text
    assert "98 of the 100 companies (all but GOOGL, NVDA)" in text
    fig = no_price_figure("NVDA", cov)
    assert len(fig.data) == 0                            # no other symbol's candles
    assert fig.layout.annotations[0].text.startswith("No stored price for NVDA.")


def test_dcf_without_price_says_close_not_available(wh, wh_unpriced):
    inputs = val.company_inputs(wh_unpriced, "NVDA")
    assert inputs.price is None and inputs.base is not None
    html_text = str(dcf_panel(inputs, {}))
    assert "no stored price for this company, so the DCF value is not compared with a price" in html_text
    priced = str(dcf_panel(val.company_inputs(wh, "AAPL"), {}))
    assert "Close on 2026-12-21" in priced and "no stored price" not in priced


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


def test_unpriced_company_clears_the_chart_instead_of_keeping_another_symbol(wh_unpriced):
    app = create_app(wh_unpriced, llm=None)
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
    filings = len({p.name.split("_")[2].removesuffix(".jsonl.gz") for p in lib})
    exhibits = sum(p.name.endswith("_EX-13.jsonl.gz") for p in lib)
    fund = next(v for k, v in rows.items() if k.startswith("XBRL fundamentals"))
    assert fund == f"{cov.companies} of {cov.companies} companies"
    text = next(v for k, v in rows.items() if k.startswith("Filing text"))
    assert (f"100 of 100 companies in `data/library` ({filings} filings, {passages:,} passages; "
            f"for {exhibits} of the 10-Ks also the Exhibit 13 annual report)") in text
    assert f"5 hand-checked ones ({cov.text_filings} filings, {cov.passages:,} passages)" in text
    prices = rows["Daily prices"]
    assert prices.startswith(f"{cov.symbols} symbols: all {len(cov.priced)} companies")
    priced_views = next(v for k, v in rows.items() if k.startswith("Price chart"))
    assert priced_views == f"{len(cov.priced)} of {cov.companies} companies"
    snapshots = wh.execute("SELECT count(*) FROM mart.valuation_snapshot").fetchone()[0]
    assert snapshots == len(cov.priced)
    dcf = bench["dcf"]
    assert next(v for k, v in rows.items() if k.startswith("DCF value")).startswith(
        f"{dcf['complete_defaults']} of {dcf['companies']} companies")
    bt = bench["valuation_backtest"]
    assert rows["Valuation backtest"].startswith(
        f"{len(bt['companies'])} companies, {bt['cases']} cases")
    assert not [k for k in rows if "past cases" in k.lower() or "memory" in k.lower()]
