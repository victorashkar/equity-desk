-- The stored Binance close beside CoinGecko's price for the same UTC day, for
-- every day both have: two sources for one price. Binance quotes the pair in
-- USDT, a stablecoin meant to be worth one dollar; CoinGecko's price is in
-- dollars and averages many exchanges, so a small gap is expected.
--   gap = Binance close / CoinGecko price - 1
select
    p.symbol,
    p.date,
    p.close                                 as binance_close,
    d.price_usd                             as coingecko_price,
    p.close / d.price_usd - 1               as gap,
    p.retrieved_at                          as binance_retrieved_at,
    d.retrieved_at                          as coingecko_retrieved_at
from {{ source('raw', 'prices') }} p
join {{ ref('stg_coingecko_daily') }} d on d.symbol = p.symbol and d.close_date = p.date
order by p.symbol, p.date
