"""The reader's own rule in the 'Test this rule' section (rule_text.py,
rule_loop.py): a text box beside the four fixed rules, the sentence read back
with its code, and, only after 'Run this rule', what the skeptic found in each
version, what the critic changed, and the list of ideas.

Everything under the button is drawn from the rule log, so what is shown is
what was recorded. The last version then becomes the section's fifth rule: the
charts, the ledger, the chance test and the holdout button above and below work
on it as on any other.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import dcc, html

from .. import rule_loop as loop
from .. import rule_text as rt
from .. import rules_backtest as rb
from .common import FIN_TABLE, field_label

WRITTEN = "written"                    # the fifth choice of the rule list
WRITTEN_LABEL = "Your own rule, its last version"
EXAMPLE = ("buy when the close is above the 100-day average and RSI is below 60, sell when MACD falls below "
           "its signal")
HELP = ("The close, N-day averages (simple or exponential), RSI, MACD and its signal, Bollinger bands and the "
        "ATR as a % of the close. Join conditions with 'and' or 'or'. Nothing runs until you confirm.")
LOOP = ("A skeptic asks five things of each version. A critic then changes the one condition or setting tied "
        f"to the first failure, by one step of a fixed table, at most {loop.MAX_REWRITES} times. Every "
        "version counts as a setting tried, which raises the bar for the next one. The sealed last quarter "
        "of the prices is not read.")
NO_WRITTEN = ("No rule of your own has been run on this symbol yet. Write one in the text box, read it back "
              "and run it.")
CROSSING = ("'Crosses below' means at or above it at the close before and below it at this one; 'crosses "
            "above' is the reverse.")
WINS = "When both parts hold at one close, selling wins."
CHANGED = "The text was changed after it was read back. Read it back again, then run it."
NO_MODEL_ANSWER = "The local model gave no answer. Write the sentence yourself; the grammar needs no model."


# ------------------------------------------------------------------ the fifth rule

def chosen(rule: str | None, last: dict | None, symbol: str | None) -> rb.Rule | None:
    """The rule the section shows; None when 'your own rule' has not been run
    on this symbol. `last` is what the run left: {"symbol", "sentence"}."""
    if rule != WRITTEN:
        return rb.RULES[rule or rb.DEFAULT_RULE]
    if not last or last.get("symbol") != symbol:
        return None
    logic = rt.parse(last.get("sentence"))
    return None if isinstance(logic, rt.Refusal) else rb.written(logic)


# ------------------------------------------------------------------ reading it back

def reading(text: str | None, source: str | None = None) -> tuple[list, str | None]:
    """(what the grammar read or refused, the sentence that may be run)."""
    logic = rt.parse(text)
    note = [html.P(source, className="mb-1")] if source else []
    if isinstance(logic, rt.Refusal):
        return [*note, html.P([html.Strong("Not read. "), logic.message], className="mb-0")], None
    said = rt.sentence(logic)
    crossing = any(c.crossing for p in (logic.buy, logic.sell) for c in p.conds)
    return [*note, html.P([html.Strong("Read as: "), said], className="mb-1"),
            html.Pre(rt.code(logic), className="wr-code mb-1"),
            html.P(f"{WINS}{f' {CROSSING}' if crossing else ''} Reading it back runs nothing.",
                   className="text-muted mb-0")], said


def proposal(llm, idea: str | None) -> tuple[str | None, str]:
    """(the model's sentence for the text box, where it came from). Without a
    usable answer the text stays as it is."""
    try:
        text = rt.propose(llm, idea or "")
    except (OSError, ValueError, KeyError, TypeError):      # no server, a time-out, an odd reply
        text = ""
    if not text:
        return None, NO_MODEL_ANSWER
    return text, (f"Proposed by the local model {getattr(llm, 'model', '')}; check that it says what you "
                  "meant.")


# ------------------------------------------------------------------ one idea

def _status(passed: bool, yes: str, no: str) -> html.Span:
    return html.Span(yes if passed else no, className=f"badge bg-{'success' if passed else 'danger'} me-1")


def _headline(idea: loop.Idea) -> str:
    n = len(idea.versions)
    what = f"Idea {idea.id} on {idea.symbol}, {n} version{'' if n == 1 else 's'}: "
    if idea.status == loop.SURVIVING:
        return (what + "survives the five checks on the closes before the holdout. That is about the past "
                "only, and the sealed part has not been read.")
    return f"{what}dropped, ended by '{loop.LABELS[idea.ended_by]}'. {idea.reason}"


def _change(c: loop.Change) -> html.Div:
    """Old and new side by side, and why."""
    return html.Div([
        html.P(f"One change, to the {c.where}, for '{loop.LABELS[c.check]}'", className="fw-semibold mb-1"),
        html.Div([html.Div([html.Div("Before", className="text-muted"), c.old]),
                  html.Div([html.Div("After", className="text-muted"), c.new])], className="wr-change"),
        html.P(c.why, className="text-muted mt-1 mb-2")])


def version_card(v: loop.Version) -> html.Div:
    passed = [loop.LABELS[c.key].lower() for c in v.checks if c.passed]
    found = ([html.P("The skeptic found", className="fw-semibold mb-1"),
              html.Ul([html.Li([_status(False, "", "Fails"), html.Strong(loop.LABELS[c.key]), f". {c.text}"],
                               className="mb-1") for c in v.failures], className="ps-3 mb-1")]
             if v.failures else [html.P("The skeptic found no failure.", className="fw-semibold mb-1")])
    return html.Div([
        html.H4(f"Version {v.number}", className="h6"),
        *([_change(v.change)] if v.change else []),
        html.P(v.sentence, className="mb-1"),
        html.P(f"{v.trades:,} trade{'' if v.trades == 1 else 's'}, stop at {v.settings.stop_atr:g} ATRs, "
               f"{v.settings.cost_bps:g} basis points a side. Setting {v.trials:,} tried on this symbol.",
               className="text-muted mb-2"),
        *found,
        *([html.P(f"Did not apply: {'; '.join(passed)}.", className="text-muted mb-0")] if passed else []),
    ], className="wr-version")


def idea_panel(idea: loop.Idea | str) -> list:
    if isinstance(idea, str):
        return [html.P(f"Not run. {idea}", className="mb-0")]
    again = ([html.P(f"This sentence was already version {idea.again} of idea {idea.id}, with the same "
                     "settings and prices, so nothing was run again. This is what was found then.",
                     className="mb-1")] if idea.again else [])
    return [*again,
            html.P([_status(idea.status == loop.SURVIVING, "Surviving", "Dropped"), _headline(idea)],
                   className="mb-2"),
            html.Div([version_card(v) for v in idea.versions], className="wr-versions")]


# ------------------------------------------------------------------ every idea

def ideas_list(ideas: list[dict]) -> html.Div | html.P:
    """Each idea with its fate, the latest first."""
    if not ideas:
        return html.P("No idea has been run yet.", className="text-muted mb-0", id="wr-no-idea")
    rows = []
    for d in ideas:
        idea = loop.Idea.read(d)
        if idea.status == loop.SURVIVING:
            fate = [_status(True, "Surviving", "")]
        elif idea.status == loop.DROPPED:
            fate = [_status(False, "", "Dropped"), loop.LABELS[idea.ended_by]]
        else:
            fate = ["Not finished"]
        rows.append(html.Tr([
            html.Th(str(idea.id), scope="row"), html.Td(idea.symbol),
            html.Td(idea.versions[0].sentence if idea.versions else "", className="wr-words"),
            html.Td(str(len(idea.versions)), className="text-end"), html.Td(fate),
            html.Td(idea.started_at[:10])]))
    head = html.Thead(html.Tr([html.Th(h, scope="col", className="text-end" if h == "Versions" else None)
                               for h in ("Idea", "Symbol", "As first written", "Versions", "Fate", "Run on")]))
    return html.Div(dbc.Table([head, html.Tbody(rows)], id="wr-ideas-table",
                              **{**FIN_TABLE, "responsive": False, "className": "fin-table mb-0"}),
                    className="table-responsive ed-scroll-table")


# ------------------------------------------------------------------ layout and callbacks

def write_block(model: bool = False) -> html.Div:
    """Beside the fixed rules. The model button is there only with a model."""
    return html.Div([
        field_label("Or write your own, in plain English", "wr-text", visible=True),
        dbc.Textarea(id="wr-text", rows=3, maxLength=rt.MAX_CHARS, placeholder=EXAMPLE, size="sm"),
        html.P(HELP, className="small text-muted mt-1 mb-2"),
        dbc.Button("Read it back", id="wr-read", color="primary", size="sm", className="me-2", n_clicks=0),
        dbc.Button("Ask the local model for a sentence", id="wr-model", color="secondary", outline=True,
                   size="sm", n_clicks=0, style=None if model else {"display": "none"}),
        html.Div(id="wr-reading", className="small mt-2", **{"aria-live": "polite"}),
        dbc.Button("Run this rule", id="wr-run", color="primary", size="sm", className="mt-2", n_clicks=0,
                   disabled=True),
        dcc.Store(id="wr-sentence"), dcc.Store(id="wr-last"),
    ], id="wr-write", className="mt-3 mb-3")


def result_block() -> html.Div:
    return html.Div([
        html.H3("Your ideas and what ended them", className="h6 mt-3"),
        html.P(LOOP, className="small text-muted mb-2"),
        html.Div(id="wr-result", className="small mb-2", **{"aria-live": "polite"}),
        html.Div(id="wr-ideas", className="small")], id="wr-block")


def register(app, db, input_ids: tuple[str, ...], settings_from_inputs, log, llm=None) -> None:
    from dash import Input, Output, State, ctx, no_update

    @app.callback(Output("wr-text", "value"), Output("wr-reading", "children"),
                  Output("wr-sentence", "data"), Output("wr-run", "disabled"),
                  Input("wr-read", "n_clicks"), Input("wr-model", "n_clicks"), State("wr-text", "value"),
                  running=[(Output("wr-model", "disabled"), True, False)], prevent_initial_call=True)
    def _read(_read_clicks, _model_clicks, text):
        source, new = None, no_update
        if ctx.triggered_id == "wr-model":
            if llm is None:
                return (no_update,) * 4
            got, source = proposal(llm, text)
            if got is None:
                return no_update, html.P(source, className="mb-0"), None, True
            text = new = got
        shown, said = reading(text, source)
        return new, shown, said, said is None

    @app.callback(Output("wr-result", "children"), Output("wr-ideas", "children"),
                  Output("wr-last", "data"), Output("rb-rule", "value"), Output("rb-stop-atr", "value"),
                  Input("wr-run", "n_clicks"), Input("symbol", "value"),
                  State("wr-text", "value"), State("wr-sentence", "data"), State("rb-period", "value"),
                  *[State(i, "value") for i in input_ids],
                  running=[(Output("wr-run", "children"), "Running the versions", "Run this rule")])
    def _run(clicks, symbol, text, confirmed, period, *values):
        """Runs only on the click, and only the sentence that was read back."""
        keep = (no_update,) * 3
        if ctx.triggered_id != "wr-run" or not clicks:
            return None, ideas_list(log.ideas()), *keep
        logic = rt.parse(text)
        if not confirmed or isinstance(logic, rt.Refusal) or rt.sentence(logic) != confirmed:
            return idea_panel(CHANGED), no_update, *keep
        idea = loop.run(db.cursor(), log, symbol or "", confirmed, settings_from_inputs(values),
                        period or rb.DEFAULT_PERIOD)
        shown = idea_panel(idea), ideas_list(log.ideas())
        if isinstance(idea, str):
            return *shown, *keep
        last = idea.versions[-1]
        return (*shown, {"symbol": symbol, "sentence": last.sentence}, WRITTEN, last.settings.stop_atr)
