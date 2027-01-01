-- One score per G10 currency and month end: the equal-weight average of its
-- factors' points (mart.currency_factors), so the contributions add up to it.
--
--   factors       how many of the five the currency has
--   missing       the factors it lacks, in their written order
--   score_rank    1 is the highest score of the month; out_of how many have one
--   reason        why there is no score
with summed as (
    select
        month_end, currency,
        any_value(factors)                                                   as factors,
        sum(contribution order by position)                                  as score,
        string_agg(factor, ', ' order by position) filter (where points is null) as missing
    from {{ ref('currency_factors') }}
    group by month_end, currency
)

select
    month_end, currency, score, factors, missing,
    case when score is not null
         then rank() over (partition by month_end order by score desc nulls last) end as score_rank,
    count(score) over (partition by month_end)                               as out_of,
    case when score is null
         then 'only ' || factors || ' of 5 factors, and a score needs '
              || (select cast(value as integer) from {{ source('raw', 'currency_score_rules') }}
                  where rule = 'min_factors') end                            as reason
from summed
order by month_end, currency
