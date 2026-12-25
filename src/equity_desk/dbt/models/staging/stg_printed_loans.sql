-- Loans per company and fiscal year read from the consolidated balance sheet
-- of the annual report exhibit (Exhibit 13) of the latest 10-K
-- (average_balances.py, rules B1 to B3): a reported figure, read from the
-- printed statement because the filer tags its loans only by portfolio.
-- fundamentals_wide uses it only where the company facts hold no loans value.
select
    ticker,
    fiscal_year,
    value                       as loans,
    'read from the Exhibit 13 balance sheet' as source_kind,
    accession,
    exhibit,
    report_date,
    url,
    section_label,
    passage_id,
    line,
    retrieved_at
from {{ source('raw', 'printed_loans') }}
