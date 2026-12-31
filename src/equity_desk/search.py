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

The Library tab searches this way. The Ask tab ranks passages for a question
with PassageIndex.rank, which can also use BM25, a boost for the section a
question points to, neighbouring passages and synonyms; assistant.py can then
order the best ones by their sentences. passage_benchmark.py compares them.

Run:  python -m equity_desk.search "supply chain concentration" [--ticker AAPL]
      python -m equity_desk.search --evaluate   (hand-labelled queries and latency)
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import (ENGLISH_STOP_WORDS, CountVectorizer, TfidfTransformer,
                                             TfidfVectorizer)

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


# -- the rankings the Ask tab can use --------------------------------------
@dataclass(frozen=True)
class Ranking:
    """How passages are ordered for a question. `weighting` is 'tfidf' or
    'bm25'; `sections` multiplies the score of a passage in the section the
    question points to by SECTION_BOOST and searches for the filing's words for
    its subject; `neighbours` scores a passage together with the one before and
    the one after it in the same section; `figures` quotes only a sentence with
    a figure when the question asks for one (assistant.answers_with_figure);
    `synonyms` counts the filing's words for a question word as that word
    (SYNONYMS); `sentences` orders the best passages again by their best
    sentence (assistant.sentence_score)."""
    weighting: str = "tfidf"
    sections: bool = False
    neighbours: bool = False
    figures: bool = False
    synonyms: bool = False
    sentences: bool = False

    @property
    def name(self) -> str:
        return ({"tfidf": "TF-IDF", "bm25": "BM25"}[self.weighting]
                + (" + section boost" if self.sections else "")
                + (" + neighbours merged" if self.neighbours else "")
                + (" + figure rule" if self.figures else "")
                + (" + synonyms" if self.synonyms else "")
                + (" + sentence pass" if self.sentences else ""))


BM25_K1 = 1.2      # how quickly repeating a word stops adding to the score
BM25_B = 0.75      # how much a long passage is marked down: 0 not at all, 1 fully
SECTION_BOOST = 1.5

# What a question is about, the sections of a 10-K and a 10-Q where filers put
# it, the words they use for it, and words of the question that say nothing more
# ("How many people work for ..." is answered by "we employed ... full-time"). The
# first that matches counts.
SECTION_HINTS = [
    ("risks", re.compile(r"\brisks?\b", re.I), ("1A", "II-1A"), "", set()),
    ("employees", re.compile(r"\b(?:how\s+many|number\s+of)\b.{0,40}\b(?:employ\w*|people|workers?|"
                             r"staff|associates)\b|\bemployees\b|\bheadcount\b|\bworkforce\b", re.I),
     ("1",), "employed full-time", {"people", "work", "works", "working"}),
    ("liquidity", re.compile(r"\bliquidity\b|\bborrow\w*|\bcredit\s+(?:facility|facilities|lines?)\b|"
                             r"\bcommercial\s+paper\b", re.I), ("7", "I-2"), "", set()),
    ("headquarters", re.compile(r"\bheadquarter\w*", re.I), ("2",), "", set()),
]


def section_hint(question: str) -> tuple[tuple[str, ...], str, set[str]]:
    """The section keys the question points to, the filing's words for its
    subject and the words to leave out; empty when it points to none."""
    for _, pattern, sections, words, leave_out in SECTION_HINTS:
        if pattern.search(question):
            return sections, words, leave_out
    return (), "", set()


def stem(word: str) -> str:
    """A word without its plural, -ment, -ing, -ed or -ee ending, so that
    'employ', 'employs', 'employed' and 'employees' count as one word. A few rules, not
    a dictionary: irregular forms stay apart."""
    w = word
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and w[-2] not in "su":
        w = w[:-1]
    for ending in ("ment", "ing", "ed", "ee"):
        if w.endswith(ending) and len(w) - len(ending) >= 4:
            w = w[:-len(ending)]
            if w[-1] == w[-2] and w[-1] not in "lsz":     # shipped -> ship
                w = w[:-1]
            break
    return w[:-1] if len(w) > 4 and w.endswith("e") else w


def query_words(text: str, drop: set[str] = frozenset()) -> list[str]:
    """The stemmed words of a question, each once, without stop words and `drop`."""
    out = dict.fromkeys(stem(w) for w in re.findall(r"(?u)\b\w\w+\b", text.lower())
                        if w not in ENGLISH_STOP_WORDS and w not in drop)
    dropped = {stem(w) for w in drop}
    return [w for w in out if w not in dropped]


# Words a filing uses where a reader's question says something else. Every word on
# the left is in one of the 60 questions of the two old halves of
# data/passage_questions.json (a test checks it); none was taken from the set
# the list was scored on. A word filings use as often as readers do ("lawsuits")
# is left out: its synonyms only bring in other subjects. One way only: a question
# that says "headcount" is not searched for "employees".
SYNONYMS = {
    "employees": "associates headcount workforce personnel",
    "associates": "employees",
    "pay": "price consideration",
    "owe": "payments obligations",
    "start": "commence commenced",
    "borrow": "draw",
    "draw": "borrow",
    "big": "size square",
    "main": "primary principal",
    "run": "operate operated",
    "rent": "lease occupy",
    "manufactures": "produce foundries fabricate",
    "chips": "semiconductor wafers",
    "compete": "competitor competition",
    "relying": "depend dependent reliance",
    "dependent": "depend rely reliance",
    "accusing": "allege alleging",
    "decide": "ruled ruling decision",
    "teenagers": "youth adolescent minors",
    "insured": "insurance indemnities",
    "accident": "incident",
    "experience": "expertise",
    "volatile": "volatility fluctuation",
    "expire": "expiration",
}
_FORMS = {stem(k): tuple(dict.fromkeys([stem(k), *(stem(w) for w in v.split())]))
          for k, v in SYNONYMS.items()}


def looked_for(question: str, ranking: Ranking, drop: set[str] | frozenset = frozenset()) -> list[str]:
    """The stemmed words searched for: the question's, with the filing's words
    for its subject when the ranking uses sections."""
    _, hint, extra = section_hint(question) if ranking.sections else ((), "", set())
    return query_words(f"{question} {hint}", set(drop) | extra)


def word_forms(words: list[str], synonyms: bool = False) -> list[tuple[str, ...]]:
    """Each stemmed question word with the stems that count as it: only itself,
    or also its SYNONYMS."""
    return [_FORMS.get(w, (w,)) if synonyms else (w,) for w in words]


class PassageIndex:
    def __init__(self, passages: list[dict]) -> None:
        self.passages = passages
        options = dict(lowercase=True, stop_words="english", ngram_range=(1, 2), dtype=np.float32)
        docs = [f"{p.get('name') or p['ticker']} {p['section_label']}\n{p['text']}"
                for p in passages]
        self.vectorizer = TfidfVectorizer(sublinear_tf=True, **options)
        self.matrix = None
        if docs:
            # One pass over the text gives the counts both rankings start from.
            counter = CountVectorizer(**options)
            counts = counter.fit_transform(docs)
            weights = TfidfTransformer(sublinear_tf=True).fit(counts)
            self.matrix = weights.transform(counts)
            self.vectorizer = TfidfVectorizer(sublinear_tf=True, vocabulary=counter.vocabulary_,
                                              **options)
            self.vectorizer.idf_ = weights.idf_
            self._count_stems(counts, counter.vocabulary_)
        self._link_neighbours()
        self.ticker = np.array([p["ticker"] for p in passages])
        self.form = np.array([p["form"] for p in passages])
        self.section = np.array([p["section"] for p in passages])

    def _count_stems(self, counts, vocabulary: dict[str, int]) -> None:
        """Word counts for BM25: the single words of the vocabulary, added up by stem."""
        self.stems: dict[str, int] = {}
        self._forms_idf: dict[tuple[str, ...], float] = {}
        cols, to = [], []
        for term, col in vocabulary.items():
            if " " not in term:
                cols.append(col)
                to.append(self.stems.setdefault(stem(term), len(self.stems)))
        merge = sparse.csr_matrix((np.ones(len(cols), np.float32), (cols, to)),
                                  shape=(len(vocabulary), len(self.stems)))
        self.counts = (counts @ merge).tocsc()
        self.length = np.asarray(self.counts.sum(axis=1)).ravel()
        n, df = counts.shape[0], np.diff(self.counts.indptr)
        self.word_idf = np.log(1 + (n - df + 0.5) / (df + 0.5))
        self.unseen_idf = float(np.log(1 + (n + 0.5) / 0.5))     # a word in no passage

    def _link_neighbours(self) -> None:
        """has_next[i]: passage i+1 follows passage i in the same section of
        the same document."""
        ps = self.passages
        self.has_next = np.array([a["accession"] == b["accession"] and a["section"] == b["section"]
                                  and b["seq"] == a["seq"] + 1 for a, b in zip(ps, ps[1:])]
                                 + [False] * bool(ps), dtype=bool)

    def _window(self, x: np.ndarray) -> np.ndarray:
        """Each passage's value plus those of its neighbours in the section."""
        out = x.copy()
        i = np.flatnonzero(self.has_next)
        out[i] += x[i + 1]
        out[i + 1] += x[i]
        return out

    def neighbours(self, i: int) -> list[int]:
        """Passage i and the ones next to it in the same section, i first."""
        return ([i] + ([i - 1] if i and self.has_next[i - 1] else [])
                + ([i + 1] if self.has_next[i] else []))

    def idf(self, word: str) -> float:
        """How rare a stemmed word is: ln(1 + (N - n + 0.5) / (n + 0.5)), with n
        of the N passages containing it."""
        j = self.stems.get(word)
        return self.unseen_idf if j is None else float(self.word_idf[j])

    def _count(self, forms: tuple[str, ...]) -> np.ndarray | None:
        """How often a word, in any of its forms, occurs in each passage; None
        when no passage has it."""
        cols = [self.stems[f] for f in forms if f in self.stems]
        if not cols:
            return None
        tf = np.zeros(len(self.passages))
        for j in cols:
            lo, hi = self.counts.indptr[j], self.counts.indptr[j + 1]
            tf[self.counts.indices[lo:hi]] += self.counts.data[lo:hi]
        return tf

    def forms_idf(self, forms: tuple[str, ...]) -> float:
        """idf of a word and its synonyms taken as one word: n is the number of
        passages with any of them."""
        if len(forms) == 1:
            return self.idf(forms[0])
        if forms not in self._forms_idf:
            tf = self._count(forms)
            n, df = len(self.passages), 0 if tf is None else np.count_nonzero(tf)
            self._forms_idf[forms] = float(np.log(1 + (n - df + 0.5) / (df + 0.5)))
        return self._forms_idf[forms]

    def bm25(self, words: list, neighbours: bool = False) -> np.ndarray:
        """Okapi BM25 of every passage: the sum over the question's words of
        idf x tf x (k1 + 1) / (tf + k1 x (1 - b + b x length / average length)),
        where tf is how often the word occurs and lengths are in words that are
        not stop words. With `neighbours`, tf and length are those of the
        passage and its neighbours taken as one text. A word given as a tuple
        of forms (word_forms) is counted in any of them."""
        length = self._window(self.length) if neighbours else self.length
        norm = BM25_K1 * (1 - BM25_B + BM25_B * length / length.mean())
        scores = np.zeros(len(self.passages))
        for w in words:
            forms = (w,) if isinstance(w, str) else w
            tf = self._count(forms)
            if tf is None:
                continue
            if neighbours:
                tf = self._window(tf)
            scores += self.forms_idf(forms) * tf * (BM25_K1 + 1) / (tf + norm)
        return scores

    def tfidf(self, query: str, neighbours: bool = False) -> np.ndarray:
        """TF-IDF cosine of every passage; with `neighbours`, the cosine with the
        sum of the vectors of the passage and its neighbours."""
        scores = (self.matrix @ self.vectorizer.transform([query]).T).toarray().ravel()
        if neighbours:
            scores = self._window(scores) / self._window_norm()
        return scores

    def _window_norm(self) -> np.ndarray:
        if not hasattr(self, "_norms"):
            m, n = self.matrix, len(self.passages)
            i = np.flatnonzero(self.has_next)
            # |a + b + c|^2 = |a|^2 + |b|^2 + |c|^2 + 2 (a.b + b.c + a.c)
            sq = self._window(np.asarray(m.multiply(m).sum(axis=1)).ravel().astype(float))
            pair = np.zeros(n)
            pair[i] = np.asarray(m[i].multiply(m[i + 1]).sum(axis=1)).ravel()
            sq += 2 * pair
            sq[i + 1] += 2 * pair[i]
            mid = i[np.isin(i + 1, i)]           # passages i, i+1, i+2 of one section
            sq[mid + 1] += 2 * np.asarray(m[mid].multiply(m[mid + 2]).sum(axis=1)).ravel()
            self._norms = np.sqrt(np.maximum(sq, 1e-12))
        return self._norms

    def rank(self, question: str, ranking: Ranking, k: int = 10, ticker: str | None = None,
             drop: set[str] | frozenset = frozenset()) -> list[tuple[int, float]]:
        """(position in self.passages, score) of the k best passages for a
        question under `ranking`. BM25 leaves out the words in `drop` (the
        company's own name, "say", "describe"); TF-IDF reads the question as
        it is, as the Library search does."""
        if self.matrix is None or not question.strip():
            return []
        sections, word, extra = section_hint(question) if ranking.sections else ((), "", set())
        if ranking.weighting == "bm25":
            words = looked_for(question, ranking, drop)
            scores = self.bm25(word_forms(words, ranking.synonyms), ranking.neighbours)
        else:
            scores = self.tfidf(f"{question} {word}", ranking.neighbours)
        if sections:
            scores = np.where(np.isin(self.section, sections), scores * SECTION_BOOST, scores)
        keep = scores > 0
        if ticker:
            keep &= self.ticker == ticker
        idx = np.flatnonzero(keep)
        top = idx[np.argsort(-scores[idx], kind="stable")[:k]]
        return [(int(i), float(scores[i])) for i in top]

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
