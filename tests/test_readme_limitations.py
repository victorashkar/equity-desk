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
    assert f"{bt['cases']} cases from {len(bt['companies'])} companies (217 with five years" in LIMITS
    assert f"the other {100 - len(bt['companies'])} companies lack a line" in LIMITS
    # the two close dates of the committed price files, held by the ten-year fetch
    assert BENCH["market"]["close_dates"] == {"2026-12-21": 7, "2026-12-23": 95}
    assert "the ETFs end on 2026-12-21, the other 95 on 2026-12-23" in LIMITS
    assert BENCH["price_fetch"]["first_date"] == "2016-12-27" and "Prices start in December 2016" in LIMITS


def test_derivation_checks():
    d = BENCH["derivation_check"]
    st = d["short_term_debt"]
    assert f"within 1% in only {st['within_1pct']} of {st['company_years']} company-years" in LIMITS
    tl = d["total_liabilities"]
    assert f"in {tl['company_years'] - tl['within_1pct']} of {tl['company_years']} checkable company-years" in LIMITS


def test_peer_counts():
    p = BENCH["peers"]
    # 98 of 100 get five peers; the other two are a broker and a REIT. Before the
    # two bank ratios six had none (five banks and brokers and one REIT).
    assert p["companies"] - p["companies_with_k_peers"] == 2
    assert sorted(p["companies_with_no_peers"]) == ["IBKR", "WELL"]
    assert p["finance_without_bank_ratios"]["with_no_peers"] == ["BAC", "IBKR", "JPM", "MS", "WELL", "WFC"]
    assert "Interactive Brokers and Welltower" in LIMITS
    assert p["ratios_reported"]["min"] == p["min_shared"] - 1 == 7
    assert f"report {p['ratios_reported']['min']} of the {p['ratios']} ratios" in LIMITS


def test_watchlist_series():
    # data/extract/prices holds 104 CSV files: 100 stocks, two ETFs, two crypto pairs
    assert len(BENCH["freshness"]["latest_close"]) == 104
    assert "104 stored price series" in LIMITS


def test_library_timings():
    last = BENCH['library']['universe']['last_fetch']
    assert (f"(about {last['seconds']:.0f} seconds in the last run, which made "
            f"{last['network_requests']} network requests") in LIMITS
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
    m = re.search(r"\(a median of (\d+) of the 17 ratios for the (\d+) finance, insurance and real-estate "
                  r"companies against (\d+) for the other (\d+)\)", LIMITS)
    assert m, "Limitations should state the median ratio counts"
    assert (int(m[1]), int(m[2]), int(m[3]), int(m[4])) == (fin, len(counts["fin"]), other, len(counts["other"]))


def test_wacc_limitation(wh):
    from equity_desk import valuation as val
    bt = BENCH["valuation_backtest"]
    one, reg = bt["by_beta"]["one"], bt["by_beta"]["regressed"]
    assert f"as do {one['cases']} of the {bt['cases']} backtest cases" in LIMITS
    later = sorted({c["ticker"] for c in bt["case_list"]
                    if c["filed"] >= reg["first_filed"] and not c["beta_how"].startswith("60 monthly")})
    n_later = sum(c["filed"] >= reg["first_filed"] and not c["beta_how"].startswith("60 monthly")
                  for c in bt["case_list"])
    assert later == ["APP", "CEG", "UBER"] and n_later == 8
    assert (f"(every 10-K filed before {reg['first_filed']}, and 8 of AppLovin, Uber and "
            "Constellation)") in LIMITS
    assert all((c["assumptions"]["beta"] == 1.0) or c["beta_how"].startswith("60 monthly")
               for c in bt["case_list"])
    assert (f"now it makes it better overall ({bt['median_abs_gap']:.1%} against "
            f"{bt['median_abs_gap_previous']:.1%} before it)") in LIMITS
    assert reg["median_abs_gap"] < reg["median_abs_gap_previous"]
    assert (f"the {reg['cases']} cases with a regressed beta are slightly better "
            f"({reg['median_abs_gap']:.1%} against {reg['median_abs_gap_previous']:.1%})") in LIMITS
    # With five years of prices (results of commit 907c74a): 217 cases, all beta 1,
    # 64.6% with the WACC against 55.9% before it.
    assert "every case had beta 1 and the WACC made the backtest worse (64.6% against 55.9%)" in LIMITS
    # Every case now has a close on its filing date, so market weights.
    assert list(bt["by_weights"]) == ["market"]
    # every company but Constellation Energy has 60 monthly returns
    one = [t for (t,) in wh.execute("SELECT ticker FROM raw.companies").fetchall()
           if val.company_inputs(wh, t).beta_fit is None
           or val.company_inputs(wh, t).beta_fit.value is None]
    assert one == ["CEG"] and "Constellation Energy has 59 and gets beta 1" in LIMITS
    # Apple's latest 10-K tags no interest expense, so the stated fallback
    assert val.company_inputs(wh, "AAPL").defaults["cost_of_debt"].how.startswith(
        "interest expense not tagged")
    # banks have no current assets line, so no working capital default
    assert val.company_inputs(wh, "JPM").defaults["working_capital_rate"].value is None


def test_companies_with_share_classes(wh):
    from equity_desk import share_classes as sc
    gone = [t for (t,) in wh.execute(
        "SELECT ticker FROM raw.companies WHERE ticker NOT IN "
        "(SELECT ticker FROM raw.shares_outstanding) ORDER BY ticker").fetchall()]
    assert gone == []
    multi = [t for (t,) in wh.execute(
        "SELECT ticker FROM raw.shares_outstanding WHERE classes > 1 ORDER BY ticker").fetchall()]
    assert sorted(multi) == sorted(sc.RULES) and len(multi) == 15
    assert ("15 companies (among them Alphabet, Meta, Visa, Mastercard and Berkshire Hathaway) "
            "file their cover-page share count per class") in LIMITS
    filings = wh.execute("SELECT count(DISTINCT accession) FROM raw.cover_shares "
                         "WHERE share_class IS NOT NULL").fetchone()[0]
    assert f"since 2016 ({filings} filings, 0 of 15 left without a count)" in LIMITS
    equal = [t for t, r in sc.RULES.items() if r.default == 1 and not r.factors]
    assert f"equal dividend and liquidation rights ({len(equal)} companies)" in LIMITS
    # Meta now has a market cap and FCF yield; its EV/EBIT still waits for a
    # debt line its latest 10-K does not tag.
    snap = {t: (cap, fcf, ev) for t, cap, fcf, ev in wh.execute(
        "SELECT ticker, market_cap, fcf_yield, ev_ebit FROM mart.valuation_snapshot").fetchall()}
    assert snap["META"][0] is not None and snap["META"][1] is not None and snap["META"][2] is None
    crwd = wh.execute("SELECT count(*), min(month_end), max(month_end) FROM mart.multiples_history "
                      "WHERE ticker = 'CRWD' AND shares IS NULL AND basis IS NOT NULL").fetchone()
    assert crwd[0] == 63 and (crwd[1].isoformat()[:7], crwd[2].isoformat()[:7]) == ("2020-03", "2025-05")
    assert "has no count in its company facts for the 63 month ends from March 2020 to May 2025" in LIMITS


def test_valuation_history_limitation(wh):
    # Every company has a market cap at some month end now that the share
    # classes are added up.
    no_cap = {t for (t,) in wh.execute(
        "SELECT ticker FROM mart.multiples_history GROUP BY ticker "
        "HAVING count(market_cap) = 0").fetchall()}
    assert no_cap == set()
    first, early = wh.execute(
        "SELECT min(month_end), count(DISTINCT ticker) FILTER (WHERE month_end <= DATE '2022-03-31') "
        "FROM mart.multiples_history WHERE basis = 'TTM'").fetchone()
    assert f"(the first on {first.isoformat()}, {early} companies by March 2022)" in LIMITS
    pe, ev_ebit = wh.execute("SELECT count(pe), count(ev_ebit) FROM mart.multiples_history "
                             "WHERE ticker = 'BKNG'").fetchone()
    assert pe == 0 and ev_ebit > 0 and "Booking tags no net income" in LIMITS
    (last,) = wh.execute("SELECT max(filed) FROM raw.cover_shares WHERE ticker = 'BLK'").fetchone()
    assert f"none after the 10-Q filed on {last.isoformat()}" in LIMITS


def test_fractional_splits_are_spin_offs_and_stock_dividends(wh):
    rows = wh.execute("SELECT symbol, CAST(date AS VARCHAR), ratio FROM raw.stock_splits "
                      "WHERE ratio <> round(ratio) ORDER BY symbol, date").fetchall()
    # Ten years of prices add RTX (Carrier and Otis, 2020), Merck (Organon,
    # 2021), IBM (Kyndryl, 2021) and GE's 2019 spin-off and 2021 1-for-8 reverse split.
    assert sorted({s for s, _, _ in rows}) == ["CMCSA", "GE", "IBM", "MRK", "RTX", "SCCO", "SPGI", "T"]
    assert [(d, r) for s, d, r in rows if s == "GE"] == [
        ("2019-02-26", 1.04), ("2021-08-02", 0.125), ("2023-01-04", 1.281), ("2024-04-02", 1.253)]
    assert "spin-offs (GE, RTX, Merck, IBM, AT&T, S&P Global, Comcast)" in LIMITS
    assert "(S&P Global's FY2025 EPS is divided by 1.057)" in LIMITS
    assert wh.execute("SELECT eps_split_factor FROM mart.valuation_snapshot WHERE ticker = 'SPGI'"
                      ).fetchone()[0] == 1.057


def test_revision_limitation_counts(wh):
    from equity_desk import queries
    c = queries.revision_counts(wh)
    splits = wh.execute("SELECT count(*), count(DISTINCT symbol) FROM raw.stock_splits").fetchone()
    assert splits == (41, 25)
    assert "(41 events in 25 companies since December 2016)" in LIMITS
    assert f"the {c['other']:,} other revisions rather than the {c['stock_split']} split effects" in LIMITS


def test_net_interest_margin_limitation(wh):
    from equity_desk import average_balances as ab
    stored = ab.load()
    read = sorted({f["ticker"] for f in stored["figures"]})
    filers = {d["ticker"] for d in stored["documents"]}
    assert f"read for {len(read)} of {len(filers)} finance filers" in LIMITS
    years = {t: sorted(f["fiscal_year"] for f in stored["figures"] if f["ticker"] == t) for t in read}
    assert all(years[t] == list(range(2019, 2026)) for t in read)
    assert f"2019 to 2025 for each ({len(stored['figures'])} figures," in LIMITS
    parts = {(f["ticker"], f["fiscal_year"]): f["part"] for f in stored["figures"]}
    assert parts[("JPM", 2024)] == parts[("JPM", 2023)] == parts[("JPM", 2021)] == "continued page"
    assert parts[("BNY", 2023)] == parts[("MS", 2023)] == parts[("MS", 2020)] == "table of its own"
    assert "JPMorgan's earlier years from the unlabelled page that continues its table" in LIMITS
    assert "BNY's and Morgan Stanley's earliest year in each 10-K from a table of its own" in LIMITS
    # the FY2019 10-Ks the rule cannot read, and the two restated years
    unread = sorted(d["ticker"] for d in stored["documents"]
                    if not d["found"] and d["ticker"] in read)
    assert len(unread) == 7 and "cannot read the FY2019 10-Ks of seven banks" in LIMITS
    gaps = {(r["ticker"], r["fiscal_year"]): round(abs(r["value"] - r["used_value"]) / 1e6)
            for r in stored["restated"]}
    assert gaps == {("C", 2020): 16, ("JPM", 2019): 212}
    assert "(Citigroup 2020 and JPMorgan 2019, by $16m and $212m)" in LIMITS
    assert "Nothing before 2019" in LIMITS and stored["missing"] == []
    from_exhibit = sorted({f["ticker"] for f in stored["figures"] if f["exhibit"]})
    assert from_exhibit == ["BNY", "WFC"]
    assert "Wells Fargo's and BNY's from the 10-K's Exhibit 13" in LIMITS
    assert "GS" in read and "MS" in read and "IBKR" not in read
    assert "or none (Interactive Brokers), reads \"not available\"" in LIMITS
    # Morgan Stanley's margin next to the spread it prints
    nim = wh.execute("SELECT value FROM mart.ratios WHERE ticker='MS' AND fiscal_year=2025 "
                     "AND ratio='net_interest_margin'").fetchone()[0]
    assert f"its {nim * 100:.2f}% is checked only by hand" in LIMITS
    # Wells Fargo 2023 on reported net interest income against the printed 3.06%
    nim = wh.execute("SELECT value FROM mart.ratios WHERE ticker='WFC' AND fiscal_year=2023 "
                     "AND ratio='net_interest_margin'").fetchone()[0]
    assert f"Wells Fargo 2023 {nim * 100:.2f}% vs 3.06%" in LIMITS
    # its loans: none tagged since 2022, 2024 and 2025 printed in Exhibit 13
    tagged = wh.execute("SELECT max(fiscal_year) FROM staging.fundamentals WHERE ticker='WFC' "
                        "AND concept='loans'").fetchone()[0]
    assert tagged == 2021 and "Wells Fargo none since 2022" in LIMITS
    assert sorted(f["fiscal_year"] for f in stored["loans"] if f["ticker"] == "WFC") == [2024, 2025]
    ratio = dict(wh.execute("SELECT fiscal_year, value FROM mart.ratios WHERE ticker='WFC' AND "
                            "ratio='provision_to_average_loans' AND value IS NOT NULL").fetchall())
    assert max(ratio) == 2025 and 2024 not in ratio and "for 2025 only" in LIMITS


def test_calendar_year_closing_quarters(wh):
    c = BENCH["calendar"]["screened_year_closing_quarter"]
    furthest, who = wh.execute(
        "SELECT max(abs(days_from_year_end)), arg_max(ticker, abs(days_from_year_end)) "
        "FROM mart.fundamentals_calendar WHERE calendar_year = 2025").fetchone()
    assert (f"{c['on_31_december']} of 100 close on 31 December, {c['within_7_days']} within a "
            f"week of it and {c['more_than_7_days']} up to {furthest} days away") in LIMITS
    assert who == "COST" and "Costco's to 23 November 2025" in LIMITS
    assert wh.execute("SELECT CAST(period_end AS VARCHAR) FROM mart.fundamentals_calendar "
                      "WHERE ticker = 'WMT' AND calendar_year = 2025").fetchone()[0] == "2026-01-31"


def test_synthetic_rating_limitation(wh):
    from equity_desk import credit
    from equity_desk import valuation as val
    nonfin = [t for (t, sic) in wh.execute("SELECT ticker, sic FROM raw.companies").fetchall()
              if not str(sic).startswith(val.FINANCE_SIC_PREFIXES)]
    unrated = [t for t in nonfin if not credit.rows(wh, t)[-1]["rating"]]
    assert f"The latest year of {len(unrated)} of the {len(nonfin)} non-finance companies" in LIMITS
    t = credit.table()
    assert (t.data_as_of, t.retrieved) == ("January 2026", "2026-12-27")
    assert f"as of {t.data_as_of}" in LIMITS and f"copied by hand on {t.retrieved}" in LIMITS
    bt = BENCH["valuation_backtest"]
    assert f"its {bt['cases_synthetic']} rated cases" in LIMITS


def test_beneish_limitation(wh):
    from equity_desk import quality
    cov = quality.coverage(wh)
    scored, excluded = cov["m_scored"], cov["m_excluded"]
    assert f"of the {cov['m_flagged']} companies flagged on the latest fiscal year" in LIMITS
    assert (f"so {100 - excluded - scored} of the {100 - excluded} non-finance companies have none"
            in LIMITS)
    acq, rec, rec1 = wh.execute(
        "SELECT f.acquisitions, q.receivables, q.receivables_prior FROM mart.quality_scores q "
        "JOIN mart.fundamentals_wide f USING (ticker, fiscal_year) "
        "WHERE ticker = 'LOW' AND fiscal_year = 2026").fetchone()
    assert (acq, rec, rec1) == (10_088e6, 1_090e6, 94e6)
    assert "Lowe's spent $10,088m on acquisitions (receivables from $94m to $1,090m)" in LIMITS
    sgi, flag = wh.execute("SELECT m_sgi, m_flag FROM mart.quality_scores WHERE ticker = 'MU' "
                           "AND fiscal_year = 2026").fetchone()
    assert round(sgi, 1) == 3.6 and flag and "Micron's revenue grew 3.6 times" in LIMITS
    flagged_2020 = {t for (t,) in wh.execute("SELECT ticker FROM mart.quality_scores "
                                             "WHERE m_flag AND fiscal_year = 2020").fetchall()}
    assert flagged_2020 == {"TJX", "COST"} and "TJX and Costco are flagged on fiscal 2020" in LIMITS


def test_warranted_multiples_limitation(wh):
    fits = {m: (n, r2, s1, e1, s2, e2) for m, n, r2, s1, e1, s2, e2 in wh.execute(
        "SELECT multiple, n, r_squared, slope_1, slope_1_se, slope_2, slope_2_se "
        "FROM mart.warranted_fits WHERE basis = 'fy' AND model LIKE '% + %'").fetchall()}
    ev, pe = fits["ev_ebit"], fits["pe"]
    assert f"account for {ev[1]:.1%} of the differences in EV/EBIT across {ev[0]} companies" in LIMITS
    assert f"for {pe[1]:.1%} of the differences in P/E across {pe[0]};" in LIMITS
    assert ev[2] < 0 and "the slope on ROIC is slightly negative" in LIMITS
    assert all(abs(b) < 2 * se for f in fits.values() for b, se in (f[2:4], f[4:6]))
    roic, growth = (wh.execute(
        "SELECT value FROM mart.ratios WHERE ticker = ? AND ratio = ? ORDER BY fiscal_year DESC "
        "LIMIT 1", [t, r]).fetchone()[0] for t, r in (("MCK", "roic"), ("MU", "revenue_growth")))
    assert f"McKesson (ROIC {roic * 100:,.0f}%" in LIMITS
    assert f"Micron (revenue up {growth:.0%})" in LIMITS
    far = BENCH["warranted_multiples"]["without_extreme_figures"]["fy"]
    ev, pe = far["ev_ebit"], far["pe"]
    assert (ev["dropped"], pe["dropped"]) == (["MCK", "MU"], ["MU"])
    assert (f"the R-squared is {ev['r_squared']:.1%} ({ev['n']} companies) and "
            f"{pe['r_squared']:.1%} ({pe['n']})") in LIMITS
