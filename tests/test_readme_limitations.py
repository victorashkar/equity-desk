"""The numbers the README quotes outside Results: the opening paragraph and
Limitations. Each is recomputed from the committed results files or, where
no results file records it, from the warehouse built on the committed extract.
The Results section and "What I learned" have their own tests
(test_readme_results.py, test_tag_drift_revisions.py)."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from pathlib import Path

from equity_desk import peers, screener

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
INTRO = README[:README.index("\n## Screenshots\n")]
LIMITS = " ".join(README[README.index("\n## Limitations\n"):README.index("\n## What I learned\n")].split())


def load(name: str) -> dict:
    return json.loads((ROOT / "results" / name).read_text())


BENCH = load("benchmark.json")
LOCAL = load("benchmark_local.json")
EVAL = load("eval_scores.json")


def test_opening_paragraph_counts_match_the_evaluation():
    assert f"({EVAL['counts']['checks']:,} checks)" in INTRO
    assert f"assistant on {EVAL['counts']['questions']} questions" in " ".join(INTRO.split())


def test_universe_and_screener_years():
    assert BENCH["companies"] == 100
    years = Counter(c["fiscal_year"] for c in BENCH["concept_coverage"]["per_company"].values())
    assert f"FY2026 for {years[2026]} companies and FY2025 for {years[2025]}" in LIMITS
    assert years[2026] + years[2025] == 100


def test_backtest_cases_and_companies():
    bt = BENCH["valuation_backtest"]
    assert f"{bt['cases']} cases from four companies" in LIMITS
    assert len(bt["companies"]) == 4


def test_derivation_checks():
    d = BENCH["derivation_check"]
    st = d["short_term_debt"]
    assert f"within 1% in only {st['within_1pct']} of {st['company_years']} company-years" in LIMITS
    tl = d["total_liabilities"]
    assert f"in {tl['company_years'] - tl['within_1pct']} of {tl['company_years']} checkable company-years" in LIMITS


def test_peer_counts():
    p = BENCH["peers"]
    # 94 of 100 get five peers; the other six are "five banks and brokers and one REIT"
    # (Goldman Sachs reports 8 ratios, enough, since its net revenue is read)
    assert p["companies"] - p["companies_with_k_peers"] == 5 + 1
    assert sorted(p["companies_with_no_peers"]) == ["BAC", "IBKR", "JPM", "MS", "WELL", "WFC"]
    assert "five banks and brokers and one REIT" in LIMITS
    assert f"report {p['ratios_reported']['min']} to {p['min_shared'] - 1} of the {p['ratios']} ratios" in LIMITS


def test_watchlist_series():
    # data/extract/prices holds nine CSV files: five stocks, two ETFs, two crypto pairs
    assert len(BENCH["freshness"]["latest_close"]) == 9
    assert "nine stored price series" in LIMITS


def test_library_timings():
    assert f"(about {BENCH['library']['universe']['last_fetch']['seconds']:.0f} seconds)" in LIMITS
    assert f"about {LOCAL['library']['index_build_s']:.0f} seconds building the index" in LIMITS


def test_evaluation_question_and_identity_counts():
    hand_written = BENCH["assistant"]["questions"]
    generated = EVAL["counts"]["questions"] - hand_written
    assert f"{generated} generated questions" in LIMITS
    assert f"the {hand_written} hand-written ones" in LIMITS
    failed = EVAL["checks"]["identity"]["checked"] - EVAL["checks"]["identity"]["passed"]
    assert len(EVAL["checks"]["identity"]["failures"]) == failed
    assert f"(the {failed} identities)" in LIMITS


def test_complete_dcf_defaults():
    assert f"complete for {BENCH['dcf']['complete_defaults']} of the 100 companies" in " ".join(README.split())


# ------------------------------------------------- numbers no results file records


def test_negative_equity_and_abbvie_roe(wh):
    rows = screener.universe(wh)
    negative = [r["ticker"] for r in rows if r["debt_to_equity"] is not None and r["debt_to_equity"] < 0]
    assert len(negative) == 9 and "nine companies with negative equity" in LIMITS
    assert {"ABBV", "MCD", "SBUX"} <= set(negative)
    # AbbVie FY2025: net income 4,226m over average equity (3,325m + -3,270m) / 2 = 27.5m
    eq = dict(wh.execute(
        "select fiscal_year, equity from mart.fundamentals_wide where ticker = 'ABBV' and fiscal_year in (2024, 2025)"
    ).fetchall())
    assert (eq[2024] + eq[2025]) / 2 == 27.5e6
    abbv = next(r for r in rows if r["ticker"] == "ABBV")
    assert abbv["fiscal_year"] == 2025
    assert f"ROE is {abbv['roe']:,.0%} on average equity of $27.5m" in LIMITS


def test_financial_companies_report_fewer_ratios(wh):
    keys = [f.key for f in peers.FEATURES]
    counts = {"fin": [], "other": []}
    for r in peers.company_rows(wh):
        n = sum(r[k] is not None for k in keys)
        counts["fin" if 60 <= int(r["sic"]) // 100 <= 67 else "other"].append(n)
    fin, other = statistics.median(counts["fin"]), statistics.median(counts["other"])
    m = re.search(r"\(a median of (\d+) of the 15 ratios for the (\d+) finance, insurance and real-estate "
                  r"companies against (\d+) for the other (\d+)\)", LIMITS)
    assert m, "Limitations should state the median ratio counts"
    assert (int(m[1]), int(m[2]), int(m[3]), int(m[4])) == (fin, len(counts["fin"]), other, len(counts["other"]))


def test_wacc_limitation(wh):
    from equity_desk import valuation as val
    bt = BENCH["valuation_backtest"]
    assert (f"backtest worse ({bt['median_abs_gap']:.1%} against "
            f"{bt['median_abs_gap_previous']:.1%})") in LIMITS
    # beta 1 in every backtest case; the five priced companies have their own
    assert all(c["assumptions"]["beta"] == 1.0 for c in bt["case_list"])
    assert "only the five priced companies have, so the other 95 get beta 1" in LIMITS
    regressed = [t for (t,) in wh.execute("SELECT ticker FROM raw.companies").fetchall()
                 if val.company_inputs(wh, t).defaults["beta"].how[:2] == "60"]
    assert len(regressed) == 5
    # Apple's latest 10-K tags no interest expense, so the stated fallback
    assert val.company_inputs(wh, "AAPL").defaults["cost_of_debt"].how.startswith(
        "interest expense not tagged")
    # banks have no current assets line, so no working capital default
    assert val.company_inputs(wh, "JPM").defaults["working_capital_rate"].value is None


def test_peers_without_a_cover_page_share_count(wh):
    from equity_desk import config
    gone = [t for t in config.PEER_PRICE_STOCKS
            if not wh.execute("SELECT 1 FROM raw.shares_outstanding WHERE ticker = ?", [t]).fetchone()]
    assert gone == ["MA", "SPG", "GOOGL", "META", "CMCSA", "UPS"]
    assert f"for the {len(config.PEER_PRICE_STOCKS)} nearest peers of those five" in LIMITS
    assert "six of the 22 (Mastercard, Simon Property, Alphabet, Meta, Comcast, UPS)" in LIMITS


def test_revision_limitation_counts(wh):
    from equity_desk import queries
    c = queries.revision_counts(wh)
    splits = wh.execute("SELECT count(*), list(symbol) FROM raw.stock_splits").fetchone()
    assert splits == (1, ["WMT"])
    assert "(one split, Walmart's 3-for-1)" in LIMITS
    assert f"the {c['other']:,} other revisions rather than the {c['stock_split']} split effects" in LIMITS
