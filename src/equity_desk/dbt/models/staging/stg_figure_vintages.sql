-- Every value a figure that a multiple reads has had, and the filing date it
-- became public (known_from). Written by equity_desk.point_in_time: the
-- normalisers rerun on the facts filed on or before each 10-K and 10-Q date.
-- basis 'quarter': a fiscal quarter's flow or quarter-end balance; basis
-- 'year': a fiscal year's flow or year-end balance.
select
    ticker,
    basis,
    concept,
    cast(fiscal_year as integer)      as fiscal_year,
    cast(fiscal_quarter as integer)   as fiscal_quarter,
    cast(period_start as date)        as period_start,
    cast(period_end as date)          as period_end,
    value,
    tag,
    accession,
    form,
    cast(filed as date)               as filed,
    cast(known_from as date)          as known_from,
    derived
from {{ source('normalised', 'figure_vintages') }}
