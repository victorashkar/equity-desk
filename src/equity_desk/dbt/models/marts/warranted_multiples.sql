-- Each company's warranted multiple: what the cross-section pays for its
-- return on capital, growth and payout, against what it trades at.
--
--   fitted_multiple = intercept + slope_1 x input_1 + slope_2 x input_2
--   residual        = actual_multiple - fitted_multiple   (above 0: it trades
--                     on more than the regression gives its figures)
-- with the two-variable row of warranted_fits. The value per share at the
-- fitted multiple goes through the bridge of bridge.py:
--   EV/EBIT:  fitted x operating income = enterprise value;
--             less net claims (debt + preferred stock + noncontrolling
--             interests - cash - short-term investments) = equity value;
--             / cover-page shares on the close's split basis
--   P/E, fy:  fitted x diluted EPS on the close's split basis
--   P/E, ttm: fitted x TTM net income / shares
-- A company left out of the fit keeps its actual multiple and the reason, and
-- has no fitted multiple. A fitted multiple at or below zero is kept but gives
-- no value (value_reason).
WITH fitted AS (
    SELECT s.*, f.n, f.r_squared, f.residual_se,
           CASE WHEN s.included
                THEN f.intercept + f.slope_1 * s.input_1 + f.slope_2 * s.input_2 END AS fitted_multiple
    FROM {{ ref('warranted_sample') }} s
    LEFT JOIN {{ ref('warranted_fits') }} f
      ON f.basis = s.basis AND f.multiple = s.multiple AND f.engine = 'numpy'
),
bridged AS (
    SELECT *,
           CASE WHEN multiple = 'ev_ebit' AND fitted_multiple > 0
                THEN fitted_multiple * company_figure END                           AS warranted_ev,
           CASE WHEN multiple = 'ev_ebit' AND fitted_multiple > 0
                THEN fitted_multiple * company_figure - net_claims
                WHEN basis = 'ttm' AND fitted_multiple > 0
                THEN fitted_multiple * company_figure END                           AS warranted_equity
    FROM fitted
)
SELECT
    ticker, basis, multiple, fiscal_year, period_end, price, price_date,
    input_1_name, input_1, input_2_name, input_2,
    included, excluded_reason, fence_low, fence_high,
    n, r_squared, residual_se,
    actual_multiple, fitted_multiple, actual_multiple - fitted_multiple AS residual,
    company_figure, net_claims, shares, warranted_ev, warranted_equity,
    CASE WHEN multiple = 'pe' AND basis = 'fy' AND fitted_multiple > 0 THEN fitted_multiple * company_figure
         ELSE warranted_equity / shares END                                         AS value_per_share,
    CASE WHEN excluded_reason IS NOT NULL THEN excluded_reason
         WHEN fitted_multiple IS NULL THEN 'too few companies to fit'
         WHEN fitted_multiple <= 0 THEN 'warranted multiple not positive' END       AS value_reason
FROM bridged
ORDER BY ticker, basis, multiple
