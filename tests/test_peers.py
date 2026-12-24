"""Peer similarity and the knowledge graph: hand-worked toy cases, edge reasons
and determinism, then checks on the real universe."""

import json
import math
import random

import pytest

from equity_desk import peers as pr


# ---------------------------------------------------------------- hand-worked pieces

def test_percentile_matches_spreadsheet_percentile_inc():
    xs = [5, 1, 4, 2, 3]
    # sorted 1..5, position (5-1)*0.05 = 0.2 -> 1 + 0.2*(2-1) = 1.2
    assert pr.percentile(xs, 5) == pytest.approx(1.2)
    assert pr.percentile(xs, 95) == pytest.approx(4.8)
    assert pr.percentile(xs, 50) == 3
    assert pr.percentile([7.0], 95) == 7.0


def test_winsorised_z_scores_by_hand():
    # Five companies, one ratio: 0, 10, 20, 30, 40.
    # 5th and 95th percentiles: 0 + 0.2*10 = 2 and 30 + 0.8*10 = 38.
    # Winsorised: 2, 10, 20, 30, 38; mean 20;
    # population sd = sqrt((18^2 + 10^2 + 0 + 10^2 + 18^2) / 5) = sqrt(169.6) = 13.0230...
    rows = [{"ticker": t, "roe": v} for t, v in zip("ABCDE", [0, 10, 20, 30, 40])]
    s = pr.fit_scales(rows, [pr.BY_KEY["roe"]])["roe"]
    assert (s.low, s.high, s.mean, s.n) == (pytest.approx(2), pytest.approx(38), pytest.approx(20), 5)
    assert s.std == pytest.approx(math.sqrt(169.6))
    assert pr.standardise({"roe": 40}, {"roe": s})["roe"] == pytest.approx(18 / math.sqrt(169.6))
    assert pr.standardise({"roe": 1000}, {"roe": s})["roe"] == pytest.approx(18 / math.sqrt(169.6))
    assert pr.standardise({"roe": 20}, {"roe": s})["roe"] == 0


def test_missing_ratio_is_left_out_not_filled():
    rows = [{"ticker": t, "roe": v, "roic": w}
            for t, v, w in [("A", 0.1, 0.2), ("B", 0.2, None), ("C", 0.3, 0.1), ("D", 0.4, 0.3)]]
    scales = pr.fit_scales(rows, [pr.BY_KEY["roe"], pr.BY_KEY["roic"]])
    assert scales["roic"].n == 3                    # B does not count towards the mean
    z = pr.standardise(rows[1], scales)
    assert "roic" not in z and "roe" in z


def test_ratio_with_too_few_companies_or_no_spread_is_dropped():
    rows = [{"ticker": "A", "roe": 0.1, "roic": 0.2}, {"ticker": "B", "roe": 0.1, "roic": None},
            {"ticker": "C", "roe": 0.1, "roic": 0.3}]
    assert pr.fit_scales(rows, [pr.BY_KEY["roe"], pr.BY_KEY["roic"]]) == {}


def test_cosine_and_contributions_by_hand():
    za = {"roe": 1.0, "roic": 0.0, "gross_margin": 1.0}
    zb = {"roe": 1.0, "roic": 1.0, "gross_margin": 0.0}
    s = pr.cosine(za, zb, min_shared=3)
    # dot = 1, |a| = |b| = sqrt(2): cosine 1/2, all of it from ROE
    assert s.score == pytest.approx(0.5)
    assert s.contributions == {"roe": pytest.approx(0.5), "roic": 0.0, "gross_margin": 0.0}
    assert pr.cosine(za, {k: -v for k, v in za.items()}, 3).score == pytest.approx(-1)


def test_cosine_uses_only_shared_ratios_and_needs_enough_of_them():
    za = {"roe": 1.0, "roic": 2.0, "gross_margin": 5.0}
    zb = {"roe": 2.0, "roic": 4.0}
    s = pr.cosine(za, zb, min_shared=2)
    assert s.shared == ("roe", "roic") and s.score == pytest.approx(1.0)
    assert pr.cosine(za, zb, min_shared=3) is None
    assert pr.cosine({"roe": 0.0, "roic": 0.0}, zb, min_shared=2) is None


def test_sic_relation():
    assert pr.sic_relation("3571", "3571") == "sic4"
    assert pr.sic_relation("3571", "3572") == "sic2"
    assert pr.sic_relation("3571", "7372") is None
    assert pr.sic_relation(None, "7372") is None


# ---------------------------------------------------------------- toy universe

FEATS = ["gross_margin", "operating_margin", "roe", "debt_to_equity"]


def _toy_rows():
    """Five companies on four ratios. TWIN1 and TWIN2 are identical, so they tie
    as peers of everyone else; HIGH and HIGH2 are high-margin, LOW is the opposite."""
    data = {
        "HIGH":  ("7372", "Services-Prepackaged Software", [0.80, 0.40, 0.30, 0.2]),
        "HIGH2": ("7370", "Services-Computer Programming", [0.75, 0.35, 0.25, 0.3]),
        "LOW":   ("5331", "Retail-Variety Stores", [0.20, 0.03, 0.10, 1.5]),
        "TWIN1": ("2080", "Beverages", [0.50, 0.20, 0.20, 0.8]),
        "TWIN2": ("2086", "Bottled & Canned Soft Drinks", [0.50, 0.20, 0.20, 0.8]),
    }
    return [{"ticker": t, "name": f"{t} Inc.", "sic": sic, "sic_description": desc,
             "fiscal_year": 2025, **dict(zip(FEATS, vals))} for t, (sic, desc, vals) in data.items()]


def _toy_model(rows=None, k=2):
    return pr.fit(rows or _toy_rows(), k=k, min_shared=4,
                  features=[pr.BY_KEY[f] for f in FEATS])


def test_toy_peers_are_the_similar_companies():
    m = _toy_model()
    assert [p.ticker for p in m.peers["HIGH"]][0] == "HIGH2"
    assert [p.ticker for p in m.peers["HIGH2"]][0] == "HIGH"
    assert m.peers["TWIN1"][0].ticker == "TWIN2"
    assert m.peers["TWIN1"][0].similarity.score == pytest.approx(1.0)
    # LOW points away from the high-margin pair
    sims = {p.ticker: p.similarity.score for p in pr.nearest(m.z, k=4, min_shared=4)[0]["LOW"]}
    assert sims["HIGH"] < 0 and sims["HIGH2"] < 0


def test_ties_are_broken_by_ticker():
    m = _toy_model(k=4)
    ranked = [p.ticker for p in m.peers["HIGH"]]
    # TWIN1 and TWIN2 have identical vectors, so the same similarity to HIGH
    i1, i2 = ranked.index("TWIN1"), ranked.index("TWIN2")
    assert i2 == i1 + 1
    assert m.peers["HIGH"][i1].similarity.score == m.peers["HIGH"][i2].similarity.score


def test_contributions_sum_to_similarity_and_top_ratios_are_largest():
    m = _toy_model(k=4)
    for ps in m.peers.values():
        for p in ps:
            assert sum(p.similarity.contributions.values()) == pytest.approx(p.similarity.score)
            top = p.top_ratios()
            assert all(c > 0 for _, c in top)
            assert [c for _, c in top] == sorted((c for _, c in top), reverse=True)
            rest = [c for k, c in p.similarity.contributions.items() if k not in dict(top)]
            assert all(c <= top[-1][1] for c in rest) if top else True


def test_graph_edges_carry_their_reason():
    m = _toy_model()
    g = pr.build_graph(m)
    kinds = {d["kind"] for _, d in g.nodes(data=True)}
    assert kinds == {"company", "industry", "sic_group"}

    e = g.edges["company:HIGH", "industry:7372"]
    assert e["kind"] == "in_industry"
    assert e["reason"] == ("HIGH Inc. files under SIC 7372 (Services-Prepackaged Software) "
                           "in its EDGAR submissions")
    e = g.edges["industry:7372", "sic_group:73"]
    assert e["kind"] == "in_group" and "begins with 73" in e["reason"]
    assert g.nodes["sic_group:73"]["name"] == "SIC major group 73 (division I, Services)"

    # HIGH and HIGH2: each is the other's first peer, same major group, not same code
    e = g.edges["company:HIGH", "company:HIGH2"]
    assert e["kind"] == "peer" and e["rank"] == {"HIGH": 1, "HIGH2": 1}
    assert e["sic_relation"] == "sic2"
    assert e["shared_ratios"] == 4
    sim = m.peers["HIGH"][0].similarity
    assert e["similarity"] == round(sim.score, 6)
    assert e["reason"].startswith(f"cosine similarity {sim.score:.2f} over 4 shared ratios; most alike on ")
    assert e["reason"].endswith("same SIC major group 73 (7372 and 7370)")
    top_labels = [pr.BY_KEY[t["ratio"]].label for t in e["top_ratios"]]
    assert top_labels and all(lbl in e["reason"] for lbl in top_labels)

    # TWIN1 -- TWIN2: identical vectors; SIC 2080 and 2086 share major group 20
    e = g.edges["company:TWIN1", "company:TWIN2"]
    assert e["sic_relation"] == "sic2" and e["similarity"] == pytest.approx(1.0)


def test_peer_edge_between_different_groups_says_so():
    rows = _toy_rows()
    m = _toy_model(rows, k=4)
    g = pr.build_graph(m)
    e = g.edges["company:HIGH", "company:LOW"]
    assert e["sic_relation"] is None
    assert e["reason"].endswith("different SIC major groups (7372 and 5331)")


def test_graph_is_deterministic_whatever_the_input_order():
    rows = _toy_rows()
    first = json.dumps(pr.graph_json(pr.build_graph(_toy_model(rows))), sort_keys=True)
    again = json.dumps(pr.graph_json(pr.build_graph(_toy_model(rows))), sort_keys=True)
    shuffled = rows[:]
    random.Random(3).shuffle(shuffled)
    other = json.dumps(pr.graph_json(pr.build_graph(_toy_model(shuffled))), sort_keys=True)
    assert first == again == other


def test_sic2_agreement_counts_slots():
    m = _toy_model(k=2)
    sic = {t: r["sic"] for t, r in m.rows.items()}
    hits, slots = pr.sic2_agreement(m.peers, sic)
    assert slots == 10
    # every pair inside {HIGH, HIGH2} and {TWIN1, TWIN2} shares a major group
    expected = sum(sic[t][:2] == sic[p.ticker][:2] for t, ps in m.peers.items() for p in ps)
    assert hits == expected >= 4


# ---------------------------------------------------------------- real universe

@pytest.fixture(scope="module")
def model(wh):
    return pr.load(wh)


def test_rows_on_the_real_universe(wh, model):
    assert len(model.rows) == 100
    aapl = model.rows["AAPL"]
    # Apple FY2026 asset turnover: revenue / total assets, from the fundamentals
    rev, assets = wh.execute("SELECT revenue, total_assets FROM mart.fundamentals_wide "
                             "WHERE ticker='AAPL' AND fiscal_year=?", [aapl["fiscal_year"]]).fetchone()
    assert aapl["asset_turnover"] == pytest.approx(rev / assets)
    assert set(model.scales) == {f.key for f in pr.FEATURES}


def test_every_peer_edge_has_reason_and_rank_on_real_data(model):
    g = pr.build_graph(model)
    peer_edges = [(u, v, d) for u, v, d in g.edges(data=True) if d["kind"] == "peer"]
    assert peer_edges
    for u, v, d in peer_edges:
        assert d["reason"].startswith("cosine similarity")
        assert d["shared_ratios"] >= pr.MIN_SHARED
        assert 1 <= len(d["rank"]) <= 2 and all(1 <= r <= pr.PEERS_PER_COMPANY for r in d["rank"].values())
        assert -1 <= d["similarity"] <= 1
    for t in model.rows:
        assert g.has_edge(pr.company_node(t), pr.industry_node(model.rows[t]["sic"]))


def test_real_graph_is_deterministic(wh):
    a = json.dumps(pr.graph_json(pr.build_graph(pr.load(wh))), sort_keys=True)
    b = json.dumps(pr.graph_json(pr.build_graph(pr.load(wh))), sort_keys=True)
    assert a == b


def test_companies_without_enough_ratios_get_no_peers(model):
    for t, ps in model.peers.items():
        if len(model.z[t]) < pr.MIN_SHARED:
            assert ps == []


def test_peer_table(model):
    rows = pr.peer_table(model, "MSFT")
    assert [r["rank"] for r in rows] == [1, 2, 3, 4, 5]
    assert [r["similarity"] for r in rows] == sorted((r["similarity"] for r in rows), reverse=True)
    assert all(r["reason"] and r["top_ratios"] for r in rows)


def test_random_baseline_and_ceiling_by_hand():
    # Every toy company can be compared with the other four. Same major group:
    # HIGH-HIGH2 (73) and TWIN1-TWIN2 (20); LOW (53) is alone.
    # Random peers: HIGH, HIGH2, TWIN1, TWIN2 each expect 2 slots x 1/4 = 0.5, LOW 0,
    # so 2.0 of 10 slots (20%). Ceiling: 1 + 1 + 0 + 1 + 1 = 4 slots.
    m = _toy_model(k=2)
    a = pr.agreement(m)
    assert a["slots"] == 10
    assert a["expected"] == pytest.approx(2.0)
    assert a["ceiling"] == 4
    assert a["hits"] == 4                      # each pair names its partner first


def test_measure_on_the_real_universe(wh):
    m = pr.measure(wh, permutations=50)
    assert m["companies"] == 100 and m["k"] == 5
    assert m["peer_slots"] >= 5 * m["companies_with_k_peers"]
    assert 0 < m["random_baseline_share"] < m["same_sic2_share"] <= m["ceiling_share"] <= 1
    assert m["same_sic4"] <= m["same_sic2"]
    assert sum(v["slots"] for v in m["per_division"].values()) == m["peer_slots"]
    assert m["graph"]["nodes"]["company"] == 100
    assert m["graph"]["edges"]["in_industry"] == 100
    # the shuffle uses a fixed seed, so it is repeatable
    assert pr.measure(wh, permutations=50)["label_shuffle"] == m["label_shuffle"]


def test_bank_ratios_give_the_banks_peers(wh):
    # On the 15 ratios the model had before the two bank ratios, a finance
    # filer reported a median of 9 and six had too few to be compared; with
    # provision to average loans and net interest income to average assets
    # four of them (the big banks) get five peers, mostly other finance filers.
    rows = pr.company_rows(wh)
    before = pr.finance_coverage(rows, features=[f for f in pr.FEATURES
                                                 if f.key not in pr.BANK_FEATURES])
    after = pr.finance_coverage(rows)
    assert (before["ratios"], after["ratios"]) == (15, 17)
    assert before["with_no_peers"] == ["BAC", "IBKR", "JPM", "MS", "WELL", "WFC"]
    assert after["with_no_peers"] == ["IBKR", "WELL"]
    assert (before["median_ratios_reported"], after["median_ratios_reported"]) == (9, 10)
    assert after["finance_peers"] / after["peer_slots"] > before["finance_peers"] / before["peer_slots"]
