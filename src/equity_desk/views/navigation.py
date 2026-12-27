"""Where the address takes the app, and what the app writes back into it:
the Compare selection (?compare=KO,PM), the company (?ticker=KO) and the
Trends card's mode (?ticker=KO&trends=q). app.py wires it to the one
callback that owns the address."""

from __future__ import annotations

from urllib.parse import parse_qs

from dash import no_update

from .. import compare as cmp
from .trends import mode_from_search, search_for


def open_from_link(trigger, search, chosen, mode, ticker, known: set[str]) -> tuple:
    """(ticker, tab, compare selection, address query, trends mode) for a
    change of the address, the Compare selection, the Trends card's mode or
    the company. A new Compare selection goes into the address
    (?compare=KO,PM), so the page can be shared and reopened; at most four
    companies are kept. /?compare=KO,PM opens the Compare tab with them,
    /?ticker=XYZ (screener and peer links) that company in the Company tab and
    /?ticker=XYZ&trends=q with the Trends card by quarter. Switching the mode,
    or the company while the address names one, rewrites the address."""
    keep = (no_update,) * 5
    if trigger == "compare-select":
        picked = cmp.clean_selection(chosen, known)
        return (no_update, no_update, picked if picked != chosen else no_update,
                cmp.search_for(picked) if len(picked) >= cmp.MIN_COMPANIES else no_update,
                no_update)
    if trigger == "trends-mode":
        return (*keep[:3], search_for(ticker, mode), no_update)
    if trigger == "ticker":
        named = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
        if ticker is None or named is None or named == ticker:
            return keep
        return (*keep[:3], search_for(ticker, mode), no_update)
    picked = cmp.selection_from_search(search, known)
    if picked:
        return no_update, "compare", picked, no_update, no_update
    named = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
    if named not in known:
        return keep
    return named, "company", no_update, no_update, mode_from_search(search)
