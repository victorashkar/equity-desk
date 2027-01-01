-- The values of stg_macro_observations on the basis the mart uses (macro.py,
-- rules 1 and 2): US dollars per unit of the currency, percent a year, percent
-- on the quarter before, percent on a year earlier. Only the periods each
-- series serves (used_from to used_to) are kept.
--
-- Growth worked out from a level divides the value of a period by the one a
-- quarter or a year before as both stood on the same day: a row for every
-- stretch of days on which neither changed.
with growth as (
    select
        a.currency, a.concept, a.provider, a.series_id, a.frequency, a.period_start, a.period_end,
        (a.value / b.value - 1) * 100                               as value,
        a.value                                                     as published_value,
        b.value                                                     as base_value,
        greatest(a.known_from, b.known_from)                        as known_from,
        least(a.known_to, b.known_to)                               as known_to,
        case when b.known_from > a.known_from then b.known_basis else a.known_basis end as known_basis
    from {{ ref('stg_macro_observations') }} a
    join {{ ref('stg_macro_observations') }} b
      on b.currency = a.currency and b.concept = a.concept and b.series_id = a.series_id
     and b.period_start = cast(a.period_start - (case a.transform when 'growth_12m' then interval 12 month
                                                                  else interval 3 month end) as date)
     and b.known_from <= a.known_to and a.known_from <= b.known_to
    where a.transform in ('growth_12m', 'growth_1q')
),

every_value as (
    select currency, concept, provider, series_id, frequency, period_start, period_end,
           case transform when 'invert' then 1 / value else value end as value,
           value as published_value, cast(null as double) as base_value,
           known_from, known_to, known_basis
    from {{ ref('stg_macro_observations') }}
    where transform in ('none', 'invert')
    union all
    select currency, concept, provider, series_id, frequency, period_start, period_end, value,
           published_value, base_value, known_from, known_to, known_basis
    from growth
)

select v.*
from every_value v
join {{ source('raw', 'macro_series') }} s
  on s.currency = v.currency and s.concept = v.concept and s.series_id = v.series_id
where v.period_start between s.used_from and s.used_to
