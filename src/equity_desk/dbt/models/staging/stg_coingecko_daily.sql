-- CoinGecko's daily price and 24-hour volume in US dollars, one row per
-- stored crypto pair and day. A point stamped 00:00 UTC is the price at the
-- end of the day before, and its volume that day's, so close_date is the day
-- that ended (coingecko.py, rule 5).
select
    c.symbol,
    d.stamped_at,
    cast(d.stamped_at as date) - 1          as close_date,
    d.price_usd,
    d.volume_usd,
    d.source_url,
    d.retrieved_at
from {{ source('raw', 'coingecko_daily') }} d
join {{ source('raw', 'crypto_coins') }} c on c.coin_id = d.coin_id
