# Roadmap

This file plans the sessions after the foundation. Each step is one pull request
with its tests, built only when it truly works. Research and education only: no
step adds trading, broker connections or investment advice.

## Done in the foundation (v0.1.0)

- Rate-limited, caching fetch client and fetch script for SEC EDGAR, Treasury, Yahoo and Binance data, with a committed extract retrieved 2026-12-22 and a manifest of source URLs and dates
- XBRL normalisation: 25-concept dictionary, full-year filter, latest filing wins, history kept, missing stays missing
- Stock, ETF and crypto price loading with gap, jump and split checks
- DuckDB warehouse (raw, staging, mart) with ratio, valuation snapshot and freshness marts in SQL
- Dash Company view: statements with explanations and sources, ratios with formulas, valuation snapshot, candlestick chart, recent filings, data age footer
- Offline refresh dry run, benchmark (ratio reconciliation, concept coverage, latency), CI on push and pull request

## Done after the foundation

- Step 1 below: 100-company universe chosen by a stated rule, fetched within the
  SEC rate limit, three derived concepts with a check against reported figures,
  and coverage per company, concept and SIC division in the benchmark.
- Step 2 below: the staging and mart SQL is a dbt-duckdb project with 57
  (now 70) schema tests (keys, relationships, accepted ranges on margins) run by
  `dbt build` in CI; the Python build runs the same model files.
- Step 3 below: an indicators module (SMA, EMA, Wilder RSI, 12/26/9 MACD,
  20-day 2-sigma Bollinger) tested against hand-worked examples, and chart
  panels with toggles for the 50-day SMA, Bollinger bands, RSI and MACD.
- Step 4 below: a Screener tab over the latest fiscal year of all 100
  companies with range filters on eleven metrics, server-side sorting with
  missing values last and links to the Company view; missing values are kept
  as "not available" unless the user drops them, tested on hand-made cases and
  on a removed tag, and timed in the benchmark (median 3.6 ms per refresh).
- Step 5 below: a valuation module with a five-year free cash flow DCF whose
  six assumptions each have a slider, an explanation and a default derived
  from the filings (none when a needed line is missing), a discount rate by
  terminal growth grid whose centre is the base case, and a peer-multiples
  cross-check; toy companies with closed-form values are tested exactly and
  the benchmark runs the default DCF for all 100 companies (50 complete).
- Step 6 below: a backtest that runs the default DCF on each past 10-K of
  the priced companies with only the facts, 10-year yield and share count
  public on the filing date, against the close two years later; on 20 cases
  the median absolute gap is 42.2% and the market-implied terminal growth is
  inside the sensitivity grid in 6 (30%). The Treasury curve is now stored
  from 2019.
- Step 7 below: named watchlists mixing stocks, ETFs and crypto in a local
  SQLite file, with last close, 1-day, 1-month and 1-year change (checked by
  hand against the stored closes) and a one-year sparkline, and a dark/light
  switch that sets Bootstrap and Plotly together and is remembered by the
  browser; screenshots of both themes are under docs/.
- Step 8 below: the latest 10-K and 10-Q of all 100 companies fetched from
  EDGAR Archives, stripped of HTML, split into items (1, 1A, 7, 8 ... found
  in 98 of 100 10-Ks; Citigroup and Morgan Stanley have no item headings) and
  about 150-word passages with the accession number kept, and a Library tab
  that lists filings with dates and links and searches passages by TF-IDF
  cosine similarity. The passages of the five fixture companies are
  committed; 22 hand-labelled queries put the right passage in the top 5 for
  19 (21 with the company filter), at a median 0.92 ms per search.
- Step 9 below: an Ask tab and `assistant.py` that answer from stored facts
  (cited by XBRL tag or ratio formula and accession) and filing passages
  (cited by accession and section), extractively or with a local Ollama model
  when one runs; a check rejects any sentence without a retrieved citation,
  any number not in a cited source and any misquotation, and guidance,
  forecast and advice questions get a fixed refusal. On 40 hand-written
  questions without a model: 12 of 12 figures, 5 of 10 passage questions,
  10 of 10 refusals and 8 of 8 unanswerable questions handled as labelled.
  The model path is tested with a stand-in; no real model was measured.
- Step 10 below: `evaluation.py` checks every stored fact (20,887), ratio
  (12,987), accounting identity where tagged (3,329) and DCF input (740)
  against the raw SEC, price and Treasury files, 37,899 of 37,943 passing
  (the 44 failures are filers' tagging, listed), and scores the assistant
  without a model on 500 questions (460 generated from templates, 40
  hand-written): faithfulness 100%, answer accuracy 96.6%, refusal accuracy
  86.4%, unanswerable accuracy 100%. The scores are frozen in
  results/eval_scores.json and CI fails if one drops. The plan said about
  10,000 checks; checking every ratio alone gives 12,987, so the count is
  higher.
- Step 11 below: `peers.py` describes each company's latest fiscal year by
  15 ratios, winsorised at the 5th and 95th percentile and turned into
  z-scores, compares companies by cosine similarity over the ratios both
  report (at least 8), and names the ratios that contribute most; a NetworkX
  graph joins companies, SIC industries, major groups and peers with a reason
  on every edge, and the Company view lists the five nearest peers. In the
  benchmark 80 of 465 top-5 peers (17.2%) share the 2-digit SIC code,
  against 6.1% for random peers and a ceiling of 61.3%; 7 of 100 companies
  (six banks and brokers, one REIT) report too few ratios to get peers.
- Step 12 below: `cases.py` describes every stored close of the nine price
  series as a price setup (six numbers) and each priced company's 10-K
  filing date as a company-year valuation (five numbers from the facts filed
  by then), z-scores them into a numpy matrix and finds the nearest past
  cases by root mean square distance, using only cases whose 3-month outcome
  was known by the current date and keeping one symbol's neighbours 30 days
  apart. It shows forward 3, 6 and 12-month returns, average, median, win
  rate, sample size and the base rate, with "read it as a lead, not a
  result" below 30 cases. A search takes a median 1.41 ms over 10,165 price
  setups; a walk-forward check over 371 monthly searches found no edge.
  `memory.py` keeps notes, saved answers and saved analyses in SQLite and
  links them with the 100 companies, 2,964 filings and 10,008 ratio values
  in one graph with a reason on every edge; the Memory tab shows it all.
  (Removed after 1.0.0; see "Design changes".)
- Step 13 below: `graph_view.py` exports the memory graph as JSON (nodes in
  the order they entered the memory, groups for three colourings, links with
  their reasons, the tour) and the Graph tab draws it with a vendored copy
  of 3d-force-graph 1.81.7 (three.js inside, licence record in
  `assets/vendor/LICENSES.txt`), in 2D or 3D, coloured by SIC division, P/E
  band or note topic, with a grow playback, a five-step tour and a node
  panel listing each link's reason. By default it shows 3,157 nodes and 3,433
  links (1.5 MB of JSON); the playback is in docs/graph-grow.gif. Removed
  after 1.0.0 (see "Design changes").
- Step 14 below: `surface.py` computes the DCF value over discount rate by
  terminal growth (the sensitivity grid on a 17 by 13 mesh, holding the
  grid's 25 values exactly) and over revenue growth by operating margin, and
  the closed-form terminal growth and margin at which the value equals the
  close. The DCF card draws both as a 3D surface with the close as a plane,
  redrawn on every slider move; HOW_IT_WORKS section 8 explains it.

- Step 15 below: `learn.py` and a Learn tab with six lessons whose text
  comes from the concept dictionary, ratio formulas and DCF notes, and whose
  worked examples are computed from the warehouse and compared with the
  app's figures (810 of 810 comparisons agree on 299 examples over the 100
  companies; `python -m equity_desk.learn --check` in CI), plus an explain
  link on every statement line and ratio that answers in the assistant's
  cited mode with a definition source, the figure, its inputs and the 10-K
  passage that prints it.
- Step 16 below: `community.py` and a Community tab with local accounts
  (PBKDF2-HMAC-SHA256, 600,000 iterations, a salt per account, checked
  against the RFC 7914 test vectors), sessions held as an HttpOnly cookie
  whose token is stored only as its SHA-256, a waitlist whose oldest
  sign-ups get single-use invite codes from the command line, and threads on
  companies and filings where only the author edits and the author or a
  moderator removes a post. All of it stays in a local SQLite file; nothing
  is e-mailed or sent anywhere. Removed after 1.0.0 (see "Design changes").
- After 1.0.0: docs/WORKED_EXAMPLE.md works Coca-Cola's fiscal 2025 10-K by
  hand, from the filed figures to the ratios, multiples and default DCF
  ($21.34 a share), and tests/test_worked_example.py checks each input
  against the SEC file and each printed figure against the code.

- After 1.0.0: the ad hoc stylesheet is replaced by a design system. One
  token file (`assets/tokens.css`) holds every colour of both themes with a
  type scale, spacing, radii and motion; the page and the Plotly templates
  (`views/theme.py`) are built from it; every tab works at 375, 768 and
  1280 px; transitions are switched off under prefers-reduced-motion; tests
  check the template colours, the WCAG contrast of every text and surface
  pair and the reduced-motion rule, and phone screenshots are committed.
- After 1.0.0 (README "Next steps" item 1): bank and broker income lines. A
  scan of the cached company facts of the 24 finance, insurance and
  real-estate filers found the tags they use: revenue reads
  `RevenuesNetOfInterestExpense` after `Revenues`, and two non-core lines,
  net interest income (`InterestIncomeExpenseNet`) and the provision for
  credit losses (two tags, or loans plus lending commitments by a stated
  derivation), appear on the income statement where reported. Goldman
  Sachs, Morgan Stanley and Wells Fargo now have revenue and margins
  (checked against the printed 10-K pages and the SEC JSON in
  tests/test_bank_lines.py); gross margin stays not available for banks;
  core coverage is 83.3% and six companies are left without peers.
- After 1.0.0: the DCF discounts at a weighted average cost of capital
  instead of Treasury + 5%. Beta is the slope of 60 monthly returns on SPY
  from the stored closes (1 with the reason otherwise), the cost of debt is
  interest expense over average debt after tax (Treasury + 1.5 points when
  untagged), the weights use the market value of equity or book equity with
  a note, and free cash flow subtracts the change in non-cash working
  capital at its three-year share of revenue. Four sliders, a WACC by
  terminal growth grid and 3D view, Coca-Cola's worked example (beta 0.24,
  WACC 5.88%, $58.00) and tests on toy firms with closed-form values and a
  fixture of 61 month-end closes. The backtest's median absolute gap went
  from 42.2% to 47.2%, because the eight filings without a stored close
  weigh debt against book equity.
- After 1.0.0: the DCF card's one-line peer median is replaced by a
  football field. `multiples.py` values the company at the low, median and
  high EV/Revenue, EV/EBIT, EV/EBITDA (operating income + depreciation,
  derived) and P/E of its five nearest peers, bridging each enterprise value
  to a value per share; a missing or negative figure reads "not meaningful"
  with the reason and is not plotted. The chart sets those bars beside the
  DCF across its sensitivity grid and the 52-week traded range, with the
  base DCF and the close as lines, in both themes. One year of prices for
  the 22 nearest peers of the five priced companies is stored apart from
  the full price histories. Coca-Cola's EV/EBIT range ($29.76 to $56.31, on
  Union Pacific and Verizon) is worked by hand in WORKED_EXAMPLE.md step 9.
- After 1.0.0 (README "Next steps" item 5): revision history. A dbt mart,
  `revisions`, holds each reported figure's first-filed and latest value
  under the same tag, both accession numbers, the number of 10-Ks and the
  change, and separates stock-split effects (diluted EPS and share count
  moved by a split in the price data or a whole-number ratio from 2 to 50)
  from other revisions; 13 schema tests, 70 in all. The Company view marks
  each revised figure and opens a step chart and the list of filings with
  EDGAR links; a Revisions tab ranks all 1,577 revised figures of 20,199 (76
  splits, 1,501 others). Microsoft's FY2017 net income and Walmart's FY2023
  EPS and share count are checked by hand against both 10-Ks, and the
  evaluation suite rebuilds all 20,199 rows from the raw SEC files.
- After 1.0.0: quarterly figures and trailing twelve months (TTM). The
  extract keeps 10-Q facts whose quarter ends from 2024 on, re-trimmed from
  the cache without network; `quarterly.py` builds each company's fiscal
  quarter calendar, takes three-month figures as reported or as differences
  of year-to-date figures, and derives the fourth quarter as the fiscal year
  minus the first three (marked as derived, with the 10-K's accession). dbt
  marts `fundamentals_quarterly`, `ttm` and `ratios_ttm` sum revenue,
  operating income, net income and free cash flow over four consecutive
  quarters with window functions and refuse a TTM value when a quarter is
  missing or two quarters do not join; balance-sheet ratios use the latest
  quarter end. 41 new schema tests (111 in all) cover the quarter key and
  contiguity. The Company view has a TTM column and the screener a TTM
  period. Apple's TTM revenue is worked by hand from four filings in
  tests/test_ttm.py; the benchmark recomputes all 14,209 TTM ratio values in
  separate Python and the evaluation suite traces 15,866 quarterly figures to
  the raw SEC rows.
- After 1.0.0 (README "Next steps" item 2): daily prices for all 100
  companies. `python -m equity_desk.fetch --prices` downloads five years of
  Yahoo chart history for every company in data/universe.csv at 2 requests
  per second (95 symbols in 47.3 s, 7 from the cache), runs the gap, jump and
  split checks, and `--offline` rebuilds the same files from the cache. The
  separate one-year peer prices are gone. Shares dated before a split are
  multiplied, and diluted EPS filed before one divided, by the later splits
  so they match the close. The screener now has a P/E for 97 companies
  (5 before), EV/EBIT for 52 (4) and FCF yield for 75 (5); 99 companies get a
  regressed beta (5); the backtest has 217 cases from 53 companies (20 from
  4), median absolute gap 64.6%, 37 inside the grid. A new `price` family in
  the evaluation suite traces all 127,892 stored rows and 28 splits to the raw
  Yahoo files, and tests/test_fetch_prices.py checks NVDA, UNP and BKNG by
  hand.
- After 1.0.0 (README "Next steps" item 3): three years of quarters, the
  10-Q XBRL fallback and TTM growth. The extract keeps 10-Q facts for
  quarters ending from 2021 (2,297 company quarters instead of 1,093).
  Where the SEC company facts stop at an earlier 10-Q, `xbrl_instance.py`
  reads the later 10-Qs from each filing's own XBRL instance in EDGAR
  Archives (13 filings of 7 companies), keeping the registrant's own figures
  and the filing's accession, so all 100 latest TTM windows end within 92
  days of the latest. The dbt mart `ttm_growth` pairs each TTM with the one
  four quarters earlier by window functions and refuses growth unless all
  eight quarters join; 14 new schema tests (125 in all) cover contiguity and
  the growth formula, and the screener's TTM period shows revenue, operating
  income and net income growth. Coca-Cola's growth is worked by hand from
  eight quarters in tests/test_ttm_growth.py and Duke's fallback in
  tests/test_xbrl_instance.py; the evaluation suite traces all 33,487
  quarter checks and 20,673 growth values to the raw files.
- After 1.0.0 (README "Next steps" item 1): one rule for the provision for
  credit losses. The tagged total `ProvisionForLoanLeaseAndOtherLosses`
  comes first; otherwise one tag each for loans, unfunded lending
  commitments, held-to-maturity securities and other assets are added up and
  marked as derived, and a year missing a part the company tags in other
  years is not available. Citigroup's other-assets part exists only as an
  extension tag, so its latest 10-K's inline XBRL is read
  (`xbrl10k_C_0000831001-26-000011.json`); its FY2025 total is 10,178, as
  printed. tests/test_provision_rule.py checks the twelve finance filers'
  FY2025 figures against their 10-K pages, the evaluation suite rebuilds all
  161 provisions from the raw rows, and a loans line and two finance-only
  ratios (provision to average loans; net interest income to average
  assets, since no filer tags average interest-earning assets) join the
  ratios mart with two range tests (127 in all). With 17 ratios, 22 of the
  24 finance filers get peers instead of 18.
- After 1.0.0 (issue #80): a Trends card in the Company view. `trends.py`
  reads every stored fiscal year and the latest TTM (drawn last, hatched,
  only when it ends after the latest fiscal year) into small multiples of
  revenue, operating income and free cash flow and the three margins on one
  axis, and builds a waterfall for any year or the TTM from revenue through
  gross profit, operating income, pretax income, net income and operating
  cash flow to free cash flow: the totals are the stored figures, the steps
  the tagged lines between them plus one derived step that closes the gap.
  Every bar and point shows its tag, accession and whether it is derived; a
  missing figure is a gap labelled "not available". Colours are design
  tokens (three new margin tokens, checked for colour-blind separation).
  tests/test_trends.py checks Apple's and Coca-Cola's bars against the marts
  and their 10-K and 10-Q text, and every company's bridge for every period
  adds up within $1; screenshots at 1280 and 375 px in both themes.
- After 1.0.0 (issue #81): bear, base and bull DCF scenarios and a tornado
  chart. `valuation.scenarios` takes revenue growth and operating margin at
  the 25th, 50th and 75th percentile (PERCENTILE.INC) of every stored fiscal
  year's growth and margin, at least 5 of each, and values each with the
  DCF at the other slider values; `valuation.tornado` moves each of the ten
  assumptions by a stated step either side of its slider (kept in range)
  and sorts the rows by swing. The DCF card shows both next to each other,
  redrawn on every slider move, in both themes. tests/test_scenarios.py
  checks all twenty tornado ends of a toy company against closed forms and
  the too-few-years case; Coca-Cola's rule is worked by hand from ten 10-K
  figures in docs/WORKED_EXAMPLE.md, steps 10 and 11.
- After 1.0.0 (issue #82): a Compare tab. `compare.py` reads two to four
  companies' latest fiscal-year and TTM ratios from the marts with their
  formula text and marks the best and worst of each line; a missing figure
  is never ranked, and debt to equity, ROE and ROIC on negative equity or
  capital are shown but not ranked. Revenue is indexed to the first common
  fiscal year, margins and returns are small multiples on shared axes, and
  each default DCF is set against its close. The selection is in the URL,
  the peers card links to the tab, the table becomes stacked cards below
  768 px, one series token per company colours both themes, and chart
  transitions use the motion tokens and stop under prefers-reduced-motion.
  PepsiCo is not in the universe, so tests/test_compare.py works Coca-Cola
  against Philip Morris by hand from the marts; screenshots at 1280 and
  375 px in both themes.
- After 1.0.0 (issue #89, README "Next steps" item 2): ten years of prices.
  The Yahoo fetch asks for range=10y for the 100 companies, SPY and QQQ
  (248,999 daily rows from 2016-12-27, 41 split events) and the Treasury
  files start in 2017; `--hold-end` cut each new series at the end date of
  the file it replaced and records it as "until" in the manifest, so the
  offline rebuild from the cache writes the same files. Every backtest case
  now weights debt against the market value of equity, and the 137 filed
  from 2021-12-13 get a beta regressed on the 60 monthly returns before the
  filing: 318 cases (217 before), median absolute gap 50.6% against 53.2%
  before the WACC (64.6% against 55.9% with five years), 84 inside the grid
  (37). tests/test_backtest.py works Synopsys's FY2021 beta by hand from 61
  month-end closes in tests/fixtures/beta_snps_fy2021.csv, and the price
  family of the evaluation suite also checks each series' end date.
- After 1.0.0 (issue #90): banks, insurers and the other finance filers
  (SIC 60 to 67, 24 of the 100) are valued by residual income instead of a
  free cash flow DCF: book equity plus the present value of (ROE - cost of
  equity) x opening book equity for five years and a terminal value whose
  spread fades by a stated 20% a year. ROE defaults to the median of the
  stored years, the payout to dividends over net income for three years and
  the cost of equity to the Treasury yield plus beta times 5%, each with a
  slider and an explanation; a cost of equity by ROE grid is centred on the
  base case and the implied price-to-book is shown against the close's. A
  toy bank matches B x (ROE - g) / (r - g) exactly, JPMorgan's FY2025 is
  worked by hand in docs/WORKED_EXAMPLE.md step 12 ($179.34 a share, 1.31x
  book, against $308.99) and checked against the SEC file, and the
  benchmark counts 20 of the 24 finance filers with a value (the other four
  have no single cover-page share count).
- After 1.0.0 (issue #91): one bridge from enterprise value to equity value
  (`bridge.py`) in the DCF, the football field and the `valuation_snapshot`
  mart: equity = EV - debt - preferred stock - minority interests
  (redeemable too) + cash and short-term investments. Operating lease
  liabilities are listed but deducted only in a lease-adjusted EV/EBITDA,
  (EV + lease liability) / (EBITDA + operating lease cost), when a company
  tags both, because operating income is already after the lease cost under
  ASC 842. Six non-core concepts, one derived (current plus noncurrent
  lease liability); the DCF card lists each line with its tag and accession
  or "not available", and an optional mid-year switch discounts year t at
  t - 0.5. tests/test_bridge.py checks a toy company line by line and the
  (1 + r)^0.5 factor against closed forms, and Walmart's and Coca-Cola's
  bridges against their FY2026 and FY2025 10-K balance sheets; the
  evaluation suite traces every bridge input to the raw SEC rows and the
  benchmark counts 8 of 50 default DCF values moving by more than 5%.
- After 1.0.0 (issue #92): each ratio ranked within its industry. A dbt
  mart, `ratio_percentiles`, ranks every company's latest fiscal-year and
  TTM ratios within its SIC division and across all 100 with PERCENT_RANK,
  with the rank, the count of companies ranked and the median; a missing
  value, and ROE, debt to equity or ROIC on zero or negative equity or
  invested capital, stay unranked with the reason, and dollar amounts are
  not ranked. 21 schema tests (159 in all) check the keys, the 0 to 1
  range, percentile = (rank - 1) / (ranked - 1) and each count. The Company
  view's ratio table gains a strip chart per ratio (the division's
  companies as dots, the median a tick, the company the larger accent dot,
  values beyond Tukey's fences pinned at the ends), switchable between the
  fiscal year and the TTM, and the screener a percentile filter.
  tests/test_ratio_percentiles.py works three ranks by hand on a
  five-company fixture with a tie and a missing value; the benchmark
  recomputes every rank, count, percentile and median from its own Python
  ratios (2,500 rows, 0 mismatches); screenshots at 1280 and 375 px in both
  themes.
- After 1.0.0 (issue #93): a net interest margin on the banks' own basis.
  `average_balances.py` reads the "Total interest-earning assets" row of the
  average balance table in each finance filer's latest 10-K from the stored
  filing text (year header, "average balance" heading, unit, and the cells
  year by year or measure by measure), keeping the accession, passage and
  line; `mart.ratios` adds net interest income / that figure next to the
  ratio on average total assets, "not available" where no table is read
  (Wells Fargo, BNY: MD&A in Exhibit 13). 16 figures from 6 of 24 finance
  filers; tests/test_average_balances.py checks the parser on committed
  passages of six filers and Wells Fargo and each margin against the printed
  one (the five banks within 0.02 points on the printed basis; Schwab 0.03
  off, explained), and the evaluation suite's table family traces every
  figure to its passage (34 checks). Citigroup's 2019 to 2022 provision is
  read from its FY2021 to FY2024 10-Ks' inline XBRL, each year from the
  newest 10-K that prints it (8,310, 17,382, -3,894 and 5,145 $m, each the
  printed total less policyholder benefits).
- After 1.0.0 (issue #94): every tab usable by keyboard and screen reader,
  with a data table behind every chart. `views/chart_data.py` turns each
  Plotly figure (price and indicators, trends, waterfall, football field,
  tornado, 3D surface, the six Compare charts) into HTML tables with units in
  the headers and the source under them, built only while its 'Show data'
  toggle is open; tests/test_chart_data.py reads every table back and checks
  it against the figure's traces value for value. A skip link, a focus ring
  from the new `--ed-focus` token (5.05:1 or more, checked in
  tests/test_design_tokens.py), a label on every slider, filter and dropdown,
  tab panels with arrow keys, and a live region for the recomputed DCF and
  residual income value. `scripts/a11y_check.py` runs vendored axe-core
  4.14.1 (MPL-2.0) over the 8 tabs in both themes (0 serious or critical
  violations), a tab-order check at 375, 768 and 1280 px and a keyboard walk
  through the 10 DCF sliders, in a CI job that fails on any fault; the walk
  found that Dash's number box beside each slider rounded the value when
  tabbed past, and the box was removed.
- After 1.0.0 (issue #101): the Treasury curves fetched run from 2017 to the
  year of the run date (the DAG's logical date, today in a plain refresh)
  instead of stopping at 2026, so the January 2027 refresh fetches the 2027
  curve; a new year with no rows yet is skipped and listed, and validate
  lists a year with no file without failing the run (an offline run for
  2027-01-04 on the committed extract lists 2027). The DCF and residual
  income cards say which day's 10-year yield they use and how many business
  days it is behind the latest stored stock or ETF close, and warn that it is
  stale past 10 (checked at 10 and 11 on a fixture curve counted by hand).
  The evaluation suite traces the rate of each of the 100 DCFs to its row in
  the Treasury CSV and recomputes the stale flag (409,620 checks). Timing a
  scheduled run with real downloads stayed open (issue #185, below).
- After 1.0.0 (issue #102, README "Next steps" item 2): Wells Fargo's and
  BNY's Exhibit 13. `library.py` reads the filing index page of each latest
  10-K through the same rate-limited, cached client and stores a document of
  type EX-13 or EX-13.n as its own passage file with the exhibit named
  (Wells Fargo, BNY, Progressive, IBM: 3,003 passages); `average_balances.py`
  runs its rule on the exhibit when the 10-K's own text has no table (21
  figures from 8 of 24 finance filers) and reads the loans line of an
  Exhibit 13 balance sheet, used only where the company facts have no loans
  value (Wells Fargo 2024 and 2025). tests/test_average_balances.py parses
  committed passages of both exhibits: every margin within 0.02 points of
  the printed one on the printed basis, Wells Fargo's 2023 0.028 under on
  reported net interest income, 0.024 of it the stated $420m adjustment;
  search finds a passage of each exhibit cited as "Exhibit 13 (Annual
  Report)"; the table family traces the 21 average balance and 4 loans figures and
  re-reads the 16 10-Ks with no table (41 checks). Goldman Sachs and Morgan Stanley, whose total row is labelled
  otherwise, stay open.
- After 1.0.0 (issue 103): stock-based compensation as a cost. A new concept,
  `share_based_compensation` (ShareBasedCompensation, then
  AllocatedShareBasedCompensationExpense), and a DCF switch, on by default,
  that subtracts it from free cash flow at its three-year share of revenue
  (an eleventh slider; "not available" when untagged, so Philip Morris and
  Southern lose their complete default). The grid, 3D view, scenarios,
  tornado and backtest share the cash flow, and the card gives the latest
  10-K's diluted share count next to the cover-page one (McDonald's tag, in
  millions, is flagged). tests/test_stock_compensation.py checks a toy
  company against the closed form, Microsoft's FY2026 $12,405m against the
  10-K's cash flow statement and the SEC file, and Coca-Cola's 0.58%
  (819 / 140,756) as worked in docs/WORKED_EXAMPLE.md. The benchmark reports
  35 of 48 default values moving by more than 5% (median -9.9%) and the
  backtest's median gap with and without stock pay (53.5% and 49.7% on 302
  cases); the evaluation suite traces the default and the diluted count to
  the raw rows (411,637 checks).
- After 1.0.0 (issue 104): the three statements projected behind the DCF.
  `projection.py` turns the DCF's assumptions into five years of income
  statement, cash flow statement and net balance sheet from the latest
  10-K, with cash taken only from the cash flow statement, net PP&E (a new
  concept, `ppe_net`, tagged by 96 of 100 companies) rolled by capex less
  depreciation, dividends at the three-year payout and debt at its last ratio
  to revenue. A Projection card under the DCF shows the filed year beside
  the five projected years, each assumption's source and a chart of cash,
  debt and equity with its data table. On all 48 companies with a full
  default DCF every projected year balances within $1 (largest gap
  $0.0002), each year's cash change is the cash flow total and the unlevered
  free cash flow equals the DCF's exactly; a toy company is worked by hand
  in tests/test_projection.py and Coca-Cola's FY2026 in
  docs/WORKED_EXAMPLE.md, step 13.
- After 1.0.0 (issue 105): the valuation as an Excel workbook. A "Download
  model (.xlsx)" button on the DCF and residual income cards writes the
  model at the slider positions chosen (`workbook.py`, openpyxl): Inputs
  with each assumption's source tag, accession and explanation as defined
  names, then Projection, DCF, Sensitivity and Sources sheets whose numbers
  are all formulas. tests/test_workbook.py recalculates every formula with
  the `formulas` package for a toy company, Coca-Cola (257 formula cells;
  $56.28, 25 grid cells and 165 projected numbers equal to the app's, the
  largest gap $0.00005) and JPMorgan's residual income ($179.34), retypes
  one input cell (Coca-Cola's growth at 6%: $63.33; JPMorgan's ROE at 15%:
  $191.43) against the card at that slider, and checks that only the
  Inputs sheet holds typed numbers.
- After 1.0.0 (issue 106): a printable one-page summary per company at
  `/summary/<TICKER>`, linked from the Company view. `summary.py` gathers
  the SEC business line (SIC code and division), five fiscal years of
  revenue, margins and free cash flow, the key ratios with their division
  percentile and median, the DCF at its defaults with the bear, base and
  bull values (residual income for a finance filer), the football field
  and the filings and table ages behind them; `views/summary.py` lays them
  out as one HTML page on the design tokens, its two charts inline SVG. A
  print block gives every theme the light tokens on paper, hides the
  controls and keeps each card whole. tests/test_summary.py reads every
  number printed for Coca-Cola and JPMorgan back from the HTML and checks it
  against the marts and the valuation module (and that no other digit is
  printed); `scripts/print_summaries.py`, in the CI accessibility job, prints
  all 100 to PDF in headless Chrome and finds one page each on A4 and on
  Letter.
- After 1.0.0 (issue 113, found by issue 104): stock pay counted once. The
  operating margin is GAAP operating income / revenue, already after the
  stock pay expense, so where the reinvestment rate comes from capex and
  depreciation (39 of the 50 companies with a full default DCF) the switch
  on now takes no separate line and the switch off adds the expense back as
  non-cash, as the cash flow statement does; where depreciation is untagged
  (11) the reinvestment rate comes from reported free cash flow and the
  line stays as before. The DCF, grid, 3D view, scenarios, tornado,
  backtest, projected statements, workbook (`SBCInMargin`, `SBCShare`) and
  printable summary share the rule. 37 default values changed, 26 by more
  than 5%, median +9.8% (Coca-Cola $56.28 to $58.35, recomputed by hand in
  docs/WORKED_EXAMPLE.md); Philip Morris and Southern have a default DCF
  again (50 of 100); the backtest has 318 cases from 53 companies with a
  median gap of 51.9% (302 cases, 53.5% before). A toy company gives the
  closed-form value with the switch on and off under both rules.
- After 1.0.0 (issue #114, README "Next steps" item 2): Goldman Sachs's and
  Morgan Stanley's average balance tables. `average_balances.py` reads a
  total labelled "Interest-earning assets" with its cells on the line, and
  a bare "Total" under a cell-less "Interest earning assets" heading with
  no other total between them; a row of one balance per year is accepted
  only when "average balance" stands within three lines above the year
  header, so Goldman Sachs's interest table is not read as balances. 26
  figures from 10 of 24 finance filers (21 before, unchanged): Goldman
  Sachs 0.82%, 0.51% and 0.44% for 2025 to 2023, equal to its printed net
  yield; Morgan Stanley 1.01% and 0.95%, worked by hand from the table
  (it prints a 0.9% spread, not a margin). The percentile mart ranks them
  last and second last of the 10 finance filers with a 2025 margin.
  tests/test_average_balances.py parses committed passages of both 10-Ks
  and checks that relabelled totals read "not available"; the table family
  traces 26 figures, 4 loans figures and 14 10-Ks with no table (44
  checks, 413,468 in all). Interactive Brokers, with no total row, stays
  "not available".
- After 1.0.0 (issue #115): a reverse DCF. `valuation.solve_implied` walks
  revenue growth from -50% to +100% a year (and operating margin from -100%
  to +100%) in 1-point steps, finds the first step across which the DCF
  value passes the close and halves it until narrower than 10^-10 (27
  halvings), the other assumptions at the sliders; a range the value never
  crosses reads "no solution in range" with the value at both ends. The DCF
  card shows the implied growth and margin beside the slider, the default
  and the company's own last three years, with a sentence, and re-solves on
  every slider move; the printable summary prints them at the defaults. A
  toy company priced at its closed form recovers growth of 7.73% to 10^-6;
  every solved value of the 50 priced companies with a full default gives
  back the close within a cent (largest gap $0.0000026). The close implies
  a growth in range for 47 of them (median 25.6% a year), above their own
  three-year growth for 37 of 47, and a margin for 41.
- After 1.0.0 (issue #116): each company's own valuation history.
  `point_in_time.py` reruns the quarterly and annual normalisers on the
  facts filed by each 10-K and 10-Q date and keeps every value each figure
  a multiple reads has had, with the filing date it became public
  (staging.figure_vintages, 20,437 rows), and every cover-page share count
  (raw.cover_shares). A dbt mart, `multiples_history`, gives P/E, EV/EBIT
  and EV/revenue at the last close of every month (11,753 month ends of 100
  companies) by an ASOF join on the filing date: TTM where four contiguous
  quarters are filed, else the latest 10-K, the latest cover-page count put
  on the close's basis by later splits, 'not available' with the reason on
  a loss, a missing line or no share count. 31 schema tests (206 in all)
  include the key and the no-look-ahead rule both ways: nothing filed after
  the month end is used and nothing filed by then is skipped. The Company
  view's Valuation history card draws one multiple against its own median
  and interquartile band with the latest value's percentile, and a 'Show
  data' table. Coca-Cola's P/E at 30 April and 30 May 2025 (29.35, 28.78)
  is worked by hand, the 10-Q filed on 1 May 2025 is shown not to be used
  on 30 April, and Walmart's January 2024 count is put on the post-split
  basis; the evaluation suite recomputes every row from the raw files.
- After 1.0.0 (issue #150): the Company view on a phone. A sticky menu of
  jump links to each section moves the keyboard focus to the section,
  marks the one in view with aria-current and jumps instead of scrolling
  under reduced motion; the cards are one column below 1200 px and two
  from there; every Plotly chart redraws at its card's width and, below
  768 px, puts its legend in rows and limits its axes to 4 or 5 ticks; the
  DCF and residual income sliders get 44 px tracks and 24 px handles on a
  phone. The breakpoints (768, 992, 1200 px) and touch sizes are tokens.
  `scripts/layout_check.py` loads KO, JPM and BRK-B at 375, 768 and 1280
  px in both themes in CI: 18 pages, 19,744 texts, 75 section links, 0
  faults.
- After 1.0.0 (issue #151): the working capital cycle. Accounts receivable,
  inventory and accounts payable join the concept dictionary as non-core
  lines, their tags ordered by a scan of the 100 companies' cached company
  facts (the combined payables-and-accruals tag left out). The dbt mart
  `working_capital` gives DSO, DIO, DPO and the cash conversion cycle per
  company and fiscal year on average balances, 'not available' with the
  reason, none for finance filers; 14 schema tests include the accepted
  ranges. The Company view's ratio table has the four rows with formulas
  and sources and a Working capital card draws them; the screener has a
  cash conversion cycle column and filter. Coca-Cola's and Walmart's fiscal
  2025 cycles (5.7 and 3.6 days) are worked by hand; the benchmark reports
  coverage per line and the evaluation suite recomputes every value. The
  scan also moved CostOfRevenue ahead of CostOfGoodsAndServicesSold, which
  fixes Caterpillar's 2022 to 2025 cost of revenue.
- After 1.0.0 (issue #152): capital allocation and shareholder yield. Cash
  paid for acquisitions, net debt issued (tagged proceeds less repayments,
  one tag per kind), shares issued and the change in cash join the concept
  dictionary as non-core lines. The dbt mart `capital_allocation` splits
  each fiscal year's operating cash flow into capex, acquisitions,
  dividends, buybacks, net debt repaid, the change in cash and a residual,
  schema-tested to sum to operating cash flow in every row; shareholder
  yield is on the nearest month-end market value from `multiples_history`.
  The Company view has a Capital allocation card, the screener and Compare
  a shareholder yield; Apple's and Coca-Cola's fiscal 2025 are worked by
  hand and the evaluation suite recomputes every bar.
- After 1.0.0 (issue #153): the DCF's cost of debt against a synthetic
  credit rating. Damodaran's coverage-to-rating table for large
  non-financial firms (data as of January 2026) is committed as
  data/reference/coverage_ratings.csv with its source URL and retrieval
  date. The dbt mart `credit_metrics` gives interest coverage, net debt /
  EBITDA and debt / capital per company and fiscal year with the rating and
  default spread (finance filers excluded with the reason; 8 schema tests).
  The DCF card's Credit section draws the coverage against the rating bands
  and sets the synthetic cost of debt (Treasury + spread) beside the
  default, with a sentence when they differ by more than a point; a switch
  puts it in the WACC, and the waterfall, tornado, projection and workbook
  carry it. Every band edge is tested at and either side; Coca-Cola and
  CVS Health are worked by hand; the backtest reports the median gap with
  the switch on and off; the view trace checks every figure of the section.
- After 1.0.0 (issue #154): return on capital against the cost of capital.
  The dbt mart `economic_profit` gives ROIC on average invested capital
  (NOPAT over the average of two year ends' equity + debt - cash) against
  the WACC the DCF's default rules give on the Treasury yield, beta
  regression, close and cover-page count dated on or before each fiscal
  year end, and economic profit = (ROIC - WACC) x average invested
  capital; 17 schema tests, one of them that no WACC input is dated after
  the year end, and a test that every WACC equals valuation.py's own
  defaults on the data cut at that day. The Company view's Return on
  capital card draws the two lines with the spread shaded green or red;
  the DCF card adds the return on new capital its sliders imply (growth
  over the share of NOPAT reinvested) beside the median ROIC, with a
  warning above twice or below half. Coca-Cola's fiscal 2025 is worked by
  hand (ROIC 17.95%, WACC 5.71%, economic profit $7,705m), the evaluation
  suite recomputes every row from the raw files and the view trace checks
  every figure of the card and the check.
- After 1.0.0 (issue #161): dividends and total returns. The Yahoo chart
  request asks for `events=div|split`, so each cash dividend (ex-date,
  amount per share on the closes' split basis) is stored in `raw.dividends`
  with its URL and retrieval time: 3,149 of 85 symbols, AT&T's 21 before its
  2022 spin-off put on the closes' basis by a stated rule. The dbt model
  `total_return_index` reinvests each dividend at the ex-date close, with
  schema tests that every ex-date is a stored trading day, every amount is
  positive and a day without a dividend gives the price return. The
  backtest reports the gap against the later price plus the dividends
  received (median absolute gap 50.6% against 50.8%), the watchlist shows
  the 1-month and 1-year total return beside the price change, and the DCF
  card has a switch for a beta on total returns (off by default). Each
  fiscal year's dividends per share x the cover-page count are checked
  against the 10-K's dividends paid: 556 of 675 within 5%, every other year
  listed with its reason. Coca-Cola's last four ex-dates and a quarter of
  its index are worked by hand in `tests/test_dividends.py`, and the
  evaluation suite recomputes every index value from the raw files.
- After 1.0.0 (issue #162): a risk card on the Watchlist tab. `risk.py`
  computes in SQL over mart.total_return_index, for a window of one year,
  three years or every stored close ending at the list's latest close:
  annualised volatility of daily log returns (x sqrt(252) for stocks and
  ETFs, x sqrt(365) for crypto), the maximum drawdown with its peak, trough
  and recovery dates from a running MAX window, the 1-year beta to SPY
  (REGR_SLOPE) and the pairwise correlation (CORR) on the dates both series
  trade, each return from the previous common date, so a crypto pair's
  weekend is dropped for a pairing with a stock; fewer than 60 returns read
  'not available' with the count. `views/risk.py` draws the risk table, the
  correlation heatmap on the diverging tokens (labels at 4.59:1 or more in
  both themes), the pairs with their shared-day counts and the chosen
  symbol's drawdown with the worst stretch shaded, each chart with a 'Show
  data' table and the motion tokens' transition, none under reduced motion.
  `tests/test_watchlist_risk.py` works a ten-day toy series by hand and
  checks the SQL against numpy on KO, SPY and BTCUSDT; the accessibility and
  layout runs open a seeded list of six symbols (which also found the
  Remove buttons' text below 4.5:1, now on the muted token); screenshots at
  375 and 1280 px in both themes.

## Planned, in order

1. (done) **Expand the universe to about 100 large US filers and measure concept coverage**  
   What: add a universe file (about 100 large US filers across SIC divisions, chosen by a stated rule from the SEC ticker map), fetch their company facts and submissions, and commit a trimmed extract. Extend the concept dictionary where common tags are missing (for example commercial paper and total liabilities derived from the balance sheet identity, clearly labelled). Why: the screener, peer graph and benchmarks need a real cross-section, not five companies. Done when: the fetch script handles the larger universe within the SEC rate limit, the benchmark reports concept coverage per company and overall on the real data with missing concepts listed, README results are updated from the run, and tests still pass offline.

2. (done) **Port the ratio and valuation SQL to dbt-duckdb marts with schema tests**  
   What: a dbt project (dbt-duckdb) with staging and mart models for fundamentals_wide, ratios, valuation_snapshot and freshness, plus unique, not_null and relationship tests and accepted-range tests on margins. Why: the design names dbt marts with schema tests; dbt also documents lineage. Done when: `dbt build` runs in CI on the committed extract, the Python warehouse calls dbt (or the same SQL files), the benchmark reconciliation still matches 100 percent, and dbt test failures fail CI.

3. (done) **Add technical indicators (SMA, EMA, RSI, MACD, Bollinger bands) to the price chart**  
   What: an indicators module written from the textbook definitions (Wilder smoothing for RSI, 12/26/9 MACD, 20-day 2-sigma Bollinger), and chart panels for a 50-day SMA overlay, RSI and MACD on any stock, ETF or crypto pair. Why: interactive charts with indicators are a core feature. Done when: unit tests compare each indicator with small worked examples computed by hand in the test comments, the chart shows the panels with toggles, and the app test covers the figure.

4. (done) **Build the stock screener over growth, profitability, leverage and valuation**  
   What: a Screener tab with range filters on revenue growth, 3-year CAGR, margins, ROE, ROIC, debt to equity, P/E, EV/EBIT and FCF yield, sortable results, and a link to each Company view. Missing values are shown as 'not available' and excluded from a filter only when the user asks. Why: screening is a core research workflow. Done when: a test removes a tag and the screener shows 'not available' rather than zero, filter logic is tested on hand-made cases, and the screener is measured for query latency on the full universe.

5. (done) **Add the DCF and multiples valuation engine with explained assumptions and a sensitivity grid**  
   What: a valuation module with a 5-year FCF DCF (growth, operating margin, tax rate, reinvestment, discount rate = 10-year Treasury from the stored curve plus an editable equity risk premium, terminal growth), a peer-multiples cross-check, and a discount-rate by terminal-growth sensitivity table, each assumption with a plain-English explanation and a default derived from the filings. Why: automated valuation with adjustable assumptions is a headline feature. Done when: a toy company with a closed-form value is tested exactly, the grid centre equals the base case, sliders in the Company view recompute live, and HOW_IT_WORKS explains every step.

6. (done) **Backtest the valuation engine on historical filings and later prices**  
   What: for each company and past fiscal year with a price two years later, run the DCF with only data available at the filing date and compare with the later price; compute the market-implied growth and whether it falls inside the sensitivity grid. Why: the design asks for measured valuation quality, not claims. Done when: the benchmark reports the median absolute gap and the share of cases inside the grid on the real data, with sample size, and README results are updated with the command.

7. (done) **Add watchlists across stocks, ETFs and crypto, and a dark/light theme switch**  
   What: named watchlists stored locally (DuckDB or SQLite) mixing stocks, ETFs and crypto, with last close, 1-day, 1-month and 1-year change and a sparkline; and a theme toggle that switches both Bootstrap and Plotly templates and is remembered. Why: watchlists and a polished dark/light UI are requested features. Done when: watchlist add/remove/rename is tested, returns are checked against hand calculations from the stored prices, and screenshots exist for both themes.

8. (done) **Build the searchable filing document library with passage retrieval**  
   What: fetch the primary 10-K and 10-Q documents for the universe from EDGAR Archives, strip HTML, split into sections (Item 1, 1A, 7, 8 ...) and passages, and index them with TF-IDF (scikit-learn) with cosine ranking. A Library tab lists filings with dates and links and lets the user search passages. Why: the assistant and the reader both need the filing text, with the accession number kept. Done when: a small committed extract of passages lets tests run offline, retrieval is tested on hand-labelled queries, and search latency is measured.

9. (done) **Add the cited research assistant with Ollama and an extractive fallback**  
   What: an Ask panel that retrieves facts and passages, then either prompts a local Ollama model (if installed) restricted to those items or answers extractively without a model. Every sentence must carry a citation id (fact: tag + accession; passage: accession + section), a post-check rejects any number not present in the retrieved sources, and out-of-scope questions (guidance, predictions, advice) return a fixed refusal. Why: an AI assistant that answers only from verifiable sources is a core feature. Done when: citation and refusal tests pass in CI without Ollama, and the README documents how to enable a local model.

10. (done) **Build the evaluation suite: about 500 test questions and about 10,000 automated financial checks**  
   What: a generated-and-reviewed question set (about 500, each with the expected figure, source and answerable/unanswerable label, built from templates over the real extract plus hand-written ones) and about 10,000 automated checks (every ratio, statement identity such as assets = liabilities + equity where tagged, and valuation input against the raw facts). Scores (faithfulness, refusal accuracy, check pass rate) are frozen in results/ and CI fails if they drop. Why: reliability must be measured. Done when: the suite runs offline in CI in the extractive mode, the frozen scores are produced by this code, and README reports them with the command.

11. (done) **Add peer similarity and the company knowledge graph**  
   What: standardised ratio vectors per company, cosine-similarity nearest peers, and a NetworkX graph of company, SIC industry and peer edges, each edge with its reason (shared SIC, similarity score, top contributing ratios). Why: peer discovery and the graph view need a sound similarity measure. Done when: the benchmark reports the share of top-5 peers sharing the 2-digit SIC code against a random baseline on the real universe, and tests check edge reasons and determinism.

12. (done, then removed) **Build the research memory with fast similar-case retrieval and outcome statistics**  
   What: every company, filing, metric, note, assistant answer and saved analysis becomes a linked node in the research memory. For the current case (a company-year valuation or a price setup), retrieve the most similar past cases with a vector index, then show what happened next (forward 3, 6 and 12-month returns from stored prices), the average outcome, win rate and sample size, with a plain warning when the sample is small ('read it as a lead, not a result'). Historical analysis only; no trading or broker connection. Why: requested 'AI research memory' feature. Done when: retrieval latency is measured and shown (target well under a second), outcome statistics are checked by hand on a small fixture, and the small-sample warning is tested.

13. (done, then removed) **Add the interactive 2D/3D knowledge-graph view with growth playback and a guided tour**  
   What: a Graph tab using a vendored three.js-based force-graph build (no CDN) with 2D/3D toggle, clusters coloured by theme (industry, valuation band, note topic), click-through to nodes, a 'grow' playback that adds nodes in the order they entered the memory, and a short guided tour of the findings. Why: requested visual research memory. Done when: the graph JSON export is tested, the vendored library licence is recorded, and a GIF of the playback is committed under docs/.

14. (done) **Add interactive 3D financial modeling of the valuation**  
   What: a 3D surface of DCF value over discount rate and terminal growth (and a second view over revenue growth and margin), linked to the assumption sliders, with the current price drawn as a plane so the reader sees which assumption combinations the market price implies. Why: interactive 3D financial modeling is one of the post's planned features. Done when: the surface values equal the sensitivity grid in tests and the view is documented in HOW_IT_WORKS.

15. (done) **Add AI-assisted educational resources: lessons and explainers**  
   What: a Learn tab with short lessons (reading the three statements, margins, ROE vs ROIC, DCF, multiples, indicators) built from the concept dictionary and worked examples on the real extract, plus an 'explain this' action on any line or ratio that uses the assistant in cited mode. Why: educational resources are a requested feature and suit the student audience. Done when: every lesson's worked numbers are generated from the warehouse and tested against the data, and explainers cite their sources.

16. (done, then removed) **Add local user accounts, community discussions and a private-beta waitlist**  
   What: local accounts (SQLite, salted password hashes, sessions), discussion threads attached to companies and filings with basic moderation (edit, delete own posts), and a waitlist page that records sign-ups and issues single-use invite codes for a private beta. Nothing is sent to external services and no real users are implied. Why: accounts, community and the invite flow are the post's planned features. Done when: hashing, session, invite redemption and permission rules are tested, and the README states the data stays local.

17. (done) **Schedule the pipeline with an Apache Airflow DAG**  
   What: a DAG with fetch, validate, load, compute and index tasks (weekly fundamentals, daily prices) calling the same functions as the refresh command, and a data-freshness report task. Why: the design specifies an Airflow-scheduled ELT job. Done when: a DAG import test and a dry run on the cached extract with no network pass in CI (Airflow installed in a separate CI job or with constraints), and docs explain running Airflow standalone locally.

18. (done) **Capture screenshots and a GIF of every view and update the architecture diagram**  
   What: headless-browser captures of the Company, Screener, Watchlist, Library, Ask, Graph and Learn views in dark and light mode, a GIF of the graph growth playback, and an updated mermaid architecture diagram covering every module. Why: the README must show the real running project. Done when: images are committed under docs/ from real runs and referenced in the README.

19. (done) **Re-run all measurements on the real data and refresh the README results**  
   What: run the benchmark and evaluation suite on the full extract, record the machine and command, and update the Results section (reconciliation, coverage, valuation backtest, assistant faithfulness and refusals, peer retrieval quality, memory retrieval latency, freshness). Why: every number must come from this code. Done when: results/*.json are regenerated and committed, and each README number points to the command that produced it.

20. (done) **Add the CI badge, CHANGELOG.md, 'What I learned' and 'Next steps'**  
   What: a GitHub Actions status badge in the README, a CHANGELOG.md in Keep a Changelog style with an Unreleased heading and versioned sections for the work so far, and README sections 'What I learned' (specific lessons: XBRL tag drift, restatements, missing-data handling) and 'Next steps'. Why: readers need the project's status and history at a glance. Done when: the badge points to the ci.yml workflow, the changelog lists each merged feature, and the sections are written in plain English.

21. (done) **Release v1.0.0**  
   What: bump the version to 1.0.0, move Unreleased entries to a 1.0.0 heading in CHANGELOG.md with the date, check every README number against results/, and tag v1.0.0. Why: mark the first complete version. Done when: CI is green on the tag commit, the changelog has the v1.0.0 entry, and the README limitations reflect the released state.
- After 1.0.0 (issue #117): a scatter above the Screener's table. It plots
  the companies that pass the filters, read by the same function as the
  table, on any two of the 13 screener metrics (ROIC against EV/EBIT by
  default), one trace per SIC division in eight new division tokens
  (validated for colour-blind separation in both themes) with a marker
  shape each, the division's median lines in its legend group, hover with
  both values and their formulas, a click to the Company view, a log axis
  for multiples and a 'Show data' table; a missing value, or one at or below
  zero on a log axis, is counted under the chart with its reason, never
  drawn at zero, and the axes stop at eight interquartile ranges with the
  companies past them named. On the latest fiscal year with no filter 52
  companies are plotted and 48 counted. tests/test_scatter.py checks each
  point against the screener row on three screens and both periods, a
  removed tag, the medians on a hand-worked fixture and the data table
  against the traces.
- After 1.0.0 (issue #118): every figure of the Company view traced to its
  source for all 100 companies. `view_trace.py` renders each company's view
  with the app's view functions (every stored fiscal year, both percentile
  bases, all three valuation-history multiples, the DCF or residual income
  card at the default sliders), reads every number in the text, hover
  titles and chart traces, and matches it at the rounding of its printed
  format: table cells by position to the raw 10-K value, mart row or
  valuation function behind them, every other number to a source of its
  card. 360,480 of 360,480 figures trace; the count is frozen in
  results/eval_scores.json as the `company_view` family and
  `company_view_figures`, and tests/test_view_trace.py shows a cell $1m off,
  a wrong 'not available', a stray number and a moved chart point each fail.
- After 1.0.0 (issue #125, README "Next steps" item 2): the earlier years
  of JPMorgan's, BNY's and Morgan Stanley's average balance tables.
  `average_balances.py` gains two rules. Rule 8: a later table whose total
  row passes the usual checks adds its years when its latest year is the
  one just before the earliest read (BNY's "Average balances and interest
  rates | 2023" table, Morgan Stanley's table headed "2023"). Rule 9: a
  table continued after "(Table continued from previous page)" with an
  earlier year header and no row labels is matched by row position, only
  when both pages print one row per line and the total equals the sum of
  the rows above it; JPMorgan's consolidated table splits its loans row
  and is refused, its U.S. and non-U.S. table gives 3,537,567 and 3,325,708.
  30 figures, 2023 to 2025 for each of the 10 finance filers (26 before).
  Margins on reported net interest income: JPMorgan 2.62% and 2.68% for
  2024 and 2023 (2.63% and 2.70% printed after the $477m and $480m
  taxable-equivalent adjustments), BNY 2023 1.25% (1.25% printed), Morgan
  Stanley 2023 0.93% (by hand: it prints a 0.8% spread). The percentile
  mart ranks the latest fiscal year, which all three had, so its ten ranks
  are unchanged. tests/test_average_balances.py parses the committed
  passages and checks each new figure, its sum and each margin by hand; the
  table family traces 30 average balance and 4 loans figures and 14 10-Ks
  with no table (48 checks, 820,964 in all).
- After 1.0.0 (issue #126): the cover-page share count of the 15
  companies that file one count per share class. The SEC company facts drop
  every fact with a class member, so Alphabet, Meta, Visa, Mastercard,
  Berkshire Hathaway and ten others had no count, no market cap and no
  default DCF. `share_classes.py` reads dei:EntityCommonStockSharesOutstanding
  per class from the XBRL instance of every 10-K and 10-Q they filed since
  2016 (579 filings, through the same rate-limited cache; one Airbnb 10-K
  has no instance), stores each class in raw.cover_shares with its
  accession, date, factor and instance URL, and adds the classes on a basis
  each company's rule quotes from its 10-K: as filed for equal-rights
  classes (12 companies), Berkshire's class A at 1,500 class B, Visa's class
  B and C at the conversion rate the same filing tags, Carvana's
  non-economic class B at zero. Hand checks against the 10-K covers:
  Alphabet 12,097,000,000, Berkshire 2,157,335,139, Visa 1,854,387,244; a
  toy two-class instance checks each rule. 4 schema tests (210 in all), a
  cover_classes evaluation family (4,095 checks, 845,574 in all), and each
  class listed on the DCF and residual income cards and the workbook's
  Sources sheet. Screener EV/EBIT for 59 companies (52 before) and FCF yield
  for 87 (75), default DCF for 55 (50), residual income for 22 of 24 (20),
  valuation-history P/E at 10,265 month ends, backtest 356 cases from 59
  companies.
- After 1.0.0 (issue #127): the DCF's terminal value checked against an
  exit multiple. `valuation.terminal_check` gives the EV/EBITDA and EV/EBIT
  the perpetuity growth terminal value implies at the end of year five
  (year-5 EBITDA = EBIT + depreciation and amortisation at its three-year
  share of revenue) and a terminal value at the five nearest peers' median
  plain EV/EBITDA (`multiples.exit_multiple`, no lease adjustment), with the
  terminal growth that implies in closed form, g = (TV x r - C) / (TV + C -
  W), fed back to the same value in the tests. The DCF card shows both side
  by side with the share of value in the terminal value, says so when they
  are more than 20% apart, and draws a WACC by exit multiple grid with its
  data table; the workbook adds the rows as formulas (DCF sheet rows 41 to
  55, an Exit sensitivity sheet: 310 formula cells for Coca-Cola, 262
  before) and the printable summary prints both implied multiples.
  Coca-Cola: 20.7x year-5 EBITDA against Verizon's 7.3x, which would mean
  -3.06% growth and $21.89 a share (docs/WORKED_EXAMPLE.md step 14). Of 51
  non-finance companies whose default DCF runs, 39 get an implied
  EV/EBITDA (12 tag no depreciation) and 38 an exit multiple, 33 of those
  more than 20% apart. The view trace covers the new block.
- After 1.0.0 (issue #128): the change from the default value to the value
  at the sliders attributed to each moved assumption. `valuation.attribution`
  values the DCF at every subset of the moved sliders and switches (2^n, at
  most 8,192) and gives each its Shapley value, the average of its marginal
  effect over every order of moving them, so the parts add up to the total
  whatever the order; `ri_attribution` does the same over the residual
  income card's four sliders. Both cards draw a waterfall (default value,
  a bar per moved assumption in the sliders' order in the positive or
  negative token, the value at the sliders) with the old and new value in
  the hover, a 'Show data' table, the design system's transition while the
  rows stay the same (none under reduced motion) and an immediate redraw
  when a row comes or goes. A slider at its rounded default now counts as
  the exact default on the DCF card too, as it did on the residual income
  card, so an untouched slider gets no bar. Tests: the parts add up within
  10^-9 on all 55 companies with a full default DCF at 110 random slider
  positions, one moved slider takes the whole change, a toy company worked
  by hand splits its margin by tax cross term 25 and 25 (775 and 125 of
  900), the data table against the traces, the waterfall in the Company
  view trace, the keyboard walk checks a bar is drawn after each of the 11
  slider moves, and screenshots at 1280 and 375 px in both themes.
- After 1.0.0 (issue #129): calendar-year figures, so a screen compares the
  same twelve months. The dbt mart `fundamentals_calendar` takes each
  company's four contiguous fiscal quarters whose last one ends within 46
  days of 31 December (the nearer one when two do: Costco's quarters end on
  23 November 2025 and 15 February 2026), names the fiscal quarters used and
  keeps a refused year with its reason (a missing quarter, a first quarter
  with no start date, quarters that do not join); `ratios_calendar` puts the
  margins, returns, leverage and growth against the previous calendar year
  on that basis. 28 schema tests (238 in all) cover the key, contiguity, the
  46-day rule both ways and equality with mart.ttm at the closing quarter,
  and a dbt test tampers four rows to see each rule fail. The screener, its
  scatter and the Compare tab gain a 'Calendar 2025' period with the rule
  in a tooltip; multiples, the 3-year CAGR and the percentile have no
  calendar version and read 'not available'. Apple's calendar 2025 revenue
  (435,617 $m: Q2 to Q4 of fiscal 2025 and Q1 of fiscal 2026) and
  Walmart's (713,163 $m, its fiscal 2026) are worked by hand from their
  10-Qs and 10-K; the benchmark and a `calendar` family of the evaluation
  suite recompute all 18,252 calendar values in separate Python, 0
  mismatches. 100 companies have a calendar 2025, 99 with revenue. The
  screenshot run found the scatter frozen on its old points whenever a
  change left none to plot (a median line's uid held spaces and a slash,
  which Plotly's transition put in a CSS selector); the uids are now
  letters, digits and dashes, checked by a test.
- After 1.0.0 (issue #130): business days follow the bond market's holiday
  calendar. `bond_calendar.py` lists SIFMA's recommended full closes from
  2017 to the year of the run date by their stated rules, with SIFMA's
  exceptions (Good Friday 2021, 2023 and 2026 were early closes; 5 December
  2018 a full close). A test checks every holiday of 2017 to 2027 against
  dates typed by hand and finds a stored Treasury curve on each of the 2,492
  business days from 2017 to 21 December 2026 and on no other day. The
  yield's stale flag (10 and 11 business days, across Thanksgiving and
  Christmas), the evaluation suite's stale check and the price gap check use
  it; the gap check now counts missing business days, not calendar days, and
  flags two or more (no stored series has a gap). Rerun on the committed
  extract, the evaluation suite's rate checks pass for all 100 DCFs (stale
  flag 100 of 100, rate traced to its Treasury row 100 of 100), with no score
  below the frozen one.
- After 1.0.0 (issue #137): ROE split into its DuPont parts. The dbt mart
  `ratios_dupont` holds, for every fiscal year, the latest TTM and calendar
  2025, the three-step parts (net margin, asset turnover and equity
  multiplier on average assets and equity) and the five-step ones (tax
  burden, interest burden, operating margin), each with its formula and a
  reason when missing; a period on negative average equity is kept and
  flagged. 18 schema tests (256 in all) include the three-part product
  against mart.ratios' ROE within 1e-9 (872 fiscal years) and the five-part
  product against the three-part one (624), and a dbt test tampers three
  rows to see them fail. The Company view's DuPont card draws ROE and the
  six parts as small multiples with the TTM marked, names the part that
  moved ROE most between the earliest and latest fiscal year by log change
  (82 of 100 companies split; 17 have a part that changed sign), and has a
  table of the parts and a 'Show data' table. Coca-Cola's FY2025 parts are
  worked by hand from its 10-K, a test removes its pre-tax income tags and
  sees both burdens read 'not available' while the three steps stay, the
  `dupont` family of the evaluation suite recomputes all 10,791 values from
  the raw facts, and the view trace covers the card.
- After 1.0.0 (issue #138): earnings quality and distress scores. The dbt
  mart `quality_scores` holds, for every company and fiscal year, the nine
  Piotroski F-score signals as 1, 0 or NULL with the reason and the inputs
  each compares (flows over opening total assets, as in the paper; a change
  of exactly zero scores 0, an unchanged share count 1, last year's count
  put on this year's split basis), the score out of the signals available
  with the count, the Altman Z-score in the variant the SIC code calls for
  (original Z for SIC 2000 to 3999 with the market value of equity at the
  close on the 10-K filing date, Z'' for other non-finance filers, none for
  SIC 6000 to 6799 with the reason) with its terms and zone at the
  published cut-offs, and Sloan's balance-sheet and cash-flow accrual
  ratios. Retained earnings joins the concept dictionary as a non-core line
  (the extract re-trimmed from the cache, no network). 22 schema tests (278
  in all) include the score equal to the sum of its signals and the zone
  matching the cut-offs. The Company view's quality card lists each signal
  and term with its 10-K figures, the screener gains F-score, Z-score and
  cash-flow accrual columns and filters (fiscal year only), Coca-Cola's and
  Netflix's FY2025 scores are worked by hand in `tests/test_quality.py` and
  hand-made fixtures check every boundary, the `quality` family of the
  evaluation suite recomputes all 27,972 values from the raw files, and the
  view trace covers the card.
- After 1.0.0 (issue #139): the beta regression and its uncertainty behind
  the WACC. `valuation.estimate_beta` now also returns the intercept,
  R-squared, the standard error of the slope and a 95% interval on the t
  distribution with n - 2 degrees of freedom, and keeps the two closes
  behind each return. The DCF card's beta panel draws the 60 monthly
  returns against SPY's with the fitted line, its 95% confidence band, a
  hover with each month and both returns and a 'Show data' table, and
  beside it the cost of equity, WACC and value per share at the low end,
  the point and the high end of the interval, each a full DCF with only
  beta changed (Coca-Cola: beta 0.24, standard error 0.128, -0.02 to 0.49,
  $92.34 to $41.56 a share). A switch starts the beta slider at the
  Blume-adjusted beta, 0.67 x raw + 0.33 (off by default). The workbook
  gains a Beta sheet: the month-end closes, the returns as formulas and
  SLOPE, INTERCEPT, RSQ, STEYX, DEVSQ and T.INV.2T, feeding the Inputs
  sheet's beta. A five-month toy series is worked by hand in
  `tests/test_beta.py`; Coca-Cola's statistics match numpy's least squares
  and the recalculated workbook to 1e-9; Constellation Energy (59 months)
  shows the reason instead of a chart; the view trace covers the panel with
  the switch off and on.
- After 1.0.0 (issue #140): the Treasury yield curve behind the discount
  rate. Three queries in `queries.py` read the stored curves (2017 to the
  run date): the whole curve on a day (the latest on or before it), the
  10-year and 2-year yields at every month end (the last bond market
  business day of the month from `bond_calendar.py`, picked with
  ROW_NUMBER over the business days and the stored curves of each month)
  and the runs of inverted curve (gaps and islands with two ROW_NUMBERs:
  544 business days in five stretches, 6 July 2022 to 26 August 2024 the
  long one, deepest -1.08 points on 3 July 2023). The DCF card's Rates
  section, under the WACC lines, draws the curve from 1 month to 30 years
  on a log maturity axis on the DCF's date, one year earlier (three or five
  with a switch) and the latest 10-K's filing date, with the 10-year point
  the cost of equity uses marked and labelled with its date and stale flag;
  below it the 10-year, 2-year and spread with the inversions shaded and,
  as a second panel, `valuation.value_at_rates`: the DCF value per share
  at each month end's 10-year yield with every other assumption at the
  sliders (Apple $342.45 at 0.55% in July 2020, $144.73 at today's 5.02%).
  Both charts carry the design system's transition (none under reduced
  motion) and a 'Show data' table. `tests/test_rates.py` reads the raw CSV
  files with the csv module and finds every plotted yield in them, works
  out each month end day by day (May 2021 ends on the 28th: Memorial Day),
  checks three inverted dates against the files' rows and three month ends
  against full DCF runs at those yields.
- After 1.0.0 (issue #141): a quarter mode for the Trends card. A Fiscal
  year / Quarter switch, kept in the address (`/?ticker=WMT&trends=q`),
  redraws the card from `trends_quarterly.py` over mart.fundamentals_quarterly:
  revenue, operating income and free cash flow for every fiscal quarter from
  fiscal 2021 with no hole (a quarter whose 10-Q is not stored is a labelled
  gap), the fourth quarter (10-K year minus the three 10-Qs) hatched with its
  formula and accessions in the hover, the three margins per quarter, and a
  heat strip of revenue growth on the same quarter a year earlier (fiscal
  years across, Q1 to Q4 down) on three new diverging tokens, grey at zero,
  every cell label 4.5:1 or more. A quarter a week or more longer or shorter
  than the year-earlier one says so (Costco's 17-week fourth quarter of
  fiscal 2023). The pane fades in with the design system's motion, none
  under reduced motion. `tests/test_trends_quarterly.py` works Apple's and
  Walmart's fiscal 2026 by hand from their 10-Qs and 10-K, removes one
  10-Q's revenue and checks the quarter, its two growth cells and the
  derived fourth quarter read "not available"; the view trace recomputes
  every bar, point and heat cell of all 100 companies from the mart, and the
  data tables are checked against the traces; screenshots at 375, 768 and
  1280 px in both themes.
- After 1.0.0 (issue #142): a company search in the navbar on every tab
  and a first visit in the system theme. `company_search.py` scores each of
  the 100 companies for the typed text (1000 the exact ticker, 900 less one
  per extra letter a ticker prefix, 700 a name prefix, 600 every typed word
  starting a word of the name, 300 of the SEC business line), with no
  network; at most eight are listed with ticker, name, SIC division and the
  latest close, and a query with no match gets a message. '/' focuses the
  box, the arrows move aria-activedescendant, Enter or a click opens the
  Company view and writes `?ticker=` into the address, so Back returns to
  the previous company; the popup follows the ARIA combobox pattern with a
  live region giving the count, and opens and closes on the motion tokens.
  The page opens in the theme last chosen with the switch, else in
  prefers-color-scheme, set by a script in the head before the stylesheets.
  `tests/test_company_search.py` ranks hand-made companies ("well" is
  Welltower before Wells Fargo, "coca" finds KO, "bank" lists the banks, no
  match gives the message); `tests/test_app_search.py` drives the callbacks
  through selection, the address and Back; `scripts/a11y_check.py` walks the
  search by keyboard, runs axe-core on the open list in both themes and
  checks the first animation frame's theme under each prefers-color-scheme;
  screenshots at 1280 and 375 px in both themes.
- After 1.0.0 (issue #149): the banks' net interest margin back to 2019.
  `library.build_earlier` stores the ten banks' 10-Ks for fiscal 2019 to
  2022 (main document, and the Exhibit 13 of Wells Fargo and BNY) in
  `data/library/earlier` with an index of what was fetched, through the
  rate-limited client, outside the search library. `average_balances.py`
  reads them by the same rule, now also reading a year header over adjacent
  year-only lines and a row's numbers over up to two following numbers-only
  lines (Goldman Sachs's 2019 to 2021 10-Ks), and keeps each year from the
  newest 10-K that prints it (rule 10), with restated values and missing
  years listed. 70 figures (every bank, 2019 to 2025); the FY2019 10-Ks of
  seven banks are not read and listed with the reason. Four dbt tests on
  stg_average_balances and the NIM range tightened to 0% to 10%; the
  evaluation's table family checks 105 items, including that no newer
  stored 10-K prints a figure's year; the Trends card gains a net interest
  margin line for banks on a new token. `tests/test_earlier_average_balances.py`
  works JPMorgan's 2021 (page 295 of its 2022 10-K) and Wells Fargo's 2021
  (page 8 of its 2022 Exhibit 13) by hand.
- After 1.0.0 (issue #163): the DCF's value as a distribution.
  `valuation.simulate` draws revenue growth, operating margin, reinvestment
  rate, WACC and terminal growth 10,000 times from triangles whose low and
  high are the bear and bull scenarios (the tornado's 2 points without
  them), the tornado's 5 points and the grid's 1-point edges and whose mode
  is the slider, growth and margin at a rank correlation of 0.5 through a
  Gaussian copula, a draw with terminal growth not below the WACC drawn
  again and counted, from seed 163; the runs are computed as NumPy arrays in
  dcf()'s order of operations. The DCF card gains a histogram and cumulative
  curve with the close, base case and 10th, 50th and 90th percentiles, the
  share of runs above the close, a contribution chart of each input's rank
  correlation with the value, 'Show data' tables, the motion tokens and both
  themes; the workbook a Simulation sheet. `tests/test_simulation.py`: zero
  width gives the base case to the bit, a toy company linear in its margin
  matches the hand-worked mean 220 and variance 2,866.67 within three
  standard errors, the same seed gives the same percentiles, the copula's
  rank correlation is within 0.02 of five settings; the view trace
  recomputes every printed figure; 55 companies take 0.11 s.
- After 1.0.0 (issue #164): the income statement as a flow. `income_flow.py`
  builds a Sankey for a fiscal year or the TTM from the stored lines:
  revenue into cost of revenue and gross profit, gross profit into R&D, SG&A,
  other operating costs and operating income, operating income into
  interest, income tax, other income and net income; a bank's revenue as net
  interest income plus noninterest income with the provision as its own
  flow. Every node is the stored figure with its tag and accession except
  one derived 'other' node per step, marked derived with its formula; an
  untagged line is folded into it and named, a negative step (a gain, a tax
  benefit, a reserve release) is an inflow on the positive token, links are
  laid by the north-west corner rule, and the reason replaces the chart when
  cost of revenue and gross profit miss revenue by more than $1m or a total
  is a loss (5 of the 100 latest years: four operating losses and Booking's
  untagged net income). `views/income_flow.py` draws it in the Trends card
  under the waterfall, on the waterfall's year control, with a 'Show data'
  table of links and nodes, the motion tokens and a box that scrolls
  sideways at 375 px with the labels kept. `tests/test_income_flow.py` works
  Apple's and Coca-Cola's fiscal 2025 by hand, balances every node on all
  100 latest years and folds a removed R&D tag; the view trace checks every
  node, link, label and hover (7,520 figures); axe-core runs on the card in
  both themes; screenshots at 375 and 1280 px.
- After 1.0.0 (issue #165): revenue by segment. `segments.py` reads every
  10-K and 10-KT filed since 2019 through the rate-limited cache: the
  revenue facts on the business segment, product or service and geography
  axes, and the filing's presentation and label linkbases to choose the
  table each axis is reported in, its labels, its eliminations and
  corporate lines, and drop subtotals on the product and geography axes.
  Parts are joined across filings by member or label; the latest 10-K wins
  a restated year and the history is kept in `raw.segment_facts`. The dbt
  mart `segment_revenue` sums each axis per year against consolidated
  revenue with the gap and a reason; schema tests hold the key, the axis
  vocabulary and the sum within 0.5% or a named reason. The Segments card
  draws the stacked bars, revenue, the gap line, share and growth with a
  'Show data' table. `tests/test_segments.py` works Apple's product lines
  and Microsoft's segments for fiscal 2025 by hand and parses a toy
  instance with two axes and an elimination; the evaluation suite's
  `segments` family recomputes 89,186 values from the stored instances.
- After 1.0.0 (issue #166): the Beneish M-score on the earnings quality
  card. The dbt mart `quality_scores` gains Beneish's (1999) eight indices
  (DSRI, GMI, AQI, SGI, DEPI, SGAI, TATA, LVGI), each with its inputs from
  the stored concepts and NULL with the reason when an input is missing or
  a denominator is zero, the score with the published coefficients and the
  -1.78 cut-off, and no indices for SIC 6000 to 6799 with why. Five schema
  tests (402 in all) include the score equal to the coefficients times the
  indices plus the constant within 1e-9. The card lists each index beside
  the F-score and Z-score with its 10-K figures and highlights the two
  year-on-year indices furthest from 1; the screener gains an M-score column
  and filter (fiscal year only). Coca-Cola's FY2025 indices (M = -2.35) and
  Netflix's seven (no receivables line, so no DSRI and no score) are worked
  by hand in `tests/test_quality.py`, fixtures put each index on a zero or
  missing denominator and a score either side of -1.78, the `quality` family
  recomputes all 37,962 values from the raw files, and the view trace
  checks every index, coefficient, term and highlight.

- After 1.0.0 (issue #174): warranted multiples. Three dbt marts:
  `warranted_sample` (every company's multiple, explanatory figures and the
  reason it is left out), `warranted_fits` (the one-variable fits with
  DuckDB's `regr_*` functions, the two-variable ones with numpy in
  `multiples.py`, each with n, R-squared and standard errors) and
  `warranted_multiples` (fitted and actual multiple, residual, value per
  share through the bridge), for the latest fiscal year and the TTM, under 24
  schema tests (426 in all). The football field gains a warranted row and
  table, the scatter the fitted line with its 95% band, the screener two
  residual columns with filters. The `warranted` family recomputes 4,108
  values from the raw files, the view trace covers the row, the benchmark
  reports n and R-squared, with and without the companies whose own figures
  lie beyond eight interquartile ranges. The fits are weak (R-squared 0.011
  and 0.023 on the fiscal year), which the README and the card say. The
  printable summary's football field keeps its rows.
- After 1.0.0 (issue #175): segment profit. `segments.py` reads operating
  income, income before tax and net income on the business segment axis of
  the same 778 10-Ks, with corporate, elimination and unallocated items as
  named lines, into `raw.segment_facts`, and leaves out subtotals and memo
  lines by stated rules. The dbt mart `segment_profit` gives each segment's
  margin, share of profit and share of revenue, and the segments plus
  reconciling items against the consolidated figure with the gap and a
  reason, under 19 schema tests (445 in all). The Segments card gains a
  margin chart, revenue share against profit share and a reconciliation
  table. A business whose name includes "Corporate" (JPMorgan's Corporate &
  Investment Bank) is now a segment in the revenue split too. Microsoft's
  and Apple's fiscal 2025 are worked by hand, a toy instance has an
  elimination and a corporate line, the `segments` family recomputes 112,570
  values and the view trace covers both charts. Segment assets and
  company-defined measures (adjusted EBITDA) are still not read.
- After 1.0.0 (issue #176): every figure of the Screener, its scatter and
  the Compare tab traced to its source. `screener_trace.py` renders 231
  tables (three periods, no filter, each metric's minimum and maximum, each
  percentile filter), 459 scatters (every pair of metrics, linear and log)
  and 60 comparisons (ten fixed pairs and every company once), and matches
  each cell, hover, point, line and mark to its mart row or raw 10-K value,
  with the filters, order, medians and marks worked out again. 615,890 of
  615,890 figures trace, 173,262 of them 'not available' with the missing
  input found; frozen as the `screener_view` family, run by CI and timed by
  the benchmark. tests/test_view_trace.py shows a cell $1m off, a wrong
  'not available', a mis-sorted row, a moved scatter point and a wrong
  median line each fail. The app itself did not change: no figure was wrong.
- After 1.0.0 (issue #177): the valuation sliders in the address.
  `views/address.py` writes each DCF or residual income slider and switch
  that differs from its rounded default as a short key, `assets/address.js`
  puts it in the address 350 ms after the last move and restores it on load,
  Back and Forward. The printable summary and the workbook take the same
  position and list each changed assumption against its default. Values that
  are malformed, out of range, repeated or unknown are dropped with a note.
  tests/test_address.py takes every slider of every valued company through
  the address; the browser checks walk Back and Forward and print all 100
  summaries with every slider moved. The switches now reset with a new
  company, as the sliders did. The older keyboard walk compared the value
  line without brackets, so its "recomputed" check always passed; fixed.
- After 1.0.0 (issue #178): the projected statements completed below
  operating income. `projection.py` earns interest on the opening cash and
  short-term investments (a new concept, `interest_income`; three-year median
  rate, or the 3-month Treasury bill yield where untagged), holds other
  non-operating income at its three-year share of revenue behind a switch
  (`other=0` in the address), and buys back shares at the three-year share of
  net income from `mart.capital_allocation`, less the stock pay already
  charged and at most the cash there is, which lowers equity and the share
  count at a projected price. Earnings per share and the DCF value per share
  are projected; the free cash flow and today's value do not move. Interest
  reads opening balances, so nothing is circular. Apple's FY2027 and
  Coca-Cola's FY2026 are worked by hand in tests/test_projection.py, all 55
  companies with a default DCF balance within $1, the workbook has the new
  rows as formulas equal to Python within 1e-9, and the view trace works the
  three rates out again from the raw 10-K values.
- After 1.0.0 (issue #185, README "Next steps" item 1), partly done: a
  scheduled run with real downloads. `scripts/airflow_run.py` reads the times
  of every try from Airflow's metadata database into
  `results/airflow_run.json`. The daily run took 93.4 s with 114 requests. The
  weekly run was refused by the SEC (HTTP 403, rate threshold) on all three
  tries, so **timing the weekly run stays open**. Preparing it showed the
  weekly fetch asking for every filed document again; it now asks for 587
  documents instead of 5,055, counted on the stored responses.
- After 1.0.0 (issue #186): how much of a country's revenue change is the
  exchange rate. The Treasury Reporting Rates of Exchange (Fiscal Data API) are
  fetched with the market data into `fx/rates_of_exchange.csv`.
  `mart.fiscal_year_rates` averages the five quarter ends that bound each
  fiscal year and `mart.currency_effects` splits each single-country change into
  a currency and a local effect, under 25 schema tests (470 in all); a written
  map gives the currency, and every other part has a reason. 617 changes of 29
  companies are split. The Segments card shows them on the geography split.
  Eli Lilly's and AMD's Japan are worked by hand in
  tests/test_currency_effects.py, the `currency` family recomputes 18,947
  values and the view trace covers the chart, hover and table. Left out: daily or
  monthly average rates (the source is quarterly) and the companies' own
  constant-currency figures (not tagged in XBRL).
- After 1.0.0 (issue #187): a costed test of an indicator rule on past prices.
  `rules_backtest.py` runs one of four rules built from the chart's indicators
  on any stored symbol: signal at the close, fill at the next open, a cost per
  side, dividends on the ex-date, long or in cash. The size comes from a stop at a
  multiple of the 14-day ATR; a daily loss limit refuses entries and a drawdown
  limit ends the run, both in the code that decides and fills. The section
  under the price chart shows equity and drawdown beside buy and hold on total
  return and every simulated trade. Ten days are worked by hand in
  `tests/test_rules_backtest.py`, 416 of 416 ledgers add up to the change in
  equity, and the view trace replays the default rule for the 100 companies
  with a second simulation. Left out then, done in issue #188: a holdout
  period, a stress test at twice the cost and a correction for having tried many
  rules.
- After 1.0.0 (issue #188): a chance test beside the rule test. `holdout.py`
  seals the last 25% of every price history until a rule is locked and records
  each opening, so a second look is labelled as no longer unseen. `chance.py` places
  the rule's Sharpe ratio among 1,000 random rules with about its trades and
  closes held, and among 1,000 shuffled orders of the same days, because the random
  rules alone passed the RSI rule too often on prices without a pattern; it
  adds the deflated Sharpe ratio for the settings tried and repeats all of it at
  twice the cost. Of 416 runs (four rules, 104 symbols) 7 pass the 5% test, 0
  after the correction for 416 tests, and 8 and 0 at twice the cost.
- After 1.0.0 (issue #189): the Ask tab ranks passages by BM25 with a boost for
  the section a question points to and quotes a sentence with a figure when
  asked for one. The ranking was chosen among 16 on 30 hand-labelled questions
  (21 right against 7 for TF-IDF) and then scored on 30 held back about other
  companies: 19 against 10. Merging neighbouring passages did not help and is
  left out. The ten original passage questions go from 5 to 6, and all 88
  advice and forecast questions are refused (76 before). Still open: 11 of the
  30 held-back questions, and new questions for the next change.
- After 1.0.0 (issue #199): "Test this screen" on the Screener tab. Companies
  are ranked at each month end since 2017 by the P/E, EV/EBIT or EV/revenue
  known that day, held in thirds from the next trading day and compared after
  costs (three dbt marts, 30 schema tests, `screen_backtest.py`). The gap
  between the cheapest and most expensive third cannot be told apart from zero
  on any of the nine combinations (t-statistics from -1.03 to 1.33). Still open:
  the 100 companies are today's large ones; a list of the large companies of
  each past year, with those since delisted, would remove the bias the notice
  warns of, but no free source used here has their prices.
- After 1.0.0 (issue #201): a rule written in plain English, and a bounded loop
  that questions and changes it. `rule_text.py` reads a sentence with a written
  grammar and refuses by word; `rule_loop.py` asks five checks of each version,
  changes the one condition or the stop tied to the first failure from a fixed
  table and stops after three rewrites. Every version is a setting tried, the
  holdout stays sealed, and the rule log keeps each idea with what ended it. On
  prices without a pattern 1 of 1,000 ideas survives, with a planted trend 18 of
  100. Still open: the same sentence tried on several symbols with that counted
  too. (The weekly report of surviving and dropped ideas is issue #214, below.)

- After 1.0.0 (issue #209): the macro layer. Exchange rates, 3-month and 10-year
  rates, real GDP growth and inflation of the ten G10 currencies at every month
  end since January 2015, each as it was known that day (FRED vintage dates,
  else a stated lag), in two dbt staging views and two marts under 35 schema
  tests (535 in all), and a Countries block in the Rates section. Inflation comes
  from the OECD's own API where FRED's copies stopped. Still open: a current UK
  3-month rate and 2-year yields outside the United States have no free source
  here; the currency score that will read this table is not built.
- After 1.0.0 (issue #214): the weekly research report. `weekly_inputs.py` gives
  the price, fundamentals and macro readers a locked database each, cut at the
  week's Sunday and at the sealed prices; `weekly_report.py` writes their
  sentences, the skeptic's objections and the week's ideas, and refuses a report
  whose figures are not in the cited sources; the page is at `/weekly/<week>`.
  Two weeks are stored: 2024-W18 (41 filings, seven objections) and 2026-W53 (three
  ideas, all dropped). Still open: the currency score and the fund holdings as
  further readers, and a week that has both open prices and ideas, which needs
  the holdout of a symbol to be opened first.
- After 1.0.0 (issue #221): a Crypto tab for BTCUSDT and ETHUSDT. The price chart
  a stock has, and from CoinGecko, with the reader's own key, supply, market
  value, fully diluted value, share issued and dilution in the dbt mart
  `crypto_supply`, and Binance's close against CoinGecko's price of the same
  midnight in `crypto_price_check` (24 more schema tests, 559 in all). The data may
  not be passed on, so it stays in `data/local`, out of git. Still open: the
  files are not encrypted, which CoinGecko's terms ask for, and commit 0da3564
  still holds the four files added by mistake; removing them rewrites history.

## Design changes

If a part of docs/DESIGN.md proves impossible or off the point it is changed there, with the reason, in the pull request that finds it.

- After 1.0.0: the Community tab (local accounts, sessions, discussion threads and the waitlist with invite codes, step 16) is removed. The problem this project answers is tracing where a number came from, for one analyst working on their own machine; the project has no real users to sign up, and accounts and posts added a password store, session cookies and a moderation model that none of the research features use. `community.py`, its tests, its screenshot script and the `data/community.sqlite` file it created are gone; `.gitignore` still lists that file so an old copy with password hashes is never committed.
- After 1.0.0: the Graph tab (the research memory drawn in 2D or 3D, the grow playback and the guided tour, step 13) is removed with `graph_view.py`, `assets/graph_view.js`, the vendored 3d-force-graph build (1.68 MB of JavaScript with three.js inside) and the GIF script. Watching nodes appear in filing-date order does not tell a reader where a figure came from; the facts the drawing showed stay where they are read: each figure's tag and accession number in the Company view, each peer link's reason under the nearest peers, and the memory's links in the Memory tab. The memory graph itself (`memory.build_graph`) stayed until the Memory tab was removed (below).
- After 1.0.0: the Memory tab (similar past cases with their 3, 6 and 12-month returns, average, win rate and base rate, and the notes, saved answers and saved analyses linked in one graph, step 12) is removed with `cases.py`, `memory.py`, the "Save answer to memory" button and the `data/memory.sqlite` file. A win rate shown next to a ticker reads as a trading signal whatever the warning says; the company-year rates rested on 8 to 10 cases of five companies in one rising market, and the walk-forward check over 371 monthly searches found the similar cases' sign right less often than the base rate (215 against 225), so the feature had no measured value and invited misuse. The README was cut to the pipeline, the figures' sources and the measured results at the same time. `.gitignore` still lists `data/memory.sqlite` so an old copy of someone's notes is never committed.
- After 1.0.0 (issue #187): the "Test this rule" section (`rules_backtest.py`) is within scope although the Memory tab was removed. The chart already draws the indicators, and a reader who sees a line crossed is left to guess whether acting on it would have paid; a test with costs, next to buy and hold on total return, answers that with a figure that can be checked trade by trade, and the answer is mostly that it did not (the default rule ended above buy and hold on 5 of 104 symbols). It differs from what was removed in what it claims: the Memory tab averaged what followed 8 to 10 "similar" moments and headed it with a win rate, while this replays one stated rule on one price series and shows every trade, every cost and the sum. To keep it that way, the section shows no hit rate (neither as a headline nor in the table), does not say what the rule reads at the last stored close, ranks no rules or symbols, connects to no broker and places no order; `tests/test_rules_backtest.py` checks the wording and that nothing is decided at the last close. The notice above the controls says it is a simulation for study and not advice.
- After 1.0.0 (issue #199): "Test this screen" (`screen_backtest.py`) is within scope although the app shows no signals. A screener that sorts on P/E implies that the order matters, and whether it has is the first question an analyst asks; the month-end multiples as they were known are already stored, so the answer can be checked company by company. It differs from the removed Memory tab: it holds every ranked company in one of three groups instead of picking similar moments, shows the difference with its t-statistic, and says when that cannot be told apart from zero, which is the case on all nine combinations. Its main weakness, that the 100 companies were chosen in 2026, stands above the chart and not in a footnote. To keep it from reading as advice, no multiple is ranked as the best one, and a holding that is still running is left out, so there is no current buy list; `tests/test_screen_backtest.py` checks the wording and the dates.
- After 1.0.0 (issue #201): a rule of the reader's own (`rule_text.py`, `rule_loop.py`) is within scope because four fixed rules cannot state the idea a reader has, and a reader with a spreadsheet would adjust it until it looked good. The loop exists to make that hard: one change at a time from a table written beforehand, three at most (the rule log's table refuses a fifth version), and each version paid for in the deflated Sharpe ratio. Price targets are refused because a dollar level is fitted to the chart it was read from. A language model may suggest a sentence and nothing else: it does not choose the change, judge a result or write code, so the same sentence always gives the same answer. As for the other rules there is no hit rate, no reading of today's prices, no broker and no order; `tests/test_rule_loop.py` checks the wording.
- After 1.0.0 (issue #214): the weekly report (`weekly_report.py`) is within scope because testing ideas one at a time hides how many were tried, and the rule log was the only place that knew. It keeps the lines drawn above: no hit rate, no current signal, no wording that tells a reader to trade (a test reads every stored page for it), and dropped ideas take the same space as surviving ones. The rule log's own sentences start with the two trading verbs, so the report writes "enter" and "leave" instead. The readers are rules and not language models: a model asked to read a filing beside a price chart would let one colour the other, and its answer could not be built again to the byte.
- After 1.0.0 (issue #221): the Crypto tab (`coingecko.py`, `views/crypto.py`) is within scope because the two pairs were already stored and charted in the watchlist with nowhere to open them, and the one question company analysis does ask of a coin, how much there is and how much more can be issued, is dilution. It values nothing: a coin has no cash flow to discount, so there is no DCF, no target and no signal. It is the first data the repository cannot hold, so the tab has to be useful without it, and a clone shows the chart and says how to get the rest.
