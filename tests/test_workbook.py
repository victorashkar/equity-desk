"""The exported valuation workbook (workbook.py), recalculated by an
independent evaluator.

openpyxl writes formulas without results, so every test here runs the
workbook through the `formulas` package, a Python implementation of Excel's
calculation that shares no code with valuation.py or projection.py. For a
toy company worked by hand, for Coca-Cola and for JPMorgan Chase's residual
income model:

1. the value per share, every sensitivity grid cell and every projected line
   equal the app's to the cent;
2. changing one input cell and recalculating gives the app's value at that
   slider position;
3. no cell holds a typed-in result: outside the Inputs sheet every number is
   a formula (the year numbers 1..5 heading the columns aside), every typed
   number on Inputs has a defined name, and no formula reads the Sources sheet;
4. every input carries its source and every filed one its accession, and the
   card's button writes the file.
"""

import io
from dataclasses import replace
import re
from pathlib import Path

import formulas
import openpyxl
import pytest
from openpyxl.utils import get_column_letter, range_boundaries

from equity_desk import multiples as mu
from equity_desk import projection as pj
from equity_desk import valuation as val
from equity_desk import workbook as xw
from equity_desk.views.dcf import overrides_from_sliders, slider_state
from equity_desk.views.download import download_model
from equity_desk.views.residual import overrides_from_ri_sliders, ri_slider_state

CENT = 0.005
# Every labelled line of the Projection sheet: the free cash flow build and the statements.
LINES = sum(label is not None for _, label, _ in xw.FCF_ROWS + xw.STATEMENT_ROWS)


# ---------------------------------------------------------------- the evaluator

class Calc:
    """A workbook recalculated by `formulas`: values by sheet and cell, and
    by defined name."""

    def __init__(self, data: bytes, path: Path):
        path.write_bytes(data)
        self.wb = openpyxl.load_workbook(path)
        sol = formulas.ExcelModel().loads(str(path)).finish().calculate()
        self.values = {}
        for k, v in sol.items():
            m = re.match(r"'\[[^\]]+\](.+)'!([A-Z]+\d+)$", k)
            if m:
                self.values[(m.group(1), m.group(2))] = v.value[0][0]
        self.formula_cells = [(ws.title, c.coordinate) for ws in self.wb for row in ws.iter_rows()
                              for c in row if isinstance(c.value, str) and c.value.startswith("=")]

    def cells(self, name: str) -> list[tuple[str, str]]:
        text = self.wb.defined_names[name].attr_text
        sheet, ref = text.rsplit("!", 1)
        sheet = sheet.strip("'")
        c1, r1, c2, r2 = range_boundaries(ref.replace("$", ""))
        return [(sheet, f"{get_column_letter(c)}{r}") for r in range(r1, r2 + 1)
                for c in range(c1, c2 + 1)]

    def get(self, name: str):
        out = [self.value(*c) for c in self.cells(name)]
        return out[0] if len(out) == 1 else out

    def value(self, sheet: str, ref: str):
        v = self.values[(sheet.upper(), ref)]
        return v if isinstance(v, str) else float(v)


def recalc(data: bytes, tmp_path: Path, name: str = "model.xlsx") -> Calc:
    return Calc(data, tmp_path / name)


def set_input(data: bytes, name: str, value: float) -> bytes:
    """The workbook with one Inputs cell typed over, as a reader would."""
    wb = openpyxl.load_workbook(io.BytesIO(data))
    sheet, ref = wb.defined_names[name].attr_text.rsplit("!", 1)
    wb[sheet.strip("'")][ref.replace("$", "")].value = value
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def grid_matches(calc: Calc, grid: val.Grid, none_text: str):
    cells = calc.get("SensitivityGrid")
    flat = [v for row in grid.values for v in row]
    assert len(cells) == len(flat) == 25
    for got, want in zip(cells, flat):
        if want is None:
            assert got == none_text
        else:
            assert got == pytest.approx(want, abs=CENT)


def dcf_matches(calc: Calc, base: val.Base, a: val.Assumptions, rows: list[dict] | None,
                terms: pj.Terms | None = None):
    """Value per share, the grid and every projected line against the app;
    the projected lines to one part in 10^9."""
    r = val.dcf(base, a)
    assert calc.get("ValuePerShare") == pytest.approx(r.per_share, abs=CENT)
    assert calc.get("EnterpriseValue") == pytest.approx(r.enterprise_value, abs=CENT)
    assert calc.get("WACC") == pytest.approx(a.wacc, abs=1e-15)
    assert calc.get("DCF_FCF") == pytest.approx([y.fcf for y in r.years], abs=CENT)
    grid_matches(calc, val.sensitivity(base, a), "rate <= growth")
    if rows is None:
        return
    p = pj.project(rows, base, a, terms)
    checked = 0
    for key, _, _ in xw.FCF_ROWS + xw.STATEMENT_ROWS:
        if _ is None or f"P_{key}" not in calc.wb.defined_names:
            continue
        got = calc.get(f"P_{key}")
        want = [getattr(c, key) for c in p.projected]
        for g, w in zip(got, want):
            if w is None:
                assert g == xw.NA, key
            else:
                # A line that nets to nothing (the balance gap, cash after a
                # buyback that spends it all) is 0 to a tenth of a cent.
                assert g == pytest.approx(w, rel=1e-9, abs=1e-3), key
        checked += 1
    return checked


def no_typed_results(calc: Calc):
    """Outside Inputs and Sources every number is a formula, except the year
    numbers heading the projected columns, the stored closes on the Beta
    sheet (the named range BetaCloses) and the Simulation sheet's runs and
    range ends (SimRuns, SimBounds); every typed number on Inputs is a
    named input in column C; no formula reads Sources."""
    named = {c for n in calc.wb.defined_names for c in calc.cells(n) if c[0] == "Inputs"}
    closes = set(calc.cells("BetaCloses")) if "BetaCloses" in calc.wb.defined_names else set()
    runs = {c for n in ("SimRuns", "SimBounds") if n in calc.wb.defined_names for c in calc.cells(n)}
    for ws in calc.wb:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    assert "Sources" not in v, (ws.title, c.coordinate)
                    continue
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    continue
                if ws.title == "Inputs":
                    assert (ws.title, c.coordinate) in named, c.coordinate
                elif ws.title == "Beta":
                    assert (ws.title, c.coordinate) in closes, c.coordinate
                elif ws.title == "Simulation":
                    assert (ws.title, c.coordinate) in runs, c.coordinate
                elif ws.title != "Sources":
                    assert c.row == 4 and v in range(1, 6), (ws.title, c.coordinate, v)


def evaluated_without_error(calc: Calc):
    for sheet, ref in calc.formula_cells:
        v = calc.values[(sheet.upper(), ref)]
        assert not (isinstance(v, str) and v.startswith("#")) and \
            not isinstance(v, formulas.functions.XlError), (sheet, ref, v)


# ---------------------------------------------------------------- 1. the toy company, by hand

# The toy company of tests/test_projection.py: revenue 1,000, current assets
# 400, current liabilities 250 (100 short-term debt), long-term debt 300, cash
# 150, net PP&E 300, equity 500, depreciation 50, net income 120, dividends 60.
TOY = {"fiscal_year": 2025, "revenue": 1000.0, "operating_income": 200.0, "depreciation": 50.0,
       "net_income": 120.0, "dividends_paid": 60.0, "cash": 150.0, "current_assets": 400.0,
       "current_liabilities": 250.0, "short_term_debt": 100.0, "long_term_debt": 300.0,
       "ppe_net": 300.0, "equity": 500.0}
TOY_DEFAULTS = {"revenue_growth": 0.10, "operating_margin": 0.20, "tax_rate": 0.25,
                "reinvestment_rate": 0.20, "working_capital_rate": 0.10, "beta": 1.0,
                "equity_risk_premium": 0.05, "cost_of_debt": 0.05, "debt_weight": 0.0,
                "terminal_growth": 0.02, "sbc_rate": 0.01}


def toy_inputs(**changes) -> val.Inputs:
    base = val.Base(revenue=1000.0, total_debt=400.0, cash=150.0, shares=100.0)
    i = val.Inputs(ticker="TOY", name="Toy company", sic="2086", fiscal_year=2025, base=base,
                   missing_base=[], shares_as_of="2026-01-31", price=None, price_date=None,
                   risk_free=0.04, risk_free_date="2026-12-01",
                   defaults={k: val.Default(v, "toy default") for k, v in TOY_DEFAULTS.items()},
                   shares=100.0, book_equity=1_000.0,
                   ri_defaults={"roe": val.Default(0.12, "toy"),
                                "payout_ratio": val.Default(0.5, "toy"),
                                "cost_of_equity": val.Default(0.10, "toy"),
                                "fade": val.Default(0.20, "toy")})
    for k, v in changes.items():
        setattr(i, k, v)
    return i


def test_toy_dcf_worked_by_hand_and_equal_to_the_app(tmp_path):
    inputs = toy_inputs()
    data = xw.dcf_workbook(inputs, {}, [TOY])
    calc = recalc(data, tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    # Year 1 by hand (as tests/test_projection.py): revenue 1,100, NOPAT
    # 1,100 x 20% x 75% = 165, capex beyond depreciation 33, working capital
    # 10% x 100 = 10; the margin already holds the 1% stock pay expense, so no
    # stock pay line and free cash flow 165 - 33 - 10 = 122;
    # interest 5% x 400 = 20, net income (220 - 20) x 75% = 150, dividends 75.
    year1 = {"P_revenue": 1100, "P_nopat": 165, "P_net_capex": 33, "P_change_wc": 10,
             "P_stock_pay": 0, "P_dcf_fcf": 122, "P_sbc_addback": 0, "P_buyback": 0,
             "P_interest": 20, "P_net_income": 150, "P_dividends": 75, "P_debt": 440,
             "P_balance_gap": 0}
    for name, want in year1.items():
        assert calc.get(name)[0] == pytest.approx(want, abs=1e-9), name
    # WACC = 4% + 1 x 5% = 9% (no debt weight); year 1 discounted by 1 / 1.09.
    assert calc.get("WACC") == pytest.approx(0.09, abs=1e-15)
    assert calc.get("SBCShare") == 0 and calc.get("SBCInMargin") == 1
    assert calc.value("DCF", "C13") == pytest.approx(1 / 1.09, rel=1e-15)
    a = inputs.assumptions({})
    checked = dcf_matches(calc, inputs.base, a, [TOY])
    assert checked == LINES       # every projected line of the card
    # The grid's corner where WACC 8% is above growth 3%: a whole DCF.
    assert calc.get("SensitivityGrid")[4] == pytest.approx(
        val.dcf(inputs.base, a, 0.08, 0.03).per_share, abs=CENT)


def test_toy_stock_pay_switch_off_adds_it_back(tmp_path):
    # Switch off: 1% x 1,100 = 11 added back, the line -11, free cash flow
    # 122 + 11 = 133, operating cash flow 150 + 55 + 11 - 10 = 206; equity
    # 500 + 150 - 75 + 11 = 586, and the books still balance.
    inputs = toy_inputs()
    over = {val.COUNT_SBC: False}
    calc = recalc(xw.dcf_workbook(inputs, over, [TOY]), tmp_path)
    evaluated_without_error(calc)
    a = inputs.assumptions(over)
    assert dcf_matches(calc, inputs.base, a, [TOY]) == LINES
    year1 = {"P_stock_pay": -11, "P_sbc_addback": 11, "P_buyback": 0, "P_dcf_fcf": 133,
             "P_operating_cash_flow": 206, "P_equity": 586, "P_balance_gap": 0}
    for name, want in year1.items():
        assert calc.get(name)[0] == pytest.approx(want, abs=1e-9), name
    assert calc.get("SBCShare") == pytest.approx(-0.01, abs=1e-15)


def test_toy_switches_and_no_depreciation_line(tmp_path):
    # Mid-year discounting on, stock pay off, and no depreciation tagged: the
    # reinvestment rate then comes from reported free cash flow (rule 2), which
    # already adds stock pay back, so there is no line either way round. The
    # workbook follows the switches and says 'not available' where the card does.
    row = {k: v for k, v in TOY.items() if k != "depreciation"}
    inputs = toy_inputs(sbc_in_margin=False)
    over = {val.MID_YEAR: True, val.COUNT_SBC: False}
    calc = recalc(xw.dcf_workbook(inputs, over, [row]), tmp_path)
    evaluated_without_error(calc)
    a = inputs.assumptions(over)
    assert a.mid_year and not a.count_sbc
    dcf_matches(calc, inputs.base, a, [row])
    assert calc.get("P_stock_pay") == [0.0] * 5
    assert calc.get("P_capex") == [xw.NA] * 5
    # Rule 2 with the switch on: 1% x 1,100 = 11 bought back, free cash flow 111.
    calc = recalc(xw.dcf_workbook(inputs, {}, [row]), tmp_path, "on.xlsx")
    assert dcf_matches(calc, inputs.base, inputs.assumptions({}), [row])
    assert (calc.get("P_stock_pay")[0], calc.get("P_buyback")[0], calc.get("P_dcf_fcf")[0]) == \
        pytest.approx((11, 11, 111), abs=1e-9)


def test_toy_grid_shows_where_the_rate_does_not_exceed_growth(tmp_path):
    # WACC 4% + 0.3 x 5% = 5.5%, growth 4%: the WACC - 1 point row meets
    # growth 4.5% and 5%, where the card says 'rate <= growth'.
    inputs = toy_inputs()
    over = {"beta": 0.3, "terminal_growth": 0.04}
    calc = recalc(xw.dcf_workbook(inputs, over, [TOY]), tmp_path)
    a = inputs.assumptions(over)
    grid = val.sensitivity(inputs.base, a)
    assert sum(v is None for row in grid.values for v in row) > 0
    grid_matches(calc, grid, "rate <= growth")


def test_toy_bank_residual_income_by_hand(tmp_path):
    # Book equity 1,000 on 100 shares, ROE 12%, half paid out, cost of equity
    # 10%, fade 20%: year 1 residual income (12% - 10%) x 1,000 = 20; q =
    # 1.06 x 0.8 = 0.848.
    inputs = toy_inputs(sic="6021")
    calc = recalc(xw.ri_workbook(inputs, {}), tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    assert calc.get("RI_residual_income")[0] == pytest.approx(20, abs=1e-9)
    assert calc.get("Persistence") == pytest.approx(0.848, abs=1e-15)
    a = inputs.ri_assumptions({})
    r = val.residual_income(1_000, 100, a)
    assert calc.get("ValuePerShare") == pytest.approx(r.per_share, abs=CENT)
    assert calc.get("RI_pv") == pytest.approx([y.pv for y in r.years], abs=CENT)
    grid_matches(calc, val.ri_sensitivity(1_000, 100, a), "no limit")


def test_no_model_when_the_card_has_no_value():
    inputs = toy_inputs()
    with pytest.raises(xw.NotAvailable, match="WACC must be above"):
        xw.dcf_workbook(inputs, {"terminal_growth": 0.04, "beta": 0.0}, [TOY])
    inputs.defaults["operating_margin"] = val.Default(None, "not available")
    with pytest.raises(xw.NotAvailable, match="operating margin"):
        xw.dcf_workbook(inputs, {}, [TOY])


# ---------------------------------------------------------------- 2. Coca-Cola and JPMorgan

def ko_sliders(wh):
    """The DCF card's sliders as Coca-Cola's page loads them."""
    inputs = val.company_inputs(wh, "KO")
    values, _ = slider_state(inputs)
    return inputs, values


def test_coca_cola_workbook_equals_the_app_to_the_cent(wh, tmp_path):
    inputs, values = ko_sliders(wh)
    over = overrides_from_sliders(values, False, True, inputs)
    data = xw.company_dcf_xlsx(wh, "KO", over)
    calc = recalc(data, tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    a = inputs.assumptions(over)
    rows = pj.company_rows(wh, "KO")
    terms = pj.terms_for(inputs, over)
    assert calc.get("InterestRate") > 0 and calc.get("BuybackRatio") > 0
    assert dcf_matches(calc, inputs.base, a, rows, terms) == LINES == 44   # 220 projected numbers
    # 365 on the model's sheets, 131 on the Beta sheet and the Inputs beta linked to it
    # and 6 on the Inputs sheet, 5 of them for the synthetic rating (coverage, rating,
    # spread, synthetic cost of debt and DebtCost); 56 of the names are the
    # rating table's and those five
    assert len(calc.formula_cells) == 520 and len(calc.wb.defined_names) == 214   # README
    assert round(calc.get("ValuePerShare"), 2) == 58.35


def test_coca_cola_workbook_with_stock_pay_added_back_equals_the_app(wh, tmp_path):
    # The switch off: the stock pay slider's share of revenue added back, the
    # card's value at those slider positions and the workbook's to the cent
    # ($60.43 with every slider at its step, $60.42 at the unrounded defaults).
    inputs, values = ko_sliders(wh)
    over = overrides_from_sliders(values, False, False)
    calc = recalc(xw.company_dcf_xlsx(wh, "KO", over), tmp_path)
    evaluated_without_error(calc)
    a = inputs.assumptions(over)
    assert dcf_matches(calc, inputs.base, a, pj.company_rows(wh, "KO"),
                       pj.terms_for(inputs, over)) == LINES
    assert round(calc.get("ValuePerShare"), 2) == 60.43
    assert calc.get("P_sbc_addback")[0] == pytest.approx(-calc.get("P_stock_pay")[0])


def test_coca_cola_changed_input_cell_equals_the_app_at_that_slider(wh, tmp_path):
    # Revenue growth typed as 6% in the workbook against the card with the
    # growth slider moved to 6.0, and the WACC's beta moved to 0.80 the same way.
    inputs, values = ko_sliders(wh)
    data = xw.company_dcf_xlsx(wh, "KO", overrides_from_sliders(values))
    keys = [s.key for s in val.SPECS]
    for key, name, slider, typed in (("revenue_growth", "Growth", 6.0, 0.06),
                                     ("beta", "Beta", 0.8, 0.8)):
        moved = list(values)
        moved[keys.index(key)] = slider
        over = overrides_from_sliders(moved)
        calc = recalc(set_input(data, name, typed), tmp_path, f"{name}.xlsx")
        a = inputs.assumptions(over)
        want = val.dcf(inputs.base, a).per_share
        assert calc.get("ValuePerShare") == pytest.approx(want, abs=CENT)
        if name == "Growth":
            assert round(want, 2) == 65.63   # HOW_IT_WORKS
        assert calc.get("ValuePerShare") != pytest.approx(
            val.dcf(inputs.base, inputs.assumptions(overrides_from_sliders(values))).per_share, abs=CENT)
        dcf_matches(calc, inputs.base, a, pj.company_rows(wh, "KO"), pj.terms_for(inputs, over))


def test_jpmorgan_residual_income_workbook_equals_the_app(wh, tmp_path):
    inputs = val.company_inputs(wh, "JPM")
    values, _ = ri_slider_state(inputs)
    over = overrides_from_ri_sliders(values, inputs)
    calc = recalc(xw.company_ri_xlsx(wh, "JPM", over), tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    a = inputs.ri_assumptions(over)
    r = val.residual_income(inputs.book_equity, inputs.shares, a)
    assert calc.get("ValuePerShare") == pytest.approx(r.per_share, abs=CENT)
    for key in ("opening_book", "net_income", "dividends", "closing_book", "residual_income", "pv"):
        assert calc.get(f"RI_{key}") == pytest.approx([getattr(y, key) for y in r.years], abs=CENT)
    grid_matches(calc, val.ri_sensitivity(inputs.book_equity, inputs.shares, a), "no limit")

    # ROE typed as 15% against the card with the ROE slider at 15.
    moved = list(values)
    moved[[s.key for s in val.RI_SPECS].index("roe")] = 15.0
    a2 = inputs.ri_assumptions(overrides_from_ri_sliders(moved, inputs))
    data = set_input(xw.company_ri_xlsx(wh, "JPM", over), "ROE", 0.15)
    calc2 = recalc(data, tmp_path, "roe.xlsx")
    want = val.residual_income(inputs.book_equity, inputs.shares, a2).per_share
    assert calc2.get("ValuePerShare") == pytest.approx(want, abs=CENT)
    grid_matches(calc2, val.ri_sensitivity(inputs.book_equity, inputs.shares, a2), "no limit")


# ---------------------------------------------------------------- 3. sources and the button

def test_inputs_carry_their_tags_accessions_and_explanations(wh):
    data = xw.company_dcf_xlsx(wh, "KO", {})
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb["Inputs"]
    rows = {r[0].value: [c.value for c in r] for r in ws.iter_rows() if r[0].value}
    assert wb.sheetnames == ["Inputs", "Projection", "DCF", "Sensitivity", "Exit sensitivity", "Beta",
                             "Simulation", "Sources"]
    for s in val.SPECS:
        name, label, value, unit, source, acc, explain = rows[xw.DCF_NAMES[s.key]]
        assert label == s.label and explain == s.explain and source
        if s.key == "beta":
            # the default beta is the regression's, so the cell links to the Beta sheet
            assert value == "=BetaRegression" and "Linked: the Beta sheet's SLOPE" in source
            continue
        assert value == pytest.approx(inputs_value(wh, s.key))
    # Revenue is the FY2025 10-K's Revenues fact with its accession.
    rev = rows["Revenue0"]
    assert rev[2] == 47_941_000_000 and rev[4].startswith("Revenues (FY2025 10-K")
    assert rev[5] == "0001628280-26-010047"
    assert "0001628280-26-010047 (FY2025)" in rows["Margin"][5]
    assert "OperatingIncomeLoss" in rows["Margin"][4]
    assert rows["Shares"][5] == "0001628280-26-067844"
    src = wb["Sources"]
    assert any(c.value == "0001628280-26-010047" for c in src["E"])
    # Number formats: percentages for rates, millions for amounts.
    assert ws[wb.defined_names["Growth"].attr_text.split("!")[1].replace("$", "")].number_format == xw.PCT4
    assert wb.calculation.fullCalcOnLoad


def inputs_value(wh, key):
    return val.company_inputs(wh, "KO").defaults[key].value


def test_download_button_writes_the_file_or_says_why_not(wh):
    from equity_desk.app import create_app
    app = create_app(wh, llm=None)
    assert any("dcf-download.data" in k for k in app.callback_map)
    assert any("ri-download.data" in k for k in app.callback_map)
    sent, note = download_model(wh, "KO", {}, "dcf")
    assert sent["filename"] == "KO-dcf-model.xlsx" and sent["base64"] and "Wrote" in note
    sent, note = download_model(wh, "JPM", {}, "ri")
    assert sent["filename"] == "JPM-residual-income-model.xlsx"
    sent, note = download_model(wh, "JPM", {}, "dcf")
    assert sent is None and note == "No model to download: the latest filing lacks long term debt."


# ---------------------------------------------------------------- 4. the terminal value cross-check

def exit_matches(calc: Calc, inputs: val.Inputs, a: val.Assumptions, multiple: float):
    """The DCF sheet's cross-check rows and the exit grid against the app."""
    c = val.terminal_check(inputs.base, a, inputs.da_share, multiple)
    assert calc.get("EBIT5") == pytest.approx(c.ebit5, abs=CENT)
    assert calc.get("EBITDA5") == pytest.approx(c.ebitda5, abs=CENT)
    assert calc.get("ImpliedEVEBITDA") == pytest.approx(c.implied_ev_ebitda, rel=1e-12)
    assert calc.get("ImpliedEVEBIT") == pytest.approx(c.implied_ev_ebit, rel=1e-12)
    assert calc.get("ExitTV") == pytest.approx(c.exit.terminal_value, abs=CENT)
    assert calc.get("ExitGrowth") == pytest.approx(c.exit.growth, rel=1e-12)
    assert calc.get("ExitValuePerShare") == pytest.approx(c.exit.per_share, abs=CENT)
    assert calc.get("ExitGap") == pytest.approx(c.gap, rel=1e-12)
    assert calc.value("DCF", "B55") == ("differ" if c.differs else "agree")
    cells = calc.get("ExitGrid")
    flat = [v for row in c.grid.values for v in row]
    assert len(cells) == len(flat) == 25
    assert cells == pytest.approx(flat, abs=CENT)
    return c


def test_toy_terminal_cross_check_by_hand(tmp_path):
    # The toy above: revenue_5 = 1,000 x 1.1^5 = 1,610.51, margin 20%, D&A 5%
    # of revenue: EBIT_5 = 322.102, EBITDA_5 = 322.102 + 80.5255 = 402.6275.
    # At 8x, the exit terminal value is 8 x 402.6275 = 3,221.02, and its
    # value today is 3,221.02 / 1.09^5, the WACC of 9%.
    inputs = toy_inputs(da_share=val.Default(0.05, "toy: D&A 5% of revenue"))
    peer_exit = mu.ExitMultiple(8.0, [], "toy peers' median 8.0x")
    calc = recalc(xw.dcf_workbook(inputs, {}, [TOY], peer_exit=peer_exit), tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    assert calc.get("EBITDA5") == pytest.approx(402.6275, abs=1e-9)
    assert calc.get("ExitTV") == pytest.approx(3221.02, abs=1e-9)
    assert calc.get("PVExitTV") == pytest.approx(3221.02 / 1.09 ** 5, abs=1e-9)
    c = exit_matches(calc, inputs, inputs.assumptions({}), 8.0)
    # The growth the workbook solves for, fed back as terminal growth, gives
    # the exit terminal value in the app's DCF.
    back = val.dcf(inputs.base, inputs.assumptions({"terminal_growth": calc.get("ExitGrowth")}))
    assert back.terminal_value == pytest.approx(c.exit.terminal_value, abs=1e-6)
    assert "Exit sensitivity" in calc.wb.sheetnames


def test_toy_without_depreciation_or_peers_leaves_the_rows_out_and_says_why(tmp_path):
    inputs = toy_inputs(da_share=val.Default(None, "depreciation and amortisation is not tagged "
                                                   "in FY2025, so there is no EBITDA"))
    wb = openpyxl.load_workbook(io.BytesIO(xw.dcf_workbook(
        inputs, {}, [TOY], peer_exit=mu.ExitMultiple(8.0, [], "toy"))))
    notes = [c.value for c in wb["Inputs"]["A"] if isinstance(c.value, str)]
    assert ("EBITDA: not meaningful: depreciation and amortisation is not tagged in FY2025, so "
            "there is no EBITDA.") in notes
    assert "EBITDA5" not in wb.defined_names and "Exit sensitivity" not in wb.sheetnames
    inputs = toy_inputs(da_share=val.Default(0.05, "toy"))
    reason = "not meaningful: none of the 1 peers has a positive EV/EBITDA (L EBITDA is negative)"
    calc = recalc(xw.dcf_workbook(inputs, {}, [TOY], peer_exit=mu.ExitMultiple(None, [], reason)),
                  tmp_path)
    assert f"Exit multiple: {reason}." in [c.value for c in calc.wb["Inputs"]["A"]]
    assert calc.get("ImpliedEVEBITDA") > 0 and "ExitTV" not in calc.wb.defined_names


def test_coca_cola_cross_check_equals_the_app_to_the_cent(wh, tmp_path):
    from equity_desk import peers as pr
    inputs, values = ko_sliders(wh)
    over = overrides_from_sliders(values, False, True)
    peers = [p.ticker for p in pr.load(wh).peers["KO"]]
    em = mu.exit_multiple(mu.value(wh, "KO", peers).peers)
    calc = recalc(xw.company_dcf_xlsx(wh, "KO", over, peers), tmp_path)
    evaluated_without_error(calc)
    no_typed_results(calc)
    c = exit_matches(calc, inputs, inputs.assumptions(over), em.value)
    assert round(calc.get("ImpliedEVEBITDA"), 1) == 20.7      # WORKED_EXAMPLE step
    assert calc.get("ExitMultiple") == pytest.approx(em.value)
    assert c.differs


# ---------------------------------------------------------------- the Simulation sheet

def simulation_matches(calc: Calc, inputs: val.Inputs, a: val.Assumptions):
    """The Simulation sheet's formulas against valuation.simulate, and a
    sample of its stored runs against valuation.dcf on each run's inputs."""
    s = val.simulate(inputs.base, a, inputs.history, inputs.price)
    assert calc.get("SimCount") == s.runs == 10_000
    assert calc.get("SimBase") == pytest.approx(val.dcf(inputs.base, a).per_share, abs=CENT)
    for p in val.SIM_PERCENTILES:
        assert calc.get(f"SimP{round(p * 100)}") == pytest.approx(s.percentile(p), abs=CENT)
    assert calc.get("SimMean") == pytest.approx(s.mean, abs=CENT)
    assert calc.get("SimSD") == pytest.approx(s.std, abs=CENT)
    assert calc.get("SimSE") == pytest.approx(s.std_error, abs=1e-6)
    if inputs.price is not None:
        assert calc.get("SimAboveClose") == pytest.approx(s.share_above_close, abs=1e-12)
    else:
        assert "SimAboveClose" not in calc.wb.defined_names
    # The modes are the sliders, the WACC and terminal growth ends the grid's.
    bounds = calc.get("SimBounds")
    for k, rg in enumerate(s.ranges):
        assert bounds[3 * k: 3 * k + 3] == pytest.approx([rg.low, rg.mode, rg.high], abs=1e-12)
    ws = calc.wb["Simulation"]
    for i in range(0, s.runs, 1999):
        g, m, rho, r, gt, v = (ws.cell(row=xw.SIM_FIRST + i, column=j).value for j in range(1, 7))
        moved = replace(a, revenue_growth=g, operating_margin=m, reinvestment_rate=rho)
        assert val.dcf(inputs.base, moved, r, gt).per_share == pytest.approx(v, rel=1e-12)


def test_toy_simulation_sheet(tmp_path):
    i = toy_inputs()
    data = xw.dcf_workbook(i, {}, [TOY])
    calc = recalc(data, tmp_path)
    no_typed_results(calc)
    evaluated_without_error(calc)
    simulation_matches(calc, i, i.assumptions({}))


def test_coca_cola_simulation_sheet_equals_the_app(wh, tmp_path):
    i = val.company_inputs(wh, "KO")
    values, _ = slider_state(i)
    ov = overrides_from_sliders(values, inputs=i)
    calc = recalc(xw.company_dcf_xlsx(wh, "KO", ov), tmp_path)
    no_typed_results(calc)
    simulation_matches(calc, i, i.assumptions(ov))


def test_interest_on_cash_reads_the_year_before_so_nothing_is_circular(wh, tmp_path):
    # With the other income switch off the workbook drops to the same numbers
    # as the app, and each year's interest income multiplies the previous
    # column's cash: a rate typed over the filed one moves net income without
    # any cell depending on itself (the recalculation has no cycle to solve).
    inputs, values = ko_sliders(wh)
    over = overrides_from_sliders(values, False, True, inputs) | {val.OTHER_INCOME: False}
    data = xw.company_dcf_xlsx(wh, "KO", over)
    calc = recalc(data, tmp_path)
    a, rows = inputs.assumptions(over), pj.company_rows(wh, "KO")
    terms = pj.terms_for(inputs, over)
    assert dcf_matches(calc, inputs.base, a, rows, terms) == LINES
    assert calc.get("P_other_income") == [0] * 5
    for (sheet, ref), (_, cash) in zip(calc.cells("P_interest_income"), calc.cells("P_cash")):
        read = re.findall(r"\b([A-Z])\d+\b", calc.wb[sheet][ref].value)
        assert read == [chr(ord(cash[0]) - 1)], ref
    fcf, income = calc.get("P_dcf_fcf"), calc.get("P_net_income")
    more = recalc(set_input(data, "InterestRate", 2 * calc.get("InterestRate")), tmp_path, "rate.xlsx")
    assert more.get("P_dcf_fcf") == fcf and all(m > n for m, n in zip(more.get("P_net_income"), income))
