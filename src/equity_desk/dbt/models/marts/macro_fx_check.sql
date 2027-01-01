-- The Federal Reserve's H.10 rates against the Treasury Reporting Rates of
-- Exchange at every quarter end both have: two official sources for the same
-- thing. Both in units of the currency per US dollar, as Treasury prints them.
-- The H.10 rate is the last one on or before the quarter end, as FRED holds it
-- today; the Treasury rate is the quarter's own, not a later amendment.
-- A difference above 1% of the Treasury rate is outside the tolerance.
with h10 as (
    select currency, period_end as h10_date, 1 / value as h10_rate
    from {{ ref('stg_macro_values') }}
    where concept = 'fx' and known_to = date '9999-12-31'
)

select
    t.currency,
    t.record_date                                       as quarter_end,
    h.h10_date,
    h.h10_rate,
    t.rate                                              as treasury_rate,
    h.h10_rate / t.rate - 1                             as difference,
    abs(h.h10_rate / t.rate - 1) <= 0.01                as within_tolerance
from {{ ref('stg_exchange_rates') }} t
asof join h10 h on h.currency = t.currency and t.record_date >= h.h10_date
where not t.amended
  and t.record_date - h.h10_date <= 7
order by t.currency, t.record_date
