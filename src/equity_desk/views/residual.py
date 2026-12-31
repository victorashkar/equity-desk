"""Residual income card: replaces the DCF card for banks, insurers and other
finance filers (SIC 60 to 67). Sliders for ROE, payout ratio, cost of equity
and fade, five years of book equity and residual income, the value per share
and its implied price-to-book against the close, and a cost of equity by ROE
sensitivity grid whose centre is the base case (valuation.residual_income)."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import queries
from .. import valuation as val
from ..queries import fmt
from .dcf import attribution_block
from .download import download_button
from .common import (FIN_TABLE, definition_list, empty_state, live_region, pct, per_share, risk_free_line,
                     slider_label)


def ri_sliders() -> html.Div:
    """One slider per assumption, in percent; hover a label for its meaning,
    the line under each says how the default was derived."""
    rows = []
    for s in val.RI_SPECS:
        lo, hi = round(s.low * s.scale, 2), round(s.high * s.scale, 2)
        rows.append(html.Div([
            slider_label(s.label, s.explain, {"type": "ri", "key": s.key}, "%"),
            html.Div(s.explain, className="small text-muted"),
            dcc.Slider(id={"type": "ri", "key": s.key}, min=lo, max=hi, step=round(s.step * s.scale, 3),
                       value=None, updatemode="drag", marks={lo: f"{lo:g}%", hi: f"{hi:g}%"},
                       tooltip={"placement": "bottom", "always_visible": True},
                       # No number box: Dash commits it, rounded to the step, when
                       # focus leaves it, so tabbing past changed the value. The
                       # value shows in the tooltip; arrows, Home and End move it.
                       allow_direct_input=False),
            html.Div(id={"type": "ri-how", "key": s.key}, className="ri-how small text-muted mb-2"),
        ]))
    return html.Div(rows, className="dcf-sliders ri-sliders")


def ri_slider_state(inputs: val.Inputs) -> tuple[list, list]:
    """Slider values in percent (None where no default exists) and the
    'Default: ...' line under each, in the order of val.RI_SPECS."""
    values, hows = [], []
    for s in val.RI_SPECS:
        d = inputs.ri_defaults.get(s.key, val.Default(None, "not available"))
        values.append(None if d.value is None else round(d.value * s.scale, 4))
        hows.append(f"Default {pct(d.value)}: {d.how}" if d.value is not None else d.how)
    return values, hows


def overrides_from_ri_sliders(values: list, inputs: val.Inputs | None = None) -> dict[str, float | None]:
    """Slider values (percent, in the order of val.RI_SPECS) as fractions. A
    slider still at its company default (as ri_slider_state rounds it) counts
    as no override, so the card shows the default to full precision, the
    figures of docs/WORKED_EXAMPLE.md step 12, not the rounded slider value."""
    shown = ri_slider_state(inputs)[0] if inputs is not None else [None] * len(val.RI_SPECS)
    return {s.key: (None if v is None or v == d else v / s.scale)
            for s, v, d in zip(val.RI_SPECS, values, shown)}


def _grid_table(grid: val.Grid) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("Cost of equity (rows), ROE (columns)")] +
                                [html.Th(pct(e, 2), className="text-end") for e in grid.growths]))
    body = []
    mid_r, mid_e = len(grid.rates) // 2, len(grid.growths) // 2
    for i, r in enumerate(grid.rates):
        cells = [html.Th(pct(r, 2))]
        for j, v in enumerate(grid.values[i]):
            cls = "text-end" + (" fw-bold table-active" if (i, j) == (mid_r, mid_e) else "")
            cells.append(html.Td(per_share(v) if v is not None else "no limit", className=cls))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="ri-grid")


def ri_panel(inputs: val.Inputs, overrides: dict[str, float | None]) -> html.Div:
    """Everything right of the sliders, recomputed on every slider move."""
    parts = [html.P(
        f"SIC {inputs.sic}: a bank, insurer or other financial company, so it is valued on "
        "its book equity and the return it earns above what shareholders ask for, not on "
        "free cash flow: for a lender, borrowing and lending are the business, so debt is "
        "not financing and working capital has no meaning.", className="small mb-2")]
    missing = inputs.ri_missing
    if missing:
        parts.append(empty_state(f"The residual income value is {queries.NOT_AVAILABLE}: "
                                 + "; ".join(missing) + ". Nothing is filled in.",
                                 "the figures its filings do give, under Statements and Ratios.",
                                 "ri-missing"))
        return html.Div(parts)
    parts.append(risk_free_line(inputs, "ri-risk-free"))
    a = inputs.ri_assumptions(overrides)
    if a is None:
        need = [(s.label, inputs.ri_defaults[s.key].how) for s in val.RI_SPECS
                if inputs.ri_defaults[s.key].value is None and overrides.get(s.key) is None]
        parts.append(empty_state(
            f"The residual income value is {queries.NOT_AVAILABLE} until "
            + "; ".join(f"{label.lower()} is set ({how})" for label, how in need) + ".",
            "a default for every other assumption, on its slider.", "ri-missing"))
        return html.Div(parts)
    try:
        r = val.residual_income(inputs.book_equity, inputs.shares, a)
    except ValueError as e:
        parts.append(html.P(f"Not computed: {e}.", className="small", id="ri-missing"))
        return html.Div(parts)
    parts.append(html.P(
        f"Book equity grows at ROE {pct(a.roe, 2)} x (1 - payout {pct(a.payout_ratio, 2)}) = "
        f"{pct(a.growth, 2)} a year; each year's residual income is (ROE {pct(a.roe, 2)} - cost "
        f"of equity {pct(a.cost_of_equity, 2)}) x opening book equity. After year five the gap "
        f"closes by {pct(a.fade, 0)} a year, so residual income changes by (1 + "
        f"{pct(a.growth, 2)}) x (1 - {pct(a.fade, 0)}) = x{a.persistence:.4f} a year.",
        className="small mb-2", id="ri-how-text"))
    head = html.Thead(html.Tr([html.Th("USD m")] + [html.Th(f"Year {y.t}", className="text-end")
                                                    for y in r.years]))
    lines = [("Opening book equity", "opening_book"), ("Net income", "net_income"),
             ("Dividends", "dividends"), ("Closing book equity", "closing_book"),
             ("Residual income", "residual_income"), ("Present value", "pv")]
    body = [html.Tr([html.Td(label)] + [html.Td(f"{getattr(y, k) / 1e6:,.0f}", className="text-end")
                                        for y in r.years]) for label, k in lines]
    parts.append(dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}))
    summary = [
        (f"Book equity (FY{inputs.fiscal_year})", fmt(r.book_equity, "usd")),
        ("Present value of residual income, years 1-5", fmt(r.pv_residual, "usd")),
        (f"Terminal value {fmt(r.terminal_value, 'usd')}, today", fmt(r.pv_terminal, "usd")),
        ("Equity value", fmt(r.equity_value, "usd")),
        (f"Shares outstanding (cover page, {inputs.shares_as_of})", fmt(inputs.shares, "shares")),
        *([("Share classes (cover page)", val.share_class_note(inputs.share_classes,
                                                                inputs.shares_split_factor))]
          if inputs.share_classes else []),
        ("Book equity per share", per_share(r.book_per_share)),
        ("Residual income value per share", per_share(r.per_share)),
        ("Implied price-to-book (value / book per share)", f"{r.implied_pb:.2f}x"),
    ]
    if inputs.price is not None:
        summary.append((f"Close on {inputs.price_date}",
                        f"${inputs.price:,.2f}, price-to-book {inputs.price / r.book_per_share:.2f}x "
                        f"(value is {pct(r.per_share / inputs.price - 1)} from the price)"))
    else:
        summary.append(("Close", f"{queries.NOT_AVAILABLE}: no stored price, so the value is not "
                        "compared with a price"))
    parts.append(definition_list(summary, "snapshot", id="ri-summary"))
    parts.append(html.H6("Sensitivity: value per share", className="mt-2"))
    parts.append(_grid_table(val.ri_sensitivity(inputs.book_equity, inputs.shares, a)))
    return html.Div(parts)


def ri_live_text(inputs: val.Inputs, overrides: dict[str, float | None]) -> str:
    """One sentence for the live region above the residual income result."""
    if inputs.ri_missing:
        return f"Residual income value {queries.NOT_AVAILABLE}: " + "; ".join(inputs.ri_missing) + "."
    a = inputs.ri_assumptions(overrides)
    if a is None:
        return (f"Residual income value {queries.NOT_AVAILABLE} until every assumption without "
                "a default is set.")
    try:
        r = val.residual_income(inputs.book_equity, inputs.shares, a)
    except ValueError as e:
        return f"Residual income value not computed: {e}."
    text = (f"Residual income value {per_share(r.per_share)} per share at a cost of equity of "
            f"{pct(a.cost_of_equity, 2)}")
    if inputs.price is not None:
        text += (f", {pct(r.per_share / inputs.price - 1)} from the close of "
                 f"${inputs.price:,.2f} on {inputs.price_date}")
    return text + "."


def ri_outputs(inputs: val.Inputs, overrides: dict[str, float | None]) -> tuple:
    """The residual income panel and its live-region sentence."""
    return ri_panel(inputs, overrides), ri_live_text(inputs, overrides)


def ri_card() -> dbc.Card:
    """The residual income card of the Company view, shown instead of the DCF
    card for finance filers."""
    return dbc.Card([
        dbc.CardHeader(["Residual income valuation ", html.Span(
            "(book equity plus the present value of returns above the cost of equity; "
            "for banks, insurers and other finance filers)", className="small text-muted")]),
        dbc.CardBody([dbc.Row([
            dbc.Col([ri_sliders(), download_button("ri", "residual income model")], lg=4),
            dbc.Col([live_region("ri-live"), html.Div(id="ri-result")], lg=8),
        ]), dbc.Row(dbc.Col(attribution_block("ri")))]),
    ], className="mt-3", id="ri-card")


def card_styles(inputs: val.Inputs) -> tuple[dict, dict]:
    """Display styles of the DCF card and the residual income card: a finance
    filer gets the residual income card, every other company the DCF."""
    hide, show = {"display": "none"}, {}
    return (hide, show) if inputs.is_financial else (show, hide)
