-- Each fund at every month end since its first N-PORT report was filed: the
-- share of its ten largest companies, its P/E and its operating margin.
--
-- The P/E is taken through earnings yields. A dollar in the fund buys weight
-- dollars of each company, and with it weight x earnings_yield of earnings:
--     pe = covered weight / sum(weight x earnings_yield)
-- so a loss lowers the earnings bought instead of dropping out. The operating
-- margin is the same slice's operating income over its revenue:
--     operating_margin = sum(weight x operating_yield) / sum(weight x sales_yield)
-- The covered weight is the share of net assets in companies that have the
-- figures. Everything else, matched or not, counts as not covered. Below half
-- of net assets (0.5) a figure is NULL with the reason.
with covered as (
    select
        fund, month_end, accession, report_date, filed,
        count(*)                                                             as companies_held,
        sum(weight order by ticker)                                          as matched_weight,
        count(earnings_yield)                                                as pe_companies,
        coalesce(sum(weight order by ticker) filter (where earnings_yield is not null), 0) as pe_coverage,
        count(*) filter (where earnings_yield < 0)                           as loss_companies,
        sum(weight * earnings_yield order by ticker)                         as earnings_per_dollar,
        count(operating_yield)                                               as margin_companies,
        coalesce(sum(weight order by ticker) filter (where operating_yield is not null), 0) as margin_coverage,
        sum(weight * operating_yield order by ticker)                        as operating_income_per_dollar,
        sum(weight * sales_yield order by ticker)                            as revenue_per_dollar
    from {{ ref('fund_month_companies') }}
    group by fund, month_end, accession, report_date, filed
),

top_ten as (
    select fund, accession, sum(weight order by rank) as top_ten_weight
    from {{ ref('fund_weights') }} where rank <= 10 group by fund, accession
)

select
    c.*, t.top_ten_weight,
    case when pe_coverage >= 0.5 and earnings_per_dollar > 0
         then pe_coverage / earnings_per_dollar end                          as pe,
    case when margin_coverage >= 0.5 and revenue_per_dollar > 0
         then operating_income_per_dollar / revenue_per_dollar end           as operating_margin,
    case when pe_coverage < 0.5 then 'less than half of net assets is covered'
         when earnings_per_dollar <= 0 then 'the covered companies made a loss together' end as pe_reason,
    case when margin_coverage < 0.5 then 'less than half of net assets is covered' end as margin_reason
from covered c
join top_ten t on t.fund = c.fund and t.accession = c.accession
order by c.fund, c.month_end
