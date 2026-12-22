# equity-desk

A local equity research terminal built on public data: SEC EDGAR XBRL facts,
public daily prices for stocks, ETFs and crypto, and US Treasury yields. Every
figure it shows keeps its XBRL tag, accession number, source URL and retrieval
date. A figure the filings do not contain is shown as "not available", never
estimated.

Research and education only. Not investment advice.

![Company view, dark mode, Apple Inc. from the 2026-12-22 extract](docs/company-view-dark.png)

## Problem

A student or junior analyst doing equity research jumps between a screener, a
spreadsheet DCF, a chart site and the filings themselves, and none of those
tools shows where a number came from. When two sites disagree on a margin there
is no way to see which tag, which filing or which fiscal year each one used.

equity-desk keeps the whole chain in one local database: filing fact, chosen
tag, ratio formula, and the screen that shows it.

## Approach

1. **Fetch** (`python -m equity_desk.fetch`): a rate-limited client with the
   User-Agent SEC asks for downloads company facts, submissions, Treasury
   yields, Yahoo daily prices and Binance daily candles. Every response is
   cached with its URL and retrieval time. A trimmed extract is committed under
   `data/extract/` (see [docs/DATA.md](docs/DATA.md)).
2. **Normalise** (`xbrl_normalise.py`): a dictionary of 25 concepts maps each to
   candidate us-gaap tags in priority order. Only full-year facts from annual
   reports are kept, the latest filing wins when a year is restated, and the
   superseded values stay in a history table.
3. **Load and compute** (`warehouse.py`, `sql/*.sql`): DuckDB with `raw`,
   `staging` and `mart` schemas. Ratios (margins, ROE, ROIC, growth and CAGR,
   free cash flow, leverage, liquidity) and the valuation snapshot (market cap,
   EV, P/E, EV/EBIT, FCF yield) are plain SQL, each with its formula as text.
   A NULL input gives a NULL ratio.
4. **Check**: tests recompute ratios by hand from the 10-K figures for five
   companies, and the benchmark recomputes every ratio in independent Python.
5. **Show** (`app.py`): a Dash page with the three statements (hover a line for
   its meaning, a value for its tag and accession), ratios with formulas, a
   candlestick chart for any stored stock, ETF or crypto pair, the latest
   filings with links to EDGAR, and a footer with data age.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        SEC[SEC EDGAR<br/>company facts, submissions]
        TSY[US Treasury<br/>yield curve CSV]
        YF[Yahoo chart endpoint<br/>stocks and ETFs]
        BN[Binance public API<br/>crypto candles]
    end
    SEC & TSY & YF & BN --> ING[ingest.PoliteClient<br/>rate limit, retries, cache,<br/>URL + retrieval date]
    ING --> RAWC[(data/raw<br/>full responses)]
    ING --> EXT[(data/extract<br/>trimmed, committed,<br/>manifest.json)]
    EXT --> NORM[xbrl_normalise<br/>concept dictionary,<br/>latest filing wins]
    EXT --> PR[prices<br/>gap, jump, split checks]
    NORM --> DB[(DuckDB<br/>raw / staging / mart)]
    PR --> DB
    DB --> SQL[sql/ratios, valuation_snapshot,<br/>freshness]
    SQL --> DB
    DB --> APP[Dash app<br/>Company view]
    DB --> BENCH[bench<br/>reconciliation, coverage, latency]
```

| Module | Responsibility |
|---|---|
| `ingest.py` | Polite HTTP client: rate limit, retries with backoff, on-disk cache with provenance |
| `fetch.py` | Download every source and write the trimmed extract and its manifest |
| `concepts.py` | The 25-concept dictionary: tags, statement, unit, plain-English explanation |
| `xbrl_normalise.py` | One value per concept and fiscal year, history of restated values, missing list |
| `prices.py` | Load stock, ETF and crypto series; report gaps, unexplained jumps and splits |
| `warehouse.py` + `sql/` | Build DuckDB schemas and the ratio, valuation and freshness marts |
| `queries.py` | Read-only queries and number formatting for the app |
| `app.py` | Dash Company view |
| `refresh.py` | Fetch then build in one command, with an offline dry run |
| `bench.py` | Measurement program |

## Results

Produced by `python -m equity_desk.bench` on the committed extract (retrieved
2026-12-22; five companies, 6,426 annual XBRL facts, 10,776 daily price rows).
Full output: [results/benchmark.json](results/benchmark.json).

| Measure | Result |
|---|---|
| Ratio reconciliation: SQL ratios equal to an independent Python recomputation from the XBRL facts (tolerance 0.0001, or $1 for amounts) | 1,248 of 1,248 (100%); 104 of them are missing in both |
| XBRL concept coverage, latest fiscal year, 25 concepts | 92.0% overall |
| Warehouse build from the extract | median 242 ms (5 runs) |
| All queries behind one Company view | median 6.1 ms, p95 7.0 ms (40 runs) |

Concepts not found for the latest fiscal year:

| Company | Fiscal year | Found | Missing |
|---|---|---|---|
| AAPL | 2026 | 24/25 | interest expense (Apple stopped tagging it separately) |
| JNJ | 2025 | 23/25 | operating income (J&J reports no such line), dividends paid |
| KO | 2025 | 23/25 | R&D, total liabilities |
| MSFT | 2026 | 23/25 | SG&A, depreciation |
| WMT | 2026 | 22/25 | gross profit, R&D, total liabilities |

Timings are from one Apple Silicon laptop and will differ on other machines.
The hand-checked tests (`tests/test_ratios_handchecked.py`) compare gross
margin, ROE and free cash flow for FY2024 of all five companies, and EV/EBIT for
Apple and Coca-Cola, with the arithmetic written in the test comments.

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                                   # 43 tests, offline, on the committed extract
python -m equity_desk.refresh --offline  # build data/equity_desk.duckdb from the extract
python -m equity_desk.app                # open http://127.0.0.1:8050
python -m equity_desk.bench              # writes results/benchmark.json

# Download fresh data (SEC asks for a contact in the User-Agent):
export SEC_USER_AGENT="Your Name your.email@example.com"
python -m equity_desk.refresh
```

How each number is built is explained without code in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). Planned work is in
[docs/ROADMAP.md](docs/ROADMAP.md) and the design in [docs/DESIGN.md](docs/DESIGN.md).

## Limitations

- Five companies so far. The screener, DCF, indicators, peer graph and the cited
  assistant described in the design are not built yet (see the roadmap).
- Annual (10-K) figures only; quarterly data is not loaded.
- One tag is chosen per concept. Companies split debt differently, so
  "short-term debt" is the current portion of long-term debt where that is what
  is tagged, and commercial paper is not added. Debt-based ratios are therefore
  not strictly comparable across companies.
- Walmart does not tag gross profit; its gross margin is derived as revenue minus
  cost of sales, and the formula text says so.
- Market multiples use the latest stored close and the latest cover-page share
  count, which can be a few weeks apart.
- Yahoo's chart endpoint is unofficial and for personal use; Binance data is
  under Binance's terms. Neither is a licensed market data feed.
- Fiscal year labels follow the calendar year in which the year ends (Walmart's
  year to 31 January 2025 is FY2025, as Walmart names it).
