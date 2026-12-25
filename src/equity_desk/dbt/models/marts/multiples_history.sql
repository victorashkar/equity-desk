-- Each company's P/E, EV/EBIT and EV/revenue at every month end of the stored
-- prices, from only what had been filed by that day.
--
-- Month end: the last stored close of each calendar month (the latest month's
-- row is the latest close). Yahoo restates every stored close for every later
-- split, so a close is on today's share basis.
--
-- No look-ahead. stg_figure_vintages holds every value each figure has had and
-- the filing date it became public (known_from). Each month end is joined to
-- every figure whose period ended by then, and an ASOF join takes the figure's
-- latest value with known_from <= month end. A quarter filed the day after a
-- month end is therefore not there at that month end, and a restated value
-- replaces the first-filed one only from the restating filing's date.
--
-- The figures' period (basis):
--   TTM  the four latest quarters known at the month end, summed per line,
--        when they join (each quarter starts the day after the previous one
--        ends) and they end no earlier than the latest fiscal year known;
--        debt and cash at the last quarter end.
--   FY   otherwise the latest fiscal year known (10-K), with its year-end debt and cash.
-- A line missing from one of the four quarters leaves that line's TTM NULL;
-- the row keeps the TTM basis and the multiple reads 'not available'.
--
-- Shares: the latest cover-page count filed on or before the month end, put on
-- the close's basis by the splits dated after the count's own date:
--   split_factor = product of split ratios dated after shares_as_of
--   market_cap   = close x shares x split_factor
-- Enterprise value is the bridge of valuation_snapshot (bridge.py):
--   EV = market cap + long-term debt + short-term debt - cash + other claims
--   other claims = preferred stock + noncontrolling interests (+ redeemable)
--                  - short-term investments, from the latest 10-K known (0 if untagged)
-- Debt and cash are required. The multiples:
--   P/E        = market cap / net income     (net income > 0)
--   EV/EBIT    = EV / operating income       (operating income > 0, EV > 0)
--   EV/revenue = EV / revenue                (revenue > 0, EV > 0)
-- Market cap over net income is P/E without EPS, which does not add up over
-- quarters. Anything else is NULL with the reason in *_reason.
WITH month_ends AS (
    SELECT p.symbol AS ticker, max(p.date) AS month_end, arg_max(p.close, p.date) AS close
    FROM {{ ref('stg_prices') }} p
    JOIN {{ ref('stg_companies') }} c ON c.ticker = p.symbol
    WHERE p.asset_class = 'stock'
    GROUP BY p.symbol, date_trunc('month', p.date)
),
figure_keys AS (
    SELECT DISTINCT ticker, basis, concept, period_end FROM {{ ref('stg_figure_vintages') }}
),
-- Every figure whose period has ended, at every month end, with its latest
-- value public by then (an inner ASOF join: a figure not yet filed is absent).
grid AS (
    SELECT m.ticker, m.month_end, k.basis, k.concept, k.period_end
    FROM month_ends m
    JOIN figure_keys k ON k.ticker = m.ticker AND k.period_end <= m.month_end
),
known AS (
    SELECT g.ticker, g.month_end, g.basis, g.concept, g.period_end,
           v.period_start, v.value, v.accession, v.known_from
    FROM grid g
    ASOF JOIN {{ ref('stg_figure_vintages') }} v
      ON v.ticker = g.ticker AND v.basis = g.basis AND v.concept = g.concept
     AND v.period_end = g.period_end AND g.month_end >= v.known_from
),
flows AS (
    SELECT * FROM known
    WHERE basis = 'quarter' AND concept IN ('revenue', 'operating_income', 'net_income')
),
-- Four-quarter sums per line, over the quarters known at the month end.
windows AS (
    SELECT
        ticker, month_end, concept, period_end, value, accession, known_from,
        CASE WHEN period_start = lag(period_end) OVER w + 1 THEN 1 ELSE 0 END AS follows_previous
    FROM flows
    WINDOW w AS (PARTITION BY ticker, month_end, concept ORDER BY period_end)
),
summed AS (
    SELECT
        ticker, month_end, concept, period_end,
        count(*) OVER w4                    AS quarters_in_window,
        sum(follows_previous) OVER w3       AS links_in_window,
        sum(value) OVER w4                  AS ttm_value,
        max(known_from) OVER w4             AS ttm_known_from,
        first_value(period_end) OVER w4     AS first_quarter_end
    FROM windows
    WINDOW w4 AS (PARTITION BY ticker, month_end, concept ORDER BY period_end
                  ROWS BETWEEN 3 PRECEDING AND CURRENT ROW),
           w3 AS (PARTITION BY ticker, month_end, concept ORDER BY period_end
                  ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
),
ends AS (
    SELECT ticker, month_end,
           max(period_end) FILTER (WHERE basis = 'quarter'
               AND concept IN ('revenue', 'operating_income', 'net_income')) AS quarter_end,
           max(period_end) FILTER (WHERE basis = 'year'
               AND concept IN ('revenue', 'operating_income', 'net_income')) AS year_end
    FROM known GROUP BY ticker, month_end
),
ttm_flows AS (
    SELECT s.ticker, s.month_end, s.concept, s.ttm_value, s.ttm_known_from
    FROM summed s
    JOIN ends e ON e.ticker = s.ticker AND e.month_end = s.month_end AND s.period_end = e.quarter_end
    WHERE s.quarters_in_window = 4 AND s.links_in_window = 3
),
basis AS (
    SELECT e.ticker, e.month_end, e.quarter_end, e.year_end,
           CASE WHEN e.quarter_end >= coalesce(e.year_end, DATE '1900-01-01')
                     AND EXISTS (SELECT 1 FROM ttm_flows t WHERE t.ticker = e.ticker
                                 AND t.month_end = e.month_end)
                THEN 'TTM'
                WHEN e.year_end IS NOT NULL THEN 'FY' END AS basis
    FROM ends e
),
-- The value (and filing date) of each line on the row's basis.
picked AS (
    SELECT b.ticker, b.month_end, k.concept, k.value, k.known_from, k.accession
    FROM basis b
    JOIN known k ON k.ticker = b.ticker AND k.month_end = b.month_end
     AND ((b.basis = 'TTM' AND k.basis = 'quarter' AND k.period_end = b.quarter_end
           AND k.concept IN ('long_term_debt', 'short_term_debt', 'cash'))
       OR (b.basis = 'FY' AND k.basis = 'year' AND k.period_end = b.year_end
           AND k.concept IN ('revenue', 'operating_income', 'net_income',
                             'long_term_debt', 'short_term_debt', 'cash'))
       OR (k.basis = 'year' AND k.period_end = b.year_end
           AND k.concept IN ('short_term_investments', 'preferred_stock',
                             'noncontrolling_interests', 'redeemable_noncontrolling_interests')))
    UNION ALL
    SELECT b.ticker, b.month_end, t.concept, t.ttm_value, t.ttm_known_from, NULL
    FROM basis b
    JOIN ttm_flows t ON t.ticker = b.ticker AND t.month_end = b.month_end
    WHERE b.basis = 'TTM'
),
figures AS (
    SELECT
        ticker, month_end,
        max(value) FILTER (WHERE concept = 'revenue')            AS revenue,
        max(value) FILTER (WHERE concept = 'operating_income')   AS operating_income,
        max(value) FILTER (WHERE concept = 'net_income')         AS net_income,
        max(value) FILTER (WHERE concept = 'long_term_debt')     AS long_term_debt,
        max(value) FILTER (WHERE concept = 'short_term_debt')    AS short_term_debt,
        max(value) FILTER (WHERE concept = 'cash')               AS cash,
        coalesce(max(value) FILTER (WHERE concept = 'preferred_stock'), 0)
          + coalesce(max(value) FILTER (WHERE concept = 'noncontrolling_interests'), 0)
          + coalesce(max(value) FILTER (WHERE concept = 'redeemable_noncontrolling_interests'), 0)
          - coalesce(max(value) FILTER (WHERE concept = 'short_term_investments'), 0)
                                                                  AS other_claims,
        max(known_from)                                           AS figures_known_from
    FROM picked GROUP BY ticker, month_end
),
shares AS (
    SELECT m.ticker, m.month_end, s.shares, s.as_of AS shares_as_of, s.filed AS shares_filed,
           s.accession AS shares_accession
    FROM month_ends m
    ASOF JOIN (
        -- One count per filing: where a filing gives two (two dates), the later date.
        SELECT * FROM {{ ref('stg_cover_shares') }}
        QUALIFY row_number() OVER (PARTITION BY ticker, filed ORDER BY as_of DESC, accession DESC) = 1
    ) s ON s.ticker = m.ticker AND m.month_end >= s.filed
),
valued AS (
    SELECT
        m.ticker, m.month_end, m.close,
        b.basis,
        CASE b.basis WHEN 'TTM' THEN b.quarter_end WHEN 'FY' THEN b.year_end END AS period_end,
        f.revenue, f.operating_income, f.net_income,
        f.long_term_debt + f.short_term_debt                     AS total_debt,
        f.cash, f.other_claims,
        f.figures_known_from,
        s.shares, s.shares_as_of, s.shares_filed, s.shares_accession,
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = m.ticker AND sp.date > s.shares_as_of), 1.0) AS split_factor
    FROM month_ends m
    LEFT JOIN basis b ON b.ticker = m.ticker AND b.month_end = m.month_end
    LEFT JOIN figures f ON f.ticker = m.ticker AND f.month_end = m.month_end
    LEFT JOIN shares s ON s.ticker = m.ticker AND s.month_end = m.month_end
),
priced AS (
    SELECT *,
           close * shares * split_factor                          AS market_cap,
           close * shares * split_factor + total_debt - cash + other_claims AS enterprise_value
    FROM valued
)
SELECT
    ticker, month_end, close, basis, period_end,
    revenue, operating_income, net_income, total_debt, cash, other_claims,
    figures_known_from, shares, shares_as_of, shares_filed, shares_accession, split_factor,
    market_cap, enterprise_value,
    CASE WHEN net_income > 0 AND market_cap IS NOT NULL THEN market_cap / net_income END AS pe,
    CASE WHEN operating_income > 0 AND enterprise_value > 0
         THEN enterprise_value / operating_income END                                  AS ev_ebit,
    CASE WHEN revenue > 0 AND enterprise_value > 0 THEN enterprise_value / revenue END  AS ev_revenue,
    CASE WHEN basis IS NULL THEN 'no 10-K or 10-Q figures filed by this date'
         WHEN shares IS NULL THEN 'no cover-page share count filed by this date'
         WHEN net_income IS NULL THEN 'net income not filed for this period'
         WHEN net_income <= 0 THEN 'loss: net income not positive' END                 AS pe_reason,
    CASE WHEN basis IS NULL THEN 'no 10-K or 10-Q figures filed by this date'
         WHEN shares IS NULL THEN 'no cover-page share count filed by this date'
         WHEN operating_income IS NULL THEN 'operating income not filed for this period'
         WHEN operating_income <= 0 THEN 'operating loss: operating income not positive'
         WHEN enterprise_value IS NULL THEN 'debt or cash not filed for this period'
         WHEN enterprise_value <= 0 THEN 'enterprise value not positive' END           AS ev_ebit_reason,
    CASE WHEN basis IS NULL THEN 'no 10-K or 10-Q figures filed by this date'
         WHEN shares IS NULL THEN 'no cover-page share count filed by this date'
         WHEN revenue IS NULL THEN 'revenue not filed for this period'
         WHEN revenue <= 0 THEN 'revenue not positive'
         WHEN enterprise_value IS NULL THEN 'debt or cash not filed for this period'
         WHEN enterprise_value <= 0 THEN 'enterprise value not positive' END           AS ev_revenue_reason
FROM priced
ORDER BY ticker, month_end
