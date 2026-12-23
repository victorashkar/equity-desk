"""Dash app: the Screener tab (range filters over the latest fiscal year of every
company), the Company view (statements, ratios, valuation snapshot, chart with
indicators, the nearest peers by financial profile with the reason for each,
and a DCF with assumption sliders, sensitivity grid, peer check and a 3D value
surface with the price drawn as a plane, surface.py),
the Watchlist tab (named lists of stocks, ETFs and crypto with their changes and
a sparkline), the Library tab (10-K and 10-Q filings with their dates and links,
and a TF-IDF search over their passages), the Ask tab (the cited assistant,
assistant.py, whose answers can be saved to the memory), the Memory tab (similar
past cases with what happened next, cases.py, and the notes and analyses kept
in the research memory, memory.py), the Graph tab (the whole memory as an
interactive 2D/3D graph with colour themes, a 'grow' playback and a guided
tour, graph_view.py and assets/graph_view.js), the Learn tab (six short lessons
whose worked examples are computed from the stored data and checked against the
app's own figures, learn.py) with an 'explain' action on every statement line
and ratio that answers in the assistant's cited mode, the Community tab (local
accounts, discussion threads on companies and filings, and the private-beta
waitlist, community.py), and a dark/light theme switch the browser remembers.

Run:  python -m equity_desk.app   then open http://127.0.0.1:8050
"""

from __future__ import annotations

import argparse
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import duckdb
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import (ALL, Dash, Input, Output, State, clientside_callback, ctx, dash_table, dcc,
                  html, no_update)
from dash.exceptions import PreventUpdate

from . import assistant as asst
from . import cases as cs
from . import community as cm
from . import config, queries
from . import graph_view as gv
from . import learn
from . import memory as mem
from . import library as lib
from . import peers as pr
from . import search as srch
from . import surface as sf
from . import screener as scr
from . import indicators as ind
from . import valuation as val
from . import watchlist as wl
from .queries import fmt

NOTICE = ("Research and education only. Not investment advice. Figures come from SEC filings "
          "and public price feeds as of the retrieval dates below; missing figures are shown as "
          "missing, never estimated.")

STATEMENTS = [("income", "Income statement"), ("balance", "Balance sheet"),
              ("cashflow", "Cash flow"), ("per_share", "Per share")]


def explain_button(kind: str, key: str) -> html.Button:
    """The 'explain' action on a statement line or ratio (learn.explain)."""
    return html.Button("explain", id={"type": "explain", "kind": kind, "key": key},
                       n_clicks=0, className="explain-btn", title="Explain this figure, with sources")


def statement_table(lines: list[queries.Line], years: list[int]) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Line item")] + [html.Th(f"FY{y}", className="text-end")
                                                           for y in years]))
    body = []
    for line in lines:
        cells = [html.Td([html.Span(line.label, title=line.explain, className="explain"),
                          explain_button("concept", line.concept)])]
        for y in years:
            missing = line.values[y] == queries.NOT_AVAILABLE
            cells.append(html.Td(line.values[y], title=f"Source: {line.sources[y]}",
                                 className="text-end" + (" text-muted fst-italic" if missing else "")))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], size="sm", hover=True, className="fin-table")


def ratio_table(rows: list[dict], years: list[int]) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Ratio")] + [html.Th(f"FY{y}", className="text-end")
                                                       for y in years]))
    body = [html.Tr([html.Td([html.Span(r["label"], title=r["formula"], className="explain"),
                              explain_button("ratio", r["ratio"])])] +
                    [html.Td(r["values"].get(y, queries.NOT_AVAILABLE), className="text-end")
                     for y in years]) for r in rows]
    return dbc.Table([header, html.Tbody(body)], size="sm", hover=True, className="fin-table")


_SIC_RELATION_TEXT = {"sic4": "same SIC code", "sic2": "same SIC major group", None: "different"}


def peers_card(model: pr.PeerModel, ticker: str) -> dbc.Card:
    """The nearest peers by cosine similarity of standardised ratios (peers.py),
    each with its score, shared SIC and the ratios that make the two alike."""
    header = dbc.CardHeader(["Nearest peers by financial profile ", html.Span(
        f"(cosine similarity of {len(model.scales)} standardised ratios, latest fiscal year; "
        f"hover a row for the full reason)", className="small text-muted")])
    rows = pr.peer_table(model, ticker)
    if not rows:
        n = len(model.z.get(ticker, {}))
        return dbc.Card([header, dbc.CardBody(
            f"No peers: the filings give {n} of the {len(model.scales)} ratios for this company's "
            f"latest fiscal year, and a comparison needs at least {model.min_shared} that both "
            "companies report. Missing ratios are not filled in.", className="small")])
    head = html.Thead(html.Tr([html.Th(h) for h in
                               ("#", "Peer", "Industry (SIC)", "SIC", "Similarity", "Most alike on")]))
    body = [html.Tr([html.Td(r["rank"]),
                     html.Td(dcc.Link(f"{r['ticker']} {r['name']}", href=f"/?ticker={r['ticker']}")),
                     html.Td(f"{r['industry']} ({r['sic']})"),
                     html.Td(_SIC_RELATION_TEXT[r["sic_relation"]]),
                     html.Td(f"{r['similarity']:.2f}", className="text-end"),
                     html.Td(", ".join(r["top_ratios"]))], title=r["reason"])
            for r in rows]
    return dbc.Card([header, dbc.CardBody(dbc.Table([head, html.Tbody(body)], size="sm", hover=True,
                                                    className="fin-table mb-0"))])


def snapshot_card(snap: dict | None, cov: queries.Coverage | None = None) -> dbc.Card:
    if snap is None:
        text = "No price for this company in the stored data, so its close, market cap, P/E, " \
               "EV/EBIT and free cash flow yield are not available."
        if cov is not None:
            text += " " + cov.price_sentence()
        return dbc.Card([dbc.CardHeader("Valuation snapshot"),
                         dbc.CardBody(text, className="small", id="snapshot-none")])
    items = [
        ("Close", f"${snap['price']:.2f} on {snap['price_date']}"),
        ("Shares outstanding", f"{fmt(snap['shares'], 'shares')} (cover page, {snap['shares_as_of']})"),
        ("Market cap", fmt(snap["market_cap"], "usd")),
        ("Enterprise value", fmt(snap["enterprise_value"], "usd")),
        (f"P/E (FY{snap['fiscal_year']} diluted EPS)", fmt(snap["pe"], "x")),
        (f"EV / EBIT (FY{snap['fiscal_year']})", fmt(snap["ev_ebit"], "x")),
        ("Free cash flow yield", fmt(snap["fcf_yield"], "pct")),
    ]
    return dbc.Card([
        dbc.CardHeader("Valuation snapshot"),
        dbc.CardBody(html.Dl([x for k, v in items for x in (html.Dt(k), html.Dd(v))],
                             className="snapshot mb-0")),
    ])


# ---------------------------------------------------------------- DCF card

def _pct(x: float | None, digits: int = 1) -> str:
    return queries.NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def _per_share(x: float | None) -> str:
    return queries.NOT_AVAILABLE if x is None else f"${x:,.2f}"


def dcf_sliders() -> html.Div:
    """One slider per assumption, in percent. Hover a label for its meaning;
    the line under each slider says how the company's default was derived."""
    rows = []
    for s in val.SPECS:
        lo, hi = round(s.low * 100, 2), round(s.high * 100, 2)
        rows.append(html.Div([
            html.Span(s.label, title=s.explain, className="explain small fw-semibold"),
            dcc.Slider(id={"type": "dcf", "key": s.key}, min=lo, max=hi, step=round(s.step * 100, 3),
                       value=None, updatemode="drag", marks={lo: f"{lo:g}%", hi: f"{hi:g}%"},
                       tooltip={"placement": "bottom", "always_visible": True}),
            html.Div(id={"type": "dcf-how", "key": s.key}, className="small text-muted mb-2"),
        ]))
    return html.Div(rows)


def slider_state(inputs: val.Inputs) -> tuple[list, list]:
    """Slider values (percent, None where no default exists) and the
    'Default: ...' line under each, in the order of val.SPECS."""
    values, hows = [], []
    for s in val.SPECS:
        d = inputs.defaults[s.key]
        values.append(None if d.value is None else round(d.value * 100, 4))
        hows.append(f"Default {_pct(d.value)}: {d.how}" if d.value is not None else d.how)
    return values, hows


def _grid_table(grid: val.Grid) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Discount rate (rows), terminal growth (columns)")] +
                                [html.Th(_pct(g), className="text-end") for g in grid.growths]))
    body = []
    mid_r, mid_g = len(grid.rates) // 2, len(grid.growths) // 2
    for i, r in enumerate(grid.rates):
        cells = [html.Th(_pct(r))]
        for j, v in enumerate(grid.values[i]):
            cls = "text-end" + (" fw-bold table-active" if (i, j) == (mid_r, mid_g) else "")
            cells.append(html.Td(_per_share(v) if v is not None else "rate <= growth", className=cls))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], size="sm", className="fin-table", id="dcf-grid")


def _peer_block(pc: val.PeerCheck) -> html.Div:
    if not pc.peers:
        return html.P("No other company has a stored price, so there is no peer check.",
                      className="small text-muted")
    peers = ", ".join(f"{p['ticker']} (P/E {fmt(p['pe'], 'x')}, EV/EBIT {fmt(p['ev_ebit'], 'x')})"
                      for p in pc.peers)
    items = [
        ("Peers", f"{peers}. Basis: {pc.basis}."),
        ("Median P/E x own diluted EPS", f"{fmt(pc.median_pe, 'x')} -> {_per_share(pc.value_from_pe)}"),
        ("Median EV/EBIT x own operating income, less net debt, per share",
         f"{fmt(pc.median_ev_ebit, 'x')} -> {_per_share(pc.value_from_ev_ebit)}"),
    ]
    return html.Dl([x for k, v in items for x in (html.Dt(k), html.Dd(v))], className="snapshot mb-0")


def dcf_panel(inputs: val.Inputs, overrides: dict[str, float | None], con=None) -> html.Div:
    """Everything right of the sliders, recomputed on every slider move.
    `overrides` are fractions keyed by assumption (None = use the default)."""
    parts = []
    if inputs.is_financial:
        parts.append(dbc.Alert(
            f"SIC {inputs.sic} is a bank, insurer or other financial company. A free cash flow "
            "DCF does not suit it: borrowing and lending are its business, so debt is not "
            "financing and capex says little. Read the result with that in mind.",
            color="warning", className="small py-2"))
    if inputs.risk_free is None:
        parts.append(html.P("No 10-year Treasury yield is stored, so there is no discount rate.",
                            className="small"))
        return html.Div(parts)
    a = inputs.assumptions(overrides)
    erp = overrides.get("equity_risk_premium") or inputs.defaults["equity_risk_premium"].value
    parts.append(html.P(
        f"Discount rate = 10-year Treasury {_pct(inputs.risk_free, 2)} (par yield, "
        f"{inputs.risk_free_date}) + equity risk premium {_pct(erp, 2)} = "
        f"{_pct(inputs.risk_free + erp, 2)}.", className="small mb-2"))
    if inputs.base is None:
        parts.append(html.P("The DCF is not available: the latest filing lacks "
                            + ", ".join(m.replace("_", " ") for m in inputs.missing_base)
                            + ". These are never filled in with zero.", className="small"))
        return html.Div(parts)
    if a is None:
        need = [s.label.lower() for s in val.SPECS
                if inputs.defaults[s.key].value is None and overrides.get(s.key) is None]
        parts.append(html.P("Set " + ", ".join(need) + " with the slider to run the DCF; the "
                            "filings give no default (see the note under the slider).",
                            className="small"))
        return html.Div(parts)
    try:
        r = val.dcf(inputs.base, a)
    except ValueError as e:
        parts.append(html.P(f"Not computed: {e}.", className="small"))
        return html.Div(parts)
    head = html.Thead(html.Tr([html.Th("USD m")] + [html.Th(f"Year {y.t}", className="text-end")
                                                    for y in r.years]))
    lines = [("Revenue", "revenue"), ("After-tax operating profit", "nopat"),
             ("Reinvestment", "reinvestment"), ("Free cash flow", "fcf"), ("Present value", "pv")]
    body = [html.Tr([html.Td(label)] + [html.Td(f"{getattr(y, k) / 1e6:,.0f}", className="text-end")
                                        for y in r.years]) for label, k in lines]
    parts.append(dbc.Table([head, html.Tbody(body)], size="sm", className="fin-table"))
    b = inputs.base
    summary = [
        ("Present value of years 1-5", fmt(r.pv_fcf, "usd")),
        (f"Terminal value {fmt(r.terminal_value, 'usd')}, today", fmt(r.pv_terminal, "usd")
         + f" ({_pct(r.terminal_share)} of enterprise value)"),
        ("Enterprise value", fmt(r.enterprise_value, "usd")),
        (f"Less debt, plus cash (FY{inputs.fiscal_year})",
         f"-{fmt(b.total_debt, 'usd')} +{fmt(b.cash, 'usd')}"),
        ("Equity value", fmt(r.equity_value, "usd")),
        (f"Shares outstanding (cover page, {inputs.shares_as_of})", fmt(b.shares, "shares")),
        ("DCF value per share", _per_share(r.per_share)),
    ]
    if inputs.price is not None:
        summary.append((f"Close on {inputs.price_date}", f"${inputs.price:,.2f} (DCF value is "
                        f"{_pct(r.per_share / inputs.price - 1)} from the price)"))
    else:
        summary.append(("Close", f"{queries.NOT_AVAILABLE}: no stored price for this company, so "
                        "the DCF value is not compared with a price"))
    if a.reinvestment_rate > 0:
        summary.append(("Implied return on new investment (growth / reinvestment rate)",
                        _pct(a.revenue_growth / a.reinvestment_rate)))
    parts.append(html.Dl([x for k, v in summary for x in (html.Dt(k), html.Dd(v))],
                         className="snapshot", id="dcf-summary"))
    parts.append(html.H6("Sensitivity: value per share", className="mt-2"))
    parts.append(_grid_table(val.sensitivity(inputs.base, a)))
    if con is not None:
        parts.append(html.H6("Peer multiples cross-check", className="mt-2"))
        parts.append(_peer_block(val.peer_check(con, inputs)))
    return html.Div(parts)


SURFACE_VIEWS = [
    {"label": "Discount rate x terminal growth", "value": "rate_growth"},
    {"label": "Revenue growth x operating margin", "value": "growth_margin"},
]
# Sequential blue (light = low value, dark = high), a neutral grey price plane
# and one contrasting orange for where the price cuts the surface.
SURFACE_SCALE = [[0.0, "#cce3fd"], [0.5, "#338ced"], [1.0, "#0e3d7e"]]
PLANE_COLOUR, IMPLIED_COLOUR = "#9e9e9e", "#eb6834"


def _none_figure(dark: bool) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(template="plotly_dark" if dark else "plotly_white", height=80,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      margin=dict(l=0, r=0, t=0, b=0), xaxis_visible=False, yaxis_visible=False)
    return fig


def surface_figure(s: sf.Surface, price_date: str | None = None, dark: bool = True) -> go.Figure:
    """The value surface, the price plane, the line where they meet and the
    current assumptions as a marker. Axes in percent, value in dollars."""
    pct = lambda xs: [round(x * 100, 4) for x in xs]   # noqa: E731
    x, y = pct(s.ys), pct(s.xs)
    xl, yl = s.y_label, s.x_label
    fig = go.Figure()
    fig.add_trace(go.Surface(
        x=x, y=y, z=s.values, colorscale=SURFACE_SCALE, name="DCF value per share",
        colorbar=dict(title="Value per share ($)", thickness=12, len=0.7),
        hovertemplate=f"{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>Value $%{{z:,.2f}}<extra></extra>"))
    if s.price is not None:
        fig.add_trace(go.Surface(
            x=x, y=y, z=[[s.price] * len(x) for _ in y], name="Price plane", showlegend=True,
            colorscale=[[0, PLANE_COLOUR], [1, PLANE_COLOUR]], showscale=False, opacity=0.35,
            hovertemplate=f"Close ${s.price:,.2f}" + (f" on {price_date}" if price_date else "")
                          + "<extra></extra>"))
        lo, hi = min(s.ys), max(s.ys)
        pts = [(yi, xi) for xi, yi in zip(s.xs, s.implied) if yi is not None and lo <= yi <= hi]
        if pts:
            fig.add_trace(go.Scatter3d(
                x=[p[0] * 100 for p in pts], y=[p[1] * 100 for p in pts], z=[s.price] * len(pts),
                mode="lines", line=dict(color=IMPLIED_COLOUR, width=6),
                name="Value = price",
                hovertemplate=f"{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>Value = price<extra></extra>"))
    fig.add_trace(go.Scatter3d(
        x=[s.base_y * 100], y=[s.base_x * 100], z=[s.base_value], mode="markers",
        marker=dict(size=6, color=IMPLIED_COLOUR if dark else "#000000", symbol="diamond"),
        name="Current sliders",
        hovertemplate=f"Current sliders<br>{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>"
                      "Value $%{z:,.2f}<extra></extra>"))
    fig.update_layout(
        template="plotly_dark" if dark else "plotly_white", height=520,
        margin=dict(l=0, r=0, t=10, b=0), paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.02, x=0),
        scene=dict(xaxis_title=f"{xl} (%)", yaxis_title=f"{yl} (%)",
                   zaxis_title="Value per share ($)", camera=dict(eye=dict(x=1.6, y=-1.6, z=0.9))))
    return fig


def _dollars(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def surface_note(s: sf.Surface, price_date: str | None) -> str:
    """One paragraph under the 3D view: where the price lies against the surface."""
    cells = s.cells()
    if s.price is None:
        return (f"No stored price, so no price plane. The surface runs from "
                f"{_dollars(min(cells))} to {_dollars(max(cells))} a share.")
    share = s.share_above_price
    i = min(range(len(s.xs)), key=lambda k: abs(s.xs[k] - s.base_x))
    need = s.implied[i]
    lo, hi = min(s.ys), max(s.ys)
    parts = [f"Close {_per_share(s.price)} on {price_date}. The surface runs from "
             f"{_dollars(min(cells))} to {_dollars(max(cells))} a share; "
             f"{sum(v >= s.price for v in cells)} of its {len(cells)} points "
             f"({_pct(share)}) are worth at least the price."]
    if need is None:
        parts.append(f"At the current {s.x_label.lower()} of {_pct(s.base_x, 2)} no "
                     f"{s.y_label.lower()} gives the price.")
    else:
        where = "" if lo <= need <= hi else \
            f", outside the {_pct(lo, 2)} to {_pct(hi, 2)} shown"
        parts.append(f"At the current {s.x_label.lower()} of {_pct(s.base_x, 2)} the price "
                     f"needs {s.y_label.lower()} at {_pct(need, 2)}{where} (the slider says "
                     f"{_pct(s.base_y, 2)}).")
    parts.append("The orange line, where shown, is every pair at which the DCF equals the price; "
                 "the other four assumptions stay at the sliders.")
    return " ".join(parts)


def dcf_surface(inputs: val.Inputs, overrides: dict[str, float | None], view: str,
                dark: bool = True) -> tuple[go.Figure, str]:
    """The 3D view for the current sliders, or an empty figure and the reason."""
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None:
        return _none_figure(dark), "The 3D view appears once the DCF above can run."
    if a.discount_rate <= a.terminal_growth:
        return _none_figure(dark), "Not computed: the discount rate must be above terminal growth."
    s = sf.build(view, inputs.base, a, inputs.price)
    return surface_figure(s, inputs.price_date, dark), surface_note(s, inputs.price_date)


INDICATOR_OPTIONS = [
    {"label": f"{ind.SMA_OVERLAY}-day SMA", "value": "sma"},
    {"label": f"Bollinger bands ({ind.BOLLINGER_PERIOD}, {ind.BOLLINGER_K:g} sigma)", "value": "bollinger"},
    {"label": f"RSI ({ind.RSI_PERIOD}, Wilder)", "value": "rsi"},
    {"label": f"MACD ({ind.MACD_FAST}, {ind.MACD_SLOW}, {ind.MACD_SIGNAL})", "value": "macd"},
]
DEFAULT_INDICATORS = ["sma", "rsi", "macd"]
PRICE_HEIGHT, PANEL_HEIGHT = 420, 160


def company_data_line(ticker: str, cov: queries.Coverage, text_filings: int) -> str:
    """What is stored for one company. Every company has XBRL fundamentals;
    prices and filing text exist only for some, and the line says which."""
    price = ("daily prices stored" if ticker in cov.priced else
             f"no stored prices (only {len(cov.priced)} of the {cov.companies} companies have them), "
             "so the chart, valuation snapshot, price in the DCF and similar past cases are "
             "not available")
    text = (f"filing text of {text_filings} filing{'s' if text_filings != 1 else ''} in the Library"
            if text_filings else "no filing text loaded, so the Library and Ask tab have no "
            "passages for it")
    return f"Stored for {ticker}: XBRL fundamentals; {price}; {text}."


def no_price_figure(ticker: str, cov: queries.Coverage, dark: bool = True) -> go.Figure:
    """An empty chart that says why, instead of keeping another symbol's prices."""
    fig = _none_figure(dark)
    fig.update_layout(height=160, annotations=[dict(
        text=f"No stored price for {ticker}.<br>" + cov.price_sentence().replace(" and for ", "<br>and for "),
        xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False, font_size=13)])
    return fig


def price_figure(rows: list[tuple], symbol: str, dark: bool = True,
                 show: list[str] | tuple[str, ...] = tuple(DEFAULT_INDICATORS)) -> go.Figure:
    """Candlestick chart with optional overlays (SMA, Bollinger) on the price
    panel and one panel each below it for RSI and MACD."""
    show = set(show or ())
    panels = [p for p in ("rsi", "macd") if p in show]
    n_rows = 1 + len(panels)
    height = PRICE_HEIGHT + PANEL_HEIGHT * len(panels)
    fig = make_subplots(rows=n_rows, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                        row_heights=[PRICE_HEIGHT] + [PANEL_HEIGHT] * len(panels),
                        subplot_titles=[f"{symbol} daily"] + [
                            {"rsi": f"RSI ({ind.RSI_PERIOD})",
                             "macd": f"MACD ({ind.MACD_FAST}, {ind.MACD_SLOW}, {ind.MACD_SIGNAL})"}[p]
                            for p in panels])
    if rows:
        d, o, h, lo, c, _ = zip(*rows)
        fig.add_trace(go.Candlestick(x=d, open=o, high=h, low=lo, close=c, name=symbol), row=1, col=1)
        if "bollinger" in show:
            b = ind.bollinger(c)
            band = dict(color="rgba(150,150,150,0.8)", width=1)
            fig.add_trace(go.Scatter(x=d, y=b.upper, name="Upper band", line=band), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.lower, name="Lower band", line=band, fill="tonexty",
                                     fillcolor="rgba(150,150,150,0.10)"), row=1, col=1)
            fig.add_trace(go.Scatter(x=d, y=b.middle, name=f"SMA {ind.BOLLINGER_PERIOD}",
                                     line=dict(color="rgba(150,150,150,0.8)", width=1, dash="dot")),
                          row=1, col=1)
        if "sma" in show:
            fig.add_trace(go.Scatter(x=d, y=ind.sma(c, ind.SMA_OVERLAY), name=f"SMA {ind.SMA_OVERLAY}",
                                     line=dict(color="#f0a202", width=1.5)), row=1, col=1)
        for r, panel in enumerate(panels, start=2):
            if panel == "rsi":
                fig.add_trace(go.Scatter(x=d, y=ind.rsi(c), name=f"RSI {ind.RSI_PERIOD}",
                                         line=dict(color="#7e57c2", width=1.5)), row=r, col=1)
                for level in (ind.RSI_OVERSOLD, ind.RSI_OVERBOUGHT):
                    fig.add_hline(y=level, line=dict(color="gray", width=1, dash="dash"), row=r, col=1)
                fig.update_yaxes(range=[0, 100], tickvals=[ind.RSI_OVERSOLD, 50, ind.RSI_OVERBOUGHT],
                                 row=r, col=1)
            else:
                m = ind.macd(c)
                colors = ["#26a69a" if v is not None and v >= 0 else "#ef5350" for v in m.histogram]
                fig.add_trace(go.Bar(x=d, y=m.histogram, name="Histogram", marker_color=colors),
                              row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.macd, name="MACD",
                                         line=dict(color="#2962ff", width=1.5)), row=r, col=1)
                fig.add_trace(go.Scatter(x=d, y=m.signal, name="Signal",
                                         line=dict(color="#ff6d00", width=1.5)), row=r, col=1)
    fig.update_xaxes(rangeslider_visible=False)
    fig.update_layout(
        template="plotly_dark" if dark else "plotly_white",
        margin=dict(l=40, r=10, t=30, b=30), height=height, showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", hovermode="x unified",
    )
    fig.update_annotations(x=0.01, xanchor="left", font_size=13)
    return fig


UNIT_HINT = {"pct": "%", "x": "x"}


def screener_filters() -> html.Div:
    """One min/max pair per metric, grouped as growth, profitability, leverage
    and valuation. Percent metrics are typed in percent (15 = 15%)."""
    groups: dict[str, list] = {}
    for m in scr.METRICS:
        groups.setdefault(m.group, []).append(dbc.Row([
            dbc.Col(html.Label(m.label, className="small"), width=5),
            dbc.Col(dcc.Input(id={"type": "scr-min", "metric": m.key}, type="number", debounce=True,
                              placeholder="min", className="form-control form-control-sm"), width=3),
            dbc.Col(dcc.Input(id={"type": "scr-max", "metric": m.key}, type="number", debounce=True,
                              placeholder="max", className="form-control form-control-sm"), width=3),
            dbc.Col(html.Span(UNIT_HINT[m.kind], className="small text-muted"), width=1),
        ], className="g-1 mb-1 align-items-center"))
    blocks = [html.Div([html.H6(g, className="mt-2 mb-1")] + rows) for g, rows in groups.items()]
    return html.Div(blocks + [
        dcc.Checklist(id="scr-exclude-missing", inputClassName="me-1", className="small mt-2",
                      options=[{"label": "Drop companies whose value is not available for a "
                                         "filtered metric", "value": "exclude"}], value=[]),
        html.P("Otherwise a missing value never fails a filter: the company stays in the list "
               "and the cell reads 'not available'.", className="small text-muted mt-1"),
    ])


SCREENER_COLUMNS = (
    [{"name": "Ticker", "id": "ticker", "presentation": "markdown"},
     {"name": "Company", "id": "name"}, {"name": "Industry (SIC)", "id": "industry"},
     {"name": "Year", "id": "fiscal_year"}]
    + [{"name": m.label, "id": m.key} for m in scr.METRICS])


def screener_table() -> dash_table.DataTable:
    """Results table. Sorting is done on the server (sort_action='custom') so
    the numbers, not their formatted text, are compared and 'not available'
    always goes last."""
    missing_style = [{"if": {"filter_query": f'{{{m.key}}} = "{queries.NOT_AVAILABLE}"',
                             "column_id": m.key},
                      "fontStyle": "italic", "color": "var(--bs-secondary-color)"}
                     for m in scr.METRICS]
    return dash_table.DataTable(
        id="scr-table", columns=SCREENER_COLUMNS, data=[], sort_action="custom", sort_mode="single",
        sort_by=[], page_size=25, markdown_options={"link_target": "_self"},
        style_table={"overflowX": "auto"},
        # Bootstrap's colour-mode variables, so the table follows the theme switch.
        style_header={"backgroundColor": "var(--bs-tertiary-bg)", "color": "var(--bs-body-color)",
                      "fontWeight": "600", "whiteSpace": "normal", "height": "auto"},
        style_cell={"backgroundColor": "var(--bs-body-bg)", "color": "var(--bs-body-color)",
                    "border": "1px solid var(--bs-border-color)",
                    "fontSize": "0.8rem", "padding": "0.2rem 0.4rem", "textAlign": "right",
                    "fontVariantNumeric": "tabular-nums"},
        style_cell_conditional=[{"if": {"column_id": c}, "textAlign": "left"}
                                for c in ("ticker", "name", "industry")]
        + [{"if": {"column_id": "name"}, "maxWidth": "180px", "overflow": "hidden",
            "textOverflow": "ellipsis"},
           {"if": {"column_id": "industry"}, "maxWidth": "160px", "overflow": "hidden",
            "textOverflow": "ellipsis"}],
        style_data_conditional=missing_style,
    )


def screener_result(con, mins: list, maxs: list, exclude: list | None,
                    sort_by: list | None) -> tuple[list[dict], str]:
    """Body of the screener callback: bounds as typed (in the order of
    scr.METRICS), the drop-missing checkbox and the table's sort_by."""
    filters = [scr.Filter(m.key, scr.parse_bound(lo, m.kind), scr.parse_bound(hi, m.kind))
               for m, lo, hi in zip(scr.METRICS, mins, maxs)]
    key, desc = "ticker", False
    if sort_by:
        key, desc = sort_by[0]["column_id"], sort_by[0]["direction"] == "desc"
    all_rows = scr.universe(con)
    rows = scr.sort_rows(scr.apply_filters(all_rows, filters, bool(exclude)), key, desc)
    active = [f for f in filters if f.active]
    with_gap = sum(any(r.get(f.metric) is None for f in active) for r in rows)
    summary = f"{len(rows)} of {len(all_rows)} companies"
    if active:
        summary += (f" pass {len(active)} filter{'s' if len(active) > 1 else ''}; "
                    f"{with_gap} of them lack a value for a filtered metric")
    return scr.display_rows(rows), summary + ". Click a ticker for its Company view."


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


# ---------------------------------------------------------------- watchlists

SPARK_UP, SPARK_DOWN = "#26a69a", "#ef5350"   # the candlestick colours of the main chart


def _signed_pct(x: float) -> str:
    return f"{x * 100:+.2f}%"


def _close_text(close: float, asset_class: str) -> str:
    # Crypto pairs are quoted in USDT (a dollar stablecoin), stocks and ETFs in dollars.
    return f"{close:,.2f} USDT" if asset_class == "crypto" else f"${close:,.2f}"


def sparkline(q: wl.Quote, theme: str = DEFAULT_THEME) -> go.Figure:
    """One year of closes as a small line, green when the year is up and red
    when it is down (the signed 1-year change next to it says the same in text)."""
    ch = q.changes["1y"]
    first = ch.base_close if ch else q.spark_closes[0]
    colour = SPARK_UP if q.last_close >= first else SPARK_DOWN
    fig = go.Figure(go.Scatter(
        x=q.spark_dates, y=q.spark_closes, mode="lines", line=dict(color=colour, width=1.5),
        hovertemplate="%{x|%Y-%m-%d}: %{y:,.2f}<extra></extra>", name=q.symbol))
    fig.update_layout(template=THEMES[theme]["plotly"], height=36, width=150,
                      margin=dict(l=0, r=0, t=2, b=2), showlegend=False,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


def _change_cell(ch: wl.Change | None, asset_class: str) -> html.Td:
    if ch is None:
        return html.Td(queries.NOT_AVAILABLE, className="text-end text-muted fst-italic",
                       title="The stored history does not reach back this far.")
    tone = "text-success" if ch.pct > 0 else "text-danger" if ch.pct < 0 else ""
    return html.Td(_signed_pct(ch.pct), className=f"text-end {tone}",
                   title=f"Against the close of {_close_text(ch.base_close, asset_class)} "
                         f"on {ch.base_date}")


WATCHLIST_HEADERS = ["Symbol", "Class", "Last close", "1 day", "1 month", "1 year",
                     "Last 12 months", ""]


def watchlist_table(con, store: wl.WatchlistStore, name: str | None,
                    theme: str = DEFAULT_THEME, company_names: dict | None = None):
    """The entries of one list with last close, changes and sparkline."""
    if not name:
        return html.P("No watchlist yet. Type a name and press Create.", className="text-muted")
    symbols = store.symbols(name)
    if not symbols:
        return html.P(f"{name} is empty. Pick a stock, ETF or crypto pair and press Add.",
                      className="text-muted")
    names = company_names or {}
    rows = []
    for s in symbols:
        q = wl.quote(con, s)
        remove = html.Td(dbc.Button("Remove", id={"type": "wl-remove", "symbol": s}, size="sm",
                                    color="secondary", outline=True, className="py-0"))
        if q is None:
            rows.append(html.Tr([html.Td(s), html.Td("not stored", colSpan=6,
                                                     className="text-muted fst-italic"), remove]))
            continue
        label = html.Span(s, title=names.get(s, s), className="fw-semibold")
        rows.append(html.Tr([
            html.Td(label), html.Td(q.asset_class.upper() if q.asset_class == "etf"
                                    else q.asset_class.capitalize()),
            html.Td([_close_text(q.last_close, q.asset_class),
                     html.Div(str(q.last_date), className="small text-muted")],
                    className="text-end"),
            *[_change_cell(q.changes[k], q.asset_class) for k, _ in wl.PERIODS],
            html.Td(dcc.Graph(figure=sparkline(q, theme), config={"displayModeBar": False},
                              style={"height": "36px", "width": "150px"})),
            remove,
        ]))
    header = html.Thead(html.Tr([html.Th(h, className="text-end" if 2 <= i <= 5 else None)
                                 for i, h in enumerate(WATCHLIST_HEADERS)]))
    return dbc.Table([header, html.Tbody(rows)], size="sm", hover=True,
                     className="fin-table watchlist align-middle", id="wl-entries")


def watchlist_action(store: wl.WatchlistStore, trigger, selected: str | None,
                     name: str | None, symbol: str | None) -> tuple[str | None, str]:
    """Apply one button press. Returns the list to show next and a message;
    a refused request leaves the lists as they were and says why."""
    try:
        if trigger == "wl-create":
            new = store.create(name)
            return new, f"Created {new}."
        if not selected:
            raise wl.WatchlistError("Create a watchlist first.")
        if trigger == "wl-rename":
            new = store.rename(selected, name)
            return new, f"Renamed {selected} to {new}."
        if trigger == "wl-delete":
            store.delete(selected)
            rest = store.names()
            return (rest[0] if rest else None), f"Deleted {selected}."
        if trigger == "wl-add":
            store.add(selected, symbol)
            return selected, f"Added {symbol.upper()} to {selected}."
        if isinstance(trigger, dict) and trigger.get("type") == "wl-remove":
            store.remove(selected, trigger["symbol"])
            return selected, f"Removed {trigger['symbol']} from {selected}."
    except wl.WatchlistError as e:
        return selected, str(e)
    return selected, ""


def watchlist_controls(symbol_options: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Watchlists"),
        dcc.Dropdown(id="wl-select", clearable=False, placeholder="No watchlist yet"),
        dbc.InputGroup([
            dbc.Input(id="wl-name", placeholder="Name", maxLength=wl.MAX_NAME_LENGTH),
            dbc.Button("Create", id="wl-create", color="primary"),
            dbc.Button("Rename", id="wl-rename", color="secondary"),
        ], size="sm", className="mt-2"),
        dbc.Button("Delete this list", id="wl-delete", color="danger", outline=True, size="sm",
                   className="mt-2"),
        html.H6("Add a symbol", className="mt-3"),
        dcc.Dropdown(id="wl-symbol", options=symbol_options, placeholder="Stock, ETF or crypto"),
        dbc.Button("Add", id="wl-add", color="primary", size="sm", className="mt-2"),
        html.Div(id="wl-message", className="small mt-2", role="status"),
        html.P(["Changes compare the last stored close with the previous close (1 day), the "
                "close one calendar month and one year earlier, or the last close before that "
                "date when markets were shut. Prices are split-adjusted, not dividend-adjusted. "
                "Hover a change for the close it compares with."],
               className="small text-muted mt-3"),
    ])


LIBRARY_RESULTS = 10
EXCERPT_CHARS = 700


def library_controls(companies: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Search filing text"),
        dbc.InputGroup([
            dbc.Input(id="lib-query", type="search", debounce=True,
                      placeholder="e.g. supply chain concentration"),
            dbc.Button("Search", id="lib-go", color="primary"),
        ], size="sm"),
        dcc.Dropdown(id="lib-ticker", placeholder="All companies", className="mt-2",
                     options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                              for c in companies]),
        dbc.RadioItems(id="lib-form", value="all", inline=True, className="small mt-2",
                       options=[{"label": "10-K and 10-Q", "value": "all"},
                                {"label": "10-K", "value": "10-K"},
                                {"label": "10-Q", "value": "10-Q"}]),
        dcc.Dropdown(id="lib-section", placeholder="All sections", className="mt-2",
                     options=[{"label": label, "value": key}
                              for key, (label, _) in lib.SECTION_GROUPS.items()]),
        html.P("Passages are ranked by TF-IDF cosine similarity: words the query shares with "
               "a passage count more when they are rare across all filings. The score is "
               "between 0 and 1. Text comes from the latest 10-K and 10-Q of each company.",
               className="small text-muted mt-3"),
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
        return html.Div(f"Type a question or some words to search {len(index):,} passages.",
                        className="text-muted")
    sections = lib.SECTION_GROUPS[group][1] if group else None
    t = time.perf_counter()
    hits = index.search(query, k=LIBRARY_RESULTS, ticker=ticker,
                        form=None if form in (None, "all") else form, sections=sections)
    ms = (time.perf_counter() - t) * 1000
    head = html.Div(f"{len(hits)} best of {len(index):,} passages, searched in {ms:.1f} ms",
                    id="lib-count", className="small text-muted mb-2")
    if not hits:
        return html.Div([head, html.Div("No passage shares a word with this search. Try other "
                                        "words or remove a filter.")])
    cards = []
    for h in hits:
        p = h.passage
        text = p["text"] if len(p["text"]) <= EXCERPT_CHARS else p["text"][:EXCERPT_CHARS] + " ..."
        cards.append(dbc.Card(dbc.CardBody([
            html.Div([html.Span(f"{h.rank}. ", className="fw-bold"),
                      html.A(f"{p['ticker']} {p['form']} filed {p['filing_date']}", href=p["url"],
                             target="_blank"),
                      html.Span(f" | {p['section_label']} | accession {p['accession']} | "
                                f"score {h.score:.3f}", className="text-muted")],
                     className="small"),
            html.Div(text, className="small mt-1 passage-text"),
        ]), className="mb-2"))
    return html.Div([head] + cards)


ASK_EXAMPLES = [
    "What was Apple's revenue in fiscal 2024?",
    "Compare the operating margin of Microsoft and Coca-Cola",
    "What does Johnson & Johnson say about talc lawsuits?",
    "Why did Apple's Greater China net sales increase?",
    "Should I buy Walmart stock?",
]


def ask_controls(companies: list[dict], mode: str) -> html.Div:
    return html.Div([
        html.H6("Ask about the stored filings"),
        dbc.Textarea(id="ask-query", rows=3, placeholder=ASK_EXAMPLES[0]),
        dcc.Dropdown(id="ask-ticker", className="mt-2",
                     placeholder="Company (used when the question names none)",
                     options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                              for c in companies]),
        dbc.Button("Ask", id="ask-go", color="primary", size="sm", className="mt-2 me-2"),
        dbc.Button("Save answer to memory", id="ask-save", color="secondary", outline=True,
                   size="sm", className="mt-2"),
        html.Div(id="ask-save-message", className="small mt-2"),
        html.Div(f"Mode: {mode}", id="ask-mode", className="small text-muted mt-2"),
        html.P("Answers come only from the stored XBRL figures and filing passages. Every "
               "sentence cites its source: a figure by its XBRL tag (or ratio formula) and "
               "accession number, a passage by its accession number and section. An answer whose "
               "numbers or quotations are not in the cited sources is rejected. Questions about "
               "guidance, forecasts or investment advice get a fixed refusal.",
               className="small text-muted mt-3"),
        html.H6("Try", className="mt-3"),
        html.Ul([html.Li(q) for q in ASK_EXAMPLES], className="small ps-3"),
    ])


def _source_item(s: asst.Source) -> html.Li:
    head = [html.Span(f"[{s.id}] ", className="fw-bold"),
            html.A(s.title, href=s.url, target="_blank") if s.url else html.Span(s.title),
            html.Div(s.cite, className="text-muted")]
    if s.kind == "passage":
        text = s.passage_text or ""
        head.append(html.Div(text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS] + " ...",
                             className="passage-text mt-1"))
    return html.Li(head, className="mb-2")


def ask_result(ans: asst.Answer) -> html.Div:
    """The answer, one paragraph per sentence with its full citation, then the
    sources it was allowed to use and what the check found."""
    if not ans.question:
        return html.Div("Type a question and press Ask.", className="text-muted")
    badge = {"answered": ("answered", "success"), "refused": ("out of scope", "warning"),
             "not_found": ("not in the stored data", "secondary")}[ans.status]
    head = html.Div([dbc.Badge(badge[0], color=badge[1], className="me-2"),
                     html.Span(f"{ans.mode} | {ans.ms:.0f} ms", className="text-muted")],
                  id="ask-status", className="small mb-2")
    body = [html.P(asst.render(sent, ans.sources), className="mb-1")
            for sent in asst.answer_sentences(ans.text)]
    parts = [head, html.Div(body, id="ask-answer", className="ask-answer")]
    if ans.check is not None and ans.status == "answered":
        parts.append(html.Div(
            f"Source check passed: {ans.check.sentences} sentences, each cited; "
            f"{ans.check.numbers_checked} numbers, each found in a cited source.",
            className="small text-muted mt-2"))
    parts += [html.Div(n, className="small text-muted mt-1") for n in ans.notes]
    if ans.sources:
        parts += [html.H6("Sources retrieved", className="mt-3"),
                  html.Ul([_source_item(s) for s in ans.sources], className="small ps-3",
                          id="ask-sources")]
    return html.Div(parts)


# ---------------------------------------------------------------- memory tab

MEMORY_KINDS = [{"label": "Price setup (any stock, ETF or crypto pair)", "value": "price"},
                {"label": "Company-year valuation (on its 10-K filing date)", "value": "valuation"}]


def memory_symbol_options(indexes: cs.Indexes, kind: str) -> list[dict]:
    return [{"label": s, "value": s} for s in sorted({c.symbol for c in indexes[kind].cases})]


def memory_coverage(indexes: cs.Indexes, companies: int) -> str:
    """Which symbols have similar past cases at all: only those with prices."""
    price = sorted({c.symbol for c in indexes["price"].cases})
    years = sorted({c.symbol for c in indexes["valuation"].cases})
    return (f"Similar cases exist only where prices are stored: price setups for {len(price)} "
            f"symbols ({', '.join(price)}) and company-year valuations for {len(years)} of the "
            f"{companies} companies ({', '.join(years)}). The other {companies - len(years)} "
            "companies have no cases.")


def memory_controls(indexes: cs.Indexes, companies: int | None = None) -> html.Div:
    opts = memory_symbol_options(indexes, "price")
    return html.Div([
        html.H6("Find similar past cases"),
        dbc.RadioItems(id="mem-kind", options=MEMORY_KINDS, value="price", className="small"),
        dcc.Dropdown(id="mem-symbol", options=opts, value=opts[0]["value"], clearable=False,
                     className="mt-2"),
        html.P(memory_coverage(indexes, companies) if companies else "",
               className="small text-muted mt-1 mb-0", id="mem-coverage"),
        html.Div([html.Span("As of (empty = latest) ", className="small text-muted me-2"),
                  dcc.DatePickerSingle(id="mem-date", clearable=True, display_format="YYYY-MM-DD")],
                 className="mt-2"),
        dbc.Button("Find similar cases", id="mem-go", color="primary", size="sm", className="mt-2 me-2"),
        dbc.Button("Save this analysis", id="mem-save", color="secondary", size="sm",
                   outline=True, className="mt-2"),
        html.H6("Add a note", className="mt-4"),
        dbc.Textarea(id="mem-note", rows=3, placeholder="Attached to the case shown and its company"),
        dbc.Button("Add note", id="mem-note-add", size="sm", color="secondary", outline=True,
                   className="mt-2"),
        html.Div(id="mem-message", className="small mt-2"),
        html.P("Historical analysis only: what followed similar moments in the stored prices. "
               "Returns are price changes on split-adjusted closes, without dividends. Nothing "
               "here places an order or connects to a broker, and it is not investment advice.",
               className="small text-muted mt-3"),
    ])


def _ret(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.1%}"


def _feature_value(key: str, x: float | None) -> str:
    if x is None:
        return "not available"
    if key in ("rsi_14", "boll_pct_b", "ev_to_revenue"):
        return f"{x:.2f}"
    if key == "vol_1m":
        return f"{x:.1%}"
    return f"{x:+.1%}"


def memory_case_query(indexes: cs.Indexes, kind: str | None, symbol: str | None,
                      as_of: str | None) -> cs.Case | None:
    index = indexes[kind or "price"]
    if as_of:
        return index.on_or_before(symbol, date.fromisoformat(as_of[:10]))
    return index.latest(symbol)


def memory_result(r: cs.Result | None) -> html.Div:
    """The current case, the search time, the outcome statistics with their
    warnings, and the neighbours with what happened after each."""
    if r is None:
        return html.Div("No case for that symbol on or before that date.", className="text-muted")
    spec = cs.KINDS[r.query.kind]
    q = r.query
    head = html.Div([
        html.H6(f"Current case: {q.label}", className="mb-1"),
        html.Div(" | ".join(f"{f.label} {_feature_value(f.key, q.features.get(f.key))}"
                            for f in spec["features"]), className="small text-muted"),
        html.Div(f"Searched {r.eligible:,} past {spec['label']}s known by {q.date.isoformat()} "
                 f"in {r.ms:.1f} ms; {len(r.neighbours)} nearest kept (at most one per symbol "
                 f"within {cs.MIN_GAP_DAYS} days).", id="mem-latency", className="small mt-1"),
    ])
    warnings = [dbc.Alert(s.warning, color="warning", className="py-1 px-2 small mb-1")
                for s in r.stats.values() if s.warning]
    stat_head = html.Thead(html.Tr([html.Th(h) for h in (
        "Horizon", "Cases", "Average", "Median", "Win rate", "Worst", "Best", "Symbols",
        "Base rate: average", "Base rate: win rate")]))
    stat_rows = [html.Tr([
        html.Td(s.label), html.Td(str(s.n)), html.Td(_ret(s.mean)), html.Td(_ret(s.median)),
        html.Td("n/a" if s.win_rate is None else f"{s.win_rate:.0%}"),
        html.Td(_ret(s.worst)), html.Td(_ret(s.best)), html.Td(str(s.symbols)),
        html.Td(_ret(s.base_mean)),
        html.Td("n/a" if s.base_win_rate is None else f"{s.base_win_rate:.0%} of {s.base_n:,}")])
        for s in r.stats.values()]
    stats = dbc.Table([stat_head, html.Tbody(stat_rows)], size="sm", className="fin-table mt-2",
                      id="mem-stats")
    nb_head = html.Thead(html.Tr([html.Th(h) for h in (
        "#", "Past case", "Distance", "3 months", "6 months", "12 months")]))
    nb_rows = []
    for i, n in enumerate(r.neighbours, 1):
        outs = [_ret(o.ret) if o is not None and n.case.known_by(h, q.date) else "not known then"
                for h, o in ((h, n.case.outcomes.get(h)) for h, _, _ in cs.HORIZONS)]
        nb_rows.append(html.Tr([html.Td(str(i)), html.Td(n.case.label), html.Td(f"{n.distance:.2f}")]
                               + [html.Td(o) for o in outs]))
    neighbours = dbc.Table([nb_head, html.Tbody(nb_rows)], size="sm", hover=True,
                           className="fin-table", id="mem-neighbours")
    note = html.P("Distance: root mean square difference of the z-scores over the numbers both "
                  "cases have (0 = the same). Win rate: share of cases with a return above zero. "
                  "Base rate: every past case of this kind known by then, similar or not.",
                  className="small text-muted")
    return html.Div([head, html.Div(warnings, id="mem-warnings", className="mt-2"), stats, note,
                     html.H6("Nearest past cases"), neighbours])


def memory_items(store: mem.MemoryStore, about: str | None = None) -> html.Div:
    """The memory's saved items, newest first (only those about `about` when given)."""
    items = store.items(about=about)
    c = store.counts()
    head = html.Div(f"Research memory: {c['note']} notes, {c['answer']} saved answers, "
                    f"{c['analysis']} saved analyses", className="small text-muted mb-2")
    if not items:
        return html.Div([head, html.Div("Nothing kept about this yet.", className="small text-muted")])
    rows = []
    for it in items[:20]:
        links = ", ".join(l["target"] for l in it["links"][:4])
        more = len(it["links"]) - 4
        rows.append(html.Li([html.Span(it["kind"], className="badge bg-secondary me-2"),
                             html.Span(it["title"]),
                             html.Div(f"{it['created_at']} | linked to {links}"
                                      + (f" and {more} more" if more > 0 else ""),
                                      className="text-muted")], className="mb-2"))
    return html.Div([head, html.Ul(rows, className="small ps-3", id="mem-item-list")])


def memory_action(store: mem.MemoryStore, indexes: cs.Indexes, trigger: str | None,
                  kind: str | None, symbol: str | None, as_of: str | None,
                  note: str | None) -> str:
    """Save the analysis shown, or add a note to its case and company. Returns the message."""
    q = memory_case_query(indexes, kind, symbol, as_of)
    if q is None:
        return "There is no case to save for that symbol and date."
    try:
        if trigger == "mem-save":
            n = store.save_analysis(indexes[q.kind].search(q))
            return f"Saved as {n}."
        if trigger == "mem-note-add":
            about = [q.key] + ([f"company:{q.symbol}"] if mem.node_exists(store.con, f"company:{q.symbol}")
                               else [])
            n = store.add_note(note, about)
            return f"Added {n}, linked to {', '.join(about)}."
    except mem.MemoryError_ as e:
        return str(e)
    return ""


# ---------------------------------------------------------------- Graph tab

GRAPH_MODES = [{"label": "3D", "value": "3d"}, {"label": "2D", "value": "2d"}]


def graph_controls() -> html.Div:
    return html.Div([
        html.H6("Research memory graph"),
        dbc.RadioItems(id="graph-mode", options=GRAPH_MODES, value="3d", inline=True,
                       className="small"),
        html.Div("Colour by", className="small text-muted mt-2"),
        dbc.RadioItems(id="graph-theme", value="industry", className="small",
                       options=[{"label": gv.THEME_LABELS[t], "value": t} for t in gv.THEMES]),
        html.Div("Show", className="small text-muted mt-2"),
        dbc.Checklist(id="graph-kinds", value=list(gv.DEFAULT_KINDS), className="small",
                      options=[{"label": gv.KIND_LABELS[k], "value": k} for k in gv.KINDS]),
        html.Div([
            dbc.Button("Grow", id="graph-grow", size="sm", color="primary", className="me-2",
                       title="Add the nodes in the order they entered the memory"),
            dbc.Button("Tour", id="graph-tour-next", size="sm", color="secondary", outline=True,
                       className="me-2"),
            dbc.Button("Back", id="graph-tour-prev", size="sm", color="secondary", outline=True),
        ], className="mt-3"),
        html.Div(id="graph-tour", className="small mt-2"),
        html.Div(id="graph-legend", className="small mt-3"),
        html.P("Ratio values (about 10,000 nodes) are off by default; with them on, the 3D "
               "view needs a few seconds to settle. Drag to rotate (3D), scroll to zoom, click "
               "a node to list its links and their reasons.", className="small text-muted mt-2"),
    ])


def graph_legend(data: dict | None, theme: str, light: bool | None) -> html.Div:
    """The groups of the chosen colouring with their node counts; a colour
    always comes with its label, so no group is told apart by colour alone."""
    if not data:
        return html.Div()
    mode = "light" if light else "dark"
    rows = [html.Li([html.Span(className="graph-swatch me-2", style={"background": e[mode]}),
                     html.Span(e["label"]),
                     html.Span(f" {e['count']:,}", className="text-muted")])
            for e in data["legends"][theme] if e["count"]]
    return html.Div([html.Div(gv.THEME_LABELS[theme], className="fw-semibold"),
                     html.Ul(rows, className="list-unstyled mb-0", id="graph-legend-list")])


def graph_tour_step(steps: list[dict], current: int | None, trigger: str | None) -> int | None:
    """Next or previous tour step; the first press of Tour starts at step 0."""
    if not steps:
        return None
    if current is None:
        return 0 if trigger == "graph-tour-next" else None
    if trigger == "graph-tour-next":
        return min(current + 1, len(steps) - 1)
    if trigger == "graph-tour-prev":
        return max(current - 1, 0)
    return current


def graph_tour_panel(steps: list[dict], i: int | None) -> html.Div:
    if i is None or not steps:
        return html.Div(f"Tour: {len(steps)} findings read off the graph. Press Tour to start.",
                        className="text-muted")
    s = steps[i]
    return dbc.Alert([html.Div(f"{i + 1} of {len(steps)}: {s['title']}", className="fw-semibold"),
                      html.Div(s["text"])], color="info", className="py-2 px-2 mb-0")


def graph_details(d: dict | None) -> html.Div:
    """The clicked node: what it is, where to go next, and its links with their reasons."""
    if d is None:
        return html.Div("Click a node to see what it is and why it is linked.",
                        className="small text-muted")
    a = d["attrs"]
    go_to = []
    if a.get("kind") == "company":
        go_to.append(dcc.Link("Open in the Company view", href=f"/?ticker={a['ticker']}"))
    elif a.get("kind") in ("filing", "metric") and a.get("ticker"):
        go_to.append(dcc.Link(f"Open {a['ticker']} in the Company view", href=f"/?ticker={a['ticker']}"))
    if a.get("url"):
        go_to += [" | ", html.A("Filing on EDGAR", href=a["url"], target="_blank", rel="noopener")]
    facts = [f"kind {a.get('kind')}"]
    if a.get("entered"):
        facts.append(f"entered {str(a['entered'])[:19]}")
    if a.get("kind") == "metric" and a.get("value") is not None:
        facts.append(f"value {a['value']:.4g} ({a.get('formula')})")
    rows = [html.Li([html.Span(l["kind"], className="badge bg-secondary me-2"),
                     html.Span(l["name"], className="fw-semibold me-1"),
                     html.Span(l["reason"], className="text-muted")]) for l in d["links"]]
    more = [html.Div(f"... and {d['more']:,} more links", className="text-muted")] if d["more"] else []
    return html.Div([html.H6(a.get("name", d["id"]), className="mb-1"),
                     html.Div(" | ".join(facts), className="small text-muted"),
                     html.Div(go_to, className="small mb-2"),
                     html.Div(f"{d['total']:,} links", className="small"),
                     html.Ul(rows, className="small ps-0 list-unstyled graph-links")] + more,
                    id="graph-node")


# ---------------------------------------------------------------- learn tab

def explain_result(ans: asst.Answer | None, hint: str = "") -> html.Div:
    """An explainer: each sentence with its short source id, then the sources
    (definition, figure, inputs, the 10-K passage that prints the figure)."""
    if ans is None:
        return html.Div(hint, className="small text-muted")
    badge = ("explained", "success") if ans.status == "answered" else ("not shown", "secondary")
    head = html.Div([dbc.Badge(badge[0], color=badge[1], className="me-2"),
                     html.Span(f"{ans.question} | {ans.mode} | {ans.ms:.0f} ms", className="text-muted")],
                    className="small mb-2")
    body = [html.P(sent, className="mb-1") for sent in asst.answer_sentences(ans.text)]
    parts = [head, html.Div(body, className="ask-answer explain-answer")]
    if ans.check is not None and ans.status == "answered":
        parts.append(html.Div(
            f"Source check passed: {ans.check.sentences} sentences, each cited; "
            f"{ans.check.numbers_checked} numbers, each found in a cited source.",
            className="small text-muted mt-2"))
    parts += [html.Div(n, className="small text-muted mt-1") for n in ans.notes]
    if ans.sources:
        parts += [html.H6("Sources", className="mt-3 small fw-bold"),
                  html.Ul([_source_item(x) for x in ans.sources], className="small ps-3 explain-sources")]
    return html.Div(parts)


EXPLAIN_HINT = "Press 'explain' next to a line or ratio for what it means and where the number comes from."

EXPLAIN_OPTIONS = ([{"label": f"Line: {c.label}", "value": f"concept:{c.key}"} for c in learn.CONCEPTS_BY_KEY.values()]
                   + [{"label": f"Ratio: {label}", "value": f"ratio:{k}"}
                      for k, (label, _) in queries.RATIO_LABELS.items()])


def learn_controls(companies: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Lessons"),
        dbc.RadioItems(id="learn-lesson", value="statements", className="small",
                       options=[{"label": t, "value": k} for k, t in learn.LESSON_TITLES.items()]),
        html.H6("Worked example on", className="mt-3"),
        dcc.Dropdown(id="learn-ticker", clearable=False, value="AAPL",
                     options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                              for c in companies]),
        html.P("Every number in a worked example is a stored figure (with its XBRL tag and "
               "accession number) or a stored close, and every step is recomputed here and "
               "compared with the figure the rest of the app shows.", className="small text-muted mt-2"),
        html.H6("Explain a line or ratio", className="mt-3"),
        dcc.Dropdown(id="learn-explain-key", options=EXPLAIN_OPTIONS, value="ratio:roic",
                     clearable=False),
        dbc.Button("Explain", id="learn-explain-go", color="primary", size="sm", className="mt-2"),
        html.Div(id="learn-explain-result", className="mt-3"),
    ])


def learn_content(ls: learn.Lesson) -> html.Div:
    parts: list = [html.H5(ls.title)] + [html.P(p) for p in ls.intro]
    ex = ls.example
    if ex is None:
        parts.append(dbc.Alert(ls.missing or "No worked example.", color="secondary",
                               className="small", id="learn-missing"))
    else:
        parts.append(html.H6(f"Worked example: {ex.name} ({ex.ticker}), {ex.period}", className="mt-3"))
        head = html.Thead(html.Tr([html.Th(h) for h in ("Step", "Formula", "With the numbers",
                                                         "Result", "Source")]))
        rows = [html.Tr([html.Td(st.label), html.Td(st.formula, className="small"),
                         html.Td(st.working, className="small learn-working"),
                         html.Td(st.shown, className="text-end fw-semibold"),
                         html.Td("; ".join(st.sources) or "computed above",
                                 className="small text-muted learn-source")]) for st in ex.steps]
        parts.append(html.Div(dbc.Table([head, html.Tbody(rows)], size="sm", hover=True,
                                        className="fin-table learn-steps", id="learn-steps"),
                              className="table-responsive"))
        ok = sum(c.ok for c in ex.checks)
        parts.append(html.Div([
            dbc.Badge(f"{ok} of {len(ex.checks)} checks match the app", color="success" if ok == len(ex.checks)
                      else "danger", className="me-2"),
            html.Span("; ".join(f"{c.what}: {'matches' if c.ok else 'DIFFERS'}" for c in ex.checks),
                      className="text-muted")], className="small", id="learn-checks"))
        parts += [html.P(n, className="small mt-2 mb-0") for n in ex.notes]
    if ls.takeaways:
        parts += [html.H6("Remember", className="mt-3"),
                  html.Ul([html.Li(t) for t in ls.takeaways], className="small")]
    gl_head = html.Thead(html.Tr([html.Th(h) for h in ("Term", "Meaning", "Where it comes from")]))
    gl_rows = [html.Tr([html.Td(t), html.Td(m, className="small text-wrap"),
                        html.Td(w, className="small text-muted text-wrap")]) for t, m, w in ls.glossary]
    parts += [html.H6("Terms", className="mt-3"),
              dbc.Table([gl_head, html.Tbody(gl_rows)], size="sm", className="fin-table learn-glossary")]
    return html.Div(parts, id="learn-lesson-body")


# ---------------------------------------------------------------- Community tab

SESSION_COOKIE = "equity_desk_session"
LOCAL_NOTE = ("Accounts, posts and waitlist addresses are kept in a SQLite file on this machine "
              "(data/community.sqlite). Nothing is sent to any outside service and no e-mail is "
              "sent; the person running the app issues invite codes from the command line.")


def community_controls(companies: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Account"),
        html.Div(id="cm-status", className="small mb-2"),
        dbc.Input(id="cm-username", placeholder="User name", size="sm", className="mb-1",
                  autoComplete="username"),
        dbc.Input(id="cm-password", type="password", placeholder="Password (10 characters or more)",
                  size="sm", className="mb-1", autoComplete="current-password"),
        dbc.Input(id="cm-invite", placeholder="Invite code (new accounts only)", size="sm",
                  className="mb-1"),
        html.Div([dbc.Button("Sign in", id="cm-signin", size="sm", color="primary", className="me-1"),
                  dbc.Button("Create account", id="cm-register", size="sm", color="secondary",
                             className="me-1"),
                  dbc.Button("Sign out", id="cm-signout", size="sm", color="link")]),
        html.Div(id="cm-account-message", className="small mt-1"),
        html.H6("Private-beta waitlist", className="mt-4"),
        html.P("Leave an address to be offered an invite code. Codes go to the oldest sign-ups first "
               "and work once.", className="small text-muted"),
        dbc.Input(id="cm-wl-email", type="email", placeholder="E-mail address", size="sm", className="mb-1"),
        dbc.Input(id="cm-wl-note", placeholder="What you would use it for (optional)", size="sm",
                  className="mb-1"),
        dbc.Button("Join the waitlist", id="cm-wl-join", size="sm", color="secondary"),
        html.Div(id="cm-wl-message", className="small mt-1"),
        html.P(LOCAL_NOTE, className="small text-muted mt-3", id="cm-local-note"),
        html.H6("Discuss", className="mt-4"),
        dcc.Dropdown(id="cm-company", clearable=False, value="AAPL",
                     options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                              for c in companies]),
        dbc.RadioItems(id="cm-kind", value="company", inline=True, className="small mt-1",
                       options=[{"label": "The company", "value": "company"},
                                {"label": "One of its filings", "value": "filing"}]),
        dcc.Dropdown(id="cm-filing", clearable=False, className="mt-1"),
    ])


def community_filing_options(con, ticker: str | None, limit: int = 40) -> list[dict]:
    """The company's 10-K and 10-Q filings, newest first, for the filing picker."""
    rows = [r for r in queries.library_filings(con, ticker) if r["form"] in ("10-K", "10-Q")][:limit]
    return [{"label": f"{r['form']} filed {r['filing_date']} ({r['accession']})", "value": r["accession"]}
            for r in rows]


def community_target(kind: str | None, ticker: str | None, accession: str | None) -> tuple[str, str] | None:
    if kind == "filing":
        return ("filing", accession) if accession else None
    return ("company", ticker) if ticker else None


def community_status(user) -> html.Span:
    if user is None:
        return html.Span("Signed out. Discussions are open to beta members only.", className="text-muted")
    role = " (moderator)" if user.is_moderator else ""
    return html.Span(f"Signed in as {user.username}{role}.", className="fw-semibold")


def community_account_action(store: cm.CommunityStore, trigger: str | None, token: str | None,
                             username: str | None, password: str | None,
                             invite: str | None) -> tuple[str | None, str]:
    """Sign in, create an account or sign out. Returns (session token to set,
    '' to clear it or None to leave it, message)."""
    try:
        if trigger == "cm-register":
            user = store.register(username or "", password or "", invite or "")
            new_token, _ = store.sign_in(user.username, password or "")
            return new_token, f"Account {user.username} created; you are signed in."
        if trigger == "cm-signin":
            new_token, user = store.sign_in(username or "", password or "")
            return new_token, f"Signed in as {user.username}."
        if trigger == "cm-signout":
            store.sign_out(token)
            return "", "Signed out."
    except cm.CommunityError as e:
        return None, str(e)
    return None, ""


def community_threads(store: cm.CommunityStore, user, target: tuple[str, str] | None) -> html.Div:
    if user is None:
        return html.Div("Sign in to read and write discussions during the private beta.",
                        className="small text-muted", id="cm-thread-list")
    if target is None:
        return html.Div("Pick a filing.", className="small text-muted", id="cm-thread-list")
    rows = store.threads(user, *target)
    head = html.H6(f"Threads on {target[0]} {target[1]}")
    if not rows:
        return html.Div([head, html.Div("No threads yet. Start one below.", className="small text-muted")],
                        id="cm-thread-list")
    items = [html.Li([dbc.Button(t["title"], id={"type": "cm-open", "thread": t["id"]}, color="link",
                                 size="sm", className="p-0 me-2"),
                      html.Span(f"by {t['author']}, {t['posts']} post{'s' if t['posts'] != 1 else ''}, "
                                f"last {t['last_post'][:16].replace('T', ' ')} UTC",
                                className="text-muted")]) for t in rows]
    return html.Div([head, html.Ul(items, className="small ps-3")], id="cm-thread-list")


def community_thread_view(store: cm.CommunityStore, user, thread_id: int | None) -> html.Div:
    if user is None or thread_id is None:
        return html.Div(id="cm-thread")
    try:
        t = store.thread(user, thread_id)
    except cm.CommunityError as e:
        return html.Div(str(e), className="small text-muted", id="cm-thread")
    posts = []
    for p in t["posts"]:
        when = p["created_at"][:16].replace("T", " ") + " UTC"
        if p["edited_at"]:
            when += ", edited " + p["edited_at"][:16].replace("T", " ")
        if p["removed_at"]:
            body = html.Em(f"Removed by {'the author' if p['removed_by'] == 'author' else 'a moderator'}.",
                           className="text-muted")
        else:
            body = html.Div(p["body"], style={"whiteSpace": "pre-wrap"})
        actions = []
        if p["can_edit"]:
            actions.append(dbc.Button("Edit", id={"type": "cm-edit", "post": p["id"]}, size="sm",
                                      color="link", className="p-0 me-2"))
        if p["can_remove"]:
            actions.append(dbc.Button("Remove", id={"type": "cm-remove", "post": p["id"]}, size="sm",
                                      color="link", className="p-0 text-danger"))
        posts.append(html.Li([html.Div([html.Span(p["author"], className="fw-semibold me-2"),
                                        html.Span(when, className="text-muted")]),
                              body, html.Div(actions)], className="mb-2", id=f"cm-post-{p['id']}"))
    return html.Div([html.H5(t["title"]),
                     html.Div(f"About {t['target_kind']} {t['target_id']}", className="small text-muted"),
                     html.Ol(posts, className="small ps-3 mt-2")], id="cm-thread")


def community_post_action(store: cm.CommunityStore, user, trigger, thread_id: int | None,
                          target: tuple[str, str] | None, title: str | None, body: str | None,
                          editing: int | None) -> tuple[int | None, str]:
    """New thread, reply, saved edit or removal. Returns (thread to show, message)."""
    try:
        if trigger == "cm-new-thread":
            if target is None:
                return thread_id, "Pick a filing first."
            tid = store.create_thread(user, target[0], target[1], title or "", body or "")
            return tid, "Thread started."
        if trigger == "cm-reply":
            if thread_id is None:
                return None, "Open a thread to reply to it."
            store.reply(user, thread_id, body or "")
            return thread_id, "Reply posted."
        if trigger == "cm-save-edit":
            if editing is None:
                return thread_id, "Press Edit on one of your posts first."
            store.edit_post(user, editing, body or "")
            return thread_id, "Post edited."
        if isinstance(trigger, dict) and trigger.get("type") == "cm-remove":
            store.remove_post(user, trigger["post"])
            return thread_id, "Post removed."
    except cm.CommunityError as e:
        return thread_id, str(e)
    return thread_id, ""


def footer(con) -> html.Footer:
    fresh = queries.freshness(con)
    parts = [f"{t}: {n:,} rows, retrieved {r[:10]} ({a} days old)" for t, n, r, a in fresh]
    return html.Footer([html.Div(NOTICE, className="fw-semibold"),
                        html.Div(" | ".join(parts), className="small text-muted")],
                       className="mt-4 pt-3 border-top")


def create_app(db: duckdb.DuckDBPyConnection, watchlists: wl.WatchlistStore | None = None,
               llm="auto", memory: mem.MemoryStore | None = None,
               community: cm.CommunityStore | None = None) -> Dash:
    """Build the app. Callbacks run on server threads, so each one opens its own
    DuckDB cursor (a connection refuses concurrent calls). Watchlists are kept
    in `watchlists`, by default the SQLite file at config.WATCHLIST_DB, and the
    research memory in `memory`, by default config.MEMORY_DB, and accounts,
    discussions and the waitlist in `community`, by default config.COMMUNITY_DB.
    The signed-in user is found from an HttpOnly session cookie on each request.
    The Ask tab uses a
    local Ollama model when one is running (llm="auto"), else none."""
    con = db.cursor()
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
               assets_folder=str(Path(__file__).parent / "assets"), title="equity-desk",
               # The vendored graph library is served from assets/vendor but only
               # loaded when the Graph tab opens (assets/graph_view.js).
               assets_path_ignore=["^vendor$"])
    # Start in the default theme before the switch's remembered value is read,
    # so a dark-theme user does not see a white flash on load.
    app.index_string = app.index_string.replace(
        "<html>", f'<html data-bs-theme="{THEMES[DEFAULT_THEME]["bootstrap"]}">')
    companies = queries.companies(con)
    cov = queries.coverage(con)
    symbol_options = [{"label": f"{s} ({cls})", "value": s} for s, cls in queries.symbols(con)]
    store = watchlists or wl.WatchlistStore(config.WATCHLIST_DB, [o["value"] for o in symbol_options])
    company_names = {c["ticker"]: c["name"] for c in companies}
    # Peers are fitted once: the warehouse is read-only while the app runs.
    peer_model = pr.load(con)
    # The search index is built once, from every passage in the warehouse.
    passage_index = srch.PassageIndex.from_warehouse(con)
    assistant = asst.Assistant(con, passage_index,
                               llm=asst.detect_ollama() if llm == "auto" else llm)
    # Similar-case indexes are built once, like the peers; the memory's own
    # items live in SQLite and are read on every request.
    case_indexes = cs.build_indexes(con)
    memory_store = memory or mem.MemoryStore(config.MEMORY_DB, db.cursor())
    community_store = community or cm.CommunityStore(config.COMMUNITY_DB,
                                                     targets=cm.warehouse_targets(db.cursor()))

    app.layout = html.Div([
        dbc.Navbar(dbc.Container([
            html.Div([dbc.NavbarBrand("equity-desk", className="fw-bold"),
                      html.Span("research terminal over SEC filings", className="text-muted small")],
                     className="d-flex align-items-center"),
            theme_switch(),
        ], fluid=True), id="navbar", color=THEMES[DEFAULT_THEME]["navbar"][0],
            dark=THEMES[DEFAULT_THEME]["navbar"][1], className="mb-3 border-bottom"),
        dcc.Store(id="wl-version", data={"n": 0, "show": None}),
        dcc.Store(id="mem-version", data=0),
        dcc.Location(id="url", refresh=False),
        dbc.Container([
            dbc.Tabs([dbc.Tab(label="Screener", tab_id="screener"),
                      dbc.Tab(label="Company", tab_id="company"),
                      dbc.Tab(label="Watchlist", tab_id="watchlist"),
                      dbc.Tab(label="Library", tab_id="library"),
                      dbc.Tab(label="Ask", tab_id="ask"),
                      dbc.Tab(label="Memory", tab_id="memory"),
                      dbc.Tab(label="Graph", tab_id="graph"),
                      dbc.Tab(label="Learn", tab_id="learn"),
                      dbc.Tab(label="Community", tab_id="community")],
                     id="main-tab", active_tab="screener", className="mb-3"),
            html.Div(id="screener-view", children=dbc.Row([
                dbc.Col([html.H6("Filters (latest fiscal year)"), screener_filters()], lg=3),
                dbc.Col([html.Div(id="scr-count", className="small text-muted mb-2"),
                         screener_table(),
                         html.P("P/E, EV/EBIT and free cash flow yield need a price. "
                                + cov.price_sentence() + " For the other "
                                f"{cov.companies - len(cov.priced)} companies these three "
                                "columns read 'not available'.",
                                className="small text-muted mt-2", id="scr-price-note")], lg=9),
            ])),
            html.Div(id="watchlist-view", children=dbc.Row([
                dbc.Col(watchlist_controls(symbol_options), lg=3),
                dbc.Col(html.Div(id="wl-table"), lg=9),
            ])),
            html.Div(id="library-view", children=dbc.Row([
                dbc.Col(library_controls(companies), lg=4),
                dbc.Col(html.Div(id="lib-results"), lg=8),
            ])),
            html.Div(id="ask-view", children=dbc.Row([
                dbc.Col(ask_controls(companies, assistant.mode), lg=4),
                dbc.Col(html.Div(id="ask-result"), lg=8),
            ])),
            html.Div(id="memory-view", children=dbc.Row([
                dbc.Col([memory_controls(case_indexes, len(companies)),
                         html.Div(id="mem-items", className="mt-4")], lg=4),
                dbc.Col(html.Div(id="mem-result"), lg=8),
            ])),
            html.Div(id="graph-view", children=dbc.Row([
                dbc.Col(graph_controls(), lg=3),
                dbc.Col([html.Div(id="graph-clock", className="small text-muted mb-1"),
                         html.Div(id="graph-canvas", className="graph-canvas")], lg=6),
                dbc.Col(html.Div(graph_details(None), id="graph-details"), lg=3),
            ])),
            html.Div(id="learn-view", children=dbc.Row([
                dbc.Col(learn_controls(companies), lg=3),
                dbc.Col(html.Div(id="learn-content"), lg=9),
            ])),
            html.Div(id="community-view", children=dbc.Row([
                dbc.Col(community_controls(companies), lg=4),
                dbc.Col([html.Div(id="cm-thread-list"),
                         html.Div(id="cm-thread", className="mt-3"),
                         html.H6("Write", className="mt-3"),
                         dbc.Input(id="cm-title", placeholder="Title (for a new thread)", size="sm",
                                   className="mb-1"),
                         dbc.Textarea(id="cm-body", placeholder="Text", rows=4, className="mb-1"),
                         html.Div([dbc.Button("Start a thread", id="cm-new-thread", size="sm",
                                              color="primary", className="me-1"),
                                   dbc.Button("Reply to the open thread", id="cm-reply", size="sm",
                                              color="secondary", className="me-1"),
                                   dbc.Button("Save edit", id="cm-save-edit", size="sm",
                                              color="secondary")]),
                         html.Div(id="cm-post-message", className="small mt-1")], lg=8),
            ])),
            dcc.Store(id="cm-version", data=0),
            dcc.Store(id="cm-open"),
            dcc.Store(id="cm-editing"),
            dcc.Store(id="graph-data"),
            dcc.Store(id="graph-built"),
            dcc.Store(id="graph-selected"),
            dcc.Store(id="graph-tour-step"),
            html.Div(id="graph-drawn", style={"display": "none"}),
            html.Div(id="company-view", children=[
                dbc.Row([
                    dbc.Col(dcc.Dropdown(
                        id="ticker", clearable=False, value=companies[0]["ticker"],
                        options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                                 for c in companies]), md=4),
                    dbc.Col([html.Div(id="company-meta", className="small text-muted pt-2"),
                             html.Div(id="company-data", className="small text-muted")], md=8),
                ], className="mb-3"),
                dbc.Row([
                    dbc.Col([
                        dbc.Tabs([dbc.Tab(label=label, tab_id=key) for key, label in STATEMENTS],
                                 id="statement-tab", active_tab="income"),
                        html.Div(id="statement", className="mt-2"),
                        html.H6("Ratios (hover a name for its formula)", className="mt-3"),
                        html.Div(id="ratios"),
                        html.Div(explain_result(None, EXPLAIN_HINT), id="explain-result",
                                 className="mt-2"),
                    ], lg=5),
                    dbc.Col([
                        dcc.Dropdown(id="symbol", options=symbol_options, clearable=False,
                                     value=symbol_options[0]["value"]),
                        dcc.Checklist(id="indicators", options=INDICATOR_OPTIONS,
                                      value=DEFAULT_INDICATORS, inline=True,
                                      className="small mt-2", inputClassName="me-1",
                                      labelClassName="me-3"),
                        dcc.Graph(id="chart", config={"displaylogo": False}),
                        dbc.Row([
                            dbc.Col(html.Div(id="snapshot"), md=6),
                            dbc.Col([html.H6("Recent filings"),
                                     html.Ul(id="filings", className="small")], md=6),
                        ], className="mt-2"),
                    ], lg=7),
                ]),
                html.Div(id="peers", className="mt-3"),
                dbc.Card([
                    dbc.CardHeader(["DCF valuation ", html.Span(
                        "(five years of free cash flow plus a terminal value; hover an "
                        "assumption for its meaning)", className="small text-muted")]),
                    dbc.CardBody([dbc.Row([
                        dbc.Col(dcf_sliders(), lg=4),
                        dbc.Col(html.Div(id="dcf-result"), lg=8),
                    ]), dbc.Row(dbc.Col([
                        html.H6("3D view: value per share against the price", className="mt-3"),
                        dbc.RadioItems(id="dcf-surface-view", options=SURFACE_VIEWS,
                                       value="rate_growth", inline=True, className="small"),
                        dcc.Graph(id="dcf-surface", config={"displaylogo": False}),
                        html.P(id="dcf-surface-note", className="small"),
                    ]))]),
                ], className="mt-3"),
            ]),
            footer(con),
        ], fluid=True),
    ], className="min-vh-100")

    priced = {o["value"] for o in symbol_options}
    known = {c["ticker"] for c in companies}

    @app.callback(Output("ticker", "value"), Output("main-tab", "active_tab"),
                  Input("url", "search"))
    def _open_from_link(search):
        # Screener links are /?ticker=XYZ: open that company in the Company tab.
        ticker = parse_qs((search or "").lstrip("?")).get("ticker", [None])[0]
        return (ticker, "company") if ticker in known else (no_update, no_update)

    views = ("screener", "company", "watchlist", "library", "ask", "memory", "graph", "learn",
             "community")

    @app.callback(*[Output(f"{v}-view", "style") for v in views], Input("main-tab", "active_tab"))
    def _switch_view(tab):
        return tuple(None if v == tab else {"display": "none"} for v in views)

    # Bootstrap colour mode on <html>; runs in the browser, so no round trip.
    clientside_callback(
        """function(light) {
            document.documentElement.setAttribute('data-bs-theme', light ? 'light' : 'dark');
            return window.dash_clientside.no_update;
        }""",
        Output("theme-light", "id"), Input("theme-light", "value"))

    @app.callback(Output("navbar", "color"), Output("navbar", "dark"), Input("theme-light", "value"))
    def _navbar(light):
        return THEMES[theme_name(light)]["navbar"]

    @app.callback(Output("wl-version", "data"), Output("wl-message", "children"),
                  Input("wl-create", "n_clicks"), Input("wl-rename", "n_clicks"),
                  Input("wl-delete", "n_clicks"), Input("wl-add", "n_clicks"),
                  Input({"type": "wl-remove", "symbol": ALL}, "n_clicks"),
                  State("wl-select", "value"), State("wl-name", "value"),
                  State("wl-symbol", "value"), State("wl-version", "data"),
                  prevent_initial_call=True)
    def _watchlist_action(*args):
        selected, name, symbol, version = args[-4:]
        # Redrawing the table creates new Remove buttons, which fire this
        # callback with no click; only a real click changes anything.
        if not ctx.triggered or not ctx.triggered[0]["value"]:
            raise PreventUpdate
        shown, message = watchlist_action(store, ctx.triggered_id, selected, name, symbol)
        return {"n": (version or {}).get("n", 0) + 1, "show": shown}, message

    @app.callback(Output("wl-select", "options"), Output("wl-select", "value"),
                  Output("wl-table", "children"),
                  Input("wl-version", "data"), Input("wl-select", "value"),
                  Input("theme-light", "value"))
    def _watchlist_table(version, selected, light):
        # After a button press show the list the action names (a new or renamed
        # list); otherwise the one picked in the dropdown, or the first list.
        if ctx.triggered_id == "wl-version":
            selected = (version or {}).get("show")
        names = store.names()
        if selected not in names:
            selected = names[0] if names else None
        return (names, selected,
                watchlist_table(db.cursor(), store, selected, theme_name(light), company_names))

    @app.callback(Output("lib-filings", "children"), Input("lib-ticker", "value"))
    def _library_filings(ticker):
        return library_filing_list(queries.library_filings(db.cursor(), ticker))

    @app.callback(Output("lib-results", "children"), Input("lib-go", "n_clicks"),
                  Input("lib-query", "value"), Input("lib-ticker", "value"),
                  Input("lib-form", "value"), Input("lib-section", "value"))
    def _library_search(_, query, ticker, form, group):
        return library_results(passage_index, query, ticker, form, group)

    @app.callback(Output("ask-result", "children"), Input("ask-go", "n_clicks"),
                  State("ask-query", "value"), State("ask-ticker", "value"))
    def _ask(_, question, ticker):
        return ask_result(assistant.ask(question or "", ticker, con=db.cursor()))

    @app.callback(Output("ask-save-message", "children"), Output("mem-version", "data",
                                                                  allow_duplicate=True),
                  Input("ask-save", "n_clicks"), State("ask-query", "value"),
                  State("ask-ticker", "value"), State("mem-version", "data"),
                  prevent_initial_call=True)
    def _ask_save(_, question, ticker, version):
        # The extractive answer is deterministic, so asking again gives the answer shown.
        try:
            n = memory_store.add_answer(assistant.ask(question or "", ticker, con=db.cursor()))
        except mem.MemoryError_ as e:
            return str(e), no_update
        return f"Saved as {n}.", (version or 0) + 1

    @app.callback(Output("mem-symbol", "options"), Output("mem-symbol", "value"),
                  Input("mem-kind", "value"), State("mem-symbol", "value"))
    def _memory_symbols(kind, current):
        opts = memory_symbol_options(case_indexes, kind)
        values = [o["value"] for o in opts]
        return opts, current if current in values else values[0]

    @app.callback(Output("mem-result", "children"), Input("mem-go", "n_clicks"),
                  Input("mem-kind", "value"), Input("mem-symbol", "value"), Input("mem-date", "date"))
    def _memory_search(_, kind, symbol, as_of):
        q = memory_case_query(case_indexes, kind, symbol, as_of)
        return memory_result(None if q is None else case_indexes[q.kind].search(q))

    @app.callback(Output("mem-message", "children"), Output("mem-version", "data"),
                  Input("mem-save", "n_clicks"), Input("mem-note-add", "n_clicks"),
                  State("mem-kind", "value"), State("mem-symbol", "value"), State("mem-date", "date"),
                  State("mem-note", "value"), State("mem-version", "data"),
                  prevent_initial_call=True)
    def _memory_action(_, __, kind, symbol, as_of, note, version):
        msg = memory_action(memory_store, case_indexes, ctx.triggered_id, kind, symbol, as_of, note)
        return msg, (version or 0) + 1

    @app.callback(Output("mem-items", "children"), Input("mem-version", "data"),
                  Input("mem-symbol", "value"))
    def _memory_items(_, symbol):
        about = f"company:{symbol}" if symbol in known else None
        return memory_items(memory_store, about)

    # The memory graph is rebuilt when the tab opens after the memory changed.
    # The last build and export stay on the server for the legend, tour and node
    # panel; the browser gets the export once (graph-data) and the server
    # callbacks only see the small graph-built key, so the JSON is not sent back.
    graph_cache: dict = {}

    def memory_graph(version):
        if graph_cache.get("version") != version or "g" not in graph_cache:
            graph_cache.update(version=version, g=mem.build_graph(db.cursor(), memory_store,
                                                                  peer_model))
        return graph_cache["g"]

    def graph_export(version, kinds):
        key = {"version": version, "kinds": sorted(kinds or [])}
        if graph_cache.get("key") != key:
            graph_cache.update(key=key, export=gv.export(memory_graph(version),
                                                         gv.valuation_pe(db.cursor()),
                                                         memory_store, key["kinds"]))
        return key, graph_cache["export"]

    @app.callback(Output("graph-data", "data"), Output("graph-built", "data"),
                  Input("main-tab", "active_tab"), Input("graph-kinds", "value"),
                  Input("mem-version", "data"), State("graph-built", "data"))
    def _graph_data(tab, kinds, version, built):
        if tab != "graph":
            raise PreventUpdate        # built on the first visit, not on page load
        key, data = graph_export(version, kinds)
        if key == built:
            raise PreventUpdate        # nothing changed since the browser got it
        return data, key

    clientside_callback(
        "function(d, mode, theme, light, tab) { return window.dash_clientside.graph.draw(d, mode, theme, light, tab); }",
        Output("graph-drawn", "children"), Input("graph-data", "data"), Input("graph-mode", "value"),
        Input("graph-theme", "value"), Input("theme-light", "value"), Input("main-tab", "active_tab"))
    clientside_callback(
        "function(n) { return window.dash_clientside.graph.grow(n); }",
        Output("graph-grow", "id"), Input("graph-grow", "n_clicks"), prevent_initial_call=True)
    clientside_callback(
        "function(step) { return window.dash_clientside.graph.focus(step); }",
        Output("graph-tour-next", "id"), Input("graph-tour-step", "data"), prevent_initial_call=True)

    @app.callback(Output("graph-legend", "children"), Input("graph-built", "data"),
                  Input("graph-theme", "value"), Input("theme-light", "value"))
    def _graph_legend(built, theme, light):
        if not built:
            raise PreventUpdate
        _, data = graph_export(built["version"], built["kinds"])
        return graph_legend(data, theme or "industry", light)

    @app.callback(Output("graph-tour", "children"), Output("graph-tour-step", "data"),
                  Input("graph-tour-next", "n_clicks"), Input("graph-tour-prev", "n_clicks"),
                  Input("graph-built", "data"), State("graph-tour-step", "data"))
    def _graph_tour(_, __, built, step):
        if not built:
            raise PreventUpdate
        steps = graph_export(built["version"], built["kinds"])[1]["tour"]
        if ctx.triggered_id == "graph-built":
            return graph_tour_panel(steps, None), None
        i = graph_tour_step(steps, (step or {}).get("i"), ctx.triggered_id)
        out = None if i is None else {"i": i, "node": steps[i]["node"]}
        return graph_tour_panel(steps, i), out

    @app.callback(Output("graph-details", "children"), Input("graph-selected", "data"),
                  State("mem-version", "data"))
    def _graph_details(node, version):
        return graph_details(gv.node_details(memory_graph(version), node) if node else None)

    @app.callback(Output("scr-table", "data"), Output("scr-count", "children"),
                  Input({"type": "scr-min", "metric": ALL}, "value"),
                  Input({"type": "scr-max", "metric": ALL}, "value"),
                  Input("scr-exclude-missing", "value"), Input("scr-table", "sort_by"))
    def _screen(mins, maxs, exclude, sort_by):
        return screener_result(db.cursor(), mins, maxs, exclude, sort_by)

    @app.callback(Output("symbol", "value"), Input("ticker", "value"))
    def _follow_ticker(ticker):
        # Prices are stored for a few companies only; for the others the
        # dropdown is cleared and the chart says there is no stored price,
        # rather than keep showing the previous symbol.
        return ticker if ticker in priced else None

    @app.callback(Output("company-data", "children"), Input("ticker", "value"))
    def _company_data(ticker):
        return company_data_line(ticker, cov, queries.has_filing_text(db.cursor(), ticker))

    @app.callback(Output("company-meta", "children"), Output("snapshot", "children"),
                  Output("ratios", "children"), Output("filings", "children"),
                  Output("peers", "children"), Input("ticker", "value"))
    def _company(ticker):
        con = db.cursor()
        c = next(c for c in companies if c["ticker"] == ticker)
        years = queries.fiscal_years(con, ticker)
        meta = f"{c['name']} | SIC {c['sic']} {c['sic_description']} | fiscal years {years[0]}-{years[-1]} shown"
        links = [html.Li(html.A(f"{f['form']} filed {f['filing_date']} ({f['accession']})",
                                href=f["url"], target="_blank"))
                 for f in queries.filings(con, ticker)]
        return (meta, snapshot_card(queries.valuation_snapshot(con, ticker), cov),
                ratio_table(queries.ratios(con, ticker, years), years), links,
                peers_card(peer_model, ticker))

    @app.callback(Output({"type": "dcf", "key": ALL}, "value"),
                  Output({"type": "dcf-how", "key": ALL}, "children"),
                  Input("ticker", "value"))
    def _dcf_defaults(ticker):
        # A new company resets every slider to that company's defaults.
        return slider_state(val.company_inputs(db.cursor(), ticker))

    @app.callback(Output("dcf-result", "children"), Input("ticker", "value"),
                  Input({"type": "dcf", "key": ALL}, "value"))
    def _dcf(ticker, values):
        con = db.cursor()
        overrides = {s.key: (None if v is None else v / 100) for s, v in zip(val.SPECS, values)}
        return dcf_panel(val.company_inputs(con, ticker), overrides, con)

    @app.callback(Output("dcf-surface", "figure"), Output("dcf-surface-note", "children"),
                  Input("ticker", "value"), Input({"type": "dcf", "key": ALL}, "value"),
                  Input("dcf-surface-view", "value"), Input("theme-light", "value"))
    def _dcf_surface(ticker, values, view, light):
        overrides = {s.key: (None if v is None else v / 100) for s, v in zip(val.SPECS, values)}
        return dcf_surface(val.company_inputs(db.cursor(), ticker), overrides, view,
                           dark=theme_name(light) == "dark")

    @app.callback(Output("statement", "children"), Input("ticker", "value"),
                  Input("statement-tab", "active_tab"))
    def _statement(ticker, tab):
        con = db.cursor()
        years = queries.fiscal_years(con, ticker)
        return statement_table(queries.statement(con, ticker, tab, years), years)

    @app.callback(Output("learn-content", "children"), Input("learn-lesson", "value"),
                  Input("learn-ticker", "value"))
    def _learn(key, ticker):
        return learn_content(learn.lesson(db.cursor(), key, ticker))

    @app.callback(Output("learn-explain-result", "children"), Input("learn-explain-go", "n_clicks"),
                  State("learn-explain-key", "value"), State("learn-ticker", "value"),
                  prevent_initial_call=True)
    def _learn_explain(_, which, ticker):
        kind, key = which.split(":", 1)
        return explain_result(learn.explain(db.cursor(), assistant, kind, key, ticker))

    @app.callback(Output("explain-result", "children"),
                  Input({"type": "explain", "kind": ALL, "key": ALL}, "n_clicks"),
                  Input("ticker", "value"), prevent_initial_call=True)
    def _explain(clicks, ticker):
        # Re-drawn tables bring new buttons with n_clicks 0; only a real click explains.
        # A new company clears the panel.
        if any(t["prop_id"] == "ticker.value" for t in ctx.triggered):
            return explain_result(None, EXPLAIN_HINT)
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not any(t["value"] for t in ctx.triggered):
            raise PreventUpdate
        return explain_result(learn.explain(db.cursor(), assistant, trig["kind"], trig["key"], ticker))

    # ------------------------------------------------------------ Community tab
    # The session token travels only in an HttpOnly, SameSite=Strict cookie, so
    # page scripts cannot read it; every callback looks the user up again.

    def signed_in():
        return community_store.session_user(ctx.cookies.get(SESSION_COOKIE))

    @app.callback(Output("cm-account-message", "children"), Output("cm-password", "value"),
                  Output("cm-invite", "value"),
                  Output("cm-version", "data", allow_duplicate=True),
                  Input("cm-signin", "n_clicks"), Input("cm-register", "n_clicks"),
                  Input("cm-signout", "n_clicks"),
                  State("cm-username", "value"), State("cm-password", "value"),
                  State("cm-invite", "value"), State("cm-version", "data"),
                  prevent_initial_call=True)
    def _community_account(_, __, ___, username, password, invite, version):
        token, message = community_account_action(
            community_store, ctx.triggered_id, ctx.cookies.get(SESSION_COOKIE), username, password, invite)
        if token:
            ctx.response.set_cookie(SESSION_COOKIE, token, max_age=cm.SESSION_DAYS * 86400,
                                    httponly=True, samesite="Strict", path="/")
        elif token == "":
            # Dash's response adapter has set_cookie only: expire the cookie now.
            ctx.response.set_cookie(SESSION_COOKIE, "", max_age=0, expires=0,
                                    httponly=True, samesite="Strict", path="/")
        # The password box is emptied after every try, a spent code after success.
        return message, "", "" if token else no_update, (version or 0) + 1

    @app.callback(Output("cm-wl-message", "children"), Input("cm-wl-join", "n_clicks"),
                  State("cm-wl-email", "value"), State("cm-wl-note", "value"),
                  prevent_initial_call=True)
    def _community_waitlist(_, email, note):
        try:
            place = community_store.join_waitlist(email or "", note)
        except cm.CommunityError as e:
            return str(e)
        return f"You are number {place} on the waitlist. Your address stays on this machine."

    @app.callback(Output("cm-status", "children"), Input("cm-version", "data"),
                  Input("main-tab", "active_tab"))
    def _community_status(_, __):
        return community_status(signed_in())

    @app.callback(Output("cm-filing", "options"), Output("cm-filing", "value"),
                  Input("cm-company", "value"))
    def _community_filings(ticker):
        opts = community_filing_options(db.cursor(), ticker)
        return opts, opts[0]["value"] if opts else None

    @app.callback(Output("cm-thread-list", "children"), Input("cm-version", "data"),
                  Input("cm-kind", "value"), Input("cm-company", "value"), Input("cm-filing", "value"))
    def _community_threads(_, kind, ticker, accession):
        return community_threads(community_store, signed_in(), community_target(kind, ticker, accession))

    @app.callback(Output("cm-open", "data", allow_duplicate=True),
                  Output("cm-editing", "data", allow_duplicate=True),
                  Input({"type": "cm-open", "thread": ALL}, "n_clicks"),
                  Input("cm-kind", "value"), Input("cm-company", "value"), Input("cm-filing", "value"),
                  prevent_initial_call=True)
    def _community_open(*_):
        trig = ctx.triggered_id
        if isinstance(trig, dict):
            # A redrawn list brings new buttons with no clicks; only a click opens.
            if not any(t["value"] for t in ctx.triggered):
                raise PreventUpdate
            return trig["thread"], None
        return None, None                                   # another target: close the thread

    @app.callback(Output("cm-thread", "children"), Input("cm-open", "data"), Input("cm-version", "data"))
    def _community_thread(thread_id, _):
        return community_thread_view(community_store, signed_in(), thread_id)

    @app.callback(Output("cm-editing", "data", allow_duplicate=True), Output("cm-body", "value"),
                  Output("cm-post-message", "children", allow_duplicate=True),
                  Input({"type": "cm-edit", "post": ALL}, "n_clicks"), State("cm-open", "data"),
                  prevent_initial_call=True)
    def _community_edit(_, thread_id):
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or not any(t["value"] for t in ctx.triggered):
            raise PreventUpdate
        try:
            posts = community_store.thread(signed_in(), thread_id)["posts"]
        except cm.CommunityError as e:
            return None, no_update, str(e)
        post = next((p for p in posts if p["id"] == trig["post"] and p["can_edit"]), None)
        if post is None:
            return None, no_update, "Only the author can edit a post."
        return post["id"], post["body"], "Change the text, then press Save edit."

    @app.callback(Output("cm-open", "data", allow_duplicate=True),
                  Output("cm-post-message", "children", allow_duplicate=True),
                  Output("cm-version", "data", allow_duplicate=True),
                  Output("cm-editing", "data", allow_duplicate=True),
                  Output("cm-body", "value", allow_duplicate=True),
                  Output("cm-title", "value"),
                  Input("cm-new-thread", "n_clicks"), Input("cm-reply", "n_clicks"),
                  Input("cm-save-edit", "n_clicks"), Input({"type": "cm-remove", "post": ALL}, "n_clicks"),
                  State("cm-open", "data"), State("cm-kind", "value"), State("cm-company", "value"),
                  State("cm-filing", "value"), State("cm-title", "value"), State("cm-body", "value"),
                  State("cm-editing", "data"), State("cm-version", "data"),
                  prevent_initial_call=True)
    def _community_post(*args):
        thread_id, kind, ticker, accession, title, body, editing, version = args[-8:]
        if not ctx.triggered or not ctx.triggered[0]["value"]:
            raise PreventUpdate
        before = version or 0
        shown, message = community_post_action(
            community_store, signed_in(), ctx.triggered_id, thread_id,
            community_target(kind, ticker, accession), title, body, editing)
        done = message in ("Thread started.", "Reply posted.", "Post edited.", "Post removed.")
        # A posted text leaves the box; a removal leaves what is being written.
        cleared = done and not isinstance(ctx.triggered_id, dict)
        return (shown, message, before + 1, None if done else editing, "" if cleared else no_update,
                "" if done and ctx.triggered_id == "cm-new-thread" else no_update)

    @app.callback(Output("chart", "figure"), Input("symbol", "value"),
                  Input("indicators", "value"), Input("theme-light", "value"), Input("ticker", "value"))
    def _chart(symbol, shown, light, ticker):
        if not symbol:
            return no_price_figure(ticker, cov, dark=theme_name(light) == "dark")
        return price_figure(queries.price_history(db.cursor(), symbol), symbol,
                            dark=theme_name(light) == "dark", show=shown)

    return app


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run the equity-desk web app")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--rebuild", action="store_true", help="rebuild the warehouse from the extract")
    args = ap.parse_args(argv)
    if args.rebuild or not config.DB_PATH.exists():
        from .warehouse import build
        build(library_dir=config.LIBRARY_DIR).close()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    create_app(con).run(port=args.port, debug=False)


if __name__ == "__main__":
    main()
