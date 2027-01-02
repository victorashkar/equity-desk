-- CoinGecko's current supply and market figures, one row per stored crypto
-- pair, as sent. No rows when nothing was fetched: the files are kept on the
-- user's machine only (coingecko.py, rules 1 and 2).
select
    c.symbol,
    c.coin_id,
    c.name,
    c.unit,
    s.as_of,
    s.price_usd,
    s.circulating_supply,
    s.total_supply,
    s.max_supply,
    coalesce(s.max_supply_infinite, false)  as no_maximum,
    s.market_cap_usd,
    s.fully_diluted_usd,
    s.source_url,
    s.retrieved_at
from {{ source('raw', 'coingecko_supply') }} s
join {{ source('raw', 'crypto_coins') }} c on c.coin_id = s.coin_id
