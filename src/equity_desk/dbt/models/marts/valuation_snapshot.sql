-- Market multiples on the latest stored close, against the latest fiscal year.
-- Shares come from the cover page of the latest 10-K or 10-Q (dei:EntityCommonStockSharesOutstanding).
-- The *_ttm columns put the same market value against the trailing twelve
-- months to the latest quarter end (mart.ttm), with debt and cash at that
-- quarter end; P/E on TTM is market cap / TTM net income, since EPS does not
-- add up over quarters.
WITH last_price AS (
    SELECT symbol, arg_max(close, date) AS price, max(date) AS price_date
    FROM {{ ref('stg_prices') }} WHERE asset_class = 'stock' GROUP BY symbol
),
last_ttm AS (
    SELECT * FROM {{ ref('ttm') }} WHERE is_latest
),
last_year AS (
    SELECT * FROM {{ ref('fundamentals_wide') }}
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY fiscal_year DESC) = 1
)
SELECT
    y.ticker,
    y.fiscal_year,
    p.price_date,
    p.price,
    s.shares,
    s.as_of                                              AS shares_as_of,
    p.price * s.shares                                   AS market_cap,
    y.long_term_debt + y.short_term_debt                 AS total_debt,
    y.cash,
    p.price * s.shares + y.long_term_debt + y.short_term_debt - y.cash AS enterprise_value,
    y.operating_income                                   AS ebit,
    y.net_income,
    y.eps_diluted,
    p.price / nullif(y.eps_diluted, 0)                   AS pe,
    (p.price * s.shares + y.long_term_debt + y.short_term_debt - y.cash)
        / nullif(y.operating_income, 0)                  AS ev_ebit,
    (y.operating_cash_flow - y.capex) / nullif(p.price * s.shares, 0) AS fcf_yield,
    t.period_end                                         AS ttm_period_end,
    p.price * s.shares + t.long_term_debt + t.short_term_debt - t.cash AS enterprise_value_ttm,
    p.price * s.shares / nullif(t.net_income, 0)          AS pe_ttm,
    (p.price * s.shares + t.long_term_debt + t.short_term_debt - t.cash)
        / nullif(t.operating_income, 0)                  AS ev_ebit_ttm,
    (t.operating_cash_flow - t.capex) / nullif(p.price * s.shares, 0) AS fcf_yield_ttm
FROM last_year y
JOIN last_price p ON p.symbol = y.ticker
LEFT JOIN {{ ref('stg_shares_outstanding') }} s ON s.ticker = y.ticker
LEFT JOIN last_ttm t ON t.ticker = y.ticker
