-- Ratios per company and fiscal year, in long form with the formula as text.
-- Any NULL input gives a NULL ratio (shown as "not available"), never zero.
-- Growth uses LAG over fiscal years and only when the earlier year is exactly
-- one (or three) years before, so a hole in the data never spans two years.
-- The three bank ratios (provision to average loans, net interest income to
-- average assets, net interest margin) are computed only for finance,
-- insurance and real-estate filers (SIC 6000 to 6799): elsewhere the same
-- tags hold other things (an industrial company's net interest below
-- operating income, a phone company's device payment receivables), so they
-- stay NULL there. Net interest margin divides by the average
-- interest-earning assets the bank prints in the average balance table of its
-- latest 10-K (stg_average_balances); a year or a bank without that figure
-- has no margin, never one on total assets in its place.
WITH base AS (
    SELECT
        fw.*,
        coalesce(try_cast(c.sic AS integer) BETWEEN 6000 AND 6799, false) AS is_finance,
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
        lag(eps_diluted) OVER w AS eps_prev,
        lag(loans)      OVER w AS loans_prev,
        lag(total_assets) OVER w AS total_assets_prev,
        ab.average_interest_earning_assets
    FROM {{ ref('fundamentals_wide') }} fw
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = fw.ticker
    LEFT JOIN (SELECT ticker AS ab_ticker, fiscal_year AS ab_year, average_interest_earning_assets
               FROM {{ ref('stg_average_balances') }}) ab
           ON ab.ab_ticker = fw.ticker AND ab.ab_year = fw.fiscal_year
    WINDOW w AS (PARTITION BY fw.ticker ORDER BY fw.fiscal_year)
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
        operating_income / nullif(interest_expense, 0)                           AS interest_cover,
        CASE WHEN is_finance AND year_prev = fiscal_year - 1
             THEN provision_for_credit_losses / nullif((loans + loans_prev) / 2, 0) END
                                                                                 AS provision_to_average_loans,
        CASE WHEN is_finance AND year_prev = fiscal_year - 1
             THEN net_interest_income / nullif((total_assets + total_assets_prev) / 2, 0) END
                                                                                 AS nii_to_average_assets,
        CASE WHEN is_finance
             THEN net_interest_income / nullif(average_interest_earning_assets, 0) END
                                                                                 AS net_interest_margin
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
    UNION ALL SELECT ticker, fiscal_year, 'provision_to_average_loans', provision_to_average_loans,
           'Provision for credit losses / average(Loans this year, last year); finance filers only' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'nii_to_average_assets', nii_to_average_assets,
           'InterestIncomeExpenseNet / average(Assets this year, last year); finance filers only' FROM calc
    UNION ALL SELECT ticker, fiscal_year, 'net_interest_margin', net_interest_margin,
           'InterestIncomeExpenseNet / average interest-earning assets (read from the average balance table of the 10-K); finance filers only' FROM calc
)
ORDER BY ticker, fiscal_year, ratio
