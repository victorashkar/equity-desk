-- What a fund's stored companies earned for their price, month by month: one
-- row per fund, month end and stored company held, from what was public then.
--
--   month_end  the last day in the month with a stored stock or fund close
--   weights    of the fund's latest report filed by month_end. They are the
--              weights on the report date: they are not moved with prices.
--   earnings_yield    net income / market cap, the inverse of multiples_history's
--                     P/E. A loss gives a negative yield, where a P/E has none.
--   sales_yield       revenue / market cap
--   operating_yield   operating income / market cap
--   *_reason   why a company has none, and is then not covered
-- Each company's figures are its multiples_history row of the same month, so
-- its figures and share count were filed by then.
with months as (
    select date_trunc('month', date) as month, max(date) as month_end
    from {{ ref('stg_prices') }} where asset_class in ('stock', 'etf')
    group by 1
),

reports as (
    select distinct fund, accession, report_date, filed, known_to from {{ ref('fund_weights') }}
),

known as (
    select r.fund, m.month, m.month_end, r.accession, r.report_date, r.filed
    from months m
    join reports r on r.filed <= m.month_end and r.known_to >= m.month_end
)

select
    k.fund, k.month_end, k.accession, k.report_date, k.filed,
    w.ticker, w.weight,
    h.month_end                                             as price_date,
    h.market_cap, h.net_income, h.revenue, h.operating_income,
    h.figures_known_from, h.shares_filed,
    case when h.market_cap > 0 then h.net_income / h.market_cap end        as earnings_yield,
    case when h.market_cap > 0 and h.revenue > 0 and h.operating_income is not null
         then h.revenue / h.market_cap end                                 as sales_yield,
    case when h.market_cap > 0 and h.revenue > 0
         then h.operating_income / h.market_cap end                        as operating_yield,
    case when h.ticker is null then 'no stored close in this month'
         when h.market_cap > 0 and h.net_income is not null then null
         when h.basis is null or h.shares is null or h.net_income is null then h.pe_reason
         else 'no market value' end                                        as earnings_reason,
    case when h.ticker is null then 'no stored close in this month'
         when h.market_cap > 0 and h.revenue > 0 and h.operating_income is not null then null
         when h.basis is null or h.shares is null then h.pe_reason
         when h.operating_income is null then 'operating income not filed for this period'
         when h.revenue is null then 'revenue not filed for this period'
         when h.revenue <= 0 then 'revenue not positive'
         else 'no market value' end                                        as margin_reason
from known k
join {{ ref('fund_weights') }} w
  on w.fund = k.fund and w.accession = k.accession and w.ticker is not null
left join {{ ref('multiples_history') }} h
  on h.ticker = w.ticker and date_trunc('month', h.month_end) = k.month
order by k.fund, k.month_end, w.ticker
