"""Stock-based compensation as a cost in the DCF, counted once (issues 103
and 113): toy companies against closed forms worked by hand with the switch
on and off and under both reinvestment rules, the default rule, the switch,
the diluted share count note, and Microsoft's figure checked against the
cash flow statement of its 10-K and the SEC JSON."""

import gzip
import json
from dataclasses import replace

import pytest

from equity_desk import backtest, config, projection, surface
from equity_desk import valuation as val
from equity_desk.views.dcf import dcf_panel, overrides_from_sliders

M = 1_000_000


def toy(s=0.05, count=True, growth=0.0, tg=0.0, reinvest=0.0, w=0.0, in_margin=True):
    # WACC = all equity, 5% + 1 x 5% = 10%. The 20% operating margin is GAAP
    # operating income / revenue, so it is already after the stock pay expense
    # of s x revenue. in_margin=True is rule 1 of the reinvestment default
    # (capex - depreciation); False is rule 2 (1 - reported free cash flow /
    # NOPAT), where the free cash flow has stock pay added back.
    return val.Assumptions(revenue_growth=growth, operating_margin=0.20, tax_rate=0.25,
                           reinvestment_rate=reinvest, risk_free=0.05, equity_risk_premium=0.05,
                           terminal_growth=tg, working_capital_rate=w, sbc_rate=s, count_sbc=count,
                           sbc_in_margin=in_margin)


TOY = val.Base(revenue=1000.0, total_debt=200.0, cash=50.0, shares=10.0)


def test_flat_toy_company_counts_stock_pay_once_with_the_switch_on_and_off():
    # Revenue 1000 for ever, margin 20%, tax 25%: NOPAT 1000 x 20% x 75% = 150.
    # Operating income 200 is already after 5% x 1000 = 50 of stock pay expense.
    # Equity = EV - debt 200 + cash 50 = EV - 150, over 10 shares.
    #
    # Rule 1, switch on: the 50 is inside the margin, no separate line.
    #   FCF = 150 every year, EV = 150 / 10% = 1500, (1500 - 150) / 10 = 135.
    r = val.dcf(TOY, toy())
    assert [y.sbc for y in r.years] == [0.0] * 5
    assert [y.fcf for y in r.years] == pytest.approx([150.0] * 5, rel=1e-12)
    assert r.enterprise_value == pytest.approx(1500.0, rel=1e-12)
    assert r.per_share == pytest.approx(135.0, rel=1e-12)
    # Rule 1, switch off: the 50 is added back as non-cash, as the cash flow
    # statement does: FCF = 150 + 50 = 200, EV 2000, (2000 - 150) / 10 = 185.
    off = val.dcf(TOY, toy(count=False))
    assert [y.sbc for y in off.years] == pytest.approx([-50.0] * 5, rel=1e-12)
    assert [y.fcf for y in off.years] == pytest.approx([200.0] * 5, rel=1e-12)
    assert off.per_share == pytest.approx(185.0, rel=1e-12)
    # Rule 2, switch on: NOPAT x (1 - reinvestment) stands for reported free
    # cash flow, which has the 50 added back, so the line subtracts it once:
    # FCF = 150 - 50 = 100, EV 1000, (1000 - 150) / 10 = 85.
    r2 = val.dcf(TOY, toy(in_margin=False))
    assert [y.sbc for y in r2.years] == pytest.approx([50.0] * 5, rel=1e-12)
    assert r2.per_share == pytest.approx(85.0, rel=1e-12)
    # Rule 2, switch off: reported free cash flow already adds it back, no
    # line: FCF 150, EV 1500, per share 135.
    off2 = val.dcf(TOY, toy(count=False, in_margin=False))
    assert [y.sbc for y in off2.years] == [0.0] * 5
    assert off2.per_share == pytest.approx(135.0, rel=1e-12)


def test_the_old_double_count_is_gone():
    # Before issue 113 the switch on subtracted 50 under rule 1 as well:
    # FCF 150 - 50 = 100 and $85 a share, the expense charged twice. Now rule 1
    # gives $135 and only rule 2, where the margin's expense was added back, $85.
    assert val.dcf(TOY, toy()).per_share == pytest.approx(135.0, rel=1e-12)
    assert toy().sbc_share == 0.0 and toy(count=False).sbc_share == -0.05
    assert toy(in_margin=False).sbc_share == 0.05
    assert toy(count=False, in_margin=False).sbc_share == 0.0
    assert not toy().uses_sbc_rate and toy(count=False).uses_sbc_rate


def test_toy_company_with_terminal_growth_equals_its_closed_form():
    # Rule 1, switch on: FCF 150 in years 1-5, then growing 2% a year for ever:
    #   PV years 1-5 = 150 x (1 - 1.1^-5) / 0.1 = 568.6180154...
    #   FCF_6 = NOPAT_5 x (1 - 0) x 1.02 = 153, TV = 153 / 8% = 1912.5
    #   PV of TV = 1912.5 / 1.1^5 = 1187.4987...
    a = toy(tg=0.02)
    pv = 150 * (1 - 1.1 ** -5) / 0.1
    r = val.dcf(TOY, a)
    assert r.pv_fcf == pytest.approx(pv, rel=1e-12)
    assert r.terminal_value == pytest.approx(1912.5, rel=1e-12)
    assert r.terminal_cash == pytest.approx(150.0, rel=1e-12)
    assert r.per_share == pytest.approx((pv + 1912.5 / 1.1 ** 5 - 150) / 10, rel=1e-12)
    # Switch off: 200 a year, FCF_6 = (150 + 5% x 1000) x 1.02 = 204, TV 2550.
    off = val.dcf(TOY, toy(tg=0.02, count=False))
    pv_off = 200 * (1 - 1.1 ** -5) / 0.1
    assert off.terminal_value == pytest.approx(2550.0, rel=1e-12)
    assert off.per_share == pytest.approx((pv_off + 2550 / 1.1 ** 5 - 150) / 10, rel=1e-12)
    # Rule 2, switch on: 100 a year, FCF_6 = (150 - 50) x 1.02 = 102, TV 1275.
    r2 = val.dcf(TOY, toy(tg=0.02, in_margin=False))
    assert r2.terminal_value == pytest.approx(1275.0, rel=1e-12)
    assert r2.terminal_cash == pytest.approx(100.0, rel=1e-12)


def test_growing_toy_company_is_one_gordon_perpetuity():
    # Growth 4% now and for ever, reinvestment 25%, working capital 15% of the
    # increase, stock pay 3% of revenue, WACC 10%. Every line is a fixed share
    # of revenue or of its increase, so FCF grows 4% and EV = FCF_1 / (r - g):
    #   revenue_1 = 1040, NOPAT 1040 x 15% = 156, capex 156 x 25% = 39,
    #   working capital 15% x 40 = 6, stock pay 3% x 1040 = 31.2.
    # Rule 1, on:  FCF_1 = 156 - 39 - 6 = 111;        EV = 111 / 6% = 1850.
    # Rule 1, off: FCF_1 = 111 + 31.2 = 142.2;        EV = 142.2 / 6% = 2370.
    # Rule 2, on:  FCF_1 = 156 - 39 - 6 - 31.2 = 79.8; EV = 79.8 / 6% = 1330.
    kw = dict(s=0.03, growth=0.04, tg=0.04, reinvest=0.25, w=0.15)
    r = val.dcf(TOY, toy(**kw))
    assert r.years[0].fcf == pytest.approx(111.0, rel=1e-12)
    assert r.enterprise_value == pytest.approx(1850.0, rel=1e-12)
    off = val.dcf(TOY, toy(count=False, **kw))
    assert off.years[0].fcf == pytest.approx(142.2, rel=1e-12)
    assert off.enterprise_value == pytest.approx(2370.0, rel=1e-12)
    r2 = val.dcf(TOY, toy(in_margin=False, **kw))
    assert r2.years[0].fcf == pytest.approx(79.8, rel=1e-12)
    assert r2.enterprise_value == pytest.approx(1330.0, rel=1e-12)
    # Mid-year: every present value times 1.1^0.5.
    mid = val.dcf(TOY, replace(toy(**kw), mid_year=True))
    assert mid.enterprise_value == pytest.approx(1850.0 * 1.1 ** 0.5, rel=1e-12)


def test_tornado_bar_for_stock_pay_is_the_closed_form():
    # Rule 1, switch on: the share does not change the value, so no swing.
    on = next(b for b in val.tornado(TOY, toy()).bars if b.key == "sbc_rate")
    assert on.swing == 0 and on.low_value == pytest.approx(135.0, rel=1e-12)
    assert "counted once inside the operating margin" in on.reason
    # Rule 1, switch off, +-1 point: added back 40 or 60, FCF 190 or 210,
    # EV 1900 or 2100, per share (1900 - 150) / 10 = 175 and 195.
    off = next(b for b in val.tornado(TOY, toy(count=False)).bars if b.key == "sbc_rate")
    assert (off.low_input, off.high_input) == pytest.approx((0.04, 0.06), abs=1e-15)
    assert (off.low_value, off.high_value) == pytest.approx((175.0, 195.0), rel=1e-12)
    # Rule 2, switch on: FCF 150 - 40 = 110 or 150 - 60 = 90, EV 1100 or 900,
    # per share 95 and 75.
    t = val.tornado(TOY, toy(in_margin=False))
    bar = next(b for b in t.bars if b.key == "sbc_rate")
    assert bar.low_value == pytest.approx(95.0, rel=1e-12)
    assert bar.high_value == pytest.approx(75.0, rel=1e-12)
    assert len(t.bars) == len(val.SPECS) == 13
    # Rule 2, switch off: no swing, and it says why.
    off2 = next(b for b in val.tornado(TOY, toy(count=False, in_margin=False)).bars
                if b.key == "sbc_rate")
    assert off2.swing == 0 and "switch is off" in off2.reason


@pytest.mark.parametrize("count,in_margin", [(True, True), (False, True), (True, False)])
def test_grid_scenarios_surface_and_backtest_closed_form_use_the_same_fcf(count, in_margin):
    a = toy(tg=0.02, count=count, in_margin=in_margin)
    base = val.dcf(TOY, a).per_share
    assert val.sensitivity(TOY, a).centre == base
    # The terminal growth that makes the value base + 10 is solved in closed
    # form from C = NOPAT_5 x (1 - reinvestment) - s* x revenue_5; at that
    # growth the DCF gives the price back.
    res = val.dcf(TOY, a)
    g = backtest.implied_terminal_growth(res, TOY, base + 10)
    assert val.dcf(TOY, a, terminal_growth=g).per_share == pytest.approx(base + 10, rel=1e-10)
    # The margin the price implies: EV is still a straight line in the margin.
    m = surface.implied_margin(TOY, a, 120.0)
    assert val.dcf(TOY, replace(a, operating_margin=m)).per_share == pytest.approx(120.0, rel=1e-10)
    s = surface.rate_growth(TOY, a)
    assert s.base_value == base


@pytest.mark.parametrize("count,in_margin,added,bought", [
    (True, True, 0.0, 0.0), (False, True, 50.0, 0.0), (True, False, 0.0, 50.0),
    (False, False, 0.0, 0.0)])
def test_projection_shows_the_stock_pay_line_where_the_dcf_has_one(count, in_margin, added, bought):
    # The flat toy company with a balance sheet: equity 400, debt 200, cash 50,
    # no working capital, no PP&E. Rule 1 off adds the 50 back in operating cash
    # flow (equity up by the shares given to staff); rule 2 on buys 50 of shares
    # back in financing; otherwise there is no line. Every year still balances
    # and the unlevered free cash flow is the DCF's.
    row = {"fiscal_year": 2025, "revenue": 1000.0, "equity": 400.0, "cash": 50.0,
           "long_term_debt": 200.0, "short_term_debt": 0.0, "current_assets": 50.0,
           "current_liabilities": 0.0, "depreciation": 0.0, "dividends_paid": None}
    p = projection.project([row], TOY, toy(count=count, in_margin=in_margin))
    y1 = p.projected[0]
    assert (y1.sbc_addback, y1.buyback) == pytest.approx((added, bought), abs=1e-12)
    assert p.balances and p.cash_links and p.fcf_matches_dcf


def rows(sbc=(30.0, 40.0, None), revenue=(1000.0, 1100.0, 1200.0)):
    return [{"fiscal_year": 2023 + k, "revenue": rv, "share_based_compensation": sb}
            for k, (rv, sb) in enumerate(zip(revenue, sbc))]


def test_default_share_is_total_stock_pay_over_total_revenue_of_the_years_tagged():
    # FY2023 30 / 1000 and FY2024 40 / 1100; FY2025 untagged is left out, not
    # counted as zero: (30 + 40) / (1000 + 1100) = 3.3333%.
    d = val._sbc_default(rows(), val.SPECS_BY_KEY["sbc_rate"], "FY2023-FY2025")
    assert d.value == pytest.approx(70 / 2100, rel=1e-12)
    assert "FY2023-FY2024" in d.how
    none = val._sbc_default(rows(sbc=(None, None, None)), val.SPECS_BY_KEY["sbc_rate"],
                            "FY2023-FY2025")
    assert none.value is None and none.how.startswith("not available")


def inputs_with(sbc_default, in_margin=True):
    # RONIC and the terminal margin have no default here: they follow the
    # WACC and the margin.
    defaults = {s.key: val.Default(0.0, "toy") for s in val.SPECS if s.key not in val.SWITCHED_SPECS}
    defaults.update(operating_margin=val.Default(0.20, "toy"), tax_rate=val.Default(0.25, "toy"),
                    equity_risk_premium=val.Default(0.05, "toy"), beta=val.Default(1.0, "toy"),
                    sbc_rate=val.Default(sbc_default, "toy"))
    return val.Inputs(ticker="TOY", name="Toy", sic="3570", fiscal_year=2025, base=TOY,
                      missing_base=[], shares_as_of="2026-01-31", price=100.0,
                      price_date="2026-12-21", risk_free=0.05, risk_free_date="2026-12-21",
                      defaults=defaults, diluted_shares=11.0, diluted_fiscal_year=2025,
                      diluted_accession="0000000000-26-000001", sbc_in_margin=in_margin)


def test_untagged_stock_pay_is_needed_only_where_it_is_a_separate_line():
    # Rule 1: with the switch on the margin holds stock pay, so an untagged
    # share does not stop the DCF (as for Philip Morris and Southern); with it
    # off the share is added back, so the DCF waits for a value.
    i = inputs_with(None)
    on = i.assumptions()
    assert on is not None and on.sbc_share == 0.0 and i.missing_assumptions() == []
    assert i.assumptions({val.COUNT_SBC: False}) is None
    assert [s.key for s in i.missing_assumptions({val.COUNT_SBC: False})] == ["sbc_rate"]
    assert i.assumptions({val.COUNT_SBC: False, "sbc_rate": 0.05}).sbc_share == -0.05
    # Rule 2: the other way round.
    j = inputs_with(None, in_margin=False)
    assert j.assumptions() is None
    assert [s.key for s in j.missing_assumptions()] == ["sbc_rate"]
    off = j.assumptions({val.COUNT_SBC: False})
    assert off is not None and off.sbc_share == 0.0
    assert j.assumptions({"sbc_rate": 0.05}).sbc_share == 0.05
    # The app's sliders: None from the switch before it draws counts as on.
    assert overrides_from_sliders([None] * len(val.SPECS), False, None)[val.COUNT_SBC] is True
    assert overrides_from_sliders([None] * len(val.SPECS), False, False)[val.COUNT_SBC] is False
    text = str(dcf_panel(j, overrides_from_sliders([None] * len(val.SPECS))))
    assert "stock-based compensation to revenue" in text and "switch" in text
    text = str(dcf_panel(i, overrides_from_sliders([None] * len(val.SPECS))))
    assert "counted once inside the operating margin" in text


def test_the_rule_follows_the_reinvestment_default():
    # Depreciation tagged: rule 1, the margin holds stock pay. Not tagged but
    # operating cash flow is: rule 2, a separate line.
    year = {"fiscal_year": 2025, "revenue": 1000.0, "operating_income": 200.0, "income_tax": 50.0,
            "pretax_income": 200.0, "capex": 60.0, "operating_cash_flow": 190.0}
    assert val.sbc_in_margin([{**year, "depreciation": 40.0}]) is True
    assert val.sbc_in_margin([year]) is False
    assert val.sbc_in_margin([]) is True


def test_dilution_note_on_the_toy_company():
    # Equity 850 on 10 cover-page shares is 85.00; on 11 diluted shares 77.27, 10.0% more shares.
    i = inputs_with(0.05)
    d = i.dilution(850.0)
    assert d.per_cover_share == 85.0 and d.per_diluted_share == pytest.approx(850 / 11)
    assert d.gap == pytest.approx(0.1) and d.comparable
    assert "10.0% more" in d.note() and "$77.27" in d.note()
    # On the card at the defaults (rule 1, switch on): equity 1500 - 150 = 1350,
    # 1350 / 11 diluted shares = $122.73.
    text = str(dcf_panel(i, {}))
    assert "Diluted share count (latest 10-K)" in text and "$122.73" in text


def test_a_diluted_count_off_by_a_million_is_called_a_tagging_error():
    # McDonald's FY2025 10-K tags 716.4 diluted shares: millions tagged as units.
    d = val.Dilution(705.8e6, "2026-09-30", 716.4, 2025, "x", 1.0, 1e6)
    assert not d.comparable and "tagging error" in d.note() and "$" not in d.note()


# ------------------------------------------------- Microsoft, FY2026 (year to 30 June 2026)
MSFT_10K = "0001193125-26-323660"
# Cash flow statement, Item 8 of the FY2026 10-K, "Adjustments to reconcile net
# income to net cash from operations" (in millions, FY2026, FY2025, FY2024).
MSFT_PRINTED = ["Stock-based compensation expense", "12,405", "11,974", "10,734"]


def test_microsoft_stock_pay_against_its_10k_cash_flow_statement():
    path = config.EXTRACT_DIR / "filings" / f"MSFT_10-K_{MSFT_10K}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        passages = [json.loads(line) for line in fh][1:]
    holding = [p for p in passages if "CASH FLOWS STATEMENTS" in p["text"]
               and "\n".join(MSFT_PRINTED) in p["text"]]
    assert len(holding) == 1 and holding[0]["section"] == "8"
    assert holding[0]["accession"] == MSFT_10K


def test_microsoft_stock_pay_against_the_sec_json():
    facts = json.loads((config.EXTRACT_DIR / "sec" / "companyfacts_MSFT.json").read_text())
    rows = facts["facts"]["us-gaap"]["ShareBasedCompensation"]["units"]["USD"]
    got = {r["end"]: r["val"] for r in rows if r["accn"] == MSFT_10K}
    assert got == {"2026-06-30": 12_405 * M, "2025-06-30": 11_974 * M, "2024-06-30": 10_734 * M}


def test_microsoft_stored_figure_and_default(wh):
    stored = wh.execute("SELECT value, tag, accession FROM staging.fundamentals WHERE ticker='MSFT' "
                        "AND fiscal_year=2026 AND concept='share_based_compensation'").fetchone()
    assert stored == (12_405 * M, "ShareBasedCompensation", MSFT_10K)
    i = val.company_inputs(wh, "MSFT")
    # (12,405 + 11,974 + 10,734) / three years of revenue
    rev = sum(v for (v,) in wh.execute(
        "SELECT revenue FROM mart.fundamentals_wide WHERE ticker='MSFT' AND fiscal_year "
        "BETWEEN 2024 AND 2026").fetchall())
    assert i.defaults["sbc_rate"].value == pytest.approx(35_113 * M / rev, rel=1e-12)
    assert "$35,113m" in i.defaults["sbc_rate"].how
    assert i.diluted_shares == 7_453 * M and i.diluted_accession == MSFT_10K


def test_coca_cola_default_share_by_hand(wh):
    # WORKED_EXAMPLE.md: stock-based compensation FY2023 $254m, FY2024 $286m,
    # FY2025 $279m = $819m, over revenue $45,754m + $47,061m + $47,941m =
    # $140,756m: 0.5819%.
    got = dict(wh.execute("SELECT fiscal_year, share_based_compensation FROM mart.fundamentals_wide "
                          "WHERE ticker='KO' AND fiscal_year BETWEEN 2023 AND 2025").fetchall())
    assert sum(got.values()) == 819 * M
    i = val.company_inputs(wh, "KO")
    assert i.defaults["sbc_rate"].value == pytest.approx(819 / 140_756, rel=1e-9)


def test_which_companies_hold_stock_pay_in_the_margin(wh):
    # HOW_IT_WORKS section 8: of the 55 companies with a complete default DCF,
    # 43 take the reinvestment rate from capex and depreciation (stock pay
    # inside the margin) and 12 from reported free cash flow (a separate line).
    # Philip Morris and Southern tag no stock pay but get a default DCF, as
    # their margins already hold it; with the switch off they wait for a share.
    full, line = [], []
    for t in config.COMPANIES:
        i = val.company_inputs(wh, t)
        a = i.assumptions()
        if i.base is None or a is None or a.discount_rate <= a.terminal_growth:
            continue
        full.append(t)
        if not i.sbc_in_margin:
            line.append(t)
    assert len(full) == 55 and len(line) == 12
    assert sorted(line) == ["ABBV", "AMD", "AVGO", "GOOGL", "INTC", "MAR", "MSFT", "PWR", "TMO",
                            "TSLA", "TXN", "UNP"]
    for t in ("PM", "SO"):
        i = val.company_inputs(wh, t)
        assert t in full and i.defaults["sbc_rate"].value is None and i.sbc_in_margin
        assert [s.key for s in i.missing_assumptions({val.COUNT_SBC: False})] == ["sbc_rate"]
    how = " ".join((config.ROOT / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8").split())
    assert "Of the 55 companies with a complete default DCF, 43 are in the first row and 12 in the second" in how
