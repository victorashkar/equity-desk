"""The research memory: notes, saved answers and saved analyses as linked nodes
next to the companies, filings and metrics of the warehouse."""

import pytest

from equity_desk import assistant as asst
from equity_desk import cases as cs
from equity_desk import memory as mem
from equity_desk import search as srch


@pytest.fixture
def store(tmp_path, wh):
    return mem.MemoryStore(tmp_path / "memory.sqlite", wh)


@pytest.fixture(scope="module")
def indexes(wh):
    return cs.build_indexes(wh)


@pytest.fixture(scope="module")
def graph(wh):
    return mem.build_graph(wh)


def test_warehouse_nodes_and_reasons(graph, wh):
    kinds = {}
    for _, d in graph.nodes(data=True):
        kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    assert kinds["company"] == 100
    assert kinds["metric"] == wh.execute("SELECT count(*) FROM mart.ratios WHERE value IS NOT NULL").fetchone()[0]
    assert kinds["filing"] >= wh.execute("SELECT count(*) FROM raw.filings").fetchone()[0]
    assert all(d.get("reason") for _, _, d in graph.edges(data=True))
    # every metric is linked to its company and to the 10-K that supplied the year
    for n, d in graph.nodes(data=True):
        if d["kind"] == "metric":
            rel = {graph.edges[n, nb]["kind"] for nb in graph.neighbors(n)}
            assert rel == {"describes", "reported_in"}, n


def test_apple_metric_points_at_the_10k_that_reported_it(graph):
    n = "metric:AAPL:2024:operating_margin"
    d = graph.nodes[n]
    assert d["value"] == pytest.approx(123_216 / 391_035)
    # FY2024 is restated in the FY2026 10-K (three years of income statement), the latest filing
    assert graph.has_edge(n, "filing:0000320193-26-000026")
    assert graph.edges[n, "filing:0000320193-26-000026"]["kind"] == "reported_in"
    assert graph.has_edge("company:AAPL", "filing:0000320193-26-000026")
    assert graph.nodes["filing:0000320193-26-000026"]["url"].startswith("https://www.sec.gov/Archives/")


def test_graph_is_deterministic(wh, graph):
    from networkx import node_link_data
    again = mem.build_graph(wh)
    assert node_link_data(again, edges="edges") == node_link_data(graph, edges="edges")


def test_note_links_and_refusals(store):
    n = store.add_note("Services margin keeps rising.\nCheck the 10-K segment note.",
                       ["company:AAPL", "metric:AAPL:2024:operating_margin"])
    item = store.get(n)
    assert item["title"] == "Services margin keeps rising."
    assert [l["target"] for l in item["links"]] == ["company:AAPL", "metric:AAPL:2024:operating_margin"]
    with pytest.raises(mem.MemoryError_, match="Write something"):
        store.add_note("  ", ["company:AAPL"])
    with pytest.raises(mem.MemoryError_, match="at least one"):
        store.add_note("text", [])
    with pytest.raises(mem.MemoryError_, match="not a company, filing, metric or case"):
        store.add_note("text", ["company:ZZZZ"])
    with pytest.raises(mem.MemoryError_, match="not a company"):
        store.add_note("text", ["metric:AAPL:2024:no_such_ratio"])
    # a note about a note
    n2 = store.add_note("Follow-up", [n])
    assert store.get(n2)["links"][0]["target"] == n
    store.delete(n)
    assert store.get(n) is None and store.get(n2)["links"] == [{"target": n, "relation": "about",
                                                               "detail": None}]
    assert store.counts() == {"note": 1, "answer": 0, "analysis": 0}


def test_saved_answer_links_to_what_it_cites(store, wh):
    bot = asst.Assistant(wh, srch.PassageIndex.from_warehouse(wh))
    ans = bot.ask("Compare the operating margin of Microsoft and Coca-Cola")
    a = store.add_answer(ans)
    links = {(l["target"], l["relation"]) for l in store.get(a)["links"]}
    assert ("company:MSFT", "about") in links and ("company:KO", "about") in links
    assert ("filing:0001628280-26-010047", "cites") in links          # Coca-Cola's 10-K
    assert store.get(a)["body"]["question"] == ans.question
    with pytest.raises(mem.MemoryError_, match="refused"):
        store.add_answer(bot.ask("Should I buy Walmart stock?"))


def test_saved_analysis_keeps_what_was_shown_and_enters_the_graph(store, wh, indexes):
    q = indexes.valuation.latest("KO")
    r = indexes.valuation.search(q)
    a = store.save_analysis(r)
    body = store.get(a)["body"]
    assert body["case"] == "case:valuation:KO:FY2025" and body["eligible"] == r.eligible
    assert len(body["neighbours"]) == len(r.neighbours)
    assert body["stats"]["12m"]["warning"].endswith("read it as a lead, not a result.")
    note = store.add_note("Small sample; compare with peers.", [q.key])

    g = mem.build_graph(wh, store)
    assert g.nodes[a]["kind"] == "analysis" and g.nodes[q.key]["kind"] == "case"
    assert g.edges[a, q.key]["kind"] == "current_case"
    first = r.neighbours[0].case.key
    assert g.edges[a, first]["kind"] == "similar_case" and g.edges[a, first]["rank"] == 1
    assert g.has_edge(q.key, "company:KO") and g.has_edge(a, "company:KO")
    # what the Memory tab lists for Coca-Cola: the analysis and the note on its case
    assert mem.related(g, "company:KO") == [a, note]
    assert all(d.get("reason") for _, _, d in g.edges(data=True))


def test_price_setup_of_an_etf_has_no_company(store, wh, indexes):
    r = indexes.price.search(indexes.price.latest("SPY"))
    a = store.save_analysis(r)
    assert [l["relation"] for l in store.get(a)["links"]].count("about") == 0
    g = mem.build_graph(wh, store)
    assert g.nodes["case:price:SPY:2026-12-21"]["kind"] == "case"


def test_measure_reports_size_and_build_time(wh):
    m = mem.measure(wh)
    assert m["nodes"]["company"] == 100 and m["edges_without_reason"] == 0
    assert m["edges"]["reported_in"] == m["nodes"]["metric"]
    assert "built in" in mem.report(m)
