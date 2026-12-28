"""The DCF card's Credit section (credit.py, mart.credit_metrics).

Top, the interest coverage (EBIT / interest expense) of every stored fiscal
year as a line over the bands of the published coverage-to-rating table,
each band shaded and the wider ones named, with the investment-grade line
(Baa2/BBB, coverage 2.5x) dashed. The bands that matter sit between 0 and
8.5x, so the axis runs from FLOOR to CAP: a coverage outside is drawn at the
edge as a triangle pointing the way it goes, its own value in the hover and
the 'Show data' table (the rating above 8.5x and below 0.2x does not change).
A year without a coverage is a gap, never a zero, with the reason in its
hover.

Below, the latest fiscal year's coverage, rating, spread and the synthetic
cost of debt (10-year Treasury on the DCF's date + the spread) beside the
cost of debt the DCF takes by default (interest expense / average debt),
with a sentence when the two differ by more than a point and why that can
happen; whether the WACC uses it (the card's switch); every year's three
credit measures in a table, a missing one 'not available' with the reason
in its title; and the rating table's source.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import credit
from .. import valuation as val
from ..queries import NOT_AVAILABLE
from . import theme
from .common import FIN_TABLE, definition_list, none_figure, pct

GROUND = "raised"
HEIGHT = 340
CAP, FLOOR = 12.0, -2.0           # the y axis; a coverage outside is drawn at the edge
INVESTMENT_GRADE = "Baa2/BBB"     # the lowest investment-grade band
LABEL_MIN = 0.9                   # name a band on the chart when it is at least this tall
TRACE = "Interest coverage"


def drawn(coverage: float | None) -> float | None:
    """Where a coverage is drawn: itself, or the axis edge it is beyond."""
    if coverage is None:
        return None
    return min(max(coverage, FLOOR), CAP)


def fmt_x(v: float | None) -> str:
    return NOT_AVAILABLE if v is None else f"{v:,.2f}x"


def hover_note(r: dict) -> str:
    """A point's rating and spread, or why there is no coverage."""
    if r["interest_coverage"] is None:
        return f"{NOT_AVAILABLE}: {r['coverage_reason']}"
    note = (f"EBIT ${r['ebit'] / 1e6:,.0f}m / interest expense "
            f"${r['interest_expense'] / 1e6:,.0f}m; {r['rating']}, default spread "
            f"{pct(r['default_spread'], 2)}")
    c = r["interest_coverage"]
    if c > CAP:
        note += f"; drawn at the {CAP:g}x edge"
    elif c < FLOOR:
        note += f"; drawn at the {FLOOR:g}x edge"
    return note


def bands(table: credit.Table) -> list[tuple[float, float, credit.Band]]:
    """(drawn from, drawn to, band) of each band inside the axis."""
    out = []
    bs = table.bands
    for i, b in enumerate(bs):
        lo = FLOOR if i == 0 else max(b.greater_than, FLOOR)
        hi = CAP if i == len(bs) - 1 else min(bs[i + 1].greater_than, CAP)
        if hi > lo:
            out.append((lo, hi, b))
    return out


def credit_figure(rows: list[dict], table: credit.Table, dark: bool = True) -> go.Figure:
    t = theme.theme_tokens(theme.figure_theme(dark))
    rows = [r for r in rows if r["excluded_reason"] is None]
    if not rows:
        return none_figure(dark, GROUND)
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    for i, (lo, hi, b) in enumerate(bands(table)):
        fig.add_hrect(y0=lo, y1=hi, line_width=0, layer="below",
                      fillcolor=theme.rgba(t["chart-band"], 0.07 if i % 2 else 0.16))
        if hi - lo >= LABEL_MIN:
            fig.add_annotation(xref="paper", x=1, xanchor="right", y=(lo + hi) / 2,
                               text=b.rating, showarrow=False,
                               font=dict(color=t["muted"], size=theme.px(t["text-xs"])))
    ig = next(b for b in table.bands if b.rating == INVESTMENT_GRADE)
    fig.add_hline(y=ig.greater_than, line=dict(color=t["muted"], width=1, dash="dash"),
                  annotation_text=f"investment grade from {ig.greater_than:g}x",
                  annotation_position="top left",
                  annotation_font=dict(color=t["muted"], size=theme.px(t["text-xs"])))
    symbols = ["triangle-up" if c is not None and c > CAP else
               "triangle-down" if c is not None and c < FLOOR else "circle"
               for c in (r["interest_coverage"] for r in rows)]
    fig.add_trace(go.Scatter(
        x=periods, y=[drawn(r["interest_coverage"]) for r in rows], name=TRACE,
        mode="lines+markers", connectgaps=False,
        line=dict(color=t["chart-3"], width=2),
        marker=dict(color=t["chart-3"], size=9, symbol=symbols,
                    line=dict(color=t["raised"], width=2)),
        customdata=[[p, fmt_x(r["interest_coverage"]), r["rating"] or NOT_AVAILABLE,
                     hover_note(r)] for p, r in zip(periods, rows)],
        hovertemplate="<b>%{customdata[0]}</b> coverage %{customdata[1]}<br>"
                      "%{customdata[3]}<extra></extra>"))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=HEIGHT, hovermode="closest", showlegend=False,
                      margin=dict(l=8, r=8, t=10, b=8),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(type="category", automargin=True, tickfont_size=theme.px(t["text-xs"]))
    fig.update_yaxes(range=[FLOOR, CAP], ticksuffix="x", zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True,
                     title_text="EBIT / interest expense", title_font_size=theme.px(t["text-xs"]),
                     tickfont_size=theme.px(t["text-xs"]))
    return fig


def _band_text(r: credit.Rating, table: credit.Table) -> str:
    bs = table.bands
    i = next(k for k, b in enumerate(bs) if b.rating == r.rating)
    if i == 0:
        return f"coverage below {bs[1].greater_than:.2f}x"
    if i == len(bs) - 1:
        return f"coverage {bs[i].greater_than:.2f}x and above"
    return f"coverage {bs[i].greater_than:.2f}x to under {bs[i + 1].greater_than:.2f}x"


def latest_items(inputs: val.Inputs, rows: list[dict], chk: credit.Check,
                 synthetic_on: bool) -> list[tuple[str, str]]:
    """The latest fiscal year's figures, label and value."""
    r = chk.rating
    last = next((x for x in rows if x["fiscal_year"] == inputs.fiscal_year), None)
    table = credit.table()
    if r is None or last is None:
        return []
    fy = f"FY{r.fiscal_year}"
    items = []
    if r.available:
        items += [
            (f"Interest coverage, {fy}", f"{fmt_x(r.coverage)} (EBIT ${r.ebit / 1e6:,.0f}m / "
                                         f"interest expense ${r.interest_expense / 1e6:,.0f}m)"),
            ("Synthetic rating", f"{r.rating} ({_band_text(r, table)})"),
            ("Default spread", pct(r.spread, 2)),
        ]
        if chk.synthetic is not None:
            items += [
                (f"10-year Treasury on {chk.risk_free_date}", pct(chk.risk_free, 2)),
                ("Synthetic cost of debt (Treasury + spread)", pct(chk.synthetic, 2)),
            ]
    else:
        items.append((f"Interest coverage, {fy}", f"{NOT_AVAILABLE}: {r.reason}"))
    items.append(("DCF default cost of debt (interest / average debt)",
                  pct(chk.default, 2) if chk.default is not None
                  else f"{NOT_AVAILABLE}: {chk.default_how}"))
    if chk.gap is not None:
        items.append(("Synthetic less default", f"{chk.gap * 100:+.2f} points"))
    items += [
        (f"Net debt / EBITDA, {fy}", fmt_x(last["net_debt_to_ebitda"])
         if last["net_debt_to_ebitda"] is not None
         else f"{NOT_AVAILABLE}: {last['net_debt_ebitda_reason']}"),
        (f"Debt / capital, {fy}", pct(last["debt_to_capital"])
         if last["debt_to_capital"] is not None
         else f"{NOT_AVAILABLE}: {last['debt_capital_reason']}"),
    ]
    if chk.synthetic is not None:
        items.append(("Cost of debt in the WACC", "synthetic (switch on)" if synthetic_on
                      else "the cost of debt slider (switch off)"))
    return items


def _cell(text: str, title: str | None = None) -> html.Td:
    return html.Td(text, className="text-end", title=title)


def history_table(rows: list[dict]) -> dbc.Table:
    head = html.Thead(html.Tr([html.Th("Fiscal year"), html.Th("Coverage", className="text-end"),
                               html.Th("Rating"), html.Th("Spread", className="text-end"),
                               html.Th("Net debt / EBITDA", className="text-end"),
                               html.Th("Debt / capital", className="text-end")]))
    body = []
    for r in reversed(rows):
        cov = r["interest_coverage"]
        body.append(html.Tr([
            html.Td(f"FY{r['fiscal_year']}"),
            _cell(fmt_x(cov), r["coverage_reason"]),
            html.Td(r["rating"] or NOT_AVAILABLE, title=r["coverage_reason"]),
            _cell(pct(r["default_spread"], 2), r["coverage_reason"]),
            _cell(fmt_x(r["net_debt_to_ebitda"]), r["net_debt_ebitda_reason"]),
            _cell(pct(r["debt_to_capital"]), r["debt_capital_reason"]),
        ]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="credit-history")


def source_line(table: credit.Table) -> html.P:
    return html.P(["Rating table: A. Damodaran, 'Ratings, Interest Coverage Ratios and Default "
                   f"Spread', {table.name}, data as of {table.data_as_of}, retrieved "
                   f"{table.retrieved} (", html.A("source", href=table.source_url),
                   "). Interest coverage is the table's measure; net debt / EBITDA (debt less "
                   "cash, over operating income plus depreciation) and debt / capital (debt over "
                   "debt plus book equity) are shown beside it."],
                  className="small text-muted mb-0")


def credit_block(con, inputs: val.Inputs, synthetic_on: bool = False,
                 dark: bool = True) -> tuple[list, go.Figure]:
    """The box under the chart and the chart."""
    rows = credit.rows(con, inputs.ticker)
    table = credit.table()
    excluded = next((r["excluded_reason"] for r in rows if r["excluded_reason"]), None)
    if excluded:
        return [html.P(f"No synthetic rating: {excluded}.", className="small")], \
            none_figure(dark, GROUND)
    chk = credit.check(inputs)
    box = [definition_list(latest_items(inputs, rows, chk, synthetic_on), "snapshot",
                           id="credit-latest"),
           html.P(chk.sentence(), className="small", id="credit-sentence"),
           html.H6("Every fiscal year", className="mt-2"),
           history_table(rows), source_line(table)]
    return box, credit_figure(rows, table, dark)


def register(app, db) -> None:
    """Redraw the section for a new company, the synthetic switch or the theme."""
    from .theme import theme_name

    @app.callback(Output("credit-box", "children"), Output("credit-chart", "figure"),
                  Input("ticker", "value"), Input("dcf-synthetic", "value"),
                  Input("theme-light", "value"))
    def _credit(ticker, synth, light):
        con = db.cursor()
        return credit_block(con, val.company_inputs(con, ticker), bool(synth),
                            theme_name(light) == "dark")
