-- CoinGecko's daily rows (crypto.py, rules 1 and 3). `stamped_at` is the moment of the
-- price, 00:00 UTC. The supply is derived: market value / price of one row.
-- No rows unless this machine has fetched them with its own key.
select
    c.symbol,
    d.coin_id,
    d.stamped_at,
    d.price_usd,
    d.market_cap_usd,
    d.volume_usd,
    d.market_cap_usd / d.price_usd      as implied_supply,
    d.retrieved_at
from {{ source('raw', 'crypto_daily') }} d
join {{ source('raw', 'crypto_coins') }} c on c.coin_id = d.coin_id
