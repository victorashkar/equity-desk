"""The waterfall from the default value to the value at the sliders, on the
DCF card and the residual income card (valuation.attribution and
valuation.ri_attribution split the change by Shapley values).

Read top to bottom: the default value is a bar from zero (accent), each moved
assumption a floating bar from the running total, up in the positive colour
and down in the negative one, and the value at the sliders a bar from zero.
The bars keep the sliders' order, so a move redraws them in place; the
figure carries the design system's transition (none under reduced motion)
while its rows stay the same, and redraws at once when a row comes or goes.
Hovering a bar gives the assumption's default and slider value and the
running value after it; 'Show data' lists the same numbers.

A slider still at its company default (as the slider rounds it) counts as not
moved, as on the residual income card, so the default bar is the default DCF
to full precision and an untouched slider never gets a bar.
"""

from __future__ import annotations

import textwrap

import plotly.graph_objects as go

from .. import valuation as val
from . import theme
from .common import none_figure, pct, per_share
from .compare import transition
from .dcf import overrides_from_sliders
from .residual import overrides_from_ri_sliders

GROUND = "raised"
ROW_HEIGHT, PAD = 34, 70
START_LABEL, END_LABEL = "Default value", "Value at the sliders"


def input_text(unit: str, x) -> str:
    """An assumption's value as the slider shows it."""
    if unit == "switch":
        return "on" if x else "off"
    return f"{x:.2f}" if unit == "x" else pct(x, 2)


def signed(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}"


def _wrap(label: str, width: int = 24) -> str:
    return "<br>".join(textwrap.wrap(label, width))


def waterfall_figure(att: val.Attribution, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The waterfall of an available attribution."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    rows, run = [], att.start
    rows.append(("total", START_LABEL, 0.0, att.start, ["", "", per_share(att.start), "start"]))
    for p in att.parts:
        rows.append(("step", _wrap(p.label), run, p.effect,
                     [input_text(p.unit, p.old), input_text(p.unit, p.new),
                      per_share(run + p.effect), p.key]))
        run += p.effect
    rows.append(("total", END_LABEL, 0.0, att.end, ["", "", per_share(att.end), "end"]))
    names = [r[1] for r in rows]
    fig = go.Figure()
    groups = (("Default and slider values", lambda kind, x: kind == "total", t["accent"]),
              ("Raises the value", lambda kind, x: kind == "step" and x >= 0, t["positive"]),
              ("Lowers the value", lambda kind, x: kind == "step" and x < 0, t["negative"]))
    for name, test, colour in groups:
        sel = [r for r in rows if test(r[0], r[3])]
        fig.add_trace(go.Bar(
            orientation="h", name=name, y=[r[1] for r in sel], x=[r[3] for r in sel],
            base=[r[2] for r in sel], width=0.6,
            marker=dict(color=colour, line=dict(width=0), cornerradius=3),
            customdata=[r[4] for r in sel],
            hovertemplate=("<b>%{y}</b><br>Default %{customdata[0]}, at the slider "
                           "%{customdata[1]}<br>Change %{x:+$,.2f}, value after "
                           "%{customdata[2]}<extra></extra>") if name != groups[0][0] else
                          "<b>%{y}</b><br>%{customdata[2]} per share<extra></extra>"))
    # Each bar's amount just right of its right end.
    fig.add_trace(go.Scatter(
        x=[max(r[2], r[2] + r[3]) for r in rows], y=names, mode="text",
        text=[per_share(r[3]) if r[0] == "total" else signed(r[3]) for r in rows],
        textposition="middle right", cliponaxis=False, showlegend=False, hoverinfo="skip",
        textfont=dict(color=t["text"], size=theme.px(t["text-xs"]))))
    ends = [v for r in rows for v in (r[2], r[2] + r[3])] + [0.0]
    lo, hi = min(ends), max(ends)
    span = (hi - lo) or 1.0
    fig.update_layout(
        template=theme.plotly_template(theme.figure_theme(dark), GROUND),
        height=PAD + ROW_HEIGHT * len(rows), margin=dict(l=0, r=8, t=8, b=8),
        barmode="overlay", bargap=0.3, hovermode="closest", transition=transition(reduced),
        legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                    font_size=theme.px(t["text-xs"])),
        hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_yaxes(type="category", categoryorder="array", categoryarray=names,
                     autorange="reversed", automargin=True,
                     tickfont=dict(size=theme.px(t["text-xs"])))
    fig.update_xaxes(tickprefix="$", tickformat=",.0f", zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True,
                     range=[lo - 0.04 * span, hi + 0.3 * span])
    return fig


DCF_PAIRS = "growth with margin or the WACC with terminal growth"
RI_PAIRS = "ROE with the cost of equity or the payout ratio with the fade"


def note(att: val.Attribution, what: str, pairs: str = DCF_PAIRS) -> str:
    """The sentence under the waterfall: the parts add up to the change."""
    if not att.parts:
        return (f"No assumption has moved from its default, so the {what} at the sliders is the "
                f"default, {per_share(att.start)} per share. Move a slider to see what it adds.")
    n = len(att.parts)
    top = max(att.parts, key=lambda p: abs(p.effect))
    text = (f"{per_share(att.start)} at the defaults to {per_share(att.end)} at the sliders "
            f"({signed(att.total)}); the {n} moved assumption{'s' if n > 1 else ''} "
            f"add{'' if n > 1 else 's'} up to that change exactly.")
    if n > 1:
        text += (f" {top.label} moves it most ({signed(top.effect)}). Each bar is the average of "
                 f"what that assumption adds over every order of moving the {n} (its Shapley "
                 f"value), so effects that depend on each other, such as {pairs}, are shared "
                 "equally and no order is favoured.")
    return text


def dcf_attribution(inputs: val.Inputs, values: list, mid_year: bool, count_sbc,
                    dark: bool = True, reduced: bool = False,
                    synthetic: bool = False, ronic: bool | None = True,
                    fade: bool = False) -> tuple[go.Figure, str]:
    """The DCF card's waterfall and its sentence, for the sliders and switches."""
    over = overrides_from_sliders(values, mid_year, count_sbc, inputs, synthetic, ronic, fade)
    default, current = inputs.assumptions({}), inputs.assumptions(over)
    if inputs.base is None or current is None:
        return none_figure(dark, GROUND), "The waterfall appears once the DCF above can run."
    if default is None:
        return none_figure(dark, GROUND), ("Not available: the company has no default for every "
                                           "assumption, so there is no default value to start from.")
    att = val.attribution(inputs.base, default, current)
    if not att.available:
        return none_figure(dark, GROUND), f"The waterfall is {att.reason}."
    return waterfall_figure(att, dark, reduced), note(att, "DCF value")


def ri_attribution(inputs: val.Inputs, values: list, dark: bool = True,
                   reduced: bool = False) -> tuple[go.Figure, str]:
    """The residual income card's waterfall and its sentence."""
    if not inputs.is_financial or inputs.ri_missing:
        return none_figure(dark, GROUND), ""
    default = inputs.ri_assumptions({})
    current = inputs.ri_assumptions(overrides_from_ri_sliders(values, inputs))
    if default is None or current is None:
        return none_figure(dark, GROUND), ("Not available until every assumption has a value, "
                                           "including its default.")
    att = val.ri_attribution(inputs.book_equity, inputs.shares, default, current)
    if not att.available:
        return none_figure(dark, GROUND), f"The waterfall is {att.reason}."
    return waterfall_figure(att, dark, reduced), note(att, "residual income value", RI_PAIRS)


def keep_rows_still(fig: go.Figure, previous: dict | None) -> go.Figure:
    """Plotly animates bar lengths but not a category axis gaining or losing
    a row: with a transition the new row is left undrawn and the margins stay
    those of the old figure. So the figure moves with the transition only
    while its rows are the ones already drawn, and is redrawn at once when a
    slider leaves or returns to its default."""
    old = (((previous or {}).get("layout") or {}).get("yaxis") or {}).get("categoryarray")
    new = fig.layout.yaxis.categoryarray
    if old is None or new is None or list(old) != list(new):
        fig.layout.transition = None
    return fig


def register(app, db) -> None:
    """The two waterfalls' callbacks: redrawn on every slider or switch move,
    a new company, the theme and the browser's reduced-motion setting."""
    from dash import ALL, Input, Output, State

    from .dcf import DCF_IN
    from .theme import theme_name

    @app.callback(Output("dcf-attribution", "figure"), Output("dcf-attribution-note", "children"),
                  Input("ticker", "value"), *DCF_IN, Input("theme-light", "value"),
                  Input("reduced-motion", "data"), State("dcf-attribution", "figure"))
    def _dcf_attribution(ticker, values, mid, sbc, synth, ronic, fade, light, reduced, previous):
        fig, note = dcf_attribution(val.company_inputs(db.cursor(), ticker), values, mid, sbc,
                                    dark=theme_name(light) == "dark", reduced=bool(reduced),
                                    synthetic=bool(synth), ronic=ronic, fade=bool(fade))
        return keep_rows_still(fig, previous), note

    @app.callback(Output("ri-attribution", "figure"), Output("ri-attribution-note", "children"),
                  Input("ticker", "value"), Input({"type": "ri", "key": ALL}, "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"),
                  State("ri-attribution", "figure"))
    def _ri_attribution(ticker, values, light, reduced, previous):
        fig, note = ri_attribution(val.company_inputs(db.cursor(), ticker), values,
                                   dark=theme_name(light) == "dark", reduced=bool(reduced))
        return keep_rows_still(fig, previous), note
