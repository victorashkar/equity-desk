"""The app's shell: the header every tab shares, the heads of the tabs whose
module has none of its own, and the footer with the age of each table."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import html

from .. import queries
from .common import tab_bar
from .company_search import search_box
from .theme import theme_switch

NOTICE = ("Research and education only. Not investment advice. Figures come from SEC filings "
          "and public price feeds as of the retrieval dates below; missing figures are shown as "
          "missing, never estimated.")


def footer(con) -> html.Footer:
    fresh = queries.freshness(con)
    parts = [f"{t}: {n:,} rows, retrieved {r[:10]} ({a} days old)" for t, n, r, a in fresh]
    return html.Footer([html.Div(NOTICE, className="fw-semibold"),
                        html.Div(" | ".join(parts), className="small text-muted")],
                       className="mt-4 pt-3 border-top")


def header(tabs: list[tuple[str, str]]) -> html.Header:
    """The app's one header: the name, the theme switch and the company search
    in a row, the tabs under them. The search comes after the switch in the
    page order, so on a phone, where it takes a row of its own, Tab still moves
    down the page. It takes its colours from the design tokens (style.css)."""
    return html.Header(id="navbar", className="ed-header", children=[
        dbc.Container([
            html.Div([html.H1("equity-desk"),
                      html.Span("Research terminal over SEC filings", className="ed-tagline")],
                     className="ed-brand"),
            html.Div(theme_switch(), className="ed-theme"),
            search_box(),
        ], fluid=True, className="ed-header-row"),
        dbc.Container(tab_bar(tabs, "main-tab", "screener"), fluid=True, className="ed-header-tabs"),
    ])


HEADS = {
    "library": ("Library", "Search the text of the stored 10-K and 10-Q filings and open the passage at SEC EDGAR."),
    "ask": ("Ask", "Questions answered from the stored figures and passages, every sentence with its source."),
    "learn": ("Learn", "Six lessons worked on real filings, each step checked against the rest of the app."),
}
