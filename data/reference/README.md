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
