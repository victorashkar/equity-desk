"""Build the DuckDB warehouse from the committed extract.

Schemas:
  raw      what the sources published, one row per fact, price, yield,
           exchange rate or futures position report,
           the filing passages (library.py) and the revenue facts on the
           segment, product and geography axes and the segment profit of each
           10-K (segments.py)
  staging  the chosen value per concept and fiscal year, and per concept and
           fiscal quarter with the quarter calendar, every value the figures
           a multiple reads have had with the date each became public
           (written here), and typed views over the raw tables (dbt staging models)
  mart     ratios with formula text, trailing twelve-month figures and
           ratios, the valuation snapshot, each company's multiples at every
           month end from what was public then, data freshness and each
           figure's revisions between first and latest filing
           (dbt mart models)

Python does the parts that need JSON handling (normalising XBRL); every ratio
and multiple is computed in SQL, in the dbt models under src/equity_desk/dbt/models.
build() runs those model files directly (transform.run_models), so the app does
not need dbt installed; `dbt build` runs the same files plus the schema tests.

Run:  python -m equity_desk.warehouse   (writes data/equity_desk.duckdb)
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

from . import config
from . import average_balances
from . import exchange_rates
from . import point_in_time
from . import positioning
from . import segments
from . import share_classes
from .concepts import CONCEPTS
from .fetch import SEC_FACTS, SEC_SUBMISSIONS
from .dividends import on_close_basis
from .library import passage_files, read_passage_file
from .prices import check_series, load_dividends, load_prices, load_splits
from .transform import run_models
from .quarterly import normalise_quarters
from .xbrl_instance import load_annual_facts, load_company_facts
from .xbrl_normalise import normalise

FILING_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


def _manifest(extract_dir: Path) -> dict[str, dict]:
    m = json.loads((extract_dir / "manifest.json").read_text())
    return {f["file"]: f for f in m["files"]}


QUARTER_COLUMNS = ["ticker", "fiscal_year", "fiscal_quarter", "period_start", "period_end",
                   "year_start"]
QUARTER_FACT_COLUMNS = ["ticker", "concept", "tag", "fiscal_year", "fiscal_quarter", "period_start",
                        "period_end", "value", "unit", "accession", "form", "filed", "source_url",
                        "derived", "formula", "retrieved_at"]

VINTAGE_COLUMNS = ["ticker", "basis", "concept", "fiscal_year", "fiscal_quarter", "period_start",
                   "period_end", "value", "tag", "accession", "form", "filed", "known_from",
                   "derived"]
# One row per class of a multi-class company's cover page (share_classes.py),
# with the factor that puts it on the count's basis; a single-class count is
# one row with no class and factor 1. stg_cover_shares adds them up.
COVER_SHARE_COLUMNS = ["ticker", "as_of", "shares", "accession", "form", "filed", "share_class",
                       "member", "factor", "factor_basis", "basis", "source_url", "context"]


def _load_fundamentals(con, extract_dir: Path, manifest: dict) -> None:
    history, chosen, companies, filings, shares = [], [], [], [], []
    quarters, quarter_facts, vintages, cover_shares = [], [], [], []
    # A quarterly value read from a 10-Q's own XBRL instance, or an annual
    # one from a 10-K's extension tags, keeps that file's retrieval date;
    # every other one the company facts'.
    retrieved_by_url = {f["url"]: f["retrieved_at"] for f in manifest.values()}
    for ticker, cik in config.COMPANIES.items():
        facts_file = f"sec/companyfacts_{ticker}.json"
        retrieved = manifest[facts_file]["retrieved_at"]
        company_facts = json.loads((extract_dir / facts_file).read_text())
        annual_facts = load_annual_facts(extract_dir, ticker)
        quarter_input = load_company_facts(extract_dir, ticker)
        n = normalise(annual_facts, ticker)
        qn = normalise_quarters(quarter_input, ticker)
        # Every value each figure a multiple reads has had, and the filing
        # date it became public (point_in_time.py), for mart.multiples_history.
        vintages += [v.as_dict() for v in point_in_time.vintages(quarter_input, annual_facts, ticker)]
        cover_shares += [{**c.as_dict(), "factor": 1.0, "factor_basis": "single class",
                          "basis": "single class", "source_url": SEC_FACTS.format(cik=cik)}
                         for c in point_in_time.cover_shares(company_facts, ticker)]
        classes_doc = share_classes.load(extract_dir, ticker)
        if ticker in share_classes.RULES and classes_doc:
            cover_shares += share_classes.class_rows(ticker, classes_doc)
        quarters += [q.as_dict() for q in qn.quarters]
        quarter_facts += [{**f.as_dict(), "retrieved_at": retrieved_by_url.get(f.source_url, retrieved)}
                          for f in qn.chosen]
        for f in n.history:
            history.append({**f.as_dict(), "retrieved_at": retrieved_by_url.get(f.source_url, retrieved)})
        for f in n.chosen:
            chosen.append({**f.as_dict(), "retrieved_at": retrieved_by_url.get(f.source_url, retrieved)})

        sub_file = f"sec/submissions_{ticker}.json"
        sub = json.loads((extract_dir / sub_file).read_text())
        companies.append({
            "ticker": ticker, "cik": cik, "name": sub["name"], "sic": sub["sic"],
            "sic_description": sub["sicDescription"], "fiscal_year_end": sub["fiscalYearEnd"],
            "source_url": SEC_SUBMISSIONS.format(cik=cik),
            "retrieved_at": manifest[sub_file]["retrieved_at"],
        })
        for fl in sub["filings"]:
            filings.append({
                "ticker": ticker, "accession": fl["accessionNumber"], "form": fl["form"],
                "filing_date": fl["filingDate"], "report_date": fl["reportDate"] or None,
                "url": FILING_INDEX.format(cik=cik, acc_nodash=fl["accessionNumber"].replace("-", ""),
                                           doc=fl["primaryDocument"]),
            })

        # The latest count: the company facts' own, or for a multi-class
        # company the sum of its classes (share_classes.py), with the number
        # of classes added and the basis.
        merged = (share_classes.merge(company_facts, ticker, classes_doc)
                  if ticker in share_classes.RULES else company_facts)
        dei = merged["facts"].get("dei", {}).get("EntityCommonStockSharesOutstanding", {})
        rows = dei.get("units", {}).get("shares", [])
        if rows:
            latest = max(rows, key=lambda r: (r["end"], r["filed"]))
            shares.append({"ticker": ticker, "as_of": latest["end"], "shares": float(latest["val"]),
                           "accession": latest["accn"], "form": latest["form"],
                           "source_url": latest.get("src") or (n.chosen[0].source_url if n.chosen else None),
                           "classes": len(latest.get("classes") or []) or 1,
                           "basis": share_classes.RULES[ticker].basis if latest.get("classes")
                           else "single class"})

    con.register("history_df", pd.DataFrame(history))
    con.execute("CREATE OR REPLACE TABLE raw.xbrl_facts AS SELECT * FROM history_df")
    con.register("chosen_df", pd.DataFrame(chosen))
    con.execute("CREATE OR REPLACE TABLE staging.fundamentals AS SELECT * FROM chosen_df")
    con.register("companies_df", pd.DataFrame(companies))
    con.execute("CREATE OR REPLACE TABLE raw.companies AS SELECT * FROM companies_df")
    con.register("filings_df", pd.DataFrame(filings))
    con.execute("CREATE OR REPLACE TABLE raw.filings AS SELECT * FROM filings_df")
    con.register("shares_df", pd.DataFrame(shares))
    con.execute("CREATE OR REPLACE TABLE raw.shares_outstanding AS SELECT * FROM shares_df")

    con.register("vintages_df", pd.DataFrame(vintages, columns=VINTAGE_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE staging.figure_vintages AS SELECT * REPLACE ("
                "CAST(fiscal_quarter AS INTEGER) AS fiscal_quarter, "
                "CAST(period_start AS DATE) AS period_start, CAST(period_end AS DATE) AS period_end, "
                "CAST(filed AS DATE) AS filed, CAST(known_from AS DATE) AS known_from) FROM vintages_df")
    con.register("cover_shares_df", pd.DataFrame(cover_shares, columns=COVER_SHARE_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE raw.cover_shares AS SELECT * REPLACE ("
                "CAST(as_of AS DATE) AS as_of, CAST(filed AS DATE) AS filed, "
                "CAST(share_class AS VARCHAR) AS share_class, CAST(member AS VARCHAR) AS member, "
                "CAST(factor AS DOUBLE) AS factor, CAST(context AS VARCHAR) AS context) "
                "FROM cover_shares_df")

    con.register("quarters_df", pd.DataFrame(quarters, columns=QUARTER_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE staging.fiscal_quarters AS SELECT * REPLACE ("
                "CAST(period_start AS DATE) AS period_start, CAST(period_end AS DATE) AS period_end, "
                "CAST(year_start AS DATE) AS year_start) FROM quarters_df")
    con.register("quarter_facts_df", pd.DataFrame(quarter_facts, columns=QUARTER_FACT_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE staging.quarterly_fundamentals AS SELECT * FROM quarter_facts_df")

    concept_rows = [{"concept": c.key, "label": c.label, "statement": c.statement,
                     "kind": c.kind, "unit": c.unit, "tags": ", ".join(c.tags),
                     "explain": c.explain, "core": c.core, "position": i} for i, c in enumerate(CONCEPTS)]
    con.register("concepts_df", pd.DataFrame(concept_rows))
    con.execute("CREATE OR REPLACE TABLE staging.concepts AS SELECT * FROM concepts_df")


def _load_prices(con, extract_dir: Path, manifest: dict) -> None:
    frames, issues = [], []
    # A symbol whose price file is not in the manifest has no stored price: its
    # multiples read "not available" and its beta defaults to 1. (The pipeline's
    # validation step stops a scheduled run before that, pipeline.validate.)
    symbols = [s for s in config.PRICE_STOCKS + config.ETFS + config.CRYPTO
               if f"prices/{s}.csv" in manifest]
    for symbol in symbols:
        df = load_prices(symbol, extract_dir)
        info = manifest[f"prices/{symbol}.csv"]
        df["source_url"] = info["url"]
        df["retrieved_at"] = info["retrieved_at"]
        frames.append(df)
        issues += [i.__dict__ for i in check_series(df, load_splits(symbol, extract_dir))]
    con.register("prices_df", pd.concat(frames, ignore_index=True))
    con.execute("CREATE OR REPLACE TABLE raw.prices AS "
                "SELECT symbol, asset_class, CAST(date AS DATE) AS date, open, high, low, close, "
                "adj_close, volume, source_url, retrieved_at FROM prices_df")
    # The split events the price checks use, one row each, so the revisions
    # mart can tell a split-restated share count from other revisions.
    splits = [{"symbol": symbol, "date": s["date"], "ratio": s["numerator"] / s["denominator"],
               "source_url": manifest[f"prices/{symbol}.csv"]["url"],
               "retrieved_at": manifest[f"prices/{symbol}.csv"]["retrieved_at"]}
              for symbol in symbols for s in load_splits(symbol, extract_dir)]
    con.register("splits_df", pd.DataFrame(
        splits, columns=["symbol", "date", "ratio", "source_url", "retrieved_at"]))
    con.execute("CREATE OR REPLACE TABLE raw.stock_splits AS "
                "SELECT symbol, CAST(date AS DATE) AS date, CAST(ratio AS DOUBLE) AS ratio, "
                "source_url, retrieved_at FROM splits_df")
    # Each cash dividend of the same responses (events=div|split), one row per
    # ex-date, the amount per share on the closes' split basis. The total
    # return index (mart.total_return_index) reinvests them at the ex-date close.
    # amount_as_sent keeps Yahoo's figure where dividends.NOT_RESTATED puts it
    # on the closes' basis (AT&T before 2022-04-11).
    dividends = [{"symbol": symbol, "ex_date": d["date"], "amount": d["amount"],
                  "amount_as_sent": d["amount_as_sent"], "restated_by": d["restated_by"],
                  "source_url": manifest[f"prices/{symbol}_dividends.json"]["url"],
                  "retrieved_at": manifest[f"prices/{symbol}_dividends.json"]["retrieved_at"]}
                 for symbol in symbols if f"prices/{symbol}_dividends.json" in manifest
                 for d in on_close_basis(symbol, load_dividends(symbol, extract_dir),
                                         load_splits(symbol, extract_dir))]
    cols = ["symbol", "ex_date", "amount", "amount_as_sent", "restated_by", "source_url",
            "retrieved_at"]
    con.register("dividends_df", pd.DataFrame(dividends, columns=cols))
    con.execute("CREATE OR REPLACE TABLE raw.dividends AS "
                "SELECT symbol, CAST(ex_date AS DATE) AS ex_date, CAST(amount AS DOUBLE) AS amount, "
                "CAST(amount_as_sent AS DOUBLE) AS amount_as_sent, "
                "CAST(restated_by AS DOUBLE) AS restated_by, source_url, retrieved_at "
                "FROM dividends_df")
    issues_df = pd.DataFrame(issues, columns=["symbol", "date", "kind", "detail"])
    con.register("issues_df", issues_df)
    con.execute("CREATE OR REPLACE TABLE raw.price_issues AS SELECT * FROM issues_df")


def _load_treasury(con, extract_dir: Path, manifest: dict) -> None:
    rows = []
    for name, info in manifest.items():
        if not name.startswith("treasury/"):
            continue
        with (extract_dir / name).open() as fh:
            for rec in csv.DictReader(fh):
                d = datetime.strptime(rec.pop("Date"), "%m/%d/%Y").date()
                for tenor, val in rec.items():
                    if val:
                        rows.append({"date": d, "tenor": tenor, "yield_pct": float(val),
                                     "source_url": info["url"], "retrieved_at": info["retrieved_at"]})
    con.register("treasury_df", pd.DataFrame(rows))
    con.execute("CREATE OR REPLACE TABLE raw.treasury_yields AS SELECT * FROM treasury_df")


DOCUMENT_COLUMNS = ["ticker", "cik", "form", "accession", "filing_date", "report_date",
                    "primary_document", "url", "retrieved_at", "html_bytes", "sections",
                    "passages", "words", "exhibit"]
PASSAGE_COLUMNS = ["passage_id", "ticker", "form", "accession", "filing_date", "report_date",
                   "section", "section_label", "seq", "text", "url", "retrieved_at"]


def _load_filing_text(con, dirs: list[Path]) -> None:
    """Passages written by library.py: the five fixture companies in the
    extract, plus the full library when it is given. Only companies in the universe are loaded."""
    docs, passages = [], []
    for path in passage_files(dirs):
        doc, rows = read_passage_file(path)
        if doc["ticker"] not in config.COMPANIES:
            continue
        docs.append({**doc, "sections": ", ".join(doc["sections"]), "exhibit": doc.get("exhibit")})
        passages += [{**r, "retrieved_at": doc["retrieved_at"]} for r in rows]
    con.register("documents_df", pd.DataFrame(docs, columns=DOCUMENT_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE raw.filing_documents AS "
                "SELECT * REPLACE (CAST(filing_date AS DATE) AS filing_date, "
                "CAST(report_date AS DATE) AS report_date, CAST(exhibit AS VARCHAR) AS exhibit) "
                "FROM documents_df")
    con.register("passages_df", pd.DataFrame(passages, columns=PASSAGE_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE raw.filing_passages AS "
                "SELECT * REPLACE (CAST(filing_date AS DATE) AS filing_date, "
                "CAST(report_date AS DATE) AS report_date) FROM passages_df")


AVERAGE_BALANCE_COLUMNS = ["ticker", "fiscal_year", "value", "accession", "form", "filing_date",
                           "report_date", "url", "section", "section_label", "passage_id", "line",
                           "header", "layout", "column", "printed", "unit", "exhibit",
                           "retrieved_at"]


def _load_average_balances(con, extract_dir: Path) -> None:
    """Average interest-earning assets read from the banks' average balance
    tables (average_balances.py), one row per company and fiscal year, each
    with the accession, passage and line it was read from, and the loans
    read from an Exhibit 13 balance sheet (raw.printed_loans). Empty tables
    when the file has not been written."""
    data = average_balances.load(extract_dir)
    retrieved = {d["accession"]: d["retrieved_at"] for d in data["documents"]}
    rows = [{**f, "retrieved_at": retrieved.get(f["accession"])} for f in data["figures"]
            if f["ticker"] in config.COMPANIES]
    loans = [{**f, "retrieved_at": retrieved.get(f["accession"])} for f in data.get("loans", [])
             if f["ticker"] in config.COMPANIES]
    for table, df_name, got in (("average_balances", "avg_balances_df", rows),
                                ("printed_loans", "printed_loans_df", loans)):
        con.register(df_name, pd.DataFrame(got, columns=AVERAGE_BALANCE_COLUMNS))
        con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT * REPLACE ("
                    "CAST(fiscal_year AS INTEGER) AS fiscal_year, CAST(value AS DOUBLE) AS value, "
                    "CAST(filing_date AS DATE) AS filing_date, CAST(report_date AS DATE) AS report_date, "
                    "CAST(\"column\" AS INTEGER) AS \"column\", CAST(unit AS BIGINT) AS unit, "
                    f"CAST(exhibit AS VARCHAR) AS exhibit) FROM {df_name}")


SEGMENT_COLUMNS = ["ticker", "axis", "measure", "member", "label", "part", "kind", "counted", "note", "tag",
                   "period_start", "period_end", "fiscal_year", "value", "filing_total", "context",
                   "role", "accession", "form", "filed", "source_url", "retrieved_at"]


def _load_segments(con, extract_dir: Path) -> None:
    """Every revenue fact on a segment, product or geography axis, and every
    profit fact on the segment axis, of every
    stored 10-K (segments.py), one row per fact and filing, with whether it
    is counted in its axis's breakdown and, if not, why (raw.segment_facts).
    A company without a segments file has no rows."""
    got = [r for t in config.COMPANIES for r in segments.rows(t, segments.load(extract_dir, t))]
    con.register("segments_df", pd.DataFrame(got, columns=SEGMENT_COLUMNS))
    con.execute("CREATE OR REPLACE TABLE raw.segment_facts AS SELECT * REPLACE ("
                "CAST(axis AS VARCHAR) AS axis, CAST(measure AS VARCHAR) AS measure, "
                "CAST(member AS VARCHAR) AS member, "
                "CAST(label AS VARCHAR) AS label, CAST(part AS VARCHAR) AS part, "
                "CAST(kind AS VARCHAR) AS kind, "
                "CAST(counted AS BOOLEAN) AS counted, CAST(note AS VARCHAR) AS note, "
                "CAST(tag AS VARCHAR) AS tag, CAST(period_start AS DATE) AS period_start, "
                "CAST(period_end AS DATE) AS period_end, CAST(fiscal_year AS INTEGER) AS fiscal_year, "
                "CAST(value AS DOUBLE) AS value, CAST(filing_total AS DOUBLE) AS filing_total, "
                "CAST(context AS VARCHAR) AS context, "
                "CAST(role AS VARCHAR) AS role, CAST(accession AS VARCHAR) AS accession, "
                "CAST(form AS VARCHAR) AS form, CAST(filed AS DATE) AS filed, "
                "CAST(source_url AS VARCHAR) AS source_url, "
                "CAST(retrieved_at AS VARCHAR) AS retrieved_at) FROM segments_df")


def _load_exchange_rates(con, extract_dir: Path, manifest: dict) -> None:
    """The Treasury Reporting Rates of Exchange as published
    (raw.exchange_rates; no rows when the extract has no file), and the two
    written tables that say which currency a geography member's sales are in
    and which Treasury rows are that currency (exchange_rates.py, rules 1 and 2)."""
    info = manifest.get(exchange_rates.FILE)
    rows = [{**r, "source_url": info["url"], "retrieved_at": info["retrieved_at"]}
            for r in exchange_rates.read(extract_dir / exchange_rates.FILE)] if info else []
    con.register("fx_df", pd.DataFrame(rows, columns=[*exchange_rates.FIELDS, "source_url",
                                                      "retrieved_at"], dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.exchange_rates AS SELECT "
                "CAST(record_date AS DATE) AS record_date, "
                "CAST(effective_date AS DATE) AS effective_date, CAST(country AS VARCHAR) AS country, "
                "CAST(currency AS VARCHAR) AS currency, CAST(exchange_rate AS DOUBLE) AS exchange_rate, "
                "CAST(src_line_nbr AS INTEGER) AS source_line, CAST(source_url AS VARCHAR) AS source_url, "
                "CAST(retrieved_at AS VARCHAR) AS retrieved_at FROM fx_df")
    con.register("country_df", pd.DataFrame(exchange_rates.read(exchange_rates.COUNTRY_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.country_currencies AS SELECT "
                "nullif(ticker, '') AS ticker, member, country, nullif(currency, '') AS currency, "
                "CAST(coalesce(nullif(valid_from, ''), '1900-01-01') AS DATE) AS valid_from, "
                "CAST(coalesce(nullif(valid_to, ''), '9999-12-31') AS DATE) AS valid_to, "
                "nullif(note, '') AS note FROM country_df")
    con.register("rate_names_df", pd.DataFrame(exchange_rates.read(exchange_rates.NAMES_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.treasury_rate_names AS SELECT * FROM rate_names_df")


def _load_positions(con, extract_dir: Path, manifest: dict) -> None:
    """The CFTC's currency futures positions as published (raw.cftc_positions;
    no rows when the extract has no file) and the written list of contracts
    (positioning.py)."""
    info = manifest.get(positioning.FILE)
    rows = [{**r, "source_url": info["url"], "retrieved_at": info["retrieved_at"]}
            for r in positioning.read(extract_dir / positioning.FILE)] if info else []
    con.register("cftc_df", pd.DataFrame(rows, columns=[*positioning.FIELDS, "source_url",
                                                        "retrieved_at"], dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.cftc_positions AS SELECT "
                "CAST(cftc_contract_market_code AS VARCHAR) AS contract_code, "
                "CAST(market_and_exchange_names AS VARCHAR) AS market, "
                "CAST(contract_units AS VARCHAR) AS contract_units, "
                "CAST(substr(report_date_as_yyyy_mm_dd, 1, 10) AS DATE) AS report_date, "
                "CAST(open_interest_all AS INTEGER) AS open_interest, "
                "CAST(asset_mgr_positions_long AS INTEGER) AS asset_mgr_long, "
                "CAST(asset_mgr_positions_short AS INTEGER) AS asset_mgr_short, "
                "CAST(lev_money_positions_long AS INTEGER) AS lev_long, "
                "CAST(lev_money_positions_short AS INTEGER) AS lev_short, "
                "CAST(substr(\":created_at\", 1, 10) AS DATE) AS created_on, "
                "CAST(substr(\":updated_at\", 1, 10) AS DATE) AS updated_on, "
                "CAST(source_url AS VARCHAR) AS source_url, "
                "CAST(retrieved_at AS VARCHAR) AS retrieved_at FROM cftc_df")
    con.register("contracts_df", pd.DataFrame(positioning.contracts(), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.cftc_contracts AS SELECT currency, contract_code, "
                "contract, CAST(contract_size AS INTEGER) AS contract_size FROM contracts_df")


def _load_ratings(con, path: Path = config.RATINGS_FILE) -> None:
    """The published coverage-to-rating table (data/reference), one row per
    rating band as printed, with its position from the lowest coverage up."""
    with path.open() as fh:
        rows = [{**r, "position": i} for i, r in enumerate(csv.DictReader(fh), 1)]
    con.register("ratings_df", pd.DataFrame(rows))
    con.execute("CREATE OR REPLACE TABLE raw.coverage_ratings AS SELECT position, "
                "CAST(coverage_greater_than AS DOUBLE) AS coverage_greater_than, "
                "CAST(coverage_up_to AS DOUBLE) AS coverage_up_to, rating, "
                "CAST(spread_pct AS DOUBLE) / 100 AS spread, \"table\", data_as_of, source_url, "
                "CAST(retrieved AS DATE) AS retrieved FROM ratings_df")


def load(con: duckdb.DuckDBPyConnection, extract_dir: Path = config.EXTRACT_DIR,
         library_dir: Path | None = None) -> None:
    """Create the schemas and (re)load every raw and staging table from the extract.
    Filing passages come from extract_dir/filings and, if given, `library_dir`
    (the full library of all 100 companies)."""
    for schema in ("raw", "staging", "mart"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    manifest = _manifest(extract_dir)
    _load_fundamentals(con, extract_dir, manifest)
    _load_prices(con, extract_dir, manifest)
    _load_treasury(con, extract_dir, manifest)
    _load_average_balances(con, extract_dir)
    _load_segments(con, extract_dir)
    _load_exchange_rates(con, extract_dir, manifest)
    _load_positions(con, extract_dir, manifest)
    _load_ratings(con)
    _load_filing_text(con, [extract_dir / "filings"] + ([library_dir] if library_dir else []))


def compute(con: duckdb.DuckDBPyConnection, today: date | None = None) -> list[str]:
    """Build the staging views and mart tables (the dbt model files) on loaded tables."""
    return run_models(con, today or date.today())


def build(db_path: Path | str = config.DB_PATH, extract_dir: Path = config.EXTRACT_DIR,
          today: date | None = None, library_dir: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Create (or replace) every table: load, then compute. Pass ':memory:' for an
    in-memory warehouse."""
    con = duckdb.connect(str(db_path))
    load(con, extract_dir, library_dir)
    compute(con, today)
    return con


def main() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = build(library_dir=config.LIBRARY_DIR)
    for (name, rows) in con.execute(
        "SELECT schema_name || '.' || table_name, estimated_size FROM duckdb_tables() "
        "ORDER BY 1").fetchall():
        print(f"{name:32s} {rows:>8d} rows")
    con.close()


if __name__ == "__main__":
    main()
