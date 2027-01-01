-- Every holding of every N-PORT report of SPY and QQQ, as filed (nport.py),
-- with its report's dates, its weight and the company it belongs to.
--
--   weight       value / net assets of the report, as a fraction. The filing
--                prints the same figure as a percentage (printed_weight here,
--                also a fraction); a schema test holds the two together.
--   ticker       the stored company, from data/reference/fund_holdings_map.csv
--                by ISIN; NULL for a holding that is not one of the 100.
--   company_key  what the lines of one company share: the ticker, else the
--                issuer part of a US ISIN (US + the first six characters of the
--                CUSIP, the same for every class of one issuer), else the whole
--                ISIN. NULL for a line without an ISIN: a future or a money
--                market fund, which is no company.
select
    h.fund, h.accession, r.report_date, r.filed,
    h.line, h.name, h.title, h.cusip, h.isin, h.lei, h.balance, h.units,
    h.value_usd, h.payoff, h.asset_category,
    h.value_usd / r.net_assets                                  as weight,
    h.pct_of_net_assets / 100                                   as printed_weight,
    m.ticker, m.share_class,
    coalesce(m.ticker,
             case when h.isin like 'US%' then substr(h.isin, 1, 8) else h.isin end) as company_key
from {{ source('raw', 'fund_holdings') }} h
join {{ source('raw', 'fund_reports') }} r on r.fund = h.fund and r.accession = h.accession
left join {{ source('raw', 'fund_holdings_map') }} m on m.isin = h.isin
