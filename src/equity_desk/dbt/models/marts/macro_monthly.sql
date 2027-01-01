-- One row per currency, concept and month since January 2015: the newest
-- figure a reader had on the month's last day, as it stood that day (macro.py,
-- rules 3 and 4). GDP revised in June is not in the row of March.
--
--   value                  on the concept's unit; NULL with a reason
--   period_start/_end      the day, month or quarter the value is about
--   known_on, known_basis  when it became known, and how that is dated
--   age_months             months from the end of the period to the month
--   published_value        the figure in the source's own unit and quote
--   newest_period_end      the newest period known that day, also where it is
--                          too old to show
-- The last month is the last one that had ended when the oldest file was
-- downloaded.
with months as (
    select cast(last_day(cast(m as date)) as date) as month_end
    from unnest(generate_series(date '2015-01-01',
                                (select min(cast(substr(retrieved_at, 1, 10) as date))
                                 from {{ source('raw', 'macro_sources') }}),
                                interval 1 month)) t(m)
),

grid as (
    select u.currency, c.concept, c.unit, c.max_age_months, c.max_age_months_quarterly, m.month_end
    from (select distinct currency from {{ source('raw', 'macro_series') }}) u
    cross join {{ source('raw', 'macro_concepts') }} c
    cross join months m
    where m.month_end <= (select min(cast(substr(retrieved_at, 1, 10) as date))
                          from {{ source('raw', 'macro_sources') }})
),

newest as (
    select g.*, v.value, v.published_value, v.base_value, v.period_start, v.period_end, v.frequency,
           v.known_from, v.known_basis, v.provider, v.series_id,
           date_diff('month', v.period_end, g.month_end) as age,
           case v.frequency when 'Q' then g.max_age_months_quarterly else g.max_age_months end as oldest
    from grid g
    left join {{ ref('stg_macro_values') }} v
      on v.currency = g.currency and v.concept = g.concept
     and g.month_end between v.known_from and v.known_to
    qualify row_number() over (partition by g.currency, g.concept, g.month_end
                               order by v.period_end desc nulls last, v.known_from desc) = 1
),

judged as (
    select *,
        case
            when concept = 'fx' and currency = 'USD'
                then 'every rate is quoted in US dollars, so the dollar has none'
            when period_end is null then 'no value was known by this month end'
            when age > oldest
                then 'the newest value known is for ' || strftime(period_end, '%B %Y')
                     || ', ' || age || ' months old, more than the ' || oldest || ' allowed'
        end as reason
    from newest
)

select
    currency,
    concept,
    month_end,
    case when reason is null then value end                         as value,
    unit,
    case when reason is null then period_start end                  as period_start,
    case when reason is null then period_end end                    as period_end,
    case when reason is null then age end                           as age_months,
    case when reason is null then known_from end                    as known_on,
    case when reason is null then known_basis end                   as known_basis,
    case when reason is null then published_value end               as published_value,
    case when reason is null then base_value end                    as base_value,
    case when reason is null then provider end                      as provider,
    case when reason is null then series_id end                     as series_id,
    period_end                                                      as newest_period_end,
    reason
from judged
order by currency, concept, month_end
