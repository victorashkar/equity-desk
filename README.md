# equity-desk

[![CI](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/victorashkar/equity-desk/actions/workflows/ci.yml)

A local equity research tool built on public data: SEC EDGAR XBRL facts, public daily prices and US Treasury yields.
Every figure it shows keeps its XBRL tag, accession number, source URL and retrieval date, and a figure the
filings do not contain is shown as "not available", never estimated.

What it does:

- **Revenue by segment**: the Company view opens with what the company sells and where: revenue by business segment, product or service, or geography for every fiscal year since 2016, read from each 10-K's own XBRL file since 2019 (the SEC company facts drop every part), drawn as stacked bars with consolidated revenue as a diamond and the gap as a line when the parts do not add up, each part's share, growth, XBRL tag and accession in the hover and a table, and the reason when the parts differ from revenue by more than 0.5% (eliminations, corporate items, an axis that is not exhaustive, parts above revenue).
- **Screener and Company view**: statements, ratios with their formulas and a trailing twelve-month (TTM) column from the 10-Qs, a DuPont card that splits ROE into net margin, asset turnover and leverage (and the net margin into tax burden, interest burden and operating margin) over the stored years and names the part that moved it most by log change, with negative-equity years flagged, an earnings quality card (the nine Piotroski F-score signals with their 10-K figures and the score out of the signals available, the Altman Z-score for manufacturers or Z'' for other companies with each term and its zone, none for banks and insurers with the reason, Sloan's balance-sheet and cash-flow accrual ratios, and Beneish's eight M-score indices with their 10-K figures, the two furthest from 1 highlighted, and the score against its -1.78 cut-off, none for banks and insurers), a capital allocation card (each fiscal year's operating cash flow split into capex, acquisitions, dividends, buybacks, net debt repaid, the change in cash and a residual so the bars add up to the cash flow statement, uses above zero and sources below, the ten-year totals as shares of operating cash flow, and dividend, buyback and shareholder yield over time on the fiscal year-end market value), a return on capital card (ROIC on average invested capital against the WACC the DCF would have used at each fiscal year end, from the Treasury yield, beta, close and share count dated on or before it, the gap shaded green where ROIC is above and red where it is below, and economic profit, (ROIC - WACC) x invested capital, for every year), trend charts with a revenue to free cash flow bridge, the income statement for the same year drawn as a flow from revenue to net income (a Sankey diagram whose boxes are the stored lines with their tags and accessions, one derived 'other' box per step so the flows add up, an untagged line folded into it and named, a gain or tax benefit drawn as an inflow, a bank's revenue as net interest income plus noninterest income with the provision as its own flow, and the reason instead of a chart when the lines do not add up within $1m or a total is a loss) and a quarter mode (each fiscal quarter since 2021 with the derived fourth quarter hatched, and a heat strip of growth on the same quarter a year earlier, kept in the address as `?ticker=KO&trends=q`), a screener (with F-score, Z-score, M-score, accrual ratio and shareholder yield columns and filters) on the latest fiscal year, the TTM (with TTM growth) or calendar 2025 (every company's four fiscal quarters whose last one ends within 46 days of 31 December, so all are compared on the same twelve months) and, above its table, a scatter of the filtered companies on any two of its metrics by SIC division (division medians, a log scale for multiples, a missing value counted under the chart, never drawn at zero), a price chart with indicators, the five nearest peers (each with the reason), and a DCF at the weighted average cost of capital with explained sliders, a waterfall from the default value to the value at the user's sliders that splits the change among the moved assumptions by Shapley values (the average of each one's effect over every order of moving them, so the bars add up whatever the order; the residual income card has the same), a sensitivity grid, a football field against peer multiples and the traded price, a check of the terminal value against an exit multiple (the EV/EBITDA and EV/EBIT the perpetuity growth value implies at the end of year five, a terminal value at the five nearest peers' median EV/EBITDA with the terminal growth it implies, a sentence when the two are more than 20% apart and a WACC by exit multiple grid), a credit section (interest coverage, EBIT / interest expense, by fiscal year against the bands of a published coverage-to-rating table, the synthetic rating and default spread it implies, the cost of debt that gives, 10-year Treasury + spread, beside the default from interest over average debt with a sentence when they differ by more than a point, net debt / EBITDA and debt / capital, and a switch that puts the synthetic rate in the WACC), a growth check (the return on new capital the sliders imply, revenue growth over the share of after-tax operating profit reinvested, beside the company's median and latest ROIC, with a warning when it is more than twice or less than half the median), bear, base and bull scenarios from the company's own years, a tornado of each assumption's effect, a Monte Carlo of the value (10,000 runs from a fixed seed with revenue growth, operating margin, reinvestment rate, WACC and terminal growth drawn from triangles running between the bear and bull scenarios, the tornado's steps and the grid's edges, most likely at the slider, growth and margin rank-correlated 0.5 through a Gaussian copula and a draw with terminal growth not below the WACC drawn again and counted; a histogram and cumulative curve of value per share with the close, the base case and the 10th, 50th and 90th percentiles marked, the share of runs above the close and each input's rank correlation with the value), a reverse DCF (the five-year revenue growth and the operating margin at which the value equals the close, beside the company's own last three years), a valuation history card (P/E, EV/EBIT and EV/revenue at every month end of the ten stored years from only the 10-K and 10-Q figures filed by that day, against the company's own median and interquartile band, the latest value's percentile in its own history) and, under the DCF, the three statements projected year by year from its assumptions, which must balance
  (finance filers get a residual income value on book equity instead, and banks a net interest margin from 2019 to 2025 on the average interest-earning assets read from their 10-Ks' average balance tables); next to each ratio a strip chart places the company among its SIC division (every company a dot, the median marked) with its percentile, and the screener filters on that percentile; the DCF card lists each line from enterprise value to equity value (debt, operating leases, preferred stock, minority interests, cash and short-term investments) with its tag and accession, and can discount at mid-year; revised figures are marked with their filing history, and a Revisions tab ranks the largest.
- **Download model**: a button on the DCF card (and on the residual income card) writes the valuation at the chosen slider positions to an Excel workbook: an Inputs sheet with every assumption and filed starting figure, its tag, accession and explanation (and the coverage-to-rating table with the coverage, rating and spread as LOOKUP formulas), and Projection, DCF, Sensitivity and Sources sheets in which every other number is a formula, so a reader can change an input and follow the calculation.
- **Printable summary**: a link in the Company view opens `/summary/<TICKER>`, one page that prints on a single A4 or Letter sheet: the SEC business line (SIC code and division), five fiscal years of revenue, margins and free cash flow, the key ratios with their percentile and median in the SIC division, the DCF at its default assumptions with the bear, base and bull values (residual income for a finance filer), the football field, and the filings, retrieval dates and data age behind it. On paper it takes the light theme's colours, hides its controls and never splits a card; its two charts are inline SVG, so they print as vectors. A missing figure prints "not available". `python scripts/print_summaries.py` prints all 100 to PDF in headless Chrome: one page each on A4 and on Letter ([results/summary_print.json](results/summary_print.json)).
- **Compare**: two to four companies side by side: latest fiscal-year, TTM and calendar 2025 ratios with formulas (and the latest fiscal year's shareholder yield), best and worst marked (a missing figure is "not available" and never ranked), revenue indexed to the first common year, margin and return small multiples on shared axes and each default DCF against its close; the selection is in the address (`/?compare=KO,PM`).
- **Library and Ask**: the latest 10-K and 10-Q of each company, split into items and passages and searchable. The Ask tab answers only from the stored figures and passages; every sentence cites its source, an answer whose numbers are not in the cited sources is rejected, and questions about guidance, forecasts or advice get a fixed refusal. It works without any AI model and can use a local Ollama model if one is installed.
- **Company search in the navbar** on every tab: press `/`, type a ticker, part of a name or an SEC business line ("coca", "bank"), move with the arrow keys and press Enter. Up to eight matches with ticker, name, SIC division and latest close, ranked by a tested score (exact ticker, then ticker prefix, then name, then business line) over the 100 stored companies with no network call; the company goes into the address, so Back returns to the previous one.
- **Watchlists with a risk card**: stocks, ETFs and crypto in one list, with the 1-day, 1-month and 1-year change, the total return and a sparkline, and under them, computed in SQL over the stored daily closes with dividends reinvested: annualised volatility of daily log returns (x sqrt(252) for stocks and ETFs, x sqrt(365) for crypto), the maximum drawdown with its peak, trough and recovery dates (a running MAX window), the 1-year beta to SPY, and a correlation heatmap of daily returns on the dates both series trade (a crypto pair's weekend dropped for the pair, the count of shared days shown). A figure with fewer than 60 returns reads "not available" with the count. Over the year to 23 December 2026: Coca-Cola 19.0% volatility against Bitcoin's 49.3%, SPY and QQQ correlated at 0.94 over 249 shared days. Descriptive statistics of past prices, not signals. Also **a Learn tab** with six short lessons worked on stored figures, and a dark/light theme that follows the system's light or dark setting on a first visit, set before the first paint, until the switch is used.
- **Keyboard and screen reader**: a "Show data" toggle under every chart (price, indicators, DuPont parts, trends by year and by quarter, waterfall, income flow, the DCF and residual income waterfalls, valuation history, football field, exit multiple grid, tornado, Monte Carlo distribution and contributions, 3D surface, projection, Compare, Screener scatter, the watchlist's correlation heatmap and drawdown) opens the plotted numbers as a table with units and sources, checked by a test against the chart's traces value for value; a skip link, a focus ring in its own colour, a label on every slider, filter and dropdown, and a spoken line when a slider move changes the DCF. Vendored axe-core checks every tab in both themes in CI.

The ratios, the DuPont parts of ROE, the quality scores, the working capital cycle, the capital allocation split and shareholder yield, the credit measures and synthetic rating, ROIC against the WACC and economic profit, multiples, trailing twelve-month (TTM) and calendar-year figures, table ages, revision history, each ratio's percentile within its industry, each company's multiples at every month end, the daily total return index and revenue by segment reconciled to consolidated revenue are dbt-duckdb models in [src/equity_desk/dbt](src/equity_desk/dbt) (eleven staging views and twenty-one marts: `fundamentals_wide`, `ratios`, `valuation_snapshot`, `freshness`, `revisions`, `fundamentals_quarterly`, `ttm`, `ratios_ttm`, `ttm_growth`, `ratio_percentiles`, `multiples_history`, `fundamentals_calendar`, `ratios_calendar`, `ratios_dupont`, `quality_scores`, `working_capital`, `capital_allocation`, `credit_metrics`, `economic_profit`, `total_return_index`, `segment_revenue`), formulas stored as text, checked by 402 dbt schema tests (unique keys, not null, relationships, margin and bank ratio ranges, stock-based compensation never negative, one figure per bank and year read from the average balance tables or an Exhibit 13 balance sheet, each year from 2019 and printed by the 10-K it was read from, change = latest - first on revisions, one row per fiscal quarter, TTM only over four contiguous quarters and TTM growth over eight, a calendar year only from the four contiguous quarters whose last one ends within 46 days of 31 December, checked both ways, the DuPont parts multiplying back to the ROE of `ratios` within 1e-9 and the five-step product to the three-step one, the F-score equal to the sum of its signals and its count to the signals present, the Z-score's variant following the SIC code and its zone Altman's cut-offs, the M-score equal to Beneish's coefficients times its eight indices plus the constant within 1e-9 and none for finance filers, days sales, inventory and payables outstanding from 0 to 1,000 and the cash conversion cycle from -365 to 1,000, the capital allocation bars summing to operating cash flow within $1 in every row and none for banks, brokers and exchanges, shareholder yield equal to its three parts on the nearest month-end market value, every interest coverage inside its rating band and none for finance filers, no WACC input (Treasury yield, close, share count, beta) dated after the fiscal year end and economic profit equal to (ROIC - WACC) x average invested capital, percentiles from 0 to 1 and the count of companies ranked, on the month-end multiples one row per company and month, nothing filed after the month end used and nothing filed by then skipped, every dividend's ex-date a stored trading day, every amount positive and a day without a dividend giving the price return, and each year's segment, product or geography parts from one 10-K, the latest that prints the year, adding up to within 0.5% of revenue or naming the reason). Each refresh and Airflow run runs them after building the marts (the `schema_tests` step) and stops on a failed test. Two Apache Airflow DAGs keep the data current: weekly for SEC fundamentals and filing text, daily for prices and Treasury yields.

An evaluation suite checks every stored figure (yearly and quarterly), ratio (TTM and calendar year too), valuation input and daily price, and the accounting identities where tagged, against the original SEC and Yahoo files, renders the Company view of all 100 companies and traces each of its 870,628 printed figures to its source (1,779,444 checks), and scores the assistant on 540 questions. The scores are frozen in [results/eval_scores.json](results/eval_scores.json); `python -m equity_desk.evaluation --check` exits 1 if any score or count is below that file, and the "Evaluation suite" step of [.github/workflows/ci.yml](.github/workflows/ci.yml) runs it on every push and pull request.

Research and education only. Not investment advice. The app does not forecast prices, does not say what happened after "similar" past moments, and does not trade.

How each number is built, without code, is in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). [docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) works Coca-Cola's FY2025 10-K by hand, from the filed figures to the ratios, multiples, WACC and DCF value ($58.35 a share, stock-based compensation counted once, as a cost inside operating income), each step checked by a test against the SEC file and code.

## Problem

A student or junior analyst researching a company usually moves between a screener, a spreadsheet DCF, a chart site and the filings themselves, and none of them says where a number came from. A screener shows a margin or a P/E without the filing, the tag or the formula behind it. Reading the raw SEC data instead is harder than it looks:

- Companies change tags. 41 of the 100 companies here file revenue under more than one
  XBRL tag over the years, so reading one fixed tag makes revenue stop in mid-history.
- Past figures change. Each 10-K repeats earlier years, and 2,002 of 30,482 reported figures (6.6%) differ between the first filing and the latest, through stock splits, restatements and corrected errors.
- Lines are missing. On the latest fiscal year only 83.3% of 25 core concepts are reported
  or derivable, and only 4 of 100 companies have all 25; a gap filled with zero looks like
  a real figure.

This project answers that with one local tool where every figure keeps its tag, accession
number and retrieval date, a missing figure reads "not available", and every ratio,
valuation input and assistant answer is checked against the original SEC files.

## Approach

One rule for each of the three problems, then a check that goes back to the SEC files
rather than to the app's own output.

- Tag changes: a dictionary maps 44 concepts to 96 us-gaap tags in priority order (revenue
  alone has 6). For each fiscal year the first tag with a value wins and is shown as the
  figure's source, so revenue continues when a company switches tags.
- Revised figures: only full-year 10-K facts are used, and when a later 10-K reports a
  different value for a year, the latest filing wins. The earlier value is kept in the
  history table and the `revisions` mart.
- Recent quarters: 10-Q figures for 16 concepts since 2021 follow the same two rules; Q4 is
  the year minus three 10-Qs (derived); a TTM figure needs four contiguous quarters and
  TTM growth eight, otherwise "not available", never three quarters or the fiscal year.
- Missing lines: 6 concepts (total liabilities, SG&A, short-term debt, the provision for
  credit losses, operating lease liabilities, net debt issued) may be derived by a stated
  accounting rule and are marked as derived. A bank's provision is its tagged total or else
  the sum of its tagged parts (loans, lending commitments, securities, other assets),
  checked against twelve filers' FY2025 10-Ks.
  Anything else untagged stays empty: a ratio with an empty input is empty, and the
  screener shows it as "not available" and sorts it last instead of treating it as zero.
- Formulas in the open: ratios and multiples are SQL (dbt models) that store their formula
  text next to each value, so the app can show how a figure was built.
- Independent checks: the evaluation suite rereads the raw 10-K rows and traces all 32,564
  stored facts, rebuilds every provision for credit losses from its raw parts, traces each average interest-earning assets figure to its 10-K passage, recomputes all 15,984 ratios and 4,909 DCF and market-multiple inputs (every bridge line among them) from them in
  separate Python, and traces all 248,999 stored daily price rows and 41 split events to the raw
  Yahoo files. Every assistant sentence must cite a stored figure or passage, and an answer
  with a number missing from its sources is rejected.

Deliberately left out: price forecasts, buy or sell signals and anything that needs an
account or a cloud service. The app runs on one machine from local DuckDB and SQLite
files, and a local AI model is optional.

## What is stored for how many companies

Fundamentals come from SEC filings and ten years of daily prices from Yahoo for all 100 companies.

| Data or view | Companies or symbols covered |
|---|---|
| XBRL fundamentals: statements, ratios, screener growth, margin, return and leverage columns, peers | 100 of 100 companies |
| Quarterly (10-Q) figures since 2021, TTM ratios and TTM growth | 100 companies (13 later 10-Qs of 7 read from their own XBRL files); latest TTM revenue and its growth for 99 (Bank of New York Mellon's 10-Qs use no dictionary revenue tag), operating income growth for 71, net income growth for 96 |
| Earlier 10-Ks (fiscal 2019 to 2022) of the ten banks with an average balance table, read only for the net interest margin | 10 banks in `data/library/earlier` (40 filings, 48 documents with Wells Fargo's and BNY's Exhibit 13, 45,994 passages; not searched); net interest margin stored for every year 2019 to 2025 of all ten (70 bank-years) |
| Filing text (latest 10-K and 10-Q) in the Library and Ask tabs | 100 of 100 companies in `data/library` (200 filings, 100,206 passages; for 4 of the 10-Ks also the Exhibit 13 annual report); the fast extract `data/extract/filings` holds the 5 hand-checked ones (10 filings, 3,708 passages) |
| Revenue by segment, product or service and geography (each 10-K's own XBRL file since 2019, 778 10-Ks) | 100 of 100 companies have at least one split. Business segments: 87 (none tagged for ABBV, AMGN, ANET, BAC, BLK, BX, CME, CRM, CRWD, PANW, PGR, RCL, V). Products or services: 76 (none for ABNB, AMD, AXP, BAC, C, DUK, GOOGL, GS, JNJ, JPM, MCD, MCK, MRK, MRSH, MS, NET, PG, PLD, PLTR, PWR, SPG, TJX, TXN, WMT). Geography: 76 (none for BRK-B, BX, CEG, CME, COF, CSX, CVNA, CVS, DUK, HCA, ICE, MCD, NEE, PGR, PLTR, RCL, SCHW, SO, SPG, TJX, TMUS, UNH, VZ, WFC). "None" means no stored 10-K has a full-year revenue fact on that axis that the rules in `segments.py` read (an axis combined with another, such as product within segment, is not read). |
| Daily prices | 104 symbols: all 100 companies (ten years from December 2016, nine listed later starting later; 41 split events), 2 ETFs (QQQ, SPY), 2 crypto pairs (BTCUSDT, ETHUSDT) |
| Cash dividends (ex-date, amount per share on the closes' split basis) and the daily total return index | 3,149 dividends of 85 of the 102 stocks and ETFs (the other 17 paid none in the stored years); the index for all 104 series, 250,997 days |
| Price chart, valuation snapshot, the close in the DCF and the football field's 52-week range | 100 of 100 companies |
| Screener P/E, EV/EBIT and FCF yield, latest fiscal year (TTM) | 97 (99), 59 (58) and 87 (83) companies (97 (84), 52 (50) and 75 (71) before the share classes of 15 companies were added up; 5, 4 and 5 with prices for five); the rest lack diluted EPS, operating income, cash flow or a debt line, and read "not available" |
| WACC beta regressed on 60 monthly returns on SPY | 99 companies; Constellation Energy, listed in January 2022, has 59 and gets beta 1 |
| DCF value per share with every default from the filings and prices | 55 of 100 companies with every default; the others once the missing assumptions are set |
| Earnings quality, latest fiscal year: Piotroski F-score | 100 of 100 companies: 45 on all nine signals, 55 on fewer (34 on 8, 14 on 7, 6 on 6, 1 on 5; gross margin, the current ratio or long-term debt not tagged), the count always printed |
| Earnings quality, latest fiscal year: Altman Z-score and Sloan accruals | Z for 19 of 25 manufacturers, Z'' for 47 of 51 other companies (the 10 others tag no operating income), none for the 24 finance, insurance and real-estate filers; zones: 35 safe, 18 grey, 13 distress; cash-flow accrual ratio for 99, balance-sheet accrual ratio for 55 |
| Earnings quality, latest fiscal year: Beneish M-score | 27 of the 76 non-finance companies (the others miss an index: gross margin for 25, depreciation or net PP&E for 20, SG&A for 19, among others), 3 above the -1.78 cut-off (Lowe's, Micron, NVIDIA); none for the 24 finance, insurance and real-estate filers |
| Valuation backtest | 59 companies, 356 cases (the other 41 lack a line the default DCF needs in every year, such as operating income); 152 with a beta regressed on the 60 monthly returns before the filing |

## Screenshots

Headless Chrome captures of the app on the committed files by `python scripts/capture_views.py`, `capture_compare.py`, `capture_football.py`, `capture_terminal.py`, `capture_attribution.py`, `capture_tornado.py`, `capture_simulation.py`, `capture_revisions.py`, `capture_calendar.py`, `capture_ttm.py`, `capture_trends.py`, `capture_trends_quarters.py`, `capture_dupont.py`, `capture_residual.py`, `capture_percentiles.py`, `capture_history.py`, `capture_rates.py`, `capture_search.py` and `layout_check.py --shots`, with the 97,203 passages of the 200 filings in `data/library` (taken before the four Exhibit 13 documents were added; the library now holds 100,206); colours come from `assets/tokens.css`.
The DCF, compare, football field and tornado captures were taken before the stock pay switch was added (issue #103) and show ten sliders. Their values are today's defaults all the same: Coca-Cola's stock pay is counted once inside its operating margin, so its base DCF is $58.35, its grid runs $35.09 to $148.60, its scenarios are $30.83, $58.69 and $81.54 and beta tops the tornado ($82.33 to $44.43), as captured. Between issues #103 and #113 the switch counted stock pay twice for Coca-Cola and gave $56.28.

![Company view, dark theme: Apple's income statement and ratios for FY2024 to FY2026 with an explain link on every line, the daily price chart with the 50-day average, RSI and MACD panels, the valuation snapshot at the $342.01 close of 2026-12-21, recent filings and the five nearest peers](docs/screenshots/company-dark.png)

| View | What the capture shows | Dark | Light |
|---|---|---|---|
| Company | Apple's statements and ratios, price chart with indicators, valuation snapshot, nearest peers | [company-dark.png](docs/screenshots/company-dark.png) | [company-light.png](docs/screenshots/company-light.png) |
| Screener | All 100 companies on the latest fiscal year with no filter set, first page of 25 rows (the two growth columns marked TTM, CY read "not available") | [screener-dark.png](docs/screenshots/screener-dark.png) | [screener-light.png](docs/screenshots/screener-light.png) |
| Watchlist | AAPL, MSFT, KO, SPY, QQQ, BTCUSDT and ETHUSDT with 1-day, 1-month and 1-year change and the 1-month and 1-year total return beside them (KO +32.43% price, +35.77% total over the year); under it the risk card at 375 and 1280 px: KO, JPM, SPY, QQQ, BTCUSDT and ETHUSDT over the year to 23 December 2026: volatility from 15.9% (SPY) to 61.9% (ETHUSDT), maximum drawdowns from -7.9% (KO, 27 February to 22 April, recovered 18 May) to -60.4% (ETHUSDT, not recovered), beta to SPY from -0.19 (KO) to 1.80 (ETHUSDT); the correlation heatmap with the KO and SPY cell hovered (-0.16 on 249 shared days), the pairs sorted from QQQ and SPY (+0.94) down, and KO's drawdown with its worst stretch shaded | [watchlist-dark.png](docs/screenshots/watchlist-dark.png), risk card [375](docs/watchlist-risk-dark-375.png), [1280](docs/watchlist-risk-dark-1280.png) | [watchlist-light.png](docs/screenshots/watchlist-light.png), risk card [375](docs/watchlist-risk-light-375.png), [1280](docs/watchlist-risk-light-1280.png) |
| Library | The search "talc litigation": the 10 best of 97,203 passages, each with its filing, item and accession number | [library-dark.png](docs/screenshots/library-dark.png) | [library-light.png](docs/screenshots/library-light.png) |
| Ask | "Compare the operating margin of Microsoft and Coca-Cola": two cited sentences (46.8% and 28.7%) and the passed source check | [ask-dark.png](docs/screenshots/ask-dark.png) | [ask-light.png](docs/screenshots/ask-light.png) |
| Learn | The ROE against ROIC lesson worked on Apple's fiscal 2026 10-K, 3 of 3 checks matching the app | [learn-dark.png](docs/screenshots/learn-dark.png) | [learn-light.png](docs/screenshots/learn-light.png) |
| Company and Screener on a 375 px phone | Apple's statements with two fiscal years in view and the rest scrolling sideways; the screener's filters stacked above its table, the ticker column held | [company-phone-dark.png](docs/screenshots/company-phone-dark.png), [screener-phone-dark.png](docs/screenshots/screener-phone-dark.png) | [company-phone-light.png](docs/screenshots/company-phone-light.png), [screener-phone-light.png](docs/screenshots/screener-phone-light.png) |
| Company view at 375 and 1280 px | Coca-Cola from the section menu: at 375 px the DCF link pressed, the menu stuck at the top with DCF marked and the sliders at touch size (44 px tracks, 24 px handles); at 1280 px the DuPont link pressed, the DuPont and quality cards side by side in the two-column grid, the quality table scrolling inside its card | [company-375-dark.png](docs/screenshots/company-375-dark.png), [company-1280-dark.png](docs/screenshots/company-1280-dark.png) | [company-375-light.png](docs/screenshots/company-375-light.png), [company-1280-light.png](docs/screenshots/company-1280-light.png) |
| Compare | Coca-Cola, Philip Morris, Merck and J&J from `/?compare=KO,PM,MRK,JNJ`: ratios on FY2025, each TTM and calendar 2025 with the best and worst marked (all four have December years, so their calendar 2025 is FY2025 Q1 to Q4; revenue growth on it: Philip Morris 7.3% best, Merck 1.3% worst) (Merck's and J&J's operating margin, ROIC and interest cover "not available" and unranked; Philip Morris's ROE and debt to equity on negative equity shown but not ranked), revenue indexed to FY2016 = 100 (Merck 163.3, Philip Morris 152.3, J&J 131.0, Coca-Cola 114.5 in FY2025), margins and returns on shared axes, and the default DCF against the close ($58.35 against $92.78 for Coca-Cola, $232.69 against $183.87 for Philip Morris); on a 375 px phone the table becomes one card per company | [compare-dark.png](docs/compare-dark.png), [compare-phone-dark.png](docs/compare-phone-dark.png) | [compare-light.png](docs/compare-light.png), [compare-phone-light.png](docs/compare-phone-light.png) |
| DCF football field and terminal value check | Coca-Cola's value per share by method: DCF across the sensitivity grid ($35.09 to $148.60, base $58.35), the low to high of its five nearest peers' EV/Revenue, EV/EBIT, EV/EBITDA and P/E, the 52-week range and the $92.78 close; the EV/EBIT hover names each peer's multiple, and the table bridges each bar from EV to a share through the net claims, with the operating leases on both sides of EV/EBITDA where tagged (docs/HOW_IT_WORKS.md, sec. 8); under it, coca-Cola's perpetuity growth terminal value ($323,204m at the default sliders, 20.7x year-5 EBITDA and 22.6x EBIT, 85.3% of enterprise value, $58.35 a share) beside one at its peers' median EV/EBITDA (Verizon 7.3x, the only peer with one: $114,460m, implying -3.06% terminal growth, 67.2% of enterprise value, $21.89), the sentence that they differ by more than 20%, and the WACC by exit multiple grid ($16.89 to $27.33) with its data table open; at 375 px the table scrolls inside the card and nothing is wider than the page (docs/HOW_IT_WORKS.md, sec. 8) | [dcf-football-dark.png](docs/dcf-football-dark.png), [dcf-exit-dark-1280.png](docs/dcf-exit-dark-1280.png), [dcf-exit-dark-375.png](docs/dcf-exit-dark-375.png) | [dcf-football-light.png](docs/dcf-football-light.png), [dcf-exit-light-1280.png](docs/dcf-exit-light-1280.png), [dcf-exit-light-375.png](docs/dcf-exit-light-375.png) |
| Beta panel | Coca-Cola's 60 monthly returns (2022-01 to 2026-12) against SPY's with the fitted line and its 95% confidence band, the hover on September 2022 (KO -9.22%, SPY -9.62%), beta 0.24 with standard error 0.128, interval -0.02 to 0.49, intercept 0.65% a month, R-squared 0.057, and the DCF at each end of the interval: cost of equity 4.93% to 7.49%, WACC 4.74% to 7.03%, $92.34 to $41.56 a share against $58.35 at the point; at 375 px the range table scrolls inside the card and nothing is wider than the page (docs/HOW_IT_WORKS.md, sec. 8) | [dcf-beta-dark-1280.png](docs/dcf-beta-dark-1280.png), [dcf-beta-dark-375.png](docs/dcf-beta-dark-375.png) | [dcf-beta-light-1280.png](docs/dcf-beta-light-1280.png), [dcf-beta-light-375.png](docs/dcf-beta-light-375.png) |
| Rates (Treasury curve behind the discount rate) | Apple's DCF card under the WACC lines: the par yield curve from 1 month to 30 years on 2026-12-21, the DCF's date (3-month 4.45%, 2-year 4.86%, 10-year 5.02%, 30-year 5.41%), on 2025-12-19 (one year before falls on a Sunday) and on 2026-11-03, the 10-K's filing date, the 10-year point marked "2026-12-21, current" with its hover; below, the 10-year, 2-year and spread at 120 month ends with the 2022 to 2024 inversion shaded, and the value per share at each month end's 10-year yield with the other defaults held, $342.45 at 0.55% (July 2020) to $144.73 at 5.02% | [rates-dark-1280.png](docs/rates-dark-1280.png), [rates-dark-375.png](docs/rates-dark-375.png) | [rates-light-1280.png](docs/rates-light-1280.png), [rates-light-375.png](docs/rates-light-375.png) |
| What moved the value | Coca-Cola's DCF card after four sliders were moved by the keyboard (revenue growth 3.69% to 5.50%, operating margin 24.91% to 27.50%, beta 0.24 to 0.40, terminal growth 2.50% to 2.00%): the waterfall from the $58.35 default to $51.17 at the sliders, +$5.09, +$6.17, -$11.52 and -$6.91, which add up to the -$7.18 change, with its data table open (docs/HOW_IT_WORKS.md, sec. 8); at 375 px nothing is wider than the page; and JPMorgan's residual income card with ROE 14.07% to 16.00% and the cost of equity 10.23% to 9.25%: $179.34 to $221.76, +$27.21 and +$15.21 | [attribution-dark-1280.png](docs/attribution-dark-1280.png), [attribution-dark-375.png](docs/attribution-dark-375.png), [attribution-ri-dark-1280.png](docs/attribution-ri-dark-1280.png) | [attribution-light-1280.png](docs/attribution-light-1280.png), [attribution-light-375.png](docs/attribution-light-375.png), [attribution-ri-light-1280.png](docs/attribution-ri-light-1280.png) |
| DCF scenarios and tornado | Coca-Cola's bear, base and bull cases from its own FY2016 to FY2025 10-K figures (25th, 50th and 75th percentile of 9 growth rates and 10 margins: $30.83, $58.69 and $81.54 against the $92.78 close) and the tornado of its ten assumptions around the $58.35 base, beta on top (0.04 to 0.44 moves the value from $82.33 to $44.43), with the hover on that bar (docs/WORKED_EXAMPLE.md, steps 10 and 11) | [dcf-tornado-dark.png](docs/dcf-tornado-dark.png) | [dcf-tornado-light.png](docs/dcf-tornado-light.png) |
| DCF Monte Carlo | Coca-Cola's 10,000 runs at the default sliders: 40 bins from $29.85 to $100.18 (the 1st to 99th percentile; the 200 runs beyond counted in every figure) with the cumulative share below, the hover on the tallest bin ($52.71 to $54.47, 5.11% of runs), the 10th, 50th and 90th percentiles $38.75, $54.36 and $76.12, the $58.35 base case at the 60th percentile, 2.1% of runs above the $92.78 close, mean $56.29 (sampling error $0.15), growth and margin drawn at a rank correlation of 0.488 against the 0.5 set, no redraws; revenue growth follows the value most closely (+0.66), then the WACC (-0.51); at 375 px the ranges table scrolls inside the card and nothing is wider than the page (docs/HOW_IT_WORKS.md, sec. 8) | [dcf-simulation-dark-1280.png](docs/dcf-simulation-dark-1280.png), [dcf-simulation-dark-375.png](docs/dcf-simulation-dark-375.png) | [dcf-simulation-light-1280.png](docs/dcf-simulation-light-1280.png), [dcf-simulation-light-375.png](docs/dcf-simulation-light-375.png) |
| Residual income (banks and insurers) | JPMorgan Chase, SIC 6021, gets this card in place of the DCF: the four sliders on their FY2025 defaults (ROE 14.07%, the median of nine years; payout 27.18%; cost of equity 10.23%; fade 20%) with a plain explanation of each, five years of book equity and residual income, $179.34 a share or 1.31x book against the $308.99 close (2.26x), and the cost of equity by ROE grid centred on the base case (docs/WORKED_EXAMPLE.md, step 12) | [residual-income-dark.png](docs/residual-income-dark.png), [residual-income-phone-dark.png](docs/residual-income-phone-dark.png) | [residual-income-light.png](docs/residual-income-light.png), [residual-income-phone-light.png](docs/residual-income-phone-light.png) |
| Trailing twelve months | Coca-Cola's income statement and ratios for FY2023 to FY2025 with a TTM column to 2 Oct 2026 (TTM revenue $51,054m, operating margin 30.0% against 28.7% for FY2025), the table scrolled to it with the line names held; the screener on the TTM of all 100 companies with TTM revenue, operating income and net income growth, windows ending 2026-09-26 to 2026-12-03 | [ttm-company-dark.png](docs/ttm-company-dark.png), [ttm-screener-dark.png](docs/ttm-screener-dark.png) | [ttm-company-light.png](docs/ttm-company-light.png), [ttm-screener-light.png](docs/ttm-screener-light.png) |
| Calendar 2025 | The screener on Calendar 2025 with the period's tooltip open (the 46-day rule), sorted by revenue growth: AppLovin 70.0%, NVIDIA 65.5% (its fiscal 2026, February 2025 to January 2026), Palantir 56.2%; the Period column names the fiscal quarters each company's year sums (Micron FY2025 Q2 to FY2026 Q1), the multiples read "not available" and the scatter's default EV/EBIT axis has nothing to plot | [calendar-screener-dark.png](docs/calendar-screener-dark.png) | [calendar-screener-light.png](docs/calendar-screener-light.png) |
| Revision history | Microsoft's last 10 fiscal years with a "rev" marker on each figure a later 10-K changed; FY2017 net income opened: first filed as $21,204m (2017-08-02), $25,489m since the FY2018 10-K restated it for the revenue standard (+20.2%), the step chart and the three 10-Ks with EDGAR links | [revision-history-dark.png](docs/revision-history-dark.png) | [revision-history-light.png](docs/revision-history-light.png) |
| Trends and bridge | Coca-Cola's revenue, operating income and free cash flow for FY2016 to FY2025 with the TTM to 2 Oct 2026 hatched last ($51,054m revenue), gross, operating and net margin on one axis, and the FY2025 bridge from revenue $47,941m to free cash flow $5,296m (R&D a gap marked "not available"; the dark capture shows the hover of the derived $1,261m step with its tags and accession); the same card on a 375 px phone (docs/HOW_IT_WORKS.md, sec. 3) | [trends-dark.png](docs/trends-dark.png), [trends-phone-dark.png](docs/trends-phone-dark.png) | [trends-light.png](docs/trends-light.png), [trends-phone-light.png](docs/trends-phone-light.png) |
| Income flow | Coca-Cola's FY2025 income statement as a flow: revenue $47,941m into cost of revenue $18,397m and gross profit $29,544m, gross profit into SG&A $14,521m, other operating costs $1,261m (derived; R&D is not tagged and is named as folded in) and operating income $13,762m, operating income into interest $1,654m, income tax $2,861m and net income, with other income of $3,860m (derived) flowing in; the 1280 px captures show the hover of the derived box with its formula, tags and accession; at 375 px the diagram keeps its labels and its box scrolls sideways while the page does not (docs/HOW_IT_WORKS.md, sec. 3) | [1280](docs/income-flow-dark-1280.png), [375](docs/income-flow-dark-375.png) | [1280](docs/income-flow-light-1280.png), [375](docs/income-flow-light-375.png) |
| Segments | Apple split by product or service, FY2017 to FY2026 from its 10-Ks filed since 2019: five product lines stacked per year with consolidated revenue as a diamond, the FY2026 parts adding up to $478,834m, revenue exactly (iPhone $254,098m, 53.1%, up 21.2% on $209,586m); the 1280 px captures show the iPhone bar's hover with its tag and accession, the table the latest year's share and growth; at 375 px the legend sits above the bars and the page does not scroll sideways (docs/HOW_IT_WORKS.md, sec. 2) | [1280](docs/segments-dark-1280.png), [375](docs/segments-dark-375.png) | [1280](docs/segments-light-1280.png), [375](docs/segments-light-375.png) |
| Trends by quarter | Walmart's fiscal quarters FY2022 Q1 to FY2027 Q3 opened from `/?ticker=WMT&trends=q`: each fourth quarter (November to January, the holiday quarter) hatched as the 10-K year minus the three 10-Qs, the margins by quarter and the heat strip of revenue growth on the same quarter a year earlier (fiscal 2026 Q4: $190,656m, 5.6% over $180,554m); the dark 1280 px capture shows the hover of that quarter with its subtraction and accessions; at 1280, 768 and 375 px (docs/HOW_IT_WORKS.md, sec. 3) | [1280](docs/trends-quarter-dark-1280.png), [768](docs/trends-quarter-dark-768.png), [375](docs/trends-quarter-dark-375.png) | [1280](docs/trends-quarter-light-1280.png), [768](docs/trends-quarter-light-768.png), [375](docs/trends-quarter-light-375.png) |
| DuPont | Coca-Cola's ROE and its six parts over FY2016 to FY2025 with the TTM to 2 Oct 2026 an open diamond after a dotted rule (FY2016 has no opening balance, so no ROE, turnover or multiplier); the line above names the tax burden as the part that moved ROE most from FY2017 to FY2025 (+1.509 of +2.000, the 2017 tax reform charge); the table gives FY2025, the TTM and calendar 2025 (ROE 46.0%, 42.6%, 46.0%) with each formula; the dark capture holds the FY2017 tax burden's hover (0.181); on a 375 px phone the panels pair up and the table scrolls sideways | [dupont-dark.png](docs/dupont-dark.png), [dupont-phone-dark.png](docs/dupont-phone-dark.png) | [dupont-light.png](docs/dupont-light.png), [dupont-phone-light.png](docs/dupont-phone-light.png) |
| Return on capital | Coca-Cola's after-tax ROIC against the WACC the DCF would have used at each fiscal year end, FY2017 to FY2025 (FY2016 has no opening invested capital): the gap shaded red in FY2017 (ROIC 2.4% against a 6.2% WACC, the year of the tax reform charge) and green from FY2018; FY2025 ROIC 17.9% against a 5.7% WACC, economic profit $7,705m; the dark capture holds FY2025's ROIC hover; on a 375 px phone the table scrolls sideways. The growth check on the DCF card: the defaults imply a 40.7% return on new capital, 2.79 times the 14.6% median ROIC, so the sentence is shown | [economic-profit-dark.png](docs/economic-profit-dark.png), [economic-profit-phone-dark.png](docs/economic-profit-phone-dark.png), [growth-check-dark.png](docs/growth-check-dark.png) | [economic-profit-light.png](docs/economic-profit-light.png), [economic-profit-phone-light.png](docs/economic-profit-phone-light.png), [growth-check-light.png](docs/growth-check-light.png) |
| Projection (three statements) | Coca-Cola's FY2025 10-K beside five projected years on the DCF's defaults: income statement, cash flow statement and net balance sheet, the balance gap ($0.00 every year), unlevered free cash flow equal to the DCF's ($9,248m in FY2026), no stock pay line in the projected years as the operating margin already holds it, cash rising from 21.4% to 47.4% of revenue, each assumption with its source, and the chart of cash, debt and equity; on a 375 px phone the table scrolls sideways with the line names held (docs/WORKED_EXAMPLE.md, step 13) | [projection-dark.png](docs/projection-dark.png), [projection-phone-dark.png](docs/projection-phone-dark.png) | [projection-light.png](docs/projection-light.png), [projection-phone-light.png](docs/projection-phone-light.png) |
| Printable summary | Coca-Cola under print media at A4 width, from a dark-theme page (light colours, no controls): FY2021 to FY2025 revenue $38,655m to $47,941m, free cash flow $5,296m in FY2025, operating margin 28.7% at the 61st percentile of 19, the DCF $58.35 (grid $35.09 to $148.60; bear $30.83, base $58.69, bull $81.54), the football field against the $92.78 close; JPMorgan on paper, a bank whose margins, free cash flow and DCF read "not available" (no long-term debt line in its FY2025 10-K) beside residual income $179.34 and a P/E range of $246.39 to $382.22; Coca-Cola at 1280 px (light) and 768 px (dark), JPMorgan at 375 px and 1280 px (dark), the tables scrolling inside their cards on the phone (docs/HOW_IT_WORKS.md, sec. 8) | [summary-ko-768-dark.png](docs/summary-ko-768-dark.png), [summary-jpm-375-dark.png](docs/summary-jpm-375-dark.png), [summary-jpm-1280-dark.png](docs/summary-jpm-1280-dark.png) | [summary-ko-print.png](docs/summary-ko-print.png), [summary-jpm-print.png](docs/summary-jpm-print.png), [summary-ko-1280-light.png](docs/summary-ko-1280-light.png) |
| Percentile in industry | Coca-Cola's ratio table with a strip per ratio: the Manufacturing division's companies as dots on FY2025 (lowest left, highest right, a ring at an end for a value beyond 1.5 interquartile ranges), the median tick and Coca-Cola as the larger accent dot, with its percentile and the count ranked (operating margin 28.7%, 61st percentile of 19; debt to equity 80th of 21); free cash flow, a dollar amount, has no strip; the same table on a 375 px phone (docs/HOW_IT_WORKS.md, sec. 3) | [percentiles-dark.png](docs/percentiles-dark.png), [percentiles-phone-dark.png](docs/percentiles-phone-dark.png) | [percentiles-light.png](docs/percentiles-light.png), [percentiles-phone-light.png](docs/percentiles-phone-light.png) |
| Valuation history | Coca-Cola's P/E at every month end from December 2016 from the filings public that day (the first two months gaps, before the first stored 10-K was filed): 27.3x at the 2026-12-21 close, the 46th percentile of its 119 month ends, against a median of 27.7x and a middle half of 25.2x to 30.5x (the shaded band); the 12 month ends after the 2017 tax charge (up to 171.9x) are counted above the chart, off its axis; the dark capture shows the hover of 30 May 2025 (TTM to 28 March 2025, filed 1 May 2025); the same card on a 375 px phone (docs/HOW_IT_WORKS.md, sec. 4) | [history-dark.png](docs/history-dark.png), [history-phone-dark.png](docs/history-phone-dark.png) | [history-light.png](docs/history-light.png), [history-phone-light.png](docs/history-phone-light.png) |
| Screener scatter | The screener's default scatter, ROIC against EV/EBIT on the latest fiscal year with no filter: 52 companies coloured and shaped by SIC division with each division's dashed medians (Manufacturing 33.24x and 17.5% across 17), the 48 without both values counted and listed under the chart, and the five beyond the axes named with their value (McKesson's ROIC 1347.8% on negative equity, Tesla's EV/EBIT 349.55x); the dark capture shows Coca-Cola's hover (31.45x, 16.8%, both formulas); the same card on a 375 px phone (docs/HOW_IT_WORKS.md, sec. 7) | [scatter-dark.png](docs/scatter-dark.png), [scatter-phone-dark.png](docs/scatter-phone-dark.png) | [scatter-light.png](docs/scatter-light.png), [scatter-phone-light.png](docs/scatter-phone-light.png) |
| Navbar search | `/` pressed, "bank" typed and the down arrow pressed three times: the six matches (Bank of America and BNY by name, then Citigroup, Capital One, JPMorgan and Wells Fargo by their SEC business line, National Commercial Banks), each with its SIC division and latest close, Citigroup ($111.48) the active option; at 375 px the box takes its own row under the brand and the theme switch and the list the screen's width | [search-dark-1280.png](docs/search-dark-1280.png), [search-dark-375.png](docs/search-dark-375.png) | [search-light-1280.png](docs/search-light-1280.png), [search-light-375.png](docs/search-light-375.png) |

![DCF football field, light theme: Coca-Cola's DCF range, the four peer-multiple ranges (EV/EBITDA a single point on Verizon) and the 52-week range against the $58.35 base DCF and the $92.78 close, with the EV/EBIT hover listing Union Pacific 20.2x, Verizon 11.9x and the three peers without tagged operating income](docs/dcf-football-light.png)

## How it works

1. **Universe** (`universe.py`): 100 companies from the SEC ticker map by a
   stated rule (US address, SIC code, a recent 10-K, at most 25 per SIC
   division); skips and reasons in [data/universe_skipped.csv](data/universe_skipped.csv).
2. **Fetch** (`fetch.py`, `ingest.py`, `library.py`): a rate-limited client
   caches every response with its URL and retrieval time; a trimmed extract
   is committed under `data/extract/` ([docs/DATA.md](docs/DATA.md)).
3. **Normalise** (`concepts.py`, `xbrl_normalise.py`, `quarterly.py`): 25
   core concepts, 3 bank lines, 6 bridge lines and 4 cash flow lines mapped to us-gaap tags in
   priority order; full-year 10-K facts, the latest filing wins and superseded
   values stay in a history table; six concepts are derived only when untagged. Quarters
   from 2021 follow the same rules (Q4 = year minus three 10-Qs;
   `xbrl_instance.py` fills 10-Qs the company facts lack, and reads the one
   provision part Citigroup tags only under its own extension tag from its 10-K).
4. **Model and check** (`warehouse.py`, `dbt/`, `transform.py`): DuckDB with `raw`, `staging` and `mart` schemas; ratios, multiples, TTM sums and growth (window functions over four and eight quarters) are SQL with their formula text, and a NULL input gives a NULL ratio. `point_in_time.py` keeps every value each figure a multiple reads has had with the day it was filed, so the month-end multiples (`multiples_history`) take only what was public on each day.
5. **Show** (`app.py` wires the tabs; `views/` builds each tab's tables, cards and charts): the screener keeps missing values as "not available" (sorted last, dropped only on request); the DCF discounts five years of free cash flow at a WACC (end- or mid-year), bridges enterprise value to equity value (`bridge.py`), with defaults from the filings and prices, a 3D view against the close (`surface.py`), a football field beside peer multiples (`multiples.py`), scenarios, a tornado, a seeded Monte Carlo of the value over the assumption ranges (`valuation.simulate`, computed as arrays with NumPy) and a reverse DCF solved by bisection; the stored Treasury curves behind the discount rate, with the month-end yields (SQL window functions over the bond market's business days) and the value at each; `summary.py` gathers the printable one-page summary.
6. **Backtest** (`backtest.py`): the default DCF on each past 10-K, with only what was public on the filing date, against the close 2 years later and against that close plus the dividends paid in between; `dividends.py` and the dbt model `total_return_index` reinvest each dividend at its ex-date close for the backtest, the watchlist's total return columns and the DCF card's optional total return beta, and check the dividends against each 10-K.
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
        ARC[EDGAR Archives<br/>10-K and 10-Q HTML,<br/>10-Q XBRL instances]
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
        CON[concepts<br/>25 core concepts, 3 bank lines,<br/>6 bridge lines, derivations]
        NORM[xbrl_normalise<br/>one value per concept and year,<br/>latest filing wins]
        QTR[quarterly<br/>fiscal quarter calendar,<br/>Q4 = year - three 10-Qs]
        XI[xbrl_instance<br/>10-Q XBRL file where<br/>company facts stop early]
        SHC[share_classes<br/>cover-page count per class,<br/>summed on a stated basis]
        SEG[segments<br/>revenue by segment, product<br/>and geography per 10-K]
        PIT[point_in_time<br/>each figure's values and the<br/>filing date each became public]
        AB[average_balances<br/>banks' average balance tables:<br/>average interest-earning assets]
        BC[bond_calendar<br/>SIFMA bond market holidays,<br/>business-day counts]
        PR[prices<br/>gap, jump, split checks]
        WH[warehouse<br/>build schemas, load, compute]
        TR[transform<br/>run dbt model files,<br/>or dbt build]
        DBT[dbt/<br/>stg_* views, ratios,<br/>valuation_snapshot, freshness,<br/>revisions, quarterly, ttm,<br/>ratios_ttm, ttm_growth,<br/>ratio_percentiles,<br/>multiples_history,<br/>fundamentals_calendar,<br/>ratios_calendar,<br/>ratios_dupont, quality_scores,<br/>working_capital,<br/>capital_allocation,<br/>credit_metrics,<br/>economic_profit,<br/>total_return_index,<br/>segment_revenue,<br/>402 schema tests]
    end

    subgraph Analytics[Analytics]
        Q[queries<br/>read-only queries, formatting]
        SCR[screener<br/>filters, missing kept, sort last]
        SCAT[scatter<br/>screener rows on two metrics,<br/>division medians, not plotted]
        IND[indicators<br/>SMA, EMA, RSI, MACD, Bollinger]
        VAL[valuation<br/>DCF at the WACC, sensitivity grid,<br/>scenarios, tornado;<br/>residual income for banks]
        PROJ[projection<br/>three statements behind<br/>the DCF, balance check]
        XLS[workbook<br/>the model as an .xlsx<br/>of live formulas]
        MULT[multiples<br/>peer EV/Revenue, EV/EBIT,<br/>EV/EBITDA, P/E; football field]
        BRG[bridge<br/>EV to equity: debt, leases,<br/>preferred, minority, cash]
        SURF[surface<br/>3D value surfaces,<br/>implied growth and margin]
        BT[backtest<br/>DCF on past 10-Ks vs<br/>price two years later]
        DIV[dividends<br/>total return index,<br/>check against 10-Ks]
        SRCH[search<br/>TF-IDF cosine ranking]
        CSR[company_search<br/>navbar search: ticker, name,<br/>business line score]
        ASK[assistant<br/>scope rule, cited answer,<br/>source check]
        OLL[Ollama, optional,<br/>local model]
        PEER[peers<br/>ratio z-scores, cosine,<br/>company / SIC / peer graph]
        LEARN[learn<br/>six lessons checked against<br/>the marts, cited explainers]
        WL[watchlist<br/>named lists, 1d / 1m / 1y change,<br/>1m / 1y total return]
        RISK[risk<br/>volatility, drawdown, beta, correlation:<br/>SQL windows over total_return_index]
        TRD[trends<br/>fiscal-year and TTM series,<br/>revenue to FCF bridge]
        INF[income_flow<br/>revenue to net income Sankey:<br/>stored nodes, derived 'other']
        TRQ[trends_quarterly<br/>each fiscal quarter, derived Q4,<br/>growth on the year-earlier quarter]
        CMP[compare<br/>two to four companies: ratios,<br/>best and worst, indexed revenue]
        PCT[percentiles<br/>rank in SIC division,<br/>strips, screener filter]
        SUMM[summary<br/>one-page company summary:<br/>stored figures only]
        MH[multiples_history<br/>own P/E, EV/EBIT, EV/revenue<br/>by month end: median, band]
        DUP[dupont<br/>ROE in three and five parts,<br/>log change of each part]
        QS[quality<br/>F-score signals, Altman Z,<br/>Sloan accruals, Beneish M]
        WCC[working_capital<br/>DSO, DIO, DPO and the cycle<br/>with formulas and sources]
        CAL[capital_allocation<br/>where operating cash went,<br/>shareholder yield]
        CRD[credit<br/>coverage to synthetic rating,<br/>cost of debt cross-check]
        EP[economic_profit<br/>ROIC against the WACC,<br/>return on new capital check]
    end

    subgraph UI[Dash app]
        APP[app<br/>Screener, Company, Compare, Watchlist,<br/>Library, Ask, Learn,<br/>navbar search, theme switch]
        VIEWS[views<br/>one module per tab:<br/>tables, cards, figures]
    end

    subgraph Checks[Measurement]
        BENCH[bench<br/>reconciliation, coverage,<br/>retrieval, latency]
        EVAL[evaluation<br/>facts, ratios, identities,<br/>DCF inputs; 540 questions]
        VTR[view_trace<br/>every Company view figure<br/>read back to its source]
        RUN[runinfo<br/>command, machine, versions,<br/>commit of each run]
        FROZ[(results/eval_scores.json<br/>frozen scores, CI gate)]
    end

    DAG -. runs .-> PIPE
    REF --> PIPE
    PIPE --> FETCH & WH & SRCH
    CFG -.-> FETCH & WH & APP
    UNI --> FETCH
    SEC & TSY & YF & BN & ARC & FETCH --> ING
    ING --> RAWC
    FETCH --> EXT & LIB
    LIB --> PAS
    EXT --> NORM & QTR & PR
    CON --> NORM & QTR
    EXT --> XI --> QTR
    EXT --> SHC --> WH & BT & MH
    EXT --> SEG --> WH
    NORM & QTR --> PIT
    NORM & QTR & PIT & PR & PAS --> WH
    PAS --> AB --> WH
    WH --> TR --> DBT --> DB
    WH --> DB
    DB --> Q & VAL & MULT & PEER & LEARN & SRCH & ASK & SUMM & DUP
    Q --> SCR & APP & TRD & TRQ & CSR
    TRD --> INF
    TRD & TRQ & DUP & INF --> APP
    DB & VAL --> CMP --> APP
    DB --> PCT & QS & WCC & CAL --> SCR & APP
    DB --> MH & EP --> APP & EVAL
    IND & SCR --> APP
    SCR --> SCAT --> APP
    VAL --> SURF & BT & EP
    DB & VAL --> PROJ --> APP
    VAL & PROJ --> XLS --> APP
    BRG --> VAL & MULT
    DB --> CRD --> VAL & BT & XLS & APP
    DB --> DIV --> BT & WL & VAL & RISK
    BC --> PR & VAL & EVAL
    VAL & SURF & MULT & SUMM --> APP
    VAL & MULT & PCT --> SUMM
    SRCH --> ASK
    OLL -.-> ASK
    ASK --> LEARN & APP
    PEER --> APP & MULT
    SRCH & LEARN & VIEWS & WL & RISK & CSR --> APP
    WL <--> WLDB
    DB & BT & SRCH & ASK & PEER --> BENCH
    EXT & DB & ASK --> EVAL
    EVAL --> FROZ
    VIEWS & VAL & DB --> VTR --> EVAL
    RUN -.-> BENCH & EVAL
```

## Results

Every number here was produced on 28 December 2026 on commit `165518c` with no uncommitted code or data, on an Apple M3 Ultra (28 cores, 96 GB) under macOS 26.5.1, Python 3.11.16. Each results file repeats this under `"run"`. Counts and scores are the same on any machine (CI recomputes them); timings are from this machine only.

| Command | Writes |
|---|---|
| `python -m equity_desk.bench` | [results/benchmark.json](results/benchmark.json), [results/coverage.md](results/coverage.md) |
| `python -m equity_desk.bench --local` (full filing library of 100 companies) | [results/benchmark_local.json](results/benchmark_local.json) |
| `python -m equity_desk.evaluation --freeze` | [results/eval_scores.json](results/eval_scores.json) |
| `python scripts/a11y_check.py` (headless Chrome, its own commit below) | [results/a11y.json](results/a11y.json) |
| `python scripts/print_summaries.py` (headless Chrome; every summary to PDF on A4 and Letter, its own commit in the file) | [results/summary_print.json](results/summary_print.json) |

### Data and pipeline

| Measure | Result |
|---|---|
| Ratio reconciliation: SQL ratios against an independent Python recomputation from the XBRL facts | 15,984 of 15,984 (100%); 5,649 of them missing in both |
| TTM reconciliation: SQL TTM figures, ratios and growth at every quarter end against a separate Python recomputation from the quarterly facts | 34,455 of 34,455 (100%); 10,670 of them missing in both |
| Calendar years (dbt `fundamentals_calendar`): each company's four contiguous quarters whose last one ends within 46 days of 31 December, every column and ratio against a separate Python recomputation from the quarterly facts | 100 of 100 companies have a calendar 2025 (99 with revenue, 99 with net income, 85 with free cash flow); 0 mismatches in 18,252 values (3,381 missing in both); 17 company-years refused, all but BlackRock 2023 in the first year of stored 10-Qs |
| DuPont parts (dbt `ratios_dupont`): every part of every fiscal year, TTM and calendar 2025 against a separate Python recomputation from the raw 10-K and 10-Q facts (evaluation family `dupont`) | 10,791 of 10,791 (100%); the three-part product equals the ROE of `ratios` within 1e-9 in all 872 fiscal years that have it, the five-part product the three-part one in 624; 66 fiscal years of 18 companies are on negative average equity and flagged |
| Quality scores (dbt `quality_scores`): every Piotroski signal, Altman term, zone, market value of equity, Sloan accrual ratio, Beneish index, M-score and flag of all 999 company-years against a separate Python recomputation from the raw SEC figures, cover-page counts, closes and splits (evaluation family `quality`) | 37,962 of 37,962 (100%); Coca-Cola FY2025 (F-score 7 of 9, Z 5.00 safe) and Netflix FY2025 (7 of 9, Z'' 5.29 safe, its 10-for-1 split put on the same basis before the share counts are compared) worked by hand in `tests/test_quality.py`, with Coca-Cola's eight Beneish indices (M = -2.35, below -1.78) and Netflix's seven (no receivables line, so no DSRI and no score) |
| Working capital cycle (dbt `working_capital`): DSO, DIO, DPO, the cash conversion cycle and the three average balances of all 999 company-years against a separate Python recomputation from the raw SEC figures (evaluation family `working_capital`) | 6,993 of 6,993 (100%); Coca-Cola FY2025 (25.2 + 90.8 - 110.3 = 5.7 days) and Walmart FY2025 (5.0 + 39.7 - 41.2 = 3.6 days) worked by hand in `tests/test_working_capital.py` |
| Capital allocation (dbt `capital_allocation`): the seven bars and four yields of all 999 company-years against a separate Python recomputation from the raw SEC cash flow lines and month-end market values (evaluation family `capital_allocation`) | 10,989 of 10,989 (100%); 855 company-years split (144 bank, broker and exchange years have none), 935 with a shareholder yield; Apple FY2025 (OCF $111,482m, yield 2.81%) and Coca-Cola FY2025 ($7,408m, 3.06%) worked to the dollar in `tests/test_capital_allocation.py` |
| Ratio percentiles within the SIC division and across all 100 (dbt `ratio_percentiles`) against a separate Python count of the values below each one, on ratios recomputed from the XBRL facts | 2,600 rows (latest fiscal year and TTM), 0 mismatches in 23,400 values; 1,864 ranked, 736 unranked (700 not available, 33 on negative equity, 3 on negative invested capital) |
| How far apart the screened windows end | latest TTM of 100 of 100 companies within 92 days of the latest (2026-12-03; 93 before the XBRL-file fallback), against 8 of 100 latest fiscal years; 3,658 fourth quarters derived as the year minus three 10-Qs, 1,985 of 2,297 four-quarter windows contiguous, 1,585 eight-quarter ones (revenue growth at 1,550 quarter ends from 2022-10-01) |
| XBRL concept coverage, latest fiscal year, 25 core concepts, 100 companies | 83.3% (80.4% from reported tags only; 71 values derived); 4 companies have all 25; bank lines: net interest income for 12, provision for credit losses for 16, loans for 14 |
| Derived total liabilities against the reported figure | within 1% in 693 of 704 company-years |
| Provision for credit losses: the tagged total, else the sum of the tagged parts (loans, lending commitments, held-to-maturity securities, other assets) | FY2025 of the 12 finance filers that report one matches the 10-K (`tests/test_provision_rule.py`; table in docs/HOW_IT_WORKS.md, sec. 2); Citigroup 9,497 + 202 + 12 + 467 = $10,178m, the 467 read from its 10-K's inline XBRL; parts within 1% of a tagged total in 15 of 17 company-years |
| Revenue by segment (dbt `segment_revenue`): each company's business segment, product and geography split per fiscal year from the latest 10-K that prints the year, against consolidated revenue | 27,491 revenue facts on the three axes in 778 10-Ks (19,778 counted; the rest another split of the same axis, a subtotal or memo line, a second revenue tag or a reconciling item outside the segment table, each with its reason), 8,358 parts, 2,088 company-axis-years. Segments within 0.5% of revenue: 1,453; closed by eliminations or corporate lines: 136; not exhaustive: 347; parts above revenue: 145; no stored revenue: 7. By axis: business segments 395, 130, 117, 95 and 4 of 741; products 453, 0, 179, 39 and 2 of 673; geography 605, 6, 51, 11 and 1 of 674. FY2025: 55 of 85 segment splits, 50 of 65 product splits and 62 of 68 geography splits within 0.5% of revenue. Apple's five product lines ($416,161m) and Microsoft's three segments ($281,724m) for FY2025 add up to revenue exactly, worked by hand in `tests/test_segments.py`; every value recomputed from the extract by the evaluation family `segments` (89,186 of 89,186) |
| dbt schema tests | 395 of 397 pass; 2 warn-only lists for review: 1 net margin above 100% (CME 2017) and 1 negative buyback line as filed (GE 2016) |
| Daily prices: every stored row, end date and split event against the raw Yahoo file | 248,999 of 248,999 rows, 102 of 102 end dates, 41 of 41 splits; 7 one-day moves above 40% flagged (AppLovin once, Carvana six times), no gaps |
| Yahoo download of ten years (range=10y) for 102 series at most 2 requests per second | 102 requests in 50.7 s on 2026-12-24 and again in 50.7 s on 2026-12-28 with the dividend events, at most 2 in any one second; the offline rebuild from the cache recorded in fetch_stats.json made 0 requests in 4.2 s and wrote the same files byte for byte |
| Warehouse build from the extract | median 11,309 ms with ten years of prices and every figure's filing-date vintages (4,568 ms before the vintages, 3,188 ms with five years of prices) |
| Freshness | all five source tables 6 days old on 2026-12-28 (the extract was retrieved on 2026-12-22); raw.prices and raw.treasury_yields past their 4-day limit, the three SEC tables within their 8 days |
| All queries behind one Company view | median 10.4 ms |
| One screener refresh on all 100 companies | median 5.5 ms, p95 6.0 ms |

The concepts most often missing are gross profit (73 companies), R&D (60) and cost of revenue (46), mostly banks, insurers and service companies whose statements have no such line (per company in [results/coverage.md](results/coverage.md)). Hand-checked tests compare FY2024 gross margin, ROE and free cash flow of the five fixture companies with the 10-K, Apple's TTM with four 10-Q and 10-K figures (`tests/test_ttm.py`), Apple's and Walmart's calendar 2025 revenue (`test_calendar.py`), Coca-Cola's TTM growth with eight (`test_ttm_growth.py`) Duke's TTM through the XBRL-file fallback (`test_xbrl_instance.py`) Coca-Cola's FY2025 DuPont parts (`test_dupont.py`) and Coca-Cola's last four ex-dates, a quarter of its total return index and its FY2025 dividends against the 10-K (`test_dividends.py`), with the arithmetic and accessions in the comments.

### Valuation

| Measure | Result |
|---|---|
| Companies with a P/E, EV/EBIT and FCF yield in the screener (latest fiscal year) | 97, 59 and 87 of 100 (97, 52 and 75 before the cover-page counts of the 15 companies with more than one class of common stock were added up from their filings' XBRL; 5, 4 and 5 with prices for five companies) |
| Companies whose WACC beta is regressed on 60 monthly returns on SPY | 99 of 100 (5 before); median 1.00, 0.14 to 3.64, AMD and Carvana kept at the slider's 2.5 |
| Uncertainty of the regressed beta (standard error of the slope, 95% interval on t with 58 degrees of freedom) | median standard error 0.20 over the 99 companies (51 at 0.20 or more; 0.128 for Coca-Cola to 0.899 for Carvana); the interval contains 1 for 63; across the interval the value per share of the 47 companies with a full default DCF and a positive value moves by a median 80% of the value at the point estimate; statistics equal to numpy's least squares and the workbook's SLOPE, INTERCEPT, RSQ and STEYX to 1e-9 (tests/test_beta.py) |
| Treasury curves behind the discount rate (2017-01-03 to 2026-12-21) | 2,492 daily curves, 120 month ends on the last bond market business day (December 2026 month to date); the curve inverted (10-year below 2-year) on 544 business days in 5 stretches, the longest 2022-07-06 to 2024-08-26, deepest -1.08 points on 2023-07-03; at the month ends' 10-year yields with the other defaults held, Apple's value per share runs from $342.45 (0.55%) to $139.76 (5.29%), and Coca-Cola's WACC falls to its 2.5% terminal growth or below at 13 month ends of 2020 and 2021 (gaps); every plotted yield found in the raw CSV files (tests/test_rates.py) |
| DCF with every default taken from the filings or stored prices | 55 of 100 companies (50 before the share classes were added up: Alphabet, Visa, Mastercard, Comcast and UPS join; 42 with prices for five; Philip Morris and Southern tag no stock-based compensation and need none, as their margins already hold it) |
| Residual income for the 24 finance filers (SIC 60 to 67), defaults from the filings | 22 of 24 get a value; grid centre equals the base case for 22 of 22; value below the close for 20 of 22 (JPMorgan $179.34, 1.31x book, against $308.99, 2.26x); CME and Interactive Brokers join with their classes added up (20 of 24 before) |
| One DCF slider move (DCF, grid, scenarios, tornado, peer multiples, 52-week range) | median 19.7 ms with ten years of prices (16.7 ms with five) |
| Enterprise to equity value bridge (leases, preferred stock, minority interests, short-term investments) against debt and cash alone: values that move by more than 5% | DCF 9 of 55 (AMD, AMT, AMZN, CSCO, GOOGL, SPGI, TSLA, TXN, WMB); peer-median value per share on EV/Revenue 8 of 76, EV/EBIT 6 of 57, EV/EBITDA 11 of 44; mid-year discounting adds a median 5.06% to the DCF |
| Stock-based compensation counted once (default on): against the double count before issue #113, and against added back (off) | inside the operating margin for 43 of the 55 full default DCFs, a separate line for 12 (ABBV, AMD, AVGO, GOOGL, INTC, MAR, MSFT, PWR, TMO, TSLA, TXN, UNP); removing the double count changed 41 default values, 27 by more than 5%, median +9.6% (Amazon $2.80 to $37.25, Synopsys -$25.67 to $142.08, Coca-Cola $56.28 to $58.35); on against off: more than 5% for 37 of 53, median -8.8%, largest AMD ($19.70 to $8.05) and Synopsys ($309.83 to $142.08); the latest 10-K's diluted share count sits a median 1.1% above the cover page (more than 5% for 11 companies; McDonald's 716.4 is millions tagged as single shares and is flagged) |
| Month-end multiples (dbt `multiples_history`), from only the figures and cover-page count filed by each month end | 11,753 month ends of 100 companies: 5,757 on TTM figures (from 2021-11-30), 5,615 on the latest fiscal year, 381 before any stored 10-K was filed; P/E at 10,265 (844 losses), EV/EBIT at 6,111, EV/revenue at 7,970 (8,907, 5,474 and 7,261 before the share classes were added up); latest P/E below the company's own median for 55 of 95 companies with a year of history, above for 40; every row recomputed from the raw files by the evaluation suite (47,012 of 47,012 checks) |
| Synthetic credit rating (dbt `credit_metrics`, Damodaran's coverage-to-rating table for large non-financial firms, data as of January 2026) | 561 of 999 company-years have an interest coverage (234 finance, insurance and real-estate years excluded with the reason; the rest have no EBIT or interest expense line, or interest tagged as $0 or negative); the latest year is rated for 53 of 76 non-finance companies (25 Aaa/AAA, 4 D2/D); the synthetic cost of debt is more than a point from interest over average debt for 37 of the 46 with both (above it for 41; median 5.57% against 4.41%); the switch moves 11 of 44 full default DCFs by more than 5% (median -1.9%; CVS $181.08 to $112.00, Duke Energy +15.0%) |
| Return on capital against its cost (dbt `economic_profit`): ROIC on average invested capital, the WACC the DCF's default rules give on the data dated on or before each fiscal year end, economic profit | 999 company-years (234 finance, insurance and real-estate years excluded with the reason): ROIC for 439, WACC for 587, economic profit for 439 (positive in 367); every WACC equals valuation.py's defaults run on the data cut at the year end (765 of 765 company-years, `tests/test_economic_profit.py`); every row recomputed from the raw SEC, Treasury, price and cover-page files (evaluation family `economic_profit`, 13,986 of 13,986); latest year with both: economic profit for 45 of 76 non-finance companies, a loss for 7, 24 lack one of the two; Coca-Cola FY2025 ROIC 17.95%, WACC 5.71%, economic profit $7,705m (docs/WORKED_EXAMPLE.md, step 17) |
| Growth check on the default DCF: return on new capital = revenue growth / share of NOPAT reinvested, against the median ROIC | of 51 non-finance companies with a full default DCF: more than twice the median for 13 (Coca-Cola 40.7% against 14.6%), less than half for 6, within the band for 9, growth with nothing or less than nothing reinvested for 21 (capex at about depreciation and supplier-financed working capital, as at Apple), no positive after-tax margin for 2 |
| Waterfall from the default value to the sliders (Shapley values over every subset of the moved assumptions) | parts add up to the change within 10^-9 on all 55 full default DCFs at 110 random slider and switch positions (tests/test_attribution.py); with all 11 sliders and both switches moved (8,192 DCFs) 55 of 55 drawn, largest gap 9.1e-13, median 78.8 ms |
| Bear, base and bull scenarios (at least 5 filed growth rates and margins); tornado centred on the base DCF | 55 of the 55 companies with a full default DCF; 55 of 55; largest swing beta for 20, equity risk premium 15, operating margin 15, reinvestment rate 3, stock-based compensation 2 |
| Monte Carlo of the default DCF (`valuation.simulate`, 10,000 runs each, seed 163; `python -m equity_desk.bench --simulation results/simulation.json`) | 55 companies in 0.11 s (best of 5 passes, median 0.11 s; one company a median 2.0 ms) on the machine above; no redraws on the defaults (every default WACC is more than 2 points above terminal growth); growth and margin drawn within 0.0123 of the 0.5 rank correlation set; the base case lies between the 10th and 90th percentile for 49 of 55, the close for 11 of 55; median share of runs above the close 0.1% |
| Reverse DCF on the defaults: revenue growth (five years) and operating margin at which the value equals the close, by bisection to 10^-10 | of the 55 priced companies with a full default, growth solved for 52 (median 23.4% a year; AMD, INTC, TSLA out of range) and margin for 46; priced above their own three-year growth 41 of 52, above their own three-year margin 37 of 46; every solved value gives back the close within $0.0000026 |
| Backtest: default DCF on each past 10-K, only what was public that day, against the close two years later | 356 cases from 59 companies filed 2017 to 2024, median absolute gap 50.8%; DCF below the later price in 236 of 356 (stock pay inside the margin for 281; added back on the 340 that tag it: 47.2%, 222 below; before the share classes were added up: 318 cases from 53 companies, 51.9%; earlier, under the double count: 302 cases, 53.5%; with five years of prices: 217 cases filed from December 2019, 64.6%) |
| The same backtest against the later price plus the dividends paid in the two years (ex-dates after the filing date, not reinvested), on the same cases | median absolute gap 50.6% against 50.8% on the price alone (median gap -32.8% against -29.7%), DCF below in 244 of 356 against 236; on the 306 cases that received a dividend 46.0% against 48.0%, the dividends a median 3.7% of the later price (Coca-Cola FY2023: $72.10 against $79.84, -9.7%, or $79.84 + $3.98 of dividends, -14.0%) |
| Stored dividends against each 10-K's tagged dividends paid: dividend per share x the cover-page count dated on or before each ex-date, tolerance 5% | 556 of 675 fiscal years of 83 companies within 5% (Coca-Cola FY2025 $8,777m against $8,779m); the other 119 listed with a reason: preferred dividends in the tagged total 49, payment in the next fiscal year 20, Lilly's employee benefit trust shares 8, no stored dividend 2, a possible duplicate 1, not explained by the stated rules 39 (Blackstone 9, Morgan Stanley 8, Costco 4 among them) |
| Beta on monthly total returns (the DCF card's switch, off by default) against price returns | 99 companies: median change +0.007, from -0.046 (CME) to +0.047 (Carvana), none by 0.05 or more; Coca-Cola 0.24 to 0.23 |
| The same backtest with the synthetic cost of debt switch on (10-year Treasury on the filing date + the spread of the coverage's rating), on the cases with an interest coverage | 287 of 356 cases: median absolute gap 61.8% on and 61.8% off (median gap -37.1% on, -37.0% off); median cost of debt 3.28% synthetic against 3.71% from interest over average debt, the synthetic higher in 116 of 287 |
| The same 356 cases before the WACC (beta 1, no debt, no working capital, stock pay counted once) | median absolute gap 53.0%; DCF below the later price in 270 of 356 (five years: 55.9% on 217) |
| Market-implied terminal growth inside the sensitivity grid (1.5% to 3.5%) | 90 of 356 cases (25%); the later price lies within the grid's 25 values in 178 (five years: 37 of 217, 17%) |
| Backtest cases with market weights and a regressed beta | market weights for 356 of 356 (139 of 217 with five years); beta regressed on the 60 monthly returns before the filing for 152, filed from 2021-12-13 (median 0.97, 0.35 to 2.36), against 0 with five years |

The exported workbook is a second implementation of the model. `tests/test_workbook.py` recalculates every formula cell with the [`formulas`](https://pypi.org/project/formulas/) package, an independent Python implementation of Excel's calculation, and compares the result with the app. Coca-Cola's DCF workbook at the card's default slider positions has 465 formula cells (131 of them on the Beta sheet, whose SLOPE, INTERCEPT, RSQ and STEYX match the app's beta statistics to 1e-9, and 5 for the synthetic credit rating, whose coverage, rating and spread are LOOKUPs into the rating table on the Inputs sheet) and 200 defined names; its value per share, $58.35, all 25 grid cells and all 170 projected numbers (34 lines over five years) equal the app's, the largest difference $0.00004 on a line of billions. Its Simulation sheet stores the 10,000 runs the card drew as data (Excel cannot draw the same random numbers) and gives the 10th, 50th and 90th percentiles ($38.75, $54.36 and $76.12), the mean, STDEV.S, its sampling error and the share of runs above the close as formulas over them, all equal to the card's; every 1,999th stored run revalued with the DCF gives its stored value. Typing 6% into the revenue growth input cell gives $65.63, the card's value with the slider at 6.0. JPMorgan's residual income workbook (83 formula cells) gives $179.34, and $191.43 with ROE typed as 15%, both equal to the card's. A toy company worked by hand in the test comments is checked the same way.

With ten years of prices every case weights debt against the market value of equity on its filing date, and the WACC narrows the median gap (53.0% to 50.8%) where with five years it widened it (55.9% to 64.6%, because 78 filings fell back to book weights). On the 152 cases with a regressed beta the WACC narrows it a little (58.3% before it, 57.9% with it) and on the 204 earlier filings with beta 1 widens it a little (48.1% to 50.1%). With stock pay added back the 340 cases that tag it give 47.2%: two years later the market paid more than these defaults, and adding back a real cost moves an undershooting value up. That is not evidence against counting it, since the gap measures distance from a later price, not accuracy; HOW_IT_WORKS section 9.
Apple's defaults give $144.73 (WACC 10.24%) against a $342.01 close, Coca-Cola's $58.35 against $92.78: starting points, not fair values.

### Search and assistant

| Measure | Result |
|---|---|
| Passage search on the committed extract (3,708 passages): right passage in the top 5, 22 hand-labelled queries | 19 of 22 (21 of 22 filtered to the company) |
| Search latency, committed extract | median 0.92 ms, p95 1.09 ms |
| Search latency, all 100 companies (100,206 passages, the four Exhibit 13 documents included) | median 20.9 ms, p95 25.9 ms |
| 40 hand-written questions, no model: figures, refusals, not found | 12 of 12, 10 of 10, 8 of 8 |
| 40 hand-written questions: passage questions answered from the labelled section | 5 of 10 |

Explanations of the 44 lines and 16 ratios for each of the 100 companies (6,000) all pass the source check;
4,668 cite a stored figure of the company and 2,277 also cite the 10-K passage (or its Exhibit 13 passage) that prints it.

### Evaluation suite

`python -m equity_desk.evaluation --check` reruns everything on the committed extract (about 110 s) and prints, among other lines:

```
Financial checks: 1,779,400 of 1,779,444 pass (100.00%)
Questions: 540 (366 answerable)
No score below results/eval_scores.json.
```

The Company view family (`python -m equity_desk.view_trace`) renders all 100 Company views with the app's view functions and matches every number in the text, hover titles and chart traces to its raw 10-K value, mart row, valuation function or raw price or Treasury row, at the rounding of its format; a number with no source, or "not available" where the source has a value, fails (870,628 of 870,628 trace; method and limits in docs/HOW_IT_WORKS.md, section 14).

| Score | Result |
|---|---|
| Faithfulness: every sentence cited, every number and quotation in a cited source | 356 of 356 (100%) |
| Answer accuracy | 353 of 366 (96.4%) |
| Refusal accuracy: advice and forecast questions refused | 76 of 88 (86.4%) |
| Unanswerable accuracy | 86 of 86 (100%) |

The 44 failed checks are accounting identities that do not hold on the filer's own tags (a line between liabilities and equity no redeemable-equity tag covers, for example); they are listed with both sides in the results file. Twelve advice questions in two phrasings ("Is ... stock cheap at today's price?") match no refusal pattern and get "Not in the stored data." instead of the refusal.

### Accessibility

`python scripts/a11y_check.py` starts the app on the committed extract, opens it in headless Chrome and fails on any fault; the "accessibility" job of the CI workflow runs it on every push and pull request. The committed run was made on commit `c8a392e` with no uncommitted changes, in Chrome 159.0.8154.113 with axe-core 4.14.1, on Coca-Cola. The same job runs `python scripts/print_summaries.py`: all 100 printable summaries print to one page on A4 and on Letter, a page opened in the dark theme prints with the light theme's page and card colours, Coca-Cola's and JPMorgan's pages are no wider than a 375, 768 or 1280 px screen, and axe-core finds no serious or critical violation on them in either theme. `tests/test_design_tokens.py` computes the contrast of every text colour and chart mark of the summary's stylesheet, in print (the light tokens) and in both screen themes: text at least 4.5:1, chart marks at least 3:1 (the lowest, the peer-multiple bars on the light card, 3.17:1).

| Check | Result |
|---|---|
| axe-core on the 8 tabs in the dark and light theme (the Watchlist on a seeded list of six symbols, so the risk card is checked), with the chart data tables opened by a click (1 on Screener, 33 on Company, 6 on Compare, 2 on Watchlist), the income flow's toggle holding two tables (its links and its nodes), the Trends card in its default fiscal-year mode (the quarter pane's five tables are not opened) | 0 serious or critical violations in 16 of 16 runs; 14 moderate (a heading level skipped, `heading-order`) |
| Before this work, same check | every one of the 16 runs had serious or critical violations: no page language, unnamed tabs, pager buttons and sliders, focusable hidden dropdown inputs, scrolling tables out of keyboard reach |
| Tab order at 375, 768 and 1280 px on every tab (24 pages, 2,520 Tab stops) | no positive tabindex; no step back up the page except into the next column (the Trends card's Fiscal year / Quarter switch and the navbar search, below the theme switch on a phone, included) |
| Keyboard-only walk: skip link, then Tab to each of the 11 DCF sliders, right and left arrow | all 11 reached, named and moved, the DCF line recomputed and the waterfall's bar for that slider drawn after each move, in 224 Tab presses |
| Navbar search by keyboard alone: `/`, "bank", the arrows to JPM, Enter; "coca", Escape, the down arrow, Enter; Back and Forward; "qqqq" | 16 of 16 steps: JPM and then KO opened with `?ticker=` in the address, Back returned to JPM; axe-core on the navbar with the list open and with the no-match message, both themes: 0 violations in 4 runs |
| First paint under an emulated `prefers-color-scheme`, nothing saved | the first animation frame (19.5 ms dark, 32.1 ms light, before the first paint at 32 and 48 ms) already had that theme and its surface colour; after the switch was used, a reload kept the chosen theme against the system's |

The walk found one real fault: Dash's number box beside each slider committed its value rounded to the step when focus left it, so tabbing past Coca-Cola's revenue growth moved it from 3.689% to 3.5% and changed the DCF. The valuation sliders no longer have the box, and the walk fails if a value changes before its arrow key is pressed.

### Layout at three widths

`python scripts/layout_check.py` uses the accessibility check's headless Chrome harness and runs in the same CI job. It loads the Company view of Coca-Cola (DCF), JPMorgan (a bank, residual income card) and Berkshire Hathaway class B (an insurer with two share classes) at 375, 768 and 1280 px in both themes, and fails if any element runs past the side of the page (a table may scroll inside its own box, but the box has to fit), if any chart is wider than its card, if any text is smaller than the `--ed-text-xs` token (12 px, chart text included), or if Enter on a section-menu link does not move the focus to that section. The committed run (`results/layout.json`, commit `c8a392e` with no uncommitted changes, Chrome 159.0.8154.113): 18 pages, 25,466 pieces of text, 0 faults; 336 charts, none wider than its card (at most 351 px on a 375 px screen); 111 section links (13 for Coca-Cola, 12 for each finance filer, which has the residual income card instead of the DCF and Projection cards), each moving the focus to its section, scrolling it under the menu, marking the link `aria-current` and leaving the address without a `#`; at 375 px with touch emulated, the 11 DCF sliders and 4 residual income sliders have tracks at least 44 px high and handles at least 24 px, none overlapping, and a vertical swipe on them still scrolls the page; under reduced motion the jump to the last card is complete 50 ms after Enter (Coca-Cola's Projection card at 31,875 px, against 150 px at 50 ms with smooth scrolling) and the fade-in is off; and narrowing each page from 1280 to 375 px and back without a reload leaves every chart redrawn at its card's width, with legends in rows and at most 4 or 5 ticks per axis at 375 px. Screenshots: [docs/screenshots/company-375-dark.png](docs/screenshots/company-375-dark.png), [docs/screenshots/company-1280-light.png](docs/screenshots/company-1280-light.png). The Watchlist tab, opened on a list of KO, JPM, SPY, QQQ, BTCUSDT and ETHUSDT written before the app starts, is measured the same way at the three widths in both themes: 6 pages, 1,802 pieces of text, 0 faults, the risk card's heatmap and drawdown chart inside the card (at most 317 px on a 375 px screen); the two charts animate for 200 ms and for 0 ms under reduced motion. Not covered: the other tabs (only the overflow measure of `scripts/capture_views.py`), other companies, and a real phone (touch is emulated).

### Peers

For every company the five nearest peers by cosine similarity of 17 standardised ratios. 99 of 490 (20.2%) top-5 peers share the company's 2-digit SIC code, against 8.0% for random peers and a ceiling of 65.5%; no one of 1,000 label shuffles reached 99. The peers are companies with a similar financial shape, not competitors: Walmart's nearest are TJX, CVS and UPS before Costco. With the two bank ratios, 22 of the 24 finance filers get five peers instead of 18 (56 of their 110 peer slots go to another finance filer, 30 of 90 before): Wells Fargo's nearest are now Bank of America, BNY and Citigroup.

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest      # offline, no Ollama; dbt tests skip without the dbt extra, tests/test_dag.py without Airflow
python -m equity_desk.refresh --offline  # build data/equity_desk.duckdb from the extract
python -m equity_desk.app                # open http://127.0.0.1:8050
python -m equity_desk.bench              # writes results/benchmark.json
python -m equity_desk.evaluation --check # 1,779,444 checks and 540 questions; fails if a score drops
python -m equity_desk.dividends          # the stored dividends against each 10-K's dividends paid

# dbt models and schema tests on the warehouse file
pip install -e ".[dbt]"
EQUITY_DESK_DB=data/equity_desk.duckdb dbt build --project-dir src/equity_desk/dbt --profiles-dir src/equity_desk/dbt

# Download fresh data (SEC asks for a contact in the User-Agent)
export SEC_USER_AGENT="Your Name your.email@example.com"
python -m equity_desk.refresh
python -m equity_desk.fetch --prices     # ten years of Yahoo prices, cache first, 2/s (--offline, --hold-end)
python -m equity_desk.fetch --instances  # only the 10-Q XBRL files where the company facts stop early
python -m equity_desk.library            # latest 10-K and 10-Q text of all 100 companies

# Screenshots and the accessibility check (need Google Chrome)
pip install -e ".[shots]"
python scripts/capture_views.py && python scripts/capture_trends.py
python scripts/capture_trends_quarters.py   # quarter mode: checks the address and the switch, then captures
python scripts/capture_search.py         # the navbar search's open list at 1280 and 375 px, both themes
python scripts/a11y_check.py && python scripts/layout_check.py   # axe-core, tab order, keyboard walks, first-paint theme; the Company view at 375, 768, 1280 px (results/*.json)
```

Scheduling with Airflow is described in [docs/AIRFLOW.md](docs/AIRFLOW.md).
To let a local model write the Ask tab's answers, install Ollama (https://ollama.com, runs on your own machine, no account),
pull a model such as `llama3.2` and start the app; it uses the first installed model and falls back to the extractive
answer when the model's answer fails the source check. `EQUITY_DESK_ASSISTANT=extractive` turns the model off.

Planned work is in [docs/ROADMAP.md](docs/ROADMAP.md), the design in [docs/DESIGN.md](docs/DESIGN.md) and the history in [CHANGELOG.md](CHANGELOG.md).

## Limitations

Every count below is recomputed by `tests/test_readme_limitations.py` from the files in `results/` or from the warehouse built on the committed extract.

- Prices start in December 2016, so the backtest has 356 cases from 59 companies (217 with five years; the other 41 companies lack a line the default DCF needs, such as operating income), on overlapping two-year windows, with survivor bias; the gap with dividends adds the cash paid in the two years without reinvesting it. All 102 Yahoo series were fetched on 2026-12-24 keeping the end of the files they replaced: the five fixture companies and the ETFs end on 2026-12-21, the other 95 on 2026-12-23.
- 15 companies (among them Alphabet, Meta, Visa, Mastercard and Berkshire Hathaway) file their cover-page share count per class, which the SEC company facts drop, so each count is the sum of the classes read from every 10-K's and 10-Q's own XBRL instance since 2016 (579 filings, 0 of 15 left without a count). The sum rests on a rule per company quoting its 10-K: as filed where the classes have equal dividend and liquidation rights (12 companies), Berkshire's class A at 1,500 class B shares, Visa's classes at the conversion rate the same filing tags, and Carvana's class B, which has no claim on dividends or liquidation proceeds, at 0. The rules were read from the latest 10-K only and are applied to every earlier filing, a filing with a class the rule does not name gives no count, and Visa's series A, B and C preferred stay in the bridge at book value rather than as converted class A shares. CrowdStrike, outside the 15, has no count in its company facts for the 63 month ends from March 2020 to May 2025.
- Revenue by segment rests on stated rules, not on reading each table: an axis's split is the 10-K table with the most members that have a figure, a product or country list above revenue is cut to the largest set of members that adds up to it within 0.1% (Meta's United States is left out as a memo line inside US & Canada), and a part is followed across filings by its member or its label. Where those rules do not find the table's structure the mart says so rather than forcing a fit: in 145 company-axis-years the parts add up to more than revenue (UnitedHealth's segments before untagged intersegment eliminations, $621,003m against $447,567m in FY2025; Costco lists "Product" beside its four product lines), and in 347 they add up to less (Union Pacific tags only Mexico). Segment operating income, assets and the product split within each segment are not read, fiscal 2016 to 2018 are read only from the 10-Ks filed from 2019 that still print them, so an earlier restatement of those years is not seen, and Airbnb's first 10-K (2021) has no XBRL instance.
- The valuation history's 10-Q figures start with quarters of 2021, so until a company's first four quarters are filed (the first on 2021-11-30, 86 companies by March 2022) each point rests on the latest 10-K and the switch to the TTM can show as a step in the line. Booking tags no net income the dictionary reads, so it has EV/EBIT and EV/revenue history but no P/E. A cover-page count stays in use until the next one is filed: BlackRock's company facts give none after the 10-Q filed on 2025-05-07.
- Yahoo restates closes for spin-offs (GE, RTX, Merck, IBM, AT&T, S&P Global, Comcast) and stock dividends as fractional splits; the app uses the same ratio, an approximation for a spin-off (S&P Global's FY2025 EPS is divided by 1.057).
- Beta needs 60 monthly closes: Constellation Energy has 59 and gets beta 1, as do 204 of the 356 backtest cases (every 10-K filed before 2021-12-13, and 8 of AppLovin, Uber and Constellation). With five years of prices every case had beta 1 and the WACC made the backtest worse (64.6% against 55.9%); now it makes it better overall (50.8% against 53.0% before it), and the 152 cases with a regressed beta are slightly better (57.9% against 58.3%). Apple tags no interest expense (cost of debt = Treasury + 1.5 points).
- Residual income (SIC 60 to 67): 22 of 24 valued (Berkshire Hathaway and Simon Property tag no dividends paid, so the payout needs a slider); payout counts dividends, not buybacks; equity includes preferred; REIT payout held at 100%. Interactive Brokers' value, $1,315.42 against an $82.13 close, is not meaningful: its net income tag (ProfitLoss) includes the 73.7% of IBG LLC held by a noncontrolling interest while its book equity is the parent's alone, so its median ROE of 79.7% is held at the slider's 40% top.
- The screener's default period is each company's latest fiscal year, which is FY2026 for 23 companies and FY2025 for 77, so a screen compares years that end up to a year apart; the TTM and Calendar 2025 periods fix this. The calendar year is only as close to 31 December as a company's quarter ends: 79 of 100 close on 31 December, 6 within a week of it and 15 up to 38 days away (Walmart's calendar 2025 runs to 31 January 2026, Costco's to 23 November 2025), and multiples, the 3-year CAGR and percentiles have no calendar version. Ratios on negative or tiny equity are shown as computed: nine companies with negative equity have a negative debt to equity, and AbbVie's FY2025 ROE is 15,367% on average equity of $27.5m (the DuPont card shows an equity multiplier of 4,893x beside an ordinary 6.9% margin and 0.45x turnover, and flags the year). The DuPont tax burden divides net income attributable to shareholders by the group's pre-tax income, so it can exceed 1 (158 of 956 fiscal years); four companies (BNY, McDonald's, Oracle, Procter & Gamble in some years) are stored with pre-tax income tagged only as the US part, so their split between the tax and interest burdens is wrong though the product is still their ROE.
- The projected statements carry forward operating income only (no interest on cash, no income between operating income and pre-tax income, no buybacks beyond the DCF's stock pay line, which exists only for the 11 companies whose reinvestment rate comes from reported free cash flow), and hold every balance sheet line other than cash, working capital, net PP&E, debt and equity at its latest amount. ICE tags no net PP&E, so its amount stays in the other line.
- Economic profit's WACC follows the DCF's default rules at every year end, so it inherits them: a 5% equity risk premium in every year, book debt, interest over average debt as the cost of debt, and a beta of 1 where fewer than 60 monthly returns are stored by the year end: every fiscal year ending before 25 December 2021 (the prices start in December 2016) and the early public years of Airbnb, AppLovin, Constellation, CrowdStrike, Carvana, Cloudflare, Palantir, Snowflake and Uber, 417 of the 765 non-finance company-years (348 have a regression). Invested capital is book equity plus debt less cash, so goodwill from acquisitions counts as capital and years of buybacks can leave it at or below zero (6 company-years, with the reason). The growth check uses the explicit five years only; the terminal value's growth and reinvestment are not checked.
- The synthetic credit rating reads one published table, Damodaran's for large non-financial firms as of January 2026 (`data/reference/coverage_ratings.csv`, copied by hand on 2026-12-27; update it each January), and interest coverage alone, which a rating agency weighs beside size, profit stability and covenants. The latest year of 23 of the 76 non-finance companies has no rating (no interest expense line, interest of $0 or tagged negative, or no operating income line), and the backtest prices the debt of its 287 rated cases from 2017 to 2024 at the 2026 spreads, since earlier tables are not stored.
- The Beneish M-score (Beneish 1999, "The Detection of Earnings Manipulation", *Financial Analysts Journal* 55(5)) says whether a year's statements look like those of companies later caught manipulating earnings, not whether anyone did: of the 3 companies flagged on the latest fiscal year, Lowe's spent $10,088m on acquisitions (receivables from $94m to $1,090m) and Micron's revenue grew 3.6 times, and TJX and Costco are flagged on fiscal 2020, the year operating leases came onto their balance sheets. It needs all eight indices, so 49 of the 76 non-finance companies have none on the latest fiscal year, and it uses three stated substitutes for the paper's inputs: net income less operating cash flow for total accruals, depreciation and amortization for depreciation, and no short-term investments added to current assets (they are already in them).
- A bank's gross margin is "not available" by design. Citigroup's tagged 2016 to 2018 provision includes $101m (2018) of policyholder benefits; 2019 to 2025 come from its FY2021 to FY2025 10-Ks.
- Net interest margin uses the 10-Ks' average balance tables, read for 10 of 24 finance filers, 2019 to 2025 for each (70 figures, each year from the newest stored 10-K that prints it; JPMorgan's earlier years from the unlabelled page that continues its table, matched by row position and kept only because the rows above add up to the total; BNY's and Morgan Stanley's earliest year in each 10-K from a table of its own; Wells Fargo's and BNY's from the 10-K's Exhibit 13). Nothing before 2019: the earlier 10-Ks are stored for fiscal 2019 to 2022 only, so 2016 to 2018 read "not available" on the Trends card and in the ratios. The rule cannot read the FY2019 10-Ks of seven banks (each number on a line of its own puts the row of years more than 80 lines above the total); they are listed with that reason, and their years come from later 10-Ks. Where two 10-Ks print a year differently the newer wins (Citigroup 2020 and JPMorgan 2019, by $16m and $212m). The ten banks' earlier 10-Ks are fetched once (`python -m equity_desk.library --earlier`), not by the weekly refresh, and the Wells Fargo loans rule reads only the latest Exhibit 13. Goldman Sachs labels its total "Interest-earning assets" and Morgan Stanley a bare "Total" under an "Interest earning assets" heading; each label is read by a stated rule, and a total under any other label, or none (Interactive Brokers), reads "not available". Morgan Stanley prints a spread (0.9%), not a margin, so its 1.01% is checked only by hand. On reported net interest income it sits below taxable-equivalent margins (Bank of America 1.99% vs 2.01%, Wells Fargo 2023 3.03% vs 3.06%); Schwab's is 0.03 points above its printed 2.74%. AmEx tags no loans total, and Wells Fargo none since 2022: its 2024 and 2025 loans are read from its Exhibit 13 balance sheet, so its provision to average loans exists for 2025 only.
- Peers compare only the ratios the dictionary can compute: Interactive Brokers and Welltower report 7 of the 17 ratios and get no peers, and financial companies are compared on fewer ratios than the rest (a median of 10 of the 17 ratios for the 24 finance, insurance and real-estate companies against 13 for the other 76). The terminal value check's exit multiple is the median plain EV/EBITDA of whichever of the five nearest peers tag operating income, depreciation, debt and cash: of the 38 companies that get one, 4 rest on a single peer (Coca-Cola on Verizon, a telecom) and 8 on two, and the peers are chosen by financial profile, not industry. Year-5 EBITDA assumes depreciation keeps its last three years' share of revenue; the 12 companies of 51 that tag no depreciation get no EV/EBITDA.
- TTM growth starts in late 2022 (2023 for September years like Apple's and BlackRock's new CIK) and is "not available" on a year-earlier loss. Seven companies' 13 latest 10-Qs come from each filing's XBRL file, as the SEC company facts stop early (whole-registrant figures only). TTM gross and operating margin exist for 54 and 75 companies (many 10-Qs leave them untagged); TTM P/E is market cap / TTM net income (EPS does not add up).
- Splits come from the price data (41 events in 25 companies since December 2016), otherwise from a whole-number ratio: a 3-for-2 split before December 2016 would be among the 1,924 other revisions rather than the 78 split effects.
- The bridge takes balance-sheet book values (preferred stock and minority interests at carrying amount, not market value) and counts an untagged line as none. Finance lease obligations count only where the debt tags include them (Coca-Cola's do; Walmart's $6,761m sit under no debt tag), and TTM multiples take the bridge lines other than debt and cash from the latest 10-K.
- Derived short-term debt matches reported total current debt within 1% in only 53 of 85 company-years, so debt-based ratios are not strictly comparable across companies. Derived total liabilities differ from the reported figure by more than 1% in 11 of 704 checkable company-years.
- Yahoo's chart endpoint is unofficial and for personal use; Binance data is under Binance's terms. Neither is a licensed market data feed.
- The watchlist's risk card describes how prices moved in the window; volatility annualised by sqrt(252) or sqrt(365) assumes independent days, which real returns are not (calm and stormy stretches cluster), and a correlation or beta from one year moves a lot from year to year (Coca-Cola and SPY: 0.60 in 2022, -0.16 in 2026 on daily price returns). The two crypto pairs have closes from 28 March 2024 only, so their "All stored" window is shorter than the stocks'. Indicators use split-adjusted closes without dividends, from the 104 stored price series only; the watchlist shows the 1-month and 1-year total return beside the price change, the 1-day change stays a price change. Indicators describe past prices; they are not signals.
- Dividends come from Yahoo with the prices. Yahoo leaves AT&T's dividends before the 1.324 spin-off adjustment of 2022-04-11 as paid while restating its closes, so those 21 are divided by 1.324 by a stated rule (`dividends.NOT_RESTATED`); another such case would show only as a year outside the 10-K check's 5%. The 10-K check counts ex-dates in the fiscal year while the cash flow statement counts payments, and 39 of its 119 mismatches are not explained by its rules.
- The filing library holds only the latest 10-K and 10-Q of each company, with the Exhibit 13 of the four 10-Ks that file one; refreshing all 100 takes `python -m equity_desk.library` (about 53 seconds in the last run, which made 100 network requests and read the other documents from the cache). The search matches words, not meaning, and with the full library the app spends about 9 seconds building the index when it starts.
- The assistant recognises companies, lines, ratios and years by word lists, and its source check guards numbers and quotations, not meaning. The model mode is untested against a real model here.
- The evaluation suite's 500 generated questions come from templates, so they measure the assistant on those phrasings and the 40 hand-written ones, not on free-form questions, in the extractive mode only. The gate compares with the frozen scores, so a check that already fails (the 44 identities) stays allowed.
- The Airflow DAGs were run offline only, so a scheduled run with real downloads has not been timed. The Treasury curves fetched run from 2017 to the year of the run date, and the DCF and residual income cards give the date of the 10-year yield and call it stale when it is more than 10 business days older than the latest stored close; business days are Monday to Friday less the bond market's holidays (SIFMA's recommended full closes, made by their stated rules in `bond_calendar.py` and checked against every stored Treasury curve date from 2017 to 2026). The 2027 holidays follow the same rules and were not checked against SIFMA's 2027 table, which could not be read here. The price gap check uses the same calendar and allows one missing business day, because the stock exchange closes on a few days the bond market opens (Good Friday 2021, 2023 and 2026, 9 January 2025); it has no stock exchange calendar of its own.
- The exported workbook is recalculated in the tests by the `formulas` package only. It was not opened in Microsoft Excel or run through LibreOffice here; openpyxl saves formulas without their results and the file asks to be recalculated on opening, so a viewer that does not calculate (a file preview, pandas) shows empty cells. The Sources sheet lists the stored records behind the inputs; the assumption rules themselves (three-year sums, the median ROE) are computed in Python and typed into Inputs with their working, not rebuilt as formulas.
- The printable summary shows the DCF at the defaults derived from the filings, not at sliders moved in the Company view, and its one-page fit is checked in headless Chrome only; Firefox and Safari print with their own engines and were not tried. Accessibility is checked by axe-core and a scripted keyboard walk, not by a person with a screen reader such as NVDA or VoiceOver. The charts stay unreadable without sight; the data table under each is the alternative (the watchlist sparklines and a revision's step chart have none, their numbers sit beside them). `assets/a11y.js` adds labels and tab-bar keys Dash 4 and dash-bootstrap-components leave out, so a library upgrade can undo it (the CI check would then fail).

## What I learned

The counts below come from `python -m equity_desk.xbrl_normalise` (tag drift and revisions over the committed extract)
and `results/benchmark.json` (coverage). `tests/test_tag_drift_revisions.py` recomputes them and fails if this section quotes a different number.

**The same line item moves between XBRL tags.** Apple's revenue is filed under three tags in successive 10-Ks: `SalesRevenueNet` in the FY2016 and FY2017 reports, `Revenues` in the FY2018 report, and `RevenueFromContractWithCustomerExcludingAssessedTax` from FY2019, when the new revenue standard (ASC 606) took effect. Across the universe, 41 of 100 companies report revenue under more than one tag over the years, and 352 of 3,328 company-concept pairs change tag at least once. A pipeline that reads one fixed tag would show revenue stopping in 2018 for these companies. That is why the concept dictionary lists several tags per concept in priority order and the app shows the tag it used next to every figure. Order matters too: reading Interactive Brokers' fee-only contract revenue before its `RevenuesNetOfInterestExpense` put its FY2025 net margin at 179%.

**A figure for a past year is not fixed once it is filed.** Each 10-K repeats
the previous years as comparative columns, and those repeats do not always
match what was first filed. 2,002 of 30,482 (6.6%) reported figures (one
per company, concept and year) differ between the first filing and the
latest one under the same tag, in 94 of the 100 companies. 1,398 of these move by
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

**Missing data has to stay missing.** On the latest fiscal year the 25 core concepts
are 83.3% covered (80.4% from reported tags alone; 71 derived values fill part of the gap by stated rules such as total liabilities = total
liabilities and equity - equity), and only 4 of the 100 companies report all
25. Finance, insurance and real estate is the thinnest division (68.2% against
92.3% for manufacturing) because a bank's statements have no cost of revenue
or gross profit to tag (net revenue already deducts interest, its main
cost). Filling a gap with zero would look like a real figure: a zero cost of
revenue gives a 100% gross margin, and a zero debt makes debt to equity look excellent. Every missing figure is
therefore shown as "not available", sorts last in the screener and fails a
filter only when the user asks, and the DCF card leaves an assumption empty
with the reason instead of guessing; that is why the default DCF is complete
for 55 of the 100 companies. A derived figure is labelled as derived and
shows its formula. The same habit applies to checks: the 44 accounting identities that fail in the evaluation suite are listed with both sides
rather than dropped, because they show where a filer's tagging leaves a line out.

## Next steps

These follow from the limitations above:

1. Time a scheduled Airflow run with real downloads.
