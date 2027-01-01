-- The weight of every company in every report: one row per fund, report and
-- company, share classes added up (Alphabet's A and C are two lines and one
-- company). A company that is not one of the 100 has no ticker and keeps the
-- name the filing prints. Futures and money market funds are no company and
-- are left out; fund_report_checks counts them in the report's total.
--
--   known_to  the day before the fund's next report was filed: a weight is the
--             latest one known from `filed` to `known_to`.
--   rank      1 is the heaviest; equal weights in name order.
with lines as (
    select * from {{ ref('stg_fund_holdings') }} where company_key is not null
),

companies as (
    select
        fund, accession, report_date, filed, company_key,
        any_value(ticker)                                   as ticker,
        arg_max(name, weight)                               as name_in_filing,
        count(*)                                            as lines,
        sum(weight order by line)                           as weight,
        sum(value_usd order by line)                        as value_usd
    from lines
    group by fund, accession, report_date, filed, company_key
),

-- A report filed later for an earlier quarter does not replace a newer one.
next_report as (
    select r.fund, r.accession, min(n.filed) as next_filed
    from {{ source('raw', 'fund_reports') }} r
    join {{ source('raw', 'fund_reports') }} n
      on n.fund = r.fund and n.filed > r.filed and n.report_date >= r.report_date
    group by r.fund, r.accession
),

divisions as (
    select distinct ticker, division from {{ ref('ratio_percentiles') }}
)

select
    c.fund, c.accession, c.report_date, c.filed,
    coalesce(n.next_filed - 1, date '9999-12-31')           as known_to,
    c.company_key, c.ticker,
    coalesce(s.name, c.name_in_filing)                      as name,
    d.division,
    c.lines, c.weight, c.value_usd,
    row_number() over (partition by c.fund, c.accession order by c.weight desc, c.name_in_filing, c.company_key) as rank
from companies c
left join next_report n on n.fund = c.fund and n.accession = c.accession
left join {{ ref('stg_companies') }} s on s.ticker = c.ticker
left join divisions d on d.ticker = c.ticker
order by c.fund, c.report_date, c.filed, rank
