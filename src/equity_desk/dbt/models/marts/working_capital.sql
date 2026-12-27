-- The working capital cycle per company and fiscal year: how many days of
-- sales are waiting to be collected, how many days of cost sit in inventory,
-- how many days of cost the company takes to pay its suppliers, and the cash
-- conversion cycle that nets them.
--
--   DSO = average receivables / revenue         x 365
--   DIO = average inventory   / cost of revenue x 365
--   DPO = average payables    / cost of revenue x 365
--   cash conversion cycle = DSO + DIO - DPO
--
-- "Average" is the mean of the balance at this fiscal year end and at the
-- previous one, read from the previous fiscal year's row only when that year
-- is exactly one before (as for ROE in mart.ratios). Receivables are measured
-- against revenue because they are sales not yet collected; inventory and
-- payables against cost of revenue because both are carried at cost.
--
-- A measure with a missing input, or a revenue or cost of revenue that is not
-- positive, is NULL, never zero, and its *_reason column says why (the first
-- missing input, in formula order). The cycle is NULL when any of the three
-- is, with the reasons of every missing one. A company that has no inventory
-- line (most software firms, banks, insurers) therefore has a DSO and a DPO
-- but no cycle: a missing line is not read as zero.
--
-- Finance, insurance and real-estate filers (SIC 6000 to 6799) get no
-- measures, with the reason: what they tag as receivables and payables are
-- loans, premiums, tenant and broker balances rather than trade credit, and
-- what some tag as cost of revenue is a small line (American Tower's $35m in
-- 2017), which would put the days payable over a thousand.
WITH base AS (
    SELECT
        fw.ticker, fiscal_year, period_end, revenue, cost_of_revenue,
        receivables, inventory, payables,
        try_cast(c.sic AS integer)                                  AS sic,
        CASE WHEN try_cast(c.sic AS integer) BETWEEN 6000 AND 6799
             THEN 'SIC ' || c.sic || ' is finance, insurance or real estate: its receivables, '
                  || 'inventory and payables are not trade working capital' END
                                                                    AS finance_reason,
        coalesce(lag(fiscal_year) OVER w = fiscal_year - 1, false)  AS has_year_before,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(receivables) OVER w END
                                                                    AS receivables_prior,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(inventory) OVER w END
                                                                    AS inventory_prior,
        CASE WHEN lag(fiscal_year) OVER w = fiscal_year - 1 THEN lag(payables) OVER w END
                                                                    AS payables_prior
    FROM {{ ref('fundamentals_wide') }} fw
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = fw.ticker
    WINDOW w AS (PARTITION BY fw.ticker ORDER BY fiscal_year)
),
averaged AS (
    SELECT
        *,
        (receivables + receivables_prior) / 2                       AS average_receivables,
        (inventory + inventory_prior) / 2                           AS average_inventory,
        (payables + payables_prior) / 2                             AS average_payables,
        -- The first missing input of each measure, in formula order.
        CASE WHEN sic BETWEEN 6000 AND 6799 THEN finance_reason
             WHEN receivables IS NULL
                  THEN 'no accounts receivable tagged at the end of FY' || fiscal_year
             WHEN NOT has_year_before
                  THEN 'no FY' || (fiscal_year - 1) || ' balance sheet stored for the opening receivables'
             WHEN receivables_prior IS NULL
                  THEN 'no accounts receivable tagged at the end of FY' || (fiscal_year - 1)
             WHEN revenue IS NULL THEN 'no revenue tagged in FY' || fiscal_year
             WHEN revenue <= 0 THEN 'revenue is not positive in FY' || fiscal_year
        END                                                         AS dso_reason,
        CASE WHEN sic BETWEEN 6000 AND 6799 THEN finance_reason
             WHEN inventory IS NULL
                  THEN 'no inventory tagged at the end of FY' || fiscal_year
             WHEN NOT has_year_before
                  THEN 'no FY' || (fiscal_year - 1) || ' balance sheet stored for the opening inventory'
             WHEN inventory_prior IS NULL
                  THEN 'no inventory tagged at the end of FY' || (fiscal_year - 1)
             WHEN cost_of_revenue IS NULL THEN 'no cost of revenue tagged in FY' || fiscal_year
             WHEN cost_of_revenue <= 0 THEN 'cost of revenue is not positive in FY' || fiscal_year
        END                                                         AS dio_reason,
        CASE WHEN sic BETWEEN 6000 AND 6799 THEN finance_reason
             WHEN payables IS NULL
                  THEN 'no accounts payable tagged at the end of FY' || fiscal_year
             WHEN NOT has_year_before
                  THEN 'no FY' || (fiscal_year - 1) || ' balance sheet stored for the opening payables'
             WHEN payables_prior IS NULL
                  THEN 'no accounts payable tagged at the end of FY' || (fiscal_year - 1)
             WHEN cost_of_revenue IS NULL THEN 'no cost of revenue tagged in FY' || fiscal_year
             WHEN cost_of_revenue <= 0 THEN 'cost of revenue is not positive in FY' || fiscal_year
        END                                                         AS dpo_reason
    FROM base
),
measured AS (
    SELECT
        *,
        CASE WHEN dso_reason IS NULL THEN average_receivables / revenue * 365 END     AS dso,
        CASE WHEN dio_reason IS NULL THEN average_inventory / cost_of_revenue * 365 END AS dio,
        CASE WHEN dpo_reason IS NULL THEN average_payables / cost_of_revenue * 365 END  AS dpo
    FROM averaged
)
SELECT
    ticker, fiscal_year, period_end, sic,
    revenue, cost_of_revenue,
    receivables, receivables_prior, average_receivables,
    inventory, inventory_prior, average_inventory,
    payables, payables_prior, average_payables,
    dso, dso_reason,
    dio, dio_reason,
    dpo, dpo_reason,
    dso + dio - dpo                                                 AS cash_conversion_cycle,
    CASE WHEN finance_reason IS NOT NULL THEN finance_reason
         WHEN dso IS NULL OR dio IS NULL OR dpo IS NULL
         THEN 'needs DSO, DIO and DPO: '
              || concat_ws('; ', dso_reason, dio_reason, dpo_reason) END
                                                                    AS cycle_reason
FROM measured
