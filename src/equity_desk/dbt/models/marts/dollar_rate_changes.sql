-- How far the dollar has moved against each currency, from the Treasury
-- Reporting Rates of Exchange (foreign currency per US dollar): the newest
-- rate that has taken effect and the rates in force one and three years
-- before that day. A positive change is a dollar that buys more of the
-- currency, so sales in it are worth fewer dollars. A currency the Treasury
-- no longer quotes at the newest quarter end (the kuna) has no row.
with newest as (
    select currency, currency_plural, rate, effective_date as rate_date
    from {{ ref('stg_exchange_rates') }}
    where currency in (select currency from {{ ref('stg_exchange_rates') }}
                       where record_date = (select max(record_date) from {{ ref('stg_exchange_rates') }}))
    qualify row_number() over (partition by currency order by effective_date desc) = 1
),
dated as (
    select *, cast(rate_date - interval 1 year as date) as day_1y,
              cast(rate_date - interval 3 year as date) as day_3y
    from newest
)
select
    n.currency, n.currency_plural, n.rate, n.rate_date,
    a.rate as rate_1y, a.effective_date as rate_1y_date, n.rate / a.rate - 1 as change_1y,
    b.rate as rate_3y, b.effective_date as rate_3y_date, n.rate / b.rate - 1 as change_3y
from dated n
asof left join {{ ref('stg_exchange_rates') }} a
  on a.currency = n.currency and a.effective_date <= n.day_1y
asof left join {{ ref('stg_exchange_rates') }} b
  on b.currency = n.currency and b.effective_date <= n.day_3y
