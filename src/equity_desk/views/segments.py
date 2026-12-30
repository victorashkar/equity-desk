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

Under it, profit by business segment (mart.segment_profit), whichever axis is
chosen above: each segment's margin by fiscal year as a line in the colour its
bars have on the business segment axis, with the whole company's margin
dashed; the latest year's share of revenue beside its share of profit; and a
table of that year's segments and reconciling items down to the consolidated
figure. A margin beyond 100% either way runs off the chart and is named in
the sentence, with its value in the hover and the 'Show data' table.
"""

from __future__ import annotations

import textwrap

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
MARGIN_ID, MIX_ID = "seg-margin", "seg-mix"
MARGIN_HEIGHT = 360
COMPANY_TRACE = "Whole company"
REVENUE_SHARE, PROFIT_SHARE = "Share of revenue", "Share of profit"
MARKERS = ("circle", "square", "diamond", "triangle-up", "x", "star")
MARGIN_LIMIT = 100.0       # percent; the margin axis goes no further
PROFIT_REASONS = {
    "sign as tagged": "the 10-K tags a deduction as a positive amount, so the lines in the table "
                      "add up only when it is subtracted",
    "untagged costs": "costs kept above the segments (such as head office, amortisation or stock "
                      "pay) are not tagged as a segment line",
    "untagged income": "income kept above the segments is not tagged as a segment line",
    "no consolidated figure": "the 10-K tags no consolidated figure for this measure",
}
NO_PROFIT = ("None of the stored 10-Ks tags operating income, income before tax or net income for "
             "two or more business segments: the company reports one segment, tags no segment "
             "profit, or uses its own measure (such as adjusted EBITDA), which is not read.")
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


# ------------------------------------------------------------ segment profit
def drawn_segments(lines: list[dict], revenue_parts: list[dict]) -> list[dict]:
    """The segments whose margin is drawn: {"part", "name", "colour",
    "marker"}. At most MAX_DRAWN, the largest by revenue in the latest year
    they have a margin; a segment keeps the colour of its bars on the
    business segment axis, and one without bars takes a free colour."""
    last: dict[str, dict] = {}
    for q in lines:
        if q["margin"] is not None and (q["part"] not in last
                                        or q["fiscal_year"] >= last[q["part"]]["fiscal_year"]):
            last[q["part"]] = q
    shown = sorted(last.values(), key=lambda q: (-q["fiscal_year"], -q["revenue"], q["part"]))[:MAX_DRAWN]
    taken = {s["parts"][0]: s["colour"] for s in series(revenue_parts) if s["kind"] == "segment"}
    used = {taken[q["part"]] for q in shown if q["part"] in taken}
    free = iter([c for c in PALETTE if c not in used])
    return [{"part": q["part"], "name": q["label"], "marker": MARKERS[i],
             "colour": taken.get(q["part"]) or next(free)} for i, q in enumerate(shown)]


def _margin_hover(q: dict | None, year: int) -> list:
    if q is None:
        return [_period(year), NOT_AVAILABLE, "no profit line for the segment this year", ""]
    if q["margin"] is None:
        return [_period(year), NOT_AVAILABLE,
                f"{sg.MEASURE_LABELS[q['measure']]} {fmt(q['value'], 'usd')}, no revenue tagged "
                "for the segment in the same 10-K", source_text(q)]
    return [_period(year), fmt(q["margin"], "pct"),
            f"{sg.MEASURE_LABELS[q['measure']]} {fmt(q['value'], 'usd')} on revenue of "
            f"{fmt(q['revenue'], 'usd')}", source_text(q)]


def _pct(v: float | None) -> float | None:
    return None if v is None else v * 100


def _profit_layout(fig: go.Figure, t: dict, dark: bool, height: int) -> None:
    size = theme.px(t["text-xs"])
    fig.update_layout(template=theme.plotly_template(theme.figure_theme(dark), GROUND),
                      height=height, hovermode="closest", margin=dict(l=8, r=8, t=10, b=8),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font_size=size),
                      hoverlabel=dict(align="left", font_size=size))
    fig.update_xaxes(automargin=True, tickfont_size=size)
    fig.update_yaxes(automargin=True, tickfont_size=size)


def margin_figure(lines: list[dict], revenue_parts: list[dict], dark: bool = True) -> go.Figure:
    """Each drawn segment's margin by fiscal year, and the whole company's."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    years_ = sorted({q["fiscal_year"] for q in lines})
    periods = [_period(y) for y in years_]
    at = {(q["part"], q["fiscal_year"]): q for q in lines if q["kind"] == "segment"}
    whole = {q["fiscal_year"]: q for q in lines}
    fig = go.Figure()
    hover = ("<b>%{customdata[0]}</b> %{fullData.name} %{customdata[1]}<br>%{customdata[2]}"
             "<br>%{customdata[3]}<extra></extra>")
    for s in drawn_segments(lines, revenue_parts):
        got = [at.get((s["part"], y)) for y in years_]
        fig.add_trace(go.Scatter(
            x=periods, y=[_pct(q["margin"]) if q else None for q in got], name=s["name"],
            mode="lines+markers", line=dict(color=t[s["colour"]], width=2),
            marker=dict(color=t[s["colour"]], size=8, symbol=s["marker"],
                        line=dict(color=t["raised"], width=1)),
            customdata=[_margin_hover(q, y) for q, y in zip(got, years_)], hovertemplate=hover))
    fig.add_trace(go.Scatter(
        x=periods, y=[_pct(whole[y]["company_margin"]) for y in years_], name=COMPANY_TRACE,
        mode="lines", line=dict(color=t["text"], width=2, dash="dash"),
        customdata=[[_period(y), fmt(whole[y]["company_margin"], "pct"),
                     f"consolidated {sg.MEASURE_LABELS[whole[y]['measure']]} "
                     f"{fmt(whole[y]['consolidated'], 'usd')} over consolidated revenue",
                     "" if whole[y]["consolidated"] is None else
                     f"{whole[y]['consolidated_tag']}, 10-K {whole[y]['consolidated_accession']}"]
                    for y in years_], hovertemplate=hover))
    _profit_layout(fig, t, dark, MARGIN_HEIGHT)
    fig.update_xaxes(type="category", tickvals=periods, ticktext=[f"FY{p[-2:]}" for p in periods])
    fig.update_yaxes(ticksuffix="%", tickformat=",.0f", zeroline=True,
                     zerolinecolor=t["border-strong"])
    drawn = [v for tr in fig.data for v in tr.y if v is not None]
    if any(abs(v) > MARGIN_LIMIT for v in drawn):
        inside = [v for v in drawn if abs(v) <= MARGIN_LIMIT] + [0.0]
        low = -MARGIN_LIMIT if min(drawn) < -MARGIN_LIMIT else min(inside)
        high = MARGIN_LIMIT if max(drawn) > MARGIN_LIMIT else max(inside)
        fig.update_yaxes(range=[low - 5, high + 5])
    return fig


def mix_figure(lines: list[dict], dark: bool = True) -> go.Figure | None:
    """The latest year's segments: share of revenue beside share of profit,
    the largest share of revenue on top. None without both shares."""
    last = max((q["fiscal_year"] for q in lines), default=None)
    rows = [q for q in lines if q["fiscal_year"] == last and q["kind"] == "segment"]
    if not rows or any(q["share_of_profit"] is None or q["share_of_revenue"] is None for q in rows):
        return None
    rows.sort(key=lambda q: (q["share_of_revenue"], q["part"]))
    t = theme.theme_tokens(theme.figure_theme(dark))
    # Two lines at most for a long name, so the bars keep their room on a phone.
    names = [_wrap(q["label"]) for q in rows]
    fig = go.Figure()
    for key, name, colour, amount in (("share_of_profit", PROFIT_SHARE, "accent", "value"),
                                      ("share_of_revenue", REVENUE_SHARE, "chart-band", "revenue")):
        what = sg.MEASURE_LABELS[rows[0]["measure"]] if amount == "value" else "revenue"
        fig.add_trace(go.Bar(
            orientation="h", y=names, x=[_pct(q[key]) for q in rows], name=name,
            marker=dict(color=t[colour], line=dict(color=t["raised"], width=1)),
            customdata=[[_period(last), fmt(q[key], "pct"), f"{what} {fmt(q[amount], 'usd')}",
                         source_text(q) if amount == "value" else f"10-K {q['accession']}"]
                        for q in rows],
            hovertemplate="<b>%{customdata[0]}</b> " + name.lower() + " %{customdata[1]}<br>"
                          "%{customdata[2]}<br>%{customdata[3]}<extra></extra>"))
    _profit_layout(fig, t, dark, max(200, 90 + 42 * len(rows)))
    fig.update_layout(barmode="group", bargap=0.3, legend_traceorder="reversed")
    fig.update_xaxes(ticksuffix="%", tickformat=",.0f", zeroline=True,
                     zerolinecolor=t["border-strong"])
    return fig


def _wrap(label: str, width: int = 22) -> str:
    """A label over several lines for a bar's tick."""
    return "<br>".join(textwrap.wrap(label, width)) or label


def profit_summary(lines: list[dict], revenue_parts: list[dict]) -> str:
    """The latest year in words: the segments against the consolidated
    figure, the range of margins, and what the charts leave out."""
    if not lines:
        return NO_PROFIT
    last = lines[-1]["fiscal_year"]
    rows = [q for q in lines if q["fiscal_year"] == last]
    q = rows[0]
    name = sg.MEASURE_LABELS[q["measure"]]
    text = (f"FY{last}: the {name} of {q['segments']} business segments adds up to "
            f"{fmt(q['segments_sum'], 'usd')}")
    if q["reconciling_sum"]:
        text += (f"; with reconciling items of {fmt(q['reconciling_sum'], 'usd')} that makes "
                 f"{fmt(q['segments_sum'] + q['reconciling_sum'], 'usd')}")
    if q["consolidated"] is None:
        text += f". It is not reconciled: {PROFIT_REASONS['no consolidated figure']}."
    else:
        text += (f"; consolidated {name} is {fmt(q['consolidated'], 'usd')}, a gap of "
                 f"{fmt(q['gap'], 'usd')} ({fmt(q['gap_pct'], 'pct')}).")
        if q["reason"] and q["reason"] != "reconciling items":
            text += f" The segments alone are more than 0.5% away: {PROFIT_REASONS[q['reason']]}."
    ranked = sorted((r for r in rows if r["margin"] is not None), key=lambda r: r["margin"])
    if len(ranked) > 1:
        text += (f" Margins run from {fmt(ranked[0]['margin'], 'pct')} ({ranked[0]['label']}) to "
                 f"{fmt(ranked[-1]['margin'], 'pct')} ({ranked[-1]['label']}).")
    newest = max((p["fiscal_year"] for p in revenue_parts), default=last)
    if newest > last:
        text += f" No 10-K gives a split of profit after FY{last}."
    if len({r["measure"] for r in lines}) > 1:
        text += " The measure is not the same in every year; the hover names it."
    drawn = {s["part"] for s in drawn_segments(lines, revenue_parts)}
    off = sorted({r["label"] for r in lines if r["part"] in drawn and r["margin"] is not None
                  and abs(r["margin"]) * 100 > MARGIN_LIMIT})
    if off:
        text += (f" Off the margin chart in some years, beyond {MARGIN_LIMIT:.0f}% either way: "
                 f"{', '.join(off)}.")
    left = len({r["part"] for r in lines if r["margin"] is not None} - drawn)
    if left:
        text += (f" The margin chart draws the {len(drawn)} largest segments of the latest years; "
                 f"{left} smaller or earlier {'segment is' if left == 1 else 'segments are'} left out.")
    return text


def mix_note(lines: list[dict]) -> str:
    """Why the two shares are not drawn, when they are not."""
    if not lines:
        return ""
    q = lines[-1]
    if q["segments_sum"] <= 0:
        return "Shares of profit are not available: the segments add up to a loss."
    missing = [r["label"] for r in lines if r["fiscal_year"] == q["fiscal_year"]
               and r["kind"] == "segment" and r["revenue"] is None]
    return ("Shares are not compared: the 10-K's revenue split has no figure for "
            + ", ".join(missing) + ".") if missing else ""


def profit_table(lines: list[dict]) -> dbc.Table | html.P:
    """The latest year's segments, reconciling items and consolidated figure."""
    if not lines:
        return html.P("")
    last = lines[-1]["fiscal_year"]
    rows = [q for q in lines if q["fiscal_year"] == last]
    q0, right = rows[0], "text-end"
    name = sg.MEASURE_LABELS[q0["measure"]]

    def figure(q, key, kind="pct"):
        # A reconciling item has no revenue, margin or share of its own.
        return html.Td(fmt(q[key], kind) if q["kind"] == "segment" else "", className=right)
    body = [html.Tr([html.Th(q["label"], scope="row", className="fw-normal"),
                     html.Td(fmt(q["value"], "usd"), className=right),
                     figure(q, "revenue", "usd"), figure(q, "margin"),
                     figure(q, "share_of_revenue"), figure(q, "share_of_profit"),
                     html.Td("segment" if q["kind"] == "segment" else "reconciling"),
                     html.Td(source_text(q), className="small text-muted")]) for q in rows]
    if q0["gap"] is not None and abs(q0["gap"]) >= 0.5e6:
        body.append(html.Tr([html.Th("Not tagged (gap)", scope="row", className="fw-normal"),
                             html.Td(fmt(q0["gap"], "usd"), className=right),
                             *[html.Td("", className=right) for _ in range(4)], html.Td("gap"),
                             html.Td("consolidated less the lines above",
                                     className="small text-muted")]))
    body.append(html.Tr([html.Th(f"Consolidated {name}", scope="row"),
                         html.Td(fmt(q0["consolidated"], "usd"), className=right),
                         html.Td("", className=right),
                         html.Td(fmt(q0["company_margin"], "pct"), className=right),
                         html.Td("", className=right), html.Td("", className=right), html.Td(""),
                         html.Td(NOT_AVAILABLE if q0["consolidated"] is None else
                                 f"{q0['consolidated_tag']}, 10-K {q0['consolidated_accession']}",
                                 className="small text-muted")]))
    heads = [(f"FY{last}", None), (name.capitalize(), right), ("Revenue", right), ("Margin", right),
             (REVENUE_SHARE, right), (PROFIT_SHARE, right), ("Kind", None),
             ("XBRL tag and accession", None)]
    return dbc.Table([html.Thead(html.Tr([html.Th(h, scope="col", className=c) for h, c in heads])),
                      html.Tbody(body)], size="sm", className="mb-1 seg-table", responsive=True)


def profit_panel(con, ticker: str | None, dark: bool) -> tuple:
    """(margin figure, its box's style, shares figure, its box's style, the
    sentence, the note where the shares are missing, the table)."""
    hide = {"display": "none"}
    lines = sg.profit_lines(con, ticker) if ticker else []
    revenue_parts = sg.parts(con, ticker, "segment") if ticker else []
    has_margin = any(q["margin"] is not None for q in lines)
    mix = mix_figure(lines, dark)
    return (margin_figure(lines, revenue_parts, dark) if has_margin else empty_figure(dark),
            {} if has_margin else hide, mix or empty_figure(dark), {} if mix else hide,
            profit_summary(lines, revenue_parts) if ticker else "",
            mix_note(lines), profit_table(lines))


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
        dbc.CardHeader(["Revenue and profit by segment ", html.Span(
            "(what the company sells, where, and what it earns on it, from each 10-K's XBRL)",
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
            html.Div(className="seg-profit", children=[
                html.H3("Profit by business segment", className="h6 mt-3 mb-1"),
                html.P(id="segment-profit-summary", className="small mb-2"),
                dbc.Row([
                    dbc.Col(html.Div(id="segment-margin-box", children=[
                        html.Div("Segment margin: profit over the segment's own revenue",
                                 className="trend-title"),
                        graph_with_data(MARGIN_ID, GRAPH_CONFIG)]), lg=7),
                    dbc.Col([html.Div(id="segment-mix-box", children=[
                        html.Div("Share of revenue against share of profit, latest year",
                                 className="trend-title"),
                        graph_with_data(MIX_ID, GRAPH_CONFIG)]),
                        html.P(id="segment-mix-note", className="small text-muted mb-1")], lg=5),
                ], className="g-3"),
                html.P(["Both shares are of the business segments added up, before corporate costs "
                        "and eliminations. A segment whose share of profit is above its share of "
                        "revenue earns more than the average segment on each dollar; a loss "
                        "gives a negative share. The whole company's margin (dashed) is after "
                        "corporate costs, so it can lie below every segment's. Segment profit follows each company's own rules "
                        "for allocating shared costs, so margins compare within a company better "
                        "than between companies."], className="small text-muted mb-2 mt-1"),
                html.Div(id="segment-profit-table"),
            ]),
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

    @app.callback(Output(MARGIN_ID, "figure"), Output("segment-margin-box", "style"),
                  Output(MIX_ID, "figure"), Output("segment-mix-box", "style"),
                  Output("segment-profit-summary", "children"),
                  Output("segment-mix-note", "children"),
                  Output("segment-profit-table", "children"),
                  Input("ticker", "value"), Input("theme-light", "value"))
    def _profit(ticker, light):
        return profit_panel(db.cursor(), ticker, theme_name(light) == "dark")
