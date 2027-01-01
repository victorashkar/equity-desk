from equity_desk import config
from equity_desk.bench import coverage, facts_retrieved, python_ratios, reconcile, reconcile_ttm, ttm_summary


def test_every_sql_ratio_matches_independent_python(wh):
    r = reconcile(wh, config.EXTRACT_DIR)
    assert r["checked"] > 1000
    assert r["mismatches"] == []
    assert r["match_rate"] == 1.0


def test_every_sql_ttm_ratio_matches_independent_python(wh):
    r = reconcile_ttm(wh, config.EXTRACT_DIR)
    assert r["checked"] > 10000 and r["both_missing"] > 0
    assert r["mismatches"] == []
    assert r["match_rate"] == 1.0
    # Bank of New York Mellon's 10-Qs use none of the dictionary's revenue tags
    # (its 10-Ks use Revenues), so its latest TTM revenue is not available;
    # the other 99 have one.
    assert r["companies_with_latest_ttm_revenue"] == 99
    assert wh.execute("SELECT revenue FROM mart.ttm WHERE ticker='BNY' AND is_latest").fetchone() \
        == (None,)


def test_ttm_summary_counts_windows_and_derived_quarters(wh):
    t = ttm_summary(wh)
    assert t["companies"] == 100
    n, contiguous, with_revenue = t["windows"]
    assert n == t["quarters"] and with_revenue <= contiguous <= n
    assert t["latest_available"]["revenue"] == 99
    assert t["derived_fourth_quarters"] > 0 and t["derived_from_year_to_date"] > 0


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
    # Every metric present: every company has a stored price now, so what
    # keeps a company out is a figure its filings lack (J&J has no operating
    # income, so no EV/EBIT; banks have no gross margin).
    # 33 with the multi-class companies' summed cover-page counts (32 before).
    assert sizes["all eleven fiscal-year metrics bounded, by EV/EBIT; drop missing"] == 33


def test_dcf_summary_runs_every_company(wh):
    from equity_desk.bench import dcf_summary

    d = dcf_summary(wh, rounds=5)
    assert d["companies"] == 100
    assert d["grid_centre_equals_base"] == d["complete_defaults"] > 0
    # J&J has no operating income line, so its DCF needs the user's margin.
    assert "JNJ" not in d["priced"] and "AAPL" in d["priced"]
    assert d["missing"]["operating_margin"] >= 1 and d["slider_recompute"]["n"] == 5
    assert d["tornado_centre_equals_base"] == d["complete_defaults"]
    assert d["scenarios"]["available"] + len(d["scenarios"]["not_available"]) == d["complete_defaults"]
    assert sum(d["tornado_top_assumption"].values()) == d["complete_defaults"]
    # The waterfall with every slider and switch moved: 13 parts that add up.
    att = d["attribution_all_moved"]
    assert att["n"] == att["available"] == d["complete_defaults"] and att["max_sum_error"] < 1e-9
    # Reverse DCF on every priced company with a full default: every solved
    # value gives back the close within a cent, and the count of companies
    # priced above their own three-year growth is the companies' own rows.
    rv = d["reverse_dcf"]
    assert rv["priced"] == len(d["priced"]) == 55
    assert rv["worst_plug_back_gap"] < 0.01
    assert rv["growth_solved"] + len(rv["growth_no_solution"]) == rv["priced"]
    above = [t for t, r in rv["companies"].items() if r["implied_growth"] is not None
             and r["own_growth_3y"] is not None and r["implied_growth"] > r["own_growth_3y"]]
    assert rv["priced_above_own_growth"] == len(above)


def test_benchmark_reports_the_assistant_section(wh):
    from equity_desk import assistant as asst
    r = asst.measure(wh)
    assert r["mode"] == "extractive" and r["questions"] == 40
    text = asst.report(r)
    assert "refuse: 10 of 10 handled as labelled" in text
    assert f"answers passing the source check: {r['answered']} of {r['answered']}" in text


def test_freshness_ages_every_table_against_the_refresh_limits(wh):
    from datetime import date

    from equity_desk.bench import freshness

    # A table's age runs from its oldest file. Every table of the committed
    # extract has files retrieved on 2026-12-22 (the Yahoo price files are from
    # 2026-12-28, the crypto files from 2026-12-22). Eight days later, 30 December, prices and yields (limit 4
    # days) are stale, while the SEC tables (limit 8 days) are exactly at their
    # limit and not stale.
    f = freshness(wh, date(2026, 12, 30))
    ages = {t["table"]: (t["age_days"], t["max_age_days"], t["stale"]) for t in f["tables"]}
    assert ages == {"raw.companies": (8, 8, False), "raw.filing_passages": (8, 8, False),
                    "raw.prices": (8, 4, True), "raw.treasury_yields": (8, 4, True),
                    "raw.xbrl_facts": (8, 8, False)}
    assert f["stale"] == ["raw.prices", "raw.treasury_yields"]
    assert f["latest_close"]["AAPL"] == "2026-12-21" and len(f["latest_close"]) == 104
    assert f["latest_close"]["NVDA"] == "2026-12-23"
    # On the retrieval day itself nothing is stale.
    assert freshness(wh, date(2026, 12, 22))["stale"] == []


def test_the_coverage_is_dated_by_the_sec_files_not_by_the_first_entry(tmp_path):
    (tmp_path / "manifest.json").write_text("""{"files": [
        {"file": "cftc/tff_currency_futures.csv", "retrieved_at": "2027-01-01T00:22:37Z"},
        {"file": "sec/companyfacts_AAPL.json", "retrieved_at": "2026-12-21T09:00:00Z"},
        {"file": "sec/companyfacts_KO.json", "retrieved_at": "2026-12-22T09:00:00Z"}]}""")
    assert facts_retrieved(tmp_path) == "2026-12-22"
    assert facts_retrieved(config.EXTRACT_DIR) == "2026-12-22"


def test_committed_benchmark_records_its_command_and_machine():
    import json

    for name, command in (("benchmark.json", "python -m equity_desk.bench"),
                          ("benchmark_local.json", "python -m equity_desk.bench --local")):
        r = json.loads((config.ROOT / "results" / name).read_text())
        run = r["run"]
        assert run["command"] == command
        assert run["machine"]["cores"] >= 1 and run["machine"]["os"]
        assert run["versions"]["python"].startswith("3.11")
        # Measured on committed code and data, so the commit names what ran.
        assert run["commit"] and run["uncommitted_code_or_data"] is False
        assert "freshness" in r


def test_committed_benchmark_matches_this_codes_counts(wh):
    import json

    from equity_desk.bench import coverage

    # The counts in results/benchmark.json (quoted in the README) are what the
    # code gives on the committed extract today; only timings may differ.
    r = json.loads((config.ROOT / "results" / "benchmark.json").read_text())
    rec = reconcile(wh, config.EXTRACT_DIR)
    assert (r["ratio_reconciliation"]["checked"], r["ratio_reconciliation"]["matched"],
            r["ratio_reconciliation"]["both_missing"]) == (rec["checked"], rec["matched"],
                                                           rec["both_missing"])
    ttm = reconcile_ttm(wh, config.EXTRACT_DIR)
    assert {k: r["ttm_ratio_reconciliation"][k] for k in ("checked", "matched", "both_missing")} \
        == {k: ttm[k] for k in ("checked", "matched", "both_missing")}
    assert r["ttm"] == json.loads(json.dumps(ttm_summary(wh), default=str))
    c = coverage(wh)
    assert r["concept_coverage"]["overall"] == c["overall"]
    assert r["concept_coverage"]["per_company"] == c["per_company"]


def test_market_coverage_counts_what_the_prices_reach(wh):
    from equity_desk.bench import market_coverage, market_report

    m = market_coverage(wh)
    assert (m["companies"], m["priced_companies"]) == (100, 100)
    # Seven series end on 2026-12-21 (AAPL, JNJ, KO, MSFT, WMT, QQQ, SPY), the
    # other 95 on 2026-12-23: the ten-year fetch of 2026-12-24 kept the end
    # date of the five-year files it replaced (fetch.py, hold_end).
    assert m["close_dates"] == {"2026-12-21": 7, "2026-12-23": 95}
    # A P/E needs diluted EPS; EV/EBIT a cover-page share count, both debt
    # lines, cash and operating income; FCF yield a share count, operating
    # cash flow and capex. Before every company had a price: 5, 4 and 5.
    # The 15 companies with more than one class of common stock have a count
    # since their classes are summed (share_classes.py): before, 97, 52 and 75
    # (TTM 84, 50 and 71). The TTM P/E is market cap / TTM net income.
    assert m["screener_with_value"] == {"fy": {"pe": 97, "ev_ebit": 59, "fcf_yield": 87},
                                        "ttm": {"pe": 99, "ev_ebit": 58, "fcf_yield": 83}}
    # Constellation Energy trades from 2022-01-19, one monthly return short of 60.
    assert m["beta_regressed"] == 99 and list(m["beta_one"]) == ["CEG"]
    assert "only 59 monthly returns of CEG" in m["beta_one"]["CEG"]
    assert [c["ticker"] for c in m["beta_clipped"]] == ["AMD", "CVNA"]   # above 2.5
    assert m["price_issues"] == {"jump": 7, "split": 41}
    assert [a["ticker"] for a in m["split_adjusted_snapshot"]] == ["BKNG", "CRWD", "CVNA", "SCCO", "SPGI"]
    assert "P/E for 97, EV/EBIT for 59, FCF yield for 87" in market_report(m)
