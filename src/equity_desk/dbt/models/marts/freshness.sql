-- Age in days of every source table, from the retrieval date of its newest row.
-- as_of is a dbt variable (default current_date); the Python build passes the
-- date it is told, so tests on the committed extract do not depend on the clock.
with source_tables as (
    select 'raw.xbrl_facts' as table_name, count(*) as row_count, max(retrieved_at) as retrieved_at
    from {{ source('raw', 'xbrl_facts') }}
    union all select 'raw.companies', count(*), max(retrieved_at) from {{ source('raw', 'companies') }}
    union all select 'raw.prices', count(*), max(retrieved_at) from {{ source('raw', 'prices') }}
    union all select 'raw.treasury_yields', count(*), max(retrieved_at) from {{ source('raw', 'treasury_yields') }}
    union all select 'raw.filing_passages', count(*), max(retrieved_at) from {{ source('raw', 'filing_passages') }}
)
select
    table_name,
    row_count,
    retrieved_at,
    date_diff('day', cast(substr(retrieved_at, 1, 10) as date), {{ var('as_of') }}) as age_days
from source_tables
