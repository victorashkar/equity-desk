-- One row per company and fiscal year, one column per concept.
-- A concept the filings do not report stays NULL (shown as "not available").
-- One exception: loans the company facts lack are taken from the loans line
-- of the Exhibit 13 balance sheet (stg_printed_loans) when one was read
-- (Wells Fargo, which tags its loans only by portfolio).
SELECT
    ticker,
    fiscal_year,
    max(period_end)                                                    AS period_end,
    max(value) FILTER (WHERE concept = 'revenue')                      AS revenue,
    max(value) FILTER (WHERE concept = 'net_interest_income')          AS net_interest_income,
    max(value) FILTER (WHERE concept = 'provision_for_credit_losses')  AS provision_for_credit_losses,
    max(value) FILTER (WHERE concept = 'cost_of_revenue')              AS cost_of_revenue,
    max(value) FILTER (WHERE concept = 'gross_profit')                 AS gross_profit,
    max(value) FILTER (WHERE concept = 'rnd')                          AS rnd,
    max(value) FILTER (WHERE concept = 'sga')                          AS sga,
    max(value) FILTER (WHERE concept = 'operating_income')             AS operating_income,
    max(value) FILTER (WHERE concept = 'interest_expense')             AS interest_expense,
    max(value) FILTER (WHERE concept = 'interest_income')              AS interest_income,
    max(value) FILTER (WHERE concept = 'pretax_income')                AS pretax_income,
    max(value) FILTER (WHERE concept = 'income_tax')                   AS income_tax,
    max(value) FILTER (WHERE concept = 'net_income')                   AS net_income,
    max(value) FILTER (WHERE concept = 'depreciation')                 AS depreciation,
    max(value) FILTER (WHERE concept = 'eps_diluted')                  AS eps_diluted,
    max(value) FILTER (WHERE concept = 'shares_diluted')               AS shares_diluted,
    max(value) FILTER (WHERE concept = 'operating_cash_flow')          AS operating_cash_flow,
    max(value) FILTER (WHERE concept = 'capex')                        AS capex,
    max(value) FILTER (WHERE concept = 'share_based_compensation')     AS share_based_compensation,
    max(value) FILTER (WHERE concept = 'dividends_paid')               AS dividends_paid,
    max(value) FILTER (WHERE concept = 'buybacks')                     AS buybacks,
    max(value) FILTER (WHERE concept = 'cash')                         AS cash,
    max(value) FILTER (WHERE concept = 'current_assets')               AS current_assets,
    max(value) FILTER (WHERE concept = 'total_assets')                 AS total_assets,
    max(value) FILTER (WHERE concept = 'ppe_net')                      AS ppe_net,
    coalesce(max(value) FILTER (WHERE concept = 'loans'),
             max(pl.loans))                                            AS loans,
    max(value) FILTER (WHERE concept = 'current_liabilities')          AS current_liabilities,
    max(value) FILTER (WHERE concept = 'total_liabilities')            AS total_liabilities,
    max(value) FILTER (WHERE concept = 'long_term_debt')               AS long_term_debt,
    max(value) FILTER (WHERE concept = 'short_term_debt')              AS short_term_debt,
    max(value) FILTER (WHERE concept = 'equity')                       AS equity,
    max(value) FILTER (WHERE concept = 'retained_earnings')            AS retained_earnings,
    -- The working capital cycle (mart.working_capital)
    max(value) FILTER (WHERE concept = 'receivables')                  AS receivables,
    max(value) FILTER (WHERE concept = 'inventory')                    AS inventory,
    max(value) FILTER (WHERE concept = 'payables')                     AS payables,
    -- Where the cash went (mart.capital_allocation)
    max(value) FILTER (WHERE concept = 'acquisitions')                 AS acquisitions,
    max(value) FILTER (WHERE concept = 'net_debt_issued')              AS net_debt_issued,
    max(value) FILTER (WHERE concept = 'shares_issued')                AS shares_issued,
    max(value) FILTER (WHERE concept = 'cash_change')                  AS cash_change,
    -- The bridge from enterprise value to equity value (bridge.py)
    max(value) FILTER (WHERE concept = 'short_term_investments')       AS short_term_investments,
    max(value) FILTER (WHERE concept = 'operating_lease_liability')    AS operating_lease_liability,
    max(value) FILTER (WHERE concept = 'operating_lease_cost')         AS operating_lease_cost,
    max(value) FILTER (WHERE concept = 'preferred_stock')              AS preferred_stock,
    max(value) FILTER (WHERE concept = 'noncontrolling_interests')     AS noncontrolling_interests,
    max(value) FILTER (WHERE concept = 'redeemable_noncontrolling_interests') AS redeemable_noncontrolling_interests
FROM {{ ref('stg_fundamentals') }} f
LEFT JOIN (SELECT ticker AS pl_ticker, fiscal_year AS pl_year, loans
           FROM {{ ref('stg_printed_loans') }}) pl
       ON pl.pl_ticker = f.ticker AND pl.pl_year = f.fiscal_year
GROUP BY ticker, fiscal_year
