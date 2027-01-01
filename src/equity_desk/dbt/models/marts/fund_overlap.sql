-- How much of two funds is the same bet, at every month end from the latest
-- report each had filed by then: one row per pair of funds and month end.
--
--   overlap = sum over the companies both hold of the smaller of the two weights
--
-- Every company counts, one of the 100 or not, with its share classes added up
-- first (stg_fund_holdings.company_key). 0 means no company in common, 1 the
-- same portfolio. The two reports can be for different quarter ends while only
-- one fund has filed its new one; same_report_date says so.
with months as (
    select distinct month_end, fund, accession, report_date, filed from {{ ref('fund_months') }}
),

pairs as (
    select a.month_end, a.fund as fund_a, b.fund as fund_b,
           a.accession as accession_a, b.accession as accession_b,
           a.report_date as report_date_a, b.report_date as report_date_b,
           a.filed as filed_a, b.filed as filed_b
    from months a join months b on b.month_end = a.month_end and a.fund < b.fund
)

select
    p.*,
    p.report_date_a = p.report_date_b                               as same_report_date,
    count(*)                                                        as companies_in_both,
    sum(least(a.weight, b.weight) order by a.company_key)           as overlap
from pairs p
join {{ ref('fund_weights') }} a on a.fund = p.fund_a and a.accession = p.accession_a
join {{ ref('fund_weights') }} b on b.fund = p.fund_b and b.accession = p.accession_b
                                and b.company_key = a.company_key
group by all
order by fund_a, fund_b, month_end
