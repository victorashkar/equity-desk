-- Earnings quality and distress scores, one row per company and fiscal year:
-- the nine Piotroski F-score signals, the Altman Z-score in the variant that
-- fits the company and Sloan's two accrual ratios, each with its inputs.
--
-- Piotroski (2000), "Value Investing: The Use of Historical Financial
-- Statement Information to Separate Winners from Losers". Each signal is 1
-- (good), 0 (bad) or NULL (an input is missing, with the reason in
-- *_reason). Flows are scaled by total assets at the beginning of the year
-- (the previous fiscal year's 10-K balance), as in the paper:
--   1 f_roa           ROA = net income / beginning assets > 0
--   2 f_cfo           CFO = operating cash flow / beginning assets > 0
--   3 f_delta_roa     ROA this year - ROA last year > 0
--   4 f_accrual       CFO > ROA (cash earnings above reported earnings)
--   5 f_delta_lever   long-term debt / average assets fell (< 0)
--   6 f_delta_liquid  current ratio rose (> 0)
--   7 f_eq_offer      no new shares: the cover-page count of this year's 10-K
--                     is not above last year's, put on the same split basis
--   8 f_delta_margin  gross margin rose (> 0)
--   9 f_delta_turn    asset turnover (revenue / beginning assets) rose (> 0)
-- A change of exactly zero is not an improvement and scores 0 (signals 3, 5,
-- 6, 8, 9); an unchanged share count is "no new shares" and scores 1. The
-- score is the sum of the signals that are not NULL, stored with the count
-- (f_signals): 6 of 7 is never 6 of 9. With no signal available it is NULL.
--
-- Altman Z-score, by SIC code:
--   SIC 2000-3999 (manufacturing), the original Z (Altman 1968):
--     Z = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 1.0 X5
--     X4 = market value of equity / total liabilities
--     zones: Z < 1.81 distress, 1.81 to 2.99 grey, Z > 2.99 safe
--   SIC 6000-6799 (finance, insurance, real estate): no Z, with the reason
--   any other SIC, Z'' for non-manufacturers (Altman 1995, without the
--   emerging-market constant):
--     Z'' = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4
--     X4 = book equity / total liabilities
--     zones: Z'' < 1.10 distress, 1.10 to 2.60 grey, Z'' > 2.60 safe
--   X1 = (current assets - current liabilities) / total assets
--   X2 = retained earnings / total assets
--   X3 = EBIT (operating income) / total assets
--   X5 = revenue / total assets
-- All balances at the fiscal year end. A cut-off value itself is grey. A
-- finance filer, or a company with no SIC code, has no terms either.
-- Market value of equity is read point in time: the cover-page share count
-- of the first 10-K filed after the year end (within 270 days), times the
-- last stored close on or before that 10-K's filing date (at most 5 days
-- before), the count put on the close's split basis by the splits dated
-- after the count's own date (Yahoo restates every close for later splits,
-- as in multiples_history).
--
-- Sloan (1996) accruals, scaled by average total assets (this year end and
-- last):
--   balance-sheet accruals = (change in current assets - change in cash)
--                            - (change in current liabilities - change in short-term debt)
--                            - depreciation and amortization
--   cash-flow accruals     = net income - operating cash flow
-- Sloan also takes the change in income taxes payable out of current
-- liabilities; it is not in the concept dictionary, so it stays in.
--
-- Beneish M-score, the eight-variable model of Beneish (1999), "The
-- Detection of Earnings Manipulation", Financial Analysts Journal 55(5).
-- Seven indices compare this fiscal year (t) with the last (t-1), so 1 means
-- no change; TATA is a level, 0 when earnings are all cash:
--   DSRI  days sales in receivables  (receivables_t / revenue_t)
--                                    / (receivables_t-1 / revenue_t-1)
--   GMI   gross margin               gross margin_t-1 / gross margin_t
--   AQI   asset quality              (1 - (current assets_t + net PP&E_t) / total assets_t)
--                                    / (the same at t-1)
--   SGI   sales growth               revenue_t / revenue_t-1
--   DEPI  depreciation               (dep_t-1 / (dep_t-1 + net PP&E_t-1))
--                                    / (dep_t / (dep_t + net PP&E_t))
--   SGAI  SG&A                       (SG&A_t / revenue_t) / (SG&A_t-1 / revenue_t-1)
--   LVGI  leverage                   ((current liabilities_t + long-term debt_t) / total assets_t)
--                                    / (the same at t-1)
--   TATA  total accruals to assets   (net income_t - operating cash flow_t) / total assets_t
--   M = -4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI
--       - 0.172 SGAI + 4.679 TATA - 0.327 LVGI
-- A score above -1.78 (the paper's cut-off for the eight-variable model)
-- is flagged as a manipulator's profile; -1.78 itself is not flagged.
-- Choices, each stated in the README:
--   - AQI adds net PP&E to current assets, as in the 1999 paper. Short-term
--     investments are not added: on a classified balance sheet they are
--     already inside current assets, and adding them would count them twice
--     (later versions add long-term "securities", which are not a concept
--     here).
--   - TATA is the cash-flow form (net income less operating cash flow), not
--     the paper's balance-sheet changes; net income stands in for income
--     from continuing operations.
--   - depreciation is the cash flow statement's depreciation and
--     amortization, so DEPI includes amortization of intangibles.
-- An index is NULL with the reason when an input is missing or a
-- denominator is zero (total assets: not positive); the score is NULL when
-- any index is, with the first index's reason. Finance filers (SIC 6000 to
-- 6799) get no indices: loans, deposits and interest margins do not map to
-- receivables, gross margin and PP&E.
WITH base AS (
    SELECT
        f.ticker, f.fiscal_year, f.period_end,
        try_cast(c.sic AS integer)                                     AS sic,
        f.revenue, f.cost_of_revenue, f.gross_profit, f.operating_income, f.net_income,
        f.operating_cash_flow, f.depreciation,
        f.cash, f.current_assets, f.total_assets, f.current_liabilities,
        f.total_liabilities, f.long_term_debt, f.short_term_debt, f.equity,
        f.retained_earnings, f.receivables, f.ppe_net, f.sga,
        coalesce(f.gross_profit, f.revenue - f.cost_of_revenue) / nullif(f.revenue, 0)
                                                                       AS gross_margin
    FROM {{ ref('fundamentals_wide') }} f
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = f.ticker
),
-- The first 10-K filed after the year end: its cover-page count and date.
tenk AS (
    SELECT b.ticker, b.fiscal_year, s.shares, s.as_of AS shares_as_of, s.filed AS filing_date,
           s.accession AS shares_accession
    FROM base b
    JOIN (SELECT * FROM {{ ref('stg_cover_shares') }}
          WHERE form = '10-K'
          QUALIFY row_number() OVER (PARTITION BY ticker, accession
                                     ORDER BY as_of DESC) = 1) s
      ON s.ticker = b.ticker AND s.filed > b.period_end
     AND s.filed <= b.period_end + INTERVAL 270 DAY
    QUALIFY row_number() OVER (PARTITION BY b.ticker, b.fiscal_year
                               ORDER BY s.filed, s.accession) = 1
),
closes AS (
    SELECT symbol AS ticker, date, close FROM {{ ref('stg_prices') }} WHERE asset_class = 'stock'
),
price_start AS (
    SELECT ticker, min(date) AS first_close FROM closes GROUP BY ticker
),
priced AS (
    SELECT t.*, p.date AS close_date, p.close
    FROM tenk t
    ASOF LEFT JOIN closes p ON p.ticker = t.ticker AND t.filing_date >= p.date
),
yr AS (
    SELECT
        b.*,
        p1.fiscal_year IS NOT NULL                                     AS has_prior,
        p2.fiscal_year IS NOT NULL                                     AS has_prior2,
        p1.total_assets                                                AS total_assets_prior,
        p2.total_assets                                                AS total_assets_prior2,
        p1.net_income                                                  AS net_income_prior,
        p1.revenue                                                     AS revenue_prior,
        p1.long_term_debt                                              AS long_term_debt_prior,
        p1.current_assets                                              AS current_assets_prior,
        p1.current_liabilities                                         AS current_liabilities_prior,
        p1.cash                                                        AS cash_prior,
        p1.short_term_debt                                             AS short_term_debt_prior,
        p1.gross_margin                                                AS gross_margin_prior,
        p1.receivables                                                 AS receivables_prior,
        p1.ppe_net                                                     AS ppe_net_prior,
        p1.depreciation                                                AS depreciation_prior,
        p1.sga                                                         AS sga_prior,
        k.shares, k.shares_as_of, k.filing_date, k.shares_accession,
        k.close, k.close_date,
        k1.shares                                                      AS shares_prior,
        k1.shares_as_of                                                AS shares_as_of_prior,
        k1.shares_accession                                            AS shares_accession_prior,
        ps.first_close,
        -- splits between last year's count and this year's put the old
        -- count on the new basis; splits after this year's count put it on
        -- the close's basis
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = b.ticker AND sp.date > k1.shares_as_of
                    AND sp.date <= k.shares_as_of), 1.0)                AS split_factor_prior,
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = b.ticker AND sp.date > k.shares_as_of), 1.0)
                                                                       AS split_factor
    FROM base b
    LEFT JOIN base p1 ON p1.ticker = b.ticker AND p1.fiscal_year = b.fiscal_year - 1
    LEFT JOIN base p2 ON p2.ticker = b.ticker AND p2.fiscal_year = b.fiscal_year - 2
    LEFT JOIN priced k ON k.ticker = b.ticker AND k.fiscal_year = b.fiscal_year
    LEFT JOIN tenk k1 ON k1.ticker = b.ticker AND k1.fiscal_year = b.fiscal_year - 1
    LEFT JOIN price_start ps ON ps.ticker = b.ticker
),
-- The measures the signals compare, NULL when an input is missing or a
-- denominator is not positive (beginning or average assets) or zero.
measures AS (
    SELECT
        *,
        CASE WHEN total_assets_prior > 0 THEN net_income / total_assets_prior END        AS roa,
        CASE WHEN total_assets_prior2 > 0 THEN net_income_prior / total_assets_prior2 END AS roa_prior,
        CASE WHEN total_assets_prior > 0 THEN operating_cash_flow / total_assets_prior END
                                                                                          AS cfo_to_assets,
        CASE WHEN total_assets + total_assets_prior > 0
             THEN long_term_debt / ((total_assets + total_assets_prior) / 2) END         AS leverage,
        CASE WHEN total_assets_prior + total_assets_prior2 > 0
             THEN long_term_debt_prior / ((total_assets_prior + total_assets_prior2) / 2) END
                                                                                          AS leverage_prior,
        current_assets / nullif(current_liabilities, 0)                                  AS current_ratio,
        current_assets_prior / nullif(current_liabilities_prior, 0)                      AS current_ratio_prior,
        CASE WHEN total_assets_prior > 0 THEN revenue / total_assets_prior END           AS asset_turnover,
        CASE WHEN total_assets_prior2 > 0 THEN revenue_prior / total_assets_prior2 END   AS asset_turnover_prior,
        shares_prior * split_factor_prior                                                AS shares_prior_adjusted,
        (total_assets + total_assets_prior) / 2                                          AS average_assets
    FROM yr
),
-- Why an input is missing (NULL when it is there); first missing input wins.
why AS (
    SELECT
        *,
        CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored for the beginning assets'
             WHEN total_assets_prior IS NULL THEN 'total assets not tagged in FY' || (fiscal_year - 1)
             WHEN total_assets_prior <= 0 THEN 'beginning total assets not positive' END
                                                                        AS beginning_assets_missing,
        CASE WHEN NOT has_prior2 THEN 'no FY' || (fiscal_year - 2) || ' 10-K stored for last year''s beginning assets'
             WHEN total_assets_prior2 IS NULL THEN 'total assets not tagged in FY' || (fiscal_year - 2)
             WHEN total_assets_prior2 <= 0 THEN 'last year''s beginning total assets not positive' END
                                                                        AS prior_beginning_assets_missing
    FROM measures
),
signals_why AS (
    SELECT
        *,
        coalesce(CASE WHEN net_income IS NULL THEN 'net income not tagged in FY' || fiscal_year END,
                 beginning_assets_missing)                              AS f_roa_reason,
        coalesce(CASE WHEN operating_cash_flow IS NULL
                      THEN 'operating cash flow not tagged in FY' || fiscal_year END,
                 beginning_assets_missing)                              AS f_cfo_reason,
        coalesce(CASE WHEN net_income IS NULL THEN 'net income not tagged in FY' || fiscal_year END,
                 beginning_assets_missing,
                 CASE WHEN net_income_prior IS NULL
                      THEN 'net income not tagged in FY' || (fiscal_year - 1) END,
                 prior_beginning_assets_missing)                        AS f_delta_roa_reason,
        coalesce(CASE WHEN net_income IS NULL THEN 'net income not tagged in FY' || fiscal_year END,
                 CASE WHEN operating_cash_flow IS NULL
                      THEN 'operating cash flow not tagged in FY' || fiscal_year END,
                 beginning_assets_missing)                              AS f_accrual_reason,
        coalesce(CASE WHEN long_term_debt IS NULL THEN 'long-term debt not tagged in FY' || fiscal_year END,
                 CASE WHEN total_assets IS NULL THEN 'total assets not tagged in FY' || fiscal_year END,
                 beginning_assets_missing,
                 CASE WHEN long_term_debt_prior IS NULL
                      THEN 'long-term debt not tagged in FY' || (fiscal_year - 1) END,
                 prior_beginning_assets_missing)                        AS f_delta_lever_reason,
        coalesce(CASE WHEN current_assets IS NULL OR current_liabilities IS NULL
                      THEN 'current assets or liabilities not tagged in FY' || fiscal_year
                      WHEN current_liabilities = 0 THEN 'current liabilities are zero in FY' || fiscal_year END,
                 CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored'
                      WHEN current_assets_prior IS NULL OR current_liabilities_prior IS NULL
                      THEN 'current assets or liabilities not tagged in FY' || (fiscal_year - 1)
                      WHEN current_liabilities_prior = 0
                      THEN 'current liabilities are zero in FY' || (fiscal_year - 1) END)
                                                                        AS f_delta_liquid_reason,
        CASE WHEN shares IS NULL THEN 'no cover-page share count from a 10-K filed within 270 days of the FY'
                                      || fiscal_year || ' year end'
             WHEN shares_prior IS NULL THEN 'no cover-page share count from the FY' || (fiscal_year - 1) || ' 10-K'
             WHEN first_close IS NULL OR shares_as_of_prior < first_close
                 THEN 'the stored split history starts after the FY' || (fiscal_year - 1)
                      || ' count, so a split between the two counts could be missed' END
                                                                        AS f_eq_offer_reason,
        coalesce(CASE WHEN gross_margin IS NULL
                      THEN 'gross margin not available in FY' || fiscal_year
                           || ' (gross profit or cost of revenue not tagged, or no revenue)' END,
                 CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored'
                      WHEN gross_margin_prior IS NULL
                      THEN 'gross margin not available in FY' || (fiscal_year - 1)
                           || ' (gross profit or cost of revenue not tagged, or no revenue)' END)
                                                                        AS f_delta_margin_reason,
        coalesce(CASE WHEN revenue IS NULL THEN 'revenue not tagged in FY' || fiscal_year END,
                 beginning_assets_missing,
                 CASE WHEN revenue_prior IS NULL THEN 'revenue not tagged in FY' || (fiscal_year - 1) END,
                 prior_beginning_assets_missing)                        AS f_delta_turn_reason
    FROM why
),
signals AS (
    SELECT
        *,
        CASE WHEN f_roa_reason IS NULL THEN (roa > 0)::INTEGER END                        AS f_roa,
        CASE WHEN f_cfo_reason IS NULL THEN (cfo_to_assets > 0)::INTEGER END              AS f_cfo,
        CASE WHEN f_delta_roa_reason IS NULL THEN (roa - roa_prior > 0)::INTEGER END      AS f_delta_roa,
        CASE WHEN f_accrual_reason IS NULL THEN (cfo_to_assets > roa)::INTEGER END        AS f_accrual,
        CASE WHEN f_delta_lever_reason IS NULL THEN (leverage - leverage_prior < 0)::INTEGER END
                                                                                          AS f_delta_lever,
        CASE WHEN f_delta_liquid_reason IS NULL
             THEN (current_ratio - current_ratio_prior > 0)::INTEGER END                 AS f_delta_liquid,
        CASE WHEN f_eq_offer_reason IS NULL
             THEN (shares <= shares_prior_adjusted)::INTEGER END                          AS f_eq_offer,
        CASE WHEN f_delta_margin_reason IS NULL
             THEN (gross_margin - gross_margin_prior > 0)::INTEGER END                   AS f_delta_margin,
        CASE WHEN f_delta_turn_reason IS NULL
             THEN (asset_turnover - asset_turnover_prior > 0)::INTEGER END               AS f_delta_turn
    FROM signals_why
),
scored AS (
    SELECT
        *,
        (f_roa IS NOT NULL)::INTEGER + (f_cfo IS NOT NULL)::INTEGER
          + (f_delta_roa IS NOT NULL)::INTEGER + (f_accrual IS NOT NULL)::INTEGER
          + (f_delta_lever IS NOT NULL)::INTEGER + (f_delta_liquid IS NOT NULL)::INTEGER
          + (f_eq_offer IS NOT NULL)::INTEGER + (f_delta_margin IS NOT NULL)::INTEGER
          + (f_delta_turn IS NOT NULL)::INTEGER                         AS f_signals,
        coalesce(f_roa, 0) + coalesce(f_cfo, 0) + coalesce(f_delta_roa, 0)
          + coalesce(f_accrual, 0) + coalesce(f_delta_lever, 0) + coalesce(f_delta_liquid, 0)
          + coalesce(f_eq_offer, 0) + coalesce(f_delta_margin, 0) + coalesce(f_delta_turn, 0)
                                                                        AS f_sum,
        CASE WHEN sic IS NULL THEN NULL
             WHEN sic BETWEEN 6000 AND 6799 THEN NULL
             WHEN sic BETWEEN 2000 AND 3999 THEN 'original'
             ELSE 'z_double_prime' END                                  AS z_model,
        CASE WHEN close IS NOT NULL AND close_date >= filing_date - INTERVAL 5 DAY
             THEN close * shares * split_factor END                     AS market_value_equity
    FROM signals
),
terms AS (
    SELECT
        *,
        CASE WHEN z_model IS NOT NULL AND total_assets > 0 THEN (current_assets - current_liabilities) / total_assets END
                                                                        AS z_x1,
        CASE WHEN z_model IS NOT NULL AND total_assets > 0 THEN retained_earnings / total_assets END
                                                                        AS z_x2,
        CASE WHEN z_model IS NOT NULL AND total_assets > 0 THEN operating_income / total_assets END
                                                                        AS z_x3,
        CASE WHEN z_model IS NOT NULL AND total_liabilities > 0
             THEN CASE z_model WHEN 'original' THEN market_value_equity
                               WHEN 'z_double_prime' THEN equity END / total_liabilities END
                                                                        AS z_x4,
        CASE WHEN total_assets > 0 AND z_model = 'original' THEN revenue / total_assets END
                                                                        AS z_x5,
        CASE WHEN sic IS NULL THEN 'no SIC code on the SEC submissions file, so the variant cannot be chosen'
             WHEN sic BETWEEN 6000 AND 6799
                 THEN 'SIC ' || sic || ' is finance, insurance or real estate (6000 to 6799): the '
                      || 'Z-score was built on manufacturers and its ratios do not fit a balance '
                      || 'sheet of loans, deposits or policy reserves'
             WHEN total_assets IS NULL THEN 'total assets not tagged in FY' || fiscal_year
             WHEN total_assets <= 0 THEN 'total assets not positive in FY' || fiscal_year
             WHEN current_assets IS NULL OR current_liabilities IS NULL
                 THEN 'current assets or liabilities not tagged in FY' || fiscal_year
                      || ', so working capital (X1) is not available'
             WHEN retained_earnings IS NULL
                 THEN 'retained earnings not tagged in FY' || fiscal_year || ' (X2)'
             WHEN operating_income IS NULL
                 THEN 'operating income (EBIT) not tagged in FY' || fiscal_year || ' (X3)'
             WHEN total_liabilities IS NULL THEN 'total liabilities not tagged in FY' || fiscal_year || ' (X4)'
             WHEN total_liabilities <= 0 THEN 'total liabilities not positive in FY' || fiscal_year || ' (X4)'
             WHEN z_model = 'z_double_prime' AND equity IS NULL
                 THEN 'equity not tagged in FY' || fiscal_year || ' (X4)'
             WHEN z_model = 'original' AND shares IS NULL
                 THEN 'no cover-page share count from a 10-K filed within 270 days of the FY'
                      || fiscal_year || ' year end, so no market value of equity (X4)'
             WHEN z_model = 'original' AND market_value_equity IS NULL
                 THEN 'no stored close within 5 days before the 10-K filing date ' || filing_date
                      || ', so no market value of equity (X4)'
             WHEN z_model = 'original' AND revenue IS NULL
                 THEN 'revenue not tagged in FY' || fiscal_year || ' (X5)' END
                                                                        AS z_reason
    FROM scored
),
z AS (
    SELECT
        *,
        CASE WHEN z_reason IS NULL THEN
            CASE z_model
                WHEN 'original' THEN 1.2 * z_x1 + 1.4 * z_x2 + 3.3 * z_x3 + 0.6 * z_x4 + 1.0 * z_x5
                WHEN 'z_double_prime' THEN 6.56 * z_x1 + 3.26 * z_x2 + 6.72 * z_x3 + 1.05 * z_x4
            END END                                                     AS z_score
    FROM terms
),
-- Beneish: why each index is missing (NULL when it can be computed).
m_why AS (
    SELECT
        *,
        CASE WHEN sic IS NULL
                 THEN 'no SIC code on the SEC submissions file, so a finance filer cannot be ruled out'
             WHEN sic BETWEEN 6000 AND 6799
                 THEN 'SIC ' || sic || ' is finance, insurance or real estate (6000 to 6799): '
                      || 'loans, deposits and interest margins do not map to the receivables, '
                      || 'gross margin and PP&E the M-score indices compare' END
                                                                        AS m_excluded,
        CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored' END
                                                                        AS m_no_prior
    FROM z
),
m_reasons AS (
    SELECT
        *,
        coalesce(m_excluded,
            CASE WHEN receivables IS NULL THEN 'receivables not tagged in FY' || fiscal_year
                 WHEN revenue IS NULL THEN 'revenue not tagged in FY' || fiscal_year
                 WHEN revenue = 0 THEN 'revenue is zero in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN receivables_prior IS NULL THEN 'receivables not tagged in FY' || (fiscal_year - 1)
                 WHEN revenue_prior IS NULL THEN 'revenue not tagged in FY' || (fiscal_year - 1)
                 WHEN revenue_prior = 0 THEN 'revenue is zero in FY' || (fiscal_year - 1)
                 WHEN receivables_prior = 0
                     THEN 'receivables are zero in FY' || (fiscal_year - 1) || ' (the denominator)' END)
                                                                        AS m_dsri_reason,
        coalesce(m_excluded,
            CASE WHEN gross_margin IS NULL
                     THEN 'gross margin not available in FY' || fiscal_year
                          || ' (gross profit or cost of revenue not tagged, or no revenue)'
                 WHEN gross_margin = 0
                     THEN 'gross margin is zero in FY' || fiscal_year || ' (the denominator)' END,
            m_no_prior,
            CASE WHEN gross_margin_prior IS NULL
                     THEN 'gross margin not available in FY' || (fiscal_year - 1)
                          || ' (gross profit or cost of revenue not tagged, or no revenue)' END)
                                                                        AS m_gmi_reason,
        coalesce(m_excluded,
            CASE WHEN current_assets IS NULL THEN 'current assets not tagged in FY' || fiscal_year
                 WHEN ppe_net IS NULL THEN 'net PP&E not tagged in FY' || fiscal_year
                 WHEN total_assets IS NULL THEN 'total assets not tagged in FY' || fiscal_year
                 WHEN total_assets <= 0 THEN 'total assets not positive in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN current_assets_prior IS NULL THEN 'current assets not tagged in FY' || (fiscal_year - 1)
                 WHEN ppe_net_prior IS NULL THEN 'net PP&E not tagged in FY' || (fiscal_year - 1)
                 WHEN total_assets_prior IS NULL THEN 'total assets not tagged in FY' || (fiscal_year - 1)
                 WHEN total_assets_prior <= 0 THEN 'total assets not positive in FY' || (fiscal_year - 1)
                 WHEN current_assets_prior + ppe_net_prior = total_assets_prior
                     THEN 'assets other than current assets and PP&E are zero in FY'
                          || (fiscal_year - 1) || ' (the denominator)' END)
                                                                        AS m_aqi_reason,
        coalesce(m_excluded,
            CASE WHEN revenue IS NULL THEN 'revenue not tagged in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN revenue_prior IS NULL THEN 'revenue not tagged in FY' || (fiscal_year - 1)
                 WHEN revenue_prior = 0
                     THEN 'revenue is zero in FY' || (fiscal_year - 1) || ' (the denominator)' END)
                                                                        AS m_sgi_reason,
        coalesce(m_excluded,
            CASE WHEN depreciation IS NULL THEN 'depreciation not tagged in FY' || fiscal_year
                 WHEN ppe_net IS NULL THEN 'net PP&E not tagged in FY' || fiscal_year
                 WHEN depreciation = 0
                     THEN 'depreciation is zero in FY' || fiscal_year || ' (the denominator)'
                 WHEN depreciation + ppe_net = 0
                     THEN 'depreciation plus net PP&E is zero in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN depreciation_prior IS NULL THEN 'depreciation not tagged in FY' || (fiscal_year - 1)
                 WHEN ppe_net_prior IS NULL THEN 'net PP&E not tagged in FY' || (fiscal_year - 1)
                 WHEN depreciation_prior + ppe_net_prior = 0
                     THEN 'depreciation plus net PP&E is zero in FY' || (fiscal_year - 1) END)
                                                                        AS m_depi_reason,
        coalesce(m_excluded,
            CASE WHEN sga IS NULL THEN 'SG&A not tagged in FY' || fiscal_year
                 WHEN revenue IS NULL THEN 'revenue not tagged in FY' || fiscal_year
                 WHEN revenue = 0 THEN 'revenue is zero in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN sga_prior IS NULL THEN 'SG&A not tagged in FY' || (fiscal_year - 1)
                 WHEN revenue_prior IS NULL THEN 'revenue not tagged in FY' || (fiscal_year - 1)
                 WHEN revenue_prior = 0 THEN 'revenue is zero in FY' || (fiscal_year - 1)
                 WHEN sga_prior = 0
                     THEN 'SG&A is zero in FY' || (fiscal_year - 1) || ' (the denominator)' END)
                                                                        AS m_sgai_reason,
        coalesce(m_excluded,
            CASE WHEN net_income IS NULL THEN 'net income not tagged in FY' || fiscal_year
                 WHEN operating_cash_flow IS NULL THEN 'operating cash flow not tagged in FY' || fiscal_year
                 WHEN total_assets IS NULL THEN 'total assets not tagged in FY' || fiscal_year
                 WHEN total_assets <= 0 THEN 'total assets not positive in FY' || fiscal_year END)
                                                                        AS m_tata_reason,
        coalesce(m_excluded,
            CASE WHEN current_liabilities IS NULL THEN 'current liabilities not tagged in FY' || fiscal_year
                 WHEN long_term_debt IS NULL THEN 'long-term debt not tagged in FY' || fiscal_year
                 WHEN total_assets IS NULL THEN 'total assets not tagged in FY' || fiscal_year
                 WHEN total_assets <= 0 THEN 'total assets not positive in FY' || fiscal_year END,
            m_no_prior,
            CASE WHEN current_liabilities_prior IS NULL
                     THEN 'current liabilities not tagged in FY' || (fiscal_year - 1)
                 WHEN long_term_debt_prior IS NULL THEN 'long-term debt not tagged in FY' || (fiscal_year - 1)
                 WHEN total_assets_prior IS NULL THEN 'total assets not tagged in FY' || (fiscal_year - 1)
                 WHEN total_assets_prior <= 0 THEN 'total assets not positive in FY' || (fiscal_year - 1)
                 WHEN current_liabilities_prior + long_term_debt_prior = 0
                     THEN 'current liabilities plus long-term debt are zero in FY'
                          || (fiscal_year - 1) || ' (the denominator)' END)
                                                                        AS m_lvgi_reason
    FROM m_why
),
m_indices AS (
    SELECT
        *,
        CASE WHEN m_dsri_reason IS NULL
             THEN (receivables / revenue) / (receivables_prior / revenue_prior) END AS m_dsri,
        CASE WHEN m_gmi_reason IS NULL THEN gross_margin_prior / gross_margin END     AS m_gmi,
        CASE WHEN m_aqi_reason IS NULL
             THEN (1 - (current_assets + ppe_net) / total_assets)
                  / (1 - (current_assets_prior + ppe_net_prior) / total_assets_prior) END AS m_aqi,
        CASE WHEN m_sgi_reason IS NULL THEN revenue / revenue_prior END               AS m_sgi,
        CASE WHEN m_depi_reason IS NULL
             THEN (depreciation_prior / (depreciation_prior + ppe_net_prior))
                  / (depreciation / (depreciation + ppe_net)) END                     AS m_depi,
        CASE WHEN m_sgai_reason IS NULL
             THEN (sga / revenue) / (sga_prior / revenue_prior) END                   AS m_sgai,
        CASE WHEN m_tata_reason IS NULL
             THEN (net_income - operating_cash_flow) / total_assets END               AS m_tata,
        CASE WHEN m_lvgi_reason IS NULL
             THEN ((current_liabilities + long_term_debt) / total_assets)
                  / ((current_liabilities_prior + long_term_debt_prior) / total_assets_prior) END
                                                                                      AS m_lvgi
    FROM m_reasons
),
m AS (
    SELECT
        *,
        coalesce(m_excluded,
                 'DSRI: ' || m_dsri_reason, 'GMI: ' || m_gmi_reason, 'AQI: ' || m_aqi_reason,
                 'SGI: ' || m_sgi_reason, 'DEPI: ' || m_depi_reason, 'SGAI: ' || m_sgai_reason,
                 'TATA: ' || m_tata_reason, 'LVGI: ' || m_lvgi_reason)  AS m_reason
    FROM m_indices
),
m_scored AS (
    SELECT
        *,
        CASE WHEN m_reason IS NULL THEN
            -4.84 + 0.920 * m_dsri + 0.528 * m_gmi + 0.404 * m_aqi + 0.892 * m_sgi
            + 0.115 * m_depi - 0.172 * m_sgai + 4.679 * m_tata - 0.327 * m_lvgi END
                                                                        AS m_score
    FROM m
)
SELECT
    ticker, fiscal_year, period_end, sic,
    -- inputs
    net_income, net_income_prior, operating_cash_flow, revenue, revenue_prior,
    total_assets, total_assets_prior, total_assets_prior2, average_assets,
    long_term_debt, long_term_debt_prior,
    current_assets, current_liabilities, current_assets_prior, current_liabilities_prior,
    cash, cash_prior, short_term_debt, short_term_debt_prior, depreciation,
    gross_margin, gross_margin_prior,
    shares, shares_as_of, shares_accession, shares_prior, shares_as_of_prior,
    shares_accession_prior, split_factor_prior, shares_prior_adjusted,
    operating_income, retained_earnings, total_liabilities, equity,
    filing_date, close, close_date, split_factor, market_value_equity,
    -- Piotroski measures and signals
    roa, roa_prior, cfo_to_assets, leverage, leverage_prior, current_ratio, current_ratio_prior,
    asset_turnover, asset_turnover_prior,
    f_roa, f_cfo, f_delta_roa, f_accrual, f_delta_lever, f_delta_liquid, f_eq_offer,
    f_delta_margin, f_delta_turn,
    f_roa_reason, f_cfo_reason, f_delta_roa_reason, f_accrual_reason, f_delta_lever_reason,
    f_delta_liquid_reason, f_eq_offer_reason, f_delta_margin_reason, f_delta_turn_reason,
    CASE WHEN f_signals > 0 THEN f_sum END                              AS f_score,
    f_signals,
    CASE WHEN f_signals > 0 THEN f_sum || ' of ' || f_signals END       AS f_score_text,
    -- Altman
    z_model,
    CASE z_model WHEN 'original' THEN 'Z = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 1.0 X5 (Altman 1968, manufacturers)'
                 WHEN 'z_double_prime' THEN 'Z'''' = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4 (Altman 1995, non-manufacturers)'
    END                                                                 AS z_formula,
    z_x1, z_x2, z_x3, z_x4, z_x5,
    CASE WHEN z_score IS NOT NULL THEN CASE z_model WHEN 'original' THEN 1.2 ELSE 6.56 END * z_x1 END
                                                                        AS z_term1,
    CASE WHEN z_score IS NOT NULL THEN CASE z_model WHEN 'original' THEN 1.4 ELSE 3.26 END * z_x2 END
                                                                        AS z_term2,
    CASE WHEN z_score IS NOT NULL THEN CASE z_model WHEN 'original' THEN 3.3 ELSE 6.72 END * z_x3 END
                                                                        AS z_term3,
    CASE WHEN z_score IS NOT NULL THEN CASE z_model WHEN 'original' THEN 0.6 ELSE 1.05 END * z_x4 END
                                                                        AS z_term4,
    CASE WHEN z_score IS NOT NULL AND z_model = 'original' THEN 1.0 * z_x5 END
                                                                        AS z_term5,
    z_score,
    CASE WHEN z_score IS NULL THEN NULL
         WHEN z_score < CASE z_model WHEN 'original' THEN 1.81 ELSE 1.10 END THEN 'distress'
         WHEN z_score > CASE z_model WHEN 'original' THEN 2.99 ELSE 2.60 END THEN 'safe'
         ELSE 'grey' END                                                AS z_zone,
    z_reason,
    -- Sloan
    CASE WHEN has_prior THEN (current_assets - current_assets_prior) - (cash - cash_prior)
              - ((current_liabilities - current_liabilities_prior)
                 - (short_term_debt - short_term_debt_prior))
              - depreciation END                                        AS balance_sheet_accruals,
    CASE WHEN has_prior AND average_assets > 0 THEN
         ((current_assets - current_assets_prior) - (cash - cash_prior)
          - ((current_liabilities - current_liabilities_prior)
             - (short_term_debt - short_term_debt_prior))
          - depreciation) / average_assets END                          AS balance_sheet_accrual_ratio,
    CASE WHEN has_prior AND average_assets > 0
         THEN (net_income - operating_cash_flow) / average_assets END   AS cash_flow_accrual_ratio,
    CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored for the changes and average assets'
         WHEN current_assets IS NULL OR current_assets_prior IS NULL
             THEN 'current assets not tagged in FY' || CASE WHEN current_assets IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN cash IS NULL OR cash_prior IS NULL
             THEN 'cash not tagged in FY' || CASE WHEN cash IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN current_liabilities IS NULL OR current_liabilities_prior IS NULL
             THEN 'current liabilities not tagged in FY' || CASE WHEN current_liabilities IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN short_term_debt IS NULL OR short_term_debt_prior IS NULL
             THEN 'short-term debt not tagged in FY' || CASE WHEN short_term_debt IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN depreciation IS NULL THEN 'depreciation and amortization not tagged in FY' || fiscal_year
         WHEN total_assets IS NULL OR total_assets_prior IS NULL
             THEN 'total assets not tagged in FY' || CASE WHEN total_assets IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN average_assets <= 0 THEN 'average total assets not positive' END
                                                                        AS balance_sheet_accrual_reason,
    CASE WHEN NOT has_prior THEN 'no FY' || (fiscal_year - 1) || ' 10-K stored for average assets'
         WHEN net_income IS NULL THEN 'net income not tagged in FY' || fiscal_year
         WHEN operating_cash_flow IS NULL THEN 'operating cash flow not tagged in FY' || fiscal_year
         WHEN total_assets IS NULL OR total_assets_prior IS NULL
             THEN 'total assets not tagged in FY' || CASE WHEN total_assets IS NULL THEN fiscal_year ELSE fiscal_year - 1 END
         WHEN average_assets <= 0 THEN 'average total assets not positive' END
                                                                        AS cash_flow_accrual_reason,
    -- Beneish
    receivables, receivables_prior, ppe_net, ppe_net_prior, depreciation_prior, sga, sga_prior,
    m_dsri, m_gmi, m_aqi, m_sgi, m_depi, m_sgai, m_tata, m_lvgi,
    m_dsri_reason, m_gmi_reason, m_aqi_reason, m_sgi_reason, m_depi_reason, m_sgai_reason,
    m_tata_reason, m_lvgi_reason,
    CASE WHEN m_score IS NOT NULL THEN 0.920 * m_dsri END              AS m_term_dsri,
    CASE WHEN m_score IS NOT NULL THEN 0.528 * m_gmi END               AS m_term_gmi,
    CASE WHEN m_score IS NOT NULL THEN 0.404 * m_aqi END               AS m_term_aqi,
    CASE WHEN m_score IS NOT NULL THEN 0.892 * m_sgi END               AS m_term_sgi,
    CASE WHEN m_score IS NOT NULL THEN 0.115 * m_depi END              AS m_term_depi,
    CASE WHEN m_score IS NOT NULL THEN -0.172 * m_sgai END             AS m_term_sgai,
    CASE WHEN m_score IS NOT NULL THEN 4.679 * m_tata END              AS m_term_tata,
    CASE WHEN m_score IS NOT NULL THEN -0.327 * m_lvgi END             AS m_term_lvgi,
    m_score,
    CASE WHEN m_score IS NOT NULL THEN m_score > -1.78 END             AS m_flag,
    m_reason
FROM m_scored
ORDER BY ticker, fiscal_year
