-- Weekly futures positioning per currency with its z-score: this week's net
-- share of open interest against the weekly net shares of the three years
-- before it (positioning.py, rules 3 to 6).
--
--   mean, sd   over the earlier weekly reports whose report date lies in the
--              three years before this one and that were known by this
--              report's known_date; this week is left out; sd is the sample
--              standard deviation
--              (both added up in date order, so a rebuild gives the same bits)
--   reports    how many reports those are
--   z          (share - mean) / sd, NULL with a reason when there are fewer
--              than 104 reports (two years) or the share never moved
with weekly as (
    select * from {{ ref('stg_futures_positions') }} where first_of_week
),
baseline as (
    select
        w.currency,
        w.week,
        count(b.report_date)            as reports,
        avg(b.lev_share order by b.report_date)                as lev_mean,
        stddev_samp(b.lev_share order by b.report_date)        as lev_sd,
        avg(b.asset_mgr_share order by b.report_date)          as asset_mgr_mean,
        stddev_samp(b.asset_mgr_share order by b.report_date)  as asset_mgr_sd
    from weekly w
    left join weekly b
      on b.currency = w.currency
     and b.report_date < w.report_date
     and b.report_date >= w.report_date - interval 3 year
     and b.known_date <= w.known_date
    group by w.currency, w.week
),
reasoned as (
    select
        w.*, b.reports, b.lev_mean, b.lev_sd, b.asset_mgr_mean, b.asset_mgr_sd,
        case
            when b.reports < 104 then 'fewer than 104 weekly reports'
            when b.lev_sd = 0 or b.asset_mgr_sd = 0 then 'no variation'
        end as reason
    from weekly w
    join baseline b on b.currency = w.currency and b.week = w.week
)
select
    currency, contract_code, contract, week, report_date, known_date, open_interest,
    lev_long, lev_short, lev_net, lev_share, lev_mean, lev_sd,
    case when reason is null then (lev_share - lev_mean) / lev_sd end       as lev_z,
    asset_mgr_long, asset_mgr_short, asset_mgr_net, asset_mgr_share, asset_mgr_mean, asset_mgr_sd,
    case when reason is null
         then (asset_mgr_share - asset_mgr_mean) / asset_mgr_sd end         as asset_mgr_z,
    reports,
    reason,
    source_url,
    retrieved_at
from reasoned
