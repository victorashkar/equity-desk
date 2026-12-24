"""Learn tab: lessons with their worked examples, and the 'explain' result
shown there and under the Company view's ratios."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import assistant as asst
from .. import learn, queries
from .ask import source_item


def explain_result(ans: asst.Answer | None, hint: str = "") -> html.Div:
    """An explainer: each sentence with its short source id, then the sources
    (definition, figure, inputs, the 10-K passage that prints the figure)."""
    if ans is None:
        return html.Div(hint, className="small text-muted")
    badge = ("explained", "success") if ans.status == "answered" else ("not shown", "secondary")
    head = html.Div([dbc.Badge(badge[0], color=badge[1], className="me-2"),
                     html.Span(f"{ans.question} | {ans.mode} | {ans.ms:.0f} ms", className="text-muted")],
                    className="small mb-2")
    body = [html.P(sent, className="mb-1") for sent in asst.answer_sentences(ans.text)]
    parts = [head, html.Div(body, className="ask-answer explain-answer")]
    if ans.check is not None and ans.status == "answered":
        parts.append(html.Div(
            f"Source check passed: {ans.check.sentences} sentences, each cited; "
            f"{ans.check.numbers_checked} numbers, each found in a cited source.",
            className="small text-muted mt-2"))
    parts += [html.Div(n, className="small text-muted mt-1") for n in ans.notes]
    if ans.sources:
        parts += [html.H6("Sources", className="mt-3 small fw-bold"),
                  html.Ul([source_item(x) for x in ans.sources], className="small ps-3 explain-sources")]
    return html.Div(parts)


EXPLAIN_HINT = "Press 'explain' next to a line or ratio for what it means and where the number comes from."

EXPLAIN_OPTIONS = ([{"label": f"Line: {c.label}", "value": f"concept:{c.key}"} for c in learn.CONCEPTS_BY_KEY.values()]
                   + [{"label": f"Ratio: {label}", "value": f"ratio:{k}"}
                      for k, (label, _) in queries.RATIO_LABELS.items()])


def learn_controls(companies: list[dict]) -> html.Div:
    return html.Div([
        html.H6("Lessons"),
        dbc.RadioItems(id="learn-lesson", value="statements", className="small",
                       options=[{"label": t, "value": k} for k, t in learn.LESSON_TITLES.items()]),
        html.H6("Worked example on", className="mt-3"),
        dcc.Dropdown(id="learn-ticker", clearable=False, value="AAPL",
                     options=[{"label": f"{c['ticker']}  {c['name']}", "value": c["ticker"]}
                              for c in companies]),
        html.P("Every number in a worked example is a stored figure (with its XBRL tag and "
               "accession number) or a stored close, and every step is recomputed here and "
               "compared with the figure the rest of the app shows.", className="small text-muted mt-2"),
        html.H6("Explain a line or ratio", className="mt-3"),
        dcc.Dropdown(id="learn-explain-key", options=EXPLAIN_OPTIONS, value="ratio:roic",
                     clearable=False),
        dbc.Button("Explain", id="learn-explain-go", color="primary", size="sm", className="mt-2"),
        html.Div(id="learn-explain-result", className="mt-3"),
    ])


def learn_content(ls: learn.Lesson) -> html.Div:
    parts: list = [html.H5(ls.title)] + [html.P(p) for p in ls.intro]
    ex = ls.example
    if ex is None:
        parts.append(dbc.Alert(ls.missing or "No worked example.", color="secondary",
                               className="small", id="learn-missing"))
    else:
        parts.append(html.H6(f"Worked example: {ex.name} ({ex.ticker}), {ex.period}", className="mt-3"))
        head = html.Thead(html.Tr([html.Th(h) for h in ("Step", "Formula", "With the numbers",
                                                         "Result", "Source")]))
        rows = [html.Tr([html.Td(st.label), html.Td(st.formula, className="small"),
                         html.Td(st.working, className="small learn-working"),
                         html.Td(st.shown, className="text-end fw-semibold"),
                         html.Td("; ".join(st.sources) or "computed above",
                                 className="small text-muted learn-source")]) for st in ex.steps]
        parts.append(html.Div(dbc.Table([head, html.Tbody(rows)], size="sm", hover=True,
                                        className="fin-table learn-steps", id="learn-steps"),
                              className="table-responsive"))
        ok = sum(c.ok for c in ex.checks)
        parts.append(html.Div([
            dbc.Badge(f"{ok} of {len(ex.checks)} checks match the app", color="success" if ok == len(ex.checks)
                      else "danger", className="me-2"),
            html.Span("; ".join(f"{c.what}: {'matches' if c.ok else 'DIFFERS'}" for c in ex.checks),
                      className="text-muted")], className="small", id="learn-checks"))
        parts += [html.P(n, className="small mt-2 mb-0") for n in ex.notes]
    if ls.takeaways:
        parts += [html.H6("Remember", className="mt-3"),
                  html.Ul([html.Li(t) for t in ls.takeaways], className="small")]
    gl_head = html.Thead(html.Tr([html.Th(h) for h in ("Term", "Meaning", "Where it comes from")]))
    gl_rows = [html.Tr([html.Td(t), html.Td(m, className="small text-wrap"),
                        html.Td(w, className="small text-muted text-wrap")]) for t, m, w in ls.glossary]
    parts += [html.H6("Terms", className="mt-3"),
              dbc.Table([gl_head, html.Tbody(gl_rows)], size="sm", className="fin-table learn-glossary")]
    return html.Div(parts, id="learn-lesson-body")
