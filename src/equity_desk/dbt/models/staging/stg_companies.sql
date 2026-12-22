-- One row per company in the universe.
select
    ticker,
    cast(cik as bigint)     as cik,
    name,
    sic,
    sic_description,
    fiscal_year_end,
    source_url,
    retrieved_at
from {{ source('raw', 'companies') }}
