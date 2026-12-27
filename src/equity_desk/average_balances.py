"""Average interest-earning assets, read from the average balance table a bank
prints in its 10-Ks: the latest, and for the ten banks whose latest 10-K has
one, the 10-Ks for fiscal 2019 to 2022 (library.build_earlier).

Why. A bank's net interest margin is net interest income divided by average
interest-earning assets (loans, securities, deposits at other banks, resale
agreements: the assets that earn interest). No filer tags that average in
XBRL, so the app's other bank ratio divides by average total assets instead,
which runs lower (Citigroup 2025: 2.39% against the 2.47% it prints). Banks do
print the figure, in the "average balances and interest rates" table of the
MD&A or the statistical supplement, and the filing library (library.py) holds
that text with its accession number and section. This module finds the table
in the stored passages and reads the row.

The rule, written so it can be checked by hand:
  1. Lines. The passages of the 10-K are read in order, line by line (a
     table row is one line, its cells joined by " | ").
  2. Row. The row whose label, without footnote marks such as "(e)" or
     "(1)", is "Total interest-earning assets", "Total interest earning
     assets" or "Total earning assets". When the label stands alone on its
     line, the cells are on the next line (American Express prints them so),
     and on up to two more lines right below that hold nothing but numbers,
     dashes and footnote marks (Goldman Sachs's 10-Ks for 2019 to 2021 print
     a row's latest year on one line and the earlier years on the next).
     Two other labels count:
       2a. "Interest-earning assets" (or "Interest earning assets"), the
           total as Goldman Sachs labels it, under its loans and "Other
           interest-earning assets" rows, with its cells on its own line or
           on the lines right below it that hold only numbers (a line with a
           label of its own below it means the label heads a block instead,
           as at Schwab).
       2b. "Total", when the nearest line above it that is labelled
           "Interest-earning assets" (or "Interest earning assets") stands
           alone as a heading with no cells, and no other line labelled
           "Total..." lies between them: Morgan Stanley heads the asset half
           of its table so and closes it with a bare "Total" row (its
           liabilities' "Total" has the assets' "Total" between it and the
           heading, so it is not read). Here the cells must be on the line.
  3. Header. The nearest line above the row whose cells are all years
     (after at most one leading label cell, as in "(Dollars in millions) |
     2025 | 2024 | 2023"); year-only lines next to each other count as one
     header (American Express prints its years on three lines, Goldman Sachs
     in its 2020 and 2021 10-Ks "2021" above "2020 | 2019").
  4. Table check. Between 15 lines above the header and the row a line
     reads "average" followed by "balance" (on the same or the next line),
     and "millions" (or "billions") gives the unit; without both the row is
     not used.
  5. Columns. With Y header years and N numeric cells on the row:
       * N = 3 x Y with distinct years: each year has an average balance,
         interest and yield, side by side (JPMorgan, Bank of America,
         Capital One, Schwab, American Express); the balance of the j-th
         year is cell 3j.
       * N = Y with each year repeated k times: the columns run measure by
         measure, every year's balance first, then interest, then rate
         (Citigroup); the balance of the j-th year is cell j.
       * N = Y with distinct years, and a line at most 3 lines above the
         header reads "average balance": the table prints only the average
         balances, with interest and rates in tables of their own below
         (Goldman Sachs); the balance of the j-th year is cell j.
     Any other shape is not used.
  6. The header's latest year must be the 10-K's fiscal year; the first row
     that passes 2 to 6 is the figure, and the other years the same row
     shows are kept too.
  7. Exhibit 13. When the 10-K's own document has no row that passes, the
     annual report exhibit of the same 10-K is read by the same rule, if the
     library holds one (library.py stores it for Wells Fargo, BNY,
     Progressive and IBM, which put their MD&A and statements there). A
     figure read from it names the exhibit and the exhibit's URL.
  8. Earlier years in a table of their own (BNY, Morgan Stanley). Below the
     first table, a later row that passes rules 2 to 5 adds its years when
     its header's latest year is the year just before the earliest year read
     so far (BNY's "Average balances and interest rates | 2023" table under
     its "2025 | 2024" one). A row whose years were read already, or whose
     latest year is not the one just before, adds nothing.
  9. Earlier years on a continued page (JPMorgan). A table whose header
     holds the fiscal year may continue, after a line that reads "(Table
     continued from previous page)", within 160 lines below its total row
     and before any other year header naming one of its years, on a page
     with an earlier year header ("2024 | 2023") and the same rows without
     their labels. Rows are matched by position, so both pages must print
     one row per line: every line with numbers between the first page's
     header and its total row holds exactly three cells per year, and the
     total is the k-th such line; on the continued page the k-th line with
     numbers after its header is the total, every one of the k lines holds
     three cells per year, and each year's balance on it must equal the sum
     of the k - 1 balances above it within (k - 1) / 2 (rounding to the
     printed million), so a table with subtotals or a row split over lines
     is refused. The continued years count under rule 8's order (latest
     first, no year read twice). JPMorgan's consolidated table splits rows
     over lines (a loan rate on a line of its own) and is refused; its U.S.
     and non-U.S. table, whose total is the same "Total interest-earning
     assets", passes.
  10. Years across 10-Ks. A 10-K prints its own year and the two before, so
     a year can be printed by up to three stored 10-Ks. For each company and
     fiscal year from 2019 (FIRST_YEAR) the figure of the newest 10-K (latest
     filing date) that prints the year is kept, as for every XBRL fact; an
     older 10-K's different value is kept in the file as "restated"
     (Citigroup 2020, $2,026,060m in its FY2020 10-K, $2,026,076m from its
     FY2021 10-K on; JPMorgan 2019, $2,345,491m in its FY2019 10-K,
     $2,345,279m later). A year from 2019 to a company's latest 10-K year that
     no stored 10-K prints is listed under "missing" with what the rule said
     on each 10-K that would print it.
A 10-K where no row passes in either document reads "not available":
Interactive Brokers prints its interest-earning balances with no total row,
and a total under any label not listed in rule 2 is not read.

Loans from an Exhibit 13 balance sheet. Wells Fargo tags its loans only by
portfolio (with a dimension), so the company facts hold no loans total for
it and provision to average loans was not available. Its Exhibit 13 prints
the consolidated balance sheet, and the loans line is read from it by a
second rule, applied only to the annual report exhibits in the library:
  B1. Heading: a line that reads "Consolidated Balance Sheet" (or "...Sheets")
      followed within 5 lines by a line that reads "Assets" (the contents
      page names the statement too, but no "Assets" line follows it there).
  B2. Years: every year (19xx or 20xx) in the lines between the heading and
      "Assets", in order ("Dec 31, | 2025 | Dec 31, | 2024" gives 2025,
      2024); the latest must be the 10-K's fiscal year, and "millions" in
      those lines gives the unit.
  B3. Row: the first line between "Assets" and the line labelled "Total
      assets" whose label, without a parenthetical ("(includes assets
      pledged as collateral of ...)") and footnote marks, is "loans" or
      "total loans"; when the label stands alone, the cells are on the next
      line. It must hold one amount per year, the j-th year's in cell j.
A loans figure read this way is used only where the company facts hold no
loans value for that company and year (dbt model fundamentals_wide), so the
tagged figure always wins: BNY's printed loans, $80,615m and $71,570m, equal
its tagged ones and are only a check of the rule.

Every figure keeps the accession, section, passage id and the line as
printed, so the evaluation suite (evaluation.table_checks) can find the line
in the passage again and read the same number from it.

Run:  python -m equity_desk.average_balances
      reads data/library, writes data/extract/average_balances.json
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from . import config
from .library import passage_files, read_passage_file

OUT_FILE = "average_balances.json"
CONCEPT = "average_interest_earning_assets"
LOANS_CONCEPT = "loans"
BALANCE_SHEET_HEADINGS = ("consolidated balance sheet", "consolidated balance sheets")
LOANS_LABELS = ("loans", "total loans")
ASSETS_WITHIN = 5          # lines from the balance sheet heading to "Assets"
TOTAL_LABELS = ("total interest-earning assets", "total interest earning assets",
                "total earning assets")
BARE_LABELS = ("interest-earning assets", "interest earning assets")   # rule 2a, and 2b's heading
BALANCE_ONLY_WITHIN = 3   # lines above the header searched for "average balance" (rule 5)
ROW_LINES = 3             # lines below a lone label read for its cells (rule 2)
HEADER_WINDOW = 80        # lines above the row searched for the year header
TABLE_WINDOW = 15         # lines above the header searched for "average balance" and the unit
CONTINUED_MARK = "(table continued from previous page)"
CONTINUED_WITHIN = 160    # lines after a total row searched for the continued page (rule 9)
FINANCE_SIC = (6000, 6799)
FIRST_YEAR = 2019         # the first fiscal year kept (rule 10)
EARLIER_DIR = "earlier"   # library.EARLIER_DIR: the banks' earlier 10-Ks

_FOOTNOTE = re.compile(r"(\s*\(\s*[a-z0-9]{1,2}\s*\))+$")
_YEAR = re.compile(r"^(19|20)\d\d$")
_NUMBER = re.compile(r"^\(?-?\$?\s*\(?([\d,]+(?:\.\d+)?)\)?\s*(%?)\)?$")
_PAREN = re.compile(r"\s*\([^)]*\)")
_ANY_YEAR = re.compile(r"\b((?:19|20)\d\d)\b")
_DASHES = {"—", "–", "-", "—", "n/a", "nm", "**"}


@dataclass(frozen=True)
class Figure:
    ticker: str
    fiscal_year: int
    value: float              # USD
    accession: str
    form: str
    filing_date: str
    report_date: str
    url: str
    section: str
    section_label: str
    passage_id: str           # the passage holding the row's numbers
    line: str                 # the row as printed (label and cells)
    header: str               # the year header as printed (its lines joined by a newline)
    layout: str               # "by year", "by measure" or "balance only"
    column: int               # 0-based index of the balance among the row's numeric cells
                              # (amounts and percentages; blanks, dashes and the label skipped)
    printed: str              # the cell as printed
    unit: int                 # 1_000_000 for "in millions"
    exhibit: str = ""         # "EX-13" when read from the annual report exhibit
    part: str = ""            # "first table", "table of its own" (rule 8) or "continued
                              # page" (rule 9); "" for a balance sheet loans figure


@dataclass(frozen=True)
class Outcome:
    ticker: str
    accession: str
    url: str
    retrieved_at: str
    found: bool
    reason: str
    exhibit: str = ""         # the exhibit the figures were read from, or that was also read
    filing_date: str = ""
    fiscal_year: int = 0      # the 10-K's own fiscal year


def label_of(line: str) -> str:
    """The label of a table line without footnote marks, in lower case."""
    first = line.split("|")[0].strip().lower().replace("‑", "-")
    return _FOOTNOTE.sub("", first).strip()


def cell_value(cell: str) -> tuple[float, bool] | None:
    """(value, is_percent) of a printed cell, or None for a blank, a dash or
    text. "(25,000)" is negative; "$" and "," are dropped."""
    c = cell.strip()
    if not c or c.lower() in _DASHES:
        return None
    m = _NUMBER.match(c.replace(" ", ""))
    if not m or not m.group(1).strip(","):
        return None                                   # text, or commas alone
    v = float(m.group(1).replace(",", ""))
    if c.startswith("(") or c.startswith("$(") or c.startswith("-"):
        v = -v
    return v, m.group(2) == "%"


def numeric_cells(line: str) -> list[tuple[str, float, bool]]:
    """Each numeric cell of a line: (as printed, value, is_percent). The
    first cell is the label unless it is a number itself."""
    out = []
    for cell in line.split("|"):
        v = cell_value(cell)
        if v is not None:
            out.append((cell.strip(), v[0], v[1]))
    return out


def year_cells(line: str) -> list[int] | None:
    """The years of a header line (every cell a year after at most one
    leading label cell), or None."""
    cells = [c.strip() for c in line.split("|") if c.strip()]
    if cells and not _YEAR.match(cells[0]):
        cells = cells[1:]
    if not cells or not all(_YEAR.match(c) for c in cells):
        return None
    return [int(c) for c in cells]


def header_above(lines: list[str], row: int) -> tuple[int, list[int], str] | None:
    """(first header line, years, header text) of the nearest year header
    above `row`, joining year-only lines that stand next to each other."""
    for i in range(row - 1, max(-1, row - HEADER_WINDOW), -1):
        years = year_cells(lines[i])
        if years is None:
            continue
        start, end = i, i
        while start - 1 >= 0 and year_cells(lines[start - 1]) is not None:
            start -= 1
        if start < i:
            years = [y for k in range(start, end + 1) for y in year_cells(lines[k])]
        return start, years, "\n".join(lines[k] for k in range(start, end + 1))
    return None


def _table_unit(lines: list[str], lo: int, hi: int) -> tuple[bool, int | None]:
    text = [ln.lower() for ln in lines[max(0, lo):hi]]
    average_balance = any("average" in t and ("balance" in t or (k + 1 < len(text) and
                                                                "balance" in text[k + 1]))
                          for k, t in enumerate(text))
    joined = " ".join(text)
    unit = 1_000_000 if "millions" in joined else 1_000_000_000 if "billions" in joined else None
    return average_balance, unit


def balances(years: list[int], cells: list[tuple[str, float, bool]], balance_only: bool = False
             ) -> tuple[str, dict[int, int]] | None:
    """The layout and {year: cell index} of the average balances, or None.
    `balance_only`: the lines just above the header name the table an average
    balance table (rule 5, third shape)."""
    n, distinct = len(cells), list(dict.fromkeys(years))
    if len(distinct) == len(years) and n == 3 * len(years):
        return "by year", {y: 3 * j for j, y in enumerate(years)}
    if balance_only and len(distinct) == len(years) and n == len(years):
        return "balance only", {y: j for j, y in enumerate(years)}
    if n == len(years) and len(years) % len(distinct) == 0 and len(distinct) < len(years) \
            and years == distinct * (len(years) // len(distinct)):
        return "by measure", {y: j for j, y in enumerate(distinct)}
    return None


def numbers_only(line: str) -> bool:
    """Whether a line holds numbers and nothing else but dashes and footnote
    marks ("(b)"): no label."""
    cells = [c.strip() for c in line.split("|") if c.strip()]
    return (any(cell_value(c) is not None for c in cells)
            and all(cell_value(c) is not None or c.lower() in _DASHES or _FOOTNOTE.fullmatch(" " + c)
                    for c in cells))


def row_cells(lines: list[str], i: int, strict: bool = False
              ) -> tuple[list[int], list[tuple[str, float, bool]]]:
    """(the lines holding the cells, the cells) of the row labelled on line i:
    its own cells; or, when the label stands alone, the cells of the next
    line and of the lines after it that hold only numbers, at most ROW_LINES
    lines in all (American Express prints a row's cells on the next line;
    Goldman Sachs's 10-Ks for 2019 to 2021 print the latest year on one line
    and the earlier years on the next, or each year on a line of its own).
    `strict`: the next line too must hold only numbers, as for a bare
    "Interest-earning assets" label (rule 2a), which elsewhere heads a block
    of labelled rows rather than closing it."""
    cells = numeric_cells(lines[i])
    if cells:
        return [i], cells
    if i + 1 >= len(lines) or not numeric_cells(lines[i + 1]) or (
            strict and not numbers_only(lines[i + 1])):
        return [], []
    rows, cells = [i + 1], numeric_cells(lines[i + 1])
    for k in range(i + 2, min(len(lines), i + 1 + ROW_LINES)):
        if not numbers_only(lines[k]):
            break
        rows.append(k)
        cells = cells + numeric_cells(lines[k])
    return rows, cells


def is_total_row(lines: list[str], i: int) -> bool:
    """Whether line i is a total interest-earning assets row by rule 2: a
    total label, a bare "Interest-earning assets" with its cells (2a), or a
    "Total" closing a block headed "Interest-earning assets" (2b)."""
    label = label_of(lines[i])
    if label in TOTAL_LABELS:
        return True
    if label in BARE_LABELS:
        return bool(row_cells(lines, i, strict=True)[1])   # 2a: the total, with its cells
    if label != "total" or not numeric_cells(lines[i]):
        return False                                  # 2b needs cells on the line
    for k in range(i - 1, max(-1, i - HEADER_WINDOW), -1):
        above = label_of(lines[k])
        if above.startswith("total"):
            return False
        if above in BARE_LABELS:
            return not row_cells(lines, k, strict=True)[1]   # a heading: no cells of its own
    return False


def _balance_only(lines: list[str], start: int) -> bool:
    return any("average balance" in lines[k].lower()
               for k in range(max(0, start - BALANCE_ONLY_WITHIN), start))


def fiscal_year(report_date: str) -> int:
    y, m, d = (int(x) for x in report_date.split("-"))
    return y - 1 if m == 1 and d <= 7 else y


@dataclass(frozen=True)
class _Table:
    """A total row that passes rules 2 to 5: where it is and what it holds."""
    label_line: int           # the line with the label
    row: int                  # the (first) line with the cells (the label's, or the next)
    cells: list
    start: int                # the first line of the year header
    years: list[int]
    header: str
    kind: str                 # layout
    cols: dict[int, int]      # {year: cell index}
    unit: int
    rows: tuple[int, ...] = ()   # every line holding the cells, when more than one


def _lines_of(passages: list[dict]) -> tuple[list[str], list[dict]]:
    lines: list[str] = []
    where: list[dict] = []
    for p in sorted(passages, key=lambda p: p["seq"]):
        for ln in p["text"].split("\n"):
            lines.append(ln)
            where.append(p)
    return lines, where


def _tables(lines: list[str]) -> tuple[list[_Table], bool]:
    """Every total row that passes rules 2 to 5, in document order, and
    whether any line passed rule 2 at all."""
    out, seen_label = [], False
    for i, ln in enumerate(lines):
        if not is_total_row(lines, i):
            continue
        seen_label = True
        rows, cells = row_cells(lines, i, strict=label_of(ln) in BARE_LABELS)
        head = header_above(lines, i)
        if head is None or not cells:
            continue
        row = rows[0]
        start, years, header = head
        has_avg, unit = _table_unit(lines, start - TABLE_WINDOW, i)
        layout = balances(years, cells, _balance_only(lines, start))
        if not has_avg or unit is None or layout is None:
            continue
        kind, cols = layout
        if any(cells[c][2] for c in cols.values()):
            continue                                  # a percentage is not a balance
        out.append(_Table(i, row, cells, start, years, header, kind, cols, unit,
                          tuple(rows) if len(rows) > 1 else ()))
    return out, seen_label


def _one_row_per_line(lines: list[str], lo: int, hi: int, n: int) -> list[int] | None:
    """The lines in [lo, hi) that hold numeric cells, or None unless each
    holds exactly n of them (no row split over lines, no subtotal-only line)."""
    rows = [k for k in range(lo, hi) if numeric_cells(lines[k])]
    return rows if all(len(numeric_cells(lines[k])) == n for k in rows) else None


def _continued_page(lines: list[str], t: _Table) -> _Table | None:
    """Rule 9: the same table's total row on the page that continues it with
    earlier years and no row labels (JPMorgan), or None."""
    mark = None
    for j in range(t.row + 1, min(len(lines), t.row + 1 + CONTINUED_WITHIN)):
        ys = year_cells(lines[j])
        if ys and set(ys) & set(t.years):
            return None                               # another table for these years starts
        if lines[j].strip().lower() == CONTINUED_MARK:
            mark = j
            break
    if mark is None:
        return None
    head = next((j for j in range(mark + 1, min(len(lines), mark + 3))
                 if year_cells(lines[j]) is not None), None)
    if head is None:
        return None
    years = year_cells(lines[head])
    if len(set(years)) != len(years) or t.kind != "by year":
        return None
    first = _one_row_per_line(lines, t.start + 1, t.row + 1, 3 * len(t.years))
    if first is None or first[-1] != t.row:
        return None                                   # the first page is not one row per line
    k = len(first)
    rest = [j for j in range(head + 1, len(lines)) if numeric_cells(lines[j])][:k]
    if len(rest) < k or any(len(numeric_cells(lines[j])) != 3 * len(years) for j in rest):
        return None                                   # the continued page is not one row per line
    cells = numeric_cells(lines[rest[-1]])
    layout = balances(years, cells)
    if layout is None or layout[0] != "by year" or any(cells[c][2] for c in layout[1].values()):
        return None
    for c in layout[1].values():                      # the total is the sum of the rows above it
        parts = sum(numeric_cells(lines[j])[c][1] for j in rest[:-1])
        if abs(parts - cells[c][1]) > (k - 1) / 2:
            return None
    return _Table(rest[-1], rest[-1], cells, head, years, lines[head], "by year", layout[1], t.unit)


def read_document(doc: dict, passages: list[dict]) -> tuple[list[Figure], str]:
    """The figures of one 10-K and, when there are none, the reason."""
    lines, where = _lines_of(passages)
    year = fiscal_year(doc["report_date"])
    tables, seen_label = _tables(lines)
    first = next((k for k, t in enumerate(tables) if max(t.years) == year), None)
    if first is None:
        return [], ("a total interest-earning assets row was found but no year header, average "
                    "balance heading and unit fit it" if seen_label else
                    "no row labelled total interest-earning assets, total earning assets or "
                    "interest-earning assets, and no 'Total' under an interest-earning assets heading")

    def figures(t: _Table, part: str, wanted: set[int]) -> list[Figure]:
        p = where[t.row]
        ln = lines[t.label_line]
        if t.rows:                                    # cells over several lines: one per line
            printed = "\n".join([ln] + [lines[k] for k in t.rows])
        else:
            printed = ln if t.row == t.label_line else f"{ln} | {lines[t.row]}"
        return [Figure(doc["ticker"], y, t.cells[c][1] * t.unit, doc["accession"], doc["form"],
                       doc["filing_date"], doc["report_date"], doc["url"], p["section"],
                       p["section_label"], p["passage_id"], printed, t.header, t.kind, c,
                       t.cells[c][0], t.unit, doc.get("exhibit", ""), part)
                for y, c in sorted(t.cols.items(), reverse=True) if y in wanted]

    out = figures(tables[first], "first table", set(tables[first].years))
    read = set(tables[first].years)
    for k in range(first, len(tables)):               # rules 8 and 9: the earlier years
        options = [] if k == first else [(tables[k], "table of its own")]
        if max(tables[k].years) == year:
            cont = _continued_page(lines, tables[k])
            options += [(cont, "continued page")] if cont else []
        for t, part in options:
            if max(t.years) == min(read) - 1 and all(y < min(read) for y in t.years):
                out += figures(t, part, set(t.years))
                read |= set(t.years)
    return out, ""


def read_balance_sheet_loans(doc: dict, passages: list[dict]) -> list[Figure]:
    """The loans line of the consolidated balance sheet in an annual report
    exhibit (rules B1 to B3), one figure per year the sheet prints."""
    lines, where = _lines_of(passages)
    year = fiscal_year(doc["report_date"])
    for h, ln in enumerate(lines):
        if ln.strip().lower() not in BALANCE_SHEET_HEADINGS:
            continue
        assets = next((k for k in range(h + 1, min(len(lines), h + 1 + ASSETS_WITHIN))
                       if lines[k].strip().lower() == "assets"), None)
        if assets is None:
            continue
        head = lines[h + 1:assets]
        years = [int(y) for ln2 in head for y in _ANY_YEAR.findall(ln2)]
        joined = " ".join(head).lower()
        unit = 1_000_000 if "millions" in joined else 1_000_000_000 if "billions" in joined else None
        if not years or max(years) != year or unit is None or len(set(years)) != len(years):
            continue
        for i in range(assets + 1, len(lines)):
            label = label_of(lines[i])
            if label.startswith("total assets"):
                break
            if _PAREN.sub("", label).strip() not in LOANS_LABELS:
                continue
            row, cells = i, numeric_cells(lines[i])
            if not cells and i + 1 < len(lines):
                row, cells = i + 1, numeric_cells(lines[i + 1])
            if len(cells) != len(years) or any(c[2] for c in cells):
                break
            p = where[row]
            printed = lines[i] if row == i else f"{lines[i]} | {lines[row]}"
            header = "\n".join(lines[h:assets])
            return [Figure(doc["ticker"], y, cells[j][1] * unit, doc["accession"], doc["form"],
                           doc["filing_date"], doc["report_date"], doc["url"], p["section"],
                           p["section_label"], p["passage_id"], printed, header, "balance sheet",
                           j, cells[j][0], unit, doc.get("exhibit", ""))
                    for j, y in enumerate(years)]
    return []


def finance_tickers(extract_dir: Path = config.EXTRACT_DIR) -> set[str]:
    out = set()
    for t in config.COMPANIES:
        p = extract_dir / "sec" / f"submissions_{t}.json"
        if p.exists():
            sic = json.loads(p.read_text()).get("sic") or "0"
            if sic.isdigit() and FINANCE_SIC[0] <= int(sic) <= FINANCE_SIC[1]:
                out.add(t)
    return out


def library_dirs(library_dir: Path = config.LIBRARY_DIR) -> list[Path]:
    """The latest filings, then the banks' earlier 10-Ks (library.EARLIER_DIR)."""
    return [library_dir, library_dir / EARLIER_DIR]


def read_library(library_dir: Path = config.LIBRARY_DIR, tickers: set[str] | None = None
                 ) -> tuple[list[Figure], list[Outcome]]:
    """Every finance filer's stored 10-Ks (the latest, and the banks' earlier
    ones in library_dir/earlier), each read by the rule: the 10-K's own
    document first, then its Exhibit 13 (rule 7). Rule 10 then keeps, for
    each company and year from FIRST_YEAR, the figure of the newest 10-K
    that prints it (newest_per_year)."""
    figures, outcomes = read_documents(library_dir, tickers)
    return newest_per_year(figures)[0], outcomes


def read_documents(library_dir: Path = config.LIBRARY_DIR, tickers: set[str] | None = None
                   ) -> tuple[list[Figure], list[Outcome]]:
    """Every figure every stored 10-K gives, before rule 10, and one outcome
    per 10-K."""
    tickers = finance_tickers() if tickers is None else tickers
    by_filing: dict[tuple[str, str], list[tuple[dict, list[dict]]]] = {}
    for path in passage_files(library_dirs(library_dir)):
        doc, rows = read_passage_file(path)
        if doc["form"] != "10-K" or doc["ticker"] not in tickers:
            continue
        by_filing.setdefault((doc["ticker"], doc["accession"]), []).append((doc, rows))
    figures, outcomes = [], []
    for docs in by_filing.values():
        docs.sort(key=lambda d: d[0].get("exhibit", ""))        # the 10-K itself first
        reasons = []
        for doc, rows in docs:
            got, reason = read_document(doc, rows)
            if got:
                figures += got
                outcomes.append(Outcome(doc["ticker"], doc["accession"], doc["url"],
                                        doc["retrieved_at"], True, "", doc.get("exhibit", ""),
                                        doc["filing_date"], fiscal_year(doc["report_date"])))
                break
            reasons.append(f"{doc.get('exhibit') or '10-K'}: {reason}" if len(docs) > 1 else reason)
        else:
            main, _ = docs[0]
            outcomes.append(Outcome(main["ticker"], main["accession"], main["url"],
                                    main["retrieved_at"], False, "; ".join(reasons),
                                    docs[-1][0].get("exhibit", ""), main["filing_date"],
                                    fiscal_year(main["report_date"])))
    return figures, outcomes


def newest_per_year(figures: list[Figure], first_year: int = FIRST_YEAR
                    ) -> tuple[list[Figure], list[dict]]:
    """Rule 10: for each company and fiscal year from `first_year`, the figure
    of the newest 10-K (latest filing date) that prints the year; and each
    figure of an older 10-K that the newer one restated (a different value
    for the same year), with both values."""
    best: dict[tuple[str, int], Figure] = {}
    for f in figures:
        if f.fiscal_year < first_year:
            continue
        k = (f.ticker, f.fiscal_year)
        if k not in best or (f.filing_date, f.accession) > (best[k].filing_date, best[k].accession):
            best[k] = f
    replaced = [{"ticker": f.ticker, "fiscal_year": f.fiscal_year, "accession": f.accession,
                 "value": f.value, "printed": f.printed,
                 "used_accession": best[(f.ticker, f.fiscal_year)].accession,
                 "used_value": best[(f.ticker, f.fiscal_year)].value}
                for f in figures if f.fiscal_year >= first_year
                and best[(f.ticker, f.fiscal_year)].value != f.value]
    return sorted(best.values(), key=lambda f: (f.ticker, f.fiscal_year)), replaced


def missing_years(figures: list[Figure], outcomes: list[Outcome], first_year: int = FIRST_YEAR
                  ) -> list[dict]:
    """Each year from `first_year` to a company's latest 10-K year with no
    figure, for every company with at least one figure, and the reason: what
    the rule said on each stored 10-K that would print the year (a 10-K
    prints its own year and at most the two before it)."""
    have = {(f.ticker, f.fiscal_year) for f in figures}
    out = []
    for t in sorted({f.ticker for f in figures}):
        mine = [o for o in outcomes if o.ticker == t]
        last = max(o.fiscal_year for o in mine)
        for y in range(first_year, last + 1):
            if (t, y) in have:
                continue
            covering = sorted((o for o in mine if y <= o.fiscal_year <= y + 2),
                              key=lambda o: o.fiscal_year)
            reason = "; ".join(f"FY{o.fiscal_year} 10-K {o.accession}: " + (
                o.reason if not o.found else f"its table does not print {y}") for o in covering)
            out.append({"ticker": t, "fiscal_year": y,
                        "reason": reason or "no stored 10-K prints this year"})
    return out


def read_exhibit_loans(library_dir: Path = config.LIBRARY_DIR, tickers: set[str] | None = None
                       ) -> list[Figure]:
    """Loans read from the balance sheet of every finance filer's annual
    report exhibit in the library (rules B1 to B3)."""
    tickers = finance_tickers() if tickers is None else tickers
    out = []
    for path in passage_files([library_dir]):
        doc, rows = read_passage_file(path)
        if doc["form"] == "10-K" and doc.get("exhibit") and doc["ticker"] in tickers:
            out += read_balance_sheet_loans(doc, rows)
    return out


def write(figures: list[Figure], outcomes: list[Outcome],
          path: Path = config.EXTRACT_DIR / OUT_FILE, loans: list[Figure] | None = None,
          replaced: list[dict] | None = None) -> dict:
    """`figures`: one per company and year (rule 10 applied); `replaced`: the
    older 10-Ks' figures a newer 10-K restated."""
    out = {"concept": CONCEPT,
           "rule": "average_balances.py: the 'Total interest-earning assets' (or 'Total earning "
                   "assets', 'Interest-earning assets', or 'Total' under an 'Interest-earning "
                   "assets' heading) row of the average balance table in each stored 10-K (the "
                   "latest, and the banks' 10-Ks for fiscal 2019 to 2022), or in its Exhibit 13 "
                   "when the 10-K's own document has none; earlier years from a table of their "
                   "own below it or from its continued page; each year from 2019 taken from the "
                   "newest 10-K that prints it",
           "first_year": FIRST_YEAR,
           "documents": [asdict(o) for o in sorted(outcomes, key=lambda o: (o.ticker, o.filing_date))],
           "figures": [asdict(f) for f in sorted(figures, key=lambda f: (f.ticker, f.fiscal_year))],
           "missing": missing_years(figures, outcomes),
           "restated": sorted(replaced or [], key=lambda r: (r["ticker"], r["fiscal_year"],
                                                             r["accession"])),
           "loans_rule": "average_balances.py: the 'Loans' row of the consolidated balance sheet "
                         "in the annual report exhibit (Exhibit 13) of the latest 10-K, used only "
                         "where the company facts hold no loans value",
           "loans": [asdict(f) for f in sorted(loans or [], key=lambda f: (f.ticker, f.fiscal_year))]}
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return out


def load(extract_dir: Path = config.EXTRACT_DIR) -> dict:
    """The stored file, or an empty one when it has not been written."""
    path = extract_dir / OUT_FILE
    if not path.exists():
        return {"concept": CONCEPT, "documents": [], "figures": [], "loans": []}
    return json.loads(path.read_text())


def by_company(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, dict[int, float]]:
    """{ticker: {fiscal year: average interest-earning assets in USD}}."""
    out: dict[str, dict[int, float]] = {}
    for f in load(extract_dir)["figures"]:
        out.setdefault(f["ticker"], {})[f["fiscal_year"]] = f["value"]
    return out


def loans_by_company(extract_dir: Path = config.EXTRACT_DIR) -> dict[str, dict[int, float]]:
    """{ticker: {fiscal year: loans in USD}} read from Exhibit 13 balance sheets."""
    out: dict[str, dict[int, float]] = {}
    for f in load(extract_dir).get("loans", []):
        out.setdefault(f["ticker"], {})[f["fiscal_year"]] = f["value"]
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--library", type=Path, default=config.LIBRARY_DIR)
    ap.add_argument("--out", type=Path, default=config.EXTRACT_DIR / OUT_FILE)
    a = ap.parse_args(argv)
    every, outcomes = read_documents(a.library)
    figures, replaced = newest_per_year(every)
    loans = read_exhibit_loans(a.library)
    out = write(figures, outcomes, a.out, loans, replaced)
    for o in sorted(outcomes, key=lambda o: (o.ticker, o.filing_date)):
        got = [f for f in figures if f.accession == o.accession]
        print(f"{o.ticker:6s} FY{o.fiscal_year} {o.accession}  " + (", ".join(
            f"{f.fiscal_year}: {f.printed.splitlines()[-1]} ({f.layout}, {f.part}, "
            f"{f.exhibit or f.section})" for f in got) if got else
            "used for no year" if o.found else "not available: " + o.reason))
    for m in out["missing"]:
        print(f"{m['ticker']:6s} {m['fiscal_year']} not available: {m['reason']}")
    for r in out["restated"]:
        print(f"{r['ticker']:6s} {r['fiscal_year']} {r['value'] / 1e6:,.0f}m in {r['accession']} "
              f"restated as {r['used_value'] / 1e6:,.0f}m in {r['used_accession']}")
    for f in loans:
        print(f"{f.ticker:6s} {f.accession}  loans {f.fiscal_year}: {f.printed} ({f.exhibit} balance sheet)")
    print(f"{len({f.ticker for f in figures})} companies from {len(outcomes)} finance filers' 10-Ks: "
          f"{len(figures)} figures, {len(loans)} loans figures -> {a.out}")


if __name__ == "__main__":
    main()
