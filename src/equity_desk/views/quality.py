"""The Company view's earnings quality and distress card (mart.quality_scores).

For the latest fiscal year: the headline (F-score with its count, the Z-score
with its variant and zone, the two accrual ratios, the Beneish M-score
against its cut-off), then four tables that list each Piotroski signal, each
Altman term, each Beneish index (the two year-on-year indices furthest from 1
highlighted) and each Sloan ratio with the 10-K figures behind it, and a
table of the scores over every stored fiscal year. A missing signal or term reads 'not available' with its reason in the
same cell, never a zero. Colours are design tokens through style.css.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import Input, Output, html

from .. import quality as qs
from ..queries import NOT_AVAILABLE


def _na(reason: str | None) -> list:
    return [html.Span(NOT_AVAILABLE, className="na-value"),
            html.Span(f" ({reason})" if reason else "", className="small text-muted")]


def compared(r: dict, s: qs.Signal) -> str:
    """'7.21% vs 6.50%': this year's measure against what it is compared with."""
    this = qs.fmt(r[s.measure], s.kind)
    if s.prior is None:
        return this
    return f"{this} vs {qs.fmt(r[s.prior], s.kind)}"


def signals_table(r: dict) -> dbc.Table:
    head = html.Thead(html.Tr([html.Th(c, scope="col") for c in
                               ("Signal", "Scores 1 when", "This year vs compared", "Source figures",
                                "Signal")]))
    body = []
    for s in qs.SIGNALS:
        v = r[s.key]
        result = (html.Td(_na(r[f"{s.key}_reason"]), className="small") if v is None
                  else html.Td(qs.signal_text(v), className="text-end"))
        body.append(html.Tr([html.Th(s.label, scope="row"), html.Td(s.rule, className="small"),
                             html.Td(compared(r, s) if v is not None else "", className="text-end"),
                             html.Td(qs.signal_inputs(r, s.key) if v is not None else "",
                                     className="small quality-source"),
                             result]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table quality-table mb-2")


def z_table(r: dict) -> dbc.Table | html.P:
    if r["z_model"] is None:
        return html.P(["Altman Z-score: ", *_na(r["z_reason"])], className="small mb-2")
    weights, _, _ = qs.CUTOFFS[r["z_model"]]
    head = html.Thead(html.Tr([html.Th(c, scope="col") for c in
                               ("Term", "Source figures", "Ratio", "Weight", "Weighted")]))
    body = []
    for (key, label), w, n in zip(qs.TERMS, weights, range(1, 6)):
        if w is None:
            continue
        if r["z_model"] == "z_double_prime" and key == "z_x4":
            label = "X4 book equity / total liabilities"
        elif key == "z_x4":
            label = "X4 market value of equity / total liabilities"
        x = r[key]
        body.append(html.Tr([
            html.Th(label, scope="row"),
            html.Td(qs.term_inputs(r, key), className="small quality-source"),
            html.Td(qs.fmt(x, "ratio"), className="text-end" + (" na-value" if x is None else "")),
            html.Td(f"{w:g}", className="text-end"),
            html.Td(qs.fmt(r[f"z_term{n}"], "ratio"),
                    className="text-end" + (" na-value" if r[f"z_term{n}"] is None else "")),
        ]))
    total = (qs.fmt(r["z_score"], "score") + f", {r['z_zone']} zone" if r["z_score"] is not None
             else _na(r["z_reason"]))
    body.append(html.Tr([html.Th(r["z_formula"], scope="row", colSpan=4, className="small"),
                         html.Td(total, className="text-end")]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table quality-table mb-2")


def m_table(r: dict) -> dbc.Table | html.P:
    """Each Beneish index with its source figures, value, coefficient and
    weighted term; the year-on-year indices furthest from 1 highlighted, in
    words as well as weight; the score against the -1.78 cut-off."""
    if r["m_score"] is None and all(r[i.key] is None for i in qs.INDICES):
        return html.P(["Beneish M-score: ", *_na(r["m_reason"])], className="small mb-2")
    far = qs.furthest_from_one(r)
    head = html.Thead(html.Tr([html.Th(c, scope="col") for c in
                               ("Index", "Source figures", "Value", "Coefficient", "Weighted")]))
    body = []
    for i in qs.INDICES:
        x, term = r[i.key], r[qs.term_key(i)]
        label = [f"{i.short} {i.label}"]
        if i.key in far:
            label.append(html.Span("furthest from 1", className="quality-far-note"))
        body.append(html.Tr([
            html.Th(label, scope="row"),
            html.Td(qs.index_inputs(r, i.key) if x is not None else "",
                    className="small quality-source"),
            html.Td(qs.fmt(x, "ratio"), className="text-end") if x is not None
            else html.Td(_na(r[f"{i.key}_reason"]), className="small"),
            html.Td(f"{i.coefficient:.3f}", className="text-end"),
            html.Td(qs.fmt(term, "ratio"),
                    className="text-end" + (" na-value" if term is None else "")),
        ], className="quality-far" if i.key in far else None))
    if r["m_score"] is not None:
        total = qs.m_text(r).removeprefix("Beneish M-score ")
    else:
        total = _na(r["m_reason"])
    body.append(html.Tr([html.Th(qs.M_FORMULA, scope="row", colSpan=4, className="small"),
                         html.Td(total, className="text-end")]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table quality-table mb-2")


def accrual_table(r: dict) -> dbc.Table:
    head = html.Thead(html.Tr([html.Th(c, scope="col") for c in ("Accrual ratio", "Source figures",
                                                                   "Value")]))
    body = []
    for key, label in (("balance_sheet_accrual_ratio", "Balance sheet (Sloan 1996)"),
                       ("cash_flow_accrual_ratio", "Cash flow statement")):
        v = r[key]
        reason = r[key.replace("_ratio", "_reason")]
        body.append(html.Tr([
            html.Th(label, scope="row"),
            html.Td(qs.accrual_inputs(r, key) if v is not None else "", className="small quality-source"),
            html.Td(qs.fmt(v, "pct"), className="text-end") if v is not None
            else html.Td(_na(reason), className="small"),
        ]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table quality-table mb-2")


def history_table(rows: list[dict]) -> dbc.Table:
    """Every stored fiscal year, newest first."""
    head = html.Thead(html.Tr([html.Th(c, scope="col", className="text-end" if i else "")
                               for i, c in enumerate(("Fiscal year", "F-score", "Z-score", "Zone",
                                                      "Accruals, cash flow",
                                                      "Accruals, balance sheet", "M-score"))]))
    body = []
    for r in reversed(rows):
        f = (f"{r['f_score']} of {r['f_signals']}" if r["f_score"] is not None else NOT_AVAILABLE)
        cells = [f, qs.fmt(r["z_score"], "score"), r["z_zone"] or NOT_AVAILABLE,
                 qs.fmt(r["cash_flow_accrual_ratio"], "pct"),
                 qs.fmt(r["balance_sheet_accrual_ratio"], "pct"), qs.fmt(r["m_score"], "score")]
        body.append(html.Tr([html.Th(f"FY{r['fiscal_year']}", scope="row")]
                            + [html.Td(c, className="text-end" + (" na-value" if c == NOT_AVAILABLE
                                                                  else "")) for c in cells]))
    return dbc.Table([head, html.Tbody(body)], size="sm", responsive=True,
                     className="fin-table quality-table mb-1")


def quality_panel(con, ticker: str) -> tuple:
    """The headline and the tables of the latest fiscal year, and the history."""
    rows = qs.rows(con, ticker)
    if not rows:
        return "No fiscal year is stored for this company.", ""
    r = rows[-1]
    return qs.headline(r), html.Div([
        html.H6("Piotroski F-score signals", className="mt-1"), signals_table(r),
        html.H6("Altman Z-score terms"), z_table(r),
        html.H6("Beneish M-score indices"), m_table(r),
        html.H6("Sloan accrual ratios"), accrual_table(r),
        html.H6("By fiscal year"), history_table(rows),
    ])


def quality_card() -> dbc.Card:
    """The card's frame; the callback fills it."""
    return dbc.Card(id="quality-card", className="mt-3", children=[
        dbc.CardHeader(["Earnings quality and distress ", html.Span(
            "(Piotroski F-score, Altman Z-score, Beneish M-score and Sloan accruals for the "
            "latest fiscal year, every figure from the 10-K)", className="small text-muted")]),
        dbc.CardBody([
            html.P(id="quality-headline", className="small mb-2"),
            html.Div(id="quality-tables"),
            html.P("The F-score counts the signals that are 1 out of those that can be "
                   "computed, so a company missing a figure is scored on fewer signals and the "
                   "count says how many. The Z-score was fitted on US manufacturers of the "
                   "1950s and 1960s (Z'' later on non-manufacturers); it is a screen for "
                   "balance-sheet stress, not a forecast of default, and it is not computed "
                   "for banks and insurers. The M-score compares this year's statements with "
                   "last year's on eight indices; above -1.78 they resemble those of companies "
                   "later found to have manipulated earnings, a screen with many false alarms "
                   "that says where to look (the highlighted indices), not that anyone did. "
                   "Accruals are earnings not yet backed by cash: a "
                   "high ratio is a question to ask, not a finding.",
                   className="small text-muted mb-0 mt-1"),
        ]),
    ])


def register(app, db) -> None:
    """Refill the card when the company changes."""
    @app.callback(Output("quality-headline", "children"), Output("quality-tables", "children"),
                  Input("ticker", "value"))
    def _quality(ticker):
        return quality_panel(db.cursor(), ticker)
