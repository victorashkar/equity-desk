"""The six key figures and the close at the top of the Company view.

    figure            value                                       source
    Market cap        latest close x cover-page shares            mart.valuation_snapshot
    Revenue growth    latest fiscal year on the year before       mart.ratios
    Operating margin  operating income / revenue, same year       mart.ratios
    ROIC              after-tax operating profit / (equity +      mart.ratios
                      debt - cash), same year
    P/E               latest close / diluted EPS of the 10-K      mart.valuation_snapshot
    DCF value         value per share at the default assumptions  valuation.dcf
                      (residual income for a bank, insurer or     (valuation.residual_income)
                      other finance filer), with its gap to the close

Nothing is worked out here that the cards below do not show as well: each
value is read from the mart or valuation function its card uses, so the band
and the cards cannot disagree. A figure with no value keeps None and gets a
reason that names the missing line; view_trace.check_header holds both, for
every company, to the raw filings and price files.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import valuation as val
from . import watchlist as wl
from .queries import fmt

LINE_WORDS = {"equity": "shareholders' equity", "pretax_income": "income before tax",
              "income_tax": "income tax expense", "eps_diluted": "diluted earnings per share",
              "long_term_debt": "long-term debt", "short_term_debt": "short-term debt"}
MARGIN_LINES = ("operating_income", "revenue")
ROIC_LINES = ("operating_income", "income_tax", "pretax_income", "equity", "long_term_debt",
              "short_term_debt", "cash")


@dataclass(frozen=True)
class Figure:
    key: str
    label: str
    value: float | None
    kind: str                    # unit, as queries.fmt
    period: str                  # what the value covers, printed under it
    source: str                  # formula and filings, in the hover
    reason: str | None = None    # why there is no value; None exactly when there is one
    gap: float | None = None     # the valuation's distance from the close, as a fraction

    @property
    def text(self) -> str:
        return f"${self.value:,.2f}" if self.kind == "usd_per_share" and self.value is not None \
            else fmt(self.value, self.kind)


@dataclass(frozen=True)
class Headline:
    ticker: str
    name: str
    sic: str | None
    sic_description: str | None
    close: float | None
    close_date: str | None
    change: float | None         # last close / previous stored close - 1
    previous_close: float | None
    previous_date: str | None
    figures: tuple[Figure, ...]


def word(line: str) -> str:
    return LINE_WORDS.get(line, line.replace("_", " "))


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _lines(con, ticker: str) -> tuple[int | None, dict, dict]:
    """The latest fiscal year, its lines and the lines of the year before."""
    cur = con.execute("SELECT * FROM mart.fundamentals_wide WHERE ticker = ? "
                      "ORDER BY fiscal_year DESC LIMIT 2", [ticker])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    if not rows:
        return None, {}, {}
    year = rows[0]["fiscal_year"]
    before = rows[1] if len(rows) > 1 and rows[1]["fiscal_year"] == year - 1 else {}
    return year, rows[0], before


def _filings(con, ticker: str, wanted: list[tuple[str, int]]) -> str:
    """'10-K 0000021344-26-000009': the filings behind the lines, newest first."""
    rows = con.execute(
        "SELECT DISTINCT accession, filed FROM staging.fundamentals WHERE ticker = ? AND "
        "(concept, fiscal_year) IN (SELECT unnest(?), unnest(?)) ORDER BY filed DESC, accession",
        [ticker, [c for c, _ in wanted], [y for _, y in wanted]]).fetchall()
    return "10-K " + ", ".join(a for a, _ in rows) if rows else "no filing"


def _ratio(con, ticker: str, year: int | None, key: str, label: str,
           lines: tuple[str, ...], now: dict, before: dict) -> Figure:
    row = con.execute("SELECT value, formula FROM mart.ratios WHERE ticker = ? AND fiscal_year = ? "
                      "AND ratio = ?", [ticker, year, key]).fetchone() if year else None
    if row is None:
        return Figure(key, label, None, "pct", "", "", "no 10-K figures are stored")
    value, formula = row
    fy = f"FY{year}"
    reason = None
    if value is None:
        gone = [word(k) for k in lines if now.get(k) is None]
        if gone:
            reason = f"the {fy} 10-K does not tag {_and(gone)}"
        elif key == "revenue_growth":
            reason = f"no FY{year - 1} revenue to compare with"
        else:
            reason = "its denominator is zero"
    wanted = [(k, year) for k in lines]
    if key == "revenue_growth":
        wanted.append(("revenue", year - 1))
    source = f"{formula}. {_filings(con, ticker, wanted)}"
    period = f"{fy} on FY{year - 1}" if key == "revenue_growth" else fy
    return Figure(key, label, value, "pct", period, source, reason)


def _market_cap(snap: dict | None) -> Figure:
    label = "Market cap"
    if snap is None:
        return Figure("market_cap", label, None, "usd", "", "", "no price is stored for this company")
    period = f"at the {snap['price_date']} close"
    if snap["market_cap"] is None:
        return Figure("market_cap", label, None, "usd", period, "",
                      "the filings tag no cover-page share count")
    source = (f"Close ${snap['price']:,.2f} x {fmt(snap['shares'], 'shares')} shares "
              f"(cover page, {snap['shares_as_of']})")
    if snap["shares_split_factor"] != 1.0:
        source += f" x {snap['shares_split_factor']:.4g} for the splits since"
    return Figure("market_cap", label, snap["market_cap"], "usd", period, source)


def _pe(con, ticker: str, snap: dict | None, year: int | None) -> Figure:
    if snap is None:
        return Figure("pe", "P/E", None, "x", "", "", "no price is stored for this company")
    fy = f"FY{snap['fiscal_year']}"
    if snap["pe"] is None:
        why = (f"the {fy} 10-K does not tag diluted earnings per share"
               if snap["eps_diluted"] is None else "diluted earnings per share are zero")
        return Figure("pe", "P/E", None, "x", f"{fy} EPS", "", why)
    source = f"Close ${snap['price']:,.2f} on {snap['price_date']} / {fy} diluted EPS " \
             f"{fmt(snap['eps_diluted'], 'usd_per_share')}"
    if snap["eps_split_factor"] != 1.0:
        source += f" / {snap['eps_split_factor']:.4g} for the splits since the 10-K"
    source += f". {_filings(con, ticker, [('eps_diluted', snap['fiscal_year'])])}"
    if snap["pe"] < 0:
        source += ". A loss: the multiple says nothing about how dear the share is"
    return Figure("pe", "P/E", snap["pe"], "x", f"{fy} EPS", source)


def _value(inputs: val.Inputs) -> Figure:
    """The DCF per share at the defaults, or residual income for a finance filer."""
    key, label = (("ri", "Residual income value") if inputs.is_financial else ("dcf", "DCF value"))
    value, reason, source = None, None, ""
    if inputs.is_financial:
        a = inputs.ri_assumptions({})
        if inputs.ri_missing:
            reason = "; ".join(inputs.ri_missing)
        elif a is None:
            reason = "no default for " + _and([s.label.lower() for s in val.RI_SPECS
                                               if inputs.ri_defaults[s.key].value is None])
        else:
            try:
                value = val.residual_income(inputs.book_equity, inputs.shares, a).per_share
                source = (f"Book equity plus the present value of returns above the cost of equity "
                          f"(ROE {a.roe:.1%}, cost of equity {a.cost_of_equity:.1%})")
            except ValueError as e:
                reason = str(e)
    elif inputs.base is None:
        reason = "the latest 10-K does not tag " + _and([word(m) for m in inputs.missing_base])
    else:
        a = inputs.assumptions({})
        if a is None:
            gone = [s.label.lower() for s in inputs.missing_assumptions({})]
            reason = ("no default for " + _and(gone) if gone else
                      "no Treasury yield is stored for the discount rate")
        else:
            try:
                value = val.dcf(inputs.base, a).per_share
                source = (f"Five years of free cash flow and a terminal value (growth "
                          f"{a.revenue_growth:.1%}, operating margin {a.operating_margin:.1%}, "
                          f"WACC {a.discount_rate:.1%}, terminal growth {a.terminal_growth:.1%})")
            except ValueError as e:
                reason = str(e)
    gap = value / inputs.price - 1 if value is not None and inputs.price else None
    if value is not None:
        source += (f", against the ${inputs.price:,.2f} close of {inputs.price_date}" if inputs.price
                   else ". No price is stored to compare it with")
        source += ". The assumptions are defaults to move, not a forecast"
    return Figure(key, label, value, "usd_per_share", "default assumptions", source, reason, gap)


def headline(con, ticker: str, inputs: val.Inputs | None = None) -> Headline:
    """Everything the band prints for one stored company."""
    name, sic, sic_text = con.execute(
        "SELECT name, sic, sic_description FROM raw.companies WHERE ticker = ?", [ticker]).fetchone()
    cur = con.execute("SELECT * FROM mart.valuation_snapshot WHERE ticker = ?", [ticker])
    row = cur.fetchone()
    snap = dict(zip([d[0] for d in cur.description], row)) if row else None
    year, now, before = _lines(con, ticker)
    q = wl.quote(con, ticker)
    day = q.changes["1d"] if q else None
    figures = (
        _market_cap(snap),
        _ratio(con, ticker, year, "revenue_growth", "Revenue growth", ("revenue",), now, before),
        _ratio(con, ticker, year, "operating_margin", "Operating margin", MARGIN_LINES, now, before),
        _ratio(con, ticker, year, "roic", "ROIC", ROIC_LINES, now, before),
        _pe(con, ticker, snap, year),
        _value(inputs or val.company_inputs(con, ticker)),
    )
    return Headline(ticker, name, sic, sic_text, q.last_close if q else None,
                    str(q.last_date) if q else None, day.pct if day else None,
                    day.base_close if day else None, str(day.base_date) if day else None, figures)
