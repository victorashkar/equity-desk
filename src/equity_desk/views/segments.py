"""The Company view's Segments card: revenue by business segment, product or
service, or geography (stg_segment_revenue and mart.segment_revenue, read
from each 10-K's own XBRL instance by segments.py).

One stacked bar per fiscal year on the chosen axis, in US$ millions. Up to six
parts are drawn one by one; with more, the five largest in the latest year
are drawn and the rest are summed as 'All other' (the table under the chart
lists every part). Eliminations (intersegment revenue taken out) are drawn
below zero and corporate or other reconciling items hatched, since neither
is a segment. A diamond marks the consolidated revenue of the year and, when
the parts do not add up to it in some year, a line gives the gap (revenue
less the parts). Each bar's hover gives the part's value, its share of
revenue, its growth on the same member a year earlier, the XBRL tag and the
accession of the 10-K it is read from. Colours are design tokens: the
capital allocation card's six categorical colours, checked for colour-blind
separation in both themes.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import segments as sg
from ..queries import NOT_AVAILABLE, fmt
from . import theme
from .chart_data import graph_with_data
from .theme import theme_name

GROUND = "raised"
HEIGHT = 360
GRAPH_ID = "seg-chart"
GRAPH_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]}
MAX_DRAWN = 6            # parts drawn one by one; above this the five largest and 'All other'
PALETTE = tuple(f"chart-alloc-{i}" for i in range(1, 7))
OTHER_TRACE = "All other"
ELIMINATION_TRACE = "Eliminations"
CORPORATE_TRACE = "Corporate and other"
REVENUE_TRACE = "Consolidated revenue"
GAP_TRACE = "Gap: revenue less the parts"
CORPORATE_PATTERN = "/"
REASONS = {
    "eliminations": "intersegment eliminations close the difference",
    "corporate": "corporate and other reconciling items close the difference",
    "eliminations and corporate": "eliminations and corporate items close the difference",
    "not exhaustive": "the axis is not exhaustive: the tagged parts add up to less than revenue",
    "exceeds revenue": "the tagged parts add up to more than revenue (segment revenue before "
                       "untagged intersegment eliminations, or a different revenue measure)",
    "no consolidated revenue": "no consolidated revenue is stored for the year",
}
AXIS_NOUNS = {"segment": "business segments", "product": "products and services",
              "geography": "regions"}


def _m(v: float | None) -> float | None:
    return None if v is None else v / 1e6


def _period(y: int) -> str:
    return f"FY{y}"


def source_text(p: dict) -> str:
    return f"{p['tag']}, 10-K {p['accession']}"


def growth_text(p: dict) -> str:
    if p["growth"] is None:
        return (f"growth {NOT_AVAILABLE}: no positive value for this part a year earlier"
                if p["prior_value"] is None or p["prior_value"] <= 0 else NOT_AVAILABLE)
    return f"growth {fmt(p['growth'], 'pct')} on {fmt(p['prior_value'], 'usd')}"


def series(parts: list[dict]) -> list[dict]:
    """The traces to draw: {"name", "kind", "parts" (part keys), "colour"} in
    stack order. A part is known by its label (segments.part_key), so a
    renamed member under the same name stays one series. Segments are ranked
    by their latest value (then their largest); up to MAX_DRAWN are drawn,
    else the five largest and 'All other'."""
    seg = [p for p in parts if p["kind"] == "segment"]
    last: dict[str, tuple] = {}
    for p in seg:
        k = last.get(p["part"], (0, 0.0, 0.0, p["label"]))
        newer = p["fiscal_year"] >= k[0]
        last[p["part"]] = (max(k[0], p["fiscal_year"]), p["value"] if newer else k[1],
                           max(k[2], p["value"]), p["label"] if newer else k[3])
    ranked = sorted(last, key=lambda m: (-last[m][0], -last[m][1], -last[m][2], m))
    shown = ranked if len(ranked) <= MAX_DRAWN else ranked[:MAX_DRAWN - 1]
    out = [{"name": last[m][3], "kind": "segment", "parts": [m], "colour": PALETTE[i]}
           for i, m in enumerate(shown)]
    rest = [m for m in ranked if m not in shown]
    if rest:
        out.append({"name": f"{OTHER_TRACE} ({len(rest)} parts)", "kind": "other", "parts": rest,
                    "colour": "chart-band"})
    for kind, name in (("corporate", CORPORATE_TRACE), ("elimination", ELIMINATION_TRACE)):
        keys = sorted({p["part"] for p in parts if p["kind"] == kind})
        if keys:
            out.append({"name": name, "kind": kind, "parts": keys,
                        "colour": "chart-band" if kind == "corporate" else "negative"})
    return out


def _cell(s: dict, rows: list[dict], year: dict) -> tuple[float | None, list]:
    """One trace's value in one year and its hover fields."""
    got = [p for p in rows if p["part"] in s["parts"] and p["kind"] == (
        "segment" if s["kind"] == "other" else s["kind"])]
    if not got:
        return None, [_period(year["fiscal_year"]), NOT_AVAILABLE, "", "",
                      "no part of this kind in the year's 10-K"]
    value = sum(p["value"] for p in got)
    share = value / year["revenue"] if year["revenue"] else None
    if len(got) == 1 and s["kind"] != "other":
        p = got[0]
        return value, [_period(year["fiscal_year"]), fmt(value, "usd"),
                       fmt(share, "pct") + " of revenue", growth_text(p), source_text(p)]
    what = ("parts, each in the table under the chart for the latest year"
            if s["kind"] == "other" else "items")
    return value, [_period(year["fiscal_year"]), fmt(value, "usd"),
                   fmt(share, "pct") + " of revenue", f"{len(got)} {what}",
                   f"{got[0]['tag']}, 10-K {got[0]['accession']}"]


def segment_figure(parts: list[dict], years_: list[dict], dark: bool = True) -> go.Figure:
    """The stacked bars by fiscal year in US$ millions, the consolidated
    revenue diamonds and, when some year does not add up, the gap line."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    periods = [_period(y["fiscal_year"]) for y in years_]
    by_year = {y["fiscal_year"]: [p for p in parts if p["fiscal_year"] == y["fiscal_year"]]
               for y in years_}
    fig = go.Figure()
    for s in series(parts):
        cells = [_cell(s, by_year[y["fiscal_year"]], y) for y in years_]
        hatched = s["kind"] == "corporate"
        fig.add_trace(go.Bar(
            x=periods, y=[_m(v) for v, _ in cells], name=s["name"],
            marker=dict(color=t[s["colour"]], line=dict(color=t["raised"], width=1),
                        pattern=dict(shape=CORPORATE_PATTERN if hatched else "",
                                     fgcolor=t["raised"], solidity=0.3)),
            customdata=[c for _, c in cells],
            hovertemplate="<b>%{customdata[0]}</b> " + s["name"]
                          + " %{customdata[1]}<br>%{customdata[2]}; %{customdata[3]}"
                            "<br>%{customdata[4]}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=periods, y=[_m(y["revenue"]) for y in years_], name=REVENUE_TRACE, mode="markers",
        marker=dict(symbol="diamond", size=10, color=t["text"], line=dict(color=t["raised"], width=2)),
        customdata=[[_period(y["fiscal_year"]), fmt(y["revenue"], "usd"), "",
                     "" if y["revenue"] is None else "consolidated revenue",
                     (f"{y['revenue_tag']}, 10-K {y['revenue_accession']}" if y["revenue"] is not None
                      else "no consolidated revenue stored")] for y in years_],
        hovertemplate="<b>%{customdata[0]}</b> consolidated revenue %{customdata[1]}<br>"
                      "%{customdata[4]}<extra></extra>"))
    if any(y["gap"] is not None and abs(y["gap"]) >= 0.5e6 for y in years_):
        fig.add_trace(go.Scatter(
            x=periods, y=[_m(y["gap"]) for y in years_], name=GAP_TRACE, mode="lines+markers",
            line=dict(color=t["chart-implied"], width=2, dash="dot"),
            marker=dict(color=t["chart-implied"], size=7),
            customdata=[[_period(y["fiscal_year"]), fmt(y["gap"], "usd"),
                         fmt(y["gap_pct"], "pct") + " of revenue",
                         REASONS.get(y["reason"], "the parts add up to revenue within 0.5%"),
                         f"revenue {fmt(y['revenue'], 'usd')} less the parts "
                         f"{fmt(y['parts_sum'], 'usd')}"] for y in years_],
            hovertemplate="<b>%{customdata[0]}</b> gap %{customdata[1]} (%{customdata[2]})<br>"
                          "%{customdata[3]}<br>%{customdata[4]}<extra></extra>"))
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=HEIGHT, hovermode="closest", margin=dict(l=8, r=8, t=10, b=8),
                      barmode="relative", bargap=0.25,
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font_size=theme.px(t["text-xs"])),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    # Short year ticks ("FY17") for a 375 px phone; the hover and the table
    # keep the full "FY2017". The legend sits above the bars, clear of them.
    fig.update_xaxes(type="category", automargin=True, tickfont_size=theme.px(t["text-xs"]),
                     tickvals=periods, ticktext=[f"FY{p[-2:]}" for p in periods])
    fig.update_yaxes(tickprefix="$", ticksuffix="m", tickformat=",.0f", zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True,
                     tickfont_size=theme.px(t["text-xs"]))
    return fig


def empty_figure(dark: bool) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=80, margin=dict(l=8, r=8, t=8, b=8))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def summary(axis: str, year: dict | None) -> str:
    """The sentence on the latest fiscal year: the parts against revenue, and
    why they differ when they do."""
    if year is None:
        return "No revenue split is tagged on this axis in the stored 10-Ks."
    text = (f"FY{year['fiscal_year']}: {year['segments']} {AXIS_NOUNS[axis]} add up to "
            f"{fmt(year['segments_sum'], 'usd')}")
    extra = []
    if year["eliminations"]:
        extra.append(f"eliminations {fmt(year['eliminations'], 'usd')}")
    if year["corporate"]:
        extra.append(f"corporate and other {fmt(year['corporate'], 'usd')}")
    if extra:
        text += " (" + ", ".join(extra) + f": {fmt(year['parts_sum'], 'usd')} in all)"
    if year["revenue"] is None:
        return text + "; " + REASONS["no consolidated revenue"] + "."
    text += (f" against consolidated revenue of {fmt(year['revenue'], 'usd')}, a gap of "
             f"{fmt(year['gap'], 'usd')} ({fmt(year['gap_pct'], 'pct')}).")
    if year["reason"]:
        text += f" More than 0.5% apart: {REASONS[year['reason']]}."
    return text + f" Read from 10-K {year['accession']}."


def parts_table(parts: list[dict], year: dict | None) -> dbc.Table | html.P:
    """Every part of the latest fiscal year: value, share, growth and source."""
    if year is None:
        return html.P("")
    rows = [p for p in parts if p["fiscal_year"] == year["fiscal_year"]]
    body = [html.Tr([html.Th(p["label"], scope="row", className="fw-normal"),
                     html.Td(fmt(p["value"], "usd"), className="text-end"),
                     html.Td(fmt(p["share_of_revenue"], "pct"), className="text-end"),
                     html.Td(fmt(p["growth"], "pct"), className="text-end",
                             title=growth_text(p)),
                     html.Td(p["kind"]),
                     html.Td(source_text(p), className="small text-muted")]) for p in rows]
    body.append(html.Tr([html.Th("Consolidated revenue", scope="row"),
                         html.Td(fmt(year["revenue"], "usd"), className="text-end"),
                         html.Td("", className="text-end"), html.Td("", className="text-end"),
                         html.Td(""),
                         html.Td(f"{year['revenue_tag']}, 10-K {year['revenue_accession']}"
                                 if year["revenue"] is not None else NOT_AVAILABLE,
                                 className="small text-muted")]))
    head = html.Thead(html.Tr([html.Th(f"FY{year['fiscal_year']}", scope="col"),
                               html.Th("Revenue", scope="col", className="text-end"),
                               html.Th("Share", scope="col", className="text-end"),
                               html.Th("Growth", scope="col", className="text-end"),
                               html.Th("Kind", scope="col"),
                               html.Th("XBRL tag and accession", scope="col")]))
    return dbc.Table([head, html.Tbody(body)], size="sm", className="mb-1 seg-table",
                     responsive=True)


def axis_options(con, ticker: str | None) -> tuple[list[dict], str | None]:
    """The radio options (an axis without parts disabled) and the default."""
    have = sg.axes_of(con, ticker) if ticker else []
    opts = [{"label": sg.AXIS_LABELS[a], "value": a, "disabled": a not in have} for a in sg.AXES]
    return opts, (have[0] if have else None)


def segment_panel(con, ticker: str | None, axis: str | None, dark: bool) -> tuple:
    """(figure, the figure box's style, the sentence, the parts table) for
    the app's callback; an axis the company does not have opens on its first."""
    if not ticker:
        return empty_figure(dark), {"display": "none"}, "", html.P("")
    have = sg.axes_of(con, ticker)
    if axis not in have:
        axis = have[0] if have else None
    if axis is None:
        return (empty_figure(dark), {"display": "none"},
                "None of the stored 10-Ks tags revenue on a business segment, product or "
                "geography axis for this company.", html.P(""))
    parts, years_ = sg.parts(con, ticker, axis), sg.years(con, ticker, axis)
    latest = years_[-1] if years_ else None
    return segment_figure(parts, years_, dark), {}, summary(axis, latest), parts_table(parts, latest)


def segment_card() -> dbc.Card:
    """The card's frame; the callbacks fill it."""
    return dbc.Card(id="seg-card", className="mt-3", children=[
        dbc.CardHeader(["Revenue by segment ", html.Span(
            "(what the company sells and where, from each 10-K's XBRL)",
            className="small text-muted")]),
        dbc.CardBody([
            html.Div([html.Span("Split by", id="segment-axis-label", className="small me-2"),
                      dbc.RadioItems(id="segment-axis", inline=True, className="small d-inline-block",
                                     options=[{"label": sg.AXIS_LABELS[a], "value": a}
                                              for a in sg.AXES], value="segment")],
                     role="radiogroup", className="mb-2",
                     **{"aria-labelledby": "segment-axis-label"}),
            html.P(id="segment-summary", className="small mb-2"),
            html.Div(id="segment-box", children=graph_with_data(GRAPH_ID, GRAPH_CONFIG)),
            html.P(["Each bar is one fiscal year's revenue split as the latest 10-K that prints "
                    "that year tags it. Eliminations (intersegment sales taken out) sit below "
                    "zero and corporate items are hatched; the diamond is consolidated revenue "
                    "and the dotted line, when shown, is what the tagged parts leave unexplained. "
                    "Hover a bar for its share, growth, XBRL tag and accession."],
                   className="small text-muted mb-2 mt-1"),
            html.Div(id="segment-table"),
        ]),
    ])


def register(app, db) -> None:
    """The axis options follow the company; the chart, sentence and table
    follow the company, the axis and the theme."""
    @app.callback(Output("segment-axis", "options"), Output("segment-axis", "value"),
                  Input("ticker", "value"))
    def _axes(ticker):
        return axis_options(db.cursor(), ticker)

    @app.callback(Output(GRAPH_ID, "figure"), Output("segment-box", "style"),
                  Output("segment-summary", "children"), Output("segment-table", "children"),
                  Input("ticker", "value"), Input("segment-axis", "value"),
                  Input("theme-light", "value"))
    def _segments(ticker, axis, light):
        return segment_panel(db.cursor(), ticker, axis, theme_name(light) == "dark")
