-- Average interest-earning assets per company and fiscal year, read from the
-- average balance table of the bank's 10-Ks (average_balances.py; the latest,
-- and the ten banks' 10-Ks for fiscal 2019 to 2022), each year from the newest
-- 10-K that prints it: a reported figure, read from the printed table rather
-- than from XBRL, which carries no tag for it. One row per company and year.
select
    ticker,
    fiscal_year,
    value                       as average_interest_earning_assets,
    'read from the average balance table' as source_kind,
    accession,
    report_date,
    url,
    section,
    passage_id,
    line,
    retrieved_at
from {{ source('raw', 'average_balances') }}
