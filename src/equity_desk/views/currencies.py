"""The Currencies tab (currencies.py): where each G10 currency stands on rates,
carry, growth, inflation and trend, and how the five add up to its score.

- a heat map of the nine currencies by factor, the chosen one outlined;
- the scores ranked, each bar split into its factors' parts;
- the chosen currency month by month, in the same parts;
- its working: value, average, standard deviation, z-score, points and part of
  the score per factor, then every published figure behind them with its
  series and the day it became known, and CFTC positioning as context;
- 'Test this score' (views/currency_backtest.py): the ranking on past rates.

/?currency=JPY opens the tab on the yen; the Company view's table of revenue by
country links here (currency_link).
"""

from __future__ import annotations

from datetime import date
from urllib.parse import parse_qs

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import currencies as cu
from .. import macro
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, none_figure
from .compare import GRAPH_CONFIG, transition
from .currency_backtest import score_test_section
from .terminal import cell_ink

GROUND = "raised"
HEAT, RANK, HISTORY = "cur-heat", "cur-rank", "cur-history"
COLOURS = {"rates": "chart-alloc-1", "carry": "chart-alloc-2", "growth": "chart-alloc-3",
           "inflation": "chart-alloc-4", "trend": "chart-alloc-5"}
DEFAULT_CURRENCY = "JPY"
CONCEPTS = {"yield_10y": "10-year government yield", "rate_3m": "3-month interest rate",
            "gdp_growth": "real GDP growth on the quarter before",
            "inflation": "consumer price inflation over 12 months", "fx": "US dollars per unit"}

NOTICE = ("This tab describes published data. It is not a forecast and not advice: a score says how a "
          "country's figures compared with the other countries' on that day, not where its currency "
          "goes next.")
READING = ("A score places a currency among the nine, not against the dollar: the US figure is taken "
           "off every country alike, so most of it drops out when they are compared. Look at the parts "
           "before the total: two that pull in opposite directions can leave a score near zero.")


def currency_link(code: str) -> dcc.Link | None:
    """A link to the currency's row on this tab; None for one it does not hold."""
    if code not in cu.CODES:
        return None
    return dcc.Link(f"{code} in Currencies", href=f"/?currency={code}", className="text-nowrap",
                    title=f"{cu.NAMES[code]}: rates, growth and inflation against the US")


def currency_from_search(search: str | None) -> str | None:
    """The currency an address names (/?currency=JPY), if the tab holds it."""
    code = parse_qs((search or "").lstrip("?")).get("currency", [""])[0].upper()
    return code if code in cu.CODES else None


def signed(v: float | None, digits: int = 2) -> str:
    return NOT_AVAILABLE if v is None else f"{v:+.{digits}f}"


def long_day(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%B %Y}"


def month_name(day: str) -> str:
    return f"{date.fromisoformat(day):%B %Y}"


def factor_value(r: dict) -> str:
    """'-0.59 points' or '-1.84%'."""
    return f"{signed(r['value'])}{'%' if r['unit'] == '%' else ' points'}"


# ------------------------------------------------------------------ the month's charts
def _layout(fig: go.Figure, dark: bool, height: int, reduced: bool) -> dict:
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=height,
                      margin=dict(l=8, r=8, t=8, b=8), transition=transition(reduced),
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])))
    return t


def _hover(r: dict, label: str) -> str:
    head = f"<b>{cu.NAMES[r['currency']]}, {label}</b><br>"
    if r["points"] is None:
        return head + f"{NOT_AVAILABLE}: {r['reason']}"
    return (head + f"{factor_value(r)}<br>average of {r['n']} currencies {signed(r['mean'])}, "
            f"standard deviation {r['sd']:.2f}<br>z-score {signed(r['z'])}, points {signed(r['points'])}")


def heat_figure(rows: list[dict], parts: dict, facts: list[dict], cap: float, chosen: str | None,
                dark: bool = True, reduced: bool = False) -> go.Figure:
    """Points by currency (in the order of the scores) and factor."""
    stops = theme.diverging(theme.figure_theme(dark))
    codes, labels = [r["currency"] for r in rows], [f["label"] for f in facts]
    cells = [[parts[c, f["factor"]] for f in facts] for c in codes]
    fig = go.Figure(go.Heatmap(
        x=labels, y=codes, z=[[r["points"] for r in row] for row in cells], zmin=-cap, zmax=cap,
        colorscale=stops, xgap=2, ygap=2, name="Points", showscale=False,
        customdata=[[_hover(r, f["label"]) for r, f in zip(row, facts)] for row in cells],
        hovertemplate="%{customdata}<extra></extra>"))
    t = _layout(fig, dark, 90 + 38 * len(codes), reduced)
    size = theme.px(t["text-xs"])
    for c, row in zip(codes, cells):
        for label, r in zip(labels, row):
            v = r["points"]
            ink = t["na"] if v is None else cell_ink(stops, (v + cap) / (2 * cap))
            fig.add_annotation(x=label, y=c, text="n/a" if v is None else signed(v), showarrow=False,
                               font=dict(size=size, color=ink))
    if chosen in codes:
        i = codes.index(chosen)
        fig.add_shape(type="rect", xref="paper", x0=0, x1=1, y0=i - 0.5, y1=i + 0.5,
                      line=dict(color=t["accent"], width=2))
    fig.update_xaxes(type="category", side="top", showgrid=False, fixedrange=True, automargin=True,
                     title=dict(text="Factor", standoff=4))
    fig.update_yaxes(type="category", autorange="reversed", showgrid=False, fixedrange=True,
                     automargin=True, title=dict(text="Currency"))
    return fig


def rank_figure(rows: list[dict], parts: dict, facts: list[dict], dark: bool = True,
                reduced: bool = False) -> go.Figure:
    """One bar per scored currency, highest first, split into the factors'
    parts: those for it to the right of zero, those against it to the left."""
    shown = [r for r in rows if r["score"] is not None]
    if not shown:
        return none_figure(dark, GROUND)
    fig = go.Figure()
    t = _layout(fig, dark, 110 + 38 * len(shown), reduced)
    codes = [r["currency"] for r in shown]
    for f in facts:
        cells = [parts[c, f["factor"]] for c in codes]
        fig.add_trace(go.Bar(
            orientation="h", y=codes, x=[r["contribution"] for r in cells], name=f["label"],
            marker=dict(color=t[COLOURS[f["factor"]]], line=dict(color=t[GROUND], width=1)),
            customdata=[[_hover(r, f["label"])] for r in cells],
            hovertemplate="%{customdata[0]}<br>part of the score %{x:+.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(
        y=codes, x=[r["score"] for r in shown], name="Score", mode="markers",
        marker=dict(symbol="diamond", size=10, color=t["text"], line=dict(color=t[GROUND], width=2)),
        customdata=[[f"{r['factors']} of 5 factors"] for r in shown],
        hovertemplate="<b>%{y}</b> score %{x:+.3f}<br>%{customdata[0]}<extra></extra>"))
    fig.update_layout(barmode="relative", bargap=0.35, hovermode="closest",
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_xaxes(title=dict(text="Part of the score"), zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True)
    fig.update_yaxes(type="category", autorange="reversed", automargin=True, showgrid=False,
                     tickmode="array", tickvals=codes,
                     ticktext=[f"{r['currency']} {signed(r['score'])}" for r in shown])
    return fig


def missing_sentences(rows: list[dict], parts: dict, facts: list[dict]) -> list[str]:
    """Every empty cell of the heat map, then every currency without a score.
    A factor no currency has is said once."""
    out = []
    for f in facts:
        gone = [parts[r["currency"], f["factor"]] for r in rows
                if parts[r["currency"], f["factor"]]["points"] is None]
        reasons = {g["reason"] for g in gone}
        if len(gone) == len(rows) and len(reasons) == 1:
            out.append(f"Every currency, {f['label'].lower()}: {NOT_AVAILABLE}, {reasons.pop()}.")
        else:
            out += [f"{cu.NAMES[g['currency']]}, {f['label'].lower()}: {NOT_AVAILABLE}, {g['reason']}."
                    for g in gone]
    return out + [f"{cu.NAMES[r['currency']]} has no score: {r['reason']}. Missing: {r['missing']}."
                  for r in rows if r["score"] is None]


# ------------------------------------------------------------------ the chosen currency
def history_figure(rows: list[dict], facts: list[dict], dark: bool = True,
                   reduced: bool = False) -> go.Figure:
    """The score month by month over the parts it is made of."""
    fig = go.Figure()
    t = _layout(fig, dark, 380, reduced)
    xs = [r["month_end"] for r in rows]
    for f in facts:
        fig.add_trace(go.Bar(
            x=xs, y=[r["parts"][f["factor"]] for r in rows], name=f["label"],
            marker=dict(color=t[COLOURS[f["factor"]]], line=dict(width=0)),
            hovertemplate=f"{f['label']} %{{y:+.2f}}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=xs, y=[r["score"] for r in rows], name="Score", mode="lines+markers", connectgaps=False,
        line=dict(color=t["text"], width=2), marker=dict(size=3), hovertemplate="<b>Score %{y:+.2f}</b><extra></extra>"))
    fig.update_layout(barmode="relative", bargap=0.1, hovermode="x unified",
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_xaxes(type="date", hoverformat="%B %Y", automargin=True)
    fig.update_yaxes(title=dict(text="Part of the score"), zeroline=True,
                     zerolinecolor=t["border-strong"], automargin=True)
    return fig


def history_sentence(rows: list[dict], code: str) -> str:
    got = [r for r in rows if r["score"] is not None]
    if not got:
        return f"{cu.NAMES[code]}: no month has a score."
    low, high = min(got, key=lambda r: r["score"]), max(got, key=lambda r: r["score"])
    text = (f"{cu.NAMES[code]}: a score in {len(got)} of {len(rows)} months, from {signed(low['score'])} "
            f"({month_name(low['month_end'])}) to {signed(high['score'])} ({month_name(high['month_end'])}).")
    if len(got) < len(rows):
        text += " A gap is a month with too few factors."
    return text


def headline(row: dict, parts: dict, facts: list[dict]) -> str:
    """The chosen currency in words: its score, rank, and what pulls each way."""
    code = row["currency"]
    start = f"{cu.NAMES[code]} ({code}) on {long_day(row['month_end'])}: "
    if row["score"] is None:
        return start + f"no score, {row['reason']}. Missing: {row['missing']}."
    got = [(f["label"].lower(), parts[code, f["factor"]]["contribution"]) for f in facts
           if parts[code, f["factor"]]["contribution"] is not None]
    text = (start + f"score {signed(row['score'])}, number {row['score_rank']} of {row['out_of']}, from "
            f"{row['factors']} of {len(facts)} factors.")
    for word, side in (("For it", [p for p in got if p[1] > 0]), ("Against it", [p for p in got if p[1] < 0])):
        if side:
            side.sort(key=lambda p: -abs(p[1]))
            text += (f" {word}: " + ", ".join(f"{n} {signed(v)}" for n, v in side)
                     + f", together {signed(sum(v for _, v in side))}.")
    if row["missing"]:
        text += f" Missing: {row['missing']}."
    return text


def working_table(row: dict, parts: dict, facts: list[dict]) -> dbc.Table:
    """Value to points to part of the score, one line per factor."""
    right, body = "text-end", []
    for f in facts:
        r = parts[row["currency"], f["factor"]]
        head = html.Th(f["label"], scope="row", title=f["measure"])
        if r["points"] is None:
            body.append(html.Tr([head, html.Td(f"{NOT_AVAILABLE}: {r['reason']}", colSpan=8,
                                               className="na-value text-wrap")]))
            continue
        part = r["contribution"]
        body.append(html.Tr([head, *[html.Td(x, className=right) for x in (
            factor_value(r), signed(r["mean"]), f"{r['sd']:.2f}", str(r["n"]), signed(r["z"]),
            "+" if r["sign"] > 0 else "-", signed(r["points"]) + (" (capped)" if r["capped"] else ""))],
            html.Td(signed(part, 3), className=right + (" na-value" if part is None else ""))]))
    none = " na-value" if row["score"] is None else ""
    body.append(html.Tr([html.Th("Score", scope="row"), *[html.Td("") for _ in range(7)],
                         html.Td(signed(row["score"], 3), className=f"{right} fw-semibold{none}")]))
    heads = ["Factor", "Value", "Average", "Standard deviation", "Currencies", "z-score", "Sign",
             "Points", "Part of the score"]
    return dbc.Table([html.Thead(html.Tr([html.Th(h, scope="col", className=right if i else None)
                                          for i, h in enumerate(heads)])), html.Tbody(body)],
                     **FIN_TABLE, id="cur-working-table")


def period_text(r: dict) -> str:
    if r["period_end"] is None:
        return "none"
    if r["concept"] == "fx":
        return month_name(r["period_end"]) if r["value"] is None else long_day(r["period_end"])
    quarter = r["concept"] == "gdp_growth" or r["frequency"] == "Q"
    return ("quarter to " if quarter else "") + month_name(r["period_end"])


def input_value(r: dict) -> str:
    if r["value"] is None:
        return NOT_AVAILABLE
    return f"{r['value']:.5g}" if r["concept"] == "fx" else f"{r['value']:.2f}%"


def series_cell(r: dict):
    if r["provider"] == "FRED":
        return ["FRED ", html.A(r["series_id"], href=f"https://fred.stlouisfed.org/series/{r['series_id']}",
                                target="_blank", rel="noopener")]
    return f"{r['provider']} {r['series_id']}"


def inputs_table(rows: list[dict], facts: list[dict]) -> dbc.Table:
    """Every published figure behind the factors."""
    label, body = {f["factor"]: f["label"] for f in facts}, []
    for r in rows:
        cells = [html.Th(f"{label[r['factor']]}: {macro.CURRENCIES[r['area']]}, {CONCEPTS[r['concept']]}",
                         scope="row", className="fw-normal text-wrap"),
                 html.Td(period_text(r)),
                 html.Td(input_value(r), className="text-end" + (" na-value" if r["value"] is None else ""))]
        if r["value"] is None:
            cells.append(html.Td(r["reason"], colSpan=2, className="na-value text-wrap"))
        else:
            how = " (by the stated lag)" if r["known_basis"] == "publication lag" else ""
            cells += [html.Td(f"{long_day(r['known_on'])}{how}"), html.Td(series_cell(r))]
        body.append(html.Tr(cells))
    heads = ["Input", "Period", "Figure", "Known since", "Series"]
    return dbc.Table([html.Thead(html.Tr([html.Th(h, scope="col", className="text-end" if h == "Figure" else None)
                                          for h in heads])), html.Tbody(body)],
                     **FIN_TABLE, id="cur-inputs-table")


def positions_sentence(con, code: str, month_end: str) -> str:
    """The CFTC's figures in words; context, never part of the score."""
    p, why = cu.positions(con, code, month_end)
    start = "Futures positioning (CFTC), beside the score and not part of it: "
    if p is None:
        return start + f"{NOT_AVAILABLE}, {why}."
    groups = [f"{who} net {p[f'{k}_share'] * 100:+.1f}% of open interest, z-score {signed(p[f'{k}_z'])}"
              for k, who in (("lev", "leveraged funds"), ("asset_mgr", "asset managers"))]
    return (start + "; ".join(groups) + f". Positions of {long_day(p['report_date'])}, published "
            f"{long_day(p['known_date'])}, against the three years before"
            + (f" ({p['reason']})" if p["reason"] else "") + ".")


def detail(con, code: str, month_end: str) -> list:
    """The panel: the working, the raw inputs and the positioning."""
    facts, parts = cu.factors(con), cu.parts(con, month_end)
    row = next(r for r in cu.scores(con, month_end) if r["currency"] == code)
    return [html.P(headline(row, parts, facts), id="cur-headline", className="mb-2"),
            html.H3("From each factor to the score", className="h6 mt-3"),
            working_table(row, parts, facts),
            html.P("z-score = (value - average) / standard deviation. Points = z-score x sign, held at the "
                   "limit. Part of the score = points / number of factors.", className="text-muted mb-2"),
            html.H3("The published figures behind them", className="h6 mt-3"),
            inputs_table(cu.inputs(con, code, month_end), facts),
            html.P(positions_sentence(con, code, month_end), id="cur-positions", className="mb-0 mt-3")]


# ------------------------------------------------------------------ callbacks' parts
def month_panel(con, month_end: str | None, chosen: str | None, dark: bool = True,
                reduced: bool = False) -> tuple:
    """(heat map, ranking, the sentences on what is missing)."""
    if month_end is None:
        empty = none_figure(dark, GROUND)
        return empty, empty, [html.P("No macro series is stored, so no currency has a score.")]
    facts, rows, parts = cu.factors(con), cu.scores(con, month_end), cu.parts(con, month_end)
    return (heat_figure(rows, parts, facts, cu.rules(con)["cap"], chosen, dark, reduced),
            rank_figure(rows, parts, facts, dark, reduced),
            [html.P(s, className="mb-1") for s in missing_sentences(rows, parts, facts)])


def currency_panel(con, month_end: str | None, code: str | None, dark: bool = True,
                   reduced: bool = False) -> tuple:
    """(history chart, its sentence, the detail panel)."""
    if month_end is None or code not in cu.CODES:
        return none_figure(dark, GROUND), "", []
    rows = cu.history(con, code)
    return (history_figure(rows, cu.factors(con), dark, reduced), history_sentence(rows, code),
            detail(con, code, month_end))


# ------------------------------------------------------------------ layout
def method(con) -> list:
    """The factors, their signs and the limits, from the written tables."""
    rule = cu.rules(con)
    return [html.Ul([html.Li([html.B(f"{f['label']} ({'+' if f['sign'] > 0 else '-'}): "),
                              f"{f['measure']}. {f['sign_reason']}"]) for f in cu.factors(con)],
                    className="mb-2 ps-3"),
            html.P(f"Every factor has the same weight, set before any return was looked at. Points stop at "
                   f"{rule['cap']:g} either way. A factor is compared only when at least "
                   f"{rule['min_currencies']:g} currencies have it, and a score needs at least "
                   f"{rule['min_factors']:g} factors. Nothing missing is counted as zero.", className="mb-2"),
            html.P(f"Sources: national statistics and the OECD via FRED, the OECD data API, and the Federal "
                   f"Reserve's H.10 exchange rates. {macro.FRED_NOTICE}", className="text-muted mb-0")]


def _card(title: str, children: list, card_id: str) -> html.Section:
    return html.Section([html.H2(title, className="h5", id=f"{card_id}-title"), *children], id=card_id,
                        className="card ed-card p-3 h-100", **{"aria-labelledby": f"{card_id}-title"})


def currencies_view(con) -> html.Div:
    months = cu.months(con)
    small = "small text-muted mb-2"
    return html.Div(id="currencies-view", className="ed-view", children=[
        html.P(NOTICE, id="cur-notice", className="fw-semibold mb-2"),
        html.P(READING, className=small),
        dbc.Row(className="g-3 mb-3", children=[
            dbc.Col([field_label("Month end", "cur-month", visible=True),
                     dcc.Dropdown(id="cur-month", clearable=False, value=months[0] if months else None,
                                  options=[{"label": month_name(m), "value": m} for m in months])],
                    xs=6, md=3),
            dbc.Col([field_label("Currency", "cur-currency", visible=True),
                     dcc.Dropdown(id="cur-currency", clearable=False, searchable=False, value=DEFAULT_CURRENCY,
                                  options=[{"label": f"{cu.NAMES[c]} ({c})", "value": c} for c in cu.CODES])],
                    xs=6, md=4)]),
        dbc.Row(className="g-3", children=[
            dbc.Col(_card("Each factor, against the other currencies", [
                html.P("Points per factor: blue counts for the currency, red against it, grey is the "
                       "average of the nine. The chosen currency is outlined.", className=small),
                graph_with_data(HEAT, {"displayModeBar": False})], "cur-heat-card"), lg=6, className="ed-section"),
            dbc.Col(_card("The scores, and what each is made of", [
                html.P("Each bar is split into the five factors' parts; the diamond, and the number beside "
                       "the code, is their sum.", className=small),
                graph_with_data(RANK, GRAPH_CONFIG)], "cur-rank-card"), lg=6, className="ed-section")]),
        html.Div(id="cur-missing", className="small my-3"),
        _card("The chosen currency, month by month", [
            html.P(id="cur-history-note", className="small mb-2"),
            graph_with_data(HISTORY, GRAPH_CONFIG)], "cur-history-card"),
        html.Div(className="mt-3", children=_card("The working", [
            html.Div(id="cur-detail", className="small")], "cur-detail-card")),
        html.Div(className="mt-3", children=_card("How the score is made", [
            html.Div(method(con), id="cur-method", className="small")], "cur-method-card")),
        score_test_section(con)])


def register(app, db) -> None:
    from dash import Input, Output, no_update

    from .theme import theme_name

    @app.callback(Output("cur-currency", "value"), Input("url", "search"))
    def _from_link(search):
        return currency_from_search(search) or no_update

    @app.callback(Output(HEAT, "figure"), Output(RANK, "figure"), Output("cur-missing", "children"),
                  Input("cur-month", "value"), Input("cur-currency", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _month(month, code, light, reduced):
        return month_panel(db.cursor(), month, code, theme_name(light) == "dark", bool(reduced))

    @app.callback(Output(HISTORY, "figure"), Output("cur-history-note", "children"),
                  Output("cur-detail", "children"),
                  Input("cur-month", "value"), Input("cur-currency", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _currency(month, code, light, reduced):
        return currency_panel(db.cursor(), month, code, theme_name(light) == "dark", bool(reduced))
