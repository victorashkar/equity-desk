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


# ------------------------------------------------- BM25 and the Ask tab's ranking

# Three short passages of a company called "A" (one letter, so the name adds no
# word), with no section label. Words that count, after the stop words "and",
# "over" and the endings are taken off:
#   0  employ join union                        3 words
#   1  employ employ union strike pay rise      6 words
#   2  fuel price rose                          3 words      average length 4
BM25_TOY = [
    _p(0, "A", "10-K", "1", "Employees joined unions."),
    _p(1, "A", "10-K", "1A", "Employees and employees, unions strike over pay rises."),
    _p(2, "A", "10-K", "7", "Fuel prices rose."),
]


def test_bm25_worked_by_hand():
    """Question: "fuel employees". k1 = 1.2, b = 0.75, N = 3 passages.

    idf = ln(1 + (N - n + 0.5) / (n + 0.5)), n = passages with the word
      employ  n = 2:  ln(1 + 1.5 / 2.5) = ln(1.6)    = 0.470004
      fuel    n = 1:  ln(1 + 2.5 / 1.5) = ln(2.6667) = 0.980829
    length part K = k1 x (1 - b + b x length / average)
      3 words:  1.2 x (0.25 + 0.75 x 0.75) = 0.975
      6 words:  1.2 x (0.25 + 0.75 x 1.50) = 1.650
    score = idf x tf x (k1 + 1) / (tf + K)
      passage 0:  0.470004 x 1 x 2.2 / 1.975 = 0.523549
      passage 1:  0.470004 x 2 x 2.2 / 3.650 = 0.566580
      passage 2:  0.980829 x 1 x 2.2 / 1.975 = 1.092569
    The rare word wins, and saying "employees" twice in a passage twice as
    long is worth only a little more than saying it once."""
    index = srch.PassageIndex(BM25_TOY)
    assert index.length.tolist() == [3, 6, 3]
    assert index.idf("employ") == pytest.approx(0.470004, abs=1e-6)
    assert index.idf("fuel") == pytest.approx(0.980829, abs=1e-6)
    words = srch.query_words("fuel employees")
    assert words == ["fuel", "employ"]
    assert index.bm25(words) == pytest.approx([0.523549, 0.566580, 1.092569], abs=1e-6)
    ranked = index.rank("fuel employees", srch.Ranking("bm25"))
    assert [i for i, _ in ranked] == [2, 1, 0]


def test_synonyms_are_counted_as_the_question_word():
    """"employees" also finds "associates". The three passages have three words
    that count each, so K is 1.2 and one mention is worth 2.2 / 2.2 = 1. Two of
    the three hold the word in some form: idf = ln(1 + 1.5 / 2.5) = 0.470004."""
    index = srch.PassageIndex([
        _p(0, "ZZ", "10-K", "1", "Associates stock shelves.", name="a"),
        _p(1, "ZZ", "10-K", "1", "Employees joined unions.", name="a"),
        _p(2, "ZZ", "10-K", "1", "Fuel prices rose.", name="a")])
    words = srch.query_words("How many employees?")
    assert list(index.bm25(srch.word_forms(words)) > 0) == [False, True, False]
    forms = srch.word_forms(words, synonyms=True)
    assert forms[0][:2] == ("employ", "associat")
    assert index.forms_idf(forms[0]) == pytest.approx(0.470004, abs=1e-6)
    assert index.bm25(forms) == pytest.approx([0.470004, 0.470004, 0.0], abs=1e-6)
    # one way only: "headcount" in a question is not searched for "employees"
    assert srch.word_forms(["headcount"], synonyms=True) == [("headcount",)]


def test_section_boost_multiplies_only_the_section_the_question_points_to():
    index = srch.PassageIndex(BM25_TOY)
    q = "How do employees and fuel affect risks?"           # risks -> Item 1A, passage 1
    plain = dict(index.rank(q, srch.Ranking("bm25")))
    boosted = dict(index.rank(q, srch.Ranking("bm25", sections=True)))
    assert boosted[1] == pytest.approx(plain[1] * 1.5)
    assert boosted[0] == plain[0] and boosted[2] == plain[2]
    assert srch.section_hint("How many people work for Amazon?")[0] == ("1",)
    assert srch.section_hint("What risks come from losing employees?")[0] == ("1A", "II-1A")
    assert srch.section_hint("How much can it borrow?")[0] == ("7", "I-2")
    assert srch.section_hint("Where is Caterpillar headquartered?")[0] == ("2",)
    assert srch.section_hint("What is Copilot?") == ((), "", set())


def test_neighbours_are_scored_as_one_text():
    """Passages 0 and 1 follow each other in one section, passage 2 stands in
    another: the pair scores as the passage made by joining them would."""
    a = [{**_p(0, "A", "10-K", "1", t), "seq": n} for n, t in enumerate(
        ["Fuel prices rose.", "Employees joined unions."])]
    index = srch.PassageIndex(a + [_p(5, "A", "10-K", "7", "Fuel fuel.")])
    assert [index.neighbours(i) for i in range(3)] == [[0, 1], [1, 0], [2]]
    # lengths of the merged texts 6, 6, 2 (average 14/3); fuel: tf 1, 1, 2, n = 2 of 3
    idf = math.log(1.6)
    want = [idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * n / (14 / 3)))
            for tf, n in ((1, 6), (1, 6), (2, 2))]
    assert index.bm25(["fuel"], neighbours=True) == pytest.approx(want, abs=1e-6)
    # TF-IDF: the cosine with the sum of the two unit vectors
    m = index.matrix.toarray()
    q = index.vectorizer.transform(["fuel"]).toarray()[0]
    both = m[0] + m[1]
    got = index.tfidf("fuel", neighbours=True)
    assert got[:2] == pytest.approx([q @ both / math.sqrt(both @ both)] * 2, abs=1e-6)
    assert got[2] == pytest.approx(q @ m[2], abs=1e-6)


def test_window_norm_of_three_passages_in_a_row():
    rows = [{**_p(0, "A", "10-K", "1", t), "seq": n} for n, t in enumerate(
        ["Fuel prices rose.", "Fuel unions joined.", "Unions prices strike."])]
    index = srch.PassageIndex(rows)
    m = index.matrix.toarray()
    windows = [m[0] + m[1], m[0] + m[1] + m[2], m[1] + m[2]]
    assert index._window_norm() == pytest.approx([math.sqrt(w @ w) for w in windows], abs=1e-6)


@pytest.mark.parametrize("word,expected", [
    ("employ", "employ"), ("employs", "employ"), ("employed", "employ"), ("employees", "employ"),
    ("countries", "country"), ("shipped", "ship"), ("treatment", "treat"), ("operating", "operat"),
    ("operate", "operat"), ("business", "business"), ("2025", "2025"), ("fee", "fee")])
def test_stem(word, expected):
    assert srch.stem(word) == expected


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
