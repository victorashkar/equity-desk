"""The Funds tab: what is inside SPY and QQQ, from their N-PORT filings
(funds.py), the card with a company's weight in each fund on the Company view,
and the table of stocks also held through a listed fund on the Watchlist.

Every weight stands beside the report date it is of and the date the report was
filed. An average stands beside the share of net assets it covers, in the same
table cell, and reads 'not available' under half.
"""

from __future__ import annotations

import textwrap
from datetime import date

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

from .. import funds as fd
from ..nport import FUNDS
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, live_region, none_figure, pct
from .compare import transition

GROUND = "raised"                # the charts sit in cards
CONFIG = {"displaylogo": False}
LINE_HEIGHT, BAR_HEIGHT = 300, 320
# One colour and dash per fund, so the lines differ without colour too.
STYLE = {"SPY": ("series-1", "solid", "circle"), "QQQ": ("series-2", "dash", "diamond")}
NAMES = {"SPY": "SPY (S&P 500)", "QQQ": "QQQ (Nasdaq-100)"}
LABEL_CHARS = 20                 # a division's name wraps after this many
FUND_FIGURES = ("fund-divisions", "fund-top-ten", "fund-overlap")
SHARED = 10                      # companies in the overlap table

INTRO = ("Each fund lists every holding at the end of each fiscal quarter in Form N-PORT, filed with the "
         "SEC about two months later. A weight is the holding's value over the fund's net assets on the "
         "report date. It is not moved with prices since.")
PE_NOTE = ("The P/E is the covered weight divided by the sum of weight x earnings yield (net income over "
           "market value), so a company with a loss lowers the earnings instead of dropping out. The operating "
           "margin is the operating income bought over the revenue bought, by the same weights. Prices are "
           "the month's last close; net income, operating income and revenue are trailing twelve months or the "
           "latest fiscal year, as filed by then. The 100 companies were chosen in 2026 for being large, so "
           "in earlier years the covered part leans towards companies that went on to grow.")
OVERLAP_NOTE = ("For each company both funds hold, take the smaller of its two weights, and add them up. 0% means "
                "no company in common, 100% the same portfolio. Share classes are added up first.")


def _day(d) -> str:
    return str(d)[:10]


def _link(ticker: str | None, name: str):
    return dcc.Link(ticker, href=f"/?ticker={ticker}", title=name) if ticker else name


def _head(cells: list[str], text: tuple[str, ...] = ()) -> html.Thead:
    """Column heads, right-aligned over figures; the first and `text` are words."""
    return html.Thead(html.Tr([html.Th(c, scope="col", className="text-end" if i and c not in text else None)
                               for i, c in enumerate(cells)]))


def _table(head, rows, **kwargs) -> dbc.Table:
    return dbc.Table([head, html.Tbody(rows)], **{**FIN_TABLE, "hover": False, **kwargs})


def _scroll(table, label: str) -> html.Div:
    return html.Div(table, className="table-responsive ed-scroll-table", tabIndex="0", role="region",
                    **{"aria-label": label})


# ------------------------------------------------------------------ the sentences

def headline(p: fd.Page) -> str:
    m = p.month
    return (f"{p.fund} as known on {_day(m['month_end'])}: the report for {_day(m['report_date'])}, filed "
            f"{_day(m['filed'])}. Its ten largest companies are {pct(m['top_ten_weight'])} of net assets.")


def source_line(p: fd.Page) -> html.P:
    c = p.check
    return html.P([f"{c['lines']} holdings, {c['matched_companies']} of them stored companies with "
                   f"{pct(c['matched_weight'])} of net assets. Form N-PORT, accession ",
                   html.A(c["accession"], href=c["source_url"], target="_blank"), "."],
                  className="small text-muted mb-2", id="fund-source")


def overlap_sentence(p: fd.Page) -> str:
    o = p.overlap
    if o is None:
        return "Only one of the two funds had filed a report by this month, so there is no overlap to show."
    text = (f"{o['fund_b']} and {o['fund_a']} overlap by {pct(o['overlap'])}: {o['companies_in_both']} companies "
            f"are in both. ")
    return text + (f"Both reports are for {_day(o['report_date_a'])}." if o["same_report_date"] else
                   f"The reports are for different quarters: {o['fund_b']} {_day(o['report_date_b'])}, "
                   f"{o['fund_a']} {_day(o['report_date_a'])}.")


def check_sentence(c: dict) -> str:
    """How the report's own figures add up, or why there is nothing to compare."""
    text = (f"The holdings are worth ${c['holdings_total'] / 1e6:,.0f}m"
            + (f", and futures add ${c['futures_value'] / 1e6:,.0f}m" if c["futures_value"] else "")
            + f"; together they are {pct(c['weight_total'], 2)} of net assets of ${c['net_assets'] / 1e6:,.0f}m. ")
    if c["stated_total"] is None:
        return text + "This filing has no schedule of investments, so it states no total to compare with."
    text += f"The schedule of investments in the same filing states ${c['stated_total'] / 1e6:,.0f}m"
    if c["within_tolerance"]:
        return text + ", the same total."
    return text + (f", {c['difference'] * 100:+.2f}%: it lists the same holdings, but every line has "
                   f"{c['scale_median']:.4f} times the shares, as when it counts a day's creations or "
                   "redemptions that the XML does not. The weights are not affected.")


# ------------------------------------------------------------------ the tables

def top_table(p: fd.Page) -> html.Div:
    rows = []
    for r in p.top:
        rows.append(html.Tr([html.Th([f"{r['rank']}. ", _link(r["ticker"], r["name"])]
                                     + ([html.Span(f" {r['name']}", className="text-muted fw-normal")]
                                        if r["ticker"] else []), scope="row"),
                             html.Td(pct(r["weight"], 2), className="text-end"),
                             html.Td(f"${r['value_usd'] / 1e6:,.0f}m", className="text-end")]))
        for c in r["classes"]:
            label = f"Class {c['share_class']}" if c["share_class"] else c["title"]
            rows.append(html.Tr([html.Th(label, scope="row", className="fund-class"),
                                 html.Td(pct(c["weight"], 2), className="text-end text-muted"),
                                 html.Td(f"${c['value_usd'] / 1e6:,.0f}m", className="text-end text-muted")]))
    return html.Div(_table(_head(["Company", "Weight", "Value"]), rows, id="fund-top-table"))


def _average_cell(value: str | None, coverage: float, companies: int, reason: str | None, extra: str) -> html.Td:
    covers = f"covers {pct(coverage)} of net assets, {companies} companies{extra}"
    if value is None:
        return html.Td([html.Div(NOT_AVAILABLE, className="na-value"),
                        html.Div(f"{covers}; {reason}", className="text-muted fund-covers")],
                       className="text-end")
    return html.Td([html.Div(value, className="fw-semibold"),
                    html.Div(covers, className="text-muted fund-covers")], className="text-end")


def averages_table(p: fd.Page) -> dbc.Table:
    """P/E and operating margin of each fund, the coverage in the same cell."""
    def losses(m):
        n = m["loss_companies"]
        return f", {n} with a loss" if n else ""
    pe = [_average_cell(None if m["pe"] is None else f"{m['pe']:.1f}x", m["pe_coverage"], m["pe_companies"],
                        m["pe_reason"], losses(m)) for m in p.others]
    margin = [_average_cell(None if m["operating_margin"] is None else pct(m["operating_margin"]),
                            m["margin_coverage"], m["margin_companies"], m["margin_reason"], "")
              for m in p.others]
    dates = [html.Td([html.Div(_day(m["report_date"])), html.Div(f"filed {_day(m['filed'])}")], className="text-end")
             for m in p.others]
    return _table(_head(["Figure", *[m["fund"] for m in p.others]]),
                  [html.Tr([html.Th("P/E", scope="row"), *pe]),
                   html.Tr([html.Th("Operating margin", scope="row"), *margin]),
                   html.Tr([html.Th("Report", scope="row"), *dates])], id="fund-averages",
                  className="fin-table fund-averages mb-2")


def not_covered(p: fd.Page) -> html.Div:
    """What the two averages leave out, by reason."""
    unmatched = p.check["weight_total"] - p.check["matched_weight"]
    items = [html.Li(f"Both: {pct(unmatched)} of net assets, in companies that are not among the 100 and in "
                     "money market funds and futures.")]
    for key, label in (("earnings_reason", "P/E"), ("margin_reason", "Operating margin")):
        by: dict[str, list[dict]] = {}
        for r in p.not_covered:
            if r[key]:
                by.setdefault(r[key], []).append(r)
        for reason, rs in by.items():
            items.append(html.Li(f"{label}: {pct(sum(r['weight'] for r in rs))}, {reason}: "
                                 + ", ".join(r["ticker"] for r in rs) + "."))
    return html.Div([html.H3(f"Not covered in {p.fund}", className="h6"), html.Ul(items, className="mb-2")],
                    id="fund-not-covered")


def shared_table(p: fd.Page) -> dbc.Table | None:
    if p.overlap is None:
        return None
    a, b = p.overlap["fund_a"], p.overlap["fund_b"]
    rows = [html.Tr([html.Th(_link(r["ticker"], r["name"]), scope="row"),
                     html.Td(pct(r["weight_b"], 2), className="text-end"),
                     html.Td(pct(r["weight_a"], 2), className="text-end"),
                     html.Td(pct(r["smaller"], 2), className="text-end fw-semibold")]) for r in p.shared[:SHARED]]
    return _table(_head(["Largest shared companies", b, a, "Smaller"]), rows, id="fund-shared")


def checks_table(p: fd.Page) -> html.Div:
    """Every report filed by the month, its total against the stated one and
    the reason where they cannot be held together."""
    rows = [html.Tr([html.Th(_day(c["report_date"]), scope="row"),
                     html.Td(_day(c["filed"]), className="text-end"),
                     html.Td(f"${c['holdings_total'] / 1e6:,.0f}m", className="text-end"),
                     html.Td(NOT_AVAILABLE if c["stated_total"] is None else f"${c['stated_total'] / 1e6:,.0f}m",
                             className="text-end" + (" na-value" if c["stated_total"] is None else "")),
                     html.Td(NOT_AVAILABLE if c["difference"] is None else f"{c['difference'] * 100:+.2f}%",
                             className="text-end" + (" na-value" if c["difference"] is None else "")),
                     html.Td(c["exception_reason"] or "within 0.01%", className="fund-reason")])
            for c in p.checks]
    return _scroll(_table(_head(["Report", "Filed", "Holdings", "Stated total", "Difference", "Reason"], ("Reason",)), rows,
                          responsive=False, className="fin-table mb-0", id="fund-checks"),
                   f"{p.fund}, every report against its stated total")


# ------------------------------------------------------------------ the charts

def _layout(fig: go.Figure, name: str, height: int, reduced: bool) -> None:
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=height,
                      margin=dict(l=8, r=8, t=8, b=8), transition=transition(reduced),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
                      hoverlabel=dict(font_size=theme.px(theme.theme_tokens(name)["text-xs"])))
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)


def division_figure(p: fd.Page, dark: bool = True, reduced: bool = False) -> go.Figure:
    """One bar per SIC division of the stored companies, heaviest on top. What
    is no stored company is a bar too, in the 'not available' grey."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    parts = p.divisions[::-1]                 # Plotly draws the first bar at the bottom
    grey = (fd.OTHER_COMPANIES, fd.NO_COMPANY)
    fig = go.Figure(go.Bar(
        y=[d["name"] for d in parts], x=[d["weight"] * 100 for d in parts], base=[0] * len(parts),
        orientation="h", name=p.fund,
        marker_color=[t["na"] if d["name"] in grey else t[STYLE[p.fund][0]] for d in parts],
        customdata=[[f"{d['companies']} holdings" if d["name"] == fd.NO_COMPANY else
                     f"{d['companies']} compan{'y' if d['companies'] == 1 else 'ies'}"] for d in parts],
        text=[f"{d['weight'] * 100:.1f}%" for d in parts], textposition="outside", cliponaxis=False,
        hovertemplate="<b>%{y}</b><br>%{x:.2f}% of net assets, %{customdata[0]}<extra></extra>"))
    _layout(fig, name, BAR_HEIGHT, reduced)
    fig.update_layout(showlegend=False, hovermode="closest")
    # Room for the figure after the longest bar; a long division name takes two lines.
    fig.update_xaxes(title_text="% of net assets", range=[0, 130 * max(d["weight"] for d in parts)])
    fig.update_yaxes(tickvals=[d["name"] for d in parts],
                     ticktext=["<br>".join(textwrap.wrap(d["name"], LABEL_CHARS)) for d in parts])
    return fig


def top_ten_figure(p: fd.Page, dark: bool = True, reduced: bool = False) -> go.Figure:
    """The share of the ten largest companies in each report filed by then."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = go.Figure()
    for fund in FUNDS:
        rows = [r for r in p.history if r["fund"] == fund]
        colour, dash, symbol = STYLE[fund]
        fig.add_trace(go.Scatter(
            x=[_day(r["report_date"]) for r in rows], y=[r["top_ten_weight"] * 100 for r in rows],
            mode="lines+markers", name=NAMES[fund], line=dict(color=t[colour], dash=dash, width=2),
            marker=dict(symbol=symbol, size=6), customdata=[[_day(r["filed"])] for r in rows],
            hovertemplate=f"{fund} %{{y:.1f}}%, filed %{{customdata[0]}}<extra></extra>"))
    _layout(fig, name, LINE_HEIGHT, reduced)
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(title_text="Report date")
    fig.update_yaxes(title_text="% of net assets", rangemode="tozero")
    return fig


def overlap_figure(p: fd.Page, dark: bool = True, reduced: bool = False) -> go.Figure:
    if not p.overlaps:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = go.Figure(go.Scatter(
        x=[_day(max(r["report_date_a"], r["report_date_b"])) for r in p.overlaps],
        y=[r["overlap"] * 100 for r in p.overlaps], mode="lines+markers", name="Overlap",
        line=dict(color=t["accent"], width=2), marker=dict(size=6),
        customdata=[[str(r["companies_in_both"]), _day(max(r["filed_a"], r["filed_b"]))] for r in p.overlaps],
        hovertemplate="%{y:.1f}%, %{customdata[0]} companies in both, both filed by %{customdata[1]}"
                      "<extra></extra>"))
    _layout(fig, name, LINE_HEIGHT, reduced)
    fig.update_layout(showlegend=False, hovermode="x unified")
    fig.update_xaxes(title_text="Report date")
    fig.update_yaxes(title_text="Overlap (%)", rangemode="tozero")
    return fig


def fund_panel(con, fund: str, month: str | None, dark: bool = True, reduced: bool = False) -> tuple:
    """(the sentence read out, source and top table, averages and what they
    leave out, overlap sentence and table, the report checks, three figures)."""
    p = fd.page(con, fund, date.fromisoformat(month)) if month else None
    if p is None:
        empty = none_figure(dark, GROUND)
        return ("No N-PORT report is stored for this fund and month.", None, None, None, None,
                empty, empty, empty)
    return (headline(p), [source_line(p), top_table(p)], [averages_table(p), not_covered(p)],
            [html.P(overlap_sentence(p), id="fund-overlap-line"), shared_table(p)],
            [html.P(check_sentence(p.check), id="fund-check-line"), checks_table(p)],
            division_figure(p, dark, reduced), top_ten_figure(p, dark, reduced), overlap_figure(p, dark, reduced))


# ------------------------------------------------------------------ the tab

def _card(title: str, children: list) -> html.Section:
    return html.Section([html.H2(title, className="h5"), *children], className="card ed-card p-3")


def funds_view() -> html.Div:
    """The tab's fixed layout; register() fills it."""
    return html.Div(id="funds-view", className="ed-view", children=[
        dbc.Row([
            dbc.Col([field_label("Fund", "fund-select", visible=True),
                     dbc.RadioItems(id="fund-select", value="SPY", inline=True, className="small",
                                    options=[{"label": NAMES[f], "value": f} for f in FUNDS])],
                    md=6, lg=4, className="mb-2"),
            dbc.Col([field_label("As known at the end of", "fund-month", visible=True),
                     dcc.Dropdown(id="fund-month", options=[], value=None, clearable=False)],
                    md=6, lg=3, className="mb-2"),
        ]),
        live_region("fund-live"),
        html.P(INTRO, className="small text-muted"),
        html.Div(className="ed-cards", children=[
            html.Div([
                _card("Largest holdings", [html.Div(id="fund-top", className="small")]),
                _card("Share of the ten largest companies", [graph_with_data("fund-top-ten", CONFIG)]),
            ], className="fund-stack"),
            html.Div([
                _card("Weight by SIC division", [graph_with_data("fund-divisions", CONFIG)]),
                _card("P/E and operating margin of the covered companies",
                      [html.Div(id="fund-average", className="small"),
                       html.P(PE_NOTE, className="small text-muted mb-0")]),
            ], className="fund-stack"),
            html.Div(_card("Overlap of SPY and QQQ", [
                dbc.Row([dbc.Col(html.Div(id="fund-overlap-box", className="small"), xl=6),
                         dbc.Col(graph_with_data("fund-overlap", CONFIG), xl=6)]),
                html.P(OVERLAP_NOTE, className="small text-muted mb-0")]), className="ed-wide"),
            html.Div(_card("Does each report add up?", [html.Div(id="fund-check", className="small")]),
                     className="ed-wide"),
        ]),
    ])


# ------------------------------------------------------------------ the Company view's card

def company_card(con, ticker: str) -> dbc.Card:
    """The company's weight in each fund's newest report, with its dates."""
    reports, held = fd.latest_reports(con), fd.weights_of(con, [ticker])
    rows = []
    for f, r in reports.items():
        w = held.get((ticker, f))
        rows.append(html.Tr([
            html.Th(f, scope="row"),
            html.Td("not held" if w is None else pct(w["weight"], 2), className="text-end"),
            html.Td("" if w is None else f"#{w['rank']}", className="text-end"),
            html.Td([html.A(_day(r["report_date"]), href=r["source_url"], target="_blank",
                            title=f"Form N-PORT, accession {r['accession']}"),
                     f", filed {_day(r['filed'])}"], className="text-end")]))
    body = (_table(_head(["Fund", "Weight", "Rank", "Report"]), rows, id="fund-weights-table") if rows else
            html.P("No N-PORT report is stored.", className="small mb-0"))
    return dbc.Card([dbc.CardHeader("Weight in the stored funds"), dbc.CardBody(body)], className="mt-2")


# ------------------------------------------------------------------ the Watchlist's table

def through_funds(con, symbols: list[str], company_names: dict[str, str]):
    """How much of each listed stock is also held through a listed fund: its
    weight in the fund, dollars per $100 of it. Empty without both a stock and
    a fund on the list."""
    listed = [s for s in symbols if s in FUNDS]
    stocks = [s for s in symbols if s in company_names]
    if not listed or not stocks:
        return None
    reports = fd.latest_reports(con)
    listed = [f for f in listed if f in reports]
    held = fd.weights_of(con, stocks, listed)
    rows = []
    for s in stocks:
        cells = [held.get((s, f)) for f in listed]
        rows.append(html.Tr([html.Th(_link(s, company_names[s]), scope="row")] + [
            html.Td("not held" if c is None else f"${c['weight'] * 100:,.2f}", className="text-end")
            for c in cells]))
    dates = "; ".join(f"{f} report {_day(reports[f]['report_date'])}, filed {_day(reports[f]['filed'])}"
                      for f in listed)
    return html.Section([
        html.H2("Also held through a listed fund", className="h6 mt-3"),
        _table(_head(["Stock", *[f"In $100 of {f}" for f in listed]]), rows, id="wl-through-table"),
        html.P(f"The stock's weight in the fund on the report date, in dollars per $100 of the fund. {dates}.",
               className="small text-muted")])


# ------------------------------------------------------------------ callbacks

def register(app, db, store, company_names: dict[str, str]) -> None:
    from dash import Input, Output, State

    from .theme import theme_name

    @app.callback(Output("fund-month", "options"), Output("fund-month", "value"),
                  Input("fund-select", "value"), State("fund-month", "value"))
    def _months(fund, chosen):
        days = [_day(d) for d in fd.months(db.cursor(), fund)]
        # The month stays when the other fund has it too; else the newest.
        return days, chosen if chosen in days else days[0] if days else None

    @app.callback(Output("fund-live", "children"), Output("fund-top", "children"),
                  Output("fund-average", "children"), Output("fund-overlap-box", "children"),
                  Output("fund-check", "children"), Output("fund-divisions", "figure"),
                  Output("fund-top-ten", "figure"), Output("fund-overlap", "figure"),
                  Input("fund-select", "value"), Input("fund-month", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _fund(fund, month, light, reduced):
        return fund_panel(db.cursor(), fund, month, theme_name(light) == "dark", bool(reduced))

    @app.callback(Output("fund-weights", "children"), Input("ticker", "value"))
    def _company(ticker):
        return company_card(db.cursor(), ticker)

    @app.callback(Output("wl-through", "children"), Input("wl-select", "value"), Input("wl-version", "data"))
    def _watchlist(selected, _version):
        symbols = store.symbols(selected) if selected in store.names() else []
        return through_funds(db.cursor(), symbols, company_names)
