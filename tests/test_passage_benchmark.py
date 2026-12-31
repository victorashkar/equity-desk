"""The 60 passage questions of data/passage_questions.json and the ranking
comparison made on them (passage_benchmark.py)."""

import json
from collections import Counter

import pytest

from equity_desk import assistant as A
from equity_desk import config
from equity_desk.library import passage_files, read_passage_file

QUESTIONS = json.loads((config.DATA_DIR / "passage_questions.json").read_text())["questions"]


@pytest.fixture(scope="module")
def filings():
    """The labelled 10-Ks' stored passages, by accession."""
    wanted = {q["accession"] for q in QUESTIONS}
    out: dict[str, list[dict]] = {}
    for path in passage_files([config.LIBRARY_DIR]):
        if any(a in path.name for a in wanted):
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
