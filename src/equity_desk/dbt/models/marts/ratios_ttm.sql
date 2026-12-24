-- Trailing twelve-month ratios per company and quarter end, in long form with
-- the formula as text, like mart.ratios. Flows are the TTM sums of mart.ttm
-- (NULL when a quarter is missing or the quarters are not contiguous);
-- balance sheet lines are at the latest quarter end of the window. Any NULL
-- input gives a NULL ratio. Growth is mart.ttm_growth's: the TTM against the
-- TTM four quarters earlier, over eight contiguous quarters, and only when the
-- year-earlier figure is positive.
WITH base AS (
    SELECT
        t.*,
        coalesce(t.gross_profit, t.revenue - t.cost_of_revenue)     AS gross_profit_used,
        CASE WHEN t.gross_profit IS NULL AND t.revenue IS NOT NULL AND t.cost_of_revenue IS NOT NULL
             THEN 'TTM Revenue - TTM CostOfRevenue (gross profit not tagged)'
             ELSE 'TTM GrossProfit' END                              AS gross_profit_source,
        t.long_term_debt + t.short_term_debt                         AS total_debt,
        t.operating_cash_flow - t.capex                              AS fcf,
        g.revenue_growth,
        g.operating_income_growth,
        g.net_income_growth
    FROM {{ ref('ttm') }} t
    LEFT JOIN {{ ref('ttm_growth') }} g USING (ticker, fiscal_year, fiscal_quarter)
),
calc AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter, period_end, gross_profit_source,
        revenue, operating_income, net_income,
        fcf                                                            AS free_cash_flow,
        gross_profit_used / nullif(revenue, 0)                         AS gross_margin,
        operating_income / nullif(revenue, 0)                          AS operating_margin,
        net_income / nullif(revenue, 0)                                AS net_margin,
        fcf / nullif(revenue, 0)                                       AS fcf_margin,
        net_income / nullif(equity, 0)                                 AS roe,
        operating_income * (1 - income_tax / nullif(pretax_income, 0))
            / nullif(equity + total_debt - cash, 0)                    AS roic,
        revenue_growth, operating_income_growth, net_income_growth,
        total_debt / nullif(equity, 0)                                 AS debt_to_equity,
        current_assets / nullif(current_liabilities, 0)                AS current_ratio
    FROM base
)
SELECT ticker, fiscal_year, fiscal_quarter, period_end, ratio, value, formula FROM (
    SELECT *, 'revenue' AS ratio, revenue AS value,
           'Sum of the last four quarters of Revenue' AS formula FROM calc
    UNION ALL SELECT *, 'operating_income', operating_income,
           'Sum of the last four quarters of OperatingIncomeLoss' FROM calc
    UNION ALL SELECT *, 'net_income', net_income,
           'Sum of the last four quarters of NetIncomeLoss' FROM calc
    UNION ALL SELECT *, 'free_cash_flow', free_cash_flow,
           'TTM Operating cash flow - TTM Capital expenditure' FROM calc
    UNION ALL SELECT *, 'gross_margin', gross_margin,
           '(' || gross_profit_source || ') / TTM Revenue' FROM calc
    UNION ALL SELECT *, 'operating_margin', operating_margin,
           'TTM OperatingIncomeLoss / TTM Revenue' FROM calc
    UNION ALL SELECT *, 'net_margin', net_margin,
           'TTM NetIncomeLoss / TTM Revenue' FROM calc
    UNION ALL SELECT *, 'fcf_margin', fcf_margin,
           '(TTM Operating cash flow - TTM Capital expenditure) / TTM Revenue' FROM calc
    UNION ALL SELECT *, 'roe', roe,
           'TTM NetIncomeLoss / StockholdersEquity at the latest quarter end' FROM calc
    UNION ALL SELECT *, 'roic', roic,
           'TTM OperatingIncome x (1 - TTM IncomeTax / TTM PretaxIncome) / (Equity + LongTermDebt + ShortTermDebt - Cash at the latest quarter end)' FROM calc
    UNION ALL SELECT *, 'revenue_growth', revenue_growth,
           'TTM Revenue / TTM Revenue four quarters earlier - 1 (eight contiguous quarters)' FROM calc
    UNION ALL SELECT *, 'operating_income_growth', operating_income_growth,
           'TTM OperatingIncomeLoss / TTM OperatingIncomeLoss four quarters earlier - 1 (eight contiguous quarters, earlier TTM positive)' FROM calc
    UNION ALL SELECT *, 'net_income_growth', net_income_growth,
           'TTM NetIncomeLoss / TTM NetIncomeLoss four quarters earlier - 1 (eight contiguous quarters, earlier TTM positive)' FROM calc
    UNION ALL SELECT *, 'debt_to_equity', debt_to_equity,
           '(LongTermDebt + ShortTermDebt) / StockholdersEquity at the latest quarter end' FROM calc
    UNION ALL SELECT *, 'current_ratio', current_ratio,
           'AssetsCurrent / LiabilitiesCurrent at the latest quarter end' FROM calc
)
ORDER BY ticker, period_end, ratio
