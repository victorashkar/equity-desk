"""The Compare tab: two to four companies side by side (compare.py builds the
numbers).

- A ratio table, ratios down and companies across, the latest fiscal year,
  the TTM and one calendar year (the same twelve months for every company,
  its rule in the Period cell's tooltip) of each ratio on three lines with
  the formula under its name, and the
  best and worst company of each line marked in words and colour. On a phone
  the same figures are stacked cards, one per company (style.css shows one
  layout or the other at 768 px).
- Revenue indexed to the first common fiscal year (= 100).
- Margins and returns as small multiples, one panel per ratio, the panels of
  each group on one shared y axis so they can be read across.
- Each company's default DCF value per share against its close.

Each company keeps one colour everywhere (the series-1 to series-4 tokens).
Figures carry a Plotly transition of the design system's --ed-duration so a
new selection or theme moves rather than jumps; the browser reports
prefers-reduced-motion into a store and the transition is then zero, as the
CSS animations are switched off by style.css.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import compare as cmp
from .. import queries
from ..queries import NOT_AVAILABLE, RATIO_LABELS, fmt
from . import theme
from .common import (FIN_TABLE, company_options, empty_state, field_label, none_figure, notes,
                     view_head)
from .chart_data import graph_with_data

GROUND = "raised"                       # every chart sits in a card
SERIES = tuple(f"series-{i}" for i in range(1, cmp.MAX_COMPANIES + 1))
INDEX_HEIGHT, MULTIPLE_HEIGHT = 320, 230
MULTIPLES = cmp.MARGINS + cmp.RETURNS
COMPARE_FIGURES = ["cmp-index"] + [f"cmp-{r}" for r in MULTIPLES]
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
PERIOD_LABEL = {"fy": "Latest FY", "ttm": "TTM"}
# Plotly takes named easings only; the token curve cubic-bezier(0.2, 0, 0, 1)
# is an ease-out, and "cubic-out" is Plotly's nearest one.
PLOTLY_EASING = "cubic-out"


def series_colour(dark: bool, i: int) -> str:
    return theme.colour(theme.figure_theme(dark), SERIES[i])


def motion_ms() -> int:
    """--ed-duration in ms, the length of every chart transition."""
    d = theme.tokens()["root"]["duration"]
    assert d.endswith("ms"), d
    return int(d[:-2])


def transition(reduced: bool) -> dict:
    """The figures' transition: the design system's duration and an ease-out,
    or none when the browser asks for reduced motion."""
    return {"duration": 0} if reduced else {"duration": motion_ms(), "easing": PLOTLY_EASING}


def _layout(fig: go.Figure, dark: bool, height: int, reduced: bool) -> None:
    t = theme.theme_tokens(theme.figure_theme(dark))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=height, margin=dict(l=8, r=8, t=8, b=8),
                      transition=transition(reduced), hovermode="closest",
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True, zeroline=True, zerolinecolor=t["border-strong"])


def _empty(dark: bool, text: str, height: int) -> go.Figure:
    fig = none_figure(dark, GROUND)
    t = theme.theme_tokens(theme.figure_theme(dark))
    fig.update_layout(height=height, annotations=[dict(
        text=text, xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
        font=dict(color=t["na"], size=theme.px(t["text-sm"])))])
    return fig


# ------------------------------------------------------------------ figures

def index_figure(ix: cmp.Indexed, tickers: list[str], dark: bool = True,
                 reduced: bool = False) -> go.Figure:
    """One line per company, revenue / revenue in the first common year x 100."""
    if ix.first_year is None:
        return _empty(dark, NOT_AVAILABLE + ": no fiscal year of revenue in common", INDEX_HEIGHT)
    fig = go.Figure()
    years = sorted({y for s in ix.series.values() for y in s})
    for i, t in enumerate(tickers):
        s = ix.series[t]
        colour = series_colour(dark, i)
        fig.add_trace(go.Scatter(
            x=[f"FY{y}" for y in years], y=[s[y][1] if y in s else None for y in years],
            name=t, mode="lines+markers", connectgaps=False,
            line=dict(color=colour, width=2), marker=dict(color=colour, size=6),
            customdata=[[fmt(s[y][0], "usd") if y in s else NOT_AVAILABLE] for y in years],
            hovertemplate=f"<b>{t}</b> %{{x}}: index %{{y:.1f}}<br>revenue %{{customdata[0]}}"
                          "<extra></extra>"))
    _layout(fig, dark, INDEX_HEIGHT, reduced)
    t = theme.theme_tokens(theme.figure_theme(dark))
    fig.add_hline(y=100, line=dict(color=t["border-strong"], width=1, dash="dot"))
    fig.update_xaxes(type="category")
    fig.update_layout(legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])))
    return fig


def multiple_figure(history: dict[str, dict[int, float | None]], ratio: str, tickers: list[str],
                    years: list[int], yrange: tuple[float, float] | None, dark: bool = True,
                    reduced: bool = False) -> go.Figure:
    """One small multiple: a ratio by fiscal year, one line per company, on the
    y range the whole group shares."""
    label = RATIO_LABELS[ratio][0]
    if yrange is None or not years:
        return _empty(dark, f"{label}: {NOT_AVAILABLE} for any company", MULTIPLE_HEIGHT)
    fig = go.Figure()
    x = [f"FY{str(y)[-2:]}" for y in years]
    for i, t in enumerate(tickers):
        by_year = history.get(t, {})
        vals = [by_year.get(y) for y in years]
        colour = series_colour(dark, i)
        fig.add_trace(go.Scatter(
            x=x, y=[None if v is None else v * 100 for v in vals], name=t,
            mode="lines+markers", connectgaps=False, showlegend=False,
            line=dict(color=colour, width=2), marker=dict(color=colour, size=5),
            customdata=[[f"FY{y}", fmt(v, "pct")] for y, v in zip(years, vals)],
            hovertemplate=f"<b>{t}</b> %{{customdata[0]}} {label.lower()} %{{customdata[1]}}"
                          "<extra></extra>"))
    _layout(fig, dark, MULTIPLE_HEIGHT, reduced)
    # Level labels in every panel; Plotly skips some when the panel is narrow.
    fig.update_xaxes(type="category", tickangle=0)
    fig.update_yaxes(range=[yrange[0] * 100, yrange[1] * 100], ticksuffix="%")
    return fig


# ------------------------------------------------------------------ table and cards

def swatch(i: int) -> html.Span:
    """The company's colour as a small square, next to its ticker."""
    return html.Span(className=f"cmp-swatch cmp-s{i + 1}", **{"aria-hidden": "true"})


def mark_badge(mark: str | None):
    if mark is None:
        return None
    return dbc.Badge(mark, color="success" if mark == "best" else "danger",
                     className=f"ms-1 cmp-mark cmp-{mark}")


def _cell_title(c: cmp.Cell) -> str:
    return "; ".join(x for x in (c.period, c.formula, c.note) if x)


def _cell(c: cmp.Cell) -> html.Td:
    missing = c.value is None
    body = [html.Span(c.text, className="na-value" if missing else None), mark_badge(c.mark),
            html.Div(c.period.replace("TTM ", "").split(": ", 1)[-1], className="cmp-period")]
    if c.note:
        body.append(html.Div("not ranked", className="cmp-period"))
    return html.Td([b for b in body if b is not None], title=_cell_title(c),
                   className="text-end cmp-cell" + (" cmp-best" if c.mark == "best" else "")
                   + (" cmp-worst" if c.mark == "worst" else ""))


def ratio_table(rows: list[cmp.Row], tickers: list[str], names: dict[str, str]) -> dbc.Table:
    """Ratios down, companies across; a ratio's fiscal-year and TTM lines share
    its name and formula cell."""
    head = html.Thead(html.Tr([html.Th("Ratio"), html.Th("Period")] + [
        html.Th([swatch(i), t], title=names.get(t, t), className="text-end")
        for i, t in enumerate(tickers)]))
    body = []
    span, first = {}, {}
    for r in rows:
        span[r.ratio] = span.get(r.ratio, 0) + 1
        first.setdefault(r.ratio, r)
    for r in rows:
        cells = []
        if r is first[r.ratio]:
            formulas = " or ".join(r.formulas) or NOT_AVAILABLE
            cells.append(html.Td([html.Div(r.label),
                                  html.Div(formulas, className="cmp-formula"),
                                  html.Div(f"{r.better} is better", className="cmp-period")],
                                 rowSpan=span[r.ratio], className="cmp-ratio"))
        if r.period == "cal":
            cells.append(html.Td(html.Span(r.heading, className="ed-help"),
                                 title=queries.CALENDAR_RULE, className="cmp-period-col"))
        else:
            cells.append(html.Td(PERIOD_LABEL[r.period], className="cmp-period-col"))
        cells += [_cell(r.cells[t]) for t in tickers]
        body.append(html.Tr(cells, className="cmp-row"))
    return dbc.Table([head, html.Tbody(body)],
                     **{**FIN_TABLE, "className": "fin-table cmp-table mb-0"})


def company_cards(rows: list[cmp.Row], tickers: list[str], names: dict[str, str]) -> html.Div:
    """The same figures as the table, one card per company, for a phone."""
    cards = []
    for i, t in enumerate(tickers):
        items = []
        for r in rows:
            c = r.cells[t]
            items += [html.Dt(f"{r.label}, {c.period}"),
                      html.Dd([html.Span(c.text, className="na-value" if c.value is None else None),
                               mark_badge(c.mark),
                               html.Span(" not ranked", className="cmp-period") if c.note else None],
                              title=_cell_title(c))]
        cards.append(dbc.Card([dbc.CardHeader([swatch(i), f"{t} ", html.Span(
            names.get(t, ""), className="small text-muted")]),
                               dbc.CardBody(html.Dl(items, className="cmp-dl mb-0"))],
                              className="cmp-card"))
    return html.Div(cards, className="cmp-cards")


def dcf_cards(values: list[cmp.DcfValue]) -> html.Div:
    """Each company's default DCF value per share against its close."""
    cards = []
    for i, d in enumerate(values):
        value, close, gap = cmp.dcf_text(d)
        items = [("Default DCF value per share", value, d.reason),
                 ("Close", close, None), ("DCF against the close", gap, None)]
        body = []
        for k, v, why in items:
            body += [html.Dt(k), html.Dd([html.Span(v, className="na-value"
                                                    if v == NOT_AVAILABLE else None),
                                          html.Div(why, className="cmp-period") if why else None])]
        cards.append(dbc.Card([
            dbc.CardHeader([swatch(i), f"{d.ticker} ", html.Span(
                f"FY{d.fiscal_year} 10-K" if d.fiscal_year else "", className="small text-muted")]),
            dbc.CardBody([html.Dl(body, className="cmp-dl mb-2"),
                          dcc.Link("Change the assumptions in the Company view",
                                   href=f"/?ticker={d.ticker}", className="small")]),
        ], className="cmp-card"))
    return html.Div(cards, className="cmp-grid")


# ------------------------------------------------------------------ the tab

INTRO = ("Pick two to four companies. Each ratio is shown on every company's latest fiscal "
         "year, its trailing twelve months and one calendar year (the four fiscal quarters whose "
         "last one ends within 46 days of 31 December, so every company covers the same twelve "
         "months), with the formula; the best and worst company of "
         "each line are marked. A figure the filings do not give reads 'not available' and is "
         "never ranked, and a ratio on negative equity or capital is shown but not ranked. The "
         "link in this page's address reopens the same comparison.")


def compare_view(companies: list[dict], default: list[str]) -> html.Div:
    """The tab's frame; one callback fills it from the selection."""
    graph = lambda i: graph_with_data(i, GRAPH_CONFIG)  # noqa: E731
    return html.Div(id="compare-view", className="ed-view", children=[
        view_head("Compare", "Two to four companies side by side on the same twelve months: ratios, "
                  "growth, returns and the default DCF."),
        html.Div(className="ed-toolbar", children=[
            html.Div([field_label("Companies to compare (two to four)", "compare-select"),
                      dcc.Dropdown(id="compare-select", multi=True, value=default,
                                   options=company_options(companies),
                                   placeholder="Pick two to four companies")],
                     className="ed-toolbar-field ed-toolbar-wide"),
            notes("How the companies are put on the same footing", [html.P(INTRO)])]),
        dcc.Store(id="reduced-motion", data=False),
        html.Div(id="compare-message", className="small mb-2", role="status"),
        dbc.Card(className="mb-3", children=[
            dbc.CardHeader(["Ratios ", html.Span(
                "(hover a figure for its period, formula and why it is not ranked)",
                className="small text-muted")]),
            dbc.CardBody([html.Div(id="compare-table", className="cmp-wide"),
                          html.Div(id="compare-cards", className="cmp-narrow")]),
        ]),
        dbc.Card(className="mb-3", children=[
            dbc.CardHeader("Revenue, indexed"),
            dbc.CardBody([html.Div(id="compare-index-note", className="small text-muted mb-1"),
                          graph("cmp-index")]),
        ]),
        dbc.Card(className="mb-3", children=[
            dbc.CardHeader(["Margins and returns by fiscal year ", html.Span(
                "(each group of panels shares one y axis)", className="small text-muted")]),
            dbc.CardBody([
                html.Div(id="compare-legend", className="small mb-1"),
                dbc.Row([dbc.Col([html.Div(RATIO_LABELS[r][0], className="trend-title"),
                                  graph(f"cmp-{r}")], xs=12, md=4, className="trend-cell")
                         for r in cmp.MARGINS], className="g-2"),
                dbc.Row([dbc.Col([html.Div(RATIO_LABELS[r][0], className="trend-title"),
                                  graph(f"cmp-{r}")], xs=12, md=6, className="trend-cell")
                         for r in cmp.RETURNS], className="g-2 mt-1"),
                html.Div(id="compare-multiples-note", className="small text-muted mt-1"),
            ]),
        ]),
        dbc.Card(children=[
            dbc.CardHeader(["Default DCF against the close ", html.Span(
                "(every assumption at its default from the filings and prices; a starting point, "
                "not a fair value)", className="small text-muted")]),
            dbc.CardBody(html.Div(id="compare-dcf")),
        ]),
    ])


def legend(tickers: list[str], names: dict[str, str]) -> list:
    return [html.Span([swatch(i), f"{t} {names.get(t, '')}"], className="me-3 text-nowrap")
            for i, t in enumerate(tickers)]


COMPARE_OUTPUTS = ("compare-message", "compare-table", "compare-cards", "compare-index-note",
                   "compare-legend", "compare-multiples-note", "compare-dcf")


def compare_panel(con, tickers: list[str], names: dict[str, str], dark: bool = True,
                  reduced: bool = False) -> tuple:
    """Everything the tab shows, in the order of COMPARE_OUTPUTS then
    COMPARE_FIGURES."""
    tickers = list(tickers or [])
    if len(tickers) < cmp.MIN_COMPANIES:
        msg = (f"Pick at least {cmp.MIN_COMPANIES} companies to compare"
               + (f" ({tickers[0]} is picked)." if tickers else "."))
        empty = _empty(dark, msg, MULTIPLE_HEIGHT)
        return (msg, None, None, "", "", "", None, *([empty] * len(COMPARE_FIGURES)))
    rows = cmp.ratio_rows(con, tickers)
    ix = cmp.indexed_revenue(con, tickers)
    margins, m_notes = cmp.ratio_history(con, tickers, cmp.MARGINS, ix.first_year)
    returns, r_notes = cmp.ratio_history(con, tickers, cmp.RETURNS, ix.first_year)
    years = sorted({y for h in (margins, returns) for by_t in h.values() for by_y in by_t.values()
                    for y in by_y})
    figs = [index_figure(ix, tickers, dark, reduced)]
    for group in (margins, returns):
        yrange = cmp.shared_range(group)
        figs += [multiple_figure(group[r], r, tickers, years, yrange, dark, reduced)
                 for r in group]
    notes = m_notes + r_notes
    multiples_note = (" ".join(n[0].upper() + n[1:] + "." for n in notes) + " "
                      if notes else "") + "A gap is a year whose figure is not available."
    msg = f"Comparing {', '.join(tickers)}."
    return (msg, ratio_table(rows, tickers, names), company_cards(rows, tickers, names), ix.note,
            legend(tickers, names), multiples_note,
            dcf_cards([cmp.default_dcf(con, t) for t in tickers]), *figs)
