"""Peer multiples and the football field (multiples.py), checked by hand."""

import pytest

from equity_desk import config
from equity_desk import multiples as mu
from equity_desk import peers as pr
from equity_desk.warehouse import build

from conftest import FIXED_TODAY
from test_missing_data import drop_tag

# A hand-made company C and three peers, all figures in USD.
#
#   C: revenue 1,000, EBIT 200, D&A 50 (EBITDA 250), diluted EPS 2.00,
#      debt 300 + 100 = 400, cash 150, 100 shares.
#   A: close 10 x 100 shares = market value 1,000; EV = 1,000 + 200 + 0 - 100 = 1,100
#      EV/Revenue 1,100 / 550 = 2.0; EV/EBIT 1,100 / 110 = 10.0;
#      EV/EBITDA 1,100 / (110 + 27.5) = 8.0; P/E 10 / 0.50 = 20.0
#   B: close 20 x 50 shares = 1,000; EV = 1,000 + 500 + 100 - 200 = 1,400
#      EV/Revenue 1,400 / 1,400 = 1.0; EV/EBIT 1,400 / 100 = 14.0;
#      EV/EBITDA 1,400 / (100 + 40) = 10.0; P/E 20 / 1.25 = 16.0
#   L: close 30 x 40 shares = 1,200; no debt, no cash, EV = 1,200
#      EV/Revenue 1,200 / 400 = 3.0; EBIT -50, EBITDA -50 + 20 = -30 and EPS -1.00
#      are losses, so L has no EV/EBIT, EV/EBITDA or P/E.
C = mu.Financials("C", 2025, revenue=1000, operating_income=200, depreciation=50, eps_diluted=2.0,
                  long_term_debt=300, short_term_debt=100, cash=150, shares=100)
A = mu.Financials("A", 2025, revenue=550, operating_income=110, depreciation=27.5, eps_diluted=0.5,
                  long_term_debt=200, short_term_debt=0, cash=100, shares=100, price=10)
B = mu.Financials("B", 2025, revenue=1400, operating_income=100, depreciation=40, eps_diluted=1.25,
                  long_term_debt=500, short_term_debt=100, cash=200, shares=50, price=20)
L = mu.Financials("L", 2025, revenue=400, operating_income=-50, depreciation=20, eps_diluted=-1.0,
                  long_term_debt=0, short_term_debt=0, cash=0, shares=40, price=30)


def _bars(company=C, peers=(A, B, L)):
    return {b.method.key: b for b in mu.implied_values(company, list(peers))}


def _per_share(bar):
    return [round(p.per_share, 6) for p in (bar.low, bar.median, bar.high)]


def test_peer_multiples_by_hand():
    got = {m.key: [mu.peer_multiple(p, m).value for p in (A, B, L)] for m in mu.METHODS}
    assert got["ev_revenue"] == pytest.approx([2.0, 1.0, 3.0])
    assert got["ev_ebit"][:2] == pytest.approx([10.0, 14.0]) and got["ev_ebit"][2] is None
    assert got["ev_ebitda"][:2] == pytest.approx([8.0, 10.0]) and got["ev_ebitda"][2] is None
    assert got["pe"][:2] == pytest.approx([20.0, 16.0]) and got["pe"][2] is None
    assert "not meaningful" in mu.peer_multiple(L, mu.BY_KEY["ev_ebit"]).reason


def test_implied_values_and_the_bridge_by_hand():
    b = _bars()
    # EV/Revenue: multiples 1.0, 2.0, 3.0 x revenue 1,000 = EV 1,000, 2,000, 3,000;
    # less debt 400, plus cash 150 = equity 750, 1,750, 2,750; / 100 shares.
    ev_rev = b["ev_revenue"]
    assert [ev_rev.low.multiple, ev_rev.median.multiple, ev_rev.high.multiple] == [1.0, 2.0, 3.0]
    assert [ev_rev.low.enterprise_value, ev_rev.low.equity_value] == pytest.approx([1000, 750])
    assert _per_share(ev_rev) == [7.50, 17.50, 27.50]
    # EV/EBIT: L's loss is left out, so 10.0, median (10 + 14) / 2 = 12.0, 14.0
    # x EBIT 200 = 2,000, 2,400, 2,800; - 400 + 150 = 1,750, 2,150, 2,550; / 100.
    assert _per_share(b["ev_ebit"]) == [17.50, 21.50, 25.50]
    assert [p.ticker for p in b["ev_ebit"].used] == ["A", "B"]
    # EV/EBITDA: 8.0, 9.0, 10.0 x EBITDA 250 = 2,000, 2,250, 2,500; equity 1,750,
    # 2,000, 2,250; / 100.
    assert b["ev_ebitda"].company_figure == 250
    assert _per_share(b["ev_ebitda"]) == [17.50, 20.00, 22.50]
    # P/E is an equity multiple: 16, 18, 20 x EPS 2.00 = 32, 36, 40, no EV step.
    pe = b["pe"]
    assert _per_share(pe) == [32.00, 36.00, 40.00]
    assert pe.median.enterprise_value is None and pe.median.equity_value is None


def test_company_losses_are_not_meaningful_and_not_plotted():
    loss = mu.Financials("C", 2025, revenue=1000, operating_income=-20, depreciation=50,
                         eps_diluted=-0.4, long_term_debt=300, short_term_debt=100, cash=150,
                         shares=100)
    b = _bars(loss)
    assert b["ev_revenue"].plotted
    for key in ("ev_ebit", "pe"):
        assert b[key].status == mu.NOT_MEANINGFUL and not b[key].plotted and b[key].low is None
    assert "operating income (EBIT) is -20.00 USD" in b["ev_ebit"].reason
    assert "a multiple of a loss" in b["pe"].reason
    # EBITDA = -20 + 50 = 30 is positive, so EV/EBITDA still has a bar.
    assert b["ev_ebitda"].plotted and b["ev_ebitda"].company_figure == 30
    rows = mu.football_field(list(b.values()), None, None)
    nm = next(r for r in rows if r.label == "EV/EBIT")
    assert nm.low is None and nm.reason == "not meaningful: operating income below zero"


def test_peers_without_a_close_or_a_share_count_are_named_with_the_reason():
    no_price = mu.Financials("N", 2025, revenue=100, operating_income=10, depreciation=1,
                             eps_diluted=1, long_term_debt=0, short_term_debt=0, cash=0, shares=10)
    no_shares = mu.Financials("S", 2025, revenue=100, operating_income=10, depreciation=1,
                              eps_diluted=1, long_term_debt=0, short_term_debt=0, cash=0, price=5)
    b = _bars(peers=(no_price, no_shares))
    reasons = {p.ticker: p.reason for p in b["ev_ebit"].peers}
    assert reasons == {"N": "no stored close", "S": "no cover-page share count, so no market value"}
    assert b["ev_ebit"].status == mu.NOT_AVAILABLE
    # P/E needs no share count: S's 5 / 1 = 5.0 x C's EPS 2.00 = $10.00.
    assert _per_share(b["pe"]) == [10.0, 10.0, 10.0]


def test_coca_cola_ev_ebit_range_by_hand(wh):
    # docs/WORKED_EXAMPLE.md, step 7. Coca-Cola's five nearest peers are Merck,
    # J&J, Union Pacific, IBM and Verizon; Merck, J&J and IBM tag no operating
    # income, so the EV/EBIT range rests on Union Pacific and Verizon.
    model = pr.load(wh)
    peers = [p.ticker for p in model.peers["KO"]]
    assert peers == ["MRK", "JNJ", "UNP", "IBM", "VZ"]
    v = mu.value(wh, "KO", peers)
    assert v.as_of == "2026-12-21"
    bar = next(b for b in v.bars if b.method.key == "ev_ebit")
    assert [p.ticker for p in bar.used] == ["UNP", "VZ"]
    # Union Pacific: close $282.65 x 594,250,416 shares = $167,964.9m; EV = 167,964.9
    #   + debt 30,294 + 1,520 - cash 1,266 = $198,512.9m; / EBIT 9,846 = 20.162x
    #   (Union Pacific tags no preferred stock, minority interest or short-term
    #   investments, so its bridge is unchanged.)
    # Verizon: $50.18 x 4,144,598,336 = $207,975.9m; EV = 207,975.9 + 139,532
    #   + 18,618 + noncontrolling interests 1,281 - 19,048 = $348,358.9m;
    #   / EBIT 29,259 = 11.906x (11.862x before the bridge)
    # Median of two = (20.162 + 11.906) / 2 = 16.034x.
    assert [round(p.value, 3) for p in bar.used] == [20.162, 11.906]
    assert round(bar.median.multiple, 3) == 16.034
    # Coca-Cola: EBIT 13,762; debt 42,119 + 3,373 = 45,492; noncontrolling
    # interests 2,106; cash 10,270; short-term investments 3,602;
    # 4,301,902,335 shares. Net claims 45,492 + 2,106 - 10,270 - 3,602 = 33,726.
    #   low    11.906 x 13,762 = 163,851.0; - 33,726 = 130,125.0; / 4,301.9 = $30.25
    #   median 16.034 x 13,762 = 220,658.7; equity 186,932.7; $43.45
    #   high   20.162 x 13,762 = 277,466.4; equity 243,740.4; $56.66
    assert round(bar.low.enterprise_value / 1e6, 1) == 163851.0
    assert round(bar.median.equity_value / 1e6, 1) == 186932.7
    assert [round(p.per_share, 2) for p in (bar.low, bar.median, bar.high)] == [30.25, 43.45, 56.66]


def test_removing_the_ebit_tag_makes_the_bar_not_meaningful(extract_copy):
    from equity_desk import valuation as val
    from equity_desk.views.football import football

    drop_tag(extract_copy, "KO", "OperatingIncomeLoss")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    peers = ["MRK", "JNJ", "UNP", "IBM", "VZ"]
    bars = {b.method.key: b for b in mu.value(con, "KO", peers).bars}
    for key in ("ev_ebit", "ev_ebitda"):     # EBITDA needs operating income too
        assert bars[key].status == "not meaningful" and bars[key].low is None
        assert "operating income" in bars[key].reason and "not tagged" in bars[key].reason
    assert bars["ev_revenue"].plotted and bars["pe"].plotted
    fig, detail = football(con, val.company_inputs(con, "KO"), {}, peers)
    bar_rows = {y for t in fig.data if t.type == "bar" for y in t.y}
    assert "EV/EBIT" not in bar_rows and "EV/Revenue" in bar_rows
    notes = [a.text for a in fig.layout.annotations]
    assert "not meaningful: operating income not tagged" in notes
    assert "not meaningful" in str(detail)


def test_traded_range_is_the_lowest_low_and_highest_high_of_52_weeks(wh):
    lo, hi, first, last = mu.traded_range(wh, "KO")
    want = wh.execute("SELECT min(low), max(high) FROM raw.prices WHERE symbol = 'KO' "
                      "AND date > DATE '2026-12-21' - INTERVAL 52 WEEK").fetchone()
    assert (lo, hi) == want and last == "2026-12-21" and first >= "2025-12-23"



def test_traded_range_without_a_price_is_none(wh_unpriced):
    assert mu.traded_range(wh_unpriced, "NVDA") is None


def test_dcf_row_spans_the_sensitivity_grid():
    r = mu.dcf_range([[10.0, 12.0, None], [8.0, 11.0, 15.0]], 11.0)
    assert (r.low, r.mid, r.high) == (8.0, 11.0, 15.0) and "5 WACC" in r.detail


def test_every_peer_has_its_own_stored_prices(wh):
    """Every company in the universe has ten years of prices, so every peer's
    multiple is measured on its own close (the separate one-year peer files
    are gone)."""
    model = pr.load(wh)
    peers = {p.ticker for t in config.COMPANIES for p in model.peers.get(t, [])}
    priced = {s for (s,) in wh.execute(
        "SELECT DISTINCT symbol FROM raw.prices WHERE asset_class = 'stock'").fetchall()}
    assert peers and peers <= priced
    assert priced == set(config.COMPANIES)
    tables = {t for (t,) in wh.execute("SELECT table_name FROM duckdb_tables() "
                                       "WHERE schema_name = 'raw'").fetchall()}
    assert "peer_prices" not in tables


def test_how_it_works_quotes_coca_colas_football_field(wh):
    from pathlib import Path

    from equity_desk import valuation as val
    how = " ".join((Path(__file__).resolve().parents[1] / "docs" / "HOW_IT_WORKS.md")
                   .read_text(encoding="utf-8").split())
    inputs = val.company_inputs(wh, "KO")
    a = inputs.assumptions()
    dcf = mu.dcf_range(val.sensitivity(inputs.base, a).values, val.dcf(inputs.base, a).per_share)
    bars = {b.method.key: b for b in mu.value(wh, "KO", ["MRK", "JNJ", "UNP", "IBM", "VZ"]).bars}
    lo, hi, _, _ = mu.traded_range(wh, "KO")
    rng = lambda b: f"${b.low.per_share:.2f} to ${b.high.per_share:,.2f}"   # noqa: E731
    for text in (f"DCF ${dcf.low:.2f} to ${dcf.high:.2f} (base ${dcf.mid:.2f})",
                 f"EV/Revenue {rng(bars['ev_revenue'])}", f"EV/EBIT {rng(bars['ev_ebit'])}",
                 f"EV/EBITDA ${bars['ev_ebitda'].low.per_share:.2f} (Verizon is the only peer",
                 f"P/E {rng(bars['pe'])}", f"traded range ${lo:.2f} to ${hi:.2f}",
                 f"close at ${inputs.price:.2f}"):
        assert text in how, text
    assert [p.ticker for p in bars["ev_ebitda"].used] == ["VZ"]
