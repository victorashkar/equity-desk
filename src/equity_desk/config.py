"""Paths and the research universe used by the fetch script and the app."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("EQUITY_DESK_DATA", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"          # full API responses, not committed
EXTRACT_DIR = DATA_DIR / "extract"  # trimmed, committed extract used by tests and CI
DB_PATH = DATA_DIR / "equity_desk.duckdb"

# Five large US filers from different industries. These are the hand-checked
# fixture companies named in docs/DESIGN.md. The universe grows in later steps.
COMPANIES = {
    "AAPL": 320193,   # Apple Inc., computers and phones
    "MSFT": 789019,   # Microsoft Corp., software
    "KO": 21344,      # Coca-Cola Co., beverages
    "JNJ": 200406,    # Johnson & Johnson, pharmaceuticals and medical devices
    "WMT": 104169,    # Walmart Inc., retail
}

# Exchange-traded funds and crypto pairs shown next to the stocks.
ETFS = ["SPY", "QQQ"]
CRYPTO = ["BTCUSDT", "ETHUSDT"]

# SEC asks automated clients to send a descriptive User-Agent with a contact.
# Set SEC_USER_AGENT to your own "name email" before fetching.
SEC_USER_AGENT = os.environ.get(
    "SEC_USER_AGENT", "equity-desk research script admin@example.com"
)
