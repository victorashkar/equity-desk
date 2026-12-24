-- How each reported figure changed between the first 10-K that filed it and
-- the latest one: one row per company, concept and fiscal year whose value
-- comes from a reported tag (derived figures have no filing history).
--
-- raw.xbrl_facts keeps every annual-report fact, including those a later 10-K
-- superseded; staging.fundamentals holds the value the app uses (the latest
-- filing wins). The first value is the earliest filing's under the same tag,
-- so a tag switch is not counted as a revision.
--
-- revision_kind
--   unchanged    latest value = first value
--   stock_split  a per-share or share-count line moved by a split ratio:
--                diluted shares x r, or diluted EPS / r, where r is
--                  1. the product of the splits the price split checks found
--                     (raw.stock_splits) dated after the first filing and on or
--                     before the latest one, within 1%; or
--                  2. a whole number from 2 to 50, or 1 over one (a reverse
--                     split), within 1%. Scale errors (x 1,000 or / 1,000,000)
--                     fall outside 2 to 50 and stay 'other'; or
--                  3. for EPS only, the split ratio found on the same year's
--                     diluted share count, when EPS / r is within the rounding
--                     of two figures printed to the cent (0.5 cent on each,
--                     so 0.005 x (1/r + 1)). NVIDIA's FY2023 EPS went from
--                     $1.74 to $0.17 in the 10-for-1 split: 1.74 / 10 = 0.174
--                     prints as 0.17.
--   other        every other change: restatements, reclassifications,
--                corrected errors and changes of scale.
with chosen as (
    select ticker, concept, fiscal_year, tag, unit,
           value as latest_value, accession as latest_accession, filed as latest_filed
    from {{ source('normalised', 'fundamentals') }}
    where not derived
),

reported as (
    select ticker, concept, fiscal_year, tag,
           arg_min(value, (filed, accession)) as first_value,
           arg_min(accession, (filed, accession)) as first_accession,
           min(filed) as first_filed,
           count(distinct accession) as filings
    from {{ source('raw', 'xbrl_facts') }}
    group by ticker, concept, fiscal_year, tag
),

figures as (
    select c.ticker, c.concept, c.fiscal_year, c.tag, c.unit,
           r.first_value, r.first_accession, r.first_filed,
           c.latest_value, c.latest_accession, c.latest_filed, r.filings,
           c.latest_value - r.first_value as change_amount,
           case when r.first_value <> 0
                then (c.latest_value - r.first_value) / abs(r.first_value) end as change_pct,
           -- r as defined above: shares latest / first, EPS first / latest
           case when c.latest_value = r.first_value then null
                when c.concept = 'shares_diluted' and r.first_value <> 0
                     and c.latest_value / r.first_value > 0
                then c.latest_value / r.first_value
                when c.concept = 'eps_diluted' and c.latest_value <> 0
                     and r.first_value / c.latest_value > 0
                then r.first_value / c.latest_value end as share_ratio
    from chosen c
    join reported r using (ticker, concept, fiscal_year, tag)
),

price_splits as (
    select f.ticker, f.concept, f.fiscal_year, product(s.ratio) as known_ratio
    from figures f
    join {{ source('raw', 'stock_splits') }} s
      on s.symbol = f.ticker
     and s.date > cast(f.first_filed as date)
     and s.date <= cast(f.latest_filed as date)
    where f.share_ratio is not null
    group by f.ticker, f.concept, f.fiscal_year
),

ratio_checks as (
    select f.*, p.known_ratio,
           case when f.share_ratio >= 1 then round(f.share_ratio)
                when f.share_ratio > 0 then 1 / round(1 / f.share_ratio) end as whole_ratio
    from figures f
    left join price_splits p using (ticker, concept, fiscal_year)
),

own_ratio as (
    select *,
           case when known_ratio is not null and abs(share_ratio / known_ratio - 1) <= 0.01
                  then known_ratio
                when greatest(whole_ratio, 1 / whole_ratio) between 2 and 50
                     and abs(share_ratio / whole_ratio - 1) <= 0.01
                  then whole_ratio end as split_ratio,
           case when known_ratio is not null and abs(share_ratio / known_ratio - 1) <= 0.01
                  then 'price split check'
                when greatest(whole_ratio, 1 / whole_ratio) between 2 and 50
                     and abs(share_ratio / whole_ratio - 1) <= 0.01
                  then 'whole-number ratio' end as split_basis
    from ratio_checks
),

share_count_splits as (
    select ticker, fiscal_year, split_ratio as share_split_ratio
    from own_ratio
    where concept = 'shares_diluted' and split_ratio is not null
),

classified as (
    select o.*,
           case when o.split_ratio is null and o.concept = 'eps_diluted'
                     and abs(o.first_value / s.share_split_ratio - o.latest_value)
                         <= 0.005 * (1 / s.share_split_ratio + 1) + 1e-9
                then s.share_split_ratio end as eps_from_shares
    from own_ratio o
    left join share_count_splits s using (ticker, fiscal_year)
)

select
    ticker,
    concept,
    fiscal_year,
    tag,
    unit,
    first_value,
    first_accession,
    first_filed,
    latest_value,
    latest_accession,
    latest_filed,
    filings,
    change_amount,
    change_pct,
    latest_value <> first_value as revised,
    case when latest_value = first_value then 'unchanged'
         when coalesce(split_ratio, eps_from_shares) is not null then 'stock_split'
         else 'other' end as revision_kind,
    coalesce(split_ratio, eps_from_shares) as split_ratio,
    case when split_ratio is not null then split_basis
         when eps_from_shares is not null then 'same year''s share count' end as split_basis
from classified
