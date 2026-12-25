"""Stock-based compensation as a cost in the DCF (issue #103): toy companies
against closed forms worked by hand, the default rule, the switch, the
diluted share count note, and Microsoft's figure checked against the cash
flow statement of its 10-K and the SEC JSON."""

import gzip
import json
from dataclasses import replace

import pytest

from equity_desk import backtest, config, surface
from equity_desk import valuation as val
from equity_desk.views.dcf import dcf_panel, overrides_from_sliders

M = 1_000_000


def toy(s=0.05, count=True, growth=0.0, tg=0.0, reinvest=0.0, w=0.0):
    # WACC = all equity, 5% + 1 x 5% = 10%.
    return val.Assumptions(revenue_growth=growth, operating_margin=0.20, tax_rate=0.25,
                           reinvestment_rate=reinvest, risk_free=0.05, equity_risk_premium=0.05,
                           terminal_growth=tg, working_capital_rate=w, sbc_rate=s, count_sbc=count)


TOY = val.Base(revenue=1000.0, total_debt=200.0, cash=50.0, shares=10.0)


def test_flat_toy_company_with_stock_pay_is_a_perpetuity():
    # Revenue 1000 for ever, margin 20%, tax 25%: NOPAT 1000 x 20% x 75% = 150.
    # Stock pay 5% of revenue = 50 a year, so FCF = 150 - 50 = 100 every year.
    # EV = 100 / 10% = 1000; equity = 1000 - 200 + 50 = 850; per share 85.
    r = val.dcf(TOY, toy())
    assert [y.sbc for y in r.years] == pytest.approx([50.0] * 5, rel=1e-12)
    assert [y.fcf for y in r.years] == pytest.approx([100.0] * 5, rel=1e-12)
    assert r.enterprise_value == pytest.approx(1000.0, rel=1e-12)
    assert r.per_share == pytest.approx(85.0, rel=1e-12)
    # Switch off: stock pay added back, FCF 150, EV 1500, (1500 - 150) / 10 = 135.
    off = val.dcf(TOY, toy(count=False))
    assert [y.sbc for y in off.years] == [0.0] * 5
    assert off.per_share == pytest.approx(135.0, rel=1e-12)


def test_toy_company_with_terminal_growth_equals_its_closed_form():
    # FCF 100 in years 1-5 (as above), then growing 2% a year for ever:
    #   PV years 1-5 = 100 x (1 - 1.1^-5) / 0.1 = 379.0786769...
    #   FCF_6 = (NOPAT_5 x (1 - 0) - 5% x 1000) x 1.02 = 102, TV = 102 / 8% = 1275
    #   PV of TV = 1275 / 1.1^5 = 791.6658...
    a = toy(tg=0.02)
    pv = 100 * (1 - 1.1 ** -5) / 0.1
    tv = 102 / 0.08
    r = val.dcf(TOY, a)
    assert r.pv_fcf == pytest.approx(pv, rel=1e-12)
    assert r.terminal_value == pytest.approx(1275.0, rel=1e-12)
    assert r.terminal_cash == pytest.approx(100.0, rel=1e-12)    # 150 - 50
    assert r.enterprise_value == pytest.approx(pv + tv / 1.1 ** 5, rel=1e-12)
    assert r.per_share == pytest.approx((pv + tv / 1.1 ** 5 - 150) / 10, rel=1e-12)


def test_growing_toy_company_is_one_gordon_perpetuity():
    # Growth 4% now and for ever, reinvestment 25%, working capital 15% of the
    # increase, stock pay 3% of revenue, WACC 10%. Every line is a fixed share
    # of revenue or of its increase, so FCF grows 4% and EV = FCF_1 / (r - g):
    #   revenue_1 = 1040, NOPAT 1040 x 15% = 156, capex 156 x 25% = 39,
    #   working capital 15% x 40 = 6, stock pay 3% x 1040 = 31.2,
    #   FCF_1 = 156 - 39 - 6 - 31.2 = 79.8; EV = 79.8 / 6% = 1330.
    r = val.dcf(TOY, toy(s=0.03, growth=0.04, tg=0.04, reinvest=0.25, w=0.15))
    assert r.years[0].fcf == pytest.approx(79.8, rel=1e-12)
    assert r.enterprise_value == pytest.approx(1330.0, rel=1e-12)
    # Mid-year: every present value times 1.1^0.5.
    mid = val.dcf(TOY, replace(toy(s=0.03, growth=0.04, tg=0.04, reinvest=0.25, w=0.15),
                               mid_year=True))
    assert mid.enterprise_value == pytest.approx(1330.0 * 1.1 ** 0.5, rel=1e-12)


def test_tornado_bar_for_stock_pay_is_the_closed_form():
    # +-1 point of stock pay: FCF 150 - 40 = 110 or 150 - 60 = 90, EV 1100 or 900,
    # per share (1100 - 150) / 10 = 95 and (900 - 150) / 10 = 75.
    t = val.tornado(TOY, toy())
    bar = next(b for b in t.bars if b.key == "sbc_rate")
    assert (bar.low_input, bar.high_input) == pytest.approx((0.04, 0.06), abs=1e-15)
    assert bar.low_value == pytest.approx(95.0, rel=1e-12)
    assert bar.high_value == pytest.approx(75.0, rel=1e-12)
    assert len(t.bars) == len(val.SPECS) == 11
    # With the switch off the bar has no swing and says why.
    off = next(b for b in val.tornado(TOY, toy(count=False)).bars if b.key == "sbc_rate")
    assert off.swing == 0 and "switch is off" in off.reason


def test_grid_scenarios_surface_and_backtest_closed_form_use_the_same_fcf():
    a = toy(tg=0.02)
    base = val.dcf(TOY, a).per_share
    assert val.sensitivity(TOY, a).centre == base
    # The terminal growth that makes the value 85 + 10 is solved in closed form
    # from C = NOPAT_5 x (1 - reinvestment) - s x revenue_5 = 100; at that
    # growth the DCF gives the price back.
    res = val.dcf(TOY, a)
    g = backtest.implied_terminal_growth(res, TOY, base + 10)
    assert val.dcf(TOY, a, terminal_growth=g).per_share == pytest.approx(base + 10, rel=1e-10)
    # The margin the price implies: EV is still a straight line in the margin.
    m = surface.implied_margin(TOY, a, 120.0)
    assert val.dcf(TOY, replace(a, operating_margin=m)).per_share == pytest.approx(120.0, rel=1e-10)
    s = surface.rate_growth(TOY, a)
    assert s.base_value == base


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


def inputs_with(sbc_default):
    defaults = {s.key: val.Default(0.0, "toy") for s in val.SPECS}
    defaults.update(operating_margin=val.Default(0.20, "toy"), tax_rate=val.Default(0.25, "toy"),
                    equity_risk_premium=val.Default(0.05, "toy"), beta=val.Default(1.0, "toy"),
                    sbc_rate=val.Default(sbc_default, "toy"))
    return val.Inputs(ticker="TOY", name="Toy", sic="3570", fiscal_year=2025, base=TOY,
                      missing_base=[], shares_as_of="2026-01-31", price=100.0,
                      price_date="2026-12-21", risk_free=0.05, risk_free_date="2026-12-21",
                      defaults=defaults, diluted_shares=11.0, diluted_fiscal_year=2025,
                      diluted_accession="0000000000-26-000001")


def test_untagged_stock_pay_waits_for_a_value_or_the_switch():
    i = inputs_with(None)
    assert i.assumptions() is None
    assert [s.key for s in i.missing_assumptions()] == ["sbc_rate"]
    off = i.assumptions({val.COUNT_SBC: False})
    assert off is not None and off.sbc_share == 0.0
    assert i.missing_assumptions({val.COUNT_SBC: False}) == []
    assert i.assumptions({"sbc_rate": 0.05}).sbc_share == 0.05
    # The app's sliders: None from the switch before it draws counts as on.
    assert overrides_from_sliders([None] * len(val.SPECS), False, None)[val.COUNT_SBC] is True
    assert overrides_from_sliders([None] * len(val.SPECS), False, False)[val.COUNT_SBC] is False
    text = str(dcf_panel(i, overrides_from_sliders([None] * len(val.SPECS))))
    assert "stock-based compensation to revenue" in text and "switch" in text


def test_dilution_note_on_the_toy_company():
    # Equity 850 on 10 cover-page shares is 85.00; on 11 diluted shares 77.27, 10.0% more shares.
    i = inputs_with(0.05)
    d = i.dilution(850.0)
    assert d.per_cover_share == 85.0 and d.per_diluted_share == pytest.approx(850 / 11)
    assert d.gap == pytest.approx(0.1) and d.comparable
    assert "10.0% more" in d.note() and "$77.27" in d.note()
    text = str(dcf_panel(i, {}))
    assert "Diluted share count (latest 10-K)" in text and "$77.27" in text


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
