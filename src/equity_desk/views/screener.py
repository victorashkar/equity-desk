"""Screener tab: range filters, the results table and the callback's body."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dash_table, dcc, html

from .. import queries
from .. import percentiles as pct
from .. import screener as scr
from .common import empty_state, field_label, notes, view_head


UNIT_HINT = {"pct": "%", "x": "x", "score": "0-9", "z": "Z", "m": "M", "days": "days"}


def bound(name: str, box) -> html.Label:
    """A min or max box inside a <label> whose text only a screen reader
    reads, so each box is named for its metric and bound."""
    return html.Label([html.Span(name, className="visually-hidden"), box], className="d-block mb-0")


def screener_filters() -> html.Div:
    """One min/max pair per metric, grouped as growth, profitability, leverage,
    valuation and quality. Percent metrics are typed in percent (15 = 15%)."""
    groups: dict[str, list] = {}
    for m in scr.METRICS:
        groups.setdefault(m.group, []).append(dbc.Row([
            dbc.Col(html.Label(m.label, className="small"), width=5),
            dbc.Col(bound(f"{m.label}, minimum ({UNIT_HINT[m.kind]})", dcc.Input(
                id={"type": "scr-min", "metric": m.key}, type="number", debounce=True,
                placeholder="min", className="form-control form-control-sm")), width=3),
            dbc.Col(bound(f"{m.label}, maximum ({UNIT_HINT[m.kind]})", dcc.Input(
                id={"type": "scr-max", "metric": m.key}, type="number", debounce=True,
                placeholder="max", className="form-control form-control-sm")), width=3),
            dbc.Col(html.Span(UNIT_HINT[m.kind], className="small text-muted"), width=1),
        ], className="g-1 mb-1 align-items-center"))
    blocks = [html.Div([html.H6(g, className="mt-2 mb-1")] + rows) for g, rows in groups.items()]
    blocks.append(notes("What the quality and warranted metrics measure", [
        html.P(QUALITY_NOTE, id="scr-quality-note"), html.P(WARRANTED_NOTE, id="scr-warranted-note")]))
    return html.Div(blocks + [percentile_filter(),
        field_label("Missing values", "scr-exclude-missing"),
        dbc.Checklist(id="scr-exclude-missing", className="small mt-2",
                      options=[{"label": "Drop companies whose value is not available for a "
                                         "filtered metric", "value": "exclude"}], value=[]),
        html.P("Otherwise a missing value never fails a filter: the company stays in the list "
               "and the cell reads 'not available'.", className="small text-muted mt-1"),
        dbc.Button("Clear filters", id={"type": "scr-clear", "at": "panel"}, size="sm",
                   color="secondary", outline=True, n_clicks=0),
    ])


QUALITY_NOTE = ("Quality is the latest fiscal year only ('not available' on the TTM and the "
                "calendar year). The F-score filter is on the score; the column says how many of "
                "the nine signals it is out of. The Z-score is the original Z for manufacturers "
                "(distress below 1.81, safe above 2.99) or Z'' for other companies (below 1.10, "
                "above 2.60); banks, insurers and real estate have none. Accruals are net income "
                "less operating cash flow over average total assets. The cash conversion cycle "
                "(latest fiscal year, in days) is days sales outstanding plus days inventory "
                "outstanding minus days payables outstanding; below zero, suppliers are paid "
                "after customers pay. Shareholder yield (latest fiscal year) is dividends plus "
                "buybacks less cash from shares issued, over the market value of equity at the "
                "month end nearest the fiscal year end.")


WARRANTED_NOTE = ("'Less warranted' is the company's multiple minus the one a regression across the "
                  "non-finance companies gives its figures (EV/EBIT on ROIC and revenue growth, P/E "
                  "on revenue growth and payout), in turns: 2x means it trades two turns above. It "
                  "exists on the latest fiscal year and the TTM. A low R-squared, which the line "
                  "under the scatter prints, means the residual is mostly what the regression "
                  "cannot explain, not a mispricing.")


PERCENTILE_OPTIONS = [{"label": label, "value": key} for key, (label, _) in pct.LABELS.items()
                      if key != "free_cash_flow"]


def percentile_filter() -> html.Div:
    """A range on one ratio's percentile, within the company's SIC division or
    across all companies, typed 0 to 100 (0 = lowest value, 100 = highest)."""
    return html.Div([
        html.H6("Percentile in industry", className="mt-2 mb-1"),
        field_label("Ratio to rank", "scr-pct-ratio"),
        dcc.Dropdown(id="scr-pct-ratio", options=PERCENTILE_OPTIONS, value=None,
                     placeholder="ratio to rank", className="mb-1"),
        dbc.RadioItems(id="scr-pct-scope", value="division", inline=True, className="small",
                       options=[{"label": "within SIC division", "value": "division"},
                                {"label": "across all", "value": "all"}]),
        dbc.Row([
            dbc.Col(html.Label("Percentile", className="small"), width=5),
            dbc.Col(bound("Percentile, minimum (0 to 100)", dcc.Input(
                id="scr-pct-min", type="number", min=0, max=100, debounce=True,
                placeholder="min", className="form-control form-control-sm")), width=3),
            dbc.Col(bound("Percentile, maximum (0 to 100)", dcc.Input(
                id="scr-pct-max", type="number", min=0, max=100, debounce=True,
                placeholder="max", className="form-control form-control-sm")), width=3),
            dbc.Col(html.Span("0-100", className="small text-muted"), width=1),
        ], className="g-1 mb-1 align-items-center"),
        notes("How the percentile is ranked", [html.P("Where the ratio sits among the companies ranked on the same period: 0 is the "
               "lowest value, 100 the highest, whether high is good or not (a high debt to "
               "equity has a high percentile). A missing ratio, ROE or debt to equity on "
               "negative equity, ROIC on negative capital and a company alone in its division "
               "have no percentile.")]),
    ])


def period_label(key: str, calendar_year: int | None) -> str:
    """The radio label of a period: 'Calendar 2025' for the calendar year."""
    if key == "cal":
        return f"Calendar {calendar_year}" if calendar_year else "Calendar year (none stored)"
    return scr.PERIODS[key]


def period_choice(calendar_year: int | None = None) -> html.Div:
    """Latest fiscal year, trailing twelve months to each latest quarter end,
    or one calendar year for every company, its rule in the label's tooltip."""
    options = []
    for key in scr.PERIODS:
        label = period_label(key, calendar_year)
        if key == "cal":
            label = html.Span(label, title=queries.CALENDAR_RULE, id="scr-period-cal-label",
                              className="ed-help")
        options.append({"label": label, "value": key, "disabled": key == "cal" and not calendar_year})
    return html.Div([
        dbc.RadioItems(id="scr-period", value="fy", inline=True, className="small", options=options),
        dbc.Tooltip(queries.CALENDAR_RULE, target="scr-period-cal-label", placement="bottom"),
        notes("How the three periods differ", [html.P("Fiscal years end in different months, up to a year apart; the trailing twelve "
               "months add each company's latest four quarters (the fourth quarter derived as "
               "the year minus three 10-Qs). TTM growth compares with the TTM four quarters "
               "earlier, so it needs eight contiguous quarters and a positive figure a year "
               "earlier. A missing or non-contiguous quarter gives 'not available'; the 3-year "
               "CAGR has no TTM version, and operating and net income growth are TTM and "
               "calendar year only."),
        html.P(f"{period_label('cal', calendar_year)} puts every company on the same twelve "
               "months: its four contiguous fiscal quarters whose last one ends within 46 days "
               "of 31 December (the nearer one if two do), growth against the calendar year "
               "before. The Period column names the fiscal quarters used (CY2025 is calendar "
               "2025, and growth marked 'TTM, CY' exists on those two periods). Multiples and "
               "the percentile have no calendar version and read 'not available'.",
               id="scr-period-cal-note")]),
    ])


SCREENER_COLUMNS = (
    [{"name": "Ticker", "id": "ticker", "presentation": "markdown"},
     {"name": "Company", "id": "name"}, {"name": "Industry (SIC)", "id": "industry"},
     {"name": "Period", "id": "fiscal_year"}]
    + [{"name": m.label, "id": m.key} for m in scr.METRICS]
    + [{"name": "Percentile (chosen ratio)", "id": scr.PERCENTILE}])


def screener_table() -> dash_table.DataTable:
    """Results table. Sorting is done on the server (sort_action='custom') so
    the numbers, not their formatted text, are compared and 'not available'
    always goes last."""
    missing_style = [{"if": {"filter_query": f'{{{key}}} = "{queries.NOT_AVAILABLE}"',
                             "column_id": key},
                      "fontStyle": "italic", "color": "var(--ed-na)"}
                     for key in [*(m.key for m in scr.METRICS), scr.PERCENTILE]]
    return dash_table.DataTable(
        id="scr-table", columns=SCREENER_COLUMNS, data=[], sort_action="custom", sort_mode="single",
        sort_by=[], page_size=25, markdown_options={"link_target": "_self"},
        # Scrolls sideways on a narrow screen; style.css holds the ticker column.
        style_table={"overflowX": "auto"},
        # The design tokens (tokens.css), so the table follows the theme switch.
        style_header={"backgroundColor": "var(--ed-raised)", "color": "var(--ed-text)",
                      "fontWeight": "600", "whiteSpace": "normal", "height": "auto"},
        style_cell={"backgroundColor": "var(--ed-surface)", "color": "var(--ed-text)",
                    "border": "1px solid var(--ed-border)",
                    "fontSize": "var(--ed-text-sm)", "padding": "var(--ed-space-1) var(--ed-space-2)",
                    "textAlign": "right", "fontFamily": "var(--ed-font-sans)",
                    "fontVariantNumeric": "tabular-nums"},
        style_cell_conditional=[{"if": {"column_id": c}, "textAlign": "left"}
                                for c in ("ticker", "name", "industry")]
        + [{"if": {"column_id": "name"}, "maxWidth": "180px", "overflow": "hidden",
            "textOverflow": "ellipsis"},
           {"if": {"column_id": "industry"}, "maxWidth": "160px", "overflow": "hidden",
            "textOverflow": "ellipsis"}],
        style_data_conditional=missing_style,
    )


def screened_rows(con, mins: list, maxs: list, exclude: list | None, period: str | None = "fy",
                  pct_ratio: str | None = None, pct_scope: str | None = "division",
                  pct_min=None, pct_max=None) -> tuple[list[dict], list[dict], list]:
    """Every company, the companies that pass the filters as typed (raw values,
    unsorted) and the filters: what the results table and the scatter above
    it both show, so the two cannot disagree."""
    filters = [scr.Filter(m.key, scr.parse_bound(lo, m.kind), scr.parse_bound(hi, m.kind))
               for m, lo, hi in zip(scr.METRICS, mins, maxs)]
    if pct_ratio:
        filters.append(scr.Filter(scr.PERCENTILE, scr.parse_bound(pct_min, "pct"),
                                  scr.parse_bound(pct_max, "pct")))
    all_rows = scr.universe(con, period or "fy", pct_ratio or None, pct_scope or "division")
    return all_rows, scr.apply_filters(all_rows, filters, bool(exclude)), filters


def screener_result(con, mins: list, maxs: list, exclude: list | None,
                    sort_by: list | None, period: str | None = "fy",
                    pct_ratio: str | None = None, pct_scope: str | None = "division",
                    pct_min=None, pct_max=None) -> tuple[list[dict], str]:
    """Body of the screener callback: bounds as typed (in the order of
    scr.METRICS), the drop-missing checkbox, the table's sort_by, the
    period (latest fiscal year or trailing twelve months) and the percentile
    filter (a ratio, its scope and a 0 to 100 range; no ratio, no filter)."""
    period = period or "fy"
    key, desc = "ticker", False
    if sort_by:
        key, desc = sort_by[0]["column_id"], sort_by[0]["direction"] == "desc"
    all_rows, filtered, filters = screened_rows(con, mins, maxs, exclude, period, pct_ratio,
                                                pct_scope, pct_min, pct_max)
    rows = scr.sort_rows(filtered, key, desc)
    active = [f for f in filters if f.active]
    with_gap = sum(any(r.get(f.metric) is None for f in active) for r in rows)
    summary = f"{len(rows)} of {len(all_rows)} companies"
    if active:
        summary += (f" pass {len(active)} filter{'s' if len(active) > 1 else ''}; "
                    f"{with_gap} of them lack a value for a filtered metric")
    if pct_ratio:
        summary += (f"; percentile column: {pct.LABELS[pct_ratio][0].lower()} "
                    f"{pct.SCOPES[pct_scope or 'division']}")
    if period == "ttm":
        ends = sorted(r["ttm_end"] for r in all_rows if r.get("ttm_end"))
        summary += (f"; trailing twelve months to each company's latest quarter end "
                    f"({ends[0]} to {ends[-1]})" if ends else "")
    if period == "cal":
        year = next((r["calendar_year"] for r in all_rows if r.get("calendar_year")), None)
        have = sum(bool(r.get("calendar_contiguous")) for r in all_rows)
        summary += (f"; calendar {year}: {have} of {len(all_rows)} companies have its four "
                    "quarters (a quarter ending within 46 days of 31 December and the three "
                    "before it)" if year else "; no calendar year is stored")
        if pct_ratio:
            summary += "; the percentile ranks only the latest fiscal year and TTM, not available here"
    return scr.display_rows(rows), summary + ". Click a ticker for its Company view."


def filter_text(f: scr.Filter) -> str:
    """A filter in words: 'ROE at least 90.0%'."""
    if f.metric == scr.PERCENTILE:
        label, show = "Percentile", lambda v: f"{v * 100:.0f}"
    else:
        m = scr.BY_KEY[f.metric]
        label, show = m.label, lambda v: (queries.fmt(v, m.kind) if m.kind in ("pct", "x", "days")
                                          else f"{v:g}")
    parts = ([f"at least {show(f.low)}"] if f.low is not None else []) + (
        [f"at most {show(f.high)}"] if f.high is not None else [])
    return f"{label} {' and '.join(parts)}"


def screener_empty(con, mins: list, maxs: list, exclude: list | None, period: str | None = "fy",
                   pct_ratio: str | None = None, pct_scope: str | None = "division",
                   pct_min=None, pct_max=None) -> html.Div | None:
    """The empty state of a screen no company passes: how many each filter
    lets through alone, so the reader sees which one to widen. None while
    any company passes."""
    all_rows, passed, filters = screened_rows(con, mins, maxs, exclude, period, pct_ratio,
                                              pct_scope, pct_min, pct_max)
    if passed:
        return None
    alone = [f"{filter_text(f)} leaves {len(scr.apply_filters(all_rows, [f], bool(exclude)))}"
             for f in filters if f.active]
    dropped = " Companies without a value for a filtered metric are dropped." if exclude else ""
    return empty_state(
        "No company passes this screen",
        f"Each filter alone, over the {len(all_rows)} companies: {'; '.join(alone)}.{dropped}",
        "Widen the filter that leaves the fewest, or clear them all and start again.",
        dbc.Button("Clear all filters", id={"type": "scr-clear", "at": "empty"}, size="sm",
                   color="primary", n_clicks=0))


def price_note(cov: queries.Coverage) -> str:
    """What the three market columns need, and who lacks a price."""
    text = ("P/E needs a close and diluted EPS; EV/EBIT and free cash flow yield also need a "
            "cover-page share count (market cap), and a company that lacks one of these reads "
            "'not available'. A diluted EPS or share count filed before a later split is put on "
            "the close's split basis. " + cov.price_sentence())
    unpriced = cov.companies - len(cov.priced)
    if unpriced:
        text += (f" For the other {unpriced} {'company' if unpriced == 1 else 'companies'} "
                 "these three columns read 'not available'.")
    return text


def screener_view(cov: queries.Coverage, calendar_year: int | None = None) -> html.Div:
    """The Screener tab: filters on the left; on the right the scatter of the
    filtered companies above the results table."""
    from .scatter import scatter_card       # views.scatter imports this module
    head = view_head("Screener", f"Filter the {cov.companies} stored companies on growth, margins, "
                     "returns, leverage, valuation and quality.")
    return html.Div(id="screener-view", className="ed-view", children=[head, dbc.Row([
        dbc.Col(html.Div([html.H6("Period"), period_choice(calendar_year), html.H6("Filters"),
                          screener_filters()], className="ed-panel"), lg=3),
        dbc.Col([html.Div(id="scr-count", className="ed-count", role="status"),
                 # Filled only when nothing passes; the scatter and the table
                 # are hidden then (app._screen).
                 html.Div(id="scr-empty"),
                 html.Div(id="scr-found", children=[
                     scatter_card(),
                     screener_table(),
                     notes("Which companies have a price and a share count",
                           [html.P(price_note(cov), id="scr-price-note")])])],
                lg=9, className="ed-section"),
    ], className="ed-columns")])
