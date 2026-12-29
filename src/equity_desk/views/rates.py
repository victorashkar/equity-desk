"""The Rates card of the DCF card: the stored Treasury par yield curves
behind the discount rate.

Top, the whole curve (1 month to 30 years, maturity on a log axis so the
short end is not crushed) on three dates: the date of the 10-year yield the
DCF uses, an earlier date (one year before by default; three or five with
the switch) and the filing date of the company's latest 10-K. A date the
bond market was closed takes the latest curve before it. The 10-year point
the cost of equity uses is marked and labelled with its date and whether it
is stale (valuation.risk_free_note).

Below, two small multiples on one month-end axis (queries.month_end_yields:
the last bond market business day of each month, bond_calendar.py): the
10-year and 2-year yields and their spread with the stretches of inverted
curve shaded (queries.inverted_stretches), and the DCF value per share at
each month end's 10-year yield with every other assumption at the sliders
(valuation.value_at_rates), so the reader sees how much the rate alone
moves the value. Both figures carry the design system's transition, none
under reduced motion, and a 'Show data' table (chart_data.py).
"""

from __future__ import annotations

from datetime import date, timedelta

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html
from plotly.subplots import make_subplots

from .. import queries
from .. import valuation as val
from . import theme
from .common import FIN_TABLE, pct, per_share
from .compare import transition

GROUND = "raised"         # the charts sit in the DCF card
CURVE_HEIGHT = 380
HISTORY_HEIGHT = 460
# The earlier curve: this many years before the DCF's date (the switch).
EARLIER = [{"label": "1 year earlier", "value": 1}, {"label": "3 years earlier", "value": 3},
           {"label": "5 years earlier", "value": 5}]
# Maturities labelled on the log axis (the others are drawn, not labelled).
AXIS_TENORS = ("1 Mo", "3 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr",
               "30 Yr")
TEN = "10 Yr"


def years_before(day: str, n: int) -> str:
    """The same calendar day n years earlier (28 February for 29 February)."""
    for _ in range(n):
        day = queries.one_year_before(day)
    return day


def x_years(years: float) -> float:
    """A maturity as plotted and tabled: years to four decimals (1 month 0.0833)."""
    return round(years, 4)


def curve_dates(con, inputs: val.Inputs, earlier: int = 1) -> list[tuple[str, str, queries.Curve]]:
    """(key, label, curve) of each curve drawn, the DCF's first; a curve
    that is not stored (a 10-K filed before 2017, or none) is left out."""
    out = []
    if inputs.risk_free_date is None:
        return out
    asked = [("dcf", "Date the DCF uses", inputs.risk_free_date),
             ("earlier", f"{earlier} year{'s' if earlier > 1 else ''} earlier",
              years_before(inputs.risk_free_date, earlier))]
    k = queries.latest_10k(con, inputs.ticker)
    if k is not None:
        asked.append(("10k", "10-K filing date", k[0]))
    for key, label, day in asked:
        c = queries.yield_curve(con, day)
        if c is not None:
            out.append((key, label, c))
    return out


def trace_name(label: str, c: queries.Curve) -> str:
    return f"{label}, {c.date}"


def curve_figure(curves: list[tuple[str, str, queries.Curve]], inputs: val.Inputs,
                 dark: bool = True, reduced: bool = False) -> go.Figure:
    """The curves, maturity on a log axis, and the 10-year point marked."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    style = {"dcf": (t["accent"], "solid", 3), "earlier": (t["chart-band"], "dash", 2),
             "10k": (t["series-2"], "dot", 2.5)}
    fig = go.Figure()
    for key, label, c in curves:
        colour, dash, width = style[key]
        fig.add_trace(go.Scatter(
            x=[x_years(p.years) for p in c.points], y=[p.yield_pct for p in c.points],
            name=trace_name(label, c), mode="lines+markers",
            line=dict(color=colour, dash=dash, width=width), marker=dict(size=6, color=colour),
            customdata=[[p.tenor] for p in c.points],
            hovertemplate=(f"<b>{label}</b> (curve of {c.date})<br>%{{customdata[0]}}: "
                           "%{y:.2f}%<extra></extra>")))
    dcf_curve = next((c for key, _, c in curves if key == "dcf"), None)
    ten = dcf_curve.at(TEN) if dcf_curve else None
    if ten is not None:
        state = stale_label(inputs)
        fig.add_trace(go.Scatter(
            x=[x_years(queries.TENOR_YEARS[TEN])], y=[ten], name="10-year yield in the cost of equity",
            mode="markers", marker=dict(size=14, color=t["chart-marker"], symbol="diamond",
                                        line=dict(color=t[GROUND], width=2)),
            customdata=[[TEN]],
            hovertemplate=(f"<b>10-year par yield in the cost of equity</b><br>{ten:.2f}% of "
                           f"{dcf_curve.date}<br>{state}<extra></extra>")))
        # On a log axis an annotation's x is log10 of the value: 1 for 10 years.
        flag = "stale" if inputs.risk_free_stale else "current"
        fig.add_annotation(x=1.0, y=ten, xref="x", yref="y", ax=-50, ay=-36, showarrow=True,
                           arrowcolor=t["chart-marker"],
                           text=f"10-year {ten:.2f}%<br>{dcf_curve.date}, {flag}",
                           font=dict(color=t["text"], size=theme.px(t["text-xs"])),
                           bgcolor=t[GROUND], bordercolor=t["border"], align="left")
    ticks = [x_years(queries.TENOR_YEARS[n]) for n in AXIS_TENORS]
    labels = {n: s for n, _, s in queries.TENORS}
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=CURVE_HEIGHT,
        margin=dict(l=8, r=8, t=8, b=8), hovermode="closest", transition=transition(reduced),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
        xaxis=dict(type="log", title=dict(text="Maturity (log scale)", standoff=8),
                   tickvals=ticks, ticktext=[labels[n] for n in AXIS_TENORS], automargin=True),
        yaxis=dict(title=dict(text="Par yield (%)"), ticksuffix="%", automargin=True))
    return fig


def stale_label(inputs: val.Inputs) -> str:
    """'current: 1 business day before the latest close' or 'stale: ...'."""
    age = inputs.risk_free_age
    if age is None:
        return "age not measured: no stored close"
    days = f"{age} business day{'' if age == 1 else 's'} before the latest close"
    return f"stale: {days}" if inputs.risk_free_stale else f"current: {days}"


def history_values(inputs: val.Inputs, overrides: dict,
                   months: list[queries.MonthEnd]) -> list[val.RateValue] | None:
    """The DCF at every month end's 10-year yield, every other assumption at
    the sliders; None when the DCF cannot run."""
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None:
        return None
    return val.value_at_rates(inputs.base, a, [m.ten_year / 100 for m in months])


def history_figure(months: list[queries.MonthEnd], stretches: list[queries.Inversion],
                   values: list[val.RateValue] | None, ticker: str, dark: bool = True,
                   reduced: bool = False) -> go.Figure:
    """Yields and spread on top, the value per share below, one month-end axis."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        row_heights=[0.55, 0.45])
    xs = [m.date for m in months]
    notes = [[m.note] for m in months]
    for label, ys, colour, dash in (("10-year", [m.ten_year for m in months], t["accent"], "solid"),
                                    ("2-year", [m.two_year for m in months], t["series-2"], "solid"),
                                    ("Spread, 10-year minus 2-year", [m.spread for m in months],
                                     t["chart-2"], "dot")):
        unit = "points" if label.startswith("Spread") else "%"
        fig.add_trace(go.Scatter(
            x=xs, y=ys, name=label, mode="lines", line=dict(color=colour, width=2, dash=dash),
            customdata=notes if label == "10-year" else None,
            hovertemplate=f"{label}: %{{y:.2f}}{'' if unit == '%' else ' '}{unit}<extra></extra>"),
            row=1, col=1)
    if values is not None:
        fig.add_trace(go.Scatter(
            x=xs, y=[v.per_share for v in values], name=f"DCF value per share of {ticker}",
            mode="lines", line=dict(color=t["chart-1"], width=2.5), connectgaps=False,
            customdata=[[f"WACC {v.wacc * 100:.2f}%" if v.per_share is not None else
                         f"not computed: {v.reason}"] for v in values],
            hovertemplate="DCF value: $%{y:,.2f} (%{customdata[0]})<extra></extra>"),
            row=2, col=1)
    for s in stretches:
        # A one-day run is drawn a day wide, so it shows.
        end = (date.fromisoformat(s.last_day) + timedelta(days=1)).isoformat()
        fig.add_vrect(x0=s.first_day, x1=end, fillcolor=theme.rgba(t["negative"], 0.12),
                      line_width=0, layer="below", row="all", col=1)
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=HISTORY_HEIGHT,
        margin=dict(l=8, r=8, t=8, b=8), hovermode="x unified", transition=transition(reduced),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_yaxes(title_text="Yield (%)", ticksuffix="%", zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True, row=1, col=1)
    fig.update_yaxes(title_text="Value per share (US$)", tickprefix="$", automargin=True,
                     row=2, col=1)
    fig.update_xaxes(automargin=True)
    fig.update_xaxes(title_text="Month end", title_standoff=8, row=2, col=1)
    return fig


def _shape(c: queries.Curve) -> str:
    two, ten = c.at("2 Yr"), c.at(TEN)
    if two is None or ten is None:
        return queries.NOT_AVAILABLE
    if ten < two:
        return "inverted (10-year below 2-year)"
    return "flat" if ten == two else "upward sloping"


def curves_table(curves: list[tuple[str, str, queries.Curve]]) -> dbc.Table:
    """Each curve's date asked, the curve used, 3-month, 2-year, 10-year,
    30-year yields and the 10-year minus 2-year spread."""
    heads = ["Curve", "Asked", "Curve of", "3-month", "2-year", "10-year", "30-year",
             "10y - 2y", "Shape"]
    body = []
    for _, label, c in curves:
        two, ten = c.at("2 Yr"), c.at(TEN)
        spread = f"{ten - two:+.2f} pts" if two is not None and ten is not None else queries.NOT_AVAILABLE
        cells = [c.asked, c.date] + [f"{y:.2f}%" if y is not None else queries.NOT_AVAILABLE
                                     for y in (c.at("3 Mo"), two, ten, c.at("30 Yr"))]
        body.append(html.Tr([html.Th(label, scope="row")]
                            + [html.Td(x, className="text-end text-nowrap") for x in cells]
                            + [html.Td(spread, className="text-end text-nowrap"), html.Td(_shape(c))]))
    head = html.Thead(html.Tr([html.Th(h, className="" if i in (0, 8) else "text-end")
                               for i, h in enumerate(heads)]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="rates-curves")


# Below this gap between the WACC and terminal growth the sentence says why
# the value runs away (the terminal value divides by the gap).
NEAR_GROWTH = 0.01


def history_sentence(months: list[queries.MonthEnd], values: list[val.RateValue] | None,
                     terminal_growth: float | None = None) -> str:
    """The lowest and highest month-end 10-year yields, and the value per
    share at the lowest and highest yield the DCF can run at, against the
    latest month."""
    lo = min(range(len(months)), key=lambda i: months[i].ten_year)
    hi = max(range(len(months)), key=lambda i: months[i].ten_year)
    last = len(months) - 1
    head = (f"At the {len(months)} month ends from {months[0].date} to {months[last].date} the "
            f"10-year yield ran from {months[lo].ten_year:.2f}% ({months[lo].date}) to "
            f"{months[hi].ten_year:.2f}% ({months[hi].date}).")
    if values is None:
        return head + " The value at each rate appears once the DCF above can run."
    ok = [i for i, v in enumerate(values) if v.per_share is not None]
    gaps = len(values) - len(ok)
    gap = (f" At {gaps} month end{'' if gaps == 1 else 's'} the WACC is not above terminal "
           f"growth, so the DCF cannot run there (a gap in the line)." if gaps else "")
    if last not in ok:
        return head + gap
    lo, hi = (min(ok, key=lambda i: months[i].ten_year), max(ok, key=lambda i: months[i].ten_year))
    vl, vh, vn = values[lo], values[hi], values[last]
    return (head + f" With every other assumption at the sliders, the value per share is "
            f"{per_share(vl.per_share)} at {months[lo].ten_year:.2f}% ({months[lo].date}, WACC "
            f"{pct(vl.wacc, 2)}), {per_share(vh.per_share)} at {months[hi].ten_year:.2f}% "
            f"({months[hi].date}, WACC {pct(vh.wacc, 2)}) and {per_share(vn.per_share)} at the "
            f"latest {months[last].ten_year:.2f}%: the rate alone moves it by "
            f"{per_share(vl.per_share - vh.per_share)}, "
            f"{pct((vl.per_share - vh.per_share) / vn.per_share)} of the latest value." + gap
            + near_growth(vl, terminal_growth))


def near_growth(v: val.RateValue, terminal_growth: float | None) -> str:
    """Why a value at a low yield is so large: the WACC is close to terminal growth."""
    if terminal_growth is None or v.wacc - terminal_growth >= NEAR_GROWTH:
        return ""
    return (f" At a WACC of {pct(v.wacc, 2)} the gap to terminal growth ({pct(terminal_growth, 2)}) "
            f"is {(v.wacc - terminal_growth) * 100:.2f} points, and the terminal value is divided by that "
            "gap, so the value runs away as the rate falls.")


def stretches_sentence(stretches: list[queries.Inversion]) -> str:
    if not stretches:
        return "The 10-year never yielded less than the 2-year in the stored curves."
    days = sum(s.days for s in stretches)
    runs = "; ".join(
        (f"{s.first_day}" if s.first_day == s.last_day else f"{s.first_day} to {s.last_day}")
        + f" ({s.days} business day{'' if s.days == 1 else 's'}, deepest {s.deepest:+.2f} points "
        f"on {s.deepest_day})" for s in stretches)
    return (f"Shaded: the 10-year yielded less than the 2-year (an inverted curve) on {days} "
            f"business days in {len(stretches)} stretches: {runs}.")


def rates_block(con, inputs: val.Inputs, overrides: dict, earlier: int = 1, dark: bool = True,
                reduced: bool = False) -> tuple[list, go.Figure, go.Figure]:
    """The text and tables, the curve figure and the history figure."""
    curves = curve_dates(con, inputs, earlier)
    months = queries.month_end_yields(con)
    if not curves or not months:
        from .common import none_figure
        return ([html.P("No Treasury yield curve is stored, so there is no rate to draw.",
                        className="small", id="rates-reason")],
                none_figure(dark, GROUND), none_figure(dark, GROUND))
    stretches = queries.inverted_stretches(con)
    values = history_values(inputs, overrides, months)
    text, _ = val.risk_free_note(inputs.risk_free, inputs.risk_free_date, inputs.latest_close_date)
    k = queries.latest_10k(con, inputs.ticker)
    parts = [
        html.P(text, className="small mb-1", id="rates-risk-free"),
        curves_table(curves),
        html.P((f"The 10-K curve is that of the latest 10-K's filing date, {k[0]} (accession "
                f"{k[1]}); " if k else "No 10-K filing date is stored; ")
               + "a date the bond market was closed takes the curve before it.",
               className="small text-muted mb-1", id="rates-curve-note"),
    ]
    a = inputs.assumptions(overrides)
    g = a.terminal_growth if a is not None else None
    history = [html.P(history_sentence(months, values, g), className="small mb-1", id="rates-history-note"),
               html.P(stretches_sentence(stretches), className="small text-muted mb-1",
                      id="rates-inverted")]
    return ([*parts, *history], curve_figure(curves, inputs, dark, reduced),
            history_figure(months, stretches, values, inputs.ticker, dark, reduced))


def register(app, db) -> None:
    """Redrawn on every slider move (the value per share), the earlier-date
    switch, the theme and the reduced-motion setting."""
    from dash import Input, Output

    from .dcf import DCF_IN, overrides_from_sliders
    from .theme import theme_name

    @app.callback(Output("rates-box", "children"), Output("rates-curve", "figure"),
                  Output("rates-history", "figure"), Input("ticker", "value"), *DCF_IN,
                  Input("rates-earlier", "value"), Input("theme-light", "value"),
                  Input("reduced-motion", "data"))
    def _rates(ticker, values, mid, sbc, synth, ronic, fade, earlier, light, reduced):
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        return rates_block(con, inputs, overrides_from_sliders(values, mid, sbc, inputs, synth, ronic, fade),
                           int(earlier or 1), dark=theme_name(light) == "dark",
                           reduced=bool(reduced))
