-- Every cover-page share count (dei:EntityCommonStockSharesOutstanding) of a
-- 10-K or 10-Q, with the date it is given for and the date it was filed.
--
-- A single-class company files one count; raw.cover_shares holds it as one
-- row with no class and factor 1. A company with two or more classes files
-- one count per class (share_classes.py); each class is a row with the factor
-- that puts it on the company's stated basis (1 for classes with equal rights,
-- 1,500 for a Berkshire class A share in class B shares, Visa's tagged
-- conversion rate into class A, 0 for a class with no economic claim). The
-- count is the sum of shares x factor over the filing's classes, rounded to
-- a whole share, on the latest date they are given for. A filing with a class that has no factor
-- gives no count (missing, never guessed).
select
    ticker,
    cast(max(as_of) as date)                              as as_of,
    case when count(*) = count(factor) then round(sum(shares * factor)) end as shares,
    accession,
    form,
    cast(filed as date)                                   as filed,
    count(share_class)                                    as classes,
    any_value(basis)                                      as basis
from {{ source('raw', 'cover_shares') }}
group by ticker, accession, form, filed, case when share_class is null then as_of end
having count(*) = count(factor)
