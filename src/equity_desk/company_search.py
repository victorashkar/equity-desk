"""Find a company by ticker, name or SEC business line as the user types (the
navbar search). Everything is in memory: 100 companies and the stored crypto
pairs (by pair or coin name, or "crypto"), no network.

The query and each company's fields are first reduced to lower-case words
(punctuation becomes a space, so "coca-cola" reads as "coca cola" and "at&t"
as "at t"; the SEC's /DE/-style suffixes are dropped from names); a ticker is compared with its punctuation removed, so "brk.b" and
"brkb" are BRK-B. A company scores the best of these, or does not match:

    1000  the query is the ticker                         "ko" -> KO
     900  the ticker starts with the query, less one      "ma" -> MAR (899)
          point per letter the ticker has beyond it
     700  the name starts with the query                  "coca" -> COCA COLA CO
     600  every word of the query starts a word of the    "cola", "new york"
          name
     300  every word of the query starts a word of the    "bank" -> National
          SEC business line (the SIC code's description)  Commercial Banks

So a ticker that is also a word comes first ("well" is Welltower, WELL, ahead
of Wells Fargo, whose name only starts with it), then companies whose ticker
starts with the query, then names, then business lines. Equal scores are
listed by ticker. At most eight matches are shown; the count of all of them is
announced, and a query that matches nothing gets a message saying what to try.

Run:  python -m equity_desk.company_search bank
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass

from . import coingecko
from .universe import DIVISION_NAMES, sic_division

LIMIT = 8
CRYPTO = "crypto"
EXACT_TICKER, TICKER_PREFIX, NAME_PREFIX, NAME_WORDS, BUSINESS_LINE = 1000, 900, 700, 600, 300
NO_MATCH_HINT = "Try a ticker (KO), part of a name (coca) or a business line (bank)."

_NON_WORD = re.compile(r"[^0-9a-z]+")
# The SEC's name suffixes for the state of incorporation or a renaming
# ("AMERICAN TOWER CORP /MA/", "WELLS FARGO & COMPANY/MN", "COSTCO WHOLESALE
# CORP /NEW"): not part of the name a reader types, so "ma" does not find
# American Tower.
_SEC_SUFFIX = re.compile(r"/[a-z]*/?")


def words(text: str | None) -> list[str]:
    """Lower-case words with punctuation as a break: 'AT&T INC.' -> ['at', 't', 'inc']."""
    return _NON_WORD.sub(" ", (text or "").lower()).split()


def name_words(name: str | None) -> list[str]:
    """The words of a company name without the SEC's /XX/ suffixes."""
    return words(_SEC_SUFFIX.sub(" ", (name or "").lower()))


def compact(text: str | None) -> str:
    """Letters and digits only, lower case: 'BRK-B' -> 'brkb'."""
    return _NON_WORD.sub("", (text or "").lower())


def _all_start_words(query: list[str], field: list[str]) -> bool:
    return bool(query) and all(any(w.startswith(q) for w in field) for q in query)


def score(query: str, ticker: str, name: str, business_line: str | None) -> tuple[int, str] | None:
    """(score, reason) of one company for the query, or None if it does not
    match. The tiers are in the module docstring."""
    q_words, q_compact = words(query), compact(query)
    if not q_compact:
        return None
    t = compact(ticker)
    if t == q_compact:
        return EXACT_TICKER, "ticker"
    # Only a one-word query can be the start of a ticker ("bank of" is not).
    if len(q_words) == 1 and t.startswith(q_compact):
        return TICKER_PREFIX - (len(t) - len(q_compact)), "ticker"
    in_name = name_words(name)
    if " ".join(in_name).startswith(" ".join(q_words)):
        return NAME_PREFIX, "name"
    if _all_start_words(q_words, in_name):
        return NAME_WORDS, "name"
    if _all_start_words(q_words, words(business_line)):
        return BUSINESS_LINE, "business line"
    return None


@dataclass(frozen=True)
class Match:
    ticker: str
    name: str
    business_line: str | None
    division: str | None          # SIC division name, e.g. "Manufacturing"
    close: float | None           # latest stored close, None without a price
    close_date: str | None
    score: int
    reason: str                   # what matched: "ticker", "name" or "business line"
    kind: str = "company"         # or CRYPTO


@dataclass(frozen=True)
class Result:
    query: str
    matches: list[Match]          # the first LIMIT, best first
    total: int                    # every company that matched
    message: str                  # the count (or why there is none), read out by the live region


def count_message(query: str, shown: int, total: int, pairs: int = 0) -> str:
    """`pairs` of the `total` matches are crypto pairs."""
    q = query.strip()
    if not q:
        return ""
    if total == 0:
        return f"No company or crypto pair matches “{q}”. {NO_MATCH_HINT}"
    one, many = (("company", "companies") if pairs == 0 else
                 ("crypto pair", "crypto pairs") if pairs == total else
                 ("", "companies and crypto pairs"))
    if total > shown:
        return (f"{total} {many} match “{q}”; the first {shown} are shown. "
                "Type more to narrow the list.")
    return f"{total} {f'{one} matches' if total == 1 else f'{many} match'} “{q}”."


def crypto_pairs() -> list[dict]:
    """The stored pairs as the finder's `pairs`: found by pair (BTCUSDT), by
    either name of the coin (Ether, Ethereum) and by "crypto"."""
    return [{"ticker": s, "name": c.name if c.name.lower() == c.coin_id else
             f"{c.name} ({c.coin_id.capitalize()})"} for s, c in coingecko.COINS.items()]


class CompanyFinder:
    """The companies, ready to search. `companies` are queries.companies rows
    (ticker, name, sic, sic_description); `closes` is queries.latest_closes;
    `pairs` is crypto_pairs(), or nothing to search companies only."""

    def __init__(self, companies: list[dict], closes: dict[str, tuple] | None = None,
                 pairs: list[dict] | None = None) -> None:
        closes = closes or {}
        self.rows = []
        for c in companies:
            letter = sic_division(c.get("sic"))
            when, close = closes.get(c["ticker"], (None, None))
            self.rows.append({"ticker": c["ticker"], "name": c["name"],
                              "business_line": c.get("sic_description"),
                              "division": DIVISION_NAMES.get(letter) if letter else None,
                              "close": close, "close_date": str(when) if when else None})
        for p in pairs or []:
            when, close = closes.get(p["ticker"], (None, None))
            self.rows.append({**p, "business_line": "Crypto pair", "division": "Crypto pair on Binance",
                              "close": close, "close_date": str(when) if when else None, "kind": CRYPTO})

    def search(self, query: str | None, limit: int = LIMIT) -> Result:
        query = query or ""
        found = []
        for r in self.rows:
            s = score(query, r["ticker"], r["name"], r["business_line"])
            if s is not None:
                found.append(Match(**r, score=s[0], reason=s[1]))
        found.sort(key=lambda m: (-m.score, m.ticker))
        shown = found[:limit]
        return Result(query, shown, len(found), count_message(
            query, len(shown), len(found), sum(m.kind == CRYPTO for m in found)))


def main(argv: list[str] | None = None) -> None:
    import duckdb

    from . import config, queries

    ap = argparse.ArgumentParser(description="Search the stored companies as the navbar does")
    ap.add_argument("query")
    args = ap.parse_args(argv)
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    result = CompanyFinder(queries.companies(con), queries.latest_closes(con), crypto_pairs()).search(args.query)
    print(result.message)
    for m in result.matches:
        unit = ("", " USDT") if m.kind == CRYPTO else ("$", "")
        close = (f"{unit[0]}{m.close:,.2f}{unit[1]} on {m.close_date}" if m.close is not None
                 else "no stored price")
        print(f"{m.score:5}  {m.ticker:6} {m.name}  |  {m.business_line}  |  {m.division}  |  {close}")


if __name__ == "__main__":
    main()
