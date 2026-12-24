-- Trailing twelve months (TTM) per company, at the end of every fiscal quarter.
--
-- A flow's TTM value is the sum of the quarter and the three before it, with
-- window functions over the company's quarters in date order. It is given only
-- when all four quarters report the flow and the four are contiguous:
--   * quarter_index goes up by exactly one from each quarter to the next, so
--     no quarter is missing from the calendar, and
--   * each quarter starts the day after the previous one ends, and the first
--     quarter's start is known (it is not when the quarter before it is not stored).
-- Otherwise the TTM value is NULL ("not available"), never a sum of three.
-- Balance sheet lines are those at the window's last quarter end.
WITH linked AS (
    SELECT
        *,
        CASE WHEN quarter_index = lag(quarter_index) OVER w + 1
                  AND period_start = lag(period_end) OVER w + 1
             THEN 1 ELSE 0 END                                    AS follows_previous
    FROM {{ ref('fundamentals_quarterly') }}
    WINDOW w AS (PARTITION BY ticker ORDER BY period_end)
),
win AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter, quarter_index, period_end,
        cash, current_assets, total_assets, current_liabilities,
        long_term_debt, short_term_debt, equity,
        count(*) OVER w4                                          AS quarters_in_window,
        sum(follows_previous) OVER w3                             AS links_in_window,
        first_value(period_start) OVER w4                         AS window_start,
        count(revenue) OVER w4 AS n_revenue,                       sum(revenue) OVER w4 AS s_revenue,
        count(cost_of_revenue) OVER w4 AS n_cost_of_revenue,       sum(cost_of_revenue) OVER w4 AS s_cost_of_revenue,
        count(gross_profit) OVER w4 AS n_gross_profit,             sum(gross_profit) OVER w4 AS s_gross_profit,
        count(operating_income) OVER w4 AS n_operating_income,     sum(operating_income) OVER w4 AS s_operating_income,
        count(pretax_income) OVER w4 AS n_pretax_income,           sum(pretax_income) OVER w4 AS s_pretax_income,
        count(income_tax) OVER w4 AS n_income_tax,                 sum(income_tax) OVER w4 AS s_income_tax,
        count(net_income) OVER w4 AS n_net_income,                 sum(net_income) OVER w4 AS s_net_income,
        count(operating_cash_flow) OVER w4 AS n_operating_cash_flow, sum(operating_cash_flow) OVER w4 AS s_operating_cash_flow,
        count(capex) OVER w4 AS n_capex,                           sum(capex) OVER w4 AS s_capex,
        max(period_end) OVER (PARTITION BY ticker)                AS latest_quarter_end
    FROM linked
    -- w3: this quarter's link to the previous one and the two links before it,
    -- the three links inside a four-quarter window.
    WINDOW w4 AS (PARTITION BY ticker ORDER BY period_end ROWS BETWEEN 3 PRECEDING AND CURRENT ROW),
           w3 AS (PARTITION BY ticker ORDER BY period_end ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
),
flagged AS (
    SELECT *, coalesce(quarters_in_window = 4 AND links_in_window = 3 AND window_start IS NOT NULL, false)
                                                                    AS contiguous
    FROM win
)
SELECT
    ticker, fiscal_year, fiscal_quarter, quarter_index,
    CASE WHEN contiguous THEN window_start END                     AS window_start,
    period_end,
    period_end = latest_quarter_end                                AS is_latest,
    quarters_in_window,
    contiguous,
    CASE WHEN contiguous THEN cast(period_end - window_start + 1 AS integer) END AS window_days,
    CASE WHEN contiguous AND n_revenue = 4 THEN s_revenue END                         AS revenue,
    CASE WHEN contiguous AND n_cost_of_revenue = 4 THEN s_cost_of_revenue END         AS cost_of_revenue,
    CASE WHEN contiguous AND n_gross_profit = 4 THEN s_gross_profit END               AS gross_profit,
    CASE WHEN contiguous AND n_operating_income = 4 THEN s_operating_income END       AS operating_income,
    CASE WHEN contiguous AND n_pretax_income = 4 THEN s_pretax_income END             AS pretax_income,
    CASE WHEN contiguous AND n_income_tax = 4 THEN s_income_tax END                   AS income_tax,
    CASE WHEN contiguous AND n_net_income = 4 THEN s_net_income END                   AS net_income,
    CASE WHEN contiguous AND n_operating_cash_flow = 4 THEN s_operating_cash_flow END AS operating_cash_flow,
    CASE WHEN contiguous AND n_capex = 4 THEN s_capex END                             AS capex,
    cash, current_assets, total_assets, current_liabilities, long_term_debt, short_term_debt, equity
FROM flagged
