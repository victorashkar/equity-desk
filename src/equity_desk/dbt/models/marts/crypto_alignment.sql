-- Is CoinGecko's row set beside the right Binance close? The median size of
-- the gap with the close of the same moment (offset 0) and with the closes one
-- day earlier and later. A price moves far more in a day than two sources
-- differ at one moment, so a history shifted by a day shows here at once: the
-- smallest median is then not at 0, and the schema test fails. Needs 30 days.
with pairs as (
    select
        d.symbol,
        o.offset_days,
        abs(d.price_usd / p.close - 1)      as gap
    from {{ ref('stg_crypto_daily') }} d
    cross join (values (-1), (0), (1)) o(offset_days)
    join {{ source('raw', 'prices') }} p
      on p.symbol = d.symbol and p.date = cast(d.stamped_at as date) - 1 + o.offset_days
),

medians as (
    select symbol, offset_days, count(*) as days, median(gap) as median_gap
    from pairs
    group by symbol, offset_days
    having count(*) >= 30
)

select
    symbol,
    offset_days,
    days,
    median_gap,
    median_gap = min(median_gap) over (partition by symbol)     as is_smallest
from medians
order by symbol, offset_days
