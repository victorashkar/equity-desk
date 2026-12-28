-- Return on capital against the cost of capital, per company and fiscal year.
--
--   NOPAT                = operating income x (1 - income tax / income before tax)
--   invested capital     = equity + long-term debt + short-term debt - cash
--                          (the base of mart.ratios' ROIC)
--   ROIC                 = NOPAT / average(invested capital this year end, last year end)
--   WACC                 = (1 - debt weight) x cost of equity
--                          + debt weight x cost of debt x (1 - tax rate)
--   economic profit      = (ROIC - WACC) x average invested capital
--                        = NOPAT - WACC x average invested capital
--
-- The WACC is the one the DCF (valuation.py) would have used at the fiscal
-- year end, by the DCF's own default rules, from data dated on or before the
-- period end only (no look-ahead):
--   risk-free rate  the 10-year Treasury par yield of the latest stored day on
--                   or before the period end
--   beta            the slope of the stock's last 60 monthly returns on SPY's,
--                   from month-end closes on or before the period end (a month
--                   whose last close is after the period end ends at the last
--                   close on or before it); 1 when fewer than 60 returns are
--                   stored, as the DCF does; kept within 0 to 2.5
--   equity premium  5%, the DCF's default
--   cost of debt    interest expense / average debt of this and last year end;
--                   the Treasury yield + 1.5 points when interest is not tagged
--                   or there is no debt; kept within 0 to 15%
--   tax rate        income tax / income before tax of the year, kept within 0
--                   to 40%; 21% without a pre-tax profit or a tax line
--   debt weight     debt / (debt + market value of equity), where market value
--                   = the last close on or before the period end x the
--                   cover-page count of the latest 10-K or 10-Q filed on or
--                   before it, put on the close's basis by later splits; book
--                   equity when no close or count is stored by then; kept
--                   within 0 to 90%
-- The tax rate inside NOPAT is the year's effective rate, unclipped, as in
-- mart.ratios; the WACC's is clipped to the DCF slider, as the DCF does.
--
-- Anything missing is NULL with the reason; finance, insurance and real-estate
-- filers (SIC 6000 to 6799) are excluded, as the app values them by residual
-- income, where debt is raw material and invested capital means nothing.
WITH years AS (
    SELECT
        fw.ticker, fw.fiscal_year, fw.period_end,
        try_cast(c.sic AS integer)                                  AS sic,
        fw.operating_income, fw.income_tax, fw.pretax_income, fw.interest_expense,
        fw.equity, fw.long_term_debt, fw.short_term_debt, fw.cash,
        fw.long_term_debt + fw.short_term_debt                      AS total_debt,
        fw.equity + fw.long_term_debt + fw.short_term_debt - fw.cash AS invested_capital,
        lag(fw.fiscal_year) OVER w                                  AS year_prev,
        lag(fw.equity + fw.long_term_debt + fw.short_term_debt - fw.cash) OVER w
                                                                    AS invested_capital_prev_row,
        lag(fw.long_term_debt + fw.short_term_debt) OVER w          AS total_debt_prev_row,
        CASE WHEN try_cast(c.sic AS integer) BETWEEN 6000 AND 6799
             THEN 'SIC ' || c.sic || ' is a finance, insurance or real-estate filer: deposits, '
                  || 'policy reserves and borrowing are its raw material rather than capital, so '
                  || 'invested capital and a WACC mean nothing, and the app values it by residual '
                  || 'income' END                                   AS excluded_reason
    FROM {{ ref('fundamentals_wide') }} fw
    LEFT JOIN {{ ref('stg_companies') }} c ON c.ticker = fw.ticker
    WINDOW w AS (PARTITION BY fw.ticker ORDER BY fw.fiscal_year)
),
prior AS (
    SELECT *,
           CASE WHEN year_prev = fiscal_year - 1 THEN invested_capital_prev_row END
                                                                    AS invested_capital_prev,
           CASE WHEN year_prev = fiscal_year - 1 THEN total_debt_prev_row END AS total_debt_prev
    FROM years
),
-- The 10-year yield of the latest day on or before the period end.
treasury AS (
    SELECT date, yield_pct / 100 AS yield FROM {{ source('raw', 'treasury_yields') }}
    WHERE tenor = '10 Yr' AND yield_pct IS NOT NULL
),
rates AS (
    SELECT p.ticker, p.fiscal_year, t.yield AS risk_free, t.date AS risk_free_date
    FROM prior p ASOF JOIN treasury t ON p.period_end >= t.date
),
-- Month-end closes on or before each period end, of the stock and of SPY.
cut_prices AS (
    SELECT p.ticker, p.fiscal_year, s.symbol, s.date, s.close
    FROM prior p
    JOIN {{ ref('stg_prices') }} s
      ON (s.symbol = p.ticker OR s.symbol = 'SPY') AND s.date <= p.period_end
     AND s.asset_class IN ('stock', 'etf') AND s.close IS NOT NULL
    WHERE p.excluded_reason IS NULL
),
month_ends AS (
    SELECT ticker, fiscal_year, symbol, date_trunc('month', date) AS month,
           max(date) AS day, arg_max(close, date) AS close
    FROM cut_prices GROUP BY ALL
),
paired AS (
    SELECT s.ticker, s.fiscal_year, s.month, s.day, s.close AS stock, m.close AS market
    FROM month_ends s
    JOIN month_ends m ON m.ticker = s.ticker AND m.fiscal_year = s.fiscal_year
     AND m.month = s.month AND m.symbol = 'SPY'
    WHERE s.symbol = s.ticker AND s.ticker <> 'SPY'
),
returns AS (
    SELECT ticker, fiscal_year, month, day,
           stock / lag(stock) OVER w - 1  AS stock_return,
           market / lag(market) OVER w - 1 AS market_return,
           lag(month) OVER w = month - INTERVAL 1 MONTH AS consecutive
    FROM paired
    WINDOW w AS (PARTITION BY ticker, fiscal_year ORDER BY month)
),
last_returns AS (
    SELECT * FROM returns WHERE consecutive
    QUALIFY row_number() OVER (PARTITION BY ticker, fiscal_year ORDER BY month DESC) <= 60
),
betas AS (
    SELECT ticker, fiscal_year,
           count(*)                                                AS beta_months,
           strftime(min(month), '%Y-%m')                           AS beta_first_month,
           strftime(max(month), '%Y-%m')                           AS beta_last_month,
           max(day)                                                AS beta_last_close,
           covar_samp(stock_return, market_return)                 AS covariance,
           var_samp(market_return)                                 AS variance
    FROM last_returns GROUP BY ticker, fiscal_year
),
-- The last close of the stock on or before the period end, and the cover-page
-- count of the latest filing filed on or before it.
closes AS (
    SELECT p.ticker, p.fiscal_year, s.date AS close_date, s.close
    FROM prior p
    ASOF JOIN (SELECT symbol, date, close FROM {{ ref('stg_prices') }}
               WHERE asset_class = 'stock' AND close IS NOT NULL) s
      ON s.symbol = p.ticker AND p.period_end >= s.date
),
cover AS (
    SELECT * FROM {{ ref('stg_cover_shares') }}
    QUALIFY row_number() OVER (PARTITION BY ticker, filed ORDER BY as_of DESC, accession DESC) = 1
),
shares AS (
    SELECT p.ticker, p.fiscal_year, s.shares, s.as_of AS shares_as_of, s.filed AS shares_filed,
           s.accession AS shares_accession
    FROM prior p
    ASOF JOIN cover s ON s.ticker = p.ticker AND p.period_end >= s.filed
),
inputs AS (
    SELECT
        p.*,
        r.risk_free, r.risk_free_date,
        b.beta_months, b.beta_first_month, b.beta_last_month, b.beta_last_close,
        CASE WHEN b.beta_months = 60 AND b.variance > 0 THEN b.covariance / b.variance END
                                                                    AS beta_regression,
        cl.close_date, cl.close,
        sh.shares, sh.shares_as_of, sh.shares_filed, sh.shares_accession,
        coalesce((SELECT product(sp.ratio) FROM {{ source('raw', 'stock_splits') }} sp
                  WHERE sp.symbol = p.ticker AND sp.date > sh.shares_as_of), 1.0) AS split_factor,
        CASE WHEN p.income_tax IS NOT NULL AND p.pretax_income > 0
             THEN p.income_tax / p.pretax_income END                AS effective_tax_rate
    FROM prior p
    LEFT JOIN rates r USING (ticker, fiscal_year)
    LEFT JOIN betas b USING (ticker, fiscal_year)
    LEFT JOIN closes cl USING (ticker, fiscal_year)
    LEFT JOIN shares sh USING (ticker, fiscal_year)
),
capital AS (
    SELECT
        *,
        CASE WHEN effective_tax_rate IS NOT NULL AND operating_income IS NOT NULL
             THEN operating_income * (1 - effective_tax_rate) END   AS nopat,
        (invested_capital + invested_capital_prev) / 2              AS average_invested_capital,
        -- The DCF's defaults at this year end, each within its slider's range.
        CASE WHEN beta_regression IS NULL THEN CAST(1 AS DOUBLE)
             ELSE least(greatest(beta_regression, 0.0), 2.5) END    AS beta,
        CASE WHEN beta_regression IS NULL THEN 'fallback' ELSE 'regression' END AS beta_source,
        CAST(0.05 AS DOUBLE)                                        AS equity_risk_premium,
        CASE WHEN effective_tax_rate IS NULL THEN CAST(0.21 AS DOUBLE)
             ELSE least(greatest(effective_tax_rate, 0.0), 0.40) END AS tax_rate,
        CASE WHEN total_debt_prev IS NULL THEN total_debt
             ELSE (total_debt + total_debt_prev) / 2 END            AS average_debt,
        CASE WHEN close IS NOT NULL AND shares IS NOT NULL
             THEN close * shares * split_factor END                 AS market_equity
    FROM inputs
),
costs AS (
    SELECT
        *,
        CASE WHEN interest_expense IS NULL OR (total_debt IS NOT NULL AND average_debt <= 0)
             THEN 'treasury_plus_spread'
             WHEN total_debt IS NOT NULL THEN 'interest_over_average_debt' END
                                                                    AS cost_of_debt_source,
        CASE WHEN market_equity IS NOT NULL THEN 'market'
             WHEN equity > 0 THEN 'book' END                        AS equity_basis
    FROM capital
),
priced AS (
    SELECT
        *,
        risk_free + beta * equity_risk_premium                      AS cost_of_equity,
        CASE cost_of_debt_source
             WHEN 'treasury_plus_spread' THEN least(greatest(risk_free + 0.015, 0.0), 0.15)
             WHEN 'interest_over_average_debt'
                  THEN least(greatest(interest_expense / average_debt, 0.0), 0.15) END
                                                                    AS cost_of_debt,
        CASE WHEN total_debt IS NOT NULL AND equity_basis IS NOT NULL
             THEN least(greatest(total_debt / (total_debt + CASE equity_basis WHEN 'market'
                        THEN market_equity ELSE equity END), 0.0), 0.90) END AS debt_weight,
        CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
             WHEN operating_income IS NULL THEN 'no operating income tagged in FY' || fiscal_year
             WHEN income_tax IS NULL OR pretax_income IS NULL
                  THEN 'no income tax or income before tax tagged in FY' || fiscal_year
             WHEN pretax_income <= 0
                  THEN 'no pre-tax profit in FY' || fiscal_year
                       || ', so the effective tax rate behind NOPAT means nothing'
             WHEN invested_capital IS NULL
                  THEN 'equity, debt or cash not tagged at the end of FY' || fiscal_year
             WHEN invested_capital_prev IS NULL
                  THEN 'no invested capital at the end of FY' || (fiscal_year - 1)
                       || ' to average with'
             WHEN (invested_capital + invested_capital_prev) / 2 <= 0
                  THEN 'average invested capital is not positive in FY' || fiscal_year
                       || ' (cash above equity plus debt, or negative equity), so a return on it '
                       || 'means nothing'
        END                                                         AS roic_reason,
        CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
             WHEN risk_free IS NULL
                  THEN 'no 10-year Treasury yield stored on or before ' || period_end
             WHEN total_debt IS NULL
                  THEN 'no long-term or short-term debt tagged at the end of FY' || fiscal_year
             WHEN market_equity IS NULL AND NOT coalesce(equity > 0, false)
                  THEN 'no close and cover-page count stored by ' || period_end
                       || ', and book equity is not positive, so there is no debt weight'
        END                                                         AS wacc_reason
    FROM costs
),
measured AS (
    SELECT
        *,
        CASE WHEN roic_reason IS NULL THEN nopat / average_invested_capital END AS roic,
        CASE WHEN wacc_reason IS NULL
             THEN (1 - debt_weight) * cost_of_equity
                  + debt_weight * cost_of_debt * (1 - tax_rate) END AS wacc
    FROM priced
)
SELECT
    ticker, fiscal_year, period_end, sic,
    operating_income, income_tax, pretax_income, effective_tax_rate, nopat,
    equity, long_term_debt, short_term_debt, cash, total_debt,
    invested_capital, invested_capital_prev, average_invested_capital,
    roic, roic_reason,
    risk_free, risk_free_date,
    beta, beta_source, beta_regression, beta_months, beta_first_month, beta_last_month,
    beta_last_close,
    equity_risk_premium, cost_of_equity,
    interest_expense, average_debt, cost_of_debt, cost_of_debt_source, tax_rate,
    cost_of_debt * (1 - tax_rate)                                   AS after_tax_cost_of_debt,
    close, close_date, shares, shares_as_of, shares_filed, shares_accession, split_factor,
    market_equity, equity_basis, debt_weight,
    wacc, wacc_reason,
    roic - wacc                                                     AS spread,
    (roic - wacc) * average_invested_capital                        AS economic_profit,
    coalesce(roic_reason, wacc_reason)                              AS economic_profit_reason,
    excluded_reason
FROM measured
ORDER BY ticker, fiscal_year
