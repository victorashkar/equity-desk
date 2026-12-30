"""mart.revisions: each reported figure's first and latest value, checked
against the README's count, two 10-Ks by hand, and the split rule's edge cases."""

from pathlib import Path

import pytest

from equity_desk import queries
from equity_desk.xbrl_normalise import summarise_extract

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def rev(wh, ticker, concept, year) -> dict:
    cur = wh.execute("SELECT * FROM mart.revisions WHERE ticker=? AND concept=? AND fiscal_year=?",
                     [ticker, concept, year])
    return dict(zip([d[0] for d in cur.description], cur.fetchone()))


def test_counts_reproduce_the_readme_and_the_python_summary(wh):
    """The mart is written in SQL; xbrl_normalise.tag_and_revision_summary counts
    the same thing in Python. Both must agree figure by figure, and the README
    quotes the count."""
    c = queries.revision_counts(wh)
    s = summarise_extract(ROOT / "data" / "extract" / "sec")
    assert (c["figures"], c["revised"], c["companies"]) == (
        s["concept_years_checked"], s["concept_years_revised"], s["companies_with_revisions"])
    assert (c["figures"], c["revised"], c["companies"]) == (31_180, 2_045, 94)   # 30,482 and 2,002 before interest income, 28,151 and 1,888 before acquisitions, net debt issued, shares issued and the change in cash, 26,038 and 1,776 before receivables, inventory and payables, 25,054 and 1,729 before retained earnings, 24,140 and 1,692 before net PP&E, 23,235 and 1,653 before stock-based compensation, 20,279 and 1,577 before the six bridge lines
    assert f"{c['revised']:,} of {c['figures']:,}" in README
    assert c["stock_split"] + c["other"] == c["revised"]
    sql = {(t, k, y, fv, fa, lv, la) for t, k, y, fv, fa, lv, la in wh.execute(
        "SELECT ticker, concept, fiscal_year, first_value, first_accession, latest_value, "
        "latest_accession FROM mart.revisions WHERE revised").fetchall()}
    py = {(r["ticker"], r["concept"], r["fiscal_year"], r["first_value"], r["first_accession"],
           r["latest_value"], r["latest_accession"]) for r in s["revisions"]}
    assert sql == py


def test_microsoft_fy2017_net_income_restated_for_the_revenue_standard(wh):
    """Checked by hand against the two 10-Ks:

    - Microsoft 10-K for fiscal 2017 (accession 0001564590-17-014900, filed
      2017-08-02), page 49, Income Statements, year ended June 30, 2017:
      Net income 21,204 ($ millions).
    - Microsoft 10-K for fiscal 2019 (accession 0001564590-19-027952, filed
      2019-08-01), page 51, Income Statements, the 2017 column: Net income 25,489.

    The fiscal 2018 10-K (0001564590-18-019062), Note 1, says Microsoft adopted
    the new revenue standard 'using the full retrospective method, which
    required us to restate each prior reporting period presented'.
    Change: 25,489 - 21,204 = 4,285; 4,285 / 21,204 = +20.21%."""
    r = rev(wh, "MSFT", "net_income", 2017)
    assert (r["first_value"], r["first_accession"], r["first_filed"]) == (
        21_204e6, "0001564590-17-014900", "2017-08-02")
    assert (r["latest_value"], r["latest_accession"], r["latest_filed"]) == (
        25_489e6, "0001564590-19-027952", "2019-08-01")
    assert r["filings"] == 3          # fiscal 2017, 2018 and 2019 10-Ks
    assert r["change_amount"] == 4_285e6
    assert r["change_pct"] == pytest.approx(4_285 / 21_204)
    assert (r["revision_kind"], r["split_ratio"]) == ("other", None)


def test_walmart_fy2023_eps_and_shares_restated_by_the_three_for_one_split(wh):
    """Checked by hand against the two 10-Ks (Walmart's fiscal 2023 is the year
    to January 31, 2023):

    - Walmart 10-K for fiscal 2023 (accession 0000104169-23-000020, filed
      2023-03-17), page 54, Consolidated Statements of Income, 2023 column:
      diluted net income per share 4.27; diluted weighted-average shares 2,734
      (millions).
    - Walmart 10-K for fiscal 2025 (accession 0000104169-25-000021, filed
      2025-03-14), page 53, the 2023 column: 1.42 and 8,202. Page 58 of the
      same 10-K: 'On February 23, 2024, the Company effected a 3-for-1 forward
      split of its common stock'.

    2,734 x 3 = 8,202 exactly; 4.27 / 3 = 1.4233, printed as 1.42. The price
    split check holds the same split (2024-02-26, the first day the shares
    traded split-adjusted), between the two filing dates."""
    shares = rev(wh, "WMT", "shares_diluted", 2023)
    assert (shares["first_value"], shares["latest_value"]) == (2_734e6, 8_202e6)
    assert (shares["first_accession"], shares["latest_accession"]) == (
        "0000104169-23-000020", "0000104169-25-000021")
    eps = rev(wh, "WMT", "eps_diluted", 2023)
    assert (eps["first_value"], eps["latest_value"]) == (4.27, 1.42)
    for r in (shares, eps):
        assert (r["revision_kind"], r["split_ratio"], r["split_basis"]) == (
            "stock_split", 3.0, "price split check")
    assert wh.execute("SELECT date::VARCHAR, ratio FROM raw.stock_splits WHERE symbol='WMT'"
                      ).fetchall() == [("2024-02-26", 3.0)]


@pytest.mark.parametrize("ticker,concept,year,kind,ratio,basis", [
    # Apple's 4-for-1 split of August 2020: 4,648,913,000 shares -> 18,595,651,000.
    # Ten years of prices hold the split (AAPL_splits.json, 2020-08-31), so the
    # price split check finds it before the whole-number rule.
    ("AAPL", "shares_diluted", 2019, "stock_split", 4.0, "price split check"),
    # GE's 1-for-8 reverse split of 2021: 8,724m shares -> 1,091m (ratio 0.1251),
    # in the price data as 0.125-for-1 on 2021-08-02.
    ("GE", "shares_diluted", 2019, "stock_split", 0.125, "price split check"),
    # NVIDIA FY2023 EPS $1.74 -> $0.17 is 10.24x, more than 1% from 10; the
    # same year's share count moved exactly 10x, and 1.74 / 10 = 0.174 rounds
    # to 0.17 (within 0.005 x (1/10 + 1) = 0.0055).
    ("NVDA", "eps_diluted", 2023, "stock_split", 10.0, "same year's share count"),
    # Salesforce FY2018 EPS $0.17 -> $0.49 (2.88x) with no split of its share
    # count: a restatement (the revenue standard), not a split.
    ("CRM", "eps_diluted", 2018, "other", None, None),
    # McDonald's FY2021 share count 751,800,000 tagged later as 751.8: a scale
    # error (a ratio of 1,000,000, outside 2 to 50), not a split.
    ("MCD", "shares_diluted", 2021, "other", None, None),
    # Tesla's FY2016 current debt tagged without its thousands, then corrected
    # (README, What I learned): x 1,000 on a dollar line is never a split.
    ("TSLA", "short_term_debt", 2016, "other", None, None),
])
def test_split_rule_on_known_cases(wh, ticker, concept, year, kind, ratio, basis):
    r = rev(wh, ticker, concept, year)
    assert (r["revision_kind"], r["split_ratio"], r["split_basis"]) == (kind, ratio, basis)


def test_counts_by_kind_and_every_split_is_a_per_share_line(wh):
    c = queries.revision_counts(wh)
    assert (c["stock_split"], c["other"]) == (78, 1_967)
    concepts = {k for (k,) in wh.execute(
        "SELECT DISTINCT concept FROM mart.revisions WHERE revision_kind='stock_split'").fetchall()}
    assert concepts == {"eps_diluted", "shares_diluted"}


def test_largest_revisions_sorted_by_relative_change(wh):
    other = queries.largest_revisions(wh, "other")
    assert len(other) == 1_967
    pcts = [abs(r["change_pct"]) for r in other if r["change_pct"] is not None]
    assert pcts == sorted(pcts, reverse=True)
    splits = queries.largest_revisions(wh, "stock_split", limit=5)
    assert len(splits) == 5 and all(r["split_ratio"] for r in splits)
    with pytest.raises(ValueError):
        queries.largest_revisions(wh, "unchanged")


def test_revision_filings_list_every_10k_with_a_link(wh):
    filings = queries.revision_filings(wh, "MSFT", "net_income", 2017, "NetIncomeLoss")
    assert [(f["accession"], f["value"]) for f in filings] == [
        ("0001564590-17-014900", 21_204e6), ("0001564590-18-019062", 25_489e6),
        ("0001564590-19-027952", 25_489e6)]
    # These filings predate the stored submissions list, so the link is the
    # filing's EDGAR index page.
    assert filings[0]["url"] == ("https://www.sec.gov/Archives/edgar/data/789019/"
                                 "000156459017014900/0001564590-17-014900-index.htm")
    walmart = queries.revision_filings(wh, "WMT", "eps_diluted", 2023, "EarningsPerShareDiluted")
    assert walmart[-1]["url"].endswith("/000010416925000021/wmt-20250131.htm")
