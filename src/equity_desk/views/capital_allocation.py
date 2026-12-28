"""The Company view's Capital allocation card (mart.capital_allocation).

Three charts, each with a 'Show data' table built from its own traces:

- Where the cash went, by fiscal year: one stacked bar per year in US$
  millions, diverging around zero. Uses of cash (capex, acquisitions,
  dividends, buybacks, debt repaid, cash added) stack above zero; sources
  (net borrowing, cash drawn down, a negative residual such as investments
  sold) stack below it. Because the parts add up to operating cash flow, the
  top of the stack less the bottom is the year's operating cash flow, marked
  with a diamond. The residual is hatched grey: it is what the tagged lines
  do not name, not a category of its own.
- Ten-year totals: each part summed over the last ten fiscal years with a
  split, as a share of the operating cash flow of those years (the shares
  add up to 100%).
- Yields over time: dividend, buyback and shareholder yield on the market
  value at the month end nearest each fiscal year end, the issuance yield
  drawn below zero because it is subtracted.

A year without a split (a bank, broker or exchange; no operating cash flow)
has no bars, and a year without a yield has a gap, never a zero; the hover
and the table say why. Colours are design tokens (views/theme.py), the bars'
set checked for colour-blind separation in both themes.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import capital_allocation as ca
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .theme import theme_name

GROUND = "raised"
HEIGHT = 340
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
OCF_TRACE = "Operating cash flow"
SHARE_TRACE = "Share of operating cash flow"
# (yield key, trace name, colour token, sign drawn): issuance below zero.
YIELD_TRACES = (("dividend_yield", "Dividend yield", "chart-alloc-3", 1),
                ("buyback_yield", "Buyback yield", "chart-alloc-4", 1),
                ("issuance_yield", "Issuance yield (below zero)", "chart-alloc-6", -1),
                ("shareholder_yield", "Shareholder yield", "text", 1))
RESIDUAL_PATTERN = "/"


def _m(v: float | None) -> float | None:
    return None if v is None else v / 1e6


def _layout(fig: go.Figure, t: dict, dark: bool, height: int = HEIGHT) -> None:
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=height, hovermode="closest", margin=dict(l=8, r=8, t=10, b=8),
                      legend=dict(orientation="h", y=-0.15, font_size=theme.px(t["text-xs"])),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(automargin=True, tickfont_size=theme.px(t["text-xs"]))
    fig.update_yaxes(zeroline=True, zerolinecolor=t["border-strong"], automargin=True,
                     tickfont_size=theme.px(t["text-xs"]))


def split_figure(rows: list[dict], src: dict, dark: bool = True) -> go.Figure:
    """The stacked bars by fiscal year, in US$ millions, and the operating
    cash flow diamond."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    for b in ca.BARS:
        residual = b.concept is None
        fig.add_trace(go.Bar(
            x=periods, y=[_m(r[b.key]) for r in rows], name=b.label,
            marker=dict(color=t[b.colour], line=dict(color=t["raised"], width=1),
                        pattern=dict(shape=RESIDUAL_PATTERN if residual else "",
                                     fgcolor=t["raised"], solidity=0.3)),
            customdata=[[p, ca.fmt_usd(r[b.key]), ca.bar_title(r, b.key, src)]
                        for p, r in zip(periods, rows)],
            hovertemplate="<b>%{customdata[0]}</b> " + b.label
                          + " %{customdata[1]}<br>%{customdata[2]}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=periods, y=[None if r["split_reason"] else _m(r["operating_cash_flow"]) for r in rows],
        name=OCF_TRACE, mode="markers",
        marker=dict(symbol="diamond", size=10, color=t["text"], line=dict(color=t["raised"], width=2)),
        customdata=[[p, ca.fmt_usd(r["operating_cash_flow"]),
                     (f"{NOT_AVAILABLE}: {r['split_reason']}" if r["split_reason"] else
                      "The parts above zero less the parts below. "
                      + ca.source_text(src, "operating_cash_flow", r["fiscal_year"]))]
                    for p, r in zip(periods, rows)],
        hovertemplate="<b>%{customdata[0]}</b> operating cash flow %{customdata[1]}<br>"
                      "%{customdata[2]}<extra></extra>"))
    _layout(fig, t, dark)
    fig.update_layout(barmode="relative", bargap=0.25)
    fig.update_xaxes(type="category")
    fig.update_yaxes(tickprefix="$", ticksuffix="m", separatethousands=True)
    return fig


def totals_figure(totals: dict, dark: bool = True) -> go.Figure:
    """Each part's ten-year total as a share of the ten-year operating cash
    flow, in percent."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    shares = totals["shares"]
    fig = go.Figure(go.Bar(
        x=[b.label for b in ca.BARS],
        y=[None if shares[b.key] is None else shares[b.key] * 100 for b in ca.BARS],
        name=SHARE_TRACE, marker=dict(color=[t[b.colour] for b in ca.BARS],
                                      line=dict(color=t["raised"], width=1),
                                      pattern=dict(shape=["" if b.concept else RESIDUAL_PATTERN
                                                          for b in ca.BARS],
                                                   fgcolor=t["raised"], solidity=0.3)),
        customdata=[[b.label, ca.fmt_pct(shares[b.key]), ca.fmt_usd(totals["totals"][b.key]),
                     (f"{NOT_AVAILABLE}: {totals['reason']}" if totals["reason"] else
                      f"{ca.fmt_usd(totals['totals'][b.key])} of "
                      f"{ca.fmt_usd(totals['operating_cash_flow'])} over "
                      f"{ca.span(totals['years'])}")] for b in ca.BARS],
        hovertemplate="<b>%{customdata[0]}</b> %{customdata[1]}<br>%{customdata[3]}"
                      "<extra></extra>"))
    _layout(fig, t, dark, height=260)
    fig.update_layout(showlegend=False)
    fig.update_xaxes(type="category")
    fig.update_yaxes(ticksuffix="%")
    return fig


def yield_figure(rows: list[dict], src: dict, dark: bool = True) -> go.Figure:
    """The yields by fiscal year, in percent; issuance below zero."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    periods = [f"FY{r['fiscal_year']}" for r in rows]
    fig = go.Figure()
    for key, name, colour, sign in YIELD_TRACES:
        total = key == "shareholder_yield"
        fig.add_trace(go.Scatter(
            x=periods, y=[None if r[key] is None else sign * r[key] * 100 for r in rows],
            name=name, mode="lines+markers", connectgaps=False,
            line=dict(color=t[colour], width=3 if total else 2, dash="solid"),
            marker=dict(color=t[colour], size=9 if total else 8,
                        symbol="diamond" if total else "circle"),
            customdata=[[p, ca.fmt_pct(r[key]), ca.yield_title(r, key, src)]
                        for p, r in zip(periods, rows)],
            hovertemplate="<b>%{customdata[0]}</b> " + name.split(" (")[0]
                          + " %{customdata[1]}<br>%{customdata[2]}<extra></extra>"))
    _layout(fig, t, dark, height=280)
    fig.update_xaxes(type="category")
    fig.update_yaxes(ticksuffix="%")
    return fig


def totals_text(totals: dict) -> str:
    """The ten-year totals in one sentence."""
    if totals["reason"]:
        return f"Ten-year totals: {NOT_AVAILABLE} ({totals['reason']})."
    s = totals["shares"]
    return (f"{ca.span(totals['years'])}: operating cash flow {ca.fmt_usd(totals['operating_cash_flow'])}; "
            + ", ".join(f"{b.label.lower()} {ca.fmt_pct(s[b.key])}" for b in ca.BARS) + ".")


def capital_allocation_panel(con, ticker: str, dark: bool
                             ) -> tuple[go.Figure, go.Figure, go.Figure, str, str]:
    """The three figures, the sentence on the latest fiscal year and the
    ten-year sentence."""
    rows = ca.rows(con, ticker)
    src = ca.sources(con, ticker)
    totals = ca.ten_year(rows)
    return (split_figure(rows, src, dark), totals_figure(totals, dark), yield_figure(rows, src, dark),
            ca.summary(rows[-1] if rows else None), totals_text(totals))


def capital_allocation_card() -> dbc.Card:
    """The card's frame; the callback fills it."""
    return dbc.Card(id="ca-card", className="mt-3", children=[
        dbc.CardHeader(["Capital allocation ", html.Span(
            "(where operating cash flow went, every stored fiscal year)",
            className="small text-muted")]),
        dbc.CardBody([
            html.P(id="ca-summary", className="small mb-2"),
            html.H3("Where the cash went, US$ millions", className="h6 mt-2"),
            graph_with_data("ca-chart", GRAPH_CONFIG),
            html.P(["Above zero, what operating cash flow paid for: capex, acquisitions, "
                    "dividends, buybacks, debt repaid and cash added to the balance. Below zero, "
                    "the other sources the year drew on: net borrowing, cash drawn down, and "
                    "a negative residual (investments sold, for example). The diamond is "
                    "operating cash flow: the stack above zero less the stack below. Other "
                    "(hatched) is operating cash flow less the six tagged lines; a line the 10-K "
                    "does not tag counts as zero and its cash sits in Other."],
                   className="small text-muted mb-2 mt-1"),
            html.H3("Ten-year totals, share of operating cash flow", className="h6 mt-3"),
            html.P(id="ca-totals-text", className="small mb-1"),
            graph_with_data("ca-totals", GRAPH_CONFIG),
            html.H3("Shareholder yield", className="h6 mt-3"),
            graph_with_data("ca-yield", GRAPH_CONFIG),
            html.P(["Dividends plus buybacks less cash from shares issued, over the market value "
                    "of equity (close x cover-page shares) at the month end nearest the fiscal "
                    "year end. The issuance yield is drawn below zero because it is subtracted."],
                   className="small text-muted mb-0 mt-1"),
        ]),
    ])


def register(app, db) -> None:
    """Redraw the card when the company or the theme changes."""
    @app.callback(Output("ca-chart", "figure"), Output("ca-totals", "figure"),
                  Output("ca-yield", "figure"), Output("ca-summary", "children"),
                  Output("ca-totals-text", "children"),
                  Input("ticker", "value"), Input("theme-light", "value"))
    def _ca(ticker, light):
        return capital_allocation_panel(db.cursor(), ticker, theme_name(light) == "dark")
