-- Return on average equity split into its DuPont parts, one row per company
-- and period: every stored fiscal year, the latest trailing twelve months
-- (TTM) and the calendar year the screener shows (queries.calendar_year: the
-- latest calendar year at least half the companies have revenue for).
--
-- Three steps:
--   ROE = net margin x asset turnover x equity multiplier
--       = NI / Revenue x Revenue / avg Assets x avg Assets / avg Equity
-- Five steps (net margin split in three):
--   ROE = tax burden x interest burden x operating margin x asset turnover x equity multiplier
--       = NI / Pretax x Pretax / EBIT x EBIT / Revenue x Revenue / avg Assets x avg Assets / avg Equity
--
-- Each product cancels to NI / average equity, so for a fiscal year the
-- three-step product is mart.ratios' ROE (the schema tests hold it to 1e-9).
-- "Average" is the mean of the balance at the period end and the balance one
-- year earlier: the previous fiscal year's 10-K balance for a fiscal year
-- (only when that year is exactly one before, as for ROE), the quarter
-- exactly four quarters earlier (quarter_index - 4) for the TTM and the
-- calendar year.
--
-- A part with a missing input or a zero denominator is NULL, never zero, and
-- its *_reason column says why (the first missing input, in formula order).
-- The two ROE products take the reason of their first missing part. A
-- period on negative average equity is kept: negative_average_equity flags
-- it and equity_note says what that does to the parts; equity_note also
-- flags a period whose equity is negative at only one of the two dates,
-- where the average is small and ROE large (AbbVie's FY2025).
WITH fiscal AS (
    SELECT
        ticker,
        'FY' || fiscal_year                                         AS period,
        'fiscal_year'                                               AS period_type,
        fiscal_year,
        cast(NULL AS integer)                                       AS fiscal_quarter,
        cast(NULL AS integer)                                       AS calendar_year,
        period_end,
        revenue, operating_income, pretax_income, net_income, total_assets, equity,
        coalesce(lag(fiscal_year) OVER w = fiscal_year - 1, false)  AS has_year_before,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(period_end) OVER w END
                                                                    AS year_before_end,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(total_assets) OVER w END
                                                                    AS total_assets_year_before,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(equity) OVER w END
                                                                    AS equity_year_before,
        cast(NULL AS varchar)                                       AS window_refusal,
        'not tagged in FY' || fiscal_year                           AS missing_phrase,
        'no FY' || (fiscal_year - 1) || ' balance sheet stored for the opening balance'
                                                                    AS no_year_before
    FROM {{ ref('fundamentals_wide') }}
    WINDOW w AS (PARTITION BY ticker ORDER BY fiscal_year)
),
ttm AS (
    SELECT
        t.ticker,
        'TTM'                                                       AS period,
        'ttm'                                                       AS period_type,
        t.fiscal_year,
        t.fiscal_quarter,
        cast(NULL AS integer)                                       AS calendar_year,
        t.period_end,
        t.revenue, t.operating_income, t.pretax_income, t.net_income, t.total_assets, t.equity,
        q.ticker IS NOT NULL                                        AS has_year_before,
        q.period_end                                                AS year_before_end,
        q.total_assets                                              AS total_assets_year_before,
        q.equity                                                    AS equity_year_before,
        CASE WHEN NOT t.contiguous
             THEN 'the latest four quarters are not contiguous (a quarter is missing or they do not join)'
        END                                                         AS window_refusal,
        'not reported in one of the latest four quarters'           AS missing_phrase,
        'no quarter stored four quarters before the latest'         AS no_year_before
    FROM {{ ref('ttm') }} t
    LEFT JOIN {{ ref('fundamentals_quarterly') }} q
           ON q.ticker = t.ticker AND q.quarter_index = t.quarter_index - 4
    WHERE t.is_latest
),
shown_calendar_year AS (
    SELECT max(calendar_year) AS calendar_year FROM (
        SELECT calendar_year FROM {{ ref('fundamentals_calendar') }}
        GROUP BY calendar_year
        HAVING count(revenue) * 2 >= (SELECT count(*) FROM {{ ref('stg_companies') }}))
),
calendar AS (
    SELECT
        c.ticker,
        'CY' || c.calendar_year                                     AS period,
        'calendar_year'                                             AS period_type,
        c.fiscal_year,
        c.fiscal_quarter,
        c.calendar_year,
        c.period_end,
        c.revenue, c.operating_income, c.pretax_income, c.net_income, c.total_assets, c.equity,
        q.ticker IS NOT NULL                                        AS has_year_before,
        q.period_end                                                AS year_before_end,
        q.total_assets                                              AS total_assets_year_before,
        q.equity                                                    AS equity_year_before,
        CASE WHEN NOT c.contiguous
             THEN 'CY' || c.calendar_year || ' is not available: ' || c.refusal_reason
        END                                                         AS window_refusal,
        'not reported in one of the four quarters'                  AS missing_phrase,
        'no quarter stored four quarters before the last one'       AS no_year_before
    FROM {{ ref('fundamentals_calendar') }} c
    JOIN shown_calendar_year s ON s.calendar_year = c.calendar_year
    LEFT JOIN {{ ref('fundamentals_quarterly') }} q
           ON q.ticker = c.ticker AND q.quarter_index = c.quarter_index - 4
),
periods AS (
    SELECT * FROM fiscal
    UNION ALL SELECT * FROM ttm
    UNION ALL SELECT * FROM calendar
),
averaged AS (
    SELECT
        *,
        (total_assets + total_assets_year_before) / 2               AS average_assets,
        (equity + equity_year_before) / 2                           AS average_equity
    FROM periods
),
-- Why each input is missing (NULL when it is there).
inputs AS (
    SELECT
        *,
        CASE WHEN revenue IS NULL THEN coalesce(window_refusal, 'revenue ' || missing_phrase) END
                                                                    AS revenue_missing,
        CASE WHEN operating_income IS NULL
             THEN coalesce(window_refusal, 'operating income ' || missing_phrase) END
                                                                    AS operating_income_missing,
        CASE WHEN pretax_income IS NULL
             THEN coalesce(window_refusal, 'pre-tax income ' || missing_phrase) END
                                                                    AS pretax_income_missing,
        CASE WHEN net_income IS NULL
             THEN coalesce(window_refusal, 'net income ' || missing_phrase) END
                                                                    AS net_income_missing,
        CASE WHEN total_assets IS NULL THEN 'total assets not tagged at ' || period_end
             WHEN NOT has_year_before THEN no_year_before
             WHEN total_assets_year_before IS NULL
                 THEN 'total assets not tagged at ' || year_before_end
             WHEN average_assets = 0 THEN 'average total assets are zero' END
                                                                    AS average_assets_missing,
        CASE WHEN equity IS NULL THEN 'equity not tagged at ' || period_end
             WHEN NOT has_year_before THEN no_year_before
             WHEN equity_year_before IS NULL THEN 'equity not tagged at ' || year_before_end
             WHEN average_equity = 0 THEN 'average equity is zero' END
                                                                    AS average_equity_missing
    FROM averaged
),
reasons AS (
    SELECT
        *,
        coalesce(net_income_missing, revenue_missing,
                 CASE WHEN revenue = 0 THEN 'revenue is zero' END)  AS net_margin_reason,
        coalesce(revenue_missing, average_assets_missing)           AS asset_turnover_reason,
        coalesce(average_assets_missing, average_equity_missing)    AS equity_multiplier_reason,
        coalesce(net_income_missing, pretax_income_missing,
                 CASE WHEN pretax_income = 0 THEN 'pre-tax income is zero' END)
                                                                    AS tax_burden_reason,
        coalesce(pretax_income_missing, operating_income_missing,
                 CASE WHEN operating_income = 0 THEN 'operating income is zero' END)
                                                                    AS interest_burden_reason,
        coalesce(operating_income_missing, revenue_missing,
                 CASE WHEN revenue = 0 THEN 'revenue is zero' END)  AS operating_margin_reason
    FROM inputs
),
parts AS (
    SELECT
        *,
        CASE WHEN net_margin_reason IS NULL THEN net_income / revenue END             AS net_margin,
        CASE WHEN asset_turnover_reason IS NULL THEN revenue / average_assets END      AS asset_turnover,
        CASE WHEN equity_multiplier_reason IS NULL THEN average_assets / average_equity END
                                                                                       AS equity_multiplier,
        CASE WHEN tax_burden_reason IS NULL THEN net_income / pretax_income END        AS tax_burden,
        CASE WHEN interest_burden_reason IS NULL THEN pretax_income / operating_income END
                                                                                       AS interest_burden,
        CASE WHEN operating_margin_reason IS NULL THEN operating_income / revenue END  AS operating_margin,
        coalesce(net_margin_reason, asset_turnover_reason, equity_multiplier_reason)   AS roe_three_step_reason,
        coalesce(tax_burden_reason, interest_burden_reason, operating_margin_reason,
                 asset_turnover_reason, equity_multiplier_reason)                      AS roe_five_step_reason
    FROM reasons
)
SELECT
    ticker, period, period_type, fiscal_year, fiscal_quarter, calendar_year,
    period_end, year_before_end,
    revenue, operating_income, pretax_income, net_income,
    total_assets, total_assets_year_before, equity, equity_year_before,
    average_assets, average_equity,
    net_margin, asset_turnover, equity_multiplier,
    tax_burden, interest_burden, operating_margin,
    CASE WHEN roe_three_step_reason IS NULL THEN net_margin * asset_turnover * equity_multiplier END
                                                                    AS roe_three_step,
    CASE WHEN roe_five_step_reason IS NULL
         THEN tax_burden * interest_burden * operating_margin * asset_turnover * equity_multiplier END
                                                                    AS roe_five_step,
    net_margin_reason, asset_turnover_reason, equity_multiplier_reason,
    tax_burden_reason, interest_burden_reason, operating_margin_reason,
    roe_three_step_reason, roe_five_step_reason,
    'NetIncomeLoss / Revenue'                                       AS net_margin_formula,
    'Revenue / average(Assets at the period end, Assets one year earlier)'
                                                                    AS asset_turnover_formula,
    'average(Assets) / average(StockholdersEquity), each at the period end and one year earlier'
                                                                    AS equity_multiplier_formula,
    'NetIncomeLoss / IncomeLossBeforeIncomeTaxes'                   AS tax_burden_formula,
    'IncomeLossBeforeIncomeTaxes / OperatingIncomeLoss'             AS interest_burden_formula,
    'OperatingIncomeLoss / Revenue'                                 AS operating_margin_formula,
    'net margin x asset turnover x equity multiplier = NetIncomeLoss / average(StockholdersEquity)'
                                                                    AS roe_three_step_formula,
    'tax burden x interest burden x operating margin x asset turnover x equity multiplier'
                                                                    AS roe_five_step_formula,
    coalesce(average_equity < 0, false)                             AS negative_average_equity,
    CASE WHEN average_equity < 0
             THEN 'average equity is negative: the equity multiplier and ROE take its sign, '
                  || 'so a profit shows as a negative return'
         WHEN average_equity > 0 AND (equity < 0 OR equity_year_before < 0)
             THEN 'equity is negative at one of the two dates, so average equity is small '
                  || 'and the equity multiplier and ROE are very large'
    END                                                             AS equity_note
FROM parts
ORDER BY ticker, period_type, period_end
