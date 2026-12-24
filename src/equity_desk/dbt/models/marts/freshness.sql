-- Age in days of every source table, from the retrieval date of its oldest row:
-- a table is only as fresh as its oldest source file (the price files of the
-- committed extract were retrieved on two days, the five fixture companies'
-- and the funds' first).
-- as_of is a dbt variable (default current_date); the Python build passes the
-- date it is told, so tests on the committed extract do not depend on the clock.
with source_tables as (
    select 'raw.xbrl_facts' as table_name, count(*) as row_count, min(retrieved_at) as retrieved_at
    from {{ source('raw', 'xbrl_facts') }}
    union all select 'raw.companies', count(*), min(retrieved_at) from {{ source('raw', 'companies') }}
    union all select 'raw.prices', count(*), min(retrieved_at) from {{ source('raw', 'prices') }}
    union all select 'raw.treasury_yields', count(*), min(retrieved_at) from {{ source('raw', 'treasury_yields') }}
    union all select 'raw.filing_passages', count(*), min(retrieved_at) from {{ source('raw', 'filing_passages') }}
)
select
    table_name,
    row_count,
    retrieved_at,
    date_diff('day', cast(substr(retrieved_at, 1, 10) as date), {{ var('as_of') }}) as age_days
from source_tables
