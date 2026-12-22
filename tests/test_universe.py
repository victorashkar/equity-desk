"""The universe rule, on hand-made submissions and on the committed universe file."""

from collections import Counter
from datetime import date

from equity_desk import config
from equity_desk.universe import read_universe, select_universe, sic_division, skip_reason

AS_OF = date(2026, 12, 22)


def sub(state="CA", sic="3571", forms=(("10-K", "2026-11-03"),), name="Toy Co"):
    """Synthetic submissions JSON with only the fields the rule reads."""
    return {"name": name, "sic": sic, "sicDescription": "x",
            "addresses": {"business": {"stateOrCountry": state}},
            "filings": {"recent": {"form": [f for f, _ in forms],
                                   "filingDate": [d for _, d in forms]}}}


def test_sic_divisions():
    assert sic_division("3571") == "D"     # Apple, electronic computers: manufacturing
    assert sic_division("6021") == "H"     # national commercial banks: finance
    assert sic_division("7372") == "I"     # prepackaged software: services
    assert sic_division("5331") == "G"     # variety stores: retail
    assert sic_division("") is None
    assert sic_division("1900") is None    # 1800-1999 is not assigned to a division


def test_skip_reasons():
    assert skip_reason(sub(), AS_OF) is None
    assert "outside the US" in skip_reason(sub(state="X0"), AS_OF)   # X0 = United Kingdom
    assert "no 10-K" in skip_reason(sub(forms=(("20-F", "2026-03-01"),)), AS_OF)
    # 2025-11-16 is 401 days before 2026-12-22: too old. 2025-11-17 (400 days) still counts.
    assert "more than 400 days" in skip_reason(sub(forms=(("10-K", "2025-11-16"),)), AS_OF)
    assert skip_reason(sub(forms=(("10-K", "2025-11-17"),)), AS_OF) is None
    assert skip_reason(sub(sic=""), AS_OF) == "no SIC code"


def test_select_walks_in_order_skips_share_classes_and_caps_divisions():
    ticker_map = {
        "0": {"cik_str": 1, "ticker": "AAA", "title": "A"},
        "1": {"cik_str": 1, "ticker": "AAB", "title": "A"},   # second share class of CIK 1
        "2": {"cik_str": 2, "ticker": "BBB", "title": "B"},   # foreign filer
        "3": {"cik_str": 3, "ticker": "CCC", "title": "C"},   # manufacturing, over the cap
        "4": {"cik_str": 4, "ticker": "DDD", "title": "D"},   # bank
        "5": {"cik_str": 5, "ticker": "EEE", "title": "E"},   # never reached: size is 2
    }
    subs = {1: sub(sic="3571"), 2: sub(state="X0"), 3: sub(sic="2834"), 4: sub(sic="6021"),
            5: sub(sic="7372")}
    asked = []

    def get(cik):
        asked.append(cik)
        return subs[cik]

    chosen, skipped = select_universe(ticker_map, get, AS_OF, size=2, per_division=1)
    assert [(m.ticker, m.division) for m in chosen] == [("AAA", "D"), ("DDD", "H")]
    assert [s["ticker"] for s in skipped] == ["BBB", "CCC"]
    assert "division D already has 1" in skipped[1]["reason"]
    assert asked == [1, 2, 3, 4]       # stops once the list is full; CIK 1 fetched once


def test_committed_universe_follows_the_rule():
    members = read_universe(config.UNIVERSE_FILE)
    assert len(members) == 100
    assert len({m.cik for m in members}) == 100
    assert [m.rank for m in members] == sorted(m.rank for m in members)
    assert max(Counter(m.division for m in members).values()) <= 25
    assert all(m.business_state not in ("", None) and len(m.business_state) == 2 for m in members)
    assert all(m.last_10k >= "2025-11-17" for m in members)
    # The five hand-checked companies are inside the universe by the rule itself.
    assert set(config.FIXTURE_COMPANIES) <= {m.ticker for m in members}
    assert config.COMPANIES == {m.ticker: m.cik for m in members}
