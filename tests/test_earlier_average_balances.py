"""The banks' 10-Ks for fiscal 2019 to 2022 (data/library/earlier) and the
net interest margin they give back to 2019, checked by hand.

Two earlier years are worked from the printed tables (page numbers from the
10-K as filed; the passages drop page numbers, so they are quoted here):

  JPMorgan 2021, from JPMorgan Chase & Co. 2022 Form 10-K (accession
  0000019617-23-000231), page 295, the continued page of the "Consolidated
  average balance sheets, interest and rates" table split into U.S. and
  non-U.S. operations, headed "2021 | 2020":
      total interest-earning assets row: 3,215,942 | 58,294 | 1.81 |
      2,779,710 | 64,941 | 2.34
      "Net interest income and net yield on interest-earning assets":
      $52,741 | 1.64% | $54,981 | 1.98%   (taxable-equivalent)
  Net interest income as tagged (InterestIncomeExpenseNet, 2021, from the
  2023 10-K, the newest that reports the year): $52,311m. So
      52,311 / 3,215,942 = 1.6266%  -> 1.63%
      52,741 / 3,215,942 = 1.6400%  -> 1.64%, the printed yield;
  the gap is the taxable-equivalent adjustment, 52,741 - 52,311 = 430.

  Wells Fargo 2021, from the Wells Fargo 2022 Annual Report filed as
  Exhibit 13 of its 2022 10-K (accession 0000072971-23-000071), page 8,
  "Table 3: Average Balances, Yields and Rates Paid (Taxable-Equivalent
  Basis)", "2022 | 2021 | 2020":
      "Total interest-earning assets | $1,724,968 | 54,460 | 3.16% |
      $1,762,664 | 40,122 | 2.28% | $1,772,233 | 48,414 | 2.73%"
      "Net interest margin and net interest income on a taxable-equivalent
      basis (3)": $45,386 | 2.63% | $36,206 | 2.05% | $40,450 | 2.28%;
      footnote (3): "taxable-equivalent adjustments of $436 million, $427
      million and $494 million".
  Net interest income as tagged, 2021 (from the 2023 10-K): $35,779m.
      35,779 / 1,762,664 = 2.0298% -> 2.03%
      36,206 / 1,762,664 = 2.0541% -> 2.05%, the printed margin, and
      35,779 + 427 = 36,206.

Both show the rate rise the latest 10-K alone could not: JPMorgan 1.63% in
2021 against 2.68% in 2023, Wells Fargo 2.03% against 3.03%.
"""

import json
import shutil

import pytest

from equity_desk import average_balances as ab
from equity_desk import config, queries
from equity_desk import evaluation as E
from equity_desk import library
from equity_desk.views.trends import margin_figure
from equity_desk import trends as tr
from equity_desk.warehouse import build

from conftest import FIXED_TODAY

M = 1_000_000
EARLIER = config.LIBRARY_DIR / library.EARLIER_DIR
BANKS = ("AXP", "BAC", "BNY", "C", "COF", "GS", "JPM", "MS", "SCHW", "WFC")
STORED = json.loads((config.EXTRACT_DIR / ab.OUT_FILE).read_text())


def passages(name):
    return library.read_passage_file(EARLIER / f"{name}.jsonl.gz")


def lines_of(name):
    _, rows = passages(name)
    return [ln for p in sorted(rows, key=lambda p: p["seq"]) for ln in p["text"].split("\n")]


def nim(wh, ticker, year):
    return wh.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=? "
                      "AND ratio='net_interest_margin'", [ticker, year]).fetchone()[0]


# ------------------------------------------------------------ hand checks
def test_jpmorgan_2021_by_hand_from_page_295(wh):
    name = "JPM_10-K_0000019617-23-000231"
    lines = lines_of(name)
    assert "3,215,942 | 58,294 | 1.81 | 2,779,710 | 64,941 | 2.34" in lines
    assert "$52,741 | 1.64% | $54,981 | 1.98%" in lines
    f = next(f for f in STORED["figures"] if (f["ticker"], f["fiscal_year"]) == ("JPM", 2021))
    assert (f["accession"], f["value"], f["part"]) == ("0000019617-23-000231", 3_215_942 * M,
                                                       "continued page")
    nii = wh.execute("SELECT value FROM staging.fundamentals WHERE ticker='JPM' AND "
                     "fiscal_year=2021 AND concept='net_interest_income'").fetchone()[0]
    assert nii == 52_311 * M
    assert round(nim(wh, "JPM", 2021) * 100, 2) == 1.63
    assert round(52_741 / 3_215_942 * 100, 2) == 1.64           # the printed, FTE yield
    assert 52_741 - 52_311 == 430


def test_wells_fargo_2021_by_hand_from_page_8_of_its_exhibit_13(wh):
    name = "WFC_10-K_0000072971-23-000071_EX-13"
    doc, _ = passages(name)
    assert doc["exhibit"] == "EX-13" and doc["url"].endswith("wfc-20221231_d2.htm")
    lines = lines_of(name)
    assert ("Total interest-earning assets | $1,724,968 | 54,460 | 3.16% | $1,762,664 | 40,122 "
            "| 2.28% | $1,772,233 | 48,414 | 2.73%") in lines
    assert "$45,386 | 2.63% | $36,206 | 2.05% | $40,450 | 2.28%" in lines
    f = next(f for f in STORED["figures"] if (f["ticker"], f["fiscal_year"]) == ("WFC", 2021))
    assert (f["accession"], f["exhibit"], f["value"], f["column"]) == (
        "0000072971-23-000071", "EX-13", 1_762_664 * M, 3)
    nii = wh.execute("SELECT value FROM staging.fundamentals WHERE ticker='WFC' AND "
                     "fiscal_year=2021 AND concept='net_interest_income'").fetchone()[0]
    assert nii == 35_779 * M
    assert round(nim(wh, "WFC", 2021) * 100, 2) == 2.03
    assert round(36_206 / 1_762_664 * 100, 2) == 2.05 and 35_779 + 427 == 36_206


def test_the_rate_rise_is_visible(wh):
    assert round(nim(wh, "JPM", 2021) * 100, 2) == 1.63 and round(nim(wh, "JPM", 2023) * 100, 2) == 2.68
    assert round(nim(wh, "WFC", 2021) * 100, 2) == 2.03 and round(nim(wh, "WFC", 2023) * 100, 2) == 3.03


# ------------------------------------------------------------ coverage
def test_every_bank_has_every_year_2019_to_2025():
    got = {(f["ticker"], f["fiscal_year"]) for f in STORED["figures"]}
    assert got == {(t, y) for t in BANKS for y in range(2019, 2026)}
    assert STORED["missing"] == [] and STORED["first_year"] == 2019


def test_every_stored_nim_is_in_the_marts_and_in_range(wh):
    rows = wh.execute("SELECT ticker, fiscal_year, value FROM mart.ratios WHERE "
                      "ratio='net_interest_margin' AND value IS NOT NULL").fetchall()
    assert {(t, y) for t, y, _ in rows} == {(t, y) for t in BANKS for y in range(2019, 2026)}
    assert all(0 < v < 0.10 for _, _, v in rows)
    rows = {r["ratio"]: r for r in queries.ratios(wh, "BAC", list(range(2018, 2026)))}
    assert rows["net_interest_margin"]["values"][2018] == queries.NOT_AVAILABLE
    assert rows["net_interest_margin"]["values"][2021] == "1.6%"


def test_each_year_comes_from_the_newest_10k_that_prints_it():
    # The latest 10-K gives 2023 to 2025, the FY2022 10-K 2020 to 2022 and the
    # FY2021 10-K 2019; the older 10-Ks' figures for those years are not used.
    for t in BANKS:
        by_year = {f["fiscal_year"]: f["accession"] for f in STORED["figures"] if f["ticker"] == t}
        docs = {d["accession"]: d["fiscal_year"] for d in STORED["documents"] if d["ticker"] == t}
        assert [docs[by_year[y]] for y in range(2019, 2026)] == [2021, 2022, 2022, 2022,
                                                                 2025, 2025, 2025], t
    # Two years an older 10-K printed differently, kept as restated.
    assert [(r["ticker"], r["fiscal_year"], r["value"] / M, r["used_value"] / M)
            for r in STORED["restated"]] == [("C", 2020, 2_026_060, 2_026_076),
                                             ("JPM", 2019, 2_345_491, 2_345_279)]


def test_a_10k_the_rule_cannot_read_is_listed_with_its_reason():
    # The FY2019 10-Ks of seven banks put each cell on a line of its own, so
    # the year header sits more than 80 lines above the total row; their
    # years are printed again by the FY2020 and FY2021 10-Ks.
    failed = sorted((d["ticker"], d["fiscal_year"]) for d in STORED["documents"]
                    if not d["found"] and d["ticker"] in BANKS)
    assert failed == [(t, 2019) for t in ("BAC", "BNY", "C", "COF", "MS", "SCHW", "WFC")]
    assert all(d["reason"] for d in STORED["documents"] if not d["found"])


def test_missing_years_name_the_10ks_that_would_print_them():
    f = ab.Figure("X", 2025, 1.0, "a3", "10-K", "2026-02-01", "2025-12-31", "", "", "", "", "",
                  "", "", 0, "", M)
    outcomes = [ab.Outcome("X", "a1", "", "", False, "no row", "", "2023-02-01", 2022),
                ab.Outcome("X", "a3", "", "", True, "", "", "2026-02-01", 2025)]
    got = ab.missing_years([f], outcomes, first_year=2022)
    # 2022 is printed only by the FY2022 10-K (and the FY2025 one does not
    # reach back three years); 2023 and 2024 only by the FY2025 10-K.
    assert [(m["fiscal_year"], m["reason"]) for m in got] == [
        (2022, "FY2022 10-K a1: no row"),
        (2023, "FY2025 10-K a3: its table does not print 2023"),
        (2024, "FY2025 10-K a3: its table does not print 2024")]


# ------------------------------------------------------------ the rule's two additions
def test_goldman_sachs_rows_printed_over_two_lines():
    # GS's 2021 10-K prints "2021" above "2020 | 2019" and each row's 2021
    # balance on one line, 2020 and 2019 on the next.
    doc, rows = passages("GS_10-K_0001193125-22-052682")
    figures, reason = ab.read_document(doc, rows)
    assert reason == ""
    assert [(f.fiscal_year, f.value / M, f.layout) for f in figures] == [
        (2021, 1_231_504, "balance only"), (2020, 992_281, "balance only"),
        (2019, 874_104, "balance only")]
    assert figures[0].line == "Interest-earning assets\n1,231,504\n992,281 | 874,104"
    assert figures[0].header == "2021\n2020 | 2019"


def test_row_cells_and_headers_on_small_examples():
    lines = ["Average balance", "$ in millions", "2021", "2020 | 2019", "Loans", "5", "4 | 3",
             "Interest-earning assets", "12", "10 | 8 | (b)", "Cash"]
    assert ab.header_above(lines, 7)[1] == [2021, 2020, 2019]
    assert ab.row_cells(lines, 7, strict=True) == ([8, 9], [("12", 12.0, False),
                                                           ("10", 10.0, False), ("8", 8.0, False)])
    # A bare label above a labelled row heads a block (Schwab): no cells.
    block = ["Interest-earning assets", "Cash and cash equivalents | $28,054 | $1,189 | 4.18%"]
    assert ab.row_cells(block, 0, strict=True) == ([], [])
    assert ab.row_cells(block, 0)[0] == [1]          # a total label still reads the next line
    assert ab.numbers_only("10 | 8 | (b)") and ab.numbers_only("— | 4")
    assert not ab.numbers_only("Cash | 4") and not ab.numbers_only("(b)")


def test_the_latest_10ks_read_as_before():
    # Reading the latest 10-Ks alone gives the 30 figures the app had before
    # the earlier 10-Ks were stored.
    every, _ = ab.read_documents(config.LIBRARY_DIR, set(BANKS))
    latest = {d["accession"] for d in STORED["documents"] if d["fiscal_year"] == 2025}
    got = sorted((f.ticker, f.fiscal_year, f.value / M) for f in every if f.accession in latest)
    assert len(got) == 30 and ("JPM", 2023, 3_325_708) in got and ("GS", 2023, 1_436_463) in got


# ------------------------------------------------------------ the stored filings
def test_earlier_10ks_chosen_from_the_submission_pages():
    page = {"accessionNumber": ["a", "b", "c", "d", "e"],
            "filingDate": ["2023-02-21", "2023-05-01", "2022-02-22", "2019-02-26", "2020-02-25"],
            "reportDate": ["2022-12-31", "2022-12-31", "2021-12-31", "2018-12-31", "2020-01-03"],
            "primaryDocument": ["x.htm"] * 5,
            "form": ["10-K", "10-K/A", "10-K", "10-K", "10-K"]}
    got = library.earlier_10ks([page], (2019, 2022))
    # the amendment skipped, 2018 outside the years, a 3 January end is 2019
    assert [(r["fiscal_year"], r["accessionNumber"]) for r in got] == [(2019, "e"), (2021, "c"),
                                                                        (2022, "a")]


def test_the_earlier_folder_holds_what_its_index_lists():
    index = library.read_earlier_index()
    assert index["years"] == [2019, 2022]
    assert sorted({f["ticker"] for f in index["filings"]}) == list(BANKS)
    assert len(index["filings"]) == 40 and index["stats"]["failures"] == []
    files = sorted(p.name for p in EARLIER.glob("*.jsonl.gz"))
    assert files == sorted(d["file"] for f in index["filings"] for d in f["documents"])
    assert sum(name.endswith("_EX-13.jsonl.gz") for name in files) == 8   # WFC and BNY
    for f in index["filings"]:
        assert 2019 <= f["fiscal_year"] <= 2022
        assert f["url"].startswith("https://www.sec.gov/Archives/edgar/data/")
    assert index["stats"]["max_requests_in_any_second"] <= 10


def test_the_earlier_10ks_stay_out_of_search_and_the_library_tab():
    names = {p.name for p in library.passage_files([config.LIBRARY_DIR])}
    assert not any(n in names for n in (p.name for p in EARLIER.glob("*.jsonl.gz")))


# ------------------------------------------------------------ evaluation
def _with(tmp_path, change):
    extract = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, extract)
    path = extract / ab.OUT_FILE
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    return extract


def test_evaluation_refuses_an_older_10k_figure_when_a_newer_one_prints_the_year(tmp_path):
    every, _ = ab.read_documents(config.LIBRARY_DIR, {"BAC"})
    old = next(f for f in every if f.fiscal_year == 2020 and f.accession == "0000070858-21-000023")

    def change(data):
        i = next(k for k, f in enumerate(data["figures"])
                 if (f["ticker"], f["fiscal_year"]) == ("BAC", 2020))
        data["figures"][i] = {**ab.asdict(old)}
    extract = _with(tmp_path, change)
    con = build(":memory:", extract, today=FIXED_TODAY)
    fam, traced, _ = E.table_checks(con, extract)
    con.close()
    problems = {f["problem"] for f in fam.failures}
    assert "a newer stored 10-K prints this year" in problems
    assert 2020 not in traced["BAC"]


def test_evaluation_refuses_a_year_the_10k_does_not_print(tmp_path):
    def change(data):
        i = next(k for k, f in enumerate(data["figures"])
                 if (f["ticker"], f["fiscal_year"]) == ("COF", 2020))
        data["figures"][i]["fiscal_year"] = 2019
        data["figures"] = [f for f in data["figures"]
                           if (f["ticker"], f["fiscal_year"]) != ("COF", 2019)
                           or f["accession"] == "0000927628-23-000117"]
    extract = _with(tmp_path, change)
    con = build(":memory:", extract, today=FIXED_TODAY)
    fam, _, _ = E.table_checks(con, extract)
    con.close()
    assert "the year is not one the 10-K prints (its own or the two before)" in {
        f["problem"] for f in fam.failures}


def test_evaluation_refuses_a_gap_with_no_reason(wh, tmp_path):
    def change(data):
        data["figures"] = [f for f in data["figures"]
                           if (f["ticker"], f["fiscal_year"]) != ("SCHW", 2021)]
    extract = _with(tmp_path, change)
    fam, _, _ = E.table_checks(wh, extract)
    assert [f["problem"] for f in fam.failures] == [
        "years [2021] have no figure and no listed reason, or both"]


# ------------------------------------------------------------ the Trends card
def test_trends_card_draws_the_net_interest_margin_from_2019(wh):
    t = tr.trends(wh, "WFC")
    pts = t.margins["net_interest_margin"]
    assert [p.period for p in pts] == t.periods
    by = {p.period: p for p in pts}
    assert [round(by[f"FY{y}"].value * 100, 2) for y in range(2019, 2026)] == [
        round(nim(wh, "WFC", y) * 100, 2) for y in range(2019, 2026)]
    assert by["FY2018"].value is None and "stored from fiscal 2019" in by["FY2018"].note
    assert "0000072971-23-000071" in by["FY2021"].accession
    if "TTM" in by:
        assert by["TTM"].value is None and "only in the 10-K" in by["TTM"].note
    fig = margin_figure(t, True)
    assert fig.data[-1].name.startswith("Net interest margin")
    assert "net_interest_margin" not in tr.trends(wh, "KO").margins
