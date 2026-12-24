"""The bridge from enterprise value to equity value (bridge.py) and the
mid-year discounting switch, checked on toy companies against closed forms,
and Walmart's and Coca-Cola's bridges checked by hand against the balance
sheets printed in their 10-Ks (the text is in the committed extract)."""

import gzip
import json
from dataclasses import replace

import pytest

from equity_desk import bridge, config
from equity_desk import multiples as mu
from equity_desk import valuation as val
from equity_desk.backtest import implied_terminal_growth

# A toy firm that never grows, earns a 20% margin, pays no tax, reinvests
# nothing and is all equity with beta 0, so its WACC is the 8% Treasury
# yield and its free cash flow is 100 x 20% = 20 every year forever:
#   enterprise value = 20 / 0.08 = 250 exactly (five years plus a terminal
#   value of 250 at the end of year five).
FLAT = val.Assumptions(revenue_growth=0.0, operating_margin=0.20, tax_rate=0.0,
                       reinvestment_rate=0.0, risk_free=0.08, equity_risk_premium=0.05,
                       terminal_growth=0.0, beta=0.0)
TOY = val.Base(revenue=100, total_debt=30, cash=10, shares=10, short_term_investments=5,
               preferred_stock=4, noncontrolling_interests=3,
               redeemable_noncontrolling_interests=2, operating_lease_liability=20)


def test_toy_bridge_every_line_by_hand():
    r = val.dcf(TOY, FLAT)
    assert r.enterprise_value == pytest.approx(250.0)
    # 250 - debt 30 - preferred 4 - NCI 3 - redeemable NCI 2 + cash 10 + STI 5 = 226;
    # the 20 of leases is not deducted: the free cash flow already pays the rent.
    assert TOY.net_claims == pytest.approx(24.0)
    assert r.equity_value == pytest.approx(226.0)
    assert r.per_share == pytest.approx(22.6)


@pytest.mark.parametrize("line, sign", [
    ("short_term_investments", +1), ("preferred_stock", -1), ("noncontrolling_interests", -1),
    ("redeemable_noncontrolling_interests", -1), ("cash", +1), ("total_debt", -1),
])
def test_each_line_moves_equity_by_exactly_its_amount(line, sign):
    plain = val.Base(revenue=100, total_debt=0, cash=0, shares=10)
    before = val.dcf(plain, FLAT).equity_value
    after = val.dcf(replace(plain, **{line: 7.0}), FLAT).equity_value
    assert before == pytest.approx(250.0)
    assert after - before == pytest.approx(sign * 7.0)


def test_the_lease_liability_never_moves_the_dcf():
    plain = val.Base(revenue=100, total_debt=0, cash=0, shares=10)
    leased = replace(plain, operating_lease_liability=1_000.0)
    assert val.dcf(leased, FLAT).per_share == val.dcf(plain, FLAT).per_share == pytest.approx(25.0)


def test_mid_year_factor_is_the_square_root_of_one_plus_r():
    end = val.dcf(TOY, FLAT)
    mid = val.dcf(TOY, replace(FLAT, mid_year=True))
    # Every cash flow half a year earlier: EV x (1.08)^0.5 = 250 x 1.0392305 = 259.8076.
    assert mid.enterprise_value == pytest.approx(250 * 1.08 ** 0.5)
    assert mid.enterprise_value == pytest.approx(259.8076211)
    assert mid.equity_value == pytest.approx(250 * 1.08 ** 0.5 - 24)
    for y_end, y_mid in zip(end.years, mid.years):
        assert y_mid.discount_factor == pytest.approx(1 / 1.08 ** (y_end.t - 0.5))
        assert y_mid.pv / y_end.pv == pytest.approx(1.08 ** 0.5)
    assert mid.terminal_discount == pytest.approx(1 / 1.08 ** 4.5)
    assert mid.pv_terminal / end.pv_terminal == pytest.approx(1.08 ** 0.5)


def test_mid_year_holds_for_a_growing_firm_and_the_grid():
    a = replace(FLAT, revenue_growth=0.05, terminal_growth=0.02, reinvestment_rate=0.3,
                working_capital_rate=0.1, tax_rate=0.21, beta=1.1, debt_weight=0.2,
                cost_of_debt=0.05)
    end, mid = val.dcf(TOY, a), val.dcf(TOY, replace(a, mid_year=True))
    assert mid.enterprise_value / end.enterprise_value == pytest.approx((1 + a.wacc) ** 0.5)
    grid = val.sensitivity(TOY, replace(a, mid_year=True))
    assert grid.centre == pytest.approx(mid.per_share)


@pytest.mark.parametrize("mid_year", [False, True])
def test_implied_terminal_growth_round_trips_with_the_bridge(mid_year):
    a = replace(FLAT, revenue_growth=0.04, terminal_growth=0.02, mid_year=mid_year)
    res = val.dcf(TOY, a)
    g = implied_terminal_growth(res, TOY, res.per_share)
    assert g == pytest.approx(0.02)


def test_claims_required_and_optional_lines():
    row = {"long_term_debt": 30, "short_term_debt": 5, "cash": 10, "preferred_stock": 4,
           "noncontrolling_interests": 3, "short_term_investments": 2,
           "operating_lease_liability": 20, "operating_lease_cost": 3}
    # 30 + 5 + 4 + 3 - 10 - 2 = 30; with leases 50.
    assert bridge.claims(row) == 30
    assert bridge.claims(row, leases=True) == 50
    assert bridge.equity_value(100, row) == 70
    # An untagged optional line counts as nothing; untagged debt or cash: no bridge.
    assert bridge.claims({k: v for k, v in row.items() if k != "preferred_stock"}) == 26
    assert bridge.claims({k: v for k, v in row.items() if k != "short_term_debt"}) is None
    assert bridge.claims({k: v for k, v in row.items() if k != "cash"}) is None
    assert bridge.lease_adjusted(row)
    assert not bridge.lease_adjusted({**row, "operating_lease_cost": None})


def test_lines_name_every_gap_and_the_leases_not_deducted():
    facts = {"long_term_debt": (30.0, "LongTermDebtNoncurrent", "A-1", False),
             "short_term_debt": (5.0, "derived: LongTermDebtCurrent + CommercialPaper", "A-1", True),
             "cash": (10.0, "CashAndCashEquivalentsAtCarryingValue", "A-1", False),
             "operating_lease_liability": (20.0, "OperatingLeaseLiability", "A-1", False)}
    got = {ln.key: ln for ln in bridge.lines(facts)}
    assert [ln.key for ln in bridge.lines(facts)] == [s.key for s in bridge.LINES]
    assert got["debt"].value == 35 and got["debt"].accession == "A-1"
    assert got["debt"].source == "LongTermDebtNoncurrent + derived: LongTermDebtCurrent + CommercialPaper"
    assert got["operating_lease_liability"].value == 20 and not got["operating_lease_liability"].counted
    assert "not deducted" in got["operating_lease_liability"].note
    for k in ("preferred_stock", "noncontrolling_interests", "redeemable_noncontrolling_interests",
              "short_term_investments"):
        assert got[k].value is None and got[k].accession is None
        assert got[k].note.startswith("not available")
    assert sum(ln.signed for ln in got.values()) == -25.0


# ---------------------------------------------------------------- the lease rule in the multiples
#
# Peer P: close 10 x 10 shares = 100; debt 20, cash 5, NCI 5 -> EV 120.
#   EV/EBIT 120 / 15 = 8.0 (leases left out: EBIT is after the rent).
#   Lease-adjusted EV/EBITDA (120 + leases 30) / (EBITDA 20 + lease cost 4) = 6.25.
# Company C: EBITDA 10 + lease cost 2 = 12; implied EV 6.25 x 12 = 75;
#   equity 75 - debt 10 - leases 12 - NCI 1 + cash 2 + STI 3 = 57; / 5 shares = 11.40.
P = mu.Financials("P", 2025, revenue=200, operating_income=15, depreciation=5, eps_diluted=1.0,
                  long_term_debt=20, short_term_debt=0, cash=5, noncontrolling_interests=5,
                  operating_lease_liability=30, operating_lease_cost=4, shares=10, price=10)
C = mu.Financials("C", 2025, revenue=100, operating_income=8, depreciation=2, eps_diluted=1.0,
                  long_term_debt=10, short_term_debt=0, cash=2, short_term_investments=3,
                  noncontrolling_interests=1, operating_lease_liability=12,
                  operating_lease_cost=2, shares=5)


def test_lease_adjusted_ev_ebitda_by_hand():
    assert P.enterprise_value == pytest.approx(120)
    assert mu.peer_multiple(P, mu.BY_KEY["ev_ebit"]).value == pytest.approx(8.0)
    pm = mu.peer_multiple(P, mu.BY_KEY["ev_ebitda"])
    assert pm.value == pytest.approx(6.25) and pm.reason == "leases counted"
    bar = mu.implied_bar(C, [P], mu.BY_KEY["ev_ebitda"])
    assert bar.company_figure == pytest.approx(12)
    assert bar.median.enterprise_value == pytest.approx(75)
    assert bar.median.equity_value == pytest.approx(57)
    assert bar.median.per_share == pytest.approx(11.40)
    # EV/EBIT never counts the leases: 8.0 x 8 = 64 - 10 - 1 + 2 + 3 = 58.
    ebit = mu.implied_bar(C, [P], mu.BY_KEY["ev_ebit"])
    assert ebit.median.equity_value == pytest.approx(58)


def test_without_a_lease_cost_ev_ebitda_is_the_plain_one():
    p = replace(P, operating_lease_cost=None)
    assert not p.lease_adjusted
    assert mu.peer_multiple(p, mu.BY_KEY["ev_ebitda"]).value == pytest.approx(120 / 20)
    c = replace(C, operating_lease_cost=None)
    bar = mu.implied_bar(c, [p], mu.BY_KEY["ev_ebitda"])
    # 6.0 x EBITDA 10 = 60 - 10 - 1 + 2 + 3 = 54, no lease line.
    assert bar.median.equity_value == pytest.approx(54)


# ---------------------------------------------------------------- Walmart and Coca-Cola, by hand

def _printed(ticker: str, accession: str) -> str:
    path = config.EXTRACT_DIR / "filings" / f"{ticker}_10-K_{accession}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh][1:]
    return "\n".join(r["text"] for r in rows)


def _lines(wh, ticker):
    return {ln.key: ln for ln in val.company_inputs(wh, ticker).bridge}


def test_walmart_bridge_against_its_fy2026_balance_sheet(wh):
    """Walmart 10-K for the year to 31 January 2026, accession
    0000104169-26-000055, Consolidated Balance Sheets (USD millions):
      Long-term debt 34,624 + long-term debt due within one year 3,542
        + short-term borrowings 6,596                              = 44,762
      Operating lease obligations due within one year 1,631
        + long-term operating lease obligations 13,941             = 15,572
      Nonredeemable noncontrolling interest                          6,270
      Redeemable noncontrolling interest                               293
      Cash and cash equivalents                                     10,727
      No preferred stock and no short-term investments line.
    Note 6 prints an operating lease cost of 2,434."""
    text = _printed("WMT", "0000104169-26-000055")
    for printed in ("Long-term debt | 34,624", "Long-term debt due within one year | 3,542",
                    "Short-term borrowings | $6,596", "Operating lease obligations due within one "
                    "year | 1,631", "Long-term operating lease obligations | 13,941",
                    "Redeemable noncontrolling interest | 293", "Nonredeemable noncontrolling "
                    "interest\n6,270", "Cash and cash equivalents | $10,727",
                    "Operating lease cost | $2,434"):
        assert printed in text, printed
    got = _lines(wh, "WMT")
    m = 1e6
    assert got["debt"].value == (34_624 + 3_542 + 6_596) * m
    assert got["operating_lease_liability"].value == (1_631 + 13_941) * m
    assert not got["operating_lease_liability"].counted
    assert got["noncontrolling_interests"].value == 6_270 * m
    assert got["redeemable_noncontrolling_interests"].value == 293 * m
    assert got["cash"].value == 10_727 * m
    assert got["preferred_stock"].value is None and got["short_term_investments"].value is None
    assert {ln.accession for ln in got.values() if ln.value is not None} == {"0000104169-26-000055"}
    # Net claims in the DCF: 44,762 + 6,270 + 293 - 10,727 = 40,598.
    assert val.company_inputs(wh, "WMT").base.net_claims == 40_598 * m
    snap = wh.execute("SELECT operating_lease_cost, lease_adjusted, other_claims FROM "
                      "mart.valuation_snapshot WHERE ticker = 'WMT'").fetchone()
    assert snap == (2_434 * m, True, (6_270 + 293) * m)


def test_coca_cola_bridge_against_its_2025_balance_sheet(wh):
    """Coca-Cola 10-K for 2025, accession 0001628280-26-010047, Consolidated
    Balance Sheets (USD millions):
      Long-term debt 42,119 + current maturities of long-term debt 1,822
        + loans and notes payable 1,551                            = 45,492
      Equity attributable to noncontrolling interests                2,106
      Cash and cash equivalents 10,270, short-term investments 3,602
        (the printed subtotal: 13,872)
    Note 10 prints total operating lease liabilities of 1,722 (inside
    accounts payable and other noncurrent liabilities) and an operating
    lease cost of 405. No preferred stock, no redeemable minority interest."""
    text = _printed("KO", "0001628280-26-010047")
    for printed in ("Long-term debt | 42,119", "Current maturities of long-term debt | 1,822",
                    "Loans and notes payable | 1,551", "Equity attributable to noncontrolling "
                    "interests | 2,106", "Cash and cash equivalents | $10,270",
                    "Short-term investments | 3,602",
                    "Total Cash, Cash Equivalents and Short-Term Investments | 13,872",
                    "Total operating lease liabilities | $1,722",
                    "operating lease costs of $405 million"):
        assert printed in text, printed
    got = _lines(wh, "KO")
    m = 1e6
    assert got["debt"].value == (42_119 + 1_822 + 1_551) * m
    assert got["cash"].value + got["short_term_investments"].value == 13_872 * m
    assert got["short_term_investments"].source == "OtherShortTermInvestments"
    assert got["noncontrolling_interests"].value == 2_106 * m
    assert got["operating_lease_liability"].value == 1_722 * m
    assert got["preferred_stock"].value is None
    assert got["redeemable_noncontrolling_interests"].value is None
    # 45,492 + 2,106 - 10,270 - 3,602 = 33,726.
    assert val.company_inputs(wh, "KO").base.net_claims == 33_726 * m
