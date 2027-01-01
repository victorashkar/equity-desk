-- The five factors of each G10 currency at each month end, and how far each
-- lies from the other currencies' (currencies.py): one row per currency,
-- factor and month.
--
--   value         the factor in its own unit (raw.currency_factors)
--   mean, sd, n   over the currencies with a value that month; sd is the
--                 sample standard deviation
--   z             (value - mean) / sd, before the sign and the cap
--   points        z times the written sign, held between -cap and +cap
--   contribution  points over the number of factors the currency has: the
--                 equal-weight average in parts. NULL where there is no score.
--   reason        why there is no value, or none to compare it with
-- Averages are added up in currency order, so a rebuild gives the same bits.
with pivoted as (
    select
        month_end, currency, factor,
        count(*) = count(value)                     as complete,
        arg_min(reason, leg_order) filter (where reason is not null) as input_reason,
        max(value) filter (where leg_order = 1)     as a1,
        max(value) filter (where leg_order = 2)     as a2,
        max(value) filter (where leg_order = 3)     as a3,
        max(value) filter (where leg_order = 4)     as a4,
        max(value) filter (where leg_order = 5)     as a5,
        max(value) filter (where leg_order = 6)     as a6,
        max(value) filter (where leg_order = 7)     as a7,
        max(value) filter (where leg_order = 8)     as a8
    from {{ ref('currency_factor_inputs') }}
    group by month_end, currency, factor
),

valued as (
    select
        p.month_end, p.currency, p.factor, f.position, f.unit, f.sign, p.input_reason,
        case when complete then case p.factor
            when 'rates'     then (a1 - a2) - (a3 - a4)
            when 'carry'     then a1 - a2
            when 'growth'    then 100 * ((1 + a1 / 100) * (1 + a2 / 100) * (1 + a3 / 100) * (1 + a4 / 100)
                                       - (1 + a5 / 100) * (1 + a6 / 100) * (1 + a7 / 100) * (1 + a8 / 100))
            when 'inflation' then a1 - a2
            when 'trend'     then 100 * (a1 / a2 - 1)
        end end                                     as value
    from pivoted p
    join {{ source('raw', 'currency_factors') }} f on f.factor = p.factor
),

rules as (
    select max(value) filter (where rule = 'cap')            as cap,
           max(value) filter (where rule = 'min_currencies') as min_currencies,
           max(value) filter (where rule = 'min_factors')    as min_factors
    from {{ source('raw', 'currency_score_rules') }}
),

compared as (
    select v.*, r.*,
        count(value) over across         as n,
        avg(value) over across           as mean,
        stddev_samp(value) over across   as sd
    from valued v cross join rules r
    window across as (partition by month_end, factor order by currency
                      rows between unbounded preceding and unbounded following)
),

scaled as (
    select *,
        case
            when value is null then input_reason
            when n < min_currencies
                then 'only ' || n || ' currencies have this factor, fewer than '
                     || cast(min_currencies as integer)
            when sd = 0 then 'every currency has the same value'
        end as reason
    from compared
),

pointed as (
    select *,
        case when reason is null then (value - mean) / sd end as z,
        case when reason is null
             then greatest(-cap, least(cap, sign * (value - mean) / sd)) end as points
    from scaled
),

counted as (
    select *, count(points) over (partition by month_end, currency) as factors
    from pointed
)

select
    month_end, currency, factor, position, unit, sign, value, n, mean, sd, z, points,
    coalesce(abs(z) > cap, false)                                       as capped,
    factors,
    case when factors >= min_factors then points / factors end          as contribution,
    reason
from counted
order by month_end, currency, position
