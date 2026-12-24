-- Market multiples on the latest stored close, against the latest fiscal year.
--
-- Enterprise value uses the bridge of bridge.py:
--   enterprise_value = market cap + debt + preferred stock + noncontrolling
--                      interests (+ redeemable ones) - cash - short-term investments
-- Debt and cash are required (a NULL makes EV NULL); the other lines count
-- as 0 where the latest 10-K does not tag them, and their own columns stay NULL.
-- The lease rule: operating income is already after the operating lease
-- cost, so EV/EBIT leaves the lease liability out. EV/EBITDA counts the
-- leases on both sides (EV + lease liability over EBITDA + operating lease
-- cost) where both lease lines are tagged (lease_adjusted), and is the plain
-- EV / EBITDA otherwise; EBITDA = operating income + depreciation and amortisation.
-- Shares come from the cover page of the latest 10-K or 10-Q (dei:EntityCommonStockSharesOutstanding).
-- The *_ttm columns put the same market value against the trailing twelve
-- months to the latest quarter end (mart.ttm), with debt and cash at that
-- quarter end; P/E on TTM is market cap / TTM net income, since EPS does not
-- add up over quarters. The 10-Q extract does not hold the other bridge lines,
-- so the TTM enterprise value takes them from the latest 10-K.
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
        p.price * s.shares * a.shares_split_factor       AS market_cap,
        coalesce(y.preferred_stock, 0) + coalesce(y.noncontrolling_interests, 0)
            + coalesce(y.redeemable_noncontrolling_interests, 0)
            - coalesce(y.short_term_investments, 0)      AS other_claims,
        y.operating_income + y.depreciation              AS ebitda,
        coalesce(y.operating_lease_liability IS NOT NULL
                 AND y.operating_lease_cost IS NOT NULL, false) AS lease_adjusted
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
    y.short_term_investments,
    y.preferred_stock,
    y.noncontrolling_interests,
    y.redeemable_noncontrolling_interests,
    y.operating_lease_liability,
    y.operating_lease_cost,
    y.other_claims,
    y.lease_adjusted,
    y.market_cap + y.long_term_debt + y.short_term_debt - y.cash + y.other_claims AS enterprise_value,
    y.operating_income                                   AS ebit,
    y.ebitda,
    y.net_income,
    y.eps_diluted,
    y.eps_split_factor,
    y.eps_diluted / y.eps_split_factor                   AS eps_diluted_adjusted,
    y.price / nullif(y.eps_diluted / y.eps_split_factor, 0) AS pe,
    (y.market_cap + y.long_term_debt + y.short_term_debt - y.cash + y.other_claims)
        / nullif(y.operating_income, 0)                  AS ev_ebit,
    CASE WHEN y.lease_adjusted
         THEN (y.market_cap + y.long_term_debt + y.short_term_debt - y.cash + y.other_claims
               + y.operating_lease_liability) / nullif(y.ebitda + y.operating_lease_cost, 0)
         ELSE (y.market_cap + y.long_term_debt + y.short_term_debt - y.cash + y.other_claims)
               / nullif(y.ebitda, 0) END                 AS ev_ebitda,
    (y.operating_cash_flow - y.capex) / nullif(y.market_cap, 0) AS fcf_yield,
    t.period_end                                         AS ttm_period_end,
    y.market_cap + t.long_term_debt + t.short_term_debt - t.cash + y.other_claims AS enterprise_value_ttm,
    y.market_cap / nullif(t.net_income, 0)               AS pe_ttm,
    (y.market_cap + t.long_term_debt + t.short_term_debt - t.cash + y.other_claims)
        / nullif(t.operating_income, 0)                  AS ev_ebit_ttm,
    (t.operating_cash_flow - t.capex) / nullif(y.market_cap, 0) AS fcf_yield_ttm
FROM base y
LEFT JOIN last_ttm t ON t.ticker = y.ticker
