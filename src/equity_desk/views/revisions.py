"""Revision history (mart.revisions): the marker on a revised statement figure,
the panel it opens (a step chart of the value over filing dates and every
10-K that reported it) and the Revisions tab, which lists the largest
changes across all companies, stock-split effects apart from other revisions."""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dash_table, dcc, html

from .. import queries
from ..queries import NOT_AVAILABLE, REVISION_KINDS, UNIT_KIND, fmt
from . import theme
from .common import FIN_TABLE, view_head

REVISION_HINT = ("A marked figure was changed by a later 10-K: 'split' for a stock split, "
                 "'rev' for any other revision. Press the marker for its history.")


def _ratio_text(r: float) -> str:
    """4.0 -> '4-for-1'; 0.125 -> '1-for-8' (a reverse split)."""
    if r >= 1:
        return f"{r:g}-for-1"
    return f"1-for-{1 / r:g}"


def change_text(row: dict) -> str:
    """The change from first to latest value, in the line's unit, and in percent."""
    kind = UNIT_KIND[row["unit"]]
    amount = row["change_amount"]
    sign = "+" if amount > 0 else ""
    shown = fmt(amount, kind)
    if kind in ("usd_per_share", "shares") and amount < 0:
        shown = "-" + fmt(-amount, kind)
    pct = NOT_AVAILABLE if row["change_pct"] is None else f"{row['change_pct'] * 100:+.1f}%"
    return f"{sign}{shown} ({pct})"


def revision_reason(row: dict) -> str:
    """One sentence: what changed, between which filings, and what kind of change it is."""
    kind = UNIT_KIND[row["unit"]]
    text = (f"First filed as {fmt(row['first_value'], kind)} on {row['first_filed']} "
            f"({row['first_accession']}); the latest of {row['filings']} 10-K"
            f"{'s' if row['filings'] != 1 else ''} to report it ({row['latest_filed']}, "
            f"{row['latest_accession']}) has {fmt(row['latest_value'], kind)}: "
            f"{change_text(row)}.")
    if row["revision_kind"] == "stock_split":
        text += (f" Stock-split effect: {_ratio_text(row['split_ratio'])}, found by "
                 f"{row['split_basis']}.")
    else:
        text += " Not a split ratio: a restatement, reclassification or corrected figure."
    return text


def revision_marker(row: dict) -> html.Button:
    """The small marker next to a revised figure in the statement table."""
    split = row["revision_kind"] == "stock_split"
    return html.Button(
        "split" if split else "rev",
        id={"type": "revision", "concept": row["concept"], "year": row["fiscal_year"]},
        n_clicks=0, className="rev-marker" + (" rev-split" if split else ""),
        title=revision_reason(row) + " Press for every filing.")


def revision_figure(row: dict, filings: list[dict], dark: bool = True) -> go.Figure:
    """The value each 10-K printed, as a step that holds until the next filing
    changes it. One series, so no legend; the table below is its table view."""
    t = theme.theme_tokens(theme.figure_theme(dark))
    kind = UNIT_KIND[row["unit"]]
    # Plotted in the statement's own units: $ millions, millions of shares,
    # or dollars per share.
    scale = 1 if kind == "usd_per_share" else 1e6
    x = [f["filed"] for f in filings]
    y = [f["value"] / scale for f in filings]
    labels = [f"{f['form']} {f['accession']}<br>filed {f['filed']}: {fmt(f['value'], kind)}"
              for f in filings]
    fig = go.Figure(go.Scatter(
        x=x, y=y, mode="lines+markers", line_shape="hv", name=row["label"],
        line=dict(color=t["chart-3"], width=2),
        marker=dict(size=9, color=t["chart-3"], line=dict(color=t["surface"], width=2)),
        hovertext=labels, hoverinfo="text"))
    fig.update_layout(
        template=theme.plotly_template(theme.figure_theme(dark)),
        height=200, margin=dict(l=10, r=10, t=10, b=30), showlegend=False,
        xaxis_title=None, yaxis_title=None, hovermode="closest")
    tick = {"usd": dict(tickprefix="$", ticksuffix="m", tickformat=",.0f"),
            "usd_per_share": dict(tickprefix="$", tickformat=",.2f"),
            "shares": dict(ticksuffix="m", tickformat=",.0f")}[kind]
    fig.update_yaxes(automargin=True, **tick)
    return fig


def revision_detail(row: dict | None, filings: list[dict], dark: bool = True) -> html.Div:
    """The panel a marker opens: the reason, the step chart and every filing,
    each linked to EDGAR."""
    if row is None:
        return html.Div(REVISION_HINT, className="small text-muted")
    kind = UNIT_KIND[row["unit"]]
    head = html.Div([
        dbc.Badge("stock split" if row["revision_kind"] == "stock_split" else "revised",
                  color="secondary", className="me-2"),
        html.Span(f"{row['label']}, FY{row['fiscal_year']}, tag {row['tag']}",
                  className="fw-semibold")], className="small mb-1")
    table = dbc.Table([
        html.Thead(html.Tr([html.Th("Filed"), html.Th("Form"), html.Th("Accession"),
                            html.Th("Value", className="text-end"),
                            html.Th("As filed", className="text-end")])),
        html.Tbody([html.Tr([
            html.Td(f["filed"]), html.Td(f["form"]),
            html.Td(html.A(f["accession"], href=f["url"], target="_blank")),
            html.Td(fmt(f["value"], kind), className="text-end"),
            html.Td(f"{f['value']:,.2f}" if kind == "usd_per_share" else f"{f['value']:,.0f}",
                    className="text-end text-muted")])
            for f in filings])], **{**FIN_TABLE, "className": "fin-table revision-filings"})
    return html.Div([
        head, html.P(revision_reason(row), className="small mb-1"),
        dcc.Graph(figure=revision_figure(row, filings, dark), config={"displaylogo": False},
                  id="revision-chart"),
        table,
        html.P("The first value is the earliest 10-K's under the same tag; the app uses the "
               "latest filing's.", className="small text-muted mb-0"),
    ], className="explain-panel revision-panel", id="revision-panel")


# ------------------------------------------------------------ Revisions tab
REVISION_COLUMNS = [
    {"name": "Ticker", "id": "ticker", "presentation": "markdown"},
    {"name": "Company", "id": "name"}, {"name": "Line", "id": "label"},
    {"name": "Year", "id": "fiscal_year"},
    {"name": "First filed", "id": "first"}, {"name": "Latest", "id": "latest"},
    {"name": "Change", "id": "change"}, {"name": "Filings", "id": "filings"},
    {"name": "First and latest 10-K", "id": "accessions"}, {"name": "Why", "id": "why"},
]


def revision_rows(rows: list[dict]) -> list[dict]:
    """mart.revisions rows formatted for the Revisions table."""
    out = []
    for r in rows:
        kind = UNIT_KIND[r["unit"]]
        why = (f"{_ratio_text(r['split_ratio'])} split ({r['split_basis']})"
               if r["revision_kind"] == "stock_split" else "restated or corrected")
        out.append({"ticker": f"[{r['ticker']}](/?ticker={r['ticker']})", "name": r["name"],
                    "label": r["label"], "fiscal_year": r["fiscal_year"],
                    "first": f"{fmt(r['first_value'], kind)} ({r['first_filed']})",
                    "latest": f"{fmt(r['latest_value'], kind)} ({r['latest_filed']})",
                    "change": change_text(r), "filings": r["filings"],
                    "accessions": f"{r['first_accession']} -> {r['latest_accession']}",
                    "why": why})
    return out


def revisions_summary(counts: dict) -> str:
    share = counts["revised"] / counts["figures"] if counts["figures"] else 0
    return (f"{counts['revised']:,} of {counts['figures']:,} reported figures ({share:.1%}), in "
            f"{counts['companies']} companies, differ between the first 10-K that filed them and "
            f"the latest: {counts['stock_split']:,} are stock-split effects on diluted EPS or the "
            f"diluted share count, {counts['other']:,} are other revisions. Largest relative "
            "change first; click a ticker for its Company view, where each revised figure has "
            "a marker.")


def revisions_result(con, kind: str) -> tuple[list[dict], str]:
    """Body of the Revisions tab's callback."""
    rows = queries.largest_revisions(con, kind)
    return revision_rows(rows), f"{len(rows):,} {REVISION_KINDS[kind].lower()}."


def revisions_view() -> html.Div:
    """The Revisions tab: a split / other switch above a sortable table."""
    table = dash_table.DataTable(
        id="rev-table", columns=REVISION_COLUMNS, data=[], page_size=25,
        sort_action="native", markdown_options={"link_target": "_self"},
        style_table={"overflowX": "auto"},
        style_header={"backgroundColor": "var(--ed-raised)", "color": "var(--ed-text)",
                      "fontWeight": "600", "whiteSpace": "normal", "height": "auto"},
        style_cell={"backgroundColor": "var(--ed-surface)", "color": "var(--ed-text)",
                    "border": "1px solid var(--ed-border)",
                    "fontSize": "var(--ed-text-sm)", "padding": "var(--ed-space-1) var(--ed-space-2)",
                    "textAlign": "left", "fontFamily": "var(--ed-font-sans)",
                    "fontVariantNumeric": "tabular-nums"},
        style_cell_conditional=[{"if": {"column_id": c}, "textAlign": "right"}
                                for c in ("fiscal_year", "first", "latest", "change", "filings")]
        + [{"if": {"column_id": "name"}, "maxWidth": "160px", "overflow": "hidden",
            "textOverflow": "ellipsis"}],
    )
    return html.Div(id="revisions-view", className="ed-view", children=[
        view_head("Revisions", "Figures a later 10-K changed: what was first filed, what stands now "
                  "and by how much."),
        html.Div(className="ed-toolbar", children=[
            dbc.RadioItems(id="rev-kind", value="other", inline=True, className="small",
                           options=[{"label": label, "value": k}
                                    for k, label in REVISION_KINDS.items()]),
            html.P(id="rev-summary", className="ed-toolbar-note")]),
        html.Div(id="rev-count", className="ed-count"),
        table,
    ])
