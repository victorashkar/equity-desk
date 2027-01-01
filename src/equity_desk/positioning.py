"""Currency risk ahead: revenue still exposed, and how futures traders lean.

Exchange_rates.py explains last year's change in revenue; this module is about
the position a company is in now. Three things, each a dbt mart:

  mart.currency_exposure     the latest fiscal year's revenue by currency
  mart.futures_positioning   weekly positions in CME currency futures
  mart.dollar_rate_changes   the dollar rate over one and three years

The positions are the CFTC's Commitments of Traders, report "Traders in
Financial Futures; Futures Only" (Public Reporting Environment, dataset
gpe5-46if, no key). Contract codes are in data/reference/cftc_contracts.csv;
the column names are the API's own, which drop the "_All" that the CFTC's list
of variable names puts on the asset manager and leveraged money columns.

The rules, in order:

1. Currency of revenue. The country map of exchange_rates.py (rule 1): only a
   member that is one country with one currency has a currency. Everything
   else is one remainder line, the year's consolidated revenue less the lines
   above it: regions, lines with several currencies, eliminations and revenue
   no member covers. A region is never given a currency.
2. The move. A currency that falls by m% against the dollar takes m% off the
   dollar value of sales in it: effect = -revenue x m / 100. A rise adds the
   same. Arithmetic only: no hedges, costs, or sales priced in dollars.
3. Net position. Longs less shorts of a trader group over the contract's open
   interest (spreading positions are long and short at once and net to zero).
4. Known date. A report describes one day and is published days later. Both the
   lag and the day changed over the years: Tuesday's positions came out on the
   Friday, on the Monday after a holiday, weeks late after the 2025 government
   shutdown, and since 14 December 2026 there are two reports a week (Monday's
   positions on Wednesday, Wednesday's on Friday). So no lag is assumed: the
   known date is the day the row, as it now reads, was written to the CFTC's
   public database (:updated_at, which is :created_at unless the CFTC
   corrected the row). Rows loaded when that database opened, on 2022-09-13,
   carry that day, later than their real release, never earlier.
5. One report a week. The first report of each calendar week counts, so the
   weeks since December 2026 do not weigh double in an average and a week's row
   never changes once published. The second report stays in
   staging.stg_futures_positions.
6. z-score. This week's net share less the mean of the weekly net shares in the
   three years before it (this week left out), over their sample standard
   deviation, using only reports known by this report's known date. Fewer than
   MIN_REPORTS reports gives none, with the reason.
7. A currency without a contract in the written list has no futures data. It is
   never given another currency's.

Positions say what traders hold, not what a currency will do.

Run:  python -m equity_desk.fetch --positioning   (cache first; --refresh)
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import urlencode

from . import config

API = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
DOCS = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm"
FIELDS = ("cftc_contract_market_code", "market_and_exchange_names", "contract_units",
          "futonly_or_combined", "report_date_as_yyyy_mm_dd", "open_interest_all",
          "asset_mgr_positions_long", "asset_mgr_positions_short",
          "lev_money_positions_long", "lev_money_positions_short", ":created_at", ":updated_at")
COUNTS = FIELDS[5:10]
# Three years of z-scores need the three years before them as well.
FIRST_REPORT_DATE = "2020-12-01"
ROW_LIMIT = 50_000
MIN_REPORTS = 104            # two years of weeks; the same number is in futures_positioning.sql
FILE = "cftc/tff_currency_futures.csv"
CONTRACTS_FILE = config.ROOT / "data" / "reference" / "cftc_contracts.csv"
# The day the CFTC filled its public database; only then may many reports share a date.
DATABASE_OPENED = "2022-09-13"

DEFAULT_MOVE = 10            # percent, the slider's start
NO_FUTURES = "no futures data"
GROUPS = (("lev", "Leveraged funds"), ("asset_mgr", "Asset managers"))


def contracts() -> list[dict]:
    with CONTRACTS_FILE.open(newline="") as fh:
        return list(csv.DictReader(fh))


def url() -> str:
    codes = ",".join(f"'{c['contract_code']}'" for c in contracts())
    return f"{API}?" + urlencode({
        "$select": ",".join(FIELDS),
        "$where": f"cftc_contract_market_code in ({codes}) and "
                  f"report_date_as_yyyy_mm_dd >= '{FIRST_REPORT_DATE}'",
        "$order": "cftc_contract_market_code,report_date_as_yyyy_mm_dd",
        "$limit": ROW_LIMIT})


def download(client, use_cache: bool = True) -> tuple[list[dict], str, str]:
    """(every row, the URL, the retrieval date) through `client`. Raises
    ValueError on an empty or cut-off answer."""
    got = client.get(url(), use_cache)
    rows = [{k: str(r[k]).strip() for k in FIELDS} for r in json.loads(got.body)]
    have = {r["cftc_contract_market_code"] for r in rows}
    missing = [c["currency"] for c in contracts() if c["contract_code"] not in have]
    if missing:
        raise ValueError(f"Commitments of Traders: no report for {', '.join(missing)}")
    if len(rows) >= ROW_LIMIT:
        raise ValueError(f"Commitments of Traders: {len(rows)} rows, the most one request returns")
    return rows, url(), got.retrieved_at


def write(path: Path, rows: list[dict]) -> None:
    """The rows as published, in contract and date order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["cftc_contract_market_code"],
                                                r["report_date_as_yyyy_mm_dd"])))


def read(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def problems(rows: list[dict]) -> list[str]:
    """What is wrong with a positions file, in words; empty when it can be loaded."""
    if not rows or any(c not in rows[0] for c in FIELDS):
        return [f"{FILE} has no rows or lacks one of the columns {', '.join(FIELDS)}"]
    out, by_code = [], {}
    for r in rows:
        by_code.setdefault(r["cftc_contract_market_code"], []).append(r)
    days = {c: {r["report_date_as_yyyy_mm_dd"] for r in rs} for c, rs in by_code.items()}
    every = set().union(*days.values())
    for c in contracts():
        code, what = c["contract_code"], f"{FILE}: {c['currency']} {c['contract_code']}"
        got = by_code.get(code, [])
        if not got:
            out.append(f"{what} has no report")
            continue
        if len(days[code]) != len(got) or days[code] != every:
            out.append(f"{what} has {len(got)} rows for the {len(every)} report dates of the file")
        if any(f"OF {c['currency']} {int(c['contract_size']):,})" not in r["contract_units"]
               or r["futonly_or_combined"] != "FutOnly" for r in got):
            out.append(f"{what} is not the futures-only contract of {int(c['contract_size']):,} "
                       f"{c['currency']} everywhere")
        bad = 0
        for r in got:
            try:
                n = {k: int(r[k]) for k in COUNTS}
                bad += min(n.values()) < 0 or max(n.values()) > n["open_interest_all"]
                bad += not r["report_date_as_yyyy_mm_dd"][:10] < r[":created_at"][:10] <= r[":updated_at"][:10]
            except ValueError:
                bad += 1
        if bad:
            out.append(f"{what} has {bad} rows with a position outside the open interest or a "
                       "publication date that is not after the report date")
        # A reload of the CFTC's database would stamp every old report with one
        # new day and so hide when it was known.
        stamped: dict[str, int] = {}
        for r in got:
            day = r[":updated_at"][:10]
            stamped[day] = stamped.get(day, 0) + (day != DATABASE_OPENED)
        if max(stamped.values()) > 2:
            day = max(stamped, key=stamped.get)
            out.append(f"{what} has {stamped[day]} reports all published on {day}: the CFTC "
                       "reloaded its database and the publication dates are lost")
    return out


# ------------------------------------------------------------ the warehouse
EXPOSURE_COLUMNS = ("line", "currency", "currency_plural", "places", "fiscal_year", "revenue",
                    "share", "regional", "untagged", "total", "total_tag", "total_accession",
                    "accession", "newest_revenue_year", "rate", "rate_date", "change_1y", "change_3y")
POSITION_COLUMNS = ("currency", "contract_code", "contract", "week", "report_date", "known_date",
                    "open_interest", "lev_long", "lev_short", "lev_net", "lev_share", "lev_mean",
                    "lev_sd", "lev_z", "asset_mgr_long", "asset_mgr_short", "asset_mgr_net",
                    "asset_mgr_share", "asset_mgr_mean", "asset_mgr_sd", "asset_mgr_z",
                    "reports", "reason")


def exposure(con, ticker: str) -> list[dict]:
    """One company's mart.currency_exposure rows with the dollar rate's
    changes: currencies by revenue, then US dollars, then the remainder."""
    rows = con.execute(
        "SELECT e.line, e.currency, e.currency_plural, e.places, e.fiscal_year, e.revenue, e.share, "
        "e.regional, e.untagged, e.total, e.total_tag, e.total_accession, e.accession, "
        "e.newest_revenue_year, d.rate, CAST(d.rate_date AS VARCHAR), d.change_1y, d.change_3y "
        "FROM mart.currency_exposure e LEFT JOIN mart.dollar_rate_changes d ON d.currency = e.currency "
        "WHERE e.ticker = ? ORDER BY e.line_order, e.revenue DESC, e.currency", [ticker]).fetchall()
    return [dict(zip(EXPOSURE_COLUMNS, r)) for r in rows]


def history(con, currency: str, day: str | None = None) -> list[dict]:
    """The weekly rows of one currency known on `day` (all of them without
    one), oldest first; empty for a currency without a contract."""
    cols = ", ".join(f"CAST({c} AS VARCHAR)" if c in ("week", "report_date", "known_date") else c
                     for c in POSITION_COLUMNS)
    rows = con.execute(
        f"SELECT {cols} FROM mart.futures_positioning WHERE currency = ? "
        "AND known_date <= coalesce(CAST(? AS DATE), DATE '9999-12-31') ORDER BY mart.futures_positioning.week",
        [currency, day]).fetchall()
    return [dict(zip(POSITION_COLUMNS, r)) for r in rows]


def latest(con, currency: str, day: str | None = None) -> dict | None:
    """The newest weekly row known on `day`, or None: no futures data."""
    rows = history(con, currency, day)
    return rows[-1] if rows else None


def move_effect(revenue: float, move: float) -> float:
    """Dollars a fall of `move` percent takes off revenue in a currency (rule 2)."""
    return -revenue * move / 100
