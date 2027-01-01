"""Download public data and write the trimmed extract under data/extract.

Sources (see docs/DATA.md for licences):
  * SEC EDGAR XBRL company facts and submissions, and the ticker-to-CIK map
  * SEC EDGAR Form N-PORT of SPY and QQQ (every holding at each quarter end)
  * US Treasury daily par yield curve (risk-free rate)
  * US Treasury Reporting Rates of Exchange (Fiscal Data API, quarterly)
  * FRED, Federal Reserve Bank of St. Louis (G10 rates, growth, inflation and
    daily exchange rates; needs a key in FRED_API_KEY) and the OECD data API
    (the series FRED's copies of which have stopped; no key)
  * Yahoo Finance public chart endpoint (daily stock and ETF prices)
  * Binance public market data (daily crypto candles)

Full responses go to data/raw (ignored by git). The extract keeps only what the
app uses: annual (10-K) facts for the tags in the concept dictionary, recent
quarterly (10-Q) facts for the concepts trailing twelve-month figures need, a few
submission fields, and daily price rows. Where a company's facts stop at an
earlier 10-Q, the later 10-Qs' own XBRL instances are read from EDGAR Archives
(xbrl_instance.py) and trimmed the same way, and the dictionary's extension tags
(a part of Citigroup's provision for credit losses) are read from the latest
10-K's inline XBRL of each finance filer and, where that 10-K holds them, from
each earlier 10-K until every year the company tags a part of its provision
for is covered. data/extract/manifest.json lists every
extract file with its source URL and retrieval date.

Run:  python -m equity_desk.fetch
      python -m equity_desk.fetch --prices   only the Yahoo prices of every universe
                                             company, SPY and QQQ (cache first)
      python -m equity_desk.fetch --prices --offline   the same from the cache only
                                             (each series cut where its manifest entry says)
      python -m equity_desk.fetch --prices --hold-end  ten years, each series cut at the
                                             last date of the series it replaces
      python -m equity_desk.fetch --retrim   re-trim the company facts and 10-Q
                                             instances from the data/raw cache, no network
      python -m equity_desk.fetch --instances  only the 10-Q XBRL instances where the
                                             company facts stop early (cache first)
      python -m equity_desk.fetch --extensions only the extension tags of the finance
                                             filers' latest 10-Ks (cache first)
      python -m equity_desk.fetch --cover-classes  only the per-class cover-page counts
                                             of the multi-class companies (cache first)
      python -m equity_desk.fetch --segments   only the revenue by segment, product and
                                             geography of every 10-K since 2019 (cache first)
      python -m equity_desk.fetch --exchange-rates  only the Treasury Reporting Rates of
                                             Exchange (cache first)
      python -m equity_desk.fetch --macro      only the G10 rates, growth, inflation and
                                             exchange rates from FRED and the OECD (cache
                                             first; without FRED_API_KEY only the OECD's)
      python -m equity_desk.fetch --fund-holdings  only the N-PORT reports of SPY and QQQ
                                             since 2019 (cache first)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from . import config
from .concepts import ALL_TAGS, EXTENSION_TAGS, PROVISION_PART_TAGS, QUARTERLY_TAGS, TOTAL_PROVISION
from .ingest import Fetched, FetchError, PoliteClient
from . import exchange_rates, macro, nport, segments, share_classes, xbrl_instance

SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
# An older page of a company's filing list, named in the submissions file's filings.files.
SEC_SUBMISSIONS_PAGE = "https://data.sec.gov/submissions/{name}"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
TREASURY = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=10y&interval=1d&events=div|split"
# events=div|split: the same request carries the split and the cash dividend
# events, so the dividends cost no extra request and share the cache and the
# retrieval date of the closes they belong to.
# Yahoo publishes no rate limit for its chart endpoint. The fetch keeps to at
# most 2 requests per second (one every 0.5 s), the same pace as the Treasury
# and Binance downloads, so the 100 companies and two funds take about a minute.
YAHOO_PER_SECOND = 2
# Ten years (range=10y), not five: the valuation backtest regresses each
# case's beta on the 60 monthly returns before its filing date and weights
# debt against the market value of equity on that date, so a 10-K filed in
# 2017 needs closes from 2017 and one filed in 2022 needs them from 2016.
BINANCE = "https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval=1d&limit=1000"

ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT"}
QUARTERLY_FORMS = {"10-Q", "10-Q/A"}
DEI_TAGS = {"EntityCommonStockSharesOutstanding"}
# Fields of each fact the pipeline reads. SEC also sends fy, fp and frame, which
# describe the filing rather than the fact's own period; they are dropped.
FACT_FIELDS = ("start", "end", "val", "accn", "form", "filed")
# Ten fiscal years are kept: enough for three-year growth and the planned
# valuation backtest, and it keeps the committed extract near 10 MB for 100 companies.
EARLIEST_PERIOD_END = "2016-01-01"
# 10-Q facts are kept for the tags of the quarterly concepts (concepts.py) for
# quarters ending from 2021: the first fourth quarter that can be derived is
# fiscal 2021's, so TTM windows run from late 2021 and year-over-year TTM growth
# (eight contiguous quarters) from late 2022, three years of growth history.
# About 8.7 MB of 10-Q facts for 100 companies, against 4.0 MB from 2024.
EARLIEST_QUARTER_END = "2021-01-01"

LICENCES = {
    "sec": "US government public data, free reuse (SEC fair-access policy: at most 10 requests per second)",
    "treasury": "US government public data, free reuse",
    "fred_h10": "Board of Governors of the Federal Reserve System, H.10 (public domain, citation requested), "
                "via FRED under the FRED terms of use (personal, non-commercial use)",
    "fred": "The statistical office or OECD named in data/reference/macro_series.csv (citation required), "
            "via FRED under the FRED terms of use (personal, non-commercial use)",
    "oecd": "OECD data under the OECD terms and conditions (reuse with credit to the OECD)",
    "yahoo": "Unofficial Yahoo Finance endpoint for personal, non-commercial use; cached with retrieval date",
    "binance": "Binance public market data under Binance terms of use, personal non-commercial use",
}


# -- trimming ------------------------------------------------------------
def _keep(f: dict, taxonomy: str, tag: str) -> bool:
    if taxonomy == "dei":
        return f.get("end", "") >= EARLIEST_PERIOD_END
    if f.get("form") in ANNUAL_FORMS:
        return f.get("end", "") >= EARLIEST_PERIOD_END
    return (f.get("form") in QUARTERLY_FORMS and tag in QUARTERLY_TAGS
            and f.get("end", "") >= EARLIEST_QUARTER_END)


def trim_company_facts(raw: dict) -> dict:
    """Keep annual-report facts for dictionary tags (and the tags derivations
    read), and 10-Q facts for the quarterly concepts' tags since
    EARLIEST_QUARTER_END, in the original JSON shape with only the fields the
    pipeline uses."""
    out = {"cik": raw["cik"], "entityName": raw["entityName"], "facts": {}}
    for taxonomy, wanted in (("us-gaap", ALL_TAGS), ("dei", DEI_TAGS)):
        kept = {}
        for tag, body in raw.get("facts", {}).get(taxonomy, {}).items():
            if tag not in wanted:
                continue
            units = {}
            for unit, facts in body.get("units", {}).items():
                rows = [{k: f[k] for k in FACT_FIELDS if k in f} for f in facts
                        if _keep(f, taxonomy, tag)]
                if rows:
                    units[unit] = rows
            if units:
                kept[tag] = {"label": body.get("label"), "units": units}
        out["facts"][taxonomy] = kept
    return out


def trim_submissions(raw: dict, max_filings: int = 40) -> dict:
    recent = raw.get("filings", {}).get("recent", {})
    filings = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in ANNUAL_FORMS and form != "10-Q":
            continue
        filings.append({
            "accessionNumber": recent["accessionNumber"][i],
            "form": form,
            "filingDate": recent["filingDate"][i],
            "reportDate": recent["reportDate"][i],
            "primaryDocument": recent["primaryDocument"][i],
        })
        if len(filings) >= max_filings:
            break
    return {
        "cik": raw["cik"],
        "name": raw["name"],
        "tickers": raw.get("tickers", []),
        "exchanges": raw.get("exchanges", []),
        "sic": raw.get("sic"),
        "sicDescription": raw.get("sicDescription"),
        "fiscalYearEnd": raw.get("fiscalYearEnd"),
        "filings": filings,
    }


def _epoch(iso: str) -> int:
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def yahoo_rows(raw: dict, retrieved_at: str | None = None) -> tuple[list[dict], list[dict]]:
    """Daily rows and split events from a Yahoo chart response.

    A response taken while a session is under way carries a row for that day
    whose "close" is the last trade so far. When `retrieved_at` (the cache's
    retrieval time) falls before the end of the regular session Yahoo names in
    meta.currentTradingPeriod, rows dated from that session's start are left
    out, as the open Binance candle is."""
    result = raw["chart"]["result"][0]
    ts = result.get("timestamp", [])
    regular = result.get("meta", {}).get("currentTradingPeriod", {}).get("regular")
    cutoff = (regular["start"] if retrieved_at and regular and _epoch(retrieved_at) < regular["end"]
              else None)
    quote = result["indicators"]["quote"][0]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose", [None] * len(ts))
    rows = []
    for i, t in enumerate(ts):
        if cutoff is not None and t >= cutoff:
            continue  # the session was still open when the response was taken
        if quote["close"][i] is None:
            continue  # Yahoo leaves holes for halted days; we do not fill them
        rows.append({
            "date": datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"),
            "open": quote["open"][i], "high": quote["high"][i], "low": quote["low"][i],
            "close": quote["close"][i], "adj_close": adj[i], "volume": quote["volume"][i],
        })
    splits = [
        {"date": datetime.fromtimestamp(s["date"], tz=timezone.utc).strftime("%Y-%m-%d"),
         "numerator": s["numerator"], "denominator": s["denominator"]}
        for s in result.get("events", {}).get("splits", {}).values()
    ]
    return rows, sorted(splits, key=lambda s: s["date"])


def yahoo_dividends(raw: dict) -> list[dict]:
    """Cash dividend events of a Yahoo chart response, oldest first: the
    ex-date (UTC date of the event's timestamp, the session's open) and the
    amount per share. Yahoo states each amount on the basis of the closes it
    sends, that is restated for every later split, as the closes are (Apple's
    $0.77 of May 2020 comes as $0.1925 after the 4-for-1 split of August
    2020). An event without a positive amount is left out."""
    events = raw["chart"]["result"][0].get("events", {}).get("dividends", {})
    out = [{"date": datetime.fromtimestamp(d["date"], tz=timezone.utc).strftime("%Y-%m-%d"),
            "amount": d["amount"]}
           for d in events.values() if d.get("amount") is not None and d["amount"] > 0]
    return sorted(out, key=lambda d: d["date"])


def binance_rows(raw: list, now_ms: int | None = None) -> list[dict]:
    """Daily rows from Binance klines. The candle for the current day is still
    open (its close time is in the future), so it is left out."""
    if now_ms is None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    rows = []
    for k in raw:
        if k[6] > now_ms:
            continue
        rows.append({
            "date": datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc).strftime("%Y-%m-%d"),
            "open": float(k[1]), "high": float(k[2]), "low": float(k[3]),
            "close": float(k[4]), "adj_close": float(k[4]), "volume": float(k[5]),
        })
    return rows


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n")


# -- main ----------------------------------------------------------------
# 2017 onwards: the valuation backtest needs the 10-year yield on the filing
# date of every 10-K whose price two years later is stored. Prices start in
# December 2016 and the facts kept start with fiscal 2016, whose 10-Ks were
# filed in 2017. The last year is the year of the run date, so the first
# refresh of a new year fetches that year's curve.
TREASURY_FIRST_YEAR = 2017


def _today() -> date:
    """Today in UTC; a test freezes the clock by replacing this function."""
    return datetime.now(timezone.utc).date()


def treasury_years(as_of: date | str | None = None) -> tuple[int, ...]:
    """The Treasury curve years to fetch: 2017 to the year of `as_of` (the
    DAG's logical date, or today in a plain refresh when not given)."""
    if as_of is None:
        as_of = _today()
    elif isinstance(as_of, str):
        as_of = date.fromisoformat(as_of[:10])
    return tuple(range(TREASURY_FIRST_YEAR, as_of.year + 1))


def sec_client(raw_dir: Path) -> PoliteClient:
    """The SEC client: 8 requests per second at most (the limit is 10)."""
    return PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8)


def _other_client(raw_dir: Path) -> PoliteClient:
    return PoliteClient(raw_dir / "other", "Mozilla/5.0 (equity-desk research script)",
                        max_per_second=2)


def _fetch_treasury_year(client: PoliteClient, year: int, extract_dir: Path,
                         use_cache: bool) -> tuple[Path, str, str] | None:
    """Write one year's curve; None, and no file, when the year has no rows
    yet (on the first days of January the new year's file can be empty)."""
    url = TREASURY.format(year=year)
    got = client.get(url, use_cache)
    # Normalise line endings; keep every column as published.
    rows = [r for r in csv.reader(io.StringIO(got.text())) if r]
    if len(rows) < 2:
        return None
    p = extract_dir / "treasury" / f"yield_curve_{year}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as fh:
        csv.writer(fh).writerows(rows)
    return p, url, got.retrieved_at


def _fetch_treasury_years(client: PoliteClient, years: tuple[int, ...], extract_dir: Path,
                          use_cache: bool) -> tuple[list[dict], dict]:
    """Each year's manifest entry, and which years were asked for and which
    came back without a row."""
    entries, empty = [], []
    for year in years:
        got = _fetch_treasury_year(client, year, extract_dir, use_cache)
        if got is None:
            empty.append(year)
            continue
        entries.append(_entry(extract_dir, *got, "treasury"))
    return entries, {"years": list(years), "empty": empty}


def fetch_treasury(years: tuple[int, ...] | None = None, extract_dir: Path = config.EXTRACT_DIR,
                   raw_dir: Path = config.RAW_DIR, refresh: bool = False,
                   client: PoliteClient | None = None) -> dict:
    """Fetch only the Treasury yield curve CSVs for `years` (default: 2017 to
    this year) and update their entries in the existing manifest and the
    "treasury" part of fetch_stats.json; the SEC and price files are not touched."""
    client = client or _other_client(raw_dir)
    years = treasury_years() if years is None else years
    path = extract_dir / "manifest.json"
    m = json.loads(path.read_text()) if path.exists() else {"files": []}
    files = {f["file"]: f for f in m["files"]}
    entries, stats = _fetch_treasury_years(client, years, extract_dir, not refresh)
    for e in entries:
        files[e["file"]] = e
    m["files"] = sorted(files.values(), key=lambda f: f["file"])
    _write_json(path, m)
    _update_stats(extract_dir, "treasury", stats)
    return m


def _fetch_exchange_rates(client: PoliteClient, extract_dir: Path,
                          use_cache: bool) -> tuple[dict, dict]:
    """Every Treasury Reporting Rate of Exchange since
    exchange_rates.FIRST_RECORD_DATE, all countries, to
    fx/rates_of_exchange.csv: its manifest entry and the download figures."""
    rows, url, retrieved_at = exchange_rates.download(client, use_cache)
    p = extract_dir / exchange_rates.FILE
    exchange_rates.write(p, rows)
    stats = {"rows": len(rows), "first_record_date": min(r["record_date"] for r in rows),
             "last_record_date": max(r["record_date"] for r in rows),
             "amended": sum(r["effective_date"] != r["record_date"] for r in rows)}
    return _entry(extract_dir, p, url, retrieved_at, "treasury"), stats


def fetch_exchange_rates(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                         refresh: bool = False, client: PoliteClient | None = None) -> dict:
    """Only the Treasury exchange rates; their manifest entry is replaced."""
    entry, stats = _fetch_exchange_rates(client or _other_client(raw_dir), extract_dir, not refresh)
    _update_stats(extract_dir, "exchange_rates", stats)
    return merge_manifest(extract_dir, ("fx/",), [entry])


def fetch_macro(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                refresh: bool = False, fred: PoliteClient | None = None,
                oecd: PoliteClient | None = None) -> dict:
    """The macro series of data/reference/macro_series.csv: one file per FRED
    series with every vintage, what FRED says about each, and the OECD's
    series in one file. Without a key FRED is skipped with a message and its
    files and manifest entries stay as they are. Returns the download figures
    written to fetch_stats.json."""
    table = macro.series_table()
    fred = fred or macro.fred_client(raw_dir)
    oecd = oecd or macro.oecd_client(raw_dir)
    entries: list[dict] = []
    started = time.perf_counter()
    stats: dict = {"fred_skipped": fred is None, "fred_series": 0, "fred_rows": 0}
    if fred is None:
        print(macro.SKIPPED)
    else:
        meta = {}
        for s in table:
            if s["provider"] != "FRED":
                continue
            sid = s["series_id"]
            rows, meta[sid], retrieved_at = macro.download_fred(fred, sid, s["frequency"], not refresh)
            p = extract_dir / macro.fred_file(sid)
            macro.write_rows(p, macro.FRED_COLUMNS, rows)
            entries.append(_entry(extract_dir, p, macro.observations_url(sid, s["frequency"]),
                                  retrieved_at, "fred_h10" if s["concept"] == "fx" else "fred"))
            stats["fred_rows"] += len(rows)
        p = extract_dir / macro.META_FILE
        _write_json(p, meta)
        entries.append(_entry(extract_dir, p, macro.FRED + "series",
                              min(m["retrieved_at"] for m in meta.values()), "fred"))
        stats.update(fred_series=len(meta), fred_requests=fred.network_calls,
                     fred_max_requests_in_any_second=fred.max_requests_in_any_second())
    wanted = {s["series_id"] for s in table if s["provider"] == "OECD"}
    rows, retrieved = [], []
    for flow, url in macro.oecd_urls(table).items():
        got = oecd.get(url, not refresh)
        rows += macro.oecd_rows(flow, got.text(), wanted)
        retrieved.append(got.retrieved_at)
    missing = wanted - {r["series_id"] for r in rows}
    if missing:
        raise FetchError(f"the OECD sent no rows for {', '.join(sorted(missing))}")
    p = extract_dir / macro.OECD_FILE
    macro.write_rows(p, macro.OECD_COLUMNS, sorted(rows, key=lambda r: (r["series_id"], r["date"])))
    entries.append(_entry(extract_dir, p, macro.OECD, min(retrieved), "oecd"))
    stats.update(oecd_series=len(wanted), oecd_rows=len(rows), oecd_requests=oecd.network_calls,
                 seconds=round(time.perf_counter() - started, 1))
    _update_stats(extract_dir, "macro", stats)
    merge_manifest(extract_dir, (), entries)
    return stats


# The two scheduled parts. Fundamentals (SEC company facts and submissions)
# change when a company files, so they are fetched weekly; prices and the
# Treasury curve change every trading day, and the quarterly exchange rates
# (one request) can be amended on any day. Each part writes the files it owns
# under extract_dir and returns their manifest entries.
FUNDAMENTALS_PREFIXES = ("sec/",)
MARKET_PREFIXES = ("prices/", "treasury/", "fx/")


def _entry(extract_dir: Path, path: Path, url: str, retrieved_at: str, source: str) -> dict:
    return {"file": str(path.relative_to(extract_dir)), "url": url,
            "retrieved_at": retrieved_at, "licence": LICENCES[source]}


def _fetch_fundamentals(sec: PoliteClient, extract_dir: Path, use_cache: bool) -> tuple[list[dict], dict]:
    entries: list[dict] = []
    started = time.perf_counter()
    tickers = sec.get(SEC_TICKERS, use_cache)
    wanted = set(config.COMPANIES)
    subset = {k: v for k, v in tickers.json().items() if v["ticker"] in wanted}
    p = extract_dir / "sec" / "company_tickers.json"
    _write_json(p, subset)
    entries.append(_entry(extract_dir, p, SEC_TICKERS, tickers.retrieved_at, "sec"))

    for ticker, cik in config.COMPANIES.items():
        url = SEC_FACTS.format(cik=cik)
        got = sec.get(url, use_cache)
        p = extract_dir / "sec" / f"companyfacts_{ticker}.json"
        _write_json(p, trim_company_facts(got.json()))
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "sec"))

        url = SEC_SUBMISSIONS.format(cik=cik)
        got = sec.get(url, use_cache)
        p = extract_dir / "sec" / f"submissions_{ticker}.json"
        _write_json(p, trim_submissions(got.json()))
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "sec"))
    stats = {
        "companies": len(config.COMPANIES),
        "documents": 1 + 2 * len(config.COMPANIES),
        "network_requests": sec.network_calls,
        "seconds": round(time.perf_counter() - started, 1),
        "max_requests_in_any_second": sec.max_requests_in_any_second(),
    }
    return entries, stats


def _filed(sec: PoliteClient, cik: int, accession: str, name: str) -> Fetched:
    """One document of a filing's folder in EDGAR Archives, from the cache when
    it is there, in a refresh too: a filing does not change once it is filed
    (a correction is a filing of its own). About 4,450 of the 5,200 SEC
    documents the extract is made from are of this kind."""
    return sec.get(xbrl_instance.archive_url(cik, accession, name), use_cache=True)


def _fetch_instances(sec: PoliteClient, extract_dir: Path, tickers=None) -> tuple[list[dict], dict]:
    """The fallback of xbrl_instance.py: for each company, the 10-Qs filed
    after the latest filing its company facts hold, read from each filing's
    own XBRL instance in EDGAR Archives and written to
    sec/xbrl10q_<ticker>_<accession>.json. Reads the companyfacts and
    submissions files already in the extract; files of a company that no
    longer needs them are removed."""
    entries: list[dict] = []
    filings: list[str] = []
    for ticker in tickers or config.COMPANIES:
        cik = config.COMPANIES[ticker]
        sub_path = extract_dir / "sec" / f"submissions_{ticker}.json"
        if not sub_path.exists():
            continue                 # no filing list to compare with (a re-trim of a new company)
        facts = json.loads((extract_dir / "sec" / f"companyfacts_{ticker}.json").read_text())
        subs = json.loads(sub_path.read_text())
        wanted = set()
        for f in xbrl_instance.missing_10qs(facts, subs, EARLIEST_QUARTER_END):
            acc = f["accessionNumber"]
            index = _filed(sec, cik, acc, "index.json").json()
            name = xbrl_instance.instance_name(index, f["primaryDocument"])
            if name is None:
                continue
            got = _filed(sec, cik, acc, name)
            url = got.url
            rows = xbrl_instance.parse_instance(got.body, cik, QUARTERLY_TAGS, acc, f["form"],
                                                f["filingDate"])
            p = extract_dir / xbrl_instance.extract_file(ticker, acc)
            _write_json(p, {"cik": cik, "ticker": ticker, "accession": acc, "form": f["form"],
                            "filed": f["filingDate"], "report_date": f["reportDate"],
                            "source_url": url, "facts": rows})
            entries.append(_entry(extract_dir, p, url, got.retrieved_at, "sec"))
            wanted.add(p.name)
            filings.append(f"{ticker} {acc} ({f['reportDate']})")
        for old in xbrl_instance.instance_files(extract_dir, ticker):
            if old.name not in wanted:
                old.unlink()
    return entries, {"filings": filings}


def years_needing_parts(company_facts: dict) -> set[int]:
    """Fiscal years in which the company facts tag a part of the provision for
    credit losses on a full-year 10-K row but no total: the years whose sum
    needs every part, an extension-tagged one included."""
    gaap = company_facts.get("facts", {}).get("us-gaap", {})

    def years(tag):
        return {xbrl_instance.fiscal_year_of(r["end"]) for r in gaap.get(tag, {}).get("units", {}).get("USD", [])
                if r.get("form") in ANNUAL_FORMS and r.get("start")
                and 350 <= xbrl_instance.days(r["start"], r["end"]) <= 380}
    parts = set().union(*(years(t) for t in PROVISION_PART_TAGS if ":" not in t))
    return parts - years(TOTAL_PROVISION)


def all_10ks(sec: PoliteClient, cik: int, use_cache: bool, before: str):
    """Yield each 10-K filed before `before` (a date), newest first, from the
    company's full EDGAR submissions: the recent list, then the older pages it
    names (a frequent filer such as Citigroup files thousands of prospectus
    supplements a year, so its recent list reaches back only a year)."""
    first = sec.get(SEC_SUBMISSIONS.format(cik=cik), use_cache).json()
    pages = [first["filings"]["recent"]] + [None] * len(first["filings"].get("files", []))
    for i, page in enumerate(pages):
        if page is None:
            name = first["filings"]["files"][i - 1]["name"]
            page = sec.get(SEC_SUBMISSIONS_PAGE.format(name=name), use_cache).json()
        rows = sorted((dict(zip(("accessionNumber", "filingDate", "reportDate", "primaryDocument",
                                 "form"), vals))
                       for vals in zip(page["accessionNumber"], page["filingDate"], page["reportDate"],
                                       page["primaryDocument"], page["form"])),
                      key=lambda f: f["filingDate"], reverse=True)
        for f in rows:
            if f["form"] == "10-K" and f["filingDate"] < before:
                yield f


def _read_extensions(sec: PoliteClient, extract_dir: Path, ticker: str, cik: int,
                     tenk: dict) -> tuple[dict, dict | None]:
    """The extension rows of one 10-K's inline XBRL, written to
    sec/xbrl10k_<ticker>_<accession>.json when the document holds any."""
    names = {t.split(":", 1)[1].encode() for t in EXTENSION_TAGS}
    acc = tenk["accessionNumber"]
    got = _filed(sec, cik, acc, tenk["primaryDocument"])
    url = got.url
    rows = (xbrl_instance.parse_inline(got.body, cik, EXTENSION_TAGS, acc, tenk["form"],
                                       tenk["filingDate"])
            if any(n in got.body for n in names) else {})
    if not rows:
        return rows, None
    p = extract_dir / xbrl_instance.extension_file(ticker, acc)
    _write_json(p, {"cik": cik, "ticker": ticker, "accession": acc, "form": tenk["form"],
                    "filed": tenk["filingDate"], "report_date": tenk["reportDate"],
                    "source_url": url, "facts": rows})
    return rows, _entry(extract_dir, p, url, got.retrieved_at, "sec")


def _fetch_extensions(sec: PoliteClient, extract_dir: Path, use_cache: bool,
                      tickers=None) -> tuple[list[dict], dict]:
    """For each finance, insurance and real-estate filer (SIC 6000 to 6799),
    the dictionary's extension tags from the inline XBRL of its latest 10-K
    (xbrl_instance.parse_inline), written to sec/xbrl10k_<ticker>_<accession>.json
    when the document holds any.

    Where the latest 10-K holds them, the earlier 10-Ks are read the same way,
    newest first, until the extension rows cover every fiscal year in which
    the company facts tag a part of the provision but no total (each 10-K
    prints three years, and a year is taken from the newest 10-K that prints
    it, as for every other fact). Citigroup's latest 10-K covers 2023 to 2025;
    its 10-Ks for 2024, 2023, 2022 and 2021 add 2022, 2021, 2020 and 2019.
    Reads the submissions already in the extract; a company's older files
    are removed."""
    entries: list[dict] = []
    filings: list[str] = []
    for ticker in tickers or config.COMPANIES:
        cik = config.COMPANIES[ticker]
        sub_path = extract_dir / "sec" / f"submissions_{ticker}.json"
        if not sub_path.exists():
            continue
        subs = json.loads(sub_path.read_text())
        tenk = xbrl_instance.latest_10k(subs)
        wanted = set()
        if tenk is not None and xbrl_instance.is_finance(subs):
            rows, entry = _read_extensions(sec, extract_dir, ticker, cik, tenk)
            if entry:
                facts = json.loads((extract_dir / "sec" / f"companyfacts_{ticker}.json").read_text())
                needed = years_needing_parts(facts)
                covered = xbrl_instance.extension_years(rows)
                read = [(tenk, rows, entry)]
                for older in all_10ks(sec, cik, use_cache, tenk["filingDate"]):
                    if needed <= covered:
                        break
                    rows, entry = _read_extensions(sec, extract_dir, ticker, cik, older)
                    if not entry:
                        break            # an older 10-K without the tag: nothing further back
                    covered |= xbrl_instance.extension_years(rows)
                    read.append((older, rows, entry))
                for f, rows, entry in read:
                    entries.append(entry)
                    wanted.add(Path(entry["file"]).name)
                    filings.append(f"{ticker} {f['accessionNumber']} ({', '.join(sorted(rows))})")
        for old in xbrl_instance.extension_files(extract_dir, ticker):
            if old.name not in wanted:
                old.unlink()
    return entries, {"filings": filings}


def submission_pages(sec: PoliteClient, cik: int, use_cache: bool) -> list[dict]:
    """Every page of a company's EDGAR submissions: the recent list, then the
    older pages it names (each a dict of parallel lists)."""
    first = sec.get(SEC_SUBMISSIONS.format(cik=cik), use_cache).json()
    pages = [first["filings"]["recent"]]
    for f in first["filings"].get("files", []):
        pages.append(sec.get(SEC_SUBMISSIONS_PAGE.format(name=f["name"]), use_cache).json())
    return pages


def _fetch_cover_classes(sec: PoliteClient, extract_dir: Path, use_cache: bool,
                         tickers=None) -> tuple[list[dict], dict]:
    """For each company with a share-class rule (share_classes.RULES), the
    cover-page count of every class from each 10-K's and 10-Q's own XBRL
    instance since share_classes.FIRST_FILED, written to
    sec/coverclasses_<ticker>.json with each filing's instance URL and
    retrieval date. The manifest entry names the company's EDGAR folder and
    the latest retrieval date."""
    entries: list[dict] = []
    stats = {"companies": 0, "filings": 0, "with_classes": 0, "no_instance": []}
    for ticker in tickers or [t for t in share_classes.RULES if t in config.COMPANIES]:
        cik = config.COMPANIES[ticker]
        filings = []
        for f in share_classes.periodic_filings(submission_pages(sec, cik, use_cache)):
            acc = f["accessionNumber"]
            index = _filed(sec, cik, acc, "index.json").json()
            name = share_classes.instance_name(index, f["primaryDocument"])
            if name is None:
                stats["no_instance"].append(f"{ticker} {acc}")
                continue
            got = _filed(sec, cik, acc, name)
            url = got.url
            parsed = share_classes.parse_classes(got.body, cik)
            filings.append({"accession": acc, "form": f["form"], "filed": f["filingDate"],
                            "report_date": f["reportDate"], "source_url": url,
                            "retrieved_at": got.retrieved_at, **parsed})
            stats["with_classes"] += bool(parsed["classes"])
        p = extract_dir / share_classes.file_name(ticker)
        _write_json(p, {"cik": cik, "ticker": ticker, "basis": share_classes.RULES[ticker].basis,
                        "filings": filings})
        retrieved = max((f["retrieved_at"] for f in filings), default=_today().isoformat())
        entries.append(_entry(extract_dir, p, xbrl_instance.ARCHIVE_DIR.format(cik=cik, acc_nodash="")
                              .rstrip("/") + "/", retrieved, "sec"))
        stats["companies"] += 1
        stats["filings"] += len(filings)
    return entries, stats


def fetch_cover_classes(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                        refresh: bool = False, offline: bool = False) -> dict:
    """Only the per-class cover-page counts; their manifest entries are replaced."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8,
                       retries=0 if offline else 3, session=_NoNetwork() if offline else None)
    entries, stats = _fetch_cover_classes(sec, extract_dir, not refresh)
    _update_stats(extract_dir, "sec_cover_classes", {**stats, "network_requests": sec.network_calls,
                                                     "max_requests_in_any_second":
                                                         sec.max_requests_in_any_second()})
    return merge_manifest(extract_dir, ("sec/" + share_classes.FILE_PREFIX,), entries)


def _fetch_segments(sec: PoliteClient, extract_dir: Path, use_cache: bool,
                    tickers=None) -> tuple[list[dict], dict]:
    """For every company, the revenue facts on the segment, product and
    geography axes and the profit facts on the segment axis of each 10-K's own XBRL instance filed since
    segments.FIRST_FILED, with the member trees of the presentation linkbase
    and the members' labels (segments.py, rules 1 to 3), written to
    sec/segments_<ticker>.json with each filing's URLs and retrieval date.
    The manifest entry names the company's EDGAR folder and the latest
    retrieval date."""
    entries: list[dict] = []
    stats = {"companies": 0, "filings": 0, "with_parts": 0, "no_instance": [],
             "no_linkbase": [], "none": []}
    for ticker in config.COMPANIES if tickers is None else tickers:
        cik = config.COMPANIES[ticker]
        filings = []
        for f in segments.tenk_filings(submission_pages(sec, cik, use_cache)):
            acc = f["accessionNumber"]
            index = _filed(sec, cik, acc, "index.json").json()
            name = share_classes.instance_name(index, f["primaryDocument"])
            if name is None:
                stats["no_instance"].append(f"{ticker} {acc}")
                continue
            got = _filed(sec, cik, acc, name)
            url = got.url
            parsed = segments.parse_filing(got.body, cik)
            roles, labels, link_urls = [], {}, []
            every = parsed["facts"] + parsed["profit_facts"]
            members = {segments.local(x["member"]) for x in every} | {
                segments.local(x["consolidation"]) for x in every if x["consolidation"]}
            for link in segments.linkbase_names(index):
                got_link = _filed(sec, cik, acc, link)
                body = got_link.body
                link_urls.append(got_link.url)
                if not link.endswith("_lab.xml"):
                    roles += segments.parse_roles(body)
                if not link.endswith("_pre.xml"):
                    for k, v in segments.parse_labels(body, members).items():
                        labels.setdefault(k, {}).update(v)
            if not link_urls:
                stats["no_linkbase"].append(f"{ticker} {acc}")
            filings.append({"accession": acc, "form": f["form"], "filed": f["filingDate"],
                            "report_date": f["reportDate"], "source_url": url,
                            "linkbase_urls": link_urls, "retrieved_at": got.retrieved_at,
                            **parsed,
                            "roles": roles, "labels": dict(sorted(labels.items()))})
            stats["with_parts"] += bool(parsed["facts"])
        if not any(f["facts"] for f in filings):
            stats["none"].append(ticker)
        p = extract_dir / segments.file_name(ticker)
        _write_json(p, {"cik": cik, "ticker": ticker, "filings": filings})
        retrieved = max((f["retrieved_at"] for f in filings), default=_today().isoformat())
        entries.append(_entry(extract_dir, p, xbrl_instance.ARCHIVE_DIR.format(cik=cik, acc_nodash="")
                              .rstrip("/") + "/", retrieved, "sec"))
        stats["companies"] += 1
        stats["filings"] += len(filings)
    return entries, stats


def fetch_segments(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                   refresh: bool = False, offline: bool = False, tickers=None) -> dict:
    """Only the segment revenue files; their manifest entries are replaced."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8,
                       retries=0 if offline else 3, session=_NoNetwork() if offline else None)
    entries, stats = _fetch_segments(sec, extract_dir, not refresh, tickers)
    _update_stats(extract_dir, "sec_segments", {**stats, "network_requests": sec.network_calls,
                                                "max_requests_in_any_second":
                                                    sec.max_requests_in_any_second()})
    if tickers:
        return merge_manifest(extract_dir, (), entries)
    return merge_manifest(extract_dir, ("sec/" + segments.FILE_PREFIX,), entries)


def _fetch_fund_holdings(sec: PoliteClient, extract_dir: Path, use_cache: bool) -> tuple[list[dict], dict]:
    """Every N-PORT report of SPY and QQQ with its XML (nport.py): one row per
    report in sec/nport_reports.csv, with the total its HTML exhibit states and
    the exhibit's share counts against the XML's, and one row per holding in
    sec/nport_<fund>.csv. The filing list is read again on a refresh; a filed
    document never changes and comes from the cache."""
    entries: list[dict] = []
    reports: list[dict] = []
    stats: dict = {"reports": {}, "holdings": 0, "with_exhibit": 0, "not_xml": []}
    for fund, cik in nport.FUNDS.items():
        pages = submission_pages(sec, cik, use_cache)
        stats["not_xml"] += [f"{fund} {a} ({d})" for page in pages for form, a, d in zip(
            page["form"], page["accessionNumber"], page["reportDate"]) if form == "NPORT-EX"]
        rows: list[dict] = []
        filings = nport.report_filings(pages)
        for f in filings:
            acc = f["accession"]
            got = _filed(sec, cik, acc, nport.DOCUMENT)
            report, holdings = nport.parse_report(got.body, cik)
            if report["report_date"] != f["report_date"]:
                raise FetchError(f"{fund} {acc}: the XML is for {report['report_date']}, "
                                 f"the filing list says {f['report_date']}")
            exhibit = nport.exhibit_name(_filed(sec, cik, acc, "index.json").json())
            extra = {"stated_total": "", "exhibit_url": "", "scale_lines": ""}
            if exhibit:
                doc = _filed(sec, cik, acc, exhibit)
                total = nport.stated_total(doc.body)
                extra = {"stated_total": "" if total is None else f"{total:.0f}",
                         "exhibit_url": doc.url, **nport.exhibit_scale(doc.body, holdings)}
                stats["with_exhibit"] += 1
            reports.append({"fund": fund, "cik": cik, **f, **report, **extra,
                            "source_url": got.url, "retrieved_at": got.retrieved_at})
            rows += [{"accession": acc, **h} for h in holdings]
        p = extract_dir / nport.holdings_file(fund)
        nport.write_rows(p, nport.HOLDING_COLUMNS, rows)
        entries.append(_entry(extract_dir, p, xbrl_instance.ARCHIVE_DIR.format(cik=cik, acc_nodash="")
                              .rstrip("/") + "/", max(r["retrieved_at"] for r in reports
                                                      if r["fund"] == fund), "sec"))
        stats["reports"][fund] = len(filings)
        stats["holdings"] += len(rows)
    p = extract_dir / nport.REPORTS_FILE
    nport.write_rows(p, nport.REPORT_COLUMNS, reports)
    entries.append(_entry(extract_dir, p, SEC_SUBMISSIONS.format(cik=nport.FUNDS["SPY"]),
                          max(r["retrieved_at"] for r in reports), "sec"))
    return entries, stats


def fetch_fund_holdings(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                        refresh: bool = False, offline: bool = False) -> dict:
    """Only the funds' N-PORT files; their manifest entries are replaced."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8,
                       retries=0 if offline else 3, session=_NoNetwork() if offline else None)
    entries, stats = _fetch_fund_holdings(sec, extract_dir, not refresh)
    _update_stats(extract_dir, "sec_fund_holdings", {**stats, "network_requests": sec.network_calls,
                                                     "max_requests_in_any_second":
                                                         sec.max_requests_in_any_second()})
    return merge_manifest(extract_dir, (nport.PREFIX,), entries)


def fetch_extensions(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                     refresh: bool = False, offline: bool = False) -> dict:
    """Only the 10-K extension tags; their manifest entries are replaced."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8,
                       retries=0 if offline else 3, session=_NoNetwork() if offline else None)
    entries, stats = _fetch_extensions(sec, extract_dir, not refresh)
    _update_stats(extract_dir, "sec_extensions", {**stats, "network_requests": sec.network_calls})
    return merge_manifest(extract_dir, ("sec/" + xbrl_instance.EXT_PREFIX,), entries)


def fetch_instances(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                    refresh: bool = False, offline: bool = False) -> dict:
    """Only the 10-Q instance fallback; its manifest entries are replaced."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8,
                       retries=0 if offline else 3, session=_NoNetwork() if offline else None)
    entries, stats = _fetch_instances(sec, extract_dir)
    _update_stats(extract_dir, "sec_instances", {**stats, "network_requests": sec.network_calls})
    return merge_manifest(extract_dir, ("sec/" + xbrl_instance.FILE_PREFIX,), entries)


def _yahoo_client(raw_dir: Path, offline: bool = False) -> PoliteClient:
    """The Yahoo client: YAHOO_PER_SECOND at most, the same cache as the other
    market sources. Offline it reads only the cache and fails on a missing file."""
    return PoliteClient(raw_dir / "other", "Mozilla/5.0 (equity-desk research script)",
                        max_per_second=YAHOO_PER_SECOND, retries=0 if offline else 3,
                        session=_NoNetwork() if offline else None)


def yahoo_symbols() -> list[str]:
    """Every stock in the universe (fixture companies first) and the two funds."""
    return config.PRICE_STOCKS + config.ETFS


def _last_date(path: Path) -> str | None:
    """Date of the last row of a stored price CSV, or None if there is none."""
    if not path.exists():
        return None
    lines = path.read_text().strip().splitlines()
    return lines[-1].split(",", 1)[0] if len(lines) > 1 else None


def _fetch_yahoo(client: PoliteClient, extract_dir: Path, symbols: list[str],
                 use_cache: bool, hold_end: bool = False) -> tuple[list[dict], dict]:
    """Ten years of daily prices per symbol to prices/{symbol}.csv, split events
    to prices/{symbol}_splits.json, cash dividends to
    prices/{symbol}_dividends.json (yahoo_dividends), and the gap, jump and split checks of
    prices.py counted on each series (they flag, they never change a row).

    With hold_end, each series ends where the one it replaces ended: rows dated
    after the manifest entry's "until" (or, without one, after the last row of
    the stored file) are left out, and the entry records "until". A longer
    history then adds earlier rows without moving the latest close that the
    valuation and its documented figures use; split events after "until" are
    left out too, as the closes kept are on the basis of the response, and so
    are dividends with an ex-date after "until"."""
    import pandas as pd

    from .prices import asset_class, check_series

    manifest_path = extract_dir / "manifest.json"
    listed = ({f["file"]: f for f in json.loads(manifest_path.read_text())["files"]}
              if manifest_path.exists() else {})
    entries: list[dict] = []
    issues: dict[str, int] = {"gap": 0, "jump": 0, "split": 0}
    split_list, cached, rows_written, dividends_written, paying = [], 0, 0, 0, 0
    first = last = None
    started = time.perf_counter()
    for symbol in symbols:
        url = YAHOO.format(symbol=symbol)
        got = client.get(url, use_cache)
        cached += got.from_cache
        rows, splits = yahoo_rows(got.json(), got.retrieved_at)
        dividends = yahoo_dividends(got.json())
        p = extract_dir / "prices" / f"{symbol}.csv"
        until = None
        if hold_end:
            until = listed.get(f"prices/{symbol}.csv", {}).get("until") or _last_date(p)
            if until:
                rows = [r for r in rows if r["date"] <= until]
                splits = [s for s in splits if s["date"] <= until]
                dividends = [d for d in dividends if d["date"] <= until]
        if not rows:
            raise FetchError(f"GET {url}: the response has no daily rows")
        _write_csv(p, rows)
        entry = _entry(extract_dir, p, url, got.retrieved_at, "yahoo")
        if until:
            entry["until"] = until
        entries.append(entry)
        sp = extract_dir / "prices" / f"{symbol}_splits.json"
        if splits:
            _write_json(sp, splits)
            sentry = _entry(extract_dir, sp, url, got.retrieved_at, "yahoo")
            if until:
                sentry["until"] = until
            entries.append(sentry)
            split_list += [f"{symbol} {s['numerator'] / s['denominator']:g}-for-1 on {s['date']}"
                           for s in splits]
        elif sp.exists():
            sp.unlink()
        dp = extract_dir / "prices" / f"{symbol}_dividends.json"
        if dividends:
            _write_json(dp, dividends)
            dentry = _entry(extract_dir, dp, url, got.retrieved_at, "yahoo")
            if until:
                dentry["until"] = until
            entries.append(dentry)
            dividends_written += len(dividends)
            paying += 1
        elif dp.exists():
            dp.unlink()
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        df.insert(0, "symbol", symbol)
        df["asset_class"] = asset_class(symbol)
        for issue in check_series(df, splits):
            issues[issue.kind] += 1
        rows_written += len(rows)
        first = min(first or rows[0]["date"], rows[0]["date"])
        last = max(last or rows[-1]["date"], rows[-1]["date"])
    stats = {
        "symbols": len(symbols),
        "from_cache": cached,
        "network_requests": client.network_calls,
        "seconds": round(time.perf_counter() - started, 1),
        "max_requests_per_second": YAHOO_PER_SECOND,
        "max_requests_in_any_second": client.max_requests_in_any_second(),
        "rows": rows_written,
        "first_date": first,
        "last_date": last,
        "issues": issues,
        "splits": split_list,
        "dividends": dividends_written,
        "symbols_paying": paying,
    }
    return entries, stats


def _fetch_market(other: PoliteClient, extract_dir: Path, years: tuple[int, ...],
                  use_cache: bool, yahoo: PoliteClient) -> tuple[list[dict], dict, dict, dict]:
    entries, treasury = _fetch_treasury_years(other, years, extract_dir, use_cache)
    rates, rate_stats = _fetch_exchange_rates(other, extract_dir, use_cache)
    entries.append(rates)

    yahoo_entries, stats = _fetch_yahoo(yahoo, extract_dir, yahoo_symbols(), use_cache)
    entries += yahoo_entries

    for symbol in config.CRYPTO:
        url = BINANCE.format(symbol=symbol)
        got = other.get(url, use_cache)
        p = extract_dir / "prices" / f"{symbol}.csv"
        _write_csv(p, binance_rows(got.json()))
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "binance"))
    return entries, stats, treasury, rate_stats


def _update_stats(extract_dir: Path, key: str, stats: dict) -> None:
    """Write one part's download figures to fetch_stats.json, keeping the others."""
    path = extract_dir / "fetch_stats.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    _write_json(path, {**old, key: stats})


def fetch_prices(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                 refresh: bool = False, offline: bool = False,
                 client: PoliteClient | None = None, hold_end: bool = False) -> dict:
    """Fetch only the Yahoo stock and ETF prices (every universe company, SPY and
    QQQ), update their manifest entries and the "yahoo" part of fetch_stats.json.
    Offline, every response must already be in the data/raw cache, and each
    series is cut at its manifest entry's "until" date as when it was written
    (see _fetch_yahoo), so an offline run rebuilds the committed files."""
    client = client or _yahoo_client(raw_dir, offline)
    entries, stats = _fetch_yahoo(client, extract_dir, yahoo_symbols(), not refresh,
                                  hold_end=hold_end or offline)
    _update_stats(extract_dir, "yahoo", stats)
    # prices/peers/ held one year of prices for 22 peers before every company
    # had its own history; those entries go.
    return merge_manifest(extract_dir, ("prices/peers/",), entries)


def _macro_entries(extract_dir: Path) -> list[dict]:
    """The manifest entries of the macro files, which fetch_macro alone replaces."""
    path = extract_dir / "manifest.json"
    old = json.loads(path.read_text())["files"] if path.exists() else []
    return [f for f in old if f["file"].startswith(macro.PREFIX)]


def _write_manifest(extract_dir: Path, entries: list[dict]) -> dict:
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "files": sorted(entries, key=lambda m: m["file"])}
    _write_json(extract_dir / "manifest.json", out)
    return out


def merge_manifest(extract_dir: Path, prefixes: tuple[str, ...], entries: list[dict]) -> dict:
    """Replace the manifest entries under `prefixes`, and any entry for a file
    in `entries`, with `entries` and keep the rest, so a prices run does not
    drop the SEC files and the other way round."""
    path = extract_dir / "manifest.json"
    old = json.loads(path.read_text())["files"] if path.exists() else []
    new = {e["file"] for e in entries}
    kept = [f for f in old if not f["file"].startswith(prefixes) and f["file"] not in new]
    return _write_manifest(extract_dir, kept + entries)


def fetch_fundamentals(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                       refresh: bool = False, sec: PoliteClient | None = None) -> dict:
    """The weekly part: SEC ticker map, company facts and submissions."""
    sec = sec or sec_client(raw_dir)
    entries, stats = _fetch_fundamentals(sec, extract_dir, not refresh)
    more, inst = _fetch_instances(sec, extract_dir)
    ext, ext_stats = _fetch_extensions(sec, extract_dir, not refresh)
    cov, cov_stats = _fetch_cover_classes(sec, extract_dir, not refresh)
    seg, seg_stats = _fetch_segments(sec, extract_dir, not refresh)
    fund, fund_stats = _fetch_fund_holdings(sec, extract_dir, not refresh)
    _update_stats(extract_dir, "sec", stats)
    _update_stats(extract_dir, "sec_instances", inst)
    _update_stats(extract_dir, "sec_extensions", ext_stats)
    _update_stats(extract_dir, "sec_cover_classes", cov_stats)
    _update_stats(extract_dir, "sec_segments", seg_stats)
    _update_stats(extract_dir, "sec_fund_holdings", fund_stats)
    return merge_manifest(extract_dir, FUNDAMENTALS_PREFIXES, entries + more + ext + cov + seg + fund)


class _NoNetwork:
    """A session that refuses every request: a re-trim reads only the cache."""

    def get(self, url, headers=None, timeout=None):
        raise RuntimeError(f"not in the data/raw cache: {url}")


def retrim_company_facts(extract_dir: Path = config.EXTRACT_DIR,
                         raw_dir: Path = config.RAW_DIR) -> list[str]:
    """Write every companyfacts_*.json of the extract again from the full
    responses cached in data/raw, with the dictionary's current tags, then the
    10-Q instance files the same way. Nothing is downloaded (a missing cache
    file is an error); the submissions are left as they are, and the manifest
    changes only by the instance files: the source files and their retrieval
    dates do not change, only what is kept from them."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, retries=0, session=_NoNetwork())
    written = []
    for ticker, cik in config.COMPANIES.items():
        got = sec.get(SEC_FACTS.format(cik=cik), use_cache=True)
        _write_json(extract_dir / "sec" / f"companyfacts_{ticker}.json", trim_company_facts(got.json()))
        written.append(ticker)
    entries, _ = _fetch_instances(sec, extract_dir)
    ext, _ = _fetch_extensions(sec, extract_dir, use_cache=True)
    cov, _ = _fetch_cover_classes(sec, extract_dir, use_cache=True)
    # The segment files already in the extract, rewritten from the cache.
    have = [t for t in config.COMPANIES if (extract_dir / segments.file_name(t)).exists()]
    seg, _ = _fetch_segments(sec, extract_dir, use_cache=True, tickers=have)
    merge_manifest(extract_dir, ("sec/" + xbrl_instance.FILE_PREFIX, "sec/" + xbrl_instance.EXT_PREFIX,
                                 "sec/" + share_classes.FILE_PREFIX, "sec/" + segments.FILE_PREFIX),
                   entries + ext + cov + seg)
    return written


def fetch_market(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                 years: tuple[int, ...] | None = None, refresh: bool = False,
                 other: PoliteClient | None = None, yahoo: PoliteClient | None = None) -> dict:
    """The daily part: Treasury yield curves (`years`, default 2017 to this
    year), Treasury exchange rates, stock, ETF and crypto prices."""
    years = treasury_years() if years is None else years
    entries, stats, treasury, rates = _fetch_market(
        other or _other_client(raw_dir), extract_dir, years, not refresh,
        yahoo or _yahoo_client(raw_dir))
    _update_stats(extract_dir, "yahoo", stats)
    _update_stats(extract_dir, "treasury", treasury)
    _update_stats(extract_dir, "exchange_rates", rates)
    return merge_manifest(extract_dir, MARKET_PREFIXES, entries)


def fetch_all(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
              years: tuple[int, ...] | None = None, refresh: bool = False,
              sec: PoliteClient | None = None, other: PoliteClient | None = None,
              yahoo: PoliteClient | None = None) -> dict:
    """Both parts; writes a new manifest with exactly the files fetched, and
    the macro files already there (fetch_macro replaces those).
    `years` are the Treasury curve years, by default 2017 to this year."""
    years = treasury_years() if years is None else years
    sec = sec or sec_client(raw_dir)
    use_cache = not refresh
    entries, stats = _fetch_fundamentals(sec, extract_dir, use_cache)
    more, inst = _fetch_instances(sec, extract_dir)
    ext, ext_stats = _fetch_extensions(sec, extract_dir, use_cache)
    cov, cov_stats = _fetch_cover_classes(sec, extract_dir, use_cache)
    seg, seg_stats = _fetch_segments(sec, extract_dir, use_cache)
    fund, fund_stats = _fetch_fund_holdings(sec, extract_dir, use_cache)
    entries += more + ext + cov + seg + fund
    market, yahoo, treasury, rates = _fetch_market(
        other or _other_client(raw_dir), extract_dir, years, use_cache,
        yahoo or _yahoo_client(raw_dir))
    path = extract_dir / "fetch_stats.json"
    kept = json.loads(path.read_text()).get("macro") if path.exists() else None
    _write_json(path, {**({"macro": kept} if kept else {}), "sec": stats, "sec_instances": inst,
                                                   "sec_extensions": ext_stats,
                                                   "sec_cover_classes": cov_stats,
                                                   "sec_segments": seg_stats,
                                                   "sec_fund_holdings": fund_stats, "yahoo": yahoo,
                                                   "treasury": treasury, "exchange_rates": rates})
    return _write_manifest(extract_dir, entries + market + _macro_entries(extract_dir))


def format_macro(s: dict) -> str:
    fred = ("FRED: skipped" if s["fred_skipped"] else
            f"FRED: {s['fred_series']} series, {s['fred_rows']:,} values with their vintage dates, "
            f"{s['fred_requests']} network requests, at most "
            f"{s['fred_max_requests_in_any_second']} in any one second")
    return (f"{fred}; OECD: {s['oecd_series']} series, {s['oecd_rows']:,} values, "
            f"{s['oecd_requests']} network requests")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true",
                    help="download every list, fact file, price and yield again; filed "
                         "documents, which do not change, still come from the raw cache")
    ap.add_argument("--treasury-only", action="store_true",
                    help="fetch only the Treasury yield curves and update their manifest entries")
    ap.add_argument("--retrim", action="store_true",
                    help="re-trim the company facts from the data/raw cache without network")
    ap.add_argument("--prices", action="store_true",
                    help="fetch only the Yahoo stock and ETF prices (every universe company, SPY, QQQ)")
    ap.add_argument("--instances", action="store_true",
                    help="fetch only the 10-Q XBRL instances where the company facts stop early")
    ap.add_argument("--extensions", action="store_true",
                    help="fetch only the extension tags of the finance filers' latest 10-Ks")
    ap.add_argument("--cover-classes", action="store_true",
                    help="fetch only the per-class cover-page share counts of the multi-class "
                         "companies (cache first)")
    ap.add_argument("--segments", nargs="*", metavar="TICKER",
                    help="fetch only the revenue by segment, product and geography of each "
                         "10-K since 2019 (cache first); optionally only these tickers")
    ap.add_argument("--exchange-rates", action="store_true",
                    help="fetch only the Treasury Reporting Rates of Exchange (cache first)")
    ap.add_argument("--macro", action="store_true",
                    help="fetch only the G10 rates, growth, inflation and exchange rates from FRED "
                         "(key in FRED_API_KEY; skipped without one) and the OECD (cache first)")
    ap.add_argument("--fund-holdings", action="store_true",
                    help="fetch only the N-PORT reports of SPY and QQQ since 2019 (cache first)")
    ap.add_argument("--hold-end", action="store_true",
                    help="with --prices: end each series on the last date of the series it replaces")
    ap.add_argument("--offline", action="store_true",
                    help="with --prices, --instances, --extensions, --cover-classes, --segments or "
                         "--fund-holdings: "
                         "read every response from "
                         "the data/raw cache, no network")
    args = ap.parse_args(argv)
    if args.prices:
        fetch_prices(refresh=args.refresh, offline=args.offline, hold_end=args.hold_end)
        y = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["yahoo"]
        print(f"Yahoo: {y['symbols']} symbols, {y['rows']:,} daily rows {y['first_date']} to "
              f"{y['last_date']}; {y['from_cache']} from the cache, {y['network_requests']} network "
              f"requests in {y['seconds']} s, at most {y['max_requests_in_any_second']} in any one "
              f"second (limit {y['max_requests_per_second']})")
        print(f"  checks: {y['issues']['gap']} gaps, {y['issues']['jump']} jumps, "
              f"{y['issues']['split']} splits ({'; '.join(y['splits']) or 'none'})")
        print(f"  dividends: {y['dividends']} cash dividends of {y['symbols_paying']} symbols")
        return
    if args.instances:
        fetch_instances(refresh=args.refresh, offline=args.offline)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec_instances"]
        print(f"10-Q XBRL instances: {len(s['filings'])} filings ({'; '.join(s['filings']) or 'none'}), "
              f"{s['network_requests']} network requests")
        return
    if args.cover_classes:
        fetch_cover_classes(refresh=args.refresh, offline=args.offline)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec_cover_classes"]
        print(f"cover-page classes: {s['companies']} companies, {s['filings']} filings, "
              f"{s['with_classes']} with per-class counts, {len(s['no_instance'])} without an "
              f"instance; {s['network_requests']} network requests, at most "
              f"{s['max_requests_in_any_second']} in any one second (SEC limit: 10)")
        return
    if args.segments is not None:
        fetch_segments(refresh=args.refresh, offline=args.offline, tickers=args.segments or None)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec_segments"]
        print(f"segment revenue: {s['companies']} companies, {s['filings']} 10-Ks, "
              f"{s['with_parts']} with revenue on a segment, product or geography axis; "
              f"none for {', '.join(s['none']) or 'no company'}; {s['network_requests']} network "
              f"requests, at most {s['max_requests_in_any_second']} in any one second (SEC limit: 10)")
        return
    if args.fund_holdings:
        fetch_fund_holdings(refresh=args.refresh, offline=args.offline)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec_fund_holdings"]
        print("N-PORT: " + ", ".join(f"{n} reports of {f}" for f, n in s["reports"].items())
              + f", {s['holdings']:,} holdings, {s['with_exhibit']} reports with an exhibit that states a "
              f"total; not read, no XML: {'; '.join(s['not_xml']) or 'none'}; {s['network_requests']} "
              f"network requests, at most {s['max_requests_in_any_second']} in any one second (SEC limit: 10)")
        return
    if args.exchange_rates:
        fetch_exchange_rates(refresh=args.refresh)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["exchange_rates"]
        print(f"Treasury Reporting Rates of Exchange: {s['rows']:,} rows, quarter ends "
              f"{s['first_record_date']} to {s['last_record_date']}, {s['amended']} of them amendments")
        return
    if args.macro:
        print(format_macro(fetch_macro(refresh=args.refresh)))
        return
    if args.extensions:
        fetch_extensions(refresh=args.refresh, offline=args.offline)
        s = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec_extensions"]
        print(f"10-K extension tags: {len(s['filings'])} filings ({'; '.join(s['filings']) or 'none'}), "
              f"{s['network_requests']} network requests")
        return
    if args.retrim:
        done = retrim_company_facts()
        print(f"re-trimmed {len(done)} company facts files from {config.RAW_DIR / 'sec'}, no network")
        return
    if args.treasury_only:
        fetch_treasury(refresh=args.refresh)
        t = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["treasury"]
        print(f"Treasury yield curves {t['years'][0]} to {t['years'][-1]} written to "
              f"{config.EXTRACT_DIR / 'treasury'}"
              + (f"; no rows yet for {', '.join(map(str, t['empty']))}" if t["empty"] else ""))
        return
    m = fetch_all(refresh=args.refresh)
    print(format_macro(fetch_macro(refresh=args.refresh)))
    print(f"wrote {len(m['files'])} extract files to {config.EXTRACT_DIR}")
    stats = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec"]
    print(f"SEC: {stats['documents']} documents for {stats['companies']} companies, "
          f"{stats['network_requests']} network requests in {stats['seconds']} s, "
          f"at most {stats['max_requests_in_any_second']} in any one second (SEC limit: 10)")


if __name__ == "__main__":
    main()
