-- Revenue by business segment, product or service and geography: for each
-- company, axis and fiscal year, the counted parts of the latest 10-K that
-- gives that axis for that year (segments.py, rule 8; raw.segment_facts
-- keeps every filing's facts, so a restated year's earlier values stay
-- there). Each part keeps its member, label, kind (segment, elimination or
-- corporate), XBRL tag, context, accession and instance URL, and gets:
--   share_of_revenue  the part over the consolidated revenue of the year
--                     (stg_fundamentals, the latest 10-K's figure)
--   prior_value       the same part (its label, case and spacing ignored:
--                     segments.py, rule 7) a fiscal year earlier, from the same
--                     10-K where it prints that year (so a restated split is
--                     compared with its own restated year), else from that
--                     year's own latest 10-K
--   growth            value / prior_value - 1, only when the prior value is
--                     positive
with counted as (
    select * from {{ source('raw', 'segment_facts') }} where counted and measure = 'revenue'
),
latest as (
    select ticker, axis, fiscal_year,
           max(cast(filed as varchar) || ' ' || accession) as pick
    from counted
    group by ticker, axis, fiscal_year
),
parts as (
    select c.*
    from counted c
    join latest l
      on c.ticker = l.ticker and c.axis = l.axis and c.fiscal_year = l.fiscal_year
     and cast(c.filed as varchar) || ' ' || c.accession = l.pick
),
-- One value per part: a part printed twice under one name is added up.
filing_parts as (
    select ticker, axis, fiscal_year, accession, part, sum(value) as value
    from counted
    group by ticker, axis, fiscal_year, accession, part
),
chosen_parts as (
    select ticker, axis, fiscal_year, part, sum(value) as value, any_value(accession) as accession
    from parts
    group by ticker, axis, fiscal_year, part
),
revenue as (
    select ticker, fiscal_year, value as revenue
    from {{ ref('stg_fundamentals') }}
    where concept = 'revenue'
)
select
    p.ticker,
    p.axis,
    p.fiscal_year,
    p.member,
    p.part,
    p.label,
    p.kind,
    p.tag,
    p.period_start,
    p.period_end,
    p.value,
    p.context,
    p.role,
    p.accession,
    p.filed,
    p.source_url,
    r.revenue                                               as consolidated_revenue,
    case when r.revenue > 0 then p.value / r.revenue end    as share_of_revenue,
    coalesce(same.value, prev.value)                        as prior_value,
    case when same.value is not null then same.accession
         else prev.accession end                            as prior_accession,
    case when coalesce(same.value, prev.value) > 0
         then p.value / coalesce(same.value, prev.value) - 1 end as growth
from parts p
left join revenue r
  on r.ticker = p.ticker and r.fiscal_year = p.fiscal_year
left join filing_parts same
  on same.ticker = p.ticker and same.axis = p.axis and same.part = p.part
 and same.accession = p.accession and same.fiscal_year = p.fiscal_year - 1
left join chosen_parts prev
  on prev.ticker = p.ticker and prev.axis = p.axis and prev.part = p.part
 and prev.fiscal_year = p.fiscal_year - 1
