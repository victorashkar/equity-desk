-- One row per supply reading (one per coin and fetch): the key figures of the
-- crypto page, all from one moment, and the check of the derived supply
-- against the reported one on the day both are stored (crypto.py, rule 3).
-- Fully diluted value = price x maximum supply, or x total supply for a coin
-- without a maximum. CoinGecko's own figure uses the total supply for both.
with readings as (
    select
        c.symbol,
        s.*,
        s.max_supply is null and s.max_supply_infinite                      as no_maximum,
        case when s.max_supply is null and s.max_supply_infinite
             then s.total_supply else s.max_supply end                      as diluted_supply
    from {{ source('raw', 'crypto_supply') }} s
    join {{ source('raw', 'crypto_coins') }} c on c.coin_id = s.coin_id
)

select
    r.symbol,
    r.as_of,
    r.price_usd,
    r.market_cap_usd,
    r.volume_usd,
    r.circulating_supply,
    r.total_supply,
    r.max_supply,
    r.no_maximum,
    r.circulating_supply / r.max_supply                                     as issued_share,
    r.diluted_supply,
    r.price_usd * r.diluted_supply                                          as fully_diluted_usd,
    r.fully_diluted_usd                                                     as reported_fully_diluted_usd,
    r.volume_usd / r.market_cap_usd                                         as turnover,
    d.stamped_at                                                                    as checked_at,
    d.implied_supply,
    d.implied_supply / r.circulating_supply - 1                             as supply_difference,
    abs(d.implied_supply / r.circulating_supply - 1) <= 0.001               as within_tolerance,
    r.retrieved_at
from readings r
left join {{ ref('stg_crypto_daily') }} d
  on d.symbol = r.symbol and cast(d.stamped_at as date) = cast(r.as_of as date)
order by r.symbol, r.as_of
