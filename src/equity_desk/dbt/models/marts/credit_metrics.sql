-- Credit measures per company and fiscal year, and the synthetic rating and
-- default spread the interest coverage maps to.
--
--   interest coverage  = EBIT (operating income) / interest expense
--   net debt / EBITDA  = (long-term + short-term debt - cash) / (operating income + depreciation)
--   debt / capital     = debt / (debt + book equity)
--
-- The coverage is looked up in raw.coverage_ratings, the published table for
-- large non-financial firms (data/reference/coverage_ratings.csv): a coverage
-- at or above a band's lower bound and below the next band's takes that band,
-- the lowest band taking everything below it (a loss gives D2/D).
--
-- A measure with a missing input is NULL, never zero, and its *_reason says
-- why (the first missing input, in formula order). Interest expense that is
-- zero or negative gives no coverage: a negative tag is interest income or a
-- net figure, and zero interest has no finite coverage. Net debt / EBITDA
-- needs a positive EBITDA; debt / capital a positive book equity (with
-- negative equity, from buybacks, debt is more than all the capital and the
-- ratio says nothing).
--
-- Finance, insurance and real-estate filers (SIC 6000 to 6799) get no
-- measures, with the reason: for a bank interest is the cost of the deposits
-- it lends on, for an insurer debt is small beside the reserves it owes
-- policyholders, so EBIT / interest is not their credit risk; and the app
-- values all of them by residual income, with no cost of debt to check.
WITH bands AS (
    SELECT
        position, rating, spread, coverage_greater_than, coverage_up_to,
        CASE WHEN position = min(position) OVER () THEN -1e300 ELSE coverage_greater_than END
                                                                    AS band_from,
        coalesce(lead(coverage_greater_than) OVER (ORDER BY position), 1e300)
                                                                    AS band_to
    FROM {{ source('raw', 'coverage_ratings') }}
),
base AS (
    SELECT
        fw.ticker, fw.fiscal_year, fw.period_end,
        try_cast(c.sic AS integer)                                  AS sic,
        fw.operating_income                                         AS ebit,
        fw.interest_expense, fw.depreciation,
        fw.long_term_debt, fw.short_term_debt, fw.cash, fw.equity,
        fw.long_term_debt + fw.short_term_debt                      AS total_debt,
        CASE
            WHEN try_cast(c.sic AS integer) BETWEEN 6000 AND 6199
                THEN 'SIC ' || c.sic || ' is a bank or lender: interest is what it pays for the '
                     || 'deposits and borrowings it lends on, its cost of goods, so EBIT / interest '
                     || 'is not its credit risk (regulators judge it by capital ratios), and the '
                     || 'app values it by residual income, with no cost of debt to check'
            WHEN try_cast(c.sic AS integer) BETWEEN 6200 AND 6299
                THEN 'SIC ' || c.sic || ' is a broker, exchange or asset manager: much of its '
                     || 'borrowing funds client and trading balances rather than the business, so '
                     || 'EBIT / interest is not its credit risk, and the app values it by residual '
                     || 'income, with no cost of debt to check'
            WHEN try_cast(c.sic AS integer) BETWEEN 6300 AND 6499
                THEN 'SIC ' || c.sic || ' is an insurer: what it owes policyholders in reserves '
                     || 'dwarfs its debt and is not in interest expense, so EBIT / interest is not '
                     || 'its credit risk (rating agencies judge its capital and reserves), and the '
                     || 'app values it by residual income, with no cost of debt to check'
            WHEN try_cast(c.sic AS integer) BETWEEN 6500 AND 6799
                THEN 'SIC ' || c.sic || ' is real estate or a holding office: the app values '
                     || 'finance and real-estate filers by residual income, so there is no DCF '
                     || 'cost of debt to check'
        END                                                         AS excluded_reason
    FROM {{ ref('fundamentals_wide') }} fw
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = fw.ticker
),
reasoned AS (
    SELECT
        *,
        ebit + depreciation                                         AS ebitda,
        total_debt - cash                                           AS net_debt,
        CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
             WHEN ebit IS NULL THEN 'no operating income (EBIT) tagged in FY' || fiscal_year
             WHEN interest_expense IS NULL THEN 'no interest expense tagged in FY' || fiscal_year
             WHEN interest_expense = 0
                  THEN 'interest expense is $0 in FY' || fiscal_year || ', so coverage has no finite value'
             WHEN interest_expense < 0
                  THEN 'interest expense is tagged as negative in FY' || fiscal_year
                       || ' (interest income or a net figure), so it is not a cost to cover'
        END                                                         AS coverage_reason,
        CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
             WHEN long_term_debt IS NULL THEN 'no long-term debt tagged at the end of FY' || fiscal_year
             WHEN short_term_debt IS NULL THEN 'no short-term debt tagged at the end of FY' || fiscal_year
             WHEN cash IS NULL THEN 'no cash tagged at the end of FY' || fiscal_year
             WHEN ebit IS NULL THEN 'no operating income (EBIT) tagged in FY' || fiscal_year
             WHEN depreciation IS NULL THEN 'no depreciation and amortisation tagged in FY' || fiscal_year
             WHEN ebit + depreciation <= 0 THEN 'EBITDA is not positive in FY' || fiscal_year
        END                                                         AS net_debt_ebitda_reason,
        CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
             WHEN long_term_debt IS NULL THEN 'no long-term debt tagged at the end of FY' || fiscal_year
             WHEN short_term_debt IS NULL THEN 'no short-term debt tagged at the end of FY' || fiscal_year
             WHEN equity IS NULL THEN 'no shareholders'' equity tagged at the end of FY' || fiscal_year
             WHEN equity <= 0
                  THEN 'book equity is not positive at the end of FY' || fiscal_year
                       || ', so debt is more than all the capital and the ratio says nothing'
        END                                                         AS debt_capital_reason
    FROM base
),
measured AS (
    SELECT
        *,
        CASE WHEN coverage_reason IS NULL THEN ebit / interest_expense END
                                                                    AS interest_coverage,
        CASE WHEN net_debt_ebitda_reason IS NULL THEN net_debt / ebitda END
                                                                    AS net_debt_to_ebitda,
        CASE WHEN debt_capital_reason IS NULL THEN total_debt / (total_debt + equity) END
                                                                    AS debt_to_capital
    FROM reasoned
)
SELECT
    m.ticker, m.fiscal_year, m.period_end, m.sic,
    m.ebit, m.interest_expense, m.depreciation, m.ebitda,
    m.long_term_debt, m.short_term_debt, m.total_debt, m.cash, m.net_debt, m.equity,
    m.interest_coverage, m.coverage_reason,
    b.position                                                      AS rating_position,
    b.rating,
    b.spread                                                        AS default_spread,
    b.coverage_greater_than                                         AS band_greater_than,
    b.coverage_up_to                                                AS band_up_to,
    m.net_debt_to_ebitda, m.net_debt_ebitda_reason,
    m.debt_to_capital, m.debt_capital_reason,
    m.excluded_reason
FROM measured m
LEFT JOIN bands b
       ON m.interest_coverage >= b.band_from AND m.interest_coverage < b.band_to
