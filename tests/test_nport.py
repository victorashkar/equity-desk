"""Form N-PORT of SPY and QQQ: the parser on a small report written out here,
the download on a made-up EDGAR, the table that says which ISIN is which
company, and the stored files against the filings' own figures (nport.py)."""

import csv
import json
import math
from collections import defaultdict

import pytest

from equity_desk import config, fetch, nport, pipeline
from equity_desk.ingest import PoliteClient

NS = 'xmlns="http://www.sec.gov/edgar/nport"'


def holding(name, isin, balance, value, pct, units="NS", cusip="037833100", category="<assetCat>EC</assetCat>"):
    ids = f'<identifiers><isin value="{isin}"/></identifiers>' if isin else "<identifiers/>"
    return (f"<invstOrSec><name>{name}</name><lei>L1</lei><title>{name}</title><cusip>{cusip}</cusip>{ids}"
            f"<balance>{balance}</balance><units>{units}</units><curCd>USD</curCd><valUSD>{value}</valUSD>"
            f"<pctVal>{pct}</pctVal><payoffProfile>Long</payoffProfile>{category}</invstOrSec>")


# Net assets 1,000,000 - 1,000 = 999,000. Two holdings and a future:
# 600,000 / 999,000 = 60.0601%, 399,500 / 999,000 = 39.9900%, -500 / 999,000 = -0.0501%.
HOLDINGS = (holding("Alpha  Inc", "US0000000001", 6000, 600000, 60.06006006006),
            holding("Beta &amp; Co", "LR0000000002", 1000, 399500, 39.98998998999, cusip="000000000"),
            holding("E-mini", "", 2, -500, -0.05005005005, units="NC", cusip="N/A",
                    category='<assetConditional desc="index future" assetCat="OTHER"/>'))


def xml(holdings=HOLDINGS, cik=55, day="2026-06-30"):
    return (f'<?xml version="1.0"?><edgarSubmission {NS}><formData><genInfo><regCik>{cik:010d}</regCik>'
            f"<repPdDate>{day}</repPdDate></genInfo><fundInfo><totAssets>1000000</totAssets>"
            f"<totLiabs>1000</totLiabs><netAssets>999000</netAssets></fundInfo><invstOrSecs>"
            f"{''.join(holdings)}</invstOrSecs></formData></edgarSubmission>").encode()


def exhibit(shares=(6060, 1010), values=(606000, 403495), total="1,009,495"):
    rows = "".join(f"<tr><td>Company {i}</td><td>{s:,}</td><td>$</td><td>{v:,}</td></tr>"
                   for i, (s, v) in enumerate(zip(shares, values)))
    return (f"<table>{rows}</table><p>Total Common Stocks (Cost $900,000) 1</p>"
            f"<p>TOTAL INVESTMENTS&#8212;100.0% (Cost&nbsp;$900,000) {total}</p>").encode()


# ------------------------------------------------------------------ the parser

def test_a_report_is_read_line_by_line_as_filed():
    report, rows = nport.parse_report(xml(), 55)
    assert report == {"report_date": "2026-06-30", "total_assets": "1000000",
                      "total_liabilities": "1000", "net_assets": "999000"}
    assert [(r["line"], r["name"], r["isin"], r["units"], r["value_usd"], r["asset_category"]) for r in rows] == [
        (1, "Alpha Inc", "US0000000001", "NS", "600000", "EC"),
        (2, "Beta & Co", "LR0000000002", "NS", "399500", "EC"),
        (3, "E-mini", "", "NC", "-500", "OTHER")]
    assert rows[1]["cusip"] == "000000000" and rows[0]["lei"] == "L1" and rows[0]["balance"] == "6000"


def test_another_fund_s_report_an_empty_one_and_a_line_without_a_value_are_refused():
    with pytest.raises(ValueError, match="is of CIK 0000000055, not 56"):
        nport.parse_report(xml(), 56)
    with pytest.raises(ValueError, match="lists no holdings"):
        nport.parse_report(xml(holdings=()), 55)
    with pytest.raises(ValueError, match=r"holding 1 \(Gamma\) has no value"):
        nport.parse_report(xml(holdings=(holding("Gamma", "US1", 1, "", 1),)), 55)
    with pytest.raises(ValueError, match="not an N-PORT document"):
        nport.parse_report(b"<html/>", 55)


def test_the_stated_total_is_the_last_one_and_the_scale_is_read_from_the_lines():
    """The exhibit lists 6,060 and 1,010 shares where the XML has 6,000 and
    1,000: both are 1.01 times the XML's, at the same price a share ($100.00
    and $399.50), so the same basket at another fund size."""
    _, rows = nport.parse_report(xml(), 55)
    assert nport.stated_total(exhibit()) == 1_009_495
    assert nport.stated_total(b"<p>no schedule here</p>") is None
    assert nport.exhibit_scale(exhibit(), rows) == {
        "scale_lines": 2, "scale_median": 1.01, "scale_p05": 1.01, "scale_p95": 1.01}
    # A price that no row of the exhibit has is not guessed at.
    assert nport.exhibit_scale(exhibit(values=(700000, 403495)), rows)["scale_lines"] == 1
    assert nport.exhibit_scale(b"", rows)["scale_lines"] == 0


def test_the_reports_are_the_xml_ones_oldest_first():
    page = {"form": ["NPORT-P", "N-CEN", "NPORT-EX", "NPORT-P/A"], "accessionNumber": ["c", "x", "y", "b"],
            "filingDate": ["2026-08-28", "2026-01-01", "2019-08-29", "2026-09-10"],
            "reportDate": ["2026-06-30", "2025-09-30", "2019-06-30", "2026-03-31"]}
    assert [(f["accession"], f["form"]) for f in nport.report_filings([page])] == [
        ("b", "NPORT-P/A"), ("c", "NPORT-P")]


# ------------------------------------------------------------------ the download

class Edgar:
    """Two funds with one report each, the second with an exhibit."""
    FUNDS = {"SPY": 55, "QQQ": 56}

    def __init__(self, day="2026-06-30"):
        self.urls, self.day = [], day

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        cik = 56 if "56/" in url or "0000000056" in url else 55
        if "submissions" in url:
            body = json.dumps({"filings": {"files": [], "recent": {
                "form": ["NPORT-P"], "accessionNumber": [f"00000000{cik}-26-000001"],
                "filingDate": ["2026-08-28"], "reportDate": ["2026-06-30"], "primaryDocument": ["x"]}}}).encode()
        elif url.endswith("index.json"):
            names = ["primary_doc.xml", "0000-index.html"] + (["schedule.htm"] if cik == 56 else [])
            body = json.dumps({"directory": {"item": [{"name": n} for n in names]}}).encode()
        else:
            body = exhibit() if url.endswith("schedule.htm") else xml(cik=cik, day=self.day)

        class R:
            status_code, content, headers = 200, body, {}
        return R()


def _fetch(tmp_path, monkeypatch, edgar):
    monkeypatch.setattr(nport, "FUNDS", Edgar.FUNDS)
    client = PoliteClient(tmp_path / "raw", "test", max_per_second=1000, session=edgar)
    return fetch._fetch_fund_holdings(client, tmp_path / "extract", False)


def test_the_files_keep_every_line_with_its_accession(tmp_path, monkeypatch):
    edgar = Edgar()
    entries, stats = _fetch(tmp_path, monkeypatch, edgar)
    assert [e["file"] for e in entries] == ["sec/nport_SPY.csv", "sec/nport_QQQ.csv", "sec/nport_reports.csv"]
    assert (stats["reports"], stats["holdings"], stats["with_exhibit"]) == ({"SPY": 1, "QQQ": 1}, 6, 1)
    spy, qqq = nport.read_rows(tmp_path / "extract" / "sec" / "nport_reports.csv")
    assert (spy["stated_total"], spy["exhibit_url"]) == ("", "")
    assert (qqq["stated_total"], qqq["scale_median"]) == ("1009495", "1.01")
    assert qqq["accession"] == "0000000056-26-000001" and qqq["filed"] == "2026-08-28"
    rows = nport.read_rows(tmp_path / "extract" / "sec" / "nport_QQQ.csv")
    assert {r["accession"] for r in rows} == {qqq["accession"]} and len(rows) == 3
    # A second run asks again for the two filing lists and nothing filed.
    again = Edgar()
    _fetch(tmp_path, monkeypatch, again)
    assert len(again.urls) == 2 and all("submissions" in u for u in again.urls)


def test_a_report_for_another_quarter_than_the_list_says_stops_the_fetch(tmp_path, monkeypatch):
    with pytest.raises(fetch.FetchError, match="the XML is for 2026-03-31, the filing list says 2026-06-30"):
        _fetch(tmp_path, monkeypatch, Edgar(day="2026-03-31"))


# ------------------------------------------------------------------ the map

@pytest.fixture(scope="module")
def mapped():
    return nport.read_rows(nport.MAP_FILE)


@pytest.fixture(scope="module")
def stored():
    return {f: nport.read_rows(config.EXTRACT_DIR / nport.holdings_file(f)) for f in nport.FUNDS}


def test_the_map_names_stored_companies_once_per_isin(mapped):
    isins = [m["isin"] for m in mapped]
    assert len(set(isins)) == len(isins) == 102
    # Three of the 100 are in neither fund in any report since 2019.
    assert set(config.COMPANIES) - {m["ticker"] for m in mapped} == {"SNOW", "SCCO", "NET"}
    assert {m["ticker"] for m in mapped} <= set(config.COMPANIES)
    for m in mapped:
        # A US ISIN is 'US', the nine characters of the CUSIP and a check digit.
        assert m["isin"][2:11] == m["cusip"] if m["isin"].startswith("US") and m["cusip"] else True, m


def test_the_last_digit_of_every_isin_checks(mapped):
    """ISO 6166: letters become 10 to 35, every second digit from the right is
    doubled, and the digit sum is a multiple of ten. Apple, US0378331005:
    30 28 0378331005 -> 3 0 2 8 0 3 7 8 3 3 1 0 0 5; from the right, every second
    one doubled: 5 + 0 + 0 + 2 + 3 + 6 + 8 + (14: 1+4) + 3 + 0 + 8 + 4 + 0 + 6 = 50."""
    def total(isin):
        digits = [int(d) for ch in isin for d in str(int(ch, 36))]
        return sum(sum(divmod(d * (1 + i % 2), 10)) for i, d in enumerate(reversed(digits)))
    assert total("US0378331005") == 50
    assert [m["isin"] for m in mapped if total(m["isin"]) % 10] == []


def test_share_classes_and_look_alikes(mapped):
    by = {m["isin"]: m for m in mapped}
    assert [(m["isin"], m["share_class"]) for m in mapped if m["ticker"] == "GOOGL"] == [
        ("US02079K3059", "A"), ("US02079K1079", "C")]
    # Coca-Cola, not Coca-Cola Europacific Partners (GB00BDCPN049), which QQQ holds.
    assert by["US1912161007"]["ticker"] == "KO" and "GB00BDCPN049" not in by
    # N-PORT leaves a foreign issuer's CUSIP as zeros, so the key is the ISIN.
    assert by["LR0008862868"]["ticker"] == "RCL"


def test_every_map_row_is_a_line_of_a_filing_under_that_name(mapped, stored):
    names = defaultdict(set)
    for rows in stored.values():
        for h in rows:
            names[h["isin"]].add(h["name"])
    for m in mapped:
        assert m["name_in_filing"] in names[m["isin"]], m


def test_no_holding_left_out_shares_an_lei_with_a_matched_company(mapped, stored):
    isins = {m["isin"] for m in mapped}
    rows = [h for hs in stored.values() for h in hs if h["lei"] not in ("", "N/A")]
    ours = {h["lei"] for h in rows if h["isin"] in isins}
    assert {h["name"] for h in rows if h["lei"] in ours and h["isin"] not in isins} == set()


# ------------------------------------------------------------------ the stored files

def test_the_stored_reports_cover_every_quarter_since_september_2019(stored):
    reports = nport.read_rows(config.EXTRACT_DIR / nport.REPORTS_FILE)
    quarters = [f"{y}-{md}" for y in range(2019, 2027) for md in ("03-31", "06-30", "09-30", "12-31")]
    want = [q for q in quarters if "2019-09-30" <= q <= "2026-09-30"]
    for fund, rows in stored.items():
        mine = [r for r in reports if r["fund"] == fund]
        assert [r["report_date"] for r in mine] == want and len(want) == 29
        for r in mine:
            lines = [h for h in rows if h["accession"] == r["accession"]]
            net = float(r["net_assets"])
            # The filing's own percentages add up to its holdings over its net assets.
            assert math.isclose(math.fsum(float(h["pct_of_net_assets"]) for h in lines) / 100,
                                math.fsum(float(h["value_usd"]) for h in lines) / net, abs_tol=1e-9)
            assert float(r["total_assets"]) - float(r["total_liabilities"]) == pytest.approx(net, abs=1)
    assert sum(map(len, stored.values())) == 17_579


# ------------------------------------------------------------------ the pipeline's check

def _rewrite(path, edit):
    with path.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    columns = list(rows[0])
    nport.write_rows(path, columns, edit(rows))


def test_validate_counts_the_reports_and_stops_on_a_damaged_file(extract_copy):
    assert pipeline.validate(extract_copy)["fund_reports"] == 58
    folder = extract_copy / "sec"
    _rewrite(folder / "nport_SPY.csv", lambda rows: [{**r, "value_usd": "n/a"} if i < 2 else r
                                                     for i, r in enumerate(rows)])
    _rewrite(folder / "nport_reports.csv", lambda rows: [
        {**r, "filed": "2019-01-01"} if i == 0 else {**r, "accession": "none"} if i == 1 else r
        for i, r in enumerate(rows)])
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    first = nport.read_rows(folder / "nport_reports.csv")[0]["accession"]
    assert e.value.errors == [
        "sec/nport_SPY.csv has 2 holdings without a value or a percentage",
        f"sec/nport_reports.csv: SPY {first} has an unreadable date or net assets that are not positive",
        "sec/nport_reports.csv: SPY none has no holdings"]


def test_validate_wants_the_files_in_the_manifest(extract_copy):
    path = extract_copy / "manifest.json"
    m = json.loads(path.read_text())
    m["files"] = [f for f in m["files"] if f["file"] != "sec/nport_QQQ.csv"]
    path.write_text(json.dumps(m))
    with pytest.raises(pipeline.ValidationError) as e:
        pipeline.validate(extract_copy)
    assert e.value.errors == ["sec/nport_QQQ.csv is not in the manifest"]
