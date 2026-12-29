"""DCF card: assumption sliders, the result panel with its sensitivity grid,
the reverse DCF (the growth and margin the close implies), the beta
regression and the value at each end of its interval (beta.py), the Treasury
yield curve behind the discount rate (rates.py), the football field
of value by method (football.py), the terminal value against an exit
multiple (terminal.py), the bear, base and bull
scenarios and the tornado (scenarios.py), the Monte Carlo over the
assumption ranges (simulation.py), and the 3D value surface with the
price drawn as a plane (surface.py)."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import ALL, Input, dcc, html

from .. import queries
from .. import surface as sf
from .. import valuation as val
from ..queries import fmt
from . import theme
from .common import (FIN_TABLE, definition_list, live_region, none_figure, pct, per_share,
                     risk_free_line, slider_label)
from .chart_data import graph_with_data
from .download import download_button
from .economic_profit import growth_section
from .simulation import simulation_section


# What every DCF callback listens to: the thirteen sliders, the mid-year switch,
# the stock-based compensation switch, the synthetic cost of debt switch, the
# RONIC switch and the fade switch.
DCF_IN = (Input({"type": "dcf", "key": ALL}, "value"), Input("dcf-mid-year", "value"),
          Input("dcf-sbc", "value"), Input("dcf-synthetic", "value"),
          Input("dcf-ronic", "value"), Input("dcf-fade", "value"))


def dcf_sliders() -> html.Div:
    """One slider per assumption, in percent. Hover a label for its meaning;
    the line under each slider says how the company's default was derived."""
    rows = []
    for s in val.SPECS:
        lo, hi = round(s.low * s.scale, 2), round(s.high * s.scale, 2)
        unit = "%" if s.unit == "%" else ""
        rows.append(html.Div([
            slider_label(s.label, s.explain, {"type": "dcf", "key": s.key}, unit),
            dcc.Slider(id={"type": "dcf", "key": s.key}, min=lo, max=hi, step=round(s.step * s.scale, 3),
                       value=None, updatemode="drag", marks={lo: f"{lo:g}{unit}", hi: f"{hi:g}{unit}"},
                       tooltip={"placement": "bottom", "always_visible": True},
                       # No number box: Dash commits it, rounded to the step, when
                       # focus leaves it, so tabbing past changed the value. The
                       # value shows in the tooltip; arrows, Home and End move it.
                       allow_direct_input=False),
            html.Div(id={"type": "dcf-how", "key": s.key}, className="dcf-how small text-muted mb-2"),
        ]))
    return html.Div(rows, className="dcf-sliders")


def slider_state(inputs: val.Inputs, blume: bool = False, total: bool = False) -> tuple[list, list]:
    """Slider values (percent, or a plain number for beta; None where no
    default exists) and the 'Default: ...' line under each, in the order of
    val.SPECS. With the Blume switch on, beta starts at the Blume-adjusted
    regression beta (valuation.blume_default); with the total return switch
    on, at the regression on monthly total returns
    (valuation.switched_beta_default)."""
    values, hows = [], []
    for s in val.SPECS:
        d = (val.switched_beta_default(inputs, blume, total) if s.key == "beta"
             else inputs.defaults.get(s.key) or val.Default(None, "follows the WACC" if s.key == "ronic"
                                                            else "follows the operating margin"))
        values.append(None if d.value is None else round(d.value * s.scale, 4))
        shown = pct(d.value) if s.unit == "%" else (None if d.value is None else f"{d.value:.2f}")
        hows.append(f"Default {shown}: {d.how}" if d.value is not None else d.how)
    return values, hows


def dcf_defaults(inputs: val.Inputs, blume, blume_moved: bool, values: list | None,
                 hows: list | None, total=False) -> tuple[list, list]:
    """What the sliders show after a company change or a beta switch (Blume,
    total return): a new company resets every slider to its defaults; a
    switch moves only the beta slider, to the default the two switches give,
    and keeps the rest."""
    new_values, new_hows = slider_state(inputs, bool(blume), bool(total))
    if blume_moved and values and len(values) == len(new_values):
        k = [s.key for s in val.SPECS].index("beta")
        values, hows = list(values), list(hows)
        values[k], hows[k] = new_values[k], new_hows[k]
        return values, hows
    return new_values, new_hows


def _grid_table(grid: val.Grid) -> dbc.Table:
    header = html.Thead(html.Tr([html.Th("WACC (rows), terminal growth (columns)")] +
                                [html.Th(pct(g), className="text-end") for g in grid.growths]))
    body = []
    mid_r, mid_g = len(grid.rates) // 2, len(grid.growths) // 2
    for i, r in enumerate(grid.rates):
        cells = [html.Th(pct(r))]
        for j, v in enumerate(grid.values[i]):
            cls = "text-end" + (" fw-bold table-active" if (i, j) == (mid_r, mid_g) else "")
            cells.append(html.Td(per_share(v) if v is not None else "rate <= growth", className=cls))
        body.append(html.Tr(cells))
    return dbc.Table([header, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-grid")


def bridge_table(lines: list, ev: float, equity: float) -> dbc.Table:
    """Each line from enterprise value to equity value with its sign, its tag
    (or formula) and the accession of the 10-K it comes from, or 'not
    available'; the lease line is listed but not deducted (bridge.py)."""
    head = html.Thead(html.Tr([html.Th("Line"), html.Th("USD", className="text-end"),
                               html.Th("Tag"), html.Th("Accession"), html.Th("Note")]))
    body = [html.Tr([html.Td("Enterprise value (DCF)"), html.Td(fmt(ev, "usd"), className="text-end"),
                     html.Td(""), html.Td(""), html.Td("")])]
    for ln in lines:
        if ln.value is None:
            amount = queries.NOT_AVAILABLE
        else:
            sign = ("-" if ln.sign < 0 else "+") if ln.counted else "(not deducted) "
            amount = sign + fmt(ln.value, "usd")
        body.append(html.Tr([html.Td(("Less " if ln.sign < 0 else "Plus ") + ln.label.lower()),
                             html.Td(amount, className="text-end"),
                             html.Td(ln.source or queries.NOT_AVAILABLE, className="text-break"),
                             html.Td(ln.accession or queries.NOT_AVAILABLE),
                             html.Td(ln.note, className="text-muted")],
                            className="" if ln.counted else "text-muted"))
    body.append(html.Tr([html.Th("Equity value"), html.Th(fmt(equity, "usd"), className="text-end"),
                         html.Td(""), html.Td(""), html.Td("")]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-bridge")


def _value(inputs: val.Inputs, overrides: dict[str, float | None], key: str) -> float | None:
    v = overrides.get(key)
    return v if v is not None else inputs.defaults[key].value


def wacc_text(inputs: val.Inputs, overrides: dict[str, float | None]) -> str:
    """The WACC in words and numbers, from the sliders: cost of equity, cost of
    debt after tax and the weights. Names any input still missing."""
    keys = ("beta", "equity_risk_premium", "cost_of_debt", "tax_rate", "debt_weight")
    v = {k: _value(inputs, overrides, k) for k in keys}
    need = [val.SPECS_BY_KEY[k].label.lower() for k in keys if v[k] is None]
    if need:
        return ("The discount rate is the weighted average cost of capital (WACC); set "
                + ", ".join(need) + " to compute it.")
    rf = inputs.risk_free
    ke = rf + v["beta"] * v["equity_risk_premium"]
    synth = inputs.synthetic_cost_of_debt if overrides.get(val.SYNTHETIC_DEBT) else None
    pre = v["cost_of_debt"] if synth is None else synth
    kd = pre * (1 - v["tax_rate"])
    w = v["debt_weight"]
    which = ("" if synth is None else
             f" (synthetic: 10-year Treasury + the {inputs.credit.rating} spread "
             f"{pct(inputs.credit.spread, 2)}, switch on)")
    return (f"Cost of equity = 10-year Treasury {pct(rf, 2)} (par yield, {inputs.risk_free_date}) "
            f"+ beta {v['beta']:.2f} x equity risk premium {pct(v['equity_risk_premium'], 2)} = "
            f"{pct(ke, 2)}. Cost of debt after tax = {pct(pre, 2)}{which} x (1 - tax "
            f"{pct(v['tax_rate'], 2)}) = {pct(kd, 2)}. Discount rate (WACC) = equity "
            f"{pct(1 - w, 2)} x {pct(ke, 2)} + debt {pct(w, 2)} x {pct(kd, 2)} = "
            f"{pct((1 - w) * ke + w * kd, 2)}.")


def dcf_panel(inputs: val.Inputs, overrides: dict[str, float | None]) -> html.Div:
    """Everything right of the sliders, recomputed on every slider move.
    `overrides` are fractions keyed by assumption (None = use the default)."""
    parts = []
    if inputs.is_financial:
        parts.append(dbc.Alert(
            f"SIC {inputs.sic} is a bank, insurer or other financial company. A free cash flow "
            "DCF does not suit it: borrowing and lending are its business, so debt is not "
            "financing and capex says little. The Company view values it by residual income "
            "instead.",
            color="warning", className="small py-2"))
    if inputs.risk_free is None:
        parts.append(html.P("No 10-year Treasury yield is stored, so there is no discount rate.",
                            className="small"))
        return html.Div(parts)
    parts.append(risk_free_line(inputs, "dcf-risk-free"))
    a = inputs.assumptions(overrides)
    parts.append(html.P(wacc_text(inputs, overrides), className="small mb-2", id="dcf-wacc"))
    if inputs.base is None:
        parts.append(html.P("The DCF is not available: the latest filing lacks "
                            + ", ".join(m.replace("_", " ") for m in inputs.missing_base)
                            + ". These are never filled in with zero.", className="small"))
        return html.Div(parts)
    if a is None:
        need = [s.label.lower() for s in inputs.missing_assumptions(overrides)]
        extra = (" Stock-based compensation is needed here because it is a separate line "
                 "(see the switch under the sliders)."
                 if "sbc_rate" in {s.key for s in inputs.missing_assumptions(overrides)} else "")
        parts.append(html.P("Set " + ", ".join(need) + " with the slider to run the DCF; the "
                            "filings give no default (see the note under the slider)." + extra,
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
             ("Capex beyond depreciation", "capital"), ("Increase in working capital", "working_capital"),
             (stock_pay_label(a), "sbc"), ("Free cash flow", "fcf"), ("Present value", "pv")]
    body = [html.Tr([html.Td(label)] + [html.Td(f"{getattr(y, k) / 1e6:,.0f}", className="text-end")
                                        for y in r.years]) for label, k in lines]
    if a.fade:
        # Years 6-10 move growth and margin, so the table shows both.
        body[:0] = [html.Tr([html.Td(label)] + [html.Td(pct(getattr(y, k), 2), className="text-end")
                                                 for y in r.years])
                    for label, k in (("Revenue growth", "growth"), ("Operating margin", "margin"))]
    parts.append(dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}))
    b = inputs.base
    timing = ("mid-year: year t discounted by (1 + WACC)^(t - 0.5)" if a.mid_year else
              "end of year: year t discounted by (1 + WACC)^t")
    stock_pay = stock_pay_text(a)
    parts.append(definition_list([
        ("Cash flow timing", timing),
        ("Stock-based compensation", stock_pay),
        (f"Present value of years 1 to {r.last_year}", fmt(r.pv_fcf, "usd")),
        (f"Terminal cash flow (year {r.last_year + 1})", terminal_text(r, a)),
        (f"Terminal value {fmt(r.terminal_value, 'usd')}, today", fmt(r.pv_terminal, "usd")
         + f" ({pct(r.terminal_share)} of enterprise value)"),
        ("Enterprise value", fmt(r.enterprise_value, "usd")),
    ], "snapshot", id="dcf-ev"))
    parts.append(html.H6(f"Bridge to equity value (FY{inputs.fiscal_year} balance sheet)",
                         className="mt-2"))
    parts.append(bridge_table(inputs.bridge, r.enterprise_value, r.equity_value))
    summary = [
        ("Equity value", fmt(r.equity_value, "usd")),
        (f"Shares outstanding (cover page, {inputs.shares_as_of})", fmt(b.shares, "shares")),
        *([("Share classes (cover page)", val.share_class_note(inputs.share_classes,
                                                                inputs.shares_split_factor))]
          if inputs.share_classes else []),
        ("DCF value per share", per_share(r.per_share)),
    ]
    dil = inputs.dilution(r.equity_value)
    summary.append(("Diluted share count (latest 10-K)", dil.note() if dil else
                    f"{queries.NOT_AVAILABLE}: the FY{inputs.fiscal_year} 10-K tags no diluted "
                    "weighted average share count"))
    if inputs.price is not None:
        summary.append((f"Close on {inputs.price_date}", f"${inputs.price:,.2f} (DCF value is "
                        f"{pct(r.per_share / inputs.price - 1)} from the price)"))
    else:
        summary.append(("Close", f"{queries.NOT_AVAILABLE}: no stored price for this company, so "
                        "the DCF value is not compared with a price"))
    if a.reinvestment_rate > 0:
        summary.append(("Implied return on new investment (growth / reinvestment rate)",
                        pct(a.revenue_growth / a.reinvestment_rate)))
    parts.append(definition_list(summary, "snapshot", id="dcf-summary"))
    parts.append(reverse_dcf_block(inputs, a))
    parts.append(html.H6("Sensitivity: value per share", className="mt-2"))
    parts.append(_grid_table(val.sensitivity(inputs.base, a)))
    return html.Div(parts)


def _implied_cell(im: val.Implied | None) -> str:
    if im is None:
        return queries.NOT_AVAILABLE
    return pct(im.value) if im.solved else "no solution in range"


def reverse_dcf_block(inputs: val.Inputs, a: val.Assumptions) -> html.Div:
    """What the close implies: the revenue growth (margin at the slider) and the
    operating margin (growth at the slider) at which the DCF value equals the
    close, every other assumption at the sliders, beside the slider, the
    default and the company's own last three years."""
    rec = inputs.record or val.Record(None, "not available", None, "not available")
    rv = val.reverse_dcf(inputs.base, a, inputs.price, rec)
    head = html.Thead(html.Tr([html.Th("Assumption")] + [
        html.Th(h, className="text-end") for h in
        ("Close implies", "Slider", "Default", "Own last three years")]))
    rows = []
    for key, im, own in (("revenue_growth", rv.growth, rec.growth),
                         ("operating_margin", rv.margin, rec.margin)):
        rows.append(html.Tr([html.Th(val.SPECS_BY_KEY[key].label)] + [
            html.Td(x, className="text-end") for x in
            (_implied_cell(im), pct(getattr(a, key)), pct(inputs.defaults[key].value), pct(own))]))
    if inputs.price is None:
        notes = [rv.reason]
    else:
        lo_g, hi_g, _ = val.REVERSE_RANGES["revenue_growth"]
        lo_m, hi_m, _ = val.REVERSE_RANGES["operating_margin"]
        notes = [rv.growth_sentence(), rv.margin_sentence(),
                 f"Each is solved by bisection (to a bracket narrower than {val.REVERSE_TOLERANCE:g}) "
                 f"with the other assumptions at the sliders, searching growth from {pct(lo_g)} to {pct(hi_g)} a "
                 f"year and margin from {pct(lo_m)} to {pct(hi_m)}; the close is "
                 f"${inputs.price:,.2f} on {inputs.price_date}."]
    return html.Div([
        html.H6("Reverse DCF: what the close already expects", className="mt-2"),
        dbc.Table([head, html.Tbody(rows)], **{**FIN_TABLE, "hover": False}, id="dcf-reverse-table"),
        html.Div([html.P(n, className="small mb-1") for n in notes], id="dcf-reverse-note"),
    ], id="dcf-reverse")


SURFACE_VIEWS = [
    {"label": "WACC x terminal growth", "value": "rate_growth"},
    {"label": "Revenue growth x operating margin", "value": "growth_margin"},
]
# Colours come from the design tokens (theme.py): a sequential blue scale
# (light = low value, dark = high), a neutral grey price plane and one
# contrasting orange for where the price cuts the surface.


def surface_figure(s: sf.Surface, price_date: str | None = None, dark: bool = True) -> go.Figure:
    """The value surface, the price plane, the line where they meet and the
    current assumptions as a marker. Axes in percent, value in dollars."""
    pct = lambda xs: [round(x * 100, 4) for x in xs]   # noqa: E731
    x, y = pct(s.ys), pct(s.xs)
    xl, yl = s.y_label, s.x_label
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = go.Figure()
    fig.add_trace(go.Surface(
        x=x, y=y, z=s.values, colorscale=theme.scale(name), name="DCF value per share",
        colorbar=dict(title="Value per share ($)", thickness=12, len=0.7),
        hovertemplate=f"{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>Value $%{{z:,.2f}}<extra></extra>"))
    if s.price is not None:
        fig.add_trace(go.Surface(
            x=x, y=y, z=[[s.price] * len(x) for _ in y], name="Price plane", showlegend=True,
            colorscale=[[0, t["chart-plane"]], [1, t["chart-plane"]]], showscale=False, opacity=0.35,
            hovertemplate=f"Close ${s.price:,.2f}" + (f" on {price_date}" if price_date else "")
                          + "<extra></extra>"))
        lo, hi = min(s.ys), max(s.ys)
        pts = [(yi, xi) for xi, yi in zip(s.xs, s.implied) if yi is not None and lo <= yi <= hi]
        if pts:
            fig.add_trace(go.Scatter3d(
                x=[p[0] * 100 for p in pts], y=[p[1] * 100 for p in pts], z=[s.price] * len(pts),
                mode="lines", line=dict(color=t["chart-implied"], width=6),
                name="Value = price",
                hovertemplate=f"{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>Value = price<extra></extra>"))
    fig.add_trace(go.Scatter3d(
        x=[s.base_y * 100], y=[s.base_x * 100], z=[s.base_value], mode="markers",
        marker=dict(size=6, color=t["chart-marker"], symbol="diamond"),
        name="Current sliders",
        hovertemplate=f"Current sliders<br>{yl} %{{y:.2f}}%<br>{xl} %{{x:.2f}}%<br>"
                      "Value $%{z:,.2f}<extra></extra>"))
    fig.update_layout(
        # The figure sits in the DCF card, so its ground is the raised surface.
        template=theme.plotly_template(name, "raised"), height=520,
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h", y=1.02, x=0),
        scene=dict(xaxis_title=f"{xl} (%)", yaxis_title=f"{yl} (%)",
                   zaxis_title="Value per share ($)", camera=dict(eye=dict(x=1.6, y=-1.6, z=0.9))))
    return fig


def _dollars(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def _lower(label: str) -> str:
    return label if label.isupper() else label.lower()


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
    parts = [f"Close {per_share(s.price)} on {price_date}. The surface runs from "
             f"{_dollars(min(cells))} to {_dollars(max(cells))} a share; "
             f"{sum(v >= s.price for v in cells)} of its {len(cells)} points "
             f"({pct(share)}) are worth at least the price."]
    if need is None:
        parts.append(f"At the current {_lower(s.x_label)} of {pct(s.base_x, 2)} no "
                     f"{_lower(s.y_label)} gives the price.")
    else:
        where = "" if lo <= need <= hi else \
            f", outside the {pct(lo, 2)} to {pct(hi, 2)} shown"
        parts.append(f"At the current {_lower(s.x_label)} of {pct(s.base_x, 2)} the price "
                     f"needs {_lower(s.y_label)} at {pct(need, 2)}{where} (the slider says "
                     f"{pct(s.base_y, 2)}).")
    parts.append("The orange line, where shown, is every pair at which the DCF equals the price; "
                 "the other assumptions stay at the sliders.")
    return " ".join(parts)


def dcf_surface(inputs: val.Inputs, overrides: dict[str, float | None], view: str,
                dark: bool = True) -> tuple[go.Figure, str]:
    """The 3D view for the current sliders, or an empty figure and the reason."""
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None:
        return none_figure(dark, "raised"), "The 3D view appears once the DCF above can run."
    if a.discount_rate <= a.terminal_growth:
        return none_figure(dark, "raised"), "Not computed: the WACC must be above terminal growth."
    s = sf.build(view, inputs.base, a, inputs.price)
    return surface_figure(s, inputs.price_date, dark), surface_note(s, inputs.price_date)


def dcf_live_text(inputs: val.Inputs, overrides: dict[str, float | None]) -> str:
    """One sentence for the live region above the DCF result: the value per
    share and its gap to the close, or why there is no value."""
    if inputs.risk_free is None:
        return "DCF not available: no 10-year Treasury yield is stored."
    if inputs.base is None:
        return ("DCF not available: the latest filing lacks "
                + ", ".join(m.replace("_", " ") for m in inputs.missing_base) + ".")
    a = inputs.assumptions(overrides)
    if a is None:
        return "DCF not available until every assumption without a default is set."
    try:
        r = val.dcf(inputs.base, a)
    except ValueError as e:
        return f"DCF not computed: {e}."
    text = f"DCF value {per_share(r.per_share)} per share at a WACC of {pct(a.wacc, 2)}"
    if inputs.price is not None:
        text += (f", {pct(r.per_share / inputs.price - 1)} from the close of "
                 f"${inputs.price:,.2f} on {inputs.price_date}")
    return text + "."


def terminal_text(r: val.DCFResult, a: val.Assumptions) -> str:
    """How the first terminal year's free cash flow is built: from RONIC (the
    value driver formula, issue 173) or, with the switch off, the last
    forecast year's reinvestment rate kept for ever."""
    n, g = r.last_year, r.terminal_growth
    if not r.ronic_rule:
        return (f"switch off: year {n} cash after reinvestment {fmt(r.terminal_cash, 'usd')} x (1 + "
                f"{pct(g, 2)}) - working capital {fmt(r.terminal_wc, 'usd')} x {pct(g, 2)} = "
                f"{fmt(r.terminal_fcf, 'usd')}: the {pct(a.reinvestment_rate, 2)} reinvestment rate "
                "is kept for ever, whatever growth it would pay for")
    if abs(r.ronic - r.discount_rate) <= 1e-12:
        verdict = "RONIC equals the WACC, so terminal growth adds no value"
    elif r.ronic > r.discount_rate:
        verdict = "RONIC is above the WACC, so terminal growth adds value"
    else:
        verdict = "RONIC is below the WACC, so terminal growth destroys value"
    sbc = (f" - stock pay line {fmt(r.terminal_sbc, 'usd')}" if r.terminal_sbc else "")
    return (f"NOPAT {fmt(r.terminal_nopat, 'usd')} - reinvestment {fmt(r.terminal_reinvestment, 'usd')} "
            f"(NOPAT x terminal growth {pct(g, 2)} / RONIC {pct(r.ronic, 2)}){sbc} = "
            f"{fmt(r.terminal_fcf, 'usd')}; {verdict}")


def stock_pay_label(a: val.Assumptions) -> str:
    """The DCF table's stock pay row: what the line does on these assumptions."""
    return "Stock pay (negative: added back)" if a.sbc_share < 0 else "Stock-based compensation"


def stock_pay_text(a: val.Assumptions) -> str:
    """One sentence on how stock pay enters the free cash flow: a cost counted
    once with the switch on, added back as non-cash with it off."""
    if a.count_sbc and a.sbc_in_margin:
        return ("a cost, counted once inside the operating margin: GAAP operating income is "
                "already after the stock pay expense, so no separate line is subtracted")
    if a.count_sbc:
        return (f"subtracted at {pct(a.sbc_rate, 2)} of revenue each year: the reinvestment rate "
                "comes from reported free cash flow, which adds stock pay back, so it is counted "
                "once here")
    if a.sbc_in_margin:
        return (f"added back at {pct(a.sbc_rate, 2)} of revenue each year (switch off), as the "
                "cash flow statement does: the value assumes the shares staff are paid in cost "
                "owners nothing")
    return ("left added back (switch off): the reinvestment rate comes from reported free cash "
            "flow, which already adds stock pay back, so the value assumes the shares staff are "
            "paid in cost owners nothing")


def dcf_outputs(inputs: val.Inputs, overrides: dict[str, float | None]) -> tuple:
    """What one slider move redraws: the panel, and the sentence for the
    live region that a screen reader announces after the move."""
    return dcf_panel(inputs, overrides), dcf_live_text(inputs, overrides)


def overrides_from_sliders(values: list, mid_year: bool = False,
                           count_sbc: bool | None = True,
                           inputs: val.Inputs | None = None,
                           synthetic: bool | None = False, ronic: bool | None = True,
                           fade: bool | None = False) -> dict[str, float | None]:
    """Slider values (percent, or a plain number for beta, in the order of
    val.SPECS) as fractions keyed by assumption; None where a slider is empty.
    The mid-year switch rides along under val.MID_YEAR and the stock-based
    compensation switch under val.COUNT_SBC (None, before the switch has
    drawn, counts as on, its default), the synthetic cost of debt switch
    under val.SYNTHETIC_DEBT (off by default), the RONIC switch under
    val.RONIC_RULE (None counts as on, its default) and the fade switch under
    val.FADE (off by default). Given the company's inputs, a slider
    still at its default (as slider_state rounds it) counts as no override,
    as on the residual income card, so the card shows the default to full
    precision and the waterfall gives an untouched slider no bar. A beta
    slider at the Blume-adjusted default is that default to full precision."""
    shown = slider_state(inputs)[0] if inputs is not None else [None] * len(val.SPECS)
    out = {s.key: (None if v is None or v == d else v / s.scale)
           for s, v, d in zip(val.SPECS, values, shown)}
    if inputs is not None and out.get("beta") is not None:
        # The beta slider at a switched default (Blume-adjusted, on total
        # returns or both, as the switches set it, rounded) is that default
        # to full precision.
        for blume, total in ((True, False), (False, True), (True, True)):
            b = val.switched_beta_default(inputs, blume, total)
            if b.value is not None and out["beta"] == round(b.value, 4):
                out["beta"] = b.value
                break
    out[val.MID_YEAR] = bool(mid_year)
    out[val.COUNT_SBC] = count_sbc is not False
    out[val.SYNTHETIC_DEBT] = bool(synthetic)
    out[val.RONIC_RULE] = ronic is not False
    out[val.FADE] = bool(fade)
    return out


def attribution_block(prefix: str) -> list:
    """Heading, intro, waterfall and sentence of the change from the default
    value to the value at the sliders (views/attribution.py)."""
    return [
        html.H6("What moved the value: from the default to your sliders", className="mt-3"),
        html.P("A bar per assumption moved from its default, in the sliders' order; together "
               "they add up to the change. Hover a bar for the assumption's default and slider "
               "value.", className="small text-muted mb-1"),
        graph_with_data(f"{prefix}-attribution", {"displaylogo": False}),
        html.P(id=f"{prefix}-attribution-note", className="small"),
    ]


def rates_section() -> list:
    """The Rates card under the WACC lines (views/rates.py): the stored
    Treasury curve on three dates, and the 10-year, 2-year, spread and the
    value per share at every month end."""
    from .rates import EARLIER
    return [
        html.H6("Rates: the Treasury curve behind the discount rate", className="mt-3"),
        html.P("The cost of equity starts from one point of this curve, the 10-year par yield "
               "(marked). Each line is the whole curve on one day: what the US government pays "
               "to borrow for 1 month to 30 years. Hover a point for its maturity and yield.",
               className="small text-muted mb-1"),
        dbc.RadioItems(id="rates-earlier", options=EARLIER, value=1, inline=True,
                       className="small"),
        graph_with_data("rates-curve", {"displaylogo": False}),
        html.Div(id="rates-box", className="small"),
        html.P("Below: the 10-year and 2-year yields and their spread at every month end, "
               "and the DCF value per share recomputed at each month end's 10-year yield with "
               "every other assumption at the sliders.", className="small text-muted mb-1 mt-2"),
        graph_with_data("rates-history", {"displaylogo": False}),
    ]


def credit_section() -> list:
    """The Credit section under the Rates card (views/credit.py): interest
    coverage against the rating bands, the rating, spread and synthetic cost
    of debt beside the DCF's default, and the other two credit measures."""
    return [
        html.H6("Credit: the cost of debt against a synthetic rating", className="mt-3"),
        html.P("Interest coverage is operating profit (EBIT) over interest expense: how many "
               "times the year's profit pays the year's interest. A published table turns it "
               "into the bond rating companies with that coverage tend to have, and the extra "
               "yield over Treasuries their bonds pay. Each band is shaded; hover a point for "
               "its year, coverage and rating.", className="small text-muted mb-1"),
        graph_with_data("credit-chart", {"displaylogo": False}),
        html.Div(id="credit-box", className="small"),
    ]


def dcf_card() -> dbc.Card:
    """The DCF card of the Company view: sliders, result and the 3D view."""
    return dbc.Card([
        dbc.CardHeader(["DCF valuation ", html.Span(
            "(five years of free cash flow, ten with the fade, plus a terminal value; hover "
            "an assumption for its meaning)", className="small text-muted")]),
        dbc.CardBody([dbc.Row([
            dbc.Col([
                dcf_sliders(),
                dbc.Switch(
                    id="dcf-mid-year", value=False, className="small",
                    label="Mid-year discounting: cash arrives through each year, so every present "
                          "value is multiplied by (1 + WACC)^0.5"),
                dbc.Switch(
                    id="dcf-sbc", value=True, className="small",
                    label="Count stock-based compensation as a cost, once (on by default: the "
                          "operating margin is already after it; off adds the slider's share of "
                          "revenue back as non-cash, as reported free cash flow does)"),
                dbc.Switch(
                    id="dcf-synthetic", value=False, className="small",
                    label="Synthetic cost of debt: use the 10-year Treasury + the default spread "
                          "of the rating the latest interest coverage implies in the WACC, "
                          "instead of the cost of debt slider (off by default; see Credit "
                          "below)"),
                dbc.Switch(
                    id="dcf-blume", value=False, className="small",
                    label="Blume-adjusted beta: start the beta slider at 0.67 x the regression "
                          "beta + 0.33, since betas drift toward 1 over time (off by default: "
                          "the raw regression beta)"),
                dbc.Switch(
                    id="dcf-total-return", value=False, className="small",
                    label="Beta on total returns: start the beta slider at the regression on "
                          "monthly returns with dividends reinvested, the stock's and SPY's (off "
                          "by default: price returns, so the value does not move unasked)"),
                dbc.Switch(
                    id="dcf-ronic", value=True, className="small",
                    label="Pay for terminal growth: after the forecast years reinvest terminal "
                          "growth / RONIC of after-tax operating profit (on by default; off keeps "
                          "the last forecast year's reinvestment rate for ever, the rule before "
                          "issue 173)"),
                dbc.Switch(
                    id="dcf-fade", value=False, className="small",
                    label="Fade over years 6 to 10: growth and operating margin move in straight "
                          "lines from the year-5 values to terminal growth and the terminal "
                          "margin slider (off by default)"),
                download_button("dcf", "DCF"),
            ], lg=4),
            dbc.Col([live_region("dcf-live"), html.Div(id="dcf-result")], lg=8),
        ]), dbc.Row(dbc.Col(growth_section())), dbc.Row(dbc.Col(rates_section())),
        dbc.Row(dbc.Col(credit_section())), dbc.Row([
            dbc.Col([
                html.H6("Beta: the regression behind the cost of equity", className="mt-3"),
                html.P("Each point is one month: the stock's return against SPY's. Beta is the "
                       "slope of the fitted line; the shaded band is where the line itself could "
                       "lie, at 95% confidence, given how scattered the months are. Hover a "
                       "point for its month and both returns.", className="small text-muted mb-1"),
                html.Div(graph_with_data("dcf-beta", {"displaylogo": False}), id="dcf-beta-chart"),
            ], lg=7),
            dbc.Col(html.Div(id="dcf-beta-box", className="small"), lg=5, className="mt-lg-5"),
        ]), dbc.Row(dbc.Col(attribution_block("dcf"))), dbc.Row(dbc.Col([
            html.H6("Football field: value per share by method", className="mt-3"),
            html.P("The DCF across its sensitivity grid, the company's own figures at the low, "
                   "median and high multiple of its five nearest peers, and the price range of "
                   "the last 52 weeks, against the base DCF and the latest close. Hover a bar "
                   "for the peers and their multiples.", className="small text-muted mb-1"),
            graph_with_data("dcf-football", {"displaylogo": False}),
            html.Div(id="dcf-football-detail", className="small"),
        ])), dbc.Row(dbc.Col([
            html.H6("Terminal value: perpetuity growth against an exit multiple", className="mt-3"),
            html.P("The terminal value above grows the year-5 cash flow forever; an analyst checks "
                   "it against what comparable companies trade at. Left, the EV/EBITDA and EV/EBIT "
                   "that terminal value implies; right, a terminal value at the five nearest peers' "
                   "median EV/EBITDA and the terminal growth that implies.",
                   className="small text-muted mb-1"),
            html.Div(id="dcf-exit-box"),
            graph_with_data("dcf-exit-grid", {"displaylogo": False}),
        ])), dbc.Row([
            dbc.Col([
                html.H6("Scenarios from the company's own years", className="mt-3"),
                html.P("Bear, base and bull take revenue growth and operating margin at the "
                       "25th, 50th and 75th percentile of the company's filed years; every "
                       "other assumption stays at the sliders.", className="small text-muted mb-1"),
                html.Div(id="dcf-scenarios-box"),
            ], lg=5),
            dbc.Col([
                html.H6("Tornado: which assumption moves the value most", className="mt-3"),
                graph_with_data("dcf-tornado", {"displaylogo": False}),
                html.P(id="dcf-tornado-note", className="small"),
            ], lg=7),
        ]), dbc.Row(dbc.Col(simulation_section())), dbc.Row(dbc.Col([
            html.H6("3D view: value per share against the price", className="mt-3"),
            dbc.RadioItems(id="dcf-surface-view", options=SURFACE_VIEWS,
                           value="rate_growth", inline=True, className="small"),
            graph_with_data("dcf-surface", {"displaylogo": False}),
            html.P(id="dcf-surface-note", className="small"),
        ]))]),
    ], className="mt-3", id="dcf-card")
