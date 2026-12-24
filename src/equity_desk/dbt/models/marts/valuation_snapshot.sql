-- Market multiples on the latest stored close, against the latest fiscal year.
-- Shares come from the cover page of the latest 10-K or 10-Q (dei:EntityCommonStockSharesOutstanding).
-- The *_ttm columns put the same market value against the trailing twelve
-- months to the latest quarter end (mart.ttm), with debt and cash at that
-- quarter end; P/E on TTM is market cap / TTM net income, since EPS does not
-- add up over quarters.
--
-- Splits. Yahoo restates every stored close for every later split (and for the
-- spin-offs and stock dividends it records as fractional splits), so a close
-- is always on today's share basis. A share count or EPS filed before a split
-- is put on the same basis:
--   shares_split_factor = product of the split ratios dated after the cover-page date
--   eps_split_factor    = product of the split ratios dated after the 10-K filing date
--   market cap = close x shares x shares_split_factor
--   P/E        = close / (diluted EPS / eps_split_factor)
-- A 10-K filed after a split already reports EPS on the new basis, so only
-- splits after the filing date count. With no such split both factors are 1.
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
),
eps_filed AS (
    SELECT ticker, fiscal_year, filed FROM {{ ref('stg_fundamentals') }} WHERE concept = 'eps_diluted'
),
adjusted AS (
    SELECT
        y.ticker,
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = y.ticker AND sp.date > s.as_of), 1.0) AS shares_split_factor,
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = y.ticker AND sp.date > e.filed), 1.0) AS eps_split_factor
    FROM last_year y
    LEFT JOIN {{ ref('stg_shares_outstanding') }} s ON s.ticker = y.ticker
    LEFT JOIN eps_filed e ON e.ticker = y.ticker AND e.fiscal_year = y.fiscal_year
),
base AS (
    SELECT
        y.*,
        p.price_date,
        p.price,
        s.shares,
        s.as_of                                          AS shares_as_of,
        a.shares_split_factor,
        a.eps_split_factor,
        p.price * s.shares * a.shares_split_factor       AS market_cap
    FROM last_year y
    JOIN last_price p ON p.symbol = y.ticker
    JOIN adjusted a ON a.ticker = y.ticker
    LEFT JOIN {{ ref('stg_shares_outstanding') }} s ON s.ticker = y.ticker
)
SELECT
    y.ticker,
    y.fiscal_year,
    y.price_date,
    y.price,
    y.shares,
    y.shares_as_of,
    y.shares_split_factor,
    y.market_cap,
    y.long_term_debt + y.short_term_debt                 AS total_debt,
    y.cash,
    y.market_cap + y.long_term_debt + y.short_term_debt - y.cash AS enterprise_value,
    y.operating_income                                   AS ebit,
    y.net_income,
    y.eps_diluted,
    y.eps_split_factor,
    y.eps_diluted / y.eps_split_factor                   AS eps_diluted_adjusted,
    y.price / nullif(y.eps_diluted / y.eps_split_factor, 0) AS pe,
    (y.market_cap + y.long_term_debt + y.short_term_debt - y.cash)
        / nullif(y.operating_income, 0)                  AS ev_ebit,
    (y.operating_cash_flow - y.capex) / nullif(y.market_cap, 0) AS fcf_yield,
    t.period_end                                         AS ttm_period_end,
    y.market_cap + t.long_term_debt + t.short_term_debt - t.cash AS enterprise_value_ttm,
    y.market_cap / nullif(t.net_income, 0)               AS pe_ttm,
    (y.market_cap + t.long_term_debt + t.short_term_debt - t.cash)
        / nullif(t.operating_income, 0)                  AS ev_ebit_ttm,
    (t.operating_cash_flow - t.capex) / nullif(y.market_cap, 0) AS fcf_yield_ttm
FROM base y
LEFT JOIN last_ttm t ON t.ticker = y.ticker
