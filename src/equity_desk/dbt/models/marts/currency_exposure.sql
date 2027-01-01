-- Revenue by currency in the latest fiscal year a company splits by place
-- (positioning.py, rule 1): one row per single-country currency, one for US
-- dollars and one remainder, adding up to the year's consolidated revenue.
--
--   places     the countries whose sales make up the line
--   share      revenue over total (the consolidated revenue)
--   regional   remainder only: what the 10-K tags to regions, to lines with
--              several currencies or as eliminations
--   untagged   remainder only: total less every tagged part (negative when
--              the parts add up to more)
--   newest_revenue_year  the latest fiscal year with a stored revenue; later
--              than fiscal_year when newer 10-Ks give no split by place
with parts as (
    select * from {{ ref('currency_effects') }}
    qualify fiscal_year = max(fiscal_year) over (partition by ticker)
),
totals as (
    select
        s.ticker, s.fiscal_year, s.revenue as total, s.revenue_tag, s.revenue_accession, s.parts_sum,
        (select max(f.fiscal_year) from {{ ref('stg_fundamentals') }} f
         where f.ticker = s.ticker and f.concept = 'revenue') as newest_revenue_year
    from {{ ref('segment_revenue') }} s
    where s.axis = 'geography'
),
placed as (
    select
        ticker, fiscal_year, currency, any_value(currency_plural) as currency_plural,
        string_agg(country, ', ' order by revenue desc, country)  as places,
        sum(revenue) as revenue, any_value(accession) as accession
    from parts where currency is not null
    group by ticker, fiscal_year, currency
),
rest as (
    select
        p.ticker, p.fiscal_year, any_value(p.accession) as accession,
        coalesce(sum(p.revenue) filter (where p.currency is not null), 0) as placed_sum,
        coalesce(sum(p.revenue) filter (where p.currency is null), 0)     as regional
    from parts p
    group by p.ticker, p.fiscal_year
),
lines as (
    select
        ticker, fiscal_year, accession,
        case when currency = 'USD' then 'US dollars' else 'currency' end as line,
        case when currency = 'USD' then 2 else 1 end                     as line_order,
        currency, currency_plural, places, revenue,
        null::double as regional, null::double as untagged
    from placed
    union all
    select
        r.ticker, r.fiscal_year, r.accession, 'remainder', 3, null, null, null,
        t.total - r.placed_sum, r.regional, t.total - t.parts_sum
    from rest r
    join totals t on t.ticker = r.ticker and t.fiscal_year = r.fiscal_year
)
select
    l.ticker, l.fiscal_year, l.line, l.line_order, l.currency, l.currency_plural, l.places,
    l.revenue, l.revenue / nullif(t.total, 0) as share, l.regional, l.untagged,
    t.total, t.revenue_tag as total_tag, t.revenue_accession as total_accession,
    l.accession, t.newest_revenue_year
from lines l
join totals t on t.ticker = l.ticker and t.fiscal_year = l.fiscal_year
