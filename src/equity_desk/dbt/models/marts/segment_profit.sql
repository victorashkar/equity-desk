-- Each company's profit by business segment per fiscal year, one row per
-- line: the segments and, as named lines, the reconciling items (corporate,
-- eliminations, unallocated) that take their sum to the consolidated figure.
-- The lines are the counted profit facts of the latest 10-K that gives the
-- year (segments.py, rules 8 and 9; raw.segment_facts keeps every filing's).
--
--   measure           what the company reports by segment: operating_income,
--                     else pretax_income, else net_income
--   revenue           the segment's revenue in the same 10-K and year (the
--                     counted revenue fact of the same member)
--   margin            value / revenue, segments only
--   share_of_profit   value / segments_sum, segments only, when that sum is
--                     positive; a loss gives a negative share and takes the
--                     others above 100% together
--   share_of_revenue  revenue / the segments' revenue, only when every
--                     segment of the year has one (the same members as
--                     share_of_profit, so the two shares compare)
--
-- and, the same on every row of a company and year:
--
--   segments_sum      the segments added up
--   reconciling_sum   the reconciling lines added up
--   consolidated      the same tag without a segment in the same 10-K, else
--                     the stored figure of the measure (stg_fundamentals)
--   gap               consolidated - segments_sum - reconciling_sum
--   company_margin    consolidated over the stored consolidated revenue
--
-- reason, when segments_sum is more than 0.5% away from consolidated:
--   reconciling items  the named lines close the difference to within 0.5%
--   sign as tagged     they close it only when subtracted: the filing tags a
--                      deduction as a positive amount (kept as tagged)
--   untagged costs     the lines add up to more than consolidated: costs held
--                      above the segments are not tagged as a profit line
--   untagged income    the lines add up to less than consolidated
--   no consolidated figure
--                      neither the 10-K nor the store has the figure
-- and NULL when segments_sum is within 0.5% of consolidated.
with profit as (
    select * from {{ source('raw', 'segment_facts') }}
    where counted and measure <> 'revenue'
),
latest as (
    select ticker, fiscal_year, max(cast(filed as varchar) || ' ' || accession) as pick
    from profit
    group by ticker, fiscal_year
),
revenue as (
    select ticker, accession, period_end, member, sum(value) as revenue, any_value(tag) as revenue_tag
    from {{ source('raw', 'segment_facts') }}
    where counted and measure = 'revenue' and axis = 'segment'
    group by ticker, accession, period_end, member
),
lines as (
    select
        p.ticker, p.fiscal_year, p.period_end, p.member, p.part, p.label, p.kind, p.measure, p.tag,
        p.value, p.context, p.role, p.accession, p.filed, p.source_url,
        case when p.kind = 'segment' then r.revenue end        as revenue,
        case when p.kind = 'segment' then r.revenue_tag end    as revenue_tag,
        coalesce(p.filing_total, f.value)                      as consolidated,
        case when p.filing_total is not null then p.tag
             else f.tag end                                    as consolidated_tag,
        case when p.filing_total is not null then p.accession
             else f.accession end                              as consolidated_accession,
        c.value                                                as company_revenue
    from profit p
    join latest l
      on l.ticker = p.ticker and l.fiscal_year = p.fiscal_year
     and cast(p.filed as varchar) || ' ' || p.accession = l.pick
    left join revenue r
      on r.ticker = p.ticker and r.accession = p.accession and r.period_end = p.period_end
     and r.member = p.member
    left join {{ ref('stg_fundamentals') }} f
      on f.ticker = p.ticker and f.fiscal_year = p.fiscal_year and f.concept = p.measure
    left join {{ ref('stg_fundamentals') }} c
      on c.ticker = p.ticker and c.fiscal_year = p.fiscal_year and c.concept = 'revenue'
),
summed as (
    select
        *,
        count(*) filter (where kind = 'segment') over y        as segments,
        coalesce(sum(value) filter (where kind = 'segment') over y, 0)  as segments_sum,
        coalesce(sum(value) filter (where kind <> 'segment') over y, 0) as reconciling_sum,
        count(revenue) over y                                  as segments_with_revenue,
        sum(revenue) over y                                    as segments_revenue
    from lines
    window y as (partition by ticker, fiscal_year)
)
select
    ticker, fiscal_year, period_end, member, part, label, kind, measure, tag, value,
    revenue,
    revenue_tag,
    case when revenue > 0 then value / revenue end             as margin,
    case when kind = 'segment' and segments_sum > 0
         then value / segments_sum end                         as share_of_profit,
    case when kind = 'segment' and segments_with_revenue = segments and segments_revenue > 0
         then revenue / segments_revenue end                   as share_of_revenue,
    segments,
    segments_sum,
    reconciling_sum,
    consolidated,
    consolidated_tag,
    consolidated_accession,
    case when company_revenue > 0 then consolidated / company_revenue end as company_margin,
    consolidated - segments_sum - reconciling_sum              as gap,
    case when consolidated <> 0
         then (consolidated - segments_sum - reconciling_sum) / abs(consolidated) end as gap_pct,
    case
        when consolidated is null or consolidated = 0 then 'no consolidated figure'
        when abs(consolidated - segments_sum) <= 0.005 * abs(consolidated) then null
        when abs(consolidated - segments_sum - reconciling_sum) <= 0.005 * abs(consolidated)
            then 'reconciling items'
        when abs(consolidated - segments_sum + reconciling_sum) <= 0.005 * abs(consolidated)
            then 'sign as tagged'
        when segments_sum + reconciling_sum > consolidated then 'untagged costs'
        else 'untagged income'
    end                                                        as reason,
    context, role, accession, filed, source_url
from summed
