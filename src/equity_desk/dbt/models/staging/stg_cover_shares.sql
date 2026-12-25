-- Every cover-page share count (dei:EntityCommonStockSharesOutstanding) of a
-- 10-K or 10-Q, with the date it is given for and the date it was filed.
select
    ticker,
    cast(as_of as date)   as as_of,
    shares,
    accession,
    form,
    cast(filed as date)   as filed
from {{ source('raw', 'cover_shares') }}
