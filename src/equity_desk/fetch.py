"""Download public data and write the trimmed extract under data/extract.

Sources (see docs/DATA.md for licences):
  * SEC EDGAR XBRL company facts and submissions, and the ticker-to-CIK map
  * US Treasury daily par yield curve (risk-free rate)
  * Yahoo Finance public chart endpoint (daily stock and ETF prices)
  * Binance public market data (daily crypto candles)

Full responses go to data/raw (ignored by git). The extract keeps only what the
app uses: annual (10-K) facts for the tags in the concept dictionary, recent
quarterly (10-Q) facts for the concepts trailing twelve-month figures need, a few
submission fields, and daily price rows. data/extract/manifest.json lists every
extract file with its source URL and retrieval date.

Run:  python -m equity_desk.fetch
      python -m equity_desk.fetch --retrim   re-trim the company facts from the
                                             data/raw cache, no network
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .concepts import ALL_TAGS, QUARTERLY_TAGS
from .ingest import PoliteClient

SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
TREASURY = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5y&interval=1d&events=split"
# One year is enough for the latest close a peer multiple needs.
YAHOO_1Y = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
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
# 10-Q facts are kept for the tags of the quarterly concepts (concepts.py) from
# 2024: enough for two trailing twelve-month windows (this one and a year
# earlier, for TTM growth) and the three quarters each fourth quarter is
# derived from, at about 3.8 MB for 100 companies.
EARLIEST_QUARTER_END = "2024-01-01"

LICENCES = {
    "sec": "US government public data, free reuse (SEC fair-access policy: at most 10 requests per second)",
    "treasury": "US government public data, free reuse",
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


def yahoo_rows(raw: dict) -> tuple[list[dict], list[dict]]:
    """Daily rows and split events from a Yahoo chart response."""
    result = raw["chart"]["result"][0]
    ts = result.get("timestamp", [])
    quote = result["indicators"]["quote"][0]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose", [None] * len(ts))
    rows = []
    for i, t in enumerate(ts):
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
# 2019 onwards: the valuation backtest needs the 10-year yield on the filing
# date of every 10-K whose price two years later is stored (prices start late 2021).
TREASURY_YEARS = tuple(range(2019, 2027))


def _other_client(raw_dir: Path) -> PoliteClient:
    return PoliteClient(raw_dir / "other", "Mozilla/5.0 (equity-desk research script)",
                        max_per_second=2)


def _fetch_treasury_year(client: PoliteClient, year: int, extract_dir: Path,
                         use_cache: bool) -> tuple[Path, str, str]:
    url = TREASURY.format(year=year)
    got = client.get(url, use_cache)
    p = extract_dir / "treasury" / f"yield_curve_{year}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    # Normalise line endings; keep every column as published.
    rows = list(csv.reader(io.StringIO(got.text())))
    with p.open("w", newline="") as fh:
        csv.writer(fh).writerows(rows)
    return p, url, got.retrieved_at


def fetch_treasury(years: tuple[int, ...] = TREASURY_YEARS, extract_dir: Path = config.EXTRACT_DIR,
                   raw_dir: Path = config.RAW_DIR, refresh: bool = False,
                   client: PoliteClient | None = None) -> dict:
    """Fetch only the Treasury yield curve CSVs for `years` and update their
    entries in the existing manifest; the SEC and price files are not touched."""
    client = client or _other_client(raw_dir)
    path = extract_dir / "manifest.json"
    m = json.loads(path.read_text()) if path.exists() else {"files": []}
    files = {f["file"]: f for f in m["files"]}
    for year in years:
        p, url, retrieved_at = _fetch_treasury_year(client, year, extract_dir, not refresh)
        name = str(p.relative_to(extract_dir))
        files[name] = {"file": name, "url": url, "retrieved_at": retrieved_at,
                       "licence": LICENCES["treasury"]}
    m["files"] = sorted(files.values(), key=lambda f: f["file"])
    _write_json(path, m)
    return m


# The two scheduled parts. Fundamentals (SEC company facts and submissions)
# change when a company files, so they are fetched weekly; prices and the
# Treasury curve change every trading day. Each part writes the files it owns
# under extract_dir and returns their manifest entries.
FUNDAMENTALS_PREFIXES = ("sec/",)
MARKET_PREFIXES = ("prices/", "treasury/")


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


def _fetch_market(other: PoliteClient, extract_dir: Path, treasury_years: tuple[int, ...],
                  use_cache: bool) -> list[dict]:
    entries: list[dict] = []
    for year in treasury_years:
        p, url, retrieved_at = _fetch_treasury_year(other, year, extract_dir, use_cache)
        entries.append(_entry(extract_dir, p, url, retrieved_at, "treasury"))

    for symbol in config.PRICE_STOCKS + config.ETFS:
        url = YAHOO.format(symbol=symbol)
        got = other.get(url, use_cache)
        rows, splits = yahoo_rows(got.json())
        p = extract_dir / "prices" / f"{symbol}.csv"
        _write_csv(p, rows)
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "yahoo"))
        if splits:
            sp = extract_dir / "prices" / f"{symbol}_splits.json"
            _write_json(sp, splits)
            entries.append(_entry(extract_dir, sp, url, got.retrieved_at, "yahoo"))

    entries += _fetch_peer_prices(other, extract_dir, use_cache)

    for symbol in config.CRYPTO:
        url = BINANCE.format(symbol=symbol)
        got = other.get(url, use_cache)
        p = extract_dir / "prices" / f"{symbol}.csv"
        _write_csv(p, binance_rows(got.json()))
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "binance"))
    return entries


def _fetch_peer_prices(other: PoliteClient, extract_dir: Path, use_cache: bool) -> list[dict]:
    """One year of daily prices for config.PEER_PRICE_STOCKS, in prices/peers/."""
    entries = []
    for symbol in config.PEER_PRICE_STOCKS:
        url = YAHOO_1Y.format(symbol=symbol)
        got = other.get(url, use_cache)
        rows, _ = yahoo_rows(got.json())
        p = extract_dir / "prices" / "peers" / f"{symbol}.csv"
        _write_csv(p, rows)
        entries.append(_entry(extract_dir, p, url, got.retrieved_at, "yahoo"))
    return entries


def fetch_peer_prices(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                      refresh: bool = False) -> dict:
    """Fetch only the peers' prices and update their manifest entries."""
    entries = _fetch_peer_prices(_other_client(raw_dir), extract_dir, not refresh)
    return merge_manifest(extract_dir, ("prices/peers/",), entries)


def _write_manifest(extract_dir: Path, entries: list[dict]) -> dict:
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "files": sorted(entries, key=lambda m: m["file"])}
    _write_json(extract_dir / "manifest.json", out)
    return out


def merge_manifest(extract_dir: Path, prefixes: tuple[str, ...], entries: list[dict]) -> dict:
    """Replace the manifest entries under `prefixes` with `entries` and keep the
    rest, so a prices run does not drop the SEC files and the other way round."""
    path = extract_dir / "manifest.json"
    old = json.loads(path.read_text())["files"] if path.exists() else []
    kept = [f for f in old if not f["file"].startswith(prefixes)]
    return _write_manifest(extract_dir, kept + entries)


def fetch_fundamentals(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                       refresh: bool = False) -> dict:
    """The weekly part: SEC ticker map, company facts and submissions."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8)
    entries, stats = _fetch_fundamentals(sec, extract_dir, not refresh)
    _write_json(extract_dir / "fetch_stats.json", {"sec": stats})
    return merge_manifest(extract_dir, FUNDAMENTALS_PREFIXES, entries)


class _NoNetwork:
    """A session that refuses every request: a re-trim reads only the cache."""

    def get(self, url, headers=None, timeout=None):
        raise RuntimeError(f"not in the data/raw cache: {url}")


def retrim_company_facts(extract_dir: Path = config.EXTRACT_DIR,
                         raw_dir: Path = config.RAW_DIR) -> list[str]:
    """Write every companyfacts_*.json of the extract again from the full
    responses cached in data/raw, with the dictionary's current tags. Nothing
    is downloaded (a missing cache file is an error), and the manifest, the
    submissions and fetch_stats.json are left as they are: the source files
    and their retrieval dates do not change, only what is kept from them."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, retries=0, session=_NoNetwork())
    written = []
    for ticker, cik in config.COMPANIES.items():
        got = sec.get(SEC_FACTS.format(cik=cik), use_cache=True)
        _write_json(extract_dir / "sec" / f"companyfacts_{ticker}.json", trim_company_facts(got.json()))
        written.append(ticker)
    return written


def fetch_market(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
                 treasury_years: tuple[int, ...] = TREASURY_YEARS, refresh: bool = False) -> dict:
    """The daily part: Treasury yield curves, stock, ETF and crypto prices."""
    entries = _fetch_market(_other_client(raw_dir), extract_dir, treasury_years, not refresh)
    return merge_manifest(extract_dir, MARKET_PREFIXES, entries)


def fetch_all(extract_dir: Path = config.EXTRACT_DIR, raw_dir: Path = config.RAW_DIR,
              treasury_years: tuple[int, ...] = TREASURY_YEARS, refresh: bool = False) -> dict:
    """Both parts; writes a new manifest with exactly the files fetched."""
    sec = PoliteClient(raw_dir / "sec", config.SEC_USER_AGENT, max_per_second=8)
    use_cache = not refresh
    entries, stats = _fetch_fundamentals(sec, extract_dir, use_cache)
    entries += _fetch_market(_other_client(raw_dir), extract_dir, treasury_years, use_cache)
    _write_json(extract_dir / "fetch_stats.json", {"sec": stats})
    return _write_manifest(extract_dir, entries)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true",
                    help="ignore the raw cache and download everything again")
    ap.add_argument("--treasury-only", action="store_true",
                    help="fetch only the Treasury yield curves and update their manifest entries")
    ap.add_argument("--retrim", action="store_true",
                    help="re-trim the company facts from the data/raw cache without network")
    ap.add_argument("--peer-prices", action="store_true",
                    help="fetch only the peers' prices (config.PEER_PRICE_STOCKS)")
    args = ap.parse_args(argv)
    if args.peer_prices:
        fetch_peer_prices(refresh=args.refresh)
        print(f"wrote {len(config.PEER_PRICE_STOCKS)} peer price files to "
              f"{config.EXTRACT_DIR / 'prices' / 'peers'}")
        return
    if args.retrim:
        done = retrim_company_facts()
        print(f"re-trimmed {len(done)} company facts files from {config.RAW_DIR / 'sec'}, no network")
        return
    if args.treasury_only:
        m = fetch_treasury(refresh=args.refresh)
        print(f"wrote {len(TREASURY_YEARS)} Treasury yield curve files to {config.EXTRACT_DIR / 'treasury'}")
        return
    m = fetch_all(refresh=args.refresh)
    print(f"wrote {len(m['files'])} extract files to {config.EXTRACT_DIR}")
    stats = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["sec"]
    print(f"SEC: {stats['documents']} documents for {stats['companies']} companies, "
          f"{stats['network_requests']} network requests in {stats['seconds']} s, "
          f"at most {stats['max_requests_in_any_second']} in any one second (SEC limit: 10)")


if __name__ == "__main__":
    main()
