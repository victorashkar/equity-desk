# Data sources

All data is public and fetched by `python -m equity_desk.fetch`. Full responses
are cached under `data/raw/` (not committed). A trimmed extract is committed
under `data/extract/` so tests and CI run offline. `data/extract/manifest.json`
lists every extract file with its exact source URL and retrieval timestamp.

The committed extract was retrieved on **2026-12-22**.

| Source | URL pattern | Licence / terms | What is kept in the extract |
|---|---|---|---|
| SEC EDGAR XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | US government public data, free reuse. SEC fair-access policy: at most 10 requests per second and a descriptive User-Agent. | Facts from annual reports (10-K, 10-K/A, 10-KT) for the us-gaap tags in `src/equity_desk/concepts.py`, plus the cover-page share count. Each fact keeps its accession number, form, filing date and period. |
| SEC EDGAR submissions | `https://data.sec.gov/submissions/CIK##########.json` | US government public data, free reuse | Company name, SIC code and description, fiscal year end, and the 40 most recent 10-K and 10-Q filings (accession number, dates, primary document). |
| SEC ticker map | `https://www.sec.gov/files/company_tickers.json` | US government public data, free reuse | Rows for the universe tickers. |
| US Treasury daily par yield curve | `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv` | US government public data, free reuse | The full CSV for 2025 and 2026, every maturity as published. |
| Yahoo Finance chart endpoint | `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5y&interval=1d&events=split` | Unofficial endpoint for personal, non-commercial use. Not a licensed feed. | Five years of daily open, high, low, close, split-adjusted close and volume for AAPL, MSFT, KO, JNJ, WMT, SPY and QQQ, and split events (WMT 3-for-1 on 2024-02-26). |
| Binance public market data | `https://data-api.binance.vision/api/v3/klines?symbol={pair}&interval=1d&limit=1000` | Binance terms of use, personal non-commercial use | 1000 closed daily candles for BTCUSDT and ETHUSDT. The still-open candle of the current day is dropped. |

## Universe

The first version covers five large US filers from different industries, the
hand-checked fixture set from `docs/DESIGN.md`:

| Ticker | CIK | Company | Fiscal year ends |
|---|---|---|---|
| AAPL | 320193 | Apple Inc. | last Saturday of September |
| MSFT | 789019 | Microsoft Corp. | 30 June |
| KO | 21344 | The Coca-Cola Company | 31 December |
| JNJ | 200406 | Johnson & Johnson | Sunday nearest 31 December |
| WMT | 104169 | Walmart Inc. | 31 January |

The universe will grow to about 100 filers for the screener (see `docs/ROADMAP.md`).

## Refreshing

```bash
export SEC_USER_AGENT="Your Name your.email@example.com"   # SEC asks for a contact
python -m equity_desk.fetch            # uses data/raw cache where present
python -m equity_desk.fetch --refresh  # download everything again
```

## Rules this project follows

- A figure that is not in the filings is shown as "not available". It is never
  estimated, interpolated or replaced with zero.
- Prices are stored as published. Days the feed leaves empty stay empty.
- Nothing here is synthetic, except the small hand-made dictionaries inside the
  unit tests, which are labelled as such in the test code.
