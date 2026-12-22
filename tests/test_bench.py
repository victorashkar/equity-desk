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
