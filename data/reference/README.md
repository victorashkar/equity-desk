# Reference tables

`coverage_ratings.csv`: interest coverage (EBIT / interest expense) to a
synthetic bond rating and its default spread over the Treasury rate, the table
"For large non-financial service firms" on Aswath Damodaran's page
"Ratings, Interest Coverage Ratios and Default Spread"
(https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ratings.html),
data as of January 2026, retrieved 2026-12-27. The page says the link between
coverage and ratings comes from all rated US companies and the spreads from
traded bonds. Each row is copied as printed: `coverage_greater_than` and
`coverage_up_to` are the page's "greater than" and "≤ to" columns (-100000 and
100000 are the page's open ends), `spread_pct` its "Spread is" in percent.

How the app reads it (credit.py, mart.credit_metrics): a coverage at or above
a row's `coverage_greater_than` and below the next row's takes that row, as
the lookup in the page's spreadsheet does. The printed `coverage_up_to` is the
next row's lower bound less a small step, so the two readings agree everywhere
except in the gap of under 0.00001 between them, which this rule closes.
Update the file by hand when the page is updated (each January) and change
`data_as_of` and `retrieved`.

`country_currencies.csv`: which currency a geography line's sales are taken to
be in (exchange_rates.py, mart.currency_effects), written by hand. One row per
XBRL member and period: `member` (as tagged in the 10-K, `country:JP`), the
country, its ISO 4217 currency, the first and last day the row holds for
(empty = always) and a note. A row with a `ticker` holds for that company only
and wins over the general one. An empty currency means the line covers more
than one, so it is not split: Apple's `country:CN` includes Hong Kong and
Taiwan by its own note. Croatia has two rows, the kuna to 2022-12-31 and the
euro from 2023-01-01. A member that is not listed is never given a currency.

`treasury_rate_names.csv`: which country and currency names of the Treasury
Reporting Rates of Exchange are read as which currency. The Treasury has
changed names over the years (United Kingdom "Pound" and "Pound Sterling"), so
a currency can have several rows. Every euro country reads "Euro Zone Euro".

`cftc_contracts.csv`: which CME contract stands for which currency
(positioning.py, mart.futures_positioning), with its size in units of the
currency. Codes, names and sizes were read on 2026-12-31 from the CFTC's own
records (dataset gpe5-46if of publicreporting.cftc.gov, fields
`cftc_contract_market_code`, `market_and_exchange_names` and `contract_units`);
`validate` checks each row of the extract against the size and currency here.
The pound's contract is 096742. The CFTC renamed two of them in February 2022
(BRITISH POUND STERLING, NEW ZEALAND DOLLAR), so contracts are matched by code.
A currency that is not listed has no futures data and is never given another's.
