"""The provision for credit losses, read by one rule, against the figures the
filers print for fiscal 2025.

The rule (concepts._provision): the total where a filer tags one
(ProvisionForLoanLeaseAndOtherLosses); otherwise the sum of its reported parts,
one tag per kind (loans, unfunded lending commitments, held-to-maturity
securities, other assets), labelled as derived when two or more parts are
added; and not available in a year that lacks a kind the filer reports in
another year.

Printed figures, USD millions, typed by hand from each 10-K (page as printed
on the page, accession of the 10-K):

  JPM   14,212  Consolidated statements of income, page 165,
                accession 0001628280-26-008131. Tagged as a total.
  BAC    5,675  Consolidated Statement of Income, page 91,
                accession 0000070858-26-000157. No total tagged: loans and
                leases 5,595 + unfunded lending commitments 80 (the allowance
                roll-forward in the notes prints both lines: "Provision for
                loan and lease losses 5,595", "Provision for unfunded lending
                commitments 80").
  C     10,178  Consolidated Statement of Income, page 134,
                accession 0000831001-26-000011. Citigroup prints no line for
                this figure: under "Provisions for credit losses and for
                benefits and claims" it lists loans 9,497, HTM debt securities
                12, other assets 467, policyholder benefits and claims 87 and
                unfunded lending commitments 202, total 10,265. The provision
                for credit losses is the four credit lines, 9,497 + 12 + 467 +
                202 = 10,178 = 10,265 - 87. The loans tag alone (9,497), which
                the app read before, left out 681.
  GS    (1,113) Consolidated Statements of Earnings, page 138,
                accession 0000886982-26-000091. Tagged as a total.
  MS       349  Consolidated Income Statement, page 80,
                accession 0000895421-26-000086. Parts: loans 230 + lending
                commitments 119.
  COF   20,655  Consolidated Statements of Income, page 145,
                accession 0000927628-26-000024. Tagged under the loans tag,
                which holds the whole provision.
  AXP    5,256  Consolidated Statements of Income, page 92,
                accession 0000004962-26-000080: "Total provisions for credit
                losses" (Card Member receivables 751 + Card Member loans 4,067
                + other 438), tagged under the loans tag.
  WELL  (9.416) Consolidated Statements of Comprehensive Income (Welltower's
                income statement), page 85, accession 0000766704-26-000010:
                "Provision for loan losses, net (9,416)" in thousands.
  SCHW      15  Not a line of the income statement (Schwab books it inside
                other revenue). Notes, "Changes in the allowance for credit
                losses on bank loans", page 82, accession
                0000316709-26-000009: "Provision for credit losses ... 15".
  BRK-B    385  Not a line of the income statement either. Note 7, Loans and
                finance receivables, allowance reconciliation, page K-83,
                accession 0001193125-26-083899: "Provision for credit losses
                385 298 169". The filing library's text of that table lost its
                numbers in the HTML-to-text step, so only the SEC JSON is
                compared here.
  WFC    3,658  Not checked against a printed page: Wells Fargo's 10-K
  BNY      (32) (0000072971-26-000133) and BNY's (0001390777-26-000033)
                incorporate their financial statements from the annual report
                filed as Exhibit 13, which was not downloaded. Both tag a
                total, compared with the SEC JSON only.

The other 12 of the 24 finance, insurance and real-estate filers (insurers,
exchanges, asset managers, REITs other than Welltower) tag no provision in any
part, so they have none.
"""

from __future__ import annotations

import gzip
import json

import pytest

from equity_desk import config, queries
from equity_desk.concepts import (CITI_OTHER_ASSETS, COMMITMENT_CREDIT_LOSS, LOAN_CREDIT_LOSS,
                                  PROVISION_PARTS, TOTAL_PROVISION, _provision)
from equity_desk.xbrl_instance import parse_inline

M = 1e6
HTM = "DebtSecuritiesHeldToMaturityExcludingAccruedInterestCreditLossExpenseReversal"
LOAN_LOSSES = "ProvisionForLoanLossesExpensed"

# ticker: (10-K accession, printed USD millions, stored tag, derived)
PRINTED = {
    "JPM": ("0001628280-26-008131", 14_212, TOTAL_PROVISION, False),
    "BAC": ("0000070858-26-000157", 5_675, f"derived: {LOAN_CREDIT_LOSS} + {COMMITMENT_CREDIT_LOSS}", True),
    "C": ("0000831001-26-000011", 10_178,
          f"derived: {LOAN_CREDIT_LOSS} + {COMMITMENT_CREDIT_LOSS} + {HTM} + {CITI_OTHER_ASSETS}", True),
    "GS": ("0000886982-26-000091", -1_113, TOTAL_PROVISION, False),
    "MS": ("0000895421-26-000086", 349, f"derived: {LOAN_CREDIT_LOSS} + {COMMITMENT_CREDIT_LOSS}", True),
    "COF": ("0000927628-26-000024", 20_655, LOAN_LOSSES, False),
    "AXP": ("0000004962-26-000080", 5_256, LOAN_LOSSES, False),
    "WELL": ("0000766704-26-000010", -9.416, LOAN_LOSSES, False),
    "SCHW": ("0000316709-26-000009", 15, LOAN_CREDIT_LOSS, False),
    "BRK-B": ("0001193125-26-083899", 385, LOAN_LOSSES, False),
    "WFC": ("0000072971-26-000133", 3_658, TOTAL_PROVISION, False),
    "BNY": ("0001390777-26-000033", -32, TOTAL_PROVISION, False),
}

# Rows of the printed statement or note as the filing library stores them.
PRINTED_ROWS = {
    "JPM": ["Provision for credit losses | 14,212 | 10,678 | 9,320"],
    "BAC": ["Provision for credit losses | 5,675 | 5,821 | 4,394",
            "Provision for loan and lease losses | 5,595 | 5,935",
            "Provision for unfunded lending commitments | 80 | (114)"],
    "C": ["Provision for credit losses on loans | $9,497 | $9,726 | $7,786",
          "Provision (release) for credit losses on HTM debt securities | 12 | 50 | (24)",
          "Provision for credit losses on other assets | 467 | 362 | 1,762",
          "Policyholder benefits and claims | 87 | 90 | 87",
          "Provision (release) for credit losses on unfunded lending commitments | 202 | (119) | (425)",
          "Total provisions for credit losses and for benefits and claims | $10,265 | $10,109 | $9,186"],
    "GS": ["(1,113) | 1,348 | 1,028"],
    "MS": ["Provision for credit losses | 349 | 264 | 532"],
    "COF": ["Provision for credit losses | 20,655 | 11,716 | 10,426"],
    "AXP": ["Card Member receivables | 751 | 774 | 880", "Card Member loans | 4,067 | 4,109 | 3,839",
            "Other | 438 | 302 | 204", "Total provisions for credit losses | 5,256 | 5,185 | 4,923"],
    "WELL": ["Provision for loan losses, net | (9,416) | 10,125 | 9,809"],
    "SCHW": ["Provision for credit losses | 14 | — | 14 | — | 1 | 15"],
}

FINANCE = ("BRK-B", "JPM", "BAC", "UNH", "MS", "GS", "WFC", "AXP", "WELL", "C", "BLK", "SCHW",
           "BX", "IBKR", "PGR", "PLD", "CME", "EQIX", "COF", "MRSH", "ICE", "BNY", "AMT", "SPG")


def stored(wh, ticker, year=2025):
    return wh.execute("SELECT value, tag, derived, accession, source_url FROM staging.fundamentals "
                      "WHERE ticker=? AND concept='provision_for_credit_losses' AND fiscal_year=?",
                      [ticker, year]).fetchone()


def library_lines(ticker: str, accession: str) -> set[str]:
    path = config.ROOT / "data" / "library" / f"{ticker}_10-K_{accession}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        passages = [json.loads(line) for line in fh][1:]
    return {line for p in passages for line in p["text"].split("\n")}


# ------------------------------------------------------------ against the printed figures
@pytest.mark.parametrize("ticker", PRINTED)
def test_fy2025_provision_is_the_printed_figure(wh, ticker):
    accession, printed, tag, derived = PRINTED[ticker]
    value, got_tag, got_derived, got_accession, _ = stored(wh, ticker)
    assert value == pytest.approx(printed * M, abs=0.5)
    assert (got_tag, bool(got_derived), got_accession) == (tag, derived, accession)


@pytest.mark.parametrize("ticker", PRINTED_ROWS)
def test_the_10k_text_prints_these_rows(ticker):
    lines = library_lines(ticker, PRINTED[ticker][0])
    assert set(PRINTED_ROWS[ticker]) <= lines


def test_citigroup_total_is_its_four_credit_lines_without_policyholder_benefits(wh):
    # page 134: 9,497 + 12 + 467 + 202 = 10,178 = 10,265 - 87, and the same
    # for the two comparative years the 10-K prints:
    #   2024: 9,726 + 50 + 362 - 119 = 10,019 = 10,109 - 90
    #   2023: 7,786 - 24 + 1,762 - 425 = 9,099 = 9,186 - 87
    assert 9_497 + 12 + 467 + 202 == 10_265 - 87 == 10_178
    for year, printed in {2025: 10_178, 2024: 10_019, 2023: 9_099}.items():
        value, _, derived, accession, source = stored(wh, "C", year)
        assert value == printed * M and derived and accession == PRINTED["C"][0]
        # The newest input is the other-assets part from the 10-K's inline
        # XBRL, so the figure names that document as its source.
        assert source == ("https://www.sec.gov/Archives/edgar/data/831001/000083100126000011/"
                          "c-20251231.htm")


# Citigroup's earlier 10-Ks, Consolidated Statement of Income, "Provisions for
# credit losses and for benefits and claims", USD millions, typed by hand:
#   FY2022 10-K (0000831001-23-000037), 2022 | 2021 | 2020:
#     loans 4,745 | (3,103) | 15,922; HTM debt securities 33 | (3) | 7;
#     other assets 76 | - | 7; policyholder benefits and claims 94 | 116 | 113;
#     unfunded lending commitments 291 | (788) | 1,446;
#     total 5,239 | (3,778) | 17,495
#   FY2021 10-K (0000831001-22-000036), 2019 column: loans 8,218, HTM -,
#     other assets -, policyholder benefits 73, commitments 92, total 8,383
# The provision for credit losses is the total less policyholder benefits:
#   2022: 4,745 + 33 + 76 + 291 = 5,145 = 5,239 - 94
#   2021: -3,103 - 3 + 0 - 788 = -3,894 = -3,778 - 116
#   2020: 15,922 + 7 + 7 + 1,446 = 17,382 = 17,495 - 113
#   2019: 8,218 + 0 + 0 + 92 = 8,310 = 8,383 - 73
# Each year comes from the newest 10-K that prints it: 2022 from the FY2024
# 10-K, 2021 from FY2023, 2020 from FY2022 and 2019 from FY2021.
CITI_EARLIER = {2022: (5_145, "0000831001-25-000067"), 2021: (-3_894, "0000831001-24-000033"),
                2020: (17_382, "0000831001-23-000037"), 2019: (8_310, "0000831001-22-000036")}


def test_citigroup_2019_to_2022_from_its_earlier_10ks(wh):
    assert 4_745 + 33 + 76 + 291 == 5_239 - 94 == 5_145
    assert -3_103 - 3 + 0 - 788 == -3_778 - 116 == -3_894
    assert 15_922 + 7 + 7 + 1_446 == 17_495 - 113 == 17_382
    assert 8_218 + 0 + 0 + 92 == 8_383 - 73 == 8_310
    for year, (printed, accession) in CITI_EARLIER.items():
        value, tag, derived, got_accession, source = stored(wh, "C", year)
        assert value == printed * M and derived and got_accession == accession
        assert tag.endswith(CITI_OTHER_ASSETS)
        assert source.startswith("https://www.sec.gov/Archives/edgar/data/831001/"
                                 + accession.replace("-", "") + "/")
    # 2016 to 2018 carry a tagged total, so no earlier 10-K is needed for them.
    assert stored(wh, "C", 2018)[1] == TOTAL_PROVISION


def test_citigroup_earlier_10ks_hold_the_printed_other_assets_line():
    # Other assets as printed: 2022 76, 2021 -, 2020 7 (FY2022 10-K); 2019 -
    # (FY2021 10-K). A dash is tagged as zero.
    rows = {}
    for p in sorted((config.EXTRACT_DIR / "sec").glob("xbrl10k_C_*.json")):
        ext = json.loads(p.read_text())
        assert ext["form"] == "10-K" and ext["source_url"].endswith(".htm")
        for r in ext["facts"][CITI_OTHER_ASSETS]["USD"]:
            rows[(ext["accession"], r["end"][:4])] = r["val"]
    assert rows[("0000831001-23-000037", "2022")] == 76 * M
    assert rows[("0000831001-23-000037", "2021")] == 0
    assert rows[("0000831001-23-000037", "2020")] == 7 * M
    assert rows[("0000831001-22-000036", "2019")] == 0
    assert len({a for a, _ in rows}) == 5       # the FY2021 to FY2025 10-Ks


def test_no_earlier_10k_is_read_when_the_years_are_covered():
    from equity_desk.fetch import years_needing_parts
    facts = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_C.json").read_text())
    # Citigroup tags parts but no total from 2019; a total until 2018.
    assert years_needing_parts(facts) == set(range(2019, 2026))
    jpm = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_JPM.json").read_text())
    assert years_needing_parts(jpm) == set()


def test_citigroup_extension_rows_are_the_printed_other_assets_line():
    path = config.EXTRACT_DIR / "sec" / "xbrl10k_C_0000831001-26-000011.json"
    ext = json.loads(path.read_text())
    rows = ext["facts"][CITI_OTHER_ASSETS]["USD"]
    assert {(r["end"], r["val"]) for r in rows} == {
        ("2025-12-31", 467 * M), ("2024-12-31", 362 * M), ("2023-12-31", 1_762 * M)}
    assert ext["source_url"].endswith("/000083100126000011/c-20251231.htm")
    manifest = {f["file"]: f for f in json.loads((config.EXTRACT_DIR / "manifest.json").read_text())["files"]}
    assert manifest["sec/" + path.name]["url"] == ext["source_url"]


@pytest.mark.parametrize("ticker", PRINTED)
def test_the_sec_json_and_extension_file_hold_the_parts(ticker):
    # Recompute the FY2025 figure from the raw rows of the extract by hand.
    accession, printed, tag, _ = PRINTED[ticker]
    facts = json.loads((config.EXTRACT_DIR / "sec" / f"companyfacts_{ticker}.json").read_text())
    gaap = facts["facts"]["us-gaap"]
    for p in sorted((config.EXTRACT_DIR / "sec").glob(f"xbrl10k_{ticker}_*.json")):
        gaap.update({t: {"units": u} for t, u in json.loads(p.read_text())["facts"].items()})

    def val(t):
        rows = [r["val"] for r in gaap.get(t, {}).get("units", {}).get("USD", [])
                if (r.get("start"), r["end"]) == ("2025-01-01", "2025-12-31") and r["accn"] == accession]
        return rows[0] if rows else None

    used = tag.removeprefix("derived: ").split(" + ")
    assert sum(val(t) for t in used) == pytest.approx(printed * M, abs=0.5)


def test_twelve_of_the_24_finance_filers_have_a_provision_and_twelve_none(wh):
    have = {t for (t,) in wh.execute(
        "SELECT DISTINCT ticker FROM staging.fundamentals WHERE concept='provision_for_credit_losses' "
        "AND fiscal_year=2025").fetchall()}
    assert have & set(FINANCE) == set(PRINTED)
    assert len(set(FINANCE) - have) == 12
    sics = dict(wh.execute("SELECT ticker, sic FROM raw.companies").fetchall())
    assert {t for t in sics if 6000 <= int(sics[t]) <= 6799} == set(FINANCE)


# ------------------------------------------------------------ the rule itself
def lookup(values: dict):
    return lambda tag: values.get(tag)


def test_rule_sums_the_parts_and_uses_the_first_tag_of_each_kind():
    v = {LOAN_CREDIT_LOSS: 9_497, LOAN_LOSSES: 9_497, COMMITMENT_CREDIT_LOSS: 202, HTM: 12,
         CITI_OTHER_ASSETS: 467}
    value, used, formula = _provision(lookup(v), frozenset(v))
    assert value == 10_178 and LOAN_LOSSES not in used   # one loans tag, not both
    assert formula == f"{LOAN_CREDIT_LOSS} + {COMMITMENT_CREDIT_LOSS} + {HTM} + {CITI_OTHER_ASSETS}"


def test_rule_refuses_a_year_missing_a_part_reported_in_another_year():
    v = {LOAN_CREDIT_LOSS: 4_745, COMMITMENT_CREDIT_LOSS: 291, HTM: 33}
    assert _provision(lookup(v), frozenset(v) | {CITI_OTHER_ASSETS}) is None
    # never tagged in any year: the sum is complete
    assert _provision(lookup(v), frozenset(v))[0] == 5_069


def test_rule_one_part_alone_and_no_part():
    assert _provision(lookup({LOAN_LOSSES: 20_655}), frozenset({LOAN_LOSSES}))[1] == (LOAN_LOSSES,)
    assert _provision(lookup({}), frozenset()) is None
    assert [k for k, _ in PROVISION_PARTS] == ["loans", "lending commitments", "securities", "other"]


def test_parse_inline_reads_scale_sign_dash_and_skips_dimensions():
    doc = b"""<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
      xmlns:c="http://citigroup.com/20251231" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
      <body><ix:header><ix:resources>
        <xbrli:context id="fy"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000831001</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:context id="py"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000831001</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:context id="seg"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000831001</xbrli:identifier>
          <xbrli:segment><xbrldi:explicitMember dimension="a:B">a:C</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
          <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:context id="other"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000001</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2023-01-01</xbrli:startDate><xbrli:endDate>2023-12-31</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
      </ix:resources></ix:header>
      <p><ix:nonFraction name="c:Part" contextRef="fy" unitRef="usd" scale="6" decimals="-6" format="ixt:num-dot-decimal">1,467</ix:nonFraction>
         <ix:nonFraction name="c:Part" contextRef="fy" unitRef="usd" scale="6" decimals="-6" format="ixt:num-dot-decimal">1,467</ix:nonFraction>
         <ix:nonFraction name="c:Part" contextRef="py" unitRef="usd" scale="6" decimals="-6" sign="-" format="ixt:num-dot-decimal">119</ix:nonFraction>
         <ix:nonFraction name="c:Part" contextRef="seg" unitRef="usd" scale="6" decimals="-6">5</ix:nonFraction>
         <ix:nonFraction name="c:Part" contextRef="other" unitRef="usd" scale="6" decimals="-6">7</ix:nonFraction>
         <ix:nonFraction name="c:Zero" contextRef="fy" unitRef="usd" scale="6" decimals="-6" format="ixt:fixed-zero">&#8212;</ix:nonFraction>
         <ix:nonFraction name="c:Ignored" contextRef="fy" unitRef="usd" scale="6">3</ix:nonFraction></p>
      </body></html>"""
    out = parse_inline(doc, 831001, ("c:Part", "c:Zero"), "0000831001-26-000011", "10-K", "2026-02-20")
    assert sorted((r["end"], r["val"]) for r in out["c:Part"]["USD"]) == [
        ("2024-12-31", -119_000_000), ("2025-12-31", 1_467_000_000)]
    assert out["c:Zero"]["USD"][0]["val"] == 0
    assert "c:Ignored" not in out


# ------------------------------------------------------------ the two bank ratios
def ratio(wh, ticker, name, year=2025):
    return wh.execute("SELECT value, formula FROM mart.ratios WHERE ticker=? AND fiscal_year=? "
                      "AND ratio=?", [ticker, year, name]).fetchone()


def test_citigroup_bank_ratios_by_hand(wh):
    # Loans, net of unearned income, balance sheet page 136: 752,230 (2025)
    # and 694,488 (2024); total assets 2,657,202 and 2,352,945; net interest
    # income, page 134: 59,792.
    #   provision to average loans = 10,178 / ((752,230 + 694,488) / 2)
    #                              = 10,178 / 723,359 = 1.4070%
    #   net interest income to average assets = 59,792 / ((2,657,202 + 2,352,945) / 2)
    #                              = 59,792 / 2,505,073.5 = 2.3868%
    p, formula = ratio(wh, "C", "provision_to_average_loans")
    assert p == pytest.approx(10_178 / ((752_230 + 694_488) / 2), abs=1e-12)
    assert round(p * 100, 4) == 1.4070 and "average(Loans" in formula
    n, formula = ratio(wh, "C", "nii_to_average_assets")
    assert n == pytest.approx(59_792 / ((2_657_202 + 2_352_945) / 2), abs=1e-12)
    assert round(n * 100, 4) == 2.3868 and formula.startswith("InterestIncomeExpenseNet / average(Assets")
    # Citigroup's net interest margin is printed as 2.47% (taxable equivalent,
    # page 104 average balances: interest-earning assets 2,426,751). No filer
    # tags average interest-earning assets, so this ratio divides by all
    # assets and comes out lower, 2.387%; net interest margin, read from that
    # table (tests/test_average_balances.py), is 59,792 / 2,426,751 = 2.464%.
    m, formula = ratio(wh, "C", "net_interest_margin")
    assert m == pytest.approx(59_792 / 2_426_751, abs=1e-12) and m > n
    assert "average balance table" in formula


def test_bank_ratios_stay_empty_outside_finance(wh):
    # Caterpillar tags a credit loss provision and notes receivable, Philip
    # Morris a net interest line, but neither is a lender.
    for ticker in ("CAT", "PM"):
        rows = wh.execute("SELECT count(value) FROM mart.ratios WHERE ticker=? AND ratio IN "
                          "('provision_to_average_loans', 'nii_to_average_assets', "
                          "'net_interest_margin')", [ticker]).fetchone()
        assert rows == (0,)
    names = [r["ratio"] for r in queries.ratios(wh, "AAPL", [2024, 2025, 2026])]
    assert "provision_to_average_loans" not in names
    names = [r["ratio"] for r in queries.ratios(wh, "C", [2023, 2024, 2025])]
    assert names[-3:] == ["provision_to_average_loans", "nii_to_average_assets",
                          "net_interest_margin"]
