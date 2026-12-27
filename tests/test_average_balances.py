"""Average interest-earning assets read from the banks' average balance
tables, and the net interest margin on them, checked by hand.

tests/fixtures/average_balance_passages.json holds, for eight finance filers,
the passages of their latest 10-K (data/library) from just above the year
header of the average balance table to its total interest-earning assets row,
cut unchanged, and four passages of Wells Fargo's 10-K, whose Items 7 and 8
point to the Annual Report exhibit instead of printing the MD&A. "WFC-EX-13"
and "BNY-EX-13" hold passages of the Exhibit 13 of the same 10-Ks
(data/library/*_EX-13.jsonl.gz), cut the same way: the average balance
table to its total row, the printed margin, and the consolidated balance
sheet from its heading to the loans line.

Printed figures, USD millions, typed by hand from each 10-K:

  JPM  "Consolidated average balance sheets, interest and rates", 2025 table:
       Total interest-earning assets | 3,834,359 | 193,766 | 5.05
       "Net interest income and net yield on interest-earning assets |
       $95,868 | 2.50" (taxable-equivalent; reported net interest income
       95,443, so the adjustment is 95,868 - 95,443 = 425).
       2024 and 2023 are on the "(Table continued from previous page)" pages,
       "2024 | 2023", the same rows without labels. In the U.S. and non-U.S.
       table (read by rule 9) the 14th row is the total:
       3,537,567 | 194,410 | 5.50 | 3,325,708 | 171,068 | 5.14
       (the consolidated table's continued page prints the same two numbers);
       net yield "$93,060 | 2.63% | $89,747 | 2.70%". The reconciliation in
       the MD&A: "Net interest income | 95,443 | 425 | 95,868 | 92,583 | 477
       | 93,060 | 89,267 | 480 | 89,747" (reported, adjustment, FTE).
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
  WFC  Exhibit 13, "Table 4: Average Balances, Yields and Rates Paid
       (Taxable-Equivalent Basis)":
       Total interest-earning assets | $1,812,031 | ... | $1,756,195 | ... | $1,727,287
       "Net interest margin and net interest income on a taxable-equivalent
       basis (3) / $47,787 | 2.64% | $48,016 | 2.73% | $52,795 | 3.06%";
       footnote (3): "taxable-equivalent adjustments of $303 million, $340
       million, and $420 million". Consolidated Balance Sheet: "Loans
       (includes assets pledged as collateral of $1,161 and $461) / 986,167 |
       912,745".
  BNY  Exhibit 13.1, "Average balances and interest rates | 2025 | 2024":
       Total interest-earning assets (c) / $373,096 | ... | $353,744 | ...
       "Net interest margin – GAAP | 1.33% | 1.22%" (on net interest income
       - GAAP, $4,944 and $4,312). 2023 is in a second table of its own,
       "Average balances and interest rates | 2023" (read by rule 8):
       Total interest-earning assets (c) / $348,160 | $20,650 | 5.93%;
       "Net interest income – GAAP | $4,345", "Net interest margin – GAAP |
       1.25%".
       Consolidated Balance Sheet: "Loans | 80,615 | 71,570".

  GS   "Statistical Disclosures", three tables one under another (average
       balance, interest, average rate), each "$ in millions | 2025 | 2024 |
       2023"; the total row is labelled without "Total":
       Average Balance: Interest-earning assets | 1,662,383 | 1,572,252 | 1,436,463
       Interest:        Interest-earning assets | $80,373 | $81,397 | $68,515
       "Net interest income | $13,559 | $8,056 | $6,351";
       "Net yield on interest-earning assets | 0.82% | 0.51% | 0.44%".
  MS   "Average Balances and Interest Rates and Net Interest Income",
       "2025 | 2024", balance, interest and rate per year; the asset half is
       headed "Interest earning assets" and closed by a bare "Total" row:
       Total | $997,371 | $59,063 | 5.9% | $904,583 | $54,135 | 6.0%
       (the liabilities' "Total | $978,521 | $49,017 | 5.0% | ..." follows);
       "Net interest income and net interest rate spread | $10,046 | 0.9% |
       $8,611 | 0.9%". It prints a spread (5.9% - 5.0%), not a margin. 2023
       is in a second table of its own, headed "2023" (read by rule 8):
       Total | $883,888 | $45,849 | 5.2%, liabilities' Total | $860,556 |
       $37,619 | 4.4%, "Net interest income and net interest rate spread |
       $8,230 | 0.8%".

Net interest income (InterestIncomeExpenseNet, the stored XBRL figure):
JPM 95,443 / 92,583 / 89,267; BAC 60,096 / 56,060 / 56,931; C 59,792 / 54,095 / 54,900;
COF 42,878 / 31,208 / 29,241; AXP 17,364 / 15,543 / 13,134;
SCHW 11,750 / 9,144 / 9,427; WFC 47,484 / 47,676 / 52,375; BNY 4,944 / 4,312 / 4,345;
GS 13,559 / 8,056 / 6,351; MS 10,046 / 8,611 / 8,230 (2025 / 2024 / 2023).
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
    "JPM": {2025: 3_834_359, 2024: 3_537_567, 2023: 3_325_708},
    "BAC": {2025: 3_024_272, 2024: 2_898_868, 2023: 2_753_600},
    "C": {2025: 2_426_751, 2024: 2_262_513, 2023: 2_235_278},
    "COF": {2025: 546_685, 2024: 453_481, 2023: 441_238},
    "AXP": {2025: 206_348, 2024: 186_461, 2023: 161_933},
    "SCHW": {2025: 424_233, 2024: 425_417, 2023: 471_065},
    "WFC": {2025: 1_812_031, 2024: 1_756_195, 2023: 1_727_287},
    "BNY": {2025: 373_096, 2024: 353_744, 2023: 348_160},
    "GS": {2025: 1_662_383, 2024: 1_572_252, 2023: 1_436_463},
    "MS": {2025: 997_371, 2024: 904_583, 2023: 883_888},
}
# The two banks whose table is in Exhibit 13 of the 10-K, and the fixture key
# holding the exhibit's passages.
EXHIBIT = {"WFC": "WFC-EX-13", "BNY": "BNY-EX-13"}
NII = {
    "JPM": {2025: 95_443, 2024: 92_583, 2023: 89_267},
    "BAC": {2025: 60_096, 2024: 56_060, 2023: 56_931},
    "C": {2025: 59_792, 2024: 54_095, 2023: 54_900},
    "COF": {2025: 42_878, 2024: 31_208, 2023: 29_241},
    "AXP": {2025: 17_364, 2024: 15_543, 2023: 13_134},
    "SCHW": {2025: 11_750, 2024: 9_144, 2023: 9_427},
    "WFC": {2025: 47_484, 2024: 47_676, 2023: 52_375},
    "BNY": {2025: 4_944, 2024: 4_312, 2023: 4_345},
    "GS": {2025: 13_559, 2024: 8_056, 2023: 6_351},
    "MS": {2025: 10_046, 2024: 8_611, 2023: 8_230},
}
# The margin each 10-K prints, in percent, with the taxable-equivalent
# adjustment it states (USD millions; 0 where the printed margin is on
# reported net interest income) and the decimals it prints.
PRINTED_MARGIN = {
    ("JPM", 2025): (2.50, 425, 2), ("JPM", 2024): (2.63, 477, 2), ("JPM", 2023): (2.70, 480, 2),
    ("BAC", 2025): (2.01, 609, 2), ("BAC", 2024): (1.95, 619, 2), ("BAC", 2023): (2.08, 567, 2),
    ("C", 2025): (2.47, 106, 2), ("C", 2024): (2.40, 94, 2),
    ("COF", 2025): (7.84, 0, 2), ("COF", 2024): (6.88, 0, 2), ("COF", 2023): (6.63, 0, 2),
    ("AXP", 2025): (8.4, 0, 1), ("AXP", 2024): (8.3, 0, 1), ("AXP", 2023): (8.1, 0, 1),
    ("WFC", 2025): (2.64, 303, 2), ("WFC", 2024): (2.73, 340, 2), ("WFC", 2023): (3.06, 420, 2),
    ("BNY", 2025): (1.33, 0, 2), ("BNY", 2024): (1.22, 0, 2), ("BNY", 2023): (1.25, 0, 2),
    ("GS", 2025): (0.82, 0, 2), ("GS", 2024): (0.51, 0, 2), ("GS", 2023): (0.44, 0, 2),
}
# Where the margin on reported net interest income is more than 0.02 points
# from the printed taxable-equivalent one: the gap, and the part of it that is
# the stated adjustment (adjustment / average interest-earning assets).
TE_GAPS = {("BAC", 2025): (0.023, 0.020), ("WFC", 2023): (0.028, 0.024)}
SCHWAB_PRINTED = {2025: 2.74, 2024: 2.12, 2023: 1.98}


def read(ticker):
    key = EXHIBIT.get(ticker, ticker)
    return ab.read_document(FIXTURE[key]["document"], FIXTURE[key]["passages"])


# ------------------------------------------------------------ the parser
@pytest.mark.parametrize("ticker", PRINTED_ASSETS)
def test_parser_reads_the_printed_total_from_the_committed_passages(ticker):
    figures, reason = read(ticker)
    assert reason == ""
    assert {f.fiscal_year: f.value for f in figures} == {
        y: v * M for y, v in PRINTED_ASSETS[ticker].items()}
    key = EXHIBIT.get(ticker, ticker)
    doc = FIXTURE[key]["document"]
    for f in figures:
        # every figure names its filing and the passage holding the row
        assert (f.accession, f.form, f.url) == (doc["accession"], "10-K", doc["url"])
        assert f.exhibit == ("EX-13" if ticker in EXHIBIT else "")
        assert f.passage_id in {p["passage_id"] for p in FIXTURE[key]["passages"]}
        assert f.unit == M and f.printed.replace("$", "").replace(",", "") == str(
            PRINTED_ASSETS[ticker][f.fiscal_year])


def test_layouts_by_year_and_by_measure():
    # Citigroup prints every year's balance, then every year's interest, then
    # every rate; the others print balance, interest and yield year by year.
    assert {f.layout for f in read("C")[0]} == {"by measure"}
    assert [f.column for f in read("C")[0]] == [0, 1, 2]
    for t in ("BAC", "COF", "AXP", "SCHW", "WFC"):
        assert [f.column for f in read(t)[0]] == [0, 3, 6]
        assert {f.layout for f in read(t)[0]} == {"by year"}
    # BNY prints 2025 and 2024 side by side, 2023 in a table of its own (rule 8).
    assert [(f.fiscal_year, f.column, f.part) for f in read("BNY")[0]] == [
        (2025, 0, "first table"), (2024, 3, "first table"), (2023, 0, "table of its own")]
    # JPMorgan prints 2025 on one page and 2024 and 2023 on the continued page (rule 9).
    assert [(f.fiscal_year, f.column, f.part) for f in read("JPM")[0]] == [
        (2025, 0, "first table"), (2024, 0, "continued page"), (2023, 3, "continued page")]
    # Goldman Sachs prints the balances alone, one cell per year; Morgan
    # Stanley 2025 and 2024 year by year, 2023 in a table of its own (rule 8).
    assert [(f.fiscal_year, f.column, f.layout) for f in read("GS")[0]] == [
        (2025, 0, "balance only"), (2024, 1, "balance only"), (2023, 2, "balance only")]
    assert [(f.fiscal_year, f.column, f.layout) for f in read("MS")[0]] == [
        (2025, 0, "by year"), (2024, 3, "by year"), (2023, 0, "by year")]
    assert {f.part for f in read("C")[0] + read("GS")[0] + read("WFC")[0]} == {"first table"}


def test_goldman_sachs_total_labelled_interest_earning_assets():
    # The row is the first "Interest-earning assets" line with cells, in the
    # table whose heading two lines above the year header reads "Average
    # Balance for the"; the loans line above it is not the total.
    f = read("GS")[0][0]
    assert f.line == "Interest-earning assets | 1,662,383 | 1,572,252 | 1,436,463"
    assert f.header == "$ in millions | 2025 | 2024 | 2023"
    assert f.passage_id == "0000886982-26-000091:1391" and f.section == "8"
    # By hand: the rows above it add up to it. 2025: deposits with banks
    # 166,971 + collateralized agreements 362,747 + trading assets 561,903 +
    # investments 198,600 + loans 212,516 + other interest-earning assets
    # 159,646 = 1,662,383.
    assert 166_971 + 362_747 + 561_903 + 198_600 + 212_516 + 159_646 == 1_662_383
    # The interest table below has the same label and shape ($80,373 is
    # interest, not a balance). Without the balance table it is not read,
    # because no "average balance" heading stands just above its header.
    rest = [p for p in FIXTURE["GS"]["passages"] if p["seq"] >= 1393]
    assert any("Interest-earning assets | $80,373 | $81,397 | $68,515" in p["text"] for p in rest)
    figures, reason = ab.read_document(FIXTURE["GS"]["document"], rest)
    assert figures == [] and reason.startswith("a total interest-earning assets row was found")


def test_morgan_stanley_total_under_its_heading():
    # The bare "Total" closing the block headed "Interest earning assets" is
    # the assets' total; the liabilities' "Total" below it is not read.
    f = read("MS")[0][0]
    assert f.line == "Total | $997,371 | $59,063 | 5.9% | $904,583 | $54,135 | 6.0%"
    assert f.header == "2025 | 2024" and f.section == "full"
    # By hand, 2025: cash 54,637 + 45,666, investment securities 162,840,
    # loans 257,513, resale agreements 72,438 + 41,126, securities borrowed
    # 120,273 + 18,854, trading assets net 114,215 + 24,088, customer
    # receivables and other 66,830 + 18,891 = 997,371; and the printed yield
    # is the interest over it: 59,063 / 997,371 = 5.92% (5.9% printed).
    assert (54_637 + 45_666 + 162_840 + 257_513 + 72_438 + 41_126 + 120_273 + 18_854
            + 114_215 + 24_088 + 66_830 + 18_891) == 997_371
    assert round(59_063 / 997_371 * 100, 1) == 5.9
    lines = [ln for p in FIXTURE["MS"]["passages"] for ln in p["text"].split("\n")]
    liab = lines.index("Total | $978,521 | $49,017 | 5.0% | $892,979 | $45,524 | 5.1%")
    assert ab.is_total_row(lines, lines.index(f.line)) and not ab.is_total_row(lines, liab)
    # The heading itself, with no cells, is not a row.
    assert not ab.is_total_row(lines, lines.index("Interest earning assets"))


def _lines(key):
    return [ln for p in sorted(FIXTURE[key]["passages"], key=lambda p: p["seq"])
            for ln in p["text"].split("\n")]


def test_jpmorgan_earlier_years_from_the_continued_page():
    # Rule 9. 2024 and 2023 are on the page after "(Table continued from
    # previous page)", headed "2024 | 2023", whose rows carry no labels.
    f24, f23 = read("JPM")[0][1:]
    assert f24.line == f23.line == "3,537,567 | 194,410 | 5.50 | 3,325,708 | 171,068 | 5.14"
    assert f24.header == "2024 | 2023" and f24.passage_id == "0001628280-26-008131:1461"
    assert (f24.printed, f23.printed) == ("3,537,567", "3,325,708")
    # By hand, the U.S. and non-U.S. table's continued page: the 13 rows above
    # the total (deposits with banks, resale agreements, securities borrowed,
    # trading debt, investment securities and loans, each U.S. then non-U.S.,
    # and all other interest-earning assets) add up to it.
    assert (284_913 + 205_292 + 193_210 + 165_987 + 150_251 + 59_493 + 309_568 + 146_461
            + 567_784 + 43_457 + 1_211_978 + 110_447 + 88_726) == 3_537_567
    assert (296_784 + 202_612 + 155_304 + 161_855 + 133_805 + 59_423 + 248_541 + 128_387
            + 568_505 + 36_295 + 1_137_162 + 110_914 + 86_121) == 3_325_708
    # The printed yield is the interest over it: 194,410 / 3,537,567 = 5.496%
    # (5.50 printed); 171,068 / 3,325,708 = 5.144% (5.14).
    assert round(194_410 / 3_537_567 * 100, 2) == 5.50 and round(171_068 / 3_325_708 * 100, 2) == 5.14
    lines = _lines("JPM")
    # The consolidated table's continued page prints the same total as its
    # 14th line with numbers, and its net yield row the printed margins.
    assert lines.count(f24.line) == 2
    assert "$93,060 | 2.63% | $89,747 | 2.70%" in lines
    assert "Net interest income | 95,443 | 425 | 95,868 | 92,583 | 477 | 93,060 | 89,267 | 480 | 89,747" in lines


def test_rule_9_refuses_split_rows_and_a_total_that_is_not_the_sum():
    lines = _lines("JPM")
    tables, _ = ab._tables(lines)
    consolidated, by_office = (t for t in tables if max(t.years) == 2025)
    # The consolidated table prints its loans' rate on a line of its own
    # ("Loans | 1,400,048 | 94,056", then "6.72"): not one row per line.
    assert "Loans | 1,400,048 | 94,056" in lines[consolidated.start:consolidated.row]
    assert ab._continued_page(lines, consolidated) is None
    got = ab._continued_page(lines, by_office)
    assert got is not None and got.years == [2024, 2023] and got.cols == {2024: 0, 2023: 3}
    # A row of the continued page changed by 10,000: the total is no longer
    # the sum of the rows above it, so only 2025 is read.
    k = lines.index("$284,913 | $15,157 | 5.32% | $296,784 | $15,348 | 5.17%")
    broken = lines[:k] + ["$294,913 | $15,157 | 5.32% | $296,784 | $15,348 | 5.17%"] + lines[k + 1:]
    assert ab._continued_page(broken, ab._tables(broken)[0][1]) is None
    passages = [{**FIXTURE["JPM"]["passages"][0], "seq": 0, "text": "\n".join(broken)}]
    assert [f.fiscal_year for f in ab.read_document(FIXTURE["JPM"]["document"], passages)[0]] == [2025]
    # Without the "(Table continued from previous page)" line nothing is continued.
    plain = [ln for ln in lines if ln != "(Table continued from previous page)"]
    assert ab._continued_page(plain, ab._tables(plain)[0][1]) is None


def test_bny_and_morgan_stanley_2023_from_a_table_of_its_own():
    # Rule 8: the table below the first one, headed with the year before.
    b = read("BNY")[0][2]
    assert b.line == "Total interest-earning assets (c) | $348,160 | $20,650 | 5.93%"
    assert b.header == "Average balances and interest rates | 2023"
    assert b.passage_id == "0001390777-26-000033:EX-13:35" and b.exhibit == "EX-13"
    # By hand: central bank deposits 103,904 + deposits with banks 13,620 +
    # resale agreements 26,077 + total loans 64,096 + total securities
    # 140,463 = 348,160; 20,650 / 348,160 = 5.93%.
    assert 103_904 + 13_620 + 26_077 + 64_096 + 140_463 == 348_160
    assert round(20_650 / 348_160 * 100, 2) == 5.93
    bny = _lines("BNY-EX-13")
    assert "Net interest income – GAAP | $4,345" in bny and "Net interest margin – GAAP | 1.25%" in bny
    assert "$373,096 | $353,744 | $348,160 | 5% | 2%" in bny   # the three-year summary agrees
    m = read("MS")[0][2]
    assert m.line == "Total | $883,888 | $45,849 | 5.2%" and m.header == "2023"
    assert m.passage_id == "0000895421-26-000086:936"
    # By hand: cash 56,920 + 48,373, investment securities 153,307, loans
    # 215,628, resale agreements 47,604 + 61,766, securities borrowed 115,279
    # + 18,514, trading assets net 93,409 + 12,788, customer receivables and
    # other 45,815 + 14,485 = 883,888; 45,849 / 883,888 = 5.19% (5.2% printed).
    assert (56_920 + 48_373 + 153_307 + 215_628 + 47_604 + 61_766 + 115_279 + 18_514
            + 93_409 + 12_788 + 45_815 + 14_485) == 883_888
    assert round(45_849 / 883_888 * 100, 1) == 5.2


def test_rule_8_reads_only_the_year_just_before():
    # BNY's second table relabelled 2022: 2023 is missing, so it adds nothing.
    passages = [{**p, "text": p["text"].replace("Average balances and interest rates | 2023",
                                                "Average balances and interest rates | 2022")}
                for p in FIXTURE["BNY-EX-13"]["passages"]]
    got = ab.read_document(FIXTURE["BNY-EX-13"]["document"], passages)[0]
    assert [f.fiscal_year for f in got] == [2025, 2024]
    # Morgan Stanley's rate and volume tables and its deposits table below
    # are not read: three figures only, the liabilities' totals never.
    assert [f.value / M for f in read("MS")[0]] == [997_371, 904_583, 883_888]


def test_a_total_with_an_unrecognised_label_reads_not_available():
    # The same Goldman Sachs and Morgan Stanley passages with the total rows
    # relabelled (for Goldman Sachs those of the balance, interest and rate
    # tables): neither "Earning assets" nor a "Total" without an
    # interest-earning assets heading above it is read.
    for t, old, new in (("GS", "\nInterest-earning assets | ", "\nEarning assets | "),
                        ("MS", "\nInterest earning assets\n", "\nAssets\n")):
        passages = [{**p, "text": p["text"].replace(old, new)} for p in FIXTURE[t]["passages"]]
        assert sum(old in p["text"] for p in FIXTURE[t]["passages"]) >= 1
        figures, reason = ab.read_document(FIXTURE[t]["document"], passages)
        assert figures == [] and reason.startswith("no row labelled"), (t, reason)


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


def test_wells_fargo_10k_document_has_no_table_its_exhibit_has():
    figures, reason = ab.read_document(FIXTURE["WFC"]["document"], FIXTURE["WFC"]["passages"])
    assert figures == [] and reason.startswith("no row labelled")
    # Its Item 7 points to the Annual Report, filed as Exhibit 13 of the same 10-K.
    text = " ".join(p["text"] for p in FIXTURE["WFC"]["passages"])
    assert "Information in response to this Item 7 can be found in the 2025 Annual Report" in text
    ex = FIXTURE["WFC-EX-13"]["document"]
    assert (ex["accession"], ex["exhibit"]) == (FIXTURE["WFC"]["document"]["accession"], "EX-13")
    f = read("WFC")[0][0]
    assert f.line.startswith("Total interest-earning assets | $1,812,031 | 87,617 | 4.84%")
    assert f.section_label == "Exhibit 13 (Annual Report)"
    assert f.passage_id.startswith("0000072971-26-000133:EX-13:")
    # BNY: the label stands alone and the cells follow, as for American Express
    b = read("BNY")[0][0]
    assert b.line == "Total interest-earning assets (c) | $373,096 | $25,627 | 6.87% | $353,744 | $25,609 | 7.24%"
    assert b.header == "Average balances and interest rates | 2025 | 2024"


def test_printed_margins_are_in_the_committed_exhibit_passages():
    wfc = " ".join(p["text"] for p in FIXTURE["WFC-EX-13"]["passages"])
    assert "$47,787 | 2.64% | $48,016 | 2.73% | $52,795 | 3.06%" in wfc
    assert "taxable-equivalent adjustments of $303 million, $340 million, and $420 million" in wfc
    bny = " ".join(p["text"] for p in FIXTURE["BNY-EX-13"]["passages"])
    assert "Net interest margin – GAAP | 1.33% | 1.22%" in bny
    assert "Net interest income – GAAP | $4,944 | $4,312" in bny


# ------------------------------------------------------------ loans from Exhibit 13
PRINTED_LOANS = {"WFC": {2025: 986_167, 2024: 912_745}, "BNY": {2025: 80_615, 2024: 71_570}}


@pytest.mark.parametrize("ticker", PRINTED_LOANS)
def test_loans_are_read_from_the_exhibit_balance_sheet(ticker):
    fx = FIXTURE[EXHIBIT[ticker]]
    got = ab.read_balance_sheet_loans(fx["document"], fx["passages"])
    assert {f.fiscal_year: f.value for f in got} == {y: v * M for y, v in PRINTED_LOANS[ticker].items()}
    assert {f.layout for f in got} == {"balance sheet"} and [f.column for f in got] == [0, 1]
    assert all(f.exhibit == "EX-13" and f.header.startswith("Consolidated Balance Sheet") for f in got)


def test_contents_page_and_other_lines_are_not_the_loans_line():
    doc = FIXTURE["WFC-EX-13"]["document"]
    # The contents page names the balance sheet, but no "Assets" line follows.
    toc = [{"seq": 0, "passage_id": "x:0", "section": "EX-13", "section_label": "Exhibit 13",
            "text": "Consolidated Balance Sheet\n24 | Other Comprehensive Income\nLoans | 1 | 2"}]
    assert ab.read_balance_sheet_loans(doc, toc) == []
    # "Net loans" and "Loans held for sale" are not the loans line.
    sheet = [{"seq": 0, "passage_id": "x:0", "section": "EX-13", "section_label": "Exhibit 13",
              "text": "Consolidated Balance Sheet\n(in millions) | 2025 | 2024\nAssets\n"
                      "Loans held for sale | 5 | 6\nNet loans | 7 | 8\nTotal assets | 9 | 10\n"
                      "Loans | 1 | 2"}]
    assert ab.read_balance_sheet_loans(doc, sheet) == []


def test_bny_printed_loans_equal_its_tagged_loans(wh):
    # BNY tags its loans total, so the tagged figure is used; the printed one
    # is the same number, a check that the rule reads the right line.
    tagged = dict(wh.execute("SELECT fiscal_year, value FROM staging.fundamentals WHERE "
                             "ticker='BNY' AND concept='loans' AND fiscal_year >= 2024").fetchall())
    assert tagged == {y: v * M for y, v in PRINTED_LOANS["BNY"].items()}


def test_wells_fargo_provision_to_average_loans_uses_the_printed_loans(wh):
    # Wells Fargo has tagged no loans total since fiscal 2022 (NotesReceivableGross
    # up to 2021), so its 2025 provision to average loans divides by the two
    # balance sheet figures of its Exhibit 13:
    # 3,658 / ((986,167 + 912,745) / 2) = 3,658 / 949,456 = 0.385%.
    # 2024 needs the 2023 balance, which this 10-K does not print: not available.
    assert wh.execute("SELECT max(fiscal_year) FROM staging.fundamentals WHERE ticker='WFC' "
                      "AND concept='loans'").fetchone()[0] == 2021
    got = dict(wh.execute("SELECT fiscal_year, value FROM mart.ratios WHERE ticker='WFC' AND "
                          "ratio='provision_to_average_loans' AND fiscal_year >= 2024").fetchall())
    assert got[2025] == pytest.approx(3_658 / 949_456, abs=1e-12)
    assert round(got[2025] * 100, 3) == 0.385 and got[2024] is None
    rows = {r.concept: r for r in queries.statement(wh, "WFC", "balance", [2024, 2025])}
    assert rows["loans"].values == {2024: "$912,745m", 2025: "$986,167m"}
    assert rows["loans"].sources[2025] == ("printed in the EX-13 balance sheet ('Loans' line), "
                                           "0000072971-26-000133")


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
      JPM 2024  92,583 / 3,537,567 = 2.617%; + 477: 93,060 / 3,537,567 = 2.631%  (2.63)
      JPM 2023  89,267 / 3,325,708 = 2.684%; + 480: 89,747 / 3,325,708 = 2.699%  (2.70)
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
      WFC 2025  47,484 / 1,812,031 = 2.620%; + 303: 47,787 / 1,812,031 = 2.637%  (2.64)
      WFC 2024  47,676 / 1,756,195 = 2.715%; + 340: 48,016 / 1,756,195 = 2.734%  (2.73)
      WFC 2023  52,375 / 1,727,287 = 3.032%; + 420: 52,795 / 1,727,287 = 3.057%  (3.06)
      BNY 2025   4,944 /   373,096 = 1.325%                                       (1.33)
      BNY 2024   4,312 /   353,744 = 1.219%                                       (1.22)
      BNY 2023   4,345 /   348,160 = 1.248%                                       (1.25)
      GS  2025  13,559 / 1,662,383 = 0.816%                                       (0.82)
      GS  2024   8,056 / 1,572,252 = 0.512%                                       (0.51)
      GS  2023   6,351 / 1,436,463 = 0.442%                                       (0.44)

    On reported net interest income, as the app shows it, Bank of America's
    2025 margin is 0.023 points under the printed 2.01% and Wells Fargo's
    2023 margin 0.028 under the printed 3.06%, almost all of each the stated
    taxable-equivalent adjustment (609 / 3,024,272 = 0.020 points; 420 /
    1,727,287 = 0.024 points); the others are within 0.02 as shown. BNY
    prints its margin on GAAP net interest income, so no adjustment is added,
    and so does Goldman Sachs ("Net yield on interest-earning assets").
    Citigroup prints no margin for 2023 in this 10-K, so that year is not
    compared."""
    for (t, y), (printed, fte, decimals) in PRINTED_MARGIN.items():
        ours = NII[t][y] / PRINTED_ASSETS[t][y] * 100
        on_printed_basis = round((NII[t][y] + fte) / PRINTED_ASSETS[t][y] * 100, 2 if decimals == 2 else 1)
        assert abs(on_printed_basis - printed) <= 0.02 + 1e-9, (t, y, on_printed_basis, printed)
        gap = abs(ours - printed)
        if (t, y) in TE_GAPS:
            want_gap, want_te = TE_GAPS[(t, y)]
            assert gap == pytest.approx(want_gap, abs=0.001)
            assert fte / PRINTED_ASSETS[t][y] * 100 == pytest.approx(want_te, abs=0.001)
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


def test_morgan_stanley_margin_by_hand():
    # Morgan Stanley prints no margin, only the net interest rate spread
    # (yield on assets minus rate on liabilities): 5.9% - 5.0% = 0.9% in 2025,
    # 6.0% - 5.1% = 0.9% in 2024, 5.2% - 4.4% = 0.8% in 2023. Its table's
    # net interest income is the stored XBRL figure, so the margin is on the
    # same basis as the table:
    #   2025  10,046 / 997,371 = 1.007%
    #   2024   8,611 / 904,583 = 0.952%
    #   2023   8,230 / 883,888 = 0.931%
    # The margin is above the spread because the interest-earning assets
    # (997,371) exceed the interest-bearing liabilities (978,521). The table's
    # net interest income is its interest income less interest expense:
    # 59,063 - 49,017 = 10,046, 54,135 - 45,524 = 8,611 and, in the 2023
    # table, 45,849 - 37,619 = 8,230.
    text = " ".join(p["text"] for p in FIXTURE["MS"]["passages"])
    assert "Net interest income and net interest rate spread | $10,046 | 0.9% | $8,611 | 0.9%" in text
    assert "Net interest income and net interest rate spread | $8,230 | 0.8%" in text
    assert "Total | $860,556 | $37,619 | 4.4%" in text
    assert 59_063 - 49_017 == NII["MS"][2025] and 54_135 - 45_524 == NII["MS"][2024]
    assert 45_849 - 37_619 == NII["MS"][2023]
    assert round(NII["MS"][2025] / PRINTED_ASSETS["MS"][2025] * 100, 3) == 1.007
    assert round(NII["MS"][2024] / PRINTED_ASSETS["MS"][2024] * 100, 3) == 0.952
    assert round(NII["MS"][2023] / PRINTED_ASSETS["MS"][2023] * 100, 3) == 0.931
    gs = " ".join(p["text"] for p in FIXTURE["GS"]["passages"])
    assert "Net interest income | $13,559 | $8,056 | $6,351" in gs
    assert "Net yield on interest-earning assets | 0.82% | 0.51% | 0.44%" in gs


def test_warehouse_margin_is_nii_over_the_table_figure(wh):
    rows = dict(((t, y), v) for t, y, v in wh.execute(
        "SELECT ticker, fiscal_year, value FROM mart.ratios WHERE ratio='net_interest_margin' "
        "AND value IS NOT NULL").fetchall())
    expected = {(t, y): NII[t][y] / PRINTED_ASSETS[t][y] for t in NII for y in NII[t]}
    # 2023 to 2025 here; 2019 to 2022 come from the earlier 10-Ks
    # (tests/test_earlier_average_balances.py)
    assert {k for k in rows if k[1] >= 2023} == expected.keys()
    assert {k for k in rows if k[1] < 2023} == {(t, y) for t in NII for y in range(2019, 2023)}
    for k, v in expected.items():
        assert rows[k] == pytest.approx(v, abs=1e-12)
    # Citigroup 2025: 2.46% next to 2.39% on average total assets
    nim, nii_assets = (wh.execute("SELECT value FROM mart.ratios WHERE ticker='C' AND "
                                  "fiscal_year=2025 AND ratio=?", [r]).fetchone()[0]
                       for r in ("net_interest_margin", "nii_to_average_assets"))
    assert (round(nim * 100, 2), round(nii_assets * 100, 2)) == (2.46, 2.39)


def test_not_available_where_no_table_was_read(wh):
    # Interactive Brokers prints no total interest-earning assets row; an
    # industrial company is not a lender.
    for t in ("IBKR", "AAPL"):
        v = wh.execute("SELECT value FROM mart.ratios WHERE ticker=? AND fiscal_year=2025 AND "
                       "ratio='net_interest_margin'", [t]).fetchone()[0]
        assert v is None
    rows = {r["ratio"]: r for r in queries.ratios(wh, "IBKR", [2023, 2024, 2025])}
    assert rows["net_interest_margin"]["values"][2025] == queries.NOT_AVAILABLE
    assert rows["nii_to_average_assets"]["values"][2025] != queries.NOT_AVAILABLE
    # Morgan Stanley's 2023, in a table of its own, is read (rule 8).
    rows = {r["ratio"]: r for r in queries.ratios(wh, "MS", [2023, 2024, 2025])}
    assert [rows["net_interest_margin"]["values"][y] for y in (2023, 2024, 2025)] == [
        "0.9%", "1.0%", "1.0%"]
    rows = {r["ratio"]: r for r in queries.ratios(wh, "GS", [2023, 2024, 2025])}
    assert [rows["net_interest_margin"]["values"][y] for y in (2023, 2024, 2025)] == [
        "0.4%", "0.5%", "0.8%"]
    # BNY's 2023 (a table of its own) and JPMorgan's 2024 and 2023 (a
    # continued page) are read; 2022 comes from their FY2022 10-Ks, stored
    # in data/library/earlier (tests/test_earlier_average_balances.py).
    rows = {r["ratio"]: r for r in queries.ratios(wh, "BNY", [2022, 2023, 2024, 2025])}
    assert [rows["net_interest_margin"]["values"][y] for y in (2022, 2023, 2024, 2025)] == [
        "1.0%", "1.2%", "1.2%", "1.3%"]
    rows = {r["ratio"]: r for r in queries.ratios(wh, "JPM", [2022, 2023, 2024, 2025])}
    assert [rows["net_interest_margin"]["values"][y] for y in (2022, 2023, 2024, 2025)] == [
        "2.0%", "2.7%", "2.6%", "2.5%"]
    rows = {r["ratio"]: r for r in queries.ratios(wh, "WFC", [2023, 2024, 2025])}
    assert [rows["net_interest_margin"]["values"][y] for y in (2023, 2024, 2025)] == [
        "3.0%", "2.7%", "2.6%"]


def test_stored_figure_keeps_its_source(wh):
    row = wh.execute("SELECT average_interest_earning_assets, source_kind, accession, section, "
                     "passage_id, line FROM staging.stg_average_balances WHERE ticker='C' "
                     "AND fiscal_year=2025").fetchone()
    assert row[0] == 2_426_751 * M and row[1] == "read from the average balance table"
    assert row[2] == "0000831001-26-000011" and row[4].startswith("0000831001-26-000011:")
    assert row[5].startswith("Total interest-earning assets | $2,426,751")


# ------------------------------------------------------------ the evaluation
def test_evaluation_traces_every_figure_to_its_passage(wh):
    fam, traced, loans = E.table_checks(wh)
    stored = json.loads((config.EXTRACT_DIR / ab.OUT_FILE).read_text())
    assert fam.failures == []
    # 70 figures, 2019 to 2025 for each of ten filers (Wells Fargo's and
    # BNY's from Exhibit 13; 2019 to 2022 from the earlier 10-Ks), 4 loans
    # figures from the two latest exhibits' balance sheets, 21 10-Ks with
    # none (14 finance filers' latest, Progressive's read in its 10-K and its
    # exhibit, and seven banks' FY2019 10-Ks), and one check per bank that
    # every year from 2019 has a figure or a listed reason
    assert len(stored["figures"]) == 70 and sum(not d["found"] for d in stored["documents"]) == 21
    assert len(stored["loans"]) == 4
    assert fam.checked == 70 + 4 + 21 + 10
    assert {t: sorted(v) for t, v in traced.items()} == {
        t: list(range(2019, 2026)) for t in PRINTED_ASSETS}
    assert all(traced[t][y] == v * M for t, by in PRINTED_ASSETS.items() for y, v in by.items())
    assert loans == {t: {y: v * M for y, v in by.items()} for t, by in PRINTED_LOANS.items()}
    assert {f["exhibit"] for f in stored["figures"] if f["ticker"] in EXHIBIT} == {"EX-13"}
    # per company [checked, passed]: seven margins' figures, two loans'
    # figures, the unread FY2019 10-K and the every-year check for Wells
    # Fargo and for BNY, all figures traced to an Exhibit 13 passage
    assert fam.groups["WFC"] == [11, 11] and fam.groups["BNY"] == [11, 11]
    # Goldman Sachs's, Morgan Stanley's and JPMorgan's latest figures traced
    # to their 10-K passages: Morgan Stanley's 2023 to its own table,
    # JPMorgan's 2024 and 2023 to the continued page
    assert fam.groups["GS"] == [8, 8] and fam.groups["MS"] == [9, 9] and fam.groups["JPM"] == [8, 8]
    latest = [f for f in stored["figures"] if f["fiscal_year"] >= 2023]
    assert {f["passage_id"] for f in latest if f["ticker"] in ("GS", "MS", "JPM")} == {
        "0000886982-26-000091:1391", "0000895421-26-000086:932", "0000895421-26-000086:936",
        "0001628280-26-008131:1452", "0001628280-26-008131:1461"}
    assert {f["passage_id"] for f in latest if f["ticker"] == "BNY"} == {
        "0001390777-26-000033:EX-13:30", "0001390777-26-000033:EX-13:35"}


def test_evaluation_catches_an_exhibit_figure_pointed_at_the_10k(wh, tmp_path):
    import shutil
    extract = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, extract)
    path = extract / ab.OUT_FILE
    data = json.loads(path.read_text())
    i = next(k for k, f in enumerate(data["figures"]) if f["ticker"] == "WFC")
    data["figures"][i]["exhibit"] = ""         # claim the row is in the 10-K's own document
    path.write_text(json.dumps(data))
    fam, traced, _ = E.table_checks(wh, extract)
    assert [f["problem"] for f in fam.failures] == ["passage not found in the committed library"]


def test_evaluation_catches_a_changed_figure(wh, tmp_path):
    import shutil
    extract = tmp_path / "extract"
    shutil.copytree(config.EXTRACT_DIR, extract)
    path = extract / ab.OUT_FILE
    data = json.loads(path.read_text())
    data["figures"][0]["column"] = 1           # point at the interest column
    path.write_text(json.dumps(data))
    fam, traced, _ = E.table_checks(wh, extract)
    assert [f["problem"] for f in fam.failures] == ["the cell read again does not give the value"]
    t, y = data["figures"][0]["ticker"], data["figures"][0]["fiscal_year"]
    assert y not in traced.get(t, {})


def test_committed_file_is_what_the_parser_writes(tmp_path):
    every, outcomes = ab.read_documents()
    figures, restated = ab.newest_per_year(every)
    assert figures == ab.read_library()[0]
    out = ab.write(figures, outcomes, tmp_path / ab.OUT_FILE, ab.read_exhibit_loans(), restated)
    assert out == json.loads((config.EXTRACT_DIR / ab.OUT_FILE).read_text())
