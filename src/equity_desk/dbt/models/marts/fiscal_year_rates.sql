-- The exchange rates behind each fiscal year's average: for every company
-- with a geography split, each fiscal year of it and each currency its
-- countries use, the five quarter ends that bound the year's quarters
-- (exchange_rates.py, rule 4), one row per quarter end:
--
--   bound         0 the day before the year starts, 1 to 3 the ends of its
--                 first three quarters, 4 its last day
--   dates_from    '10-Q dates' when all four quarters of the year are stored
--                 (staging.fiscal_quarters, from fiscal 2021 on), else
--                 'month ends' for a year of whole months, else '13-week steps'
--                 back from the year end
--   rate          foreign currency per US dollar in force on quarter_end: the
--                 latest rate that took effect on or before it, with its
--                 effective_date and record_date
--   weight        1/8 for the first and the last quarter end, 1/4 between
--   average_rate  the sum of weight x rate over the five, NULL when one has
--                 no rate
with years as (
    select ticker, fiscal_year, min(period_start) as period_start, max(period_end) as period_end
    from {{ ref('stg_segment_revenue') }}
    where axis = 'geography'
    group by ticker, fiscal_year
),
quarters as (
    select ticker, fiscal_year,
           min(period_start)                                    as year_start,
           max(period_end)                                      as year_end,
           max(period_end) filter (where fiscal_quarter = 1)    as q1,
           max(period_end) filter (where fiscal_quarter = 2)    as q2,
           max(period_end) filter (where fiscal_quarter = 3)    as q3
    from {{ source('normalised', 'fiscal_quarters') }}
    group by ticker, fiscal_year
    having count(*) = 4
),
dated as (
    select
        y.*, q.q1, q.q2, q.q3,
        case
            when q.ticker is not null then '10-Q dates'
            when day(y.period_start) = 1 and y.period_end = last_day(y.period_end) then 'month ends'
            else '13-week steps'
        end as dates_from
    from years y
    left join quarters q
      on q.ticker = y.ticker and q.fiscal_year = y.fiscal_year
     and q.year_start = y.period_start and q.year_end = y.period_end
),
bounds as (
    select
        d.ticker, d.fiscal_year, d.period_start, d.period_end, d.dates_from, b.bound,
        cast(case
            when b.bound = 0 then d.period_start - 1
            when b.bound = 4 then d.period_end
            when d.dates_from = '10-Q dates' then
                case b.bound when 1 then d.q1 when 2 then d.q2 else d.q3 end
            when d.dates_from = 'month ends' then
                last_day(d.period_end - to_months(cast(3 * (4 - b.bound) as integer)))
            else d.period_end - cast(91 * (4 - b.bound) as integer)
        end as date) as quarter_end,
        case when b.bound in (0, 4) then 0.125 else 0.25 end as weight
    from dated d
    cross join (select unnest([0, 1, 2, 3, 4]) as bound) b
),
-- The currencies of the company's countries in that year and the next, whose
-- change is measured from this year's average.
currencies as (
    select distinct y.ticker, y.fiscal_year, m.currency
    from years y
    join {{ ref('stg_segment_revenue') }} p
      on p.ticker = y.ticker and p.axis = 'geography'
     and p.fiscal_year in (y.fiscal_year, y.fiscal_year + 1)
    join {{ source('raw', 'country_currencies') }} m
      on m.member = p.member and (m.ticker is null or m.ticker = p.ticker)
     and m.valid_from <= y.period_start and m.valid_to >= y.period_end
    where m.currency is not null and m.currency <> 'USD'
)
select
    b.ticker,
    b.fiscal_year,
    c.currency,
    b.bound,
    b.quarter_end,
    b.dates_from,
    b.weight,
    r.rate,
    r.effective_date,
    r.record_date,
    r.amended,
    case when count(r.rate) over w = 5 then sum(b.weight * r.rate) over w end as average_rate,
    b.period_start,
    b.period_end
from bounds b
join currencies c on c.ticker = b.ticker and c.fiscal_year = b.fiscal_year
asof left join {{ ref('stg_exchange_rates') }} r
  on r.currency = c.currency and b.quarter_end >= r.effective_date
-- Added up in the order of the quarter ends, so that every run gives the same
-- last digit.
window w as (partition by b.ticker, b.fiscal_year, c.currency order by b.bound
             rows between unbounded preceding and unbounded following)
