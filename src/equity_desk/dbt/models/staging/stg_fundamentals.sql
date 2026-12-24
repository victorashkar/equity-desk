-- One value per company, concept and fiscal year, typed.
select
    ticker,
    concept,
    cast(fiscal_year as integer)   as fiscal_year,
    cast(period_end as date)       as period_end,
    value,
    unit,
    tag,
    accession,
    cast(filed as date)            as filed,
    derived
from {{ source('normalised', 'fundamentals') }}
