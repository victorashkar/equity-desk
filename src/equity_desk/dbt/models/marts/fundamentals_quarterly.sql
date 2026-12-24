-- One row per company and fiscal quarter of the calendar (quarterly.py), one
-- column per quarterly concept. Flows are the quarter's own three months;
-- balance sheet lines are at the quarter end. NULL means not reported.
-- quarter_index counts quarters (fiscal_year x 4 + quarter), so consecutive
-- quarters differ by exactly one, across fiscal years too.
WITH by_concept AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter,
        max(value) FILTER (WHERE concept = 'revenue')              AS revenue,
        max(value) FILTER (WHERE concept = 'cost_of_revenue')      AS cost_of_revenue,
        max(value) FILTER (WHERE concept = 'gross_profit')         AS gross_profit,
        max(value) FILTER (WHERE concept = 'operating_income')     AS operating_income,
        max(value) FILTER (WHERE concept = 'pretax_income')        AS pretax_income,
        max(value) FILTER (WHERE concept = 'income_tax')           AS income_tax,
        max(value) FILTER (WHERE concept = 'net_income')           AS net_income,
        max(value) FILTER (WHERE concept = 'operating_cash_flow')  AS operating_cash_flow,
        max(value) FILTER (WHERE concept = 'capex')                AS capex,
        max(value) FILTER (WHERE concept = 'cash')                 AS cash,
        max(value) FILTER (WHERE concept = 'current_assets')       AS current_assets,
        max(value) FILTER (WHERE concept = 'total_assets')         AS total_assets,
        max(value) FILTER (WHERE concept = 'current_liabilities')  AS current_liabilities,
        max(value) FILTER (WHERE concept = 'long_term_debt')       AS long_term_debt,
        max(value) FILTER (WHERE concept = 'short_term_debt')      AS short_term_debt,
        max(value) FILTER (WHERE concept = 'equity')               AS equity,
        bool_or(derived) FILTER (WHERE concept = 'revenue')        AS revenue_derived
    FROM {{ ref('stg_quarterly_fundamentals') }}
    GROUP BY ticker, fiscal_year, fiscal_quarter
)
SELECT
    c.ticker,
    cast(c.fiscal_year AS integer)                      AS fiscal_year,
    cast(c.fiscal_quarter AS integer)                   AS fiscal_quarter,
    cast(c.fiscal_year AS integer) * 4 + cast(c.fiscal_quarter AS integer) AS quarter_index,
    cast(c.period_start AS date)                        AS period_start,
    cast(c.period_end AS date)                          AS period_end,
    p.* EXCLUDE (ticker, fiscal_year, fiscal_quarter)
FROM {{ source('normalised', 'fiscal_quarters') }} c
LEFT JOIN by_concept p USING (ticker, fiscal_year, fiscal_quarter)
