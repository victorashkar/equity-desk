"""The README's Results section quotes the committed results files: the run
record (commit and machine) and the numbers, rounded as the README prints them."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
RESULTS = README[README.index("## Results"):README.index("## How to run")]


def load(name: str) -> dict:
    return json.loads((ROOT / "results" / name).read_text())


def test_results_section_names_the_commit_and_machine_of_every_results_file():
    runs = [load(n)["run"] for n in ("benchmark.json", "benchmark_local.json", "eval_scores.json")]
    assert len({r["commit"] for r in runs}) == 1
    assert f"commit `{runs[0]['commit'][:7]}`" in RESULTS
    m = runs[0]["machine"]
    assert f"{m['cpu']} ({m['cores']} cores, {m['memory_gb']:g} GB)" in RESULTS
    assert f"Python {runs[0]['versions']['python']}" in RESULTS
    for r in runs:
        assert f"`{r['command']}`" in RESULTS


def test_benchmark_numbers_in_the_readme_match_results_benchmark_json():
    b = load("benchmark.json")
    rec, sp = b["ratio_reconciliation"], b["speed"]
    assert f"{rec['matched']:,} of {rec['checked']:,} (100%)" in RESULTS
    assert f"{b['concept_coverage']['overall']:.1%}" in RESULTS
    assert f"median {sp['screener_refresh']['p50_ms']:.1f} ms, p95 {sp['screener_refresh']['p95_ms']:.1f} ms" in RESULTS
    assert f"median {sp['company_view_queries']['p50_ms']:.1f} ms" in RESULTS
    assert f"median {sp['warehouse_build']['p50_ms']:,.0f} ms" in RESULTS
    assert f"median {b['dcf']['slider_recompute']['p50_ms']:.1f} ms" in RESULTS
    ri = b["residual_income"]
    jpm = ri["values"]["JPM"]
    assert (f"{ri['valued']} of {ri['finance_filers']} get a value; grid centre equals the base "
            f"case for {ri['grid_centre_equals_base']} of {ri['valued']}; value below the close "
            f"for {ri['value_below_close']} of {ri['valued']} (JPMorgan ${jpm['per_share']:,.2f}, "
            f"{jpm['implied_pb']:.2f}x book, against ${jpm['close']:,.2f}, "
            f"{jpm['market_pb']:.2f}x)") in RESULTS
    rv = b["dcf"]["reverse_dcf"]
    assert (f"of the {rv['priced']} priced companies with a full default, growth solved for "
            f"{rv['growth_solved']} (median {rv['median_implied_growth']:.1%} a year; "
            f"{', '.join(rv['growth_no_solution'])} out of range) and margin for "
            f"{rv['margin_solved']}; priced above their own three-year growth "
            f"{rv['priced_above_own_growth']} of {rv['growth_compared']}, above their own "
            f"three-year margin {rv['priced_above_own_margin']} of {rv['margin_compared']}; every "
            f"solved value gives back the close within ${rv['worst_plug_back_gap']:.7f}") in RESULTS
    bt = b["valuation_backtest"]
    assert f"median absolute gap {bt['median_abs_gap']:.1%}" in RESULTS
    assert f"{bt['inside_grid']} of {bt['cases']} cases" in RESULTS
    assert (f"{bt['cases_synthetic']} of {bt['cases']} cases: median absolute gap "
            f"{bt['median_abs_gap_synthetic']:.1%} on and {bt['median_abs_gap_rated_off']:.1%} off "
            f"(median gap {bt['median_gap_synthetic']:+.1%} on, {bt['median_gap_rated_off']:+.1%} "
            f"off); median cost of debt {bt['median_synthetic_cost_of_debt']:.2%} synthetic against "
            f"{bt['median_cost_of_debt_rated']:.2%} from interest over average debt, the synthetic "
            f"higher in {bt['synthetic_above_default']} of {bt['cases_synthetic']}") in RESULTS
    br = b["bridge"]
    d, m = br["dcf"], br["multiples"]
    assert (f"DCF {d['changed']} of {d['compared']} ({', '.join(d['tickers'])}); peer-median value "
            f"per share on EV/Revenue {m['ev_revenue']['changed']} of {m['ev_revenue']['compared']}, "
            f"EV/EBIT {m['ev_ebit']['changed']} of {m['ev_ebit']['compared']}, EV/EBITDA "
            f"{m['ev_ebitda']['changed']} of {m['ev_ebitda']['compared']}; mid-year discounting adds "
            f"a median {br['mid_year_uplift_median']:.2%} to the DCF") in RESULTS
    c, cr = b["calendar"], b["calendar_reconciliation"]
    y = c["by_year"][str(c["screened_year"])]
    assert c["screened_year"] == 2025
    assert (f"{y['contiguous']} of 100 companies have a calendar 2025 ({y['with_revenue']} with "
            f"revenue, {y['with_net_income']} with net income, {y['with_free_cash_flow']} with free "
            f"cash flow); {cr['mismatch_count']} mismatches in {cr['checked']:,} values "
            f"({cr['both_missing']:,} missing in both); {c['refused']} company-years refused, all "
            "but BlackRock 2023 in the first year of stored 10-Qs") in RESULTS
    assert c["refused_after_2021"] == ["BLK 2023"]
    p = b["peers"]
    assert f"{p['same_sic2']} of {p['peer_slots']} ({p['same_sic2_share']:.1%})" in RESULTS
    lat = b["library"]["committed_extract"]["latency"]
    assert f"median {lat['median_ms']:.2f} ms, p95 {lat['p95_ms']:.2f} ms" in RESULTS
    f = b["freshness"]
    # The extract was retrieved on 2026-12-22; the age is measured on the run day.
    ages = {t["age_days"] for t in f["tables"]}
    assert len(ages) == 1
    age = ages.pop()
    assert f"{age} day{'' if age == 1 else 's'} old on {f['as_of']}" in RESULTS
    # A table past its limit on the run day is named as such.
    stale = f["stale"]
    if stale:
        assert f"{' and '.join(stale)} past their" in RESULTS
    else:
        assert "nothing stale" in RESULTS


def test_full_library_and_evaluation_numbers_match_their_files():
    loc = load("benchmark_local.json")
    lat = loc["library"]["latency"]
    assert f"median {lat['median_ms']:.1f} ms, p95 {lat['p95_ms']:.1f} ms" in RESULTS
    e = loc["explanations"]
    assert f"({e['explanations']:,})" in RESULTS
    assert f"{e['citing_the_figure']:,} cite a stored figure" in RESULTS
    assert f"{e['citing_the_printed_passage']:,} also cite" in RESULTS
    q = load("eval_scores.json")["questions"]
    assert f"{q['faithful_answers']} of {q['answered']} (100%)" in RESULTS
    assert f"{q['refuse_correct']} of {q['refuse_n']} ({q['refuse_correct'] / q['refuse_n']:.1%})" in RESULTS


def test_dividend_numbers_match_results_benchmark_json():
    b = load("benchmark.json")
    bt, d = b["valuation_backtest"], b["dividends"]
    assert (f"median absolute gap {bt['median_abs_gap_with_dividends']:.1%} against "
            f"{bt['median_abs_gap']:.1%} on the price alone (median gap "
            f"{bt['median_gap_with_dividends']:+.1%} against {bt['median_gap']:+.1%}), DCF below in "
            f"{bt['dcf_below_later_value_with_dividends']} of {bt['cases']} against "
            f"{bt['dcf_below_later_price']}; on the {bt['cases_paying']} cases that received a "
            f"dividend {bt['median_abs_gap_paying_with_dividends']:.1%} against "
            f"{bt['median_abs_gap_paying']:.1%}, the dividends a median "
            f"{bt['median_dividends_to_later_price']:.1%} of the later price") in RESULTS
    c = d["check_10k"]
    assert (f"{c['within']} of {c['years_checked']} fiscal years of {c['companies']} companies "
            f"within {c['tolerance']:.0%}") in RESULTS
    r = c["mismatches_by_reason"]
    assert (f"preferred dividends in the tagged total {r['preferred dividends']}, payment in the "
            f"next fiscal year {r['payment timing']}, Lilly's employee benefit trust shares "
            f"{r['shares in the employee benefit trust']}, no stored dividend "
            f"{r['no dividend stored']}, a possible duplicate {r['possible duplicate']}, not "
            f"explained by the stated rules {r['not explained by the stated rules']}") in RESULTS
    beta = d["beta"]
    assert (f"{beta['companies']} companies: median change {beta['median_change']:+.3f}, from "
            f"{beta['largest_fall']['total'] - beta['largest_fall']['price']:+.3f} (CME) to "
            f"{beta['largest_rise']['total'] - beta['largest_rise']['price']:+.3f} (Carvana)") in RESULTS
    assert f"{d['dividends']:,} dividends of {d['symbols_paying']} of the 102" in README


def test_monte_carlo_timing_in_the_readme_matches_results_simulation_json():
    s = load("simulation.json")
    a = s["all_companies_s"]
    assert s["run"]["command"] == "python -m equity_desk.bench --simulation results/simulation.json"
    assert s["companies"] == 55 and s["runs_each"] == 10_000 and s["seed"] == 163
    assert (f"{s['companies']} companies in {a['best']:.2f} s (best of {a['passes']} passes, median "
            f"{a['median']:.2f} s; one company a median {s['one_company_ms']['p50_ms']:.1f} ms)") in RESULTS
    assert f"within {s['rank_corr_worst_gap']:.4f} of the 0.5 rank correlation set" in RESULTS
    assert (f"the base case lies between the 10th and 90th percentile for {s['base_inside_p10_p90']} "
            f"of {s['companies']}, the close for {s['close_inside_p10_p90']} of {s['priced']}; median "
            f"share of runs above the close {s['median_share_above_close']:.1%}") in RESULTS
    assert s["with_redraws"] == 0 and "no redraws on the defaults" in RESULTS


def test_the_screener_trace_in_the_readme_matches_both_results_files():
    t = load("benchmark.json")["screener_trace"]
    n = t["screens"]
    assert t["failures"] == [] and t["traced"] == t["figures"]
    assert (f"{t['figures']:,} figures on {n['screener table']} tables, {n['scatter']} scatters and "
            f"{n['compare']} comparisons in {t['seconds']} s") in RESULTS
    frozen = load("eval_scores.json")
    f = frozen["checks"]["screener_view"]
    assert (f["checked"], f["screens"], f["not_available"]["cells"]) == (
        t["figures"], n, t["not_available"])
    assert f"{f['passed']:,} of {f['checked']:,} figures trace" in RESULTS
    assert f"The {t['not_available']:,} \"not available\" cells" in RESULTS
    assert f"the {f['checked']:,} figures of the Screener" in README


def test_passage_ranking_numbers_match_results_passage_benchmark_json():
    r = load("passage_benchmark.json")
    assert r["run"]["uncommitted_code_or_data"] is False
    assert r["run"]["command"] in RESULTS
    rows = {x["ranking"]: x for x in r["development"]["rankings"]}
    assert len(rows) == 19
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    before = "BM25 + section boost + figure rule"
    named = {"TF-IDF cosine (the first ranking)": "TF-IDF",
             "TF-IDF + section boost": "TF-IDF + section boost",
             "BM25": "BM25", "BM25 + neighbouring passages merged": "BM25 + neighbours merged",
             "BM25 + section boost": "BM25 + section boost",
             "BM25 + section boost + figure rule (used until now)": before,
             "The same + sentence pass": before + " + sentence pass",
             "The same + synonyms": before + " + synonyms",
             "The same + synonyms + sentence pass (chosen)": before + " + synonyms + sentence pass"}
    for shown, name in named.items():
        x = rows[name]
        assert (f"| {shown} | {x['correct']} of {x['passage_questions']} | {x['quoted']} | "
                f"{x['unanswerable_correct']} of {x['unanswerable']} |") in how, shown
    # the app's ranking is the best of the development questions
    chosen = r["development"]["best"]
    assert chosen == r["development"]["app_uses"] == before + " + synonyms + sentence pass"
    dev = [rows[n]["correct"] for n in (before, before + " + sentence pass", before + " + synonyms", chosen)]
    assert (f"the ranking before got {dev[0]}, with the sentence pass {dev[1]}, with synonyms "
            f"{dev[2]} and with both {dev[3]}, the one chosen") in RESULTS
    h, o, first = r["held_back"], r["original"], r["first_held_back"]
    assert (f"({first['chosen']['correct']} of 30 held-back questions right, "
            f"{first['old']['correct']} with TF-IDF)") in RESULTS
    n, new, old = h["chosen"]["passage_questions"], h["chosen"], h["old"]
    assert (f"{new['correct']} of {n}, {old['correct']} with the ranking before "
            f"({len(h['gained'])} gained, {len(h['lost'])} lost, sign test p = {h['sign_test_p']:.3f}); "
            f"{new['faithful']} of {new['answered']} answers pass the source check; "
            f"{new['unanswerable_correct']} of {new['unanswerable']} unanswerable") in RESULTS
    assert f"it is {new['correct']} of {n} against {old['correct']}: better" in RESULTS
    assert f"({n - new['correct']} of {n} held back, against {60 - dev[3]} of the 60" in README
    assert (f"{o['chosen']['correct']} of 10, {o['old']['correct']} with the ranking before "
            f"({len(o['gained'])} gained, {len(o['lost'])} lost, sign test p = {o['sign_test_p']:.1f}") in RESULTS
    t = r["search_time"]
    assert (f"median {t['chosen']['median_ms']:.1f} ms, {t['old']['median_ms']:.1f} ms with the ranking "
            "before") in RESULTS


def test_the_eleven_misses_are_each_listed_with_a_cause():
    """HOW_IT_WORKS names every question the ranking before missed in the first
    held-back half, and says which of them the new one still misses."""
    r = load("passage_benchmark.json")
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    asked = {q["id"]: q["question"] for q in
             json.loads((ROOT / "data" / "passage_questions.json").read_text())["questions"]}
    missed = r["first_held_back"]["chosen"]["wrong"]
    assert len(missed) == 11
    still = next(x["wrong"] for x in r["development"]["rankings"]
                 if x["ranking"] == r["development"]["app_uses"])
    causes = {"Wrong passage first": 0, "Words the filing does not use": 0, "Inside a table row": 0}
    for i in missed:
        row = next(x for x in how.splitlines() if x.startswith(f"| {asked[i]} |"))
        cause = next(c for c in causes if row.split(" | ")[1].startswith(c))
        causes[cause] += 1
        assert row.endswith("| missed |" if i in still else "| right |"), i
    assert list(causes.values()) == [5, 4, 2]


def test_the_new_ranking_meets_the_conditions_it_was_adopted_on():
    r = load("passage_benchmark.json")
    for part in ("held_back", "original"):
        old, new = r[part]["old"], r[part]["chosen"]
        assert new["correct"] > old["correct"], part
        assert new["faithful"] == new["answered"]
        assert new["unanswerable_correct"] >= old["unanswerable_correct"]
        assert r[part]["newly_unanswered"] == []
    assert load("eval_scores.json")["questions"]["answerable_refused"] == 0
    assert r["companies"] == 100 and r["search_time"]["chosen"]["median_ms"] < 1000
