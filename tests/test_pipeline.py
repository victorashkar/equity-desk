"""The pipeline steps the refresh command and the Airflow DAGs share."""

import json
import socket

import pytest

from equity_desk import config, pipeline, transform
from equity_desk.fetch import MARKET_PREFIXES, merge_manifest
from equity_desk.ingest import FetchError


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("this step must not open a socket")

    monkeypatch.setattr(socket, "create_connection", refuse)


def test_validate_passes_on_the_committed_extract():
    out = pipeline.validate()
    # 1 ticker map + 100 companies x (facts, submissions) + 13 10-Q XBRL
    # instances (the fallback for seven companies) + 5 files of 10-K extension
    # tags (Citigroup's other-assets provision, from its FY2021 to FY2025
    # 10-Ks) + 15 files of per-class cover-page counts (the companies with
    # more than one class of common stock) + 10 Treasury years (2017-2026) +
    # 104 price files (100 companies, SPY, QQQ, two crypto pairs) + 25 split
    # files (one per stock with a split event in its ten years) + 85 dividend
    # files (one per stock or ETF with a cash dividend in its ten years) + 100
    # files of revenue by segment (one per company) + 1 file of Treasury
    # exchange rates + 1 file of CFTC positions in currency futures = 560.
    assert out["manifest_files"] == 1 + 200 + 13 + 5 + 15 + 10 + 104 + 25 + 85 + 100 + 1 + 1
    assert out["companies"] == 100
    assert out["treasury_files"] == 10
    assert out["exchange_rates_to"] == "2026-09-30"
    assert out["positions_to"] == "2026-12-28"
    assert out["price_symbols"] == 104
    # 102 Yahoo series of ten years (2,510 rows each for the seven that end on
    # 2026-12-21, 248,999 in all) + 999 closed daily candles per crypto pair.
    assert out["price_rows"] == 248_999 + 2 * 999
    # 41 split events (the stored closes already reflect every one) and seven
    # one-day moves above 40% that no split explains (AppLovin once, Carvana
    # once in 2020 and five times in 2022-2023); no gap is flagged.
    assert out["price_warnings"] == {"split": 41, "jump": 7}
    assert out["latest_close"]["AAPL"] == "2026-12-21"


def _rewrite_prices(extract, symbol, edit):
    path = extract / "prices" / f"{symbol}.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(edit(lines)) + "\n")


def test_validate_stops_on_a_missing_file(extract_copy):
    (extract_copy / "sec" / "companyfacts_KO.json").unlink()
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert "sec/companyfacts_KO.json is in the manifest but missing" in e.value.errors


def test_validate_stops_on_bad_price_rows(extract_copy):
    # Row 1 is the header. Repeat AAPL's first day, set its second close to 0
    # and give MSFT a high below its low.
    _rewrite_prices(extract_copy, "AAPL",
                    lambda ls: ls[:2] + [ls[1]] + [ls[2].rsplit(",", 3)[0] + ",0,0,1"] + ls[3:])
    def invert(ls):
        d, o, h, low, rest = ls[5].split(",", 4)
        return ls[:5] + [",".join([d, o, low, h, rest])] + ls[6:]
    _rewrite_prices(extract_copy, "MSFT", invert)
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert e.value.errors == [
        "prices/AAPL.csv has 1 duplicate dates",
        "prices/AAPL.csv has 1 rows with a close that is not positive",
        "prices/MSFT.csv has 1 rows with high below low",
    ]


def test_validate_lists_unreadable_price_files_instead_of_crashing(extract_copy):
    """An empty download, a cell that is not a number and an infinite close
    must each stop the run with a ValidationError naming the file, like any
    other bad row, and not with a raw pandas error that hides the rest."""
    (extract_copy / "prices" / "KO.csv").write_text("")
    # AAPL: second row's close becomes text; MSFT: third row's high becomes text;
    # SPY: fourth row's close becomes inf (inf > 0, so the positivity check missed it).
    def set_field(row, col, value):
        def edit(ls):
            f = ls[row].split(",")
            f[col] = value
            return ls[:row] + [",".join(f)] + ls[row + 1:]
        return edit
    _rewrite_prices(extract_copy, "AAPL", set_field(2, 4, "175.6x"))
    _rewrite_prices(extract_copy, "MSFT", set_field(3, 2, "x"))
    _rewrite_prices(extract_copy, "SPY", set_field(4, 4, "inf"))
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert e.value.errors == [
        "prices/AAPL.csv has 1 rows with a close that is not a number",
        "prices/MSFT.csv has 1 rows with a high that is not a number",
        "prices/KO.csv cannot be read: No columns to parse from file",
        "prices/SPY.csv has 1 rows with a close that is not positive",
    ]


def test_validate_lists_a_missing_treasury_file_instead_of_crashing(extract_copy):
    (extract_copy / "treasury" / "yield_curve_2026.csv").unlink()
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert e.value.errors == ["treasury/yield_curve_2026.csv is in the manifest but missing"]


def test_validate_stops_on_facts_without_us_gaap(extract_copy):
    path = extract_copy / "sec" / "companyfacts_JNJ.json"
    doc = json.loads(path.read_text())
    doc["facts"].pop("us-gaap")
    path.write_text(json.dumps(doc))
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert e.value.errors == ["sec/companyfacts_JNJ.json has no us-gaap facts"]


def test_validate_stops_on_an_unreadable_manifest(extract_copy):
    (extract_copy / "manifest.json").write_text("{not json")
    with pytest.raises(pipeline.ValidationError, match="manifest.json cannot be read"):
        pipeline.validate(extract_copy)


def test_merge_manifest_replaces_only_its_own_part(extract_copy):
    """A market run must keep the 334 SEC entries (201, the 13 10-Q XBRL
    instance files, Citigroup's five 10-K extension files, the 15 per-class
    cover-page files and the 100 segment files) and drop the old price,
    Treasury and exchange rate entries it replaces. The CFTC positions belong
    to the weekly run, so they stay as well."""
    new = [{"file": "prices/SPY.csv", "url": "u", "retrieved_at": "2026-12-23T23:00:00Z", "licence": "l"}]
    m = merge_manifest(extract_copy, MARKET_PREFIXES, new)
    names = [f["file"] for f in m["files"]]
    assert sum(n.startswith("sec/") for n in names) == 334
    assert [n for n in names if not n.startswith("sec/")] == ["cftc/tff_currency_futures.csv",
                                                              "prices/SPY.csv"]
    assert json.loads((extract_copy / "manifest.json").read_text())["files"] == m["files"]


def test_offline_fetch_is_skipped_without_network(no_network):
    out = pipeline.fetch("market", offline=True)
    assert out["skipped"].startswith("offline")
    with pytest.raises(ValueError):
        pipeline.fetch("everything", offline=True)


class _Refused:
    """A source that answers every request with HTTP 403."""

    def get(self, url, headers, timeout):
        class R:
            status_code, content = 403, b""
        return R()


def test_a_refused_fetch_fails_and_says_how_many_requests_it_made(tmp_path, monkeypatch, capsys):
    import requests
    monkeypatch.setattr(requests, "Session", _Refused)
    with pytest.raises(FetchError, match="company_tickers.json failed: HTTP 403"):
        pipeline.fetch("fundamentals", extract_dir=tmp_path / "extract", raw_dir=tmp_path / "raw",
                       library_dir=tmp_path / "library")
    printed = capsys.readouterr().out
    assert "requests: 1 sent (1 failed), 0 documents from the cache" in printed
    assert config.SEC_USER_AGENT not in printed


def test_steps_in_order_on_the_extract(tmp_path, no_network):
    """The DAG's task order, run as plain functions on a fresh warehouse file
    without the full library, on the five fixture companies."""
    db = tmp_path / "wh.duckdb"
    pipeline.validate()
    loaded = pipeline.load(db, use_library=False)
    assert loaded["tables"]["raw.companies"] == 100
    assert loaded["tables"]["raw.prices"] == 250_997
    assert loaded["tables"]["raw.filing_passages"] == 3_708   # the five committed companies
    computed = pipeline.compute(db, "2026-12-22")
    assert computed["as_of"] == "2026-12-22" and computed["ratio_rows"] > 0
    ix = pipeline.index(db)
    assert ix["passages"] == 3_708 and ix["companies"] == 5
    # The same 19 of 22 labelled queries as the benchmark on the committed passages.
    assert ix["retrieval"] == {"queries": 22, "hit_at_5": round(19 / 22, 4),
                               "hit_at_5_company_filter": round(21 / 22, 4)}
    report = pipeline.freshness_report(db, tmp_path / "freshness.json")
    assert report["stale"] == []
    assert {t["table"]: t["age_days"] for t in report["tables"]} == {
        "raw.companies": 0, "raw.filing_passages": 0, "raw.prices": 0,
        "raw.treasury_yields": 0, "raw.xbrl_facts": 0}
    assert json.loads((tmp_path / "freshness.json").read_text())["tables"] == report["tables"]


def test_freshness_limits(tmp_path):
    """Every source table was retrieved on 2026-12-22. Measured on 2026-12-26 the
    prices are 4 days old, at the limit and still fresh; on 2026-12-27 they
    are 5 days old and stale, while the weekly tables (limit 8) are not."""
    db = tmp_path / "wh.duckdb"
    pipeline.load(db, use_library=False)
    pipeline.compute(db, "2026-12-26")
    assert pipeline.freshness_report(db)["stale"] == []
    pipeline.compute(db, "2026-12-27")
    report = pipeline.freshness_report(db)
    assert report["stale"] == ["raw.prices", "raw.treasury_yields"]
    ages = {t["table"]: (t["age_days"], t["max_age_days"]) for t in report["tables"]}
    assert ages["raw.xbrl_facts"] == (5, 8)
    assert ages["raw.prices"] == (5, 4)
    assert "STALE" in pipeline.format_report(report)


def test_index_refuses_an_empty_library(tmp_path, extract_copy):
    for p in (extract_copy / "filings").glob("*.jsonl.gz"):
        p.unlink()
    db = tmp_path / "wh.duckdb"
    pipeline.load(db, extract_copy, use_library=False)
    pipeline.compute(db, "2026-12-22")
    with pytest.raises(RuntimeError, match="no filing passages"):
        pipeline.index(db)


def test_lock_files_stay_out_of_the_extract(tmp_path):
    db = tmp_path / "wh.duckdb"
    pipeline.load(db, use_library=False)
    assert (tmp_path / "wh.duckdb.lock").exists()
    assert not list(config.EXTRACT_DIR.glob("*.lock"))


def test_a_step_waits_for_another_process_reading_the_warehouse(tmp_path):
    """DuckDB refuses to open a file for writing while another process has it
    open, even read-only. An Airflow scheduler run hit exactly that: the daily
    run's freshness report was reading while the weekly run's compute started.
    Here a second process holds the pipeline lock and a read-only connection
    for 1.5 s; compute must wait for it and then succeed."""
    import subprocess
    import sys
    import time

    db = tmp_path / "wh.duckdb"
    pipeline.load(db, use_library=False)
    ready = tmp_path / "ready"
    holder = subprocess.Popen([sys.executable, "-c", f"""
import time, duckdb
from pathlib import Path
from equity_desk import pipeline
with pipeline._locked(pipeline._db_lock({str(db)!r})), duckdb.connect({str(db)!r}, read_only=True):
    Path({str(ready)!r}).touch()
    time.sleep(1.5)
"""])
    try:
        deadline = time.monotonic() + 60
        while not ready.exists():
            assert holder.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        started = time.perf_counter()
        out = pipeline.compute(db, "2026-12-22")
        waited = time.perf_counter() - started
    finally:
        holder.wait(timeout=60)
    assert holder.returncode == 0
    assert out["ratio_rows"] > 0
    assert waited > 0.5   # it queued behind the reader instead of failing


# --- schema_tests: dbt's schema tests as a pipeline step ---------------------

needs_dbt = pytest.mark.skipif(transform.dbt_executable() is None,
                               reason="dbt-duckdb not installed")


def _computed_warehouse(tmp_path):
    db = tmp_path / "wh.duckdb"
    pipeline.load(db, use_library=False)
    pipeline.compute(db, "2026-12-22")
    return db


@needs_dbt
def test_schema_tests_pass_on_the_extract(tmp_path):
    """The 125 tests in models/sources.yml, models/staging/staging.yml and
    models/marts/marts.yml run on the tables load and compute wrote. 124 pass
    (55 of them on the quarterly calendar, the quarterly facts and the TTM
    and TTM growth marts, 14 on growth alone: contiguity of the eight
    quarters and the growth formula); the warn-only review list holds the
    one net margin above 1 (CME 2017, a tax benefit). Interactive Brokers'
    2021-2025 margins left the list when its revenue moved from the
    customer-contract tag (fees only) to RevenuesNetOfInterestExpense.
    Eleven tests on the valuation snapshot's bridge columns (issue #91) make
    138: the enterprise value and EV/EBITDA formulas, the lease rule, and the
    ranges of the new lines. Twenty-one on mart.ratio_percentiles (issue #92)
    make 159: keys, the 0 to 1 range, percentile = (rank - 1) / (ranked - 1),
    and each ranked count against the rows it counts. Eight for the average
    interest-earning assets read from the banks' tables (issue #93) make 167:
    seven on stg_average_balances (one row per company and year, the ticker
    known, the figure present and positive, the passage and line kept) and
    the 0% to 15% range of net interest margin. Six on stg_printed_loans,
    the loans read from an Exhibit 13 balance sheet (issue #102), make 173:
    one row per company and year, the ticker known, the figure present and
    positive, the passage kept. One more (issue #103) makes 174: stock-based
    compensation in fundamentals_wide is never negative. One more (issue
    #104) makes 175: net PP&E in fundamentals_wide is never negative. 31
    for the month-end multiples (issue #116) make 206: 22 on
    multiples_history (the key, the last close of each month, nothing filed
    after the month end used and nothing filed by then skipped, the three
    formulas, a reason for every missing multiple, column checks), 6 on
    stg_figure_vintages and 3 on stg_cover_shares. Four more on
    stg_cover_shares (issue #126) make 210: one count per filing and date,
    each multi-class count the sum of its classes x factor in
    raw.cover_shares, and the number of classes present and from 0 to 6.
    28 for the calendar years (issue #129) make 238: 16 on
    fundamentals_calendar (the key, the 46-day rule, contiguity, the window's
    length and start, flows NULL on a refused year, the quarters used named,
    the flows equal to mart.ttm's at the closing quarter, free cash flow, the
    refusal reasons and column checks), 11 on ratios_calendar (the key, its
    rows are calendar years, growth only when the two years join, the growth
    formula, column checks and margin ranges), and 1 on fundamentals_quarterly:
    every quarter ending within 46 days of a 31 December has a calendar year
    closing on it or on a nearer quarter. 18 on ratios_dupont (issue #137)
    make 256: one row per company and period, one TTM and one calendar year
    per company, a row for every fiscal year, the three parts multiplying to
    mart.ratios' ROE and to net income over average equity, the five parts to
    the three and the burdens to the net margin, a part NULL exactly when it
    has a reason, the negative-equity flag and column checks. 22 on
    quality_scores (issue #138) make 278: one row per company and fiscal
    year, the F-score the sum of its signals and its count the signals
    present, each signal by its rule and NULL exactly when it has a reason,
    gross margin equal to mart.ratios', the Z variant by SIC code (none for
    finance filers), Z the weighted sum of its terms, the zone at Altman's
    cut-offs, the market value point in time, the accrual ratios and column
    checks. Four on stg_average_balances (issue #149) make 282: each year
    is one its 10-K prints (its own or the two before), from 2019, and the
    accession and report date are kept; the net interest margin's range
    narrows from 0%-15% to 0%-10% (same count). 14 on working_capital
    (issue #151) make 296: one row per company and fiscal year, each value
    NULL exactly when it has a reason, DSO, DIO and DPO by their formulas,
    the cycle DSO + DIO - DPO, the opening balance last year's closing one,
    none for finance filers, days from 0 to 1,000 and the cycle from -365 to
    1,000. 17 on capital_allocation (issue #152) make 313: one row per
    company and fiscal year, the bars summing to operating cash flow within
    $1, each bar the tagged line, the untagged lines named, none for banks,
    brokers and exchanges, shareholder yield its three parts on the nearest
    month-end market value, and a warn-only list of negative buybacks (GE
    2016 as filed). 18 on credit_metrics and the rating table it reads
    (issue #153) make 331: one row per company and fiscal year, each measure
    NULL exactly when it has a reason, a rating exactly when there is a
    coverage, the coverage inside its band, the three measures by their
    formulas, no lower coverage with a narrower spread, none for finance
    filers, debt / capital from 0 to 1, spreads from 0 to 20%, and the
    table's positions and ratings unique. 17 on economic_profit (issue #154)
    make 348: one row per company and fiscal year and every fiscal year, no
    WACC input dated after the year end, the beta a 60-month regression or
    1, each figure NULL exactly when it has a reason, ROIC, cost of equity,
    WACC and economic profit by their formulas, invested capital the base
    of mart.ratios' ROIC, none for finance filers, and the debt weight, cost
    of debt, tax rate and WACC within their ranges. 9 on stg_dividends and
    12 on total_return_index (issue #161) make 369: one dividend per symbol
    and ex-date, every ex-date a stored trading day and a row of the index,
    every amount positive, one index row per stored close, the total return
    equal to the price return plus dividend / previous close and to the
    price return on a day without one, and the index never below the price
    index. 28 on raw.segment_facts, stg_segment_revenue and segment_revenue
    (issue #165) make 397: the axis and kind vocabularies, a fact counted
    exactly when it has no note and only over a full year, one 10-K per
    company, axis and year and the latest that gives it, growth = value /
    prior value - 1, one mart row per company, axis and year with its parts,
    the reason vocabulary, the segments within 0.5% of revenue or a named
    reason (and a reason only then), a reconciling reason closing the gap,
    the parts summing to segments + eliminations + corporate and the gap to
    revenue less the parts. 5 on the Beneish M-score in quality_scores
    (issue #166) make 402: each index NULL exactly when it has a reason, the
    score equal to the coefficients times the indices plus the constant
    within 1e-9, the flag at -1.78, no index for a finance filer, and DSRI,
    SGI and TATA against their definitions. 24 on the warranted multiples
    (issue #174) make 426: the keys of warranted_sample, warranted_fits and
    warranted_multiples, four rows a company, a company left out exactly when
    it has a reason from the vocabulary, the included multiples positive and
    inside the eight-IQR fences, the numpy coefficients equal to DuckDB's
    normal equations within 1e-9, a second figure never lowering R-squared,
    residual = actual - fitted within 1e-9 and averaging zero in each fit,
    and the value per share equal to the bridge at the fitted multiple, which
    at the actual multiple gives back the close. 19 on segment profit (issue
    #175) make 445: the measure of raw.segment_facts and profit only on the
    segment axis, one line per company, year and member of segment_profit
    from one 10-K and one tag, the lines within 0.5% of the consolidated
    figure or a named reason (and a reason only then, an 'untagged' one only
    with a gap of its sign), the sums those of the lines, margin = profit /
    revenue, margins and shares for segments only and the shares adding up
    to one. 25 on the exchange rates (issue #186) make 470, and 30 on the screen test
    (issue #199) make 500, and 24 on the currency risk ahead (issue #200)
    make 524 (one row per currency and week, net positions within the open
    interest, a known date after the report date, a z-score on public reports
    only, lines adding up to revenue). Of the 25 on the exchange rates: the key of
    fiscal_year_rates and of currency_effects, positive rates in force on
    their date, weights adding up to one, the reason vocabulary, an effect
    exactly where there is no reason, and the two effects summing to the
    reported change within $1."""
    db = _computed_warehouse(tmp_path)
    out = pipeline.schema_tests(db, "2026-12-22", tmp_path / "dbt")
    assert out["ran"] is True
    assert (out["tests"], out["pass"], out["warn"], out["fail"], out["error"]) == (524, 522, 2, 0, 0)
    assert out["failed"] == []
    assert out["warned"] == ["buybacks_negative_for_review (1 rows)",
                            "net_margin_above_1_for_review (1 rows)"]
    assert pipeline.format_schema_tests(out).startswith(
        "dbt schema tests: 524 run, 522 pass, 2 warn, 0 fail, 0 error")


@needs_dbt
def test_schema_tests_stop_the_run_on_a_unit_error(tmp_path):
    """Apple's FY2024 gross profit (180,683 $m) stored a thousand times too big
    gives a gross margin of 180.683e12 / 391.035e9 = 462, above the bound of 1.
    compute builds the marts from it without complaint; the schema step fails."""
    import duckdb

    db = tmp_path / "wh.duckdb"
    pipeline.load(db, use_library=False)
    with duckdb.connect(str(db)) as con:
        con.execute("UPDATE staging.fundamentals SET value = value * 1000 WHERE ticker='AAPL' "
                    "AND fiscal_year=2024 AND concept='gross_profit'")
    pipeline.compute(db, "2026-12-22")
    with duckdb.connect(str(db), read_only=True) as con:
        gm = con.execute("SELECT value FROM mart.ratios WHERE ticker='AAPL' "
                         "AND fiscal_year=2024 AND ratio='gross_margin'").fetchone()[0]
    assert round(gm) == 462
    with pytest.raises(pipeline.SchemaTestError) as err:
        pipeline.schema_tests(db, "2026-12-22", tmp_path / "dbt")
    assert err.value.summary["fail"] == 1
    assert err.value.summary["failed"] == ["gross_margin_between_minus_1_and_1"]


def test_schema_tests_skip_without_dbt(tmp_path, monkeypatch):
    monkeypatch.setattr(transform, "dbt_executable", lambda: None)
    out = pipeline.schema_tests(tmp_path / "wh.duckdb")
    assert out == {"ran": False,
                   "reason": 'dbt-duckdb is not installed (pip install -e ".[dbt]")'}
    assert pipeline.format_schema_tests(out).startswith("dbt schema tests: skipped")


def test_summarise_run_results_counts_only_tests(tmp_path):
    """A hand-made run_results.json: two models (not counted) and four tests."""
    def node(uid, status, failures=None):
        return {"unique_id": uid, "status": status, "failures": failures}

    path = tmp_path / "run_results.json"
    path.write_text(json.dumps({"results": [
        node("model.equity_desk.ratios", "success"),
        node("model.equity_desk.freshness", "success"),
        node("test.equity_desk.not_null_ratios_ticker.abc123", "pass", 0),
        node("test.equity_desk.net_margin_above_1_for_review.def456", "warn", 6),
        node("test.equity_desk.gross_margin_between_minus_1_and_1.0a1b2c", "fail", 1),
        node("test.equity_desk.unique_combination_ratios.9f8e7d", "error"),
    ]}))
    out = transform.summarise_run_results(path)
    assert out == {"tests": 4, "pass": 1, "warn": 1, "fail": 1, "error": 1,
                   "failed": ["gross_margin_between_minus_1_and_1",
                              "unique_combination_ratios"],
                   "warned": ["net_margin_above_1_for_review (6 rows)"]}
