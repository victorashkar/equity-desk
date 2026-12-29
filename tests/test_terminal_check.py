"""The terminal value cross-check (valuation.terminal_check, multiples.exit_multiple):
the multiples a perpetuity growth terminal value implies and the terminal
growth an exit multiple implies, on toy companies worked out by hand."""

import pytest

from equity_desk import multiples as mu
from equity_desk import valuation as val

from test_multiples import A, B, L
from test_valuation import TOY_BASE, toy, toy_wacc

D = val.Default(0.05, "toy: D&A 5% of revenue")


def test_implied_multiples_of_the_toy_company_by_hand():
    # The toy of test_valuation: revenue 1000 grows 10% a year to
    #   revenue_5 = 1000 x 1.1^5 = 1610.51; margin 20%, tax 25%, reinvestment 40%,
    #   WACC 10%, terminal growth 2%.
    #   EBIT_5   = 1610.51 x 20% = 322.102
    #   EBITDA_5 = 322.102 + 5% x 1610.51 = 402.6275
    #   FCF_5    = EBIT_5 x 75% x 60% = 0.45 x EBIT_5 = 144.9459
    #   TV       = FCF_5 x 1.02 / 0.08 = 1848.060225
    #   EV/EBIT   = TV / EBIT_5   = 0.45 x 1.02 / 0.08 = 5.7375
    #   EV/EBITDA = TV / EBITDA_5 = 5.7375 / (402.6275 / 322.102) = 5.7375 / 1.25 = 4.59
    c = val.terminal_check(TOY_BASE, toy(), D, 6.0)
    assert c.ebit5 == pytest.approx(322.102, rel=1e-12)
    assert c.ebitda5 == pytest.approx(402.6275, rel=1e-12)
    assert c.gordon.terminal_value == pytest.approx(1848.060225, rel=1e-12)
    assert c.implied_ev_ebit == pytest.approx(5.7375, rel=1e-12)
    assert c.implied_ev_ebitda == pytest.approx(4.59, rel=1e-12)
    assert c.implied_ev_ebitda == pytest.approx(c.gordon.terminal_value / c.ebitda5, rel=1e-15)


def test_exit_multiple_and_the_growth_it_implies_by_hand():
    # Exit at 6x EBITDA_5: TV = 6 x 402.6275 = 2415.765.
    # TV = FCF_6 / (r - g) with FCF_6 = C (1 + g) - W g, C = 144.9459, W = 0:
    #   g = (TV r - C) / (TV + C - W) = (241.5765 - 144.9459) / 2560.7109
    #     = (0.6 - 0.36) / 6.36 of EBITDA_5 = 2/53 = 3.7736%
    # Today: 2415.765 / 1.1^5 = 6 x 250 = 1500 (EBITDA_5 / 1.1^5 = 250);
    # EV = 450 (years 1-5, test_valuation) + 1500 = 1950;
    # equity = 1950 - 300 + 100 = 1750; per share 175.00; terminal share 1500 / 1950.
    c = val.terminal_check(TOY_BASE, toy(), D, 6.0)
    e = c.exit
    assert e.terminal_value == pytest.approx(2415.765, rel=1e-12)
    assert e.growth == pytest.approx(2 / 53, rel=1e-12)
    assert e.pv_terminal == pytest.approx(1500.0, rel=1e-12)
    assert e.enterprise_value == pytest.approx(1950.0, rel=1e-12)
    assert e.per_share == pytest.approx(175.0, rel=1e-12)
    assert e.terminal_share == pytest.approx(1500 / 1950, rel=1e-12)
    # Fed back as the terminal growth, 2/53 gives the same terminal value and value.
    back = val.dcf(TOY_BASE, toy(tg=2 / 53))
    assert back.terminal_value == pytest.approx(e.terminal_value, rel=1e-12)
    assert back.per_share == pytest.approx(e.per_share, rel=1e-12)
    # 2415.765 / 1848.060225 - 1 = 30.7% apart: beyond the 20% band.
    assert c.gap == pytest.approx(2415.765 / 1848.060225 - 1, rel=1e-12)
    assert c.differs
    assert "differ by more than 20.0%" in c.sentence()
    assert "4.6x" in c.sentence() and "6.0x" in c.sentence() and "3.77%" in c.sentence()


def test_within_the_band_the_sentence_says_they_agree():
    # At the implied 4.59x the exit-multiple value is the Gordon value itself.
    c = val.terminal_check(TOY_BASE, toy(), D, 4.59)
    assert c.gap == pytest.approx(0.0, abs=1e-12)
    assert c.exit.growth == pytest.approx(0.02, rel=1e-12)
    assert not c.differs and "agree within 20.0%" in c.sentence()


@pytest.mark.parametrize("mid_year", [False, True])
def test_growth_round_trip_with_working_capital_and_mid_year(mid_year):
    # The toy with a 9% WACC and working capital 15% of revenue: FCF_6 =
    # C (1 + g) - W g with W = 15% x revenue_5 != 0. Any exit multiple's
    # growth, fed back to dcf(), gives the exit terminal value and value per share.
    from dataclasses import replace
    a = replace(toy_wacc(growth=0.06, tg=0.03), mid_year=mid_year)
    for m in (5.0, 9.0, 14.0):
        e = val.exit_value(TOY_BASE, a, 0.04, m)
        back = val.dcf(TOY_BASE, a, terminal_growth=e.growth)
        assert back.terminal_value == pytest.approx(e.terminal_value, rel=1e-12)
        assert back.per_share == pytest.approx(e.per_share, rel=1e-12)
        assert back.terminal_wc != 0


def test_growth_closed_form_refuses_what_no_growth_gives():
    assert val.growth_for_terminal_value(-1.0, 0.1, 10.0, 0.0) is None
    assert val.growth_for_terminal_value(100.0, 0.1, -5.0, 0.0) is None
    # TV 100 with cash 10 at 10%: g = (10 - 10) / 110 = 0, a flat perpetuity 10 / 0.1 = 100.
    assert val.growth_for_terminal_value(100.0, 0.1, 10.0, 0.0) == pytest.approx(0.0, abs=1e-15)


def test_exit_grid_cells_by_hand():
    # Row = WACC, column = 6x x (1 + step). Each cell: FCF_t / (1 + r)^t summed,
    # plus M x EBITDA_5 / (1 + r)^5, less net claims 200, over 10 shares.
    a = toy()
    g = val.exit_sensitivity(TOY_BASE, a, 0.05, 6.0)
    assert g.multiples == pytest.approx([4.8, 5.4, 6.0, 6.6, 7.2], rel=1e-12)
    assert g.rates == pytest.approx([0.09, 0.095, 0.10, 0.105, 0.11], rel=1e-12)
    assert g.centre == pytest.approx(175.0, rel=1e-12)
    fcf = [99 * 1.1 ** (t - 1) for t in range(1, 6)]
    for i, r in enumerate(g.rates):
        for j, m in enumerate(g.multiples):
            ev = sum(f / (1 + r) ** t for t, f in enumerate(fcf, 1)) + m * 402.6275 / (1 + r) ** 5
            assert g.values[i][j] == pytest.approx((ev - 200) / 10, rel=1e-12)


def test_missing_ebitda_is_not_meaningful_with_the_reason():
    none = val.Default(None, "depreciation and amortisation is not tagged in FY2023-FY2025, so "
                             "there is no EBITDA")
    c = val.terminal_check(TOY_BASE, toy(), none, 6.0)
    assert c.ebitda5 is None and c.implied_ev_ebitda is None and c.exit is None and c.grid is None
    assert c.implied_ev_ebitda_reason == "not meaningful: " + none.how
    assert c.exit_reason == c.implied_ev_ebitda_reason
    # EV/EBIT needs no depreciation and is still implied.
    assert c.implied_ev_ebit == pytest.approx(5.7375, rel=1e-12)
    assert "not meaningful" in c.sentence()


def test_negative_peer_multiple_and_negative_ebit_are_not_meaningful():
    c = val.terminal_check(TOY_BASE, toy(), D, -3.0)
    assert c.exit is None
    assert c.exit_reason.startswith("not meaningful: the peers' EV/EBITDA is -3.0x")
    # A margin below zero: EBIT_5 = 1610.51 x -5% < 0 and EBITDA_5 = 1610.51 x 0% = 0.
    c = val.terminal_check(TOY_BASE, toy(margin=-0.05, reinvest=0.0, tg=0.0), D, 6.0)
    assert c.implied_ev_ebit is None and c.implied_ev_ebit_reason.startswith("not meaningful")
    assert c.implied_ev_ebitda is None and c.exit is None


def test_peer_exit_multiple_is_the_plain_median_and_names_the_peers_left_out():
    # test_multiples: A EV/EBITDA 8.0x, B 10.0x, L a loss (EBITDA -30).
    em = mu.exit_multiple([A, B, L])
    assert em.value == pytest.approx(9.0)
    assert [p.ticker for p in em.used] == ["A", "B"]
    assert "L (not meaningful: EBITDA" in em.reason
    # Leases never adjust the exit multiple: with both lease lines tagged the
    # football field's EV/EBITDA moves, the exit multiple does not.
    from dataclasses import replace
    leased = replace(A, operating_lease_liability=300, operating_lease_cost=40)
    assert mu.peer_multiple(leased, mu.BY_KEY["ev_ebitda"]).value != pytest.approx(8.0)
    assert mu.exit_multiple([leased]).value == pytest.approx(8.0)


def test_no_peer_with_a_positive_multiple_is_not_meaningful():
    em = mu.exit_multiple([L])
    assert em.value is None
    assert em.reason.startswith("not meaningful: none of the 1 peers has a positive EV/EBITDA")
    c = val.terminal_check(TOY_BASE, toy(), D, em.value, em.reason)
    assert c.exit is None and c.exit_reason == em.reason
    assert mu.exit_multiple([]).reason.startswith("not available")


def test_da_share_default_from_the_filings():
    rows = [{"fiscal_year": 2023, "revenue": 100.0, "depreciation": 4.0},
            {"fiscal_year": 2024, "revenue": 200.0, "depreciation": None},
            {"fiscal_year": 2025, "revenue": 300.0, "depreciation": 14.0}]
    d = val.da_share_default(rows)
    assert d.value == pytest.approx(18 / 400) and "FY2023-FY2025" in d.how
    d = val.da_share_default([{**r, "depreciation": None} for r in rows])
    assert d.value is None and "not tagged in FY2023-FY2025" in d.how


def test_counts_across_the_companies_quoted_in_how_it_works(wh):
    # docs/HOW_IT_WORKS.md, section 8, "Checking the terminal value against
    # what peers trade at": every non-finance company whose default DCF runs.
    import statistics
    from pathlib import Path
    from equity_desk import peers as pr
    doc = (Path(__file__).resolve().parents[1] / "docs" / "HOW_IT_WORKS.md").read_text()
    model = pr.load(wh)
    from collections import Counter
    runs, ebitda, ebit, exits, differ, growth, no_da, no_peer = 0, [], [], 0, 0, [], [], []
    used = Counter()
    for (t,) in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall():
        inputs = val.company_inputs(wh, t)
        a = inputs.assumptions({})
        if inputs.is_financial or inputs.base is None or a is None or a.discount_rate <= a.terminal_growth:
            continue
        runs += 1
        peers = [p.ticker for p in model.peers.get(t, [])]
        em = mu.exit_multiple(mu.value(wh, t, peers).peers)
        c = val.terminal_check(inputs.base, a, inputs.da_share, em.value, em.reason)
        if c.implied_ev_ebitda is None:
            no_da.append(t)
        else:
            ebitda.append(c.implied_ev_ebitda)
        if c.implied_ev_ebit is not None:
            ebit.append(c.implied_ev_ebit)
        if c.exit is not None:
            exits += 1
            used[len(em.used)] += 1
            differ += c.differs
            growth.append(c.exit.growth)
        elif c.ebitda5 is not None:
            no_peer.append(t)
    assert runs == 51 and len(ebitda) == 39 and len(no_da) == 12
    assert {"MSFT", "TSLA"} <= set(no_da) and no_peer == ["SNPS"]
    assert (round(statistics.median(ebitda), 1), round(min(ebitda), 1), round(max(ebitda), 1)) == \
        (7.9, 3.8, 14.6)
    assert len(ebit) == 50 and round(statistics.median(ebit), 1) == 9.2
    # RONIC at the WACC: growth does not move the terminal value, so none reaches the peers'.
    assert (exits, differ) == (38, 33) and set(growth) == {None}
    assert (used[1], used[2]) == (4, 8)
    readme = " ".join((Path(__file__).resolve().parents[1] / "README.md").read_text().split())
    assert ("of the 38 companies that get one, 4 rest on a single peer (Coca-Cola on Verizon, a "
            "telecom) and 8 on two") in readme
    assert "the 12 companies of 51 that tag no depreciation get no EV/EBITDA" in readme
    for phrase in ("median of 7.9x over 39 companies", "(3.8x for Constellation Energy",
                   "14.6x\nfor McKesson", "median of 9.2x over 50", "For 38\ncompanies",
                   "in 33 of them", "none of the 38 gets", "Tesla and 10 others of the 51"):
        assert phrase in doc, phrase
    # The same companies under the old rule (RONIC switch off), as the page quotes them.
    from dataclasses import replace
    old_ebitda, old_differ, old_growth = [], 0, []
    for (t,) in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall():
        inputs = val.company_inputs(wh, t)
        a = inputs.assumptions({})
        if inputs.is_financial or inputs.base is None or a is None or a.discount_rate <= a.terminal_growth:
            continue
        em = mu.exit_multiple(mu.value(wh, t, [p.ticker for p in model.peers.get(t, [])]).peers)
        c = val.terminal_check(inputs.base, replace(a, ronic_rule=False), inputs.da_share, em.value,
                               em.reason)
        if c.implied_ev_ebitda is not None:
            old_ebitda.append(c.implied_ev_ebitda)
        if c.exit is not None:
            old_differ += c.differs
            old_growth.append(c.exit.growth)
    assert (round(statistics.median(old_ebitda), 1), round(min(old_ebitda), 1),
            round(max(old_ebitda), 1)) == (9.6, 1.7, 22.8)
    assert old_differ == 34 and len(old_growth) == 38 and None not in old_growth
    assert round(statistics.median(old_growth) * 100, 2) == 4.81
    for phrase in ("median of 9.6x (1.7x for Amazon", "to 22.8x), 34 of the 38 differed",
                   "implied was 4.81%"):
        assert phrase in " ".join(doc.split()), phrase
