-- Latest cover-page share count per company.
select
    ticker,
    cast(as_of as date)   as as_of,
    shares,
    accession,
    form
from {{ source('raw', 'shares_outstanding') }}
