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
DB_PATH = Path(os.environ.get("EQUITY_DESK_DB", DATA_DIR / "equity_desk.duckdb"))
# Data whose terms do not allow passing it on (CoinGecko): fetched with the
# user's own key, kept on their machine, ignored by git (tests/test_local_data.py).
LOCAL_DIR = DATA_DIR / "local"
# Watchlists are user data, so they live in their own SQLite file: the warehouse
# above is rebuilt from the extract and opened read-only by the app.
WATCHLIST_DB = Path(os.environ.get("EQUITY_DESK_WATCHLISTS", DATA_DIR / "watchlists.sqlite"))
# Which rule settings were tried on each symbol and when a holdout was opened
# (holdout.py): the user's own record, kept across rebuilds like the watchlists.
RULE_LOG_DB = Path(os.environ.get("EQUITY_DESK_RULE_LOG", DATA_DIR / "rule_tests.sqlite"))

# The weekly reports (weekly_report.py). The user's own weeks hold the ideas they
# ran, so they stay local; the committed examples are beside the other results.
WEEKLY_DIR = Path(os.environ.get("EQUITY_DESK_WEEKLY", DATA_DIR / "weekly"))
WEEKLY_EXAMPLES = ROOT / "results" / "weekly"

# The research universe: about 100 large US filers chosen from the SEC ticker
# map by the rule in universe.py and stored in data/universe.csv.
UNIVERSE_FILE = DATA_DIR / "universe.csv"
# Published reference tables committed with the code (data/reference/README.md):
# interest coverage to a synthetic rating and default spread.
RATINGS_FILE = ROOT / "data" / "reference" / "coverage_ratings.csv"


def _load_universe() -> dict[str, int]:
    from .universe import read_universe
    return {m.ticker: m.cik for m in read_universe(UNIVERSE_FILE)}


COMPANIES: dict[str, int] = _load_universe()

# Five large US filers from different industries, hand-checked against their
# 10-Ks in the tests (docs/DESIGN.md).
FIXTURE_COMPANIES = {
    "AAPL": 320193,   # Apple Inc., computers and phones
    "MSFT": 789019,   # Microsoft Corp., software
    "KO": 21344,      # Coca-Cola Co., beverages
    "JNJ": 200406,    # Johnson & Johnson, pharmaceuticals and medical devices
    "WMT": 104169,    # Walmart Inc., retail
}
# Ten years of daily prices are fetched for every company in the universe
# (fetch.py), the fixture companies first. They feed the multiples of the
# valuation snapshot and the screener, the beta regression on SPY, the peer
# multiples and the valuation backtest.
PRICE_STOCKS = list(FIXTURE_COMPANIES) + [t for t in COMPANIES if t not in FIXTURE_COMPANIES]

# Exchange-traded funds and crypto pairs shown next to the stocks.
ETFS = ["SPY", "QQQ"]
CRYPTO = ["BTCUSDT", "ETHUSDT"]

# SEC asks automated clients to send a descriptive User-Agent with a contact.
# Set SEC_USER_AGENT to your own "name email" before fetching.
SEC_USER_AGENT = os.environ.get(
    "SEC_USER_AGENT", "equity-desk research script admin@example.com"
)
