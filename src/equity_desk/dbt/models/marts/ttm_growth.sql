-- Year-over-year TTM growth and the TTM margin history, per company and
-- quarter end.
--
-- Growth compares the TTM to this quarter end with the TTM to the quarter end
-- four quarters earlier, so it reads eight quarters. A window function looks
-- back four rows (lag(..., 4)) over the company's quarters in date order. The
-- eight quarters count only when they are contiguous:
--   * this TTM window is contiguous (mart.ttm: four quarters, each starting
--     the day after the previous one ends),
--   * the TTM window four rows back is contiguous too,
--   * that row is exactly four quarters earlier (quarter_index - 4), and
--   * the two windows meet: this window starts the day after that one ends.
-- Otherwise every growth and year-earlier value is NULL ("not available").
--
-- growth = TTM / TTM a year earlier - 1, given only when the year-earlier
-- figure is positive: a change from a loss (or zero) is not a percentage.
-- Margins are TTM operating income or net income over TTM revenue at each
-- quarter end, so the rows of one company are its margin history.
WITH looked_back AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter, quarter_index, period_end, window_start, contiguous,
        revenue, operating_income, net_income,
        lag(quarter_index, 4) OVER w                                 AS quarter_index_year_before,
        lag(period_end, 4) OVER w                                    AS period_end_year_before,
        lag(window_start, 4) OVER w                                  AS window_start_year_before,
        lag(contiguous, 4) OVER w                                    AS contiguous_year_before,
        lag(revenue, 4) OVER w                                       AS revenue_lag,
        lag(operating_income, 4) OVER w                              AS operating_income_lag,
        lag(net_income, 4) OVER w                                    AS net_income_lag
    FROM {{ ref('ttm') }}
    WINDOW w AS (PARTITION BY ticker ORDER BY period_end)
),
flagged AS (
    SELECT *,
        coalesce(contiguous AND contiguous_year_before
                 AND quarter_index - quarter_index_year_before = 4
                 AND window_start = period_end_year_before + 1, false)  AS eight_contiguous
    FROM looked_back
),
paired AS (
    SELECT
        ticker, fiscal_year, fiscal_quarter, quarter_index, period_end,
        eight_contiguous,
        CASE WHEN eight_contiguous THEN window_start_year_before END       AS eight_quarters_start,
        CASE WHEN eight_contiguous THEN quarter_index_year_before END      AS quarter_index_year_before,
        CASE WHEN eight_contiguous THEN period_end_year_before END         AS period_end_year_before,
        revenue, operating_income, net_income,
        CASE WHEN eight_contiguous THEN revenue_lag END                    AS revenue_year_before,
        CASE WHEN eight_contiguous THEN operating_income_lag END           AS operating_income_year_before,
        CASE WHEN eight_contiguous THEN net_income_lag END                 AS net_income_year_before
    FROM flagged
)
SELECT
    *,
    CASE WHEN eight_contiguous THEN cast(period_end - eight_quarters_start + 1 AS integer) END
                                                                         AS eight_quarters_days,
    CASE WHEN revenue_year_before > 0
         THEN revenue / revenue_year_before - 1 END                      AS revenue_growth,
    CASE WHEN operating_income_year_before > 0
         THEN operating_income / operating_income_year_before - 1 END    AS operating_income_growth,
    CASE WHEN net_income_year_before > 0
         THEN net_income / net_income_year_before - 1 END                AS net_income_growth,
    operating_income / nullif(revenue, 0)                                AS operating_margin,
    net_income / nullif(revenue, 0)                                      AS net_margin,
    operating_income_year_before / nullif(revenue_year_before, 0)        AS operating_margin_year_before,
    net_income_year_before / nullif(revenue_year_before, 0)              AS net_margin_year_before
FROM paired
ORDER BY ticker, period_end
