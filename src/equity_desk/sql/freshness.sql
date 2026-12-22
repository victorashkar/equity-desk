-- Age in days of every source table, from the retrieval date of its newest row.
CREATE OR REPLACE TABLE mart.freshness AS
SELECT 'raw.xbrl_facts' AS table_name, count(*) AS row_count, max(retrieved_at) AS retrieved_at
FROM raw.xbrl_facts
UNION ALL SELECT 'raw.companies', count(*), max(retrieved_at) FROM raw.companies
UNION ALL SELECT 'raw.prices', count(*), max(retrieved_at) FROM raw.prices
UNION ALL SELECT 'raw.treasury_yields', count(*), max(retrieved_at) FROM raw.treasury_yields;
CREATE OR REPLACE TABLE mart.freshness AS
SELECT *, date_diff('day', CAST(substr(retrieved_at, 1, 10) AS DATE), $as_of) AS age_days
FROM mart.freshness;
