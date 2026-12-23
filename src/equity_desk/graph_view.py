"""The research memory as JSON for the Graph tab: nodes with their colour
groups, links with their reasons, the order in which nodes entered the memory
(for the 'grow' playback) and a short guided tour of what the graph shows.

The graph itself comes from memory.build_graph; nothing here adds facts. Three
colourings are offered, each a fixed rule a reader can check by hand:

  industry   the SIC division of the node's company (company, filing, metric
             and case nodes take their company's; an industry or major group
             its own). Each division keeps one colour whatever is shown.
  valuation  the P/E band of the node's company from mart.valuation_snapshot
             (latest close over the latest fiscal year's diluted EPS). Only
             companies with a stored price have a P/E; the rest read
             "no stored price", never a guessed band.
  topic      for notes and saved answers, the topic whose keywords occur most
             often in the text (ties go to the earlier topic in TOPICS, no
             keyword gives "other"); saved analyses are "similar cases".
             Warehouse nodes read "not a note".

The playback order: a node appears on the date it entered the memory (the
`entered` attribute: filing date for filings, the filing date of the year's
figures for metrics, the time of saving for the user's items). A company,
SIC industry or major group has no date of its own in that sense (a company's
`entered` is the day it was retrieved), so it appears with the earliest node
it links to: a company with its first stored filing or ratio value (not with
its peers), an industry with its first company, a major group with its first
industry. Ties go by kind
(structure first) and then by id, so the order is the same on every build.

    python -m equity_desk.graph_view --out graph.json [--with-metrics]
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

import networkx as nx

from . import memory as mem
from . import peers as pr
from .universe import DIVISION_NAMES, sic_division

THEMES = ("industry", "valuation", "topic")
THEME_LABELS = {"industry": "Industry (SIC division)", "valuation": "Valuation band (P/E)",
                "topic": "Note topic"}

# Node kinds in the order they appear on the same day, and whether the Graph
# tab shows them by default. The 10,008 metric nodes are off by default: they
# triple the node count and are reached from their company instead.
KINDS = ("sic_group", "industry", "company", "filing", "metric", "case", "note", "answer",
         "analysis")
DEFAULT_KINDS = tuple(k for k in KINDS if k != "metric")
KIND_LABELS = {"sic_group": "SIC major groups", "industry": "SIC industries",
               "company": "Companies", "filing": "Filings", "metric": "Ratio values",
               "case": "Cases", "note": "Notes", "answer": "Saved answers",
               "analysis": "Saved analyses"}
KIND_PLURAL = {"sic_group": "SIC major groups", "industry": "SIC industries",
               "company": "companies", "filing": "filings", "metric": "ratio values",
               "case": "cases", "note": "notes", "answer": "saved answers",
               "analysis": "saved analyses"}
KIND_SIZE = {"sic_group": 14, "industry": 8, "company": 10, "filing": 1, "metric": 0.5,
             "case": 4, "note": 6, "answer": 6, "analysis": 6}

# Categorical slots (validated light/dark pairs), assigned to SIC divisions by
# letter, not by size, so a division keeps its colour when a filter hides others.
SLOTS = [("#257de0", "#338ced"), ("#f47230", "#e76624"), ("#00b894", "#00a888"),
         ("#f2a600", "#d28e05"), ("#ee7fac", "#e24d8b"), ("#008a17", "#0aac23"),
         ("#6a4ce2", "#9887ef"), ("#ec4647", "#eb6263")]
GREY = ("#9a9a9a", "#6b6b6b")
DIVISION_SLOTS = {"B": 0, "C": 1, "D": 2, "E": 3, "F": 4, "G": 5, "H": 6, "I": 7}

# P/E bands, low to high, on a one-hue ramp (an ordered scale, so no rainbow).
PE_BANDS = [("pe_lt20", "P/E below 20", None, 20.0, ("#84b9f3", "#b6d5f8")),
            ("pe_20_30", "P/E 20 to 30", 20.0, 30.0, ("#338ced", "#6aabf1")),
            ("pe_30_40", "P/E 30 to 40", 30.0, 40.0, ("#1b64be", "#257de0")),
            ("pe_ge40", "P/E 40 or more", 40.0, None, ("#0e3d7e", "#1757ac"))]
PE_NEGATIVE = ("pe_negative", "Loss (P/E not meaningful)", ("#ec4647", "#eb6263"))
PE_NONE = ("pe_none", "No stored price", GREY)

# Note topics and their keywords (lower case; a keyword matches at the start
# of a word, so "margin" also matches "margins").
TOPICS: list[tuple[str, str, tuple[str, ...]]] = [
    ("valuation", "Valuation", ("valuation", "dcf", "p/e", "multiple", "cheap", "expensive",
                                "price", "ev/ebit", "discount", "yield", "overvalued",
                                "undervalued")),
    ("growth", "Growth", ("growth", "grow", "revenue", "sales", "cagr", "expand")),
    ("profitability", "Profitability", ("margin", "profit", "roe", "roic", "earnings",
                                        "income")),
    ("balance_sheet", "Balance sheet", ("debt", "leverage", "cash", "liquidity", "interest",
                                        "borrow")),
    ("risk", "Risk", ("risk", "lawsuit", "litigation", "regulat", "competition", "uncertain")),
]
TOPIC_SLOTS = {"valuation": 0, "growth": 1, "profitability": 2, "balance_sheet": 3,
               "risk": 4, "similar_cases": 6}
TOPIC_OTHER = ("other", "Other topic", ("#666666", "#b0b0b0"))
TOPIC_NONE = ("not_a_note", "Not a note", ("#d0d0d0", "#3a3a3a"))


# ---------------------------------------------------------------- groups

def node_company(g: nx.Graph, n: str) -> str | None:
    """The ticker a node belongs to, if any."""
    d = g.nodes[n]
    if d["kind"] in ("company", "filing", "metric"):
        return d.get("ticker")
    if d["kind"] == "case":
        return mem.case_company(n)
    return None


def industry_group(g: nx.Graph, n: str) -> str | None:
    """SIC division letter of a node, or None (user items, unclassified)."""
    d = g.nodes[n]
    if d["kind"] == "sic_group":
        return d.get("division")
    if d["kind"] == "industry":
        return sic_division(d["sic"])
    t = node_company(g, n)
    comp = g.nodes.get(pr.company_node(t)) if t else None
    return sic_division(comp["sic"]) if comp and comp.get("sic") else None


def pe_band(pe: float | None) -> str:
    if pe is None or (isinstance(pe, float) and math.isnan(pe)):
        return PE_NONE[0]
    if pe <= 0:
        return PE_NEGATIVE[0]
    for key, _, lo, hi, _ in PE_BANDS:
        if (lo is None or pe >= lo) and (hi is None or pe < hi):
            return key
    raise AssertionError(pe)


def topic_of(text: str) -> str:
    """The topic with the most keyword hits in `text`; 'other' when none."""
    words = text.lower()
    best, best_hits = TOPIC_OTHER[0], 0
    for key, _, keywords in TOPICS:
        hits = sum(len(re.findall(r"(?<![a-z])" + re.escape(k), words)) for k in keywords)
        if hits > best_hits:
            best, best_hits = key, hits
    return best


def item_text(store: mem.MemoryStore | None, n: str) -> str:
    item = store.get(n) if store is not None else None
    if item is None:
        return ""
    body = item["body"]
    return " ".join(str(body.get(k, "")) for k in ("text", "question")) + " " + item["title"]


def topic_group(g: nx.Graph, n: str, store: mem.MemoryStore | None) -> str:
    kind = g.nodes[n]["kind"]
    if kind == "analysis":
        return "similar_cases"
    if kind in ("note", "answer"):
        return topic_of(item_text(store, n))
    return TOPIC_NONE[0]


def legends() -> dict[str, list[dict]]:
    """Every group of every colouring, with its label and light/dark colour."""
    industry = [{"key": div, "label": f"{div} {DIVISION_NAMES[div]}",
                 "light": SLOTS[s][0], "dark": SLOTS[s][1]}
                for div, s in sorted(DIVISION_SLOTS.items())]
    industry.append({"key": "other", "label": "Other division or none",
                     "light": GREY[0], "dark": GREY[1]})
    valuation = [{"key": k, "label": label, "light": c[0], "dark": c[1]}
                 for k, label, _, _, c in PE_BANDS]
    valuation += [{"key": k, "label": label, "light": c[0], "dark": c[1]}
                  for k, label, c in (PE_NEGATIVE, PE_NONE)]
    topic = [{"key": k, "label": label, "light": SLOTS[TOPIC_SLOTS[k]][0],
              "dark": SLOTS[TOPIC_SLOTS[k]][1]} for k, label, _ in TOPICS]
    topic.append({"key": "similar_cases", "label": "Similar cases (saved analysis)",
                  "light": SLOTS[TOPIC_SLOTS["similar_cases"]][0],
                  "dark": SLOTS[TOPIC_SLOTS["similar_cases"]][1]})
    topic += [{"key": k, "label": label, "light": c[0], "dark": c[1]}
              for k, label, c in (TOPIC_OTHER, TOPIC_NONE)]
    return {"industry": industry, "valuation": valuation, "topic": topic}


# ---------------------------------------------------------------- order

def appearance_dates(g: nx.Graph) -> dict[str, str]:
    """The date each node appears in the playback (see the module docstring)."""
    out: dict[str, str] = {}
    for n, d in g.nodes(data=True):
        if d["kind"] not in ("company", "industry", "sic_group") and d.get("entered"):
            out[n] = str(d["entered"])[:10]
    for n, d in g.nodes(data=True):
        if d["kind"] == "company":
            # its own filings, ratio values, cases and items; not its peers
            linked = [out[m] for m in g.neighbors(n)
                      if m in out and g.nodes[m]["kind"] not in ("company", "industry", "sic_group")]
            out[n] = min(linked + [str(d.get("entered") or "9999-12-31")[:10]])
    for kind, member in (("industry", "company"), ("sic_group", "industry")):
        for n, d in g.nodes(data=True):
            if d["kind"] == kind:
                linked = [out[m] for m in g.neighbors(n)
                          if g.nodes[m]["kind"] == member and m in out]
                out[n] = min(linked) if linked else "9999-12-31"
    return out


def playback_order(g: nx.Graph) -> list[str]:
    dates = appearance_dates(g)
    rank = {k: i for i, k in enumerate(KINDS)}
    return sorted(g.nodes, key=lambda n: (dates[n], rank.get(g.nodes[n]["kind"], 99), n))


# ---------------------------------------------------------------- tour

def tour(g: nx.Graph) -> list[dict]:
    """A few findings read off the graph, each centred on one node."""
    steps: list[dict] = []
    counts: dict[str, int] = {}
    for _, d in g.nodes(data=True):
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    companies = [n for n, d in g.nodes(data=True) if d["kind"] == "company"]
    if not companies:
        return steps
    shown = ", ".join(f"{v:,} {KIND_PLURAL[k]}" for k, v in
                      sorted(counts.items(), key=lambda kv: KINDS.index(kv[0])))
    steps.append({"node": None, "title": "The research memory",
                  "text": f"{g.number_of_nodes():,} nodes and {g.number_of_edges():,} links: "
                          f"{shown}. Every link carries the reason it exists; click a node "
                          "to read them."})

    groups = [n for n, d in g.nodes(data=True) if d["kind"] == "sic_group"]
    if groups:
        def members(grp):
            inds = [m for m in g.neighbors(grp) if g.nodes[m]["kind"] == "industry"]
            return sorted({c for i in inds for c in g.neighbors(i) if g.nodes[c]["kind"] == "company"})
        biggest = max(groups, key=lambda grp: (len(members(grp)), grp))
        m = members(biggest)
        steps.append({"node": biggest, "title": "The largest industry cluster",
                      "text": f"{g.nodes[biggest]['name']} holds {len(m)} of the "
                              f"{len(companies)} companies, the most of any major group."})

    peer_edges = [(u, v, d) for u, v, d in g.edges(data=True) if d["kind"] == "peer"]
    if peer_edges:
        degree: dict[str, int] = {}
        named_by: dict[str, int] = {}
        for u, v, d in peer_edges:
            degree[u] = degree.get(u, 0) + 1
            degree[v] = degree.get(v, 0) + 1
            for t in d.get("rank", {}):          # t listed the other end as a peer
                other = v if pr.company_node(t) == u else u
                named_by[other] = named_by.get(other, 0) + 1
        hub = max(degree, key=lambda n: (degree[n], n))
        steps.append({"node": hub, "title": "The most connected peer",
                      "text": f"{g.nodes[hub]['name']} ({g.nodes[hub]['ticker']}) has "
                              f"{degree[hub]} peer links, the most of any company: "
                              f"{named_by.get(hub, 0)} companies list it among their five "
                              "nearest by financial profile."})
        across = [(u, v, d) for u, v, d in peer_edges if d.get("sic_relation") is None]
        if across:
            u, v, d = max(across, key=lambda e: (e[2]["similarity"], e[0], e[1]))
            steps.append({"node": u, "title": "Alike in numbers, apart in industry",
                          "text": f"{g.nodes[u]['name']} ({g.nodes[u]['ticker']}) and "
                                  f"{g.nodes[v]['name']} ({g.nodes[v]['ticker']}) are "
                                  f"the most similar pair (cosine {d['similarity']:.2f}) whose "
                                  "SIC codes share no major group. "
                                  f"{len(across)} of {len(peer_edges)} peer links cross major "
                                  "groups like this."})
        lonely = sorted(n for n in companies if n not in degree)
        if lonely:
            names = ", ".join(g.nodes[n]["ticker"] for n in lonely)
            steps.append({"node": lonely[0], "title": "Companies without peers",
                          "text": f"{len(lonely)} companies have no peer links ({names}): "
                                  "their filings give too few of the 15 ratios to compare, "
                                  "and missing ratios are not filled in."})

    items = [n for n, d in g.nodes(data=True) if d["kind"] in mem.ITEM_KINDS]
    if items:
        latest = max(items, key=lambda n: (str(g.nodes[n].get("entered")), n))
        steps.append({"node": latest, "title": "Your latest saved item",
                      "text": f"{latest}: {g.nodes[latest]['name']}, linked to "
                              f"{g.degree(latest)} nodes."})
    return steps


# ---------------------------------------------------------------- export

def valuation_pe(con) -> dict[str, float | None]:
    return dict(con.execute("SELECT ticker, pe FROM mart.valuation_snapshot").fetchall())


def export(g: nx.Graph, pe: dict[str, float | None] | None = None,
           store: mem.MemoryStore | None = None,
           kinds: tuple[str, ...] | list[str] | None = DEFAULT_KINDS) -> dict:
    """The graph as {"nodes", "links", "legends", "tour", "meta"}.

    Nodes are listed in playback order, each with `order` (0, 1, ...), the
    date it appears, its colour group under every theme and a size; links
    whose two ends are both shown are kept, with their kind and reason.
    `kinds=None` keeps every kind."""
    pe = pe or {}
    keep = set(KINDS if kinds is None else kinds)
    dates = appearance_dates(g)
    order = [n for n in playback_order(g) if g.nodes[n]["kind"] in keep]
    nodes = []
    for i, n in enumerate(order):
        d = g.nodes[n]
        t = node_company(g, n)
        div = industry_group(g, n)
        nodes.append({
            "id": n, "kind": d["kind"], "name": d.get("name", n), "order": i,
            "appears": dates[n], "entered": str(d["entered"]) if d.get("entered") else None,
            "company": t, "size": KIND_SIZE.get(d["kind"], 1),
            "groups": {"industry": div if div in DIVISION_SLOTS else "other",
                       "valuation": pe_band(pe.get(t)) if t else PE_NONE[0],
                       "topic": topic_group(g, n, store)},
        })
    shown = set(order)
    links = [{"source": u, "target": v, "kind": d["kind"], "reason": d.get("reason", "")}
             for u, v, d in g.edges(data=True) if u in shown and v in shown]
    counts = {theme: {} for theme in THEMES}
    for nd in nodes:
        for theme in THEMES:
            k = nd["groups"][theme]
            counts[theme][k] = counts[theme].get(k, 0) + 1
    legend = {theme: [dict(e, count=counts[theme].get(e["key"], 0)) for e in entries]
              for theme, entries in legends().items()}
    sub = g.subgraph(shown)
    return {"nodes": nodes, "links": links, "legends": legend, "tour": tour(sub),
            "meta": {"nodes": len(nodes), "links": len(links),
                     "kinds": {k: sum(1 for nd in nodes if nd["kind"] == k) for k in KINDS
                               if k in keep},
                     "first": nodes[0]["appears"] if nodes else None,
                     "last": nodes[-1]["appears"] if nodes else None}}


def build(con, store: mem.MemoryStore | None = None,
          kinds: tuple[str, ...] | list[str] | None = DEFAULT_KINDS,
          graph: nx.Graph | None = None) -> dict:
    g = graph if graph is not None else mem.build_graph(con, store)
    return export(g, valuation_pe(con), store, kinds)


# The node panel lists the most telling links first.
LINK_ORDER = ("peer", "in_industry", "in_group", "about", "cites", "current_case", "similar_case",
              "case_of", "filed", "reported_in", "describes")


def node_details(g: nx.Graph, n: str, limit: int = 25) -> dict | None:
    """One node's attributes and its links with their reasons (peers first,
    then industry, user items, filings and ratio values), for the panel shown
    when a node is clicked."""
    if not g.has_node(n):
        return None
    d = dict(g.nodes[n])
    links = sorted(({"other": m, "name": g.nodes[m].get("name", m), "kind": e["kind"],
                     "reason": e.get("reason", "")} for m, e in g[n].items()),
                   key=lambda x: (LINK_ORDER.index(x["kind"]) if x["kind"] in LINK_ORDER
                                  else len(LINK_ORDER), x["other"]))
    return {"id": n, "attrs": d, "links": links[:limit], "more": max(0, len(links) - limit),
            "total": len(links)}


def main(argv: list[str] | None = None) -> None:
    import duckdb

    from . import config
    ap = argparse.ArgumentParser(description="Export the research memory graph as JSON")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--with-metrics", action="store_true", help="include the ratio-value nodes")
    args = ap.parse_args(argv)
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    store = mem.MemoryStore(config.MEMORY_DB, con) if config.MEMORY_DB.exists() else None
    out = build(con, store, None if args.with_metrics else DEFAULT_KINDS)
    args.out.write_text(json.dumps(out, default=str))
    m = out["meta"]
    print(f"wrote {args.out}: {m['nodes']:,} nodes, {m['links']:,} links, "
          f"appearing {m['first']} to {m['last']}")


if __name__ == "__main__":
    main()
