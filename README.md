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

1. **Choose the universe** (`python -m equity_desk.universe`): walk the SEC
   ticker map from the top (largest companies first), keep companies with a US
   business address, an SIC code and a 10-K filed in the last 400 days, at most
   25 per SIC division, until there are 100. The list is in
   [data/universe.csv](data/universe.csv) and every skipped company, with the
   reason, in [data/universe_skipped.csv](data/universe_skipped.csv).
2. **Fetch** (`python -m equity_desk.fetch`): a rate-limited client with the
   User-Agent SEC asks for downloads company facts and submissions for the 100
   companies, Treasury yields, Yahoo daily prices and Binance daily candles.
   Every response is cached with its URL and retrieval time. A trimmed extract
   is committed under `data/extract/` (see [docs/DATA.md](docs/DATA.md)).
3. **Normalise** (`xbrl_normalise.py`): a dictionary of 25 concepts maps each to
   candidate us-gaap tags in priority order. Only full-year facts from annual
   reports are kept, the latest filing wins when a year is restated, and the
   superseded values stay in a history table. Three concepts have a stated
   derivation that is used only when the company does not tag the concept:
   total liabilities from the balance sheet identity, SG&A as selling and
   marketing plus G&A, and short-term debt as current long-term debt plus
   short-term borrowings or commercial paper. Derived values are marked and show
   their formula as the source.
4. **Load and compute** (`warehouse.py`, dbt project in `src/equity_desk/dbt`):
   DuckDB with `raw`, `staging` and `mart` schemas. Python loads the raw and
   normalised tables; dbt models then build typed staging views and the marts.
   Ratios (margins, ROE, ROIC, growth and CAGR, free cash flow, leverage,
   liquidity) and the valuation snapshot (market cap, EV, P/E, EV/EBIT, FCF
   yield) are plain SQL, each with its formula as text. A NULL input gives a
   NULL ratio. The app does not need dbt: `transform.py` runs the same model
   files directly, resolving only `ref`, `source` and `var`.
5. **Check**: `dbt build` runs 57 schema tests (unique keys, not null,
   relationships to the company list and concept dictionary, price bars, and
   accepted ranges on margins); tests recompute ratios by hand from the 10-K
   figures for five companies, and the benchmark recomputes every ratio in
   independent Python.
6. **Show** (`app.py`): a Screener tab and a Company view. The screener
   (`screener.py`) lists all 100 companies on their latest fiscal year with
   minimum and maximum filters on revenue growth, 3-year revenue CAGR, gross,
   operating and net margin, ROE, ROIC, debt to equity, P/E, EV/EBIT and FCF
   yield, sorts on any column and links each ticker to its Company view. A
   missing figure reads "not available", never fails a filter and is never
   read as zero; companies lacking a filtered figure are dropped only when the
   user ticks the box that asks for it, and they always sort last. The
   Company view has the three statements (hover a line for
   its meaning, a value for its tag and accession), ratios with formulas, a
   candlestick chart for any stored stock, ETF or crypto pair with switchable
   indicators (50-day SMA and 20-day 2-sigma Bollinger bands on the price,
   14-day Wilder RSI and 12/26/9 MACD in panels below), the latest filings with
   links to EDGAR, and a footer with data age. The indicators (`indicators.py`)
   are written from their textbook definitions and computed on the stored
   closes, which are already split-adjusted.
7. **Value** (`valuation.py`): a DCF card in the Company view projects five
   years of free cash flow (revenue growth, operating margin, tax rate,
   reinvestment rate), discounts it at the latest stored 10-year Treasury
   yield plus an equity risk premium, adds a terminal value and turns the
   result into a value per share. Each assumption has a slider, a
   plain-English explanation and a default worked out from the last three
   fiscal years by a stated rule; when the filings lack a line the default
   needs, the slider starts empty and the card asks for a value. Every slider
   move recomputes the card, a 5 by 5 grid of discount rate against terminal
   growth (centre = base case), and a cross-check that applies the median
   P/E and EV/EBIT of priced peers to the company's own earnings.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        SEC[SEC EDGAR<br/>company facts, submissions]
        TSY[US Treasury<br/>yield curve CSV]
        YF[Yahoo chart endpoint<br/>stocks and ETFs]
        BN[Binance public API<br/>crypto candles]
    end
    UNI[universe<br/>100 companies by rule] --> ING
    SEC & TSY & YF & BN --> ING[ingest.PoliteClient<br/>rate limit, retries, cache,<br/>URL + retrieval date]
    ING --> RAWC[(data/raw<br/>full responses)]
    ING --> EXT[(data/extract<br/>trimmed, committed,<br/>manifest.json)]
    EXT --> NORM[xbrl_normalise<br/>concept dictionary,<br/>latest filing wins]
    EXT --> PR[prices<br/>gap, jump, split checks]
    NORM --> DB[(DuckDB<br/>raw / staging / mart)]
    PR --> DB
    DB --> SQL[dbt models: stg_* views,<br/>fundamentals_wide, ratios,<br/>valuation_snapshot, freshness<br/>+ schema tests]
    SQL --> DB
    DB --> APP[Dash app<br/>Screener, Company view,<br/>chart indicators, DCF card]
    DB --> VAL[valuation<br/>DCF, sensitivity grid,<br/>peer multiples]
    VAL --> APP
    DB --> BENCH[bench<br/>reconciliation, coverage, latency]
```

| Module | Responsibility |
|---|---|
| `universe.py` | Choose the 100 companies from the SEC ticker map by the stated rule |
| `ingest.py` | Polite HTTP client: rate limit, retries with backoff, on-disk cache with provenance, peak requests per second |
| `fetch.py` | Download every source and write the trimmed extract and its manifest |
| `concepts.py` | The 25-concept dictionary: tags, statement, unit, plain-English explanation, derivations |
| `xbrl_normalise.py` | One value per concept and fiscal year, history of restated values, missing list |
| `prices.py` | Load stock, ETF and crypto series; report gaps, unexplained jumps and splits |
| `warehouse.py` | Build DuckDB schemas, load raw and normalised tables, then run the models |
| `dbt/` | dbt-duckdb project: staging and mart models, schema tests, accepted ranges on margins |
| `transform.py` | Run the dbt model files without dbt, or call `dbt build` on a warehouse file |
| `indicators.py` | SMA, EMA, RSI (Wilder smoothing), MACD and Bollinger bands from their definitions |
| `queries.py` | Read-only queries and number formatting for the app |
| `screener.py` | Latest-year metrics for every company, range filters that keep missing values unless asked, sorting with missing values last |
| `valuation.py` | DCF with filing-derived default assumptions, discount rate by terminal growth grid, peer-multiples cross-check |
| `app.py` | Dash Screener tab and Company view, price chart with indicator panels and toggles, DCF card with sliders |
| `refresh.py` | Fetch then build in one command, with an offline dry run |
| `bench.py` | Measurement program |

## Results

Produced by `python -m equity_desk.bench` on the committed extract (retrieved
2026-12-22; 100 companies, 58,094 annual XBRL facts, 10,776 daily price rows).
Full output: [results/benchmark.json](results/benchmark.json); the missing
concepts of every company: [results/coverage.md](results/coverage.md).

| Measure | Result |
|---|---|
| SEC download for the universe (`python -m equity_desk.fetch`, 201 documents, five companies already cached) | 190 requests in 26.2 s, at most 8 in any one second (SEC limit: 10) |
| Ratio reconciliation: SQL ratios equal to an independent Python recomputation from the XBRL facts (tolerance 0.0001, or $1 for amounts) | 12,987 of 12,987 (100%); 2,979 of them are missing in both |
| XBRL concept coverage, latest fiscal year, 25 concepts, 100 companies | 83.2% (80.3% counting reported tags only; 71 values are derived); 4 companies have all 25 |
| Derived total liabilities against the reported figure, where a company reports both | within 1% in 693 of 704 company-years (74 companies) |
| Derived short-term debt against reported total current debt, where both exist | within 1% in 53 of 85 company-years (14 companies) |
| dbt schema tests on the committed extract (`dbt build`) | 64 of 65 nodes pass, 0 errors; 1 warn-only review list of 6 net margins above 1 (below) |
| Warehouse build from the extract | median 1,028 ms (5 runs) |
| All queries behind one Company view | median 6.3 ms, p95 7.1 ms (100 runs, one per company) |
| One screener refresh on all 100 companies (query, filter, sort, format) | median 3.4 ms, p95 3.7 ms (200 runs over 5 screens, with and without dropping missing values) |
| DCF with every default assumption and starting figure taken from the filings | 50 of 100 companies (4 of them financial); grid centre equals the base case in 50 of 50 |
| One DCF slider move (DCF, sensitivity grid, peer check) | median 1.5 ms, p95 1.7 ms (200 moves over the 50 companies) |

Coverage by SIC division:

| Division | Companies | Coverage |
|---|---|---|
| B Mining | 2 | 82.0% |
| C Construction | 1 | 92.0% |
| D Manufacturing | 25 | 92.3% |
| E Transportation, communications and utilities | 15 | 82.7% |
| F Wholesale trade | 1 | 96.0% |
| G Retail trade | 10 | 88.0% |
| H Finance, insurance and real estate | 24 | 67.7% |
| I Services | 22 | 86.9% |

Concepts most often missing (latest fiscal year, out of 100 companies):

| Concept | Missing for | Why, from the filings |
|---|---|---|
| Gross profit | 73 | Not a required line; many companies show revenue and cost of sales only. Gross margin then uses revenue minus cost of revenue where both exist. |
| R&D | 60 | Banks, retailers, utilities and others have no R&D line. |
| Cost of revenue | 46 | Banks, insurers, exchanges and many service companies report total expenses instead. |
| SG&A | 37 | Banks and utilities do not show it; 19 other companies get it derived from selling and marketing plus G&A. |
| Operating income | 25 | Banks and insurers, and some industrials (J&J, Merck, Eli Lilly, IBM, GE) do not show an operating income line. |
| Interest expense | 24 | For banks interest is an operating cost under other tags; Apple and others stopped tagging it separately. |
| Buybacks, dividends | 23, 19 | Companies that did not buy back shares or pay dividends that year (Tesla, Amazon, most young tech companies). |
| Current assets and liabilities | 18 each | Banks, insurers, asset managers and REITs present an unclassified balance sheet. |

The fixture companies: Apple misses interest expense (no longer tagged
separately); J&J misses operating income (no such line); Coca-Cola misses R&D;
Microsoft misses depreciation in FY2026; Walmart misses gross profit and R&D.
Coca-Cola's and Walmart's total liabilities, Microsoft's SG&A and the
short-term debt of Apple, Coca-Cola and Walmart are derived.

The dbt run takes about 2.7 s wall time (0.9 s inside dbt) on the same
laptop. Its warn-only test lists net margins above 100%, which are legal but
worth a look: CME 2017 (net income $4,063m above pre-tax income $2,526m, so a
tax benefit, against revenue of $3,645m) and Interactive Brokers 2021 to 2025,
whose revenue tag (`RevenueFromContractWithCustomerExcludingAssessedTax`,
$1,557m in 2023) leaves out interest income while net income ($2,812m) does
not. The failing bounds are set from what the accounting allows and are
explained in `src/equity_desk/dbt/models/marts/marts.yml`.

Timings are from one Apple Silicon laptop and will differ on other machines.
The hand-checked tests (`tests/test_ratios_handchecked.py`,
`tests/test_derivations.py`) compare gross margin, ROE and free cash flow for
FY2024 of all five companies, EV/EBIT for Apple and Coca-Cola, and the derived
total liabilities, SG&A and short-term debt, with the arithmetic in the test
comments. `tests/test_indicators.py` does the same for each indicator on short
worked examples (SMA, EMA, RSI and Bollinger with a 3-day period, MACD with
2/3/2), and checks the 50-day SMA on Apple, SPY and Bitcoin against DuckDB's own
window average. `tests/test_screener.py` filters and sorts five made-up
companies whose expected results are worked out in the comments (inclusive
bounds, open bounds, a zero that is a real value, a missing value kept or
dropped), and `tests/test_missing_data.py` deletes Apple's
`OperatingIncomeLoss` tag and checks that the screener shows "not available"
rather than 0.0%, sorts Apple last on operating margin, and keeps it in a -1% to
+1% operating margin screen only until missing values are dropped.

The DCF defaults against the close of 21 December 2026, from the same run
(discount rate 5.02% + 5% = 10.02%, terminal growth 2.5%; J&J has no
operating income line, so its DCF waits for a user margin):

| Company | Default DCF per share | Close | Terminal value share of EV |
|---|---|---|---|
| Apple | $146.31 | $342.01 | 72% |
| Microsoft | $257.34 | $458.76 | 75% |
| Coca-Cola | $21.34 | $92.78 | 71% |
| Walmart | $18.09 | $121.66 | 71% |

Every default DCF is far below the price. The defaults are a mechanical
starting point, not a fair value: a 10% discount rate for every company and
growth held at the last three years' pace make them conservative, and the
market prices imply lower discount rates or longer growth. Apple at a 3%
risk premium is worth $201.88 (`docs/HOW_IT_WORKS.md` section 8 works
through Apple line by line). The other 50 companies lack a default
reinvestment rate (33), operating income (25), a short-term debt line (18),
a cover-page share count (15), long-term debt (14), or revenue or its growth
(3 each). `tests/test_valuation.py` values three toy companies whose value
has a closed form (139.75 per share for the main one, worked out in the
comments) and checks Apple's defaults against the 10-K figures.

Screens on the committed extract, from the same benchmark run (missing values
kept / dropped):

| Screen | Companies |
|---|---|
| Operating margin at least 20% | 70 / 45 |
| Revenue growth 5% to 30% and debt to equity at most 1 | 49 / 31 |
| ROE at least 15%, net margin at least 10%, P/E 0 to 30 | 50 / 2 |

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                                   # 113 tests, offline (2 run dbt and need the dbt extra)
python -m equity_desk.refresh --offline  # build data/equity_desk.duckdb from the extract
python -m equity_desk.app                # open http://127.0.0.1:8050 (Screener tab first)
python -m equity_desk.bench              # writes results/benchmark.json

# dbt: models plus schema tests on the warehouse file (exits non-zero on a failed test)
pip install -e ".[dbt]"
EQUITY_DESK_DB=data/equity_desk.duckdb dbt build \
    --project-dir src/equity_desk/dbt --profiles-dir src/equity_desk/dbt
# or, building the warehouse first: python -m equity_desk.transform

# Download fresh data (SEC asks for a contact in the User-Agent):
export SEC_USER_AGENT="Your Name your.email@example.com"
python -m equity_desk.universe           # optional: re-apply the universe rule
python -m equity_desk.refresh
```

How each number is built is explained without code in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). Planned work is in
[docs/ROADMAP.md](docs/ROADMAP.md) and the design in [docs/DESIGN.md](docs/DESIGN.md).

## Limitations

- 100 companies with fundamentals, but daily prices only for the five
  hand-checked companies, so the valuation snapshot exists for those five. In
  the screener, P/E, EV/EBIT and FCF yield are therefore "not available" for
  the other 95 companies. The peer graph and the cited assistant described in
  the design are not built yet (see the roadmap).
- The DCF discounts the cash flow of the whole firm at a cost of equity for
  average risk (beta 1), with no blend of the cheaper cost of debt, assumes
  end-of-year cash flows and keeps the year-5 reinvestment rate in the
  terminal value. Reinvestment counts capital spending beyond depreciation
  and leaves out working capital, unless depreciation is untagged (then it is
  1 - free cash flow / after-tax operating profit). Treat banks and insurers
  with care; the card warns for SIC groups 60 to 67. The peer check can only
  use the five priced companies, which are in five different industry groups,
  so for them the "peers" are the other four and the card says so.
- The screener uses each company's latest fiscal year, which is FY2026 for 23
  companies and FY2025 for 77, so a screen compares years that end up to a
  year apart. Ratios on negative or tiny equity are shown as computed: nine
  companies with negative equity (AbbVie, McDonald's, Starbucks and others)
  have a negative debt to equity, so "debt to equity at most 1" keeps them
  unless a minimum of 0 is set, and AbbVie's FY2025 ROE is 15,367% on average
  equity of $27.5m. Results are shown 25 per page.
- The universe rule relies on the order of SEC's ticker file, which SEC does not
  document; in practice it lists the largest companies first. Foreign companies
  that file 10-Ks but have a business address abroad (Linde, Accenture, Chubb)
  are left out by the rule, and Exxon Mobil is left out because its new holding
  company had not yet filed a 10-K.
- Bank revenue: Goldman Sachs, Morgan Stanley and Wells Fargo tag net revenue as
  `RevenuesNetOfInterestExpense`, which is not in the dictionary yet, so their
  revenue and margins read "not available".
- Annual (10-K) figures only; quarterly data is not loaded.
- Companies split debt differently. Short-term debt is total current debt when
  tagged; otherwise current long-term debt plus short-term borrowings, or
  commercial paper plus other short-term borrowings. Where both can be compared
  the derived figure matches within 1% in only 53 of 85 company-years (some
  companies reclassify borrowings or tag parts of a note), so debt-based ratios
  are not strictly comparable across companies.
- Derived total liabilities include any liability-like item the company puts
  between liabilities and equity but does not tag as redeemable equity; in 11
  of 704 checkable company-years it differs from the reported figure by more
  than 1%.
- Walmart does not tag gross profit; its gross margin is derived as revenue minus
  cost of sales, and the formula text says so.
- Market multiples use the latest stored close and the latest cover-page share
  count, which can be a few weeks apart.
- Yahoo's chart endpoint is unofficial and for personal use; Binance data is
  under Binance's terms. Neither is a licensed market data feed.
- Indicators use closing prices adjusted for splits but not for dividends, so
  a large dividend shows as a small price drop. The screenshot above predates
  the indicator panels. Indicators describe past prices; they are not signals
  and the app does not treat them as such.
- Fiscal year labels follow the calendar year in which the year ends (Walmart's
  year to 31 January 2025 is FY2025, as Walmart names it).
