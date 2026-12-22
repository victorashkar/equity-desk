"""TF-IDF passage search: the score is recomputed from the formula, filters,
the hand-labelled queries in data/retrieval_queries.json and latency."""

import math
import re
from collections import Counter

import pytest
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

from equity_desk import search as srch


def _p(i, ticker, form, section, text, name=None):
    return {"passage_id": f"acc{i}:0", "ticker": ticker, "name": name or ticker, "form": form,
            "accession": f"acc{i}", "filing_date": "2026-01-01", "report_date": "2025-12-31",
            "section": section, "section_label": "", "seq": 0, "text": text,
            "url": f"https://www.sec.gov/x/{i}"}


TOY = [
    _p(0, "AAA", "10-K", "1A", "Suppliers in Asia may fail. Suppliers are concentrated."),
    _p(1, "AAA", "10-Q", "II-1A", "Interest rates may rise and hurt demand."),
    _p(2, "BBB", "10-K", "7", "Net sales rose because suppliers cut prices."),
    _p(3, "BBB", "10-K", "1A", "Cyber attacks may disrupt systems."),
]


def _by_hand(passages, query):
    """TF-IDF and cosine written out from the definitions:
    tokens are runs of 2+ letters/digits, lower-cased, English stop words
    removed, then single words and adjacent pairs; tf = 1 + ln(count);
    idf = ln((1 + n) / (1 + df)) + 1; each vector is divided by its length,
    and the score is the dot product of query and passage vectors."""
    def terms(text):
        toks = [t for t in re.findall(r"(?u)\b\w\w+\b", text.lower()) if t not in ENGLISH_STOP_WORDS]
        return Counter(toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])])

    docs = [terms(f"{p['name']} {p['section_label']}\n{p['text']}") for p in passages]
    n = len(docs)
    df = Counter(t for d in docs for t in d)
    idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}

    def vec(counts):
        v = {t: (1 + math.log(c)) * idf[t] for t, c in counts.items() if t in idf}
        norm = math.sqrt(sum(x * x for x in v.values()))
        return {t: x / norm for t, x in v.items()} if norm else {}

    q = vec(terms(query))
    return [sum(q.get(t, 0) * x for t, x in vec(d).items()) for d in docs]


def test_scores_equal_the_tfidf_cosine_worked_from_the_formula():
    index = srch.PassageIndex(TOY)
    query = "suppliers concentrated in Asia"
    expected = _by_hand(TOY, query)
    hits = index.search(query, k=10)
    got = {h.passage["passage_id"]: h.score for h in hits}
    for p, e in zip(TOY, expected):
        if e > 0:
            assert got[p["passage_id"]] == pytest.approx(e, abs=1e-6)
        else:
            assert p["passage_id"] not in got          # no shared word: left out
    # passage 0 has "suppliers" twice, "asia" and "concentrated": first
    assert [h.passage["passage_id"] for h in hits] == ["acc0:0", "acc2:0"]
    assert 0 < hits[-1].score < hits[0].score <= 1


def test_filters_by_company_form_and_section():
    index = srch.PassageIndex(TOY)
    assert [h.passage["ticker"] for h in index.search("suppliers", ticker="BBB")] == ["BBB"]
    assert index.search("suppliers", form="10-Q") == []
    query = "suppliers interest rates cyber attacks"
    assert {h.passage["passage_id"] for h in index.search(query)} == {"acc0:0", "acc1:0", "acc2:0", "acc3:0"}
    # the risk factor sections of a 10-K (1A) and a 10-Q (II-1A) only: drops BBB's Item 7
    assert ({h.passage["passage_id"] for h in index.search(query, sections=["1A", "II-1A"])}
            == {"acc0:0", "acc1:0", "acc3:0"})


def test_empty_or_unknown_query_returns_nothing():
    index = srch.PassageIndex(TOY)
    assert index.search("") == [] and index.search("   ") == []
    assert index.search("the and of") == []            # only stop words
    assert index.search("zzzzqqq") == []
    assert srch.PassageIndex([]).search("suppliers") == []


# ---------------------------------------------------------------- real extract

@pytest.fixture(scope="module")
def index(wh):
    return srch.PassageIndex.from_warehouse(wh)


def test_every_labelled_query_has_an_answer_in_the_extract(index):
    queries = srch.load_queries()
    assert len(queries) == 22 and len({q["id"] for q in queries}) == 22
    for q in queries:
        assert any(srch.is_relevant(p, q) for p in index.passages), q["id"]


def test_hand_labelled_retrieval_scores(index):
    """Scores on the committed extract (3,708 passages). These pin the
    measured result so a change to parsing or ranking that loses answers
    fails here; they are not targets."""
    r = srch.evaluate(index, srch.load_queries())
    assert r["unfiltered"]["hit_at_1"] == pytest.approx(7 / 22)
    assert r["unfiltered"]["hit_at_5"] == pytest.approx(19 / 22)
    assert r["company_filter"]["hit_at_5"] == pytest.approx(21 / 22)
    assert r["company_filter"]["ranks"]["aapl-suppliers"] == 1
    assert r["company_filter"]["ranks"]["ko-bottlers"] == 7   # the same text is repeated in Item 8 and 7


def test_results_carry_accession_section_and_link(index):
    hit = index.search("Epic Games lawsuit App Store", k=1, ticker="AAPL")[0]
    p = hit.passage
    assert (p["accession"], p["form"], p["section"]) == ("0000320193-26-000026", "10-K", "3")
    assert p["section_label"] == "Item 3. Legal Proceedings"
    assert p["url"] == ("https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/"
                        "aapl-20260926.htm")
    assert p["name"] == "Apple Inc."


def test_search_latency_is_measured(index):
    lat = srch.latency(index, [q["query"] for q in srch.load_queries()], rounds=2)
    assert lat["searches"] == 44
    # 0.95 ms median on the development machine; a generous bound for CI runners
    assert lat["median_ms"] < 50
