-- One row per company and fiscal year, one column per concept.
-- A concept the filings do not report stays NULL (shown as "not available").
CREATE OR REPLACE TABLE mart.fundamentals_wide AS
SELECT
    ticker,
    fiscal_year,
    max(period_end)                                                    AS period_end,
    max(value) FILTER (WHERE concept = 'revenue')                      AS revenue,
    max(value) FILTER (WHERE concept = 'cost_of_revenue')              AS cost_of_revenue,
    max(value) FILTER (WHERE concept = 'gross_profit')                 AS gross_profit,
    max(value) FILTER (WHERE concept = 'rnd')                          AS rnd,
    max(value) FILTER (WHERE concept = 'sga')                          AS sga,
    max(value) FILTER (WHERE concept = 'operating_income')             AS operating_income,
    max(value) FILTER (WHERE concept = 'interest_expense')             AS interest_expense,
    max(value) FILTER (WHERE concept = 'pretax_income')                AS pretax_income,
    max(value) FILTER (WHERE concept = 'income_tax')                   AS income_tax,
    max(value) FILTER (WHERE concept = 'net_income')                   AS net_income,
    max(value) FILTER (WHERE concept = 'depreciation')                 AS depreciation,
    max(value) FILTER (WHERE concept = 'eps_diluted')                  AS eps_diluted,
    max(value) FILTER (WHERE concept = 'shares_diluted')               AS shares_diluted,
    max(value) FILTER (WHERE concept = 'operating_cash_flow')          AS operating_cash_flow,
    max(value) FILTER (WHERE concept = 'capex')                        AS capex,
    max(value) FILTER (WHERE concept = 'dividends_paid')               AS dividends_paid,
    max(value) FILTER (WHERE concept = 'buybacks')                     AS buybacks,
    max(value) FILTER (WHERE concept = 'cash')                         AS cash,
    max(value) FILTER (WHERE concept = 'current_assets')               AS current_assets,
    max(value) FILTER (WHERE concept = 'total_assets')                 AS total_assets,
    max(value) FILTER (WHERE concept = 'current_liabilities')          AS current_liabilities,
    max(value) FILTER (WHERE concept = 'total_liabilities')            AS total_liabilities,
    max(value) FILTER (WHERE concept = 'long_term_debt')               AS long_term_debt,
    max(value) FILTER (WHERE concept = 'short_term_debt')              AS short_term_debt,
    max(value) FILTER (WHERE concept = 'equity')                       AS equity
FROM staging.fundamentals
GROUP BY ticker, fiscal_year;
