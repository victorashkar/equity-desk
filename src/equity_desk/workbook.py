"""The valuation as an Excel workbook whose cells are formulas, not numbers.

The DCF card's 'Download model' button writes the company's DCF at the
slider positions chosen, and the residual income card's writes the residual
income model of a bank or insurer. Every assumption and every filed starting
figure is a typed-in input on the Inputs sheet, in blue, with a defined name
(Growth, Margin, WACC on the DCF sheet...), its source tag, accession and
explanation. Every other number in the workbook is a formula that reaches
back to those inputs, so a reader can change an input and follow the
calculation, and so the workbook is a second implementation of the model that
the tests recalculate with an independent evaluator (the `formulas` package)
and hold to the app's figures to the cent.

DCF workbook (valuation.dcf, projection.project):

  Inputs       the thirteen assumptions (with RONIC and the terminal margin), the
               10-year Treasury yield, the four switches (1 = on: mid-year,
               stock pay, synthetic debt and RONIC) and the fade as written (the
               year columns follow it), the synthetic credit rating (EBIT and
               interest expense, the published coverage-to-rating table, the
               coverage, rating and spread as LOOKUP formulas, the synthetic
               cost of debt and DebtCost, the pre-tax cost of debt the WACC
               and the projected interest use), the latest 10-K's starting figures and
               bridge lines, the projection's two rules from the filings and
               the sensitivity grid's steps
  Projection   the free cash flow build (growth and margin of each year,
               revenue, NOPAT, capex beyond depreciation, working capital,
               stock pay) and, when the balance sheet can start, the three
               statements, over years 1-5 or, with the fade, 1-10 (years 6-10
               fade growth and margin in straight lines to TerminalGrowth and
               TerminalMargin)
  DCF          cost of equity, WACC, discount factors, present values, the
               terminal value (both rules: RONICRule = 1 builds the first
               terminal year's cash flow as NOPAT x (1 - g / RONIC), 0 keeps
               the last year's reinvestment rate), the bridge from enterprise
               to equity value and the value per share
  Sensitivity  value per share for WACC (rows) by terminal growth (columns),
               each cell a whole DCF in one formula (with the fade, over
               helper rows that fade years 6-10 to each column's growth)
  Exit sensitivity
               value per share for WACC (rows) by exit multiple of year-5
               EBITDA (columns), when the peers give a multiple; the DCF
               sheet's rows 41-55 hold the cross-check itself (implied
               EV/EBITDA and EV/EBIT, the exit-multiple terminal value and
               the terminal growth it implies)
  Simulation   the DCF card's Monte Carlo (valuation.simulate): the five
               ranges (the mode links to Inputs, the WACC and terminal growth
               ends to the grid's steps), the 10,000 runs the app drew, stored
               as data (the named range SimRuns: Excel cannot draw the same
               random numbers), and the runs, the base case, PERCENTILE.INC
               at 10%, 50% and 90%, the mean, STDEV.S, its sampling error and
               the share above the close as formulas over them
  Beta         (when 60 monthly returns are stored) the month-end closes of
               the stock and SPY behind each return, the returns as formulas
               and SLOPE, INTERCEPT, RSQ, STEYX, the standard error of beta
               and its T.INV.2T interval and the Blume-adjusted beta; the
               Inputs sheet's beta links to SLOPE (or the Blume cell) when the
               slider holds the regression's
  Sources      every filed fact behind an input, with its tag, accession,
               form, filing date and URL, and the market data

Residual income workbook (valuation.residual_income): Inputs, Residual income
(book equity, net income, dividends, residual income, discount factors, the
fading terminal value), Sensitivity (cost of equity by ROE) and Sources.

The only typed numbers are on the Inputs sheet, the stored closes of the Beta
sheet (the named range BetaCloses), the Simulation sheet's runs and range
ends (SimRuns, SimBounds) and the year numbers 1..5 (1..10 with the fade)
that head the projected columns; tests/test_workbook.py checks that. The workbook
is saved without cached results and asks to be recalculated on opening
(openpyxl cannot compute), so Excel and LibreOffice show the values on load.
Amounts are in dollars, shown in millions by the number format.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from . import credit
from . import multiples as mu
from . import peers as pr
from . import projection as pj
from . import valuation as val

FONT = "Arial"
BLUE = "0000FF"                  # typed-in inputs
GREEN = "008000"                 # links to another sheet
HEAD_FILL = PatternFill("solid", fgColor="DCE6F1")
KEY_FILL = PatternFill("solid", fgColor="FFF2CC")   # the value per share
THIN = Side(style="thin", color="808080")

# Number formats. Dollar amounts are stored in dollars and shown in millions
# (each trailing comma divides the shown number by 1,000).
USD_M = '#,##0,,;(#,##0,,);"-"'
USD_M1 = '#,##0.0,,;(#,##0.0,,);"-"'
PER_SHARE = '$#,##0.00;($#,##0.00)'
PCT = '0.00%;(0.00%);0.00%'
PCT4 = '0.0000%'
FACTOR = '0.0000'
MULTIPLE = '0.00"x"'
SHARES = '#,##0'
FLAG = '0'

YEAR_COLS = [get_column_letter(c) for c in range(3, 3 + val.YEARS)]   # C..G: years 1..5


def year_cols(n: int) -> list[str]:
    """The DCF's year columns: C..G for five years, C..L for ten (the fade)."""
    return [get_column_letter(c) for c in range(3, 3 + n)]
Y0 = "B"                                                              # the filed year

# The concepts behind each assumption's default and how many fiscal years,
# counting back from the latest, its rule reads (valuation.defaults_from_filings).
DCF_CONCEPTS = {
    "revenue_growth": (("revenue",), 4),
    "operating_margin": (("operating_income", "revenue"), 3),
    "tax_rate": (("income_tax", "pretax_income"), 1),
    "reinvestment_rate": (("capex", "depreciation", "operating_income", "income_tax",
                           "pretax_income"), 3),
    "working_capital_rate": (("current_assets", "cash", "current_liabilities", "short_term_debt",
                              "revenue"), 3),
    "cost_of_debt": (("interest_expense", "long_term_debt", "short_term_debt"), 2),
    "debt_weight": (("long_term_debt", "short_term_debt"), 1),
    "sbc_rate": (("share_based_compensation", "revenue"), 3),
}
RI_CONCEPTS = {
    "roe": (("net_income", "equity"), 0),        # 0: every stored year
    "payout_ratio": (("dividends_paid", "net_income", "buybacks"), 3),
}
# The latest 10-K's lines the starting figures read.
BASE_CONCEPTS = ("revenue", "cash", "long_term_debt", "short_term_debt", "current_assets",
                 "current_liabilities", "ppe_net", "equity", "preferred_stock",
                 "noncontrolling_interests", "redeemable_noncontrolling_interests",
                 "short_term_investments", "operating_lease_liability", "depreciation",
                 "dividends_paid", "net_income")

# Defined names of the DCF assumptions, in the order of valuation.SPECS.
DCF_NAMES = {
    "revenue_growth": "Growth", "operating_margin": "Margin", "tax_rate": "TaxRate",
    "reinvestment_rate": "ReinvestmentRate", "working_capital_rate": "WCRate", "beta": "Beta",
    "equity_risk_premium": "ERP", "cost_of_debt": "CostOfDebt", "debt_weight": "DebtWeight",
    "terminal_growth": "TerminalGrowth", "sbc_rate": "SBCRate", "ronic": "RONIC",
    "terminal_margin": "TerminalMargin",
}
RI_NAMES = {"roe": "ROE", "payout_ratio": "Payout", "cost_of_equity": "CostOfEquity",
            "fade": "Fade"}


class NotAvailable(ValueError):
    """The app shows no value for these inputs, so there is no model to export."""


# ---------------------------------------------------------------- sources

@dataclass(frozen=True)
class Fact:
    concept: str
    fiscal_year: int
    value: float
    tag: str
    accession: str
    form: str
    filed: str
    url: str


@dataclass
class Sources:
    """The stored records behind the inputs: filed facts and market data.
    `facts` holds staging.fundamentals rows; `market` lines of (item, date,
    value, source, accession, url)."""
    facts: list[Fact] = field(default_factory=list)
    market: list[tuple] = field(default_factory=list)
    shares: tuple | None = None          # (as_of, accession, form, url) of the cover page

    def latest(self, concept: str, fiscal_year: int | None) -> Fact | None:
        return next((f for f in self.facts if f.concept == concept
                     and f.fiscal_year == fiscal_year), None)

    def behind(self, concepts, fiscal_year: int | None, years: int) -> tuple[str, str]:
        """(tags, accessions), each distinct and in order, of `concepts` in
        the last `years` fiscal years up to `fiscal_year` (0: every year)."""
        if fiscal_year is None:
            return "", ""
        got = [f for f in self.facts if f.concept in concepts
               and (years == 0 or f.fiscal_year > fiscal_year - years)
               and f.fiscal_year <= fiscal_year]
        got.sort(key=lambda f: (f.fiscal_year, concepts.index(f.concept)))
        tags = list(dict.fromkeys(f"{f.concept}: {f.tag}" for f in got))
        accs = list(dict.fromkeys(f"{f.accession} (FY{f.fiscal_year})" for f in got))
        return "; ".join(tags), "; ".join(accs)


def stored_sources(con, inputs: val.Inputs) -> Sources:
    """The facts and market data behind one company's inputs, from the warehouse."""
    s = Sources()
    if inputs.fiscal_year is None:
        return s
    concepts = sorted({c for cs, _ in (*DCF_CONCEPTS.values(), *RI_CONCEPTS.values()) for c in cs}
                      | set(BASE_CONCEPTS) | {"operating_cash_flow"})
    rows = con.execute(
        "SELECT concept, fiscal_year, value, tag, accession, form, CAST(filed AS VARCHAR), "
        "source_url FROM staging.fundamentals WHERE ticker = ? AND concept IN (SELECT unnest(?)) "
        "ORDER BY fiscal_year, concept", [inputs.ticker, concepts]).fetchall()
    s.facts = [Fact(c, int(fy), v, t, a, fm, str(fd), u) for c, fy, v, t, a, fm, fd, u in rows
               if v is not None]
    sh = con.execute("SELECT CAST(as_of AS VARCHAR), accession, form, source_url FROM "
                     "raw.shares_outstanding WHERE ticker = ?", [inputs.ticker]).fetchone()
    s.shares = tuple(sh) if sh else None
    if inputs.risk_free is not None:
        url = con.execute("SELECT any_value(source_url) FROM raw.treasury_yields WHERE tenor = "
                          "'10 Yr' AND date = ?", [inputs.risk_free_date]).fetchone()[0]
        s.market.append(("10-year Treasury par yield", inputs.risk_free_date, inputs.risk_free,
                         "US Treasury daily par yield curve", "", url or ""))
    if inputs.price is not None:
        url = con.execute("SELECT any_value(source_url) FROM raw.prices WHERE symbol = ? AND "
                          "date = ?", [inputs.ticker, inputs.price_date]).fetchone()[0]
        s.market.append((f"{inputs.ticker} close", inputs.price_date, inputs.price,
                         "stored daily close", "", url or ""))
    r = inputs.credit
    if r is not None and r.available:
        t = credit.table()
        s.market.append((f"Coverage-to-rating table ({t.name})", f"data as of {t.data_as_of}",
                         r.spread, f"A. Damodaran, retrieved {t.retrieved}; the {r.rating} spread",
                         "", t.source_url))
    b = inputs.beta_fit
    if b is not None and b.value is not None:
        s.market.append((f"Beta of {inputs.ticker} on {val.MARKET_SYMBOL}",
                         f"{b.months[0]} to {b.months[-1]}", b.value,
                         f"{len(b.months)} monthly returns from the stored closes", "", ""))
    return s


# ---------------------------------------------------------------- writing helpers

class _Sheet:
    """A worksheet with the house style: Arial, inputs in blue, headings filled."""

    def __init__(self, wb: Workbook, title: str, widths: dict[str, float], first: bool = False):
        self.ws = wb.active if first else wb.create_sheet(title)
        self.ws.title = title
        self.wb = wb
        self.title = title
        for col, w in widths.items():
            self.ws.column_dimensions[col].width = w

    def put(self, ref: str, value, fmt: str | None = None, bold: bool = False,
            colour: str | None = None, fill=None, wrap: bool = False):
        c = self.ws[ref]
        c.value = value
        c.font = Font(name=FONT, bold=bold, color=colour)
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        if wrap:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        return c

    def heading(self, row: int, texts: list[str], start: str = "A"):
        col = ord(start) - 64
        for i, t in enumerate(texts):
            c = self.put(f"{get_column_letter(col + i)}{row}", t, bold=True, fill=HEAD_FILL)
            c.border = Border(bottom=THIN)

    def name(self, name: str, ref: str):
        """A workbook-wide defined name for a cell or range of this sheet."""
        parts = []
        for p in ref.split(":"):
            letters = "".join(ch for ch in p if ch.isalpha())
            digits = p[len(letters):]
            parts.append(f"${letters}${digits}")
        target = f"'{self.title}'!" + ":".join(parts)
        self.wb.defined_names[name] = DefinedName(name, attr_text=target)


def _yes(flag: bool) -> int:
    return 1 if flag else 0


def _assumption_source(key: str, value: float, default: val.Default, scale: float) -> str:
    """Whether the value is the company default (as the slider holds it, to
    4 decimals of the slider's unit) or one the user set, and the rule."""
    if default.value is not None and abs(value - default.value) <= 0.6e-4 / scale:
        return f"company default: {default.how}"
    if default.value is None:
        return f"set on the slider (no default: {default.how})"
    shown = f"{default.value * 100:.2f}%" if scale == 100 else f"{default.value:.2f}"
    return f"set on the slider; company default {shown}: {default.how}"


class _Inputs:
    """The Inputs sheet: one row per input, value in column C, defined name in A."""

    HEAD = ["Name", "Input", "Value", "Unit", "Source (tag or rule)", "Accession", "Explanation"]

    def __init__(self, wb: Workbook, title_line: str):
        self.s = _Sheet(wb, "Inputs", {"A": 20, "B": 38, "C": 16, "D": 8, "E": 60, "F": 34,
                                       "G": 70}, first=True)
        self.s.put("A1", title_line, bold=True)
        self.row = 3
        self.cells: dict[str, str] = {}

    def section(self, text: str):
        self.row += 1
        self.s.put(f"A{self.row}", text, bold=True)
        self.row += 1
        self.s.heading(self.row, self.HEAD)
        self.row += 1

    def note(self, text: str):
        self.s.put(f"A{self.row}", text, wrap=False)
        self.row += 1

    def add(self, name: str, label: str, value, fmt: str, unit: str, source: str = "",
            accession: str = "", explain: str = "") -> str:
        r = self.row
        self.s.put(f"A{r}", name)
        self.s.put(f"B{r}", label)
        linked = isinstance(value, str) and value.startswith("=")
        self.s.put(f"C{r}", value, fmt=fmt, colour=GREEN if linked else BLUE)
        self.s.put(f"D{r}", unit)
        self.s.put(f"E{r}", source, wrap=True)
        self.s.put(f"F{r}", accession, wrap=True)
        self.s.put(f"G{r}", explain, wrap=True)
        self.s.name(name, f"C{r}")
        self.cells[name] = f"Inputs!$C${r}"
        self.row += 1
        return name


def _company_lines(inp: _Inputs, inputs: val.Inputs, overrides_note: str):
    inp.s.put("A2", f"{inputs.name} ({inputs.ticker}), SIC {inputs.sic}, latest fiscal year "
                    f"FY{inputs.fiscal_year}. Exported {date.today().isoformat()} {overrides_note}. "
                    "Blue cells are inputs; change one and every other sheet recalculates.")


def _fact_cols(sources: Sources | None, concept: str, fy: int | None) -> tuple[str, str]:
    if sources is None:
        return "toy company built in the test, no stored filing", ""
    f = sources.latest(concept, fy)
    if f is None:
        return f"{concept.replace('_', ' ')}: not tagged in the FY{fy} 10-K", ""
    return f"{f.tag} (FY{f.fiscal_year} {f.form}, filed {f.filed})", f.accession


def _bridge_source(inputs: val.Inputs, key: str) -> tuple[str, str, str]:
    """(tag, accession, note) of one bridge line as the DCF card shows it."""
    ln = next((x for x in inputs.bridge if x.key == key), None)
    if ln is None:
        return "toy company built in the test, no stored filing", "", ""
    if ln.value is None:
        return "not tagged in the latest 10-K", "", ln.note
    return ln.source, ln.accession or "", ln.note


def _sources_sheet(wb: Workbook, sources: Sources | None, inputs: val.Inputs):
    s = _Sheet(wb, "Sources", {"A": 30, "B": 12, "C": 18, "D": 46, "E": 24, "F": 8, "G": 12,
                               "H": 60})
    s.put("A1", "Sources: every stored record behind the inputs", bold=True)
    if sources is None:
        s.put("A3", f"{inputs.name}: a toy company built in the test; no stored filing or price.")
        return
    s.put("A2", "Filed facts from SEC EDGAR XBRL company facts (staging.fundamentals); a derived "
                "line's tag gives its formula. Values in dollars.")
    s.heading(4, ["Concept", "Fiscal year", "Value", "Tag", "Accession", "Form", "Filed", "URL"])
    r = 5
    for f in sources.facts:
        s.put(f"A{r}", f.concept)
        s.put(f"B{r}", f"FY{f.fiscal_year}")
        s.put(f"C{r}", f.value, fmt="#,##0")
        s.put(f"D{r}", f.tag)
        s.put(f"E{r}", f.accession)
        s.put(f"F{r}", f.form)
        s.put(f"G{r}", f.filed)
        s.put(f"H{r}", f.url)
        r += 1
    r += 1
    s.put(f"A{r}", "Market data and share count", bold=True)
    r += 1
    s.heading(r, ["Item", "Date", "Value", "Source", "Accession", "Form", "", "URL"])
    r += 1
    for item, d, v, src, acc, url in sources.market:
        s.put(f"A{r}", item)
        s.put(f"B{r}", d)
        s.put(f"C{r}", v, fmt="0.0000" if v < 10 else "#,##0.00")
        s.put(f"D{r}", src)
        s.put(f"E{r}", acc)
        s.put(f"H{r}", url)
        r += 1
    if sources.shares:
        as_of, acc, form, url = sources.shares
        s.put(f"A{r}", "Shares outstanding (cover page)")
        s.put(f"B{r}", as_of)
        s.put(f"C{r}", inputs.shares / inputs.shares_split_factor if inputs.shares else None,
              fmt="#,##0")
        s.put(f"D{r}", "dei:EntityCommonStockSharesOutstanding"
                       + (f"; x {inputs.shares_split_factor:g} for splits since"
                          if inputs.shares_split_factor != 1 else ""))
        s.put(f"E{r}", acc)
        s.put(f"F{r}", form)
        s.put(f"H{r}", url)
        # A multi-class company's count is the sum of its classes on the
        # stated basis (share_classes.py): one line per class, read from the
        # filing's own XBRL instance.
        for c in inputs.share_classes:
            r += 1
            s.put(f"A{r}", f"  Class {c.share_class} (cover page, {c.basis})")
            s.put(f"B{r}", c.as_of)
            s.put(f"C{r}", c.shares, fmt="#,##0")
            s.put(f"D{r}", f"dei:EntityCommonStockSharesOutstanding [{c.member}] x "
                           f"{c.factor:g} ({c.factor_basis})")
            s.put(f"E{r}", c.accession)
            s.put(f"F{r}", c.form)
            s.put(f"H{r}", c.source_url)


def _save(wb: Workbook) -> bytes:
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- the DCF workbook

# The Projection sheet's rows: (key, label, number format). Keys match
# projection.Column attributes; a key in FCF_KEYS is in the free cash flow
# block, which every DCF has, the rest only when the projection is available.
FCF_ROWS = (
    ("growth", "Revenue growth", PCT4),
    ("margin", "Operating margin", PCT4),
    ("revenue", "Revenue", USD_M),
    ("operating_income", "Operating income (revenue x margin)", USD_M),
    ("nopat", "NOPAT (operating income after tax)", USD_M),
    ("net_capex", "Capex beyond depreciation (NOPAT x reinvestment rate)", USD_M),
    ("change_wc", "Increase in working capital", USD_M),
    ("stock_pay", "Stock pay line (negative: added back)", USD_M),
    ("dcf_fcf", "Free cash flow (the DCF's)", USD_M),
)
STATEMENT_ROWS = (
    ("Income statement", None, None),
    ("interest", "Interest on opening debt", USD_M),
    ("pretax_income", "Income before tax", USD_M),
    ("income_tax", "Income tax", USD_M),
    ("net_income", "Net income", USD_M),
    ("Cash flow statement", None, None),
    ("depreciation", "Depreciation and amortisation", USD_M),
    ("sbc_addback", "Stock pay added back (non-cash)", USD_M),
    ("operating_cash_flow", "Operating cash flow", USD_M),
    ("capex", "Capex", USD_M),
    ("investing_cash_flow", "Investing cash flow", USD_M),
    ("new_debt", "New debt", USD_M),
    ("dividends", "Dividends", USD_M),
    ("buyback", "Shares bought back (stock pay)", USD_M),
    ("financing_cash_flow", "Financing cash flow", USD_M),
    ("change_in_cash", "Change in cash", USD_M),
    ("Balance sheet (end of year)", None, None),
    ("cash", "Cash", USD_M),
    ("working_capital", "Working capital (non-cash)", USD_M),
    ("ppe", "Net PP&E", USD_M),
    ("other_net_assets", "Other assets less other liabilities", USD_M),
    ("total_assets", "Net assets", USD_M),
    ("debt", "Debt", USD_M),
    ("equity", "Shareholders' equity", USD_M),
    ("total_debt_and_equity", "Debt + equity", USD_M),
    ("balance_gap", "Assets - (debt + equity)", USD_M1),
    ("The link to the DCF", None, None),
    ("unlevered_fcf", "Unlevered free cash flow", USD_M),
    ("Ratios", None, None),
    ("roe", "Return on opening equity", PCT),
    ("debt_to_equity", "Debt to equity", MULTIPLE),
    ("cash_to_revenue", "Cash to revenue", PCT),
)
NA = "not available"


def _terminal_inputs(inp: _Inputs, inputs: val.Inputs, peer_exit: "mu.ExitMultiple | None"):
    """The terminal value cross-check's inputs: the D&A share behind EBITDA_5,
    the peers' median EV/EBITDA, the band and the exit grid's steps. Where one
    is missing a note says why and the rows that need it are left out."""
    inp.section("Terminal value cross-check: EBITDA and the peers' exit multiple")
    d = inputs.da_share
    if d.value is not None:
        inp.add("DAShare", "Depreciation and amortisation to revenue", d.value, PCT4, "%", d.how,
                "", "EBITDA_5 = revenue_5 x (operating margin + this share).")
    else:
        inp.note(f"EBITDA: {val.NOT_MEANINGFUL}: {d.how}.")
    if peer_exit is not None and peer_exit.value is not None and d.value is not None:
        inp.add("ExitMultiple", "Exit multiple: peers' median EV/EBITDA", peer_exit.value, MULTIPLE,
                "x", peer_exit.reason, "not from a filing",
                "Terminal value at the end of year 5 = this x EBITDA_5. Plain EV/EBITDA (no lease "
                "adjustment): the DCF's free cash flow is after the rent.")
        inp.add("ExitBand", "Band beyond which the two terminal values differ", val.EXIT_BAND, PCT,
                "%", "valuation.EXIT_BAND", "", "|exit terminal value / Gordon terminal value - 1|.")
        for j, st in enumerate(val.EXIT_STEPS, 1):
            inp.add(f"ExitStep{j}", f"Exit multiple step {j}", st, PCT, "%", "valuation.EXIT_STEPS",
                    "", "Column j of the exit grid is the exit multiple x (1 + this step).")
    elif d.value is not None:
        why = peer_exit.reason if peer_exit is not None else "no peers were given"
        inp.note(f"Exit multiple: {why}.")


BETA_FIRST = 5        # the Beta sheet's first month row


def _beta_cell(inputs: val.Inputs, v: float, how: str) -> tuple:
    """The Inputs sheet's beta: a formula into the Beta sheet when it is the
    regression beta (the default, unclipped) or its Blume adjustment, else
    the typed slider value."""
    fit = inputs.beta_fit
    if fit is None or fit.value is None:
        return v, how
    if v == fit.value:
        return "=BetaRegression", how + ". Linked: the Beta sheet's SLOPE"
    if v == val.blume(fit.value):
        return "=BetaBlume", ("Blume-adjusted regression beta (the DCF card's switch). Linked: "
                              "the Beta sheet's BlumeWeight x SLOPE + BlumePrior")
    return v, how


def _beta_sheet(wb: Workbook, inputs: val.Inputs) -> None:
    """The monthly closes behind the beta, the returns as formulas and the
    regression as SLOPE, INTERCEPT, RSQ and STEYX, feeding the Inputs sheet's
    beta when it is the regression's."""
    fit = inputs.beta_fit
    s = _Sheet(wb, "Beta", {"A": 12, "B": 14, "C": 14, "D": 14, "E": 14, "F": 14, "G": 14,
                            "I": 46, "J": 14})
    t = inputs.ticker
    s.put("A1", f"Beta: {len(fit.months)} monthly returns of {t} on {val.MARKET_SYMBOL}", bold=True)
    s.put("A2", "Last stored close of each month (Yahoo Finance, split-adjusted, without "
                "dividends); a month's return is its close over the previous month's, minus 1. "
                "Blue cells are the stored closes.")
    s.heading(4, ["Month", f"{t} previous close", f"{t} close", f"{val.MARKET_SYMBOL} previous close",
                  f"{val.MARKET_SYMBOL} close", f"{t} return", f"{val.MARKET_SYMBOL} return"])
    r = BETA_FIRST
    for m, (s0, s1), (m0, m1) in zip(fit.months, fit.stock_closes, fit.market_closes):
        s.put(f"A{r}", m)
        for col, v in zip("BCDE", (s0, s1, m0, m1)):
            s.put(f"{col}{r}", v, fmt="#,##0.0000", colour=BLUE)
        s.put(f"F{r}", f"=C{r}/B{r}-1", fmt=PCT)
        s.put(f"G{r}", f"=E{r}/D{r}-1", fmt=PCT)
        r += 1
    last = r - 1
    s.name("BetaCloses", f"B{BETA_FIRST}:E{last}")
    ys, xs = f"F{BETA_FIRST}:F{last}", f"G{BETA_FIRST}:G{last}"
    s.name("StockReturns", ys)
    s.name("MarketReturns", xs)
    s.heading(4, ["Regression of the stock's return (y) on SPY's (x)", "Value"], start="I")
    lines = (
        ("BetaMonths", "Months (n)", "=COUNT(MarketReturns)", "0"),
        ("BetaRegression", "Beta: SLOPE(y, x)", "=SLOPE(StockReturns,MarketReturns)", FACTOR),
        ("BetaIntercept", "Intercept (alpha, a month): INTERCEPT(y, x)",
         "=INTERCEPT(StockReturns,MarketReturns)", PCT4),
        ("BetaRSquared", "R-squared: RSQ(y, x)", "=RSQ(StockReturns,MarketReturns)", FACTOR),
        ("BetaSTEYX", "Standard error of the residuals s: STEYX(y, x)",
         "=STEYX(StockReturns,MarketReturns)", "0.000000"),
        ("BetaSxx", "Sum of squared deviations of x: DEVSQ(x)", "=DEVSQ(MarketReturns)", "0.000000"),
        ("BetaSE", "Standard error of beta = s / SQRT(DEVSQ(x))", "=BetaSTEYX/SQRT(BetaSxx)", FACTOR),
        ("BetaT", "t, two-sided, n - 2 degrees of freedom: T.INV.2T",
         "=T.INV.2T(1-BetaConfidence,BetaMonths-2)", FACTOR),
        ("BetaLow", "Low end of the interval = beta - t x SE", "=BetaRegression-BetaT*BetaSE", FACTOR),
        ("BetaHigh", "High end of the interval = beta + t x SE", "=BetaRegression+BetaT*BetaSE", FACTOR),
        ("BetaBlume", "Blume-adjusted beta = BlumeWeight x beta + BlumePrior",
         "=BlumeWeight*BetaRegression+BlumePrior", FACTOR),
    )
    for k, (name, label, formula, fmt) in enumerate(lines, BETA_FIRST):
        s.put(f"I{k}", label)
        s.put(f"J{k}", formula, fmt=fmt, bold=name == "BetaRegression")
        s.name(name, f"J{k}")


def _credit_inputs(inp: _Inputs, inputs: val.Inputs, a: val.Assumptions,
                   sources: Sources | None) -> None:
    """The synthetic cost of debt switch and, when the latest fiscal year has
    an interest coverage, the table and formulas behind it; DebtCost is the
    pre-tax cost of debt the DCF and Projection sheets use."""
    r = inputs.credit
    rated = r is not None and r.available and a.synthetic_cost_of_debt is not None
    inp.add("UseSyntheticDebt", "Synthetic cost of debt in the WACC (1 = on)",
            _yes(a.uses_synthetic_debt), FLAG, "switch", "the DCF card's switch", "",
            "1: the WACC and the projected interest use SyntheticCostOfDebt; 0: CostOfDebt (the "
            "slider)." + ("" if rated else " No synthetic rating here, so it stays 0."))
    if not rated:
        why = "the company has no credit row" if r is None else r.reason
        inp.add("DebtCost", "Pre-tax cost of debt used (the slider's)", "=CostOfDebt", PCT4, "%",
                "formula", "", f"No synthetic rating: {why}.")
        return
    fy = r.fiscal_year
    t = credit.table()
    inp.section(f"Synthetic credit rating (FY{fy} interest coverage, {t.name} table)")
    for concept, name, label, v in (("operating_income", "EBIT0", "Operating income (EBIT)", r.ebit),
                                    ("interest_expense", "Interest0", "Interest expense",
                                     r.interest_expense)):
        tag, acc = _fact_cols(sources, concept, fy)
        inp.add(name, f"{label}, FY{fy}", v, "#,##0", "$", tag, acc, "")
    first = inp.row
    for b in t.bands:
        inp.add(f"RatingFloor{b.position}", f"Coverage at or above: {b.rating}", b.greater_than,
                "0.00", "x", f"printed 'greater than'; up to {b.up_to:g}", "not from a filing",
                "The band's lower bound. " + (t.source_url if b.position == 1 else ""))
    inp.s.name("RatingFloors", f"C{first}:C{inp.row - 1}")
    first = inp.row
    for b in t.bands:
        inp.add(f"RatingName{b.position}", f"Rating {b.position}", b.rating, None, "",
                f"{t.name}, data as of {t.data_as_of}", "not from a filing", "")
    inp.s.name("RatingNames", f"C{first}:C{inp.row - 1}")
    first = inp.row
    for b in t.bands:
        inp.add(f"RatingSpread{b.position}", f"Default spread: {b.rating}", b.spread, PCT, "%",
                f"retrieved {t.retrieved}", "not from a filing", "")
    inp.s.name("RatingSpreads", f"C{first}:C{inp.row - 1}")
    inp.add("Coverage", "Interest coverage = EBIT / interest expense", "=EBIT0/Interest0", "0.00",
            "x", "formula", "", "How many times the year's operating profit pays its interest.")
    inp.add("SyntheticRating", "Synthetic rating", "=LOOKUP(Coverage,RatingFloors,RatingNames)",
            None, "", "formula", "", "The last band whose lower bound the coverage reaches.")
    inp.add("SyntheticSpread", "Default spread", "=LOOKUP(Coverage,RatingFloors,RatingSpreads)",
            PCT4, "%", "formula", "", "")
    inp.add("SyntheticCostOfDebt", "Synthetic cost of debt = risk-free + spread",
            "=RiskFree+SyntheticSpread", PCT4, "%", "formula", "",
            "What a company with this coverage would pay to borrow today.")
    inp.add("DebtCost", "Pre-tax cost of debt used", "=IF(UseSyntheticDebt=1,SyntheticCostOfDebt,"
            "CostOfDebt)", PCT4, "%", "formula", "", "The DCF and Projection sheets use this.")
    inp.section("Market rate and switches (continued)")


def _dcf_inputs(wb: Workbook, inputs: val.Inputs, a: val.Assumptions, rows: list[dict],
                proj: pj.Projection, sources: Sources | None,
                peer_exit: "mu.ExitMultiple | None" = None) -> _Inputs:
    inp = _Inputs(wb, f"{inputs.name}: DCF model inputs")
    _company_lines(inp, inputs, "at the DCF card's slider positions")
    fy = inputs.fiscal_year

    inp.section("Assumptions (the DCF card's sliders, as fractions)")
    for s in val.SPECS:
        v = getattr(a, s.key)
        if v is None:          # a bare Assumptions: RONIC at the WACC, the margin held
            v = a.return_on_new_capital() if s.key == "ronic" else a.end_margin
        concepts, years = DCF_CONCEPTS.get(s.key, ((), 0))
        tags, accs = sources.behind(list(concepts), fy, years) if sources and concepts else ("", "")
        if s.key == "reinvestment_rate" and sources and "depreciation not tagged" in \
                inputs.defaults[s.key].how:
            tags, accs = sources.behind(["capex", "operating_cash_flow", "operating_income",
                                         "income_tax", "pretax_income"], fy, years)
        if s.key in ("beta", "equity_risk_premium", "terminal_growth", "ronic"):
            accs = "not from a filing"
        default = inputs.defaults.get(s.key) or val.Default(
            None, "follows the WACC" if s.key == "ronic" else "follows the operating margin")
        how = _assumption_source(s.key, v, default, s.scale)
        if tags:
            how += f". Lines: {tags}"
        if s.key == "beta":
            v, how = _beta_cell(inputs, v, how)
        inp.add(DCF_NAMES[s.key], s.label, v, FACTOR if s.unit == "x" else PCT4,
                "x" if s.unit == "x" else "%", how, accs, s.explain)

    fit = inputs.beta_fit
    if fit is not None and fit.value is not None:
        inp.section("Beta regression (the Beta sheet)")
        inp.add("BetaConfidence", "Confidence of the beta interval", val.BETA_CONFIDENCE, PCT, "%",
                "valuation.BETA_CONFIDENCE", "not from a filing",
                "Interval = beta +- T.INV.2T(1 - this, months - 2) x the standard error of beta.")
        inp.add("BlumeWeight", "Blume adjustment: weight on the regression beta", val.BLUME_WEIGHT,
                FACTOR, "x", "Blume (1971), valuation.BLUME_WEIGHT", "not from a filing",
                "Blume-adjusted beta = this x regression beta + BlumePrior.")
        inp.add("BlumePrior", "Blume adjustment: constant (weight on a beta of 1)", val.BLUME_PRIOR,
                FACTOR, "x", "Blume (1971), valuation.BLUME_PRIOR", "not from a filing",
                "Betas drift toward 1 over time; this is the pull toward 1.")

    inp.section("Market rate and switches")
    rf_url = next((m[5] for m in (sources.market if sources else []) if m[0].startswith("10-year")), "")
    inp.add("RiskFree", "10-year Treasury yield (risk-free rate)", a.risk_free, PCT4, "%",
            f"10-year Treasury par yield of {inputs.risk_free_date}" if sources else
            "toy company built in the test", "not from a filing" if sources else "",
            "The return on a 10-year US government bond; cost of equity = this + beta x equity "
            "risk premium." + (f" {rf_url}" if rf_url else ""))
    inp.add("MidYear", "Mid-year discounting (1 = on)", _yes(a.mid_year), FLAG, "switch",
            "the DCF card's switch", "",
            "1: cash arrives through each year, so year t is discounted by (1 + WACC)^(t - 0.5).")
    inp.add("CountSBC", "Count stock-based compensation as a cost, once (1 = on)", _yes(a.count_sbc),
            FLAG, "switch", "the DCF card's switch", "",
            "1: stock pay is a cost counted once; 0: it is added back as non-cash, as the cash "
            "flow statement does.")
    inp.add("RONICRule", "Terminal reinvestment from RONIC (1 = on)", _yes(a.ronic_rule), FLAG,
            "switch", "the DCF card's switch", "",
            "1: the first terminal year's free cash flow is NOPAT x (1 - TerminalGrowth / RONIC), "
            "growth paid for by reinvestment; 0: the last forecast year's cash after the "
            "reinvestment rate grows at TerminalGrowth, the rule before issue 173.")
    inp.add("Fade", "Fade over years 6-10 (1 = on)", _yes(a.fade), FLAG, "rule",
            "the DCF card's switch when this file was written", "",
            "1: years 6-10 are forecast, growth and margin moving in straight lines to "
            "TerminalGrowth and TerminalMargin, and the year columns run to 10. The columns are "
            "written with the file, so download it again to change this.")
    in_margin_how = ("reinvestment rate from capex and depreciation: the margin is GAAP operating "
                     "income / revenue, after the stock pay expense" if a.sbc_in_margin else
                     "reinvestment rate from reported free cash flow, which adds stock pay back")
    _credit_inputs(inp, inputs, a, sources)
    inp.add("SBCInMargin", "Operating margin already holds stock pay (1 = yes)", _yes(a.sbc_in_margin),
            FLAG, "rule", in_margin_how, "",
            "1: with CountSBC = 1 there is no separate stock pay line, with 0 the slider's share "
            "is added back. 0: with CountSBC = 1 the share is subtracted, with 0 there is no line.")

    b = inputs.base
    inp.section(f"Starting figures and bridge (FY{fy} 10-K, dollars)")
    tag, acc = _fact_cols(sources, "revenue", fy)
    inp.add("Revenue0", f"Revenue, FY{fy}", b.revenue, "#,##0", "$", tag, acc,
            "Year 0: the projected years grow from it.")
    for key, name, label, value, explain in (
            ("debt", "Debt0", "Debt (long-term + short-term)", b.total_debt, "Deducted: lenders are paid first."),
            ("preferred_stock", "Preferred", "Preferred stock", b.preferred_stock, "Deducted; 0 when not tagged."),
            ("noncontrolling_interests", "NCI", "Noncontrolling interests", b.noncontrolling_interests,
             "Deducted: the part of subsidiaries owned by others; 0 when not tagged."),
            ("redeemable_noncontrolling_interests", "RedeemableNCI", "Redeemable noncontrolling interests",
             b.redeemable_noncontrolling_interests, "Deducted; 0 when not tagged."),
            ("cash", "Cash0", "Cash and equivalents", b.cash, "Added: cash the business does not need."),
            ("short_term_investments", "ShortTermInvestments", "Short-term investments",
             b.short_term_investments, "Added; 0 when not tagged."),
            ("operating_lease_liability", "LeaseLiability", "Operating lease liabilities (not deducted)",
             b.operating_lease_liability,
             "Shown, not deducted: operating income and free cash flow are already after the "
             "lease cost (US GAAP, ASC 842)."),
    ):
        tag, acc, note = _bridge_source(inputs, key)
        inp.add(name, label, value, "#,##0", "$", tag, acc, explain + (f" {note}" if note else ""))
    sh_tag = ("toy company built in the test" if sources is None else
              f"cover page shares on {inputs.shares_as_of}"
              + (f" x {inputs.shares_split_factor:g} for splits since" if inputs.shares_split_factor != 1 else ""))
    sh_acc = sources.shares[1] if sources and sources.shares else ""
    inp.add("Shares", "Shares outstanding (cover page)", b.shares, "#,##0", "shares", sh_tag, sh_acc,
            "Value per share = equity value / this count.")
    if inputs.price is not None:
        inp.add("Close", f"Close on {inputs.price_date}", inputs.price, PER_SHARE, "$",
                "stored daily close", "not from a filing", "Compared with the value per share.")

    if proj.available:
        last = rows[-1]
        inp.section(f"Projection: the FY{fy} balance sheet and two rules from the filings")
        for concept, name, label in (("current_assets", "CurrentAssets0", "Current assets"),
                                     ("current_liabilities", "CurrentLiabilities0", "Current liabilities"),
                                     ("short_term_debt", "ShortTermDebt0", "Short-term debt"),
                                     ("long_term_debt", "LongTermDebt0", "Long-term debt"),
                                     ("equity", "Equity0", "Shareholders' equity")):
            tag, acc = _fact_cols(sources, concept, fy)
            inp.add(name, f"{label}, FY{fy}", last[concept], "#,##0", "$", tag, acc, "")
        tag, acc = _fact_cols(sources, "ppe_net", fy)
        ppe = last.get("ppe_net")
        inp.add("NetPPE0", f"Net PP&E, FY{fy}", ppe if ppe is not None else 0.0, "#,##0", "$", tag, acc,
                "" if ppe is not None else "Not tagged, so 0 here and inside other net assets.")
        d = {x.key: x for x in proj.drivers}
        dep = d["depreciation_rate"]
        dep_tags, dep_accs = (sources.behind(["depreciation", "revenue"], fy, val.HISTORY_YEARS)
                              if sources else ("", ""))
        if dep.value is not None:
            inp.add("DepreciationRate", dep.label, dep.value, PCT4, "%", dep.how + (
                f". Lines: {dep_tags}" if dep_tags else ""), dep_accs,
                "Rule 1: depreciation and amortisation as a share of revenue.")
        else:
            inp.note(f"Depreciation to revenue: {dep.how}.")
        pay = d["payout_ratio"]
        pay_tags, pay_accs = (sources.behind(["dividends_paid", "net_income"], fy, val.HISTORY_YEARS)
                              if sources else ("", ""))
        inp.add("PayoutRatio", pay.label, pay.value, PCT4, "%", pay.how + (
            f". Lines: {pay_tags}" if pay_tags else ""), pay_accs,
            "Rule 2: dividends as a share of net income (none in a loss year).")
    else:
        inp.section("Projection")
        inp.note(f"The three statements are not projected: {proj.reason}.")

    _terminal_inputs(inp, inputs, peer_exit)

    inp.section("Sensitivity grid steps (added to the base case)")
    for i, st in enumerate(val.RATE_STEPS, 1):
        inp.add(f"RateStep{i}", f"WACC step {i}", st, PCT, "%", "valuation.RATE_STEPS", "",
                "Row i of the grid is WACC + this step.")
    for j, st in enumerate(val.GROWTH_STEPS, 1):
        inp.add(f"GrowthStep{j}", f"Terminal growth step {j}", st, PCT, "%",
                "valuation.GROWTH_STEPS", "", "Column j of the grid is terminal growth + this step.")
    return inp


def _projection_sheet(wb: Workbook, inputs: val.Inputs, proj: pj.Projection,
                      n: int = val.YEARS) -> dict[str, int]:
    YEAR_COLS = year_cols(n)
    s = _Sheet(wb, "Projection", {"A": 50, Y0: 14, **{c: 14 for c in YEAR_COLS}})
    fy = inputs.fiscal_year
    s.put("A1", "Projection: free cash flow and the three statements (USD m)", bold=True)
    s.heading(3, ["USD m", f"FY{fy}"] + [f"FY{fy + t}P" for t in range(1, n + 1)])
    s.put("A4", "Year")
    for t, c in enumerate(YEAR_COLS, 1):
        s.put(f"{c}4", t, fmt="0", bold=True)
    s.put(f"{Y0}4", "filed", bold=True)
    rows: dict[str, int] = {}
    r = 6
    s.put(f"A{r - 1}", "Free cash flow", bold=True)
    for key, label, _ in FCF_ROWS:
        rows[key] = r
        r += 1
    if proj.available:
        r += 1
        for key, label, _ in STATEMENT_ROWS:
            if label is None:
                rows["#" + key] = r
            else:
                rows[key] = r
            r += 1

    def R(key, col):
        return f"{col}{rows[key]}"

    def write(key, label, fmt, f0, ft, total=False):
        row = rows[key]
        s.put(f"A{row}", label, bold=total)
        if f0 is not None:
            s.put(f"{Y0}{row}", f0, fmt=fmt, bold=total)
        for i, c in enumerate(YEAR_COLS):
            p = Y0 if i == 0 else YEAR_COLS[i - 1]
            s.put(f"{c}{row}", ft(c, p), fmt=fmt, bold=total)
        s.name(f"P_{key}", f"{YEAR_COLS[0]}{row}:{YEAR_COLS[-1]}{row}")

    def faded(start: str, end: str):
        """Years 1-5 at the slider; years 6-10 a straight line to the terminal value."""
        def f(c, p):
            k = YEAR_COLS.index(c) + 1 - val.YEARS
            return f"={start}" if k <= 0 else f"={start}+({end}-{start})*{k}/{val.FADE_YEARS}"
        return f

    write("growth", "Revenue growth (years 6-10: fading to terminal growth)", PCT4, None,
          faded("Growth", "TerminalGrowth"))
    write("margin", "Operating margin (years 6-10: fading to the terminal margin)", PCT4, None,
          faded("Margin", "TerminalMargin"))
    write("revenue", "Revenue", USD_M, "=Revenue0",
          lambda c, p: f"={R('revenue', p)}*(1+{R('growth', c)})")
    write("operating_income", "Operating income (revenue x margin)", USD_M, None,
          lambda c, p: f"={R('revenue', c)}*{R('margin', c)}")
    write("nopat", "NOPAT (operating income after tax)", USD_M, None,
          lambda c, p: f"={R('revenue', c)}*{R('margin', c)}*(1-TaxRate)")
    write("net_capex", "Capex beyond depreciation (NOPAT x reinvestment rate)", USD_M, None,
          lambda c, p: f"={R('nopat', c)}*ReinvestmentRate")
    write("change_wc", "Increase in working capital (w x revenue growth)", USD_M, None,
          lambda c, p: f"=WCRate*({R('revenue', c)}-{R('revenue', p)})")
    write("stock_pay", "Stock pay line (s* x revenue; negative: added back)", USD_M, None,
          lambda c, p: f"=SBCShare*{R('revenue', c)}")
    write("dcf_fcf", "Free cash flow (the DCF's)", USD_M, None,
          lambda c, p: f"={R('nopat', c)}-{R('net_capex', c)}-{R('change_wc', c)}-{R('stock_pay', c)}",
          total=True)

    if not proj.available:
        s.put(f"A{r + 1}", f"The three statements are not projected: {proj.reason}.")
        return rows

    for key, label, _ in STATEMENT_ROWS:
        if label is None:
            s.put(f"A{rows['#' + key]}", key, bold=True)
    split = proj.depreciation_split
    write("interest", "Interest on opening debt (cost of debt x last year's debt)", USD_M, None,
          lambda c, p: f"=DebtCost*{R('debt', p)}")
    write("pretax_income", "Income before tax", USD_M, None,
          lambda c, p: f"={R('operating_income', c)}-{R('interest', c)}")
    write("income_tax", "Income tax", USD_M, None, lambda c, p: f"=TaxRate*{R('pretax_income', c)}")
    write("net_income", "Net income", USD_M, None,
          lambda c, p: f"={R('pretax_income', c)}-{R('income_tax', c)}", total=True)
    write("sbc_addback", "Stock pay added back (non-cash; when the line is negative)", USD_M, None,
          lambda c, p: f"=MAX(-{R('stock_pay', c)},0)")
    if split:
        write("depreciation", "Depreciation and amortisation", USD_M, None,
              lambda c, p: f"=DepreciationRate*{R('revenue', c)}")
        write("operating_cash_flow", "Operating cash flow", USD_M, None,
              lambda c, p: f"={R('net_income', c)}+{R('depreciation', c)}+{R('sbc_addback', c)}"
                           f"-{R('change_wc', c)}")
        write("capex", "Capex (depreciation + capex beyond it)", USD_M, None,
              lambda c, p: f"={R('depreciation', c)}+{R('net_capex', c)}")
        write("investing_cash_flow", "Investing cash flow", USD_M, None,
              lambda c, p: f"=-{R('capex', c)}")
    else:
        for key in ("depreciation", "operating_cash_flow", "capex", "investing_cash_flow"):
            label = dict((k, l) for k, l, _ in STATEMENT_ROWS)[key]
            write(key, label, USD_M, None, lambda c, p: NA)
    write("new_debt", "New debt", USD_M, None, lambda c, p: f"={R('debt', c)}-{R('debt', p)}")
    write("dividends", "Dividends (payout x net income, none in a loss year)", USD_M, None,
          lambda c, p: f"=IF({R('net_income', c)}>0,PayoutRatio*{R('net_income', c)},0)")
    write("buyback", "Shares bought back (stock pay; when the line is positive)", USD_M, None,
          lambda c, p: f"=MAX({R('stock_pay', c)},0)")
    write("financing_cash_flow", "Financing cash flow", USD_M, None,
          lambda c, p: f"={R('new_debt', c)}-{R('dividends', c)}-{R('buyback', c)}")
    write("change_in_cash", "Change in cash", USD_M, None,
          lambda c, p: f"={R('net_income', c)}+{R('sbc_addback', c)}-{R('net_capex', c)}"
                       f"-{R('change_wc', c)}+{R('financing_cash_flow', c)}", total=True)
    write("cash", "Cash", USD_M, "=Cash0", lambda c, p: f"={R('cash', p)}+{R('change_in_cash', c)}")
    write("working_capital", "Working capital (non-cash)", USD_M,
          "=(CurrentAssets0-Cash0)-(CurrentLiabilities0-ShortTermDebt0)",
          lambda c, p: f"={R('working_capital', p)}+{R('change_wc', c)}")
    write("ppe", "Net PP&E", USD_M, "=NetPPE0", lambda c, p: f"={R('ppe', p)}+{R('net_capex', c)}")
    write("other_net_assets", "Other assets less other liabilities (held at year 0)", USD_M,
          f"=Equity0+{R('debt', Y0)}-Cash0-{R('working_capital', Y0)}-NetPPE0",
          lambda c, p: f"=${Y0}${rows['other_net_assets']}")
    write("total_assets", "Net assets", USD_M,
          f"={R('cash', Y0)}+{R('working_capital', Y0)}+{R('ppe', Y0)}+{R('other_net_assets', Y0)}",
          lambda c, p: f"={R('cash', c)}+{R('working_capital', c)}+{R('ppe', c)}"
                       f"+{R('other_net_assets', c)}", total=True)
    write("debt", "Debt (debt to revenue x revenue)", USD_M, "=LongTermDebt0+ShortTermDebt0",
          lambda c, p: f"=DebtToRevenue*{R('revenue', c)}")
    write("equity", "Shareholders' equity", USD_M, "=Equity0",
          lambda c, p: f"={R('equity', p)}+{R('net_income', c)}+{R('sbc_addback', c)}"
                       f"-{R('dividends', c)}-{R('buyback', c)}")
    write("total_debt_and_equity", "Debt + equity", USD_M, f"={R('debt', Y0)}+{R('equity', Y0)}",
          lambda c, p: f"={R('debt', c)}+{R('equity', c)}", total=True)
    write("balance_gap", "Assets - (debt + equity): 0 when the statements link", USD_M1,
          f"={R('total_assets', Y0)}-{R('total_debt_and_equity', Y0)}",
          lambda c, p: f"={R('total_assets', c)}-{R('total_debt_and_equity', c)}")
    write("unlevered_fcf", "Unlevered free cash flow (NOPAT - capex beyond depreciation - "
                           "working capital - stock pay line)", USD_M, None,
          lambda c, p: f"={R('nopat', c)}-{R('net_capex', c)}-{R('change_wc', c)}-{R('stock_pay', c)}")
    write("roe", "Return on opening equity", PCT, None,
          lambda c, p: f'=IF({R("equity", p)}>0,{R("net_income", c)}/{R("equity", p)},"{NA}")')
    write("debt_to_equity", "Debt to equity", MULTIPLE, None,
          lambda c, p: f'=IF({R("equity", c)}>0,{R("debt", c)}/{R("equity", c)},"{NA}")')
    write("cash_to_revenue", "Cash to revenue", PCT, None,
          lambda c, p: f"={R('cash', c)}/{R('revenue', c)}")
    # The third rule from the filings is a formula on year 0: debt / revenue, held.
    r = max(rows.values()) + 2
    s.put(f"A{r}", "Debt to revenue (rule 3: FY debt / FY revenue, held as revenue grows)")
    s.put(f"{Y0}{r}", f"={R('debt', Y0)}/Revenue0", fmt=PCT4)
    s.name("DebtToRevenue", f"{Y0}{r}")
    s.ws.freeze_panes = "B5"
    return rows


def _dcf_sheet(wb: Workbook, inputs: val.Inputs, prows: dict[str, int], n: int = val.YEARS) -> None:
    YEAR_COLS = year_cols(n)
    s = _Sheet(wb, "DCF", {"A": 52, "B": 16, **{c: 14 for c in YEAR_COLS}})
    names = set(wb.defined_names)
    s.put("A1", "DCF: discount rate, present values, terminal value and value per share", bold=True)

    def line(r, label, formula, fmt, name=None, bold=False, fill=None):
        s.put(f"A{r}", label, bold=bold)
        s.put(f"B{r}", formula, fmt=fmt, bold=bold, fill=fill)
        if name:
            s.name(name, f"B{r}")

    s.put("A3", "Discount rate", bold=True)
    line(4, "Cost of equity = risk-free + beta x equity risk premium", "=RiskFree+Beta*ERP", PCT4,
         "CostOfEquity")
    line(5, "Cost of debt after tax = cost of debt used x (1 - tax rate)", "=DebtCost*(1-TaxRate)",
         PCT4, "AfterTaxCostOfDebt")
    line(6, "WACC = equity weight x cost of equity + debt weight x after-tax cost of debt",
         "=(1-DebtWeight)*CostOfEquity+DebtWeight*AfterTaxCostOfDebt", PCT4, "WACC", bold=True)
    line(7, "Stock pay line s*, share of revenue: counted once (on) or added back (off)",
         "=IF(SBCInMargin=1,IF(CountSBC=1,0,-SBCRate),IF(CountSBC=1,SBCRate,0))", PCT4, "SBCShare")
    line(8, "Discounting shift in years (0.5 with mid-year discounting)", "=0.5*MidYear", "0.0",
         "Shift")

    s.heading(10, ["USD m", ""] + [f"Year {t}" for t in range(1, n + 1)])
    s.put("A11", "Year t")
    for c in YEAR_COLS:
        s.put(f"{c}11", f"=Projection!{c}4", fmt="0")
    labels = (("Free cash flow (Projection sheet)", 12, lambda c: f"=Projection!{c}{prows['dcf_fcf']}", USD_M),
              ("Discount factor = 1 / (1 + WACC)^(t - shift)", 13,
               lambda c: f"=1/(1+WACC)^({c}11-Shift)", FACTOR),
              ("Present value", 14, lambda c: f"={c}12*{c}13", USD_M))
    for label, r, f, fmt in labels:
        s.put(f"A{r}", label)
        for c in YEAR_COLS:
            s.put(f"{c}{r}", f(c), fmt=fmt)
    first, last = YEAR_COLS[0], YEAR_COLS[-1]
    s.name("DCF_FCF", f"{first}12:{last}12")
    s.name("DCF_Years", f"{first}11:{last}11")
    rev5, nopat5 = f"Projection!{last}{prows['revenue']}", f"Projection!{last}{prows['nopat']}"
    growth5, margin5 = f"Projection!{last}{prows['growth']}", f"Projection!{last}{prows['margin']}"

    s.put("A16", "Terminal value", bold=True)
    line(17, f"Present value of years 1-{n}", f"=SUM({first}14:{last}14)", USD_M, "PVYears")
    line(18, "Last forecast year", f"=MAX(DCF_Years)", "0", "LastYear")
    line(19, "Rule 0 (RONICRule = 0): last year's cash = NOPAT x (1 - reinvestment) - stock pay line",
         f"={nopat5}*(1-ReinvestmentRate)-SBCShare*{rev5}", USD_M, "TerminalCash")
    line(20, "Rule 0: last year's working capital = w x revenue", f"=WCRate*{rev5}", USD_M,
         "TerminalWC")
    line(21, "Rule 1 (RONICRule = 1): first terminal year's revenue = last revenue x (1 + its growth)",
         f"={rev5}*(1+{growth5})", USD_M, "TerminalRevenue")
    line(22, "Rule 1: its NOPAT = revenue x last year's margin x (1 - tax rate)",
         f"=TerminalRevenue*{margin5}*(1-TaxRate)", USD_M, "TerminalNOPAT")
    line(23, "Rule 1: reinvestment = NOPAT x terminal growth / RONIC",
         "=TerminalNOPAT*TerminalGrowth/RONIC", USD_M, "TerminalReinvestment")
    line(24, "First terminal year's free cash flow: rule 1 NOPAT x (1 - g / RONIC) - stock pay "
             "line; rule 0 cash x (1 + g) - working capital x g",
         "=IF(RONICRule=1,TerminalNOPAT*(1-TerminalGrowth/RONIC)-SBCShare*TerminalRevenue,"
         "TerminalCash*(1+TerminalGrowth)-TerminalWC*TerminalGrowth)", USD_M, "TerminalFCF")
    line(25, "P: that cash flow at no growth (rule 1 NOPAT - stock pay line; rule 0 cash)",
         "=IF(RONICRule=1,TerminalNOPAT-SBCShare*TerminalRevenue,TerminalCash)", USD_M,
         "TerminalBase")
    line(26, "Q: what each unit of growth adds (rule 1 -NOPAT / RONIC; rule 0 cash - working capital)",
         "=IF(RONICRule=1,-TerminalNOPAT/RONIC,TerminalCash-TerminalWC)", USD_M, "TerminalSlope")
    line(27, "Terminal value = free cash flow / (WACC - g)", "=TerminalFCF/(WACC-TerminalGrowth)",
         USD_M, "TerminalValue")
    line(28, "Terminal discount factor = 1 / (1 + WACC)^(last year - shift)",
         "=1/(1+WACC)^(LastYear-Shift)", FACTOR, "TerminalDF")
    line(29, "Terminal value today", "=TerminalValue*TerminalDF", USD_M, "PVTerminal")
    line(30, "Enterprise value", "=PVYears+PVTerminal", USD_M, "EnterpriseValue", bold=True)
    line(31, "Share of enterprise value from after the forecast years", "=PVTerminal/EnterpriseValue",
         PCT)

    o = 6              # the rows below moved down 6 with the RONIC rows (issue 173)
    s.put(f"A{26 + o}", f"Bridge to equity value (FY{inputs.fiscal_year} balance sheet)", bold=True)
    line(27 + o, "Less debt (long-term + short-term)", "=-Debt0", USD_M)
    line(28 + o, "Less preferred stock", "=-Preferred", USD_M)
    line(29 + o, "Less noncontrolling interests", "=-NCI", USD_M)
    line(30 + o, "Less redeemable noncontrolling interests", "=-RedeemableNCI", USD_M)
    line(31 + o, "Plus cash and equivalents", "=Cash0", USD_M)
    line(32 + o, "Plus short-term investments", "=ShortTermInvestments", USD_M)
    line(33 + o, "Operating lease liabilities (shown, not deducted)", "=LeaseLiability", USD_M)
    line(34 + o, "Net claims = debt + preferred + NCI + redeemable NCI - cash - short-term investments",
         "=Debt0+Preferred+NCI+RedeemableNCI-Cash0-ShortTermInvestments", USD_M, "NetClaims")
    line(35 + o, "Equity value = enterprise value - net claims", "=EnterpriseValue-NetClaims", USD_M,
         "EquityValue", bold=True)
    line(36 + o, "Shares outstanding (cover page)", "=Shares", SHARES)
    line(37 + o, "DCF value per share", "=EquityValue/Shares", PER_SHARE, "ValuePerShare", bold=True,
         fill=KEY_FILL)
    if inputs.price is not None:
        line(38 + o, f"Close on {inputs.price_date}", "=Close", PER_SHARE)
        line(39 + o, "Value / close - 1", "=ValuePerShare/Close-1", PCT)
    if "DAShare" in names:
        _terminal_rows(s, line, rev5, margin5, "ExitMultiple" in names, o)


def _terminal_rows(s: "_Sheet", line, rev5: str, margin5: str, has_exit: bool, o: int = 0) -> None:
    """The terminal value cross-check under the bridge (valuation.terminal_check),
    at the end of the last forecast year."""
    nm = f'"{val.NOT_MEANINGFUL}"'
    s.put(f"A{41 + o}", "Terminal value cross-check (end of the last forecast year)", bold=True)
    line(42 + o, "Last year's EBIT = revenue x operating margin", f"={rev5}*{margin5}", USD_M, "EBIT5")
    line(43 + o, "Last year's EBITDA = EBIT + D&A share x revenue", f"=EBIT5+DAShare*{rev5}", USD_M,
         "EBITDA5")
    line(44 + o, "EV/EBITDA the terminal value implies = terminal value / EBITDA",
         f"=IF(OR(EBITDA5<=0,TerminalValue<=0),{nm},TerminalValue/EBITDA5)", MULTIPLE,
         "ImpliedEVEBITDA")
    line(45 + o, "EV/EBIT the terminal value implies = terminal value / EBIT",
         f"=IF(OR(EBIT5<=0,TerminalValue<=0),{nm},TerminalValue/EBIT5)", MULTIPLE, "ImpliedEVEBIT")
    if not has_exit:
        return
    line(47 + o, "Exit-multiple terminal value = exit multiple x EBITDA", "=ExitMultiple*EBITDA5",
         USD_M, "ExitTV")
    g = "(ExitTV*WACC-TerminalBase)/(ExitTV+TerminalSlope)"
    line(48 + o, "Terminal growth it implies = (TV x WACC - P) / (TV + Q); none at or above the WACC "
                 "(with RONIC = WACC growth moves nothing)",
         f"=IF(OR(TerminalBase<=0,ExitTV+TerminalSlope<=0),{nm},"
         f"IF(OR({g}>=WACC-1E-12,TerminalBase+TerminalSlope*{g}<=0),{nm},{g}))", PCT4, "ExitGrowth")
    line(49 + o, "Exit-multiple terminal value today (the DCF's terminal discount factor)",
         "=ExitTV*TerminalDF", USD_M, "PVExitTV")
    line(50 + o, "Enterprise value at the exit multiple", "=PVYears+PVExitTV", USD_M, "ExitEV")
    line(51 + o, "Share of that enterprise value from after the forecast years", "=PVExitTV/ExitEV",
         PCT)
    line(52 + o, "Equity value at the exit multiple", "=ExitEV-NetClaims", USD_M, "ExitEquity")
    line(53 + o, "Value per share at the exit multiple", "=ExitEquity/Shares", PER_SHARE,
         "ExitValuePerShare", bold=True)
    line(54 + o, "Exit-multiple terminal value / perpetuity growth terminal value - 1",
         "=ExitTV/TerminalValue-1", PCT, "ExitGap")
    line(55 + o, "Do they differ by more than the band?",
         '=IF(ABS(ExitGap)>ExitBand,"differ","agree")', None)


def _exit_sensitivity_sheet(wb: Workbook) -> None:
    s = _Sheet(wb, "Exit sensitivity", {"A": 26, **{get_column_letter(c): 14 for c in range(2, 7)}})
    s.put("A1", "Sensitivity: value per share at an exit multiple, WACC (rows) by exit multiple of "
                "the last forecast year's EBITDA (columns)", bold=True)
    s.put("A2", "Each cell is the DCF's forecast years discounted at its row's WACC plus a terminal "
                "value of its column's multiple x the last year's EBITDA, less net claims, over shares.")
    s.put("A4", "WACC \\ exit multiple", bold=True, fill=HEAD_FILL)
    cols = [get_column_letter(c) for c in range(2, 7)]
    for j, c in enumerate(cols, 1):
        s.put(f"{c}4", f"=ExitMultiple*(1+ExitStep{j})", fmt=MULTIPLE, bold=True, fill=HEAD_FILL)
    for i in range(1, 6):
        r = 4 + i
        s.put(f"A{r}", f"=WACC+RateStep{i}", fmt=PCT, bold=True, fill=HEAD_FILL)
        for c in cols:
            rr, m = f"$A{r}", f"{c}$4"
            f = (f"=(SUMPRODUCT(DCF_FCF,1/(1+{rr})^(DCF_Years-Shift))"
                 f"+{m}*EBITDA5/(1+{rr})^(LastYear-Shift)-NetClaims)/Shares")
            centre = i == 3 and c == "D"
            s.put(f"{c}{r}", f, fmt=PER_SHARE, bold=centre, fill=KEY_FILL if centre else None)
    s.name("ExitGrid", "B5:F9")


def _dcf_sensitivity_sheet(wb: Workbook, prows: dict[str, int] | None = None,
                           fade: bool = False) -> None:
    s = _Sheet(wb, "Sensitivity", {"A": 44, **{get_column_letter(c): 14 for c in range(2, 7)}})
    s.put("A1", "Sensitivity: DCF value per share, WACC (rows) by terminal growth (columns)",
          bold=True)
    s.put("A2", "Each cell is the whole DCF at its row's WACC and column's terminal growth: the "
                "free cash flows of the DCF sheet discounted at that WACC, plus the terminal "
                "value at that growth, less net claims, over shares."
                + (" With the fade, years 6-10 fade to the column's growth (rows 12 on)."
                   if fade else ""))
    s.put("A4", "WACC \\ terminal growth", bold=True, fill=HEAD_FILL)
    cols = [get_column_letter(c) for c in range(2, 7)]
    for j, c in enumerate(cols, 1):
        s.put(f"{c}4", f"=TerminalGrowth+GrowthStep{j}", fmt=PCT, bold=True, fill=HEAD_FILL)
    years5 = year_cols(val.YEARS)
    if fade:
        # Years 6-10 at each column's terminal growth: growth, revenue, NOPAT
        # and free cash flow as on the Projection sheet, then the first
        # terminal year's free cash flow.
        P = lambda key, c: f"Projection!{c}{prows[key]}"
        s.put("A11", "Years 6-10 at each column's terminal growth", bold=True)
        row, prev = 12, {c: P("revenue", years5[-1]) for c in cols}
        fcf_rows = []
        for k, pc in enumerate(year_cols(val.YEARS + val.FADE_YEARS)[val.YEARS:], 1):
            g, rv, npt, fcf = row, row + 1, row + 2, row + 3
            s.put(f"A{g}", f"Year {val.YEARS + k} growth")
            s.put(f"A{rv}", f"Year {val.YEARS + k} revenue")
            s.put(f"A{npt}", f"Year {val.YEARS + k} NOPAT")
            s.put(f"A{fcf}", f"Year {val.YEARS + k} free cash flow")
            for c in cols:
                s.put(f"{c}{g}", f"=Growth+({c}$4-Growth)*{k}/{val.FADE_YEARS}", fmt=PCT4)
                s.put(f"{c}{rv}", f"={prev[c]}*(1+{c}{g})", fmt=USD_M)
                s.put(f"{c}{npt}", f"={c}{rv}*{P('margin', pc)}*(1-TaxRate)", fmt=USD_M)
                s.put(f"{c}{fcf}", f"={c}{npt}-{c}{npt}*ReinvestmentRate-WCRate*({c}{rv}-{prev[c]})"
                                   f"-SBCShare*{c}{rv}", fmt=USD_M)
                prev[c] = f"{c}{rv}"
            fcf_rows.append(fcf)
            row += 4
        last_m = P("margin", year_cols(val.YEARS + val.FADE_YEARS)[-1])
        s.put(f"A{row}", "First terminal year's free cash flow")
        for c in cols:
            rv, npt = prev[c], f"{c}{fcf_rows[-1] - 1}"
            s.put(f"{c}{row}", f"=IF(RONICRule=1,{rv}*(1+{c}$4)*{last_m}*(1-TaxRate)*(1-{c}$4/RONIC)"
                               f"-SBCShare*{rv}*(1+{c}$4),({npt}*(1-ReinvestmentRate)-SBCShare*{rv})"
                               f"*(1+{c}$4)-WCRate*{rv}*{c}$4)", fmt=USD_M)
        tfcf_row = row
    for i in range(1, 6):
        r = 4 + i
        s.put(f"A{r}", f"=WACC+RateStep{i}", fmt=PCT, bold=True, fill=HEAD_FILL)
        for c in cols:
            rr, g = f"$A{r}", f"{c}$4"
            if fade:
                fade_pv = "+".join(f"{c}${fr}/(1+{rr})^({val.YEARS + k}-Shift)"
                                   for k, fr in enumerate(fcf_rows, 1))
                f = (f'=IF({rr}<={g},"rate <= growth",'
                     f"(SUMPRODUCT(DCF!$C$12:${years5[-1]}$12,1/(1+{rr})^(DCF!$C$11:${years5[-1]}$11"
                     f"-Shift))+{fade_pv}"
                     f"+{c}${tfcf_row}/({rr}-{g})*(1/(1+{rr})^(LastYear-Shift))-NetClaims)/Shares)")
            else:
                f = (f'=IF({rr}<={g},"rate <= growth",'
                     f"(SUMPRODUCT(DCF_FCF,1/(1+{rr})^(DCF_Years-Shift))"
                     f"+IF(RONICRule=1,TerminalNOPAT*(1-{g}/RONIC)-SBCShare*TerminalRevenue,"
                     f"TerminalCash*(1+{g})-TerminalWC*{g})/({rr}-{g})"
                     f"*(1/(1+{rr})^(LastYear-Shift))-NetClaims)/Shares)")
            s.put(f"{c}{r}", f, fmt=PER_SHARE, bold=(i == 3 and c == "D"),
                  fill=KEY_FILL if (i == 3 and c == "D") else None)
    s.name("SensitivityGrid", "B5:F9")


SIM_FIRST = 25        # the Simulation sheet's first run row


def _simulation_sheet(wb: Workbook, inputs: val.Inputs, a: val.Assumptions) -> None:
    """The Monte Carlo of the DCF card (valuation.simulate): the five ranges,
    the 10,000 runs the app drew (their inputs and value, stored as data in
    blue, the named range SimRuns) and the statistics as formulas over them."""
    sim = val.simulate(inputs.base, a, inputs.history, inputs.price)
    s = _Sheet(wb, "Simulation", {"A": 44, "B": 14, "C": 14, "D": 14, "E": 14, "F": 16, "G": 60})
    s.put("A1", f"Monte Carlo: {sim.runs:,} DCFs with five assumptions drawn together", bold=True)
    s.put("A2", "Revenue growth, operating margin, reinvestment rate, WACC and terminal growth are "
                "drawn from triangles (low, mode, high below; the mode is the slider), growth and "
                f"margin with a rank correlation of {sim.rank_corr_setting:.2f} through a Gaussian "
                f"copula, seed {sim.seed}; a run whose terminal growth is not below its WACC is "
                f"drawn again ({sim.redraws:,} were). Each run's value is the DCF sheet's model at "
                "its five inputs, the other assumptions at Inputs. Excel cannot draw the same "
                "random numbers, so the runs are stored as data (blue) and the statistics are "
                "formulas over them.", wrap=True)
    s.ws.row_dimensions[2].height = 75
    s.heading(4, ["Input", "Low", "Mode (slider)", "High", "", "", "Low and high from"])
    modes = {"revenue_growth": "=Growth", "operating_margin": "=Margin",
             "reinvestment_rate": "=ReinvestmentRate", "wacc": "=WACC",
             "terminal_growth": "=TerminalGrowth"}
    bounds = {"wacc": ("=WACC+RateStep1", "=WACC+RateStep5"),
              "terminal_growth": ("=TerminalGrowth+GrowthStep1", "=TerminalGrowth+GrowthStep5")}
    for k, rg in enumerate(sim.ranges, 5):
        s.put(f"A{k}", rg.label)
        lo, hi = bounds.get(rg.key, (rg.low, rg.high))
        for col, v in (("B", lo), ("D", hi)):
            s.put(f"{col}{k}", v, fmt=PCT, colour=None if isinstance(v, str) else BLUE)
        s.put(f"C{k}", modes[rg.key], fmt=PCT, colour=GREEN)
        s.put(f"G{k}", rg.source)
    s.name("SimBounds", "B5:D9")
    last = SIM_FIRST + sim.runs - 1
    s.name("SimRuns", f"A{SIM_FIRST}:F{last}")
    s.name("SimValues", f"F{SIM_FIRST}:F{last}")
    s.heading(11, ["Statistic", "Value"])
    lines = [("SimCount", "Runs", "=COUNT(SimValues)", "#,##0"),
             ("SimBase", "Base case: the DCF sheet's value per share", "=ValuePerShare", PER_SHARE)]
    for p in val.SIM_PERCENTILES:
        n = round(p * 100)
        lines.append((f"SimP{n}", f"{n}th percentile: PERCENTILE.INC", f"=_xlfn.PERCENTILE.INC(SimValues,{p})",
                      PER_SHARE))
    lines += [("SimMean", "Mean: AVERAGE", "=AVERAGE(SimValues)", PER_SHARE),
              ("SimSD", "Standard deviation: STDEV.S", "=_xlfn.STDEV.S(SimValues)", PER_SHARE),
              ("SimSE", "Sampling error of the mean = SD / SQRT(runs)", "=SimSD/SQRT(SimCount)",
               PER_SHARE)]
    if inputs.price is not None:
        lines.append(("SimAboveClose", "Share of runs above the close: COUNTIF / runs",
                      '=COUNTIF(SimValues,">"&Close)/SimCount', PCT))
    for k, (name, label, formula, fmt) in enumerate(lines, 12):
        s.put(f"A{k}", label)
        s.put(f"B{k}", formula, fmt=fmt, bold=name.startswith("SimP"))
        s.name(name, f"B{k}")
    s.heading(SIM_FIRST - 1, ["Revenue growth", "Operating margin", "Reinvestment rate", "WACC",
                              "Terminal growth", "Value per share"])
    cols = [sim.draws[k] for k in val.SIM_KEYS] + [sim.values]
    ws = s.ws
    blue = Font(name=FONT, color=BLUE)
    for i in range(sim.runs):
        r = SIM_FIRST + i
        for j, col in enumerate(cols):
            c = ws.cell(row=r, column=j + 1, value=float(col[i]))
            c.font = blue
            c.number_format = PER_SHARE if j == 5 else PCT4


def dcf_workbook(inputs: val.Inputs, overrides: dict | None, rows: list[dict],
                 sources: Sources | None = None,
                 peer_exit: "mu.ExitMultiple | None" = None) -> bytes:
    """The DCF workbook (.xlsx bytes) at these slider values, with the
    terminal value cross-check at the peers' median EV/EBITDA when one is
    given. Raises NotAvailable when the app shows no DCF value for them."""
    overrides = overrides or {}
    if inputs.risk_free is None:
        raise NotAvailable("no 10-year Treasury yield is stored")
    if inputs.base is None:
        raise NotAvailable("the latest filing lacks "
                           + ", ".join(m.replace("_", " ") for m in inputs.missing_base))
    a = inputs.assumptions(overrides)
    if a is None:
        raise NotAvailable("set " + ", ".join(s.label.lower() for s in
                                              inputs.missing_assumptions(overrides)))
    if a.discount_rate <= a.terminal_growth:
        raise NotAvailable("the WACC must be above terminal growth")
    proj = pj.project(rows, inputs.base, a)
    n = val.YEARS + (val.FADE_YEARS if a.fade else 0)
    wb = Workbook()
    _dcf_inputs(wb, inputs, a, rows, proj, sources, peer_exit)
    prows = _projection_sheet(wb, inputs, proj, n)
    _dcf_sheet(wb, inputs, prows, n)
    _dcf_sensitivity_sheet(wb, prows, a.fade)
    if "ExitMultiple" in wb.defined_names:
        _exit_sensitivity_sheet(wb)
    if inputs.beta_fit is not None and inputs.beta_fit.value is not None:
        _beta_sheet(wb, inputs)
    _simulation_sheet(wb, inputs, a)
    _sources_sheet(wb, sources, inputs)
    return _save(wb)


# ---------------------------------------------------------------- the residual income workbook

def _ri_inputs(wb: Workbook, inputs: val.Inputs, a: val.RIAssumptions,
               sources: Sources | None) -> None:
    inp = _Inputs(wb, f"{inputs.name}: residual income model inputs")
    _company_lines(inp, inputs, "at the residual income card's slider positions")
    fy = inputs.fiscal_year
    inp.section("Assumptions (the residual income card's sliders, as fractions)")
    for s in val.RI_SPECS:
        v = getattr(a, s.key)
        concepts, years = RI_CONCEPTS.get(s.key, ((), 0))
        tags, accs = sources.behind(list(concepts), fy, years) if sources and concepts else ("", "")
        if s.key in ("cost_of_equity", "fade"):
            accs = "not from a filing"
        how = _assumption_source(s.key, v, inputs.ri_defaults[s.key], s.scale)
        if tags:
            how += f". Lines: {tags}"
        inp.add(RI_NAMES[s.key], s.label, v, PCT4, "%", how, accs, s.explain)
    inp.section(f"Starting figures (FY{fy} 10-K)")
    tag, acc = _fact_cols(sources, "equity", fy)
    inp.add("BookEquity0", f"Book equity, FY{fy}", inputs.book_equity, "#,##0", "$", tag, acc,
            "B_0: what shareholders own at the end of the latest fiscal year.")
    sh_tag = ("toy company built in the test" if sources is None else
              f"cover page shares on {inputs.shares_as_of}"
              + (f" x {inputs.shares_split_factor:g} for splits since" if inputs.shares_split_factor != 1 else ""))
    sh_acc = sources.shares[1] if sources and sources.shares else ""
    inp.add("Shares", "Shares outstanding (cover page)", inputs.shares, "#,##0", "shares", sh_tag,
            sh_acc, "Value per share = equity value / this count.")
    if inputs.price is not None:
        inp.add("Close", f"Close on {inputs.price_date}", inputs.price, PER_SHARE, "$",
                "stored daily close", "not from a filing", "Compared with the value per share.")
    inp.section("Sensitivity grid steps (added to the base case)")
    for i, st in enumerate(val.RI_RATE_STEPS, 1):
        inp.add(f"RateStep{i}", f"Cost of equity step {i}", st, PCT, "%", "valuation.RI_RATE_STEPS",
                "", "Row i of the grid is the cost of equity + this step.")
    for j, st in enumerate(val.RI_ROE_STEPS, 1):
        inp.add(f"ROEStep{j}", f"ROE step {j}", st, PCT, "%", "valuation.RI_ROE_STEPS", "",
                "Column j of the grid is ROE + this step.")


RI_ROWS = (("opening_book", "Opening book equity"), ("net_income", "Net income = ROE x opening book"),
           ("dividends", "Dividends = payout x net income"),
           ("closing_book", "Closing book equity = opening + net income - dividends"),
           ("residual_income", "Residual income = (ROE - cost of equity) x opening book"),
           ("discount_factor", "Discount factor = 1 / (1 + cost of equity)^t"),
           ("pv", "Present value"))


def _ri_sheet(wb: Workbook, inputs: val.Inputs) -> None:
    s = _Sheet(wb, "Residual income", {"A": 60, "B": 16, **{c: 14 for c in YEAR_COLS}})
    s.put("A1", "Residual income: book equity plus the present value of returns above the cost "
                "of equity", bold=True)
    s.heading(3, ["USD m", ""] + [f"Year {t}" for t in range(1, val.RI_YEARS + 1)])
    s.put("A4", "Year t")
    for t, c in enumerate(YEAR_COLS, 1):
        s.put(f"{c}4", t, fmt="0", bold=True)
    rows = {k: 5 + i for i, (k, _) in enumerate(RI_ROWS)}
    f = {
        "opening_book": lambda c, p: "=BookEquity0" if p is None else f"={p}{rows['closing_book']}",
        "net_income": lambda c, p: f"=ROE*{c}{rows['opening_book']}",
        "dividends": lambda c, p: f"=Payout*{c}{rows['net_income']}",
        "closing_book": lambda c, p: f"={c}{rows['opening_book']}+{c}{rows['net_income']}"
                                     f"-{c}{rows['dividends']}",
        "residual_income": lambda c, p: f"=(ROE-CostOfEquity)*{c}{rows['opening_book']}",
        "discount_factor": lambda c, p: f"=1/(1+CostOfEquity)^{c}4",
        "pv": lambda c, p: f"={c}{rows['residual_income']}*{c}{rows['discount_factor']}",
    }
    for key, label in RI_ROWS:
        r = rows[key]
        s.put(f"A{r}", label)
        for i, c in enumerate(YEAR_COLS):
            s.put(f"{c}{r}", f[key](c, YEAR_COLS[i - 1] if i else None),
                  fmt=FACTOR if key == "discount_factor" else USD_M)
        s.name(f"RI_{key}", f"{YEAR_COLS[0]}{r}:{YEAR_COLS[-1]}{r}")
    s.name("RI_Years", f"{YEAR_COLS[0]}4:{YEAR_COLS[-1]}4")
    last = YEAR_COLS[-1]

    def line(r, label, formula, fmt, name=None, bold=False, fill=None):
        s.put(f"A{r}", label, bold=bold)
        s.put(f"B{r}", formula, fmt=fmt, bold=bold, fill=fill)
        if name:
            s.name(name, f"B{r}")

    s.put("A13", "After year five", bold=True)
    line(14, "Growth of book equity g = ROE x (1 - payout)", "=ROE*(1-Payout)", PCT4, "BookGrowth")
    line(15, "Persistence q = (1 + g) x (1 - fade)", "=(1+BookGrowth)*(1-Fade)", FACTOR, "Persistence")
    line(16, "Present value of residual income, years 1-5", "=SUM(RI_pv)", USD_M, "PVResidual")
    line(17, "Terminal value = RI_5 x q / (1 + cost of equity - q)",
         f"={last}{rows['residual_income']}*Persistence/(1+CostOfEquity-Persistence)", USD_M,
         "TerminalValue")
    line(18, "Terminal value today", f"=TerminalValue*{last}{rows['discount_factor']}", USD_M,
         "PVTerminal")
    line(19, f"Book equity, FY{inputs.fiscal_year}", "=BookEquity0", USD_M)
    line(20, "Equity value = book equity + present values", "=BookEquity0+PVResidual+PVTerminal",
         USD_M, "EquityValue", bold=True)
    line(21, "Shares outstanding (cover page)", "=Shares", SHARES)
    line(22, "Residual income value per share", "=EquityValue/Shares", PER_SHARE, "ValuePerShare",
         bold=True, fill=KEY_FILL)
    line(23, "Book equity per share", "=BookEquity0/Shares", PER_SHARE, "BookPerShare")
    line(24, "Implied price-to-book = value / book per share", "=ValuePerShare/BookPerShare",
         MULTIPLE)
    if inputs.price is not None:
        line(25, f"Close on {inputs.price_date}", "=Close", PER_SHARE)
        line(26, "Value / close - 1", "=ValuePerShare/Close-1", PCT)


def _ri_sensitivity_sheet(wb: Workbook) -> None:
    s = _Sheet(wb, "Sensitivity", {"A": 28, **{get_column_letter(c): 14 for c in range(2, 7)}})
    s.put("A1", "Sensitivity: residual income value per share, cost of equity (rows) by ROE "
                "(columns)", bold=True)
    s.put("A2", "Each cell is the whole model at its row's cost of equity r and column's ROE e: "
                "book equity grows at e x (1 - payout), so opening book in year t is "
                "B_0 x (1 + e x (1 - payout))^(t - 1); 'no limit' where q is not below 1 + r.")
    s.put("A4", "Cost of equity \\ ROE", bold=True, fill=HEAD_FILL)
    cols = [get_column_letter(c) for c in range(2, 7)]
    for j, c in enumerate(cols, 1):
        s.put(f"{c}4", f"=ROE+ROEStep{j}", fmt=PCT, bold=True, fill=HEAD_FILL)
    for i in range(1, 6):
        r = 4 + i
        s.put(f"A{r}", f"=CostOfEquity+RateStep{i}", fmt=PCT, bold=True, fill=HEAD_FILL)
        for c in cols:
            rr, e = f"$A{r}", f"{c}$4"
            g = f"(1+{e}*(1-Payout))"
            q = f"({g}*(1-Fade))"
            f = (f'=IF({q}>=1+{rr},"no limit",'
                 f"(BookEquity0+SUMPRODUCT(({e}-{rr})*BookEquity0*{g}^(RI_Years-1),1/(1+{rr})^RI_Years)"
                 f"+({e}-{rr})*BookEquity0*{g}^('Residual income'!$G$4-1)*{q}/(1+{rr}-{q})"
                 f"/(1+{rr})^'Residual income'!$G$4)/Shares)")
            s.put(f"{c}{r}", f, fmt=PER_SHARE, bold=(i == 3 and c == "D"),
                  fill=KEY_FILL if (i == 3 and c == "D") else None)
    s.name("SensitivityGrid", "B5:F9")


def ri_workbook(inputs: val.Inputs, overrides: dict | None, sources: Sources | None = None) -> bytes:
    """The residual income workbook (.xlsx bytes) at these slider values.
    Raises NotAvailable when the app shows no residual income value."""
    if inputs.ri_missing:
        raise NotAvailable("; ".join(inputs.ri_missing))
    a = inputs.ri_assumptions(overrides or {})
    if a is None:
        raise NotAvailable("set every residual income assumption without a default")
    if a.persistence >= 1 + a.cost_of_equity:
        raise NotAvailable("residual income would grow at or above the cost of equity for ever")
    wb = Workbook()
    _ri_inputs(wb, inputs, a, sources)
    _ri_sheet(wb, inputs)
    _ri_sensitivity_sheet(wb)
    _sources_sheet(wb, sources, inputs)
    return _save(wb)


# ---------------------------------------------------------------- what the buttons call

def company_dcf_xlsx(con, ticker: str, overrides: dict | None,
                     peer_tickers: list[str] | None = None) -> bytes:
    """The company's DCF workbook; the exit multiple from these peers (the
    fitted peer model's five nearest when None)."""
    inputs = val.company_inputs(con, ticker)
    if peer_tickers is None:
        peer_tickers = [p.ticker for p in pr.load(con).peers.get(ticker, [])]
    peer_exit = (mu.exit_multiple(mu.value(con, ticker, peer_tickers).peers) if peer_tickers
                 else None)
    return dcf_workbook(inputs, overrides, pj.company_rows(con, ticker), stored_sources(con, inputs),
                        peer_exit)


def company_ri_xlsx(con, ticker: str, overrides: dict | None) -> bytes:
    inputs = val.company_inputs(con, ticker)
    return ri_workbook(inputs, overrides, stored_sources(con, inputs))


def sheet_names(data: bytes) -> list[str]:
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(data), read_only=True).sheetnames


def filename(ticker: str, model: str) -> str:
    return f"{ticker}-{model}-model.xlsx"
