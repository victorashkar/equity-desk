-- Each company's revenue split on each axis (business segment, product or
-- service, geography) per fiscal year, reconciled to the consolidated
-- revenue of the same year (stg_fundamentals: the latest 10-K's figure,
-- tag and accession).
--
--   segments_sum  the parts that are segments, products or regions
--   eliminations  intersegment revenue taken out (an elimination member)
--   corporate     corporate, all other segments and other reconciling items
--   parts_sum     segments_sum + eliminations + corporate
--   gap           revenue - parts_sum: what the tagged parts do not explain
--
-- reason, when segments_sum is more than 0.5% away from revenue:
--   eliminations / corporate / eliminations and corporate
--                     the reconciling items close the difference to within
--                     0.5% of revenue
--   not exhaustive    the parts add up to less than revenue (an axis that
--                     names only some regions or lines, or a reconciling
--                     item the filing does not tag)
--   exceeds revenue   the parts add up to more than revenue (segment
--                     revenue gross of untagged intersegment sales, or a
--                     different revenue measure from the total)
--   no consolidated revenue
--                     the year has no stored revenue to reconcile to
-- and NULL when segments_sum is within 0.5% of revenue.
with parts as (
    select * from {{ ref('stg_segment_revenue') }}
),
sums as (
    select
        ticker,
        axis,
        fiscal_year,
        any_value(accession)                                   as accession,
        any_value(filed)                                       as filed,
        any_value(tag)                                         as tag,
        any_value(source_url)                                  as source_url,
        any_value(period_end)                                  as period_end,
        count(*) filter (where kind = 'segment')               as segments,
        count(*)                                               as parts,
        coalesce(sum(value) filter (where kind = 'segment'), 0)     as segments_sum,
        coalesce(sum(value) filter (where kind = 'elimination'), 0) as eliminations,
        coalesce(sum(value) filter (where kind = 'corporate'), 0)   as corporate,
        sum(value)                                             as parts_sum
    from parts
    group by ticker, axis, fiscal_year
)
select
    s.ticker,
    s.axis,
    s.fiscal_year,
    s.period_end,
    s.segments,
    s.parts,
    s.segments_sum,
    s.eliminations,
    s.corporate,
    s.parts_sum,
    f.value                                                    as revenue,
    f.tag                                                      as revenue_tag,
    f.accession                                                as revenue_accession,
    f.value - s.parts_sum                                      as gap,
    case when f.value <> 0 then (f.value - s.parts_sum) / f.value end as gap_pct,
    case
        when f.value is null or f.value = 0 then 'no consolidated revenue'
        when abs(f.value - s.segments_sum) <= 0.005 * abs(f.value) then null
        when abs(f.value - s.parts_sum) <= 0.005 * abs(f.value) then
            case when s.eliminations <> 0 and s.corporate <> 0 then 'eliminations and corporate'
                 when s.eliminations <> 0 then 'eliminations'
                 else 'corporate' end
        when f.value - s.parts_sum > 0 then 'not exhaustive'
        else 'exceeds revenue'
    end                                                        as reason,
    s.tag,
    s.accession,
    s.filed,
    s.source_url
from sums s
left join {{ ref('stg_fundamentals') }} f
  on f.ticker = s.ticker and f.fiscal_year = s.fiscal_year and f.concept = 'revenue'
