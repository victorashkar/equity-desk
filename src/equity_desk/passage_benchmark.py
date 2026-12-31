"""Which passage ranking answers the Ask tab's questions best?

data/passage_questions.json holds 104 questions on 52 companies, each labelled
by hand with the 10-K (accession), its sections and words of the passage that
answers it, and 37 questions those filings cannot answer. They are in three
groups that share no company. Every question is asked of the full filing
library (data/library, all 100 companies) without a model.

  development  the two old halves (60 questions, 20 unanswerable). The second
               was held back for the change before this one and has been seen
               since. Every ranking in RANKINGS is scored: TF-IDF or BM25, with
               and without the section boost, neighbouring passages merged and
               the figure rule, and then synonyms and the sentence pass on top
               of the best of those. The best one is the ranking with the most
               questions answered from the labelled passage; a tie goes to the
               one that quotes the labelled words more often, then to the
               simpler one. The ten original questions are shown beside it.
  held back    the new set (44 questions, 17 unanswerable): only the ranking
               used before and the one chosen, and only with --held-back, after
               the choice was made.

An answer is right when it cites a passage of the labelled filing and section
that contains the labelled words (assistant.grade); "quoted" counts the
stricter case in which the quoted sentence itself contains them.

Run:  python -m equity_desk.passage_benchmark               development questions
      python -m equity_desk.passage_benchmark --held-back   both, written to
                                                            results/passage_benchmark.json
      python -m equity_desk.passage_benchmark --check       development; fails if the app's
                                                            ranking falls below the results file
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

from . import assistant as asst
from . import config
from .search import Ranking

QUESTIONS_FILE = config.DATA_DIR / "passage_questions.json"
RESULTS_FILE = config.ROOT / "results" / "passage_benchmark.json"
RANKINGS = [Ranking(w, sections=s, neighbours=n, figures=f)
            for w in ("tfidf", "bm25") for f in (False, True)
            for s in (False, True) for n in (False, True)]
RANKINGS += [Ranking("bm25", sections=True, figures=True, synonyms=a, sentences=b)
             for a, b in ((True, False), (False, True), (True, True))]
DEVELOPMENT = ("development", "held_back")      # the two old halves
HELD_BACK = "held_back_2"


def load_questions(*halves: str, path: Path = QUESTIONS_FILE) -> list[dict]:
    return [q for q in json.loads(path.read_text())["questions"] if q["half"] in halves]


def original_questions() -> list[dict]:
    return [q for q in asst.load_questions() if q["expect"] in ("passage", "not_found")]


def score(bot: asst.Assistant, ranking: Ranking, questions: list[dict]) -> dict:
    """Ask every question under one ranking and count."""
    bot.ranking = ranking
    correct, answered, quoted, wrong, times = [], [], 0, [], []
    faithful = unanswerable = 0
    for q in questions:
        ans = bot.ask(q["question"])
        times.append(ans.ms)
        ok = asst.grade(ans, q)["correct"]
        if ans.status == "answered":
            faithful += ans.check.ok
            answered.append(q["id"])
        if q["expect"] == "not_found":
            unanswerable += ok
        elif ok:
            correct.append(q["id"])
            quoted += q["contains"].lower() in ans.text.lower()
        if not ok:
            wrong.append(q["id"])
    return {"ranking": ranking.name,
            "passage_questions": sum(q["expect"] == "passage" for q in questions),
            "correct": len(correct), "quoted": quoted,
            "answered": len(answered), "faithful": faithful,
            "unanswerable": sum(q["expect"] == "not_found" for q in questions),
            "unanswerable_correct": unanswerable,
            "median_ms": round(statistics.median(times), 2),
            "wrong": wrong, "correct_ids": correct, "answered_ids": answered}


def parts(r: Ranking) -> int:
    return (r.weighting != "tfidf") + r.sections + r.neighbours + r.figures + r.synonyms + r.sentences


def best(rows: list[tuple[Ranking, dict]]) -> Ranking:
    """Most questions right, then most quoted, then fewest parts."""
    return max(rows, key=lambda x: (x[1]["correct"], x[1]["quoted"], -parts(x[0])))[0]


def sign_test(gained: int, lost: int) -> float:
    """Two-sided p-value of a sign test: how often `gained + lost` fair coin
    flips split at least this unevenly. Questions both rankings get right, or
    both get wrong, say nothing about which is better and are left out."""
    n, k = gained + lost, max(gained, lost)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n)


def compare(old: dict, new: dict, questions: list[dict]) -> dict:
    a, b = set(old["correct_ids"]), set(new["correct_ids"])
    answerable = {q["id"] for q in questions if q["expect"] == "passage"}
    return {"gained": sorted(b - a), "lost": sorted(a - b),
            "sign_test_p": round(sign_test(len(b - a), len(a - b)), 6),
            "newly_unanswered": sorted((set(old["answered_ids"]) & answerable)
                                       - set(new["answered_ids"]))}


def _public(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("correct_ids", "answered_ids")}


def pair(bot: asst.Assistant, questions: list[dict], before: Ranking = asst.PREVIOUS_RANKING,
         after: Ranking = asst.RANKING) -> dict:
    """The ranking used before against the chosen one on one set of questions."""
    old, new = (score(bot, r, questions) for r in (before, after))
    return {"old": _public(old), "chosen": _public(new), **compare(old, new, questions)}


def search_times(bot: asst.Assistant, questions: list[dict], rounds: int = 5) -> dict:
    """Milliseconds to find the passages for one question in the whole library,
    with no company filter (ranking, sentence pass and choice of the quotes),
    under the ranking used before and the app's."""
    everything = asst.Parsed([], [], [], True)
    out = {}
    for name, r in (("old", asst.PREVIOUS_RANKING), ("chosen", asst.RANKING)):
        ms, bot.ranking = [], r
        for _ in range(rounds):
            for q in questions:
                t = time.perf_counter()
                bot.passages(q["question"], everything)
                ms.append((time.perf_counter() - t) * 1000)
        ms.sort()
        out[name] = {"searches": len(ms), "median_ms": round(statistics.median(ms), 2),
                     "p95_ms": round(ms[int(0.95 * (len(ms) - 1))], 2)}
    return out


def run(bot: asst.Assistant, held_back: bool = False) -> dict:
    dev = load_questions(*DEVELOPMENT)
    rows = [(r, score(bot, r, dev)) for r in RANKINGS]
    chosen = best(rows)
    out = {"passages": len(bot.index), "companies": len(set(bot.index.ticker.tolist())),
           "development": {"rankings": [_public(d) for _, d in rows], "best": chosen.name,
                           "app_uses": asst.RANKING.name, **{
                               k: v for k, v in pair(bot, dev).items() if k not in ("old", "chosen")}},
           "original": pair(bot, original_questions()),
           # the comparison issue #189 made on its held-back half, for the record
           "first_held_back": pair(bot, load_questions("held_back"), asst.OLD_RANKING,
                                   asst.PREVIOUS_RANKING)}
    if held_back:
        out["held_back"] = pair(bot, load_questions(HELD_BACK))
    out["search_time"] = search_times(bot, dev)
    bot.ranking = asst.RANKING
    return out


def report(r: dict) -> str:
    d = r["development"]
    lines = [f"Passage questions on {r['passages']:,} passages of {r['companies']} companies",
             "Development questions (both old halves)", f"  {'ranking':72s} right  quoted  unanswerable left  median ms"]
    for x in d["rankings"]:
        lines.append(f"  {x['ranking']:72s} {x['correct']:2d} of {x['passage_questions']}  {x['quoted']:4d}  "
                     f"{x['unanswerable_correct']:8d} of {x['unanswerable']}  {x['median_ms']:10.1f}")
    lines.append(f"  best: {d['best']}; the app uses: {d['app_uses']}")
    for key, title in (("original", "Ten original passage questions and eight unanswerable ones"),
                       ("first_held_back", "Held-back half of issue #189, part of development now"),
                       ("held_back", "New held-back set")):
        if key not in r:
            continue
        x = r[key]
        lines.append(title)
        for which in ("old", "chosen"):
            y = x[which]
            lines.append(f"  {y['ranking']}: {y['correct']} of {y['passage_questions']} right, "
                         f"{y['quoted']} quoted; {y['faithful']} of {y['answered']} answers pass the "
                         f"source check; {y['unanswerable_correct']} of {y['unanswerable']} "
                         "unanswerable left unanswered")
        lines.append(f"  gained {len(x['gained'])}, lost {len(x['lost'])} (sign test p = "
                     f"{x['sign_test_p']:.4f}); newly unanswered: "
                     f"{', '.join(x['newly_unanswered']) or 'none'}")
    t = r["search_time"]
    lines.append(f"Passages from every company: median {t['old']['median_ms']} ms old, "
                 f"{t['chosen']['median_ms']} ms chosen (p95 {t['chosen']['p95_ms']} ms)")
    return "\n".join(lines)


def drops(current: dict, stored: dict) -> list[str]:
    """What is worse than in the results file, on the development questions and the
    original questions, under the app's ranking."""
    def dev(r):
        d = r["development"]
        return next(x for x in d["rankings"] if x["ranking"] == d["app_uses"])

    out = []
    for name, a, b in (("development", dev(current), dev(stored)),
                       ("original", current["original"]["chosen"], stored["original"]["chosen"])):
        for k in ("correct", "unanswerable_correct"):
            if a[k] < b[k]:
                out.append(f"{name}: {k} fell from {b[k]} to {a[k]}")
        if a["faithful"] < a["answered"]:
            out.append(f"{name}: {a['answered'] - a['faithful']} answers fail the source check")
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Compare passage rankings on hand-labelled questions")
    ap.add_argument("--held-back", action="store_true",
                    help="also score the new held-back set (previous and chosen ranking) and write the results")
    ap.add_argument("--check", action="store_true",
                    help="fail if the app's ranking is below results/passage_benchmark.json")
    ap.add_argument("--out", type=Path, default=RESULTS_FILE)
    args = ap.parse_args(argv)
    from datetime import date

    from . import runinfo
    from .warehouse import build
    started = runinfo.record(" ".join(["python -m equity_desk.passage_benchmark",
                                       *(sys.argv[1:] if argv is None else argv)]))
    con = build(":memory:", config.EXTRACT_DIR, today=date(2026, 12, 22),
                library_dir=config.LIBRARY_DIR)
    r = {"run": started, **run(asst.Assistant(con), args.held_back)}
    print(report(r))
    if args.held_back:
        args.out.write_text(json.dumps(r, indent=2) + "\n")
        print(f"wrote {args.out}")
    if args.check:
        worse = drops(r, json.loads(RESULTS_FILE.read_text()))
        if worse:
            raise SystemExit("Below results/passage_benchmark.json:\n" + "\n".join(worse))
        print("Not below results/passage_benchmark.json.")


if __name__ == "__main__":
    main()
