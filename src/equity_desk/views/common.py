"""Shared by several tabs: number formats, layout helpers and the empty figure.
The theme itself is in theme.py."""

from __future__ import annotations

import json
import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import queries
from . import theme


def pct(x: float | None, digits: int = 1) -> str:
    return queries.NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def per_share(x: float | None) -> str:
    return queries.NOT_AVAILABLE if x is None else f"${x:,.2f}"


def signed_pct(x: float) -> str:
    """A change with its sign: '+32.4%'."""
    return f"{x * 100:+.1f}%"


def empty_state(reason: str, stored: str, element_id: str | None = None) -> html.Div:
    """What a card shows when it has no figure: 'Not available', the reason,
    and what is stored for the company instead. The one form every card of
    the Company view uses."""
    kwargs = {"id": element_id} if element_id else {}
    return html.Div([html.Strong("Not available"),
                     html.P(reason, className="mb-1"),
                     html.P(f"Stored instead: {stored}", className="mb-0 text-muted")],
                    className="ed-empty small", **kwargs)


def definition_list(items: list[tuple[str, str]], className: str, **kwargs) -> html.Dl:
    """Label and value pairs as a <dl> (the valuation snapshot, DCF summary
    and peer check)."""
    return html.Dl([x for k, v in items for x in (html.Dt(k), html.Dd(v))],
                   className=className, **kwargs)


# Every financial table: small, hoverable, and inside a scrolling wrapper
# (Bootstrap's table-responsive) so on a phone it scrolls sideways with its
# first column held in place (style.css).
FIN_TABLE = dict(size="sm", hover=True, responsive=True, className="fin-table")


def risk_free_line(inputs, element_id: str):
    """The risk-free rate's yield, its date and its age against the latest
    stored close; a warning when it is stale (valuation.risk_free_note)."""
    from .. import valuation as val
    text, stale = val.risk_free_note(inputs.risk_free, inputs.risk_free_date,
                                     inputs.latest_close_date)
    if stale:
        return dbc.Alert(text, color="warning", className="small py-2", id=element_id)
    return html.P(text, className="small mb-2", id=element_id)


def field_label(text: str, for_id: str, visible: bool = False) -> html.Label:
    """A <label for=...> naming a control. Hidden ones are read by screen
    readers only, where a heading or the layout already names the control
    on screen. assets/a11y.js points a Dash slider's thumb and a dropdown's
    button at the label, since those components take no aria attributes."""
    return html.Label(text, htmlFor=for_id,
                      className="form-label small mb-1" if visible else "visually-hidden")


def dom_id(component_id: dict) -> str:
    """The id attribute Dash gives a component with a dict id (its keys
    sorted, as compact JSON), so a <label for=...> can point at it."""
    return json.dumps(component_id, sort_keys=True, separators=(",", ":"))


def slider_label(text: str, explain: str, component_id: dict, unit: str) -> html.Label:
    """The name above a DCF or residual income slider, tied to the slider
    (assets/a11y.js labels its thumb and number box with it); the unit is
    read out but not shown, the marks already show it."""
    spoken = {"%": " (percent)", "": ""}[unit]
    return html.Label([text, html.Span(spoken, className="visually-hidden")],
                      htmlFor=dom_id(component_id), title=explain,
                      className="explain small fw-semibold d-inline-block")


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


def live_region(region_id: str) -> html.P:
    """A line a screen reader reads out whenever a callback changes it
    (role status, aria-live polite): the recomputed valuation after a slider
    moves. It stays in the page, so the change, not a new element, is read."""
    return html.P(id=region_id, role="status", className="small fw-semibold mb-2",
                  **{"aria-live": "polite", "aria-atomic": "true"})


def tab_bar(tabs: list[tuple[str, str]], bar_id: str, active: str, **kwargs) -> dbc.Tabs:
    """A tab bar of (key, label) pairs. label_class_name carries each tab's
    key to assets/a11y.js, which gives the tab its id (<bar_id>-<key>),
    aria-controls and the arrow-key movement the library leaves out."""
    return dbc.Tabs([dbc.Tab(label=label, tab_id=key, label_class_name=f"ed-tab-{key}")
                     for key, label in tabs], id=bar_id, active_tab=active, **kwargs)


def page(top: list, main: list, tab_keys: list[str]) -> html.Div:
    """The page: a skip link (the first Tab stop, to <main>), what sits above
    the content (navbar), and <main> holding the tab bar and views, each view
    made the tab panel of its tab."""
    return tab_panels(html.Div([
        html.A("Skip to main content", href="#main", className="skip-link"),
        *top,
        html.Main(id="main", tabIndex="-1", children=dbc.Container(main, fluid=True)),
    ], className="min-vh-100"), tab_keys)


def tab_panels(root, keys: list[str]):
    """Make each tab's view the tab panel of its tab: role="tabpanel",
    labelled by the tab (whose id main-tab-<key> assets/a11y.js sets)."""
    views = {f"{k}-view": k for k in keys}
    stack = [root]
    while stack:
        c = stack.pop()
        if isinstance(getattr(c, "id", None), str) and c.id in views:
            c.role = "tabpanel"
            setattr(c, "aria-labelledby", f"main-tab-{views[c.id]}")
        kids = getattr(c, "children", None)
        stack.extend(kids if isinstance(kids, list) else [kids] if hasattr(kids, "children") else [])
    return root


def none_figure(dark: bool, ground: str = "surface") -> go.Figure:
    """An empty figure in the theme's colours, for a chart that cannot be drawn."""
    fig = go.Figure()
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), ground), height=80,
                      margin=dict(l=0, r=0, t=0, b=0), xaxis_visible=False, yaxis_visible=False)
    return fig
