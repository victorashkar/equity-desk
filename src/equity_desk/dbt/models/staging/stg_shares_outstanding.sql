-- Latest cover-page share count per company: the company facts' own count,
-- or for a company with more than one class of common stock the sum of its
-- classes on the stated basis (share_classes.py; the classes are in
-- raw.cover_shares under the same accession).
select
    ticker,
    cast(as_of as date)   as as_of,
    shares,
    accession,
    form,
    classes,
    basis
from {{ source('raw', 'shares_outstanding') }}
