"""The refresh pipeline as separate steps, shared by the refresh command and the
Airflow DAGs in dags/equity_desk_dag.py.

  fetch      download one part of the public data into the extract
             ("fundamentals": SEC facts, submissions and the latest 10-K and
             10-Q text; "market": Treasury curves and exchange rates, stock,
             ETF and crypto prices)
  validate   check the extract before anything is loaded; a broken file stops
             the run here and the warehouse keeps its last good tables
  load       (re)load the raw and staging tables from the extract
  compute    build the staging views and mart tables (the dbt model files)
  schema_tests  run dbt's schema tests on the tables compute just built (keys,
             not null, relationships, accepted ranges on margins); a failed
             test stops the run before the index and freshness report
  index      build the TF-IDF passage index and score the hand-labelled queries
  freshness  how old each source table is, against the age its schedule allows

Each step takes paths and plain values and returns a JSON-safe dict, so an
Airflow task can pass it on as an XCom. Every step that opens the warehouse
file, to write or to read, takes the same file lock, and a fetch locks the
extract: DuckDB lets one process write a file only while no other process has
it open, so a daily market run and a weekly fundamentals run that overlap take
turns instead of failing.
"""

from __future__ import annotations

import contextlib
import json
import time
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

from . import config, macro, nport

SCOPES = ("fundamentals", "market", "all")

# How old (days since retrieval) each source table may get before the report
# calls it stale. Prices and yields are fetched every day; four days allows a
# long weekend with a failed run, the same gap prices.py accepts between two
# stock closes. Fundamentals and filing text are fetched once a week.
MAX_AGE_DAYS = {
    "raw.prices": 4,
    "raw.treasury_yields": 4,
    "raw.xbrl_facts": 8,
    "raw.companies": 8,
    "raw.filing_passages": 8,
}

PRICE_COLUMNS = ["date", "open", "high", "low", "close", "adj_close", "volume"]


class SchemaTestError(RuntimeError):
    """A dbt schema test failed or errored on the freshly computed marts."""

    def __init__(self, summary: dict, log_tail: str = "") -> None:
        self.summary = summary
        names = ", ".join(summary.get("failed", [])) or "dbt exited non-zero"
        super().__init__(f"{summary.get('fail', 0)} failed and {summary.get('error', 0)} "
                         f"errored dbt schema test(s): {names}\n{log_tail}")


class ValidationError(RuntimeError):
    """The extract has a problem that would load wrong or missing data."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        shown = "; ".join(errors[:10]) + (f" (and {len(errors) - 10} more)" if len(errors) > 10 else "")
        super().__init__(f"{len(errors)} validation error(s): {shown}")


@contextlib.contextmanager
def _locked(path: Path):
    """An exclusive lock on `path` for the duration of the block (POSIX only;
    on other systems the block runs unlocked)."""
    try:
        import fcntl
    except ImportError:          # pragma: no cover - Windows
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _extract_lock(extract_dir: Path) -> Path:
    return extract_dir.parent / ".extract.lock"


def _db_lock(db_path: Path | str) -> Path:
    return Path(f"{db_path}.lock")


# -- fetch ----------------------------------------------------------------
def count_requests(clients) -> dict:
    """What a fetch asked of each host: {host: {network, failed, cached}}, the
    totals, and the most requests any one client sent within one second."""
    hosts: dict[str, dict[str, int]] = {}
    for c in clients:
        for host, n in c.by_host.items():
            row = hosts.setdefault(host, {"network": 0, "failed": 0, "cached": 0})
            for k in row:
                row[k] += n[k]
    return {"by_host": dict(sorted(hosts.items())),
            **{k: sum(h[k] for h in hosts.values()) for k in ("network", "failed", "cached")},
            "max_in_any_second": max((c.max_requests_in_any_second() for c in clients), default=0)}


@contextlib.contextmanager
def _printed_requests(clients):
    try:
        yield
    finally:
        r = count_requests(clients)
        print(f"requests: {r['network']} sent ({r['failed']} failed), {r['cached']} documents "
              f"from the cache, at most {r['max_in_any_second']} in any one second; "
              + json.dumps(r))      # scripts/airflow_run.py reads this part from the task log


def fetch(scope: str, extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
          library_dir: Path = config.LIBRARY_DIR, refresh: bool = True,
          offline: bool = False, as_of: str | None = None) -> dict:
    """Download one part of the data. `refresh` downloads the SEC JSON, prices
    and yields again instead of reading the raw cache (a scheduled run needs
    the new data); filing documents never change once filed, so the library
    reads them from the cache either way and downloads only new filings.
    The Treasury curves fetched run from 2017 to the year of `as_of` (the
    run date; today when not given).
    `offline` skips the step: the run then works on the extract as it is.
    The result's "requests" counts, per host, the requests sent, those that
    failed and the documents read from the cache; the same line is printed
    when the download fails, so a refused run still says how far it got."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}, not {scope!r}")
    if offline:
        return {"scope": scope, "skipped": "offline: using the extract as it is"}
    from . import fetch as f
    from .library import build_library
    t = time.perf_counter()
    out: dict = {"scope": scope}
    sec, other, yahoo = f.sec_client(raw_dir), f._other_client(raw_dir), f._yahoo_client(raw_dir)
    clients = (sec, other, yahoo)
    if scope != "market":
        # Weekly is enough: the H.10 rates come out once a week, the other
        # macro series once a month or quarter.
        fred, oecd = macro.fred_client(raw_dir), macro.oecd_client(raw_dir)
        clients += (oecd,) if fred is None else (fred, oecd)
    with _locked(_extract_lock(extract_dir)), _printed_requests(clients):
        years = f.treasury_years(as_of)
        if scope == "all":
            m = f.fetch_all(extract_dir, raw_dir, years=years, refresh=refresh,
                            sec=sec, other=other, yahoo=yahoo)
        elif scope == "fundamentals":
            m = f.fetch_fundamentals(extract_dir, raw_dir, refresh=refresh, sec=sec)
        else:
            m = f.fetch_market(extract_dir, raw_dir, years=years, refresh=refresh,
                               other=other, yahoo=yahoo)
        out["manifest_files"] = len(m["files"])
        if scope in ("fundamentals", "all"):
            out["macro"] = f.fetch_macro(extract_dir, raw_dir, refresh=refresh, fred=fred, oecd=oecd)
        if scope != "fundamentals":
            out["treasury_years"] = [years[0], years[-1]]
        if scope in ("fundamentals", "all"):
            lib = build_library(extract_dir=extract_dir, library_dir=library_dir, raw_dir=raw_dir,
                                client=sec)
            out["library"] = {k: lib["stats"][k] for k in ("documents", "passages", "failures")}
            # Average interest-earning assets from the banks' new 10-K text
            # (or its Exhibit 13), and loans from an Exhibit 13 balance sheet.
            from . import average_balances as ab
            finance = ab.finance_tickers(extract_dir)
            # The banks' earlier 10-Ks in library_dir/earlier do not change and
            # are fetched once (python -m equity_desk.library --earlier).
            every, outcomes = ab.read_documents(library_dir, finance)
            figures, restated = ab.newest_per_year(every)
            loans = ab.read_exhibit_loans(library_dir, finance)
            ab.write(figures, outcomes, extract_dir / ab.OUT_FILE, loans, restated)
            out["average_balances"] = {"figures": len(figures), "documents": len(outcomes),
                                       "loans": len(loans)}
    out["requests"] = count_requests(clients)
    out["seconds"] = round(time.perf_counter() - t, 2)
    return out


# -- validate -------------------------------------------------------------
def _check_prices(symbol: str, extract_dir: Path, errors: list[str]) -> pd.DataFrame | None:
    path = extract_dir / "prices" / f"{symbol}.csv"
    if not path.exists():
        errors.append(f"prices/{symbol}.csv is missing")
        return None
    try:
        df = pd.read_csv(path)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        # A zero-byte or garbled download; report it with the others.
        errors.append(f"prices/{symbol}.csv cannot be read: {exc}")
        return None
    missing = [c for c in PRICE_COLUMNS if c not in df.columns]
    if missing:
        errors.append(f"prices/{symbol}.csv lacks columns {missing}")
        return None
    if df.empty:
        errors.append(f"prices/{symbol}.csv has no rows")
        return None
    before = len(errors)
    dates = pd.to_datetime(df["date"], errors="coerce")
    if dates.isna().any():
        errors.append(f"prices/{symbol}.csv has {int(dates.isna().sum())} unreadable dates")
    dup = int(dates.duplicated().sum())
    if dup:
        errors.append(f"prices/{symbol}.csv has {dup} duplicate dates")
    # A cell such as "n/a" turns the whole column into text, and comparing text
    # with a number raises. Count those cells, then check the numbers.
    text_close = pd.Series(False, index=df.index)
    for col in PRICE_COLUMNS[1:]:
        values = pd.to_numeric(df[col], errors="coerce")
        text = values.isna() & df[col].notna()
        if text.any():
            errors.append(f"prices/{symbol}.csv has {int(text.sum())} rows with a "
                          f"{col.replace('_', ' ')} that is not a number")
        if col == "close":
            text_close = text
        df[col] = values
    close = df["close"]
    # A blank close (NaN) or an infinite one is not a usable price either.
    bad_close = int((~((close > 0) & (close < float("inf"))) & ~text_close).sum())
    if bad_close:
        errors.append(f"prices/{symbol}.csv has {bad_close} rows with a close that is not positive")
    inverted = int((df["high"] < df["low"]).sum())
    if inverted:
        errors.append(f"prices/{symbol}.csv has {inverted} rows with high below low")
    # A series with errors gets no gap and jump check: the run stops anyway.
    return df.assign(date=dates) if len(errors) == before else None


def validate(extract_dir: Path = config.EXTRACT_DIR, as_of: str | None = None) -> dict:
    """Check the extract before loading. Raises ValidationError on any error;
    gaps, jumps and splits in the price series (prices.check_series) are
    reported as warnings because they can be real (a holiday, a crash), and so
    is a Treasury year from 2017 to the year of `as_of` (the run date, today
    when not given) with no curve file: an offline run on an extract fetched
    last year, or a new year whose curve has no rows yet, still loads, and the
    DCF card marks the yield stale when it falls behind the closes."""
    with _locked(_extract_lock(extract_dir)):
        return _validate(extract_dir, as_of)


def _check_exchange_rates(listed, extract_dir: Path, errors: list[str]) -> str | None:
    """The Treasury exchange rate file: listed, with its columns, and for each
    currency the geography map uses, rows with positive rates and real dates
    (Treasury itself prints 0 for Zimbabwe once, which no one reads). Returns
    the latest quarter end."""
    from . import exchange_rates as er
    path = extract_dir / er.FILE
    if er.FILE not in listed:
        errors.append(f"{er.FILE} is not in the manifest")
        return None
    if not path.exists():
        return None                  # already reported as in the manifest but missing
    rows = er.read(path)
    if not rows or any(c not in rows[0] for c in er.FIELDS):
        errors.append(f"{er.FILE} has no rows or lacks one of the columns {', '.join(er.FIELDS)}")
        return None
    by_name: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        by_name.setdefault((r["country"], r["currency"]), []).append(r)
    for n in er.read(er.NAMES_FILE):
        got = by_name.get((n["treasury_country"], n["treasury_currency"]), [])
        what = f"{er.FILE}: {n['treasury_country']} {n['treasury_currency']}"
        if not got:
            errors.append(f"{what} has no row")
        bad = 0
        for r in got:
            try:
                date.fromisoformat(r["record_date"]), date.fromisoformat(r["effective_date"])
                bad += not 0 < float(r["exchange_rate"]) < float("inf")
            except (TypeError, ValueError):
                bad += 1
        if bad:
            errors.append(f"{what} has {bad} rows with an unreadable date or a rate that is not positive")
    return max(r["record_date"] or "" for r in rows)


def _check_macro(listed, extract_dir: Path, errors: list[str]) -> str:
    """Every macro file the manifest lists has rows with real dates and
    numbers. A series without a file is no error (FRED is skipped without a
    key): its figures read not available. Returns how many series have one."""
    table = macro.series_table()
    oecd: list[dict] = []
    if macro.OECD_FILE in listed and (extract_dir / macro.OECD_FILE).exists():
        oecd = macro.read_table(extract_dir / macro.OECD_FILE)
    if any(s["provider"] == "FRED" and macro.fred_file(s["series_id"]) in listed for s in table) \
            and macro.META_FILE not in listed:
        errors.append(f"{macro.META_FILE} is not in the manifest")
    have = 0
    for s in table:
        sid, name = s["series_id"], macro.fred_file(s["series_id"])
        if s["provider"] == "OECD":
            if macro.OECD_FILE not in listed:
                continue
            name, rows = f"{macro.OECD_FILE} {sid}", [r for r in oecd if r.get("series_id") == sid]
        elif name not in listed or not (extract_dir / name).exists():
            continue                 # a listed file that is missing is already reported
        else:
            rows = macro.read_table(extract_dir / name)
        bad = 0
        for r in rows:
            try:
                date.fromisoformat(r["date"])
                if s["provider"] == "FRED":
                    date.fromisoformat(r["realtime_start"]), date.fromisoformat(r["realtime_end"])
                bad += not abs(float(r["value"])) < float("inf")
            except (KeyError, TypeError, ValueError):
                bad += 1
        if not rows:
            errors.append(f"{name} has no rows")
        elif bad:
            errors.append(f"{name} has {bad} rows with an unreadable date or value")
        else:
            have += 1
    return f"{have} of {len(table)}"


def _check_fund_holdings(listed, extract_dir: Path, errors: list[str]) -> int:
    """The N-PORT files of SPY and QQQ: listed, each report with its dates and
    net assets, each with holdings, and every holding with a value and a
    percentage. Returns the number of reports."""
    files = [nport.REPORTS_FILE, *(nport.holdings_file(f) for f in nport.FUNDS)]
    missing = [n for n in files if n not in listed]
    errors += [f"{n} is not in the manifest" for n in missing]
    if missing or not all((extract_dir / n).exists() for n in files):
        return 0                     # a listed file that is missing is already reported
    reports = nport.read_rows(extract_dir / nport.REPORTS_FILE)
    lines: dict[tuple[str, str], int] = {}
    for fund in nport.FUNDS:
        bad = 0
        for r in nport.read_rows(extract_dir / nport.holdings_file(fund)):
            key = (fund, r.get("accession") or "")
            lines[key] = lines.get(key, 0) + 1
            try:
                bad += not all(abs(float(r[c])) < float("inf") for c in ("value_usd", "pct_of_net_assets"))
            except (KeyError, TypeError, ValueError):
                bad += 1
        if bad:
            errors.append(f"{nport.holdings_file(fund)} has {bad} holdings without a value or a percentage")
        if not any(r.get("fund") == fund for r in reports):
            errors.append(f"{nport.REPORTS_FILE} has no report of {fund}")
    for r in reports:
        what = f"{nport.REPORTS_FILE}: {r.get('fund')} {r.get('accession')}"
        try:
            good = date.fromisoformat(r["report_date"]) < date.fromisoformat(r["filed"]) \
                and 0 < float(r["net_assets"]) < float("inf")
        except (KeyError, TypeError, ValueError):
            good = False
        if not good:
            errors.append(f"{what} has an unreadable date or net assets that are not positive")
        if not lines.get((r.get("fund"), r.get("accession"))):
            errors.append(f"{what} has no holdings")
    return len(reports)


def missing_treasury_years(listed, as_of: str | None = None) -> list[int]:
    """The years from 2017 to the year of `as_of` whose curve file is not listed."""
    from .fetch import treasury_years
    return [y for y in treasury_years(as_of) if f"treasury/yield_curve_{y}.csv" not in listed]


def _validate(extract_dir: Path, as_of: str | None = None) -> dict:
    from .prices import asset_class, check_series, load_splits
    errors: list[str] = []
    mpath = extract_dir / "manifest.json"
    try:
        files = json.loads(mpath.read_text())["files"]
    except (OSError, ValueError, KeyError) as exc:
        raise ValidationError([f"manifest.json cannot be read: {exc}"]) from exc
    listed = {f["file"]: f for f in files}
    for name, f in listed.items():
        if not (extract_dir / name).exists():
            errors.append(f"{name} is in the manifest but missing")
        if not f.get("url") or not f.get("retrieved_at"):
            errors.append(f"{name} has no source URL or retrieval date in the manifest")

    for ticker in config.COMPANIES:
        for kind in ("companyfacts", "submissions"):
            name = f"sec/{kind}_{ticker}.json"
            if name not in listed:
                errors.append(f"{name} is not in the manifest")
                continue
            try:
                doc = json.loads((extract_dir / name).read_text())
            except (OSError, ValueError) as exc:
                errors.append(f"{name} cannot be read: {exc}")
                continue
            if kind == "companyfacts" and not doc.get("facts", {}).get("us-gaap"):
                errors.append(f"{name} has no us-gaap facts")
            if kind == "submissions" and not (doc.get("name") and doc.get("filings")):
                errors.append(f"{name} has no company name or no filings")

    symbols = config.PRICE_STOCKS + config.ETFS + config.CRYPTO
    warnings: dict[str, int] = {}
    latest: dict[str, str] = {}
    rows = 0
    for symbol in symbols:
        if f"prices/{symbol}.csv" not in listed:
            errors.append(f"prices/{symbol}.csv is not in the manifest")
        df = _check_prices(symbol, extract_dir, errors)
        if df is None:
            continue
        rows += len(df)
        df = df.sort_values("date").reset_index(drop=True)
        latest[symbol] = df["date"].iloc[-1].strftime("%Y-%m-%d")
        df.insert(0, "symbol", symbol)
        df["asset_class"] = asset_class(symbol)
        for issue in check_series(df, load_splits(symbol, extract_dir)):
            warnings[issue.kind] = warnings.get(issue.kind, 0) + 1

    treasury = sorted(n for n in listed if n.startswith("treasury/"))
    if not treasury:
        errors.append("no Treasury yield curve file in the manifest")
    for name in treasury:
        if not (extract_dir / name).exists():
            continue   # already reported as in the manifest but missing
        header = (extract_dir / name).read_text().splitlines()[:1]
        if not header or not header[0].startswith("Date") or "10 Yr" not in header[0]:
            errors.append(f"{name} has no Date and 10 Yr columns")
    rates_to = _check_exchange_rates(listed, extract_dir, errors)
    macro_series = _check_macro(listed, extract_dir, errors)
    fund_reports = _check_fund_holdings(listed, extract_dir, errors)

    if errors:
        raise ValidationError(errors)
    return {"manifest_files": len(listed), "companies": len(config.COMPANIES),
            "price_symbols": len(symbols), "price_rows": rows, "latest_close": latest,
            "treasury_files": len(treasury), "price_warnings": warnings,
            "exchange_rates_to": rates_to, "macro_series": macro_series, "fund_reports": fund_reports,
            "treasury_missing_years": missing_treasury_years(listed, as_of)}


def format_validation(summary: dict) -> str:
    """One line on what validate checked, and any Treasury year with no file."""
    text = (f"validate: {summary['manifest_files']} files, {summary['companies']} companies, "
            f"{summary['price_rows']:,} price rows; price warnings "
            f"{summary['price_warnings'] or 'none'}; exchange rates to quarter end "
            f"{summary['exchange_rates_to']}; macro series {summary['macro_series']}; "
            f"N-PORT reports {summary['fund_reports']}")
    missing = summary.get("treasury_missing_years")
    if missing:
        text += ("; no Treasury curve file for " + ", ".join(map(str, missing))
                 + " (the latest stored yield is used and the DCF card says how old it is)")
    return text


# -- load, compute, index ---------------------------------------------------
def load(db_path: Path | str = config.DB_PATH, extract_dir: Path = config.EXTRACT_DIR,
         library_dir: Path | None = None, use_library: bool = True) -> dict:
    """Reload every raw and staging table from the extract (a full reload,
    about 14 seconds in the timed Airflow run, so there is no incremental path
    to get wrong). The
    passages of the full library (config.LIBRARY_DIR unless `library_dir` is
    given) are added when it exists and `use_library` is true."""
    library_dir = Path(library_dir or config.LIBRARY_DIR) if use_library else None
    from .warehouse import load as load_tables
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    t = time.perf_counter()
    with (_locked(_extract_lock(extract_dir)), _locked(_db_lock(db_path)),
          duckdb.connect(str(db_path)) as con):
        load_tables(con, extract_dir, library_dir if library_dir and library_dir.exists() else None)
        counts = dict(con.execute(
            "SELECT schema_name || '.' || table_name, estimated_size FROM duckdb_tables() "
            "WHERE schema_name IN ('raw', 'staging') ORDER BY 1").fetchall())
    return {"tables": counts, "seconds": round(time.perf_counter() - t, 2)}


def compute(db_path: Path | str = config.DB_PATH, as_of: str | None = None) -> dict:
    """Run the dbt model files on the loaded tables. `as_of` (YYYY-MM-DD) is the
    date freshness is measured against; Airflow passes the run's date."""
    from .warehouse import compute as run
    day = date.fromisoformat(as_of) if as_of else date.today()
    t = time.perf_counter()
    with _locked(_db_lock(db_path)), duckdb.connect(str(db_path)) as con:
        models = run(con, day)
        ratios = con.execute("SELECT count(*) FROM mart.ratios").fetchone()[0]
    return {"models": len(models), "ratio_rows": ratios, "as_of": day.isoformat(),
            "seconds": round(time.perf_counter() - t, 2)}


def schema_tests(db_path: Path | str = config.DB_PATH, as_of: str | None = None,
                 target_dir: Path | None = None) -> dict:
    """Run ``dbt test`` on the staging views and marts compute just wrote: the
    schema tests in src/equity_desk/dbt/models (unique keys, not null,
    relationships, accepted ranges on margins). Raises SchemaTestError when a
    test fails or errors; a warn-only test (the review list of net margins
    above 1) is reported, not raised. Without the ``dbt`` extra installed the
    step is skipped and says so in its result, since the app itself does not
    need dbt. dbt's files go to `target_dir` (default: dbt_target/ next to
    the warehouse file)."""
    from . import transform
    if transform.dbt_executable() is None:
        return {"ran": False, "reason": "dbt-duckdb is not installed (pip install -e \".[dbt]\")"}
    target_dir = Path(target_dir) if target_dir else Path(db_path).resolve().parent / "dbt_target"
    day = date.fromisoformat(as_of) if as_of else None
    t = time.perf_counter()
    with _locked(_db_lock(db_path)):
        result = transform.dbt_build(db_path, as_of=day, target_dir=target_dir, command="test")
    run_results = target_dir / "target" / "run_results.json"
    if not run_results.exists():
        raise SchemaTestError({"failed": []}, (result.stdout + result.stderr)[-2000:])
    summary = {"ran": True, **transform.summarise_run_results(run_results),
               "seconds": round(time.perf_counter() - t, 2)}
    if result.returncode != 0 or summary["fail"] or summary["error"]:
        raise SchemaTestError(summary, result.stdout[-2000:])
    return summary


def index(db_path: Path | str = config.DB_PATH) -> dict:
    """Build the passage search index from the warehouse and score it on the
    hand-labelled retrieval queries. The app builds the same index when it
    starts; this step proves the new passages index and still find the
    labelled answers. Raises if there is nothing to index."""
    from . import search
    t = time.perf_counter()
    with _locked(_db_lock(db_path)), duckdb.connect(str(db_path), read_only=True) as con:
        passages = search.load_passages(con)
    idx = search.PassageIndex(passages)
    if len(idx) == 0:
        raise RuntimeError("no filing passages to index")
    build_s = time.perf_counter() - t
    out = {"passages": len(idx), "companies": len(set(idx.ticker.tolist())),
           "vocabulary": len(idx.vectorizer.vocabulary_), "seconds": round(build_s, 2)}
    if search.QUERIES_FILE.exists():
        ev = search.evaluate(idx, search.load_queries())
        out["retrieval"] = {"queries": ev["queries"],
                            "hit_at_5": round(ev["unfiltered"]["hit_at_5"], 4),
                            "hit_at_5_company_filter": round(ev["company_filter"]["hit_at_5"], 4)}
    return out


# -- freshness --------------------------------------------------------------
def freshness_report(db_path: Path | str = config.DB_PATH, out_path: Path | None = None) -> dict:
    """Age of every source table (days since its newest row was retrieved, as of
    the compute step's date) against MAX_AGE_DAYS, and the date of the latest
    close per symbol. Stale tables are listed, not raised: the app still works
    on older data, and the footer shows the same ages."""
    with _locked(_db_lock(db_path)), duckdb.connect(str(db_path), read_only=True) as con:
        rows = con.execute("SELECT table_name, row_count, retrieved_at, age_days "
                           "FROM mart.freshness ORDER BY table_name").fetchall()
        closes = con.execute("SELECT symbol, CAST(max(date) AS VARCHAR) FROM raw.prices "
                             "GROUP BY symbol ORDER BY symbol").fetchall()
    tables = []
    for name, count, retrieved, age in rows:
        limit = MAX_AGE_DAYS.get(name)
        tables.append({"table": name, "rows": count, "retrieved_at": retrieved,
                       "age_days": age, "max_age_days": limit,
                       "stale": bool(limit is not None and age is not None and age > limit)})
    report = {"generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "tables": tables, "latest_close": dict(closes),
              "stale": [t["table"] for t in tables if t["stale"]]}
    if out_path is not None:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(report, indent=1) + "\n")
    return report


def format_schema_tests(summary: dict) -> str:
    """One line for the refresh output and the Airflow task log."""
    if not summary["ran"]:
        return f"dbt schema tests: skipped, {summary['reason']}"
    line = (f"dbt schema tests: {summary['tests']} run, {summary['pass']} pass, "
            f"{summary['warn']} warn, {summary['fail']} fail, {summary['error']} error")
    if summary["warned"]:
        line += "; warn-only: " + ", ".join(summary["warned"])
    return line


def format_report(report: dict) -> str:
    lines = [f"{'table':22s} {'rows':>8s}  {'age':>4s}  limit  status"]
    for t in report["tables"]:
        limit = "-" if t["max_age_days"] is None else str(t["max_age_days"])
        lines.append(f"{t['table']:22s} {t['rows']:>8,d}  {t['age_days']:>4}  {limit:>5s}  "
                     f"{'STALE' if t['stale'] else 'ok'}")
    return "\n".join(lines)
