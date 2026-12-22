-- Daily prices, one row per symbol and trading day.
select
    symbol,
    asset_class,
    date,
    open,
    high,
    low,
    close,
    volume
from {{ source('raw', 'prices') }}
