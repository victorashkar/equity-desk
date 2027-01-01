-- Positions of leveraged funds and asset managers in the CME currency futures
-- of the written contract list (raw.cftc_contracts), from the CFTC's Traders
-- in Financial Futures report: one row per currency and report.
--
--   known_date     the day the row as it now reads was public (positioning.py,
--                  rule 4), never the day it describes (report_date)
--   week           the Monday of the calendar week of report_date
--   first_of_week  the week's first report, the one the weekly series uses
--                  (rule 5): since 14 December 2026 there are two a week
--   *_share        longs less shorts over the contract's open interest
select
    c.currency,
    c.contract_code,
    c.contract,
    r.report_date,
    greatest(r.created_on, r.updated_on)                            as known_date,
    cast(date_trunc('week', r.report_date) as date)                 as week,
    row_number() over (
        partition by c.currency, date_trunc('week', r.report_date)
        order by r.report_date) = 1                                 as first_of_week,
    r.open_interest,
    r.lev_long,
    r.lev_short,
    r.lev_long - r.lev_short                                        as lev_net,
    (r.lev_long - r.lev_short) / nullif(r.open_interest, 0)         as lev_share,
    r.asset_mgr_long,
    r.asset_mgr_short,
    r.asset_mgr_long - r.asset_mgr_short                            as asset_mgr_net,
    (r.asset_mgr_long - r.asset_mgr_short) / nullif(r.open_interest, 0) as asset_mgr_share,
    r.source_url,
    r.retrieved_at
from {{ source('raw', 'cftc_positions') }} r
join {{ source('raw', 'cftc_contracts') }} c on c.contract_code = r.contract_code
