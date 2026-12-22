from equity_desk import config
from equity_desk.bench import coverage, python_ratios, reconcile


def test_every_sql_ratio_matches_independent_python(wh):
    r = reconcile(wh, config.EXTRACT_DIR)
    assert r["checked"] > 1000
    assert r["mismatches"] == []
    assert r["match_rate"] == 1.0


def test_python_ratios_on_a_hand_example():
    # Synthetic two-year example: revenue 100 -> 110, net income 11, equity 50 -> 60
    values = {2023: {"revenue": 100.0, "equity": 50.0},
              2024: {"revenue": 110.0, "net_income": 11.0, "equity": 60.0,
                     "operating_cash_flow": 20.0, "capex": 5.0}}
    r = python_ratios(values)
    assert r[(2024, "revenue_growth")] == 0.10000000000000009
    assert r[(2024, "roe")] == 11.0 / 55.0           # average equity (50 + 60) / 2
    assert r[(2024, "free_cash_flow")] == 15.0
    assert r[(2024, "gross_margin")] is None         # neither gross profit nor cost of revenue
    assert r[(2023, "roe")] is None                  # no prior year


def test_coverage_lists_missing_concepts(wh):
    c = coverage(wh)
    assert c["companies"] == 100
    # J&J has no operating income line; dividends come from PaymentsOfOrdinaryDividends.
    assert c["per_company"]["JNJ"]["missing"] == ["operating_income"]
    ko = c["per_company"]["KO"]
    assert ko["missing"] == ["rnd"]
    assert ko["derived"] == ["short_term_debt", "total_liabilities"]
    assert c["per_concept"]["total_liabilities"]["derived"] >= 1
    assert 0 < c["overall_reported_only"] < c["overall"] <= 1
    assert sum(d["companies"] for d in c["per_division"].values()) == 100


def test_screener_speed_reports_latency_on_the_full_universe(wh):
    from equity_desk.bench import SCREENS, screener_speed

    r = screener_speed(wh, rounds=2 * len(SCREENS))
    assert r["universe"] == 100 and r["n"] == 10 and r["p50_ms"] > 0
    sizes = r["result_sizes"]
    assert sizes["no filter, by ticker; keep missing"] == 100
    # Every metric present: only companies with a stored price can qualify, and
    # J&J has no operating income, so no EV/EBIT: AAPL, KO, MSFT, WMT.
    assert sizes["all eleven metrics bounded, by EV/EBIT; drop missing"] == 4


def test_dcf_summary_runs_every_company(wh):
    from equity_desk.bench import dcf_summary

    d = dcf_summary(wh, rounds=5)
    assert d["companies"] == 100
    assert d["grid_centre_equals_base"] == d["complete_defaults"] > 0
    # J&J has no operating income line, so its DCF needs the user's margin.
    assert "JNJ" not in d["priced"] and "AAPL" in d["priced"]
    assert d["missing"]["operating_margin"] >= 1 and d["slider_recompute"]["n"] == 5


def test_benchmark_reports_the_assistant_section(wh):
    from equity_desk import assistant as asst
    r = asst.measure(wh)
    assert r["mode"] == "extractive" and r["questions"] == 40
    text = asst.report(r)
    assert "refuse: 10 of 10 handled as labelled" in text
    assert f"answers passing the source check: {r['answered']} of {r['answered']}" in text
