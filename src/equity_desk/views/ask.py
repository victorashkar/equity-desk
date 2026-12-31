"""Ask tab: the assistant's controls and its cited answer."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import assistant as asst
from .common import company_options, empty_state, field_label, notes
from .library import excerpt


ASK_EXAMPLES = [
    "What was Apple's revenue in fiscal 2024?",
    "Compare the operating margin of Microsoft and Coca-Cola",
    "What does Johnson & Johnson say about talc lawsuits?",
    "Why did Apple's Greater China net sales increase?",
    "Should I buy Walmart stock?",
]


def ask_controls(companies: list[dict], mode: str) -> html.Div:
    return html.Div([
        html.H6("Ask about the stored filings"),
        field_label("Question", "ask-query"),
        dbc.Textarea(id="ask-query", rows=3, placeholder=ASK_EXAMPLES[0]),
        field_label("Company used when the question names none", "ask-ticker"),
        dcc.Dropdown(id="ask-ticker", className="mt-2",
                     placeholder="Company (used when the question names none)",
                     options=company_options(companies)),
        dbc.Button("Ask", id="ask-go", color="primary", size="sm", className="mt-2 me-2"),
        html.Div(f"Mode: {mode}", id="ask-mode", className="small text-muted mt-2"),
        notes("How an answer is checked", [html.P(
            "Answers come only from the stored XBRL figures and filing passages. Every "
            "sentence cites its source: a figure by its XBRL tag (or ratio formula) and "
            "accession number, a passage by its accession number and section. An answer whose "
            "numbers or quotations are not in the cited sources is rejected. Questions about "
            "guidance, forecasts or investment advice get a fixed refusal.")]),
        html.H6("Try", className="mt-3"),
        html.Ul([html.Li(q) for q in ASK_EXAMPLES], className="small ps-3"),
    ])


def source_item(s: asst.Source) -> html.Li:
    head = [html.Span(f"[{s.id}] ", className="fw-bold"),
            html.A(s.title, href=s.url, target="_blank") if s.url else html.Span(s.title),
            html.Div(s.cite, className="text-muted")]
    if s.kind == "passage":
        head.append(html.Div(excerpt(s.passage_text or ""), className="passage-text mt-1"))
    return html.Li(head, className="mb-2")


def check_and_notes(ans: asst.Answer) -> list:
    """What the source check found on an answered question, then the notes."""
    parts = []
    if ans.check is not None and ans.status == "answered":
        parts.append(html.Div(
            f"Source check passed: {ans.check.sentences} sentences, each cited; "
            f"{ans.check.numbers_checked} numbers, each found in a cited source.",
            className="small text-muted mt-2"))
    return parts + [html.Div(n, className="small text-muted mt-1") for n in ans.notes]


def ask_result(ans: asst.Answer) -> html.Div:
    """The answer, one paragraph per sentence with its full citation, then the
    sources it was allowed to use and what the check found."""
    if not ans.question:
        return empty_state("No question yet", "Type a question and press Ask.",
                           "The examples beside this show what the stored filings can answer.")
    badge = {"answered": ("answered", "success"), "refused": ("out of scope", "warning"),
             "not_found": ("not in the stored data", "secondary")}[ans.status]
    head = html.Div([dbc.Badge(badge[0], color=badge[1], className="me-2"),
                     html.Span(f"{ans.mode} | {ans.ms:.0f} ms", className="text-muted")],
                  id="ask-status", className="small mb-2")
    body = [html.P(asst.render(sent, ans.sources), className="mb-1")
            for sent in asst.answer_sentences(ans.text)]
    parts = [head, html.Div(body, id="ask-answer", className="ask-answer")]
    parts += check_and_notes(ans)
    if ans.sources:
        parts += [html.H6("Sources retrieved", className="mt-3"),
                  html.Ul([source_item(s) for s in ans.sources], className="small ps-3",
                          id="ask-sources")]
    return html.Div(parts)
