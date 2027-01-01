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

`macro_series.csv`: which FRED or OECD series is which G10 currency's exchange
rate, 3-month rate, 10-year yield, GDP growth or inflation (macro.py), written by
hand. One row per series: its frequency, unit and quote as published, `transform`
(`invert` turns units per dollar into dollars per unit, `growth_12m` and
`growth_1q` work growth out from a level), the first day of the first and last
period it serves (`used_from`, `used_to`, empty = always), the source's own title,
its last observation on the day it was `checked`, and a note where it stands in
for another series. Titles and dates are tested against the files.

`macro_concepts.csv`: the five concepts with their unit, the publication lag in
days used where there is no vintage date, how late a market rate may reach FRED
before the lag is used instead (`late_copy_days`), and the oldest age in months
still shown (for a quarterly series in its own column).

## currency_factors.csv and currency_score_rules.csv

Written by hand for the Currencies tab (issue #210), not downloaded.
`currency_factors.csv` has one row per factor: its order, label, what it
measures, unit, sign (1 or -1) and the reason for the sign.
`currency_score_rules.csv` has the three limits with their reasons: the cap on a
z-score (2), the fewest currencies a mean and standard deviation are taken over
(5) and the fewest factors a score needs (4). The dbt marts read both, so a
changed sign or limit changes the scores; docs/DESIGN.md repeats them and
`tests/test_currencies.py` fails if the two differ.
