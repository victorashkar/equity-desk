"""Return on capital against its cost (economic_profit.py, mart.economic_profit).

The Company view's card: ROIC and the WACC the DCF would have used at each
fiscal year end as two lines over the stored years, the gap between them
shaded green where ROIC is above the WACC (the year made an economic profit)
and red where it is below, split where the lines cross so each colour covers
only its own side; a year without one of the two is a gap with no shading,
its reason in the table. Under the chart, the latest year in one sentence,
how its WACC was built, and every year's ROIC, WACC, spread, average invested
capital and economic profit, a missing one 'not available' with the reason in
its title.

The DCF card's growth check: the return on new capital the sliders imply
(revenue growth over the share of NOPAT reinvested) beside the company's
median and latest ROIC, and a warning when the sliders ask for growth its
own returns cannot fund.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import economic_profit as ep
from .. import valuation as val
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, definition_list, empty_state, none_figure, pct

GROUND = "raised"
HEIGHT = 320
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
ROIC_TRACE = "ROIC"
WACC_TRACE = "WACC"
ABOVE = "ROIC above WACC (economic profit)"
BELOW = "ROIC below WACC (economic loss)"


def shading(rows: list[dict]) -> tuple[tuple[list, list], tuple[list, list]]:
    """The polygons between the two lines: (x, y) of the green ones (ROIC
    above WACC) and of the red ones, each polygon closed and followed by None
    so one trace draws them all, in percent as the lines are drawn. Between
    two consecutive fiscal years with both values the band is one
    quadrilateral, or two triangles meeting where the lines cross (linear on
    both lines: x = x0 + d0 / (d0 - d1), d the spread)."""
    up: tuple[list, list] = ([], [])
    down: tuple[list, list] = ([], [])

    def add(poly, xs, ys):
        poly[0].extend(xs + [xs[0], None])
        poly[1].extend(ys + [ys[0], None])

    pts = [(r["fiscal_year"], None if r["roic"] is None else r["roic"] * 100,
            None if r["wacc"] is None else r["wacc"] * 100) for r in rows]
    for (x0, a0, b0), (x1, a1, b1) in zip(pts, pts[1:]):
        if x1 != x0 + 1 or None in (a0, b0, a1, b1):
            continue
        d0, d1 = a0 - b0, a1 - b1
        if d0 * d1 < 0:
            t = d0 / (d0 - d1)
            xc, yc = x0 + t, a0 + t * (a1 - a0)
            add(up if d0 > 0 else down, [x0, xc, x0], [a0, yc, b0])
            add(up if d1 > 0 else down, [xc, x1, x1], [yc, a1, b1])
        else:
            add(up if d0 + d1 > 0 else down, [x0, x1, x1, x0], [a0, a1, b1, b0])
    return up, down


def _hover(r: dict) -> str:
    if r["economic_profit"] is None:
        return f"{NOT_AVAILABLE}: {r['economic_profit_reason']}"
    return (f"spread {r['spread'] * 100:+.1f} points; economic profit "
            f"{ep.fmt_usd(r['economic_profit'])} on average invested capital "
            f"{ep.fmt_usd(r['average_invested_capital'])}")


def ep_figure(rows: list[dict], dark: bool = True) -> go.Figure:
    t = theme.theme_tokens(theme.figure_theme(dark))
    rows = [r for r in rows if r["excluded_reason"] is None]
    if not any(r["roic"] is not None or r["wacc"] is not None for r in rows):
        return none_figure(dark, GROUND)
    fig = go.Figure()
    up, down = shading(rows)
    for (xs, ys), name, token in ((up, ABOVE, "positive"), (down, BELOW, "negative")):
        fig.add_trace(go.Scatter(x=xs, y=ys, name=name, mode="lines", fill="toself",
                                 fillcolor=theme.rgba(t[token], 0.28), line=dict(width=0),
                                 hoverinfo="skip", showlegend=bool(xs)))
    years = [r["fiscal_year"] for r in rows]
    labels = [f"FY{y}" for y in years]
    for key, name, token, dash in (("roic", ROIC_TRACE, "chart-3", "solid"),
                                   ("wacc", WACC_TRACE, "chart-1", "dash")):
        reason = "roic_reason" if key == "roic" else "wacc_reason"
        fig.add_trace(go.Scatter(
            x=years, y=[None if r[key] is None else r[key] * 100 for r in rows], name=name,
            mode="lines+markers", connectgaps=False,
            line=dict(color=t[token], width=2, dash=dash),
            marker=dict(color=t[token], size=7, line=dict(color=t["raised"], width=1)),
            customdata=[[lab, pct(r[key]), _hover(r) if r[key] is not None
                         else f"{NOT_AVAILABLE}: {r[reason]}"] for lab, r in zip(labels, rows)],
            hovertemplate=f"<b>%{{customdata[0]}}</b> {name} %{{customdata[1]}}<br>"
                          "%{customdata[2]}<extra></extra>"))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=HEIGHT, hovermode="closest", margin=dict(l=8, r=8, t=10, b=8),
                      legend=dict(orientation="h", y=-0.18, font_size=theme.px(t["text-xs"])),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(tickmode="array", tickvals=years, ticktext=labels, automargin=True,
                     tickfont_size=theme.px(t["text-xs"]))
    fig.update_yaxes(ticksuffix="%", zeroline=True, zerolinecolor=t["border-strong"],
                     automargin=True, title_text="% of average invested capital",
                     title_font_size=theme.px(t["text-xs"]), tickfont_size=theme.px(t["text-xs"]))
    return fig


def summary(rows: list[dict]) -> str:
    """The latest fiscal year with both lines, in one sentence."""
    shown = [r for r in rows if r["excluded_reason"] is None]
    if not shown:
        why = rows[-1]["excluded_reason"] if rows else "no fiscal year is stored"
        return f"No return on capital against its cost: {why}."
    last = next((r for r in reversed(shown) if r["economic_profit"] is not None), None)
    if last is None:
        r = shown[-1]
        return f"No economic profit in any stored year; FY{r['fiscal_year']}: {r['economic_profit_reason']}."
    fy, gap = last["fiscal_year"], last["spread"]
    verb = "above" if gap >= 0 else "below"
    tail = ("so the capital the business uses earned more than investors ask for it, an economic "
            "profit" if gap >= 0 else "so the capital the business uses earned less than investors "
            "ask for it, an economic loss")
    n = sum(r["economic_profit"] is not None for r in shown)
    pos = sum(r["economic_profit"] is not None and r["economic_profit"] > 0 for r in shown)
    return (f"FY{fy}: ROIC {pct(last['roic'])} against a WACC of {pct(last['wacc'])}, "
            f"{abs(gap) * 100:.1f} points {verb}, {tail} of {ep.fmt_usd(last['economic_profit'])} "
            f"on {ep.fmt_usd(last['average_invested_capital'])} of average invested capital. "
            f"ROIC was above the WACC in {pos} of the {n} fiscal years with both.")


def wacc_text(r: dict) -> str:
    """How one year's WACC was built, with every input and its date."""
    if r["wacc"] is None:
        return f"FY{r['fiscal_year']} WACC: {NOT_AVAILABLE} ({r['wacc_reason']})."
    w = r["debt_weight"]
    beta = (f"beta {r['beta']:.2f} ({r['beta_months']} monthly returns on SPY, "
            f"{r['beta_first_month']} to {r['beta_last_month']})" if r["beta_source"] == "regression"
            else f"beta 1 (only {r['beta_months'] or 0} monthly returns stored by "
                 f"{r['period_end']}, 60 are needed)")
    kd = ("interest / average debt" if r["cost_of_debt_source"] == "interest_over_average_debt"
          else "Treasury + 1.5 points")
    eq = (f"market value {ep.fmt_usd(r['market_equity'])} (close ${r['close']:,.2f} on "
          f"{r['close_date']} x cover-page shares filed {r['shares_filed']})"
          if r["equity_basis"] == "market" else "book equity (no close stored by then)")
    return (f"FY{r['fiscal_year']} WACC {pct(r['wacc'], 2)} = equity {pct(1 - w, 1)} x cost of "
            f"equity {pct(r['cost_of_equity'], 2)} (10-year Treasury {pct(r['risk_free'], 2)} on "
            f"{r['risk_free_date']} + {beta} x {pct(r['equity_risk_premium'], 0)}) + debt "
            f"{pct(w, 1)} x cost of debt {pct(r['cost_of_debt'], 2)} ({kd}) x (1 - tax "
            f"{pct(r['tax_rate'], 1)}). Equity: {eq}; debt {ep.fmt_usd(r['total_debt'])}. "
            "Every input is dated on or before the fiscal year end.")


def _cell(text: str, title: str | None = None) -> html.Td:
    return html.Td(text, className="text-end", title=title)


def history_table(rows: list[dict]) -> dbc.Table:
    head = html.Thead(html.Tr([html.Th("Fiscal year"), *[
        html.Th(h, className="text-end") for h in
        ("ROIC", "WACC", "Spread", "Average invested capital", "Economic profit")]]))
    body = []
    for r in reversed(rows):
        spread = NOT_AVAILABLE if r["spread"] is None else f"{r['spread'] * 100:+.1f} pts"
        body.append(html.Tr([
            html.Td(f"FY{r['fiscal_year']}"),
            _cell(pct(r["roic"]), r["roic_reason"]),
            _cell(pct(r["wacc"]), r["wacc_reason"]),
            _cell(spread, r["economic_profit_reason"]),
            _cell(ep.fmt_usd(r["average_invested_capital"]),
                  None if r["average_invested_capital"] is not None else r["roic_reason"]),
            _cell(ep.fmt_usd(r["economic_profit"]), r["economic_profit_reason"]),
        ]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="ep-history")


def economic_profit_panel(con, ticker: str, dark: bool = True) -> tuple[go.Figure, list]:
    """The chart and the text and table under it."""
    rows = ep.rows(con, ticker)
    shown = [r for r in rows if r["excluded_reason"] is None]
    if not shown:
        return ep_figure(rows, dark), [empty_state(
            summary(rows), "its return on equity, split in the DuPont card, and the residual "
            "income value under Residual income.", "ep-summary")]
    box = [html.P(summary(rows), className="small mb-1", id="ep-summary")]
    last = next((r for r in reversed(shown) if r["wacc"] is not None), shown[-1])
    box += [html.P(wacc_text(last), className="small text-muted mb-2", id="ep-wacc"),
            html.H3("Every fiscal year", className="h6 mt-2"), history_table(shown)]
    return ep_figure(rows, dark), box


def economic_profit_card() -> dbc.Card:
    """The card's frame; the callback fills it."""
    return dbc.Card(id="ep-card", className="mt-3", children=[
        dbc.CardHeader(["Return on capital against its cost ", html.Span(
            "(ROIC and the WACC at each fiscal year end)", className="small text-muted")]),
        dbc.CardBody([
            html.P(["ROIC is after-tax operating profit over the money invested in the business "
                    "(equity plus debt less cash, averaged over the year). The WACC is the return "
                    "lenders and shareholders ask for, as the DCF would have set it at that year "
                    "end. Green: the business earned more than its capital costs (economic "
                    "profit); red: less."], className="small text-muted mb-2"),
            graph_with_data("ep-chart", GRAPH_CONFIG),
            html.Div(id="ep-box", className="small mt-2"),
        ]),
    ])


# ---------------------------------------------------------------- the DCF card's growth check

def growth_items(chk: ep.Check) -> list[tuple[str, str]]:
    n, h = chk.implied, chk.history
    items = [("Revenue growth (slider)", pct(n.growth)),
             ("NOPAT reinvested", NOT_AVAILABLE if n.reinvestment_share is None else
              f"{pct(n.reinvestment_share)} (reinvestment rate {pct(n.reinvestment_rate)} + working "
              f"capital {pct(n.working_capital_share)})"),
             ("Implied return on new capital", pct(n.value) if n.value is not None
              else f"{NOT_AVAILABLE}: {n.reason}")]
    if h.median is not None:
        items += [(f"Median ROIC, {ep.span(list(h.years))}", pct(h.median)),
                  (f"Latest ROIC, FY{h.latest_year}", pct(h.latest))]
    else:
        items.append(("Historical ROIC", f"{NOT_AVAILABLE}: {h.reason}"))
    if chk.ratio is not None:
        items.append(("Implied / median ROIC", f"{chk.ratio:.2f}x"))
    return items


def growth_block(con, inputs: val.Inputs, overrides: dict) -> list:
    """The growth check under the DCF's result, or why there is none."""
    a = inputs.assumptions(overrides)
    if a is None:
        return [html.P("No growth check: the DCF is missing an assumption (set it on its "
                       "slider).", className="small", id="ep-growth-sentence")]
    chk = ep.check(a, ep.rows(con, inputs.ticker))
    text = chk.sentence()
    line = (dbc.Alert(text, color="warning", className="small py-2", id="ep-growth-sentence")
            if chk.flagged else html.P(text, className="small", id="ep-growth-sentence"))
    return [definition_list(growth_items(chk), "snapshot", id="ep-growth-items"), line]


def growth_section() -> list:
    return [
        html.H6("Growth against returns: what the sliders ask of new capital", className="mt-3"),
        html.P("Growth = reinvestment rate x return on new capital. The sliders set growth and "
               "how much of after-tax operating profit (NOPAT) is reinvested, so they fix the "
               "return each new dollar must earn; it is set beside what the company has earned "
               "on its capital.", className="small text-muted mb-1"),
        html.Div(id="ep-growth-box", className="small"),
    ]


def register(app, db) -> None:
    from .dcf import DCF_IN, overrides_from_sliders
    from .theme import theme_name

    @app.callback(Output("ep-chart", "figure"), Output("ep-box", "children"),
                  Input("ticker", "value"), Input("theme-light", "value"))
    def _ep(ticker, light):
        return economic_profit_panel(db.cursor(), ticker, theme_name(light) == "dark")

    @app.callback(Output("ep-growth-box", "children"), Input("ticker", "value"), *DCF_IN)
    def _growth(ticker, values, mid, sbc, synth):
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        return growth_block(con, inputs, overrides_from_sliders(values, mid, sbc, inputs, synth))
