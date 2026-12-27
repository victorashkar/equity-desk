"""Return on equity split into its DuPont parts (mart.ratios_dupont).

Three steps:  ROE = net margin x asset turnover x equity multiplier
Five steps:   ROE = tax burden x interest burden x operating margin
                    x asset turnover x equity multiplier

The mart holds every part per company and period (every fiscal year, the
latest TTM, the screener's calendar year) with its formula and, when it is
missing, the reason. This module reads it for the Company view's DuPont card
and answers the card's question: which part moved ROE most between the
earliest and the latest fiscal year?

Because ROE is a product, its log is a sum: ln ROE = ln part 1 + ln part 2 +
..., so the change in ln ROE from one year to another is exactly the sum of
the changes in the log of each part. Each part's log change is its share of
the move, whatever the order the parts are taken in. A log change needs a
part of the same sign in both years (the log of a negative ratio of the two
years does not exist): a part that changed sign is named and the split is
not made.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .queries import NOT_AVAILABLE


@dataclass(frozen=True)
class Part:
    key: str
    label: str
    kind: str          # "pct", "x" or "ratio" (a plain number, three decimals)
    steps: str         # "both", "three" or "five"
    meaning: str


PARTS = (
    Part("roe_three_step", "Return on equity", "pct", "both",
         "net income per dollar of average shareholders' equity"),
    Part("net_margin", "Net margin", "pct", "three",
         "net income per dollar of revenue"),
    Part("asset_turnover", "Asset turnover", "x", "both",
         "revenue per dollar of average total assets"),
    Part("equity_multiplier", "Equity multiplier", "x", "both",
         "average total assets per dollar of average equity: the leverage"),
    Part("tax_burden", "Tax burden", "ratio", "five",
         "the share of pre-tax income left after tax (and noncontrolling interests)"),
    Part("interest_burden", "Interest burden", "ratio", "five",
         "the share of operating income left after interest and other non-operating items"),
    Part("operating_margin", "Operating margin", "pct", "five",
         "operating income per dollar of revenue"),
)
PART = {p.key: p for p in PARTS}
THREE = ("net_margin", "asset_turnover", "equity_multiplier")
FIVE = ("tax_burden", "interest_burden", "operating_margin", "asset_turnover", "equity_multiplier")
ROE_FIVE = Part("roe_five_step", "Return on equity, five-step product", "pct", "five",
                "the five parts multiplied")

COLUMNS = ("ticker", "period", "period_type", "fiscal_year", "fiscal_quarter", "calendar_year",
           "period_end", "year_before_end", "revenue", "operating_income", "pretax_income",
           "net_income", "total_assets", "total_assets_year_before", "equity",
           "equity_year_before", "average_assets", "average_equity",
           *(p.key for p in PARTS), "roe_five_step",
           *(f"{p.key}_reason" for p in PARTS), "roe_five_step_reason",
           *(f"{p.key}_formula" for p in PARTS), "roe_five_step_formula",
           "negative_average_equity", "equity_note")


def rows(con, ticker: str) -> list[dict]:
    """The company's rows: fiscal years in order, then the TTM, then the
    calendar year."""
    order = "CASE period_type WHEN 'fiscal_year' THEN 0 WHEN 'ttm' THEN 1 ELSE 2 END"
    out = con.execute(f"SELECT {', '.join(COLUMNS)} FROM mart.ratios_dupont WHERE ticker = ? "
                      f"ORDER BY {order}, fiscal_year", [ticker]).fetchall()
    return [dict(zip(COLUMNS, r)) for r in out]


def fmt(value: float | None, kind: str) -> str:
    """A part as the card prints it: a percentage to one decimal, a multiple
    to two, a burden to three; 'not available' when missing."""
    if value is None:
        return NOT_AVAILABLE
    if kind == "pct":
        return f"{value * 100:,.1f}%"
    if kind == "x":
        return f"{value:,.2f}x"
    return f"{value:,.3f}"


def plotted(value: float | None, kind: str) -> float | None:
    """The value a chart draws: percentages in percent, the rest as is."""
    if value is None:
        return None
    return value * 100 if kind == "pct" else value


@dataclass(frozen=True)
class Attribution:
    """The log change of ROE from the earliest to the latest fiscal year with
    all the parts, split among the parts."""
    first: str | None                  # period labels, e.g. "FY2017"
    last: str | None
    steps: int                         # 5 or 3 (0 when there is no split)
    roe_first: float | None
    roe_last: float | None
    changes: tuple[tuple[str, float], ...]   # (part key, log change), largest move first
    reason: str | None                 # why there is no split, or None

    @property
    def total(self) -> float | None:
        if self.reason is not None:
            return None
        return math.log(self.roe_last / self.roe_first)

    @property
    def biggest(self) -> str | None:
        return self.changes[0][0] if self.changes else None


def attribute(fiscal: list[dict]) -> Attribution:
    """Split the change in ROE between the earliest and the latest fiscal
    year that have all three parts: by the five parts when both years have
    all five, else by the three."""
    have = [r for r in fiscal if r["period_type"] == "fiscal_year"
            and r["roe_three_step"] is not None]
    if len(have) < 2:
        return Attribution(None, None, 0, None, None, (),
                           "fewer than two fiscal years have all three parts")
    a, b = have[0], have[-1]
    keys = FIVE if a["roe_five_step"] is not None and b["roe_five_step"] is not None else THREE
    flipped = [PART[k].label.lower() for k in keys if a[k] * b[k] <= 0]
    if flipped:
        return Attribution(a["period"], b["period"], 0, a["roe_three_step"], b["roe_three_step"],
                           (), f"{', '.join(flipped)} changed sign between the two years, "
                               f"so the change cannot be split by logs")
    changes = sorted(((k, math.log(b[k] / a[k])) for k in keys), key=lambda kc: -abs(kc[1]))
    return Attribution(a["period"], b["period"], len(keys), a["roe_three_step"],
                       b["roe_three_step"], tuple(changes), None)


STEP_WORDS = {3: "three", 5: "five"}


def signed(x: float) -> str:
    return f"{x:+.3f}"


def attribution_text(att: Attribution) -> str:
    """The line under the chart: which part moved ROE most, with every part's
    log change and the check that they add up."""
    if att.reason is not None:
        if att.first is None:
            return f"Which part moved ROE: not available ({att.reason})."
        return (f"From {att.first} to {att.last} ROE went from {fmt(att.roe_first, 'pct')} to "
                f"{fmt(att.roe_last, 'pct')}; which part moved it is not available "
                f"({att.reason}).")
    top, top_change = att.changes[0]
    rest = "; ".join(f"{PART[k].label.lower()} {signed(c)}" for k, c in att.changes[1:])
    return (f"From {att.first} to {att.last} ROE went from {fmt(att.roe_first, 'pct')} to "
            f"{fmt(att.roe_last, 'pct')}, a log change of {signed(att.total)}. "
            f"{PART[top].label} moved it most ({signed(top_change)}); {rest}. "
            f"The {STEP_WORDS[att.steps]} log changes add up to the log change of ROE.")


def equity_text(rows_: list[dict]) -> str:
    """The periods on negative or partly negative equity, named."""
    negative = [r["period"] for r in rows_ if r["negative_average_equity"]]
    partly = [r["period"] for r in rows_ if r["equity_note"] and not r["negative_average_equity"]]
    out = []
    if negative:
        out.append(f"Average equity is negative in {_join(negative)}: the equity multiplier and "
                   "ROE take its sign there, so a profit shows as a negative return (the points "
                   "are drawn as crosses).")
    if partly:
        out.append(f"Equity is negative at one of the two balance sheet dates in "
                   f"{_join(partly)}: average equity is small, so the equity multiplier and ROE "
                   "are very large.")
    return " ".join(out)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
