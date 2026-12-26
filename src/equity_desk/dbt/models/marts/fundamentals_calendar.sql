-- Calendar-year figures per company, built from the quarterly mart.
--
-- Fiscal years end in different months (Walmart's in January, Apple's in
-- September, most in December), so two companies' "latest fiscal year" can
-- end up to a year apart. A calendar year puts every company on the same
-- twelve months, by one stated rule:
--
--   Calendar year Y of a company is its four contiguous fiscal quarters
--   whose last one ends within 46 days of 31 December Y (46 days is half a
--   quarter, so a company whose quarters end every three months has one such
--   quarter end a year). If two quarter ends are that close, as for Costco,
--   whose 12-week quarters end in late November and mid-February, the one
--   nearer 31 December is used (the earlier one on a tie).
--
-- So Walmart's calendar 2025 is its fiscal 2026 (February 2025 to 31 January
-- 2026), Apple's is the second to fourth quarters of fiscal 2025 and the first
-- of fiscal 2026 (to 27 December 2025), and a December filer's is its fiscal year.
--
-- A year is refused (every flow NULL, refusal_reason says why) unless the
-- four quarters are contiguous, the test of mart.ttm: quarter_index (fiscal
-- year x 4 + quarter) goes up by one from each quarter to the next and each
-- quarter starts the day after the previous one ends. A flow is also NULL
-- when one of the four quarters does not report it; it is never a sum of three.
-- quarters_used names the fiscal quarters summed; balance sheet lines are those
-- at the last quarter end.
WITH linked AS (
    SELECT
        *,
        CASE WHEN quarter_index = lag(quarter_index) OVER w + 1
                  AND period_start = lag(period_end) OVER w + 1
             THEN 1 ELSE 0 END                                    AS follows_previous,
        -- the calendar year whose 31 December is nearest this quarter end
        CASE WHEN month(period_end) >= 7 THEN year(period_end)
             ELSE year(period_end) - 1 END                         AS nearest_year
    FROM {{ ref('fundamentals_quarterly') }}
    WINDOW w AS (PARTITION BY ticker ORDER BY period_end)
),
win AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter, quarter_index, period_end, nearest_year,
        cash, current_assets, total_assets, current_liabilities,
        long_term_debt, short_term_debt, equity,
        count(*) OVER w4                                          AS quarters_in_window,
        sum(follows_previous) OVER w3                             AS links_in_window,
        first_value(period_start) OVER w4                         AS window_start,
        first_value(quarter_index) OVER w4                        AS first_quarter_index,
        first_value(fiscal_year) OVER w4                          AS first_fiscal_year,
        first_value(fiscal_quarter) OVER w4                       AS first_fiscal_quarter,
        array_to_string(list_sort(list('FY' || fiscal_year || ' Q' || fiscal_quarter) OVER w4), ', ')
                                                                  AS quarters_listed,
        count(revenue) OVER w4 AS n_revenue,                       sum(revenue) OVER w4 AS s_revenue,
        count(cost_of_revenue) OVER w4 AS n_cost_of_revenue,       sum(cost_of_revenue) OVER w4 AS s_cost_of_revenue,
        count(gross_profit) OVER w4 AS n_gross_profit,             sum(gross_profit) OVER w4 AS s_gross_profit,
        count(operating_income) OVER w4 AS n_operating_income,     sum(operating_income) OVER w4 AS s_operating_income,
        count(pretax_income) OVER w4 AS n_pretax_income,           sum(pretax_income) OVER w4 AS s_pretax_income,
        count(income_tax) OVER w4 AS n_income_tax,                 sum(income_tax) OVER w4 AS s_income_tax,
        count(net_income) OVER w4 AS n_net_income,                 sum(net_income) OVER w4 AS s_net_income,
        count(operating_cash_flow) OVER w4 AS n_operating_cash_flow, sum(operating_cash_flow) OVER w4 AS s_operating_cash_flow,
        count(capex) OVER w4 AS n_capex,                           sum(capex) OVER w4 AS s_capex
    FROM linked
    WINDOW w4 AS (PARTITION BY ticker ORDER BY period_end ROWS BETWEEN 3 PRECEDING AND CURRENT ROW),
           w3 AS (PARTITION BY ticker ORDER BY period_end ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
),
candidates AS (
    SELECT
        *,
        nearest_year                                               AS calendar_year,
        cast(period_end - make_date(nearest_year, 12, 31) AS integer) AS days_from_year_end
    FROM win
    WHERE abs(period_end - make_date(nearest_year, 12, 31)) <= 46
),
chosen AS (
    SELECT * FROM candidates
    QUALIFY row_number() OVER (PARTITION BY ticker, calendar_year
                               ORDER BY abs(days_from_year_end), period_end) = 1
),
flagged AS (
    SELECT
        *,
        CASE
            WHEN quarters_in_window < 4 OR quarter_index - first_quarter_index <> 3
                THEN 'a fiscal quarter is missing'
            WHEN window_start IS NULL
                THEN 'the first quarter has no stored start date'
            WHEN links_in_window < 3
                THEN 'the four quarters do not join (a quarter does not start the day after the previous one ends)'
        END                                                        AS refusal_reason
    FROM chosen
),
summed AS (
    SELECT
        *,
        refusal_reason IS NULL                                     AS contiguous,
        CASE WHEN refusal_reason IS NULL AND n_revenue = 4 THEN s_revenue END                         AS revenue,
        CASE WHEN refusal_reason IS NULL AND n_cost_of_revenue = 4 THEN s_cost_of_revenue END         AS cost_of_revenue,
        CASE WHEN refusal_reason IS NULL AND n_gross_profit = 4 THEN s_gross_profit END               AS gross_profit,
        CASE WHEN refusal_reason IS NULL AND n_operating_income = 4 THEN s_operating_income END       AS operating_income,
        CASE WHEN refusal_reason IS NULL AND n_pretax_income = 4 THEN s_pretax_income END             AS pretax_income,
        CASE WHEN refusal_reason IS NULL AND n_income_tax = 4 THEN s_income_tax END                   AS income_tax,
        CASE WHEN refusal_reason IS NULL AND n_net_income = 4 THEN s_net_income END                   AS net_income,
        CASE WHEN refusal_reason IS NULL AND n_operating_cash_flow = 4 THEN s_operating_cash_flow END AS operating_cash_flow,
        CASE WHEN refusal_reason IS NULL AND n_capex = 4 THEN s_capex END                             AS capex
    FROM flagged
)
SELECT
    ticker,
    calendar_year,
    fiscal_year,
    fiscal_quarter,
    quarter_index,
    first_fiscal_year,
    first_fiscal_quarter,
    first_quarter_index,
    quarters_in_window,
    quarters_listed                                                AS quarters_used,
    window_start,
    period_end,
    days_from_year_end,
    contiguous,
    refusal_reason,
    CASE WHEN contiguous THEN cast(period_end - window_start + 1 AS integer) END AS window_days,
    revenue, cost_of_revenue, gross_profit, operating_income, pretax_income, income_tax,
    net_income, operating_cash_flow, capex,
    operating_cash_flow - capex                                    AS free_cash_flow,
    cash, current_assets, total_assets, current_liabilities, long_term_debt, short_term_debt, equity
FROM summed
ORDER BY ticker, calendar_year
