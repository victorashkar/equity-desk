"""The Projection card of the Company view: the three statements behind the
DCF (projection.py), the latest 10-K beside the five projected years, each
assumption with its source, the two checks (the balance sheet balances, the
free cash flow is the DCF's) and a chart of cash, debt and equity with its
'Show data' table.

The card follows the DCF sliders and switches: one slider move redraws the
DCF and this card from the same assumptions. Its own switch holds other
non-operating income at zero; it moves nothing in the DCF.
"""

from __future__ import annotations

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, html

from .. import projection as pj
from .. import valuation as val
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .dcf import DCF_IN, overrides_from_sliders
from .common import FIN_TABLE, none_figure, pct

GROUND = "raised"
CHART_HEIGHT = 320
# (series name, Column attribute, colour token); blue and orange stay apart for
# the common colour-vision deficiencies, and the legend and hover name each.
SERIES = (("Cash", "cash", "chart-3"), ("Debt", "debt", "chart-4"),
          ("Shareholders' equity", "equity", "chart-2"))

# The statement table: (label, Column attribute or None for a section head,
# how a row is shown). "m": US$ millions; "pct": a percent; "x": times;
# "n": millions of shares; "d": dollars a share.
ROWS = (
    ("Income statement", None, ""),
    ("Revenue", "revenue", "m"),
    ("Operating income", "operating_income", "m"),
    ("Interest income on opening cash", "interest_income", "m"),
    ("Interest on opening debt", "interest", "m"),
    ("Other non-operating income", "other_income", "m"),
    ("Income before tax", "pretax_income", "m"),
    ("Income tax", "income_tax", "m"),
    ("Net income", "net_income", "m"),
    ("Cash flow statement", None, ""),
    ("Depreciation and amortisation", "depreciation", "m"),
    ("Increase in working capital", "change_wc", "m"),
    ("Stock pay added back (non-cash)", "sbc_addback", "m"),
    ("Operating cash flow", "operating_cash_flow", "m"),
    ("Capex", "capex", "m"),
    ("Capex less depreciation", "net_capex", "m"),
    ("New debt", "new_debt", "m"),
    ("Dividends", "dividends", "m"),
    ("Shares bought back (stock pay)", "buyback", "m"),
    ("Shares bought back (beyond stock pay)", "repurchases", "m"),
    ("Financing cash flow", "financing_cash_flow", "m"),
    ("Change in cash", "change_in_cash", "m"),
    ("Balance sheet (end of year)", None, ""),
    ("Cash", "cash", "m"),
    ("Working capital (non-cash)", "working_capital", "m"),
    ("Net PP&E", "ppe", "m"),
    ("Other assets less other liabilities", "other_net_assets", "m"),
    ("Net assets", "total_assets", "m"),
    ("Debt", "debt", "m"),
    ("Shareholders' equity", "equity", "m"),
    ("Debt + equity", "total_debt_and_equity", "m"),
    ("Assets - (debt + equity)", "balance_gap", "m2"),
    ("Per share", None, ""),
    ("Shares outstanding (millions)", "shares", "n"),
    ("Earnings per share", "eps", "d"),
    ("Dividends per share", "dividend_per_share", "d"),
    ("Share price (close, then projected)", "price", "d"),
    ("DCF value per share", "value_per_share", "d"),
    ("The link to the DCF", None, ""),
    ("NOPAT (operating income after tax)", "nopat", "m"),
    ("Unlevered free cash flow", "unlevered_fcf", "m"),
    ("DCF free cash flow", "dcf_fcf", "m"),
    ("Enterprise value (DCF, end of year)", "enterprise_value", "m"),
    ("Equity value (DCF, end of year)", "equity_value", "m"),
    ("Ratios", None, ""),
    ("Return on opening equity", "roe", "pct"),
    ("Debt to equity", "debt_to_equity", "x"),
    ("Cash to revenue", "cash_to_revenue", "pct"),
)
TOTALS = {"net_income", "change_in_cash", "total_assets", "total_debt_and_equity", "eps",
          "value_per_share", "unlevered_fcf"}


def _cell(v, how: str) -> str:
    if v is None:
        return NOT_AVAILABLE
    if how == "m":
        return f"{round(v / 1e6) + 0:,.0f}"      # + 0: a cash balance of -$0.0000001 prints 0
    if how == "n":
        return f"{v / 1e6:,.1f}"
    if how == "d":
        return f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"
    if how == "m2":
        return f"{v / 1e6:,.2f}"
    if how == "pct":
        return pct(v)
    return f"{v:.2f}x"


def statement_table(p: pj.Projection) -> dbc.Table:
    """Line by line, the latest 10-K first, then the five projected years."""
    head = html.Thead(html.Tr([html.Th("US$ millions", scope="col")] + [
        html.Th([c.label, html.Br(), html.Span("filed" if c.filed else "projected",
                                               className="small text-muted")],
                scope="col", className="text-end") for c in p.columns]))
    body = []
    for label, attr, how in ROWS:
        if attr is None:
            body.append(html.Tr(html.Th(label, scope="colgroup", colSpan=len(p.columns) + 1,
                                        className="proj-section")))
            continue
        if attr == "net_capex" and p.depreciation_split:
            continue              # capex and depreciation are shown apart
        cls = "fw-bold" if attr in TOTALS else ""
        cells = [html.Td(_cell(getattr(c, attr), how),
                         className=f"text-end {cls}" + (" na-value" if getattr(c, attr) is None
                                                         else "")) for c in p.columns]
        body.append(html.Tr([html.Th(label, scope="row", className=cls)] + cells))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False},
                     id="projection-table")


def _value(inputs: val.Inputs, overrides: dict, key: str) -> float | None:
    v = (overrides or {}).get(key)
    return v if v is not None else inputs.defaults[key].value


# The DCF sliders the projection reads, in the order the statements use them.
DCF_KEYS = ("revenue_growth", "operating_margin", "tax_rate", "reinvestment_rate",
            "working_capital_rate", "sbc_rate", "cost_of_debt")


def assumption_rows(inputs: val.Inputs, overrides: dict, p: pj.Projection) -> list[tuple[str, str, str]]:
    """(assumption, value, source) for the table under the statements."""
    out = []
    for key in DCF_KEYS:
        spec = val.SPECS_BY_KEY[key]
        v = _value(inputs, overrides, key)
        default = inputs.defaults[key]
        if key == "sbc_rate" and not inputs.needs_sbc_rate(overrides):
            why = ("not a separate line: the operating margin is already after the stock pay "
                   "expense, so it is counted once there" if (overrides or {}).get(val.COUNT_SBC)
                   is not False else "the switch is off and the reinvestment rate comes from "
                   "reported free cash flow, which already adds stock pay back")
            out.append((spec.label, pct(v, 2) if v is not None else NOT_AVAILABLE,
                        f"{why}; default: {default.how}"))
            continue
        # A slider holds its default rounded to its step, so a move is a
        # difference of more than half a step.
        moved = (overrides or {}).get(key) is not None and default.value is not None \
            and abs(overrides[key] - default.value) > spec.step / 2
        source = ("DCF slider, moved from its default; default: " if moved
                  else "DCF slider; default: ") + default.how
        out.append((spec.label, pct(v, 2), source))
    for d in p.drivers:
        shown = f"${d.value / 1e6:,.0f}m" if d.unit == "$" else (
            pct(d.value, 2) if d.value is not None else NOT_AVAILABLE)
        out.append((d.label, shown, d.how))
    return out


def assumption_table(rows: list[tuple[str, str, str]]) -> dbc.Table:
    head = html.Thead(html.Tr([html.Th("Assumption", scope="col"),
                               html.Th("Value", scope="col", className="text-end"),
                               html.Th("Source", scope="col")]))
    body = [html.Tr([html.Th(a, scope="row"), html.Td(v, className="text-end"),
                     html.Td(s, className="small proj-source")]) for a, v, s in rows]
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False},
                     id="projection-assumptions")


def check_text(p: pj.Projection) -> str:
    gap = p.max_balance_gap
    return (f"Checks: in every projected year net assets equal debt + equity (largest gap "
            f"${gap:,.4f}, the limit $1); each year's cash is last year's plus the cash flow "
            "statement's change in cash; and the unlevered free cash flow "
            + ("equals the DCF's free cash flow exactly in all five years."
               if p.fcf_matches_dcf else "differs from the DCF's free cash flow."))


def notes(p: pj.Projection, inputs: val.Inputs) -> list[str]:
    out = []
    fy = p.columns[0].fiscal_year
    if not p.ppe_tagged:
        out.append(f"Net PP&E is not tagged in FY{fy}, so its amount is inside other assets less "
                   "other liabilities and the Net PP&E line shows only the capex less "
                   "depreciation added since.")
    if not p.depreciation_split:
        out.append("Depreciation is not tagged, so the DCF's reinvestment rate comes from 1 - "
                   "free cash flow / NOPAT and nets depreciation and working capital together: "
                   "the projection shows capex less depreciation as one line and no operating "
                   "or investing subtotal.")
    if any(c.buyback for c in p.projected):
        out.append("Shares bought back: the reinvestment rate comes from reported free cash flow, "
                   "which adds stock pay back, so the DCF counts stock pay as a cost here: the "
                   "cash that buys back the shares given to staff so the share count stays flat.")
    elif any(c.sbc_addback for c in p.projected):
        out.append("Stock pay added back: the switch is off, so the stock pay expense inside "
                   "operating income is added back as non-cash, as a filed cash flow statement "
                   "does, and equity rises by the shares given to staff.")
    elif inputs.sbc_in_margin:
        out.append("Stock pay is a cost counted once, inside operating income: GAAP operating "
                   "income is after the stock pay expense, so there is no separate line "
                   "(docs/HOW_IT_WORKS.md, section 8).")
    else:
        out.append("No stock pay line: the switch is off and the reinvestment rate comes from "
                   "reported free cash flow, which already adds stock pay back.")
    out += _below_operating_notes(p)
    out.append(f"FY{fy} is the 10-K as filed: its other non-operating income is what is left "
               "between operating income and income before tax after the two interest lines, its "
               "shares bought back are all the repurchases it reports, its share count is the "
               "cover page's and the subtotals it does not tag are not available.")
    return out


def _below_operating_notes(p: pj.Projection) -> list[str]:
    """What the interest, other income, buyback and per-share lines assume."""
    t = p.terms
    rate = p.driver("interest_rate").value
    out = ["Interest is earned on the cash and short-term investments, and paid on the debt, the "
           "year opened with. Interest on the closing cash would depend on net income, which "
           "depends on the interest: a circular reference."]
    if t.bill_yield is not None and rate > pj.HIGH_RATE * t.bill_yield:
        out.append(f"The interest rate of {pct(rate, 2)} is more than twice the Treasury bill yield "
                   f"of {pct(t.bill_yield, 2)}: the filed interest income also comes from assets "
                   "outside cash and short-term investments, so interest on the cash that piles up "
                   "is overstated.")
    if any(c.cash < -pj.BALANCE_TOLERANCE for c in p.projected):
        out.append("Cash turns negative: on these assumptions the company would have to borrow more "
                   "or pay out less. The shortfall is charged the same interest rate.")
    if any(c.cash_limited for c in p.projected):
        out.append("Buybacks are cut in at least one year: the filed share of net income asks for "
                   "more than the cash left after dividends.")
    if p.driver("buyback_ratio").value:
        out.append("Buybacks first cover the stock pay the statements already charge; only the rest "
                   "is a new cash outflow and shrinks the share count, at the projected price.")
    if t.price is None:
        out.append("No close is stored, so the share count, price and earnings per share are not "
                   "projected.")
    else:
        out.append(f"The projected price starts at the ${t.price:,.2f} close of {t.price_date} and "
                   "grows at the cost of equity less the dividend: an assumption that sets how many "
                   "shares a buyback retires, not a forecast. Shares bought above the DCF value "
                   "lower the value per share of those left; below it they raise it.")
        if p.projected[-1].shares is None:
            out.append("The per-share lines stop where these assumptions pay out more than the "
                       "company's market value.")
    return out


def projection_figure(p: pj.Projection, dark: bool = True) -> go.Figure:
    """Cash, debt and shareholders' equity for the filed year and the five
    projected years, in US$ millions, a dotted rule after the filed year."""
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    x = [c.label for c in p.columns]
    fig = go.Figure()
    for label, attr, token in SERIES:
        fig.add_trace(go.Bar(
            x=x, y=[getattr(c, attr) / 1e6 for c in p.columns], name=label,
            marker=dict(color=t[token], line=dict(width=0), cornerradius=3),
            customdata=[["filed (10-K)" if c.filed else "projected"] for c in p.columns],
            hovertemplate="<b>%{x}</b> " + label + " $%{y:,.0f}m<br>%{customdata[0]}"
                          "<extra></extra>"))
    fig.add_shape(type="line", x0=0.5, x1=0.5, xref="x", y0=0, y1=1, yref="paper",
                  line=dict(color=t["border-strong"], width=1, dash="dot"))
    fig.update_layout(template=theme.plotly_template(name, GROUND), height=CHART_HEIGHT,
                      margin=dict(l=8, r=8, t=8, b=8), barmode="group", bargap=0.25,
                      hoverlabel=dict(align="left", font_size=theme.px(t["text-xs"])),
                      legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom",
                                  font_size=theme.px(t["text-xs"])))
    fig.update_xaxes(type="category", automargin=True)
    fig.update_yaxes(tickformat=",.0f", ticksuffix="", automargin=True, zeroline=True,
                     zerolinecolor=t["border-strong"], title_text="US$ millions")
    return fig


def projection_outputs(inputs: val.Inputs, rows: list[dict], overrides: dict,
                       dark: bool = True) -> tuple:
    """The card's body and its figure for these slider values."""
    if inputs.is_financial:
        return (html.P("Finance filers get the residual income card, whose book equity "
                       "roll-forward is their projection.", className="small"),
                none_figure(dark, GROUND))
    p = pj.for_inputs(inputs, rows, overrides)
    if not p.available:
        return (html.P(f"Projection not available: {p.reason}.", className="small",
                       id="projection-na"), none_figure(dark, GROUND))
    body = [html.P(check_text(p), className="small mb-2", id="projection-check"),
            statement_table(p),
            html.H6("Assumptions and where each comes from", className="mt-3"),
            assumption_table(assumption_rows(inputs, overrides, p)),
            html.Ul([html.Li(n) for n in notes(p, inputs)], className="small text-muted")]
    return body, projection_figure(p, dark)


def projection_card() -> dbc.Card:
    return dbc.Card([
        dbc.CardHeader(["Projection: the three statements behind the DCF ", html.Span(
            "(follows the DCF sliders)", className="small text-muted")]),
        dbc.CardBody([
            html.P("The DCF's assumptions turned into an income statement, a cash flow "
                   "statement and a balance sheet for each projected year, starting from the "
                   "latest 10-K. Cash comes only from the cash flow statement, so the balance "
                   "sheet balances only if every dollar is counted on both sides.",
                   className="small text-muted mb-2"),
            dbc.Switch(
                id="projection-other-income", value=True, className="small",
                label="Project other non-operating income at its three-year share of revenue (on by "
                      "default; off holds it at zero, for a company whose past gains will not "
                      "repeat)"),
            html.H6("Cash, debt and equity by year"),
            graph_with_data("projection-chart", {"displaylogo": False}),
            html.Div(id="projection-result", className="mt-2"),
        ]),
    ], className="mt-3", id="projection-card")


def register(app, db) -> None:
    """The card's callback: it follows the company, the DCF sliders and
    switches, and the theme."""
    @app.callback(Output("projection-result", "children"), Output("projection-chart", "figure"),
                  Input("ticker", "value"), *DCF_IN,
                  Input("projection-other-income", "value"), Input("theme-light", "value"))
    def _projection(ticker, values, mid, sbc, synth, other, light):
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        return projection_outputs(inputs, pj.company_rows(con, ticker),
                                  {**overrides_from_sliders(values, mid, sbc, inputs, synth),
                                   val.OTHER_INCOME: other is not False},
                                  dark=theme.theme_name(light) == "dark")
