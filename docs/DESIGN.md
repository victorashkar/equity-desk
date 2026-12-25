# Design: equity-desk

## Problem
Student and junior analysts who want to do equity research have to jump between a screener, a spreadsheet DCF, a chart site and filings, and none of them shows where a number came from. This project is a local equity research terminal built on an Airflow-scheduled ELT job. The job pulls SEC EDGAR XBRL company facts, filing text, Treasury yields and public price history into DuckDB. Each row keeps its source URL, accession number and retrieval date. On top of that the app offers: a screener over growth, profitability, leverage and valuation ratios; a DCF and multiples valuation with plain-language assumptions and a sensitivity grid; statements with a one-line explanation per line item; price charts with indicators for stocks, ETFs and crypto; watchlists; a peer similarity graph; and an assistant. The assistant uses a local Ollama model if one is installed, and otherwise a no-LLM extractive mode. It answers only from stored figures and filing passages, cites each number, and says "not in the stored data" when it cannot answer. Missing facts show as missing and are never estimated. A test suite recomputes every ratio and valuation by hand from the raw XBRL facts. Research and education only, not investment advice.

Target roles: Business analyst, data analyst and finance or investment analyst interns and entry-level roles (summer internships), including equity research, corporate finance, FP&A and business intelligence roles.

## Data (real, public)
- SEC EDGAR XBRL company facts (per company, no key; needs a descriptive User-Agent header): https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json (US government public data, free reuse (SEC fair-access policy: at most 10 requests per second))
- SEC EDGAR submissions (filing list, SIC code, accession numbers): https://data.sec.gov/submissions/CIK0000320193.json (US government public data, free reuse)
- SEC company ticker to CIK map: https://www.sec.gov/files/company_tickers.json (US government public data, free reuse)
- SEC EDGAR filing documents (10-K and 10-Q text for passage retrieval): https://www.sec.gov/Archives/edgar/data/320193/ (US government public data, free reuse)
- US Treasury daily par yield curve CSV (risk-free rate for the DCF discount rate): https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&page&_format=csv (US government public data, free reuse)
- Yahoo Finance public chart endpoint (daily price history for stocks and ETFs, no key): https://query1.finance.yahoo.com/v8/finance/chart/AAPL?range=10y&interval=1d (Unofficial endpoint for personal, non-commercial use. Fetched prices are cached with retrieval dates, and the README says this.)
- Binance public market data (daily crypto candles, no key): https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1d&limit=1000 (Public market data endpoint under Binance terms of use, personal non-commercial use)

Project type: orchestrated-elt-job

## Architecture
data-pipeline; UI: single-page-visualization; stack: Python 3.11, Apache Airflow (standalone, local; DAG with fetch, validate, load, compute and index tasks; also runnable as a plain refresh script), DuckDB (raw, staging and mart schemas, SQL with window functions), dbt-duckdb (ratio and valuation marts with schema tests), Plotly Dash with dash-bootstrap-components (dark and light theme switch), scikit-learn (TF-IDF passage retrieval, cosine similarity on ratio vectors), NetworkX (company, industry and peer knowledge graph), Ollama (optional local model, no account), pytest, Docker Compose (optional), GitHub Actions (tests on stored fixtures)

## Modules
- ingest: rate-limited EDGAR client with User-Agent, retries and an on-disk raw JSON cache, with source URL, accession number and retrieval date on every row
- xbrl_normalise: maps us-gaap tags to a documented concept dictionary (revenue, operating income, net income, operating cash flow, capex, debt, cash, shares). It picks fiscal-year duration facts, removes restated duplicates by latest filing, and marks a concept missing if no tag matches.
- prices: stock, ETF and crypto daily history loader with split and gap checks
- quarterly: builds each company's fiscal quarter calendar from its 10-Q and 10-K facts, takes three-month figures as reported or as year-to-date differences, and derives the fourth quarter as the fiscal year minus the first three, marked as derived
- ratios: dbt marts for margins, ROE, ROIC, growth CAGR, leverage, free cash flow and valuation multiples, each with a formula text
- valuation: DCF (explicit assumptions for growth, margin, tax, reinvestment, working capital, stock-based compensation, and terminal growth) discounted at a WACC: cost of equity from the Treasury yield plus beta (regressed on SPY from stored monthly closes) times an equity premium input, after-tax cost of debt from interest expense, market or book weights, a sensitivity grid of WACC against terminal growth, bear, base and bull scenarios whose revenue growth and operating margin are the 25th, 50th and 75th percentile of the company's own filed years (at least 5 of each), and a tornado that moves each of the eleven assumptions by a stated step with the rest held, sorted by swing; enterprise value goes to equity value through each bridge line with its tag and accession, an optional switch discounts at mid-year, and a switch on by default subtracts stock-based compensation from free cash flow at its three-year share of revenue, with the latest 10-K's diluted share count shown beside the cover-page count the value divides by
- multiples: the low, median and high EV/Revenue, EV/EBIT, EV/EBITDA (operating income + depreciation, derived) and P/E of the five nearest peers applied to the company's own figures, each enterprise value bridged to a value per share by the same bridge as the DCF (debt, preferred stock, minority interests, cash and short-term investments; operating leases on both sides of EV/EBITDA only when the lease liability and lease cost are both tagged); a missing or negative figure is 'not meaningful' with the reason. The DCF card draws them as a football field beside the DCF across its sensitivity grid and the 52-week traded range. Every peer's close comes from the same ten-year daily prices stored for all 100 companies, on the share basis of the close (cover-page shares times later splits, diluted EPS divided by splits after the 10-K)
- trends: the Company view's Trends card: revenue, operating income and free cash flow by fiscal year with the TTM as a marked last point, gross, operating and net margin on one axis, and a revenue to free cash flow waterfall for a chosen year whose totals are the stored figures and whose steps are the tagged lines plus one derived step, every bar with its tag, accession and derived flag, a missing figure a labelled gap
- compare: two to four companies side by side: latest fiscal-year and TTM ratios with formula text and the best and worst marked (a missing figure never ranked, ratios on negative equity or capital not ranked), revenue indexed to the first common fiscal year, margin and return small multiples on shared axes and each default DCF against its close; the selection is in the URL and the peers card links to it
- explain: plain-English glossary entry for every statement line item and ratio, linked to its XBRL tag
- indicators: SMA, EMA, RSI, MACD and Bollinger bands, written from the definitions
- graph: NetworkX graph of company, SIC industry and nearest peers by cosine similarity of standardised ratios, with the reason for each edge
- assistant: passage and fact retrieval, then a prompt restricted to the retrieved items. Every sentence needs a citation id, and a post-check rejects any number not found in the retrieved sources. Falls back to extractive answers without Ollama.
- airflow_dag: weekly fundamentals refresh, daily prices refresh, with a data-freshness report
- app: Dash tabs for Screener, Company (statements, valuation, chart), Watchlist, Peers graph and Ask
- views: the builders of each tab's tables, cards and figures, one module per tab, so app.py only lays the tabs out and wires the callbacks
- design system: `src/equity_desk/assets/tokens.css` is the token file and the only place a colour is written (surface, raised surface, border, text, muted, accent, positive, negative, not available, keyboard focus and chart colours for dark and light, plus type scale, spacing, radii and motion). `assets/style.css` styles the page from its variables and `views/theme.py` parses it into the Plotly templates; every tab works at 375, 768 and 1280 px, and transitions are off under prefers-reduced-motion
- accessibility: a 'Show data' table under every chart built from the figure's own traces (views/chart_data.py), with units and sources, tested value for value against the traces; a skip link, a focus ring from the `--ed-focus` token (3:1 or more on both surfaces), a label on every control, tab panels, and a live region with the recomputed DCF or residual income value; `assets/a11y.js` adds the attributes Dash 4's sliders and dropdowns and the Bootstrap tab bar leave out; `scripts/a11y_check.py` runs vendored axe-core (MPL-2.0) over every tab in both themes, a tab-order check at 375, 768 and 1280 px and a keyboard walk through the DCF sliders in headless Chrome, in CI
- docs: HOW_IT_WORKS.md for a business student, a methods note per ratio, and a not-investment-advice notice

## Results to measure
- Ratio reconciliation: percentage of computed ratios that match a hand recomputation from raw XBRL facts within 0.01 (target 100 percent on the fixture set of 5 hand-checked companies)
- XBRL concept coverage: share of the 25 core concepts found per company across the screened universe (about 100 large US filers), with the missing ones listed
- Valuation backtest: median absolute gap between the DCF value and the later price, and the share of cases where the market-implied growth falls inside the sensitivity grid
- Assistant faithfulness: on 40 hand-written questions, share of answers whose numbers all trace to cited sources, and share of unanswerable questions correctly refused (target above 95 percent on both)
- Peer retrieval quality: share of the top 5 similarity peers that share the target's 2-digit SIC code, against a random baseline
- Pipeline freshness: age of every table in days, shown in the app footer

## Tests
- Hand-checked fixtures: gross margin, ROE, FCF and EV/EBIT for 5 companies, with the calculation written in the test comments and checked against the filings
- DCF unit test: a toy company with a known closed-form value, plus a check that the sensitivity grid centre equals the base case and that every tornado bar of a toy company equals its closed form
- Missing-data test: removing a tag gives 'not available' in the UI table and in the screener, never a zero or an estimate
- Duplicate and restatement test: the latest filing wins and the old value is still kept in the history table
- Indicator tests against small worked examples, with RSI and MACD values computed by hand
- Citation test: the assistant output is rejected if any number or filing quote is absent from the retrieved passages, and an out-of-scope question returns the refusal text
- dbt schema tests: unique, not null and relationship tests, with accepted ranges on the margin ratios
- Airflow DAG import test and a refresh dry run on the cached fixtures with no network

## Demo
Screenshot of the Company tab for one large filer in dark mode. The left side has the three statements, each line with a 'what this means' tooltip and an XBRL source tag. The centre has a candlestick chart with a 50-day SMA and RSI panel. The right side has the DCF card with its assumption sliders and the discount rate against terminal growth sensitivity table. Below is an 'Ask' panel with a cited answer, such as 'Operating margin was 31.5% in FY2024 [S3: 10-K accession 0000320193-24-000123, OperatingIncomeLoss / Revenues]', and a refusal for a question about next-quarter guidance. A footer shows the retrieval dates and a not-investment-advice notice.
