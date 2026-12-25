"""The football field of the DCF card: one horizontal bar of value per share
per method (the DCF across its sensitivity grid, the four peer multiples of
multiples.py and the 52-week traded range), the base DCF and the latest close
as vertical lines, and under it the table that bridges every bar from
enterprise value to a value per share.

Colours come from the design tokens (theme.py): the DCF in the accent blue,
the peer multiples in chart-1 amber and the traded range in the neutral band
grey; every row is also named on the axis, so the colour is never the only
cue. Medians and the base case are drawn as a tick in the text colour."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import multiples as mu
from .. import valuation as val
from ..queries import fmt
from . import theme
from .common import FIN_TABLE, none_figure, per_share

KIND_COLOUR = {"dcf": "accent", "multiple": "chart-1", "traded": "chart-band"}
KIND_NAME = {"dcf": "DCF", "multiple": "Peer multiples", "traded": "Traded price"}


def football_figure(rows: list[mu.Range], base: float | None, close: float | None,
                    close_date: str | None, dark: bool = True) -> go.Figure:
    """Horizontal bars from low to high per method, top to bottom in the order
    given; a method with no bar is named with its reason on its own row."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    labels = [r.label for r in rows]
    fig = go.Figure()
    # Invisible points put every row on the axis, also the rows without a bar.
    drawn = [x for r in rows if r.low is not None for x in (r.low, r.high)]
    fig.add_trace(go.Scatter(y=labels, x=[min(drawn) if drawn else 0] * len(labels), mode="markers",
                             marker=dict(opacity=0), showlegend=False, hoverinfo="skip"))
    for kind in ("dcf", "multiple", "traded"):
        rs = [r for r in rows if r.kind == kind and r.low is not None]
        if not rs:
            continue
        fig.add_trace(go.Bar(
            y=[r.label for r in rs], x=[r.high - r.low for r in rs], base=[r.low for r in rs],
            orientation="h", name=KIND_NAME[kind], marker=dict(color=t[KIND_COLOUR[kind]],
                                                               line=dict(width=0)),
            width=0.55, customdata=[[r.low, r.high, r.detail] for r in rs],
            hovertemplate="<b>%{y}</b><br>$%{customdata[0]:,.2f} to $%{customdata[1]:,.2f}"
                          "<br>%{customdata[2]}<extra></extra>"))
    # A range of one peer has no width: a diamond in the bar's colour marks it.
    points = [r for r in rows if r.low is not None and r.low == r.high]
    for kind in ("dcf", "multiple", "traded"):
        ps = [r for r in points if r.kind == kind]
        if ps:
            fig.add_trace(go.Scatter(
                y=[r.label for r in ps], x=[r.low for r in ps], mode="markers", showlegend=False,
                name=f"{KIND_NAME[kind]}, one peer",       # named in the data table
                marker=dict(symbol="diamond", size=13, color=t[KIND_COLOUR[kind]],
                            line=dict(width=2, color=t["raised"])),
                customdata=[[r.low, r.high, r.detail] for r in ps],
                hovertemplate="<b>%{y}</b><br>$%{x:,.2f} (one peer)<br>%{customdata[2]}"
                              "<extra></extra>"))
    mids = [r for r in rows if r.mid is not None and r.low is not None and r.low != r.high]
    if mids:
        fig.add_trace(go.Scatter(
            y=[r.label for r in mids], x=[r.mid for r in mids], mode="markers",
            name="Median (base case for the DCF)",
            marker=dict(symbol="line-ns", size=22, line=dict(width=3, color=t["text"])),
            hovertemplate="<b>%{y}</b><br>Median $%{x:,.2f}<extra></extra>"))
    for r in rows:
        if r.low is None:
            fig.add_annotation(y=r.label, x=0, xref="paper", xanchor="left", showarrow=False,
                               text=r.reason, font=dict(color=t["muted"], size=theme.px(t["text-sm"])),
                               hovertext=r.detail)
    if base is not None:
        fig.add_vline(x=base, line=dict(color=t["accent"], width=2, dash="dash"))
        fig.add_annotation(x=base, y=1, yref="paper", yanchor="bottom", showarrow=False,
                           text=f"DCF ${base:,.2f}", font=dict(color=t["text"]))
    if close is not None:
        fig.add_vline(x=close, line=dict(color=t["text"], width=2))
        fig.add_annotation(x=close, y=1.08, yref="paper", yanchor="bottom", showarrow=False,
                           text=f"Close ${close:,.2f}" + (f" ({close_date})" if close_date else ""),
                           font=dict(color=t["text"]))
    fig.update_layout(
        template=theme.plotly_template(name, "raised"), height=110 + 44 * len(rows),
        margin=dict(l=0, r=10, t=52, b=40), barmode="overlay", bargap=0.4,
        legend=dict(orientation="h", y=-0.1, yanchor="top", x=0),
        xaxis=dict(tickprefix="$", zeroline=True),
        yaxis=dict(categoryorder="array", categoryarray=labels, autorange="reversed",
                   automargin=True),
        hovermode="closest")
    return fig


def _usd(x: float | None) -> str:
    return fmt(x, "usd")


def _three(points, f) -> str:
    return " / ".join(f(p) for p in points)


def _claims(c: mu.Financials, m: mu.Method) -> str:
    """Debt + preferred + noncontrolling interests - cash - short-term
    investments, with the leases where EV/EBITDA counts them (bridge.py)."""
    claims = c.claims(m)
    text = f"-{_usd(claims)}" if claims >= 0 else f"+{_usd(-claims)}"
    return text + (" incl. leases" if c.counts_leases(m) else "")


def bridge_table(v: mu.Valuation) -> dbc.Table:
    """Every multiple's low / median / high, from the peers' multiple to a
    value per share; a method without a bar gives its reason instead."""
    c = v.company
    head = html.Thead(html.Tr([html.Th(h, className="text-end" if i else "") for i, h in enumerate(
        ["Method (low / median / high)", "Peer multiple", "Company figure", "Implied EV",
         "Less net claims (bridge)", "Equity value", "Shares", "Per share"])]))
    body = []
    for b in v.bars:
        m = b.method
        if not b.plotted:
            body.append(html.Tr([html.Td(m.label), html.Td(f"{b.status}: {b.reason}", colSpan=7,
                                                           className="text-muted")],
                                className="mult-nm"))
            continue
        pts = (b.low, b.median, b.high)
        fig = f"${b.company_figure:,.2f} a share" if m.figure == "eps_diluted" else _usd(b.company_figure)
        if m.enterprise:
            cells = [_three(pts, lambda p: f"{p.multiple:,.1f}x"), fig,
                     _three(pts, lambda p: _usd(p.enterprise_value)),
                     _claims(c, m),
                     _three(pts, lambda p: _usd(p.equity_value)), fmt(c.shares, "shares")]
        else:
            cells = [_three(pts, lambda p: f"{p.multiple:,.1f}x"), fig,
                     "equity multiple: no EV step", "", "", ""]
        cells.append(_three(pts, lambda p: per_share(p.per_share)))
        body.append(html.Tr([html.Td(m.label)] + [html.Td(x, className="text-end") for x in cells]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="mult-bridge")


def _peer_line(v: mu.Valuation) -> str:
    names = ", ".join(p.ticker + (f" (close ${p.price:,.2f})" if p.price is not None else
                                  " (no stored close)") for p in v.peers)
    return (f"Peers: the five nearest by financial profile, {names}; closes on or before "
            f"{v.as_of}, figures from each latest 10-K, shares from the cover page. EBITDA is "
            "derived as operating income + depreciation and amortization. A peer with a missing "
            "or negative figure is left out of that range; hover a bar for each peer's multiple.")


def football(con, inputs: val.Inputs, overrides: dict[str, float | None], peer_tickers: list[str],
             dark: bool = True) -> tuple[go.Figure, list]:
    """The figure and the text under it for the current sliders."""
    v = mu.value(con, inputs.ticker, peer_tickers)
    dcf_row, base = None, None
    a = inputs.assumptions(overrides)
    if inputs.base is not None and a is not None and a.discount_rate > a.terminal_growth:
        base = val.dcf(inputs.base, a).per_share
        dcf_row = mu.dcf_range(val.sensitivity(inputs.base, a).values, base)
    rows = mu.football_field(v.bars, dcf_row, mu.traded_range(con, inputs.ticker))
    if dcf_row is None:
        rows.insert(0, mu.Range("DCF (sensitivity grid)", "dcf", None, None,
                                reason="not available: the DCF above cannot run",
                                detail="The DCF needs every input; see the note above."))
    if not peer_tickers:
        return none_figure(dark, "raised"), [html.P(
            "No peers: the filings give too few ratios to compare this company (see Nearest "
            "peers), so there are no peer multiples.", className="small")]
    fig = football_figure(rows, base, inputs.price, inputs.price_date, dark)
    notes = [html.P(_peer_line(v), className="small mb-2", id="mult-peers")]
    if inputs.price is None:
        notes.append(html.P("No stored price for this company, so no close line and no 52-week "
                            "range.", className="small mb-2"))
    return fig, notes + [bridge_table(v)]
