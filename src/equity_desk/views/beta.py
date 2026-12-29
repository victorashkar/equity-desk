"""The beta panel of the DCF card: the regression behind the beta default
(valuation.estimate_beta) and how much of the value rests on it.

Left, a scatter of the 60 monthly returns of the stock against SPY's, the
fitted line and its 95% confidence band, hover with each month and both
returns, and a 'Show data' table (chart_data.py). Right, the regression's
statistics (slope, standard error, the t interval, intercept, R-squared) and
the cost of equity, WACC and value per share at the low end, the point and
the high end of the beta interval, each a full DCF run with every other
assumption at the sliders (valuation.beta_range). With the Blume switch on,
each of those betas is Blume-adjusted first. A company with fewer than 60
months of returns (Constellation Energy, listed in February 2022) gets the
reason instead of a chart."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from .. import valuation as val
from . import theme
from .common import FIN_TABLE, none_figure, pct, per_share

BAND_POINTS = 25          # the fitted line and its band are drawn at this many market returns
GROUND = "raised"         # the chart sits in the DCF card


def _pc(x: float) -> float:
    """A return as plotted: in percent."""
    return x * 100


def band_xs(fit: val.Beta) -> list[float]:
    """Evenly spaced market returns from the lowest month to the highest."""
    lo, hi = min(fit.market_returns), max(fit.market_returns)
    return [lo + (hi - lo) * k / (BAND_POINTS - 1) for k in range(BAND_POINTS)]


def beta_figure(fit: val.Beta, ticker: str, dark: bool = True) -> go.Figure:
    """The months as points, the fitted line and its 95% band, in percent."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    xs = band_xs(fit)
    lows, highs = zip(*(fit.band(x) for x in xs))
    fig = go.Figure()
    for edge, ys, extra in (("lower", lows, {"showlegend": False}),
                            ("upper", highs, {"fill": "tonexty",
                                              "fillcolor": theme.rgba(t["chart-band"], 0.25)})):
        fig.add_trace(go.Scatter(
            x=[_pc(x) for x in xs], y=[_pc(y) for y in ys], name=f"95% band, {edge} edge",
            mode="lines", line=dict(width=0, color=t["chart-band"]), legendgroup="band",
            hovertemplate=f"95% band, {edge} edge: %{{y:.2f}}% when SPY %{{x:.2f}}%<extra></extra>",
            **extra))
    fig.add_trace(go.Scatter(
        x=[_pc(x) for x in xs], y=[_pc(fit.fitted(x)) for x in xs], name="Fitted line",
        mode="lines", line=dict(color=t["accent"], width=2.5),
        hovertemplate=(f"Fitted: {ticker} %{{y:.2f}}% when SPY %{{x:.2f}}%"
                       "<extra></extra>")))
    fig.add_trace(go.Scatter(
        x=[_pc(x) for x in fit.market_returns], y=[_pc(y) for y in fit.stock_returns],
        name="Monthly returns", mode="markers",
        marker=dict(color=t["chart-1"], size=8, line=dict(color=t[GROUND], width=1)),
        customdata=[[m] for m in fit.months],
        hovertemplate=(f"<b>%{{customdata[0]}}</b><br>{ticker} %{{y:.2f}}%<br>"
                       "SPY %{x:.2f}%<extra></extra>")))
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=360,
        margin=dict(l=8, r=8, t=8, b=8), hovermode="closest",
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
        xaxis=dict(title=dict(text="SPY monthly return (%)", standoff=8), automargin=True, zeroline=True,
                   zerolinecolor=t["border-strong"], ticksuffix="%"),
        yaxis=dict(title=dict(text=f"{ticker} monthly return (%)"), zeroline=True,
                   zerolinecolor=t["border-strong"], ticksuffix="%", automargin=True))
    return fig


def _b(x: float) -> str:
    return f"{x:.2f}"


def stats_table(fit: val.Beta) -> dbc.Table:
    """The regression's statistics, one per row, each with what it says."""
    rows = [
        ("Beta (slope)", _b(fit.value),
         "how far the stock's monthly return moved, on average, for each point SPY's moved"),
        ("Standard error of beta", f"{fit.std_error:.3f}",
         f"s {fit.residual_std:.4f} / square root of the market's sum of squared deviations "
         f"{fit.sxx:.6f}"),
        ("95% interval", f"{_b(fit.low)} to {_b(fit.high)}",
         f"beta +- t {fit.t_critical:.3f} ({fit.n - 2} degrees of freedom) x standard error"),
        ("Intercept (alpha), a month", pct(fit.intercept, 2),
         "the stock's average monthly return when SPY's is zero"),
        ("R-squared", f"{fit.r_squared:.3f}",
         "share of the stock's monthly ups and downs that SPY's moves explain"),
        ("Months", f"{fit.n}", f"{fit.months[0]} to {fit.months[-1]}"),
    ]
    head = html.Thead(html.Tr([html.Th("Statistic"), html.Th("Value", className="text-end")]))
    body = [html.Tr([html.Th([k, html.Div(note, className="small text-muted fw-normal")], scope="row"),
                     html.Td(v, className="text-end text-nowrap align-top")])
            for k, v, note in rows]
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False, "className": "fin-table beta-stats"},
                     id="dcf-beta-stats")


# The range table's row heads (valuation.beta_range's labels, shortened to fit beside the chart).
END_HEADS = ("Low end", "Regression beta", "High end")


def range_table(ends: list[val.BetaEnd]) -> dbc.Table:
    """Cost of equity, WACC and value per share at each beta."""
    head = html.Thead(html.Tr([html.Th("At")] + [html.Th(h, className="text-end") for h in
                                                 ("Beta", "Cost of equity", "WACC", "Value / share")]))
    body = []
    for i, e in enumerate(ends):
        value = per_share(e.per_share) if e.per_share is not None else f"not computed: {e.reason}"
        body.append(html.Tr([html.Th(END_HEADS[i], scope="row", title=e.label)] + [
            html.Td(x, className="text-end") for x in
            (_b(e.beta), pct(e.cost_of_equity, 2), pct(e.wacc, 2), value)],
            className="fw-bold" if i == 1 else ""))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="dcf-beta-range")


def spread_sentence(ends: list[val.BetaEnd], adjusted: bool) -> str:
    """How far the value moves across the interval."""
    lo, mid, hi = ends
    which = "Blume-adjusted " if adjusted else ""
    if lo.per_share is None or hi.per_share is None or mid.per_share is None:
        return (f"At one end of the {which}beta interval the DCF cannot run (the WACC is not "
                "above terminal growth), so the spread is not computed.")
    spread = lo.per_share - hi.per_share
    return (f"Across the {which}beta interval, {_b(lo.beta)} to {_b(hi.beta)}, the value per "
            f"share runs from {per_share(hi.per_share)} to {per_share(lo.per_share)}: "
            f"{per_share(spread)}, or {pct(spread / mid.per_share)} of the value at the "
            f"regression beta. A higher beta means a higher cost of equity and a lower value.")


def beta_block(inputs: val.Inputs, overrides: dict, adjusted: bool = False,
               dark: bool = True) -> tuple[list, go.Figure, dict]:
    """The text and tables beside the chart, the chart, and the chart's
    style (hidden when there is no regression to draw)."""
    fit = inputs.beta_fit
    hidden = {"display": "none"}
    if fit is None or fit.value is None:
        why = (fit.reason(inputs.ticker) if fit is not None else
               f"no stored monthly closes of {inputs.ticker} and {val.MARKET_SYMBOL}")
        return ([html.P(f"No beta regression: {why}. The beta slider starts at 1, average "
                        "market risk, so there is no interval to show.", className="small",
                        id="dcf-beta-reason")], none_figure(dark, GROUND), hidden)
    parts = [stats_table(fit)]
    a = inputs.assumptions(overrides)
    if inputs.base is None or a is None:
        parts.append(html.P("The value at each end of the interval appears once the DCF above "
                            "can run.", className="small"))
        return parts, beta_figure(fit, inputs.ticker, dark), {}
    ends = val.beta_range(inputs.base, a, fit, adjusted)
    parts.append(html.H6("The DCF at each end of the 95% interval", className="mt-2"))
    parts.append(range_table(ends))
    parts.append(html.P(spread_sentence(ends, adjusted), className="small mb-1",
                        id="dcf-beta-spread"))
    note = (f"Each row is the DCF with that beta and every other assumption at the sliders; the "
            f"beta slider itself is at {_b(a.beta)}.")
    if adjusted:
        note += (f" Blume switch on: each beta is {val.BLUME_WEIGHT:g} x the regression's + "
                 f"{val.BLUME_PRIOR:g}.")
    parts.append(html.P(note, className="small text-muted", id="dcf-beta-note"))
    return parts, beta_figure(fit, inputs.ticker, dark), {}


def register(app, db) -> None:
    """Redrawn on every slider move, the Blume switch and the theme switch."""
    from dash import Input, Output

    from .dcf import DCF_IN, overrides_from_sliders
    from .theme import theme_name

    @app.callback(Output("dcf-beta-box", "children"), Output("dcf-beta", "figure"),
                  Output("dcf-beta-chart", "style"), Input("ticker", "value"), *DCF_IN,
                  Input("dcf-blume", "value"), Input("theme-light", "value"))
    def _dcf_beta(ticker, values, mid, sbc, synth, ronic, fade, adjusted, light):
        inputs = val.company_inputs(db.cursor(), ticker)
        return beta_block(inputs, overrides_from_sliders(values, mid, sbc, inputs, synth, ronic, fade),
                          bool(adjusted), dark=theme_name(light) == "dark")

