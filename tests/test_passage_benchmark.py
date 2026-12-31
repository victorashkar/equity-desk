"""The hand-labelled passage questions of data/passage_questions.json and the
ranking comparison made on them (passage_benchmark.py)."""

import json
import random
import re
from collections import Counter

import pytest

from equity_desk import assistant as A
from equity_desk import config
from equity_desk import passage_benchmark as B
from equity_desk.library import passage_files, read_passage_file
from equity_desk.search import SYNONYMS, PassageIndex, Ranking, stem

EVERY = json.loads((config.DATA_DIR / "passage_questions.json").read_text())["questions"]
OLD_HALVES = ("development", "held_back")
LABELLED = [q for q in EVERY if q["expect"] == "passage"]
QUESTIONS = [q for q in LABELLED if q["half"] in OLD_HALVES]
UNANSWERABLE = [q for q in EVERY if q["expect"] == "not_found"]
NEW = [q for q in EVERY if q["half"] == "held_back_2"]


@pytest.fixture(scope="module")
def filings():
    """The 52 companies' stored passages, by accession."""
    wanted = {q["ticker"] for q in EVERY}
    out: dict[str, list[dict]] = {}
    for path in passage_files([config.LIBRARY_DIR]):
        if path.name.split("_")[0] in wanted:
            doc, rows = read_passage_file(path)
            out.setdefault(doc["accession"], []).extend(
                {**r, "ticker": doc["ticker"], "form": doc["form"]} for r in rows)
    return out


def test_sixty_questions_in_two_halves_that_share_no_company():
    assert len(QUESTIONS) == 60 and len({q["id"] for q in QUESTIONS}) == 60
    assert len({q["question"] for q in QUESTIONS}) == 60
    assert Counter(q["half"] for q in QUESTIONS) == {"development": 30, "held_back": 30}
    half = {h: {q["ticker"] for q in QUESTIONS if q["half"] == h}
            for h in ("development", "held_back")}
    assert not half["development"] & half["held_back"]
    assert len(half["development"] | half["held_back"]) == 30
    # unseen companies: none of the ten original passage questions' companies
    assert not {q["ticker"] for q in A.load_questions() if "ticker" in q} & (
        half["development"] | half["held_back"])


def test_the_new_held_back_set_uses_no_company_of_the_two_old_halves():
    assert Counter(q["expect"] for q in NEW) == {"passage": 44, "not_found": 17}
    assert {q["half"] for q in EVERY} == {*OLD_HALVES, "held_back_2"}
    assert len({q["id"] for q in EVERY}) == len({q["question"] for q in EVERY}) == len(EVERY)
    new = {q["ticker"] for q in NEW}
    old = {q["ticker"] for q in EVERY if q["half"] in OLD_HALVES}
    assert len(new) == 22 and not new & old
    # the companies were drawn, not picked: the first 22 of the shuffled rest
    asked = old | {q["ticker"] for q in A.load_questions() if "ticker" in q}
    stored = {p.name.split("_")[0] for p in passage_files([config.LIBRARY_DIR])}
    rest = sorted(stored - asked)
    assert len(rest) == 65
    random.Random(197).shuffle(rest)
    assert new == set(rest[:22])


@pytest.mark.parametrize("q", LABELLED, ids=lambda q: q["id"])
def test_every_label_points_at_a_stored_passage(q, filings):
    """The labelled filing, in one of the labelled sections, prints the words."""
    hits = [p for p in filings[q["accession"]] if p["section"] in q["sections"]
            and q["contains"].lower() in p["text"].lower()]
    assert hits and {(p["ticker"], p["form"]) for p in hits} == {(q["ticker"], q["form"])}
    # and each labelled section does (no section is listed only to be generous)
    assert {p["section"] for p in hits} == set(q["sections"])


def test_unanswerable_questions_name_something_no_stored_filing_mentions(filings):
    assert Counter(q["half"] for q in UNANSWERABLE) == {"development": 10, "held_back": 10,
                                                          "held_back_2": 17}
    halves = {q["ticker"]: q["half"] for q in LABELLED}
    for q in UNANSWERABLE:
        assert halves[q["ticker"]] == q["half"]
        assert q["absent"] in q["question"].lower()
        word = re.compile(rf"\b{re.escape(q['absent'])}s?\b", re.I)
        found = [p["passage_id"] for rows in filings.values() for p in rows
                 if p["ticker"] == q["ticker"] and word.search(p["text"])]
        assert found == [], q["id"]


# -- the comparison -----------------------------------------------------------
def test_every_combination_is_compared_and_the_old_ranking_is_one_of_them():
    assert len(B.RANKINGS) == len(set(B.RANKINGS)) == 19
    assert {A.OLD_RANKING, A.PREVIOUS_RANKING, A.RANKING} <= set(B.RANKINGS)


def test_development_is_both_old_halves_and_the_new_set_is_kept_out():
    dev = B.load_questions(*B.DEVELOPMENT)
    assert len(dev) == 80 and {q["half"] for q in dev} == set(OLD_HALVES)
    assert B.load_questions(B.HELD_BACK) == NEW
    assert not {q["id"] for q in dev} & {q["id"] for q in NEW}


def test_best_takes_most_right_then_most_quoted_then_the_simplest():
    plain, boost, all_ = Ranking("bm25"), Ranking("bm25", True), Ranking("bm25", True, True, True)
    row = lambda c, q: {"correct": c, "quoted": q}  # noqa: E731
    assert B.best([(plain, row(5, 5)), (boost, row(6, 1))]) == boost
    assert B.best([(plain, row(5, 5)), (boost, row(5, 4))]) == plain
    assert B.best([(all_, row(5, 5)), (boost, row(5, 5))]) == boost


def test_sign_test_by_hand():
    # 5 gained, 0 lost: 2 x (1/2)^5 = 0.0625
    assert B.sign_test(5, 0) == pytest.approx(0.0625)
    # 6 gained, 1 lost: 2 x (7 + 1) / 128 = 0.125
    assert B.sign_test(6, 1) == pytest.approx(0.125)
    assert B.sign_test(1, 1) == 1.0 and B.sign_test(0, 0) == 1.0


def test_a_label_with_an_accession_is_not_met_by_another_filing():
    text = "We employed 57,000 people."
    src = A.Source("P1", "passage", "AAA", "Toy", "t", "c", text, None, set(), ["acc-1"],
                   section="1", form="10-K", passage_text=text)
    ans = A.Answer("q", "answered", "extractive", "It says so [P1].", [src], check=A.Check(True))
    q = {"id": "x", "expect": "passage", "ticker": "AAA", "form": "10-K", "sections": ["1"],
         "contains": "57,000", "accession": "acc-1"}
    assert A.grade(ans, q)["correct"]
    assert not A.grade(ans, {**q, "accession": "acc-2"})["correct"]
    assert not A.grade(ans, {**q, "sections": ["7"]})["correct"]


def test_check_reports_a_drop_and_an_unfaithful_answer():
    row = {"ranking": "BM25", "correct": 5, "unanswerable_correct": 2, "faithful": 6, "answered": 6}
    r = {"development": {"rankings": [row], "app_uses": "BM25"}, "original": {"chosen": row}}
    assert B.drops(r, r) == []
    low = {**row, "correct": 4, "faithful": 5}
    worse = {"development": {"rankings": [low], "app_uses": "BM25"}, "original": {"chosen": row}}
    assert B.drops(worse, r) == ["development: correct fell from 5 to 4",
                                 "development: 1 answers fail the source check"]


def test_every_synonym_starts_from_a_word_of_the_old_questions():
    """The list may not be written from the set it is scored on: each word it
    expands is in a development question."""
    asked = {stem(w) for q in B.load_questions(*B.DEVELOPMENT)
             for w in re.findall(r"\w\w+", q["question"].lower())}
    assert [w for w in SYNONYMS if stem(w) not in asked] == []


def test_answer_form_is_a_count_or_a_price():
    many = A.answer_form("How many landfills does Toy Co own or operate?")
    assert many("We own or operate 257 landfill sites.")
    assert many("We operated 253 solid waste landfills.")
    assert not many("Landfills generated 12% of revenue.")
    assert not many("As of December 31, 2025, landfills were open.")     # a date is not a count
    staff = A.answer_form("How many people work for Toy Co?", synonyms=True)
    assert staff("We had 34,000 employees.") and staff("We have 1,200 associates.")
    assert not staff("We serve 34,000 towns.")
    paid = A.answer_form("What did Toy Co pay for Acme?")
    assert paid("We bought Acme for approximately $9.6 billion.")
    assert paid("We acquired Acme for a total consideration of $62.00 per share.")
    assert not paid("We borrowed $6.0 billion to finance a portion of the price.")
    assert A.answer_form("Where is Toy Co based?") is None


def test_sentence_pass_by_hand():
    """Three passages of one word each in common with "How many stores": the
    first ranks best (score 2.0) but only talks about stores, the second (1.0)
    counts them. Every sentence holds the only question word, so coverage is 1:
    first 2/2 + 0.5 x 1 = 1.5, second 1/2 + 0.5 x (1 + 1) = 1.5. A tie, so the
    first stays ahead until the second's passage score is above 1.0."""
    passages = [{"passage_id": str(i), "ticker": "AAA", "name": "AAA", "form": "10-K",
                 "accession": str(i), "section": "1", "section_label": "", "seq": 0, "text": t}
                for i, t in enumerate(["Our stores are open on 7 days and sell many tools.",
                                       "At the year end we operated 2,359 stores in Canada.",
                                       "Stores | 12 | 14"])]
    index = PassageIndex(passages)
    q = "How many stores does Toy Co operate?"
    run = lambda second: A.sentence_pass(index, q, ["stor"], [(0, 2.0), (1, second), (2, 0.5)])  # noqa: E731
    assert [i for i, _ in run(1.0)] == [0, 1]       # a tie keeps the passage order; no table row
    assert [i for i, _ in run(1.2)] == [1, 0]       # 1.2/2 + 0.5 x 2 = 1.6 against 1.5
    assert run(1.2)[0][1] == passages[1]["text"]
    assert A.sentence_pass(index, q, ["stor"], []) == []
