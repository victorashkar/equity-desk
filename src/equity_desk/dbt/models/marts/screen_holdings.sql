-- What each ranked company returned while its third was held: one row per
-- multiple, rebalancing frequency, rebalance and ranked company.
--
--   monthly     every ranking date
--   quarterly   the last trading day of March, June, September and December
--   yearly      the last trading day of March: most companies' fiscal year
--               ends in December and their 10-K is due by the start of March
--
-- A holding runs from start_date's close (the first trading day after the
-- ranking) to the same close after the next ranking, so holdings join without
-- a gap or an overlap, and its return includes the dividends:
--     holding_return = end_index / start_index - 1
-- A holding still running at the last stored close has no return yet and is
-- left out.
with rebalances as (
    select
        f.frequency, r.rank_date, r.start_date,
        lead(r.rank_date) over w                as next_rank_date,
        lead(r.start_date) over w               as end_date
    from (select distinct rank_date, start_date from {{ ref('screen_ranks') }}) r
    join (values ('monthly'), ('quarterly'), ('yearly')) f(frequency)
      on f.frequency = 'monthly'
      or (f.frequency = 'quarterly' and month(r.rank_date) in (3, 6, 9, 12))
      or (f.frequency = 'yearly' and month(r.rank_date) = 3)
    window w as (partition by f.frequency order by r.rank_date)
)

select
    r.multiple, b.frequency, r.rank_date, r.ticker, r.value, r.rank, r.third,
    r.ranked_companies,
    b.start_date, b.end_date, b.next_rank_date,
    r.start_index,
    t.total_return_index                        as end_index,
    t.total_return_index / r.start_index - 1    as holding_return
from {{ ref('screen_ranks') }} r
join rebalances b on b.rank_date = r.rank_date and b.end_date is not null
left join {{ ref('total_return_index') }} t on t.symbol = r.ticker and t.date = b.end_date
where r.third is not null
order by r.multiple, b.frequency, r.rank_date, r.rank
