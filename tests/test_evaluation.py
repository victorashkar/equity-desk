"""The evaluation suite: each check family on hand-made facts whose answer is
worked out in the comments, the expected figures of generated questions
against values typed from the 10-Ks, the committed question file, the gate,
and the frozen scores reproduced by this code."""

import json

import pytest

from equity_desk import config
from equity_desk import evaluation as E

M = 1e6


def _row(val, end, accn, filed, start=None, form="10-K"):
    r = {"accn": accn, "end": end, "filed": filed, "form": form, "val": val}
    if start:
        r["start"] = start
    return r


def _company(tags: dict[str, list[dict]]) -> E.RawFacts:
    return E.RawFacts({"facts": {"us-gaap": {t: {"units": {"USD": rows}} for t, rows in tags.items()}}})


def _fact(concept, tag, value, accession="A2", filed="2025-02-01", start="2024-01-01",
          end="2024-12-31", year=2024, derived=False):
    return {"ticker": "TOY", "concept": concept, "tag": tag, "fiscal_year": year,
            "period_start": start, "period_end": end, "value": value, "unit": "USD",
            "accession": accession, "form": "10-K", "filed": filed, "derived": derived}


# A toy company. Revenue for calendar 2024 is 500m in the 10-K filed in 2025
# (accession A2) and restated to 510m in the 10-K filed in 2026 (A3). A
# quarterly figure of 120m sits inside the same 10-K.
TOY = _company({
    "Revenues": [_row(500 * M, "2024-12-31", "A2", "2025-02-01", "2024-01-01"),
                 _row(510 * M, "2024-12-31", "A3", "2026-02-01", "2024-01-01"),
                 _row(120 * M, "2024-12-31", "A2", "2025-02-01", "2024-10-01")],
    "SalesRevenueNet": [_row(505 * M, "2024-12-31", "A2", "2025-02-01", "2024-01-01")],
    # Balance sheet at 31 Dec 2024: assets 1,000 = liabilities 690 + equity 300 + redeemable 10
    "Assets": [_row(1000 * M, "2024-12-31", "A2", "2025-02-01")],
    "LiabilitiesAndStockholdersEquity": [_row(1000 * M, "2024-12-31", "A2", "2025-02-01")],
    "Liabilities": [_row(690 * M, "2024-12-31", "A2", "2025-02-01")],
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest":
        [_row(300 * M, "2024-12-31", "A2", "2025-02-01")],
    "RedeemableNoncontrollingInterestEquityCarryingAmount":
        [_row(10 * M, "2024-12-31", "A2", "2025-02-01")],
})


# -- fact family ------------------------------------------------------------
def test_the_latest_filing_traces():
    assert E.fact_problem(_fact("revenue", "Revenues", 510 * M, "A3", "2026-02-01"), TOY) is None


def test_a_changed_value_is_caught():
    p = E.fact_problem(_fact("revenue", "Revenues", 511 * M, "A3", "2026-02-01"), TOY)
    assert "differs" in p


def test_a_superseded_value_is_caught():
    # 500m was restated to 510m by the 10-K filed a year later
    p = E.fact_problem(_fact("revenue", "Revenues", 500 * M, "A2", "2025-02-01"), TOY)
    assert "later 10-K (A3)" in p


def test_a_lower_priority_tag_is_caught():
    # SalesRevenueNet comes after Revenues in the dictionary, and Revenues reports the same year
    p = E.fact_problem(_fact("revenue", "SalesRevenueNet", 505 * M), TOY)
    assert "Revenues, higher in the priority order" in p


def test_a_quarter_is_not_a_fiscal_year():
    p = E.fact_problem(_fact("revenue", "Revenues", 120 * M, start="2024-10-01"), TOY)
    assert "91 days" in p


def test_a_derived_value_is_recomputed_from_raw():
    # Total liabilities is not tagged in this company; derived it is
    # 1,000 - 300 (equity with NCI) - 10 (redeemable NCI) = 690
    raw = _company({
        "LiabilitiesAndStockholdersEquity": [_row(1000 * M, "2024-12-31", "A2", "2025-02-01")],
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest":
            [_row(300 * M, "2024-12-31", "A2", "2025-02-01")],
        "RedeemableNoncontrollingInterestEquityCarryingAmount":
            [_row(10 * M, "2024-12-31", "A2", "2025-02-01")]})
    good = _fact("total_liabilities", "derived: ...", 690 * M, start=None, derived=True)
    assert E.fact_problem(good, raw) is None
    bad = _fact("total_liabilities", "derived: ...", 700 * M, start=None, derived=True)
    assert "recomputed from raw" in E.fact_problem(bad, raw)
    # In TOY total liabilities is tagged, so deriving it there is wrong
    assert "Liabilities reports this period" in E.fact_problem(good, TOY)


def test_every_stored_fact_traces_to_the_raw_files(wh):
    fam = E.fact_checks(E._facts(wh), E.load_raw())
    assert fam.checked == wh.execute("SELECT count(*) FROM staging.fundamentals").fetchone()[0]
    assert fam.failures == []


# -- identity family --------------------------------------------------------
def test_identities_on_a_toy_balance_sheet():
    facts = [_fact("total_assets", "Assets", 1000 * M, start=None)]
    fam = E.identity_checks(facts, {"TOY": TOY})
    # 1,000 = 1,000 and 1,000 = 690 + 300 + 10
    assert (fam.checked, fam.passed) == (2, 2)


def test_untagged_mezzanine_equity_breaks_the_identity():
    # Without the redeemable line, 690 + 300 = 990 falls 10m short of 1,000 (tolerance 1m)
    raw = _company({k: v["units"]["USD"] for k, v in TOY.gaap.items()
                    if k != "RedeemableNoncontrollingInterestEquityCarryingAmount"})
    fam = E.identity_checks([_fact("total_assets", "Assets", 1000 * M, start=None)], {"TOY": raw})
    assert (fam.checked, fam.passed) == (2, 1)
    f = fam.failures[0]
    assert f["identity"] == "liabilities and equity = liabilities + equity"
    assert f["left"] - f["right"] == 10 * M


def test_parent_and_noncontrolling_redeemable_equity_are_both_counted(wh):
    # Uber's FY2018 balance sheet (10-K accession 0001543151-20-000010), before its IPO:
    # liabilities 17,196 + equity -7,385 + redeemable convertible preferred stock 14,177
    # (TemporaryEquityCarryingAmountAttributableToParent) + redeemable noncontrolling
    # interests 0 = 23,988 = total liabilities and equity.
    facts = [f for f in E._facts(wh) if f["ticker"] == "UBER" and f["fiscal_year"] == 2018]
    fam = E.identity_checks(facts, E.load_raw())
    assert fam.groups["liabilities and equity = liabilities + equity"] == [1, 1]


def test_identity_failures_on_the_extract_are_the_known_ones(wh):
    fam = E.identity_checks(E._facts(wh), E.load_raw())
    failed = {(f["identity"], f["ticker"]) for f in fam.failures}
    # Welltower: in the 10-Ks checked, liabilities + equity with noncontrolling
    # interests is 0.5% to 1.4% short of the total (the redeemable noncontrolling
    # interests line is not under one of the three dictionary tags there).
    assert ("liabilities and equity = liabilities + equity", "WELL") in failed
    # Southern Copper FY2016: revenue 5,379.8 - cost of revenue 3,034.1 = 2,345.7, but
    # gross profit is 1,698.6; the gap of 647.1 is exactly its depreciation that year,
    # which its cost of revenue line leaves out.
    scco = [f for f in fam.failures if f["ticker"] == "SCCO" and f["fiscal_year"] == 2016][0]
    assert scco["right"] - scco["left"] == pytest.approx(647.1 * M, abs=1)
    assert all(f["identity"] in E.IDENTITIES[1:3] for f in fam.failures)


# -- ratio family -----------------------------------------------------------
def test_ratios_match_the_raw_facts_and_a_change_is_caught(wh):
    raw = E.load_raw()
    values = E.traced_values(E._facts(wh), raw)
    assert E.ratio_checks(wh, values).failures == []
    values["AAPL"][2024]["revenue"] *= 1.01
    bad = {(f["ticker"], f["fiscal_year"], f["ratio"]) for f in E.ratio_checks(wh, values).failures}
    assert ("AAPL", 2024, "gross_margin") in bad and ("AAPL", 2025, "revenue_growth") in bad


# -- valuation family -------------------------------------------------------
def test_dcf_defaults_on_a_hand_example():
    # Revenue 100 -> 133.1 over three years: (1.331)^(1/3) - 1 = 10% a year.
    # Operating margin 20% each year: (22 + 24.2 + 26.62) / (110 + 121 + 133.1) = 0.20.
    # Tax 5 / pretax 25 = 20%. Reinvestment, rule 1: capex 10 - depreciation 4 = 6 a year,
    # NOPAT = 0.8 x operating income, so 18 / (0.8 x 72.82 = 58.256) = 0.30898.
    years = {2021: {"revenue": 100.0}}
    for y, rev in ((2022, 110.0), (2023, 121.0), (2024, 133.1)):
        years[y] = {"revenue": rev, "operating_income": 0.2 * rev, "income_tax": 5.0,
                    "pretax_income": 25.0, "capex": 10.0, "depreciation": 4.0}
    d = E.raw_defaults(years)
    assert d["revenue_growth"] == pytest.approx(0.10, abs=1e-12)
    assert d["operating_margin"] == pytest.approx(0.20, abs=1e-12)
    assert d["tax_rate"] == pytest.approx(0.20, abs=1e-12)
    assert d["reinvestment_rate"] == pytest.approx(18 / 58.256, abs=1e-12)


def test_wacc_defaults_on_a_hand_example():
    # FY2024: current assets 50 - cash 10 - (current liabilities 30 - short-term debt 5) = 15,
    # FY2023: 45 - 10 - (28 - 5) = 12. Working capital (12 + 15) / (100 + 120) = 27 / 220.
    # Debt 40 + 5 = 45 (FY2023) and 55 + 5 = 60 (FY2024): interest 3 / 52.5 = 5.71%.
    # Book weight 60 / (60 + 90) = 40%; at a $10 close and 21 shares, 60 / (60 + 210) = 22.2%.
    years = {2023: {"revenue": 100.0, "current_assets": 45.0, "cash": 10.0, "current_liabilities": 28.0,
                    "short_term_debt": 5.0, "long_term_debt": 40.0},
             2024: {"revenue": 120.0, "current_assets": 50.0, "cash": 10.0, "current_liabilities": 30.0,
                    "short_term_debt": 5.0, "long_term_debt": 55.0, "interest_expense": 3.0,
                    "equity": 90.0}}
    d = E.raw_defaults(years)
    assert d["working_capital_rate"] == pytest.approx(27 / 220, abs=1e-12)
    assert d["cost_of_debt"] == pytest.approx(3 / 52.5, abs=1e-12)
    assert d["debt_weight"] == pytest.approx(0.40, abs=1e-12)
    assert E.raw_defaults(years, price=10.0, shares=21.0)["debt_weight"] == pytest.approx(60 / 270)
    # No interest expense line: the Treasury yield + 1.5 points, or nothing without a yield.
    del years[2024]["interest_expense"]
    assert E.raw_defaults(years, risk_free=0.04)["cost_of_debt"] == pytest.approx(0.055, abs=1e-15)
    assert E.raw_defaults(years)["cost_of_debt"] is None


def test_raw_beta_matches_the_hand_check_of_coca_cola():
    # tests/test_wacc.py works this one by hand: 0.028425 / 0.119418 = 0.238.
    b = E.raw_beta(config.EXTRACT_DIR / "prices" / "KO.csv", config.EXTRACT_DIR / "prices" / "SPY.csv")
    assert round(b, 3) == 0.238


def test_ten_year_yield_read_from_the_raw_csv():
    # yield_curve_2026.csv, first row: 12/21/2026 ... 10 Yr 5.02
    rate, day = E.raw_ten_year(config.EXTRACT_DIR)
    assert rate == pytest.approx(0.0502, abs=1e-12) and day == "2026-12-21"


def test_valuation_inputs_match_the_raw_files(wh):
    facts = E._facts(wh)
    fam = E.valuation_checks(wh, E.traced_values(facts, E.load_raw()), E.load_raw(),
                             config.EXTRACT_DIR, facts)
    assert fam.failures == []
    # 100 priced companies x 9 snapshot figures (close, its date, the two
    # split factors, market cap, EV, P/E, EV/EBIT, FCF yield)
    assert sum(v[0] for k, v in fam.groups.items()
               if k in ("close", "close_date", "shares_split_factor", "eps_split_factor", "market_cap",
                        "enterprise_value", "pe", "ev_ebit", "fcf_yield")) == 900
    # and a beta for each, recomputed from the raw price files
    assert fam.groups["beta"] == [100, 100]
    # The rate each of the 100 DCFs discounts with is line 2 of
    # treasury/yield_curve_2026.csv (12/21/2026, 10 Yr 5.02), and none is stale.
    assert fam.groups["risk-free rate traced to its Treasury row"] == [100, 100]
    assert fam.groups["risk-free rate stale flag"] == [100, 100]


def test_the_rate_is_traced_to_its_row_and_a_wrong_rate_or_flag_is_caught(wh, monkeypatch):
    assert E.raw_ten_year_row(config.EXTRACT_DIR, "2026-12-21") == (
        "treasury/yield_curve_2026.csv", 2, pytest.approx(0.0502, abs=1e-12))
    assert E.raw_ten_year_row(config.EXTRACT_DIR, "2026-12-26") is None   # a Saturday
    assert E.raw_latest_close_date(config.EXTRACT_DIR) == "2026-12-23"
    assert E.business_days_after("2026-12-21", "2026-12-23") == 2
    # Christmas (Friday 25 December) and New Year's Day (Friday 1 January) are skipped.
    assert E.business_days_after("2026-12-21", "2027-01-07") == 11
    from equity_desk import valuation as val
    real = val.company_inputs

    def off_by_a_basis_point(con, ticker):
        inp = real(con, ticker)
        if ticker == "KO":
            inp.risk_free += 0.0001
        if ticker == "AAPL":
            inp.latest_close_date = "2027-01-07"      # 11 business days: stale
        return inp

    monkeypatch.setattr(val, "company_inputs", off_by_a_basis_point)
    facts = E._facts(wh)
    fam = E.valuation_checks(wh, E.traced_values(facts, E.load_raw()), E.load_raw(),
                             config.EXTRACT_DIR, facts)
    bad = {(f["ticker"], f["input"]) for f in fam.failures}
    assert ("KO", "risk-free rate traced to its Treasury row") in bad
    assert ("AAPL", "risk-free rate stale flag") in bad
    row = next(f for f in fam.failures if f["ticker"] == "KO" and f["input"].startswith("risk-free"))
    assert (row["file"], row["line"]) == ("treasury/yield_curve_2026.csv", 2)


def test_every_stored_price_traces_to_its_raw_file(wh, tmp_path):
    """The price family: 248,999 daily rows of the 100 companies, SPY and QQQ
    over ten years, 102 source URLs, 102 end dates held by the fetch and 41
    split events, all from the raw files. A changed close is caught, and so is
    a row after the end date the manifest records."""
    fam = E.price_checks(wh, config.EXTRACT_DIR)
    assert (fam.checked, fam.passed) == (249_244, 249_244)
    assert fam.groups == {"daily row": [248_999, 248_999], "source": [102, 102],
                          "end date": [102, 102], "split": [41, 41]}
    con = wh.cursor()
    con.execute("CREATE TEMP TABLE prices_copy AS SELECT * FROM raw.prices")
    con.execute("UPDATE prices_copy SET close = close + 0.01 "
                "WHERE symbol = 'NVDA' AND date = DATE '2026-12-23'")

    class Swapped:
        def execute(self, sql, *a):
            return con.execute(sql.replace("raw.prices", "prices_copy"), *a)

    bad = E.price_checks(Swapped(), config.EXTRACT_DIR)
    assert bad.checked - bad.passed == 1
    assert bad.failures == [{"item": "daily row", "symbol": "NVDA", "date": "2026-12-23",
                             "problem": "close"}]

    # A row after Apple's held end date (2026-12-21): not in the raw file, and
    # the series no longer ends where the manifest says.
    con.execute("INSERT INTO prices_copy SELECT * REPLACE (DATE '2026-12-22' AS date) "
                "FROM prices_copy WHERE symbol = 'AAPL' AND date = DATE '2026-12-21'")
    bad = E.price_checks(Swapped(), config.EXTRACT_DIR)
    assert {(f["item"], f["symbol"]) for f in bad.failures} == {
        ("daily row", "NVDA"), ("daily row", "AAPL"), ("end date", "AAPL")}


# -- questions --------------------------------------------------------------
# Values typed from the FY2024 10-Ks (USD millions), the same inputs as
# tests/test_ratios_handchecked.py.
TYPED_FROM_10K = [("AAPL", "revenue", "391,035"), ("AAPL", "net_income", "93,736"),
                  ("MSFT", "capex", "44,477"), ("KO", "revenue", "47,061"),
                  ("JNJ", "operating_cash_flow", "24,266"), ("WMT", "net_income", "15,511"),
                  ("WMT", "equity", "83,861")]


@pytest.mark.parametrize("ticker,concept,printed", TYPED_FROM_10K)
def test_expected_figures_equal_the_10k(wh, ticker, concept, printed):
    v = E.traced_values(E._facts(wh), E.load_raw())[ticker][2024][concept]
    assert E.figure_text(v, "usd") == printed


def test_figure_text():
    assert E.figure_text(-1_234.4 * M, "usd") == "1,234"
    assert E.figure_text(0.46206, "pct") == "46.2%"
    assert E.figure_text(6.11, "usd_per_share") == "6.11"
    assert E.figure_text(15_408.1 * M, "shares") == "15,408"


def test_names_and_possessives():
    assert E.short_name("MICROSOFT CORP") == "Microsoft"
    assert E.short_name("Meta Platforms, Inc.") == "Meta Platforms"
    assert E.short_name("AT&T INC.") == "AT&T"
    assert E.possessive("Apple") == "Apple's"
    assert E.possessive("Synopsys") == "Synopsys'"
    assert E.possessive("Lowe's") == "Lowe's"


def test_committed_questions_are_what_the_generator_writes(wh):
    committed = json.loads(E.QUESTIONS_FILE.read_text())["questions"]
    assert E.generate_questions(wh) == committed


def test_question_set_shape():
    qs = E.load_all_questions()
    # 500 generated (224 of them on the 28 statement lines, 24 on the three bank
    # lines) and the 40 hand-written ones
    assert len(qs) == 540
    assert len({q["id"] for q in qs}) == 540
    labels = {}
    for q in qs:
        labels[q["expect"]] = labels.get(q["expect"], 0) + 1
        assert q["answerable"] == (q["expect"] in ("figure", "passage"))
        if q["expect"] == "figure":
            assert q["value"] and q["ticker"] and q["year"]
        if q["id"].startswith("g-"):
            assert q["source"]
    assert labels == {"figure": 356, "passage": 10, "refuse": 88, "not_found": 86}
    bank = [q for q in qs if q["id"].startswith("g-fig-")
            and any(k in q["id"] for k in ("net_interest_income", "provision_for_credit_losses"))]
    assert len(bank) == 16


# -- gate and frozen scores -------------------------------------------------
def test_gate_flags_a_drop_and_a_smaller_suite():
    frozen = {"scores": {k: 0.9 for k in E.GATED},
              "counts": {"questions": 500, "checks": 100, "company_view_figures": 50,
                         "screener_view_figures": 40, "funds_view_figures": 30}}
    same = json.loads(json.dumps(frozen))
    assert E.gate(same, frozen) == []
    same["scores"]["refusal_accuracy"] = 0.95       # a rise is fine
    assert E.gate(same, frozen) == []
    worse = json.loads(json.dumps(frozen))
    worse["scores"]["faithfulness"] = 0.89
    worse["counts"]["checks"] = 99
    drops = E.gate(worse, frozen)
    assert len(drops) == 2 and drops[0].startswith("faithfulness fell")
    # Fewer Company view figures checked is a drop, even with every one passing.
    fewer = json.loads(json.dumps(frozen))
    fewer["counts"]["company_view_figures"] = 49
    assert E.gate(fewer, frozen) == ["number of company_view_figures fell from 50 to 49"]
    fewer = json.loads(json.dumps(frozen))
    fewer["counts"]["screener_view_figures"] = 39
    assert E.gate(fewer, frozen) == ["number of screener_view_figures fell from 40 to 39"]
    # A count added since the freeze cannot drop.
    older = json.loads(json.dumps(frozen))
    del older["counts"]["screener_view_figures"]
    assert E.gate(frozen, older) == []


def test_frozen_scores_are_produced_by_this_code(wh):
    r = E.run(wh)
    frozen = json.loads(E.SCORES_FILE.read_text())
    # The frozen file also records the command and machine of the --freeze run.
    run = frozen.pop("run")
    assert run["command"] == "python -m equity_desk.evaluation --freeze"
    assert run["machine"]["cores"] >= 1 and run["commit"]
    assert json.loads(json.dumps(E.frozen_view(r), default=str)) == frozen
    assert E.gate(r, frozen) == []
    assert r["questions"]["mode"] == "extractive"


def test_check_command_prints_the_totals_and_exits_1_when_a_score_drops(tmp_path, capsys):
    # The command CI runs, against a copy of the frozen file in which one score
    # (answer accuracy 0.964481, i.e. 353 of 366) has been raised to 1.0, the
    # number of checks to 3,662,016, one more than the suite has, and the number
    # of Company view figures to 1,826,726. All three must be reported as drops
    # and the command must exit 1, which fails the CI step.
    frozen = json.loads(E.SCORES_FILE.read_text())
    assert frozen["counts"] == {"questions": 540, "checks": 3662015, "checks_passed": 3661971,
                                "company_view_figures": 1826725, "screener_view_figures": 615890,
                                "funds_view_figures": 72052}
    frozen["scores"]["answer_accuracy"] = 1.0
    frozen["counts"]["checks"] = 3662016
    frozen["counts"]["company_view_figures"] = 1826726
    raised = tmp_path / "raised.json"
    raised.write_text(json.dumps(frozen))
    with pytest.raises(SystemExit) as e:
        E.main(["--check", "--scores", str(raised)])
    assert e.value.code == 1
    out, err = capsys.readouterr()
    assert "Financial checks: 3,661,971 of 3,662,015 pass (100.00%)" in out
    # 248,999 daily rows + 102 sources + 102 end dates + 41 splits
    assert "  price: 249,244 of 249,244 (100.00%)" in out
    # 2,297 calendar quarters + 31,177 quarterly values + 13 fallback 10-Qs
    assert "  quarter: 33,487 of 33,487 (100.00%)" in out
    assert "  ttm_ratio: 34,455 of 34,455 (100.00%)" in out
    # 2,297 quarter ends x (whether the eight quarters are contiguous + 8 values)
    assert "  ttm_growth: 20,673 of 20,673 (100.00%)" in out
    # 507 company calendar years x 21 columns of mart.fundamentals_calendar
    # (10,647) + 507 x 15 rows of mart.ratios_calendar (7,605)
    assert "  calendar: 18,252 of 18,252 (100.00%)" in out
    # 1,199 company-periods (999 fiscal years, 100 TTM, 100 calendar 2025) x
    # (8 parts + the negative-equity flag)
    assert "  dupont: 10,791 of 10,791 (100.00%)" in out
    # 999 fiscal years x (9 signals, score, count, Z variant, zone, 6 inputs,
    # market value of equity, 5 terms, Z and 2 accrual ratios = 28)
    assert "  quality: 37,962 of 37,962 (100.00%)" in out
    # 999 fiscal years x (7 bars + 4 yields) = 10,989
    assert "  capital_allocation: 10,989 of 10,989 (100.00%)" in out
    # 999 fiscal years x 14 measures (NOPAT, invested capital, ROIC, the
    # WACC's inputs and their dates, WACC, economic profit)
    assert "  economic_profit: 13,986 of 13,986 (100.00%)" in out
    assert "  provision: 165 of 165 (100.00%)" in out
    # 70 figures read from the average balance tables (ten banks, 2019 to
    # 2025) + 4 loans figures from Exhibit 13 balance sheets + 21 10-Ks with
    # none (14 finance filers' latest, seven banks' FY2019) + 10 banks with
    # every year from 2019 a figure or a listed reason
    assert "  table: 105 of 105 (100.00%)" in out
    # 11,753 month ends x (inputs, P/E, EV/EBIT, EV/revenue)
    assert "  multiples_history: 47,012 of 47,012 (100.00%)" in out
    # 120 month ends x 100 companies x 3 multiples + 33,483 holding returns
    # + 4,068 monthly values + 180 differences, drawdowns, turnovers and years
    assert "  screen: 73,731 of 73,731 (100.00%)" in out
    # 100 companies x 2 bases x 2 multiples x 10 measures + 12 fits x 9 statistics
    assert "  warranted: 4,108 of 4,108 (100.00%)" in out
    # every printed figure of the Company view of the 100 companies
    assert "  company_view: 1,826,725 of 1,826,725 (100.00%)" in out
    # every figure of the Screener, its scatter and the Compare tab
    assert "  screener_view: 615,890 of 615,890 (100.00%)" in out
    # 579 instance URLs + 1,461 class rows + 1,461 factors + 579 sums + 15 latest counts
    assert "  cover_classes: 4,095 of 4,095 (100.00%)" in out
    # 778 instance URLs + 27,491 fact rows x (row, counted) + 8,358 parts x
    # (part, share, growth) + 2,088 company-axis-years x (sum, revenue, gap, reason)
    # + 7,042 profit fact rows x (row, counted) + 2,325 lines of segment profit x
    # (line, margin, shares, reconciliation)
    assert "  segments: 112,570 of 112,570 (100.00%)" in out
    # 8,509 Treasury rows + 661 company-year averages x their quarter ends +
    # 2,642 parts x (reason, revenue) + 617 split x (average rate, two effects,
    # sum) + 2,025 not split
    assert "  currency: 18,947 of 18,947 (100.00%)" in out
    # 52,156 FRED rows + 1,333 OECD rows + macro_monthly's 10 currencies x
    # 5 concepts x 144 month ends (7,200) + 414 quarter ends against the Treasury
    assert "  macro: 61,103 of 61,103 (100.00%)" in out
    # 17,579 holdings + 58 reports + 17,425 company weights + 86 month ends of
    # two funds x (ten largest, P/E, margin) + 10,209 company figures + 86 overlaps
    assert "  funds: 45,873 of 45,873 (100.00%)" in out
    # the Funds tab for two funds at 86 month ends, 100 fund cards, the Watchlist's table
    assert "  funds_view: 72,052 of 72,052 (100.00%)" in out
    assert "Questions: 540 (366 answerable)" in out
    assert "answer_accuracy fell from 100.0000% to 96.7213%" in err
    assert "number of checks fell from 3662016 to 3662015" in err
    assert "number of company_view_figures fell from 1826726 to 1826725" in err
    assert "No score below" not in out


def test_readme_and_ci_quote_the_frozen_file_and_the_gate():
    # The README's totals are the frozen file's, and CI runs the gate on push
    # and pull request.
    frozen = json.loads(E.SCORES_FILE.read_text())
    readme = " ".join((config.ROOT / "README.md").read_text(encoding="utf-8").split())
    intro = readme[:readme.index("## ")]
    assert f"{frozen['counts']['checks']:,} checks" in intro
    assert f"{frozen['counts']['questions']} questions" in intro
    for needed in ("results/eval_scores.json", "python -m equity_desk.evaluation --check",
                   ".github/workflows/ci.yml"):
        assert needed in intro
    ci = (config.ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "push:" in ci and "pull_request:" in ci
    assert "run: python -m equity_desk.evaluation --check --out eval-ci.json" in ci


def test_every_revision_row_traces_to_the_raw_files(wh):
    """The revision family rebuilds each mart.revisions row from the raw facts
    and split files; all 31,180 hold. A changed latest value is caught."""
    raw = E.load_raw()
    fam = E.revision_checks(wh, raw, config.EXTRACT_DIR)
    assert (fam.checked, fam.passed) == (31_180, 31_180)
    con = wh.cursor()
    con.execute("CREATE TEMP TABLE rev_copy AS SELECT * FROM mart.revisions")
    con.execute("UPDATE rev_copy SET latest_value = latest_value + 1 "
                "WHERE ticker='MSFT' AND concept='net_income' AND fiscal_year=2017")

    class Swapped:
        def execute(self, sql, *a):
            return con.execute(sql.replace("mart.revisions", "rev_copy"), *a)

    bad = E.revision_checks(Swapped(), raw, config.EXTRACT_DIR)
    assert bad.checked - bad.passed == 1
    assert bad.failures[0]["concept"] == "net_income"
    assert "latest_value: mart 25489000001.0, raw 25489000000.0" in bad.failures[0]["problem"]


@pytest.mark.parametrize("concept,first,latest,filed,want", [
    # Walmart's 3-for-1 split on 2024-02-26 lies between the two filings.
    ("shares_diluted", 2_734e6, 8_202e6, ("2023-03-17", "2025-03-14"), (3.0, "price split check")),
    ("eps_diluted", 11.89, 2.97, ("2019-10-31", "2021-10-29"), (4.0, "whole-number ratio")),
    ("shares_diluted", 8_724e6, 1_091e6, ("2020-02-24", "2022-02-11"), (0.125, "whole-number ratio")),
    ("shares_diluted", 751_800_000, 751.8, ("2022-02-24", "2024-02-22"), None),   # scale error
    ("revenue", 100.0, 300.0, ("2020-01-01", "2022-01-01"), None),               # not per share
])
def test_split_match(concept, first, latest, filed, want):
    splits = [("2024-02-26", 3.0)] if want and want[1] == "price split check" else []
    assert E.split_match(concept, first, latest, *filed, splits) == want
