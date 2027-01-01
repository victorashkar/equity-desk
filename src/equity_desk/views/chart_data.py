"""The 'Show data' table under every chart.

Each Plotly figure of the app gets a <details> element under it. Opened, it
shows the numbers the figure draws as an HTML table, built from the figure's
own traces (the same JSON the browser draws), with the units in the column
headers and the source of the numbers under the table. A screen reader user,
a keyboard user and an analyst who wants the numbers all read the same values
the chart plots; tests/test_chart_data.py checks the table against the traces
value for value.

How a trace becomes rows:

- traces that share one list of x values (the price chart's candles and
  indicators, the trend bars, the margin lines, the Compare charts) are one
  wide table: the x value, then one column per trace (four for a candle);
- a horizontal bar (football field, tornado, waterfall) is a row per bar: the
  bar's label, where it starts (`base`), its length (`x`) and the hover
  fields the chart names (input, basis, XBRL tag and accession);
- a Sankey (the income flow) is two tables: one row per link (from, to, the
  amount) and one row per node (its amount as filed or derived, and the
  source the hover gives: XBRL tag and accession, or the formula);
- a 3D surface or a heatmap (the DCF card's WACC by exit multiple grid) is
  a grid: one row per y value, one column per x value;
- a trace drawn only for layout (hoverinfo 'skip': the football field's
  invisible row markers, the waterfall's value labels) is left out, since it
  repeats what the bars carry.

Every cell keeps the exact plotted number in data-value and shows it rounded
to the chart's decimals; a missing value reads 'not available'. The table is
built only while its <details> is open, so a closed toggle costs nothing when
a slider moves.
"""

from __future__ import annotations

import html as h
import math
import re
from dataclasses import dataclass, field

from dash import Input, Output, dcc, html

from ..queries import NOT_AVAILABLE


@dataclass(frozen=True)
class ChartSpec:
    title: str                      # the chart's name, also in the toggle's label
    source: str                     # where the numbers come from
    category: str                   # header of the x column (or of a bar's label)
    unit: str                       # unit of the plotted values, in the headers
    decimals: int = 2
    # Units that differ by trace name prefix (the price chart's RSI).
    units_by_name: dict = field(default_factory=dict)
    # Horizontal bars: headers of `base` and `x`, and hover fields to show
    # as (customdata index, header) pairs.
    base_label: str = "Starts at"
    length_label: str = "Length"
    extras: tuple = ()
    # 3D charts: headers of the x, y and z values.
    axes3d: tuple = ()
    # Scatter of companies (the Screener's): one row per point, x and y named
    # by the axis titles, the label column from customdata[label_index].
    points: bool = False
    label_index: int = 0
    # Horizontal bars stacked into a total: one row per bar, one column per part.
    stacked: bool = False


SEC_SOURCE = ("SEC EDGAR XBRL company facts of each 10-K (and 10-Qs for the TTM), as stored "
              "with their accession numbers; the tag, accession and derivation of each point "
              "are in the Source column.")
QUARTER_SOURCE = ("mart.fundamentals_quarterly: each 10-Q's three-month figures (or the "
                  "difference of two year-to-date figures), and the fourth quarter as the 10-K "
                  "year minus the three 10-Qs; the tag, accession and formula of each point are "
                  "in the Source column.")
RATIO_SOURCE = ("The ratio marts (dbt models over the SEC EDGAR XBRL facts of each 10-K); "
                "each ratio's formula is in the Compare table above.")

CHARTS: dict[str, ChartSpec] = {
    "chart": ChartSpec(
        "Price chart", "Daily open, high, low and close from the Yahoo Finance chart endpoint "
        "(stocks and ETFs) or Binance (crypto pairs, in USDT), as stored with their retrieval "
        "date; SMA, Bollinger bands, RSI and MACD computed from the closes by indicators.py.",
        "Date", "US$", units_by_name={"RSI": "0 to 100"}),
    "trend-revenue": ChartSpec("Revenue by fiscal year", SEC_SOURCE, "Period", "US$ millions",
                               0, extras=((2, "Source"),)),
    "trend-operating_income": ChartSpec("Operating income by fiscal year", SEC_SOURCE, "Period",
                                        "US$ millions", 0, extras=((2, "Source"),)),
    "trend-free_cash_flow": ChartSpec("Free cash flow by fiscal year", SEC_SOURCE, "Period",
                                      "US$ millions", 0, extras=((2, "Source"),)),
    "trend-margins": ChartSpec("Margins by fiscal year", SEC_SOURCE, "Period", "% of revenue",
                               extras=((2, "Source"),)),
    "qtrend-revenue": ChartSpec("Revenue by fiscal quarter", QUARTER_SOURCE, "Quarter",
                                "US$ millions", 0, extras=((2, "Source and growth"),)),
    "qtrend-operating_income": ChartSpec("Operating income by fiscal quarter", QUARTER_SOURCE,
                                         "Quarter", "US$ millions", 0,
                                         extras=((2, "Source and growth"),)),
    "qtrend-free_cash_flow": ChartSpec("Free cash flow by fiscal quarter", QUARTER_SOURCE,
                                       "Quarter", "US$ millions", 0,
                                       extras=((2, "Source and growth"),)),
    "qtrend-margins": ChartSpec("Margins by fiscal quarter", QUARTER_SOURCE, "Quarter",
                                "% of revenue", extras=((2, "Source"),)),
    "qtrend-growth": ChartSpec("Revenue growth on the same quarter a year earlier",
                               QUARTER_SOURCE, "Quarter", "%", 1),
    "bridge": ChartSpec("Revenue to free cash flow bridge", SEC_SOURCE, "Line", "US$ millions", 0,
                        base_label="Bar starts at", length_label="Amount",
                        extras=((0, "Line as filed"), (2, "Source"))),
    "income-flow": ChartSpec("Income flow from revenue to net income", SEC_SOURCE, "Line",
                             "US$ millions", 0),
    "dcf-football": ChartSpec(
        "Football field: value per share by method", "The DCF across its 25-cell sensitivity "
        "grid; the five nearest peers' EV/Revenue, EV/EBIT, EV/EBITDA and P/E from their latest "
        "10-K and close, bridged to a value per share; the warranted EV/EBIT and P/E of "
        "mart.warranted_multiples through the same bridge; the 52-week range from the stored "
        "daily highs and lows.", "Method", "US$ per share", base_label="Low",
        length_label="High minus low", extras=((1, "High"), (2, "Basis"))),
    "dcf-tornado": ChartSpec(
        "Tornado: effect of each assumption on value per share", "The DCF recomputed with one "
        "assumption at each end of its step and the rest at the sliders (valuation.tornado).",
        "Assumption (range)", "US$ per share", base_label="Base case value",
        length_label="Change from base", extras=((0, "Input"), (1, "Value at this input"))),
    "dcf-sim-hist": ChartSpec(
        "Monte Carlo: distribution of value per share", "10,000 DCFs (valuation.simulate, seed "
        "163) with revenue growth, operating margin, reinvestment rate, WACC and terminal growth "
        "drawn from triangles between the ranges in the table beside, the rest at the sliders; "
        "the bins run from the 1st to the 99th percentile of the runs, the cumulative share is "
        "of all runs.", "Bin centre (US$ per share)", "% of runs", extras=((0, "Bin"),)),
    "dcf-sim-contrib": ChartSpec(
        "Monte Carlo: rank correlation of each input with the value", "Spearman's rank "
        "correlation of each input's 10,000 draws with the 10,000 values (valuation.simulate).",
        "Input", "-1 to 1", base_label="From", length_label="Rank correlation",
        extras=((0, "Range drawn"), (1, "Direction"))),
    "dcf-attribution": ChartSpec(
        "Waterfall: from the default DCF value to the value at the sliders", "The DCF "
        "(valuation.dcf) at every combination of the moved assumptions, each at its default or "
        "its slider value; each step is that assumption's Shapley value (valuation.attribution).",
        "Step", "US$ per share", base_label="Starts at", length_label="Change",
        extras=((0, "Default"), (1, "At the slider"), (2, "Value after this step"))),
    "ri-attribution": ChartSpec(
        "Waterfall: from the default residual income value to the value at the sliders", "The "
        "residual income model (valuation.residual_income) at every combination of the moved "
        "assumptions; each step is that assumption's Shapley value (valuation.ri_attribution).",
        "Step", "US$ per share", base_label="Starts at", length_label="Change",
        extras=((0, "Default"), (1, "At the slider"), (2, "Value after this step"))),
    "dcf-beta": ChartSpec(
        "Beta: monthly returns of the stock against SPY", "The last stored close of each month "
        "(Yahoo Finance, split-adjusted, without dividends) of the stock and SPY; each month's "
        "return is that close over the previous month's, minus 1. The fitted line and its 95% "
        "band are the least-squares regression of the 60 returns (valuation.estimate_beta).",
        "Month", "%", points=True),
    "rates-curve": ChartSpec(
        "Treasury par yield curve on three dates", "The US Treasury's daily par yield curve "
        "files (yield_curve_<year>.csv), as stored with their retrieval date; a date the bond "
        "market was closed takes the latest curve before it.", "Maturity (years)", "%",
        extras=((0, "Tenor"),)),
    "rates-history": ChartSpec(
        "10-year and 2-year yields, their spread and the DCF value by month end", "The US "
        "Treasury's daily par yield curve files on the last bond market business day of each "
        "month (bond_calendar.py; the running month at its latest curve); the DCF value is "
        "valuation.dcf at each month end's 10-year yield with every other assumption at the "
        "sliders (valuation.value_at_rates).", "Month end", "%",
        units_by_name={"Spread": "percentage points", "DCF value": "US$ per share"},
        extras=((0, "Note"),)),
    "countries-chart": ChartSpec(
        "3-month and 10-year rates of nine countries against the United States",
        "mart.macro_monthly at its newest month end: monthly averages of 3-month interbank rates "
        "and 10-year government yields, OECD data via FRED and, where FRED's copy has stopped, "
        "from the OECD data API; the series of each rate (data/reference/macro_series.csv), the "
        "day it became known and its age are in the Source columns.", "Country",
        "percentage points", extras=((0, "Rate"), (1, "US rate"), (2, "Month"),
                                     (3, "Source and age"))),
    "cur-heat": ChartSpec(
        "Points of each currency by factor", "mart.currency_factors (dbt) over the macro layer: each "
        "factor's z-score across the currencies that have it, times its sign, held at the limit. The "
        "values, averages and published figures are in the tables of 'The working'.", "Currency",
        "points"),
    "cur-rank": ChartSpec(
        "Scores ranked, with each factor's part", "mart.currency_factors and mart.currency_scores (dbt): "
        "points divided by the number of factors the currency has; the parts add up to the score.",
        "Currency", "part of the score", 3, stacked=True),
    "cur-history": ChartSpec(
        "Score and its parts by month end", "mart.currency_factors and mart.currency_scores (dbt): every "
        "month end since January 2015, each on the figures known that day.", "Month end",
        "part of the score", 3),
    "ct-equity": ChartSpec(
        "Score test: equity at the cost set and at twice the cost", "currency_backtest.py on "
        "mart.currency_scores and the H.10 rates of staging.stg_macro_values: $10,000 plus exchange rate gains "
        "and interest less cost at each daily rate, before the sealed months.", "Date", "US$"),
    "ct-drawdown": ChartSpec(
        "Score test: drawdown and the days the brake was reached", "The equity of the chart above over its "
        "highest earlier value, minus 1 (currency_backtest.py).", "Date", "%",
        extras=((0, "Brake"),)),
    "ct-split": ChartSpec(
        "Score test: gain by year, split into exchange rate, interest and cost", "The ledger's three parts "
        "added up by the year a position was closed (currency_backtest.py).", "Year", "US$"),
    "ct-chance": ChartSpec(
        "Score test: Sharpe ratios of 1,000 random rankings", "currency_chance.py: each month's currencies in a "
        "random order (seed 211), run through the same simulation at the cost set. One bin starts exactly at the "
        "score's own Sharpe ratio.", "Bin centre (Sharpe ratio a year)", "random rankings", 0,
        extras=((0, "Bin"), (1, "Against the score"))),
    "dcf-surface": ChartSpec(
        "3D view: value per share", "The DCF (valuation.dcf) at every pair of the two inputs "
        "with the other sliders held; the price plane is the latest stored close.",
        "", "US$ per share", axes3d=("x", "y", "Value per share (US$)")),
    "dcf-exit-grid": ChartSpec(
        "Value per share, WACC by exit multiple", "The DCF's years 1-5 (valuation.dcf) plus a "
        "terminal value of the exit multiple x year-5 EBITDA (valuation.exit_sensitivity); the "
        "centre column is the five nearest peers' median EV/EBITDA from their latest 10-K and "
        "close.", "", "US$ per share"),
    "projection-chart": ChartSpec(
        "Cash, debt and equity by year", "The latest 10-K's balance sheet (SEC EDGAR XBRL, as "
        "stored with its accession) and the five years projected from the DCF's assumptions "
        "(projection.py); the statements and each assumption's source are in the table below "
        "the chart.", "Fiscal year", "US$ millions", 0, extras=((0, "Basis"),)),
    "history-chart": ChartSpec(
        "Valuation history by month end", "mart.multiples_history: the last stored close of "
        "each month (Yahoo Finance), the 10-K and 10-Q figures (SEC EDGAR XBRL) and the "
        "cover-page share count filed by that day, the split factor from the stored split "
        "events; the median and percentiles are of the month ends shown.",
        "Month end", "times", extras=((0, "Period of the figures"), (1, "Note"))),
    "dupont-chart": ChartSpec(
        "Return on equity and its DuPont parts by period", "mart.ratios_dupont: the SEC EDGAR "
        "XBRL figures of each 10-K (and the latest four 10-Q quarters for the TTM), net income, "
        "revenue, operating and pre-tax income over the period, total assets and equity "
        "averaged over the period end and one year earlier; the formula, or why a part is not "
        "available, is in each Note column.", "Period", "",
        units_by_name={"Return on equity": "%", "Net margin": "%", "Operating margin": "%",
                       "Asset turnover": "times", "Equity multiplier": "times",
                       "Tax burden": "ratio", "Interest burden": "ratio"},
        decimals=3, extras=((2, "Note"),)),
    "wc-chart": ChartSpec(
        "Days sales, inventory and payables outstanding and the cash conversion cycle by "
        "fiscal year", "mart.working_capital: receivables, inventory and payables at each 10-K's "
        "year end averaged with the year before, over the year's revenue (receivables) or cost "
        "of revenue (inventory and payables), x 365 (SEC EDGAR XBRL); payables are drawn below "
        "zero. The formula and tags, or why a value is not available, are in each Note column.",
        "Fiscal year", "days", 1, extras=((2, "Note"),)),
    "seg-chart": ChartSpec(
        "Revenue by segment, product or geography by fiscal year", "stg_segment_revenue and "
        "mart.segment_revenue: the revenue facts each 10-K's own XBRL instance tags on the "
        "business segment, product or service, or geographical axis (segments.py), the latest "
        "10-K that prints a year giving its split, against the consolidated revenue of the "
        "year (SEC EDGAR XBRL). The share, growth, XBRL tag and accession of each value are in "
        "the extra columns.", "Fiscal year", "US$ millions", 0,
        extras=((2, "Share"), (3, "Growth or parts"), (4, "Source"))),
    "seg-fx": ChartSpec(
        "Change in each country's revenue: exchange rate and local-currency sales",
        "mart.currency_effects: the geography revenue of each 10-K's own XBRL instance (SEC EDGAR) "
        "times the fiscal year's average of the US Treasury Reporting Rates of Exchange (Fiscal Data "
        "API, mart.fiscal_year_rates). Local-currency sales are the change in local revenue at the "
        "earlier year's average rate; the exchange rate is the rest. Arithmetic on published rates, "
        "assuming sales in the local currency; not the company's own constant-currency figure.",
        "Country", "US$ millions", 1, base_label="From", length_label="Part of the change",
        extras=((2, "Change in revenue"), (3, "Average rates"), (4, "Rates, year before"),
                (5, "Rates, this year"), (6, "Source"))),
    "seg-margin": ChartSpec(
        "Segment margin by fiscal year", "mart.segment_profit: each business segment's profit "
        "(operating income, else income before tax, else net income) over its revenue, both as "
        "the latest 10-K that prints the year tags them on the business segment axis "
        "(segments.py), and the whole company's profit over its revenue (SEC EDGAR XBRL). The "
        "amounts, XBRL tag and accession, or why a year has no margin, are in the extra columns.",
        "Fiscal year", "%", 1, extras=((2, "Amounts"), (3, "Source"))),
    "seg-mix": ChartSpec(
        "Each segment's share of revenue and of profit", "mart.segment_profit: the segment's "
        "revenue and profit in the latest fiscal year with both, each over the sum of the "
        "business segments (before corporate costs and eliminations), from one 10-K (SEC EDGAR "
        "XBRL).", "Segment", "%", 1, length_label="Share",
        extras=((2, "Amounts"), (3, "Source"))),
    "ca-chart": ChartSpec(
        "Where operating cash flow went by fiscal year", "mart.capital_allocation: capex, "
        "acquisitions, dividends, buybacks, net debt issued (sign turned) and the change in cash "
        "as each 10-K's cash flow statement tags them (SEC EDGAR XBRL), an untagged line counted "
        "as 0, and Other = operating cash flow less those six. The tag and accession of each "
        "value, or why a year has no split, are in each Note column.",
        "Fiscal year", "US$ millions", 0, extras=((2, "Note"),)),
    "ca-totals": ChartSpec(
        "Ten-year totals as a share of operating cash flow", "mart.capital_allocation: each "
        "part summed over the last ten fiscal years with a split, over the operating cash flow "
        "of the same years (SEC EDGAR XBRL).", "Part", "% of operating cash flow", 1,
        extras=((2, "Ten-year total"), (3, "Note"))),
    "ca-yield": ChartSpec(
        "Dividend, buyback, issuance and shareholder yield by fiscal year", "mart.capital_allocation: "
        "dividends, buybacks and cash from shares issued (SEC EDGAR XBRL) over the market value "
        "of equity at the month end nearest the fiscal year end (mart.multiples_history: Yahoo "
        "Finance close x the cover-page share count filed by then); issuance is drawn below "
        "zero. The formula and sources, or why a yield is not available, are in each Note column.",
        "Fiscal year", "%", 2, extras=((2, "Note"),)),
    "credit-chart": ChartSpec(
        "Interest coverage by fiscal year against the rating bands", "mart.credit_metrics: "
        "operating income (EBIT) / interest expense from each 10-K (SEC EDGAR XBRL), drawn "
        "between -2x and 12x (a coverage beyond is drawn at the edge; its own value is in the "
        "Coverage column), and the rating and default spread it maps to in Damodaran's table for "
        "large non-financial firms (data/reference/coverage_ratings.csv).",
        "Fiscal year", "x, as drawn", 2, extras=((1, "Coverage"), (2, "Rating"), (3, "Note"))),
    "ep-chart": ChartSpec(
        "ROIC and WACC by fiscal year", "mart.economic_profit: ROIC = operating income x (1 - "
        "income tax / income before tax) over average invested capital (equity + debt - cash) "
        "from each 10-K (SEC EDGAR XBRL); WACC = the DCF's default rules on the 10-year Treasury "
        "yield, 60-month beta on SPY, close and cover-page count dated on or before the fiscal "
        "year end. The shading between the lines is drawn from the same values.",
        "Fiscal year", "%", 2, extras=((0, "Period"), (2, "Note"))),
    "scr-scatter": ChartSpec(
        "Screener scatter by SIC division", "The screener's rows for the filters set: the ratio "
        "marts (latest fiscal year or TTM, SEC EDGAR XBRL) and mart.valuation_snapshot (the "
        "latest stored close); the division medians are of the plotted companies, the regression "
        "line and its 95% band from mart.warranted_fits. Percent "
        "metrics are in percent, multiples in times.", "Ticker", "", points=True,
        extras=((1, "Company or median"), (4, "Horizontal formula"), (5, "Vertical formula"))),
    "wl-corr": ChartSpec(
        "Correlation of daily returns", "mart.total_return_index (the stored daily closes, "
        "dividends reinvested at the ex-date close): CORR of the two symbols' daily log returns "
        "on the dates both trade, each return from the previous common date (risk.py); a pair "
        "with fewer than 60 common returns is not available.", "Symbol", "-1 to 1"),
    "wl-drawdown": ChartSpec(
        "Total return index and drawdown", "mart.total_return_index (the stored daily closes, "
        "dividends reinvested at the ex-date close) over the window, rebased to 100 at its first "
        "close; the running high is MAX over every earlier close in the window and the drawdown "
        "is index / running high - 1 (risk.py).", "Date", "index, first close = 100",
        units_by_name={"Drawdown": "%"}),
    "rb-equity": ChartSpec(
        "Rule test: equity of the rule and of buy and hold", "rules_backtest.py on the stored daily "
        "prices and cash dividends (raw.prices, raw.dividends: Yahoo Finance for stocks and ETFs, "
        "Binance for crypto pairs, in USDT): cash plus the position at each close, after costs. "
        "Both start with the same cash; both are sold at the last close.",
        "Date", "US$", extras=((0, "Decided at this close"),)),
    "rb-drawdown": ChartSpec(
        "Rule test: drawdown of the rule and of buy and hold", "The equity of the chart above over "
        "its highest earlier close, minus 1 (rules_backtest.py).", "Date", "%"),
    "rb-chance": ChartSpec(
        "Rule test: Sharpe ratios of 1,000 random rules", "chance.py: random long-or-cash rules "
        "(seed 188) with about the rule's trades and closes held, run through rules_backtest.py's "
        "simulation on the same stored prices before the holdout, at the cost set. One bin starts "
        "exactly at the rule's own Sharpe ratio.", "Bin centre (Sharpe ratio a year)",
        "random rules", 0, extras=((0, "Bin"), (1, "Against the rule"))),
    "sb-values": ChartSpec(
        "Screen test: value of each third and of all ranked companies", "mart.screen_months (dbt: the "
        "ranking of mart.multiples_history and the total returns of mart.total_return_index, so SEC "
        "filings and Yahoo Finance prices and dividends) compounded from 100 less the cost by "
        "screen_backtest.py; one mark a month, on the first trading day.", "Date",
        "start = 100", 1),
    "sb-gap": ChartSpec(
        "Screen test: cheapest third less most expensive third by year", "The returns after costs of "
        "the chart above, compounded over the months that start in each year; the gap is one less "
        "the other.", "Year", "percentage points", 1,
        extras=((0, "Cheapest third"), (1, "Most expensive third"), (2, "Months"))),
    "cmp-index": ChartSpec("Revenue, indexed to the first common year", RATIO_SOURCE,
                           "Fiscal year", "index, first common year = 100", 1,
                           extras=((0, "Revenue"),)),
}
for _key, _label in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
                     ("net_margin", "Net margin"), ("roe", "Return on equity"),
                     ("roic", "Return on invested capital")):
    CHARTS[f"cmp-{_key}"] = ChartSpec(f"{_label} by fiscal year", RATIO_SOURCE, "Fiscal year", "%",
                                      extras=((0, "Fiscal year"),))


# ------------------------------------------------------------------ cells

def _clean(text, br: str = "; ") -> str:
    """Hover text as plain text: <br> becomes '; ' (an axis label's line
    break a space), other tags go."""
    s = re.sub(r"<br\s*/?>", br, str(text))
    return re.sub(r"<[^>]+>", "", s)


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _num(v, decimals: int) -> str:
    if not is_number(v):
        return f'<td class="na-value" data-value="">{NOT_AVAILABLE}</td>'
    return f'<td class="text-end" data-value="{v!r}">{v:,.{decimals}f}</td>'


def _text(v) -> str:
    return f"<td>{h.escape(_clean(v))}</td>" if v is not None else "<td></td>"


def _cell(v, decimals: int) -> str:
    """A hover field: a number formatted like the plotted values, else text."""
    return _num(v, decimals) if is_number(v) else _text(v)


def _row_head(v) -> str:
    return f'<th scope="row">{h.escape(_clean(v, " "))}</th>'


def _col_heads(names: list[str]) -> str:
    return "<tr>" + "".join(f'<th scope="col">{h.escape(n)}</th>' for n in names) + "</tr>"


def _table(caption: str, heads: list[str], rows: list[str]) -> str:
    return (f'<table class="table table-sm fin-table chart-data-table">'
            f"<caption>{h.escape(caption)}</caption><thead>{_col_heads(heads)}</thead>"
            f"<tbody>{''.join(rows)}</tbody></table>")


# ------------------------------------------------------------------ traces to tables

def _shown(trace: dict) -> bool:
    return trace.get("hoverinfo") != "skip" and trace.get("visible", True) is not False


def _horizontal(trace: dict) -> bool:
    if trace.get("orientation") == "h":
        return True
    ys, xs = trace.get("y") or [], trace.get("x") or []
    return (trace.get("type", "scatter") == "scatter" and bool(ys)
            and all(isinstance(y, str) for y in ys) and not all(isinstance(x, str) for x in xs))


def _unit(spec: ChartSpec, name: str) -> str:
    return next((u for p, u in spec.units_by_name.items() if name.startswith(p)), spec.unit)


def _name(trace: dict, i: int) -> str:
    return trace.get("name") or f"Series {i + 1}"


def _wide(spec: ChartSpec, traces: list[tuple[int, dict]]) -> str:
    """Traces on one shared x: x, then each trace's values (and hover fields)."""
    xs = traces[0][1]["x"]
    heads, columns = [spec.category], []
    for i, t in traces:
        name = _name(t, i)
        if t.get("type") == "candlestick":
            for k in ("open", "high", "low", "close"):
                heads.append(f"{name} {k} ({_unit(spec, name)})")
                columns.append(("num", t[k]))
            continue
        heads.append(f"{name} ({_unit(spec, name)})")
        columns.append(("num", t["y"]))
        for idx, label in spec.extras:
            cd = t.get("customdata")
            if cd is not None:
                heads.append(f"{name}: {label}" if len(traces) > 1 else label)
                columns.append(("text", [c[idx] if c else None for c in cd]))
    rows = []
    for r, x in enumerate(xs):
        cells = [_row_head(x)]
        for kind, values in columns:
            v = values[r] if r < len(values) else None
            cells.append(_num(v, spec.decimals) if kind == "num" else _cell(v, spec.decimals))
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return _table(spec.title, heads, rows)


def _bars(spec: ChartSpec, traces: list[tuple[int, dict]]) -> str:
    """Horizontal bars and points: one row per bar, all traces in one table."""
    heads = ["Series", spec.category, f"{spec.base_label} ({spec.unit})",
             f"{spec.length_label} ({spec.unit})"] + [label for _, label in spec.extras]
    rows = []
    for i, t in traces:
        n = len(t["y"])
        base = t.get("base")
        bases = base if isinstance(base, list) else [base] * n
        cd = t.get("customdata") or [None] * n
        for r in range(n):
            if t.get("type") == "bar":
                nums = [_num(bases[r] if base is not None else 0, spec.decimals),
                        _num(t["x"][r], spec.decimals)]
            else:      # a point: where it sits, with no length
                nums = [_num(t["x"][r], spec.decimals), "<td></td>"]
            extras = [_cell(cd[r][idx] if cd[r] and idx < len(cd[r]) else None, spec.decimals)
                      for idx, _ in spec.extras]
            rows.append("<tr>" + _text(_name(t, i)) + _row_head(t["y"][r]) + "".join(nums)
                        + "".join(extras) + "</tr>")
    return _table(spec.title, heads, rows)


def _stacked(spec: ChartSpec, traces: list[tuple[int, dict]]) -> str:
    """Stacked horizontal bars: each part and the total side by side, a
    missing part "not available". Every trace lists the same bars in order."""
    heads = [spec.category] + [f"{_name(t, i)} ({spec.unit})" for i, t in traces]
    rows = ["<tr>" + _row_head(y) + "".join(_num(t["x"][r], spec.decimals) for _, t in traces) + "</tr>"
            for r, y in enumerate(traces[0][1]["y"])]
    return _table(spec.title, heads, rows)


def _surface(spec: ChartSpec, scene: dict, i: int, t: dict) -> str:
    xt, yt = _axis_title(scene, "xaxis"), _axis_title(scene, "yaxis")
    heads = [f"{yt} (rows) by {xt} (columns)"] + [f"{x:,.2f}" for x in t["x"]]
    rows = ["<tr>" + _row_head(f"{y:,.2f}") + "".join(_num(v, spec.decimals) for v in zrow)
            + "</tr>" for y, zrow in zip(t["y"], t["z"])]
    return _table(f"{spec.title}: {_name(t, i)}, {spec.unit}", heads, rows)


def _points3d(spec: ChartSpec, scene: dict, i: int, t: dict) -> str:
    heads = [_axis_title(scene, "xaxis"), _axis_title(scene, "yaxis"), _axis_title(scene, "zaxis")]
    rows = ["<tr>" + "".join(_num(v, spec.decimals) for v in (x, y, z)) + "</tr>"
            for x, y, z in zip(t["x"], t["y"], t["z"])]
    return _table(f"{spec.title}: {_name(t, i)}", heads, rows)


def _heatmap(spec: ChartSpec, layout: dict, i: int, t: dict) -> str:
    """A heatmap is a grid: one row per y value, one column per x value."""
    xt, yt = _axis_title(layout, "xaxis"), _axis_title(layout, "yaxis")
    heads = [f"{yt} (rows) by {xt} (columns)"] + [str(x) for x in t["x"]]
    rows = ["<tr>" + _row_head(str(y)) + "".join(_num(v, spec.decimals) for v in zrow)
            + "</tr>" for y, zrow in zip(t["y"], t["z"])]
    return _table(f"{spec.title}: {_name(t, i)}, {spec.unit}", heads, rows)


def _sankey(spec: ChartSpec, t: dict) -> list[str]:
    """A Sankey: its links (from, to, amount) and its nodes (amount as
    filed or derived, and where it came from), each from the trace itself."""
    node, link = t.get("node") or {}, t.get("link") or {}
    nodes = node.get("customdata") or []
    names = [c[0] for c in nodes]
    heads = ["From", "To", f"Amount ({spec.unit})"]
    rows = ["<tr>" + _row_head(names[s])
            + _text(names[d]) + _num(v, spec.decimals) + "</tr>"
            for s, d, v in zip(link.get("source") or [], link.get("target") or [],
                               link.get("value") or [])]
    links = _table(f"{spec.title}: links", heads, rows)
    heads = [spec.category, f"Amount drawn ({spec.unit})", "As filed or derived", "Source"]
    rows = ["<tr>" + _row_head(c[0]) + _num(c[1], spec.decimals) + _text(c[3]) + _text(c[2])
            + "</tr>" for c in nodes]
    return [links, _table(f"{spec.title}: nodes", heads, rows)]


def _axis_title(scene: dict, axis: str) -> str:
    title = (scene.get(axis) or {}).get("title")
    return (title.get("text") if isinstance(title, dict) else title) or axis[0]


def _scatter_points(spec: ChartSpec, layout: dict, traces: list[tuple[int, dict]]) -> str:
    """A scatter of labelled points: a row per point of every trace, with
    the trace's name, the point's label (a point without one, such as the
    end of a median line, is headed by its trace's name, so no row header is
    empty) and both coordinates."""
    xt, yt = _axis_title(layout, "xaxis"), _axis_title(layout, "yaxis")
    heads = ["Series", spec.category, xt, yt] + [label for _, label in spec.extras]
    rows = []
    for i, t in traces:
        cd = t.get("customdata") or [None] * len(t["x"])
        for x, y, c in zip(t["x"], t["y"], cd):
            label = (c[spec.label_index] if c else "") or _name(t, i)
            extras = [_cell(c[idx] if c and idx < len(c) else None, spec.decimals)
                      for idx, _ in spec.extras]
            rows.append("<tr>" + _text(_name(t, i)) + _row_head(label)
                        + _num(x, spec.decimals) + _num(y, spec.decimals) + "".join(extras)
                        + "</tr>")
    return _table(spec.title, heads, rows)


def figure_tables(figure: dict | None, spec: ChartSpec) -> list[str]:
    """The HTML tables of one figure (as JSON, the form Dash passes back)."""
    if not figure:
        return []
    traces = [(i, t) for i, t in enumerate(figure.get("data") or []) if _shown(t)]
    if spec.points:
        return [_scatter_points(spec, figure.get("layout") or {}, traces)] if traces else []
    scene = (figure.get("layout") or {}).get("scene") or {}
    out, wide_groups, bars = [], [], []
    for i, t in traces:
        kind = t.get("type", "scatter")
        if kind == "sankey":
            out.extend(_sankey(spec, t))
        elif kind == "surface":
            out.append(_surface(spec, scene, i, t))
        elif kind == "heatmap":
            out.append(_heatmap(spec, figure.get("layout") or {}, i, t))
        elif kind == "scatter3d":
            out.append(_points3d(spec, scene, i, t))
        elif _horizontal(t):
            bars.append((i, t))
        else:
            group = next((g for g in wide_groups if g[0][1].get("x") == t.get("x")), None)
            if group is None:
                wide_groups.append([(i, t)])
            else:
                group.append((i, t))
    if bars:
        out.insert(0, (_stacked if spec.stacked else _bars)(spec, bars))
    out[:0] = [_wide(spec, g) for g in wide_groups]
    return out


def data_panel(figure: dict | None, spec: ChartSpec):
    """What the open toggle shows: the tables and the source line."""
    tables = figure_tables(figure, spec)
    if not tables:
        return html.P("This chart has no data to show.", className="small text-muted mb-0")
    return [dcc.Markdown("\n".join(tables), dangerously_allow_html=True,
                         className="chart-data-scroll table-responsive", dedent=False),
            html.P(["Source: ", spec.source], className="small text-muted mb-0")]


# ------------------------------------------------------------------ layout and callbacks

def data_toggle(graph_id: str) -> html.Details:
    """The 'Show data' toggle placed right under the graph `graph_id`."""
    spec = CHARTS[graph_id]
    return html.Details([
        html.Summary(["Show data", html.Span(f": {spec.title}", className="visually-hidden")],
                     id=f"{graph_id}-summary", className="small", n_clicks=0),
        html.Div(id=f"{graph_id}-data", className="chart-data-body"),
    ], id=f"{graph_id}-details", className="chart-data", open=False)


def graph_with_data(graph_id: str, config: dict) -> html.Div:
    return html.Div([dcc.Graph(id=graph_id, config=config), data_toggle(graph_id)])


def register(app) -> None:
    """One callback per chart: rebuild the table when the figure changes or
    the toggle opens; a closed toggle is emptied. Dash's Details does not
    report its open state back, so the clicks on its summary count: a click,
    or Enter or Space on the focused summary, toggles a <details>, and the
    toggle starts closed, so an odd count means open."""
    for graph_id, spec in CHARTS.items():
        @app.callback(Output(f"{graph_id}-data", "children"), Input(graph_id, "figure"),
                      Input(f"{graph_id}-summary", "n_clicks"))
        def _data(figure, clicks, spec=spec):
            return toggle_content(figure, clicks, spec)


def toggle_content(figure: dict | None, clicks: int | None, spec: ChartSpec):
    """The toggle's content: the tables while open (an odd number of clicks
    on the summary), nothing while closed."""
    return data_panel(figure, spec) if (clicks or 0) % 2 == 1 else None
