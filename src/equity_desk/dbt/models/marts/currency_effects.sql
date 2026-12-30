-- How much of each country's change in revenue is the exchange rate: one row
-- per company, fiscal year and geography part of stg_segment_revenue. For a
-- part that is one country with one currency (raw.country_currencies, matched
-- by the XBRL member; exchange_rates.py, rules 1 to 7):
--
--   prior_revenue    the same country a fiscal year earlier, from the same
--                    10-K where it prints that year, else from that year's
--                    own latest 10-K (the rule of growth in stg_segment_revenue)
--   change           revenue - prior_revenue
--   local_effect     (revenue x average_rate - prior_revenue x prior_average_rate)
--                    / prior_average_rate
--   currency_effect  change - local_effect
--
-- with the average rates of mart.fiscal_year_rates. The prior year is kept
-- only for a member the map gives a country (a region's growth is in
-- stg_segment_revenue). Every other part has no
-- effect and a reason:
--   US dollars                       the United States and Puerto Rico
--   not one country                  a region, a group of countries, a business
--   more than one currency           China with Hong Kong, by member or by the
--                                    company's own note
--   country not in the currency map  a country member the map does not list
--   elimination or corporate item    not sales in a country
--   currency changed                 the two years are not in one currency
--   no prior year                    the country has no revenue a year earlier
--   no exchange rate                 a quarter end has no rate
with map as (
    select *, coalesce(currency, '') as code
    from {{ source('raw', 'country_currencies') }}
),
-- A company's own row for a member wins over the general one.
facts as (
    select
        f.ticker, f.fiscal_year, f.member, f.label, f.kind, f.value, f.accession, f.filed,
        f.period_start, f.period_end, f.latest,
        coalesce(own.country, gen.country)                                  as country,
        case when own.member is not null then own.code else gen.code end    as code,
        case when own.member is not null then own.note else gen.note end    as note
    from (
        select ticker, fiscal_year, member, label, kind, value, accession, filed,
               period_start, period_end, false as latest
        from {{ source('raw', 'segment_facts') }}
        where counted and measure = 'revenue' and axis = 'geography'
        union all
        select ticker, fiscal_year, member, label, kind, value, accession, filed,
               period_start, period_end, true
        from {{ ref('stg_segment_revenue') }}
        where axis = 'geography'
    ) f
    left join map own
      on own.ticker = f.ticker and own.member = f.member
     and own.valid_from <= f.period_start and own.valid_to >= f.period_end
    left join map gen
      on gen.ticker is null and gen.member = f.member
     and gen.valid_from <= f.period_start and gen.valid_to >= f.period_end
),
parts as (
    select f.*, f.kind = 'segment' and f.member in (select member from map) as mapped,
           coalesce(f.country, f.member) as place
    from facts f
),
-- A country's revenue a year earlier: in the same 10-K, else in that year's.
same_filing as (
    select ticker, accession, fiscal_year, place, sum(value) as value, any_value(code) as code
    from parts where not latest and kind = 'segment'
    group by ticker, accession, fiscal_year, place
),
own_year as (
    select ticker, fiscal_year, place, sum(value) as value, any_value(code) as code,
           any_value(accession) as accession
    from parts where latest and kind = 'segment'
    group by ticker, fiscal_year, place
),
rates as (
    select distinct ticker, fiscal_year, currency, average_rate from {{ ref('fiscal_year_rates') }}
),
paired as (
    select
        p.*,
        coalesce(s.value, o.value)                                      as prior_revenue,
        case when s.value is not null then s.accession else o.accession end as prior_accession,
        case when s.value is not null then s.code else o.code end       as prior_code,
        now_.average_rate,
        before_.average_rate                                            as prior_average_rate
    from parts p
    left join same_filing s
      on p.kind = 'segment' and s.ticker = p.ticker and s.accession = p.accession
     and s.place = p.place and s.fiscal_year = p.fiscal_year - 1
    left join own_year o
      on p.kind = 'segment' and o.ticker = p.ticker and o.place = p.place
     and o.fiscal_year = p.fiscal_year - 1
    left join rates now_
      on now_.ticker = p.ticker and now_.fiscal_year = p.fiscal_year and now_.currency = p.code
    left join rates before_
      on before_.ticker = p.ticker and before_.fiscal_year = p.fiscal_year - 1
     and before_.currency = p.code
    where p.latest
),
reasoned as (
    select *,
        case
            when kind <> 'segment' then 'elimination or corporate item'
            when code = 'USD' then 'US dollars'
            when not mapped and member like 'country:%' then 'country not in the currency map'
            when not mapped then 'not one country'
            when code = '' then 'more than one currency'
            when code is null then 'currency changed'       -- it changed within the year
            when prior_revenue is null then 'no prior year'
            when prior_code is distinct from code then 'currency changed'
            when average_rate is null or prior_average_rate is null then 'no exchange rate'
        end as reason
    from paired
),
split as (
    select *,
        case when reason is null
             then (value * average_rate - prior_revenue * prior_average_rate) / prior_average_rate
        end as local_effect
    from reasoned
)
select
    s.ticker,
    s.fiscal_year,
    s.member,
    s.label,
    s.kind,
    s.country,
    nullif(s.code, '')                                          as currency,
    n.plural                                                    as currency_plural,
    s.note,
    s.value                                                     as revenue,
    s.accession,
    case when s.country is not null then s.prior_revenue end    as prior_revenue,
    case when s.country is not null then s.prior_accession end  as prior_accession,
    case when s.country is not null then s.value - s.prior_revenue end as change,
    case when s.reason is null then s.average_rate end          as average_rate,
    case when s.reason is null then s.prior_average_rate end    as prior_average_rate,
    s.value - s.prior_revenue - s.local_effect                  as currency_effect,
    s.local_effect,
    s.reason,
    s.period_start,
    s.period_end
from split s
left join (select distinct currency, plural from {{ source('raw', 'treasury_rate_names') }}) n
  on n.currency = s.code
