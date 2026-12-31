"""Library tab: the filing list and passage search results."""

from __future__ import annotations

import time

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import library as lib
from .. import search as srch
from .common import company_options, empty_state, field_label, notes


LIBRARY_RESULTS = 10
EXCERPT_CHARS = 700


def excerpt(text: str) -> str:
    """A passage cut to EXCERPT_CHARS characters, marked when cut."""
    return text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS] + " ..."


def library_controls(companies: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Search filing text"),
        field_label("Search words", "lib-query"),
        dbc.InputGroup([
            dbc.Input(id="lib-query", type="search", debounce=True,
                      placeholder="e.g. supply chain concentration"),
            dbc.Button("Search", id="lib-go", color="primary"),
        ], size="sm"),
        field_label("Company", "lib-ticker"),
        dcc.Dropdown(id="lib-ticker", placeholder="All companies", className="mt-2",
                     options=company_options(companies)),
        dbc.RadioItems(id="lib-form", value="all", inline=True, className="small mt-2",
                       options=[{"label": "10-K and 10-Q", "value": "all"},
                                {"label": "10-K", "value": "10-K"},
                                {"label": "10-Q", "value": "10-Q"}]),
        field_label("Section", "lib-section"),
        dcc.Dropdown(id="lib-section", placeholder="All sections", className="mt-2",
                     options=[{"label": label, "value": key}
                              for key, (label, _) in lib.SECTION_GROUPS.items()]),
        notes("How passages are ranked", [html.P(
            "Passages are ranked by TF-IDF cosine similarity: words the query shares with "
            "a passage count more when they are rare across all filings. The score is "
            "between 0 and 1. Text comes from the latest 10-K and 10-Q of each company.")]),
        html.H6("Filings", className="mt-3"),
        html.Div(id="lib-filings", className="small library-filings"),
    ])


def library_filing_list(rows: list[dict]) -> html.Div:
    if not rows:
        return html.Div("No filings stored.", className="text-muted")
    items = []
    for f in rows:
        indexed = (dbc.Badge(f"{f['passages']} passages", color="success", className="ms-1")
                   if f["passages"] else dbc.Badge("text not fetched", color="secondary",
                                                   className="ms-1"))
        items.append(html.Li([html.A(f"{f['ticker']} {f['form']} filed {f['filing_date']}",
                                     href=f["url"], target="_blank"),
                              html.Span(f" period {f['report_date'] or 'n/a'} ({f['accession']})",
                                        className="text-muted"), indexed]))
    return html.Ul(items, className="ps-3")


def library_results(index: srch.PassageIndex, query: str | None, ticker: str | None,
                    form: str | None, group: str | None) -> html.Div:
    if not query or not query.strip():
        return empty_state("No search yet", f"Type a question or some words to search {len(index):,} "
                           "passages.", "For example: supply chain concentration.", id="lib-empty")
    sections = lib.SECTION_GROUPS[group][1] if group else None
    t = time.perf_counter()
    hits = index.search(query, k=LIBRARY_RESULTS, ticker=ticker,
                        form=None if form in (None, "all") else form, sections=sections)
    ms = (time.perf_counter() - t) * 1000
    head = html.Div(f"{len(hits)} best of {len(index):,} passages, searched in {ms:.1f} ms",
                    id="lib-count", className="small text-muted mb-2")
    if not hits:
        narrowed = [w for w, on in (("company", ticker), ("form", form not in (None, "all")),
                                    ("section", group)) if on]
        return html.Div([head, empty_state(
            "No passage matches this search",
            "No passage shares a word with this search"
            + (f" within the chosen {' and '.join(narrowed)}." if narrowed else "."),
            "Try other words" + (f", or clear the {' and '.join(narrowed)} filter." if narrowed
                                 else ", such as a term the filing itself would use."),
            id="lib-empty")])
    cards = []
    for h in hits:
        p = h.passage
        cards.append(dbc.Card(dbc.CardBody([
            html.Div([html.Span(f"{h.rank}. ", className="fw-bold"),
                      html.A(f"{p['ticker']} {p['form']} filed {p['filing_date']}", href=p["url"],
                             target="_blank"),
                      html.Span(f" | {p['section_label']} | accession {p['accession']} | "
                                f"score {h.score:.3f}", className="text-muted")],
                     className="small"),
            html.Div(excerpt(p["text"]), className="small mt-1 passage-text"),
        ]), className="mb-2"))
    return html.Div([head] + cards)
