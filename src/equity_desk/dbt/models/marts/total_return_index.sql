-- Daily price and total return index per symbol, both 1 on the first stored
-- close. The total return index reinvests each cash dividend at the ex-date
-- close:
--
--     index_t = index_{t-1} x (close_t + dividend_t) / close_{t-1}
--
-- with dividend_t the cash paid per share going ex on day t (0 on any other
-- day, so a day without a stored dividend gives the price return, never a
-- zero), and the price index is close_t / first close. Two dividends with the
-- same ex-date (a special and a regular one) are added. The product is taken
-- as exp(sum of logs), so it differs from the step-by-step product only by
-- rounding (evaluation.check_total_return_index recomputes every row).
with prices as (
    select symbol, asset_class, date, close
    from {{ ref('stg_prices') }}
),

dividends as (
    select symbol, ex_date, sum(amount) as amount, count(*) as events
    from {{ ref('stg_dividends') }}
    group by symbol, ex_date
),

daily as (
    select
        p.symbol,
        p.asset_class,
        p.date,
        p.close,
        lag(p.close) over w as previous_close,
        coalesce(d.amount, 0) as dividend,
        coalesce(d.events, 0) as dividend_events,
        first_value(p.close) over w as first_close,
        row_number() over w as day_number
    from prices p
    left join dividends d on d.symbol = p.symbol and d.ex_date = p.date
    window w as (partition by p.symbol order by p.date)
),

growth as (
    select
        *,
        case when previous_close is null then null else close / previous_close - 1 end
            as price_return,
        case when previous_close is null then null
             else (close + dividend) / previous_close - 1 end as total_return
    from daily
)

select
    symbol,
    asset_class,
    date,
    close,
    previous_close,
    dividend,
    dividend_events,
    price_return,
    total_return,
    close / first_close as price_index,
    exp(sum(coalesce(ln(1 + total_return), 0)) over (
        partition by symbol order by date rows between unbounded preceding and current row))
        as total_return_index,
    sum(dividend) over (
        partition by symbol order by date rows between unbounded preceding and current row)
        as dividends_to_date
from growth
