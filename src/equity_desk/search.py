"""TF-IDF passage search over the filing library, ranked by cosine similarity.

Each passage is turned into a vector with one weight per word (and per pair
of adjacent words). A word's weight grows with how often it appears in the
passage (counted as 1 + log of the count, so a word repeated ten times does
not count ten times as much) and with how rare it is across all passages
(inverse document frequency), and common English words are ignored. The
vectors are scaled to length one, so the dot product of a query vector and a
passage vector is their cosine similarity, between 0 and 1. The company name
and the section title are indexed with the passage text, so "Apple risk
factors" finds Apple's Item 1A even where the text itself does not say so.

Run:  python -m equity_desk.search "supply chain concentration" [--ticker AAPL]
      python -m equity_desk.search --evaluate   (hand-labelled queries and latency)
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from . import config

QUERIES_FILE = config.DATA_DIR / "retrieval_queries.json"
PASSAGE_COLUMNS = ("passage_id", "ticker", "name", "form", "accession", "filing_date",
                   "report_date", "section", "section_label", "seq", "text", "url")


@dataclass(frozen=True)
class Hit:
    rank: int
    score: float
    passage: dict


def load_passages(con) -> list[dict]:
    """Every stored passage with its company name, in a fixed order."""
    cur = con.execute(f"""
        SELECT p.passage_id, p.ticker, c.name, p.form, p.accession, p.filing_date,
               p.report_date, p.section, p.section_label, p.seq, p.text, p.url
        FROM raw.filing_passages p LEFT JOIN raw.companies c USING (ticker)
        ORDER BY p.ticker, p.filing_date, p.accession, p.seq""")
    return [dict(zip(PASSAGE_COLUMNS, row)) for row in cur.fetchall()]


class PassageIndex:
    def __init__(self, passages: list[dict]) -> None:
        self.passages = passages
        self.vectorizer = TfidfVectorizer(lowercase=True, stop_words="english",
                                          ngram_range=(1, 2), sublinear_tf=True,
                                          dtype=np.float32)
        docs = [f"{p.get('name') or p['ticker']} {p['section_label']}\n{p['text']}"
                for p in passages]
        self.matrix = self.vectorizer.fit_transform(docs) if docs else None
        self.ticker = np.array([p["ticker"] for p in passages])
        self.form = np.array([p["form"] for p in passages])
        self.section = np.array([p["section"] for p in passages])

    @classmethod
    def from_warehouse(cls, con) -> "PassageIndex":
        return cls(load_passages(con))

    def __len__(self) -> int:
        return len(self.passages)

    def search(self, query: str, k: int = 10, ticker: str | None = None,
               form: str | None = None, sections: list[str] | None = None) -> list[Hit]:
        """The k passages most similar to `query`, optionally only one company,
        one form or some section keys. Passages with no word in common score 0 and are
        left out, so a query of unknown words returns nothing."""
        if not query or not query.strip() or self.matrix is None:
            return []
        q = self.vectorizer.transform([query])
        if q.nnz == 0:
            return []
        scores = (self.matrix @ q.T).toarray().ravel()
        keep = scores > 0
        if ticker:
            keep &= self.ticker == ticker
        if form:
            keep &= self.form == form
        if sections:
            keep &= np.isin(self.section, list(sections))
        idx = np.flatnonzero(keep)
        if idx.size == 0:
            return []
        top = idx[np.argsort(-scores[idx], kind="stable")[:k]]
        return [Hit(r + 1, float(scores[i]), self.passages[i]) for r, i in enumerate(top)]


# -- evaluation ------------------------------------------------------------
def load_queries(path: Path = QUERIES_FILE) -> list[dict]:
    return json.loads(path.read_text())["queries"]


def is_relevant(passage: dict, label: dict) -> bool:
    """A passage answers a labelled query when it is in the labelled filing
    (company and form), in one of the labelled sections, and contains the labelled phrase."""
    return (passage["ticker"] == label["ticker"] and passage["form"] == label["form"]
            and passage["section"] in label["sections"]
            and label["contains"].lower() in passage["text"].lower())


def evaluate(index: PassageIndex, queries: list[dict], k: int = 5) -> dict:
    """Hit rate at 1 and at k and mean reciprocal rank (1 / rank of the first
    relevant passage, 0 if none in the top 10), over the whole library with
    no filter, and again with the query's company as a filter."""
    out = {"queries": len(queries), "k": k}
    for mode in ("unfiltered", "company_filter"):
        ranks = []
        for q in queries:
            hits = index.search(q["query"], k=10,
                                ticker=q["ticker"] if mode == "company_filter" else None)
            rank = next((h.rank for h in hits if is_relevant(h.passage, q)), None)
            ranks.append(rank)
        out[mode] = {
            "hit_at_1": sum(r == 1 for r in ranks) / len(ranks),
            f"hit_at_{k}": sum(r is not None and r <= k for r in ranks) / len(ranks),
            "mrr_at_10": sum(1 / r for r in ranks if r) / len(ranks),
            "ranks": {q["id"]: r for q, r in zip(queries, ranks)},
        }
    return out


def latency(index: PassageIndex, queries: list[str], rounds: int = 20) -> dict:
    """Milliseconds per search (vectorise the query, score every passage, sort)."""
    samples = []
    for _ in range(rounds):
        for q in queries:
            t = time.perf_counter()
            index.search(q, k=10)
            samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    return {"searches": len(samples), "median_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(0.95 * (len(samples) - 1))], 2),
            "max_ms": round(samples[-1], 2)}


def measure(con, queries_file: Path = QUERIES_FILE) -> dict:
    t = time.perf_counter()
    passages = load_passages(con)
    load_s = time.perf_counter() - t
    t = time.perf_counter()
    index = PassageIndex(passages)
    build_s = time.perf_counter() - t
    queries = load_queries(queries_file)
    return {
        "companies": len(set(index.ticker.tolist())),
        "documents": len({p["accession"] for p in passages}),
        "passages": len(index),
        "vocabulary": len(index.vectorizer.vocabulary_),
        "load_s": round(load_s, 3),
        "index_build_s": round(build_s, 3),
        "retrieval": evaluate(index, queries),
        "latency": latency(index, [q["query"] for q in queries]),
    }


def main(argv: list[str] | None = None) -> None:
    import duckdb
    ap = argparse.ArgumentParser(description="Search the filing passages")
    ap.add_argument("query", nargs="?")
    ap.add_argument("--ticker")
    ap.add_argument("--form", choices=["10-K", "10-Q"])
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--evaluate", action="store_true",
                    help="score the hand-labelled queries and time the searches")
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    con = duckdb.connect(args.db, read_only=True)
    if args.evaluate:
        m = measure(con)
        r = m["retrieval"]
        print(f"{m['passages']:,} passages from {m['documents']} filings of {m['companies']} "
              f"companies; index built in {m['index_build_s']} s")
        for mode in ("unfiltered", "company_filter"):
            s = r[mode]
            print(f"{mode:15s} hit@1 {s['hit_at_1']:.0%}  hit@5 {s['hit_at_5']:.0%}  "
                  f"MRR@10 {s['mrr_at_10']:.3f}  ({r['queries']} queries)")
            misses = [q for q, rank in s["ranks"].items() if rank is None or rank > 5]
            if misses:
                print("  not in top 5:", ", ".join(misses))
        lat = m["latency"]
        print(f"search latency: median {lat['median_ms']} ms, p95 {lat['p95_ms']} ms "
              f"over {lat['searches']} searches")
        return
    index = PassageIndex.from_warehouse(con)
    for h in index.search(args.query or "", k=args.k, ticker=args.ticker, form=args.form):
        p = h.passage
        print(f"{h.rank}. {h.score:.3f}  {p['ticker']} {p['form']} filed {p['filing_date']} "
              f"{p['accession']}  {p['section_label']}")
        print("   " + p["text"][:300].replace("\n", " ") + "\n")


if __name__ == "__main__":
    main()
