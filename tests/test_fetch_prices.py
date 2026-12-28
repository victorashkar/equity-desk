"""Ten years of daily prices for every company in the universe: the fetch
(rate, cache, offline, holding each series' end date), the files it wrote, and three new companies' closes, a
split and the resulting P/E checked by hand against the raw price files.

The Yahoo responses in the first tests are small made-up dictionaries in the
shape of the chart endpoint (labelled as such); everything after them reads
the committed extract."""

import csv
import json

import pytest

from equity_desk import config, fetch
from equity_desk.fetch import YAHOO, YAHOO_PER_SECOND, yahoo_rows
from equity_desk.ingest import FetchError, PoliteClient


def toy_chart(closes, start=1704205800, splits=None, regular=None, dividends=None):
    """Made-up chart response: one row a day from 2024-01-02 14:30 UTC."""
    ts = [start + 86400 * i for i in range(len(closes))]
    meta = {"currentTradingPeriod": {"regular": regular}} if regular else {}
    return {"chart": {"result": [{
        "meta": meta, "timestamp": ts,
        "indicators": {"quote": [{"open": closes, "high": closes, "low": closes, "close": closes,
                                  "volume": [100] * len(closes)}],
                       "adjclose": [{"adjclose": closes}]},
        "events": {"splits": splits or {}, **({"dividends": dividends} if dividends else {})},
    }]}}


class FakeClock:
    """Time that only moves when the client sleeps, so the rate is exact."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Resp:
    status_code = 200

    def __init__(self, body):
        self.content = json.dumps(body).encode()


class Session:
    def __init__(self, bodies):
        self.bodies, self.urls = bodies, []

    def get(self, url, headers, timeout):
        self.urls.append(url)
        return Resp(self.bodies[url])


SYMBOLS = ["AAA", "BBB", "CCC", "DDD", "EEE"]


def test_fetch_keeps_the_rate_then_runs_offline_from_the_cache(tmp_path):
    bodies = {YAHOO.format(symbol=s): toy_chart([10.0 + i, 11.0 + i]) for i, s in enumerate(SYMBOLS)}
    bodies[YAHOO.format(symbol="CCC")] = toy_chart(
        [30.0, 10.1], splits={"1": {"date": 1704292200, "numerator": 3, "denominator": 1}})
    # BBB pays $0.25 going ex on its second day, 2024-01-03.
    bodies[YAHOO.format(symbol="BBB")] = toy_chart(
        [11.0, 12.0], dividends={"1704292200": {"date": 1704292200, "amount": 0.25}})
    clock, session = FakeClock(), Session(bodies)
    online = PoliteClient(tmp_path / "raw" / "other", "test", max_per_second=YAHOO_PER_SECOND,
                          session=session, clock=clock, sleep=clock.sleep)
    first = tmp_path / "first"
    entries, stats = fetch._fetch_yahoo(online, first, SYMBOLS, use_cache=True)

    # Five requests at most 2 per second: 0, 0.5, 1.0, 1.5, 2.0 s.
    assert session.urls == [YAHOO.format(symbol=s) for s in SYMBOLS]
    assert stats["network_requests"] == 5 and stats["from_cache"] == 0
    assert stats["max_requests_in_any_second"] == 2 == stats["max_requests_per_second"]
    assert clock.t == pytest.approx(2.0)
    # CCC's close falls from 30 to 10.1 on its 3-for-1 split day: flagged as a
    # split whose close is not adjusted, not as a jump, and its split file written.
    assert stats["issues"] == {"gap": 0, "jump": 0, "split": 1}
    assert stats["splits"] == ["CCC 3-for-1 on 2024-01-03"]
    assert {e["file"] for e in entries} == ({f"prices/{s}.csv" for s in SYMBOLS}
                                            | {"prices/CCC_splits.json", "prices/BBB_dividends.json"})
    assert json.loads((first / "prices" / "BBB_dividends.json").read_text()) == [
        {"amount": 0.25, "date": "2024-01-03"}]
    assert (stats["dividends"], stats["symbols_paying"]) == (1, 1)
    assert all(e["url"] == YAHOO.format(symbol=e["file"][7:10]) and e["retrieved_at"] for e in entries)

    # Offline: the session refuses every request, so all must come from the cache.
    offline = fetch._yahoo_client(tmp_path / "raw", offline=True)
    second = tmp_path / "second"
    entries2, stats2 = fetch._fetch_yahoo(offline, second, SYMBOLS, use_cache=True)
    assert stats2["network_requests"] == 0 and stats2["from_cache"] == 5
    assert entries2 == entries                     # same URLs and retrieval dates
    for s in SYMBOLS:
        assert (second / "prices" / f"{s}.csv").read_text() == (first / "prices" / f"{s}.csv").read_text()

    # A symbol not in the cache fails offline instead of reaching the network.
    with pytest.raises(FetchError):
        fetch._fetch_yahoo(offline, second, ["ZZZ"], use_cache=True)


def test_fetch_prices_updates_its_manifest_entries_and_stats(tmp_path, monkeypatch):
    """--prices replaces the Yahoo entries, drops the old one-year peer files'
    entries and keeps the rest of the manifest and of fetch_stats.json."""
    monkeypatch.setattr(config, "PRICE_STOCKS", ["AAA"])
    monkeypatch.setattr(config, "ETFS", ["BBB"])
    extract = tmp_path / "extract"
    extract.mkdir()
    keep = {"file": "sec/companyfacts_AAA.json", "url": "u", "retrieved_at": "t", "licence": "l"}
    old_peer = {"file": "prices/peers/BBB.csv", "url": "u", "retrieved_at": "t", "licence": "l"}
    (extract / "manifest.json").write_text(json.dumps({"files": [keep, old_peer]}))
    (extract / "fetch_stats.json").write_text(json.dumps({"sec": {"documents": 3}}))
    bodies = {YAHOO.format(symbol=s): toy_chart([1.0, 2.0]) for s in ("AAA", "BBB")}
    client = PoliteClient(tmp_path / "raw", "test", session=Session(bodies), sleep=lambda s: None)
    m = fetch.fetch_prices(extract, tmp_path / "raw", client=client)
    assert [f["file"] for f in m["files"]] == ["prices/AAA.csv", "prices/BBB.csv",
                                               "sec/companyfacts_AAA.json"]
    stats = json.loads((extract / "fetch_stats.json").read_text())
    assert stats["sec"] == {"documents": 3} and stats["yahoo"]["symbols"] == 2


def test_hold_end_keeps_the_end_date_of_the_series_it_replaces(tmp_path, monkeypatch):
    """A longer history adds earlier rows; with hold_end the rows after the
    stored file's last date (and a split dated after it) are left out, the
    manifest entry records that date as "until", and an offline run, with no
    stored file left to read it from, cuts at the manifest's date."""
    monkeypatch.setattr(config, "PRICE_STOCKS", ["AAA"])
    monkeypatch.setattr(config, "ETFS", [])
    extract = tmp_path / "extract"
    (extract / "prices").mkdir(parents=True)
    # The shorter series it replaces ends on 2024-01-03.
    (extract / "prices" / "AAA.csv").write_text(
        "date,open,high,low,close,adj_close,volume\n2024-01-03,2.0,2.0,2.0,2.0,2.0,100\n")
    # Made-up four-day response 2024-01-02 to 2024-01-05 with a 2-for-1 split on 2024-01-05.
    body = toy_chart([1.0, 2.0, 3.0, 1.6], splits={"1": {"date": 1704465000, "numerator": 2,
                                                          "denominator": 1}})
    client = PoliteClient(tmp_path / "raw" / "other", "test",
                          session=Session({YAHOO.format(symbol="AAA"): body}),
                          sleep=lambda s: None)
    m = fetch.fetch_prices(extract, tmp_path / "raw", client=client, hold_end=True)
    rows = list(csv.DictReader((extract / "prices" / "AAA.csv").open()))
    assert [r["date"] for r in rows] == ["2024-01-02", "2024-01-03"]
    assert m["files"] == [{"file": "prices/AAA.csv", "url": YAHOO.format(symbol="AAA"),
                           "retrieved_at": m["files"][0]["retrieved_at"], "until": "2024-01-03",
                           "licence": fetch.LICENCES["yahoo"]}]
    assert not (extract / "prices" / "AAA_splits.json").exists()

    # Offline from the cache: the manifest's "until" decides, not the file.
    (extract / "prices" / "AAA.csv").unlink()
    fetch.fetch_prices(extract, tmp_path / "raw", offline=True)
    again = list(csv.DictReader((extract / "prices" / "AAA.csv").open()))
    assert again == rows

    # Without hold_end the whole response is kept, split included.
    fetch.fetch_prices(extract, tmp_path / "raw", client=client)
    full = list(csv.DictReader((extract / "prices" / "AAA.csv").open()))
    assert [r["date"] for r in full] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert json.loads((extract / "prices" / "AAA_splits.json").read_text())[0]["date"] == "2024-01-05"


def test_a_row_of_a_session_still_open_is_left_out():
    # Made-up response taken at 2024-01-03 15:00 UTC, during the session that
    # opened 14:30 and closes 21:00: the 2024-01-03 row is the last trade so far.
    regular = {"start": 1704292200, "end": 1704315600}
    rows, _ = yahoo_rows(toy_chart([1.0, 2.0], regular=regular), "2024-01-03T15:00:00Z")
    assert [r["date"] for r in rows] == ["2024-01-02"]
    # Taken after the close (21:30 UTC), the row is final and kept.
    rows, _ = yahoo_rows(toy_chart([1.0, 2.0], regular=regular), "2024-01-03T21:30:00Z")
    assert [r["date"] for r in rows] == ["2024-01-02", "2024-01-03"]


# ---------------------------------------------------------------- the committed files

def _rows(symbol):
    with (config.EXTRACT_DIR / "prices" / f"{symbol}.csv").open() as fh:
        return {r["date"]: r for r in csv.DictReader(fh)}


# Companies listed after the ten years began, with their first stored row.
LISTED_LATER = {"CVNA": "2017-04-28", "UBER": "2019-05-10", "CRWD": "2019-06-12", "NET": "2019-09-13",
                "SNOW": "2020-09-16", "PLTR": "2020-09-30", "ABNB": "2020-12-10", "APP": "2021-04-15",
                "CEG": "2022-01-19"}


def test_every_company_has_ten_years_with_its_source():
    manifest = {f["file"]: f for f in json.loads((config.EXTRACT_DIR / "manifest.json").read_text())["files"]}
    assert "range=10y" in YAHOO
    for symbol in config.PRICE_STOCKS + config.ETFS:
        info = manifest[f"prices/{symbol}.csv"]
        assert info["url"] == YAHOO.format(symbol=symbol)
        # Fetched again on 2026-12-28 with the dividend events (events=div|split).
        assert info["retrieved_at"].startswith("2026-12-28")
        dates = sorted(_rows(symbol))
        # Every series starts on 2016-12-27, ten years before the fetch,
        # except the nine companies that listed later (Constellation Energy
        # was spun off from Exelon in January 2022).
        assert dates[0] == LISTED_LATER.get(symbol, "2016-12-27"), symbol
        # The fetch held the end date of the five-year files it replaced.
        assert dates[-1] == info["until"], symbol
        assert dates[-1] in ("2026-12-21", "2026-12-23"), symbol
    stats = json.loads((config.EXTRACT_DIR / "fetch_stats.json").read_text())["yahoo"]
    assert stats["symbols"] == 102 and stats["max_requests_in_any_second"] <= YAHOO_PER_SECOND
    assert stats["from_cache"] + stats["network_requests"] == 102


def test_three_new_companies_closes_split_and_pe_by_hand(wh):
    """Checked by hand against the raw files of the committed extract.

    NVIDIA, data/extract/prices/NVDA.csv, last row:
        2026-12-23,133.91000366210938,141.3300018310547,133.61000061035156,140.80999755859375,...
      FY2026 diluted EPS $4.90 (EarningsPerShareDiluted, 10-K 0001045810-26-000021,
      filed 2026-02-25); NVIDIA's last split (10-for-1, 2024-06-10) is before
      that filing, so P/E = 140.81 / 4.90 = 28.74.

    Union Pacific, prices/UNP.csv, last row 2026-12-23 close 288.8999938964844;
      FY2025 diluted EPS $11.98 (10-K 0000100885-26-000037), no split:
      P/E = 288.90 / 11.98 = 24.12. Market cap = 288.90 x 594,250,416 cover-page
      shares (10-Q 0000100885-26-000321) = $171,679m; EV = 171,679 + 30,294 +
      1,520 - 1,266 = $202,227m; EV/EBIT = 202,227 / 9,846 = 20.54.

    Booking, prices/BKNG_splits.json: [{"date":"2026-04-06","numerator":25.0,
      "denominator":1.0}]. The closes around it,
        2026-04-02 close 167.77239990234375
        2026-04-06 close 176.19000244140625
      move +5.0%, not to 1/25: Yahoo restated the earlier closes for the split
      (before it the shares traded near $4,200). The FY2025 10-K
      (0001075531-26-000009) was filed 2026-02-18, before the split, with
      diluted EPS $165.57 on the old shares; on the closes' basis that is
      165.57 / 25 = $6.6228. Last close 2026-12-23 151.22000122070312:
      P/E = 151.22 / 6.6228 = 22.83 (151.22 / 165.57 = 0.91 without the split).
      The cover-page count (743,701,257 on 2026-10-26) is after the split, so
      it is not changed.
    """
    nvda, unp, bkng = _rows("NVDA"), _rows("UNP"), _rows("BKNG")
    assert float(nvda["2026-12-23"]["close"]) == 140.80999755859375
    assert float(unp["2026-12-23"]["close"]) == 288.8999938964844
    assert float(bkng["2026-12-23"]["close"]) == 151.22000122070312
    assert float(bkng["2026-04-02"]["close"]) == 167.77239990234375
    assert float(bkng["2026-04-06"]["close"]) == 176.19000244140625
    assert json.loads((config.EXTRACT_DIR / "prices" / "BKNG_splits.json").read_text()) == [
        {"date": "2026-04-06", "denominator": 1.0, "numerator": 25.0}]

    snap = {r[0]: r[1:] for r in wh.execute(
        "SELECT ticker, price, price_date, eps_diluted, eps_split_factor, shares_split_factor, pe, "
        "market_cap, enterprise_value, ev_ebit FROM mart.valuation_snapshot "
        "WHERE ticker IN ('NVDA', 'UNP', 'BKNG')").fetchall()}
    price, day, eps, ek, sk, pe, *_ = snap["NVDA"]
    assert (price, str(day), eps, ek, sk) == (140.80999755859375, "2026-12-23", 4.9, 1.0, 1.0)
    assert round(pe, 2) == 28.74
    price, day, eps, ek, sk, pe, mcap, ev, ev_ebit = snap["UNP"]
    assert (eps, ek, sk) == (11.98, 1.0, 1.0) and round(pe, 2) == 24.12
    assert round(mcap / 1e6) == 171_679 and round(ev / 1e6) == 202_227 and round(ev_ebit, 2) == 20.54
    price, day, eps, ek, sk, pe, *_ = snap["BKNG"]
    assert (eps, ek, sk) == (165.57, 25.0, 1.0)
    assert round(pe, 2) == 22.83 and round(price / eps, 2) == 0.91

    # The split shows in the warehouse as one event, flagged by the price
    # checks as already adjusted in the close, and found by the revisions
    # mart nowhere (Booking's 10-Ks since restate nothing yet).
    assert wh.execute("SELECT CAST(date AS VARCHAR), ratio FROM raw.stock_splits WHERE symbol = 'BKNG'"
                      ).fetchall() == [("2026-04-06", 25.0)]
    assert wh.execute("SELECT detail FROM raw.price_issues WHERE symbol = 'BKNG'").fetchall() == [
        ("25-for-1 split, close already adjusted",)]


def test_committed_files_are_the_cached_yahoo_responses():
    """Where the full responses are cached (data/raw, not committed, so not in
    CI), every committed price file is the rows of its response."""
    raw_dir = config.RAW_DIR / "other"
    if not raw_dir.exists():
        pytest.skip("no data/raw cache on this machine")
    client = fetch._yahoo_client(config.RAW_DIR, offline=True)
    manifest = {f["file"]: f for f in json.loads((config.EXTRACT_DIR / "manifest.json").read_text())["files"]}
    for symbol in config.PRICE_STOCKS + config.ETFS:
        got = client.get(YAHOO.format(symbol=symbol), use_cache=True)
        rows, splits = yahoo_rows(got.json(), got.retrieved_at)
        info = manifest[f"prices/{symbol}.csv"]
        assert got.retrieved_at == info["retrieved_at"]
        # The rows and splits up to the end date the fetch held (fetch.py, hold_end).
        rows = [r for r in rows if r["date"] <= info["until"]]
        splits = [s for s in splits if s["date"] <= info["until"]]
        stored = list(_rows(symbol).values())
        assert [r["date"] for r in stored] == [r["date"] for r in rows], symbol
        assert [float(r["close"]) for r in stored] == [r["close"] for r in rows], symbol
        split_file = config.EXTRACT_DIR / "prices" / f"{symbol}_splits.json"
        assert (json.loads(split_file.read_text()) if split_file.exists() else []) == splits, symbol
        divs = [d for d in fetch.yahoo_dividends(got.json()) if d["date"] <= info["until"]]
        div_file = config.EXTRACT_DIR / "prices" / f"{symbol}_dividends.json"
        assert (json.loads(div_file.read_text()) if div_file.exists() else []) == divs, symbol
