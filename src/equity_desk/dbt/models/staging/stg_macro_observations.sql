-- Every value of every series in the written table (raw.macro_series), as
-- published, with the days on which it was the one a reader would have had:
-- known_from to known_to. One row per series, period and vintage (macro.py,
-- rule 3).
--
--   known_basis  'vintage date'     FRED's first day with this value
--                'publication lag'  the concept's stated lag after the period
--                                   ended (never later than FRED's own date or
--                                   our download): an OECD value, a period that
--                                   ended before FRED's first vintage of the
--                                   series, or a market rate FRED added more
--                                   than late_copy_days late
-- A value FRED showed before its period had ended (a part-month average)
-- counts from the period's last day, and only if it was still there then.
with typed as (
    select
        s.currency, s.concept, s.provider, s.series_id, s.frequency, s.transform,
        o.period_start,
        case s.frequency
            when 'D' then o.period_start
            when 'M' then last_day(o.period_start)
            when 'Q' then last_day(cast(o.period_start + interval 2 month as date))
        end                                                         as period_end,
        o.value, o.realtime_start,
        coalesce(o.realtime_end, date '9999-12-31')                 as known_to,
        m.first_vintage, c.lag_days, c.late_copy_days,
        cast(substr(m.retrieved_at, 1, 10) as date)                 as retrieved_on,
        row_number() over (partition by s.currency, s.concept, s.series_id, o.period_start
                           order by o.realtime_start)               as vintage
    from {{ source('raw', 'macro_series') }} s
    join {{ source('raw', 'macro_observations') }} o on o.series_id = s.series_id
    join {{ source('raw', 'macro_sources') }} m on m.series_id = s.series_id
    join {{ source('raw', 'macro_concepts') }} c on c.concept = s.concept
),

based as (
    select *,
        vintage = 1 and (realtime_start is null
                         or first_vintage > period_end
                         or coalesce(realtime_start > period_end + late_copy_days, false)) as by_lag
    from typed
)

select
    currency, concept, provider, series_id, frequency, transform, period_start, period_end, value,
    vintage,
    greatest(period_end, case when by_lag
                              then least(period_end + lag_days, coalesce(realtime_start, retrieved_on))
                              else realtime_start end)              as known_from,
    known_to,
    case when by_lag then 'publication lag' else 'vintage date' end as known_basis
from based
where known_to >= period_end
