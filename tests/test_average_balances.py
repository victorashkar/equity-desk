"""Average interest-earning assets read from the banks' average balance
tables, and the net interest margin on them, checked by hand.

tests/fixtures/average_balance_passages.json holds, for six finance filers,
the passages of their latest 10-K (data/library) from just above the year
header of the average balance table to its total interest-earning assets row,
cut unchanged, and four passages of Wells Fargo's 10-K, whose Items 7 and 8
point to the Annual Report exhibit instead of printing the MD&A.

Printed figures, USD millions, typed by hand from each 10-K:

  JPM  "Consolidated average balance sheets, interest and rates", 2025 table:
       Total interest-earning assets | 3,834,359 | 193,766 | 5.05
       "Net interest income and net yield on interest-earning assets |
       $95,868 | 2.50" (taxable-equivalent; reported net interest income
       95,443, so the adjustment is 95,868 - 95,443 = 425).
  BAC  "Table 8 | Average Balances and Interest Rates - FTE Basis":
       Total earning assets | 3,024,272 | ... | 2,898,868 | ... | 2,753,600
       "Net interest income/yield on earning assets (5)":
       $60,705 | 2.01% | $56,679 | 1.95% | $57,498 | 2.08%; footnote (5):
       "FTE adjustments of $609 million, $619 million and $567 million".
  C    "Average Balances and Interest Rates—Assets", columns by measure:
       Total interest-earning assets | $2,426,751 | $2,262,513 | $2,235,278 | ...
       "In 2025, Citi's net interest margin increased to 2.47% on a taxable
       equivalent basis, compared to 2.40% in 2024"; footnote (1): "TEGU of
       $106 million, $94 million and $101 million".
  COF  "Table 1: Average Balances, Net Interest Income and Net Interest Margin":
       Total interest-earning assets | 546,685 | ... | 453,481 | ... | 441,238
       "Net interest margin | 7.84 | 6.88 | 6.63".
  AXP  average balance table (A-1), label and cells on two lines:
       Total interest-earning assets (e) / $206,348 | ... | $186,461 | ... | $161,933
       "Net interest income and net average yield on interest-earning
       assets(d) / $17,364 | 8.4% | $15,543 | 8.3% | $13,134 | 8.1%".
  SCHW "Total interest-earning assets | 424,233 | ... | 425,417 | ... | 471,065";
       "Net interest margin increased to 2.74% in 2025, from 2.12% in 2024";
       "Net yield on interest-earning assets | 2.74% | 2.12% | 1.98%".

Net interest income (InterestIncomeExpenseNet, the stored XBRL figure):
JPM 95,443; BAC 60,096 / 56,060 / 56,931; C 59,792 / 54,095 / 54,900;
COF 42,878 / 31,208 / 29,241; AXP 17,364 / 15,543 / 13,134;
SCHW 11,750 / 9,144 / 9,427 (2025 / 2024 / 2023).
"""

import json

import pytest

from equity_desk import average_balances as ab
from equity_desk import config, queries
from equity_desk import evaluation as E

M = 1_000_000
FIXTURE = json.loads((config.ROOT / "tests" / "fixtures" / "average_balance_passages.json").read_text())

# {ticker: {year: average interest-earning assets, USD millions, as printed}}
PRINTED_ASSETS = {
    "JPM": {2025: 3_834_359},
    "BAC": {2025: 3_024_272, 2024: 2_898_868, 2023: 2_753_600},
    "C": {2025: 2_426_751, 2024: 2_262_513, 2023: 2_235_278},
    "COF": {2025: 546_685, 2024: 453_481, 2023: 441_238},
    "AXP": {2025: 206_348, 2024: 186_461, 2023: 161_933},
    "SCHW": {2025: 424_233, 2024: 425_417, 2023: 471_065},
}
NII = {
    "JPM": {2025: 95_443},
    "BAC": {2025: 60_096, 2024: 56_060, 2023: 56_931},
    "C": {2025: 59_792, 2024: 54_095, 2023: 54_900},
    "COF": {2025: 42_878, 2024: 31_208, 2023: 29_241},
    "AXP": {2025: 17_364, 2024: 15_543, 2023: 13_134},
    "SCHW": {2025: 11_750, 2024: 9_144, 2023: 9_427},
}
# The margin each 10-K prints, in percent, with the taxable-equivalent
# adjustment it states (USD millions; 0 where the printed margin is on
# reported net interest income) and the decimals it prints.
PRINTED_MARGIN = {
    ("JPM", 2025): (2.50, 425, 2),
    ("BAC", 2025): (2.01, 609, 2), ("BAC", 2024): (1.95, 619, 2), ("BAC", 2023): (2.08, 567, 2),
    ("C", 2025): (2.47, 106, 2), ("C", 2024): (2.40, 94, 2),
    ("COF", 2025): (7.84, 0, 2), ("COF", 2024): (6.88, 0, 2), ("COF", 2023): (6.63, 0, 2),
    ("AXP", 2025): (8.4, 0, 1), ("AXP", 2024): (8.3, 0, 1), ("AXP", 2023): (8.1, 0, 1),
}
SCHWAB_PRINTED = {2025: 2.74, 2024: 2.12, 2023: 1.98}


def read(ticker):
    return ab.read_document(FIXTURE[ticker]["document"], FIXTURE[ticker]["passages"])


# ------------------------------------------------------------ the parser
@pytest.mark.parametrize("ticker", PRINTED_ASSETS)
def test_parser_reads_the_printed_total_from_the_committed_passages(ticker):
    figures, reason = read(ticker)
    assert reason == ""
    assert {f.fiscal_year: f.value for f in figures} == {
        y: v * M for y, v in PRINTED_ASSETS[ticker].items()}
    doc = FIXTURE[ticker]["document"]
    for f in figures:
        # every figure names its filing and the passage holding the row
        assert (f.accession, f.form, f.url) == (doc["accession"], "10-K", doc["url"])
        assert f.passage_id in {p["passage_id"] for p in FIXTURE[ticker]["passages"]}
        assert f.unit == M and f.printed.replace("$", "").replace(",", "") == str(
            PRINTED_ASSETS[ticker][f.fiscal_year])


def test_layouts_by_year_and_by_measure():
    # Citigroup prints every year's balance, then every year's interest, then
    # every rate; the others print balance, interest and yield year by year.
    assert {f.layout for f in read("C")[0]} == {"by measure"}
    assert [f.column for f in read("C")[0]] == [0, 1, 2]
    for t in ("BAC", "COF", "AXP", "SCHW"):
        assert [f.column for f in read(t)[0]] == [0, 3, 6]
        assert {f.layout for f in read(t)[0]} == {"by year"}
    # JPMorgan prints one table per year: only 2025 is read from it.
    assert [(f.fiscal_year, f.column) for f in read("JPM")[0]] == [(2025, 0)]


def test_label_on_its_own_line_and_stacked_years():
    # American Express prints the label, then the cells on the next line, and
    # its three years on three lines above the table.
    f = read("AXP")[0][0]
    assert f.line.startswith("Total interest-earning assets (e) | $206,348 | $25,598 | 12.4%")
    assert f.header.split("\n") == ["2025", "2024", "2023"]


def test_schwab_first_total_row_is_read():
    # Schwab prints the total twice, the second time with securities lending
    # revenue added to the interest column; the balance is the same.
    f = read("SCHW")[0][0]
    assert f.line == "Total interest-earning assets | 424,233 | 14,843 | 3.47% | 425,417 | 15,071 | 3.51% | 471,065 | 15,565 | 3.28%"


def test_bank_without_the_table_is_not_available():
    figures, reason = read("WFC")
    assert figures == [] and reason.startswith("no row labelled")
    # Its Item 7 points elsewhere, which is why.
    text = " ".join(p["text"] for p in FIXTURE["WFC"]["passages"])
    assert "Information in response to this Item 7 can be found in the 2025 Annual Report" in text


def test_cells_labels_and_headers():
    assert ab.cell_value("$2,426,751") == (2_426_751, False)
    assert ab.cell_value("(25,000)") == (-25_000, False)
    assert ab.cell_value("5.89%") == (5.89, True)
    assert ab.cell_value("—") is None and ab.cell_value("Loans") is None
    assert ab.label_of("Total interest-earning assets (e)") == "total interest-earning assets"
    assert ab.label_of("Total earning assets | 3,024,272") == "total earning assets"
    # not totals: JPMorgan's excluding-Markets average, Citigroup's ratio line
    assert ab.label_of("Average interest-earning assets excluding Markets | $2,471,185") not in ab.TOTAL_LABELS
    assert ab.label_of("As a percentage of average interest-earning assets | 0.05%") not in ab.TOTAL_LABELS
    assert ab.year_cells("(Dollars in millions) | 2025 | 2024 | 2023") == [2025, 2024, 2023]
    assert ab.year_cells("In millions of dollars | 2025 | 2024 | 2023 | 2025 | 2024 | 2023") == [
        2025, 2024, 2023, 2025, 2024, 2023]
    assert ab.year_cells("Year ended December 31,") is None


def test_shapes_that_do_not_fit_are_refused():
    cells = [("1", 1.0, False)] * 4
    assert ab.balances([2025, 2024], cells) is None             # 4 cells for 2 years
    assert ab.balances([2025], [("1", 1.0, False)] * 3) == ("by year", {2025: 0})
    by_measure = ab.balances([2025, 2024, 2025, 2024], cells)
    assert by_measure == ("by measure", {2025: 0, 2024: 1})


def test_a_table_for_another_year_is_not_read():
    doc = {**FIXTURE["COF"]["document"], "report_date": "2026-12-31"}
    figures, reason = ab.read_document(doc, FIXTURE["COF"]["passages"])
    assert figures == [] and "no year header" in reason


# ------------------------------------------------------------ the margin
def test_margins_match_the_printed_figures_by_hand():
    """Net interest margin = net interest income / average interest-earning
    assets, on reported net interest income (the XBRL figure). Put on the
    basis each bank prints (adding the taxable-equivalent adjustment it
    states; rounding where it prints one decimal), every margin of the five
    banks is within 0.02 points of the printed one:

      JPM 2025  95,443 / 3,834,359 = 2.489%; + 425: 95,868 / 3,834,359 = 2.500%  (2.50)
      BAC 2025  60,096 / 3,024,272 = 1.987%; + 609: 60,705 / 3,024,272 = 2.007%  (2.01)
      BAC 2024  56,060 / 2,898,868 = 1.934%; + 619: 1.955%                        (1.95)
      BAC 2023  56,931 / 2,753,600 = 2.068%; + 567: 2.088%                        (2.08)
      C   2025  59,792 / 2,426,751 = 2.464%; + 106: 2.468%                        (2.47)
      C   2024  54,095 / 2,262,513 = 2.391%; +  94: 2.395%                        (2.40)
      COF 2025  42,878 /   546,685 = 7.843%                                       (7.84)
      COF 2024  31,208 /   453,481 = 6.882%                                       (6.88)
      COF 2023  29,241 /   441,238 = 6.627%                                       (6.63)
      AXP 2025  17,364 /   206,348 = 8.415% -> 8.4                                (8.4)
      AXP 2024  15,543 /   186,461 = 8.336% -> 8.3                                (8.3)
      AXP 2023  13,134 /   161,933 = 8.111% -> 8.1                                (8.1)

    On reported net interest income, as the app shows it, Bank of America's
    2025 margin is 0.023 points under the printed 2.01%, all of it the
    taxable-equivalent adjustment; the others are within 0.02 as shown.
    Citigroup prints no margin for 2023 in this 10-K, so that year is not
    compared."""
    for (t, y), (printed, fte, decimals) in PRINTED_MARGIN.items():
        ours = NII[t][y] / PRINTED_ASSETS[t][y] * 100
        on_printed_basis = round((NII[t][y] + fte) / PRINTED_ASSETS[t][y] * 100, 2 if decimals == 2 else 1)
        assert abs(on_printed_basis - printed) <= 0.02 + 1e-9, (t, y, on_printed_basis, printed)
        gap = abs(ours - printed)
        if (t, y) == ("BAC", 2025):
            assert gap == pytest.approx(0.023, abs=0.001)
            assert fte / PRINTED_ASSETS[t][y] * 100 == pytest.approx(0.020, abs=0.001)
        elif decimals == 2:
            assert gap <= 0.02, (t, y, ours, printed)
        else:
            assert round(ours, 1) == printed


def test_schwab_is_off_by_three_hundredths_and_why():
    # Schwab: 11,750 / 424,233 = 2.770% against 2.74% printed; 9,144 /
    # 425,417 = 2.149% against 2.12%; 9,427 / 471,065 = 2.001% against 1.98%.
    # Its footnote (4) says the average balances are month-end averages,
    # while its printed yields do not divide the printed columns either:
    # 14,843 / 424,233 = 3.499% against 3.47% printed. The app shows the
    # margin on the printed balance and says so (README, Limitations).
    for y, printed in SCHWAB_PRINTED.items():
        ours = NII["SCHW"][y] / PRINTED_ASSETS["SCHW"][y] * 100
        assert 0.02 < ours - printed < 0.035
    assert 14_843 / 424_233 * 100 == pytest.approx(3.499, abs=0.001)


def test_warehouse_margin_is_nii_over_the_table_figure(wh):
    rows = dict(((t, y), v) for t, y, v in wh.execute(
        "SELECT ticker, fiscal_year, value FROM mart.ratios WHERE ratio='net_interest_margin' "
        "AND value IS NOT NULL").fetchall())
    expected = {(t, y): NII[t][y] / PRINTED_ASSETS[t][y] for t in NII for y in NII[t]}
    assert rows.keys() == expected.keys()
    for k, v in expected.items():
        assert rows[k] == pytest.approx(v, abs=1e-12)
    # Citigroup 2025: 2.46% next to 2.39% on average total assets
    nim, nii_assets = (wh.execute("SELECT value FROM mart.ratios WHERE ticker='C' AND "
                                  "fiscal_year=2025 AND ratio=?", [r]).fetchone()[0]
                       for r in ("net_interest_margin", "nii_to_average_assets"))
    assert (round(nim * 100, 2), round(nii_assets * 100, 2)) == (2.46, 2.39)


def test_not_available_where_no_table_was_read(wh):
    # Wells Fargo prints its MD&A in an exhibit; Goldman Sachs labels its row
    # "Interest-earning assets"; an industrial company is not a lender.
    for t in ("WFC", "GS", "AAPL"):
        v = wh.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=2025 AND "
                       "ratio='net_interest_margin'", [t]).fetchone()[0]
        assert v is None
    rows = {r["ratio"]: r for r in queries.ratios(wh, "WFC", [2023, 2024, 2025])}
    assert rows["net_interest_margin"]["values"][2025] == queries.NOT_AVAILABLE
    assert rows["nii_to_average_assets"]["values"][2025] != queries.NOT_AVAILABLE


def test_stored_figure_keeps_its_source(wh):
    row = wh.execute("SELECT average_interest_earning_assets, source_kind, accession, section, "
                     "passage_id, line FROM staging.stg_average_balances WHERE ticker='C' "
                     "AND fiscal_year=2025").fetchone()
    assert row[0] == 2_426_751 * M and row[1] == "read from the average balance table"
    assert row[2] == "0000831001-26-000011" and row[4].startswith("0000831001-26-000011:")
    assert row[5].startswith("Total interest-earning assets | $2,426,751")


# ------------------------------------------------------------ the evaluation
def test_evaluation_traces_every_figure_to_its_passage(wh):
    fam, traced = E.table_checks(wh)
    stored = json.loads((config.EXTRACT_DIR / ab.OUT_FILE).read_text())
    assert fam.failures == []
    # 16 figures of six filers, and 18 finance filers' 10-Ks with none
    assert len(stored["figures"]) == 16 and sum(not d["found"] for d in stored["documents"]) == 18
    assert fam.checked == 16 + 18
    assert {t: sorted(v) for t, v in traced.items()} == {
        t: sorted(PRINTED_ASSETS[t]) for t in PRINTED_ASSETS}


def test_evaluation_catches_a_changed_figure(wh, tmp_path):
    import shutil
    extract = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, extract)
    path = extract / ab.OUT_FILE
    data = json.loads(path.read_text())
    data["figures"][0]["column"] = 1           # point at the interest column
    path.write_text(json.dumps(data))
    fam, traced = E.table_checks(wh, extract)
    assert [f["problem"] for f in fam.failures] == ["the cell read again does not give the value"]
    t, y = data["figures"][0]["ticker"], data["figures"][0]["fiscal_year"]
    assert y not in traced.get(t, {})


def test_committed_file_is_what_the_parser_writes(tmp_path):
    figures, outcomes = ab.read_library()
    out = ab.write(figures, outcomes, tmp_path / ab.OUT_FILE)
    assert out == json.loads((config.EXTRACT_DIR / ab.OUT_FILE).read_text())
