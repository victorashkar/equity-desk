-- Ratios per company and fiscal year, in long form with the formula as text.
-- Any NULL input gives a NULL ratio (shown as "not available"), never zero.
-- Growth uses LAG over fiscal years and only when the earlier year is exactly
-- one (or three) years before, so a hole in the data never spans two years.
CREATE OR REPLACE TABLE mart.ratios AS
WITH base AS (
    SELECT
        *,
        coalesce(gross_profit, revenue - cost_of_revenue)         AS gross_profit_used,
        CASE WHEN gross_profit IS NULL AND revenue IS NOT NULL AND cost_of_revenue IS NOT NULL
             THEN 'Revenue - CostOfRevenue (gross profit not tagged)'
             ELSE 'GrossProfit' END                                AS gross_profit_source,
        long_term_debt + short_term_debt                          AS total_debt,
        operating_cash_flow - capex                               AS fcf,
        lag(revenue)    OVER w AS revenue_prev,
        lag(fiscal_year) OVER w AS year_prev,
        lag(revenue, 3) OVER w AS revenue_prev3,
        lag(fiscal_year, 3) OVER w AS year_prev3,
        lag(equity)     OVER w AS equity_prev,
        lag(eps_diluted) OVER w AS eps_prev
    FROM mart.fundamentals_wide
    WINDOW w AS (PARTITION BY ticker ORDER BY fiscal_year)
),
calc AS (
    SELECT
        ticker, fiscal_year, gross_profit_source,
        gross_profit_used / nullif(revenue, 0)                                   AS gross_margin,
        operating_income / nullif(revenue, 0)                                    AS operating_margin,
        net_income / nullif(revenue, 0)                                          AS net_margin,
        CASE WHEN year_prev = fiscal_year - 1
             THEN net_income / nullif((equity + equity_prev) / 2, 0) END        AS roe,
        operating_income * (1 - income_tax / nullif(pretax_income, 0))
            / nullif(equity + total_debt - cash, 0)                              AS roic,
        CASE WHEN year_prev = fiscal_year - 1
             THEN revenue / nullif(revenue_prev, 0) - 1 END                      AS revenue_growth,
        CASE WHEN year_prev3 = fiscal_year - 3 AND revenue_prev3 > 0 AND revenue > 0
             THEN pow(revenue / revenue_prev3, 1.0 / 3) - 1 END                  AS revenue_cagr_3y,
        CASE WHEN year_prev = fiscal_year - 1 AND eps_prev > 0
             THEN eps_diluted / eps_prev - 1 END                                 AS eps_growth,
        fcf                                                                      AS free_cash_flow,
        fcf / nullif(revenue, 0)                                                 AS fcf_margin,
        total_debt / nullif(equity, 0)                                           AS debt_to_equity,
        current_assets / nullif(current_liabilities, 0)                          AS current_ratio,
        operating_income / nullif(interest_expense, 0)                           AS interest_cover
    FROM base
)
SELECT ticker, fiscal_year, ratio, value, formula FROM (
    SELECT ticker, fiscal_year, 'gross_margin' AS ratio, gross_margin AS value,
           '(' || gross_profit_source || ') / Revenue' AS formula FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'operating_margin', operating_margin,
           'OperatingIncomeLoss / Revenue' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'net_margin', net_margin,
           'NetIncomeLoss / Revenue' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'roe', roe,
           'NetIncomeLoss / average(StockholdersEquity this year, last year)' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'roic', roic,
           'OperatingIncome x (1 - IncomeTax / PretaxIncome) / (Equity + LongTermDebt + ShortTermDebt - Cash)' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'revenue_growth', revenue_growth,
           'Revenue / Revenue last year - 1' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'revenue_cagr_3y', revenue_cagr_3y,
           '(Revenue / Revenue three years earlier)^(1/3) - 1' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'eps_growth', eps_growth,
           'Diluted EPS / Diluted EPS last year - 1' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'free_cash_flow', free_cash_flow,
           'Operating cash flow - Capital expenditure' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'fcf_margin', fcf_margin,
           '(Operating cash flow - Capital expenditure) / Revenue' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'debt_to_equity', debt_to_equity,
           '(LongTermDebt + ShortTermDebt) / StockholdersEquity' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'current_ratio', current_ratio,
           'AssetsCurrent / LiabilitiesCurrent' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'interest_cover', interest_cover,
           'OperatingIncomeLoss / InterestExpense' FROM calc
)
ORDER BY ticker, fiscal_year, ratio;
