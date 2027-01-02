"""The navbar company search's ranking (company_search.py): the scoring
function tier by tier, hand-made companies, and the stored 100.
tests/test_app_search.py covers the popup and the callbacks."""

from datetime import date

import pytest

from equity_desk import company_search as cs
from equity_desk import queries

# Hand-made companies: the SIC codes put them in divisions D (2000-3999),
# H (6000-6799) and I (7000-8999).
TOY = [
    {"ticker": "WELL", "name": "WELLTOWER INC.", "sic": "6798", "sic_description": "Real Estate Investment Trusts"},
    {"ticker": "WFC", "name": "WELLS FARGO & COMPANY/MN", "sic": "6021", "sic_description": "National Commercial Banks"},
    {"ticker": "KO", "name": "COCA COLA CO", "sic": "2080", "sic_description": "Beverages"},
    {"ticker": "BAC", "name": "BANK OF AMERICA CORP /DE/", "sic": "6021", "sic_description": "National Commercial Banks"},
    {"ticker": "JPM", "name": "JPMORGAN CHASE & CO", "sic": "6021", "sic_description": "National Commercial Banks"},
    {"ticker": "BRK-B", "name": "BERKSHIRE HATHAWAY INC", "sic": "6331", "sic_description": "Fire, Marine & Casualty Insurance"},
    {"ticker": "MA", "name": "Mastercard Inc", "sic": "7389", "sic_description": "Services-Business Services, NEC"},
    {"ticker": "MAR", "name": "MARRIOTT INTERNATIONAL INC /MD/", "sic": "7011", "sic_description": "Hotels & Motels"},
    {"ticker": "AMT", "name": "AMERICAN TOWER CORP /MA/", "sic": "6798", "sic_description": "Real Estate Investment Trusts"},
]
CLOSES = {"KO": (date(2026, 12, 21), 92.78), "WELL": (date(2026, 12, 23), 262.81)}


def tickers(result):
    return [m.ticker for m in result.matches]


@pytest.fixture
def toy():
    return cs.CompanyFinder(TOY, CLOSES)


# ---------------------------------------------------------------- the scoring function

def test_each_tier_scores_as_documented():
    s = cs.score
    assert s("ko", "KO", "COCA COLA CO", "Beverages") == (1000, "ticker")
    assert s("KO ", "KO", "COCA COLA CO", "Beverages") == (1000, "ticker")   # case and spaces
    assert s("brk.b", "BRK-B", "BERKSHIRE HATHAWAY INC", None) == (1000, "ticker")
    # MAR has one letter beyond "ma": 900 - 1.
    assert s("ma", "MAR", "MARRIOTT INTERNATIONAL INC /MD/", "Hotels & Motels") == (899, "ticker")
    assert s("coca", "KO", "COCA COLA CO", "Beverages") == (700, "name")
    assert s("coca-cola", "KO", "COCA COLA CO", "Beverages") == (700, "name")
    assert s("cola", "KO", "COCA COLA CO", "Beverages") == (600, "name")
    assert s("fargo wells", "WFC", "WELLS FARGO & COMPANY/MN", None) == (600, "name")
    assert s("bank", "JPM", "JPMORGAN CHASE & CO", "National Commercial Banks") == (300, "business line")
    assert s("bev", "KO", "COCA COLA CO", "Beverages") == (300, "business line")
    # No match, an empty query, and a two-word query is never a ticker prefix.
    assert s("pepsi", "KO", "COCA COLA CO", "Beverages") is None
    assert s("  ", "KO", "COCA COLA CO", "Beverages") is None
    assert s("k o", "KOX", "Something", None) is None
    # The SEC's state suffix is not part of the name: "ma" does not find
    # American Tower through "/MA/", nor "mn" Wells Fargo.
    assert s("ma", "AMT", "AMERICAN TOWER CORP /MA/", "Real Estate Investment Trusts") is None
    assert s("mn", "WFC", "WELLS FARGO & COMPANY/MN", "National Commercial Banks") is None


def test_words_and_compact():
    assert cs.words("AT&T INC.") == ["at", "t", "inc"]
    assert cs.name_words("COSTCO WHOLESALE CORP /NEW") == ["costco", "wholesale", "corp"]
    assert cs.name_words("SOUTHERN COPPER CORP/") == ["southern", "copper", "corp"]
    assert cs.compact("BRK-B") == "brkb"


# ---------------------------------------------------------------- the ranking, hand-made cases

def test_a_ticker_that_is_also_a_word_comes_first(toy):
    # "well" is Welltower's ticker and the start of Wells Fargo's name: the
    # exact ticker (1000) ranks above the name (700).
    r = toy.search("well")
    assert tickers(r) == ["WELL", "WFC"]
    assert [(m.score, m.reason) for m in r.matches] == [(1000, "ticker"), (700, "name")]
    assert r.message == "2 companies match “well”."


def test_coca_finds_ko(toy):
    r = toy.search("coca")
    assert tickers(r) == ["KO"] and r.total == 1
    ko = r.matches[0]
    assert (ko.name, ko.division, ko.close, ko.close_date) == (
        "COCA COLA CO", "Manufacturing", 92.78, "2026-12-21")
    assert r.message == "1 company matches “coca”."


def test_bank_lists_the_banks(toy):
    # Bank of America by name (700), then the two other National Commercial
    # Banks by business line (300), in ticker order; Welltower, a REIT, is not one.
    r = toy.search("bank")
    assert tickers(r) == ["BAC", "JPM", "WFC"]
    assert [m.score for m in r.matches] == [700, 300, 300]
    assert {m.division for m in r.matches} == {"Finance, insurance and real estate"}


def test_no_match_gives_a_message_not_an_empty_list(toy):
    r = toy.search("pepsi")
    assert r.matches == [] and r.total == 0
    assert r.message == ("No company or crypto pair matches “pepsi”. Try a ticker (KO), part of a "
                         "name (coca) or a business line (bank).")
    # An empty box is not a search: no list and nothing to announce.
    assert toy.search("").message == "" and toy.search(None).matches == []


def test_ticker_prefix_ranks_shorter_tickers_first(toy):
    # "ma": MA exactly, MAR by prefix (899), Mastercard's own name already
    # counted; Marriott's /MD/ and American Tower's /MA/ suffixes do not match.
    assert tickers(toy.search("ma")) == ["MA", "MAR", "BRK-B"]       # BRK-B: "Marine" (300)


def test_at_most_eight_are_shown_and_the_rest_counted():
    many = [{"ticker": f"B{i:02d}", "name": f"Bank number {i}", "sic": "6021",
             "sic_description": "National Commercial Banks"} for i in range(11)]
    r = cs.CompanyFinder(many).search("bank")
    assert len(r.matches) == 8 and r.total == 11
    assert tickers(r) == [f"B{i:02d}" for i in range(8)]
    assert r.message == ("11 companies match “bank”; the first 8 are shown. "
                         "Type more to narrow the list.")
    assert r.matches[0].close is None                 # no stored price


# ---------------------------------------------------------------- on the stored 100

def test_on_the_stored_companies(wh):
    finder = cs.CompanyFinder(queries.companies(wh), queries.latest_closes(wh))
    assert tickers(finder.search("coca")) == ["KO"]
    # Two banks by name, four more by the SEC's National/State Commercial Banks.
    assert tickers(finder.search("bank")) == ["BAC", "BNY", "C", "COF", "JPM", "WFC"]
    assert tickers(finder.search("well")) == ["WELL", "WFC"]
    # Cloudflare's ticker is NET; Netflix's name starts with it; Arista and
    # Palo Alto Networks have a word that does.
    assert tickers(finder.search("net")) == ["NET", "NFLX", "ANET", "PANW"]
    assert tickers(finder.search("at&t")) == ["T"]
    assert finder.search("services").total == 32
    assert len(finder.search("services").matches) == 8
    assert finder.search("zzz").matches == []


def test_latest_closes_are_the_last_stored_close(wh):
    closes = queries.latest_closes(wh)
    for symbol in ("KO", "AAPL", "BTCUSDT"):
        rows = queries.price_history(wh, symbol)
        last = [r for r in rows if r[4] is not None][-1]
        assert closes[symbol] == (last[0], last[4])
    assert all(t in closes for t in (c["ticker"] for c in queries.companies(wh)))
