# equity-desk

[![CI](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml)

A local equity research tool built on public data: SEC EDGAR XBRL facts,
public daily prices and US Treasury yields. Every figure it shows keeps its
XBRL tag, accession number, source URL and retrieval date, and a figure the
filings do not contain is shown as "not available", never estimated.

What it does:

- **Screener and Company view**: statements, ratios with their formulas and
  a trailing twelve-month (TTM) column built from the 10-Qs, a screener on
  the latest fiscal year or the TTM, a price chart with indicators, the five nearest peers by financial profile
  (each with the reason), and a DCF at the weighted average cost of capital
  with explained sliders, a sensitivity grid and a football-field chart that
  sets it against peer multiples and the traded price; revised figures are
  marked with their filing history, and a Revisions tab ranks the largest.
- **Library and Ask**: the latest 10-K and 10-Q of each company, split into
  items and passages and searchable. The Ask tab answers only from the
  stored figures and passages; every sentence cites its source, an answer
  whose numbers are not in the cited sources is rejected, and questions
  about guidance, forecasts or advice get a fixed refusal. It works without
  any AI model and can use a local Ollama model if one is installed.
- **Watchlists, a Learn tab** with six short lessons worked on stored
  figures, and a dark/light theme.

The ratios, multiples, trailing twelve-month (TTM) figures, table ages
and revision history are dbt-duckdb models in [src/equity_desk/dbt](src/equity_desk/dbt) (five staging views and eight
marts: `fundamentals_wide`, `ratios`, `valuation_snapshot`, `freshness`,
`revisions`, `fundamentals_quarterly`, `ttm`, `ratios_ttm`), formulas
stored as text, checked by 111 dbt schema tests (unique keys, not null,
relationships, margin ranges, change = latest - first on revisions, one row
per fiscal quarter, TTM only over four contiguous quarters). Each refresh and
Airflow run runs them after building the marts (the `schema_tests` step)
and stops on a failed test. Two Apache Airflow DAGs keep the data current: weekly for SEC
fundamentals and filing text, daily for prices and Treasury yields.

An evaluation suite checks every stored figure (yearly and quarterly), ratio (TTM too)
and valuation input, and the accounting identities where tagged, against the original SEC
files (88,890 checks) and scores the assistant on 516 questions. The scores are frozen in
[results/eval_scores.json](results/eval_scores.json); `python -m equity_desk.evaluation
--check` exits 1 if any score or count is below that file, and the "Evaluation suite" step
of [.github/workflows/ci.yml](.github/workflows/ci.yml) runs it on every push and pull request.

Research and education only. Not investment advice. The app does not forecast prices,
does not say what happened after "similar" past moments, and does not trade.

How each number is built, without code, is in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).
[docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) works Coca-Cola's FY2025
10-K by hand, from the filed figures to the ratios, multiples, WACC and DCF
value ($58.00 a share), each step checked by a test against the SEC file
and code.

## Problem

A student or junior analyst researching a company usually moves between a screener, a
spreadsheet DCF, a chart site and the filings themselves, and none of them says where a
number came from. A screener shows a margin or a P/E without the filing, the tag or the
formula behind it. Reading the raw SEC data instead is harder than it looks:

- Companies change tags. 41 of the 100 companies here file revenue under more than one
  XBRL tag over the years, so reading one fixed tag makes revenue stop in mid-history.
- Past figures change. Each 10-K repeats earlier years, and 1,577 of 20,199 reported
  figures (7.8%) differ between the first filing and the latest, through stock splits,
  restatements and corrected errors.
- Lines are missing. On the latest fiscal year only 83.3% of 25 core concepts are reported
  or derivable, and only 4 of 100 companies have all 25; a gap filled with zero looks like
  a real figure.

This project answers that with one local tool where every figure keeps its tag, accession
number and retrieval date, a missing figure reads "not available", and every ratio,
valuation input and assistant answer is checked against the original SEC files.

## Approach

One rule for each of the three problems, then a check that goes back to the SEC files
rather than to the app's own output.

- Tag changes: a dictionary maps 27 concepts to 54 us-gaap tags in priority order (revenue
  alone has 6). For each fiscal year the first tag with a value wins and is shown as the
  figure's source, so revenue continues when a company switches tags.
- Revised figures: only full-year 10-K facts are used, and when a later 10-K reports a
  different value for a year, the latest filing wins. The earlier value is kept in the
  history table and the `revisions` mart.
- Recent quarters: 10-Q figures for 16 concepts are normalised by the same two rules; the
  fourth quarter is the 10-K's year minus the first three (marked as derived), and a TTM
  figure is the sum of four contiguous quarters or "not available", never three quarters
  or the fiscal year.
- Missing lines: 4 concepts (total liabilities, SG&A, short-term debt, the provision for
  credit losses) may be derived by a stated accounting rule and are marked as derived.
  Anything else untagged stays empty: a ratio with an empty input is empty, and the
  screener shows it as "not available" and sorts it last instead of treating it as zero.
- Formulas in the open: ratios and multiples are SQL (dbt models) that store their formula
  text next to each value, so the app can show how a figure was built.
- Independent checks: the evaluation suite rereads the raw 10-K rows and traces all 21,227
  stored facts, recomputes all 12,987 ratios and 1,073 DCF and market-multiple inputs from them in
  separate Python. Every assistant sentence must cite a stored figure or passage, and an answer
  with a number missing from its sources is rejected.

Deliberately left out: price forecasts, buy or sell signals and anything that needs an
account or a cloud service. The app runs on one machine from local DuckDB and SQLite
files, and a local AI model is optional.

## What is stored for how many companies

Fundamentals come from SEC filings for all 100 companies; prices for nine symbols (five companies).

| Data or view | Companies or symbols covered |
|---|---|
| XBRL fundamentals: statements, ratios, screener growth, margin, return and leverage columns, peers | 100 of 100 companies |
| Quarterly (10-Q) figures since 2024 and TTM ratios | 100 companies; latest TTM revenue for 99 (Bank of New York Mellon's 10-Qs use no dictionary revenue tag) |
| Filing text (latest 10-K and 10-Q) in the Library and Ask tabs | 100 of 100 companies in `data/library` (200 filings, 97,203 passages); the fast extract `data/extract/filings` holds the 5 hand-checked ones (10 filings, 3,708 passages) |
| Daily prices | 9 symbols: 5 companies (AAPL, JNJ, KO, MSFT, WMT), 2 ETFs (QQQ, SPY), 2 crypto pairs (BTCUSDT, ETHUSDT); one year for the 22 nearest peers of the 5 companies, used only for peer multiples |
| Price chart, valuation snapshot, screener P/E, EV/EBIT and FCF yield, the close in the DCF and the football field's 52-week range | 5 of 100 companies |
| DCF value per share from the filings (no price needed) | 42 of 100 companies with every default; the others once the missing assumptions are set (without a price, beta is 1 and the debt weight uses book equity) |
| Valuation backtest | 4 companies (AAPL, KO, MSFT, WMT), 20 cases |

For the other 95 the app says so ("No stored price for NVDA"); price-based figures read "not available".

## Screenshots

Headless Chrome captures of the app on the committed files by
`python scripts/capture_views.py`, `capture_football.py`, `capture_revisions.py` and `capture_ttm.py`,
with the 97,203 passages in `data/library`; colours come from `assets/tokens.css`.

![Company view, dark theme: Apple's income statement and ratios for FY2024 to FY2026 with an explain link on every line, the daily price chart with the 50-day average, RSI and MACD panels, the valuation snapshot at the $342.01 close of 2026-12-21, recent filings and the five nearest peers](docs/screenshots/company-dark.png)

| View | What the capture shows | Dark | Light |
|---|---|---|---|
| Company | Apple's statements and ratios, price chart with indicators, valuation snapshot, nearest peers | [company-dark.png](docs/screenshots/company-dark.png) | [company-light.png](docs/screenshots/company-light.png) |
| Screener | All 100 companies on the latest fiscal year with no filter set, first page of 25 rows | [screener-dark.png](docs/screenshots/screener-dark.png) | [screener-light.png](docs/screenshots/screener-light.png) |
| Watchlist | AAPL, MSFT, KO, SPY, QQQ, BTCUSDT and ETHUSDT with 1-day, 1-month and 1-year change | [watchlist-dark.png](docs/screenshots/watchlist-dark.png) | [watchlist-light.png](docs/screenshots/watchlist-light.png) |
| Library | The search "talc litigation": the 10 best of 97,203 passages, each with its filing, item and accession number | [library-dark.png](docs/screenshots/library-dark.png) | [library-light.png](docs/screenshots/library-light.png) |
| Ask | "Compare the operating margin of Microsoft and Coca-Cola": two cited sentences (46.8% and 28.7%) and the passed source check | [ask-dark.png](docs/screenshots/ask-dark.png) | [ask-light.png](docs/screenshots/ask-light.png) |
| Learn | The ROE against ROIC lesson worked on Apple's fiscal 2026 10-K, 3 of 3 checks matching the app | [learn-dark.png](docs/screenshots/learn-dark.png) | [learn-light.png](docs/screenshots/learn-light.png) |
| Company and Screener on a 375 px phone | Apple's statements with two fiscal years in view and the rest scrolling sideways; the screener's filters stacked above its table, the ticker column held | [company-phone-dark.png](docs/screenshots/company-phone-dark.png), [screener-phone-dark.png](docs/screenshots/screener-phone-dark.png) | [company-phone-light.png](docs/screenshots/company-phone-light.png), [screener-phone-light.png](docs/screenshots/screener-phone-light.png) |
| DCF football field | Coca-Cola's value per share by method: DCF across the sensitivity grid ($34.75 to $148.25, base $58.00), the low to high of its five nearest peers' EV/Revenue, EV/EBIT, EV/EBITDA and P/E, the 52-week range and the $92.78 close; the EV/EBIT hover names each peer's multiple, and the table bridges each bar from EV to a share (docs/HOW_IT_WORKS.md, sec. 8) | [dcf-football-dark.png](docs/dcf-football-dark.png) | [dcf-football-light.png](docs/dcf-football-light.png) |
| Trailing twelve months | Coca-Cola's income statement and ratios for FY2023 to FY2025 with a TTM column to 2 Oct 2026 (TTM revenue $51,054m, operating margin 30.0% against 28.7% for FY2025), the table scrolled to it with the line names held; the screener on the TTM of all 100 companies, windows ending 2025-12-31 to 2026-12-03 | [ttm-company-dark.png](docs/ttm-company-dark.png), [ttm-screener-dark.png](docs/ttm-screener-dark.png) | [ttm-company-light.png](docs/ttm-company-light.png), [ttm-screener-light.png](docs/ttm-screener-light.png) |
| Revision history | Microsoft's last 10 fiscal years with a "rev" marker on each figure a later 10-K changed; FY2017 net income opened: first filed as $21,204m (2017-08-02), $25,489m since the FY2018 10-K restated it for the revenue standard (+20.2%), the step chart and the three 10-Ks with EDGAR links | [revision-history-dark.png](docs/revision-history-dark.png) | [revision-history-light.png](docs/revision-history-light.png) |

![DCF football field, light theme: Coca-Cola's DCF range, the four peer-multiple ranges (EV/EBITDA a single point on Verizon) and the 52-week range against the $58.00 base DCF and the $92.78 close, with the EV/EBIT hover listing Union Pacific 20.2x, Verizon 11.9x and the three peers without tagged operating income](docs/dcf-football-light.png)

## How it works

1. **Universe** (`universe.py`): 100 companies from the SEC ticker map by a
   stated rule (US address, SIC code, a recent 10-K, at most 25 per SIC
   division); skips and reasons in [data/universe_skipped.csv](data/universe_skipped.csv).
2. **Fetch** (`fetch.py`, `ingest.py`, `library.py`): a rate-limited client
   caches every response with its URL and retrieval time; a trimmed extract
   is committed under `data/extract/` ([docs/DATA.md](docs/DATA.md)).
3. **Normalise** (`concepts.py`, `xbrl_normalise.py`, `quarterly.py`): 25
   core concepts and 2 bank lines mapped to us-gaap tags in priority order;
   full-year 10-K facts, the latest filing wins and superseded values stay in
   a history table; four concepts are derived only when untagged. Quarters
   follow the same rules, the fourth derived as the year minus three 10-Qs.
4. **Model and check** (`warehouse.py`, `dbt/`, `transform.py`): DuckDB with
   `raw`, `staging` and `mart` schemas; ratios, multiples and TTM sums (window
   functions over four contiguous quarters) are SQL with their formula text,
   and a NULL input gives a NULL ratio.
5. **Show** (`app.py` wires the tabs; `views/` builds each tab's tables,
   cards and charts): the screener keeps missing values as "not available"
   (sorted last, dropped only on request); the DCF discounts five years of
   free cash flow at a WACC, with defaults from the filings and prices, a
   3D view against the close (`surface.py`) and a football field of value
   by method beside peer multiples (`multiples.py`).
6. **Backtest** (`backtest.py`): the default DCF on each past 10-K, with
   only what was public on the filing date, against the close 2 years later.
7. **Search and answer** (`search.py`, `assistant.py`): TF-IDF over the
   passages; the assistant cites every sentence and a check rejects any
   number or quotation not in its sources.
8. **Schedule and measure** (`pipeline.py`, `dags/`, `bench.py`,
   `evaluation.py`): the refresh as steps that both the one-command refresh
   and Airflow run; the benchmark and evaluation write `results/`.

## Architecture

```mermaid
flowchart LR
    subgraph Sources[Public sources]
        SEC[SEC EDGAR<br/>company facts, submissions,<br/>ticker map]
        ARC[EDGAR Archives<br/>10-K and 10-Q HTML]
        TSY[US Treasury<br/>yield curve CSV]
        YF[Yahoo chart endpoint<br/>stocks and ETFs]
        BN[Binance public API<br/>crypto candles]
    end

    subgraph Schedule[Schedule and refresh]
        DAG[dags/equity_desk_dag.py<br/>Airflow: weekly fundamentals,<br/>daily market]
        REF[refresh<br/>one command, offline dry run,<br/>weekly or daily scope]
        PIPE[pipeline<br/>fetch, validate, load, compute,<br/>index, freshness report, file lock]
    end

    subgraph Ingest[Ingest]
        CFG[config<br/>paths and env settings]
        UNI[universe<br/>100 companies by rule]
        FETCH[fetch<br/>download every source,<br/>trim, manifest]
        ING[ingest<br/>rate limit, retries, cache,<br/>URL + retrieval date]
        LIB[library<br/>strip HTML, items,<br/>~150-word passages]
    end

    subgraph Store[Files and warehouse]
        RAWC[(data/raw<br/>full responses)]
        EXT[(data/extract<br/>trimmed, committed)]
        PAS[(data/extract/filings,<br/>data/library)]
        DB[(DuckDB<br/>raw / staging / mart)]
        WLDB[(watchlists.sqlite)]
    end

    subgraph Model[Normalise and model]
        CON[concepts<br/>25 core concepts, 2 bank lines,<br/>derivations]
        NORM[xbrl_normalise<br/>one value per concept and year,<br/>latest filing wins]
        QTR[quarterly<br/>fiscal quarter calendar,<br/>Q4 = year - three 10-Qs]
        PR[prices<br/>gap, jump, split checks]
        WH[warehouse<br/>build schemas, load, compute]
        TR[transform<br/>run dbt model files,<br/>or dbt build]
        DBT[dbt/<br/>stg_* views, ratios,<br/>valuation_snapshot, freshness,<br/>revisions, quarterly, ttm,<br/>ratios_ttm, 111 schema tests]
    end

    subgraph Analytics[Analytics]
        Q[queries<br/>read-only queries, formatting]
        SCR[screener<br/>filters, missing kept, sort last]
        IND[indicators<br/>SMA, EMA, RSI, MACD, Bollinger]
        VAL[valuation<br/>DCF at the WACC,<br/>sensitivity grid]
        MULT[multiples<br/>peer EV/Revenue, EV/EBIT,<br/>EV/EBITDA, P/E; football field]
        SURF[surface<br/>3D value surfaces,<br/>implied growth and margin]
        BT[backtest<br/>DCF on past 10-Ks vs<br/>price two years later]
        SRCH[search<br/>TF-IDF cosine ranking]
        ASK[assistant<br/>scope rule, cited answer,<br/>source check]
        OLL[Ollama, optional,<br/>local model]
        PEER[peers<br/>ratio z-scores, cosine,<br/>company / SIC / peer graph]
        LEARN[learn<br/>six lessons checked against<br/>the marts, cited explainers]
        WL[watchlist<br/>named lists, 1d / 1m / 1y change]
    end

    subgraph UI[Dash app]
        APP[app<br/>Screener, Company, Watchlist,<br/>Library, Ask, Learn,<br/>theme switch]
        VIEWS[views<br/>one module per tab:<br/>tables, cards, figures]
    end

    subgraph Checks[Measurement]
        BENCH[bench<br/>reconciliation, coverage,<br/>retrieval, latency]
        EVAL[evaluation<br/>facts, ratios, identities,<br/>DCF inputs; 500 questions]
        RUN[runinfo<br/>command, machine, versions,<br/>commit of each run]
        FROZ[(results/eval_scores.json<br/>frozen scores, CI gate)]
    end

    DAG -. runs .-> PIPE
    REF --> PIPE
    PIPE --> FETCH & WH & SRCH
    CFG -.-> FETCH & WH & APP
    UNI --> FETCH
    SEC & TSY & YF & BN --> ING
    ARC --> ING
    FETCH --> ING
    ING --> RAWC
    FETCH --> EXT
    FETCH --> LIB
    LIB --> PAS
    EXT --> NORM & QTR & PR
    CON --> NORM & QTR
    NORM --> WH
    QTR --> WH
    PR --> WH
    PAS --> WH
    WH --> TR --> DBT --> DB
    WH --> DB
    DB --> Q & VAL & MULT & PEER & LEARN & SRCH & ASK
    Q --> SCR & APP
    IND --> APP
    SCR --> APP
    VAL --> SURF & BT
    VAL & SURF & MULT --> APP
    SRCH --> ASK
    OLL -.-> ASK
    ASK --> LEARN
    ASK --> APP
    SRCH --> APP
    PEER --> APP & MULT
    LEARN --> APP
    VIEWS --> APP
    WL <--> WLDB
    WL --> APP
    DB --> BENCH
    BT & SRCH & ASK & PEER --> BENCH
    EXT --> EVAL
    DB & ASK --> EVAL
    EVAL --> FROZ
    RUN -.-> BENCH & EVAL
```

## Results

Every number here was produced on 24 December 2026 on commit `b604ab6`
with no uncommitted code or data, on an Apple M3 Ultra (28 cores, 96 GB)
under macOS 26.5.1, Python 3.11.16. Each results file repeats this under
`"run"`. Counts and scores are the same on any machine (CI recomputes
them); timings are from this machine only.

| Command | Writes |
|---|---|
| `python -m equity_desk.bench` | [results/benchmark.json](results/benchmark.json), [results/coverage.md](results/coverage.md) |
| `python -m equity_desk.bench --local` (full filing library of 100 companies) | [results/benchmark_local.json](results/benchmark_local.json) |
| `python -m equity_desk.evaluation --freeze` | [results/eval_scores.json](results/eval_scores.json) |

### Data and pipeline

| Measure | Result |
|---|---|
| Ratio reconciliation: SQL ratios against an independent Python recomputation from the XBRL facts | 12,987 of 12,987 (100%); 2,899 of them missing in both |
| TTM reconciliation: SQL TTM figures and ratios at every quarter end against a separate Python recomputation from the quarterly facts | 14,209 of 14,209 (100%); 5,910 of them missing in both |
| How far apart the screened windows end | latest TTM of 93 of 100 companies within 92 days of the latest (2026-12-03), against 8 of 100 latest fiscal years; 1,478 fourth quarters derived as the year minus three 10-Qs, 781 of 1,093 four-quarter windows contiguous |
| XBRL concept coverage, latest fiscal year, 25 core concepts, 100 companies | 83.3% (80.4% from reported tags only; 71 values derived); 4 companies have all 25; bank lines: net interest income for 12, provision for credit losses for 15 |
| Derived total liabilities against the reported figure | within 1% in 693 of 704 company-years |
| dbt schema tests | 110 of 111 pass; 1 warn-only list of 1 net margin above 100% (CME 2017) for review |
| Warehouse build from the extract | median 1,353 ms |
| Freshness | all five source tables 2 days old on 2026-12-24; nothing stale |
| All queries behind one Company view | median 6.2 ms |
| One screener refresh on all 100 companies | median 3.4 ms, p95 3.8 ms |

The concepts most often missing are gross profit (73 companies), R&D (60) and cost of
revenue (46), mostly banks, insurers and service companies whose statements have no such
line (per company in [results/coverage.md](results/coverage.md)). Hand-checked tests
compare FY2024 gross margin, ROE and free cash flow of the five fixture companies with the
10-K, and Apple's TTM revenue, free cash flow and ROE with four 10-Q and 10-K figures
(`tests/test_ttm.py`), with the arithmetic and accessions in the comments.

### Valuation

| Measure | Result |
|---|---|
| DCF with every default taken from the filings or stored prices | 42 of 100 companies (50 before the WACC and working capital) |
| One DCF slider move (DCF, grid, peer multiples, 52-week range) | median 12.8 ms |
| Backtest: default DCF on each past 10-K, only what was public that day, against the close two years later | 20 cases, median absolute gap 47.2%; DCF below the later price in 12 of 20 |
| The same 20 cases before the WACC (beta 1, no debt, no working capital) | median absolute gap 42.2%; DCF below the later price in 17 of 20 |
| Market-implied terminal growth inside the sensitivity grid (1.5% to 3.5%) | 4 of 20 cases (6 before the WACC) |

The WACC made the backtest worse. With a close on the filing date (12
cases) the median absolute gap fell from 50.9% to 47.2%; the 8 filings
before the first stored close weigh debt against book equity, shrunk by
buybacks, so debt weighs 29.1% to 68.9%, WACCs fall to 3.26% to 5.42% and
their median gap rose from 9.2% to 54.3% (HOW_IT_WORKS section 9). Apple's
defaults give $143.33 (WACC 10.24%, beta 1.06) against a $342.01 close,
Coca-Cola's $58.00 (WACC 5.88%, beta 0.24) against $92.78: starting points,
not fair values, on 20 overlapping windows of four companies.

### Search and assistant

| Measure | Result |
|---|---|
| Passage search on the committed extract (3,708 passages): right passage in the top 5, 22 hand-labelled queries | 19 of 22 (21 of 22 filtered to the company) |
| Search latency, committed extract | median 0.90 ms, p95 1.07 ms |
| Search latency, all 100 companies (97,203 passages) | median 20.1 ms, p95 24.4 ms |
| 40 hand-written questions, no model: figures, refusals, not found | 12 of 12, 10 of 10, 8 of 8 |
| 40 hand-written questions: passage questions answered from the labelled section | 5 of 10 |

Explanations of each of the 27 lines and 13 ratios for each of the 100
companies (4,000) all pass the source check; 3,375 cite a stored figure of
the company and 1,447 also cite the 10-K passage that prints it.

### Evaluation suite

`python -m equity_desk.evaluation --check` reruns everything on the
committed extract (about 5 s) and prints, among other lines:

```
Financial checks: 88,846 of 88,890 pass (99.95%)
Questions: 516 (342 answerable)
No score below results/eval_scores.json.
```

| Score | Result |
|---|---|
| Faithfulness: every sentence cited, every number and quotation in a cited source | 331 of 331 (100%) |
| Answer accuracy | 327 of 342 (95.6%) |
| Refusal accuracy: advice and forecast questions refused | 76 of 88 (86.4%) |
| Unanswerable accuracy | 85 of 86 (98.8%) |

The 44 failed checks are accounting identities that do not hold on the
filer's own tags (a line between liabilities and equity no redeemable-equity
tag covers, for example); they are listed with both sides in the results
file. Twelve advice questions in two phrasings ("Is ... stock cheap at
today's price?") match no refusal pattern and get "Not in the stored data."
instead of the refusal.

### Peers

For every company the five nearest peers by cosine similarity of 15
standardised ratios. 79 of 470 (16.8%) top-5 peers share the company's
2-digit SIC code, against 6.1% for random peers and a ceiling of 62.8%;
no one of 1,000 label shuffles reached 79. The peers are companies with a
similar financial shape, not competitors: Walmart's nearest are TJX, CVS and
UPS before Costco.

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                                   # offline, no Ollama needed (the dbt tests skip without the
                                         # dbt extra; tests/test_dag.py runs only where Airflow is installed)
python -m equity_desk.refresh --offline  # build data/equity_desk.duckdb from the extract
python -m equity_desk.app                # open http://127.0.0.1:8050
python -m equity_desk.bench              # writes results/benchmark.json
python -m equity_desk.evaluation --check # 88,890 checks and 516 questions; fails if a score drops

# dbt models and schema tests on the warehouse file
pip install -e ".[dbt]"
EQUITY_DESK_DB=data/equity_desk.duckdb dbt build \
    --project-dir src/equity_desk/dbt --profiles-dir src/equity_desk/dbt

# Download fresh data (SEC asks for a contact in the User-Agent)
export SEC_USER_AGENT="Your Name your.email@example.com"
python -m equity_desk.refresh
python -m equity_desk.library            # latest 10-K and 10-Q text of all 100 companies

# Screenshots (needs Google Chrome)
pip install -e ".[shots]"
python scripts/capture_views.py
```

Scheduling with Airflow is described in [docs/AIRFLOW.md](docs/AIRFLOW.md).
To let a local model write the Ask tab's answers, install Ollama
(https://ollama.com, runs on your own machine, no account), pull a model
such as `llama3.2` and start the app; it uses the first installed model and
falls back to the extractive answer when the model's answer fails the source
check. `EQUITY_DESK_ASSISTANT=extractive` turns the model off.

Planned work is in [docs/ROADMAP.md](docs/ROADMAP.md), the design in
[docs/DESIGN.md](docs/DESIGN.md) and the history in [CHANGELOG.md](CHANGELOG.md).

## Limitations

Every count below is recomputed by `tests/test_readme_limitations.py` from the files in
`results/` or from the warehouse built on the committed extract.

- Daily prices exist only for the five hand-checked companies, so P/E, EV/EBIT and FCF
  yield are "not available" for the other 95, and the valuation backtest has 20 cases from
  four companies, from overlapping two-year windows since December 2021, without dividends
  and with survivor bias (large companies that did well, chosen today). One year of prices
  for the 22 nearest peers of those five feeds only the peer multiples; six of the 22
  (Mastercard, Simon Property, Alphabet, Meta, Comcast, UPS) have no cover-page share
  count stored, so they give a P/E only.
- Beta needs 60 monthly closes, which only the five priced companies have, so the other 95
  get beta 1 (every backtest case too). Apple tags no interest expense, so its cost of
  debt is the Treasury yield + 1.5 points. Book equity weights, used without a price, made
  the backtest worse (47.2% against 42.2%). Banks have no current assets line, so no
  working capital default; the card warns for SIC groups 60 to 67.
- The screener's default period is each company's latest fiscal year, which is FY2026 for
  23 companies and FY2025 for 77, so a screen compares years that end up to a year apart
  (the TTM period fixes this for most). Ratios on negative or tiny equity are shown as
  computed: nine companies with negative equity have a negative debt to equity, and
  AbbVie's FY2025 ROE is 15,367% on average equity of $27.5m.
- A bank's gross margin is "not available" by design (its revenue is net of interest
  expense); Citigroup's provision tag covers loans only; Wells Fargo's printed statements
  (Exhibit 13) were not downloaded, only its SEC JSON.
- Peers compare only the ratios the dictionary can compute: five banks and brokers and one
  REIT report 6 to 7 of the 15 ratios and get no peers, and financial companies are
  compared on fewer ratios than the rest (a median of 9 of the 15 ratios for the 24
  finance, insurance and real-estate companies against 13 for the other 76).
- Quarterly figures start in 2024 (to keep the extract small), so TTM windows exist from
  late 2024 on. The SEC company facts stored for seven companies stop at an earlier 10-Q
  (Citigroup at its FY2025 10-K; Duke, NextEra, Prologis and Southern in March 2026;
  Constellation and Williams in June 2026), so their TTM ends more than 92 days before the
  latest. TTM gross margin exists for 54 companies and TTM operating margin for 75, since
  many 10-Qs leave those lines untagged; TTM P/E is market cap / TTM net income, as EPS
  does not add up over quarters.
- Splits come from the price data only for the five priced companies (one split, Walmart's
  3-for-1), otherwise from a whole-number ratio: a 3-for-2 split would be among the 1,501
  other revisions rather than the 76 split effects.
- Derived short-term debt matches reported total current debt within 1% in only 53 of 85
  company-years, so debt-based ratios are not strictly comparable across companies.
  Derived total liabilities differ from the reported figure by more than 1% in 11 of 704
  checkable company-years.
- Yahoo's chart endpoint is unofficial and for personal use; Binance data is under
  Binance's terms. Neither is a licensed market data feed.
- Indicators and watchlist changes use split-adjusted closes without dividends, from the
  nine stored price series only. Indicators describe past prices; they are not signals.
- The filing library holds only the latest 10-K and 10-Q of each company; refreshing all
  100 takes `python -m equity_desk.library` (about 90 seconds). The search matches words,
  not meaning, and with the full library the app spends about 9 seconds building the index
  when it starts.
- The assistant recognises companies, lines, ratios and years by word lists, and its
  source check guards numbers and quotations, not meaning. The model mode is untested
  against a real model here.
- The evaluation suite's 476 generated questions come from templates, so they measure the
  assistant on those phrasings and the 40 hand-written ones, not on free-form questions,
  in the extractive mode only. The gate compares with the frozen scores, so a check that
  already fails (the 44 identities) stays allowed.
- The Airflow DAGs were run offline only, so a scheduled run with real downloads has not
  been timed, and the Treasury years fetched stop at 2026.

## What I learned

The counts below come from `python -m equity_desk.xbrl_normalise` (tag drift
and revisions over the committed extract) and `results/benchmark.json`
(coverage). `tests/test_tag_drift_revisions.py` recomputes them and fails if
this section quotes a different number.

**The same line item moves between XBRL tags.** Apple's revenue is filed under three tags in successive
10-Ks: `SalesRevenueNet` in the FY2016 and FY2017 reports, `Revenues` in the
FY2018 report, and `RevenueFromContractWithCustomerExcludingAssessedTax` from
FY2019, when the new revenue standard (ASC 606) took effect. Across the
universe, 41 of 100 companies report revenue under more than one tag over
the years, and 230 of 2,135 company-concept pairs change tag at least once.
A pipeline that reads one fixed tag would show revenue stopping in 2018 for
these companies. That is why the concept dictionary lists several tags per
concept in priority order and the app shows the tag it used next to every
figure. Order matters too: reading Interactive Brokers' fee-only contract
revenue before its `RevenuesNetOfInterestExpense` put its FY2025 net margin at 179%.

**A figure for a past year is not fixed once it is filed.** Each 10-K repeats
the previous years as comparative columns, and those repeats do not always
match what was first filed. 1,577 of 20,199 (7.8%) reported figures (one
per company, concept and year) differ between the first filing and the
latest one under the same tag, in 92 of the 100 companies. 1,123 of these move by
less than 5%, but some change the meaning of a ratio:

- Stock splits restate every earlier share count and EPS. Amazon's FY2021
  diluted share count was first filed as 515m and later as 10,296m (the
  20-for-1 split of 2022); Broadcom's FY2023 count went from 427m to 4,272m
  (10-for-1 in 2024). Mixing first-filed and latest figures would put a
  split inside a per-share series.
- Errors get corrected. Tesla's FY2016 10-K
  (accession 0001564590-17-003118) tagged current debt as $1,114,652, the
  number from a table in thousands without its scale; the next 10-K repeats
  it as $1,114,652,000.

So the latest filing wins and every earlier value is kept with its accession
number. The valuation backtest is the exception: it has to use what was
public on the filing date, so it drops every fact filed after that day
before applying the same rules.

**Missing data has to stay missing.** On the latest fiscal year the 25
core concepts are 83.3% covered (80.4% from reported tags alone; 71 derived values
fill part of the gap by stated rules such as total liabilities = total
liabilities and equity - equity), and only 4 of the 100 companies report all
25. Finance, insurance and real estate is the thinnest division (68.2% against
92.3% for manufacturing) because a bank's statements have no cost of revenue
or gross profit to tag (net revenue already deducts interest, its main
cost). Filling a gap with zero would
look like a real figure: a zero cost of revenue gives a 100% gross margin,
and a zero debt makes debt to equity look excellent. Every missing figure is
therefore shown as "not available", sorts last in the screener and fails a
filter only when the user asks, and the DCF card leaves an assumption empty
with the reason instead of guessing; that is why the default DCF is complete
for 42 of the 100 companies. A derived figure is labelled as derived and
shows its formula. The same habit applies to checks: the 44 accounting
identities that fail in the evaluation suite are listed with both sides
rather than dropped, because they show where a filer's tagging leaves a line
out.

## Next steps

These follow from the limitations above, in the order I would do them:

1. Read each bank's provision for credit losses from its parts by one rule and check it
   against every bank's printed statement (Citigroup's tag covers loans only).
2. Store daily prices for all 100 companies, not only the five hand-checked ones, so P/E,
   EV/EBIT and FCF yield exist across the screener and the valuation backtest has more
   than 20 cases from four companies.
3. Keep 10-Q facts from 2021, so TTM growth and margins have three years of quarters,
   and fall back to each 10-Q's own XBRL file where the SEC company facts stop early.
4. Time a scheduled Airflow run with real downloads, and make the Treasury years list
   follow the calendar instead of stopping at 2026.
