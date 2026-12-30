"""Revenue by segment, product and geography (segments.py, stg_segment_revenue,
mart.segment_revenue, the Segments card).

Worked by hand from the 10-Ks (the tables quoted below are in the filing
library, data/library):

Apple, fiscal 2025 (year ended 27 September 2025), from its FY2026 10-K
0000320193-26-000026, Item 7 "Products and Services Performance" and Note 2,
net sales by category, US$ millions:

    iPhone                              209,586   (2024: 201,183)
    Mac                                  33,708   (2024:  29,984)
    iPad                                 28,023   (2024:  26,694)
    Wearables, Home and Accessories      35,686   (2024:  37,005)
    Services                            109,158   (2024:  96,169)
    Total net sales                     416,161

    209,586 + 33,708 + 28,023 + 35,686 + 109,158 = 416,161, the total exactly.
    iPhone's share: 209,586 / 416,161 = 50.36%; its growth:
    209,586 / 201,183 - 1 = 4.18% (the 10-K prints 4%).

Microsoft, fiscal 2025 (year ended 30 June 2025), from its FY2026 10-K
0001193125-26-323660, Note 19 (segment information), US$ millions:

    Productivity and Business Processes 120,810   (2024: 106,820)
    Intelligent Cloud                   106,265   (2024:  87,464)
    More Personal Computing              54,649   (2024:  50,838)
    Total revenue                       281,724

    120,810 + 106,265 + 54,649 = 281,724, the total exactly. Intelligent
    Cloud's growth: 106,265 / 87,464 - 1 = 21.50%. Microsoft moved products
    between segments in fiscal 2025, and its FY2025 10-K restated fiscal 2024:
    its FY2024 10-K had Intelligent Cloud at 105,362, the restated figure is
    87,464. The latest 10-K that prints a year gives its split, so FY2024
    reads 87,464 and the 105,362 stays in raw.segment_facts as history.

Segment operating income, fiscal 2025, US$ millions. Microsoft, the same
Note 19 (it allocates its corporate costs, so nothing is left to reconcile):

                                        Revenue  Operating income   Margin
    Productivity and Business Processes 120,810            69,773   57.75%
    Intelligent Cloud                   106,265            44,589   41.96%
    More Personal Computing              54,649            14,166   25.92%
    Total                               281,724           128,528   45.62%

    69,773 + 44,589 + 14,166 = 128,528, the income statement's operating
    income exactly. Productivity's margin: 69,773 / 120,810 = 57.75%; its
    share of profit 69,773 / 128,528 = 54.29% on 42.88% of revenue.

Apple, the same FY2026 10-K, Note 13 (segment information), whose segment
table has a Corporate column:

                            Net sales  Operating income   Margin
    Americas                  178,353            72,480   40.64%
    Europe                    111,032            47,739   43.00%
    Greater China              64,377            26,917   41.81%
    Japan                      28,703            13,955   48.62%
    Rest of Asia Pacific       33,696            14,586   43.29%
    Segments                  416,161           175,677
    Corporate                       -           (42,627)
    Total                     416,161           133,050   31.97%

    72,480 + 47,739 + 26,917 + 13,955 + 14,586 = 175,677. Corporate is
    research and development of 34,550 and general and administrative of
    8,077, together 42,627. 175,677 - 42,627 = 133,050, operating income
    exactly. The Americas: 72,480 / 178,353 = 40.64%, 72,480 / 175,677 =
    41.26% of the segments' profit on 178,353 / 416,161 = 42.86% of revenue.
"""

from __future__ import annotations

import json

import pytest

from equity_desk import config, segments as sg
from equity_desk.views import segments as sv

CIK = 999

# A toy instance: two segments (A, B) with an intersegment elimination, a
# product axis that carries both a Product/Service split and two product
# lines, and facts the rules must leave out.
INSTANCE = f"""<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
  xmlns:us-gaap="http://fasb.org/us-gaap/2025"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
  <xbrli:unit id="eur"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
  {{contexts}}
  <us-gaap:Revenues contextRef="total" unitRef="usd">100</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="segA" unitRef="usd">70</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="segB" unitRef="usd">40</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="elim" unitRef="usd">-10</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="segAgross" unitRef="usd">75</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="product" unitRef="usd">60</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="service" unitRef="usd">40</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="line1" unitRef="usd">35</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="line2" unitRef="usd">25</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="aInProduct" unitRef="usd">30</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="entity" unitRef="usd">55</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="quarter" unitRef="usd">20</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="other" unitRef="usd">12</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="segB" unitRef="eur">36</us-gaap:Revenues>
  <us-gaap:Revenues contextRef="line1" unitRef="usd" xsi:nil="true"/>
  <us-gaap:Revenues contextRef="segAprior" unitRef="usd">50</us-gaap:Revenues>
</xbrli:xbrl>"""


def _context(cid: str, dims: dict, start="2025-01-01", end="2025-12-31", cik=CIK) -> str:
    seg = "".join(f'<xbrldi:explicitMember dimension="{d}">{m}</xbrldi:explicitMember>'
                  for d, m in dims.items())
    seg = f"<xbrli:segment>{seg}</xbrli:segment>" if seg else ""
    return (f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier '
            f'scheme="http://www.sec.gov/CIK">{cik:010d}</xbrli:identifier>{seg}</xbrli:entity>'
            f"<xbrli:period><xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}"
            "</xbrli:endDate></xbrli:period></xbrli:context>")


SEG, PROD, CONS = "us-gaap:StatementBusinessSegmentsAxis", "srt:ProductOrServiceAxis", "srt:ConsolidationItemsAxis"
CONTEXTS = "".join([
    _context("total", {}),
    _context("segA", {SEG: "toy:AMember", CONS: "us-gaap:OperatingSegmentsMember"}),
    _context("segB", {SEG: "toy:BMember"}),
    _context("elim", {CONS: "us-gaap:IntersegmentEliminationMember"}),
    # A gross figure named for what it excludes: not an elimination, left out.
    _context("segAgross", {SEG: "toy:AMember",
                           CONS: "toy:OperatingSegmentsExcludingIntersegmentEliminationMember"}),
    _context("product", {PROD: "us-gaap:ProductMember"}),
    _context("service", {PROD: "us-gaap:ServiceMember"}),
    _context("line1", {PROD: "toy:LineOneMember"}),
    _context("line2", {PROD: "toy:LineTwoMember"}),
    # Left out: two of the axes at once, another axis, a quarter, another filer.
    _context("aInProduct", {SEG: "toy:AMember", PROD: "us-gaap:ProductMember"}),
    _context("entity", {"dei:LegalEntityAxis": "toy:SubsidiaryMember"}),
    _context("quarter", {SEG: "toy:AMember"}, start="2025-10-01"),
    _context("other", {SEG: "toy:AMember"}, cik=123),
    _context("segAprior", {SEG: "toy:AMember"}, start="2024-01-01", end="2024-12-31"),
])

PRESENTATION = """<?xml version="1.0"?>
<link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">
  <link:presentationLink xlink:role="http://toy/role/IncomeStatement">
    <link:loc xlink:label="ax" xlink:href="srt.xsd#srt_ProductOrServiceAxis"/>
    <link:loc xlink:label="dom" xlink:href="srt.xsd#srt_ProductsAndServicesDomain"/>
    <link:loc xlink:label="p" xlink:href="us-gaap.xsd#us-gaap_ProductMember"/>
    <link:loc xlink:label="s" xlink:href="us-gaap.xsd#us-gaap_ServiceMember"/>
    <link:presentationArc xlink:from="ax" xlink:to="dom" order="1"/>
    <link:presentationArc xlink:from="dom" xlink:to="p" order="1"/>
    <link:presentationArc xlink:from="dom" xlink:to="s" order="2"/>
  </link:presentationLink>
  <link:presentationLink xlink:role="http://toy/role/RevenueByLine">
    <link:loc xlink:label="ax" xlink:href="srt.xsd#srt_ProductOrServiceAxis"/>
    <link:loc xlink:label="dom" xlink:href="srt.xsd#srt_ProductsAndServicesDomain"/>
    <link:loc xlink:label="p" xlink:href="us-gaap.xsd#us-gaap_ProductMember"/>
    <link:loc xlink:label="l1" xlink:href="toy.xsd#toy_LineOneMember"/>
    <link:loc xlink:label="l2" xlink:href="toy.xsd#toy_LineTwoMember"/>
    <link:loc xlink:label="s" xlink:href="us-gaap.xsd#us-gaap_ServiceMember"/>
    <link:presentationArc xlink:from="ax" xlink:to="dom" order="1"/>
    <link:presentationArc xlink:from="dom" xlink:to="p" order="1"/>
    <link:presentationArc xlink:from="p" xlink:to="l1" order="1"/>
    <link:presentationArc xlink:from="p" xlink:to="l2" order="2"/>
    <link:presentationArc xlink:from="dom" xlink:to="s" order="2"/>
  </link:presentationLink>
  <link:presentationLink xlink:role="http://toy/role/Segments">
    <link:loc xlink:label="ax" xlink:href="us-gaap.xsd#us-gaap_StatementBusinessSegmentsAxis"/>
    <link:loc xlink:label="dom" xlink:href="us-gaap.xsd#us-gaap_SegmentDomain"/>
    <link:loc xlink:label="a" xlink:href="toy.xsd#toy_AMember"/>
    <link:loc xlink:label="b" xlink:href="toy.xsd#toy_BMember"/>
    <link:loc xlink:label="cx" xlink:href="srt.xsd#srt_ConsolidationItemsAxis"/>
    <link:loc xlink:label="cd" xlink:href="srt.xsd#srt_ConsolidationItemsDomain"/>
    <link:loc xlink:label="op" xlink:href="us-gaap.xsd#us-gaap_OperatingSegmentsMember"/>
    <link:loc xlink:label="el" xlink:href="us-gaap.xsd#us-gaap_IntersegmentEliminationMember"/>
    <link:presentationArc xlink:from="ax" xlink:to="dom" order="1"/>
    <link:presentationArc xlink:from="dom" xlink:to="a" order="1"/>
    <link:presentationArc xlink:from="dom" xlink:to="b" order="2"/>
    <link:presentationArc xlink:from="cx" xlink:to="cd" order="1"/>
    <link:presentationArc xlink:from="cd" xlink:to="op" order="1"/>
    <link:presentationArc xlink:from="cd" xlink:to="el" order="2"/>
  </link:presentationLink>
</link:linkbase>"""

LABELS = """<?xml version="1.0"?>
<link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">
  <link:labelLink xlink:role="http://www.xbrl.org/2003/role/link">
    <link:loc xlink:label="a" xlink:href="toy.xsd#toy_AMember"/>
    <link:label xlink:label="a_lbl" xlink:role="http://www.xbrl.org/2003/role/label">Alpha Segment [Member]</link:label>
    <link:label xlink:label="a_lbl" xlink:role="http://www.xbrl.org/2003/role/terseLabel">Alpha</link:label>
    <link:labelArc xlink:from="a" xlink:to="a_lbl"/>
    <link:loc xlink:label="l1" xlink:href="toy.xsd#toy_LineOneMember"/>
    <link:label xlink:label="l1_lbl" xlink:role="http://www.xbrl.org/2003/role/label">Line One [Member]</link:label>
    <link:labelArc xlink:from="l1" xlink:to="l1_lbl"/>
  </link:labelLink>
</link:linkbase>"""


@pytest.fixture(scope="module")
def toy() -> dict:
    parsed = sg.parse_facts(INSTANCE.replace("{contexts}", CONTEXTS).encode(), CIK)
    return {"accession": "0000999-26-000001", "form": "10-K", "filed": "2026-02-15",
            "source_url": "https://example.test/toy_htm.xml", "retrieved_at": "2026-12-22",
            "roles": sg.parse_roles(PRESENTATION.encode()),
            "labels": sg.parse_labels(LABELS.encode(), {"AMember", "LineOneMember"}), **parsed}


def test_parser_keeps_registrant_full_year_facts_on_the_axes(toy):
    got = {(f["axis"], f["member"], f["consolidation"], f["end"]): f["val"] for f in toy["facts"]}
    assert got == {
        ("segment", "toy:AMember", "us-gaap:OperatingSegmentsMember", "2025-12-31"): 70,
        ("segment", "toy:BMember", None, "2025-12-31"): 40,
        (None, "us-gaap:IntersegmentEliminationMember", "us-gaap:IntersegmentEliminationMember",
         "2025-12-31"): -10,
        ("product", "us-gaap:ProductMember", None, "2025-12-31"): 60,
        ("product", "us-gaap:ServiceMember", None, "2025-12-31"): 40,
        ("product", "toy:LineOneMember", None, "2025-12-31"): 35,
        ("product", "toy:LineTwoMember", None, "2025-12-31"): 25,
        ("segment", "toy:AMember", None, "2024-12-31"): 50,
    }
    # Left out: the gross figure named 'excluding eliminations', a product
    # within a segment, a legal entity, a quarter, another filer, euros, nil.
    assert [t["val"] for t in toy["totals"]] == [100]
    assert sg.is_elimination("us-gaap:IntersegmentEliminationMember")
    assert not sg.is_elimination("toy:OperatingSegmentsExcludingIntersegmentEliminationMember")


def test_presentation_roles_and_labels(toy):
    roles = {r["role"].rsplit("/", 1)[1]: r for r in toy["roles"]}
    assert [m for m, _ in roles["IncomeStatement"]["axes"]["product"]] == \
        ["us-gaap:ProductMember", "us-gaap:ServiceMember"]
    line = roles["RevenueByLine"]["axes"]["product"]
    assert line[0] == ["us-gaap:ProductMember", [["toy:LineOneMember", []],
                                                 ["toy:LineTwoMember", []]]]
    assert roles["Segments"]["reconciling"] == ["us-gaap:IntersegmentEliminationMember"]
    # ' [Member]' dropped from a standard label; the terse one is used first.
    assert toy["labels"] == {"AMember": {"terse": "Alpha", "label": "Alpha Segment"},
                             "LineOneMember": {"label": "Line One"}}
    assert sg.label_of("toy:AMember", toy["labels"]) == "Alpha"
    assert sg.label_of("country:US", {}) == "United States"
    assert sg.label_of("us-gaap:NonUsMember", {}) == "Non-US"
    assert sg.label_of("toy:BigWidgetsSegmentMember", {}) == "Big Widgets"


def test_breakdowns_one_per_axis(toy):
    picks = sg.choose(toy)
    # Product and Service (2 members) against the same tree read where it has
    # figures: Product has a figure, so the line role also gives 2 (Product,
    # Service); the tie goes to the first role.
    assert picks["product"]["members"] == ["ProductMember", "ServiceMember"]
    assert picks["product"]["role"].endswith("IncomeStatement")
    assert picks["segment"]["members"] == ["AMember", "BMember"]
    assert picks["segment"]["reconciling"] == ["IntersegmentEliminationMember"]
    assert picks["segment"]["tag"] == "Revenues"


def test_rows_kinds_and_the_sum_with_the_elimination(toy):
    rows = sg.filing_rows("TOY", toy)
    counted = {(r["axis"], r["label"], r["fiscal_year"]): (r["value"], r["kind"])
               for r in rows if r["counted"]}
    assert counted == {
        ("segment", "Alpha", 2025): (70.0, "segment"),
        ("segment", "B", 2025): (40.0, "segment"),
        ("segment", "Intersegment elimination", 2025): (-10.0, "elimination"),
        ("segment", "Alpha", 2024): (50.0, "segment"),
        ("product", "Product", 2025): (60.0, "segment"),
        ("product", "Service", 2025): (40.0, "segment"),
    }
    # The segments (70 + 40 = 110) exceed revenue (100) by the elimination.
    seg = [r for r in rows if r["counted"] and r["axis"] == "segment" and r["fiscal_year"] == 2025]
    assert sum(r["value"] for r in seg) == 100
    notes = {r["label"]: r["note"] for r in rows if not r["counted"]}
    assert notes == {"Line One": "member of another breakdown of the axis",
                     "Line Two": "member of another breakdown of the axis"}


def test_line_role_wins_when_the_product_total_is_not_tagged(toy):
    """Without a Product figure the line role reads Product's children: three
    members (Line One, Line Two, Service) beat two."""
    f = {**toy, "facts": [x for x in toy["facts"] if x["member"] != "us-gaap:ProductMember"]}
    assert sg.choose(f)["product"]["members"] == ["LineOneMember", "LineTwoMember", "ServiceMember"]


def test_subtotals_are_left_out_on_product_and_geography():
    """Meta's shape: 'US & Canada' with 'United States' inside it, in one
    flat list. 70 + 60 + 30 + 20 + 10 = 190 > 120; the largest set adding up
    to 120 is US & Canada, Europe, Asia and the rest of the world (4 members);
    the United States is a memo line."""
    def fact(m, v):
        return {"axis": "geography", "member": m, "consolidation": None, "tag": "Revenues",
                "start": "2025-01-01", "end": "2025-12-31", "val": v, "context": m}
    tree = [[m, []] for m in ("t:UsCanadaMember", "country:US", "t:EuropeMember", "t:AsiaMember",
                              "t:RestMember")]
    filing = {"accession": "x", "form": "10-K", "filed": "2026-02-01", "source_url": "u",
              "facts": [fact("t:UsCanadaMember", 70), fact("country:US", 60),
                        fact("t:EuropeMember", 30), fact("t:AsiaMember", 15),
                        fact("t:RestMember", 5)],
              "totals": [{"tag": "Revenues", "start": "2025-01-01", "end": "2025-12-31",
                          "val": 120, "context": "t"}],
              "roles": [{"role": "r", "axes": {"geography": tree}, "reconciling": []}],
              "labels": {}}
    pick = sg.choose(filing)["geography"]
    assert pick["members"] == ["UsCanadaMember", "EuropeMember", "AsiaMember", "RestMember"]
    assert pick["left_out"] == ["US"]
    rows = sg.filing_rows("T", filing)
    assert {r["label"]: r["counted"] for r in rows}["United States"] is False
    # On the business segment axis the same shape is left as it is.
    seg = {**filing, "facts": [{**f, "axis": "segment"} for f in filing["facts"]],
           "roles": [{"role": "r", "axes": {"segment": tree}, "reconciling": []}]}
    assert len(sg.choose(seg)["segment"]["members"]) == 5


def test_parts_follow_a_member_or_a_label_across_filings():
    """A renamed member under the same label, and a reworded label on the
    same member, stay one part named by the newest label."""
    def row(member, label, filed):
        return {"axis": "geography", "kind": "segment", "member": member, "label": label,
                "part": sg.part_key(label), "filed": filed, "accession": filed}
    got = sg.assign_parts([row("srt:EuropeMember", "Europe", "2020"),
                           row("us-gaap:EuropeMember", "EUROPE", "2024"),
                           row("x:LinkedInCorporationMember", "LinkedIn Corporation", "2021"),
                           row("x:LinkedInCorporationMember", "LinkedIn", "2025")])
    assert [r["part"] for r in got] == ["europe", "europe", "linkedin", "linkedin"]


def test_latest_filing_gives_a_restated_year():
    old = {"ticker": "T", "axis": "segment", "fiscal_year": 2024, "member": "a", "counted": True,
           "filed": "2025-01-01", "accession": "1", "value": 1.0}
    new = {**old, "filed": "2026-01-01", "accession": "2", "value": 2.0}
    assert sg.latest([old, new]) == [new]


# ------------------------------------------------------------ segment profit
def _profit_xml(values: dict[str, float], tag="OperatingIncomeLoss") -> str:
    return "".join(f'<us-gaap:{tag} contextRef="{c}" unitRef="usd">{v}</us-gaap:{tag}>'
                   for c, v in values.items())


OPER = {CONS: "us-gaap:OperatingSegmentsMember"}
PROFIT_CONTEXTS = CONTEXTS + "".join([
    _context("segC", {SEG: "toy:CMember", **OPER}),
    _context("segBC", {SEG: "toy:BAndCMember", **OPER}),
    _context("corp", {CONS: "us-gaap:CorporateNonSegmentMember"}),
    _context("memo", {CONS: "us-gaap:MaterialReconcilingItemsMember"}),
    _context("segBop", {SEG: "toy:BMember", **OPER}),
])


def _profit_filing(xml: str, members=("AMember", "BMember", "CMember", "BAndCMember")) -> dict:
    """A toy 10-K: its instance parsed, and one table listing `members` flat."""
    body = INSTANCE.replace("{contexts}", PROFIT_CONTEXTS).replace("</xbrli:xbrl>", xml + "</xbrli:xbrl>")
    return {"accession": "0000999-26-000001", "form": "10-K", "filed": "2026-02-15",
            "source_url": "https://example.test/toy_htm.xml", "retrieved_at": "2026-12-28",
            "roles": [{"role": "http://toy/role/Segments", "reconciling": [],
                       "axes": {"segment": [[f"toy:{m}", []] for m in members]}}],
            "labels": {}, **sg.parse_filing(body.encode(), CIK)}


def _profit_rows(filing: dict) -> dict[str, tuple]:
    return {r["label"]: (r["value"], r["kind"], r["counted"]) for r in sg.filing_rows("TOY", filing)
            if r["measure"] != "revenue"}


def test_toy_profit_with_an_elimination_and_a_corporate_line():
    """Segments 30 + 12 + 6 = 48, less an elimination of 3 and corporate
    costs of 10 = 35, the consolidated operating income. 'B and C' (12 + 6 =
    18) is a subtotal (tried before A, which is 12 + 18), and 48 on a reconciling member repeats the segments."""
    filing = _profit_filing(_profit_xml({"total": 35, "segA": 30, "segB": 12, "segBop": 12, "segC": 6,
                                         "segBC": 18, "elim": -3, "corp": -10, "memo": 48,
                                         "quarter": 9, "aInProduct": 5, "entity": 7}))
    # The revenue facts are as before, and a quarter, a product within a
    # segment and a subsidiary are left out of the profit facts too.
    assert len(filing["facts"]) == 8 and [t["val"] for t in filing["profit_totals"]] == [35]
    assert sorted(f["val"] for f in filing["profit_facts"]) == [-10, -3, 6, 12, 12, 18, 30, 48]
    rows = [r for r in sg.filing_rows("TOY", filing) if r["measure"] == "operating_income"]
    counted = {r["label"]: (r["value"], r["kind"]) for r in rows if r["counted"]}
    assert counted == {"A": (30, "segment"), "B": (12, "segment"), "C": (6, "segment"),
                       "Intersegment elimination": (-3, "elimination"),
                       "Corporate, non-segment": (-10, "corporate")}
    assert sum(v for v, _ in counted.values()) == 35
    assert all(r["filing_total"] == 35 and r["axis"] == "segment" for r in rows)
    notes = {(r["member"].split(":")[1], r["note"]) for r in rows if not r["counted"]}
    assert notes == {
        ("BAndCMember", "a subtotal of other segments, or a part of one"),
        ("BMember", "the same part is given without the operating segments member"),
        ("MaterialReconcilingItemsMember",
         "a total or memo line: the segments and the other items already reconcile")}


def test_reconciling_items_that_do_not_close_the_gap_are_kept():
    """48 - 3 - 10 = 35 against 20: 15 of costs are not tagged. No set of the
    items closes it, so all count except the one repeating the segments' sum."""
    got = _profit_rows(_profit_filing(_profit_xml({"total": 20, "segA": 30, "segB": 12, "segC": 6,
                                                   "elim": -3, "corp": -10, "memo": 48})))
    assert {k for k, v in got.items() if v[2]} == {"A", "B", "C", "Intersegment elimination",
                                                   "Corporate, non-segment"}


def test_profit_measure_is_the_one_most_segments_report():
    """Three segments on income before tax beat two on operating income; an
    equal number goes to operating income; one segment is not a split."""
    pretax = sg.CONCEPTS_BY_KEY["pretax_income"].tags[0]
    three = _profit_xml({"segA": 9, "segB": 2, "segC": 1}, pretax)

    def measure(xml):
        return {r["measure"] for r in sg.filing_rows("TOY", _profit_filing(xml))
                if r["counted"] and r["measure"] != "revenue"}
    assert measure(three + _profit_xml({"segA": 4, "segB": 3})) == {"pretax_income"}
    assert measure(three + _profit_xml({"segA": 4, "segB": 3, "segC": 2})) == {"operating_income"}
    assert measure(_profit_xml({"segA": 4})) == set()
    # Gross profit is not a measure of segment profit here.
    assert measure(_profit_xml({"segA": 4, "segB": 3}, "GrossProfit")) == set()


def test_a_parent_in_the_tree_gives_way_to_parts_that_add_up_to_it():
    vals = {"P": 18.0, "B": 12.0, "C": 6.0, "A": 30.0}
    tree = [["t:A", []], ["t:P", [["t:B", []], ["t:C", []]]]]
    assert sg._resolve(tree, vals) == (["A", "B", "C"], ["P"])
    # C is not tagged: B alone is not P, so P stands for them.
    assert sg._resolve(tree, {k: v for k, v in vals.items() if k != "C"}) == (["A", "P"], ["B"])


def test_a_flat_subtotal_must_add_up_in_every_shared_year():
    now = {"T": 5.0, "A": 3.0, "B": 2.0, "D": 9.0}
    assert sg.flat_subtotals(list(now), {"2025": now}, "2025") == ["T"]
    # The year before, T was not A + B: a coincidence, so T is a segment.
    assert sg.flat_subtotals(list(now), {"2025": now, "2024": {**now, "T": 7.0}}, "2025") == []


def test_a_long_list_is_not_searched_for_subtotals():
    """Among many small segments some set adds up to another by chance:
    Newmont's FY2024 10-K lists 19 mines, and each of them counts."""
    mines = {f"M{i}": float(i) for i in range(1, 20)}
    assert sg.flat_subtotals(list(mines), {"2023": mines}, "2023") == []
    doc = sg.load(config.EXTRACT_DIR, "NEM")
    got = [r for r in sg.rows("NEM", doc) if r["accession"] == "0001164727-24-000016"
           and r["measure"] == "pretax_income" and r["fiscal_year"] == 2023]
    assert {"Telfer", "Lihir", "Cadia"} <= {r["label"] for r in got if r["counted"]}


def test_a_business_named_corporate_is_a_segment():
    assert sg.kind_of("jpm:CorporateAndInvestmentBankMember") == "segment"
    assert sg.kind_of("mcd:InternationalDevelopmentalLicensedMarketsandCorporateMember") == "segment"
    assert sg.kind_of("sbux:CorporateAndOtherMember") == "corporate"
    assert sg.kind_of("us-gaap:CorporateNonSegmentMember") == "corporate"


# ------------------------------------------------------------ the 10-Ks, by hand
def _profit(wh, ticker, year):
    return {q["label"]: q for q in sg.profit_lines(wh, ticker) if q["fiscal_year"] == year}


def test_microsoft_fy2025_segment_operating_income_by_hand(wh):
    got = _profit(wh, "MSFT", 2025)
    assert {k: q["value"] / 1e6 for k, q in got.items()} == {
        "Productivity and Business Processes": 69_773, "Intelligent Cloud": 44_589,
        "More Personal Computing": 14_166}
    pbp = got["Productivity and Business Processes"]
    assert pbp["margin"] == pytest.approx(69_773 / 120_810) == pytest.approx(0.5775, abs=5e-5)
    assert pbp["share_of_profit"] == pytest.approx(69_773 / 128_528)      # 54.29%
    assert pbp["share_of_revenue"] == pytest.approx(120_810 / 281_724)    # 42.88%
    assert got["Intelligent Cloud"]["margin"] == pytest.approx(44_589 / 106_265)
    assert (pbp["segments_sum"], pbp["reconciling_sum"], pbp["consolidated"], pbp["gap"],
            pbp["reason"]) == (128_528e6, 0, 128_528e6, 0, None)
    assert {(q["tag"], q["accession"]) for q in got.values()} == {
        ("OperatingIncomeLoss", "0001193125-26-323660")}


def test_apple_fy2025_segment_operating_income_by_hand(wh):
    got = _profit(wh, "AAPL", 2025)
    assert {k: (q["value"] / 1e6, q["revenue"] and q["revenue"] / 1e6) for k, q in got.items()} == {
        "Americas": (72_480, 178_353), "Europe": (47_739, 111_032), "Greater China": (26_917, 64_377),
        "Japan": (13_955, 28_703), "Rest of Asia Pacific": (14_586, 33_696),
        "Corporate non-segment": (-42_627, None)}
    am, corporate = got["Americas"], got["Corporate non-segment"]
    assert am["margin"] == pytest.approx(72_480 / 178_353)               # 40.64%
    assert am["share_of_profit"] == pytest.approx(72_480 / 175_677)      # 41.26%
    assert am["share_of_revenue"] == pytest.approx(178_353 / 416_161)    # 42.86%
    assert corporate["kind"] == "corporate" and corporate["margin"] is None
    assert corporate["value"] == -(34_550 + 8_077) * 1e6
    assert (am["segments_sum"], am["reconciling_sum"], am["consolidated"], am["gap"], am["reason"]) \
        == (175_677e6, -42_627e6, 133_050e6, 0, "reconciling items")
    assert am["company_margin"] == pytest.approx(133_050 / 416_161)      # 31.97%


def test_profit_that_does_not_reconcile_names_why(wh):
    def reason(t, y):
        return {q["reason"] for q in _profit(wh, t, y).values()}
    # AMD tags its 4,007 of unallocated costs as a positive amount:
    # 3,603 + 2,855 + 1,243 - 4,007 = 3,694.
    assert reason("AMD", 2025) == {"sign as tagged"}
    assert reason("ORCL", 2026) == {"untagged costs"}
    assert reason("BRK-B", 2025) == {"untagged income"}
    assert reason("TJX", 2026) == {"no consolidated figure"}
    # UnitedHealth's 'Total Optum' (9,539) is Health, Insight and Rx added up.
    unh = _profit(wh, "UNH", 2025)
    assert len([q for q in unh.values() if q["kind"] == "segment"]) == 4
    assert next(iter(unh.values()))["gap"] == 0


def test_profit_coverage(wh):
    n, years = wh.execute("SELECT count(DISTINCT ticker), count(DISTINCT ticker || fiscal_year) "
                          "FROM mart.segment_profit").fetchone()
    assert (n, years) == (64, 558)


def _parts(wh, ticker, axis, year):
    return {r[0]: r[1:] for r in wh.execute(
        "SELECT label, value / 1e6, share_of_revenue, growth, accession, tag "
        "FROM staging.stg_segment_revenue WHERE ticker = ? AND axis = ? AND fiscal_year = ?",
        [ticker, axis, year]).fetchall()}


def _year(wh, ticker, axis, year):
    cols = ("segments", "segments_sum", "revenue", "gap", "reason")
    r = wh.execute(f"SELECT {', '.join(cols)} FROM mart.segment_revenue "
                   "WHERE ticker = ? AND axis = ? AND fiscal_year = ?", [ticker, axis, year]).fetchone()
    return dict(zip(cols, r))


def test_apple_fy2025_product_lines_by_hand(wh):
    got = _parts(wh, "AAPL", "product", 2025)
    assert {k: v[0] for k, v in got.items()} == {
        "iPhone": 209_586, "Mac": 33_708, "iPad": 28_023,
        "Wearables, Home and Accessories": 35_686, "Services": 109_158}
    assert all(v[3] == "0000320193-26-000026" for v in got.values())
    assert all(v[4] == "RevenueFromContractWithCustomerExcludingAssessedTax" for v in got.values())
    assert got["iPhone"][1] == pytest.approx(209_586 / 416_161)          # 50.36%
    assert got["iPhone"][2] == pytest.approx(209_586 / 201_183 - 1)      # 4.18%
    assert got["Wearables, Home and Accessories"][2] == pytest.approx(35_686 / 37_005 - 1)
    y = _year(wh, "AAPL", "product", 2025)
    assert (y["segments"], y["segments_sum"], y["revenue"], y["gap"], y["reason"]) == \
        (5, 416_161e6, 416_161e6, 0.0, None)
    # The income statement's Products and Services split is another
    # breakdown of the same axis, stored but not counted.
    notes = {r[0] for r in wh.execute(
        "SELECT note FROM raw.segment_facts WHERE ticker = 'AAPL' AND axis = 'product' "
        "AND fiscal_year = 2025 AND member = 'us-gaap:ProductMember'").fetchall()}
    assert notes == {"member of another breakdown of the axis"}


def test_microsoft_fy2025_segments_by_hand(wh):
    got = _parts(wh, "MSFT", "segment", 2025)
    assert {k: v[0] for k, v in got.items()} == {
        "Productivity and Business Processes": 120_810, "Intelligent Cloud": 106_265,
        "More Personal Computing": 54_649}
    assert sum(v[0] for v in got.values()) == 281_724
    assert all(v[3] == "0001193125-26-323660" for v in got.values())
    assert got["Intelligent Cloud"][2] == pytest.approx(106_265 / 87_464 - 1)   # 21.50%
    assert _year(wh, "MSFT", "segment", 2025)["reason"] is None
    assert _year(wh, "MSFT", "segment", 2025)["gap"] == 0


def test_microsoft_fy2024_is_the_restated_split(wh):
    got = _parts(wh, "MSFT", "segment", 2024)
    assert got["Intelligent Cloud"][0] == 87_464
    history = wh.execute(
        "SELECT accession, value / 1e6 FROM raw.segment_facts WHERE ticker = 'MSFT' "
        "AND axis = 'segment' AND measure = 'revenue' AND fiscal_year = 2024 "
        "AND label = 'Intelligent Cloud' "
        "AND counted ORDER BY filed").fetchall()
    assert history == [("0000950170-24-087843", 105_362), ("0000950170-25-100235", 87_464),
                       ("0001193125-26-323660", 87_464)]


def test_every_company_has_an_axis_and_the_coverage(wh):
    cov = sg.coverage(wh)
    assert (len(cov["segment"]), len(cov["product"]), len(cov["geography"])) == (87, 76, 76)
    assert cov["none"] == []


def test_extract_files_name_their_filings():
    doc = json.loads((config.EXTRACT_DIR / sg.file_name("AAPL")).read_text())
    accs = [f["accession"] for f in doc["filings"]]
    assert accs[0] == "0000320193-19-000119" and accs[-1] == "0000320193-26-000026"
    assert all(f["source_url"].endswith("_htm.xml") for f in doc["filings"])


# ------------------------------------------------------------ the card
def test_card_on_apple_products(wh):
    fig, style, text, table = sv.segment_panel(wh, "AAPL", "product", True)
    assert style == {}
    names = [t.name for t in fig.data]
    # Largest first in FY2026: iPhone 254,098, Services 123,301, Mac 37,929,
    # Wearables 35,577, iPad 27,929.
    assert names == ["iPhone", "Services", "Mac", "Wearables, Home and Accessories", "iPad",
                     sv.REVENUE_TRACE]
    i = fig.data[0].x.index("FY2025")
    assert fig.data[0].y[i] == 209_586
    assert fig.data[0].customdata[i][4] == ("RevenueFromContractWithCustomerExcludingAssessedTax, "
                                            "10-K 0000320193-26-000026")
    assert "growth 4.2% on $201,183m" in fig.data[0].customdata[i][3]
    assert text.startswith("FY2026: 5 products and services add up to $478,834m against "
                           "consolidated revenue of $478,834m, a gap of $0m (0.0%).")


def test_card_groups_parts_beyond_six_and_draws_the_gap(wh):
    """Microsoft's product lines: ten in FY2026, seventeen members over the
    years (lines renamed or merged), so the five largest of FY2026 and 'All
    other' holding the twelve others."""
    fig = sv.segment_panel(wh, "MSFT", "product", True)[0]
    names = [t.name for t in fig.data]
    got = sg.parts(wh, "MSFT", "product")
    assert len({p["member"] for p in got}) == len({p["part"] for p in got}) == 17
    assert len(names) == 7 and names[5] == f"{sv.OTHER_TRACE} (12 parts)"
    assert sv.GAP_TRACE not in names
    cat = sv.segment_panel(wh, "CAT", "segment", False)[0]
    names = [t.name for t in cat.data]
    assert sv.ELIMINATION_TRACE in names and sv.GAP_TRACE in names
    # FY2025: intersegment sales of -5,888 taken out, drawn below zero
    # (Caterpillar's FY2021 10-K tagged them as positive amounts on the same
    # member, so that year's parts exceed revenue and the mart says so).
    elim = next(t for t in cat.data if t.name == sv.ELIMINATION_TRACE)
    assert elim.y[elim.x.index("FY2025")] == -5_888
    assert _year(wh, "CAT", "segment", 2021)["reason"] == "exceeds revenue"


def test_card_axis_options_and_a_company_without_the_axis(wh):
    opts, default = sv.axis_options(wh, "JPM")
    assert default == sg.axes_of(wh, "JPM")[0]
    assert [o["value"] for o in opts] == list(sg.AXES)
    # An axis the company does not have opens on the first it has.
    missing = next((o["value"] for o in opts if o["disabled"]), None)
    if missing:
        assert sv.segment_panel(wh, "JPM", missing, True)[2] == \
            sv.segment_panel(wh, "JPM", default, True)[2]


def test_profit_block_on_microsoft_and_apple(wh):
    margins, shown, mix, mix_shown, text, note, table = sv.profit_panel(wh, "MSFT", True)
    assert shown == mix_shown == {} and note == ""
    assert [tr.name for tr in margins.data] == ["Productivity and Business Processes",
                                                "Intelligent Cloud", "More Personal Computing",
                                                sv.COMPANY_TRACE]
    i = margins.data[0].x.index("FY2025")
    assert margins.data[0].y[i] == pytest.approx(69_773 / 1208.10)
    assert margins.data[3].y[i] == pytest.approx(128_528 / 2817.24)      # the whole company
    # A segment has the colour of its bars in the revenue chart above.
    bars = {b.name: b.marker.color for b in sv.segment_panel(wh, "MSFT", "segment", True)[0].data}
    assert all(tr.line.color == bars[tr.name] for tr in margins.data[:3])
    assert {tr.name for tr in mix.data} == {sv.PROFIT_SHARE, sv.REVENUE_SHARE}
    assert text.startswith("FY2026: the operating income of 3 business segments adds up to $155,237m; "
                           "consolidated operating income is $155,237m, a gap of $0m (0.0%).")
    # Apple's table: five regions, Corporate as a named line, and the total.
    rows = sv.profit_panel(wh, "AAPL", True)[6].children[1].children
    cells = [[c.children for c in tr.children] for tr in rows]
    assert len(cells) == 7
    assert cells[5][:4] == ["Corporate non-segment", "-$54,405m", "", ""]
    assert cells[6][:2] == ["Consolidated operating income", "$158,063m"]


def test_profit_block_limits_and_empty_states(wh):
    # Reality Labs lost several times its revenue: the axis stops at -100%,
    # the sentence names it and the plotted value is its own.
    margins, _, _, _, text, _, _ = sv.profit_panel(wh, "META", True)
    assert margins.layout.yaxis.range[0] == -105
    assert "beyond 100% either way: Reality Labs" in text
    labs = next(tr for tr in margins.data if tr.name == "Reality Labs")
    assert labs.y[labs.x.index("FY2025")] == pytest.approx(-19_193 / 22.07)
    # Bank of America tags no revenue by segment: a table, no charts, and why.
    _, shown, _, mix_shown, _, note, _ = sv.profit_panel(wh, "BAC", False)
    assert shown == mix_shown == {"display": "none"} and "Consumer Banking" in note
    # Netflix reports one segment.
    assert sv.profit_panel(wh, "NFLX", True)[4] == sv.NO_PROFIT


# ------------------------------------------------------------ the fetch
class _Edgar:
    """A fake EDGAR for one company: its submissions (a 10-K, a 10-Q and a
    10-K filed before 2019), the 10-K's folder index, instance and linkbases."""

    def __init__(self):
        self.urls = []

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        if "submissions" in url:
            body = json.dumps({"filings": {"recent": {
                "accessionNumber": ["0000000999-26-000001", "0000000999-26-000002",
                                    "0000000999-18-000001"],
                "filingDate": ["2026-02-15", "2026-05-01", "2018-02-15"],
                "reportDate": ["2025-12-31", "2026-03-31", "2017-12-31"],
                "primaryDocument": ["toy-20251231.htm", "toy-20260331.htm", "toy-20171231.htm"],
                "form": ["10-K", "10-Q", "10-K"]}, "files": []}}).encode()
        elif url.endswith("index.json"):
            body = json.dumps({"directory": {"item": [{"name": n} for n in (
                "toy-20251231_htm.xml", "toy-20251231_pre.xml", "toy-20251231_lab.xml",
                "toy-20251231.xsd")]}}).encode()
        elif url.endswith("_pre.xml"):
            body = PRESENTATION.encode()
        elif url.endswith("_lab.xml"):
            body = LABELS.encode()
        else:
            body = INSTANCE.replace("{contexts}", CONTEXTS).encode()

        class R:
            status_code = 200
            content = body
        return R()


def test_fetch_reads_each_10k_since_2019_through_the_cached_client(tmp_path, monkeypatch):
    from equity_desk.fetch import _fetch_segments
    from equity_desk.ingest import PoliteClient
    monkeypatch.setattr(config, "COMPANIES", {"TOY": CIK})
    edgar = _Edgar()
    client = PoliteClient(tmp_path / "raw", "test", max_per_second=1000, session=edgar)
    entries, stats = _fetch_segments(client, tmp_path, use_cache=True)
    base = "https://www.sec.gov/Archives/edgar/data/999/000000099926000001/"
    # Only the 2026 10-K: the 10-Q and the 10-K filed in 2018 are not read;
    # the schema is not read when the two linkbase files are there.
    assert edgar.urls[1:] == [base + "index.json", base + "toy-20251231_htm.xml",
                              base + "toy-20251231_lab.xml", base + "toy-20251231_pre.xml"]
    assert (stats["filings"], stats["with_parts"], stats["none"]) == (1, 1, [])
    assert [e["file"] for e in entries] == ["sec/segments_TOY.json"]
    doc = json.loads((tmp_path / "sec" / "segments_TOY.json").read_text())
    (f,) = doc["filings"]
    assert f["source_url"] == base + "toy-20251231_htm.xml" and len(f["facts"]) == 8
    assert f["profit_facts"] == f["profit_totals"] == []
    assert f["labels"]["AMember"] == {"terse": "Alpha", "label": "Alpha Segment"}
    # A second run reads everything from the cache.
    again = _Edgar()
    cached = PoliteClient(tmp_path / "raw", "test", max_per_second=1000, session=again)
    _fetch_segments(cached, tmp_path, use_cache=True)
    assert again.urls == []
