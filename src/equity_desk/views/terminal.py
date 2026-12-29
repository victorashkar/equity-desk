"""The terminal value cross-check of the DCF card (valuation.terminal_check):
the perpetuity growth terminal value beside one at the peers' median
EV/EBITDA, the multiples each implies at the end of year 5, the share of value
in the terminal year, a sentence when the two differ by more than
valuation.EXIT_BAND, and a WACC by exit multiple grid of value per share.

The grid is a heatmap on the design tokens' sequential scale (light is a low
value, dark a high one, the 3D surface's scale), every cell labelled with its
value so the colour is never the only cue, the base cell outlined in the text
colour, and the numbers behind it in the 'Show data' table (chart_data.py)."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import multiples as mu
from .. import valuation as val
from ..queries import NOT_AVAILABLE, fmt
from . import theme
from .common import FIN_TABLE, none_figure, pct, per_share


def _x(v: float | None) -> str:
    return NOT_AVAILABLE if v is None else f"{v:,.1f}x"


def _nm(value: float | None, reason: str, show) -> str:
    """A value, or 'not meaningful' with the reason."""
    return show(value) if value is not None else reason


def comparison_table(c: val.TerminalCheck) -> dbc.Table:
    """Both methods side by side, the row headers saying what each figure is."""
    g, e = c.gordon, c.exit
    ebit_exit = (e.terminal_value / c.ebit5 if e is not None and c.ebit5 > 0 else None)
    exit_na = c.exit_reason if e is None else ""
    n = g.last_year
    flat = g.ronic_rule and abs(g.ronic - g.discount_rate) <= 1e-12
    no_growth = (f"{val.NOT_MEANINGFUL}: with RONIC at the WACC, growth does not move the "
                 "terminal value" if flat else
                 f"{val.NOT_MEANINGFUL}: no growth below the WACC gives this value")
    rows = [
        (f"Terminal value at the end of year {n}", fmt(g.terminal_value, "usd"),
         fmt(e.terminal_value, "usd") if e else exit_na),
        ("Terminal growth", pct(g.terminal_growth, 2) + " (slider)",
         (pct(e.growth, 2) + " (implied)" if e.growth is not None else no_growth)
         if e else exit_na),
        (f"EV/EBITDA at the end of year {n}",
         _nm(c.implied_ev_ebitda, c.implied_ev_ebitda_reason, _x) + (" (implied)" if c.implied_ev_ebitda else ""),
         _x(e.multiple) + " (peers' median)" if e else exit_na),
        (f"EV/EBIT at the end of year {n}",
         _nm(c.implied_ev_ebit, c.implied_ev_ebit_reason, _x) + (" (implied)" if c.implied_ev_ebit else ""),
         (_x(ebit_exit) + " (implied)" if ebit_exit is not None else
          f"{val.NOT_MEANINGFUL}: year-{n} EBIT is not positive") if e else exit_na),
        ("Terminal value today", fmt(g.pv_terminal, "usd"), fmt(e.pv_terminal, "usd") if e else exit_na),
        ("Share of enterprise value in the terminal value", pct(g.terminal_share),
         pct(e.terminal_share) if e else exit_na),
        ("Enterprise value", fmt(g.enterprise_value, "usd"), fmt(e.enterprise_value, "usd") if e else exit_na),
        ("Value per share", per_share(g.per_share), per_share(e.per_share) if e else exit_na),
    ]
    head = html.Thead(html.Tr([html.Th(f"End of year {n}"), html.Th("Perpetuity growth", className="text-end"),
                               html.Th("Exit multiple", className="text-end")]))
    body = [html.Tr([html.Th(k, scope="row")] + [
        html.Td(v, className="text-end" + (" text-muted" if not v[:1] in "$-0123456789" else ""))
        for v in (a, b)]) for k, a, b in rows]
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-exit-table")


def basis_items(c: val.TerminalCheck, a: val.Assumptions, em: mu.ExitMultiple | None) -> list:
    last = c.gordon.years[-1]
    rev5, n = last.revenue, last.t
    items = [(f"Year-{n} EBIT = revenue x operating margin",
              f"{fmt(rev5, 'usd')} x {pct(last.margin, 2)} = {fmt(c.ebit5, 'usd')}")]
    if c.ebitda5 is None:
        items.append((f"Year-{n} EBITDA", f"{val.NOT_MEANINGFUL}: {c.da_share.how}"))
    else:
        items.append((f"Year-{n} EBITDA = EBIT + D&A share x revenue",
                      f"{fmt(c.ebit5, 'usd')} + {pct(c.da_share.value, 2)} x {fmt(rev5, 'usd')} = "
                      f"{fmt(c.ebitda5, 'usd')}; D&A share: {c.da_share.how}"))
    if em is not None:
        items.append(("Exit multiple", em.reason + ". Plain EV/EBITDA, no lease adjustment: the "
                      "DCF's free cash flow is after the rent."))
    return items


# Cell labels: whichever of the two inks contrasts more with the cell's
# fill; on this scale the worse case is 4.59:1 (tests/test_app_terminal.py).
DARK_INK, LIGHT_INK = (theme.colour("dark", "scale-ink-dark"), theme.colour("dark", "scale-ink-light"))


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _luminance(rgb) -> float:
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str | tuple, b: str | tuple) -> float:
    """WCAG contrast ratio of two colours (hex or 0-1 RGB)."""
    la, lb = (_luminance(_rgb(x) if isinstance(x, str) else x) for x in (a, b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def scale_colour(stops: list[list], f: float) -> tuple[float, float, float]:
    """The colour a 0-1 position takes on a Plotly colourscale (straight-line in RGB)."""
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if f <= p1:
            w = 0.0 if p1 == p0 else (f - p0) / (p1 - p0)
            return tuple(x + (y - x) * w for x, y in zip(_rgb(c0), _rgb(c1)))
    return _rgb(stops[-1][1])


def cell_ink(stops: list[list], f: float) -> str:
    rgb = scale_colour(stops, f)
    return DARK_INK if contrast(DARK_INK, rgb) >= contrast(LIGHT_INK, rgb) else LIGHT_INK


def exit_grid_figure(c: val.TerminalCheck, dark: bool = True) -> go.Figure:
    """Value per share at each WACC (rows) and exit multiple (columns)."""
    grid = c.grid
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    stops = theme.scale(name)
    xs = [f"{m:,.1f}x" for m in grid.multiples]
    ys = [pct(r, 2) for r in grid.rates]
    fig = go.Figure(go.Heatmap(
        x=xs, y=ys, z=grid.values, colorscale=stops, name="Value per share",
        showscale=False, xgap=2, ygap=2,
        hovertemplate="WACC %{y}<br>Exit multiple %{x} EBITDA<br>Value $%{z:,.2f} a share"
                      "<extra></extra>"))
    cells = [v for row in grid.values for v in row]
    lo, hi = min(cells), max(cells)
    for i, row in enumerate(grid.values):
        for j, v in enumerate(row):
            f = 0.5 if hi == lo else (v - lo) / (hi - lo)
            fig.add_annotation(x=xs[j], y=ys[i], text=per_share(v), showarrow=False,
                               font=dict(color=cell_ink(stops, f), size=theme.px(t["text-xs"])))
    mid_r, mid_m = len(ys) // 2, len(xs) // 2
    fig.add_shape(type="rect", x0=mid_m - 0.5, x1=mid_m + 0.5, y0=mid_r - 0.5, y1=mid_r + 0.5,
                  line=dict(color=t["text"], width=3))
    fig.update_layout(
        template=theme.plotly_template(name, "raised"), height=320,
        margin=dict(l=0, r=0, t=56, b=0),
        xaxis=dict(title=dict(text="Exit multiple of year-5 EBITDA", standoff=6), type="category",
                   side="top", fixedrange=True),
        yaxis=dict(title=dict(text="WACC", standoff=10), type="category", autorange="reversed",
                   automargin=True, fixedrange=True))
    return fig


def terminal_block(con, inputs: val.Inputs, overrides: dict, peer_tickers: list[str],
                   dark: bool = True) -> tuple[list, go.Figure]:
    """The text and table above the grid, and the grid, for the current sliders."""
    a = inputs.assumptions(overrides)
    if (inputs.risk_free is None or inputs.base is None or a is None
            or a.discount_rate <= a.terminal_growth):
        return ([html.P("The cross-check appears once the DCF above can run.", className="small")],
                none_figure(dark, "raised"))
    em = None
    if peer_tickers:
        em = mu.exit_multiple(mu.value(con, inputs.ticker, peer_tickers).peers)
        multiple, reason = em.value, em.reason
    else:
        multiple, reason = None, (f"{NOT_AVAILABLE}: the filings give too few ratios to find "
                                  "peers for this company")
    c = val.terminal_check(inputs.base, a, inputs.da_share, multiple, reason)
    alert = c.differs
    parts = [
        comparison_table(c),
        html.P(c.sentence(), id="dcf-exit-note",
               className="small mb-2" + (" fw-semibold" if alert else "")),
        html.Ul([html.Li([html.Span(k + ": ", className="fw-semibold"), v])
                 for k, v in basis_items(c, a, em)], className="small mb-2 ps-3", id="dcf-exit-basis"),
    ]
    if c.grid is None:
        parts.append(html.P(f"No grid: {c.exit_reason}.", className="small"))
        return parts, none_figure(dark, "raised")
    parts.append(html.P(
        f"Grid: value per share with the terminal value at the exit multiple, the WACC "
        f"{pct(min(c.grid.rates), 2)} to {pct(max(c.grid.rates), 2)} (rows) and the peers' "
        f"median {_x(c.exit_multiple)} x {1 + min(val.EXIT_STEPS):g} to {1 + max(val.EXIT_STEPS):g} (columns); outlined: the sliders and the "
        "median.", className="small text-muted mb-1"))
    return parts, exit_grid_figure(c, dark)


def register(app, db, peer_tickers) -> None:
    """The block's callback: redrawn on every slider move and theme switch.
    peer_tickers(ticker) gives the nearest peers (the app's fitted model)."""
    from dash import Input, Output

    from .dcf import DCF_IN, overrides_from_sliders
    from .theme import theme_name

    @app.callback(Output("dcf-exit-box", "children"), Output("dcf-exit-grid", "figure"),
                  Input("ticker", "value"), *DCF_IN, Input("theme-light", "value"))
    def _dcf_exit(ticker, values, mid, sbc, synth, ronic, fade, light):
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        return terminal_block(con, inputs, overrides_from_sliders(values, mid, sbc, inputs, synth, ronic, fade),
                              peer_tickers(ticker),
                              dark=theme_name(light) == "dark")
