-- What the warranted-multiple regressions are fitted on: one row per company,
-- basis (fy: the latest fiscal year, ttm: the trailing twelve months to the
-- latest quarter end) and multiple (ev_ebit, pe), with the multiple, its two
-- explanatory figures and either included = true or the reason it is left out.
--
--   EV/EBIT is explained by input_1 = ROIC and input_2 = revenue growth
--   P/E     is explained by input_1 = revenue growth and input_2 = payout
--
-- The multiples are those of valuation_snapshot (latest stored close), ROIC and
-- growth those of ratios and ratios_ttm. ROIC on zero or negative invested
-- capital is no return on anything (the rule of ratio_percentiles), so it
-- counts as missing.
--
-- Payout:
--   fy   dividends paid / net income of the 10-K. A company that tags no
--        dividends paid and has no ex-dividend date in the stored price data in
--        that fiscal year paid none: 0. With an ex-date it stays missing.
--   ttm  the 10-Q extract holds no dividends line, so: dividends per share going
--        ex inside the four quarters x cover-page shares (both on the close's
--        split basis) / TTM net income.
--
-- A company is left out for the first of these that applies:
--   1. it is a finance filer (SIC 6000 to 6799);
--   2. the multiple is missing (the line that is missing is named);
--   3. the multiple is negative or meaningless: operating income, enterprise
--      value or earnings not positive;
--   4. the multiple lies more than eight interquartile ranges beyond the
--      quartiles (quantile_cont, linear) of the positive multiples left after
--      1 to 3, the same rule that cuts the Screener's scatter axes;
--   5. ROIC, revenue growth or payout is missing.
-- The bridge columns (company_figure, net_claims, shares) carry what turns a
-- multiple into a value per share in warranted_multiples.
WITH last_ttm AS (
    SELECT * FROM {{ ref('ttm') }} WHERE is_latest
),
fy_ratios AS (
    SELECT ticker, fiscal_year,
           max(value) FILTER (WHERE ratio = 'roic')           AS roic,
           max(value) FILTER (WHERE ratio = 'revenue_growth') AS revenue_growth
    FROM {{ ref('ratios') }} GROUP BY ticker, fiscal_year
),
ttm_figures AS (
    SELECT ticker, period_end,
           max(value) FILTER (WHERE ratio = 'roic')           AS roic,
           max(value) FILTER (WHERE ratio = 'revenue_growth') AS revenue_growth
    FROM {{ ref('ratios_ttm') }} GROUP BY ticker, period_end
),
years AS (
    SELECT *, lag(period_end) OVER (PARTITION BY ticker ORDER BY fiscal_year) AS previous_end,
           lag(fiscal_year) OVER (PARTITION BY ticker ORDER BY fiscal_year)   AS previous_year
    FROM {{ ref('fundamentals_wide') }}
),
last_year AS (
    SELECT * FROM years
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY fiscal_year DESC) = 1
),
-- One row per company with everything both bases read.
company AS (
    SELECT
        c.ticker,
        coalesce(try_cast(c.sic AS integer) BETWEEN 6000 AND 6799, false) AS is_finance,
        y.fiscal_year, y.period_end AS fy_end,
        v.price, v.price_date, v.market_cap, v.other_claims,
        v.shares * v.shares_split_factor                      AS shares,
        y.operating_income, v.total_debt, y.cash, y.net_income,
        v.eps_diluted_adjusted, v.enterprise_value, v.ev_ebit, v.pe,
        r.roic, r.revenue_growth,
        y.equity + y.long_term_debt + y.short_term_debt - y.cash AS invested_capital,
        CASE WHEN y.net_income > 0 THEN
             CASE WHEN y.dividends_paid IS NOT NULL THEN y.dividends_paid / y.net_income
                  WHEN v.price IS NOT NULL AND NOT EXISTS (
                       SELECT 1 FROM {{ ref('stg_dividends') }} d WHERE d.symbol = y.ticker
                       AND d.ex_date <= y.period_end
                       AND d.ex_date > CASE WHEN y.previous_year = y.fiscal_year - 1 THEN y.previous_end
                                            ELSE y.period_end - 365 END) THEN 0.0 END
        END                                                   AS payout,
        t.period_end AS ttm_end, t.operating_income AS ttm_operating_income,
        t.net_income AS ttm_net_income,
        t.long_term_debt + t.short_term_debt - t.cash         AS ttm_net_debt,
        t.equity + t.long_term_debt + t.short_term_debt - t.cash AS ttm_invested_capital,
        v.enterprise_value_ttm, v.ev_ebit_ttm, v.pe_ttm,
        q.roic AS ttm_roic, q.revenue_growth AS ttm_revenue_growth,
        CASE WHEN t.net_income > 0 AND t.window_start IS NOT NULL THEN
             coalesce((SELECT sum(d.amount) FROM {{ ref('stg_dividends') }} d
                       WHERE d.symbol = y.ticker AND d.ex_date BETWEEN t.window_start AND t.period_end), 0.0)
             * v.shares * v.shares_split_factor / t.net_income END AS ttm_payout
    FROM {{ ref('stg_companies') }} c
    LEFT JOIN last_year y ON y.ticker = c.ticker
    LEFT JOIN {{ ref('valuation_snapshot') }} v ON v.ticker = c.ticker
    LEFT JOIN fy_ratios r ON r.ticker = y.ticker AND r.fiscal_year = y.fiscal_year
    LEFT JOIN last_ttm t ON t.ticker = c.ticker
    LEFT JOIN ttm_figures q ON q.ticker = t.ticker AND q.period_end = t.period_end
),
long AS (
    SELECT ticker, is_finance, 'fy' AS basis, 'ev_ebit' AS multiple, fiscal_year, fy_end AS period_end,
           price, price_date, ev_ebit AS actual_multiple,
           operating_income AS company_figure, enterprise_value,
           total_debt - cash + other_claims AS net_claims, shares,
           'roic' AS input_1_name, CASE WHEN invested_capital > 0 THEN roic END AS input_1,
           'revenue_growth' AS input_2_name, revenue_growth AS input_2,
           coalesce(invested_capital <= 0, false) AS no_capital
    FROM company
    UNION ALL
    SELECT ticker, is_finance, 'fy', 'pe', fiscal_year, fy_end, price, price_date, pe,
           eps_diluted_adjusted, NULL, NULL, shares,
           'revenue_growth', revenue_growth, 'payout', payout, false
    FROM company
    UNION ALL
    SELECT ticker, is_finance, 'ttm', 'ev_ebit', NULL, ttm_end, price, price_date, ev_ebit_ttm,
           ttm_operating_income, enterprise_value_ttm, ttm_net_debt + other_claims, shares,
           'roic', CASE WHEN ttm_invested_capital > 0 THEN ttm_roic END,
           'revenue_growth', ttm_revenue_growth, coalesce(ttm_invested_capital <= 0, false)
    FROM company
    UNION ALL
    SELECT ticker, is_finance, 'ttm', 'pe', NULL, ttm_end, price, price_date, pe_ttm,
           ttm_net_income, NULL, NULL, shares,
           'revenue_growth', ttm_revenue_growth, 'payout', ttm_payout, false
    FROM company
),
judged AS (
    SELECT *,
        CASE
            WHEN is_finance THEN 'finance company (SIC 6000 to 6799)'
            WHEN price IS NULL THEN 'no stored close'
            WHEN company_figure IS NULL AND multiple = 'ev_ebit' THEN 'operating income not available'
            WHEN company_figure IS NULL AND basis = 'fy' THEN 'diluted EPS not available'
            WHEN company_figure IS NULL THEN 'net income not available'
            WHEN company_figure <= 0 AND multiple = 'ev_ebit' THEN 'operating income not positive'
            WHEN company_figure <= 0 THEN 'loss: earnings not positive'
            WHEN shares IS NULL AND (multiple = 'ev_ebit' OR basis = 'ttm') THEN 'no cover-page share count'
            WHEN multiple = 'ev_ebit' AND enterprise_value IS NULL THEN 'debt or cash not available'
            WHEN multiple = 'ev_ebit' AND enterprise_value <= 0 THEN 'enterprise value not positive'
        END AS multiple_reason
    FROM long
),
fences AS (
    SELECT basis, multiple,
           quantile_cont(actual_multiple, 0.25) AS q1,
           quantile_cont(actual_multiple, 0.75) AS q3
    FROM judged WHERE multiple_reason IS NULL GROUP BY basis, multiple
),
reasoned AS (
    SELECT j.*,
        f.q1 - 8 * (f.q3 - f.q1) AS fence_low,
        f.q3 + 8 * (f.q3 - f.q1) AS fence_high,
        CASE
            WHEN multiple_reason IS NOT NULL THEN multiple_reason
            WHEN actual_multiple NOT BETWEEN f.q1 - 8 * (f.q3 - f.q1) AND f.q3 + 8 * (f.q3 - f.q1)
                THEN 'multiple beyond eight interquartile ranges'
            WHEN no_capital THEN 'ROIC on invested capital that is not positive'
            WHEN input_1 IS NULL AND input_1_name = 'roic' THEN 'ROIC not available'
            WHEN input_1 IS NULL OR (input_2 IS NULL AND input_2_name = 'revenue_growth')
                THEN 'revenue growth not available'
            WHEN input_2 IS NULL THEN 'payout not available'
        END AS excluded_reason
    FROM judged j LEFT JOIN fences f USING (basis, multiple)
)
SELECT
    ticker, basis, multiple, fiscal_year, period_end, price, price_date,
    actual_multiple, input_1_name, input_1, input_2_name, input_2,
    excluded_reason IS NULL AS included, excluded_reason, fence_low, fence_high,
    company_figure, net_claims, shares
FROM reasoned
ORDER BY ticker, basis, multiple
