"""How much of a country's revenue change is the exchange rate.

The rates are the Treasury Reporting Rates of Exchange (U.S. Treasury Fiscal
Data API, v1/accounting/od/rates_of_exchange, no key): one rate per currency
at each calendar quarter end, in units of foreign currency per US dollar, the
rates US government agencies use to report foreign balances. The revenue is
the geography split already read from each 10-K (segments.py).

The rule, in order (the arithmetic is SQL, in the dbt models named here):

1. Currency (data/reference/country_currencies.csv, written by hand). A part
   is matched by its XBRL member, never by its printed label: AMD's FY2024
   10-K prints "Japan" beside its Europe member. A member that is one country
   with one currency has that currency for the dates given. A row with a
   ticker is for that company only and wins over the general row: Apple tags
   its China line country:CN, but its note says China includes Hong Kong and
   Taiwan, so the line has three currencies and is not split.
2. Rates (stg_exchange_rates). Treasury names a currency in more than one way
   over the years (Mexico's Peso and New Peso);
   data/reference/treasury_rate_names.csv lists the names that are read.
   Euro countries all read the Euro Zone row, since the rows of the single
   countries stop in some quarters.
3. Amended rates. Treasury amends a quarter's rate when a currency moves 10%
   or more; the amendment is a second row with the same record_date and a
   later effective_date. A rate counts from its effective_date until the next
   one, so an amendment never changes the rate of the quarter end it amends
   (it was not in force that day) and is read only for a date on or after it
   takes effect.
4. Fiscal year average (mart.fiscal_year_rates). The five quarter ends that
   bound a fiscal year's four quarters: the day before it starts, the ends of
   its quarters (the dates of the 10-Qs where all are stored, from fiscal
   2021 on; before that month ends for a year of whole months, else 13-week
   steps back from the year end) and its last day. Each reads the latest rate
   on or before it; the average gives the first and last half weight:
   (r0 / 2 + r1 + r2 + r3 + r4 / 2) / 4. A 52 or 53 week year that ends a few
   days before a calendar quarter end so reads the rate of the quarter before.
5. Split (mart.currency_effects), for a part with revenue in two years running:
     local revenue    = dollar revenue x the year's average rate
     local effect     = (local revenue now - local revenue before)
                        / the earlier year's average rate
     currency effect  = change in dollar revenue - local effect
   The two add up to the change by construction.
6. A change of currency. A year has one currency only if the country used it
   from the year's first day to its last, and a change is split only when both
   years have the same one. Croatia took the euro on 2023-01-01: fiscal 2022
   to 2023 is not split, 2023 to 2024 is, in euros.
7. Everything else reads "not available" with a reason (REASONS), never a
   guessed currency: the United States, regions, a line with more than one
   currency, a country not in the map, eliminations.

This is arithmetic on published rates. It assumes every sale was made in the
country's currency, so it ignores hedges and sales priced in dollars, and it
is not the company's own constant-currency figure.

Run:  python -m equity_desk.fetch --exchange-rates   (cache first; --refresh)
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from . import config

API = ("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/"
       "rates_of_exchange")
FIELDS = ("record_date", "country", "currency", "exchange_rate", "effective_date", "src_line_nbr")
# The earliest quarter end a stored geography year needs is 2015-09-30 (a
# fiscal 2016 that started on 2015-12-27); one more quarter is kept.
FIRST_RECORD_DATE = "2015-06-30"
PAGE_SIZE = 10_000          # the API's largest page
FILE = "fx/rates_of_exchange.csv"
COUNTRY_FILE = config.ROOT / "data" / "reference" / "country_currencies.csv"
NAMES_FILE = config.ROOT / "data" / "reference" / "treasury_rate_names.csv"

# Why a part is not split, in the words the card prints.
REASONS = {
    "US dollars": "sales in US dollars have no exchange rate",
    "not one country": "a region, a group of countries or a business, not one country",
    "more than one currency": "the line covers more than one currency",
    "country not in the currency map": "the country has no entry in the currency map",
    "elimination or corporate item": "an elimination or corporate item, not sales in a country",
    "currency changed": "the country changed its currency between the two years",
    "no prior year": "no revenue for the same country a year earlier",
    "no exchange rate": "Treasury publishes no rate for one of the quarter ends",
}


def page_url(page: int) -> str:
    return (f"{API}?fields={','.join(FIELDS)}&filter=record_date:gte:{FIRST_RECORD_DATE}"
            f"&sort=record_date,country,currency,effective_date"
            f"&page[number]={page}&page[size]={PAGE_SIZE}")


def download(client, use_cache: bool = True) -> tuple[list[dict], str, str]:
    """(every row, the first page's URL, the oldest retrieval date) through
    `client`. Raises ValueError when the pages do not hold the number of rows
    the API says there are."""
    rows, page, pages, retrieved = [], 1, 1, []
    while page <= pages:
        got = client.get(page_url(page), use_cache)
        doc = json.loads(got.body)
        rows += [{k: r[k] for k in FIELDS} for r in doc["data"]]
        pages, total = int(doc["meta"]["total-pages"]), int(doc["meta"]["total-count"])
        retrieved.append(got.retrieved_at)
        page += 1
    if len(rows) != total or not rows:
        raise ValueError(f"rates_of_exchange: {len(rows)} rows read, the API lists {total}")
    return rows, page_url(1), min(retrieved)


def write(path: Path, rows: list[dict]) -> None:
    """The rows as published (every country, the rate as the text sent), in
    a fixed order so a fetch with nothing new leaves the file as it was."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["record_date"], r["country"], r["currency"],
                                                r["effective_date"], r["src_line_nbr"])))


def read(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


# ------------------------------------------------------------ the warehouse
EFFECT_COLUMNS = ("fiscal_year", "member", "label", "country", "currency", "currency_plural",
                  "note", "revenue", "accession", "prior_revenue", "prior_accession", "change",
                  "average_rate", "prior_average_rate", "currency_effect", "local_effect", "reason")


def effects(con, ticker: str) -> list[dict]:
    """mart.currency_effects rows of one company, by year and revenue."""
    rows = con.execute(
        f"SELECT {', '.join(EFFECT_COLUMNS)} FROM mart.currency_effects WHERE ticker = ? "
        "ORDER BY fiscal_year, revenue DESC, member", [ticker]).fetchall()
    return [dict(zip(EFFECT_COLUMNS, r)) for r in rows]


def year_rates(con, ticker: str) -> dict[tuple[int, str], list[dict]]:
    """{(fiscal year, currency): its five quarter ends with the rate read}."""
    out: dict[tuple[int, str], list[dict]] = {}
    for fy, cur, day, rate, effective in con.execute(
            "SELECT fiscal_year, currency, CAST(quarter_end AS VARCHAR), rate, "
            "CAST(effective_date AS VARCHAR) FROM mart.fiscal_year_rates WHERE ticker = ? "
            "ORDER BY fiscal_year, currency, bound", [ticker]).fetchall():
        out.setdefault((fy, cur), []).append(
            {"quarter_end": day, "rate": rate, "effective_date": effective})
    return out
