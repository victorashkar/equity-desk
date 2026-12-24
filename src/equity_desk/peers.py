"""Peer similarity on standardised ratio vectors, and the company knowledge graph.

Each company is described by 17 ratios from its latest fiscal year (the same
year the screener shows): four margins, two returns, two growth rates, four
balance sheet ratios, three business-model ratios and two bank ratios
(provision to average loans and net interest income to average assets, which
only finance, insurance and real-estate filers have; for them they replace
the gross margin and current ratio a bank's statements do not have). Dollar amounts are left
out on purpose, so a small and a large company with the same economics look
alike.

Standardisation, one ratio at a time over the companies that report it:

1. Winsorise: values below the 5th percentile are raised to it and values
   above the 95th are lowered to it (linear interpolation between ranks, as in
   a spreadsheet's PERCENTILE.INC). One company with negative equity or an
   interest cover of 400x then cannot dominate a ratio.
2. z-score: subtract the mean and divide by the population standard deviation
   of the winsorised values. A z of +1 means one standard deviation above the
   universe average.

Missing values stay missing. Two companies are compared on the ratios both
report, and only when they share at least MIN_SHARED of them:

    similarity(a, b) = sum(za_i * zb_i) / (sqrt(sum za_i^2) * sqrt(sum zb_i^2))

with every sum over the shared ratios: the cosine of the angle between the two
vectors. It runs from -1 (opposite profiles) to +1 (same direction). Ratio i
contributes za_i * zb_i / (|za| * |zb|); the contributions add up to the
similarity, so the largest ones are the ratios that make two companies alike.

The nearest peers of a company are the companies with the highest similarity;
ties are broken by ticker, so the result does not depend on input order.

The graph (NetworkX) has three kinds of node: company, SIC industry (4-digit
code) and SIC major group (first two digits). Edges:

- company -> industry: the company files under that SIC code (EDGAR submissions);
- industry -> major group: the code's first two digits;
- company -- company: one of the two is among the other's PEERS_PER_COMPANY
  nearest peers, with the similarity, its rank from each side, whether the
  two share the 4-digit or 2-digit SIC code, and the top contributing ratios.

Every edge carries a plain-text "reason".
"""

from __future__ import annotations

import math
import random
import statistics
import time
from dataclasses import dataclass, field

import networkx as nx

from .universe import DIVISION_NAMES, sic_division

MIN_SHARED = 8          # ratios both companies must report to be compared
PEERS_PER_COMPANY = 5
TOP_CONTRIBUTIONS = 3
WINSOR = (5.0, 95.0)    # percentiles


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    group: str
    formula: str


FEATURES: list[Feature] = [
    Feature("gross_margin", "Gross margin", "Profitability", "Gross profit / Revenue"),
    Feature("operating_margin", "Operating margin", "Profitability", "Operating income / Revenue"),
    Feature("net_margin", "Net margin", "Profitability", "Net income / Revenue"),
    Feature("fcf_margin", "FCF margin", "Profitability", "(Operating cash flow - Capex) / Revenue"),
    Feature("roe", "ROE", "Returns", "Net income / average equity"),
    Feature("roic", "ROIC", "Returns", "Operating income x (1 - tax rate) / (Equity + Debt - Cash)"),
    Feature("revenue_growth", "Revenue growth", "Growth", "Revenue / prior-year revenue - 1"),
    Feature("revenue_cagr_3y", "Revenue CAGR, 3y", "Growth", "(Revenue / revenue 3 years earlier)^(1/3) - 1"),
    Feature("debt_to_equity", "Debt to equity", "Balance sheet", "(Long-term + short-term debt) / Equity"),
    Feature("current_ratio", "Current ratio", "Balance sheet", "Current assets / Current liabilities"),
    Feature("liabilities_to_assets", "Liabilities to assets", "Balance sheet",
            "Total liabilities / Total assets"),
    Feature("interest_cover", "Interest cover", "Balance sheet", "Operating income / Interest expense"),
    Feature("asset_turnover", "Asset turnover", "Business model", "Revenue / Total assets"),
    Feature("capex_intensity", "Capex intensity", "Business model", "Capex / Revenue"),
    Feature("rnd_intensity", "R&D intensity", "Business model", "Research and development / Revenue"),
    Feature("provision_to_average_loans", "Provision to average loans", "Bank",
            "Provision for credit losses / average loans"),
    Feature("nii_to_average_assets", "Net interest income to assets", "Bank",
            "Net interest income / average total assets"),
]
BY_KEY = {f.key: f for f in FEATURES}
_MART_RATIOS = [f.key for f in FEATURES[:10]] + ["interest_cover", "provision_to_average_loans",
                                                  "nii_to_average_assets"]

# Latest fiscal year per company, as in the screener. The three business-model
# ratios and liabilities to assets come from the fundamentals of that year.
_SQL = f"""
WITH latest AS (
    SELECT ticker, max(fiscal_year) AS fiscal_year FROM mart.fundamentals_wide GROUP BY ticker
),
r AS (
    SELECT r.ticker,
           {", ".join(f"max(r.value) FILTER (WHERE r.ratio = '{k}') AS {k}" for k in _MART_RATIOS)}
    FROM mart.ratios r JOIN latest l ON l.ticker = r.ticker AND l.fiscal_year = r.fiscal_year
    GROUP BY r.ticker
)
SELECT c.ticker, c.name, c.sic, c.sic_description, l.fiscal_year,
       {", ".join(f"r.{k}" for k in _MART_RATIOS)},
       f.revenue, f.total_assets, f.total_liabilities, f.capex, f.rnd
FROM raw.companies c
LEFT JOIN latest l ON l.ticker = c.ticker
LEFT JOIN r ON r.ticker = c.ticker
LEFT JOIN mart.fundamentals_wide f ON f.ticker = c.ticker AND f.fiscal_year = l.fiscal_year
ORDER BY c.ticker
"""


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def company_rows(con) -> list[dict]:
    """One dict per company: identity, latest fiscal year and the 17 ratios (None = missing)."""
    cur = con.execute(_SQL)
    cols = [d[0] for d in cur.description]
    out = []
    for row in cur.fetchall():
        d = dict(zip(cols, row))
        rev = d.pop("revenue")
        assets = d.pop("total_assets")
        d["liabilities_to_assets"] = _div(d.pop("total_liabilities"), assets)
        d["asset_turnover"] = _div(rev, assets) if rev is not None and rev > 0 else None
        d["capex_intensity"] = _div(d.pop("capex"), rev) if rev is not None and rev > 0 else None
        d["rnd_intensity"] = _div(d.pop("rnd"), rev) if rev is not None and rev > 0 else None
        out.append(d)
    return out


# ---------------------------------------------------------------- standardising

def percentile(values: list[float], p: float) -> float:
    """Percentile with linear interpolation between closest ranks (PERCENTILE.INC)."""
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * p / 100
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


@dataclass(frozen=True)
class Scale:
    low: float       # winsorising bounds
    high: float
    mean: float      # of the winsorised values
    std: float       # population standard deviation of the winsorised values
    n: int           # companies reporting the ratio


def fit_scales(rows: list[dict], features: list[Feature] = FEATURES,
               winsor: tuple[float, float] = WINSOR) -> dict[str, Scale]:
    """Winsorising bounds, mean and standard deviation per ratio. A ratio reported
    by fewer than three companies, or with no spread, is left out."""
    scales = {}
    for f in features:
        xs = [r[f.key] for r in rows if r.get(f.key) is not None]
        if len(xs) < 3:
            continue
        lo, hi = percentile(xs, winsor[0]), percentile(xs, winsor[1])
        clipped = [min(max(x, lo), hi) for x in xs]
        mean = statistics.fmean(clipped)
        std = statistics.pstdev(clipped)
        if std > 0:
            scales[f.key] = Scale(lo, hi, mean, std, len(xs))
    return scales


def standardise(row: dict, scales: dict[str, Scale]) -> dict[str, float]:
    """z-scores of one company's reported ratios; missing ratios are absent."""
    z = {}
    for key, s in scales.items():
        x = row.get(key)
        if x is not None:
            z[key] = (min(max(x, s.low), s.high) - s.mean) / s.std
    return z


# ---------------------------------------------------------------- similarity

@dataclass(frozen=True)
class Similarity:
    score: float
    shared: tuple[str, ...]                       # ratios both report, in FEATURES order
    contributions: dict[str, float]               # ratio -> za*zb/(|za||zb|); sums to score


def cosine(za: dict[str, float], zb: dict[str, float],
           min_shared: int = MIN_SHARED) -> Similarity | None:
    """Cosine similarity over the ratios both companies report, or None when they
    share fewer than min_shared ratios or one vector is all zeros."""
    shared = tuple(k for k in za if k in zb)
    if len(shared) < min_shared:
        return None
    na = math.sqrt(sum(za[k] ** 2 for k in shared))
    nb = math.sqrt(sum(zb[k] ** 2 for k in shared))
    if na == 0 or nb == 0:
        return None
    contrib = {k: za[k] * zb[k] / (na * nb) for k in shared}
    return Similarity(sum(contrib.values()), shared, contrib)


@dataclass(frozen=True)
class Peer:
    ticker: str
    rank: int
    similarity: Similarity

    def top_ratios(self, n: int = TOP_CONTRIBUTIONS) -> list[tuple[str, float]]:
        """The n ratios that add most to the similarity (largest positive
        contribution first; ties by FEATURES order)."""
        order = {f.key: i for i, f in enumerate(FEATURES)}
        items = sorted(self.similarity.contributions.items(), key=lambda kv: (-kv[1], order.get(kv[0], 99)))
        return [(k, c) for k, c in items[:n] if c > 0]


@dataclass
class PeerModel:
    rows: dict[str, dict]                         # ticker -> company row
    scales: dict[str, Scale]
    z: dict[str, dict[str, float]]                # ticker -> z-scores
    peers: dict[str, list[Peer]] = field(default_factory=dict)
    comparable: dict[str, int] = field(default_factory=dict)   # companies it could be compared with
    min_shared: int = MIN_SHARED


def nearest(z: dict[str, dict[str, float]], k: int = PEERS_PER_COMPANY,
            min_shared: int = MIN_SHARED) -> tuple[dict[str, list[Peer]], dict[str, int]]:
    """Top-k peers for every company (highest similarity, ties by ticker)."""
    tickers = sorted(z)
    sims: dict[str, list[tuple[str, Similarity]]] = {t: [] for t in tickers}
    for i, a in enumerate(tickers):
        for b in tickers[i + 1:]:
            s = cosine(z[a], z[b], min_shared)
            if s is not None:
                sims[a].append((b, s))
                # b sees the same pair from its side: same score, same contributions
                sims[b].append((a, s))
    peers, comparable = {}, {}
    for t in tickers:
        ranked = sorted(sims[t], key=lambda bs: (-bs[1].score, bs[0]))
        peers[t] = [Peer(b, n + 1, s) for n, (b, s) in enumerate(ranked[:k])]
        comparable[t] = len(ranked)
    return peers, comparable


def fit(rows: list[dict], k: int = PEERS_PER_COMPANY, min_shared: int = MIN_SHARED,
        features: list[Feature] = FEATURES) -> PeerModel:
    scales = fit_scales(rows, features)
    z = {r["ticker"]: standardise(r, scales) for r in rows}
    peers, comparable = nearest(z, k, min_shared)
    return PeerModel({r["ticker"]: r for r in rows}, scales, z, peers, comparable, min_shared)


def load(con, k: int = PEERS_PER_COMPANY) -> PeerModel:
    return fit(company_rows(con), k)


# ---------------------------------------------------------------- reasons

def sic_relation(sic_a: str | None, sic_b: str | None) -> str | None:
    """'sic4' when the 4-digit codes match, 'sic2' when only the first two digits
    do, None otherwise (or when a code is missing)."""
    if not sic_a or not sic_b:
        return None
    if sic_a == sic_b:
        return "sic4"
    if sic_a[:2] == sic_b[:2]:
        return "sic2"
    return None


def _ratio_text(key: str, contrib: float, za: float, zb: float) -> str:
    return f"{BY_KEY[key].label} ({contrib:+.2f}; z {za:+.1f} and {zb:+.1f})"


def peer_reason(model: PeerModel, a: str, b: str, sim: Similarity) -> str:
    ra, rb = model.rows[a], model.rows[b]
    rel = sic_relation(ra["sic"], rb["sic"])
    if rel == "sic4":
        sic_text = f"same SIC code {ra['sic']} ({ra['sic_description']})"
    elif rel == "sic2":
        sic_text = f"same SIC major group {ra['sic'][:2]} ({ra['sic']} and {rb['sic']})"
    else:
        sic_text = f"different SIC major groups ({ra['sic'] or 'none'} and {rb['sic'] or 'none'})"
    top = Peer(b, 0, sim).top_ratios()
    parts = [_ratio_text(k, c, model.z[a][k], model.z[b][k]) for k, c in top]
    return (f"cosine similarity {sim.score:.2f} over {len(sim.shared)} shared ratios; "
            f"most alike on {', '.join(parts) or 'no ratio (no positive contribution)'}; {sic_text}")


# ---------------------------------------------------------------- graph

def company_node(t: str) -> str:
    return f"company:{t}"


def industry_node(sic: str) -> str:
    return f"industry:{sic}"


def group_node(sic2: str) -> str:
    return f"sic_group:{sic2}"


def build_graph(model: PeerModel) -> nx.Graph:
    """Company, SIC industry and SIC major group nodes, with membership and peer
    edges. Nodes and edges are added in sorted order so two builds from the same
    data are identical, attribute for attribute."""
    g = nx.Graph()
    for t in sorted(model.rows):
        r = model.rows[t]
        g.add_node(company_node(t), kind="company", ticker=t, name=r["name"], sic=r["sic"],
                   fiscal_year=r["fiscal_year"], ratios_reported=len(model.z[t]))
    for sic in sorted({r["sic"] for r in model.rows.values() if r["sic"]}):
        desc = next(r["sic_description"] for t, r in sorted(model.rows.items()) if r["sic"] == sic)
        g.add_node(industry_node(sic), kind="industry", sic=sic, name=desc)
        sic2 = sic[:2]
        if not g.has_node(group_node(sic2)):
            div = sic_division(sic)
            g.add_node(group_node(sic2), kind="sic_group", sic2=sic2, division=div,
                       name=f"SIC major group {sic2} (division {div}, {DIVISION_NAMES.get(div, '?')})")
        g.add_edge(industry_node(sic), group_node(sic2), kind="in_group",
                   reason=f"SIC {sic} begins with {sic2}, so it belongs to major group {sic2}")
    for t in sorted(model.rows):
        r = model.rows[t]
        if r["sic"]:
            g.add_edge(company_node(t), industry_node(r["sic"]), kind="in_industry",
                       reason=f"{r['name']} files under SIC {r['sic']} ({r['sic_description']}) "
                              f"in its EDGAR submissions")
    for t in sorted(model.peers):
        for p in model.peers[t]:
            a, b = sorted((t, p.ticker))
            u, v = company_node(a), company_node(b)
            if g.has_edge(u, v):
                g.edges[u, v]["rank"][t] = p.rank
                continue
            sim = p.similarity
            g.add_edge(u, v, kind="peer", similarity=round(sim.score, 6),
                       shared_ratios=len(sim.shared), rank={t: p.rank},
                       sic_relation=sic_relation(model.rows[a]["sic"], model.rows[b]["sic"]),
                       top_ratios=[{"ratio": k, "contribution": round(c, 6)}
                                   for k, c in Peer(b, 0, sim).top_ratios()],
                       reason=peer_reason(model, a, b, sim))
    return g


def graph_json(g: nx.Graph) -> dict:
    """Node-link form of the graph, for export and for comparing two builds."""
    return nx.node_link_data(g, edges="edges")


def peer_table(model: PeerModel, ticker: str) -> list[dict]:
    """The nearest peers of one company, with the reason for each."""
    out = []
    for p in model.peers.get(ticker, []):
        r = model.rows[p.ticker]
        out.append({"rank": p.rank, "ticker": p.ticker, "name": r["name"],
                    "sic": r["sic"], "industry": r["sic_description"],
                    "similarity": p.similarity.score,
                    "shared_ratios": len(p.similarity.shared),
                    "sic_relation": sic_relation(model.rows[ticker]["sic"], r["sic"]),
                    "top_ratios": [BY_KEY[k].label for k, _ in p.top_ratios()],
                    "reason": peer_reason(model, ticker, p.ticker, p.similarity)})
    return out


# ---------------------------------------------------------------- benchmark

def sic2_agreement(peers: dict[str, list[Peer]], sic: dict[str, str | None]) -> tuple[int, int]:
    """(peer slots whose company shares the target's 2-digit SIC, peer slots)."""
    hits = slots = 0
    for t, ps in peers.items():
        for p in ps:
            slots += 1
            hits += bool(sic.get(t) and sic.get(p.ticker) and sic[t][:2] == sic[p.ticker][:2])
    return hits, slots


def agreement(model: PeerModel) -> dict:
    """Observed same-SIC-group peer slots, the expected number for random peers
    and the most that any choice of peers could reach. For each target the pool
    is every company it can be compared with (MIN_SHARED ratios in common)."""
    sic = {t: r["sic"] for t, r in model.rows.items()}
    hits, slots = sic2_agreement(model.peers, sic)
    expected = ceiling = 0.0
    for t, ps in model.peers.items():
        if not ps:
            continue
        pool = [b for b in model.z if b != t
                and cosine(model.z[t], model.z[b], model.min_shared) is not None]
        same = sum(1 for b in pool if sic[t] and sic[b] and sic[b][:2] == sic[t][:2])
        expected += len(ps) * same / len(pool)
        ceiling += min(len(ps), same)
    return {"hits": hits, "slots": slots, "expected": expected, "ceiling": ceiling}


BANK_FEATURES = ("provision_to_average_loans", "nii_to_average_assets")


def is_finance(sic: str | None) -> bool:
    """SIC 6000 to 6799: finance, insurance and real estate."""
    return bool(sic) and 6000 <= int(sic) <= 6799


def finance_coverage(rows: list[dict], k: int = PEERS_PER_COMPANY,
                     features: list[Feature] = FEATURES) -> dict:
    """How the finance, insurance and real-estate filers fare in the peer
    model fitted on `features`: ratios each reports (median against the other
    companies), how many get k peers and how many none, and how many of their
    peer slots go to another finance filer."""
    model = fit(rows, k, MIN_SHARED, features)
    fin = sorted(t for t, r in model.rows.items() if is_finance(r["sic"]))
    other = [t for t in model.rows if t not in set(fin)]
    reported = {t: len(model.z[t]) for t in model.rows}
    slots = sum(len(model.peers[t]) for t in fin)
    same = sum(is_finance(model.rows[p.ticker]["sic"]) for t in fin for p in model.peers[t])
    return {"ratios": len(model.scales), "companies": len(fin),
            "median_ratios_reported": statistics.median(reported[t] for t in fin),
            "median_ratios_reported_other": statistics.median(reported[t] for t in other),
            "with_k_peers": sum(len(model.peers[t]) == k for t in fin),
            "with_no_peers": [t for t in fin if not model.peers[t]],
            "peer_slots": slots, "finance_peers": same,
            "finance_peer_share": round(same / slots, 4) if slots else None}


def measure(con, k: int = PEERS_PER_COMPANY, permutations: int = 1000, seed: int = 11) -> dict:
    """Share of the top-k peers that share the target's 2-digit SIC code, against
    two baselines:

    - random peers: if the k peers were drawn at random from the companies the
      target can be compared with, the expected share is (same-group companies
      among them) / (all of them), averaged over the peer slots;
    - label shuffle: the SIC codes are shuffled across companies `permutations`
      times (fixed seed) with the peers held fixed; the p-value is the share of
      shuffles whose agreement is at least the observed one.

    Also the ceiling (the share if the peers were chosen from the same group
    first) and the time to fit the model and build the graph.
    """
    t0 = time.perf_counter()
    rows = company_rows(con)
    model = fit(rows, k)
    t_fit = time.perf_counter() - t0
    t1 = time.perf_counter()
    g = build_graph(model)
    t_graph = time.perf_counter() - t1

    sic = {t: r["sic"] for t, r in model.rows.items()}
    a = agreement(model)
    hits, slots, expected, ceiling = a["hits"], a["slots"], a["expected"], a["ceiling"]
    hits4 = sum(sic_relation(sic[t], sic[p.ticker]) == "sic4"
                for t, ps in model.peers.items() for p in ps)

    rng = random.Random(seed)
    tickers = sorted(sic)
    labels = [sic[t] for t in tickers]
    at_least = 0
    for _ in range(permutations):
        rng.shuffle(labels)
        h, _ = sic2_agreement(model.peers, dict(zip(tickers, labels)))
        at_least += h >= hits

    per_division = {}
    for t, ps in model.peers.items():
        d = sic_division(sic[t])
        v = per_division.setdefault(d, {"name": DIVISION_NAMES.get(d, "?"), "companies": 0,
                                        "hits": 0, "slots": 0})
        v["companies"] += 1
        v["slots"] += len(ps)
        v["hits"] += sum(bool(sic[p.ticker]) and sic[p.ticker][:2] == sic[t][:2] for p in ps)
    for v in per_division.values():
        v["share"] = round(v["hits"] / v["slots"], 4) if v["slots"] else None

    kinds = {}
    for _, d in g.nodes(data=True):
        kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    ekinds = {}
    for _, _, d in g.edges(data=True):
        ekinds[d["kind"]] = ekinds.get(d["kind"], 0) + 1
    reported = [len(z) for z in model.z.values()]
    # How the threshold on shared ratios changes the result (MIN_SHARED is fixed
    # in advance; this is reported, not used to choose it).
    sweep = {}
    for ms in (4, 6, 8, 10, 12):
        mm = fit(rows, k, ms)
        aa = agreement(mm)
        sweep[str(ms)] = {"companies_with_peers": sum(bool(ps) for ps in mm.peers.values()),
                          "same_sic2_share": round(aa["hits"] / aa["slots"], 4),
                          "random_baseline_share": round(aa["expected"] / aa["slots"], 4)}

    return {
        "companies": len(rows),
        "ratios": len(model.scales),
        "min_shared": MIN_SHARED,
        "k": k,
        "ratios_reported": {"min": min(reported), "median": statistics.median(reported),
                            "max": max(reported)},
        "companies_with_k_peers": sum(len(ps) == k for ps in model.peers.values()),
        "companies_with_no_peers": sorted(t for t, ps in model.peers.items() if not ps),
        "peer_slots": slots,
        "same_sic2": hits,
        "same_sic2_share": round(hits / slots, 4),
        "same_sic4": hits4,
        "random_baseline_share": round(expected / slots, 4),
        "ceiling_share": round(ceiling / slots, 4),
        "lift_over_random": round((hits / slots) / (expected / slots), 2),
        "label_shuffle": {"permutations": permutations, "seed": seed,
                          "at_least_observed": at_least,
                          "p_value": round((at_least + 1) / (permutations + 1), 4)},
        "per_division": dict(sorted(per_division.items())),
        "median_top1_similarity": round(statistics.median(
            ps[0].similarity.score for ps in model.peers.values() if ps), 4),
        "min_shared_sweep": sweep,
        # The finance filers with the two bank ratios, and on the 15 ratios
        # the model had before them (same rows, same rules).
        "finance": finance_coverage(rows, k),
        "finance_without_bank_ratios": finance_coverage(
            rows, k, [f for f in FEATURES if f.key not in BANK_FEATURES]),
        "graph": {"nodes": kinds, "edges": ekinds},
        "fit_ms": round(t_fit * 1000, 1),
        "graph_build_ms": round(t_graph * 1000, 1),
    }


def report(m: dict) -> str:
    lines = [
        f"Peer similarity on {m['companies']} companies, {m['ratios']} standardised ratios "
        f"(each company reports {m['ratios_reported']['min']} to {m['ratios_reported']['max']}, "
        f"median {m['ratios_reported']['median']}; pairs need {m['min_shared']} in common):",
        f"  top-{m['k']} peers sharing the 2-digit SIC code: {m['same_sic2']} of {m['peer_slots']} "
        f"({m['same_sic2_share']:.1%}); random peers would give {m['random_baseline_share']:.1%} "
        f"({m['lift_over_random']}x lift); ceiling {m['ceiling_share']:.1%}",
        f"  label shuffle: {m['label_shuffle']['at_least_observed']} of "
        f"{m['label_shuffle']['permutations']} shuffles matched it (p = {m['label_shuffle']['p_value']})",
        f"  same 4-digit SIC: {m['same_sic4']} of {m['peer_slots']}; median top-1 similarity "
        f"{m['median_top1_similarity']}",
        f"  companies with {m['k']} peers: {m['companies_with_k_peers']}; with none: "
        f"{', '.join(m['companies_with_no_peers']) or 'none'}",
    ]
    for key, what in (("finance_without_bank_ratios", "without the bank ratios"),
                      ("finance", "with them")):
        f = m[key]
        lines.append(
            f"  finance filers {what} ({f['ratios']} ratios): median {f['median_ratios_reported']} "
            f"reported against {f['median_ratios_reported_other']} for the others; "
            f"{f['with_k_peers']} of {f['companies']} with {m['k']} peers, none for "
            f"{', '.join(f['with_no_peers']) or 'no one'}; {f['finance_peers']} of {f['peer_slots']} "
            f"peer slots go to another finance filer")
    for d, v in m["per_division"].items():
        share = f"{v['share']:.1%}" if v["share"] is not None else "n/a"
        lines.append(f"  {d} {v['name']}: {v['companies']} companies, {v['hits']} of {v['slots']} ({share})")
    lines.append("  by the minimum of shared ratios: " + "; ".join(
        f"{ms}: {v['same_sic2_share']:.1%} vs {v['random_baseline_share']:.1%} random, "
        f"{v['companies_with_peers']} companies with peers" for ms, v in m["min_shared_sweep"].items()))
    gn, ge = m["graph"]["nodes"], m["graph"]["edges"]
    lines.append(f"  graph: {', '.join(f'{v} {k}' for k, v in gn.items())} nodes; "
                 f"{', '.join(f'{v} {k}' for k, v in ge.items())} edges; fit {m['fit_ms']} ms, "
                 f"graph {m['graph_build_ms']} ms")
    return "\n".join(lines)


if __name__ == "__main__":
    from datetime import date

    from . import config
    from .warehouse import build
    _con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22))
    print(report(measure(_con)))
