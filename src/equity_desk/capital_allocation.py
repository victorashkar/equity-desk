"""Where the cash went: one company's capital allocation (mart.capital_allocation, issue 152).

Each fiscal year's operating cash flow split into what it paid for and where
the rest came from, as the cash flow statement tags them:

    operating cash flow = capex + acquisitions + dividends + buybacks
                          + debt repaid (net) + added to cash + other

Each named part is its tagged 10-K line; "debt repaid (net)" is the net debt
issued with its sign turned and "added to cash" is the statement's change in
cash, so both are negative in a year the company borrowed or drew its cash
down (a source of cash, drawn below zero). "Other" is what is left: shares
issued, purchases and sales of investments, asset sales, taxes paid on shares
withheld from employees, exchange rates and any line the company tags with
its own extension. It is the residual that makes the parts add up, shown and
never hidden.

The shareholder yield is what the owners received in the year over what
their shares were worth at the fiscal year end:

    shareholder yield = (dividends + buybacks - shares issued) / market value of equity

with the market value at the month end nearest the fiscal year end
(mart.multiples_history). This module gives each value its 10-K sources (tag
and accession) for the Company view's Capital allocation card, the
ten-year totals as shares of operating cash flow, and the sentence on the
latest fiscal year.
"""

from __future__ import annotations

from dataclasses import dataclass

from .queries import NOT_AVAILABLE, fmt


@dataclass(frozen=True)
class Bar:
    key: str             # the mart.capital_allocation column
    label: str           # legend, table and hover
    concept: str | None  # the 10-K line it is (None: the residual)
    sign: int            # the bar is sign x the line
    colour: str          # design token
    meaning: str         # one plain sentence


BARS: tuple[Bar, ...] = (
    Bar("to_capex", "Capex", "capex", 1, "chart-alloc-1",
        "Capital expenditure: cash spent on property, plant and equipment."),
    Bar("to_acquisitions", "Acquisitions", "acquisitions", 1, "chart-alloc-2",
        "Cash paid for businesses bought, net of the cash they held."),
    Bar("to_dividends", "Dividends", "dividends_paid", 1, "chart-alloc-3",
        "Dividends paid to shareholders."),
    Bar("to_buybacks", "Buybacks", "buybacks", 1, "chart-alloc-4",
        "Cash spent buying back the company's own shares."),
    Bar("to_debt", "Debt repaid, net", "net_debt_issued", -1, "chart-alloc-5",
        "Debt repaid less debt issued: below zero when the company borrowed more than it repaid."),
    Bar("to_cash", "Added to cash", "cash_change", 1, "chart-alloc-6",
        "The change in cash on the cash flow statement: below zero when cash was drawn down."),
    Bar("to_other", "Other (residual)", None, 1, "na",
        "Operating cash flow less the six lines: shares issued, investments bought and sold, "
        "asset sales, taxes on shares withheld, exchange rates and untagged lines."),
)
BY_KEY = {b.key: b for b in BARS}


@dataclass(frozen=True)
class Yield:
    key: str
    label: str
    formula: str


YIELDS: tuple[Yield, ...] = (
    Yield("dividend_yield", "Dividend yield", "dividends paid / market value of equity"),
    Yield("buyback_yield", "Buyback yield", "buybacks / market value of equity"),
    Yield("issuance_yield", "Issuance yield (subtracted)",
          "cash from shares issued / market value of equity"),
    Yield("shareholder_yield", "Shareholder yield",
          "(dividends + buybacks - shares issued) / market value of equity"),
)
YIELDS_BY_KEY = {y.key: y for y in YIELDS}
LINES = ("operating_cash_flow", "capex", "acquisitions", "dividends_paid", "buybacks",
         "net_debt_issued", "cash_change", "shares_issued")
LINE_LABELS = {"operating_cash_flow": "Operating cash flow", "capex": "Capital expenditure",
               "acquisitions": "Acquisitions", "dividends_paid": "Dividends paid",
               "buybacks": "Share repurchases", "net_debt_issued": "Net debt issued",
               "cash_change": "Change in cash", "shares_issued": "Shares issued"}
TOTAL_YEARS = 10


def fmt_usd(value: float | None) -> str:
    """'$12,715m', '-$8,483m', 'not available'."""
    return fmt(value, "usd")


def fmt_pct(value: float | None) -> str:
    """'2.8%', 'not available'."""
    return fmt(value, "pct")


def rows(con, ticker: str) -> list[dict]:
    """The company's mart.capital_allocation rows, by fiscal year."""
    cur = con.execute("SELECT * FROM mart.capital_allocation WHERE ticker = ? ORDER BY fiscal_year",
                      [ticker])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def sources(con, ticker: str) -> dict[tuple[str, int], tuple[str, str]]:
    """{(line, fiscal year): (tag or derivation formula, accession)} of the
    stored 10-K facts the split and the yields read."""
    return {(c, y): (tag, acc) for c, y, tag, acc in con.execute(
        "SELECT concept, fiscal_year, tag, accession FROM staging.fundamentals "
        "WHERE ticker = ? AND concept IN (SELECT unnest(?))", [ticker, list(LINES)]).fetchall()}


def source_text(src: dict, line: str, year: int) -> str:
    """'Capital expenditure FY2025: PaymentsToAcquirePropertyPlantAndEquipment,
    0000320193-26-000026', or that the line is not tagged."""
    tag, acc = src.get((line, year), (None, None))
    if tag is None:
        return f"{LINE_LABELS[line]} FY{year}: not tagged in the 10-K, counted as $0"
    return f"{LINE_LABELS[line]} FY{year}: {tag}, {acc}"


def bar_title(r: dict, key: str, src: dict) -> str:
    """What one bar of one year rests on, or why the year has no split."""
    if r["split_reason"] is not None:
        return f"{NOT_AVAILABLE}: {r['split_reason']}"
    b, y = BY_KEY[key], r["fiscal_year"]
    if b.concept is None:
        named = sum(r[k.key] for k in BARS if k.concept)
        return (f"Operating cash flow {fmt_usd(r['operating_cash_flow'])} less the six named "
                f"lines {fmt_usd(named)} = {fmt_usd(r[key])}. "
                + source_text(src, "operating_cash_flow", y))
    sign = "minus " if b.sign < 0 else ""
    return f"{b.meaning} {sign}" + source_text(src, b.concept, y)


def yield_title(r: dict, key: str, src: dict) -> str:
    """The formula, the figures and their sources, or why there is no yield."""
    if r[key] is None:
        return f"{NOT_AVAILABLE}: {r['yield_reason']}"
    y = r["fiscal_year"]
    market = (f"market value {fmt_usd(r['market_cap'])} = close ${r['close']:,.2f} on "
              f"{r['month_end']:%Y-%m-%d} x {r['shares'] * r['split_factor'] / 1e6:,.1f}m shares "
              f"(cover page, {r['shares_accession']})")
    lines = {"dividend_yield": ("dividends_paid",), "buyback_yield": ("buybacks",),
             "issuance_yield": ("shares_issued",),
             "shareholder_yield": ("dividends_paid", "buybacks", "shares_issued")}[key]
    return (f"{YIELDS_BY_KEY[key].formula}; {market}. "
            + "; ".join(source_text(src, line, y) for line in lines))


def ten_year(rs: list[dict]) -> dict:
    """The last ten (or fewer) fiscal years with a split: {"years": [...],
    "operating_cash_flow": total, "totals": {bar: total}, "shares": {bar:
    total / total operating cash flow}, "reason": None or why there are no
    shares}. The shares add up to 100% because the parts add up to operating
    cash flow in every year."""
    split = [r for r in rs if r["split_reason"] is None][-TOTAL_YEARS:]
    years = [r["fiscal_year"] for r in split]
    ocf = sum(r["operating_cash_flow"] for r in split) if split else None
    totals = {b.key: (sum(r[b.key] for r in split) if split else None) for b in BARS}
    if not split:
        reason = (rs[-1]["split_reason"] if rs else "no fiscal year stored")
    elif ocf <= 0:
        reason = (f"operating cash flow over FY{years[0]} to FY{years[-1]} is "
                  f"{fmt_usd(ocf)}, not positive")
    else:
        reason = None
    shares = {k: (None if reason else v / ocf) for k, v in totals.items()}
    return {"years": years, "operating_cash_flow": ocf, "totals": totals, "shares": shares,
            "reason": reason}


def span(years: list[int]) -> str:
    """'FY2016 to FY2025 (10 years)'."""
    if not years:
        return "no fiscal year"
    n = len(years)
    return f"FY{years[0]} to FY{years[-1]} ({n} year{'s' if n != 1 else ''})"


def summary(r: dict | None) -> str:
    """The latest fiscal year in one sentence."""
    if r is None:
        return "No fiscal year is stored for this company."
    y = r["fiscal_year"]
    if r["split_reason"] is not None:
        head = f"FY{y}: no split of operating cash flow ({r['split_reason']})."
    else:
        ocf = r["operating_cash_flow"]
        returned = r["to_dividends"] + r["to_buybacks"]
        reinvested = r["to_capex"] + r["to_acquisitions"]
        if ocf > 0:
            head = (f"FY{y}: of {fmt_usd(ocf)} of operating cash flow, "
                    f"{fmt_usd(reinvested)} ({fmt_pct(reinvested / ocf)}) went to capex and "
                    f"acquisitions and {fmt_usd(returned)} ({fmt_pct(returned / ocf)}) to "
                    "dividends and buybacks.")
        else:
            head = (f"FY{y}: operating cash flow was {fmt_usd(ocf)}; capex and acquisitions took "
                    f"{fmt_usd(reinvested)} and dividends and buybacks {fmt_usd(returned)}.")
    if r["shareholder_yield"] is None:
        return f"{head} Shareholder yield: {NOT_AVAILABLE} ({r['yield_reason']})."
    return (f"{head} Shareholder yield {fmt_pct(r['shareholder_yield'])} of the market value of "
            f"{fmt_usd(r['market_cap'])} on {r['month_end']:%Y-%m-%d}.")


def latest(con, ticker: str) -> dict | None:
    """The latest fiscal year's row."""
    rs = rows(con, ticker)
    return rs[-1] if rs else None
