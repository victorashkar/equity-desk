"""The research memory's graph export (graph_view.py): playback order, colour
groups, legends, the guided tour, the node panel data, and the vendored
library's licence record. The toy graph's expected values are worked out by hand in the comments."""

import hashlib
import json
import re
from pathlib import Path

import networkx as nx
import pytest

from equity_desk import graph_view as gv
from equity_desk import memory as mem
from equity_desk import peers as pr

ASSETS = Path(gv.__file__).parent / "assets"
VENDOR = ASSETS / "vendor"


def toy() -> nx.Graph:
    """Two companies in two SIC divisions, their industries and major groups,
    three filings, one ratio value, a peer link and a note.

      AAA  SIC 3571 (division D, 20 <= 35 < 40)   filings 2020-02-01, 2021-02-01
      BBB  SIC 6021 (division H, 60 <= 60 < 68)   filing  2019-05-01
      metric AAA FY2020 roe, entered 2021-02-01 (its 10-K)
      note:1 about AAA, saved 2024-03-01T10:00:00+00:00
    """
    g = nx.Graph()
    g.add_node("company:AAA", kind="company", ticker="AAA", name="Aaa Corp", sic="3571",
               entered="2026-12-22")
    g.add_node("company:BBB", kind="company", ticker="BBB", name="Bbb Bank", sic="6021",
               entered="2026-12-22")
    g.add_node("industry:3571", kind="industry", sic="3571", name="Computers")
    g.add_node("industry:6021", kind="industry", sic="6021", name="National banks")
    g.add_node("sic_group:35", kind="sic_group", sic2="35", division="D", name="SIC major group 35")
    g.add_node("sic_group:60", kind="sic_group", sic2="60", division="H", name="SIC major group 60")
    for acc, t, d in (("a1", "AAA", "2020-02-01"), ("a2", "AAA", "2021-02-01"),
                      ("b1", "BBB", "2019-05-01")):
        g.add_node(f"filing:{acc}", kind="filing", ticker=t, entered=d, name=f"{t} 10-K {d}")
        g.add_edge(f"company:{t}", f"filing:{acc}", kind="filed", reason=f"{t} filed {acc}")
    g.add_node("metric:AAA:2020:roe", kind="metric", ticker="AAA", fiscal_year=2020, ratio="roe",
               value=0.25, formula="NetIncomeLoss / StockholdersEquity", entered="2021-02-01",
               name="AAA FY2020 roe")
    g.add_edge("metric:AAA:2020:roe", "company:AAA", kind="describes", reason="roe of AAA")
    g.add_edge("metric:AAA:2020:roe", "filing:a2", kind="reported_in", reason="reported in a2")
    g.add_edge("company:AAA", "industry:3571", kind="in_industry", reason="AAA files under 3571")
    g.add_edge("company:BBB", "industry:6021", kind="in_industry", reason="BBB files under 6021")
    g.add_edge("industry:3571", "sic_group:35", kind="in_group", reason="3571 is in 35")
    g.add_edge("industry:6021", "sic_group:60", kind="in_group", reason="6021 is in 60")
    g.add_edge("company:AAA", "company:BBB", kind="peer", similarity=0.81, sic_relation=None,
               rank={"AAA": 1}, reason="alike on margins")
    g.add_node("note:1", kind="note", name="Margins are rising", entered="2024-03-01T10:00:00+00:00")
    g.add_edge("note:1", "company:AAA", kind="about", reason="note note:1 is about company:AAA")
    return g


# ---------------------------------------------------------------- order

def test_appearance_dates_follow_the_stated_rule():
    a = gv.appearance_dates(toy())
    # Filings, metrics and items keep their own date.
    assert a["filing:b1"] == "2019-05-01"
    assert a["metric:AAA:2020:roe"] == "2021-02-01"
    assert a["note:1"] == "2024-03-01"
    # A company comes with its earliest filing, metric or item, not its retrieval
    # date (2026-12-22) and not its peer (BBB's 2019 filing does not pull AAA back).
    assert a["company:AAA"] == "2020-02-01"
    assert a["company:BBB"] == "2019-05-01"
    # An industry with its first company, a major group with its first industry.
    assert a["industry:3571"] == "2020-02-01" and a["sic_group:35"] == "2020-02-01"
    assert a["industry:6021"] == "2019-05-01" and a["sic_group:60"] == "2019-05-01"


def test_playback_order_by_date_then_kind_then_id():
    # 2019-05-01: sic_group:60, industry:6021, company:BBB, filing:b1 (structure first);
    # 2020-02-01: sic_group:35, industry:3571, company:AAA, filing:a1;
    # 2021-02-01: filing:a2 before metric (kind order); 2024-03-01: the note.
    assert gv.playback_order(toy()) == [
        "sic_group:60", "industry:6021", "company:BBB", "filing:b1",
        "sic_group:35", "industry:3571", "company:AAA", "filing:a1",
        "filing:a2", "metric:AAA:2020:roe", "note:1"]


# ---------------------------------------------------------------- groups

@pytest.mark.parametrize("pe, band", [
    (None, "pe_none"), (float("nan"), "pe_none"), (-12.0, "pe_negative"), (0.0, "pe_negative"),
    (19.99, "pe_lt20"), (20.0, "pe_20_30"), (29.99, "pe_20_30"), (30.0, "pe_30_40"),
    (39.99, "pe_30_40"), (40.0, "pe_ge40"), (44.6, "pe_ge40")])
def test_pe_band_bounds_are_inclusive_below(pe, band):
    assert gv.pe_band(pe) == band


@pytest.mark.parametrize("text, topic", [
    ("Gross margin and operating margins keep rising", "profitability"),    # 2 hits
    ("Revenue growth slowed; the DCF looks expensive at this price", "valuation"),
    # growth: "revenue", "growth" = 2; valuation: "dcf", "expensive", "price" = 3
    ("Debt is up and cash is down", "balance_sheet"),
    ("Litigation risk in Europe", "risk"),
    ("Watch the CEO letter", "other"),
    # a tie (1 valuation, 1 growth) goes to the topic listed first
    ("price and revenue", "valuation"),
    # keywords match at the start of a word only: "prices" yes, "caprice" no
    ("prices", "valuation"), ("caprice", "other"),
])
def test_topic_keywords_counted_by_hand(text, topic):
    assert gv.topic_of(text) == topic


def test_industry_colours_follow_the_division_not_its_size():
    entries = {e["key"]: e for e in gv.legends()["industry"]}
    # Slots go by division letter: B first, then C, D, ... so D is slot 3.
    assert (entries["D"]["light"], entries["D"]["dark"]) == gv.SLOTS[2]
    assert (entries["H"]["light"], entries["H"]["dark"]) == gv.SLOTS[6]
    assert entries["other"]["light"] == gv.GREY[0]
    # No colour is used for two divisions.
    colours = [e["light"] for e in gv.legends()["industry"]]
    assert len(colours) == len(set(colours))


# ---------------------------------------------------------------- export

def test_export_of_the_toy_graph(tmp_path):
    out = gv.export(toy(), pe={"AAA": 31.0}, kinds=None)
    nodes = {n["id"]: n for n in out["nodes"]}
    assert [n["order"] for n in out["nodes"]] == list(range(11))
    assert nodes["filing:a2"]["groups"] == {"industry": "D", "valuation": "pe_30_40",
                                            "topic": "not_a_note"}
    # BBB has no stored price: no band is guessed.
    assert nodes["filing:b1"]["groups"]["valuation"] == "pe_none"
    assert nodes["company:BBB"]["groups"]["industry"] == "H"
    # A note has no company: industry "other", valuation "no stored price".
    assert nodes["note:1"]["groups"]["industry"] == "other"
    assert nodes["note:1"]["company"] is None
    assert len(out["links"]) == toy().number_of_edges() == 11
    assert all(l["reason"] for l in out["links"])
    # Legend counts: D = AAA, 3571, group 35, a1, a2, metric = 6; H = BBB, 6021,
    # group 60, b1 = 4; other = the note.
    counts = {e["key"]: e["count"] for e in out["legends"]["industry"]}
    assert (counts["D"], counts["H"], counts["other"]) == (6, 4, 1)
    vcounts = {e["key"]: e["count"] for e in out["legends"]["valuation"]}
    assert vcounts["pe_30_40"] == 4 and vcounts["pe_none"] == 7
    assert out["meta"]["first"] == "2019-05-01" and out["meta"]["last"] == "2024-03-01"
    # Plain JSON, the same on every export.
    assert json.loads(json.dumps(out)) == out
    assert json.dumps(gv.export(toy(), {"AAA": 31.0}, kinds=None)) == json.dumps(out)


def test_hiding_a_kind_drops_its_nodes_and_their_links():
    out = gv.export(toy(), {}, kinds=[k for k in gv.KINDS if k not in ("metric", "note")])
    ids = {n["id"] for n in out["nodes"]}
    assert "metric:AAA:2020:roe" not in ids and "note:1" not in ids
    # 11 edges less describes, reported_in and the note's about link.
    assert len(out["links"]) == 8
    assert all(l["source"] in ids and l["target"] in ids for l in out["links"])
    assert [n["order"] for n in out["nodes"]] == list(range(len(ids)))
    assert out["meta"]["kinds"]["company"] == 2 and "metric" not in out["meta"]["kinds"]


def test_tour_of_the_toy_graph():
    steps = gv.tour(toy())
    assert [s["title"] for s in steps] == [
        "The research memory", "The largest industry cluster", "The most connected peer",
        "Alike in numbers, apart in industry", "Your latest saved item"]
    assert steps[0]["node"] is None
    assert steps[0]["text"].startswith("11 nodes and 11 links: 2 SIC major groups, 2 SIC industries, "
                                       "2 companies, 3 filings, 1 ratio values, 1 notes.")
    # Both groups hold one company; the tie goes to the larger id, group 60.
    assert steps[1]["node"] == "sic_group:60"
    # Both companies have one peer link; the tie goes to company:BBB; AAA listed it.
    assert steps[2]["node"] == "company:BBB"
    assert "1 companies list it" in steps[2]["text"]
    assert "(cosine 0.81)" in steps[3]["text"] and "1 of 1 peer links" in steps[3]["text"]
    assert steps[4]["node"] == "note:1"


def test_node_details_list_peers_first_with_reasons():
    d = gv.node_details(toy(), "company:AAA")
    assert [l["kind"] for l in d["links"]] == ["peer", "in_industry", "about", "filed", "filed",
                                               "describes"]
    assert d["links"][0]["reason"] == "alike on margins"
    assert d["total"] == 6 and d["more"] == 0
    assert gv.node_details(toy(), "company:AAA", limit=2)["more"] == 4
    assert gv.node_details(toy(), "company:ZZZ") is None


# ---------------------------------------------------------------- warehouse

@pytest.fixture(scope="module")
def built(wh):
    g = mem.build_graph(wh)
    return g, gv.export(g, gv.valuation_pe(wh))


def test_export_from_the_warehouse_is_consistent(wh, built):
    g, out = built
    m = mem.measure(wh)
    # Everything but the ratio values, which are off by default.
    assert out["meta"]["nodes"] == m["total_nodes"] - m["nodes"]["metric"]
    assert out["meta"]["kinds"]["company"] == m["nodes"]["company"] == 100
    assert out["meta"]["kinds"]["filing"] == m["nodes"]["filing"]
    ids = [n["id"] for n in out["nodes"]]
    assert len(ids) == len(set(ids))
    assert [n["appears"] for n in out["nodes"]] == sorted(n["appears"] for n in out["nodes"])
    shown = set(ids)
    assert all(l["source"] in shown and l["target"] in shown and l["reason"] for l in out["links"])
    expected_links = sum(1 for u, v in g.edges if u in shown and v in shown)
    assert out["meta"]["links"] == len(out["links"]) == expected_links
    every = gv.export(g, gv.valuation_pe(wh), kinds=None)
    assert every["meta"]["nodes"] == m["total_nodes"]
    assert every["meta"]["links"] == m["total_edges"]


def test_company_appears_with_its_first_filing_or_ratio(built):
    g, out = built
    nodes = {n["id"]: n for n in out["nodes"]}
    for t in ("AAPL", "VZ", "JPM"):
        own = [str(g.nodes[n]["entered"])[:10] for n in g.neighbors(f"company:{t}")
               if g.nodes[n]["kind"] in ("filing", "metric")]
        assert nodes[f"company:{t}"]["appears"] == min(own)


def test_valuation_bands_of_the_priced_companies(built):
    # P/E from mart.valuation_snapshot: AAPL 38.1, MSFT 25.6, WMT 44.6, JNJ 23.1, KO 30.5.
    _, out = built
    nodes = {n["id"]: n for n in out["nodes"]}
    band = {t: nodes[f"company:{t}"]["groups"]["valuation"] for t in ("AAPL", "MSFT", "WMT", "JNJ", "KO")}
    assert band == {"AAPL": "pe_30_40", "MSFT": "pe_20_30", "WMT": "pe_ge40", "JNJ": "pe_20_30",
                    "KO": "pe_30_40"}
    unpriced = [n for n in out["nodes"] if n["kind"] == "company"
                and n["groups"]["valuation"] == "pe_none"]
    assert len(unpriced) == 95


def test_tour_findings_match_the_peer_model(wh, built):
    _, out = built
    model = pr.load(wh)
    steps = {s["title"]: s for s in out["tour"]}
    hub = steps["The most connected peer"]["node"].split(":")[1]
    # Count, from the peer lists themselves, the companies that name each one.
    named_by = {}
    for t, ps in model.peers.items():
        for p in ps:
            named_by[p.ticker] = named_by.get(p.ticker, 0) + 1
    assert f"{named_by[hub]} companies list it" in steps["The most connected peer"]["text"]
    no_peers = sorted(t for t in model.rows if not model.peers.get(t)
                      and not any(p.ticker == t for ps in model.peers.values() for p in ps))
    assert f"({', '.join(no_peers)})" in steps["Companies without peers"]["text"]


def test_saved_note_gets_its_topic(tmp_path, wh):
    store = mem.MemoryStore(tmp_path / "m.sqlite", wh)
    n = store.add_note("Operating margin fell while debt rose; debt covenants matter",
                       ["company:AAPL"])
    out = gv.build(wh, store)
    node = next(x for x in out["nodes"] if x["id"] == n)
    # profitability: "margin" = 1; balance_sheet: "debt" twice = 2
    assert node["groups"]["topic"] == "balance_sheet"
    assert node["order"] == len(out["nodes"]) - 1          # saved today: last to appear
    assert out["tour"][-1]["node"] == n
    assert any(l["source"] == n or l["target"] == n for l in out["links"])


def test_cli_writes_the_export(tmp_path, wh, monkeypatch):
    import duckdb
    monkeypatch.setattr(duckdb, "connect", lambda *a, **k: wh.cursor())
    gv.main(["--out", str(tmp_path / "g.json")])
    out = json.loads((tmp_path / "g.json").read_text())
    assert out["meta"]["kinds"]["company"] == 100 and "metric" not in out["meta"]["kinds"]
    assert len(out["nodes"]) == out["meta"]["nodes"] and len(out["links"]) == out["meta"]["links"]


# ---------------------------------------------------------------- licence

def test_vendored_library_and_its_licence_record():
    lib = VENDOR / "3d-force-graph.min.js"
    record = (VENDOR / "LICENSES.txt").read_text()
    digest = hashlib.sha256(lib.read_bytes()).hexdigest()
    assert f"File sha256: {digest}" in record
    assert lib.read_text()[:60].startswith("// Version 1.81.7 3d-force-graph")
    assert "3d-force-graph 1.81.7: MIT" in record and "three 0.188.0: MIT" in record
    assert "Copyright (c) 2017 Vasco Asturiano" in record
    # Every package in the summary has its licence text below.
    listed = record.split("Summary\n-------\n")[1].split("\n\n")[0]
    summary = re.findall(r"^  (\S+) (\S+): ", listed, re.M)
    assert len(summary) >= 30
    for name, version in summary:
        assert f"\n{name} {version} (" in record, name
