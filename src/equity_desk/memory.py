"""The research memory: everything the terminal knows and everything the user
kept, as one linked graph.

Nodes from the warehouse (rebuilt from the extract, never edited):

  company:{ticker}                 one per company (raw.companies)
  filing:{accession}               every 10-K, 10-K/A and 10-Q listed (raw.filings)
  metric:{ticker}:{year}:{ratio}   every ratio value that is not missing (mart.ratios)
  industry:{sic}, sic_group:{sic2} and the peer edges, from the peer graph (peers.py)

Nodes the user adds, kept in a small SQLite file (config.MEMORY_DB) apart from
the warehouse so a rebuild does not lose them, like the watchlists:

  note:{n}       free text about one or more nodes
  answer:{n}     an assistant answer, linked to the companies and filings it cites
  analysis:{n}   a saved similar-case search (cases.py): the current case, its
                 neighbours, the outcome statistics and the warning, as shown
  case:...       a price setup or company-year named by an analysis or a note

Edges, each with a kind and a plain-text reason:

  company  -- filing    filed         the company filed it (EDGAR submissions)
  metric   -- company   describes     the ratio is the company's
  metric   -- filing    reported_in   the 10-K that supplied the year's figures
                                      (the latest filing among the facts chosen
                                      for that company and year); a 10-K older
                                      than the stored filings list becomes a
                                      filing node from the facts, without a URL
  note     -- any       about         the nodes the user attached the note to
  answer   -- company   about         a company named in the answer's sources
  answer   -- filing    cites         an accession number in the answer's sources
  analysis -- case      current_case  the case searched for
  analysis -- case      similar_case  each neighbour, with its distance
  analysis -- company   about         the company of the current case, if any
  case     -- company   case_of       a case of a company's stock

Every node has `entered`: the date it entered the memory (retrieval date for
companies, filing date for filings, the filing date of the year's figures for
metrics, the time of saving for the user's nodes).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx

from . import cases as cs
from . import peers as pr

ITEM_KINDS = ("note", "answer", "analysis")
MAX_NOTE_LENGTH = 4000

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('note', 'answer', 'analysis')),
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,          -- JSON
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS links (
    item_id  INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    target   TEXT NOT NULL,
    relation TEXT NOT NULL,
    detail   TEXT,                     -- JSON, e.g. the distance of a similar case
    PRIMARY KEY (item_id, target, relation)
);
"""

_CASE_ID = re.compile(r"^case:(price:[A-Z0-9.\-]+:\d{4}-\d{2}-\d{2}|valuation:[A-Z0-9.\-]+:FY\d{4})$")


class MemoryError_(ValueError):
    """A request the memory refuses, with a message the app shows as is."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def node_exists(con, node: str) -> bool:
    """Whether a warehouse node (company, filing, metric) or a well-formed case id exists."""
    kind, _, rest = node.partition(":")
    if kind == "company":
        return con.execute("SELECT 1 FROM raw.companies WHERE ticker=?", [rest]).fetchone() is not None
    if kind == "filing":
        return con.execute("SELECT 1 FROM raw.filings WHERE accession=?", [rest]).fetchone() is not None
    if kind == "metric":
        parts = rest.split(":")
        if len(parts) != 3 or not parts[1].isdigit():
            return False
        return con.execute("SELECT 1 FROM mart.ratios WHERE ticker=? AND fiscal_year=? AND ratio=? "
                           "AND value IS NOT NULL", [parts[0], int(parts[1]), parts[2]]).fetchone() is not None
    if kind == "case":
        return bool(_CASE_ID.match(node))
    return False


def case_company(case_id: str) -> str | None:
    """'AAPL' for case:price:AAPL:2026-12-21 or case:valuation:AAPL:FY2026."""
    parts = case_id.split(":")
    return parts[2] if len(parts) >= 4 else None


class MemoryStore:
    """Notes, saved answers and saved analyses with their links, in SQLite.

    `con` is a warehouse connection used to check that every link points at a
    node that exists; each call opens its own SQLite connection, so the store
    can be used from the app's callback threads (as WatchlistStore does)."""

    def __init__(self, path: Path | str, con=None):
        self.path = Path(path)
        self.con = con
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _check(self, targets: list[str]) -> None:
        for t in targets:
            if t.split(":")[0] in ITEM_KINDS:
                if self.get(t) is None:
                    raise MemoryError_(f"{t} is not in the memory.")
            elif self.con is not None and not node_exists(self.con, t):
                raise MemoryError_(f"{t} is not a company, filing, metric or case in the warehouse.")
            elif self.con is None and t.split(":")[0] not in ("company", "filing", "metric", "case"):
                raise MemoryError_(f"{t} is not a node the memory knows.")

    def _insert(self, kind: str, title: str, body: dict,
                links: list[tuple[str, str, dict | None]]) -> str:
        self._check([t for t, _, _ in links])
        with closing(self._connect()) as db, db:
            cur = db.execute("INSERT INTO items (kind, title, body, created_at) VALUES (?, ?, ?, ?)",
                             [kind, title, json.dumps(body, default=str), _now()])
            n = cur.lastrowid
            db.executemany("INSERT OR IGNORE INTO links VALUES (?, ?, ?, ?)",
                           [(n, t, rel, json.dumps(d) if d else None) for t, rel, d in links])
        return f"{kind}:{n}"

    # ------------------------------------------------------------ adding
    def add_note(self, text: str | None, about: list[str]) -> str:
        text = (text or "").strip()
        if not text:
            raise MemoryError_("Write something before adding a note.")
        if len(text) > MAX_NOTE_LENGTH:
            raise MemoryError_(f"Keep a note to {MAX_NOTE_LENGTH} characters or fewer.")
        about = [a for a in dict.fromkeys(about or []) if a]
        if not about:
            raise MemoryError_("Attach the note to at least one company, filing, metric or case.")
        title = text.splitlines()[0][:80]
        return self._insert("note", title, {"text": text}, [(a, "about", None) for a in about])

    def add_answer(self, ans) -> str:
        """Keep an assistant answer (assistant.Answer) with links to what it cites."""
        if ans.status != "answered":
            raise MemoryError_("Only an answered question can be saved; this one was "
                               f"{'refused' if ans.status == 'refused' else 'not answered from the stored data'}.")
        links: list[tuple[str, str, dict | None]] = []
        for s in ans.sources:
            links.append((f"company:{s.ticker}", "about", None))
            links += [(f"filing:{a}", "cites", {"source": s.id}) for a in s.accessions]
        known = [(t, r, d) for t, r, d in links if self.con is None or node_exists(self.con, t)]
        body = {"question": ans.question, "text": ans.text, "rendered": ans.rendered,
                "mode": ans.mode, "sources": [{"id": s.id, "title": s.title, "cite": s.cite,
                                               "url": s.url} for s in ans.sources]}
        return self._insert("answer", ans.question[:80], body, known)

    def save_analysis(self, r: cs.Result) -> str:
        """Keep a similar-case search as it was shown: the case, its neighbours,
        the statistics per horizon, the warnings and the search time."""
        q = r.query
        body = {
            "kind": q.kind, "case": q.key, "label": q.label, "date": q.date.isoformat(),
            "features": q.features, "eligible": r.eligible, "ms": round(r.ms, 3),
            "stats": {h: s.__dict__ for h, s in r.stats.items()},
            "neighbours": [{"case": n.case.key, "label": n.case.label, "distance": n.distance,
                            "outcomes": {h: (o.ret if o and n.case.known_by(h, q.date) else None)
                                         for h, o in n.case.outcomes.items()}}
                           for n in r.neighbours],
        }
        links: list[tuple[str, str, dict | None]] = [(q.key, "current_case", None)]
        links += [(n.case.key, "similar_case", {"distance": round(n.distance, 6), "rank": i + 1})
                  for i, n in enumerate(r.neighbours)]
        if self.con is None or node_exists(self.con, f"company:{q.symbol}"):
            links.append((f"company:{q.symbol}", "about", None))
        return self._insert("analysis", f"Similar cases for {q.label}", body, links)

    # ------------------------------------------------------------ reading
    def get(self, node: str) -> dict | None:
        kind, _, n = node.partition(":")
        if kind not in ITEM_KINDS or not n.isdigit():
            return None
        with closing(self._connect()) as db:
            row = db.execute("SELECT id, kind, title, body, created_at FROM items WHERE id=? AND kind=?",
                             [int(n), kind]).fetchone()
            if row is None:
                return None
            links = db.execute("SELECT target, relation, detail FROM links WHERE item_id=? "
                               "ORDER BY rowid", [row[0]]).fetchall()
        return {"id": f"{row[1]}:{row[0]}", "kind": row[1], "title": row[2],
                "body": json.loads(row[3]), "created_at": row[4],
                "links": [{"target": t, "relation": r, "detail": json.loads(d) if d else None}
                          for t, r, d in links]}

    def items(self, kind: str | None = None, about: str | None = None) -> list[dict]:
        """Saved items, newest first; only those linked to `about` when given."""
        sql = "SELECT DISTINCT i.kind, i.id FROM items i LEFT JOIN links l ON l.item_id = i.id WHERE 1=1"
        args: list = []
        if kind:
            sql += " AND i.kind = ?"
            args.append(kind)
        if about:
            sql += " AND l.target = ?"
            args.append(about)
        with closing(self._connect()) as db:
            ids = [f"{k}:{n}" for k, n in db.execute(sql + " ORDER BY i.id DESC", args)]
        return [self.get(i) for i in ids]

    def delete(self, node: str) -> None:
        kind, _, n = node.partition(":")
        if self.get(node) is None:
            raise MemoryError_(f"{node} is not in the memory.")
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM items WHERE id=?", [int(n)])

    def counts(self) -> dict[str, int]:
        with closing(self._connect()) as db:
            got = dict(db.execute("SELECT kind, count(*) FROM items GROUP BY kind").fetchall())
        return {k: got.get(k, 0) for k in ITEM_KINDS}


# ---------------------------------------------------------------- the graph

_FILINGS_SQL = """
SELECT f.ticker, f.accession, f.form, f.filing_date, f.report_date, f.url, c.name
FROM raw.filings f JOIN raw.companies c USING (ticker) ORDER BY f.ticker, f.filing_date, f.accession
"""

# The 10-K that supplied a company-year's figures: the latest filing among the
# facts chosen for that year (the latest filing wins in xbrl_normalise).
_METRICS_SQL = """
WITH src AS (
    SELECT ticker, fiscal_year, arg_max(accession, filed) AS accession, max(filed) AS filed,
           arg_max(form, filed) AS form
    FROM staging.fundamentals GROUP BY ticker, fiscal_year
)
SELECT r.ticker, r.fiscal_year, r.ratio, r.value, r.formula, s.accession, s.filed, s.form
FROM mart.ratios r LEFT JOIN src s USING (ticker, fiscal_year)
WHERE r.value IS NOT NULL ORDER BY r.ticker, r.fiscal_year, r.ratio
"""


def metric_node(ticker: str, year: int, ratio: str) -> str:
    return f"metric:{ticker}:{year}:{ratio}"


def build_graph(con, store: MemoryStore | None = None,
                peer_model: pr.PeerModel | None = None) -> nx.Graph:
    """The whole memory as one NetworkX graph. Nodes and edges are added in a
    fixed order, so two builds from the same data are identical."""
    g = pr.build_graph(peer_model or pr.load(con))
    for t, retrieved in con.execute("SELECT ticker, retrieved_at FROM raw.companies ORDER BY 1").fetchall():
        g.nodes[pr.company_node(t)]["entered"] = str(retrieved)[:10]
    filings = set()
    for t, acc, form, filed, report, url, name in con.execute(_FILINGS_SQL).fetchall():
        n = f"filing:{acc}"
        filings.add(acc)
        g.add_node(n, kind="filing", ticker=t, accession=acc, form=form, filing_date=str(filed),
                   report_date=str(report) if report else None, url=url, entered=str(filed),
                   name=f"{t} {form} filed {filed}")
        g.add_edge(pr.company_node(t), n, kind="filed",
                   reason=f"{name} filed this {form} on {filed} (accession {acc})")
    for t, fy, ratio, value, formula, acc, filed, form in con.execute(_METRICS_SQL).fetchall():
        n = metric_node(t, fy, ratio)
        g.add_node(n, kind="metric", ticker=t, fiscal_year=fy, ratio=ratio, value=value,
                   formula=formula, entered=filed, name=f"{t} FY{fy} {ratio}")
        g.add_edge(n, pr.company_node(t), kind="describes",
                   reason=f"{ratio} of {t} for fiscal {fy} = {formula}")
        if acc and acc not in filings:
            # An older 10-K outside the recent filings list of the stored
            # submissions file: known from the XBRL facts, without a link.
            filings.add(acc)
            g.add_node(f"filing:{acc}", kind="filing", ticker=t, accession=acc, form=form,
                       filing_date=filed, report_date=None, url=None, entered=filed,
                       name=f"{t} {form} filed {filed}", from_facts=True)
            g.add_edge(pr.company_node(t), f"filing:{acc}", kind="filed",
                       reason=f"{t}'s XBRL facts name this {form}, filed {filed} (accession {acc}); "
                              f"it is older than the filings list in the stored submissions file")
        if acc:
            g.add_edge(n, f"filing:{acc}", kind="reported_in",
                       reason=f"the FY{fy} figures were last reported in accession {acc}, filed {filed}")
    if store is not None:
        add_items(g, store)
    return g


def add_items(g: nx.Graph, store: MemoryStore) -> None:
    for item in reversed(store.items()):            # oldest first
        n = item["id"]
        g.add_node(n, kind=item["kind"], name=item["title"], entered=item["created_at"])
        if item["kind"] == "analysis":
            body = item["body"]
            labels = {body["case"]: body["label"]}
            labels.update({nb["case"]: nb["label"] for nb in body["neighbours"]})
        else:
            labels = {}
        for link in item["links"]:
            t = link["target"]
            if t.startswith("case:") and not g.has_node(t):
                g.add_node(t, kind="case", name=labels.get(t, t), entered=item["created_at"])
                comp = pr.company_node(case_company(t) or "")
                if g.has_node(comp):
                    g.add_edge(t, comp, kind="case_of", reason=f"{t} is a case of {case_company(t)}'s stock")
            if not g.has_node(t):
                continue        # a warehouse node that a rebuild removed
            reason = {
                "about": f"{item['kind']} {n} is about {t}",
                "cites": f"answer {n} cites accession {t.split(':', 1)[1]}",
                "current_case": f"analysis {n} searched for cases like {labels.get(t, t)}",
                "similar_case": (f"analysis {n} found {labels.get(t, t)} similar, distance "
                                 f"{(link['detail'] or {}).get('distance', 0):.2f}"),
            }.get(link["relation"], link["relation"])
            g.add_edge(n, t, kind=link["relation"], reason=reason, **(link["detail"] or {}))


def related(g: nx.Graph, node: str, kinds: tuple[str, ...] = ITEM_KINDS) -> list[str]:
    """User items linked to `node` directly or through one of its cases."""
    if not g.has_node(node):
        return []
    out = set()
    for nb in g.neighbors(node):
        k = g.nodes[nb].get("kind")
        if k in kinds:
            out.add(nb)
        elif k == "case":
            out.update(x for x in g.neighbors(nb) if g.nodes[x].get("kind") in kinds)
    return sorted(out, key=lambda x: (x.split(":")[0], int(x.split(":")[1])))


def measure(con, peer_model: pr.PeerModel | None = None) -> dict:
    """Size and build time of the memory graph from the warehouse alone."""
    t0 = time.perf_counter()
    g = build_graph(con, None, peer_model)
    ms = (time.perf_counter() - t0) * 1000
    nodes: dict[str, int] = {}
    for _, d in g.nodes(data=True):
        nodes[d["kind"]] = nodes.get(d["kind"], 0) + 1
    edges: dict[str, int] = {}
    for _, _, d in g.edges(data=True):
        edges[d["kind"]] = edges.get(d["kind"], 0) + 1
    return {"nodes": dict(sorted(nodes.items())), "edges": dict(sorted(edges.items())),
            "total_nodes": g.number_of_nodes(), "total_edges": g.number_of_edges(),
            "build_ms": round(ms, 1),
            "edges_without_reason": sum(1 for _, _, d in g.edges(data=True) if not d.get("reason"))}


def report(m: dict) -> str:
    return (f"Research memory graph from the warehouse: {m['total_nodes']:,} nodes "
            f"({', '.join(f'{v:,} {k}' for k, v in m['nodes'].items())}), {m['total_edges']:,} edges "
            f"({', '.join(f'{v:,} {k}' for k, v in m['edges'].items())}); built in {m['build_ms']} ms; "
            f"edges without a reason: {m['edges_without_reason']}")
