-- The regressions behind the warranted multiples, one row per basis, multiple
-- and model, all on the included rows of warranted_sample.
--
-- One explanatory figure: DuckDB's own regr_* aggregates. With
--   Sxx = regr_sxx, Syy = regr_syy, Sxy = regr_sxy, n = regr_count
--   slope = Sxy / Sxx,  intercept = mean(y) - slope x mean(x)
--   s^2   = (Syy - slope x Sxy) / (n - 2)       the residual variance
--   se(slope) = sqrt(s^2 / Sxx),  se(intercept) = sqrt(s^2 x (1/n + mean(x)^2 / Sxx))
-- Two explanatory figures: numpy least squares, computed by
-- multiples.write_two_variable_fits from the same rows after warranted_sample
-- is built and before this model runs, and read here from
-- staging.two_variable_fits. warranted_multiples uses the two-variable row.
-- residual_se is the standard error of the regression, s: the typical distance
-- of a company from the line, in turns of the multiple.
WITH pairs AS (
    SELECT basis, multiple, input_1_name AS name, actual_multiple AS y, input_1 AS x
    FROM {{ ref('warranted_sample') }} WHERE included
    UNION ALL
    SELECT basis, multiple, input_2_name, actual_multiple, input_2
    FROM {{ ref('warranted_sample') }} WHERE included
),
sums AS (
    SELECT basis, multiple, name,
           regr_count(y, x) AS n, regr_slope(y, x) AS slope, regr_intercept(y, x) AS intercept,
           regr_r2(y, x) AS r_squared, regr_sxx(y, x) AS sxx, regr_syy(y, x) AS syy,
           regr_sxy(y, x) AS sxy, regr_avgx(y, x) AS mean_x,
           min(x) AS x_min, max(x) AS x_max
    FROM pairs GROUP BY basis, multiple, name
),
one AS (
    SELECT *, sqrt(greatest(syy - slope * sxy, 0) / (n - 2)) AS s
    FROM sums WHERE n > 2 AND sxx > 0
)
SELECT basis, multiple, name AS model, 'duckdb' AS engine, CAST(n AS integer) AS n, r_squared,
       s AS residual_se, intercept, s * sqrt(1.0 / n + mean_x * mean_x / sxx) AS intercept_se,
       name AS input_1_name, slope AS slope_1, s / sqrt(sxx) AS slope_1_se,
       CAST(NULL AS varchar) AS input_2_name, CAST(NULL AS double) AS slope_2,
       CAST(NULL AS double) AS slope_2_se, x_min AS input_1_min, x_max AS input_1_max,
       mean_x AS input_1_mean
FROM one
UNION ALL
SELECT basis, multiple, input_1_name || ' + ' || input_2_name, 'numpy', n, r_squared,
       residual_se, intercept, intercept_se, input_1_name, slope_1, slope_1_se,
       input_2_name, slope_2, slope_2_se, input_1_min, input_1_max, input_1_mean
FROM {{ source('normalised', 'two_variable_fits') }}
ORDER BY basis, multiple, engine, model
