"""The holdings of the two stored funds, SPY and QQQ, from the Form N-PORT each
files with the SEC for the end of every fiscal quarter.

The rules, in order:

1. Reports. Every NPORT-P of the fund's EDGAR filing list with an XML document
   (primary_doc.xml). The first is for 30 September 2019: the quarter before
   it was filed as an HTML exhibit only (NPORT-EX) and is not read.
2. Lines. Every <invstOrSec> as filed, in the filing's order: name, title,
   CUSIP, ISIN, LEI, balance and its unit, value in dollars, percentage of net
   assets, payoff profile and asset category. Nothing is added or dropped, so
   a future (unit NC, its value the gain or loss so far) and the money market
   funds that hold the cash collateral of lent shares are lines too.
3. The total to check against. The XML states total assets, liabilities and
   net assets but no total of the investments. The December and June filings
   also carry the schedule of investments as an HTML exhibit, which prints
   one; the March and September filings have no exhibit.
4. Same basket, another day's size. The exhibit and the XML of one filing can
   count a different number of fund shares. Every line of the exhibit is then
   larger or smaller than the XML's by the same factor. exhibit_scale()
   measures the factor line by line (the median and the 5th and 95th
   percentile), which is what allows mart.fund_report_checks to say why a
   total differs instead of only that it does.
5. Companies. data/reference/fund_holdings_map.csv says which ISIN is which of
   the 100 companies. The key is the ISIN because N-PORT leaves the CUSIP of a
   foreign issuer as zeros (Royal Caribbean). A company with two share classes
   has a row for each, and one whose ISIN changed has a row for each ISIN. A
   holding with no row is not one of the 100: it is counted as not covered.

The weights, overlaps and averages are SQL, in the dbt models fund_*.
"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path
from xml.etree import ElementTree

from . import config

# The two funds are unit investment trusts that file under their own CIK.
FUNDS = {"SPY": 884394, "QQQ": 1067839}
FORMS = ("NPORT-P", "NPORT-P/A")
DOCUMENT = "primary_doc.xml"

PREFIX = "sec/nport_"
REPORTS_FILE = PREFIX + "reports.csv"
MAP_FILE = config.ROOT / "data" / "reference" / "fund_holdings_map.csv"

REPORT_COLUMNS = ["fund", "cik", "accession", "form", "report_date", "filed", "total_assets",
                  "total_liabilities", "net_assets", "stated_total", "scale_lines", "scale_median",
                  "scale_p05", "scale_p95", "source_url", "exhibit_url", "retrieved_at"]
HOLDING_COLUMNS = ["accession", "line", "name", "title", "cusip", "isin", "lei", "balance", "units",
                   "value_usd", "pct_of_net_assets", "payoff", "asset_category"]

_NS = "{http://www.sec.gov/edgar/nport}"


def holdings_file(fund: str) -> str:
    return f"{PREFIX}{fund}.csv"


# ------------------------------------------------------------------ the XML

def _text(e, tag: str) -> str:
    return " ".join((e.findtext(_NS + tag) or "").split())


def parse_report(body: bytes, cik: int) -> tuple[dict, list[dict]]:
    """The header figures and every holding of one primary_doc.xml, the numbers
    as the text the filing holds. Raises ValueError when the document is not
    the fund's or a holding has no value."""
    root = ElementTree.fromstring(body)
    general, fund = root.find(f".//{_NS}genInfo"), root.find(f".//{_NS}fundInfo")
    if general is None or fund is None:
        raise ValueError("not an N-PORT document: no genInfo or fundInfo")
    if int(_text(general, "regCik")) != cik:
        raise ValueError(f"the report is of CIK {_text(general, 'regCik')}, not {cik}")
    report = {"report_date": _text(general, "repPdDate"), "total_assets": _text(fund, "totAssets"),
              "total_liabilities": _text(fund, "totLiabs"), "net_assets": _text(fund, "netAssets")}
    holdings = []
    for i, h in enumerate(root.iter(f"{_NS}invstOrSec"), start=1):
        name = _text(h, "name")
        row = {"line": i, "name": name, "title": _text(h, "title"), "cusip": _text(h, "cusip"),
               "isin": "", "lei": _text(h, "lei"), "balance": _text(h, "balance"),
               "units": _text(h, "units"), "value_usd": _text(h, "valUSD"),
               "pct_of_net_assets": _text(h, "pctVal"), "payoff": _text(h, "payoffProfile"),
               "asset_category": _text(h, "assetCat")}
        isin = h.find(f"{_NS}identifiers/{_NS}isin")
        if isin is not None:
            row["isin"] = isin.get("value", "")
        if not row["asset_category"]:      # category 'other' is an element with a description
            other = h.find(f"{_NS}assetConditional")
            row["asset_category"] = other.get("assetCat", "OTHER") if other is not None else ""
        try:
            float(row["value_usd"]), float(row["pct_of_net_assets"]), float(row["balance"])
        except ValueError as exc:
            raise ValueError(f"holding {i} ({name}) has no value, percentage or balance") from exc
        holdings.append(row)
    if not holdings:
        raise ValueError("the report lists no holdings")
    return report, holdings


# ------------------------------------------------------------------ the exhibit

_TOTAL = re.compile(
    r"total\s+(?:investments(?:\s+in\s+securities)?\s*[-\u2013\u2014]\s*\(?[\d.]+\)?\s*%|common\s+stocks)"
    r"\s*\(\s*cost\s*\$\s*[\d,]+\s*\)\s*\$?\s*([\d,]+)", re.I)
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+|\b\d{1,3}\b")


def _plain(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def stated_total(body: bytes) -> float | None:
    """The total of the investments the schedule prints: 'TOTAL INVESTMENTS',
    or 'Total Common Stocks' where the fund holds nothing else and prints only
    that (SPY since December 2021). The last one, since the lines above it are
    subtotals."""
    found = _TOTAL.findall(_plain(body.decode("utf-8", "replace")))
    return float(found[-1].replace(",", "")) if found else None


def _percentile(values: list[float], p: float) -> float:
    """Linear interpolation between the two nearest ranks, as quantile_cont."""
    at = (len(values) - 1) * p
    low = int(at)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (at - low)


def exhibit_scale(body: bytes, holdings: list[dict]) -> dict:
    """Shares in the exhibit over shares in the XML, line by line: how many
    lines were found, the median factor and its 5th and 95th percentile.

    The exhibit has no CUSIP, so a line is recognised by its price: a table
    row with a share count and a value whose quotient is the XML holding's
    value per share to the cent, and a count within 10% of the XML's. A
    holding whose price fits two such rows is left out rather than guessed."""
    by_price: dict[int, set[tuple[float, float]]] = {}
    for tr in re.findall(r"(?is)<tr\b.*?</tr>", body.decode("utf-8", "replace")):
        numbers = [float(n.replace(",", "")) for n in _GROUPED.findall(_plain(tr).replace("$", " "))]
        # A page can hold two columns of the schedule, so each neighbouring pair.
        for shares, value in zip(numbers, numbers[1:]):
            if shares > 999 and value > 999:
                by_price.setdefault(round(100 * value / shares), set()).add((shares, value))
    factors = []
    for h in holdings:
        balance = float(h["balance"])
        if h["units"] != "NS" or balance <= 0:
            continue
        cents = 100 * float(h["value_usd"]) / balance
        near = {s for c in (int(cents), int(cents) + 1) for s, v in by_price.get(c, ())
                if abs(100 * v / s - cents) < 0.5 and abs(s / balance - 1) < 0.1}
        if len(near) == 1:
            factors.append(near.pop() / balance)
    factors.sort()
    if not factors:
        return {"scale_lines": 0, "scale_median": "", "scale_p05": "", "scale_p95": ""}
    return {"scale_lines": len(factors),
            **{k: round(_percentile(factors, p), 8)
               for k, p in (("scale_median", 0.5), ("scale_p05", 0.05), ("scale_p95", 0.95))}}


def exhibit_name(index: dict) -> str | None:
    """The HTML exhibit in a filing's folder listing, or None."""
    names = [i["name"] for i in index["directory"]["item"]]
    return next((n for n in names if n.lower().endswith((".htm", ".html")) and "index" not in n.lower()),
                None)


# ------------------------------------------------------------------ files

def report_filings(pages: list[dict]) -> list[dict]:
    """The N-PORT reports in a fund's EDGAR filing list, oldest first. Where a
    quarter was filed twice, both are kept: each was the known one in its time."""
    out = []
    for page in pages:
        for i, form in enumerate(page["form"]):
            if form in FORMS:
                out.append({"form": form, "accession": page["accessionNumber"][i],
                            "filed": page["filingDate"][i], "report_date": page["reportDate"][i]})
    return sorted(out, key=lambda f: (f["report_date"], f["filed"], f["accession"]))


def write_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ------------------------------------------------------------------ the warehouse

def load(con, extract_dir: Path, manifest: dict[str, dict]) -> None:
    """raw.fund_reports, raw.fund_holdings and raw.fund_holdings_map. Empty
    tables when the extract has no N-PORT files."""
    import pandas as pd

    have = REPORTS_FILE in manifest
    reports = read_rows(extract_dir / REPORTS_FILE) if have else []
    con.register("fund_reports_df", pd.DataFrame(reports, columns=REPORT_COLUMNS, dtype=str))
    doubles = ("total_assets", "total_liabilities", "net_assets", "stated_total", "scale_median",
               "scale_p05", "scale_p95")
    con.execute("CREATE OR REPLACE TABLE raw.fund_reports AS SELECT * REPLACE ("
                "CAST(cik AS BIGINT) AS cik, CAST(report_date AS DATE) AS report_date, "
                "CAST(filed AS DATE) AS filed, CAST(nullif(scale_lines, '') AS INTEGER) AS scale_lines, "
                "nullif(exhibit_url, '') AS exhibit_url, "
                + ", ".join(f"CAST(nullif({c}, '') AS DOUBLE) AS {c}" for c in doubles)
                + ") FROM fund_reports_df")
    holdings = [{"fund": f, **r} for f in FUNDS if holdings_file(f) in manifest
                for r in read_rows(extract_dir / holdings_file(f))]
    con.register("fund_holdings_df", pd.DataFrame(holdings, columns=["fund", *HOLDING_COLUMNS], dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.fund_holdings AS SELECT * REPLACE ("
                "CAST(line AS INTEGER) AS line, "
                # N-PORT writes an identifier a holding does not have as N/A or zeros.
                "CASE WHEN cusip IN ('', 'N/A', '000000000') THEN NULL ELSE cusip END AS cusip, "
                "nullif(isin, '') AS isin, CASE WHEN lei IN ('', 'N/A') THEN NULL ELSE lei END AS lei, "
                "CAST(balance AS DOUBLE) AS balance, CAST(value_usd AS DOUBLE) AS value_usd, "
                "CAST(pct_of_net_assets AS DOUBLE) AS pct_of_net_assets) FROM fund_holdings_df")
    con.register("fund_map_df", pd.DataFrame(read_rows(MAP_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.fund_holdings_map AS SELECT isin, nullif(cusip, '') AS cusip, "
                "ticker, nullif(share_class, '') AS share_class, name_in_filing, "
                "nullif(note, '') AS note FROM fund_map_df")
