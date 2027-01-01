"""The valuation sliders and switches in the address, so the exact valuation
on screen can be shared, reloaded, reached with Back and printed.

Every DCF or residual income assumption that differs from the company's
default (as the slider shows it, rounded) is one short key, written as a
fraction: /?ticker=KO&g=0.04&m=0.3&wacc_erp=0.055 is revenue growth 4%,
operating margin 30% and an equity risk premium of 5.5%. The printable summary
takes the same keys (/summary/KO?g=0.04). An address without a key means the
default, so a plain ?ticker=KO is the valuation from the filings.

Reading is strict. A value that is not a plain decimal number, lies outside
its slider's range, has more decimals than the slider holds, is given twice
or belongs to the other model is left out and named in a visible note
(Position.dropped); it is never moved to the nearest allowed value.

How it runs in the app (assets/address.js holds the two browser functions):

    address -> valuation-address -> sliders and switches -> valuation-query -> address

The last step writes the address a moment after the last move, so one drag is
one entry in the browser's history. The first step passes on only changes the
sliders did not make themselves (a link, a reload, Back or Forward), so a
written address never moves a slider that is still being dragged."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode

import dash_bootstrap_components as dbc
from dash import ALL, ClientsideFunction, Input, Output, State, clientside_callback, ctx, no_update
from dash.exceptions import PreventUpdate

from .. import valuation as val
from . import dcf as dcf_view
from . import residual as ri_view
from .trends import search_for

BLUME, TOTAL_RETURN = "blume", "total_return"

# Address key -> assumption, in the sliders' order.
DCF_KEYS = {"g": "revenue_growth", "m": "operating_margin", "tax": "tax_rate",
            "reinv": "reinvestment_rate", "wc": "working_capital_rate", "wacc_beta": "beta",
            "wacc_erp": "equity_risk_premium", "wacc_kd": "cost_of_debt", "wacc_debt": "debt_weight",
            "tg": "terminal_growth", "sbc": "sbc_rate"}
RI_KEYS = {"roe": "roe", "payout": "payout_ratio", "coe": "cost_of_equity", "fade": "fade"}


@dataclass(frozen=True)
class Switch:
    key: str            # in the address, 1 for on and 0 for off
    name: str           # in Position.switches
    element: str        # the switch's id on the DCF or Projection card
    label: str
    default: bool


SWITCHES = (
    Switch("mid", val.MID_YEAR, "dcf-mid-year", "Mid-year discounting", False),
    Switch("sbc_cost", val.COUNT_SBC, "dcf-sbc", "Stock-based compensation counted as a cost", True),
    Switch("synth", val.SYNTHETIC_DEBT, "dcf-synthetic", "Synthetic cost of debt", False),
    Switch("blume", BLUME, "dcf-blume", "Blume-adjusted beta", False),
    Switch("tr", TOTAL_RETURN, "dcf-total-return", "Beta on total returns", False),
    Switch("other", val.OTHER_INCOME, "projection-other-income",
           "Other non-operating income projected", True),
)
OTHER_KEYS = ("ticker", "trends", "compare", "currency", "theme")     # the address's keys that are no assumption
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
DECIMALS = 4              # a slider's value, in its own unit (percent, or beta), as slider_state rounds it


def _switch_defaults() -> dict[str, bool]:
    return {s.name: s.default for s in SWITCHES}


@dataclass(frozen=True)
class Position:
    """Where one company's sliders (in their own units, in the order of the
    specs; None where empty) and switches stand, and what an address asked for
    that was left out, each with the reason."""
    dcf: tuple
    ri: tuple
    switches: dict = field(default_factory=_switch_defaults)
    dropped: tuple[str, ...] = ()


@dataclass(frozen=True)
class Change:
    """One assumption away from its default, as printed."""
    key: str
    label: str
    value: str
    default: str

    def text(self) -> str:
        return f"{self.label} {self.value} (default {self.default})"


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, DECIMALS)


def _dcf_defaults(inputs: val.Inputs, switches: dict) -> list:
    """The DCF sliders' defaults with the two beta switches as they stand."""
    return dcf_view.slider_state(inputs, switches[BLUME], switches[TOTAL_RETURN])[0]


def default_position(inputs: val.Inputs) -> Position:
    return Position(tuple(_dcf_defaults(inputs, _switch_defaults())),
                    tuple(ri_view.ri_slider_state(inputs)[0]))


def _pairs(search: str | None) -> list[tuple[str, str]]:
    return parse_qsl((search or "").lstrip("?"), keep_blank_values=True)


def names_ticker(search: str | None, ticker: str | None) -> bool:
    """Whether the address names this company; only then are its keys this
    company's assumptions."""
    return ticker is not None and dict(reversed(_pairs(search))).get("ticker") == ticker


def _number(raw: str, spec: val.Spec) -> tuple[float | None, str]:
    """(slider value, "") for a usable value, else (None, why not)."""
    if not NUMBER.fullmatch(raw):
        return None, "not a plain number"
    v = float(raw) * spec.scale
    low, high = round(spec.low * spec.scale, 2), round(spec.high * spec.scale, 2)
    kept = round(v, DECIMALS)
    if not low <= kept <= high:
        return None, f"outside the slider's range, {spec.low:g} to {spec.high:g}"
    if abs(kept - v) > 1e-9:
        return None, "more decimals than the slider holds"
    return kept, ""


def read(inputs: val.Inputs, search: str | None) -> Position:
    """The position an address asks for: the defaults, with every usable key on
    top and every other one in `dropped`. The company is the caller's to
    match (names_ticker)."""
    given: dict[str, list[str]] = {}
    for k, raw in _pairs(search):
        if k not in OTHER_KEYS:
            given.setdefault(k, []).append(raw)
    keys, specs = ((RI_KEYS, val.RI_SPECS_BY_KEY) if inputs.is_financial
                   else (DCF_KEYS, val.SPECS_BY_KEY))
    by_switch = {} if inputs.is_financial else {s.key: s for s in SWITCHES}
    moved, switches, dropped = {}, _switch_defaults(), []
    for k, raws in given.items():
        shown = f"{k[:20]}={raws[0][:20]}"
        if k in keys or k in by_switch:
            label = specs[keys[k]].label if k in keys else by_switch[k].label
            if len(raws) > 1:
                why = "given more than once"
            elif k in by_switch:
                why = "" if raws[0] in ("0", "1") else "a switch is 1 or 0"
                if not why:
                    switches[by_switch[k].name] = raws[0] == "1"
            else:
                v, why = _number(raws[0], specs[keys[k]])
                if not why:
                    moved[keys[k]] = v
            if why:
                dropped.append(f"{shown} ({label}: {why})")
        elif k in RI_KEYS or k in DCF_KEYS or k in {s.key for s in SWITCHES}:
            model = "residual income" if inputs.is_financial else "a DCF"
            dropped.append(f"{shown} ({inputs.ticker} is valued by {model})")
        else:
            dropped.append(f"{shown} (no assumption has this key)")
    dcf = [moved.get(s.key, d) for s, d in zip(val.SPECS, _dcf_defaults(inputs, switches))]
    ri = [moved.get(s.key, d) for s, d in zip(val.RI_SPECS, ri_view.ri_slider_state(inputs)[0])]
    return Position(tuple(dcf), tuple(ri), switches, tuple(dropped))


def _fraction(v: float, spec: val.Spec) -> str:
    """A slider's value as the address writes it: a fraction, no padding."""
    text = f"{v / spec.scale:.{DECIMALS + 2}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def query(inputs: val.Inputs, p: Position) -> str:
    """The keys of everything away from its default ("" when nothing is). For
    a finance filer the residual income sliders, otherwise the DCF's and its
    switches; beta is measured from the default its two switches give."""
    if inputs.is_financial:
        keys, specs, values = RI_KEYS, val.RI_SPECS, p.ri
        defaults, switched = ri_view.ri_slider_state(inputs)[0], []
    else:
        keys, specs, values = DCF_KEYS, val.SPECS, p.dcf
        defaults = _dcf_defaults(inputs, p.switches)
        switched = [(s.key, str(int(p.switches[s.name]))) for s in SWITCHES
                    if p.switches[s.name] != s.default]
    return urlencode([(k, _fraction(_round(v), s)) for k, s, v, d in zip(keys, specs, values, defaults)
                      if v is not None and _round(v) != d] + switched)


def overrides(inputs: val.Inputs, p: Position) -> dict:
    """What the valuation runs on at this position: exactly what the card's
    own callbacks take from the sliders."""
    if inputs.is_financial:
        return ri_view.overrides_from_ri_sliders(list(p.ri), inputs)
    return {**dcf_view.overrides_from_sliders(list(p.dcf), p.switches[val.MID_YEAR],
                                              p.switches[val.COUNT_SBC], inputs,
                                              p.switches[val.SYNTHETIC_DEBT]),
            val.OTHER_INCOME: p.switches[val.OTHER_INCOME]}


def changes(inputs: val.Inputs, p: Position) -> tuple[Change, ...]:
    """Every assumption that differs from the default the filings give, with
    that default. A beta switch shows as itself and as the beta it sets."""
    keys, specs, values, base = (
        (RI_KEYS, val.RI_SPECS, p.ri, default_position(inputs).ri) if inputs.is_financial
        else (DCF_KEYS, val.SPECS, p.dcf, default_position(inputs).dcf))
    out = []
    for k, s, v, d in zip(keys, specs, values, base):
        if v is None or _round(v) == d:
            continue
        unit = "%" if s.unit == "%" else ""
        digits = 2 if d is None or f"{v:.2f}" != f"{d:.2f}" else DECIMALS
        out.append(Change(k, s.label, f"{v:.{digits}f}{unit}",
                          "not available" if d is None else f"{d:.{digits}f}{unit}"))
    if not inputs.is_financial:
        word = {True: "on", False: "off"}
        out += [Change(s.key, s.label, word[p.switches[s.name]], word[s.default])
                for s in SWITCHES if p.switches[s.name] != s.default]
    return tuple(out)


def changed_line(found: tuple[Change, ...]) -> str:
    """The one line the workbook carries."""
    return ("Changed from the defaults: " + "; ".join(c.text() for c in found) + "." if found
            else "Every assumption is at its default.")


def dropped_line(dropped: tuple[str, ...]) -> str:
    return ("Left out of the address, so the default is used: " + "; ".join(dropped) + "."
            if dropped else "")


# ---------------------------------------------------------------- the callbacks' parts

def note(inputs: val.Inputs, search: str | None):
    """The warning under the company picker naming what the address asked for
    and did not get; nothing when every key was used."""
    dropped = read(inputs, search).dropped if names_ticker(search, inputs.ticker) else ()
    return (dbc.Alert(dropped_line(dropped), color="warning", className="small py-2 mb-0 mt-2")
            if dropped else None)


def at(inputs: val.Inputs, search: str | None) -> Position:
    """The position for the company on screen: the address's when it names
    that company, else the defaults."""
    return read(inputs, search) if names_ticker(search, inputs.ticker) else default_position(inputs)


def keeps_sliders(search: str | None, triggered: set[str], values: list | None) -> bool:
    """A Compare or Currencies address says nothing about the sliders, so opening one leaves
    a loaded card as it is; a new company always resets it."""
    return (triggered == {"valuation-address"} and any(v is not None for v in values or [])
            and any(k in ("compare", "currency") for k, _ in _pairs(search)) and not
            any(k == "ticker" for k, _ in _pairs(search)))


def only_changed(new, old) -> list:
    """`new` with no_update where the control already holds the value, so an
    address that changes one slider redraws once."""
    old = list(old or [])
    if len(old) != len(new):
        return list(new)
    return [no_update if n is not None and n == o else n for n, o in zip(new, old)]


def dcf_controls(inputs: val.Inputs, search: str | None, triggered: set[str], blume, total,
                 values: list | None, hows: list | None, switches) -> tuple:
    """(slider values, 'Default ...' lines, one value per switch) after a new
    company, a new address or a beta switch. A beta switch moves only the beta
    slider; the other two set every slider and switch from the address, or to
    the defaults when it does not name the company."""
    same = [no_update] * len(SWITCHES)
    beta_only = bool(triggered) and triggered <= {"dcf-blume", "dcf-total-return"}
    if beta_only or keeps_sliders(search, triggered, values):
        if not beta_only:
            return ([no_update] * len(values), [no_update] * len(values), *same)
        return (*dcf_view.dcf_defaults(inputs, blume, True, values, hows, total), *same)
    p = at(inputs, search)
    _, new_hows = dcf_view.slider_state(inputs, p.switches[BLUME], p.switches[TOTAL_RETURN])
    return (only_changed(p.dcf, values), new_hows,
            *only_changed([p.switches[s.name] for s in SWITCHES], switches))


def written(inputs: val.Inputs, p: Position, search: str | None, mode: str | None) -> dict:
    """{"query": the keys of this position, "search": the address to write, or
    None when the address already says the same}."""
    q = query(inputs, p)
    same = q == query(inputs, at(inputs, search))
    return {"query": q, "search": None if same else search_for(inputs.ticker, mode or "fy", q)}


def valuation_part(search: str | None, ticker: str | None) -> str:
    """The assumption keys of an address that names this company, as they
    stand, for a rewrite that changes something else (the Trends mode)."""
    if not names_ticker(search, ticker):
        return ""
    return urlencode([(k, v) for k, v in _pairs(search) if k not in OTHER_KEYS])


SWITCH_INPUTS = [Input(s.element, "value") for s in SWITCHES]


def position_from(values, ri_values, switches) -> Position:
    """The controls' values as a Position (a switch not drawn yet is None: its default)."""
    return Position(tuple(values), tuple(ri_values),
                    {s.name: s.default if v is None else bool(v) for s, v in zip(SWITCHES, switches)})


def _triggered() -> set[str]:
    """The ids of the inputs a callback answers (every one on a page load)."""
    return {t["prop_id"].rsplit(".", 1)[0] for t in ctx.triggered if t["prop_id"] != "."}


def register(app, db) -> None:
    """The address in and out of the sliders and switches, and the note."""
    clientside_callback(ClientsideFunction("address", "read"), Output("valuation-address", "data"),
                        Input("url", "search"))
    clientside_callback(ClientsideFunction("address", "write"), Input("valuation-query", "data"))

    @app.callback(Output({"type": "dcf", "key": ALL}, "value"),
                  Output({"type": "dcf-how", "key": ALL}, "children"),
                  *(Output(s.element, "value") for s in SWITCHES),
                  Input("ticker", "value"), Input("dcf-blume", "value"), Input("dcf-total-return", "value"),
                  Input("valuation-address", "data"),
                  State({"type": "dcf", "key": ALL}, "value"), State({"type": "dcf-how", "key": ALL}, "children"),
                  *(State(s.element, "value") for s in SWITCHES))
    def _dcf_defaults(ticker, blume, total, search, values, hows, *switches):
        # A new company or address sets every slider and switch; the beta
        # switches move only the beta slider.
        return dcf_controls(val.company_inputs(db.cursor(), ticker), search, _triggered(),
                            blume, total, values, hows, switches)

    @app.callback(Output("dcf-card-box", "style"), Output("ri-card-box", "style"),
                  Output({"type": "ri", "key": ALL}, "value"),
                  Output({"type": "ri-how", "key": ALL}, "children"),
                  Input("ticker", "value"), Input("valuation-address", "data"),
                  State({"type": "ri", "key": ALL}, "value"))
    def _ri_defaults(ticker, search, values):
        # A finance filer swaps the DCF card for the residual income card,
        # whose sliders take the address's values or that company's defaults.
        inputs = val.company_inputs(db.cursor(), ticker)
        if keeps_sliders(search, _triggered(), values):
            raise PreventUpdate
        return (*ri_view.card_styles(inputs),
                only_changed(at(inputs, search).ri, values),
                ri_view.ri_slider_state(inputs)[1])

    @app.callback(Output("valuation-query", "data"), Input("ticker", "value"),
                  Input({"type": "dcf", "key": ALL}, "value"), Input({"type": "ri", "key": ALL}, "value"),
                  *SWITCH_INPUTS, State("url", "search"), State("trends-mode", "value"))
    def _query(ticker, values, ri_values, *rest):
        *switches, search, mode = rest
        return written(val.company_inputs(db.cursor(), ticker),
                       position_from(values, ri_values, switches), search, mode)

    @app.callback(Output("address-note", "children"), Input("url", "search"), Input("ticker", "value"))
    def _note(search, ticker):
        return note(val.company_inputs(db.cursor(), ticker), search)


