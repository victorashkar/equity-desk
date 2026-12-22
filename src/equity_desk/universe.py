"""Choose the research universe from the SEC ticker map by a stated rule.

The rule, applied in this order:

1. Walk https://www.sec.gov/files/company_tickers.json in its published order.
   SEC does not document that order, but in practice it lists the largest
   companies by market value first (Apple, Alphabet, Microsoft, Nvidia ...),
   so walking it from the top picks large companies.
2. Take each company (CIK) once; extra share classes (GOOG after GOOGL) are skipped.
3. Keep a company only if its EDGAR submissions show
   a. a US business address (a US state or DC), and
   b. a Form 10-K filed in the 400 days before the ticker map was retrieved,
      i.e. it reports as a US domestic filer and is current. Foreign private
      issuers file 20-F or 40-F instead and drop out here.
   c. an SIC industry code.
4. At most 25 companies per SIC division (Manufacturing, Finance, Services ...),
   so one division cannot fill the list.
5. Stop at 100 companies.

The chosen companies and the reason every skipped company was skipped are
written to data/universe.csv and data/universe_skipped.csv.

Run:  python -m equity_desk.universe     (uses the data/raw cache where present)
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

UNIVERSE_SIZE = 100
PER_DIVISION_CAP = 25
TEN_K_WINDOW_DAYS = 400

# SIC divisions as published by SEC / OSHA (first two digits of the 4-digit code).
SIC_DIVISIONS = (
    (100, 999, "A", "Agriculture, forestry and fishing"),
    (1000, 1499, "B", "Mining"),
    (1500, 1799, "C", "Construction"),
    (2000, 3999, "D", "Manufacturing"),
    (4000, 4999, "E", "Transportation, communications and utilities"),
    (5000, 5199, "F", "Wholesale trade"),
    (5200, 5999, "G", "Retail trade"),
    (6000, 6799, "H", "Finance, insurance and real estate"),
    (7000, 8999, "I", "Services"),
    (9100, 9729, "J", "Public administration"),
    (9900, 9999, "K", "Nonclassifiable"),
)
DIVISION_NAMES = {code: name for _, _, code, name in SIC_DIVISIONS}

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)

FIELDS = ["rank", "ticker", "cik", "name", "sic", "sic_description", "division",
          "business_state", "last_10k"]


def sic_division(sic: str | int | None) -> str | None:
    """Division letter for a 4-digit SIC code, e.g. 3571 -> 'D' (Manufacturing)."""
    if sic in (None, ""):
        return None
    code = int(sic)
    for lo, hi, letter, _ in SIC_DIVISIONS:
        if lo <= code <= hi:
            return letter
    return None


def last_10k(submissions: dict) -> str | None:
    """Filing date of the most recent original 10-K in the submissions 'recent' block."""
    recent = submissions.get("filings", {}).get("recent", {})
    dates = [d for f, d in zip(recent.get("form", []), recent.get("filingDate", [])) if f == "10-K"]
    return max(dates) if dates else None


def skip_reason(submissions: dict, as_of: date) -> str | None:
    """Why a company fails step 3 of the rule, or None if it qualifies."""
    state = (submissions.get("addresses", {}).get("business") or {}).get("stateOrCountry")
    if state not in US_STATES:
        return f"business address outside the US ({state or 'none'})"
    filed = last_10k(submissions)
    if filed is None:
        return "no 10-K among recent filings"
    if date.fromisoformat(filed) < as_of - timedelta(days=TEN_K_WINDOW_DAYS):
        return f"last 10-K filed {filed}, more than {TEN_K_WINDOW_DAYS} days ago"
    if sic_division(submissions.get("sic")) is None:
        return "no SIC code"
    return None


@dataclass(frozen=True)
class Member:
    rank: int            # position in the SEC ticker map (0 = first)
    ticker: str
    cik: int
    name: str
    sic: str
    sic_description: str
    division: str
    business_state: str
    last_10k: str


def select_universe(ticker_map: dict, get_submissions: Callable[[int], dict], as_of: date,
                    size: int = UNIVERSE_SIZE, per_division: int = PER_DIVISION_CAP,
                    ) -> tuple[list[Member], list[dict]]:
    """Apply the rule. `ticker_map` is company_tickers.json as parsed JSON;
    `get_submissions(cik)` returns that company's submissions JSON.

    Returns the chosen members and the skipped companies with their reason."""
    chosen: list[Member] = []
    skipped: list[dict] = []
    seen: set[int] = set()
    per_div: Counter = Counter()
    for key in sorted(ticker_map, key=int):
        if len(chosen) >= size:
            break
        row = ticker_map[key]
        cik = int(row["cik_str"])
        if cik in seen:
            continue                       # another share class of a company already considered
        seen.add(cik)
        sub = get_submissions(cik)
        reason = skip_reason(sub, as_of)
        division = sic_division(sub.get("sic"))
        if reason is None and per_div[division] >= per_division:
            reason = f"division {division} already has {per_division} companies"
        if reason is not None:
            skipped.append({"rank": int(key), "ticker": row["ticker"], "cik": cik,
                            "name": row["title"], "reason": reason})
            continue
        per_div[division] += 1
        chosen.append(Member(
            rank=int(key), ticker=row["ticker"], cik=cik, name=sub.get("name", row["title"]),
            sic=str(sub["sic"]), sic_description=sub.get("sicDescription", ""),
            division=division, business_state=sub["addresses"]["business"]["stateOrCountry"],
            last_10k=last_10k(sub),
        ))
    return chosen, skipped


def write_universe(members: list[Member], skipped: list[dict], data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    with (data_dir / "universe.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(asdict(m) for m in members)
    with (data_dir / "universe_skipped.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["rank", "ticker", "cik", "name", "reason"])
        w.writeheader()
        w.writerows(skipped)


def read_universe(path: Path) -> list[Member]:
    with path.open(newline="") as fh:
        return [Member(**{**r, "rank": int(r["rank"]), "cik": int(r["cik"])})
                for r in csv.DictReader(fh)]


def main(argv: list[str] | None = None) -> None:
    from . import config
    from .fetch import SEC_SUBMISSIONS, SEC_TICKERS
    from .ingest import PoliteClient

    ap = argparse.ArgumentParser(description="Choose the research universe from the SEC ticker map")
    ap.add_argument("--refresh", action="store_true", help="ignore the raw download cache")
    args = ap.parse_args(argv)
    sec = PoliteClient(config.RAW_DIR / "sec", config.SEC_USER_AGENT, max_per_second=8)
    tickers = sec.get(SEC_TICKERS, not args.refresh)
    as_of = date.fromisoformat(tickers.retrieved_at[:10])
    members, skipped = select_universe(
        tickers.json(), lambda cik: sec.get(SEC_SUBMISSIONS.format(cik=cik), not args.refresh).json(),
        as_of)
    write_universe(members, skipped, config.DATA_DIR)
    by_div = Counter(m.division for m in members)
    print(f"ticker map retrieved {as_of}; walked to rank {members[-1].rank}; "
          f"chose {len(members)}, skipped {len(skipped)}")
    for d, n in sorted(by_div.items()):
        print(f"  {d} {DIVISION_NAMES[d]}: {n}")


if __name__ == "__main__":
    main()
