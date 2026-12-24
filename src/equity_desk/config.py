"""Paths and the research universe used by the fetch script and the app."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("EQUITY_DESK_DATA", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"          # full API responses, not committed
EXTRACT_DIR = DATA_DIR / "extract"  # trimmed, committed extract used by tests and CI
# Filing passages for every company (library.py); committed. The passages of
# the five fixture companies are also kept in EXTRACT_DIR / "filings".
LIBRARY_DIR = DATA_DIR / "library"
DB_PATH = DATA_DIR / "equity_desk.duckdb"
# Watchlists are user data, so they live in their own SQLite file: the warehouse
# above is rebuilt from the extract and opened read-only by the app.
WATCHLIST_DB = Path(os.environ.get("EQUITY_DESK_WATCHLISTS", DATA_DIR / "watchlists.sqlite"))

# The research universe: about 100 large US filers chosen from the SEC ticker
# map by the rule in universe.py and stored in data/universe.csv.
UNIVERSE_FILE = DATA_DIR / "universe.csv"


def _load_universe() -> dict[str, int]:
    from .universe import read_universe
    return {m.ticker: m.cik for m in read_universe(UNIVERSE_FILE)}


COMPANIES: dict[str, int] = _load_universe()

# Five large US filers from different industries, hand-checked against their
# 10-Ks in the tests (docs/DESIGN.md). Daily prices are fetched for these.
FIXTURE_COMPANIES = {
    "AAPL": 320193,   # Apple Inc., computers and phones
    "MSFT": 789019,   # Microsoft Corp., software
    "KO": 21344,      # Coca-Cola Co., beverages
    "JNJ": 200406,    # Johnson & Johnson, pharmaceuticals and medical devices
    "WMT": 104169,    # Walmart Inc., retail
}
PRICE_STOCKS = list(FIXTURE_COMPANIES)

# The five nearest peers by financial profile (peers.py) of each priced company
# that has no full price history of its own. One year of daily prices is fetched
# for them, only so the football-field chart (multiples.py) can value the
# priced companies on their peers' multiples; they are kept in their own table
# (raw.peer_prices) and change no other figure. tests/test_multiples.py checks
# that this list still holds the current nearest peers.
PEER_PRICE_STOCKS = [
    "MRK", "UNP", "IBM", "VZ",                 # peers of KO (and JNJ)
    "MA", "NFLX", "TJX", "HD", "SPG",          # peers of AAPL
    "GOOGL", "META", "MU", "PLD", "NEM",       # peers of MSFT
    "PG", "SPGI", "CMCSA", "TMO",              # peers of JNJ
    "CVS", "UPS", "PWR", "COST",               # peers of WMT
]

# Exchange-traded funds and crypto pairs shown next to the stocks.
ETFS = ["SPY", "QQQ"]
CRYPTO = ["BTCUSDT", "ETHUSDT"]

# SEC asks automated clients to send a descriptive User-Agent with a contact.
# Set SEC_USER_AGENT to your own "name email" before fetching.
SEC_USER_AGENT = os.environ.get(
    "SEC_USER_AGENT", "equity-desk research script admin@example.com"
)
