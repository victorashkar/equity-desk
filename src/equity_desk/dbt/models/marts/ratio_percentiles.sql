-- Where each company's latest ratios sit among its industry's and the whole
-- universe's: one row per company, basis ('fy' = latest fiscal year from
-- mart.ratios, 'ttm' = latest trailing twelve months from mart.ratios_ttm)
-- and ratio.
--
-- percentile = PERCENT_RANK() over the ranked companies, ordered by value
-- from low to high: (rank - 1) / (ranked companies - 1), where rank is the
-- number of companies with a strictly lower value plus one. So 0 is the
-- lowest value, 1 the highest, and tied companies share the lower rank.
-- A percentile says where a value sits, not whether it is good: a high debt
-- to equity is at a high percentile.
--
-- The industry is the SIC division (the first level of the SEC's industry
-- code, as in universe.py): A to K by the 4-digit code's range.
--
-- Not ranked (unranked_reason set, rank and percentile NULL, not counted):
--   * a value that is not available (an input is missing);
--   * return on equity and debt to equity when shareholders' equity at the
--     period end is zero or negative, and ROIC when invested capital (equity +
--     debt - cash) is zero or negative, the rule of the Compare tab: on a
--     negative denominator a lower debt to equity is not less leverage.
-- A percentile needs at least two ranked companies; a lone company in its
-- group is counted (ranked = 1) but gets no percentile, since PERCENT_RANK
-- would give it 0 and read as "lowest".
-- Dollar amounts (free cash flow, TTM revenue, operating and net income)
-- measure size, not a ratio, and are not ranked here.
WITH companies AS (
    SELECT
        ticker,
        CASE
            WHEN try_cast(sic AS integer) BETWEEN 100  AND 999  THEN 'A'
            WHEN try_cast(sic AS integer) BETWEEN 1000 AND 1499 THEN 'B'
            WHEN try_cast(sic AS integer) BETWEEN 1500 AND 1799 THEN 'C'
            WHEN try_cast(sic AS integer) BETWEEN 2000 AND 3999 THEN 'D'
            WHEN try_cast(sic AS integer) BETWEEN 4000 AND 4999 THEN 'E'
            WHEN try_cast(sic AS integer) BETWEEN 5000 AND 5199 THEN 'F'
            WHEN try_cast(sic AS integer) BETWEEN 5200 AND 5999 THEN 'G'
            WHEN try_cast(sic AS integer) BETWEEN 6000 AND 6799 THEN 'H'
            WHEN try_cast(sic AS integer) BETWEEN 7000 AND 8999 THEN 'I'
            WHEN try_cast(sic AS integer) BETWEEN 9100 AND 9729 THEN 'J'
            WHEN try_cast(sic AS integer) BETWEEN 9900 AND 9999 THEN 'K'
        END AS division
    FROM {{ ref('stg_companies') }}
),
latest_fy AS (
    SELECT ticker, max(fiscal_year) AS fiscal_year
    FROM {{ ref('fundamentals_wide') }} GROUP BY ticker
),
fy AS (
    SELECT r.ticker, 'fy' AS basis, 'FY' || r.fiscal_year AS period,
           r.fiscal_year, f.period_end, r.ratio, r.value, f.equity,
           f.equity + f.long_term_debt + f.short_term_debt - f.cash AS invested_capital
    FROM {{ ref('ratios') }} r
    JOIN latest_fy l USING (ticker, fiscal_year)
    JOIN {{ ref('fundamentals_wide') }} f USING (ticker, fiscal_year)
    WHERE r.ratio <> 'free_cash_flow'
),
ttm AS (
    SELECT r.ticker, 'ttm' AS basis, 'TTM to ' || strftime(t.period_end, '%Y-%m-%d') AS period,
           r.fiscal_year, t.period_end, r.ratio, r.value, t.equity,
           t.equity + t.long_term_debt + t.short_term_debt - t.cash AS invested_capital
    FROM {{ ref('ratios_ttm') }} r
    JOIN {{ ref('ttm') }} t USING (ticker, fiscal_year, fiscal_quarter)
    WHERE t.is_latest
      AND r.ratio NOT IN ('free_cash_flow', 'revenue', 'operating_income', 'net_income')
),
candidates AS (
    SELECT x.*, c.division,
        CASE
            WHEN x.value IS NULL THEN 'not available'
            WHEN x.ratio IN ('roe', 'debt_to_equity') AND x.equity <= 0
                THEN 'equity zero or negative'
            WHEN x.ratio = 'roic' AND x.invested_capital <= 0
                THEN 'invested capital zero or negative'
        END AS unranked_reason
    FROM (SELECT * FROM fy UNION ALL SELECT * FROM ttm) x
    JOIN companies c USING (ticker)
),
ranked AS (
    SELECT ticker, basis, ratio,
        rank()         OVER d AS division_rank,
        percent_rank() OVER d AS division_pr,
        count(*)       OVER (PARTITION BY basis, ratio, division) AS division_ranked,
        median(value)  OVER (PARTITION BY basis, ratio, division) AS division_median,
        rank()         OVER a AS all_rank,
        percent_rank() OVER a AS all_pr,
        count(*)       OVER (PARTITION BY basis, ratio) AS all_ranked,
        median(value)  OVER (PARTITION BY basis, ratio) AS all_median
    FROM candidates
    WHERE unranked_reason IS NULL
    WINDOW d AS (PARTITION BY basis, ratio, division ORDER BY value),
           a AS (PARTITION BY basis, ratio ORDER BY value)
)
SELECT
    c.ticker, c.basis, c.ratio, c.period, c.fiscal_year, c.period_end, c.value,
    c.equity, c.invested_capital, c.division, c.unranked_reason,
    r.division_rank,
    CASE WHEN r.division_ranked >= 2 THEN r.division_pr END AS division_percentile,
    r.division_ranked,
    r.division_median,
    r.all_rank,
    CASE WHEN r.all_ranked >= 2 THEN r.all_pr END AS all_percentile,
    r.all_ranked,
    r.all_median
FROM candidates c
LEFT JOIN ranked r USING (ticker, basis, ratio)
ORDER BY c.basis, c.ratio, c.division, c.value, c.ticker
