-- Every published figure behind every factor of the currency scores
-- (currencies.py): one row per currency, factor, month end and input (`leg`),
-- as it was known on that month end.
--
--   area         whose figure it is: the currency's own, or USD
--   months_back  how long before the newest period (`anchor`) the leg lies
--   period_end   the period the leg asks for; for the trend, the last day in
--                its month with a rate
--   value        NULL with a reason; never carried over from another period
--
-- The anchor is the newest period for which the currency and the United States
-- both had a figure that day, so a country is never set against the US figure
-- of another month or quarter. It may be no older than mart.macro_monthly
-- allows for the concept (raw.macro_concepts). For the trend it is the month end.
with months as (
    select distinct month_end from {{ ref('macro_monthly') }}
),

currencies as (
    select distinct currency from {{ source('raw', 'macro_series') }} where currency <> 'USD'
),

legs(factor, concept, leg, leg_order, own, months_back) as (
    values ('rates',     'yield_10y',  'now',                1, true,  0),
           ('rates',     'yield_10y',  'US now',             2, false, 0),
           ('rates',     'yield_10y',  '3 months before',    3, true,  3),
           ('rates',     'yield_10y',  'US 3 months before', 4, false, 3),
           ('carry',     'rate_3m',    'now',                1, true,  0),
           ('carry',     'rate_3m',    'US now',             2, false, 0),
           ('growth',    'gdp_growth', 'quarter 4',          1, true,  0),
           ('growth',    'gdp_growth', 'quarter 3',          2, true,  3),
           ('growth',    'gdp_growth', 'quarter 2',          3, true,  6),
           ('growth',    'gdp_growth', 'quarter 1',          4, true,  9),
           ('growth',    'gdp_growth', 'US quarter 4',       5, false, 0),
           ('growth',    'gdp_growth', 'US quarter 3',       6, false, 3),
           ('growth',    'gdp_growth', 'US quarter 2',       7, false, 6),
           ('growth',    'gdp_growth', 'US quarter 1',       8, false, 9),
           ('inflation', 'inflation',  'now',                1, true,  0),
           ('inflation', 'inflation',  'US now',             2, false, 0),
           ('trend',     'fx',         '1 month before',     1, true,  1),
           ('trend',     'fx',         '12 months before',   2, true,  12)
),

-- What was in force on each month end: one value per period.
known as (
    select m.month_end, v.*
    from {{ ref('stg_macro_values') }} v
    join months m on m.month_end between v.known_from and v.known_to
    where v.concept <> 'fx'
    qualify row_number() over (partition by m.month_end, v.currency, v.concept, v.period_end
                               order by v.known_from desc) = 1
),

anchors as (
    select
        c.month_end, c.currency, c.concept, c.period_end as anchor,
        date_diff('month', c.period_end, c.month_end) as age,
        case c.frequency when 'Q' then k.max_age_months_quarterly else k.max_age_months end as oldest
    from known c
    join known u on u.month_end = c.month_end and u.concept = c.concept
                and u.period_end = c.period_end and u.currency = 'USD'
    join {{ source('raw', 'macro_concepts') }} k on k.concept = c.concept
    where c.currency <> 'USD'
    qualify row_number() over (partition by c.month_end, c.currency, c.concept
                               order by c.period_end desc) = 1
),

asked as (
    select m.month_end, c.currency, l.*, case when l.own then c.currency else 'USD' end as area,
           a.anchor, a.age, a.oldest, coalesce(a.age > a.oldest, false) as too_old,
           cast(last_day(cast(case when l.concept = 'fx' then m.month_end else a.anchor end
                              - to_months(cast(l.months_back as integer)) as date)) as date) as wanted
    from months m
    cross join currencies c
    cross join legs l
    left join anchors a on a.month_end = m.month_end and a.currency = c.currency
                       and a.concept = l.concept
),

-- The last exchange rate of each month the trend asks for, known by then.
rates as (
    select q.month_end, q.currency, q.leg, v.*
    from asked q
    join {{ ref('stg_macro_values') }} v
      on v.concept = 'fx' and v.currency = q.currency
     and last_day(v.period_end) = q.wanted
     and q.month_end between v.known_from and v.known_to
    where q.concept = 'fx'
    qualify row_number() over (partition by q.month_end, q.currency, q.leg
                               order by v.period_end desc, v.known_from desc) = 1
),

found as (
    select q.*,
           coalesce(k.value, r.value)                       as found_value,
           coalesce(k.published_value, r.published_value)   as found_published,
           coalesce(k.period_end, r.period_end)             as found_period,
           coalesce(k.known_from, r.known_from)             as known_from,
           coalesce(k.known_basis, r.known_basis)           as basis,
           coalesce(k.provider, r.provider)                 as found_provider,
           coalesce(k.series_id, r.series_id)               as found_series
    from asked q
    left join known k on q.concept <> 'fx' and k.month_end = q.month_end and k.currency = q.area
                     and k.concept = q.concept and k.period_end = q.wanted
    left join rates r on q.concept = 'fx' and r.month_end = q.month_end
                     and r.currency = q.currency and r.leg = q.leg
),

judged as (
    select *,
        case
            when concept <> 'fx' and anchor is null
                then 'no period that both the country and the United States had published'
            when too_old
                then 'the newest period both had published is ' || strftime(anchor, '%B %Y')
                     || ', ' || age || ' months old, more than the ' || oldest || ' allowed'
            when found_value is null
                then 'no figure for ' || strftime(wanted, '%B %Y') || ' was known'
        end as reason
    from found
)

select
    month_end, currency, factor, leg, leg_order, area, concept, months_back, anchor,
    coalesce(found_period, wanted)                              as period_end,
    case when reason is null then found_value end               as value,
    case when reason is null then found_published end           as published_value,
    case when reason is null then known_from end                as known_on,
    case when reason is null then basis end                     as known_basis,
    case when reason is null then found_provider end            as provider,
    case when reason is null then found_series end              as series_id,
    reason
from judged
order by month_end, currency, factor, leg_order
