"""Interest rates, growth, inflation and exchange rates of the US and the nine
other G10 currencies, each value with the date it became known.

Sources: the FRED API of the Federal Reserve Bank of St. Louis (a free key,
read from FRED_API_KEY and nowhere else) and the OECD's own data API (no key)
where FRED's copy of an OECD series has stopped. Which series is which
currency's which figure is a written table, data/reference/macro_series.csv;
the concepts, with the publication lag and the oldest age still shown, are in
data/reference/macro_concepts.csv.

The rules, in order (the arithmetic is SQL, in the dbt models named here):

1. Series (raw.macro_series). One series per currency and concept, or two that
   follow each other: `used_from` and `used_to` say which observation periods
   each serves, and `note` why. No series is ever spliced by level: every one
   is a rate or a growth rate, or growth is worked out within one series.
2. One basis (stg_macro_values). The H.10 rates quoted as foreign currency per
   dollar are turned over (1 / rate), so every rate is US dollars per unit.
   Growth worked out from an index or a GDP level divides two values known on
   the same day, both from the same vintage.
3. Known on (stg_macro_observations). FRED keeps every value a series has had
   with the dates it was FRED's current one (its vintages). A value is known
   from the first of them, and stops being used when the next replaces it.
   A stated lag after the end of the period is used instead where there is no
   vintage to go by: an OECD value, a period that ended before FRED's first
   vintage of the series, and a market rate FRED added more than
   `late_copy_days` late because its copy had paused (a monthly average of
   market rates was no secret meanwhile; GDP and inflation get no such
   allowance, since a late copy may hold a revised figure). The lag never
   gives a date later than FRED's own, or than our download.
   No value is known before its period has ended.
4. Month (mart.macro_monthly). For each month end, the newest period known that
   day with the value in force that day. Older than `max_age_months`, it
   reads not available, with the reason; it is never carried further.
5. No 2-year rates: FRED has a current 2-year government yield for the United
   States only, so countries are compared at 3 months and 10 years.

Run:  python -m equity_desk.fetch --macro   (cache first; --refresh)
"""

from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass
from pathlib import Path

from . import config
from .ingest import PoliteClient

KEY_VARIABLE = "FRED_API_KEY"
FRED = "https://api.stlouisfed.org/fred/"
OECD = "https://sdmx.oecd.org/public/rest/data/"
# FRED allows 120 requests a minute for a key; the fetch stays under it.
FRED_PER_SECOND = 1.8
# The notice FRED's API terms ask an application to show.
FRED_NOTICE = ("This product uses the FRED® API but is not endorsed or certified by the "
               "Federal Reserve Bank of St. Louis.")
SKIPPED = (f"FRED skipped: {KEY_VARIABLE} is not set, so the FRED files already in the extract "
           "are kept as they are (a free key: https://fred.stlouisfed.org/docs/api/api_key.html)")

SERIES_FILE = config.ROOT / "data" / "reference" / "macro_series.csv"
CONCEPTS_FILE = config.ROOT / "data" / "reference" / "macro_concepts.csv"
# The factors and rules of the currency scores (currencies.py).
FACTORS_FILE = config.ROOT / "data" / "reference" / "currency_factors.csv"
RULES_FILE = config.ROOT / "data" / "reference" / "currency_score_rules.csv"
PREFIX = "macro/"
META_FILE = "macro/fred_series.json"     # title, units, first vintage of each FRED series
OECD_FILE = "macro/oecd.csv"

# First observation kept. The mart starts in January 2015; a yearly growth rate
# of late 2014 needs the index a year before it.
FIRST_PERIOD = {"D": "2014-12-01", "M": "2013-10-01", "Q": "2013-10-01"}
# Vintages are asked for from here on, before the end of the first period kept.
FIRST_VINTAGE = "2013-01-01"
FRED_COLUMNS = ("date", "value", "realtime_start", "realtime_end")
OECD_COLUMNS = ("series_id", "date", "value")

# The order currencies are shown in, and the country or area of each.
CURRENCIES = {"USD": "United States", "EUR": "Euro area", "JPY": "Japan",
              "GBP": "United Kingdom", "CAD": "Canada", "AUD": "Australia",
              "NZD": "New Zealand", "CHF": "Switzerland", "SEK": "Sweden", "NOK": "Norway"}

# The OECD requests: every series of the written table that one dataflow holds
# comes in one answer (the OECD limits downloads per hour).
OECD_FLOWS = {
    "DF_FINMARK": ("OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0", ".PA....."),
    "DF_PRICES_ALL": ("OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0", ""),
    "DF_PRICES_C2018_ALL": ("OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0", ""),
}


def read_table(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def series_table() -> list[dict]:
    return read_table(SERIES_FILE)


def fred_file(series_id: str) -> str:
    return f"{PREFIX}fred/{series_id}.csv"


# ------------------------------------------------------------ download
def fred_client(raw_dir: Path, session=None, **kw) -> PoliteClient | None:
    """The FRED client, or None without a key in the environment. The key goes
    to the client as a secret parameter: no address it returns, stores or
    prints holds it (ingest.PoliteClient)."""
    key = os.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        return None
    return PoliteClient(raw_dir / "fred", "equity-desk research script",
                        max_per_second=FRED_PER_SECOND, session=session,
                        secret_query={"api_key": key}, **kw)


def oecd_client(raw_dir: Path) -> PoliteClient:
    return PoliteClient(raw_dir / "other", "equity-desk research script", max_per_second=0.5)


def fred_url(path: str, **params) -> str:
    return FRED + path + "?" + "&".join(f"{k}={v}" for k, v in {**params, "file_type": "json"}.items())


def observations_url(series_id: str, frequency: str) -> str:
    return fred_url("series/observations", series_id=series_id,
                    observation_start=FIRST_PERIOD[frequency],
                    realtime_start=FIRST_VINTAGE, realtime_end="9999-12-31")


def download_fred(client: PoliteClient, series_id: str, frequency: str,
                  use_cache: bool = True) -> tuple[list[dict], dict, str]:
    """(every value of every period with the days it was FRED's current one,
    what FRED says about the series, retrieval date). A period FRED prints
    as '.' has no value and is left out."""
    about = client.get(fred_url("series", series_id=series_id), use_cache).json()["seriess"][0]
    first = client.get(fred_url("series/vintagedates", series_id=series_id, limit=1),
                       use_cache).json()["vintage_dates"][0]
    got = client.get(observations_url(series_id, frequency), use_cache)
    doc = got.json()
    if doc["count"] > len(doc["observations"]):
        raise ValueError(f"{series_id}: {len(doc['observations'])} rows read, FRED lists {doc['count']}")
    rows = [{k: o[k] for k in FRED_COLUMNS} for o in doc["observations"] if o["value"] != "."]
    rows.sort(key=lambda r: (r["date"], r["realtime_start"]))
    meta = {"title": about["title"], "units": about["units"], "frequency": about["frequency_short"],
            "seasonal_adjustment": about["seasonal_adjustment_short"],
            "last_observation": about["observation_end"], "last_updated": about["last_updated"],
            "first_vintage": first, "retrieved_at": got.retrieved_at}
    return rows, meta, got.retrieved_at


def oecd_urls(table: list[dict]) -> dict[str, str]:
    """{dataflow: the address of its series in the written table}. A series ID
    is the dataflow and the key of the series in it; the keys differ only
    in the area (and the measure), so one address asks for all of them."""
    out = {}
    for flow, (name, tail) in OECD_FLOWS.items():
        keys = [s["series_id"].split("/")[1].split(".") for s in table
                if s["provider"] == "OECD" and s["series_id"].split("/")[0] == flow]
        if keys:
            key = ".".join("+".join(sorted(set(part))) for part in zip(*keys))
            out[flow] = (f"{OECD}{name}/{key}{tail}?startPeriod=2014-01"
                         "&dimensionAtObservation=AllDimensions&format=csvfile")
    return out


def first_day(period: str) -> str:
    """'2026-11' or '2026-Q3' as the period's first day."""
    if "Q" in period:
        return f"{period[:4]}-{int(period[-1]) * 3 - 2:02d}-01"
    return f"{period}-01"


def oecd_rows(flow: str, body: str, wanted: set[str]) -> list[dict]:
    """The rows of the wanted series in one CSV answer, oldest first."""
    out = []
    for r in csv.DictReader(io.StringIO(body)):
        if flow == "DF_FINMARK":
            key = (r["REF_AREA"], r["FREQ"], r["MEASURE"])
        else:
            key = tuple(r[c] for c in ("REF_AREA", "FREQ", "METHODOLOGY", "MEASURE", "UNIT_MEASURE",
                                       "EXPENDITURE", "ADJUSTMENT", "TRANSFORMATION"))
        sid = f"{flow}/{'.'.join(key)}"
        if sid in wanted and r["OBS_VALUE"]:
            out.append({"series_id": sid, "date": first_day(r["TIME_PERIOD"]), "value": r["OBS_VALUE"]})
    return out


def write_rows(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------ the warehouse
def load(con, extract_dir: Path, manifest: dict) -> None:
    """raw.macro_series, raw.macro_concepts, raw.currency_factors and
    raw.currency_score_rules (the written tables),
    raw.macro_observations (every value as published) and raw.macro_sources
    (what FRED says about each series). A series without a file has no rows."""
    import pandas as pd
    table = series_table()
    con.register("macro_series_df", pd.DataFrame(table, dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.macro_series AS SELECT currency, concept, provider, "
                "series_id, frequency, unit, nullif(quote, '') AS quote, transform, "
                "CAST(coalesce(nullif(used_from, ''), '1900-01-01') AS DATE) AS used_from, "
                "CAST(coalesce(nullif(used_to, ''), '9999-12-31') AS DATE) AS used_to, source_title, "
                "CAST(last_observation AS DATE) AS last_observation, CAST(checked AS DATE) AS checked, "
                "nullif(note, '') AS note FROM macro_series_df")
    con.register("macro_concepts_df", pd.DataFrame(read_table(CONCEPTS_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.macro_concepts AS SELECT concept, label, unit, "
                "CAST(lag_days AS INTEGER) AS lag_days, "
                "CAST(nullif(late_copy_days, '') AS INTEGER) AS late_copy_days, "
                "CAST(nullif(max_age_months, '') AS INTEGER) AS max_age_months, "
                "CAST(nullif(max_age_months_quarterly, '') AS INTEGER) AS max_age_months_quarterly "
                "FROM macro_concepts_df")
    con.register("currency_factors_df", pd.DataFrame(read_table(FACTORS_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.currency_factors AS SELECT factor, "
                "CAST(position AS INTEGER) AS position, label, measure, unit, "
                "CAST(sign AS INTEGER) AS sign, sign_reason FROM currency_factors_df")
    con.register("currency_rules_df", pd.DataFrame(read_table(RULES_FILE), dtype=str))
    con.execute("CREATE OR REPLACE TABLE raw.currency_score_rules AS SELECT rule, "
                "CAST(value AS DOUBLE) AS value, reason FROM currency_rules_df")
    rows, sources = [], []
    meta = json.loads((extract_dir / META_FILE).read_text()) if META_FILE in manifest else {}
    for sid in dict.fromkeys(s["series_id"] for s in table if s["provider"] == "FRED"):
        info = manifest.get(fred_file(sid))
        if info is None:
            continue
        for r in read_table(extract_dir / fred_file(sid)):
            rows.append((sid, r["date"], r["value"], r["realtime_start"], r["realtime_end"]))
        m = meta[sid]
        sources.append((sid, m["title"], m["units"], m["first_vintage"], m["last_observation"],
                        info["url"], info["retrieved_at"]))
    info = manifest.get(OECD_FILE)
    if info is not None:
        last: dict[str, str] = {}
        for r in read_table(extract_dir / OECD_FILE):
            rows.append((r["series_id"], r["date"], r["value"], None, None))
            last[r["series_id"]] = max(last.get(r["series_id"], ""), r["date"])
        urls = oecd_urls(table)
        sources += [(sid, None, None, None, day, urls[sid.split("/")[0]], info["retrieved_at"])
                    for sid, day in last.items()]
    con.register("macro_obs_df", pd.DataFrame(rows, dtype=object, columns=[
        "series_id", "period_start", "value", "realtime_start", "realtime_end"]))
    con.execute("CREATE OR REPLACE TABLE raw.macro_observations AS SELECT "
                "CAST(series_id AS VARCHAR) AS series_id, CAST(period_start AS DATE) AS period_start, "
                "CAST(value AS DOUBLE) AS value, CAST(realtime_start AS DATE) AS realtime_start, "
                "CAST(realtime_end AS DATE) AS realtime_end FROM macro_obs_df")
    con.register("macro_sources_df", pd.DataFrame(sources, dtype=object, columns=[
        "series_id", "title", "units", "first_vintage", "last_observation", "source_url",
        "retrieved_at"]))
    con.execute("CREATE OR REPLACE TABLE raw.macro_sources AS SELECT "
                "CAST(series_id AS VARCHAR) AS series_id, CAST(title AS VARCHAR) AS title, "
                "CAST(units AS VARCHAR) AS units, CAST(first_vintage AS DATE) AS first_vintage, "
                "CAST(last_observation AS DATE) AS last_observation, "
                "CAST(source_url AS VARCHAR) AS source_url, "
                "CAST(retrieved_at AS VARCHAR) AS retrieved_at FROM macro_sources_df")


@dataclass(frozen=True)
class Reading:
    """One cell of mart.macro_monthly."""

    currency: str
    concept: str
    month_end: str
    value: float | None
    period_start: str | None
    period_end: str | None
    age_months: int | None
    known_on: str | None
    known_basis: str | None
    provider: str | None
    series_id: str | None
    reason: str | None


READING = ("currency, concept, CAST(month_end AS VARCHAR), value, CAST(period_start AS VARCHAR), "
           "CAST(period_end AS VARCHAR), age_months, CAST(known_on AS VARCHAR), known_basis, "
           "provider, series_id, reason")


def latest_month(con) -> str | None:
    row = con.execute("SELECT CAST(max(month_end) AS VARCHAR) FROM mart.macro_monthly "
                      "WHERE value IS NOT NULL").fetchone()
    return row[0]


def readings(con, month_end: str) -> dict[tuple[str, str], Reading]:
    """{(currency, concept): its reading} at one month end."""
    return {(r[0], r[1]): Reading(*r) for r in con.execute(
        f"SELECT {READING} FROM mart.macro_monthly WHERE month_end = CAST(? AS DATE)",
        [month_end]).fetchall()}
