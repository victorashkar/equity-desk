# Data sources

All data is public and fetched by `python -m equity_desk.fetch`. Full responses
are cached under `data/raw/` (not committed). A trimmed extract is committed
under `data/extract/` so tests and CI run offline. `data/extract/manifest.json`
lists every extract file with its exact source URL and retrieval timestamp.

The committed extract was retrieved on **2026-12-22**; the exchange rates were
added on 2026-12-30 and the G10 macro series on 2027-01-01.

| Source | URL pattern | Licence / terms | What is kept in the extract |
|---|---|---|---|
| SEC EDGAR XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | US government public data, free reuse. SEC fair-access policy: at most 10 requests per second and a descriptive User-Agent. | Facts from annual reports (10-K, 10-K/A, 10-KT) for the us-gaap tags in `src/equity_desk/concepts.py` (including the tags its derivations read), plus the cover-page share count, for periods ending on or after 2016-01-01; and facts from quarterly reports (10-Q, 10-Q/A) for the tags of the 16 quarterly concepts (`QUARTERLY_CONCEPTS`, for trailing twelve-month figures) for periods ending on or after 2021-01-01. Each fact keeps its period, value, accession number, form and filing date; SEC's `fy`, `fp` and `frame` fields are dropped. |
| SEC EDGAR submissions | `https://data.sec.gov/submissions/CIK##########.json` | US government public data, free reuse | Company name, SIC code and description, fiscal year end, and the 40 most recent 10-K and 10-Q filings (accession number, dates, primary document). |
| SEC ticker map | `https://www.sec.gov/files/company_tickers.json` | US government public data, free reuse | Rows for the universe tickers. The full map is used to choose the universe. |
| US Treasury daily par yield curve | `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv` | US government public data, free reuse | The full CSV for each year from 2017 to the year of the run date (the committed extract, fetched in December 2026, ends with 2026), every maturity as published; a new year whose file has no rows yet is skipped and listed. The years before 2025 give the 10-year yield on the filing date of each 10-K in the valuation backtest; `python -m equity_desk.fetch --treasury-only` fetches just these files. |
| US Treasury Reporting Rates of Exchange (Fiscal Data API) | `https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/rates_of_exchange?fields=...&filter=record_date:gte:2015-06-30&sort=...&page[number]=1&page[size]=10000` | US government public data, free reuse, no key | One rate per country and currency at each calendar quarter end, in units of foreign currency per US dollar, as published: every country from 2015-06-30 to 2026-09-30 in `data/extract/fx/rates_of_exchange.csv` (8,509 rows, 202 of them amendments with a later effective date, 409 KB), retrieved 2026-12-30 by `python -m equity_desk.fetch --exchange-rates` in one request. The number of rows is checked against the count the API gives. See "Exchange rates" below. |
| Yahoo Finance chart endpoint | `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=10y&interval=1d&events=div|split` | Unofficial endpoint for personal, non-commercial use. Not a licensed feed. | Ten years of daily open, high, low, close, split-adjusted close and volume for all 100 companies in `data/universe.csv`, SPY and QQQ, and split events (41 in 25 companies, among them AAPL 4-for-1 on 2020-08-31, WMT 3-for-1 on 2024-02-26 and BKNG 25-for-1 on 2026-04-06; Yahoo also records spin-offs, GE's reverse split and SCCO's stock dividends as fractional splits). All retrieved 2026-12-24, each series ending on the date in its manifest entry's "until"; `python -m equity_desk.fetch --prices` fetches just these files. The same responses carry the cash dividends, written to `prices/{symbol}_dividends.json` (ex-date and amount per share on the closes' split basis; 3,149 dividends of 85 symbols); the request asked for `events=div|split` from 2026-12-28, when all 102 series were fetched again with `--hold-end`, every close unchanged (the dividend-adjusted `adj_close` of 85 series and the volume of the last rows of 22 moved slightly, as Yahoo restates them). |
| SEC EDGAR 10-Q XBRL instances | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}_htm.xml` | US government public data, free reuse; same fair-access policy | Only where a company's company facts stop at an earlier 10-Q: the 10-Qs of its submissions list filed after the latest filing in the company facts (`src/equity_desk/xbrl_instance.py`). From each filing's extracted XBRL instance, the US dollar facts of the quarterly concepts' tags that describe the registrant as a whole (no segment, so no subsidiary or business-segment figures), with the filing's accession number and filing date. 13 filings of 7 companies (Citigroup 3, Duke Energy, NextEra, Prologis and Southern 2 each, Constellation and Williams 1 each), retrieved 2026-12-24 by `python -m equity_desk.fetch --instances` in 26 requests (the filing folder's index.json and the instance each), written to `data/extract/sec/xbrl10q_<ticker>_<accession>.json` (89 KB in all) with a manifest entry naming the instance URL. |
| SEC EDGAR 10-K and 10-Q XBRL instances, cover page per share class | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{instance}.xml`, the filings found through `https://data.sec.gov/submissions/CIK##########.json` and its older pages | US government public data, free reuse; same fair-access policy | Only for the 15 companies whose cover page gives one share count per class, which the company facts drop (`python -m equity_desk.fetch --cover-classes`, retrieved 2026-12-26): for every 10-K, 10-KT and 10-Q filed since 2016 (579 filings), each `dei:EntityCommonStockSharesOutstanding` fact with its class member, context and date, and Visa's tagged `CommonStockConversionRate` facts, kept with the accession, form, filing date and instance URL in `data/extract/sec/coverclasses_{ticker}.json`. One Airbnb 10-K (0001559720-21-000010) has no XBRL instance and gives no count. `share_classes.py` sums the classes on the basis each company's rule states. |
| SEC EDGAR 10-K XBRL instances and linkbases, revenue and profit by segment | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{instance}.xml` and the filing's `_pre.xml` and `_lab.xml` (or its `.xsd` where the linkbases are embedded), found through the folder's `index.json` | US government public data, free reuse; same fair-access policy | For all 100 companies (`python -m equity_desk.fetch --segments`): every 10-K and 10-KT filed since 2019-01-01 (778 filings), the full-year revenue facts (the revenue concept's tags) with a member on `srt:StatementBusinessSegmentsAxis`, `srt:ProductOrServiceAxis` or `srt:StatementGeographicalAxis`, alone or with a `ConsolidationItemsAxis` member, plus the filing's own undimensioned revenue; the operating income, income before tax and net income facts on the business segment axis, the same measures on a reconciling `ConsolidationItemsAxis` member, and their undimensioned totals (`profit_facts`, `profit_totals`); the presentation roles that list those members and their terse and standard labels. Kept with the accession, form, filing date, instance and linkbase URLs and retrieval time in `data/extract/sec/segments_{ticker}.json` (13 MB). The company facts drop every fact with a dimension, so none of these are there. One Airbnb 10-K (0001559720-21-000010) has no XBRL instance. `segments.py` chooses the breakdown and the counted rows; `raw.segment_facts` holds 27,491 revenue facts and 7,042 profit facts. |
| SEC EDGAR 10-K inline XBRL | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}.htm` | US government public data, free reuse; same fair-access policy | Only for finance, insurance and real-estate filers (SIC 6000 to 6799) whose latest 10-K uses a filer extension tag the concept dictionary needs (`EXTENSION_TAGS` in `src/equity_desk/concepts.py`): the registrant-level, full-year values of those tags from the 10-K's inline XBRL, with its accession number and filing date. The SEC company facts carry us-gaap tags only, so these values are missing there. Where the latest 10-K holds such a tag, the earlier 10-Ks (found in the older pages of the company's EDGAR submissions, `https://data.sec.gov/submissions/CIK##########-submissions-NNN.json`) are read the same way, newest first, until every fiscal year that tags provision parts but no total is covered. Five files today, all Citigroup's other-assets provision (`c:FinancingReceivableOtherAssetsCreditLossExpenseReversal`): its FY2025 10-K `c-20251231.htm` (0000831001-26-000011, FY2023 to FY2025) and its FY2024 to FY2021 10-Ks (0000831001-25-000067, -24-000033, -23-000037, -22-000036), which add 2022 back to 2019, each written to `data/extract/sec/xbrl10k_C_<accession>.json` by `python -m equity_desk.fetch --extensions` from the cached document, with a manifest entry naming the document URL. |
| SEC EDGAR filing documents | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession without dashes}/{primary document}` | US government public data, free reuse; same fair-access policy | `python -m equity_desk.library` downloads the primary HTML document of the latest original 10-K and latest original 10-Q in each company's submissions list (amendments are skipped). The text, split into sections and passages, is written as one gzipped JSON-lines file per filing whose first line holds the URL, accession number, dates and retrieval time. For each latest 10-K the filing index page (`{accession}-index.html` in the same folder) is read too, and a document of type EX-13 or EX-13.n (the annual report, where Wells Fargo, BNY, Progressive and IBM print their MD&A and statements) is stored as its own file `<ticker>_10-K_<accession>_EX-13.jsonl.gz` with the exhibit named. All 100 companies go to `data/library/` (committed, 200 filings and 4 Exhibit 13 documents, 100,206 passages, 25 MB); the files of the five hand-checked companies are also copied to `data/extract/filings/` (10 filings, 3,708 passages, 1.1 MB) for the fast benchmark and the tests that need only those five. `data/extract/filings/library_summary.json` lists all 200 fetched filings with the sections found and passage counts, but not their text. |
| Banks' average balance tables (derived from the filing documents above) | the 10-K's URL, kept per figure | as the filing documents | `python -m equity_desk.average_balances` reads the latest 10-K text (and, where the 10-K's own document has no table, its Exhibit 13) of each finance, insurance and real-estate filer in `data/library/` and writes `data/extract/average_balances.json`: each average interest-earning assets figure read from the 'Total interest-earning assets' (or 'Total earning assets'; Goldman Sachs's 'Interest-earning assets'; Morgan Stanley's 'Total' under an 'Interest earning assets' heading) row of its average balance table, and the loans line of each Exhibit 13 balance sheet, with the accession, section, passage id, the line and year header as printed, the column and unit; and each 10-K where no row fits, with the reason. Nothing is downloaded: the fundamentals refresh writes it again after the library. 26 figures from 10 of 24 finance filers' 10-Ks (Wells Fargo's and BNY's from Exhibit 13) and 4 loans figures (Wells Fargo and BNY, 2024 and 2025). |
| Binance public market data | `https://data-api.binance.vision/api/v3/klines?symbol={pair}&interval=1d&limit=1000` | Binance terms of use, personal non-commercial use | 1000 closed daily candles for BTCUSDT and ETHUSDT. The still-open candle of the current day is dropped. |
| CoinGecko API (Demo plan, free key) | `https://api.coingecko.com/api/v3/coins/{id}/market_chart?...` and `.../coins/{id}?...` | CoinGecko API terms: a copy may be kept, not passed on; attribution required | **Nothing.** Kept only on the machine whose key fetched it. See "Bitcoin and ether from CoinGecko" below. |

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

## Rates, growth, inflation and exchange rates of the G10 currencies

`python -m equity_desk.fetch --macro` fetches the United States and the nine other
G10 currencies (`src/equity_desk/macro.py`; `mart.macro_monthly`; worked example in
docs/HOW_IT_WORKS.md, "Known on"). Retrieved 2027-01-01. Two sources:

- **FRED API**, Federal Reserve Bank of St. Louis (`https://api.stlouisfed.org/fred/`),
  49 series with every vintage since 2013. It needs a free key, read from the
  environment variable `FRED_API_KEY` only. FRED takes the key in the address; the
  client adds it as the request is sent, and the cache, the manifest, the logs and
  error messages hold the address without it. Without the key FRED is skipped with
  a message and the committed files stay. At most 1.8 requests a second (FRED
  allows 120 a minute).
- **OECD data API** (`https://sdmx.oecd.org/public/rest/data/`), no key, 3 requests
  for 10 series whose FRED copies have stopped. The OECD limits downloads per hour.

**Terms.** FRED's API terms ask for this notice: "This product uses the FRED® API but
is not endorsed or certified by the Federal Reserve Bank of St. Louis." It is on the
Countries card. FRED's general terms of use allow personal, non-commercial use with
the source cited, leave the rights to each series with its owner, and among their
prohibitions list storing, caching or archiving FRED content and giving stored
content to others. The extract below is a small, trimmed copy kept so that the tests
run without a key; **whoever publishes or reuses this repository should read
https://fred.stlouisfed.org/legal/ first** and, if in doubt, ask FRED or delete
`data/extract/macro/fred` and fetch it with their own key. The OECD's terms page
refuses automated reading, so its wording was not checked word for word here; summaries of it say
OECD data may be reused, commercially too, with credit to the OECD, unless a dataset
says otherwise (https://www.oecd.org/en/about/terms-conditions.html).

**Files.** `macro/fred/<series>.csv` (period, value, and the first and last day it was
FRED's current value), `macro/fred_series.json` (title, unit, first vintage) and
`macro/oecd.csv`. Daily rates are kept from December 2014, the rest from October 2013.

**Every series.** The same table, with units, quote and the periods each serves, is
`data/reference/macro_series.csv`.

| Currency | Concept | Source | Series | Owner and licence note | Last observation |
|---|---|---|---|---|---|
| EUR | Exchange rate | FRED | `DEXUSEU` | Federal Reserve H.10, public domain | 2026-12-24 |
| JPY | Exchange rate | FRED | `DEXJPUS` | Federal Reserve H.10, public domain | 2026-12-24 |
| GBP | Exchange rate | FRED | `DEXUSUK` | Federal Reserve H.10, public domain | 2026-12-24 |
| CAD | Exchange rate | FRED | `DEXCAUS` | Federal Reserve H.10, public domain | 2026-12-24 |
| AUD | Exchange rate | FRED | `DEXUSAL` | Federal Reserve H.10, public domain | 2026-12-24 |
| NZD | Exchange rate | FRED | `DEXUSNZ` | Federal Reserve H.10, public domain | 2026-12-24 |
| CHF | Exchange rate | FRED | `DEXSZUS` | Federal Reserve H.10, public domain | 2026-12-24 |
| SEK | Exchange rate | FRED | `DEXSDUS` | Federal Reserve H.10, public domain | 2026-12-24 |
| NOK | Exchange rate | FRED | `DEXNOUS` | Federal Reserve H.10, public domain | 2026-12-24 |
| USD | 3-month interbank rate | FRED | `IR3TIB01USM156N` | OECD, credit required | 2026-11-01 |
| EUR | 3-month interbank rate | FRED | `IR3TIB01DEM156N` | OECD, credit required | 2026-11-01 |
| JPY | 3-month interbank rate | FRED | `IR3TIB01JPM156N` | OECD, credit required | 2026-11-01 |
| GBP | 3-month interbank rate | FRED | `IR3TIB01GBM156N` | OECD, credit required | 2026-01-01 |
| GBP | 3-month interbank rate | OECD | `DF_FINMARK/GBR.M.IR3TIB` | OECD, credit required | 2026-02-01 |
| CAD | 3-month interbank rate | FRED | `IR3TIB01CAM156N` | OECD, credit required | 2026-11-01 |
| AUD | 3-month interbank rate | FRED | `IR3TIB01AUM156N` | OECD, credit required | 2026-11-01 |
| NZD | 3-month interbank rate | FRED | `IR3TIB01NZM156N` | OECD, credit required | 2026-11-01 |
| CHF | 3-month interbank rate | FRED | `IR3TIB01CHM156N` | OECD, credit required | 2026-11-01 |
| SEK | 3-month interbank rate | FRED | `IR3TIB01SEM156N` | OECD, credit required | 2026-11-01 |
| NOK | 3-month interbank rate | FRED | `IR3TIB01NOM156N` | OECD, credit required | 2026-11-01 |
| USD | 10-year government yield | FRED | `IRLTLT01USM156N` | OECD, credit required | 2026-11-01 |
| EUR | 10-year government yield | FRED | `IRLTLT01EZM156N` | OECD, credit required | 2026-01-01 |
| EUR | 10-year government yield | OECD | `DF_FINMARK/EA20.M.IRLT` | OECD, credit required | 2026-11-01 |
| JPY | 10-year government yield | FRED | `IRLTLT01JPM156N` | OECD, credit required | 2026-11-01 |
| GBP | 10-year government yield | FRED | `IRLTLT01GBM156N` | OECD, credit required | 2026-11-01 |
| CAD | 10-year government yield | FRED | `IRLTLT01CAM156N` | OECD, credit required | 2026-11-01 |
| AUD | 10-year government yield | FRED | `IRLTLT01AUM156N` | OECD, credit required | 2026-11-01 |
| NZD | 10-year government yield | FRED | `IRLTLT01NZM156N` | OECD, credit required | 2026-11-01 |
| CHF | 10-year government yield | FRED | `IRLTLT01CHM156N` | OECD, credit required | 2026-11-01 |
| SEK | 10-year government yield | FRED | `IRLTLT01SEM156N` | OECD, credit required | 2026-11-01 |
| NOK | 10-year government yield | FRED | `IRLTLT01NOM156N` | OECD, credit required | 2026-11-01 |
| USD | Real GDP growth | FRED | `NAEXKP01USQ657S` | OECD, credit required | 2026-07-01 |
| EUR | Real GDP growth | FRED | `CLVMNACSCAB1GQEA19` | Eurostat, credit required | 2026-07-01 |
| JPY | Real GDP growth | FRED | `NAEXKP01JPQ657S` | OECD, credit required | 2026-07-01 |
| GBP | Real GDP growth | FRED | `NAEXKP01GBQ657S` | OECD, credit required | 2026-07-01 |
| CAD | Real GDP growth | FRED | `NAEXKP01CAQ657S` | OECD, credit required | 2026-07-01 |
| AUD | Real GDP growth | FRED | `NAEXKP01AUQ657S` | OECD, credit required | 2026-07-01 |
| NZD | Real GDP growth | FRED | `NAEXKP01NZQ657S` | OECD, credit required | 2026-04-01 |
| CHF | Real GDP growth | FRED | `NAEXKP01CHQ657S` | OECD, credit required | 2026-07-01 |
| SEK | Real GDP growth | FRED | `NAEXKP01SEQ657S` | OECD, credit required | 2026-07-01 |
| NOK | Real GDP growth | FRED | `NAEXKP01NOQ657S` | OECD, credit required | 2026-04-01 |
| USD | Consumer price inflation | FRED | `CPIAUCNS` | US Bureau of Labor Statistics, public domain | 2026-11-01 |
| EUR | Consumer price inflation | FRED | `CP0000EZ19M086NEST` | Eurostat, credit required | 2026-11-01 |
| JPY | Consumer price inflation | FRED | `CPALTT01JPM659N` | OECD, credit required | 2021-06-01 |
| JPY | Consumer price inflation | OECD | `DF_PRICES_C2018_ALL/JPN.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |
| GBP | Consumer price inflation | FRED | `CPALTT01GBM659N` | OECD, credit required | 2025-03-01 |
| GBP | Consumer price inflation | OECD | `DF_PRICES_ALL/GBR.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |
| CAD | Consumer price inflation | FRED | `CPALTT01CAM659N` | OECD, credit required | 2025-03-01 |
| CAD | Consumer price inflation | OECD | `DF_PRICES_ALL/CAN.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |
| AUD | Consumer price inflation | FRED | `CPALTT01AUQ659N` | OECD, credit required | 2025-01-01 |
| AUD | Consumer price inflation | OECD | `DF_PRICES_ALL/AUS.Q.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-07-01 |
| NZD | Consumer price inflation | FRED | `CPALTT01NZQ659N` | OECD, credit required | 2023-07-01 |
| NZD | Consumer price inflation | OECD | `DF_PRICES_ALL/NZL.Q.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-07-01 |
| CHF | Consumer price inflation | FRED | `CPALTT01CHM659N` | OECD, credit required | 2025-04-01 |
| CHF | Consumer price inflation | OECD | `DF_PRICES_C2018_ALL/CHE.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |
| SEK | Consumer price inflation | FRED | `CPALTT01SEM659N` | OECD, credit required | 2025-03-01 |
| SEK | Consumer price inflation | OECD | `DF_PRICES_C2018_ALL/SWE.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |
| NOK | Consumer price inflation | FRED | `CPALTT01NOM659N` | OECD, credit required | 2025-04-01 |
| NOK | Consumer price inflation | OECD | `DF_PRICES_C2018_ALL/NOR.M.N.CPI.PA._T.N.GY` | OECD, credit required | 2026-11-01 |

An observation date is the first day of its month or quarter.

**Stand-ins and ends, written down.**

- Euro area, 3 months: FRED's euro area copy ends in January 2026, and it paused for
  two and a half years before that. Germany's series is used for the whole history: both are the
  3-month Euribor, and the OECD's German and euro area series are equal in every one of
  155 months.
- Euro area, 10 years: FRED's copy ends in January 2026 and the OECD's own euro area
  average (20 countries) follows. Germany's yield is not used: it was up to 1.5 points
  lower than the average.
- United Kingdom, 3 months: FRED's copy ends in January 2026 and the OECD's in
  February 2026. Nothing replaces it, so it reads not available from May 2026.
- Euro area growth: FRED's OECD copy (NAEXKP01EZQ657S) ends in the first quarter of
  2023, so growth is worked out from Eurostat's real GDP level.
- Inflation: FRED's OECD copies stopped between June 2021 (Japan) and April 2025. The
  OECD's own series continue them: within 0.001 points over the shared years for five of the
  eight, 0.011 for Sweden, 0.06 for Australia and 0.19 for Norway, whose new OECD table is
  worked out from rounded figures. The United States and the euro area are worked out
  from the price index itself. Australia and New Zealand are quarterly.
- 2-year yields: FRED has a current one for the United States only (DGS2), so there is
  no 2-year comparison.

**Publication lags**, used only where there is no vintage date
(`data/reference/macro_concepts.csv`), in days after the period ends: exchange rates 7,
3-month and 10-year rates 15, inflation 48, GDP 110. They are near what FRED's own
vintages show since mid-2015: a median of 11 to 15 days for most rate series, 48 days
for nine in ten of most countries' inflation figures, and 110 days for nine in ten of
New Zealand's GDP figures, the slowest.

**Against the Treasury.** H.10 rates are compared with the stored Treasury Reporting
Rates of Exchange at 46 quarter ends for nine currencies (`mart.macro_fx_check`).
407 of 414 are within 1%. The others:

| Currency | Quarter end | H.10 | Treasury | Difference |
|---|---|---|---|---|
| GBP | 2016-06-30 | 0.7552 per dollar | 0.7450 | +1.37% |
| NOK | 2019-12-31 | 8.7823 per dollar | 10.2430 | -14.26% |
| NZD | 2019-12-31 | 1.4826 per dollar | 1.6500 | -10.15% |
| AUD | 2020-03-31 | 1.6289 per dollar | 1.4640 | +11.27% |
| JPY | 2020-03-31 | 107.5300 per dollar | 108.6600 | -1.04% |
| SEK | 2020-03-31 | 9.9145 per dollar | 10.1180 | -2.01% |
| NOK | 2020-09-30 | 9.3666 per dollar | 9.4780 | -1.18% |

The three above 10% are single quarters in which the Treasury's printed rate is far
from the market's; the app keeps both as published and uses H.10 here.

## Bitcoin and ether from CoinGecko

`python -m equity_desk.fetch --crypto` asks for two coins, four requests in all
(`src/equity_desk/crypto.py`): the daily price, market value and 24-hour volume of the
last 365 days, and the current circulating, total and maximum supply. It needs a free
Demo key, read from the environment variable `COINGECKO_API_KEY` only and sent as the
request header `x-cg-demo-api-key`. The cache, the manifest, the logs and error messages
never hold it, and a redirect is not followed with it. Without a key the fetch is skipped
with a message. A request for more than 365 days is refused (HTTP 401), so each refresh
adds new days and keeps the old ones.

**Terms.** Read on 2027-01-01 at https://www.coingecko.com/en/api_terms ("Latest Version:
5 Sept 2025"). What they say on keeping and showing the data, and what is done here:

| The terms | Here |
|---|---|
| 4.1.6: not to "sell, rent, lease, sub-license, re-distribute or syndicate access"; 6.2: no copying or storing except as the terms permit | **No CoinGecko figure is committed**: no extract, test fixture, screenshot or number in the documentation. Redistribution is part of the Enterprise plan only. |
| 6.1: caching is not encouraged, "However, if you must cache or store Data", then 6.1.1: "You should refresh the cache at least every 24 hours" | The store is `data/local/coingecko/`, ignored by git. The daily market refresh fetches it again, and the page shows a warning when the copy is older than 24 hours. |
| 6.1.2: "Strong encryption and other security measures should be applied to stored Data" | The files are readable by their owner only. **The app does not encrypt them**: keep the folder on an encrypted disk (FileVault, LUKS, BitLocker). |
| 6.1.4 and 10.4.3: "promptly and permanently delete all Data" when the agreement ends | `python -m equity_desk.crypto --delete` removes the store and the cached answers; then rebuild the warehouse (`refresh --offline`), which holds a copy of the figures. |
| 4.2.3: the message "Powered by Coingecko", no smaller than font size 10; the attribution guide: linked and close to the data | "Powered by CoinGecko", linked, above the key figures and in each chart's card. |

This is a reading by someone who is not a lawyer; the terms can change, so read them
before using a key. The issue behind this page asked for a committed extract for CI if
the terms allowed one. They do not, so CI runs on an empty store and on made-up answers
in the same shape (`tests/crypto_sample.py`, worked out from the Binance closes and round
supplies, labelled as made up). The frozen evaluation counts are without a store;
`python -m equity_desk.evaluation --crypto` runs the same checks on your own.

**Files in the store.** `daily.csv` (coin, moment, price, market value, volume, when
retrieved), `supply.csv` (one reading per fetch), `changes.csv` and `manifest.json` (the
addresses, without the key). CoinGecko may still correct its last two days. A stored day
that comes back different takes the new value, and `changes.csv` keeps the old and the new
one with both retrieval times; nothing changes without such a line.

**Same moment.** CoinGecko stamps a daily row 00:00 UTC of day D. Binance's candle of day
D-1 closes at that moment, so the two are joined one calendar day apart
(`mart.crypto_daily`). `mart.crypto_alignment` measures the median gap at that match and
one day either way, and a schema test fails if another match fits better.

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
python -m equity_desk.fetch --macro           # only the G10 series (FRED_API_KEY for FRED; the OECD needs none)
python -m equity_desk.fetch --crypto          # only bitcoin and ether (COINGECKO_API_KEY)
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
  unit tests and the made-up CoinGecko answers of `tests/crypto_sample.py`, which
  are labelled as such in the test code.
