"""Tag drift and revisions: hand-made cases first, then the counts the README's
'What I learned' section quotes, recomputed from the committed extract."""

from pathlib import Path

from equity_desk.xbrl_normalise import normalise, summarise_extract, tag_and_revision_summary

ROOT = Path(__file__).resolve().parents[1]
SEC = ROOT / "data" / "extract" / "sec"
README = (ROOT / "README.md").read_text(encoding="utf-8")
LEARNED = README[README.index("## What I learned"):README.index("## Next steps")]


def row(start, end, val, accn, filed):
    return {"start": start, "end": end, "val": val, "accn": accn, "filed": filed, "form": "10-K"}


def toy():
    """Synthetic company (unit test only). Revenue moves from SalesRevenueNet to
    RevenueFromContractWithCustomerExcludingAssessedTax in FY2019; FY2018 net
    income is restated from 100 to 90 by the next 10-K; FY2019 net income is
    repeated unchanged as a comparative column."""
    return {"cik": 1, "entityName": "Toy Co", "facts": {"us-gaap": {
        "SalesRevenueNet": {"units": {"USD": [
            row("2018-01-01", "2018-12-31", 1000, "a-19", "2019-02-01")]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            row("2019-01-01", "2019-12-31", 1100, "a-20", "2020-02-01")]}},
        "NetIncomeLoss": {"units": {"USD": [
            row("2018-01-01", "2018-12-31", 100, "a-19", "2019-02-01"),
            row("2018-01-01", "2018-12-31", 90, "a-20", "2020-02-01"),
            row("2019-01-01", "2019-12-31", 120, "a-20", "2020-02-01"),
            row("2019-01-01", "2019-12-31", 120, "a-21", "2021-02-01"),
        ]}},
    }}}


def test_hand_made_company_has_one_drifting_concept_and_one_revision():
    s = tag_and_revision_summary([normalise(toy(), "TOY")])
    # Concepts with a value: revenue (2 tags) and net income (1 tag).
    assert s["company_concepts"] == 2
    assert s["company_concepts_with_tag_drift"] == 1
    assert s["revenue_tag_switchers"] == ["TOY"]
    # Four concept-years checked: revenue 2018 and 2019, net income 2018 and 2019.
    # Only net income 2018 changed (100 first filed, 90 in the next 10-K); the
    # unchanged FY2019 comparative is not a revision.
    assert s["concept_years_checked"] == 4
    assert s["concept_years_revised"] == 1
    assert s["revised_by_under_5pct"] == 0   # 100 -> 90 is a 10% change
    r = s["revisions"][0]
    assert (r["concept"], r["fiscal_year"], r["first_value"], r["latest_value"]) == ("net_income", 2018, 100.0, 90.0)
    assert (r["first_accession"], r["latest_accession"]) == ("a-19", "a-20")


def test_apple_revenue_uses_three_tags_and_the_split_restates_share_counts():
    import json
    n = normalise(json.loads((SEC / "companyfacts_AAPL.json").read_text()), "AAPL")
    filed_tags = {f.tag for f in n.history if f.concept == "revenue"}
    assert {"SalesRevenueNet", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"} <= filed_tags
    s = tag_and_revision_summary([n])
    fy19 = next(r for r in s["revisions"] if r["concept"] == "shares_diluted" and r["fiscal_year"] == 2019)
    # 4-for-1 split in August 2020: 4,648,913,000 x 4 = 18,595,652,000, and the
    # FY2021 10-K prints 18,595,651,000 (Apple rounds the restated count).
    assert fy19["first_value"] == 4_648_913_000 and fy19["latest_value"] == 18_595_651_000
    assert abs(fy19["latest_value"] / fy19["first_value"] - 4) < 1e-6


def test_what_i_learned_quotes_the_counts_from_the_extract():
    s = summarise_extract(SEC)
    assert f"{len(s['revenue_tag_switchers'])} of {s['companies']} companies" in LEARNED
    assert f"{s['company_concepts_with_tag_drift']} of {s['company_concepts']:,}" in LEARNED
    share = s["concept_years_revised"] / s["concept_years_checked"]
    assert f"{s['concept_years_revised']:,} of {s['concept_years_checked']:,} ({share:.1%})" in LEARNED
    assert f"{s['companies_with_revisions']} of the {s['companies']} companies" in LEARNED
    assert f"{s['revised_by_under_5pct']:,} of these move by less than 5%" in " ".join(LEARNED.split())
    how = (ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    assert f"{s['concept_years_revised']:,} of {s['concept_years_checked']:,}" in how
    assert f"{s['revised_by_under_5pct']:,} of them move by\nless than 5%" in how
    assert f"{len(s['revenue_tag_switchers'])} of the {s['companies']}" in how
    rev = {(r["ticker"], r["concept"], r["fiscal_year"]): r for r in s["revisions"]}
    tsla = rev[("TSLA", "short_term_debt", 2016)]
    assert (tsla["first_value"], tsla["latest_value"]) == (1_114_652, 1_114_652_000)
    assert "$1,114,652" in LEARNED and tsla["first_accession"] in LEARNED
    for key in [("AMZN", "shares_diluted", 2021), ("AVGO", "shares_diluted", 2023)]:
        r = rev[key]
        assert f"{r['first_value'] / 1e6:,.0f}m" in LEARNED and f"{r['latest_value'] / 1e6:,.0f}m" in LEARNED


def test_what_i_learned_quotes_coverage_from_the_benchmark():
    import json
    c = json.loads((ROOT / "results" / "benchmark.json").read_text())["concept_coverage"]
    assert f"{c['overall']:.1%}" in LEARNED and f"{c['overall_reported_only']:.1%}" in LEARNED
    assert f"{c['derived_values']} derived values" in LEARNED
    assert f"only {c['complete_companies']} of the {c['companies']}" in LEARNED
    div = c["per_division"]
    assert f"{div['H']['coverage']:.1%} against\n{div['D']['coverage']:.1%}" in LEARNED


def test_problem_section_quotes_the_same_counts():
    """The README's Problem section names three reasons raw XBRL is hard to
    read; each count is recomputed here from the committed extract and the
    benchmark, the same sources 'What I learned' uses."""
    import json
    problem = " ".join(README[README.index("\n## Problem\n"):README.index("\n## What is stored")].split())
    s = summarise_extract(SEC)
    assert f"{len(s['revenue_tag_switchers'])} of the {s['companies']} companies" in problem
    share = s["concept_years_revised"] / s["concept_years_checked"]
    assert f"{s['concept_years_revised']:,} of {s['concept_years_checked']:,} reported figures ({share:.1%})" in problem
    c = json.loads((ROOT / "results" / "benchmark.json").read_text())["concept_coverage"]
    assert f"only {c['overall']:.1%} of {len(c['per_concept'])} core concepts" in problem
    assert f"only {c['complete_companies']} of {c['companies']} companies have all {len(c['per_concept'])}" in problem


def test_approach_section_quotes_the_dictionary_and_evaluation_counts():
    """The README's Approach section answers each problem with a rule; the
    dictionary sizes are counted from concepts.py and the check counts are
    read from the frozen evaluation scores."""
    import json
    from equity_desk.concepts import CONCEPTS, CONCEPTS_BY_KEY
    approach = " ".join(README[README.index("\n## Approach\n"):README.index("\n## What is stored")].split())
    n_tags = sum(len(c.tags) for c in CONCEPTS)
    assert f"maps {len(CONCEPTS)} concepts to {n_tags} us-gaap tags" in approach
    assert f"(revenue alone has {len(CONCEPTS_BY_KEY['revenue'].tags)})" in approach
    derived = [c.key for c in CONCEPTS if c.derivation is not None]
    assert sorted(derived) == ["net_debt_issued", "operating_lease_liability",
                               "provision_for_credit_losses", "sga", "short_term_debt",
                               "total_liabilities"]
    assert (f"{len(derived)} concepts (total liabilities, SG&A, short-term debt, the "
            "provision for credit losses, operating lease liabilities, net debt issued)") in approach
    checks = json.loads((ROOT / "results" / "eval_scores.json").read_text())["checks"]
    assert f"all {checks['fact']['checked']:,} stored facts" in approach
    assert f"all {checks['ratio']['checked']:,} ratios and {checks['valuation']['checked']:,} DCF" in approach
    # Everything the section quotes passed in the frozen run.
    for kind in ("fact", "ratio", "valuation"):
        assert checks[kind]["passed"] == checks[kind]["checked"]
