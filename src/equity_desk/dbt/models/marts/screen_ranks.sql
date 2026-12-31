-- The ranking behind the Screener's 'Test this screen': every company at every
-- finished month end, on each multiple as it was known that day. One row per
-- multiple, ranking date and company, ranked or not.
--
--   rank_date   the last trading day of a calendar month. The latest month is
--               left out until a later trading day is stored.
--   value       pe, ev_ebit or ev_revenue of multiples_history on that day,
--               which uses only figures and share counts filed by then
--   rank        1 = the lowest multiple (cheapest); equal multiples in ticker order
--   third       ntile(3) over that order: 1 cheapest, 2 middle, 3 most
--               expensive. When the count does not divide by three, the
--               cheaper thirds take the extra companies (71 = 24 + 24 + 23).
--   reason      why a company has no multiple. It is then in no third.
--   start_date  the first trading day after rank_date. The ranking uses the
--               close of rank_date, so nothing can be bought at that close:
--               the holding starts at the next day's close.
--   start_index total return index at start_date's close (dividends reinvested)
with trading_days as (
    select distinct date from {{ ref('stg_prices') }} where asset_class = 'stock'
),

days as (
    select date as rank_date, lead(date) over (order by date) as start_date from trading_days
),

calendar as (
    select rank_date, start_date from days
    where date_trunc('month', start_date) > date_trunc('month', rank_date)
),

first_closes as (
    select symbol as ticker, min(date) as first_close
    from {{ ref('stg_prices') }} where asset_class = 'stock' group by symbol
),

history as (
    select ticker, month_end, basis, period_end, figures_known_from, shares_filed,
           unnest(['pe', 'ev_ebit', 'ev_revenue'])                   as multiple,
           unnest([pe, ev_ebit, ev_revenue])                         as value,
           unnest([pe_reason, ev_ebit_reason, ev_revenue_reason])    as reason
    from {{ ref('multiples_history') }}
),

grid as (
    select m.multiple, c.rank_date, c.start_date, co.ticker, f.first_close
    from calendar c
    cross join {{ ref('stg_companies') }} co
    cross join (select unnest(['pe', 'ev_ebit', 'ev_revenue']) as multiple) m
    left join first_closes f on f.ticker = co.ticker
),

known as (
    select
        g.multiple, g.rank_date, g.start_date, g.ticker, h.value,
        case when g.first_close is null then 'no stored price'
             when g.first_close > g.rank_date then 'not listed yet: no close by this date'
             when h.ticker is null then 'no close stored on this date'
             else h.reason end                              as reason,
        h.basis, h.period_end, h.figures_known_from, h.shares_filed
    from grid g
    left join history h
      on h.ticker = g.ticker and h.month_end = g.rank_date and h.multiple = g.multiple
)

select
    k.multiple, k.rank_date, k.ticker, k.value, k.reason,
    k.basis, k.period_end, k.figures_known_from, k.shares_filed,
    count(k.value) over (partition by k.multiple, k.rank_date)      as ranked_companies,
    case when k.value is not null then row_number() over cheapest end as rank,
    case when k.value is not null then ntile(3) over cheapest end    as third,
    k.start_date,
    t.total_return_index                                             as start_index
from known k
left join {{ ref('total_return_index') }} t on t.symbol = k.ticker and t.date = k.start_date
window cheapest as (partition by k.multiple, k.rank_date, k.value is null
                    order by k.value, k.ticker)
order by k.multiple, k.rank_date, k.ticker
