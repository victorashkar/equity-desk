-- One value per company, concept and fiscal quarter, typed. Written by
-- equity_desk.quarterly: 10-Q quarters, the fourth quarter derived as the
-- fiscal year minus the first three (derived = true, formula with accessions).
select
    ticker,
    concept,
    cast(fiscal_year as integer)      as fiscal_year,
    cast(fiscal_quarter as integer)   as fiscal_quarter,
    cast(period_start as date)        as period_start,
    cast(period_end as date)          as period_end,
    value,
    unit,
    tag,
    accession,
    form,
    derived,
    formula
from {{ source('normalised', 'quarterly_fundamentals') }}
