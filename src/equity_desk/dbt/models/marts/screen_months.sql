-- Each group's month between two marks, before costs: one row per multiple,
-- frequency, group and month. The groups are the three thirds ('1' cheapest,
-- '2' middle, '3' most expensive) and 'all', every ranked company.
--
-- A group is bought in equal weights at a rebalance and then left alone, so
-- its value per $1 is the average of its companies' index ratios since then:
--     growth(d) = avg(index_d / start_index)
--     month_return = growth(month_end) / growth(month_start) - 1
-- The marks are the start dates of screen_ranks (the first trading day after
-- each month end), whatever the frequency.
--
--   traded   the share of the group's value bought plus sold at the month's
--            start: sum over companies of |new weight - old weight|, where the
--            old weight has drifted with the returns since the last rebalance.
--            1 at the first purchase, 0 in a month without a rebalance.
with members as (
    select h.multiple, h.frequency, g.grp, h.rank_date, h.start_date, h.end_date,
           h.next_rank_date, h.ticker, h.ranked_companies, h.start_index,
           1.0 / count(*) over w                                      as start_weight,
           -- in ticker order, like the sums below, so every build gives the
           -- same last digit
           (1 + h.holding_return) / sum(1 + h.holding_return) over (w order by h.ticker
               rows between unbounded preceding and unbounded following) as end_weight
    from {{ ref('screen_holdings') }} h
    join (values ('1'), ('2'), ('3'), ('all')) g(grp)
      on g.grp = 'all' or g.grp = cast(h.third as varchar)
    window w as (partition by h.multiple, h.frequency, g.grp, h.rank_date)
),

changes as (
    select multiple, frequency, grp, rank_date, ticker, start_weight as weight from members
    union all
    select multiple, frequency, grp, next_rank_date, ticker, -end_weight from members
),

traded as (
    select multiple, frequency, grp, rank_date, sum(abs(change) order by ticker) as traded
    from (select multiple, frequency, grp, rank_date, ticker, sum(weight) as change
          from changes group by all)
    group by all
),

marks as (
    select start_date as month_start, lead(start_date) over (order by start_date) as month_end
    from (select distinct start_date from {{ ref('screen_ranks') }})
),

growth as (
    select
        m.multiple, m.frequency, m.grp, m.rank_date, m.start_date,
        k.month_start, k.month_end,
        count(*)                                        as companies,
        max(m.ranked_companies)                         as ranked_companies,
        avg(a.total_return_index / m.start_index order by m.ticker)       as growth_start,
        avg(b.total_return_index / m.start_index order by m.ticker)       as growth_end
    from members m
    join marks k on k.month_start >= m.start_date and k.month_end <= m.end_date
    join {{ ref('total_return_index') }} a on a.symbol = m.ticker and a.date = k.month_start
    join {{ ref('total_return_index') }} b on b.symbol = m.ticker and b.date = k.month_end
    group by all
)

select
    g.multiple, g.frequency, g.grp, g.rank_date, g.month_start, g.month_end,
    g.companies, g.ranked_companies, g.growth_start, g.growth_end,
    g.growth_end / g.growth_start - 1                                     as month_return,
    case when g.month_start = g.start_date then t.traded else 0 end        as traded
from growth g
join traded t on t.multiple = g.multiple and t.frequency = g.frequency
             and t.grp = g.grp and t.rank_date = g.rank_date
order by g.multiple, g.frequency, g.grp, g.month_start
