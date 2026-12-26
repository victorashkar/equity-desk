-- Calendar-year ratios per company in long form with the formula as text,
-- like mart.ratios_ttm. Flows are mart.fundamentals_calendar's sums of the
-- four fiscal quarters whose last one ends within 46 days of 31 December
-- (NULL when a quarter is missing or the four do not join); balance sheet
-- lines are at that last quarter end. Any NULL input gives a NULL ratio.
--
-- Growth compares calendar year Y with calendar year Y - 1 of the same
-- company, and only when the two years are eight contiguous quarters: both
-- years contiguous, Y - 1's last quarter exactly four quarters before Y's,
-- and Y's first quarter starting the day after Y - 1's last one ends. A
-- growth is also NULL when Y - 1's figure is zero or negative.
WITH years AS (
    SELECT
        c.*,
        p.revenue                                                    AS revenue_year_before,
        p.operating_income                                           AS operating_income_year_before,
        p.net_income                                                 AS net_income_year_before,
        coalesce(c.contiguous AND p.contiguous
                 AND p.quarter_index = c.quarter_index - 4
                 AND c.window_start = p.period_end + 1, false)       AS years_join
    FROM {{ ref('fundamentals_calendar') }} c
    LEFT JOIN {{ ref('fundamentals_calendar') }} p
           ON p.ticker = c.ticker AND p.calendar_year = c.calendar_year - 1
),
calc AS (
    SELECT
        ticker, calendar_year, fiscal_year, fiscal_quarter, period_end, quarters_used,
        CASE WHEN gross_profit IS NULL AND revenue IS NOT NULL AND cost_of_revenue IS NOT NULL
             THEN 'Revenue - CostOfRevenue (gross profit not tagged)'
             ELSE 'GrossProfit' END                                  AS gross_profit_source,
        revenue, operating_income, net_income, free_cash_flow,
        coalesce(gross_profit, revenue - cost_of_revenue) / nullif(revenue, 0) AS gross_margin,
        operating_income / nullif(revenue, 0)                        AS operating_margin,
        net_income / nullif(revenue, 0)                              AS net_margin,
        free_cash_flow / nullif(revenue, 0)                          AS fcf_margin,
        net_income / nullif(equity, 0)                               AS roe,
        operating_income * (1 - income_tax / nullif(pretax_income, 0))
            / nullif(equity + long_term_debt + short_term_debt - cash, 0) AS roic,
        CASE WHEN years_join AND revenue_year_before > 0
             THEN revenue / revenue_year_before - 1 END              AS revenue_growth,
        CASE WHEN years_join AND operating_income_year_before > 0
             THEN operating_income / operating_income_year_before - 1 END AS operating_income_growth,
        CASE WHEN years_join AND net_income_year_before > 0
             THEN net_income / net_income_year_before - 1 END        AS net_income_growth,
        (long_term_debt + short_term_debt) / nullif(equity, 0)       AS debt_to_equity,
        current_assets / nullif(current_liabilities, 0)              AS current_ratio
    FROM years
)
SELECT ticker, calendar_year, fiscal_year, fiscal_quarter, period_end, quarters_used,
       ratio, value, formula FROM (
    SELECT *, 'revenue' AS ratio, revenue AS value,
           'Sum of Revenue over the four fiscal quarters to the quarter end nearest 31 December (within 46 days)' AS formula FROM calc
    UNION ALL SELECT *, 'operating_income', operating_income,
           'Sum of OperatingIncomeLoss over the four fiscal quarters to the quarter end nearest 31 December (within 46 days)' FROM calc
    UNION ALL SELECT *, 'net_income', net_income,
           'Sum of NetIncomeLoss over the four fiscal quarters to the quarter end nearest 31 December (within 46 days)' FROM calc
    UNION ALL SELECT *, 'free_cash_flow', free_cash_flow,
           'Calendar-year Operating cash flow - calendar-year Capital expenditure' FROM calc
    UNION ALL SELECT *, 'gross_margin', gross_margin,
           '(Calendar-year ' || gross_profit_source || ') / calendar-year Revenue' FROM calc
    UNION ALL SELECT *, 'operating_margin', operating_margin,
           'Calendar-year OperatingIncomeLoss / calendar-year Revenue' FROM calc
    UNION ALL SELECT *, 'net_margin', net_margin,
           'Calendar-year NetIncomeLoss / calendar-year Revenue' FROM calc
    UNION ALL SELECT *, 'fcf_margin', fcf_margin,
           '(Calendar-year Operating cash flow - calendar-year Capital expenditure) / calendar-year Revenue' FROM calc
    UNION ALL SELECT *, 'roe', roe,
           'Calendar-year NetIncomeLoss / StockholdersEquity at the last quarter end' FROM calc
    UNION ALL SELECT *, 'roic', roic,
           'Calendar-year OperatingIncome x (1 - IncomeTax / PretaxIncome) / (Equity + LongTermDebt + ShortTermDebt - Cash at the last quarter end)' FROM calc
    UNION ALL SELECT *, 'revenue_growth', revenue_growth,
           'Calendar-year Revenue / the previous calendar year''s - 1 (eight contiguous quarters, previous year positive)' FROM calc
    UNION ALL SELECT *, 'operating_income_growth', operating_income_growth,
           'Calendar-year OperatingIncomeLoss / the previous calendar year''s - 1 (eight contiguous quarters, previous year positive)' FROM calc
    UNION ALL SELECT *, 'net_income_growth', net_income_growth,
           'Calendar-year NetIncomeLoss / the previous calendar year''s - 1 (eight contiguous quarters, previous year positive)' FROM calc
    UNION ALL SELECT *, 'debt_to_equity', debt_to_equity,
           '(LongTermDebt + ShortTermDebt) / StockholdersEquity at the last quarter end' FROM calc
    UNION ALL SELECT *, 'current_ratio', current_ratio,
           'AssetsCurrent / LiabilitiesCurrent at the last quarter end' FROM calc
)
ORDER BY ticker, calendar_year, ratio
