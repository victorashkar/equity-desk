-- Where each fiscal year's operating cash flow went, and the shareholder yield.
--
-- The split (every column in dollars, positive where cash went out to it):
--   to_capex         = capital expenditure
--   to_acquisitions  = cash paid for businesses, net of the cash they held
--   to_dividends     = dividends paid
--   to_buybacks      = shares repurchased
--   to_debt          = - net debt issued (positive when debt was repaid,
--                      negative when the company borrowed more than it repaid)
--   to_cash          = the change in cash on the cash flow statement
--                      (negative when the cash balance was drawn down)
--   to_other         = operating cash flow - the six lines above
-- so that, for every row with a split,
--   operating cash flow = to_capex + to_acquisitions + to_dividends
--                         + to_buybacks + to_debt + to_cash + to_other.
-- The residual (to_other) is what the six tagged lines do not name: shares
-- issued, purchases and sales of investments, asset sales, taxes paid on
-- shares withheld from employees, exchange rate effects, and any line a
-- company prints under its own extension tag. It is shown, never hidden.
--
-- A line the 10-K does not tag for the year is counted as 0 in the split (the
-- cash flow statement has no such line, or it is in the residual) and named
-- in `untagged`. Operating cash flow itself is never assumed: without it the
-- row has no split, with the reason.
--
-- Banks, lenders, brokers, exchanges and asset managers (SIC 6000 to 6299)
-- get no split, with the reason: their operating and financing cash flows
-- carry customers' deposits, loans, margin and trades (JPMorgan's FY2025
-- financing inflow was $269,533m), not the company's own cash to allocate.
--
-- The shareholder yield (every company, finance filers too):
--   dividend yield   = dividends paid / market value of equity
--   buyback yield    = shares repurchased / market value of equity
--   issuance yield   = cash from shares issued / market value of equity
--   shareholder yield = dividend yield + buyback yield - issuance yield
-- The market value of equity is mart.multiples_history's market_cap (close x
-- cover-page shares filed by then, on the close's split basis) at the month
-- end nearest the fiscal year end, at most 31 days away (Apple's year to
-- 27 September 2025 takes the close of 30 September 2025). A line not tagged
-- counts as 0, as in the split; a year that tags none of the three, or with no
-- market value, has no yield, with the reason.
WITH base AS (
    SELECT
        fw.ticker, fw.fiscal_year, fw.period_end,
        try_cast(c.sic AS integer)                                   AS sic,
        fw.operating_cash_flow, fw.capex, fw.acquisitions, fw.dividends_paid, fw.buybacks,
        fw.net_debt_issued, fw.cash_change, fw.shares_issued,
        concat_ws(', ',
            CASE WHEN fw.capex IS NULL THEN 'capex' END,
            CASE WHEN fw.acquisitions IS NULL THEN 'acquisitions' END,
            CASE WHEN fw.dividends_paid IS NULL THEN 'dividends' END,
            CASE WHEN fw.buybacks IS NULL THEN 'buybacks' END,
            CASE WHEN fw.net_debt_issued IS NULL THEN 'debt issued or repaid' END,
            CASE WHEN fw.cash_change IS NULL THEN 'change in cash' END,
            CASE WHEN fw.shares_issued IS NULL THEN 'shares issued' END)  AS untagged_list,
        CASE WHEN try_cast(c.sic AS integer) BETWEEN 6000 AND 6299
             THEN 'SIC ' || c.sic || ' is a bank, lender, broker, exchange or asset manager: '
                  || 'its operating and financing cash flows carry customers'' deposits, loans '
                  || 'and trades, not its own cash to allocate'
             WHEN fw.operating_cash_flow IS NULL
             THEN 'no operating cash flow tagged in FY' || fw.fiscal_year END
                                                                     AS split_reason
    FROM {{ ref('fundamentals_wide') }} fw
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = fw.ticker
),
split AS (
    SELECT
        *,
        CASE WHEN split_reason IS NULL THEN coalesce(capex, 0) END          AS to_capex,
        CASE WHEN split_reason IS NULL THEN coalesce(acquisitions, 0) END   AS to_acquisitions,
        CASE WHEN split_reason IS NULL THEN coalesce(dividends_paid, 0) END AS to_dividends,
        CASE WHEN split_reason IS NULL THEN coalesce(buybacks, 0) END       AS to_buybacks,
        CASE WHEN split_reason IS NULL THEN -coalesce(net_debt_issued, 0) END AS to_debt,
        CASE WHEN split_reason IS NULL THEN coalesce(cash_change, 0) END    AS to_cash
    FROM base
),
-- The month end nearest the fiscal year end (the earlier on a tie).
priced AS (
    SELECT s.ticker, s.fiscal_year, m.month_end, m.close, m.shares, m.split_factor,
           m.shares_accession, m.market_cap,
           abs(datediff('day', s.period_end, m.month_end))           AS days_from_year_end
    FROM split s
    JOIN {{ ref('multiples_history') }} m
      ON m.ticker = s.ticker
     AND m.month_end BETWEEN s.period_end - INTERVAL 31 DAY AND s.period_end + INTERVAL 31 DAY
    QUALIFY row_number() OVER (PARTITION BY s.ticker, s.fiscal_year
                               ORDER BY abs(datediff('day', s.period_end, m.month_end)),
                                        m.month_end) = 1
),
yields AS (
    SELECT
        s.*,
        p.month_end, p.close, p.shares, p.split_factor, p.shares_accession, p.market_cap,
        p.days_from_year_end,
        CASE WHEN p.month_end IS NULL
             THEN 'no month-end close stored within 31 days of the FY' || s.fiscal_year || ' year end'
             WHEN p.market_cap IS NULL
             THEN 'no cover-page share count filed by ' || strftime(p.month_end, '%Y-%m-%d')
             WHEN s.dividends_paid IS NULL AND s.buybacks IS NULL AND s.shares_issued IS NULL
             THEN 'no dividends, buybacks or shares issued tagged in FY' || s.fiscal_year END
                                                                     AS yield_reason
    FROM split s
    LEFT JOIN priced p ON p.ticker = s.ticker AND p.fiscal_year = s.fiscal_year
)
SELECT
    ticker, fiscal_year, period_end, sic,
    operating_cash_flow, capex, acquisitions, dividends_paid, buybacks, net_debt_issued,
    cash_change, shares_issued,
    to_capex, to_acquisitions, to_dividends, to_buybacks, to_debt, to_cash,
    operating_cash_flow - to_capex - to_acquisitions - to_dividends - to_buybacks
        - to_debt - to_cash                                          AS to_other,
    nullif(untagged_list, '')                                        AS untagged,
    split_reason,
    month_end, close, shares, split_factor, shares_accession, market_cap, days_from_year_end,
    CASE WHEN yield_reason IS NULL THEN coalesce(dividends_paid, 0) / market_cap END
                                                                     AS dividend_yield,
    CASE WHEN yield_reason IS NULL THEN coalesce(buybacks, 0) / market_cap END
                                                                     AS buyback_yield,
    CASE WHEN yield_reason IS NULL THEN coalesce(shares_issued, 0) / market_cap END
                                                                     AS issuance_yield,
    CASE WHEN yield_reason IS NULL
         THEN (coalesce(dividends_paid, 0) + coalesce(buybacks, 0) - coalesce(shares_issued, 0))
              / market_cap END                                       AS shareholder_yield,
    yield_reason
FROM yields
