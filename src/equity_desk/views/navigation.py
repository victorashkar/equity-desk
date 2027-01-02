"""Where the address takes the app, and what the app writes back into it:
the Compare selection (?compare=KO,PM), the crypto pair (?crypto=BTCUSDT),
the company (?ticker=KO) and the
Trends card's mode (?ticker=KO&trends=q); the moved valuation sliders
(?ticker=KO&g=0.04) are views/address.py's and are kept here. app.py wires it to the one
callback that owns the address. A company or crypto pair picked in the navbar
search, or a pair in the Watchlist (views/company_search.py), comes in here too, so it lands in the address and
the browser's Back button returns to the company before it."""

from __future__ import annotations

from urllib.parse import parse_qs

from dash import no_update

from .. import compare as cmp
from . import crypto
from .address import valuation_part
from .trends import mode_from_search, search_for


def trigger_of(triggered: list[dict]) -> str | None:
    """The component whose change the address callback answers. On a page
    load Dash lists every input it starts from, the empty search pick
    (nav-pick.data = None) among them and often first; an empty pick is not
    a pick, so the address decides. None on a call with no trigger."""
    for t in triggered or []:
        component = t["prop_id"].rsplit(".", 1)[0]
        if component and not (component == "nav-pick" and not t.get("value")):
            return component
    return None


def open_from_link(trigger, search, chosen, mode, ticker, known: set[str],
                   picked_in_search: dict | None = None, own: str | None = None) -> tuple:
    """(ticker, tab, compare selection, address query, trends mode) for a
    change of the address, the Compare selection, the Trends card's mode or
    the company. A new Compare selection goes into the address
    (?compare=KO,PM), so the page can be shared and reopened; at most four
    companies are kept. /?compare=KO,PM opens the Compare tab with them,
    /?ticker=XYZ (screener and peer links) that company in the Company tab and
    /?ticker=XYZ&trends=q with the Trends card by quarter. Switching the mode,
    or the company while the address names one, rewrites the address. The moved
    sliders' keys stay with their company: a new one starts at its defaults.
    `own` is the address the sliders wrote last: it is no link, so it opens no
    tab and changes nothing. What is already on screen is not sent again.

    A pick in the navbar search ({"ticker": T, ...}) opens T in the Company
    tab and always writes ?ticker=T (keeping the Trends mode), which adds a
    history entry. Going Back to an address that names neither a company nor
    a Compare selection (the bare address the app opens on) returns to the
    Screener tab, where the app starts. A crypto pair, picked or named in the
    address (/?crypto=BTCUSDT), opens the Crypto tab; which pair that tab
    shows follows the address (views/crypto.py)."""
    keep = (no_update,) * 5
    if trigger == "url" and own and own == search:
        return keep
    if trigger == "nav-pick":
        new = (picked_in_search or {}).get("ticker")
        if new in crypto.cg.COINS:
            return no_update, "crypto", no_update, crypto.search_for(new), no_update
        if new not in known:
            return keep
        return (new if new != ticker else no_update, "company", no_update,
                search_for(new, mode, valuation_part(search, new)), no_update)
    if trigger == "compare-select":
        picked = cmp.clean_selection(chosen, known)
        return (no_update, no_update, picked if picked != chosen else no_update,
                cmp.search_for(picked) if len(picked) >= cmp.MIN_COMPANIES else no_update,
                no_update)
    if trigger == "trends-mode":
        return (*keep[:3], search_for(ticker, mode, valuation_part(search, ticker)), no_update)
    if trigger == "ticker":
        named = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
        if ticker is None or named is None or named == ticker:
            return keep
        return (*keep[:3], search_for(ticker, mode), no_update)
    picked = cmp.selection_from_search(search, known)
    if picked:
        return no_update, "compare", picked, no_update, no_update
    if crypto.pair_from_search(search):
        return no_update, "crypto", no_update, no_update, no_update
    named = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
    if trigger == "url" and named is None:
        return no_update, "screener", no_update, no_update, no_update
    if named not in known:
        return keep
    shown = mode_from_search(search)
    return (named if named != ticker else no_update, "company", no_update, no_update,
            shown if shown != mode else no_update)
