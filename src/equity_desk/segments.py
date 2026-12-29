"""Revenue by business segment, product or service and geography, read from
each 10-K's own XBRL instance.

The SEC company facts API keeps only facts without a dimension, so the
revenue a 10-K splits by segment, by product line or by country (each part a
fact in a context with a member on an axis) is not in them, as the per-class
share counts were not (share_classes.py). This module reads the parts from the
filings themselves.

The rule, in order:

1. Filings. Every 10-K and 10-KT in the company's full EDGAR submissions (the
   recent list and the older pages it names) filed from FIRST_FILED
   (2019-01-01). Amendments are left out.
2. Files. The filing folder's index.json names the XBRL instance (as for the
   share classes: <primary document>_htm.xml, or before inline XBRL the one
   .xml file that is not a linkbase), the presentation linkbase (_pre.xml) and
   the label linkbase (_lab.xml); a filing that has neither linkbase file
   embeds both in its schema (.xsd), which is read instead. Read through the
   same rate-limited, cached client as xbrl_instance.py.
3. Facts. The full-year facts (350 to 380 days) of the revenue concept's
   us-gaap tags (concepts.py: Revenues, RevenueFromContractWithCustomer...),
   in US dollars, whose context is the registrant (the filer's CIK), has no
   scenario, and has one of these sets of explicit dimensions:
     {axis: M}                                    a part M on one of AXES
     {axis: M, ConsolidationItemsAxis: OperatingSegmentsMember}
                                                  the same part, as a segment
     {axis: M, ConsolidationItemsAxis: E}         the elimination of part M's
                                                  intersegment revenue (E an
                                                  elimination member)
     {ConsolidationItemsAxis: R}                  a reconciling item R
                                                  (eliminations, corporate,
                                                  all other segments)
   Anything with another axis, or two of AXES at once (a product within a
   segment), is left out: the axis would not be one split of the total.
4. Breakdowns. One axis can carry two splits of the same revenue: Apple's
   ProductOrServiceAxis holds Products and Services (the income statement)
   and iPhone, Mac, iPad, Wearables and Services (the revenue note), and
   adding all seven counts Services twice. The presentation linkbase says
   which members each table (role) shows: in each role, the members under an
   axis's domain are one candidate breakdown (a member without a revenue fact
   is replaced by its own children, so a nested tree is read at the first
   level that has figures). For each axis, the filing's breakdown is the
   candidate with the most members that have a revenue fact for the filing's
   own fiscal year (ties: the first role in the linkbase). Only the members
   of that breakdown are counted; the other facts are stored with the reason
   they are not. On the business segment axis, the reconciling items of rule
   3 are counted when the breakdown's role lists their member.
4b. Subtotals. On the product and geography axes a table can list a
   subtotal or memo line beside its parts in one flat list (Meta's "US &
   Canada" and, inside it, "United States"). When the breakdown's members add
   up to more than 0.5% above the filing's own consolidated revenue for its
   year, the breakdown becomes the largest set of them that adds up to that
   revenue within 0.1% (the first in the table's order on a tie); the others
   are stored as subtotals or memo lines. Business segments are exclusive by
   definition, so segments above revenue are left as they are (intersegment
   sales the filing does not tag as eliminated).
5. Tag. Within an axis's breakdown, the first tag of the revenue concept's
   priority order that any counted member reports in the filing; the facts
   of other tags are stored, not counted.
6. Kind. A counted fact is a "segment" (a member, product or region), an
   "elimination" (a member whose name says elimination: intersegment
   revenue taken out) or "corporate" (corporate, all other segments and
   other reconciling items, by member name).
7. Parts. Across a company's filings, rows of one axis and kind that share
   a member or a label (case and spacing ignored) are one part, named by its
   newest label: a member renamed under the same printed name
   (srt:EuropeMember to us-gaap:EuropeMember at Johnson & Johnson) and a
   label reworded on the same member ("LinkedIn Corporation" to "LinkedIn"
   at Microsoft) each stay one part for growth and the chart.
8. Restated years. Each 10-K prints three (sometimes two) fiscal years, so a
   year is in more than one filing. raw.segment_facts keeps every filing's
   facts (the history); stg_segment_revenue keeps, for each company, axis
   and fiscal year, every counted fact of the latest filing that gives that
   axis for that year, so a resegmentation shows the restated split.

The trimmed facts, each filing's role member trees and member labels are
written to data/extract/sec/segments_<ticker>.json with each filing's
instance and linkbase URLs and retrieval date; the warehouse applies rules 4
to 6 (rows()) and stores raw.segment_facts; the dbt mart segment_revenue sums
each axis per year against the consolidated revenue (see the model).

Run:  python -m equity_desk.segments AAPL   (prints Apple's latest splits)
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from itertools import combinations
from pathlib import Path

from .concepts import CONCEPTS_BY_KEY
from .xbrl_instance import XBRLI, XSI_NIL, fiscal_year_of

FILE_PREFIX = "segments_"
FIRST_FILED = "2019-01-01"
FORMS = {"10-K", "10-KT"}
# Short name -> local name of the axis, in the order the card offers them.
AXES = {"segment": "StatementBusinessSegmentsAxis",
        "product": "ProductOrServiceAxis",
        "geography": "StatementGeographicalAxis"}
AXIS_BY_LOCAL = {v: k for k, v in AXES.items()}
AXIS_LABELS = {"segment": "Business segment", "product": "Product or service",
               "geography": "Geography"}
CONSOLIDATION_AXIS = "ConsolidationItemsAxis"
OPERATING_SEGMENTS = "OperatingSegmentsMember"
MIN_DAYS, MAX_DAYS = 350, 380
LINK = "{http://www.xbrl.org/2003/linkbase}"
XLINK = "{http://www.w3.org/1999/xlink}"
# The terse label is the one the 10-K's tables print; the standard label next.
LABEL_ROLES = ("http://www.xbrl.org/2003/role/terseLabel", "http://www.xbrl.org/2003/role/label")
# The revenue concept's tags, in its priority order (concepts.py).
REVENUE_TAGS = tuple(CONCEPTS_BY_KEY["revenue"].tags)
KINDS = ("segment", "elimination", "corporate")
# Rule 4b, on the axes whose tables print subtotals and memo lines beside
# their parts. Business segments are exclusive by definition (ASC 280), so
# segments adding up to more than revenue are intersegment sales, not a
# subtotal, and are left as they are.
SUBTOTAL_AXES = ("product", "geography")
SUBTOTAL_TOLERANCE = 0.005     # members above revenue by more than this...
SUBTOTAL_MATCH = 0.001         # ...and a set of them within this of it
MAX_SUBSET = 20
# Country members (ISO 3166 codes in the country taxonomy) that the filings
# use for revenue, by the names their 10-K tables print.
COUNTRIES = {"US": "United States", "CN": "China", "JP": "Japan", "GB": "United Kingdom",
             "DE": "Germany", "FR": "France", "CA": "Canada", "IE": "Ireland", "IN": "India",
             "TW": "Taiwan", "KR": "South Korea", "SG": "Singapore", "CH": "Switzerland",
             "NL": "Netherlands", "MX": "Mexico", "BR": "Brazil", "AU": "Australia",
             "IT": "Italy", "ES": "Spain", "HK": "Hong Kong", "IL": "Israel",
             "MY": "Malaysia", "BE": "Belgium", "SE": "Sweden", "PR": "Puerto Rico"}
# Standard members the company's own label file often leaves out.
STANDARD_LABELS = {"ProductMember": "Product", "ServiceMember": "Service",
                   "ServiceOtherMember": "Service and other", "NonUsMember": "Non-US",
                   "CorporateNonSegmentMember": "Corporate, non-segment",
                   "IntersegmentEliminationMember": "Intersegment elimination",
                   "AllOtherSegmentsMember": "All other segments",
                   "ConsolidationEliminationsMember": "Consolidation eliminations",
                   "MaterialReconcilingItemsMember": "Material reconciling items",
                   "SegmentReconcilingItemsMember": "Segment reconciling items",
                   "EuropeMember": "Europe", "AmericasMember": "Americas",
                   "AsiaPacificMember": "Asia Pacific", "AsiaMember": "Asia",
                   "LatinAmericaMember": "Latin America", "NorthAmericaMember": "North America",
                   "EMEAMember": "EMEA", "OtherCountriesMember": "Other countries"}


def local(qname: str) -> str:
    """'us-gaap:ProductMember' and 'us-gaap_ProductMember' -> 'ProductMember'."""
    return qname.split(":", 1)[-1]


def is_elimination(member: str) -> bool:
    """An elimination member by its name ('IntersegmentEliminationMember',
    'ConsolidationEliminationsMember'), not a gross figure named for what it
    excludes ('OperatingSegmentsExcludingIntersegmentEliminationMember')."""
    name = local(member)
    return "Elimination" in name and "Excluding" not in name


def kind_of(member: str) -> str:
    """Rule 6: the kind of a counted member, by its local name."""
    name = local(member)
    if is_elimination(member):
        return "elimination"
    if (name in ("CorporateNonSegmentMember", "AllOtherSegmentsMember",
                 "SegmentReconcilingItemsMember", "MaterialReconcilingItemsMember")
            or "Corporate" in name or "ReconcilingItem" in name):
        return "corporate"
    return "segment"


def is_reconciling(member: str) -> bool:
    """A ConsolidationItemsAxis member that reconciles segments to the total."""
    return local(member) != OPERATING_SEGMENTS and kind_of(member) != "segment"


def humanise(member: str) -> str:
    """A label from a member's name where the filing's label file has none:
    'country:US' -> 'United States', 'msft:XBOXMember' -> 'XBOX'."""
    prefix, _, name = member.rpartition(":")
    if prefix == "country":
        return COUNTRIES.get(name, name)
    if name in STANDARD_LABELS:
        return STANDARD_LABELS[name]
    name = re.sub(r"(Segment)?Member$", "", name)
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name).split()
    return " ".join(words) or member


def label_of(member: str, labels: dict[str, dict]) -> str:
    """A member's label: a country's name for a country code, else the
    filing's terse label (the one its tables print), a standard member's
    short name, the filing's standard label, or the name split into words."""
    prefix, _, name = member.rpartition(":")
    own = labels.get(name, {})
    if prefix == "country":
        return humanise(member)
    if own.get("terse"):
        return own["terse"]
    if name in STANDARD_LABELS:
        return STANDARD_LABELS[name]
    return own.get("label") or humanise(member)


def part_key(label: str) -> str:
    """A part's identity across filings: its label, case and spacing
    ignored. Filers rename members ('srt:EuropeMember' became
    'us-gaap:EuropeMember' at Johnson & Johnson) but keep the printed name,
    so growth and the chart follow the name."""
    return " ".join(label.lower().split())


def file_name(ticker: str) -> str:
    return f"sec/{FILE_PREFIX}{ticker}.json"


def tenk_filings(pages: list[dict], since: str = FIRST_FILED) -> list[dict]:
    """Rule 1: the 10-K and 10-KT rows of the submissions pages filed from
    `since`, oldest first."""
    out = {}
    for page in pages:
        for vals in zip(page["accessionNumber"], page["filingDate"], page["reportDate"],
                        page["primaryDocument"], page["form"]):
            f = dict(zip(("accessionNumber", "filingDate", "reportDate", "primaryDocument", "form"),
                         vals))
            if f["form"] in FORMS and f["filingDate"] >= since:
                out[f["accessionNumber"]] = f
    return sorted(out.values(), key=lambda f: (f["filingDate"], f["accessionNumber"]))


def linkbase_names(index: dict) -> list[str]:
    """Rule 2: the presentation and label linkbases, or the schema that embeds them."""
    names = [i["name"] for i in index.get("directory", {}).get("item", [])]
    found = [n for n in names if n.endswith(("_pre.xml", "_lab.xml"))]
    return sorted(found) or [n for n in names if n.endswith(".xsd")][:1]


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def parse_facts(xml: bytes, cik: int, tags=REVENUE_TAGS) -> dict:
    """Rule 3: {"facts": [...], "totals": [...]} from one instance. A fact is
    {axis, member, consolidation, tag, start, end, val, context}; `axis` is
    None for a reconciling item. `totals` are the undimensioned full-year
    revenue facts of the same tags (the consolidated figure the instance
    itself gives)."""
    root = ET.fromstring(xml)
    contexts: dict[str, tuple] = {}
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
        period = ctx.find(f"{XBRLI}period")
        start, end = period.findtext(f"{XBRLI}startDate"), period.findtext(f"{XBRLI}endDate")
        if not start or not end:
            continue
        start, end = start.strip()[:10], end.strip()[:10]
        if not MIN_DAYS <= _days(start, end) <= MAX_DAYS:
            continue
        seg = entity.find(f"{XBRLI}segment")
        members = list(seg) if seg is not None else []
        if any(not m.tag.endswith("explicitMember") for m in members):
            continue
        dims = {local(m.get("dimension") or ""): (m.text or "").strip() for m in members}
        if len(dims) != len(members):
            continue
        cons = dims.pop(CONSOLIDATION_AXIS, None)
        axes = [a for a in dims if a in AXIS_BY_LOCAL]
        if len(dims) != len(axes) or len(axes) > 1:
            continue                        # another axis, or two of AXES at once
        if not axes:
            if cons is None:
                contexts[ctx.get("id")] = ("total", None, None, None, start, end)
            elif is_reconciling(cons):
                contexts[ctx.get("id")] = ("fact", None, cons, cons, start, end)
            continue
        axis = AXIS_BY_LOCAL[axes[0]]
        member = dims[axes[0]]
        if cons is None or local(cons) == OPERATING_SEGMENTS:
            contexts[ctx.get("id")] = ("fact", axis, member, cons, start, end)
        elif is_elimination(cons):
            contexts[ctx.get("id")] = ("fact", axis, member, cons, start, end)
    usd = set()
    for unit in root.iter(f"{XBRLI}unit"):
        measures = [m.text.strip() for m in unit.iter(f"{XBRLI}measure")]
        if measures == ["iso4217:USD"] and unit.find(f"{XBRLI}divide") is None:
            usd.add(unit.get("id"))
    facts, totals, seen = [], [], set()
    for el in root:
        if not el.tag.startswith("{"):
            continue
        ns, _, name = el.tag[1:].partition("}")
        if name not in tags or "us-gaap" not in ns:
            continue
        got = contexts.get(el.get("contextRef"))
        if got is None or el.get("unitRef") not in usd or el.get(XSI_NIL) == "true":
            continue
        text = (el.text or "").strip()
        if not text:
            continue
        value = float(text)
        val = int(value) if value.is_integer() else value
        what, axis, member, cons, start, end = got
        if what == "total":
            key = ("total", name, start, end)
            if key not in seen:
                seen.add(key)
                totals.append({"tag": name, "start": start, "end": end, "val": val,
                               "context": el.get("contextRef")})
            continue
        key = (axis, member, cons, name, start, end)
        if key in seen:
            continue                        # the same fact shown in another table
        seen.add(key)
        facts.append({"axis": axis, "member": member, "consolidation": cons, "tag": name,
                      "start": start, "end": end, "val": val, "context": el.get("contextRef")})
    return {"facts": facts, "totals": totals}


def _qname_of_href(href: str) -> str:
    """'aapl-20260926.xsd#aapl_IPhoneMember' -> 'aapl:IPhoneMember'."""
    frag = href.rsplit("#", 1)[-1]
    prefix, _, name = frag.partition("_")
    return f"{prefix}:{name}" if name else frag


def parse_roles(xml: bytes) -> list[dict]:
    """Rule 4's input: for each presentation role, each axis of AXES (and the
    ConsolidationItemsAxis) with its member tree under the domain, as
    {"role": uri, "axes": {short: tree}, "reconciling": [member, ...]};
    a tree is [[member, subtree], ...] in the role's order."""
    root = ET.fromstring(xml)
    out = []
    for link in root.iter(f"{LINK}presentationLink"):
        locs = {loc.get(f"{XLINK}label"): _qname_of_href(loc.get(f"{XLINK}href") or "")
                for loc in link.iter(f"{LINK}loc")}
        kids: dict[str, list] = {}
        for arc in link.iter(f"{LINK}presentationArc"):
            a, b = locs.get(arc.get(f"{XLINK}from")), locs.get(arc.get(f"{XLINK}to"))
            if a and b:
                kids.setdefault(a, []).append((float(arc.get("order") or 0), b))

        def tree(node: str, depth: int = 0) -> list:
            if depth > 8:
                return []
            return [[c, tree(c, depth + 1)] for _, c in sorted(kids.get(node, []), key=lambda x: x[0])]

        axes, reconciling = {}, []
        for node in kids:
            name = local(node)
            if name in AXIS_BY_LOCAL:
                top = tree(node)
                # The axis's children are its domain; the members sit under it.
                members = [m for d in top for m in d[1]] if all(local(d[0]).endswith("Domain")
                                                                 for d in top) else top
                if members:
                    axes[AXIS_BY_LOCAL[name]] = members
            elif name == CONSOLIDATION_AXIS:
                def flat(t):
                    for m, sub in t:
                        yield m
                        yield from flat(sub)
                reconciling = [m for m in flat(tree(node)) if is_reconciling(m)]
        if axes:
            out.append({"role": link.get(f"{XLINK}role"), "axes": axes,
                        "reconciling": reconciling})
    return out


def parse_labels(xml: bytes, members: set[str]) -> dict[str, dict[str, str]]:
    """The terse and standard labels of each of `members` (local names) in a
    label linkbase, as {name: {"terse": ..., "label": ...}}, a standard
    label without its trailing ' [Member]'."""
    root = ET.fromstring(xml)
    keys = dict(zip(LABEL_ROLES, ("terse", "label")))
    out: dict[str, dict[str, str]] = {}
    for link in root.iter(f"{LINK}labelLink"):
        locs = {loc.get(f"{XLINK}label"): _qname_of_href(loc.get(f"{XLINK}href") or "")
                for loc in link.iter(f"{LINK}loc")}
        res: dict[str, list] = {}
        for lab in link.iter(f"{LINK}label"):
            res.setdefault(lab.get(f"{XLINK}label"), []).append(
                (lab.get(f"{XLINK}role"), "".join(lab.itertext()).strip()))
        for arc in link.iter(f"{LINK}labelArc"):
            q = locs.get(arc.get(f"{XLINK}from"))
            if q is None or local(q) not in members:
                continue
            for role, text in res.get(arc.get(f"{XLINK}to"), []):
                if role in keys and text:
                    out.setdefault(local(q), {})[keys[role]] = re.sub(r"\s*\[Member\]$", "", text)
    return out


# ------------------------------------------------------------ rules 4 to 6
def expand(tree: list, has_fact) -> list[str]:
    """Rule 4: the members of a role's tree, a member without a fact replaced
    by its children (recursively)."""
    out = []
    for m, sub in tree:
        if has_fact(m):
            out.append(m)
        elif sub:
            out.extend(expand(sub, has_fact))
    return out


def filing_year_end(filing: dict) -> str | None:
    """The end of the filing's own fiscal year: the latest end among its
    consolidated revenue facts, else among its facts."""
    ends = [t["end"] for t in filing.get("totals", [])] or [f["end"] for f in filing["facts"]]
    return max(ends) if ends else None


def choose(filing: dict) -> dict[str, dict]:
    """Rules 4 and 5 for one filing: {axis: {"role", "members" (local names),
    "tag", "reconciling" (local names)}} for each axis with a breakdown."""
    year_end = filing_year_end(filing)
    by_axis: dict[str, set] = {}
    for f in filing["facts"]:
        if f["axis"] and f["end"] == year_end:
            by_axis.setdefault(f["axis"], set()).add(local(f["member"]))
    out = {}
    for axis in AXES:
        present = by_axis.get(axis, set())
        if not present:
            continue
        best = None
        for i, role in enumerate(filing["roles"]):
            tree = role["axes"].get(axis)
            if not tree:
                continue
            members = []
            for m in expand(tree, lambda q: local(q) in present):
                if local(m) in present and local(m) not in members:
                    members.append(local(m))
            score = (len(members), -i)
            if members and (best is None or score > best[0]):
                best = (score, role, members)
        if best is None:
            continue
        _, role, members = best
        counted_tags = [f["tag"] for f in filing["facts"]
                        if f["axis"] == axis and local(f["member"]) in members]
        tag = next((t for t in REVENUE_TAGS if t in counted_tags), None)
        left_out: list[str] = []
        if axis in SUBTOTAL_AXES:
            members, left_out = drop_subtotals(filing, axis, members, tag, year_end)
        out[axis] = {"role": role["role"], "members": members, "tag": tag, "left_out": left_out,
                     "reconciling": [local(m) for m in role["reconciling"]]
                     if axis == "segment" else []}
    return out


def own_total(filing: dict, tag: str | None, end: str) -> float | None:
    """The filing's own consolidated revenue for the year ending `end`: the
    undimensioned fact of `tag`, else of the first revenue tag it has."""
    got = {t["tag"]: t["val"] for t in filing.get("totals", []) if t["end"] == end}
    for t in ([tag] if tag else []) + list(REVENUE_TAGS):
        if t in got:
            return float(got[t])
    return None


def drop_subtotals(filing: dict, axis: str, members: list[str], tag: str | None,
                   year_end: str) -> tuple[list[str], list[str]]:
    """Rule 4b: a product or geography table can print a subtotal or a memo
    line beside its parts in one flat list (Meta's 'US & Canada' and, inside
    it, 'United States'; Booking's 'Non-US' and, inside it, the Netherlands).
    When the members add up to more than SUBTOTAL_TOLERANCE above the
    filing's own consolidated revenue for its year, the breakdown is the
    largest set of them (the first in the table's order on a tie) that adds
    up to that revenue within SUBTOTAL_MATCH; the others are left out as
    subtotals or memo lines. With no such set, or more than MAX_SUBSET
    members, the members stay as they are (and the mart names the excess)."""
    total = own_total(filing, tag, year_end)
    vals = {local(f["member"]): float(f["val"]) for f in filing["facts"]
            if f["axis"] == axis and f["consolidation"] is None and f["tag"] == tag
            and f["end"] == year_end}
    have = [m for m in members if m in vals]
    if not total or total <= 0 or len(have) > MAX_SUBSET \
            or sum(vals[m] for m in have) <= total * (1 + SUBTOTAL_TOLERANCE):
        return members, []
    for k in range(len(have) - 1, 1, -1):
        for combo in combinations(have, k):
            if abs(sum(vals[m] for m in combo) - total) <= SUBTOTAL_MATCH * total:
                keep = [m for m in members if m in combo]
                return keep, [m for m in members if m not in combo]
    return members, []


def filing_rows(ticker: str, filing: dict) -> list[dict]:
    """Every fact of one filing as a raw.segment_facts row, with whether it
    is counted and, if not, why (rules 4 to 7)."""
    chosen = choose(filing)
    labels = filing.get("labels", {})
    plain = {(f["axis"], local(f["member"]), f["tag"], f["start"], f["end"])
             for f in filing["facts"] if f["axis"] and f["consolidation"] is None}
    rows = []
    for f in filing["facts"]:
        axis = f["axis"] or "segment"
        pick = chosen.get(axis)
        name = local(f["member"])
        cons = f["consolidation"]
        elimination_of_part = f["axis"] is not None and cons is not None \
            and local(cons) != OPERATING_SEGMENTS
        if pick is None:
            note = "no table of the filing lists this axis's members for its fiscal year"
        elif f["axis"] is None and name not in pick["reconciling"]:
            note = "reconciling item not in the segment table's role"
        elif f["axis"] is not None and name in pick["left_out"]:
            note = "a subtotal or memo line: the table's other members add up to the filing's revenue"
        elif f["axis"] is not None and name not in pick["members"]:
            note = "member of another breakdown of the axis"
        elif f["tag"] != pick["tag"]:
            note = f"tag {f['tag']}, the breakdown is counted on {pick['tag']}"
        elif (f["axis"] and cons is not None and local(cons) == OPERATING_SEGMENTS
              and (f["axis"], name, f["tag"], f["start"], f["end"]) in plain):
            note = "the same part is given without the operating segments member"
        else:
            note = None
        if f["axis"] is None:
            kind = kind_of(f["member"])
        elif elimination_of_part:
            kind = "elimination"
        else:
            kind = kind_of(f["member"])
        member = f["member"] if not elimination_of_part else f"{f['member']}|{cons}"
        label = label_of(f["member"], labels)
        if elimination_of_part:
            label = f"{label}: {label_of(cons, labels)}"
        label = " ".join(label.split())
        rows.append({
            "ticker": ticker, "axis": axis, "member": member, "label": label,
            "part": part_key(label), "kind": kind,
            "counted": note is None, "note": note, "tag": f["tag"],
            "period_start": f["start"], "period_end": f["end"],
            "fiscal_year": fiscal_year_of(f["end"]), "value": float(f["val"]),
            "context": f["context"], "role": pick["role"] if pick else None,
            "accession": filing["accession"], "form": filing["form"], "filed": filing["filed"],
            "source_url": filing["source_url"], "retrieved_at": filing.get("retrieved_at"),
        })
    return rows


def assign_parts(rows_: list[dict]) -> list[dict]:
    """Rule 7: rows of one axis and kind that share a member or a label key
    are one part, named by the label key of its newest row."""
    parent: dict = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in rows_:
        a = find(("m", r["axis"], r["kind"], r["member"]))
        b = find(("l", r["axis"], r["kind"], r["part"]))
        if a != b:
            parent[a] = b
    newest: dict = {}
    for r in rows_:
        root = find(("m", r["axis"], r["kind"], r["member"]))
        if root not in newest or (r["filed"], r["accession"]) > newest[root][0]:
            newest[root] = ((r["filed"], r["accession"]), r["part"])
    for r in rows_:
        r["part"] = newest[find(("m", r["axis"], r["kind"], r["member"]))][1]
    return rows_


def rows(ticker: str, doc: dict | None) -> list[dict]:
    """Every filing's rows for raw.segment_facts, parts joined across filings."""
    return assign_parts([r for f in (doc or {}).get("filings", []) for r in filing_rows(ticker, f)])


def latest(rows_: list[dict]) -> list[dict]:
    """Rule 8: for each axis and fiscal year, the counted rows of the latest
    filing that gives that axis for that year."""
    best: dict[tuple, tuple] = {}
    for r in rows_:
        if r["counted"]:
            k = (r["ticker"], r["axis"], r["fiscal_year"])
            best[k] = max(best.get(k, ("", "")), (r["filed"], r["accession"]))
    return [r for r in rows_ if r["counted"]
            and (r["filed"], r["accession"]) == best[(r["ticker"], r["axis"], r["fiscal_year"])]]


def load(extract_dir: Path, ticker: str) -> dict | None:
    p = Path(extract_dir) / file_name(ticker)
    return json.loads(p.read_text()) if p.exists() else None


# ------------------------------------------------------------ the warehouse
PART_COLUMNS = ("fiscal_year", "member", "part", "label", "kind", "tag", "value", "accession", "filed",
                "source_url", "share_of_revenue", "prior_value", "growth", "period_end")
YEAR_COLUMNS = ("fiscal_year", "segments", "segments_sum", "eliminations", "corporate",
                "parts_sum", "revenue", "revenue_tag", "revenue_accession", "gap", "gap_pct",
                "reason", "accession", "period_end")


def axes_of(con, ticker: str) -> list[str]:
    """The axes a company has parts on, in AXES order."""
    got = {r[0] for r in con.execute(
        "SELECT DISTINCT axis FROM mart.segment_revenue WHERE ticker = ?", [ticker]).fetchall()}
    return [a for a in AXES if a in got]


def parts(con, ticker: str, axis: str) -> list[dict]:
    """stg_segment_revenue rows of one company and axis, by year and value."""
    rows = con.execute(
        f"SELECT {', '.join(PART_COLUMNS)} FROM staging.stg_segment_revenue "
        "WHERE ticker = ? AND axis = ? ORDER BY fiscal_year, value DESC, member",
        [ticker, axis]).fetchall()
    return [dict(zip(PART_COLUMNS, r)) for r in rows]


def years(con, ticker: str, axis: str) -> list[dict]:
    """mart.segment_revenue rows of one company and axis, oldest first."""
    rows = con.execute(
        f"SELECT {', '.join(YEAR_COLUMNS)} FROM mart.segment_revenue "
        "WHERE ticker = ? AND axis = ? ORDER BY fiscal_year", [ticker, axis]).fetchall()
    return [dict(zip(YEAR_COLUMNS, r)) for r in rows]


def coverage(con) -> dict[str, list[str]]:
    """{axis: [tickers with parts on it]} and "none": the companies without any."""
    have = con.execute("SELECT axis, list(DISTINCT ticker ORDER BY ticker) FROM mart.segment_revenue "
                       "GROUP BY axis").fetchall()
    out = {a: [] for a in AXES}
    out.update({a: list(t) for a, t in have})
    every = [r[0] for r in con.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall()]
    seen = {t for ts in out.values() for t in ts}
    out["none"] = [t for t in every if t not in seen]
    return out


if __name__ == "__main__":   # python -m equity_desk.segments TICKER
    import sys

    from . import config

    ticker = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    got = latest(rows(ticker, load(config.EXTRACT_DIR, ticker)))
    for axis in AXES:
        years = sorted({r["fiscal_year"] for r in got if r["axis"] == axis})
        if not years:
            print(f"{axis}: none")
            continue
        y = years[-1]
        parts = [r for r in got if r["axis"] == axis and r["fiscal_year"] == y]
        print(f"{axis} FY{y} ({parts[0]['accession']}): "
              + "; ".join(f"{r['label']} {r['value'] / 1e6:,.0f}" for r in parts)
              + f" = {sum(r['value'] for r in parts) / 1e6:,.0f}")
