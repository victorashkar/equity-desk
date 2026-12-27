"""The working capital cycle of one company (mart.working_capital, issue 151).

Days sales outstanding (DSO), days inventory outstanding (DIO), days payables
outstanding (DPO) and the cash conversion cycle, per fiscal year, as the
Company view's ratio table and its Working capital card show them: each value
with its formula and the 10-K lines behind it (tag and accession of both year
ends' balances and of the year's revenue or cost of revenue), or 'not
available' with the reason the mart gives.

    DSO = average receivables / revenue x 365
    DIO = average inventory / cost of revenue x 365
    DPO = average payables / cost of revenue x 365
    cash conversion cycle = DSO + DIO - DPO

The cycle is the number of days between paying suppliers and being paid by
customers: stock waits DIO days to be sold, the sale waits DSO days to be
collected, and the supplier is paid DPO days after delivering. Below zero,
suppliers are paid after the customers have paid.
"""

from __future__ import annotations

from dataclasses import dataclass

from .queries import NOT_AVAILABLE


@dataclass(frozen=True)
class Measure:
    key: str            # the mart.working_capital column
    label: str          # as the ratio table names it
    short: str          # in the chart's legend and hover
    formula: str        # with the us-gaap tags' concept names
    balance: str | None  # the balance sheet line it averages
    base: str | None     # the income statement line it divides by


MEASURES: tuple[Measure, ...] = (
    Measure("dso", "Days sales outstanding", "DSO",
            "average(accounts receivable this year end, last year end) / Revenue x 365",
            "receivables", "revenue"),
    Measure("dio", "Days inventory outstanding", "DIO",
            "average(inventory this year end, last year end) / Cost of revenue x 365",
            "inventory", "cost_of_revenue"),
    Measure("dpo", "Days payables outstanding", "DPO",
            "average(accounts payable this year end, last year end) / Cost of revenue x 365",
            "payables", "cost_of_revenue"),
    Measure("cash_conversion_cycle", "Cash conversion cycle", "Cycle",
            "DSO + DIO - DPO: days from paying suppliers to being paid by customers",
            None, None),
)
BY_KEY = {m.key: m for m in MEASURES}
REASON = {"dso": "dso_reason", "dio": "dio_reason", "dpo": "dpo_reason",
          "cash_conversion_cycle": "cycle_reason"}
LINES = ("receivables", "inventory", "payables", "revenue", "cost_of_revenue")
LINE_LABELS = {"receivables": "Accounts receivable", "inventory": "Inventory",
               "payables": "Accounts payable", "revenue": "Revenue",
               "cost_of_revenue": "Cost of revenue"}


def fmt_days(value: float | None) -> str:
    """'25.2 days', 'not available' for None."""
    return NOT_AVAILABLE if value is None else f"{value:,.1f} days"


def rows(con, ticker: str) -> list[dict]:
    """The company's mart.working_capital rows, by fiscal year."""
    cur = con.execute("SELECT * FROM mart.working_capital WHERE ticker = ? ORDER BY fiscal_year",
                      [ticker])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def sources(con, ticker: str) -> dict[tuple[str, int], tuple[str, str]]:
    """{(line, fiscal year): (tag, accession)} of the stored 10-K facts the
    measures read."""
    return {(c, y): (tag, acc) for c, y, tag, acc in con.execute(
        "SELECT concept, fiscal_year, tag, accession FROM staging.fundamentals "
        "WHERE ticker = ? AND concept IN (SELECT unnest(?))", [ticker, list(LINES)]).fetchall()}


def _line(src: dict, line: str, year: int) -> str:
    tag, acc = src.get((line, year), (None, None))
    return f"{LINE_LABELS[line]} FY{year}: {tag}, {acc}" if tag else ""


def value_title(r: dict, key: str, src: dict) -> str:
    """The hover title of one cell: the formula and the 10-K lines behind the
    value, or why it is not available."""
    m = BY_KEY[key]
    if r[key] is None:
        return f"{NOT_AVAILABLE}: {r[REASON[key]]}"
    y = r["fiscal_year"]
    if m.balance is None:
        return (f"{m.formula}: {r['dso']:,.1f} + {r['dio']:,.1f} - {r['dpo']:,.1f} "
                f"= {r[key]:,.1f} days")
    parts = [_line(src, m.balance, y), _line(src, m.balance, y - 1), _line(src, m.base, y)]
    return m.formula + ". Sources: " + "; ".join(p for p in parts if p)


def table_rows(con, ticker: str, years: list[int]) -> list[dict]:
    """The four rows the Company view's ratio table adds under the ratios:
    {"ratio", "label", "formula", "values": {year: (text, title)}}. A year
    the company has no row for reads 'not available'."""
    by_year = {r["fiscal_year"]: r for r in rows(con, ticker)}
    src = sources(con, ticker)
    out = []
    for m in MEASURES:
        values = {}
        for y in years:
            r = by_year.get(y)
            values[y] = ((NOT_AVAILABLE, f"{NOT_AVAILABLE}: no FY{y} row") if r is None
                         else (fmt_days(r[m.key]), value_title(r, m.key, src)))
        out.append({"ratio": m.key, "label": m.label, "formula": m.formula, "values": values})
    return out


def latest(con, ticker: str) -> dict | None:
    """The latest fiscal year's row."""
    rs = rows(con, ticker)
    return rs[-1] if rs else None
