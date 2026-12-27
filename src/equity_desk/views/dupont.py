"""The Company view's DuPont card: return on equity and its parts as small
multiples over the stored fiscal years with the TTM marked last (as on the
Trends card), the line naming the part that moved ROE most, a table of the
parts for the latest fiscal year, the TTM and the calendar year with their
formulas, and a 'Show data' table built from the chart's traces.

Every colour is a design token (views/theme.py): each part's line in the
accent, the TTM an open diamond after a dotted rule, a period on negative
average equity a cross in the negative colour, 'not available' in the na
colour. A missing part is a gap in its line, never a zero; its reason is in
the Note column of 'Show data' and in the title of the parts table's cell.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html
from plotly.subplots import make_subplots

from .. import dupont as dp
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .theme import theme_name

GROUND = "raised"
PANEL_HEIGHT = 170
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
# The grid of small multiples: ROE across the top, then the parts in pairs,
# the three-step parts first and the five-step ones after.
GRID = (("roe_three_step", None), ("net_margin", "asset_turnover"),
        ("equity_multiplier", "tax_burden"), ("interest_burden", "operating_margin"))
UNITS = {"pct": "%", "x": "x", "ratio": ""}
# Short enough for half of a 375 px phone; which parts belong to the three-
# and five-step forms is said in the text under the chart.
TITLES = {
    "roe_three_step": "Return on equity, %",
    "net_margin": "Net margin, %",
    "asset_turnover": "Asset turnover, x",
    "equity_multiplier": "Equity multiplier, x",
    "tax_burden": "Tax burden",
    "interest_burden": "Interest burden",
    "operating_margin": "Operating margin, %",
}


def _t(dark: bool) -> dict[str, str]:
    return theme.theme_tokens(theme.figure_theme(dark))


def chart_rows(rows: list[dict]) -> list[dict]:
    """The periods the chart draws: every fiscal year, then the TTM."""
    return [r for r in rows if r["period_type"] in ("fiscal_year", "ttm")]


def tick(period: str) -> str:
    """FY2016 as FY16 so a decade fits a phone's width."""
    return period if period == "TTM" else "FY" + period[-2:]


def tick_labels(periods: list[str]) -> list[str]:
    """'TTM' and every other fiscal year before it as '24, '22, ..., so the
    labels of a half-width panel on a 375 px phone do not run together (the
    hover and 'Show data' name every period)."""
    fiscal = [p for p in periods if p != "TTM"]
    keep = set(fiscal[::-1][1::2] if "TTM" in periods else fiscal[::-1][::2])
    return ["TTM" if p == "TTM" else "'" + p[-2:] if p in keep else "" for p in periods]


def note(r: dict, key: str) -> str:
    """What a point rests on, or why it is not available."""
    if r[key] is None:
        return f"{NOT_AVAILABLE}: {r[f'{key}_reason']}"
    text = r[f"{key}_formula"]
    if key in ("asset_turnover", "equity_multiplier", "roe_three_step") and r["year_before_end"]:
        text += f"; balances at {r['period_end']} and {r['year_before_end']}"
    if r["equity_note"] and key in ("equity_multiplier", "roe_three_step"):
        text += f"; {r['equity_note']}"
    return text


def dupont_figure(rows: list[dict], dark: bool = True) -> go.Figure:
    """Seven small multiples sharing the period axis: ROE across the top, then
    each part. A gap is a missing value; a cross is a period on negative
    average equity; the TTM is an open diamond after a dotted rule."""
    t = _t(dark)
    pts = chart_rows(rows)
    periods = [r["period"] for r in pts]
    specs = [[{"colspan": 2}, None]] + [[{}, {}] for _ in GRID[1:]]
    titles = [TITLES[k] for pair in GRID for k in pair if k]
    fig = make_subplots(rows=len(GRID), cols=2, specs=specs, subplot_titles=titles,
                        vertical_spacing=0.09, horizontal_spacing=0.1)
    has_ttm = bool(pts) and pts[-1]["period_type"] == "ttm"
    for i, pair in enumerate(GRID, start=1):
        for j, key in enumerate(pair, start=1):
            if key is None:
                continue
            part = dp.PART[key]
            ys = [dp.plotted(r[key], part.kind) for r in pts]
            symbols = ["x" if r["negative_average_equity"] and key in
                       ("equity_multiplier", "roe_three_step")
                       else "diamond-open" if r["period_type"] == "ttm" else "circle" for r in pts]
            colours = [t["negative"] if s == "x" else t["accent"] for s in symbols]
            fig.add_trace(go.Scatter(
                x=periods, y=ys, name=part.label, mode="lines+markers", connectgaps=False,
                line=dict(color=t["accent"], width=2),
                marker=dict(color=colours, symbol=symbols,
                            size=[10 if r["period_type"] == "ttm" else 7 for r in pts],
                            line=dict(color=colours, width=2)),
                customdata=[[r["period"], dp.fmt(r[key], part.kind), note(r, key)] for r in pts],
                hovertemplate="<b>%{customdata[0]}</b> " + part.label + " %{customdata[1]}<br>"
                              "%{customdata[2]}<extra></extra>"), row=i, col=j)
            if not any(y is not None for y in ys):
                reason = pts[-1][f"{key}_reason"] if pts else ""
                fig.add_annotation(text=f"{NOT_AVAILABLE} in any period<br>({reason})",
                                   showarrow=False, x=0.5, y=0.5, xref="x domain",
                                   yref="y domain", row=i, col=j,
                                   font=dict(color=t["na"], size=theme.px(t["text-xs"])))
            if has_ttm:
                x = len(periods) - 1.5
                fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=1, yref="y domain",
                              line=dict(color=t["border-strong"], width=1, dash="dot"),
                              row=i, col=j)
            suffix = UNITS[part.kind]
            fig.update_yaxes(ticksuffix=suffix, zeroline=True,
                             zerolinecolor=t["border-strong"], row=i, col=j,
                             tickformat=",.2f" if part.kind != "pct" else ",.0f")
            fig.update_xaxes(type="category", tickvals=periods,
                             ticktext=tick_labels(periods), tickangle=0, row=i, col=j)
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=PANEL_HEIGHT * len(GRID) + 60, showlegend=False,
                      margin=dict(l=8, r=8, t=30, b=8), hovermode="closest",
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_annotations(font_size=theme.px(t["text-sm"]))
    fig.update_xaxes(automargin=True, tickfont_size=theme.px(t["text-xs"]))
    fig.update_yaxes(automargin=True, tickfont_size=theme.px(t["text-xs"]))
    return fig


TABLE_PARTS = (*dp.PARTS, dp.ROE_FIVE)


def period_head(r: dict) -> str:
    if r["period_type"] == "ttm":
        return f"TTM to {r['period_end']}"
    return r["period"]


def parts_table(rows: list[dict]) -> dbc.Table | html.P:
    """The parts for the latest fiscal year, the TTM and the calendar year,
    each with its formula; a missing part reads 'not available' with the
    reason in its title."""
    fiscal = [r for r in rows if r["period_type"] == "fiscal_year"]
    cols = ([fiscal[-1]] if fiscal else []) + [r for r in rows if r["period_type"] != "fiscal_year"]
    if not cols:
        return html.P("No fiscal year is stored for this company.", className="small")
    head = html.Thead(html.Tr([html.Th("Part", scope="col")]
                              + [html.Th(period_head(r), scope="col", className="text-end")
                                 for r in cols]
                              + [html.Th("Formula", scope="col")]))
    body = []
    for p in TABLE_PARTS:
        cells = []
        for r in cols:
            v = r[p.key]
            if v is None:
                cells.append(html.Td(NOT_AVAILABLE, className="text-end na-value",
                                     title=r[f"{p.key}_reason"]))
            else:
                cells.append(html.Td(dp.fmt(v, p.kind), className="text-end"))
        body.append(html.Tr([html.Th(p.label, scope="row", title=p.meaning)] + cells
                            + [html.Td(cols[0][f"{p.key}_formula"], className="small")]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table dupont-table mb-1")


def dupont_panel(con, ticker: str, dark: bool) -> tuple:
    """The figure, the attribution line, the equity note and the parts table."""
    rows = dp.rows(con, ticker)
    if not rows:
        empty = go.Figure()
        empty.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                            height=80)
        return empty, "No fiscal year is stored for this company.", "", ""
    ttm = next((r for r in rows if r["period_type"] == "ttm"), None)
    ttm_line = (f" The last point is the trailing twelve months to {ttm['period_end']}."
                if ttm else "")
    return (dupont_figure(rows, dark), dp.attribution_text(dp.attribute(rows)),
            (dp.equity_text(rows) + ttm_line).strip(), parts_table(rows))


def dupont_card() -> dbc.Card:
    """The card's frame; the callback fills it."""
    return dbc.Card(id="dupont-card", className="mt-3", children=[
        dbc.CardHeader(["Where the return on equity comes from (DuPont) ", html.Span(
            "(every stored fiscal year, the trailing twelve months last; ROE on average "
            "equity, the mean of the two year-end balances)", className="small text-muted")]),
        dbc.CardBody([
            html.P(id="dupont-attribution", className="small mb-1"),
            html.P(id="dupont-equity", className="small text-muted mb-2"),
            graph_with_data("dupont-chart", GRAPH_CONFIG),
            html.Div(id="dupont-table", className="mt-2"),
            html.P(["ROE = net margin x asset turnover x equity multiplier: how much profit each "
                    "dollar of sales keeps, how many dollars of sales each dollar of assets "
                    "brings in, and how many dollars of assets each dollar of equity carries. "
                    "The five-step form splits net margin into tax burden x interest burden x "
                    "operating margin (the last three panels); asset turnover and the equity "
                    "multiplier belong to both. A cross marks a period on negative average "
                    "equity. A log change is the part's share of the move in ROE: the "
                    "shares add up to the change in ln(ROE)."],
                   className="small text-muted mb-0 mt-1"),
        ]),
    ])


def register(app, db) -> None:
    """Redraw the card when the company or the theme changes."""
    @app.callback(Output("dupont-chart", "figure"), Output("dupont-attribution", "children"),
                  Output("dupont-equity", "children"), Output("dupont-table", "children"),
                  Input("ticker", "value"), Input("theme-light", "value"))
    def _dupont(ticker, light):
        return dupont_panel(db.cursor(), ticker, theme_name(light) == "dark")
