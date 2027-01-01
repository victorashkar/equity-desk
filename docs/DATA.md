# Data sources

All data is public and fetched by `python -m equity_desk.fetch`. Full responses
are cached under `data/raw/` (not committed). A trimmed extract is committed
under `data/extract/` so tests and CI run offline. `data/extract/manifest.json`
lists every extract file with its exact source URL and retrieval timestamp.

The committed extract was retrieved on **2026-12-22**; the exchange rates were
added on 2026-12-30 and the CFTC's futures positions on 2026-12-31
(the manifest's timestamps are in UTC, so that file reads 2027-01-01).

| Source | URL pattern | Licence / terms | What is kept in the extract |
|---|---|---|---|
| SEC EDGAR XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | US government public data, free reuse. SEC fair-access policy: at most 10 requests per second and a descriptive User-Agent. | Facts from annual reports (10-K, 10-K/A, 10-KT) for the us-gaap tags in `src/equity_desk/concepts.py` (including the tags its derivations read), plus the cover-page share count, for periods ending on or after 2016-01-01; and facts from quarterly reports (10-Q, 10-Q/A) for the tags of the 16 quarterly concepts (`QUARTERLY_CONCEPTS`, for trailing twelve-month figures) for periods ending on or after 2021-01-01. Each fact keeps its period, value, accession number, form and filing date; SEC's `fy`, `fp` and `frame` fields are dropped. |
| SEC EDGAR submissions | `https://data.sec.gov/submissions/CIK##########.json` | US government public data, free reuse | Company name, SIC code and description, fiscal year end, and the 40 most recent 10-K and 10-Q filings (accession number, dates, primary document). |
| SEC ticker map | `https://www.sec.gov/files/company_tickers.json` | US government public data, free reuse | Rows for the universe tickers. The full map is used to choose the universe. |
| US Treasury daily par yield curve | `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv` | US government public data, free reuse | The full CSV for each year from 2017 to the year of the run date (the committed extract, fetched in December 2026, ends with 2026), every maturity as published; a new year whose file has no rows yet is skipped and listed. The years before 2025 give the 10-year yield on the filing date of each 10-K in the valuation backtest; `python -m equity_desk.fetch --treasury-only` fetches just these files. |
| US Treasury Reporting Rates of Exchange (Fiscal Data API) | `https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/rates_of_exchange?fields=...&filter=record_date:gte:2015-06-30&sort=...&page[number]=1&page[size]=10000` | US government public data, free reuse, no key | One rate per country and currency at each calendar quarter end, in units of foreign currency per US dollar, as published: every country from 2015-06-30 to 2026-09-30 in `data/extract/fx/rates_of_exchange.csv` (8,509 rows, 202 of them amendments with a later effective date, 409 KB), retrieved 2026-12-30 by `python -m equity_desk.fetch --exchange-rates` in one request. The number of rows is checked against the count the API gives. See "Exchange rates" below. |
| CFTC Commitments of Traders, Traders in Financial Futures, futures only (Public Reporting Environment, dataset `gpe5-46if`) | `https://publicreporting.cftc.gov/resource/gpe5-46if.json?$select=...&$where=cftc_contract_market_code in (...) and report_date_as_yyyy_mm_dd >= '2020-12-01'&...` | US government public data, free reuse, no key | Eight CME currency futures: open interest and the long and short positions of asset managers and leveraged funds, as published, with the times the CFTC's database created and last changed each row: 2,552 rows from 2020-12-01 to 2026-12-28 in `data/extract/cftc/tff_currency_futures.csv` (480 KB), retrieved 2026-12-31 by `python -m equity_desk.fetch --positioning` in one request with a generic User-Agent. See "Futures positions" below. |
| Yahoo Finance chart endpoint | `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=10y&interval=1d&events=div|split` | Unofficial endpoint for personal, non-commercial use. Not a licensed feed. | Ten years of daily open, high, low, close, split-adjusted close and volume for all 100 companies in `data/universe.csv`, SPY and QQQ, and split events (41 in 25 companies, among them AAPL 4-for-1 on 2020-08-31, WMT 3-for-1 on 2024-02-26 and BKNG 25-for-1 on 2026-04-06; Yahoo also records spin-offs, GE's reverse split and SCCO's stock dividends as fractional splits). All retrieved 2026-12-24, each series ending on the date in its manifest entry's "until"; `python -m equity_desk.fetch --prices` fetches just these files. The same responses carry the cash dividends, written to `prices/{symbol}_dividends.json` (ex-date and amount per share on the closes' split basis; 3,149 dividends of 85 symbols); the request asked for `events=div|split` from 2026-12-28, when all 102 series were fetched again with `--hold-end`, every close unchanged (the dividend-adjusted `adj_close` of 85 series and the volume of the last rows of 22 moved slightly, as Yahoo restates them). |
| SEC EDGAR 10-Q XBRL instances | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}_htm.xml` | US government public data, free reuse; same fair-access policy | Only where a company's company facts stop at an earlier 10-Q: the 10-Qs of its submissions list filed after the latest filing in the company facts (`src/equity_desk/xbrl_instance.py`). From each filing's extracted XBRL instance, the US dollar facts of the quarterly concepts' tags that describe the registrant as a whole (no segment, so no subsidiary or business-segment figures), with the filing's accession number and filing date. 13 filings of 7 companies (Citigroup 3, Duke Energy, NextEra, Prologis and Southern 2 each, Constellation and Williams 1 each), retrieved 2026-12-24 by `python -m equity_desk.fetch --instances` in 26 requests (the filing folder's index.json and the instance each), written to `data/extract/sec/xbrl10q_<ticker>_<accession>.json` (89 KB in all) with a manifest entry naming the instance URL. |
| SEC EDGAR 10-K and 10-Q XBRL instances, cover page per share class | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{instance}.xml`, the filings found through `https://data.sec.gov/submissions/CIK##########.json` and its older pages | US government public data, free reuse; same fair-access policy | Only for the 15 companies whose cover page gives one share count per class, which the company facts drop (`python -m equity_desk.fetch --cover-classes`, retrieved 2026-12-26): for every 10-K, 10-KT and 10-Q filed since 2016 (579 filings), each `dei:EntityCommonStockSharesOutstanding` fact with its class member, context and date, and Visa's tagged `CommonStockConversionRate` facts, kept with the accession, form, filing date and instance URL in `data/extract/sec/coverclasses_{ticker}.json`. One Airbnb 10-K (0001559720-21-000010) has no XBRL instance and gives no count. `share_classes.py` sums the classes on the basis each company's rule states. |
| SEC EDGAR 10-K XBRL instances and linkbases, revenue and profit by segment | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{instance}.xml` and the filing's `_pre.xml` and `_lab.xml` (or its `.xsd` where the linkbases are embedded), found through the folder's `index.json` | US government public data, free reuse; same fair-access policy | For all 100 companies (`python -m equity_desk.fetch --segments`): every 10-K and 10-KT filed since 2019-01-01 (778 filings), the full-year revenue facts (the revenue concept's tags) with a member on `srt:StatementBusinessSegmentsAxis`, `srt:ProductOrServiceAxis` or `srt:StatementGeographicalAxis`, alone or with a `ConsolidationItemsAxis` member, plus the filing's own undimensioned revenue; the operating income, income before tax and net income facts on the business segment axis, the same measures on a reconciling `ConsolidationItemsAxis` member, and their undimensioned totals (`profit_facts`, `profit_totals`); the presentation roles that list those members and their terse and standard labels. Kept with the accession, form, filing date, instance and linkbase URLs and retrieval time in `data/extract/sec/segments_{ticker}.json` (13 MB). The company facts drop every fact with a dimension, so none of these are there. One Airbnb 10-K (0001559720-21-000010) has no XBRL instance. `segments.py` chooses the breakdown and the counted rows; `raw.segment_facts` holds 27,491 revenue facts and 7,042 profit facts. |
| SEC EDGAR 10-K inline XBRL | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}.htm` | US government public data, free reuse; same fair-access policy | Only for finance, insurance and real-estate filers (SIC 6000 to 6799) whose latest 10-K uses a filer extension tag the concept dictionary needs (`EXTENSION_TAGS` in `src/equity_desk/concepts.py`): the registrant-level, full-year values of those tags from the 10-K's inline XBRL, with its accession number and filing date. The SEC company facts carry us-gaap tags only, so these values are missing there. Where the latest 10-K holds such a tag, the earlier 10-Ks (found in the older pages of the company's EDGAR submissions, `https://data.sec.gov/submissions/CIK##########-submissions-NNN.json`) are read the same way, newest first, until every fiscal year that tags provision parts but no total is covered. Five files today, all Citigroup's other-assets provision (`c:FinancingReceivableOtherAssetsCreditLossExpenseReversal`): its FY2025 10-K `c-20251231.htm` (0000831001-26-000011, FY2023 to FY2025) and its FY2024 to FY2021 10-Ks (0000831001-25-000067, -24-000033, -23-000037, -22-000036), which add 2022 back to 2019, each written to `data/extract/sec/xbrl10k_C_<accession>.json` by `python -m equity_desk.fetch --extensions` from the cached document, with a manifest entry naming the document URL. |
| SEC EDGAR filing documents | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}` | US government public data, free reuse; same fair-access policy | `python -m equity_desk.library` downloads the primary HTML document of the latest original 10-K and latest original 10-Q in each company's submissions list (amendments are skipped). The text, split into sections and passages, is written as one gzipped JSON-lines file per filing whose first line holds the URL, accession number, dates and retrieval time. For each latest 10-K the filing index page (`{accession}-index.html` in the same folder) is read too, and a document of type EX-13 or EX-13.n (the annual report, where Wells Fargo, BNY, Progressive and IBM print their MD&A and statements) is stored as its own file `<ticker>_10-K_<accession>_EX-13.jsonl.gz` with the exhibit named. All 100 companies go to `data/library/` (committed, 200 filings and 4 Exhibit 13 documents, 100,206 passages, 25 MB); the files of the five hand-checked companies are also copied to `data/extract/filings/` (10 filings, 3,708 passages, 1.1 MB) for the fast benchmark and the tests that need only those five. `data/extract/filings/library_summary.json` lists all 200 fetched filings with the sections found and passage counts, but not their text. |
| Banks' average balance tables (derived from the filing documents above) | the 10-K's URL, kept per figure | as the filing documents | `python -m equity_desk.average_balances` reads the latest 10-K text (and, where the 10-K's own document has no table, its Exhibit 13) of each finance, insurance and real-estate filer in `data/library/` and writes `data/extract/average_balances.json`: each average interest-earning assets figure read from the 'Total interest-earning assets' (or 'Total earning assets'; Goldman Sachs's 'Interest-earning assets'; Morgan Stanley's 'Total' under an 'Interest earning assets' heading) row of its average balance table, and the loans line of each Exhibit 13 balance sheet, with the accession, section, passage id, the line and year header as printed, the column and unit; and each 10-K where no row fits, with the reason. Nothing is downloaded: the fundamentals refresh writes it again after the library. 26 figures from 10 of 24 finance filers' 10-Ks (Wells Fargo's and BNY's from Exhibit 13) and 4 loans figures (Wells Fargo and BNY, 2024 and 2025). |
| Binance public market data | `https://data-api.binance.vision/api/v3/klines?symbol={pair}&interval=1d&limit=1000` | Binance terms of use, personal non-commercial use | 1000 closed daily candles for BTCUSDT and ETHUSDT. The still-open candle of the current day is dropped. |

## Universe

`python -m equity_desk.universe` chooses about 100 large US filers from the SEC
ticker map by this rule (code: `src/equity_desk/universe.py`):

1. Walk `company_tickers.json` in its published order. SEC does not document
   the order, but it lists the largest companies by market value first.
2. Take each company (CIK) once; further share classes are skipped.
3. Keep a company if its submissions show a US business address (a state or
   DC), a Form 10-K filed in the 400 days before the ticker map was retrieved,
   and an SIC code. Foreign private issuers file 20-F or 40-F and drop out.
4. At most 25 companies per SIC division, so manufacturing (which would
   otherwise take 51 of the first 100) cannot fill the list.
5. Stop at 100.

On the 2026-12-22 ticker map the walk reached rank 202 and chose 100 companies:
Mining 2, Construction 1, Manufacturing 25, Transportation, communications and
utilities 15, Wholesale 1, Retail 10, Finance, insurance and real estate 24,
Services 22. The list is in `data/universe.csv` and the 103 skipped companies,
each with its reason, in `data/universe_skipped.csv` (58 for a business
address outside the US, 41 for the manufacturing cap, 4 with no recent 10-K).
The five hand-checked fixture companies from `docs/DESIGN.md` are inside the
universe by the rule itself:

| Ticker | CIK | Company | Fiscal year ends |
|---|---|---|---|
| AAPL | 320193 | Apple Inc. | last Saturday of September |
| MSFT | 789019 | Microsoft Corp. | 30 June |
| KO | 21344 | The Coca-Cola Company | 31 December |
| JNJ | 200406 | Johnson & Johnson | Sunday nearest 31 December |
| WMT | 104169 | Walmart Inc. | 31 January |

## Download size and rate

`data/extract/fetch_stats.json` records the SEC part of the fetch that made the
extract: 201 documents (ticker map plus company facts and submissions for 100
companies), 190 network requests (the five fixture companies came from the
cache) in 26.2 seconds, and at most 8 requests in any one second. The client
spaces requests at 8 per second, below SEC's limit of 10. The trimmed SEC part
of the extract was about 10 MB; keeping the 10-Q facts since 2024 for the
quarterly concepts (re-trimmed from the same cached responses with
`python -m equity_desk.fetch --retrim`, no download, so the retrieval dates
are unchanged) brought it to about 14 MB, and keeping them from 2021 to about
18 MB (8.7 MB of 10-Q facts, against 4.0 MB from 2024). The 13 10-Q XBRL
instances add 89 KB to the extract; the full instances cached in `data/raw`
are 3 to 17 MB each (Citigroup's are the largest).

The filing documents were fetched on 2026-12-22 by `python -m equity_desk.library
--refresh`: 200 documents for 100 companies, 200 network requests in 90.0 seconds,
at most 5 in any one second (recorded in `library_summary.json`).

The prices were fetched again on 2026-12-24 with ten years instead of five
(`python -m equity_desk.fetch --prices --hold-end`): 102 symbols, 102 requests
over the network in 50.7 seconds, at most 2 in any one second (the client's
stated rate for this unofficial endpoint). `--hold-end` cut each series at the
last date of the five-year file it replaced and wrote that date as "until" in
its manifest entry: 2026-12-21 for AAPL, JNJ, KO, MSFT, WMT, SPY and QQQ (fetched
on 2026-12-22 the first time), 2026-12-23 for the other 95. The closes of every
day the two downloads share are identical, so the latest close behind every
valuation did not change. It stored 248,999 daily rows from 2016-12-27 to
2026-12-23; the checks found no gap of more than 4 days, 7 jumps above 40%
(AppLovin once, Carvana six times) and 41 splits. Then `python -m equity_desk.fetch
--prices --offline` rebuilt every file from the cache with the same bytes; the
Yahoo part of `fetch_stats.json` records that run (102 from the cache, 0
requests, 3.9 seconds). The Treasury files for 2017 and 2018 were added the
same day (`python -m equity_desk.fetch --treasury-only`) for the backtest's
earliest filings. The price CSVs and split files take about 31 MB.

On 2026-12-28 the request became `events=div|split` and all 102 series were
fetched again with `--hold-end` (102 requests in 50.7 seconds, at most 2 in
any one second), keeping the same "until" dates. Every open, high, low and
close is unchanged; Yahoo had moved the dividend-adjusted `adj_close` of 85
series (it rescales the whole column for each new dividend, which the
project does not use) and the volume of some of the last rows of 22. The
responses added 3,149 cash dividends of 85 symbols, written to
`prices/{symbol}_dividends.json` (about 160 KB). `python -m equity_desk.fetch
--prices --offline` then rebuilt every file from the cache with the same
bytes, which is the run `fetch_stats.json` records (102 from the cache, 0
requests, 4.2 seconds).

## Exchange rates

Used for one thing: splitting the change in a country's dollar revenue into the
exchange rate and sales in local currency (`mart.fiscal_year_rates`,
`mart.currency_effects`; the rules are at the top of
`src/equity_desk/exchange_rates.py`, a worked example in docs/HOW_IT_WORKS.md,
section 2).

- **Which currency.** `data/reference/country_currencies.csv`, written by hand,
  gives the currency of each single-country XBRL member, with the dates it
  holds for and company-specific rows where a company's line covers more than
  the country (Apple, AMD, NVIDIA and GE for China). A member that is not
  listed gets no currency.
- **Which Treasury row.** `data/reference/treasury_rate_names.csv` lists the
  Treasury's names for each currency. All euro countries read the Euro Zone row.
- **Amendments.** The Treasury amends a rate when a currency moves 10% or more
  within a quarter. The amended row has the same `record_date` and a later
  `effective_date`; a rate is read only for days on or after its
  `effective_date`.
- **Average.** Five quarter ends bound a fiscal year; the first and last have half
  weight, and each reads the latest rate on or before it. The dates are those of the
  10-Qs where all four quarters are stored (138 of 280 company-years), else
  month ends (97), else 13-week steps back from the year end (45).
- **Lag.** There is one rate a quarter, so a 52 or 53 week year that ends a few
  days before a calendar quarter end reads the rate of the quarter before. In
  66 of the 280 company-years at least one of the five rates is more than 45 days
  old, at most 91.
- **What is published oddly.** Zimbabwe's rate of 2019-09-30 is printed as 0.0 and
  the Czech koruna of 2018-12-31 twice, with the same rate. Both are kept as
  published; no stored 10-K has a line for either country, and the schema test
  on positive rates covers the currencies that are read.
- **Coverage.** Of 2,642 geography parts in the 10-Ks of 76 companies, 617 (29
  companies) are split. The others are regions or groups (1,334), US dollars (512), without
  a year before (104), more than one currency (53) or eliminations and
  corporate items (22).
- **Age.** The rates were added on 2026-12-30, after the rest of the extract
  (2026-12-22), and change once a quarter, so they are not in the freshness
  report, whose limits are days. The validate step prints the latest quarter
  end instead.

## Futures positions

Used for one thing: how leveraged funds and asset managers are positioned in
the currencies a company sells in (`mart.futures_positioning`; the rules are at
the top of `src/equity_desk/positioning.py`, a worked example in
docs/HOW_IT_WORKS.md, section 2).

- **Names and codes.** Checked on 2026-12-31 against the CFTC's list of variable
  names for this report (`HistoricalViewable/cotvariablestfm.html` on cftc.gov)
  and the dataset's own columns. The list says `Lev_Money_Positions_Long_All`;
  the API drops the `_All` for asset managers and leveraged money. The contract codes
  are in `data/reference/cftc_contracts.csv`, and `validate` checks that every
  row's contract size and currency are the ones listed there.
- **When a report was known.** The release schedule on cftc.gov says Wednesday and
  Friday since December 2026 (Monday's and Wednesday's positions); before that it
  was Friday for Tuesday's, later around holidays, and weeks later after the 2025
  shutdown. The extract keeps `:created_at` and `:updated_at` of each row, and
  the later of the two is the known date. They match the schedule for every date
  compared in `tests/test_positioning.py`. In the CFTC's own special
  announcement the report of 2025-12-23 is down for 2025-12-29; the database has
  2025-12-31, and the later day is used.
- **The first rows.** The database was filled on 2022-09-13, so the 93 reports
  before it carry that day: later than their real release, never earlier. No z-score
  is dated on it, since the first with 104 reports behind it is of 2022-12-02.
- **One correction.** The report of 2022-10-04 was changed on 2022-10-14, so it
  counts from then.
- **Two a week.** The first report of each calendar week is used (318 weeks); the
  second is stored.
- **A reload would be refused.** If the CFTC rebuilt its database, every old row
  would carry one new date. `validate` stops when more than two reports of a
  contract share a day other than 2022-09-13.
- **Age.** Fetched with the weekly fundamentals run. The card prints the report's
  day and its publication date.

## Refreshing

```bash
export SEC_USER_AGENT="Your Name your.email@example.com"   # SEC asks for a contact
python -m equity_desk.universe         # re-apply the universe rule (optional)
python -m equity_desk.fetch            # uses data/raw cache where present
python -m equity_desk.fetch --refresh  # download again what can change; filed documents come from the cache
python -m equity_desk.fetch --retrim   # after a concept dictionary change: re-trim the company
                                       # facts from data/raw, no network, same retrieval dates
python -m equity_desk.fetch --prices   # ten years of Yahoo prices for every company, 2 per second
python -m equity_desk.fetch --prices --hold-end  # the same, each series ending where the stored one does
python -m equity_desk.fetch --prices --offline  # rebuild them from data/raw only, no network
python -m equity_desk.fetch --exchange-rates  # only the Treasury exchange rates, one request
python -m equity_desk.fetch --positioning  # only the CFTC futures positions, one request
python -m equity_desk.library          # latest 10-K and 10-Q text, passages for all companies
python -m equity_desk.average_balances # banks' average interest-earning assets from that text
python -m equity_desk.refresh --scope market --force        # what the daily Airflow DAG does
python -m equity_desk.refresh --scope fundamentals --force  # what the weekly one does
```

## Rules this project follows

- A figure that is not in the filings is shown as "not available". It is never
  estimated, interpolated or replaced with zero.
- Prices are stored as published. Days the feed leaves empty stay empty.
- Nothing here is synthetic, except the small hand-made dictionaries inside the
  unit tests, which are labelled as such in the test code.
