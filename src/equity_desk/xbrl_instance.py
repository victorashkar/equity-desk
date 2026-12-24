"""Read a 10-Q's own XBRL instance where the SEC company facts stop early.

The SEC company facts API (one JSON per company) is built from every filing's
XBRL, but for some filers it stops at an earlier 10-Q: on the extract retrieved
on 2026-12-22, Citigroup's stops at its 2025 10-K, Duke Energy's, NextEra's,
Prologis's and Southern's at the 10-Q for March 2026, and Constellation's and
Williams's at the 10-Q for June 2026, although EDGAR holds their later 10-Qs.
Without those quarters their trailing twelve months end more than 92 days
before the other companies'.

The fallback, in order:

1. The 10-Qs to read are those in the company's submissions list filed after
   the latest 10-K or 10-Q the company facts hold, for quarters ending on or
   after fetch.EARLIEST_QUARTER_END. A company whose facts are complete gets
   none.
2. The filing's folder in EDGAR Archives lists its files (index.json). For an
   inline XBRL 10-Q, EDGAR publishes the extracted instance as
   <primary document>_htm.xml; a filing without one is skipped.
3. From the instance, only facts that describe the registrant as a whole are
   kept: a context whose entity is the filer's CIK and that has no segment
   (no dimension such as a business segment or, for a holding company that
   files with its utilities, a LegalEntityAxis member). Only us-gaap tags of
   the quarterly concepts, in US dollars, and nil facts are dropped.
4. Each fact becomes a row in the shape of a company facts row (start, end,
   val, accn, form, filed), with the filing's accession and filing date from
   the submissions list. A context's dates are XBRL dates (an end date or
   instant includes that day), as in the company facts.
5. merge() adds the rows to the company facts under the same tag and unit,
   each with "src", the instance URL, and only for accessions the company
   facts do not already hold. From there the quarterly rules (quarterly.py)
   treat them like any 10-Q row: the latest filing wins.

The trimmed rows are written to data/extract/sec/xbrl10q_<ticker>_<accession>.json
with the instance URL; data/extract/manifest.json lists each file with its
URL and retrieval date.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

ARCHIVE_DIR = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/"
XBRLI = "{http://www.xbrl.org/2003/instance}"
XSI_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
GAAP_PREFIX = "http://fasb.org/us-gaap/"
PERIODIC_FORMS = {"10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A"}
FILE_PREFIX = "xbrl10q_"


def archive_url(cik: int, accession: str, name: str = "") -> str:
    return ARCHIVE_DIR.format(cik=cik, acc_nodash=accession.replace("-", "")) + name


def last_filed(company_facts: dict) -> str | None:
    """Filing date of the latest 10-K or 10-Q the company facts hold."""
    dates = [r["filed"] for body in company_facts.get("facts", {}).get("us-gaap", {}).values()
             for rows in body.get("units", {}).values() for r in rows
             if r.get("form") in PERIODIC_FORMS]
    return max(dates) if dates else None


def missing_10qs(company_facts: dict, submissions: dict, earliest_end: str) -> list[dict]:
    """Rule 1: the 10-Qs of the submissions list filed after the latest
    filing in the company facts, oldest first."""
    since = last_filed(company_facts) or ""
    return sorted((f for f in submissions.get("filings", [])
                   if f["form"] == "10-Q" and f["filingDate"] > since
                   and (f.get("reportDate") or "") >= earliest_end),
                  key=lambda f: f["filingDate"])


def instance_name(index: dict, primary_document: str) -> str | None:
    """Rule 2: the extracted instance in the filing folder's index.json."""
    names = [i["name"] for i in index.get("directory", {}).get("item", [])]
    want = primary_document.rsplit(".", 1)[0] + "_htm.xml"
    if want in names:
        return want
    found = [n for n in names if n.endswith("_htm.xml")]
    return found[0] if len(found) == 1 else None


def _local(tag: str) -> tuple[str, str]:
    ns, _, name = tag[1:].partition("}") if tag.startswith("{") else ("", "", tag)
    return ns, name


def parse_instance(xml: bytes, cik: int, tags, accession: str, form: str,
                   filed: str) -> dict[str, dict[str, list[dict]]]:
    """Rules 3 and 4: {tag: {"USD": [row, ...]}} for the registrant's own
    facts under `tags`, one row per distinct (start, end, value)."""
    root = ET.fromstring(xml)
    contexts: dict[str, tuple[str | None, str]] = {}
    for ctx in root.iter(f"{XBRLI}context"):
        entity = ctx.find(f"{XBRLI}entity")
        ident = entity.find(f"{XBRLI}identifier") if entity is not None else None
        if ident is None or entity.find(f"{XBRLI}segment") is not None \
                or ctx.find(f"{XBRLI}scenario") is not None:
            continue
        try:
            if int(ident.text.strip()) != int(cik):
                continue
        except ValueError:
            continue
        period = ctx.find(f"{XBRLI}period")
        instant = period.findtext(f"{XBRLI}instant")
        if instant:
            contexts[ctx.get("id")] = (None, instant.strip()[:10])
        else:
            contexts[ctx.get("id")] = (period.findtext(f"{XBRLI}startDate").strip()[:10],
                                       period.findtext(f"{XBRLI}endDate").strip()[:10])
    usd_units = set()
    for unit in root.iter(f"{XBRLI}unit"):
        measures = [m.text.strip() for m in unit.iter(f"{XBRLI}measure")]
        if measures == ["iso4217:USD"] and unit.find(f"{XBRLI}divide") is None:
            usd_units.add(unit.get("id"))
    out: dict[str, dict[str, list[dict]]] = {}
    seen: set[tuple] = set()
    for el in root:
        ns, name = _local(el.tag)
        if not ns.startswith(GAAP_PREFIX) or name not in tags:
            continue
        ctx = contexts.get(el.get("contextRef"))
        if ctx is None or el.get("unitRef") not in usd_units or el.get(XSI_NIL) == "true":
            continue
        text = (el.text or "").strip()
        if not text:
            continue
        value = float(text)
        val = int(value) if value.is_integer() else value
        start, end = ctx
        key = (name, start, end, val)
        if key in seen:
            continue                     # the same fact repeated in another table
        seen.add(key)
        row = {"start": start, "end": end} if start else {"end": end}
        row.update({"val": val, "accn": accession, "form": form, "filed": filed})
        out.setdefault(name, {}).setdefault("USD", []).append(row)
    return out


def extract_file(ticker: str, accession: str) -> str:
    return f"sec/{FILE_PREFIX}{ticker}_{accession}.json"


def instance_files(extract_dir: Path, ticker: str) -> list[Path]:
    return sorted((Path(extract_dir) / "sec").glob(f"{FILE_PREFIX}{ticker}_*.json"))


def merge(company_facts: dict, instances: list[dict]) -> dict:
    """Rule 5: the company facts with each instance's rows added, every added
    row carrying its instance URL in "src". The input is not changed."""
    gaap = {tag: {**body, "units": {u: list(rows) for u, rows in body.get("units", {}).items()}}
            for tag, body in company_facts.get("facts", {}).get("us-gaap", {}).items()}
    held = {r["accn"] for body in gaap.values() for rows in body["units"].values() for r in rows}
    for inst in instances:
        if inst["accession"] in held:
            continue
        for tag, units in inst["facts"].items():
            body = gaap.setdefault(tag, {"label": None, "units": {}})
            for unit, rows in units.items():
                body["units"].setdefault(unit, []).extend(
                    {**r, "src": inst["source_url"]} for r in rows)
    return {**company_facts, "facts": {**company_facts.get("facts", {}), "us-gaap": gaap}}


def load_company_facts(extract_dir: Path, ticker: str) -> dict:
    """A company's facts from the extract with its 10-Q instance rows merged in."""
    sec = Path(extract_dir) / "sec"
    facts = json.loads((sec / f"companyfacts_{ticker}.json").read_text())
    return merge(facts, [json.loads(p.read_text()) for p in instance_files(extract_dir, ticker)])
