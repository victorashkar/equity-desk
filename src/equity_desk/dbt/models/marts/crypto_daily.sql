-- One row per coin and CoinGecko day: turnover, the derived supply and its
-- growth, and the Binance close of the same moment (crypto.py, rules 3 to 5).
-- Binance's candle of day D-1 closes at 00:00 UTC of day D, the moment of
-- CoinGecko's row of day D, so the close joined is the one dated the day before.
select
    d.symbol,
    d.stamped_at,
    d.price_usd,
    d.market_cap_usd,
    d.volume_usd,
    d.volume_usd / d.market_cap_usd                     as turnover,
    d.implied_supply,
    d.implied_supply / y.implied_supply - 1             as supply_growth_52w,
    p.date                                              as binance_date,
    p.close                                             as binance_close,
    d.price_usd / p.close - 1                           as gap,
    abs(d.price_usd / p.close - 1) > 0.005              as large_gap,
    d.retrieved_at
from {{ ref('stg_crypto_daily') }} d
left join {{ ref('stg_crypto_daily') }} y
  on y.symbol = d.symbol and y.stamped_at = d.stamped_at - interval 364 day
left join {{ source('raw', 'prices') }} p
  on p.symbol = d.symbol and p.date = cast(d.stamped_at - interval 1 day as date)
order by d.symbol, d.stamped_at
