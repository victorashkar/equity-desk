-- The Treasury Reporting Rates of Exchange of the currencies in the written
-- list of Treasury names (raw.treasury_rate_names; exchange_rates.py, rule
-- 2), in foreign currency per US dollar: one row per currency and date the
-- rate took effect. A quarter's own rate takes effect on its quarter end; an
-- amendment has the same record_date and a later effective_date (amended), and
-- both rows are kept, so a date reads the rate in force on it (rule 3).
-- Should two rows of one currency ever take effect on one day, the later
-- record_date (then the later line) counts.
select
    n.currency,
    n.plural                                as currency_plural,
    r.effective_date,
    r.record_date,
    r.exchange_rate                         as rate,
    r.effective_date > r.record_date        as amended,
    r.country                               as treasury_country,
    r.currency                              as treasury_currency,
    r.source_line,
    r.source_url,
    r.retrieved_at
from {{ source('raw', 'exchange_rates') }} r
join {{ source('raw', 'treasury_rate_names') }} n
  on n.treasury_country = r.country and n.treasury_currency = r.currency
qualify row_number() over (
    partition by n.currency, r.effective_date
    order by r.record_date desc, r.source_line desc) = 1
