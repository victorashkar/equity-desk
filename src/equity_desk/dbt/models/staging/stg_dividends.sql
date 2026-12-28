-- Cash dividends per share, one row per symbol and ex-date, on the split
-- basis of the stored closes (Yahoo restates both for every later split).
select
    symbol,
    ex_date,
    amount,
    amount_as_sent,
    restated_by,
    source_url,
    cast(retrieved_at as varchar) as retrieved_at
from {{ source('raw', 'dividends') }}
