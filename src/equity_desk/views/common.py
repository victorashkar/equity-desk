"""Shared by several tabs: number formats, the empty figure and the theme."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from .. import queries


def pct(x: float | None, digits: int = 1) -> str:
    return queries.NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def per_share(x: float | None) -> str:
    return queries.NOT_AVAILABLE if x is None else f"${x:,.2f}"


def none_figure(dark: bool) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(template="plotly_dark" if dark else "plotly_white", height=80,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      margin=dict(l=0, r=0, t=0, b=0), xaxis_visible=False, yaxis_visible=False)
    return fig


# ---------------------------------------------------------------- theme

# One switch sets both halves of the look: Bootstrap's colour mode (the
# data-bs-theme attribute on <html>, set in the browser by a clientside
# callback) and the Plotly template of every figure (set on the server).
THEMES = {
    "dark": {"bootstrap": "dark", "plotly": "plotly_dark", "navbar": ("dark", True)},
    "light": {"bootstrap": "light", "plotly": "plotly_white", "navbar": ("light", False)},
}
DEFAULT_THEME = "dark"


def theme_name(light: bool | None) -> str:
    return "light" if light else "dark"


def theme_switch() -> dbc.Switch:
    # persistence_type="local" keeps the choice in the browser's localStorage,
    # so the app opens in the theme the user picked last time.
    return dbc.Switch(id="theme-light", label="Light theme", value=DEFAULT_THEME == "light",
                      persistence=True, persistence_type="local",
                      className="mb-0 small text-nowrap", labelClassName="text-body-secondary")
