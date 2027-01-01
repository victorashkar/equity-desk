-- Does each N-PORT report add up? One row per report.
--
--   holdings_total  the sum of the value of every holding except futures. A
--                   future (unit NC, number of contracts) is carried at its
--                   gain or loss so far, and the schedule of investments lists
--                   it apart from the investments it totals.
--   stated_total    the total of the investments the schedule in the same
--                   filing prints. Only December and June filings carry one.
--   difference      stated_total / holdings_total - 1. Tolerance: 0.0001
--                   (0.01%) either way.
-- A report that is not within the tolerance is an exception and needs a reason:
--   no total        the filing has no schedule, so it states no total
--   fund size       the schedule lists the same lines, each larger or smaller
--                   by one common factor, as when it counts fund shares created
--                   or redeemed on a day the XML does not. Accepted only when at
--                   least 95% of the lines were found in the schedule and the
--                   totals' ratio lies within the 5th to 95th percentile of the
--                   lines' own ratios, widened by the tolerance (nport.py,
--                   rule 4). Weights do not depend on the size.
-- Anything else has no reason, and a schema test fails.
with totals as (
    select
        fund, accession,
        count(*)                                                          as lines,
        count(*) filter (where units = 'NS')                              as share_lines,
        count(ticker)                                                     as matched_lines,
        count(distinct ticker)                                            as matched_companies,
        sum(value_usd order by line) filter (where units <> 'NC')         as holdings_total,
        coalesce(sum(value_usd order by line) filter (where units = 'NC'), 0) as futures_value,
        sum(weight order by line)                                         as weight_total,
        coalesce(sum(weight order by line) filter (where ticker is not null), 0) as matched_weight,
        max(abs(weight - printed_weight))                                 as largest_weight_difference
    from {{ ref('stg_fund_holdings') }}
    group by fund, accession
),

compared as (
    select
        r.fund, r.accession, r.form, r.report_date, r.filed, r.source_url, r.exhibit_url, r.retrieved_at,
        r.total_assets, r.total_liabilities, r.net_assets, r.stated_total,
        r.scale_lines, r.scale_median, r.scale_p05, r.scale_p95,
        t.* exclude (fund, accession),
        r.stated_total / t.holdings_total - 1                             as difference
    from {{ source('raw', 'fund_reports') }} r
    join totals t on t.fund = r.fund and t.accession = r.accession
)

select
    *,
    coalesce(abs(difference) <= 0.0001, false)                            as within_tolerance,
    case when stated_total is null
         then 'no total: the filing has no schedule of investments, so it states none'
         when abs(difference) <= 0.0001 then null
         when scale_lines >= 0.95 * share_lines
              and 1 + difference between scale_p05 - 0.0001 and scale_p95 + 0.0001
         then 'fund size: every line of the schedule has the XML''s share count times one common factor'
    end                                                                   as exception_reason
from compared
order by fund, report_date, filed
