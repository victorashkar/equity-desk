-- What a coin is worth and how much of it there is, one row per stored crypto
-- pair and figure, each with its formula, its retrieval time and, when it
-- cannot be worked out, the reason. No rows when nothing was fetched.
--
--   market value         = price x circulating supply     (a stock's market cap)
--   fully diluted value  = price x maximum supply         (every coin that can ever exist)
--   issued share         = total supply / maximum supply
--   dilution             = maximum supply / circulating supply - 1
--   30-day turnover      = the last 30 days' volume / market value
--
-- The three figures that need a maximum supply are not available for a coin
-- without one. CoinGecko's own "fully diluted valuation" is price x total
-- supply, for bitcoin too, so it leaves out the coins still to be issued and is
-- not used here. market_value keeps CoinGecko's market cap in as_sent, to compare.
with volume_30d as (
    select
        symbol,
        count(volume_usd)                               as days,
        sum(volume_usd)                                 as volume_usd,
        max(stamped_at)                                 as last_stamp,
        min(retrieved_at)                               as retrieved_at,
        min(source_url)                                 as source_url
    from (
        select *, max(stamped_at) over (partition by symbol) as newest
        from {{ ref('stg_coingecko_daily') }}
    ) d
    where stamped_at > newest - interval 30 day
    group by symbol
),

inputs as (
    select
        s.*,
        s.price_usd * s.circulating_supply              as market_value,
        coalesce(v.days, 0)                             as volume_days,
        v.volume_usd                                    as volume_30d,
        -- A year of daily rows that stops days before the supply figures
        -- would set old volume against today's value.
        coalesce(date_diff('day', v.last_stamp, s.as_of) <= 1, false) as volume_is_current,
        v.retrieved_at                                  as volume_retrieved_at,
        v.source_url                                    as volume_url,
        case when s.max_supply is null and s.no_maximum
             then s.name || ' has no maximum supply: its rules set no limit on the number of coins'
             when s.max_supply is null
             then 'CoinGecko gives no maximum supply for ' || s.name
        end                                             as no_max_reason,
        case when s.price_usd is null then 'CoinGecko gives no price for ' || s.name end as no_price_reason,
        case when s.circulating_supply is null
             then 'CoinGecko gives no circulating supply for ' || s.name end as no_circulating_reason,
        case when s.total_supply is null
             then 'CoinGecko gives no total supply for ' || s.name end as no_total_reason
    from {{ ref('stg_coingecko_supply') }} s
    left join volume_30d v on v.symbol = s.symbol
),

figures as (
    select symbol, 1 as position, 'price' as metric, 'Price' as label, 'usd' as unit,
           price_usd as value, 'as sent: CoinGecko''s average over exchanges' as formula,
           no_price_reason as reason, cast(null as double) as as_sent, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 2, 'circulating_supply', 'Circulating supply', 'coins', circulating_supply,
           'as sent: coins issued and free to trade', no_circulating_reason, null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 3, 'total_supply', 'Total supply', 'coins', total_supply,
           'as sent: coins issued so far, less those destroyed', no_total_reason, null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 4, 'max_supply', 'Maximum supply', 'coins', max_supply,
           'as sent: the most coins that can ever exist', no_max_reason, null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 5, 'market_value', 'Market value', 'usd', market_value,
           'price x circulating supply', coalesce(no_price_reason, no_circulating_reason),
           market_cap_usd, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 6, 'fully_diluted_value', 'Fully diluted value', 'usd', price_usd * max_supply,
           'price x maximum supply', coalesce(no_max_reason, no_price_reason),
           null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 7, 'issued_share', 'Share of the maximum already issued', 'pct',
           total_supply / max_supply, 'total supply / maximum supply',
           coalesce(no_max_reason, no_total_reason), null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 8, 'dilution', 'Dilution still to come', 'pct',
           max_supply / circulating_supply - 1, 'maximum supply / circulating supply - 1',
           coalesce(no_max_reason, no_circulating_reason), null, as_of, retrieved_at, source_url
    from inputs
    union all
    select symbol, 9, 'volume_to_market_value', '30-day volume over market value', 'pct',
           case when volume_days = 30 and volume_is_current then volume_30d / market_value end,
           'sum of the last 30 daily volumes / market value',
           coalesce(no_price_reason, no_circulating_reason,
                    case when volume_days < 30
                         then 'only ' || volume_days || ' of the last 30 daily volumes are stored'
                         when not volume_is_current
                         then 'the stored daily volumes end before the supply figures' end),
           null, as_of, least(retrieved_at, coalesce(volume_retrieved_at, retrieved_at)),
           coalesce(volume_url, source_url)
    from inputs
)

select * from figures
order by symbol, position
