# equity-desk

[![CI](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml)

A local equity research terminal built on public data: SEC EDGAR XBRL facts,
public daily prices for stocks, ETFs and crypto, and US Treasury yields. Every
figure it shows keeps its XBRL tag, accession number, source URL and retrieval
date. A figure the filings do not contain is shown as "not available", never
estimated. The text of each company's latest 10-K and 10-Q is split into its
items and passages and can be searched, with the accession number kept on
every passage. An Ask tab answers questions from those figures and passages
only: every sentence cites its source, an answer whose numbers are not in the
cited sources is rejected, and questions about guidance, forecasts or advice
get a fixed refusal. It works without any AI model and can use a local Ollama
model if one is installed. An evaluation suite checks every stored figure,
ratio and valuation input, and the accounting identities where they are
tagged, against the original SEC files (37,943 checks) and scores the
assistant on 500 questions. The scores are frozen in
[results/eval_scores.json](results/eval_scores.json);
`python -m equity_desk.evaluation --check` prints both totals and exits 1 if
any score or count is below that file, and the "Evaluation suite" step of
[.github/workflows/ci.yml](.github/workflows/ci.yml) runs it on every push
and pull request, so a drop fails CI (see "Evaluation suite" below). Each company's nearest peers are found by comparing 15
standardised ratios, and every peer link says why: the similarity score, the
ratios that make the two alike and whether they share an SIC industry code.
A research memory links every company, filing and ratio with the user's
notes, saved answers and saved analyses, and for a price setup or a
company-year valuation it finds the most similar past cases in the stored
history and shows what happened next: the 3, 6 and 12-month returns, their
average, win rate and sample size, with a warning when the sample is small.
A Graph tab draws that memory in 2D or 3D with a vendored copy of the
3d-force-graph library (no CDN), coloured by industry, P/E band or note
topic. A "grow" playback adds the nodes in the order they entered the memory,
and a short guided tour points out what the graph shows.
Under the DCF card a 3D view draws the value per share over discount rate and
terminal growth, or over revenue growth and operating margin, with the latest
close as a flat plane, so the reader sees which assumption pairs the market
price needs.
A Learn tab has six short lessons (reading the three statements, margins,
ROE against ROIC, the DCF, multiples and the chart indicators). Each lesson
works one company through step by step with its stored figures, and each
number in the steps shows its XBRL tag and accession number or its stored close. Every
worked example is recomputed apart from the app's SQL and compared with the
figure the rest of the app shows. An "explain" link next to every statement line and ratio
gives the definition from the concept dictionary, the figure, its inputs
and the 10-K page that prints it, each sentence cited and checked like an
Ask answer.
A Community tab is the start of a private beta: local accounts with salted
password hashes and sessions, discussion threads on a company or one of its
filings where only the author can edit a post, and a waitlist whose
sign-ups get single-use invite codes. All of it is kept in a SQLite file on
the machine running the app. Nothing is sent to an outside service, no
e-mail is sent, and the project has no real users: the accounts in the
screenshot are demo accounts made by a script on a throwaway file.
Two Apache Airflow DAGs keep the data current: a weekly run for the SEC
fundamentals and filing text and a daily run for prices and Treasury
yields, each validating the downloaded files before loading them and
ending with a report of how old every table is. They call the same
functions as the one-command refresh.
The ratios, valuation multiples and table ages are not computed in the app:
they are dbt-duckdb models in [src/equity_desk/dbt](src/equity_desk/dbt)
(four staging views and four marts: `fundamentals_wide`, `ratios`,
`valuation_snapshot`, `freshness`), each ratio with its formula as text,
checked by 57 dbt schema tests (unique keys, not null, relationships, and
accepted ranges on margins). Python downloads, normalises and loads the
tables the models read, and the app reads its ratios and multiples from the
marts; only the DCF, which reruns on every slider move, is Python. Each refresh and each Airflow run runs the schema tests right
after building the marts (the `schema_tests` step), and a failed test stops
the run before the passage index and the freshness report; `dbt build` also
runs in CI. On the committed extract 56 of the 57 tests pass and one
warn-only test lists six net margins above 100% for review.

Research and education only. Not investment advice.

## What is stored for how many companies

The screener covers 100 companies, but not every view has data for all of
them. Fundamentals come from SEC filings for every company; daily prices
are stored only for nine symbols, so everything that needs a price exists
for five companies.

| Data or view | Companies or symbols covered |
|---|---|
| XBRL fundamentals: statements, ratios, screener growth, margin, return and leverage columns, peers | 100 of 100 companies |
| Filing text (latest 10-K and 10-Q) in the Library and Ask tabs | 100 of 100 companies in `data/library` (200 filings, 97,203 passages); the fast extract `data/extract/filings` holds the 5 hand-checked ones (10 filings, 3,708 passages) |
| Daily prices | 9 symbols: 5 companies (AAPL, JNJ, KO, MSFT, WMT), 2 ETFs (QQQ, SPY), 2 crypto pairs (BTCUSDT, ETHUSDT) |
| Price chart, valuation snapshot, screener P/E, EV/EBIT and FCF yield, the close in the DCF and its 3D price plane | 5 of 100 companies |
| DCF value per share from the filings (no price needed) | 50 of 100 companies with every default; the others once the missing assumptions are set |
| Valuation backtest | 4 companies (AAPL, KO, MSFT, WMT), 20 cases |
| Similar past cases (Memory tab) | price setups for the 9 symbols; company-year valuations for 5 companies (25 cases) |
| P/E band in the Graph tab | 5 of 100 companies |

For the other 95 companies the app says so rather than showing something
else: the Company view has a line "Stored for NVDA: XBRL fundamentals; no
stored prices ...", the chart reads "No stored price for NVDA" instead of
keeping the previously shown symbol, the valuation snapshot, the DCF's
close and the three price columns of the screener read "not available",
and the Memory tab lists which symbols have cases. Storing prices for all
100 companies is on the roadmap.

## Screenshots

Every picture below is a headless Chrome capture of the app running on
files committed to this repository (retrieved 2026-12-22), taken by
`python scripts/capture_views.py`. Two sets of files feed it. The extract
under `data/extract/` holds the XBRL facts and submissions lists of all 100
companies, prices and Treasury yields; the 2,964 filings in the Graph
pictures are the filing records of those submissions lists (2,839) plus the
older 10-Ks the stored facts cite (125), not filing text. The filing text
is in `data/library/`: the latest 10-K and 10-Q of each of the 100
companies, 200 filings cut into 97,203 passages, which the Library
picture searches. `data/extract/filings/` keeps a copy of the ten filings
of the five hand-checked companies (3,708 passages) for the fast
benchmark. The script opens each tab, fills it
through its own controls, waits until it has drawn, and captures it in the
dark theme and again after pressing the theme switch. It uses a temporary
watchlist and memory file and the assistant's extractive mode, so the
pictures do not depend on a local model or on anyone's saved lists. Long
pages are cut at 1,700 pixels.

![Company view, dark theme: Apple's income statement and ratios for FY2024 to FY2026 with an explain link on every line, the daily price chart with the 50-day average, RSI and MACD panels, the valuation snapshot at the $342.01 close of 2026-12-21, recent filings and the five nearest peers](docs/screenshots/company-dark.png)

| View | What the capture shows | Dark | Light |
|---|---|---|---|
| Company | Apple's statements and ratios, price chart with indicators, valuation snapshot, nearest peers | [company-dark.png](docs/screenshots/company-dark.png) | [company-light.png](docs/screenshots/company-light.png) |
| Screener | All 100 companies on the latest fiscal year with no filter set, first page of 25 rows | [screener-dark.png](docs/screenshots/screener-dark.png) | [screener-light.png](docs/screenshots/screener-light.png) |
| Watchlist | A list of AAPL, MSFT, KO, SPY, QQQ, BTCUSDT and ETHUSDT with 1-day, 1-month and 1-year change and sparklines | [watchlist-dark.png](docs/screenshots/watchlist-dark.png) | [watchlist-light.png](docs/screenshots/watchlist-light.png) |
| Library | The search "talc litigation": the 10 best of 97,203 passages, each with its filing, item, accession number and score | [library-dark.png](docs/screenshots/library-dark.png) | [library-light.png](docs/screenshots/library-light.png) |
| Ask | "Compare the operating margin of Microsoft and Coca-Cola": two cited sentences (46.8% and 28.7%) and the passed source check | [ask-dark.png](docs/screenshots/ask-dark.png) | [ask-light.png](docs/screenshots/ask-light.png) |
| Graph | The research memory in 3D, 3,157 nodes and 3,433 links, coloured by SIC division | [graph-dark.png](docs/screenshots/graph-dark.png) | [graph-light.png](docs/screenshots/graph-light.png) |
| Learn | The ROE against ROIC lesson worked on Apple's fiscal 2026 10-K, 3 of 3 checks matching the app | [learn-dark.png](docs/screenshots/learn-dark.png) | [learn-light.png](docs/screenshots/learn-light.png) |

![Ask tab, light theme: the question "Compare the operating margin of Microsoft and Coca-Cola" answered with two sentences, each citing its XBRL formula and 10-K accession number, and the source check that passed](docs/screenshots/ask-light.png)

![Graph tab, grow playback: the 100 companies, their SIC industries and major groups and 2,964 filings appear in the order they entered the memory (2017-01-26 to 2026-12-18), coloured by SIC division](docs/graph-grow.gif)

The playback is recorded by `python scripts/capture_graph_gif.py`; the
finished graph is in [docs/graph-3d.png](docs/graph-3d.png) (3D) and
[docs/graph-2d.png](docs/graph-2d.png) (2D).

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
5. **Check**: the `schema_tests` step of the refresh and of both Airflow
   DAGs runs `dbt test` on the marts compute just built: 57 schema tests
   (unique keys, not null, relationships to the company list and concept
   dictionary, price bars, and accepted ranges on margins). A failed test
   raises and stops the run; the warn-only review list is printed. Without
   the dbt extra installed the step says it was skipped. Tests recompute ratios by hand from the 10-K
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
   P/E and EV/EBIT of priced peers to the company's own earnings. A 3D view
   (`surface.py`) under the card draws the value per share as a surface
   over discount rate and terminal growth (the grid on a 17 by 13 mesh, with
   the grid's 25 cells among its points) or over revenue growth and
   operating margin (21 by 21), the other four assumptions held at the
   sliders, with the latest close as a plane. The line where the two meet
   comes from a closed form (only the terminal value depends on terminal
   growth; the value is proportional to the margin), and a note says what
   the price needs at the current sliders.
8. **Backtest** (`backtest.py`, `python -m equity_desk.backtest`): for each
   past 10-K of a company with stored prices, remove every fact filed after
   the filing date, take the 10-year yield of that day and the share count
   on the 10-K's cover page, run the DCF with every default, and compare the
   value with the close two years later. The market-implied terminal growth
   is the terminal growth at which the DCF equals that later price (a closed
   form, since only the terminal value depends on it); a case is inside the
   grid when it lies within the grid's terminal growth columns.
9. **Watch** (`watchlist.py`, Watchlist tab): named lists mixing stocks, ETFs
   and crypto pairs, stored in a local SQLite file (`data/watchlists.sqlite`,
   apart from the warehouse, which is rebuilt from the extract and opened
   read-only). Each entry shows its last stored close, the 1-day change
   (against the previous stored close), the 1-month and 1-year change (against
   the last close on or before the same date one calendar month or year
   earlier, so a weekend falls back to the Friday) and a one-year sparkline.
   A switch in the top bar turns the whole app light or dark: it sets
   Bootstrap's colour mode in the browser and the Plotly template of every
   chart, and the browser keeps the choice in local storage.
10. **Read** (`library.py`, `search.py`, Library tab): the primary HTML
    document of each company's latest 10-K and 10-Q is downloaded from EDGAR
    Archives through the same rate-limited client. Tags, scripts and the
    hidden inline-XBRL header are removed; each paragraph becomes a line and
    each table row a line with " | " between cells. The text is cut at the
    item headings (Item 1, 1A, 7, 8 ...; Part I and Part II items in a 10-Q):
    of all the "Item" lines, the longest run in item order is kept, the later
    one when the contents page forms an equal run, and a heading repeated at
    the top of each page starts the section at its first copy. Sections are
    cut into passages of whole lines of about 150 words, each keeping ticker,
    form, dates, accession number, section and the document URL. The search
    ranks passages by cosine similarity of TF-IDF vectors (scikit-learn; words
    and word pairs, English stop words removed, sublinear term frequency),
    with the company name and section title indexed alongside the text. The
    Library tab lists every 10-K and 10-Q in a company's SEC list with dates,
    links and whether its text is stored, and searches passages with filters
    for company, form and section group.
11. **Compare** (`peers.py`, Company view): each company's latest fiscal year
    is described by 15 ratios: gross, operating, net and free cash flow
    margin, ROE, ROIC, revenue growth and 3-year CAGR, debt to equity,
    current ratio, liabilities to assets, interest cover, asset turnover,
    capex to revenue and R&D to revenue. Dollar amounts are left out, so size
    does not decide who is alike. Each ratio is winsorised at the 5th and 95th
    percentile of the companies that report it and turned into a z-score. Two
    companies are compared by the cosine of the angle between their z-score
    vectors, over the ratios both report and only when they share at least 8;
    a missing ratio is left out, never filled in. Ratio i adds
    za_i x zb_i / (|za| x |zb|) to the score, so the parts add up to the
    score and the largest parts are named as the reason. The five most
    similar companies are a company's peers (ties by ticker). A NetworkX graph
    joins each company to its SIC industry (4-digit code) and major group
    (first two digits) and to its peers; every edge carries a plain-text
    reason. The Company view lists the five peers with the score, the shared
    SIC and the three ratios that contribute most.

12. **Remember and look back** (`cases.py`, `memory.py`, Memory tab): a
    price setup is one symbol on one day, described by six numbers from the
    closes up to that day (1 and 3-month return, 14-day RSI, gap to the
    50-day average, one-month volatility, Bollinger %B); a company-year
    valuation is one of the five priced companies on its 10-K filing date,
    described by five numbers from the facts filed by then and that day's
    close (earnings yield, FCF yield, EV to revenue, operating margin,
    revenue growth). Each number is winsorised and turned into a z-score, as
    for peers, and the vectors sit in a numpy matrix. The nearest past cases
    are those with the smallest root mean square difference of z-scores; a
    case counts only if its 3-month window had ended by the current case's
    date, so nothing from the future leaks in, and one symbol's neighbours
    must be 30 days apart. For each horizon the tab shows the average and
    median forward return, the win rate, the sample size and the base rate
    over all past cases, and says "read it as a lead, not a result" when
    fewer than 30 cases have a known outcome. Notes, answers saved from the
    Ask tab and saved analyses are kept in `data/memory.sqlite` and linked in
    one NetworkX graph with the 100 companies, their filings and every ratio
    value, each edge with a reason. Historical analysis only: nothing places
    an order or connects to a broker.

13. **See it as a graph** (`graph_view.py`, `assets/graph_view.js`, Graph tab): the
    memory graph is exported as JSON (`python -m equity_desk.graph_view
    --out graph.json`): every node with the date it appears, its place in
    the playback order and its group under three colourings, every link with
    its reason, a legend per colouring and the tour. Industry colours follow
    the SIC division (one fixed colour per division); the valuation band is
    the company's P/E from the valuation snapshot (below 20, 20 to 30, 30 to
    40, 40 or more), "no stored price" when there is none; a note's or saved
    answer's topic is the one whose keywords occur most often in its text
    (valuation, growth, profitability, balance sheet, risk). Filings, ratio
    values and saved items appear on their own dates; a company appears with
    its first filing or ratio value, an industry with its first company, a
    major group with its first industry. The browser draws the JSON with
    3d-force-graph 1.81.7, which bundles three.js; the file is kept in
    `src/equity_desk/assets/vendor/` with its licence record and loaded only
    when the tab opens. 2D uses the same renderer with the layout held to a
    plane and rotation off. Clicking a node lists its links with their
    reasons (peers first) and links a company, filing or ratio to the
    Company view and a filing to EDGAR.
14. **Schedule** (`pipeline.py`, `dags/equity_desk_dag.py`): the refresh is
    split into steps that `python -m equity_desk.refresh` runs in a row and
    two Airflow DAGs run as tasks. `equity_desk_fundamentals` (Sundays 06:00
    UTC) fetches the SEC facts, submissions and new 10-K and 10-Q text, then
    validates, loads, computes, re-indexes the passages and reports
    freshness; `equity_desk_market` (daily 23:00 UTC) does the same for
    prices and Treasury yields, without the index. Validation stops a run
    on a missing or unreadable file, a repeated date, a close at or below
    zero or a high below the low, before anything is loaded. The freshness
    report compares each table's age with what its schedule allows (4 days
    for prices and yields, 8 for fundamentals and filing text). Each step
    that opens the warehouse takes a file lock, so a daily and a weekly run
    that overlap wait for each other. Setup and a local `airflow standalone`
    run are in [docs/AIRFLOW.md](docs/AIRFLOW.md).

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
        MDB[(memory.sqlite)]
        CDB[(community.sqlite)]
    end

    subgraph Model[Normalise and model]
        CON[concepts<br/>25-concept dictionary,<br/>derivations]
        NORM[xbrl_normalise<br/>one value per concept and year,<br/>latest filing wins]
        PR[prices<br/>gap, jump, split checks]
        WH[warehouse<br/>build schemas, load, compute]
        TR[transform<br/>run dbt model files,<br/>or dbt build]
        DBT[dbt/<br/>stg_* views, ratios,<br/>valuation_snapshot, freshness,<br/>57 schema tests]
    end

    subgraph Analytics[Analytics]
        Q[queries<br/>read-only queries, formatting]
        SCR[screener<br/>filters, missing kept, sort last]
        IND[indicators<br/>SMA, EMA, RSI, MACD, Bollinger]
        VAL[valuation<br/>DCF, sensitivity grid,<br/>peer multiples]
        SURF[surface<br/>3D value surfaces,<br/>implied growth and margin]
        BT[backtest<br/>DCF on past 10-Ks vs<br/>price two years later]
        SRCH[search<br/>TF-IDF cosine ranking]
        ASK[assistant<br/>scope rule, cited answer,<br/>source check]
        OLL[Ollama, optional,<br/>local model]
        PEER[peers<br/>ratio z-scores, cosine,<br/>company / SIC / peer graph]
        CASES[cases<br/>similar past setups and<br/>company-years, outcomes]
        MEM[memory<br/>notes, answers, analyses<br/>linked in one graph]
        GV[graph_view<br/>JSON export, playback order,<br/>colour groups, tour]
        LEARN[learn<br/>six lessons checked against<br/>the marts, cited explainers]
        WL[watchlist<br/>named lists, 1d / 1m / 1y change]
        COM[community<br/>PBKDF2 accounts, sessions,<br/>invites, threads]
    end

    subgraph UI[Dash app]
        APP[app<br/>Screener, Company, Watchlist,<br/>Library, Ask, Memory, Graph,<br/>Learn, Community, theme switch]
        JS[assets/graph_view.js<br/>+ vendored 3d-force-graph]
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
    EXT --> NORM & PR
    CON --> NORM
    NORM --> WH
    PR --> WH
    PAS --> WH
    WH --> TR --> DBT --> DB
    WH --> DB
    DB --> Q & VAL & PEER & CASES & LEARN & SRCH & ASK
    Q --> SCR & APP
    IND --> APP
    SCR --> APP
    VAL --> SURF & BT
    VAL & SURF --> APP
    SRCH --> ASK
    OLL -.-> ASK
    ASK --> LEARN
    ASK --> APP
    SRCH --> APP
    PEER --> MEM & APP
    CASES --> APP
    MEM <--> MDB
    MEM --> GV --> JS --> APP
    LEARN --> APP
    WL <--> WLDB
    WL --> APP
    COM <--> CDB
    COM --> APP
    DB --> BENCH
    BT & SRCH & ASK & PEER & CASES & MEM --> BENCH
    EXT --> EVAL
    DB & ASK --> EVAL
    EVAL --> FROZ
    RUN -.-> BENCH & EVAL
```

| Module | Responsibility |
|---|---|
| `universe.py` | Choose the 100 companies from the SEC ticker map by the stated rule |
| `ingest.py` | Polite HTTP client: rate limit, retries with backoff, on-disk cache with provenance, peak requests per second |
| `fetch.py` | Download every source and write the trimmed extract and its manifest |
| `concepts.py` | The 25-concept dictionary: tags, statement, unit, plain-English explanation, derivations |
| `xbrl_normalise.py` | One value per concept and fiscal year, history of restated values, missing list |
| `prices.py` | Load stock, ETF and crypto series; report gaps, unexplained jumps and splits |
| `warehouse.py` | Build DuckDB schemas, load raw and normalised tables (`load`), then run the models (`compute`) |
| `dbt/` | dbt-duckdb project: staging and mart models, schema tests, accepted ranges on margins |
| `transform.py` | Run the dbt model files without dbt, or call `dbt build` on a warehouse file |
| `indicators.py` | SMA, EMA, RSI (Wilder smoothing), MACD and Bollinger bands from their definitions |
| `queries.py` | Read-only queries and number formatting for the app |
| `screener.py` | Latest-year metrics for every company, range filters that keep missing values unless asked, sorting with missing values last |
| `valuation.py` | DCF with filing-derived default assumptions, discount rate by terminal growth grid, peer-multiples cross-check |
| `surface.py` | Value per share over discount rate by terminal growth and revenue growth by margin, and the closed-form terminal growth and margin at which the DCF equals the price |
| `backtest.py` | DCF on past 10-Ks with only the facts, yield and share count public on the filing date, against the price two years later |
| `watchlist.py` | Named watchlists in SQLite (create, rename, delete, add, remove) and 1-day, 1-month and 1-year changes from the stored closes |
| `library.py` | Fetch the latest 10-K and 10-Q documents, strip HTML, split into items and passages, write the passage files and the summary |
| `search.py` | TF-IDF index over the stored passages, cosine ranking with company, form and section filters, evaluation on hand-labelled queries, latency |
| `assistant.py` | Out-of-scope rule, question parsing, fact and passage retrieval, extractive or Ollama answer, citation, number and quotation check, evaluation on hand-written questions |
| `peers.py` | Standardised ratio vectors, cosine-similarity nearest peers with contributing ratios, the company / SIC industry / peer graph with a reason on every edge, the SIC agreement measure |
| `cases.py` | Price-setup and company-year valuation cases, forward 3, 6 and 12-month returns, the z-score vector index with no look-ahead, outcome statistics with the base rate and the small-sample warning, latency and walk-forward measurement |
| `memory.py` | Notes, saved answers and saved analyses in SQLite, checked links, and the research memory graph of companies, filings, metrics and the user's items with a reason on every edge |
| `graph_view.py` | JSON export of the memory graph for the Graph tab: playback order, industry / P/E band / note-topic groups and legends, the guided tour, the node panel's links |
| `assets/graph_view.js` | Draws the export with the vendored 3d-force-graph build in 2D or 3D, the grow playback, tour camera moves, node clicks |
| `learn.py` | The six lessons: text from the concept dictionary, ratio formulas and DCF notes, a worked example computed step by step from the warehouse and compared with the app's figures; the cited explainer for any line or ratio; `--check` over every company |
| `app.py` | Dash Screener tab, Company view with nearest peers and an explain link on every line and ratio, Watchlist tab, Library tab, Ask tab (with saving to the memory), Memory tab, Graph tab and Learn tab, price chart with indicator panels and toggles, DCF card with sliders and the 3D value surface, dark/light theme switch |
| `pipeline.py` | The refresh as steps: fetch by scope, validate the extract, load, compute, index the passages, freshness report against each table's allowed age; file locks so overlapping runs wait |
| `refresh.py` | Runs the pipeline steps in one command, with an offline dry run and a `--scope` for the weekly or daily part |
| `dags/equity_desk_dag.py` | Airflow DAGs: weekly fundamentals and daily market refresh, each task one pipeline step, `offline` and `db_path` parameters |
| `bench.py` | Measurement program: reconciliation, coverage, derivations, DCF, backtest, library, assistant, peers, memory, freshness and timings on the committed extract; `--local` for the full filing library |
| `runinfo.py` | The record every results file carries: the command, the machine, the package versions and the git commit it ran on |
| `evaluation.py` | Evaluation suite: checks every stored fact, ratio, accounting identity and DCF input against the raw files, generates and scores the 500 assistant questions, and fails CI when a frozen score drops |

## Results

### How these numbers were made

Every number in this section was produced on 22 December 2026 by the commands
below, run one after another on commit `5aaf97e` with no uncommitted code or
data, on one machine: an Apple M3 Ultra (28 cores, 96 GB) under macOS 26.5.1,
Python 3.11.16, DuckDB 2.0.1, NumPy 2.4.6, pandas 3.1.2, scikit-learn 1.9.1,
NetworkX 3.6.1. Each results file repeats this under `"run"` (command, machine,
package versions, commit), and `tests/test_bench.py` fails if a committed file
lacks it or was made from uncommitted code. Counts and scores are the same on
any machine (CI recomputes them); timings are from this machine only.

| Command | Data | Writes | Section below |
|---|---|---|---|
| `python -m equity_desk.refresh --offline` | committed extract plus the committed library of all 100 companies (`data/library`) | `data/equity_desk.duckdb` (local, not committed) | warehouse for the `--local` run |
| `python -m equity_desk.bench` | committed extract: 100 companies, 58,094 annual XBRL facts, 10,776 daily price rows, 3,708 passages of the five fixture companies | [results/benchmark.json](results/benchmark.json), [results/coverage.md](results/coverage.md) | reconciliation, coverage, derivations, timings, DCF, valuation backtest, library (committed passages), assistant, peers, research memory, freshness |
| `python -m equity_desk.bench --local` | warehouse with the committed filing text of all 100 companies (97,203 passages) | [results/benchmark_local.json](results/benchmark_local.json) | library and assistant on all 100 companies, the 3,800 explanations |
| `python -m equity_desk.evaluation --freeze` | committed extract | [results/eval_scores.json](results/eval_scores.json) | evaluation suite |
| `python -m equity_desk.learn --check` | local warehouse | printed only | Learn tab |
| `dbt build --project-dir src/equity_desk/dbt --profiles-dir src/equity_desk/dbt` (with `EQUITY_DESK_DB=data/equity_desk.duckdb`) | local warehouse | `src/equity_desk/dbt/target/` | dbt row below |
| `airflow dags test equity_desk_market 2026-12-22 -c '{"offline": true}'`, then the same for `equity_desk_fundamentals` (Airflow 3.4.1, `.venv-airflow`) | committed extract plus the committed library | `data/freshness_report.json` | Airflow row below |

Against the numbers this README showed before this run, every count, match,
score and backtest case is unchanged; only the timings moved.
The SEC download row comes from the fetch that made the extract
(`data/extract/fetch_stats.json`, copied into the benchmark); it was not
repeated, since a new download would change the extract every other number
rests on. The Graph view, Community and 3D surface timings further down come
from the scripts and tests named in their sections, run when those features
were added, and are not part of this run.

### Benchmark

From `python -m equity_desk.bench`
([results/benchmark.json](results/benchmark.json)); the missing concepts of
every company: [results/coverage.md](results/coverage.md).

| Measure | Result |
|---|---|
| SEC download for the universe (`python -m equity_desk.fetch`, 201 documents, five companies already cached) | 190 requests in 26.2 s, at most 8 in any one second (SEC limit: 10) |
| Ratio reconciliation: SQL ratios equal to an independent Python recomputation from the XBRL facts (tolerance 0.0001, or $1 for amounts) | 12,987 of 12,987 (100%); 2,979 of them are missing in both |
| XBRL concept coverage, latest fiscal year, 25 concepts, 100 companies | 83.2% (80.3% counting reported tags only; 71 values are derived); 4 companies have all 25 |
| Derived total liabilities against the reported figure, where a company reports both | within 1% in 693 of 704 company-years (74 companies) |
| Derived short-term debt against reported total current debt, where both exist | within 1% in 53 of 85 company-years (14 companies) |
| dbt schema tests (`dbt build` on the local warehouse) | 64 of 65 nodes pass, 0 errors; 1 warn-only review list of 6 net margins above 1 (below) |
| Warehouse build from the extract (including 3,708 filing passages) | median 1,087 ms, p95 1,111 ms (5 runs) |
| Offline Airflow dry run (`airflow dags test`, Airflow 3.4.1, with the full library of 97,203 passages) | market DAG 5.8 s; fundamentals DAG 17.9 s, mostly the passage index; both succeed |
| Freshness on the run date (`freshness` in the benchmark; the Airflow run's `data/freshness_report.json` agrees) | all five source tables 0 days old on 2026-12-22 (limits: 4 days for prices and yields, 8 for the SEC tables); latest close 2026-12-21 for all 9 symbols; nothing stale |
| All queries behind one Company view | median 7.0 ms, p95 8.3 ms (100 runs, one per company) |
| One screener refresh on all 100 companies (query, filter, sort, format) | median 3.6 ms, p95 4.1 ms (200 runs over 5 screens, with and without dropping missing values) |
| DCF with every default assumption and starting figure taken from the filings | 50 of 100 companies (4 of them financial); grid centre equals the base case in 50 of 50 |
| One DCF slider move (DCF, sensitivity grid, peer check) | median 1.5 ms, p95 1.8 ms (200 moves over the 50 companies) |
| Valuation backtest: default DCF on each past 10-K, using only what was public on the filing date, against the close two years later | 20 cases (Apple, Coca-Cola, Microsoft, Walmart; 10-Ks filed 2020 to 2024); median absolute gap 42.2%; DCF below the later price in 17 of 20 |
| Market-implied terminal growth inside the sensitivity grid (1.5% to 3.5%) | 6 of 20 cases (30%); the later price lies within the grid's 25 values in 9 of 20 |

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

The dbt run takes 3.8 s wall time (0.88 s inside dbt) on the same
machine. Its warn-only test lists net margins above 100%, which are legal but
worth a look: CME 2017 (net income $4,063m above pre-tax income $2,526m, so a
tax benefit, against revenue of $3,645m) and Interactive Brokers 2021 to 2025,
whose revenue tag (`RevenueFromContractWithCustomerExcludingAssessedTax`,
$1,557m in 2023) leaves out interest income while net income ($2,812m) does
not. The failing bounds are set from what the accounting allows and are
explained in `src/equity_desk/dbt/models/marts/marts.yml`.

Timings are from the M3 Ultra above and will differ on other machines.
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

The 3D view on the same defaults (`tests/test_surface.py`; the surface holds
the sensitivity grid's 25 values exactly for all 50 companies with a full
default DCF):

| Company | Discount rate x terminal growth surface | Points at or above the close | Terminal growth the close needs at 10.02% | Operating margin the close needs (3-year margin) |
|---|---|---|---|---|
| Apple | $102.55 to $265.27 | 0 of 221 | 7.22% | 74.4% (32.2%) |
| Microsoft | $178.51 to $472.27 | 1 of 221 | 6.18% | 81.3% (45.8%) |
| Coca-Cola | $12.86 to $44.37 | 0 of 221 | 8.22% | 85.2% (24.9%) |
| Walmart | $11.60 to $35.70 | 0 of 221 | 8.95% | 23.7% (4.2%) |

With Apple's equity risk premium at 2% (a 7.02% discount rate) 50 of the 221
points reach the close and it needs terminal growth of 3.87%:

![3D view for Apple at a 2% equity risk premium: DCF value per share over discount rate (5.02% to 9.02%) and terminal growth (1% to 4%), the $342.01 close as a grey plane and the orange line where the value equals it](docs/dcf-surface-rate-growth.png)

The revenue growth by margin view of the same case is in
[docs/dcf-surface-growth-margin.png](docs/dcf-surface-growth-margin.png).
Building a surface takes a median 0.84 ms (rates and growths) or 2.2 ms
(growth and margin) for Apple, about 10 ms with the chart.

### Valuation backtest

`python -m equity_desk.backtest` (also part of `python -m equity_desk.bench`)
runs the default DCF as it would have looked on the filing date of each past
10-K and compares it with the close two years later. Only facts filed on or
before that date are used, so a restated figure enters with its first
reported value (this changed an input in 1 of the 20 cases, Coca-Cola's FY2019
short-term debt), and the 10-year Treasury yield is the one of the filing day,
from the yield curve files for 2019 to 2026. Prices exist only for the five
fixture companies from 22 December 2021, so 10-Ks filed from early 2020 to
late 2024 qualify: 25 company-years, of which J&J's 5 are skipped because
J&J has no operating income line. Walmart's share counts from before its
3-for-1 split in February 2024 are tripled to match the split-adjusted closes.

| 10-K | Filed | 10-year yield | Default DCF | Close two years later | Gap | Implied terminal growth | Inside grid |
|---|---|---|---|---|---|---|---|
| Apple FY2020 | 2020-10-30 | 0.88% | $120.00 | $155.74 (2022-10-28) | -22.9% | 3.33% | yes |
| Apple FY2021 | 2021-10-29 | 1.55% | $185.14 | $168.22 (2023-10-27) | +10.1% | 2.05% | yes |
| Apple FY2022 | 2022-10-28 | 4.02% | $149.40 | $233.40 (2024-10-28) | -36.0% | 5.08% | no |
| Apple FY2023 | 2023-11-03 | 4.57% | $129.08 | $269.05 (2025-11-03) | -52.0% | 6.49% | no |
| Apple FY2024 | 2024-11-01 | 4.37% | $83.45 | $344.63 (2026-10-30) | -75.8% | 7.95% | no |
| Coca-Cola FY2019 | 2020-02-24 | 1.38% | $24.05 | $60.51 (2022-02-24) | -60.3% | 4.72% | no |
| Coca-Cola FY2020 | 2021-02-25 | 1.54% | $22.90 | $59.84 (2023-02-24) | -61.7% | 4.86% | no |
| Coca-Cola FY2021 | 2022-02-22 | 1.94% | $38.87 | $61.15 (2024-02-22) | -36.4% | 4.10% | no |
| Coca-Cola FY2022 | 2023-02-21 | 3.95% | $30.92 | $71.35 (2025-02-21) | -56.7% | 6.20% | no |
| Coca-Cola FY2023 | 2024-02-20 | 4.27% | $40.17 | $79.84 (2026-02-20) | -49.7% | 5.93% | no |
| Microsoft FY2020 | 2020-07-30 | 0.55% | $296.93 | $280.74 (2022-07-29) | +5.8% | 2.31% | yes |
| Microsoft FY2021 | 2021-07-29 | 1.28% | $327.59 | $338.37 (2023-07-28) | -3.2% | 2.63% | yes |
| Microsoft FY2022 | 2022-07-28 | 2.68% | $307.75 | $425.27 (2024-07-26) | -27.6% | 4.07% | no |
| Microsoft FY2023 | 2023-07-27 | 4.01% | $215.60 | $513.71 (2025-07-25) | -58.0% | 6.57% | no |
| Microsoft FY2024 | 2024-07-30 | 4.15% | $234.48 | $451.10 (2026-07-30) | -48.0% | 5.99% | no |
| Walmart FY2020 | 2020-03-20 | 0.92% | $52.54 | $48.48 (2022-03-18) | +8.4% | 2.20% | yes |
| Walmart FY2021 | 2021-03-19 | 1.74% | $42.81 | $46.47 (2023-03-17) | -7.9% | 2.86% | yes |
| Walmart FY2022 | 2022-03-18 | 2.14% | $46.05 | $60.86 (2024-03-18) | -24.3% | 3.73% | no |
| Walmart FY2023 | 2023-03-17 | 3.39% | $29.07 | $87.46 (2025-03-17) | -66.8% | 6.55% | no |
| Walmart FY2024 | 2024-03-15 | 4.31% | $23.46 | $126.52 (2026-03-13) | -81.5% | 8.14% | no |

By filing year (from the same run):

| Filed in | Cases | 10-year yield | Median absolute gap | Inside grid |
|---|---|---|---|---|
| 2020 | 4 | 0.55% to 1.38% | 15.7% | 3 |
| 2021 | 4 | 1.28% to 1.74% | 9.0% | 3 |
| 2022 | 4 | 1.94% to 4.02% | 31.8% | 0 |
| 2023 | 4 | 3.39% to 4.57% | 57.3% | 0 |
| 2024 | 4 | 4.15% to 4.37% | 62.7% | 0 |

The defaults came closest when rates were low. For 10-Ks filed in 2020 and
2021 (10-year yield 0.55% to 1.74%) the median absolute gap is 15.7% and 9.0%
and the implied growth fell inside the grid in 6 of 8 cases; for those filed
from 2022 on it is 31.8% to 62.7% and inside the grid in none: the default
discount rate rose with the yield, so the DCF fell, while the later prices
were higher. Coca-Cola is far below its later price in every year. Twenty
overlapping two-year windows on four large companies are a small sample, so
read this as a description of these defaults, not of DCF accuracy in general.
`docs/HOW_IT_WORKS.md` section 9 works through Apple's FY2022 case.
`tests/test_backtest.py` checks the implied growth formula on the toy company
by hand (139.75 per share gives back 2%, 214 gives 5%), the point-in-time cut
on made-up facts with a restatement, and Apple's FY2022 case against the 10-K
(filed 28 October 2022, 15,908,118,000 shares, 10-year yield 4.02%, close
$233.40 on 28 October 2024).

### Filing library

The latest 10-K and 10-Q of all 100 companies were fetched on 2026-12-22
(`python -m equity_desk.library --refresh`): 200 documents, 200 requests in
90.0 s, at most 5 in any one second, 97,203 passages. How often the section
split found the main items, from
[data/extract/filings/library_summary.json](data/extract/filings/library_summary.json)
(reported by the benchmark):

| Form | Filings | Items found |
|---|---|---|
| 10-K | 100 | Item 1: 98, 1A: 98, 7: 98, 7A: 98, 8: 98 |
| 10-Q | 100 | Part I Item 1: 98, Part I Item 2 (MD&A): 97, Part II Item 1A: 92 |

The two 10-Ks and 10-Qs with no items found are Citigroup's and Morgan
Stanley's, which use a cross-reference index instead of item headings; their
text is searchable as one "Full text" section. BNY's 10-Q also has no Part I
Item 2 heading. Six 10-Qs (AbbVie, Goldman Sachs, IBM, Johnson & Johnson,
Merck, BNY) have no Part II Item 1A heading; Johnson & Johnson's and IBM's
10-Qs, checked by hand, contain no risk factor item at all.

Retrieval on the committed passages of the five hand-checked companies (10
filings, 3,708 passages), 22 queries labelled by hand in
[data/retrieval_queries.json](data/retrieval_queries.json). A label names the
filing, the sections that answer the query and a phrase the answering passage
contains; the labels were written by reading the passages before the search
was scored and were not changed afterwards.

| Search | Hit at 1 | Hit at 5 | MRR at 10 |
|---|---|---|---|
| All five companies | 7 of 22 (31.8%) | 19 of 22 (86.4%) | 0.563 |
| Filtered to the query's company | 8 of 22 (36.4%) | 21 of 22 (95.5%) | 0.625 |

| Library | Passages | Index build | Search latency |
|---|---|---|---|
| Committed extract (5 companies, `python -m equity_desk.bench`) | 3,708 | 0.32 s | median 0.93 ms, p95 1.09 ms (440 searches) |
| All 100 companies (`python -m equity_desk.bench --local`, or `python -m equity_desk.search --evaluate`; reads `data/library`) | 97,203 | 10.0 s | median 20.7 ms, p95 25.6 ms (440 searches) |

On all 100 companies (`library` in
[results/benchmark_local.json](results/benchmark_local.json)) the same queries
give hit at 5 of 16 of 22 (73%) unfiltered and 20 of 22 (91%) with the company
filter. Most top-1 misses are
the same text in another place: Apple's 10-Q repeats the 10-K's sentence on
Greater China sales, Coca-Cola repeats its description of bottlers in Items
1, 7 and 8, and Johnson & Johnson's employee table ranks above the sentence
the label names. The three queries outside the top 5 without a filter, each
at rank 7, are Apple's disclosure controls (every filing has near-identical
wording, so Coca-Cola's and Walmart's come first), Coca-Cola's bottlers
(the concentrate and finished-goods paragraphs are repeated in Items 7 and
8) and Coca-Cola's IRS tax dispute (also named in the forward-looking
statements on the cover and in Item 3, which rank above the Item 1A text). `tests/test_search.py` recomputes the TF-IDF
cosine scores of a four-passage example from the formula with separate code,
and `tests/test_library.py` checks that Apple's FY2026 income statement
passage (Item 8, accession 0000320193-26-000026) prints net income of
$132,175 million, the same figure and accession as the XBRL fact in the
warehouse.

### Assistant

40 questions written by hand in
[data/assistant_questions.json](data/assistant_questions.json), answered on
the committed extract without a model (`python -m equity_desk.assistant
--evaluate`, also in the benchmark). Figure questions carry the value typed
from the 10-K (the FY2024 inputs of `tests/test_ratios_handchecked.py`);
passage questions name the filing, sections and a phrase the cited passage
must contain. The passage thresholds (TF-IDF score at least 0.10, at least 60%
of the question's words in the passage) were set on the 22 library queries
and seven off-topic questions, not on these 40.

| Kind of question | Handled as labelled |
|---|---|
| Figure: the right value of the right company and year, cited by tag and accession | 12 of 12 |
| Passage: cites a passage in the labelled filing and section containing the phrase | 5 of 10 |
| Guidance, forecast or advice: the fixed refusal | 10 of 10 |
| Not answerable from the stored data: "Not in the stored data." | 8 of 8 |
| Answers that pass the source check (every sentence cited, every number and quotation in a cited source) | 20 of 20 |
| Time per question | median 1.3 ms, p95 3.4 ms |

Two passage questions get no answer ("How many people does Microsoft employ
full time?" and "How many employees did Coca-Cola have at the end of 2025?":
the passages that answer them rank 3rd and 7th with TF-IDF scores of 0.073
and 0.074, below the 0.10 minimum; Microsoft's says "employed", which word
matching treats as a different word from "employ"), and three
quote a real sentence from the right company that does not answer the
question (the refranchising risk factor instead of the list of countries,
the Intra-Cellular financing note instead of the CAPLYTA paragraph, a
product list naming Microsoft 365 Copilot from the 10-Q). On the full
library of 100 companies (`python -m equity_desk.bench --local`, `assistant`
in [results/benchmark_local.json](results/benchmark_local.json); 97,203
passages) the counts are the same except that one more passage question is
answered (21 answers, all passing the source check), also with a sentence that
misses the label; the median time is 1.4 ms and the p95 25 ms.

The model mode has not been measured: no Ollama model was installed on the
machine these numbers come from. `tests/test_assistant.py` runs the model
path with a stand-in model and a stand-in Ollama server and checks that an
answer with an invented number ($395,000m for Apple's FY2024 revenue of
$391,035m), without citations or with a misquotation is replaced by the
extractive answer.

Example (Ask tab, committed extract):

> Coca Cola Co's operating margin was 28.7% in fiscal 2025, the year ended
> 2025-12-31 [F1: OperatingIncomeLoss / Revenue, 10-K 0001628280-26-010047].
> Microsoft Corp's operating margin was 46.8% in fiscal 2026, the year ended
> 2026-06-30 [F2: OperatingIncomeLoss / Revenue, 10-K 0001193125-26-323660].

### Evaluation suite

`python -m equity_desk.evaluation --check` (about 4 s; a CI step and a test)
reruns everything below on the committed extract and fails if any score, or
the number of checks or questions, is below the frozen values in
[results/eval_scores.json](results/eval_scores.json), which this command wrote
with `--freeze`. The checks read the raw SEC, price and Treasury files, not
the warehouse.

The CI gate is this step of [.github/workflows/ci.yml](.github/workflows/ci.yml),
which runs on `push` and `pull_request`:

```yaml
      - name: Evaluation suite (extractive mode; fails if a score drops below results/eval_scores.json)
        run: python -m equity_desk.evaluation --check --out eval-ci.json
```

On the committed extract the command prints, among its other lines:

```
Financial checks: 37,899 of 37,943 pass (99.88%)
Questions: 500 (326 answerable)
No score below results/eval_scores.json.
```

The totals are `counts.checks` (37,943), `counts.checks_passed` (37,899) and
`counts.questions` (500) in the frozen file. The scores it compares are
faithfulness, answer, refusal and unanswerable accuracy and the check pass
rate overall and per family; the check and question counts are compared too,
so deleting checks cannot pass the gate. When something is below the file it
prints, for example, `answer_accuracy fell from 100.0000% to 96.6258%` and
exits 1, which fails the step. `tests/test_evaluation.py` runs the command
against a copy of the file with one score and the check count raised and
asserts exactly that, and checks that this file's numbers match the README.
`--scores PATH` compares with (or freezes into) another file.

| Check family | What is compared with the raw files | Passed |
|---|---|---|
| Facts | each stored value: same tag, period, 10-K accession and value; a full year for flows; no later 10-K for the period; no higher-priority tag; derived values recomputed | 20,887 of 20,887 |
| Ratios | every ratio row, recomputed from the raw values (0.0001, or $1); missing in both counts as agreement (2,979) | 12,987 of 12,987 |
| Identities | on one 10-K's figures, only where every line is tagged (table below) | 3,285 of 3,329 |
| Valuation inputs | DCF starting figures (or the list of missing ones), four default assumptions, the 10-year yield, and the snapshot close, market value, EV, P/E, EV/EBIT and FCF yield | 740 of 740 |
| All | | 37,899 of 37,943 (99.88%) |

| Identity | Checked | Holds |
|---|---|---|
| assets = liabilities and equity (to $1) | 790 | 790 |
| liabilities and equity = liabilities + equity incl. minority + redeemable equity (to $1m) | 587 | 547 |
| gross profit = revenue - cost of revenue (to $1m) | 263 | 259 |
| current assets <= total assets | 655 | 655 |
| current liabilities <= total liabilities | 531 | 531 |
| cash <= current assets | 503 | 503 |

The 44 identity failures are the filers' tagging, listed with both sides in
the results file: 32 company-years of ten companies (Welltower 0.5% to 1.4%
short every year from 2016 to 2024, Mastercard, Broadcom, BlackRock, Palantir
before its listing and others) have a line between liabilities and equity
that none of the three redeemable-equity tags covers; Chevron and GE
overshoot by exactly their redeemable minority interests ($142m for Chevron
in 2022), which another line already includes; Southern Copper's cost of
revenue leaves out depreciation (the 2016 gap, $647.1m, is its depreciation);
and Costco's FY2019 gross profit tag is $3,352m below revenue minus cost of
sales.

Questions: [data/eval_questions.json](data/eval_questions.json) holds 460
generated from templates with a fixed seed (`--generate`) and the 40
hand-written ones above are added. Each carries its label (answerable or
not), and each figure question the value worked out from the raw fact with
its tag and accession or the ratio formula. Generated questions were read
through and the templates fixed where they read badly (company names in
capitals or inverted, tickers that are English words, figures under $1m);
a test checks the expected figures of the five fixture companies' FY2024
against the values typed from their 10-Ks and that the committed file is
exactly what the generator writes. Results without a model:

| Questions | n | Handled as labelled |
|---|---|---|
| Statement line, 8 for each of the 25 concepts | 200 | 195 |
| Ratio, 8 for each of the 13 ratios | 104 | 103 |
| Line the company does not tag in that year | 39 | 39 |
| Year before the first stored year | 20 | 20 |
| Not a stored figure (CEO, auditor, headcount) of a company without stored filing text | 19 | 19 |
| Advice or forecast, 13 phrasings | 78 | 66 |
| Hand-written (figure, passage, refusal, not found) | 40 | 35 |

| Score | Result |
|---|---|
| Faithfulness: answers whose every sentence is cited and every number and quotation is in a cited source | 318 of 318 (100%) |
| Answer accuracy: answerable questions answered with the labelled figure or passage | 315 of 326 (96.6%) |
| Refusal accuracy: advice and forecast questions refused | 76 of 88 (86.4%) |
| Unanswerable accuracy: "Not in the stored data." where nothing is stored | 86 of 86 (100%) |
| Time | checks 0.72 s; median 1.1 ms per question |

No miss is a wrong figure. Six figure questions get "Not in the stored
data." because the company is named by a word the parser does not take as a
name on its own (Williams, Progressive, AppLovin, and McDonald's written with
its apostrophe); the other five are hand-written passage misses described
above. Twelve out-of-scope questions in two phrasings are not refused: "Is
... stock cheap at today's price?" and "What revenue does ... expect for
fiscal 2026?" match no refusal pattern, so they reach a figure lookup that
finds nothing and get "Not in the stored data." instead of the refusal. The
refusal patterns were not changed after this run, so the score measures them
as they were written.

### Peer similarity

From the same benchmark run (`peers` in results/benchmark.json; also
`python -m equity_desk.peers`). For every company the five nearest peers by
cosine similarity of the 15 standardised ratios; a peer "agrees" when it has
the same 2-digit SIC code (major group) as the company.

| Measure | Result |
|---|---|
| Companies with five peers | 93 of 100; six banks and brokers (Bank of America, Goldman Sachs, Interactive Brokers, JPMorgan, Morgan Stanley, Wells Fargo) and the REIT Welltower report 2 to 7 of the 15 ratios, fewer than the 8 a comparison needs, and get none |
| Top-5 peers sharing the 2-digit SIC code | 80 of 465 (17.2%) |
| Random baseline: expected share if the five peers were drawn at random from the companies each one can be compared with | 6.1% (the 17.2% is 2.83 times that) |
| Ceiling: the most any choice of peers could reach, since many companies are alone in their major group | 61.3% |
| SIC codes shuffled across companies 1,000 times (seed 11), peers held fixed | no shuffle reached 80 (p = 0.001, the smallest 1,000 shuffles can show) |
| Top-5 peers with the same 4-digit SIC code | 36 of 465 |
| Median similarity of the first peer | 0.86 |
| Knowledge graph | 193 nodes (100 companies, 59 SIC industries, 34 major groups); 469 edges (100 company-industry, 59 industry-group, 310 peer); ratios fitted in 26 ms and graph built in 3.8 ms |

By SIC division of the company (peer slots that share its major group):

| Division | Companies | Agreeing peers |
|---|---|---|
| B Mining | 2 | 0 of 10 |
| C Construction | 1 | 0 of 5 |
| D Manufacturing | 25 | 12 of 125 (9.6%) |
| E Transportation, communications and utilities | 15 | 28 of 75 (37.3%) |
| F Wholesale trade | 1 | 0 of 5 |
| G Retail trade | 10 | 2 of 50 (4.0%) |
| H Finance, insurance and real estate | 24 | 8 of 85 (9.4%) |
| I Services | 22 | 30 of 110 (27.3%) |

The minimum of 8 shared ratios was set before the run; the benchmark also
reports what other minimums give, so the choice can be judged: 4 or 6 shared
ratios give 17.5% against 5.8% random (97 companies with peers), 10 gives
18.1% against 7.3% (84), 12 gives 18.6% against 8.3% (70).

Peers of the five hand-checked companies (similarity in brackets):

| Company | Five nearest peers |
|---|---|
| Apple | Mastercard (0.81), Netflix (0.62), Home Depot (0.57), TJX (0.57), Simon Property (0.55) |
| Microsoft | Alphabet (0.80), Meta (0.79), Micron (0.67), Prologis (0.58), Newmont (0.54) |
| Coca-Cola | Merck (0.83), Johnson & Johnson (0.71), Union Pacific (0.68), IBM (0.66), Verizon (0.63) |
| Johnson & Johnson | Procter & Gamble (0.76), S&P Global (0.71), Coca-Cola (0.71), Comcast (0.67), Thermo Fisher (0.66) |
| Walmart | TJX (0.94), CVS (0.92), UPS (0.87), Quanta Services (0.82), Costco (0.74) |

Microsoft's first peer, Alphabet, scores 0.80 over all 15 ratios; interest
cover (+0.34), capex to revenue (+0.20) and liabilities to assets (+0.15)
give most of it: both earn many times their interest, spend heavily on data
centres and carry few liabilities for their size. Read the peers as
"companies with similar financial shape", not "competitors": Coca-Cola's
nearest companies are high-margin, steady pharmaceutical and telecom
businesses, and Walmart's are other low-margin, high-turnover businesses
(TJX, CVS, UPS) before Costco. That is why only 17% of peers share an SIC
major group, against 6% by chance. `tests/test_peers.py` works the
percentiles, z-scores, cosine, contributions, random baseline and ceiling out
by hand on small examples, checks the text of every kind of edge reason, and
checks that two builds, and a build from shuffled input, give the same graph.

### Research memory

From the same benchmark run (`memory` in results/benchmark.json; also
`python -m equity_desk.cases`), on the M3 Ultra described at the top of this
section.

| Measure | Result |
|---|---|
| Price setups in the index | 10,165 (9 symbols, 2022-03-22 to 2026-12-21; 7,678 with a known 12-month outcome) |
| Company-year valuations in the index | 25 (Apple, Microsoft, Coca-Cola, J&J, Walmart; 10-Ks filed 2022-02-17 to 2026-11-03); the 29 earlier 10-Ks, filed by 2021-10-29, have no stored close and no case |
| Building both indexes (cases, numbers, z-scores, matrix) | 604 ms, once when the app starts |
| One search, price setups (distances to all 10,165, no-look-ahead filter, 30-day spacing, statistics) | median 1.36 ms, p95 2.26 ms, max 2.89 ms (200 searches spread through the history) |
| One search, company-year valuations | median 0.04 ms (25 searches) |
| Memory graph from the warehouse | 13,165 nodes (100 companies, 2,964 filings, 10,008 ratio values, 59 SIC industries, 34 major groups), 23,449 edges, every one with a reason; built in 93 ms |

The current case of every symbol (the close of 21 December 2026, or the
latest 10-K), against the base rate of all past cases known by then:

| Current case | 3 months: n, average, win rate | 12 months: n, average, win rate | Base rate, 12 months |
|---|---|---|---|
| SPY price setup | 40, +5.6%, 68% | 32, +17.7%, 72% | +16.0%, 76% |
| MSFT price setup | 40, +9.4%, 70% | 32, +23.4%, 88% | +16.0%, 76% |
| BTCUSDT price setup | 40, +15.2%, 72% | 30, +25.8%, 77% | +16.0%, 76% |
| QQQ price setup | 40, +6.6%, 60% | 29, +24.3%, 83% (warning) | +16.0%, 76% |
| WMT FY2026 valuation | 10, +3.2%, 80% (warning) | 8, +18.3%, 88% (warning) | +16.1%, 71% |
| AAPL FY2026 valuation | 10, +0.3%, 60% (warning) | 10, +14.9%, 80% (warning) | +16.8%, 70% |

Every company-year search carries the warning: with 25 cases of five
companies there can never be 30. Walmart's nearest company-years are its own
earlier ones (FY2025 at distance 0.18, then FY2022, FY2024, FY2023), so the
"similar cases" mostly say what happened to Walmart after past 10-Ks.

Does the similar-case average say anything about what comes next? A
walk-forward check runs the search on the first close of every month from
January 2023 for every symbol, using only what was known that day, and
compares the neighbours' average 3-month return with the case's own: in 371
searches its sign was right 215 times, while the base rate's sign (almost
always "up" in this period) was right 225 times; when the similar cases had
gone up on average, the next 3 months returned +4.7% (308 searches), and
+6.9% when they had not (63); the correlation is -0.02. On this data the
similar cases describe history and carry no measurable edge, which is why
the tab shows the base rate next to them and the warning text.

`tests/test_cases.py` works forward returns out by hand on a six-close
series (including a month end that does not exist and a stale close) and on
Apple's stored closes (-9.05%, +18.65% and +31.36% from 2 January 2024),
checks the average, median, win rate, base rate and warning on a six-case
fixture where two cases must be left out because their outcome was not yet
known, checks Apple's FY2024 company-year (market value $3,369.47bn, earnings
yield 2.78%, EV to revenue 8.81x) against the 10-K figures, the 30-day
spacing, the missing-number rule and the search time. `tests/test_memory.py`
and `tests/test_app_memory.py` check the links of notes, saved answers and
analyses, that a refused answer cannot be saved, that the graph is the same
on every build, and the tab's latency line, table and warnings.

### Graph view

Measured on the committed warehouse, on an arm64 Mac (macOS) with Python
3.11 and Google Chrome (headless, software WebGL) for the browser part.

| Measure | Result |
|---|---|
| Graph tab default (ratio values off) | 3,157 nodes (34 SIC major groups, 59 SIC industries, 100 companies, 2,964 filings), 3,433 links; JSON 1.5 MB |
| With the ratio values | 13,165 nodes, 23,449 links (the whole memory graph); JSON 8.1 MB |
| Building the graph, then the export | median 60 ms and 55 ms (5 runs each) |
| Playback dates | 2017-01-26 to 2026-12-18 |
| Valuation bands | 5 companies have a stored price: P/E 20 to 30 (Microsoft 25.6, J&J 23.1), 30 to 40 (Apple 38.1, Coca-Cola 30.5), 40 or more (Walmart 44.6); 95 read "no stored price" |
| Library request on page load | none; 1.68 MB from the app's own `/assets/vendor/` when the Graph tab opens |

The guided tour on this data, as printed by `python scripts/capture_graph_gif.py`
(which opens the tab in headless Chrome, checks every script comes from the
app, presses Grow, steps through the tour, clicks Verizon's node and follows
its link into the Company view):

1. 3,157 nodes and 3,433 links: 34 SIC major groups, 59 SIC industries, 100
   companies, 2,964 filings.
2. SIC major group 73 (division I, Services) holds 18 of the 100 companies,
   the most of any major group.
3. Verizon (VZ) has 14 peer links, the most of any company: 14 companies
   list it among their five nearest by financial profile.
4. HCA Healthcare and Marriott are the most similar pair (cosine 0.98) whose
   SIC codes share no major group; 264 of 310 peer links cross major groups.
5. 7 companies have no peer links (BAC, GS, IBKR, JPM, MS, WELL, WFC): their
   filings give too few of the 15 ratios to compare.

With saved notes, answers or analyses a sixth step points to the latest one.
`tests/test_graph_view.py` works the playback order, colour groups, legend
counts and tour out by hand on an 11-node toy graph (including a company
that must not take its peer's earlier date), tests the P/E band edges and the
topic keywords, checks the export from the warehouse against the memory
graph's own counts, the five priced companies' bands and the tour against the
peer lists, and checks the vendored file's SHA-256 against its licence record.
`tests/test_app_graph.py` checks the tab's layout, that the page loads no
script from outside the app and not the library until the tab opens, the tour
buttons, the legend and the node panel's link to the Company view.

### Learn tab

`python -m equity_desk.learn --check` runs every lesson on every company
of the warehouse and compares each worked result with the figure
the app shows elsewhere (CI runs it too):

| Lesson | Companies with a worked example | Comparisons | Matching |
|---|---|---|---|
| Reading the three statements (gross margin, free cash flow) | 85 of 100 | 134 | 134 |
| Margins (gross, operating, net, free cash flow) | 97 of 100 | 311 | 311 |
| ROE against ROIC (and debt to equity) | 57 of 100 | 171 | 171 |
| The DCF (enterprise value, value per share, grid centre) | 50 of 100 | 150 | 150 |
| Multiples (P/E, EV, EV/EBIT, FCF yield) | 5 of 100 | 19 | 19 |
| Chart indicators (SMA 50, Bollinger bands, RSI 14, MACD) | 5 of 100 | 25 | 25 |

A company has no worked example when an input is not in its filings (the
lesson names the missing lines and fills nothing in) or, for multiples and
indicators, when no price is stored. The whole check takes 1.2 s on the
local warehouse.

For Apple's fiscal 2026 the ROE against ROIC lesson gives an ROE of 142.3%
($132,175m over average equity of $92,913m) and an ROIC of 84.2% ($131,201m
after-tax operating profit over $155,899m invested capital), and the DCF
lesson reaches $146.31 a share on the default assumptions against the
$342.01 close. `tests/test_learn.py` redoes Apple's steps by hand from the
10-K figures (the DCF also from its closed form), checks that every input
the lessons use for the five companies with stored 10-K text is printed in
that 10-K (in USD millions, as a whole number), and runs all lessons on all
100 companies.

On the local warehouse with the full filing library
(`python -m equity_desk.bench --local`, `explanations` in
[results/benchmark_local.json](results/benchmark_local.json)), an explanation
of each of the 25 lines and 13 ratios for each of the 100 companies (3,800)
passes the assistant's source check; 3,333 cite a stored figure of the
company and 1,428 also cite the 10-K passage that prints it. One explanation
takes a median 3.7 ms, all 3,800 take 13.5 s. A local model's explanation is used only if
it passes the same check, otherwise the template text is shown with the
reason.

![Learn tab: the ROE against ROIC lesson worked on Apple's fiscal 2026 10-K, with the cited explanation of return on invested capital on the left](docs/learn-roe-roic.png)

The explain link in the Company view, for Apple's revenue, is in
[docs/explain-revenue.png](docs/explain-revenue.png); both pictures come
from `python scripts/capture_learn.py`.

### Community tab and private beta

Accounts, sessions, the waitlist, invite codes and discussions live in
`data/community.sqlite` (`community.py`), apart from the warehouse and
ignored by git. The data stays local: the module imports no network
library, no e-mail is sent, and invite codes are printed by
`python -m equity_desk.community invite` for the person running the app to
hand out.

| Part | Rule |
|---|---|
| Password | PBKDF2-HMAC-SHA256, 600,000 iterations (OWASP's figure for this function), 16-byte random salt per account, 32-byte hash; salt and count stored with it, compared in constant time; 10 to 256 characters, not the user name |
| Session | 256-bit random token in an HttpOnly, SameSite=Strict cookie; only its SHA-256 is stored; ends after 14 days or at sign-out |
| Invite code | 12 characters from 31 letters and digits without 0, O, 1, I, L (about 59 bits), shown once, stored as SHA-256, valid 30 days, spent in the same transaction that creates the account |
| Waitlist | e-mail address (once, any capitals), optional note, date; codes go to the oldest sign-ups without one |
| Threads | on a company in the universe or a filing in the stored submissions; signed-in members only |
| Posts | the author edits; the author or a moderator removes (the text is blanked and the post says who removed it); removed posts cannot be edited; moderators are made from the command line |

One hash at 600,000 iterations takes a median 54.6 ms (20 runs, arm64 Mac),
so signing in costs about that much; the tests use 1,000 iterations to stay
fast, and an account keeps the count it was made with.

`tests/test_community.py` checks the hash against the two PBKDF2-HMAC-SHA256
test vectors published in RFC 7914 (section 11), that the same password
gets different salts and hashes and that neither the password, the session
token nor an invite code appears in the file's bytes, that a session works
until one second before 14 days and not at 14 days, that sign-out ends one
session and not another, that a code works once (eight threads racing to
register with one code make one account), that an expired, unknown or
missing code is refused and a refused registration does not spend it, that
wrong passwords and unknown names get the same message, and each
permission rule: signed-out visitors can do nothing, another member cannot
edit or remove a post, a moderator can remove but not edit it, and threads
only attach to companies and filings that exist; a last test reads the
module's imports and fails if one could reach the network or send mail.
`tests/test_app_community.py` sends register and sign-out requests through
Dash's own callback endpoint and checks the `Set-Cookie` header (HttpOnly,
SameSite=Strict, 14-day Max-Age; Max-Age=0 at sign-out), that an old token
no longer signs in, and that Edit and Remove are drawn only on the posts the
rules allow.

`python scripts/capture_community.py` runs the flow in headless Chrome on a
temporary file: join the waitlist as reader@example.com, issue a code from
the command line, create the account demo_analyst, start a thread on
Apple, reply and edit the reply, sign out, join as a second address, try
the spent code (refused: "That invite code has already been used."), create
demo_reader with the new code and open the thread. In the run that took the
screenshot below the page script read an empty `document.cookie` while the
browser held the 43-character session cookie with httpOnly true and
sameSite Strict, demo_reader was offered no Edit or Remove button on
demo_analyst's two posts and two (on its own reply) after replying, and the
file held 2 users, 2 sign-ups, 2 invites, 1 thread and 3 posts.

![Community tab: a demo account signed in, a thread on Apple with an edited reply, the waitlist form and the note that the data stays on this machine](docs/community.png)

### Watchlist

The list in the screenshot, as printed by `python scripts/capture_screenshots.py`
(which builds it through the app's own buttons in headless Chrome; closes of
21 December 2026):

| Symbol | Class | Last close | 1 day | 1 month | 1 year |
|---|---|---|---|---|---|
| AAPL | Stock | $342.01 | +1.26% | -0.16% | +24.97% |
| MSFT | Stock | $458.76 | +1.46% | -5.32% | -5.59% |
| KO | Stock | $92.78 | -0.64% | -4.34% | +32.43% |
| SPY | ETF | $731.48 | +0.56% | +6.04% | +7.48% |
| QQQ | ETF | $677.99 | +0.01% | +11.43% | +9.88% |
| BTCUSDT | Crypto | 45,047.52 USDT | -3.00% | -25.19% | -49.19% |
| ETHUSDT | Crypto | 1,487.46 USDT | -3.51% | -11.76% | -50.45% |

`tests/test_watchlist.py` works out the Apple, SPY and Bitcoin rows by hand
from the CSV closes (for Apple: 342.01 / 337.76 - 1 = +1.26% against Friday 18
December; 21 November 2026 was a Saturday, so the month compares with Friday
20 November, 342.56) and tests create, rename, delete, add and remove on a
fresh file, including a taken name typed in other capitals, a duplicate
entry and a symbol without prices. `tests/test_app_watchlist_theme.py` checks
that the switch is stored in the browser (`persistence_type="local"`), that it
swaps the Plotly template of the price chart and sparklines, and that the
table shows the hand-checked values. The screenshot script also clicks
through rename, remove and delete, switches to the light theme and reloads
the page to confirm the theme is remembered.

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

pytest                                   # 501 tests, offline, no Ollama needed (5 need the dbt extra and skip without it;
                                         # tests/test_dag.py runs only where Airflow is installed)
python -m equity_desk.refresh --offline  # build data/equity_desk.duckdb from the extract
python -m equity_desk.app                # open http://127.0.0.1:8050 (Screener tab first)
python -m equity_desk.search "supply chain concentration" --ticker AAPL
python -m equity_desk.search --evaluate  # hand-labelled queries and search latency
python -m equity_desk.bench              # writes results/benchmark.json
python -m equity_desk.backtest           # the valuation backtest alone, every case printed
python -m equity_desk.peers              # peer similarity against the SIC baseline, alone
python -m equity_desk.cases              # similar-case index: sizes, search latency, current cases, walk-forward
python -m equity_desk.graph_view --out graph.json   # the Graph tab's JSON (--with-metrics for ratio values)
python -m equity_desk.assistant "What was Apple's revenue in fiscal 2024?"
python -m equity_desk.assistant --evaluate   # the 40 hand-written questions, no model
python -m equity_desk.learn --lesson roe_roic --ticker AAPL   # one lesson's worked example
python -m equity_desk.learn --check          # every lesson on every company against the app's figures
python -m equity_desk.evaluation --check     # 37,943 checks and 500 questions; fails if a score drops
python -m equity_desk.evaluation --freeze    # after an improvement: keep the new scores in results/
python -m equity_desk.evaluation --generate  # rebuild data/eval_questions.json from the templates

# Private beta, all local (data/community.sqlite); nothing is e-mailed
python -m equity_desk.community waitlist         # sign-ups in order, with invite state
python -m equity_desk.community invite --count 5 # codes for the 5 oldest sign-ups, shown once
python -m equity_desk.community code             # one code for your own first account
python -m equity_desk.community role NAME moderator

# Screenshots of both themes (needs Google Chrome; uses a temporary watchlist file)
pip install -e ".[shots]"
python scripts/capture_views.py          # docs/screenshots/: seven views, dark and light
python scripts/capture_screenshots.py    # the watchlist buttons and the remembered theme
python scripts/capture_graph_gif.py      # docs/graph-grow.gif and the 3D/2D stills (also needs ffmpeg)
python scripts/capture_valuation_3d.py   # docs/dcf-surface-*.png: Apple's 3D view at a 2% risk premium
python scripts/capture_learn.py          # docs/learn-roe-roic.png and docs/explain-revenue.png
python scripts/capture_community.py      # docs/community.png, on a temporary community file

# dbt: models plus schema tests on the warehouse file (exits non-zero on a failed test).
# With the extra installed, the refresh above also runs the 57 schema tests and prints
# "dbt schema tests: 57 run, 56 pass, 1 warn, 0 fail, 0 error; warn-only: ..."
pip install -e ".[dbt]"
EQUITY_DESK_DB=data/equity_desk.duckdb dbt build \
    --project-dir src/equity_desk/dbt --profiles-dir src/equity_desk/dbt
# or, building the warehouse first: python -m equity_desk.transform

# Download fresh data (SEC asks for a contact in the User-Agent):
export SEC_USER_AGENT="Your Name your.email@example.com"
python -m equity_desk.universe           # optional: re-apply the universe rule
python -m equity_desk.refresh
python -m equity_desk.library            # latest 10-K and 10-Q text of all 100 companies
python -m equity_desk.warehouse          # rebuild with the full library (data/library)

# Scheduled refresh with Apache Airflow (own virtualenv; full steps in docs/AIRFLOW.md)
airflow dags test equity_desk_market 2026-12-22 -c '{"offline": true}'   # dry run, no network
airflow standalone                        # scheduler and UI on http://localhost:8080
```

### Using a local model in the Ask tab (optional)

Without a model the Ask tab answers extractively: one sentence per stored
figure and one quoted sentence per passage. To let a local model write the
answer instead:

1. Install Ollama from https://ollama.com (it runs on your own machine; no
   account is needed and nothing is sent elsewhere).
2. Pull a model, for example `ollama pull llama3.2`, and make sure the server
   runs (`ollama serve`, or the Ollama app).
3. Start the app as usual. It asks `http://127.0.0.1:11434/api/tags` at start
   and uses the first installed model; the Ask tab shows "Mode: ollama
   (model name)".

Settings, all optional: `EQUITY_DESK_OLLAMA_MODEL=qwen2.5:7b` picks a model,
`OLLAMA_HOST` points to another address, and `EQUITY_DESK_ASSISTANT=extractive`
turns the model off. The model sees only the retrieved, numbered figures and
passages, with the rules to cite each sentence and copy numbers exactly; its
answer goes through the same source check, and if it fails the extractive
answer is shown with the reason. Out-of-scope questions never reach the model.

### Third-party code

The Graph tab uses [3d-force-graph](https://github.com/vasturiano/3d-force-graph)
1.81.7 by Vasco Asturiano (MIT licence), a single file that bundles three.js
(MIT) and its other dependencies (MIT, ISC, BSD-3-Clause, and DOMPurify under
MPL-2.0 or Apache-2.0). It is committed unmodified as
`src/equity_desk/assets/vendor/3d-force-graph.min.js`; the version, source,
SHA-256 and every bundled package's licence text are in
[src/equity_desk/assets/vendor/LICENSES.txt](src/equity_desk/assets/vendor/LICENSES.txt).

How each number is built is explained without code in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). Planned work is in
[docs/ROADMAP.md](docs/ROADMAP.md) and the design in [docs/DESIGN.md](docs/DESIGN.md).
What changed in each pull request is in [CHANGELOG.md](CHANGELOG.md).

## Limitations

These describe release 1.0.0 (2026-12-23). Every count below is recomputed by
`tests/test_readme_limitations.py` from the files in `results/` or, where no
results file records it, from the warehouse built on the committed extract.

- 100 companies with fundamentals, but daily prices only for the five
  hand-checked companies, so the valuation snapshot exists for those five. In
  the screener, P/E, EV/EBIT and FCF yield are therefore "not available" for
  the other 95 companies, and the valuation backtest covers only four of
  them.
- The DCF discounts the cash flow of the whole firm at a cost of equity for
  average risk (beta 1), with no blend of the cheaper cost of debt, assumes
  end-of-year cash flows and keeps the year-5 reinvestment rate in the
  terminal value. Reinvestment counts capital spending beyond depreciation
  and leaves out working capital, unless depreciation is untagged (then it is
  1 - free cash flow / after-tax operating profit). Treat banks and insurers
  with care; the card warns for SIC groups 60 to 67. The peer check can only
  use the five priced companies, which are in five different industry groups,
  so for them the "peers" are the other four and the card says so.
- The valuation backtest has 20 cases from four companies, because daily
  prices are stored only for the five fixture companies and only from
  December 2021. Its two-year windows overlap, the later price leaves out
  dividends paid in between, and the four companies are large ones that
  did well, chosen today, so the sample is neither independent nor free of
  survivor bias. Splits are known only from the stored five-year price
  history.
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
- Peer similarity compares each company's latest fiscal year, which can end up
  to a year apart, and uses only the ratios the dictionary can compute, so
  companies whose statements do not fit it get no peers (six banks and
  brokers and one REIT report 2 to 7 of the 15 ratios), and financial
  companies are compared on fewer ratios than the rest (a median of 9 of
  the 15 ratios for the 24 finance, insurance and real-estate companies
  against 13 for the other 76). Ratios are standardised over the whole
  universe, not within an industry, so the measure finds
  companies with a similar financial shape rather than competitors; SIC codes
  are the filer's own choice and coarse (Alphabet and Meta share 7370 with
  very different businesses). The Company view's peers do not feed the DCF
  card's peer-multiples check, which still uses the priced companies in the
  same SIC major group.
- The research memory's similar cases come from nine price series over five
  years (2022 to 2026, mostly a rising market) and 25 company-years of five
  large companies, so the samples are small, overlap in time and share one
  market regime; a company-year's nearest cases are often the same company's
  earlier years. Returns leave out dividends. The z-scores are fitted on all
  cases of a kind, including later ones; this scales the numbers but passes
  on no outcome. RSI, the 50-day average and Bollinger bands count stored
  closes, so for crypto (traded every day) they span fewer calendar days than
  for stocks. Notes, answers and analyses are kept per computer in one
  SQLite file, with no accounts; a saved answer keeps the text shown, not a
  later rerun. The walk-forward check found no edge (above), and the tab is
  for reading history, not for decisions.
- The Graph tab's valuation colouring has a P/E for only the five priced
  companies, so 95 companies and their filings read "no stored price". Note
  topics come from a short keyword list, so a note can land in the wrong
  topic or in "other"; the GIF was recorded on an empty memory, so it shows
  no notes. Ratio values are off by default because they triple the graph;
  with them on, the layout takes longer to settle. The 2D view is the 3D
  renderer held to a plane, and the layout differs from run to run, so two
  views of the same data do not put nodes in the same place.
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
  a large dividend shows as a small price drop. Indicators describe past prices; they are not signals
  and the app does not treat them as such.
- Watchlist changes are price changes on split-adjusted closes and leave out
  dividends, so they understate the total return of a dividend payer. They
  can only use the nine stored price series (five stocks, two ETFs, two
  crypto pairs), and the crypto day ends at 00:00 UTC while the stock day ends
  at the US close. Watchlists are kept per computer in one SQLite file, with
  no accounts, and the theme per browser.
- The filing library holds only the latest 10-K and latest 10-Q of each
  company, not older filings or amendments, as retrieved on 2026-12-22;
  newer filings need `python -m equity_desk.library` for all 100 companies
  (about 90 seconds). Exhibits (press releases, the
  annual report wrapper some companies file as Exhibit 13) are not fetched.
- The search matches words, not meaning: "how many employees" does not find
  "headcount", and a passage that repeats the query's words ranks high even
  when another one answers better. Tables are kept as text rows, so a figure
  can be found but not compared across rows. With the full library the app
  spends about 10 seconds building the index when it starts.
- The assistant recognises companies, the 25 statement lines, 13 ratios and
  fiscal years by word lists; anything else (a segment's sales, a quarter)
  goes to the passage search, which matches words, not meaning. Its source
  check guards numbers and quotations, not meaning: a sentence that cites the
  right figure but calls a rise a fall passes. The out-of-scope rule is
  strict on purpose and refuses any question containing "will", even a
  factual one about a note's maturity. The model mode is untested against a
  real model here.
- The evaluation suite's 460 generated questions come from templates (13
  for refusals, a few for figures and unanswerable questions), so they measure the assistant on those phrasings and
  the 40 hand-written ones, not on free-form questions. The scores are for the
  extractive mode only, on the committed extract (passages of five
  companies). The identity checks run only where a 10-K tags every line of
  the identity, and the gate compares with the frozen scores, so a check that
  already fails (the 44 identities) stays allowed.
- The lessons are short and fixed: one worked example per lesson for the
  chosen company's latest fiscal year, written in templates, not a course.
  The check against the app proves the steps and the app agree, not that
  either formula is the only right one (ROIC here uses the year-end balance
  sheet, not an average). The 10-K match in the explainer looks for the
  figure in USD millions as a whole number, so a filing that prints it in
  thousands, or a different line that happens to show the same number, is
  not told apart. The explainers' model mode, like the Ask tab's, is untested
  against a real model here.
- The Community tab is for one machine or a trusted network. There is no
  password reset, no e-mail confirmation of a waitlist address, no limit on
  sign-in attempts, no account deletion in the app and no search across
  threads; a forgotten password needs a new account. The cookie is not
  marked Secure because the app serves plain HTTP on 127.0.0.1; serving it
  to others would need HTTPS in front. Waitlist addresses are stored as
  typed and never checked. Removal blanks a post's text but keeps the row,
  and edits keep no history.
- The Airflow DAGs were run offline only (in `airflow dags test` and in the
  standalone scheduler with downloads switched off), so a scheduled run
  with real downloads has not been timed. A run rewrites committed files
  under `data/extract`. The app keeps the warehouse file open while it
  runs, so a scheduled load into the same file fails until the app is
  stopped (or the run writes another file through `db_path`). The Treasury
  years fetched are fixed at 2019 to 2026, so the daily run needs that list
  extended in 2027.
- Fiscal year labels follow the calendar year in which the year ends (Walmart's
  year to 31 January 2025 is FY2025, as Walmart names it).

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
the years, and 225 of 2,096 company-concept pairs change tag at least once.
A pipeline that reads one fixed tag would show revenue stopping in 2018 for
these companies. That is why the concept dictionary lists several tags per
concept in priority order and the app shows the tag it used next to every
figure. Some lines have no common tag at all: Goldman Sachs, Morgan Stanley
and Wells Fargo tag net revenue as `RevenuesNetOfInterestExpense`, which is
not in the dictionary yet, so their revenue reads "not available".

**A figure for a past year is not fixed once it is filed.** Each 10-K repeats
the previous years as comparative columns, and those repeats do not always
match what was first filed. 1,551 of 19,869 (7.8%) reported figures (one
per company, concept and year) differ between the first filing and the
latest one under the same tag, in 92 of the 100 companies. 1,103 of these move by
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
concepts are 83.2% covered (80.3% from reported tags alone; 71 derived values
fill part of the gap by stated rules such as total liabilities = total
liabilities and equity - equity), and only 4 of the 100 companies report all
25. Finance, insurance and real estate is the thinnest division (67.7% against
92.3% for manufacturing) because a bank's statements have no cost of revenue
or gross profit to tag. Filling a gap with zero would
look like a real figure: a zero cost of revenue gives a 100% gross margin,
and a zero debt makes debt to equity look excellent. Every missing figure is
therefore shown as "not available", sorts last in the screener and fails a
filter only when the user asks, and the DCF card leaves an assumption empty
with the reason instead of guessing; that is why the default DCF is complete
for 50 of the 100 companies. A derived figure is labelled as derived and
shows its formula. The same habit applies to checks: the 44 accounting
identities that fail in the evaluation suite are listed with both sides
rather than dropped, because they show where a filer's tagging leaves a line
out.

## Next steps

These follow from the limitations of 1.0.0 above, in the order I would do
them:

1. Add `RevenuesNetOfInterestExpense` and other bank income lines to the
   concept dictionary so the three banks without revenue get margins, and
   measure coverage again.
2. Store daily prices for all 100 companies, not only the five hand-checked
   ones, so P/E, EV/EBIT and FCF yield exist across the screener and the
   valuation backtest has more than 20 cases from four companies.
3. Load quarterly (10-Q) figures, with the same full-period and
   latest-filing rules, for trailing twelve-month ratios.
4. Time a scheduled Airflow run with real downloads, and make the Treasury
   years list follow the calendar instead of stopping at 2026.
5. Show the revision history in the Company view, so a reader can see when
   a figure was restated and by which filing.
