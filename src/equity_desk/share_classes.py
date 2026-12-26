"""One cover-page share count for a company with more than one class of common stock.

The cover page of a 10-K or 10-Q gives the number of shares outstanding
(dei:EntityCommonStockSharesOutstanding). A company with one class files it
once, for the registrant, and the SEC company facts carry it. A company with
two or more classes files one count per class, each in a context with the
StatementClassOfStockAxis dimension, and the company facts drop every
dimensioned fact, so for 15 of the 100 companies they hold no count at all.
Without a count there is no market value of equity, so no EV/EBIT, FCF yield,
valuation history, market weight in the WACC or residual income value.

The rule, in order:

1. Filings. Every 10-K, 10-KT and 10-Q in the company's full EDGAR submissions
   (the recent list and the older pages it names) filed from
   FIRST_FILED (2016-01-01, the first cover date the company facts extract
   keeps for the single-class companies).
2. Instance. The filing folder's index.json names the XBRL instance: the
   extracted <primary document>_htm.xml of an inline XBRL filing, or, before
   inline XBRL (2019), the one .xml file that is not a linkbase
   (_cal, _def, _lab, _pre) or FilingSummary.xml. Read through the same
   rate-limited, cached client as xbrl_instance.py.
3. Classes. The facts of dei:EntityCommonStockSharesOutstanding whose context
   is the registrant (the filer's CIK) and whose only dimension is
   us-gaap:StatementClassOfStockAxis; each member is one class. A class is
   named by its member's last "Class X" or "ClassX1" in the local name
   (us-gaap:CommonClassAMember is A, v:CommonClassB1Member is B-1,
   goog:CapitalClassCMember is C). Where a filing gives a class twice, the
   later date. Each class keeps its member, date, value, context id,
   accession, filing date and the instance URL.
4. Rates. For a company whose classes convert at a rate the filing tags
   (Visa), the facts of the rate tag (RATE_TAGS) for each member at any date
   are kept with their date, so the rate used is traceable to its fact.
5. Basis. Each class gets a factor from the company's stated rule (RULES):
     equal    1 for every class: the filing states the classes have
              identical dividend and liquidation rights, so a share of
              each is worth the same (Alphabet, Meta and 10 more);
     fixed    a ratio fixed in the charter and printed in the 10-K
              (Berkshire Hathaway: a class A share converts into 1,500
              class B shares and has 1,500 times its dividend rights, so the
              count is in class B shares, the class whose close is stored);
     tagged   the filing's own conversion rate fact for that class, at the
              latest date on or before the cover date (Visa: class B-1, B-2,
              B-3 and C into class A, the class whose close is stored; the
              rate is the one the filing's equity note prints, to four
              decimals);
     excluded 0 for a class the filing says has no claim on dividends or
              liquidation proceeds (Carvana's class B, held with units of
              Carvana Group that are its noncontrolling interest).
   A class the rule does not name, or a tagged class without a rate in its
   filing, has no factor, and that filing's count stays missing rather than
   being guessed.
6. Sum. The count = sum over classes of shares x factor, rounded to a whole
   share, on the date of the cover page. It is written as a dei:EntityCommonStockSharesOutstanding row
   in the shape of a company facts row (end, val, accn, form, filed) with the
   instance URL in "src" and its classes in "classes", so the backtest, the
   valuation history and the DCF read it like any single-class count.

The trimmed classes and rates are written to data/extract/sec/coverclasses_<ticker>.json
with each filing's instance URL and retrieval date; the warehouse stores each
class in raw.cover_shares with its factor and basis, and stg_cover_shares sums
them in SQL. The evaluation suite traces every summed count back to these rows.

Run:  python -m equity_desk.share_classes GOOGL   (prints Alphabet's counts)
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .xbrl_instance import XBRLI, XSI_NIL

FILE_PREFIX = "coverclasses_"
FIRST_FILED = "2016-01-01"
FORMS = {"10-K", "10-KT", "10-Q"}
COVER_TAG = "EntityCommonStockSharesOutstanding"
CLASS_AXIS = "StatementClassOfStockAxis"
DEI_NS = "http://xbrl.sec.gov/dei/"
LINKBASE = re.compile(r"_(cal|def|lab|pre|ref)\.xml$")
# Conversion rate facts kept for a "tagged" rule, by local name.
RATE_TAGS = ("CommonStockConversionRate",)


@dataclass(frozen=True)
class Rule:
    """How a company's classes add up, and the sentence of its filing that says so."""
    basis: str                     # "as filed" or "as converted"
    unit: str                      # the class the count is expressed in
    factors: dict = field(default_factory=dict)   # class -> number, "tagged" or "excluded"
    default: object = None         # factor of a class not in `factors` (1 for "equal")
    source: str = ""               # the 10-K and the sentence the rule rests on

    def factor(self, cls: str):
        f = self.factors.get(cls, self.default)
        return f


def _equal(source: str) -> Rule:
    return Rule("as filed", "shares of any class (equal rights)", {}, 1, source)


# The 15 companies whose company facts hold no cover-page count. Each source
# is the latest 10-K in the filing library (data/library), quoted.
RULES: dict[str, Rule] = {
    "GOOGL": _equal("10-K 0001652044-26-000018, Item 8: the liquidation and dividend rights, of the "
                    "holders of our Class A, Class B, and Class C stock are identical, except with "
                    "respect to voting"),
    "META": _equal("10-K 0001628280-26-003942, Item 8, Note 3: the holders of our Class A and Class B "
                   "common stock have identical liquidation and dividend rights but different voting "
                   "rights"),
    "MA": _equal("10-K 0001141391-26-000013, Item 8: shares of Class B common stock are convertible "
                 "on a one-for-one basis into shares of Class A common stock; the Company declared a "
                 "quarterly cash dividend on its Class A and Class B Common Stock"),
    "PLTR": _equal("10-K 0001321655-26-000011, Item 8: the rights, including the liquidation and "
                   "dividend rights, of the holders of Class A, Class B, and Class F common stock are "
                   "identical, except with respect to voting and conversion"),
    "APP": _equal("10-K 0001751008-26-000010, Item 8: the liquidation and dividend rights are "
                  "identical for Class A and Class B common stock"),
    "IBKR": _equal("10-K 0001381197-26-000062, Item 8: all shares of common stock have a par value "
                   "of $0.01 per share and have identical rights to earnings and dividends and in "
                   "liquidation (Holdings' 73.7% of IBG LLC is a noncontrolling interest in the bridge)"),
    "NET": _equal("10-K 0001477333-26-000016, Item 8: the rights, including the liquidation and "
                  "dividend rights, of the Class A common stock and Class B common stock are "
                  "substantially identical, other than voting rights"),
    "CME": _equal("10-K 0001156375-26-000009, Item 5: our Class B shares have the same equitable "
                  "interest in our earnings and the same dividend payments as our Class A shares"),
    "ABNB": _equal("10-K 0001559720-26-000004, Item 8: the rights, including the liquidation and "
                   "dividend rights, of the holders of Class A and Class B common stock are "
                   "identical, except with respect to voting and conversion; Item 1A: each "
                   "outstanding share of Class H common stock will convert into a share of Class A "
                   "common stock on a share-for-share basis"),
    "CMCSA": _equal("10-K 0001628280-26-004994, Item 5: the Class B common stock can be converted, "
                    "on a share for share basis, into Class A common stock; Item 8 gives one "
                    "earnings per common share for both"),
    "UPS": _equal("10-K 0001628280-26-008432, Item 8, Note 16: the earnings per share amounts are "
                  "the same for class A and class B common shares as the holders of each class are "
                  "legally entitled to equal per share distributions whether through dividends or "
                  "in liquidation"),
    "SPG": _equal("10-K 0001104659-26-019419, Item 5: shares of Class B common stock convert "
                  "automatically into an equal number of shares of common stock upon the occurrence "
                  "of certain events and can be converted into shares of common stock at the option "
                  "of the holders"),
    "BRK-B": Rule("as converted", "class B shares (the stored close is BRK-B's)",
                  {"A": 1500, "B": 1}, None,
                  "10-K 0001193125-26-083899, Item 8: each share of Class A common stock is "
                  "convertible, at the option of the holder, into 1,500 shares of Class B common "
                  "stock; Class B common stock possesses dividend and distribution rights equal to "
                  "one-fifteen-hundredth (1/1,500) of such rights of Class A common stock"),
    "V": Rule("as converted", "class A shares (the stored close is V's)",
              {"A": 1, "B": "tagged", "B-1": "tagged", "B-2": "tagged", "B-3": "tagged",
               "C": "tagged"}, None,
              "10-K 0001403161-26-000134, Item 8: each class's conversion rate into class A common "
              "stock, printed in the equity note and tagged v:CommonStockConversionRate in each "
              "10-K and 10-Q (class C 4.0000; class B-1 1.5400, B-2 1.4924 and B-3 1.4773 at "
              "2026-09-30, lowered with each U.S. litigation escrow deposit); series A, B and C "
              "preferred stay in the bridge as preferred stock at book value"),
    "CVNA": Rule("as filed, class B excluded", "class A shares",
                 {"A": 1, "B": "excluded"}, None,
                 "10-K 0001690820-26-000009, Item 8: holders of Class B common stock are not "
                 "entitled to receive dividends and would not be entitled to receive any "
                 "distributions upon the liquidation, dissolution or winding down of the Company "
                 "(their economic interest is the Class A Units of Carvana Group, a noncontrolling "
                 "interest in the bridge)"),
}


def file_name(ticker: str) -> str:
    return f"sec/{FILE_PREFIX}{ticker}.json"


def class_label(member: str) -> str | None:
    """The class a StatementClassOfStockAxis member names: 'A', 'B-1', 'C'."""
    local = member.split(":", 1)[-1]
    found = re.findall(r"Class([A-Z])(\d?)(?=[A-Z]|Member|$)", local)
    if not found:
        return None
    letter, digit = found[-1]
    return f"{letter}-{digit}" if digit else letter


def periodic_filings(pages: list[dict], since: str = FIRST_FILED) -> list[dict]:
    """Rule 1: the 10-K, 10-KT and 10-Q rows of the submissions pages
    (each a dict of parallel lists, as EDGAR serves them) filed from `since`, oldest first."""
    out = {}
    for page in pages:
        for vals in zip(page["accessionNumber"], page["filingDate"], page["reportDate"],
                        page["primaryDocument"], page["form"]):
            f = dict(zip(("accessionNumber", "filingDate", "reportDate", "primaryDocument", "form"), vals))
            if f["form"] in FORMS and f["filingDate"] >= since:
                out[f["accessionNumber"]] = f
    return sorted(out.values(), key=lambda f: (f["filingDate"], f["accessionNumber"]))


def instance_name(index: dict, primary_document: str) -> str | None:
    """Rule 2: the XBRL instance in a filing folder's index.json."""
    names = [i["name"] for i in index.get("directory", {}).get("item", [])]
    want = primary_document.rsplit(".", 1)[0] + "_htm.xml"
    if want in names:
        return want
    found = [n for n in names if n.endswith("_htm.xml")]
    if len(found) == 1:
        return found[0]
    plain = [n for n in names if n.endswith(".xml") and not LINKBASE.search(n)
             and n != "FilingSummary.xml" and not n.startswith("Financial_Report")]
    return plain[0] if len(plain) == 1 else None


def parse_classes(xml: bytes, cik: int) -> dict:
    """Rules 3 and 4: {"classes": [...], "rates": [...], "undimensioned": [...]}
    from one instance. Classes and rates are the registrant's own facts
    with exactly one StatementClassOfStockAxis member."""
    root = ET.fromstring(xml)
    contexts: dict[str, tuple[str | None, str]] = {}
    for ctx in root.iter(f"{XBRLI}context"):
        entity = ctx.find(f"{XBRLI}entity")
        ident = entity.find(f"{XBRLI}identifier") if entity is not None else None
        if ident is None or ctx.find(f"{XBRLI}scenario") is not None:
            continue
        try:
            if int(ident.text.strip()) != int(cik):
                continue
        except ValueError:
            continue
        seg = entity.find(f"{XBRLI}segment")
        members = list(seg) if seg is not None else []
        if len(members) > 1:
            continue
        member = None
        if members:
            m = members[0]
            if not (m.tag.endswith("explicitMember") and (m.get("dimension") or "").endswith(CLASS_AXIS)):
                continue
            member = (m.text or "").strip()
        period = ctx.find(f"{XBRLI}period")
        day = period.findtext(f"{XBRLI}instant") or period.findtext(f"{XBRLI}endDate")
        if day:
            contexts[ctx.get("id")] = (member, day.strip()[:10])
    classes: dict[str, dict] = {}
    rates, plain = [], []
    for el in root:
        if not el.tag.startswith("{"):
            continue
        ns, _, name = el.tag[1:].partition("}")
        ctx_id = el.get("contextRef")
        if ctx_id not in contexts or el.get(XSI_NIL) == "true" or not (el.text or "").strip():
            continue
        member, day = contexts[ctx_id]
        if name == COVER_TAG and ns.startswith(DEI_NS):
            value = float(el.text.strip())
            if member is None:
                plain.append({"as_of": day, "shares": value, "context": ctx_id})
                continue
            row = {"member": member, "share_class": class_label(member), "as_of": day,
                   "shares": value, "context": ctx_id}
            old = classes.get(member)
            if old is None or day > old["as_of"]:
                classes[member] = row
        elif name in RATE_TAGS and member is not None:
            rates.append({"member": member, "share_class": class_label(member), "date": day,
                          "rate": float(el.text.strip()), "tag": name, "namespace": ns,
                          "context": ctx_id})
    rates.sort(key=lambda r: (r["member"], r["date"]))
    return {"classes": sorted(classes.values(), key=lambda r: (r["share_class"] or "", r["member"])),
            "rates": rates,
            "undimensioned": plain}


def rate_for(rates: list[dict], share_class: str, as_of: str) -> dict | None:
    """The latest rate fact for a class dated on or before `as_of`."""
    got = [r for r in rates if r["share_class"] == share_class and r["date"] <= as_of]
    return max(got, key=lambda r: r["date"]) if got else None


def factor_of(rule: Rule, row: dict, rates: list[dict]) -> tuple[float | None, str]:
    """Rule 5: (factor, how it was found) for one class row."""
    f = rule.factor(row["share_class"])
    if f is None:
        return None, f"class {row['share_class']} not named by the company's rule"
    if f == "excluded":
        return 0.0, "excluded: no claim on dividends or liquidation proceeds"
    if f == "tagged":
        r = rate_for(rates, row["share_class"], row["as_of"])
        if r is None:
            return None, "no conversion rate tagged in this filing"
        return r["rate"], f"{r['tag']} {r['rate']:.4f} at {r['date']} ({r['context']})"
    if rule.default == 1 and not rule.factors:
        return 1.0, "equal rights"
    return float(f), ("charter ratio" if f != 1 else "the class the count is expressed in")


def summed_rows(ticker: str, doc: dict) -> list[dict]:
    """Rule 6: one dei-shaped row per filing whose classes all have a factor."""
    rule = RULES[ticker]
    out = []
    for f in doc["filings"]:
        if not f["classes"]:
            continue
        total, classes, ok = 0.0, [], True
        for c in f["classes"]:
            factor, how = factor_of(rule, c, f["rates"])
            classes.append({**c, "factor": factor, "factor_basis": how})
            if factor is None:
                ok = False
            else:
                total += c["shares"] * factor
        if not ok:
            continue
        as_of = max(c["as_of"] for c in f["classes"])
        val = round(total)          # a whole number of shares (Visa's rates have four decimals)
        out.append({"end": as_of, "val": val, "accn": f["accession"], "form": f["form"],
                    "filed": f["filed"], "src": f["source_url"], "classes": classes})
    return out


def class_rows(ticker: str, doc: dict) -> list[dict]:
    """Every class of every filing with its factor (None when missing), for raw.cover_shares."""
    rule = RULES[ticker]
    out = []
    for f in doc["filings"]:
        for c in f["classes"]:
            factor, how = factor_of(rule, c, f["rates"])
            out.append({"ticker": ticker, "as_of": c["as_of"], "shares": c["shares"],
                        "accession": f["accession"], "form": f["form"], "filed": f["filed"],
                        "share_class": c["share_class"], "member": c["member"],
                        "factor": factor, "factor_basis": how, "basis": rule.basis,
                        "source_url": f["source_url"], "context": c["context"]})
    return out


def load(extract_dir: Path, ticker: str) -> dict | None:
    p = Path(extract_dir) / file_name(ticker)
    return json.loads(p.read_text()) if p.exists() else None


def merge(company_facts: dict, ticker: str, doc: dict | None) -> dict:
    """The company facts with the summed counts added to
    dei:EntityCommonStockSharesOutstanding, for accessions the company facts
    do not already hold. The input is not changed."""
    if not doc:
        return company_facts
    dei = dict(company_facts.get("facts", {}).get("dei", {}))
    body = dei.get(COVER_TAG, {"label": None, "units": {}})
    rows = list(body.get("units", {}).get("shares", []))
    held = {r["accn"] for r in rows}
    rows += [r for r in summed_rows(ticker, doc) if r["accn"] not in held]
    dei[COVER_TAG] = {**body, "units": {**body.get("units", {}), "shares": rows}}
    return {**company_facts, "facts": {**company_facts.get("facts", {}), "dei": dei}}


def load_facts(extract_dir: Path, ticker: str) -> dict:
    """A company's facts from the extract with the summed cover counts merged in."""
    facts = json.loads((Path(extract_dir) / "sec" / f"companyfacts_{ticker}.json").read_text())
    return merge(facts, ticker, load(extract_dir, ticker))


def cover_rows(extract_dir: Path, ticker: str) -> list[dict]:
    """Every cover-page count row of a company: the company facts' own, plus the summed ones."""
    return (load_facts(extract_dir, ticker)["facts"].get("dei", {})
            .get(COVER_TAG, {}).get("units", {}).get("shares", []))


def latest_classes(extract_dir: Path, ticker: str) -> list[dict]:
    """The classes behind the latest summed count, with factors (empty for one class)."""
    rows = [r for r in cover_rows(extract_dir, ticker) if r.get("classes")]
    if not rows:
        return []
    top = max(rows, key=lambda r: (r["end"], r["filed"]))
    return [{**c, "accession": top["accn"], "form": top["form"], "filed": top["filed"],
             "source_url": top["src"]} for c in top["classes"]]


if __name__ == "__main__":   # python -m equity_desk.share_classes TICKER
    import sys

    from . import config

    ticker = sys.argv[1] if len(sys.argv) > 1 else "GOOGL"
    doc = load(config.EXTRACT_DIR, ticker)
    for r in summed_rows(ticker, doc or {"filings": []}):
        parts = " + ".join(f"{c['share_class']} {c['shares']:,.0f} x {c['factor']:g}" for c in r["classes"])
        print(r["filed"], r["form"], r["accn"], r["end"], f"{r['val']:,.0f} = {parts}")
