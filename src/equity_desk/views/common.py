"""Shared by several tabs: number formats, layout helpers and the empty figure.
The theme itself is in theme.py."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import queries
from . import theme


def pct(x: float | None, digits: int = 1) -> str:
    return queries.NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def per_share(x: float | None) -> str:
    return queries.NOT_AVAILABLE if x is None else f"${x:,.2f}"


def definition_list(items: list[tuple[str, str]], className: str, **kwargs) -> html.Dl:
    """Label and value pairs as a <dl> (the valuation snapshot, DCF summary
    and peer check)."""
    return html.Dl([x for k, v in items for x in (html.Dt(k), html.Dd(v))],
                   className=className, **kwargs)


# Every financial table: small, hoverable, and inside a scrolling wrapper
# (Bootstrap's table-responsive) so on a phone it scrolls sideways with its
# first column held in place (style.css).
FIN_TABLE = dict(size="sm", hover=True, responsive=True, className="fin-table")


def company_options(companies: list[dict]) -> list[dict]:
    """Dropdown options 'TICKER  Name' for every stored company."""
    return [{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]} for c in companies]


def controls_and_result(view_id: str, controls, result_id: str, controls_width: int) -> html.Div:
    """A tab laid out as its controls on the left and, on the right, the
    element a callback fills (Watchlist, Library, Ask and Learn)."""
    return html.Div(id=view_id, className="ed-view", children=dbc.Row([
        dbc.Col(controls, lg=controls_width),
        dbc.Col(html.Div(id=result_id), lg=12 - controls_width),
    ]))


def none_figure(dark: bool, ground: str = "surface") -> go.Figure:
    """An empty figure in the theme's colours, for a chart that cannot be drawn."""
    fig = go.Figure()
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), ground), height=80,
                      margin=dict(l=0, r=0, t=0, b=0), xaxis_visible=False, yaxis_visible=False)
    return fig
