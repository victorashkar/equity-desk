"""The 60 passage questions of data/passage_questions.json and the ranking
comparison made on them (passage_benchmark.py)."""

import json
import re
from collections import Counter

import pytest

from equity_desk import assistant as A
from equity_desk import config
from equity_desk import passage_benchmark as B
from equity_desk.library import passage_files, read_passage_file
from equity_desk.search import Ranking

EVERY = json.loads((config.DATA_DIR / "passage_questions.json").read_text())["questions"]
QUESTIONS = [q for q in EVERY if q["expect"] == "passage"]
UNANSWERABLE = [q for q in EVERY if q["expect"] == "not_found"]


@pytest.fixture(scope="module")
def filings():
    """The 30 companies' stored passages, by accession."""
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


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q["id"])
def test_every_label_points_at_a_stored_passage(q, filings):
    """The labelled filing, in one of the labelled sections, prints the words."""
    hits = [p for p in filings[q["accession"]] if p["section"] in q["sections"]
            and q["contains"].lower() in p["text"].lower()]
    assert hits and {(p["ticker"], p["form"]) for p in hits} == {(q["ticker"], q["form"])}
    # and each labelled section does (no section is listed only to be generous)
    assert {p["section"] for p in hits} == set(q["sections"])


def test_twenty_unanswerable_questions_name_something_no_stored_filing_mentions(filings):
    assert Counter(q["half"] for q in UNANSWERABLE) == {"development": 10, "held_back": 10}
    halves = {q["ticker"]: q["half"] for q in QUESTIONS}
    for q in UNANSWERABLE:
        assert halves[q["ticker"]] == q["half"]
        assert q["absent"] in q["question"].lower()
        word = re.compile(rf"\b{re.escape(q['absent'])}s?\b", re.I)
        found = [p["passage_id"] for rows in filings.values() for p in rows
                 if p["ticker"] == q["ticker"] and word.search(p["text"])]
        assert found == [], q["id"]


# -- the comparison -----------------------------------------------------------
def test_every_combination_is_compared_and_the_old_ranking_is_one_of_them():
    assert len(B.RANKINGS) == len(set(B.RANKINGS)) == 16
    assert A.OLD_RANKING in B.RANKINGS and A.RANKING in B.RANKINGS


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
