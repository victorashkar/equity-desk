"""Learn tab lessons and explainers (learn.py).

Lessons: the worked numbers are checked three ways. (1) Apple's FY2026 numbers
against a hand calculation from its 10-K (accession 0000320193-26-000026, USD
millions, the arithmetic written in the comments). (2) Every input a lesson
uses for the five companies whose 10-K text is stored is printed in that 10-K.
(3) Every lesson on all 100 companies agrees with the figure the rest of the
app shows (mart.ratios, mart.valuation_snapshot, valuation.dcf, indicators.py).

Explainers: every sentence cites a source, every number is in a cited source,
and a local model's text that breaks either rule is replaced by the template.
"""

import math

import pytest

from equity_desk import assistant as asst
from equity_desk import learn
from equity_desk import search as srch
from equity_desk import valuation as val
from equity_desk.concepts import CONCEPTS
from equity_desk.queries import RATIO_LABELS

FIXTURES = ["AAPL", "MSFT", "KO", "JNJ", "WMT"]


def steps(ls):
    return {s.label: s for s in ls.example.steps}


# ---------------------------------------------------------------- (1) Apple by hand

def test_apple_statements_by_hand(wh):
    ls = learn.lesson(wh, "statements", "AAPL")
    assert ls.example.period == "fiscal 2026 (year ended 2026-09-26)"
    s = steps(ls)
    # gross profit 233,602 / revenue 478,834 = 0.48786
    assert s["Gross margin"].value == pytest.approx(233_602 / 478_834, abs=1e-9)
    # pretax 159,237 - tax 27,062 = 132,175 = net income: nothing below the tax line
    assert s["Income before tax - income tax"].value == pytest.approx(132_175e6)
    assert s["Net income (reported) minus that"].value == pytest.approx(0)
    # liabilities 292,455 + equity 112,093 = 404,548 = total assets
    assert s["Liabilities + equity"].value == pytest.approx(404_548e6)
    assert s["Assets minus (liabilities + equity)"].value == pytest.approx(0)
    # FCF: operating cash flow 145,097 - capex 9,041 = 136,056; conversion 145,097 / 132,175 = 1.10
    assert s["Free cash flow"].working == "$145,097m - $9,041m = $136,056m"
    assert s["Cash conversion"].value == pytest.approx(145_097 / 132_175, abs=1e-9)
    assert s["Free cash flow"].sources == [
        "Operating cash flow FY2026: NetCashProvidedByUsedInOperatingActivities, 10-K 0000320193-26-000026",
        "Capital expenditure FY2026: PaymentsToAcquirePropertyPlantAndEquipment, 10-K 0000320193-26-000026"]


def test_apple_margins_by_hand(wh):
    s = steps(learn.lesson(wh, "margins", "AAPL"))
    assert s["Gross margin"].shown == "48.8%"                       # 233,602 / 478,834
    assert s["Operating margin"].value == pytest.approx(158_063 / 478_834, abs=1e-9)   # 33.0%
    assert s["Net margin"].value == pytest.approx(132_175 / 478_834, abs=1e-9)         # 27.6%
    assert s["Free cash flow margin"].value == pytest.approx(136_056 / 478_834, abs=1e-9)  # 28.4%


def test_apple_roe_against_roic_by_hand(wh):
    ls = learn.lesson(wh, "roe_roic", "AAPL")
    s = steps(ls)
    # ROE: 132,175 / ((112,093 + 73,733) / 2 = 92,913) = 1.42257
    assert s["Average equity"].working == "($112,093m + $73,733m) / 2 = $92,913m"
    assert s["ROE"].value == pytest.approx(132_175 / 92_913, abs=1e-9)
    assert s["ROE"].shown == "142.3%"
    # tax rate 27,062 / 159,237 = 0.16995; NOPAT 158,063 x (1 - 0.16995) = 131,201
    tax = 27_062 / 159_237
    assert s["Effective tax rate"].value == pytest.approx(tax, abs=1e-12)
    assert s["After-tax operating profit (NOPAT)"].value == pytest.approx(158_063e6 * (1 - tax))
    # invested capital: equity 112,093 + long-term debt 68,208 + (term debt 9,906 +
    # commercial paper 1,997 = 11,903) - cash 36,305 = 155,899;  ROIC 131,201 / 155,899 = 0.8416
    assert s["Invested capital"].value == pytest.approx(155_899e6)
    assert s["ROIC"].value == pytest.approx(158_063 * (1 - tax) / 155_899, abs=1e-9)
    assert s["ROIC"].shown == "84.2%"
    assert ls.example.notes[0].startswith("ROE (142.3%) is above ROIC (84.2%)")


def test_apple_multiples_by_hand(wh):
    s = steps(learn.lesson(wh, "multiples", "AAPL"))
    # close 342.01 on 2026-12-21 / diluted EPS 8.98 = 38.09
    assert s["P/E"].shown == "38.09x"
    # 14,532,182,000 cover-page shares x 342.01 = 4,970,152m; EV = + 68,208 + 11,903 - 36,305
    # - current marketable securities 20,417 (Apple tags no preferred stock or
    # minority interest, and EV/EBIT leaves the leases out) = 4,993,541m
    assert s["Enterprise value"].value == pytest.approx(4_993_540.7e6, abs=0.1e6)
    assert s["EV/EBIT"].value == pytest.approx(31.592, abs=1e-3)     # / operating income 158,063


def test_apple_dcf_matches_the_closed_form(wh):
    """Five growing cash flows are a geometric series, so the value has a closed
    form: PV(1-5) = F1 / (1 + r) x sum over t of q^(t-1), q = (1 + g) / (1 + r).
    With working capital w, F_t = revenue_t-1 x ((1 + g) x K - w x g) where
    K = margin x (1 - tax) x (1 - reinvestment) - s*, s* the stock pay line's
    share of revenue (0 for Apple: its margin already holds the stock pay
    expense, counted once there), still growing at g. Year 6 is one more year at
    g, and the terminal cash flow is its NOPAT less g_T / RONIC of it: with RONIC
    at the WACC that is NOPAT_6 / r, whatever g_T."""
    ls = learn.lesson(wh, "dcf", "AAPL")
    inputs = val.company_inputs(wh, "AAPL")
    a, b = inputs.assumptions(), inputs.base
    g, gt, w = a.revenue_growth, a.terminal_growth, a.working_capital_rate
    r = (1 - a.debt_weight) * (a.risk_free + a.beta * a.equity_risk_premium) \
        + a.debt_weight * a.cost_of_debt * (1 - a.tax_rate)
    assert a.sbc_share == 0.0
    k = a.operating_margin * (1 - a.tax_rate) * (1 - a.reinvestment_rate) - a.sbc_share
    f1 = b.revenue * ((1 + g) * k - w * g)
    q = (1 + g) / (1 + r)
    pv5 = f1 / (1 + r) * (1 - q ** 5) / (1 - q)
    rev5 = b.revenue * (1 + g) ** 5
    nopat6 = rev5 * (1 + g) * a.operating_margin * (1 - a.tax_rate)
    f6 = nopat6 * (1 - gt / r)
    assert a.ronic == pytest.approx(r, rel=1e-12)
    pv_tv = f6 / (r - gt) / (1 + r) ** 5
    assert pv_tv == pytest.approx(nopat6 / r / (1 + r) ** 5, rel=1e-12)
    # The bridge: - debt 80,111 + cash 36,305 + current marketable securities 20,417.
    per_share = (pv5 + pv_tv - b.total_debt + b.cash + 20_417e6) / b.shares
    s = steps(ls)
    assert s["Present value of years 1-5"].value == pytest.approx(pv5, rel=1e-12)
    assert s["Value per share"].value == pytest.approx(per_share, rel=1e-12)
    assert s["Value per share"].shown == "$122.72"
    assert s["Year 6 free cash flow"].working.startswith(f"${nopat6 / 1e6:,.0f}m x (1 - 2.50% / 10.24%)")
    assert s["Year 1 revenue"].working.startswith("$478,834m x (1 + 7.70%)")
    assert s["Cost of equity"].working == "5.02% + 1.06 x 5.00% = 10.32%"
    assert s["Cost of debt after tax"].working == "6.52% x (1 - 16.99%) = 5.41%"
    assert s["Discount rate (WACC)"].working == "98.41% x 10.32% + 1.59% x 5.41% = 10.24%"


def test_apple_indicators_against_the_stored_closes(wh):
    s = steps(learn.lesson(wh, "indicators", "AAPL"))
    closes = [r[0] for r in wh.execute("SELECT close FROM raw.prices WHERE symbol='AAPL' "
                                       "ORDER BY date").fetchall()]
    assert s["Last close"].shown == "$342.01"
    assert s["SMA(50)"].value == pytest.approx(sum(closes[-50:]) / 50, rel=1e-12)
    w = closes[-20:]
    m = sum(w) / 20
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / 20)   # population standard deviation
    assert s["Upper Bollinger band"].value == pytest.approx(m + 2 * sd, rel=1e-12)
    # last step of Wilder's smoothing, written out: (avg x 13 + today's gain or loss) / 14
    g, l_ = s["Average gain"].value, s["Average loss"].value
    assert s["RSI(14)"].value == pytest.approx(100 - 100 / (1 + g / l_), rel=1e-12)
    assert s["RSI(14)"].working.endswith("= 49.38")


# ---------------------------------------------------------------- (2) printed in the 10-K

LESSON_INPUTS = ["revenue", "cost_of_revenue", "gross_profit", "operating_income", "pretax_income",
                 "income_tax", "net_income", "total_assets", "total_liabilities", "equity",
                 "operating_cash_flow", "capex", "long_term_debt", "cash"]


@pytest.mark.parametrize("ticker", FIXTURES)
def test_every_lesson_input_is_printed_in_the_stored_10k(wh, ticker):
    acc = wh.execute("SELECT accession FROM raw.filing_documents WHERE ticker=? AND form='10-K'",
                     [ticker]).fetchone()[0]
    y = learn.latest_year(wh, ticker)
    f = learn.facts(wh, ticker, [y, y - 1])
    checked = 0
    for (concept, year), fact in f.items():
        if concept not in LESSON_INPUTS or fact.derived:
            continue
        # this year's and last year's figures both come from the latest 10-K
        assert fact.accession == acc, (concept, year)
        p = learn.printed_in_filing(wh, ticker, acc, fact.value)
        assert p is not None, (concept, year, fact.value)
        checked += 1
    assert checked >= 24


def test_printed_in_filing_needs_the_whole_number(wh):
    # 478,834 is Apple's FY2026 revenue in USD millions; 78,834 must not match inside it
    p = learn.printed_in_filing(wh, "AAPL", "0000320193-26-000026", 478_834e6)
    assert p["section"] == "8" and "478,834" in p["text"]
    assert learn.printed_in_filing(wh, "AAPL", "0000320193-26-000026", 78_834e6) is None


# ---------------------------------------------------------------- (3) every company

def test_every_lesson_on_every_company_matches_the_app(wh):
    r = learn.check_all(wh)
    assert r["companies"] == 100
    assert r["failures"] == []
    got = {k: (v["examples"], v["checks"]) for k, v in r["lessons"].items()}
    # Goldman Sachs, Morgan Stanley and Wells Fargo have revenue since the bank
    # tags were added, so the margins lesson works on all 100 companies.
    assert got == {"statements": (86, 135), "margins": (100, 315), "roe_roic": (57, 171),
                   "dcf": (55, 220), "multiples": (74, 273), "indicators": (100, 500)}


def test_missing_inputs_give_no_example_and_say_why(wh):
    # J&J tags no operating income, so ROIC cannot be worked and nothing is filled in
    ls = learn.lesson(wh, "roe_roic", "JNJ")
    assert ls.example is None and "Operating income FY2025" in ls.missing
    m = learn.lesson(wh, "margins", "JNJ")
    assert "Operating margin: not available" in " ".join(m.example.notes)
    assert "Operating margin" not in steps(m)
    # Alphabet's three classes are summed (share_classes.py), so the lesson
    # works; without a count it would say which input is missing.
    assert learn.lesson(wh, "multiples", "GOOGL").example is not None


def test_multiples_lesson_without_a_price_says_so(wh_unpriced):
    ls = learn.lesson(wh_unpriced, "multiples", "GOOGL")
    assert ls.example is None and "No stored price for GOOGL" in ls.missing


def test_multiples_lesson_puts_eps_on_the_close_basis_after_a_split(wh):
    # Booking's FY2025 10-K (filed 2026-02-18) reports diluted EPS of $165.57;
    # the 25-for-1 split of 2026-04-06 came after it, and the stored closes are
    # restated for it, so the lesson divides EPS by 25 before the P/E:
    # 165.57 / 25 = 6.6228; close 151.22 (2026-12-23) / 6.6228 = 22.83x.
    ex = learn.lesson(wh, "multiples", "BKNG").example
    names = [s.label for s in ex.steps]
    assert names[:2] == ["Diluted EPS on the close's share basis", "P/E"]
    assert ex.steps[0].value == 165.57 / 25
    assert round(ex.steps[1].value, 2) == 22.83
    assert "25-for-1 split of BKNG on 2026-04-06 (Yahoo chart)" in ex.steps[0].sources
    assert all(c.ok for c in ex.checks)


def test_walmart_gross_profit_is_worked_from_revenue_and_cost(wh):
    s = steps(learn.lesson(wh, "margins", "WMT"))
    assert s["Gross margin"].formula == "(revenue - cost of revenue) / revenue"


def test_lesson_text_comes_from_the_concept_dictionary(wh):
    ls = learn.lesson(wh, "statements", "AAPL")
    terms = {t: (m, w) for t, m, w in ls.glossary}
    rev = next(c for c in CONCEPTS if c.key == "revenue")
    assert terms["Revenue"][0] == rev.explain and rev.tags[0] in terms["Revenue"][1]
    dcf = learn.lesson(wh, "dcf", "AAPL")
    assert [t for t, _, _ in dcf.glossary] == [s.label for s in val.SPECS]


# ---------------------------------------------------------------- explainers

@pytest.fixture(scope="module")
def bot(wh):
    return asst.Assistant(wh, srch.PassageIndex.from_warehouse(wh))


def test_explain_a_line_cites_definition_figure_and_10k_page(wh, bot):
    ans = learn.explain(wh, bot, "concept", "revenue", "AAPL")
    assert ans.status == "answered" and ans.mode == "extractive" and ans.check.ok
    assert [s.id for s in ans.sources] == ["D1", "F1", "P1"]
    assert ans.sources[0].cite.startswith(
        "concepts.py, Revenue: Revenues, RevenuesNetOfInterestExpense, RevenueFromContract")
    assert ("Apple Inc. reported revenue of $478,834m for fiscal 2026, the year ended 2026-09-26 "
            "[F1].") in ans.text
    assert ("The 10-K filed 2026-11-03 prints it as 478,834 (USD millions) in Item 8, "
            "Financial Statements and Supplementary Data [P1].") in ans.text
    assert ans.sources[2].cite.startswith("10-K 0000320193-26-000026")


def test_explain_a_ratio_cites_its_formula_and_inputs(wh, bot):
    ans = learn.explain(wh, bot, "ratio", "roic", "AAPL")
    assert ans.check.ok
    assert "Apple Inc.'s return on invested capital was 84.2% in fiscal 2026" in ans.text
    cited = {s.id: s for s in ans.sources}
    assert cited["D1"].cite.endswith("(Equity + LongTermDebt + ShortTermDebt - Cash)")
    # the seven inputs of ROIC, each with its tag and accession
    assert len([s for s in ans.sources if s.id.startswith("F")]) == 1 + 7
    assert "$158,063m" in ans.text and "$36,305m" in ans.text


def test_explain_a_missing_figure_shows_only_the_definition(wh, bot):
    ans = learn.explain(wh, bot, "concept", "operating_income", "JNJ")
    assert ans.status == "answered" and [s.id for s in ans.sources] == ["D1"]
    assert "not available" in ans.notes[0]


@pytest.mark.parametrize("ticker", FIXTURES)
def test_every_line_and_ratio_explainer_passes_the_source_check(wh, bot, ticker):
    for kind, keys in (("concept", [c.key for c in CONCEPTS]), ("ratio", list(RATIO_LABELS))):
        for key in keys:
            ans = learn.explain(wh, bot, kind, key, ticker)
            assert ans.status == "answered", (ticker, key, ans.notes)
            assert ans.check.ok and ans.check.sentences >= 2
            for sent in asst.answer_sentences(ans.text):
                assert asst._CITATION.search(sent), sent


class FakeModel:
    model = "fake"

    def __init__(self, reply):
        self.reply = reply

    def generate(self, system, prompt):
        assert "[D1]" in prompt and "Use only what the sources state" in system
        return self.reply


def test_model_explanation_is_used_only_when_it_passes_the_check(wh):
    good = FakeModel("Revenue is money earned from selling products and services [D1]. "
                     "Apple Inc. reported revenue of $478,834m for fiscal 2026 [F1].")
    ans = learn.explain(wh, asst.Assistant(wh, llm=good), "concept", "revenue", "AAPL")
    assert ans.mode == "ollama" and ans.text == good.reply
    bad = FakeModel("Revenue will grow to $500,000m [F1]. It is the top line.")
    ans = learn.explain(wh, asst.Assistant(wh, llm=bad), "concept", "revenue", "AAPL")
    assert ans.mode == "extractive" and "rejected by the source check" in ans.notes[0]
    assert "500,000" not in ans.text


def test_explain_all_counts_every_line_and_ratio(wh, bot):
    r = learn.explain_all(wh, bot, tickers=["AAPL", "JNJ"])
    # 25 core lines, 3 bank lines, 6 bridge lines, stock-based compensation,
    # net PP&E, retained earnings, receivables, inventory, payables, the four
    # capital allocation lines and 16 ratios for each of the two companies.
    assert (r["lines_and_ratios"], r["explanations"]) == (60, 120)
    assert r["passing_source_check"] == 120 and r["failures"] == []
    # Apple does not tag interest expense and J&J has no operating income line
    # (results/coverage.md), so each has 24 of 25 lines with a stored figure; every
    # ratio but one cites at least one stored input, even when the ratio itself
    # is missing (Apple's interest cover still cites operating income; net
    # interest income to average assets cites total assets). Provision to
    # average loans has neither input: 24 + 14 = 38. Of the bridge lines Apple
    # tags short-term investments, lease liabilities and lease cost (3), J&J the
    # same and a preferred stock of 0 (4), and both tag stock-based
    # compensation (2), both tag net PP&E (2) and both retained earnings (2),
    # and both tag receivables, inventory and payables (6). Of the capital
    # allocation lines Apple has net debt issued and the change in cash (2),
    # J&J those and acquisitions (3); neither tags shares issued:
    # 2 x 38 + 3 + 4 + 2 + 2 + 2 + 6 + 2 + 3 = 100.
    assert r["citing_the_figure"] == 2 * 38 + 3 + 4 + 2 + 2 + 2 + 6 + 2 + 3
    # Only lines in US dollars of at least $100m can be found printed in the 10-K.
    assert 0 < r["citing_the_printed_passage"] <= r["citing_the_figure"]
