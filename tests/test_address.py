"""The valuation sliders in the address (views/address.py): what is written,
what is read back, what is refused, and that the printable summary and the
workbook show the Company view's value at the same sliders."""

from __future__ import annotations

import base64
import html as html_lib
import io
import random
import re

import openpyxl
import pytest
from dash import no_update

from equity_desk import valuation as val
from equity_desk.app import create_app
from equity_desk.views import address as ad
from equity_desk.views.dcf import dcf_live_text, slider_state
from equity_desk.views.navigation import open_from_link
from equity_desk.views.residual import ri_live_text
from test_summary import read as read_page
from test_workbook import recalc


@pytest.fixture(scope="module")
def client(wh):
    c = create_app(wh, llm=None).server.test_client()
    c.get("/")
    return c


@pytest.fixture(scope="module")
def companies(wh) -> dict[str, val.Inputs]:
    """The companies with every default of a DCF, and the finance filers with
    every default of the residual income model."""
    out = {}
    for (t,) in wh.execute("SELECT ticker FROM raw.companies ORDER BY 1").fetchall():
        i = val.company_inputs(wh, t)
        dcf = i.base is not None and i.assumptions({}) is not None
        ri = i.is_financial and not i.ri_missing and i.ri_assumptions({}) is not None
        if dcf or ri:
            out[t] = i
    return out


def on_grid(rng: random.Random, s: val.Spec) -> float:
    """A position the slider itself can take, in the slider's unit."""
    steps = round((s.high - s.low) / s.step)
    return round((s.low + s.step * rng.randint(0, steps)) * s.scale, 4)


def value(i: val.Inputs, p: ad.Position) -> float | str:
    """The value per share the card shows at a position, or why there is none."""
    over = ad.overrides(i, p)
    try:
        if i.is_financial:
            return val.residual_income(i.book_equity, i.shares, i.ri_assumptions(over)).per_share
        a = i.assumptions(over)
        if a is None:         # stock pay added back, and the filings do not tag it
            return "set " + ", ".join(s.key for s in i.missing_assumptions(over))
        return val.dcf(i.base, a).per_share
    except ValueError as e:
        return str(e)


def assert_same(i: val.Inputs, p: ad.Position, what) -> str:
    q = ad.query(i, p)
    back = ad.read(i, f"?ticker={i.ticker}&{q}")
    assert (back.dcf, back.ri, back.switches, back.dropped) == (p.dcf, p.ri, p.switches, ()), (what, q)
    got, want = value(i, back), value(i, p)
    assert got == want if isinstance(want, str) else abs(got - want) < 0.005, (what, q)
    assert ad.query(i, back) == q
    return q


def moved(i: val.Inputs, rng: random.Random, share: float = 1.0) -> ad.Position:
    """Each slider on screen at a random step (with probability `share`) and
    each switch at random."""
    if i.is_financial:
        d = ad.default_position(i)
        return ad.Position(d.dcf, tuple(on_grid(rng, s) if rng.random() < share else v
                                        for s, v in zip(val.RI_SPECS, d.ri)))
    switches = {s.name: rng.random() < 0.5 for s in ad.SWITCHES}
    start = slider_state(i, switches[ad.BLUME], switches[ad.TOTAL_RETURN])[0]
    return ad.Position(tuple(on_grid(rng, s) if rng.random() < share else v
                             for s, v in zip(val.SPECS, start)), ad.default_position(i).ri, switches)


# ---------------------------------------------------------------- the round trip

def test_every_slider_and_switch_comes_back_for_every_company(companies):
    full_dcf = [t for t, i in companies.items() if i.base is not None and i.assumptions({}) is not None]
    assert len(full_dcf) == 55
    rng = random.Random(177)
    written = set()
    for t, i in companies.items():
        assert ad.query(i, ad.default_position(i)) == ""     # nothing moved, nothing written
        assert_same(i, ad.default_position(i), t)
        # Each slider alone, then each switch alone, then all at random.
        d = ad.default_position(i)
        specs, now = (val.RI_SPECS, d.ri) if i.is_financial else (val.SPECS, d.dcf)
        for k, s in enumerate(specs):
            at = list(now)
            at[k] = on_grid(rng, s)
            p = ad.Position(d.dcf, tuple(at)) if i.is_financial else ad.Position(tuple(at), d.ri)
            q = assert_same(i, p, (t, s.key))
            assert q.count("=") == (at[k] != now[k])
        for s in () if i.is_financial else ad.SWITCHES:
            on = {**d.switches, s.name: not s.default}
            p = ad.Position(tuple(slider_state(i, on[ad.BLUME], on[ad.TOTAL_RETURN])[0]), d.ri, on)
            assert assert_same(i, p, (t, s.key)) == f"{s.key}={int(not s.default)}"
        for share in (1.0, 0.5, 0.5):
            written |= {kv.split("=")[0] for kv in assert_same(i, moved(i, rng, share), t).split("&")}
    assert written - {""} == {*ad.DCF_KEYS, *ad.RI_KEYS, *(s.key for s in ad.SWITCHES)}


def test_the_issue_s_address_by_hand(wh):
    # /?ticker=KO&g=0.04&m=0.3&wacc_erp=0.055: growth 4%, margin 30%, ERP 5.5%.
    ko = val.company_inputs(wh, "KO")
    search = "?ticker=KO&g=0.04&m=0.3&wacc_erp=0.055"
    p = ad.read(ko, search)
    d = ad.default_position(ko)
    keys = [s.key for s in val.SPECS]
    want = list(d.dcf)
    for k, v in (("revenue_growth", 4.0), ("operating_margin", 30.0), ("equity_risk_premium", 5.5)):
        want[keys.index(k)] = v
    assert p == ad.Position(tuple(want), d.ri)
    assert "?ticker=KO&" + ad.query(ko, p) == search
    a = ko.assumptions(ad.overrides(ko, p))
    assert (a.revenue_growth, a.operating_margin, a.equity_risk_premium) == (0.04, 0.3, 0.055)
    # Revenue growth alone at 6% is the $65.63 of test_workbook and HOW_IT_WORKS.
    assert round(value(ko, ad.read(ko, "?ticker=KO&g=0.06")), 2) == 65.63
    assert [c.text() for c in ad.changes(ko, p)] == [
        "Revenue growth per year 4.00% (default 3.69%)", "Operating margin 30.00% (default 24.91%)",
        "Equity risk premium 5.50% (default 5.00%)"]


# ---------------------------------------------------------------- what is refused

@pytest.mark.parametrize("raw, why", [
    ("g=0.9", "outside the slider's range, -0.1 to 0.25"),
    ("g=-0.1001", "outside the slider's range, -0.1 to 0.25"),
    ("g=4", "outside the slider's range, -0.1 to 0.25"),       # percent typed for a fraction
    ("g=abc", "not a plain number"), ("g=", "not a plain number"), ("g=nan", "not a plain number"),
    ("g=inf", "not a plain number"), ("g=4%25", "not a plain number"), ("g=1e-2", "not a plain number"),
    ("g=0.04123456", "more decimals than the slider holds"),
    ("g=0.04&g=0.05", "given more than once"),
    ("mid=yes", "a switch is 1 or 0"),
    ("roe=0.1", "KO is valued by a DCF"),
    ("growth=0.04", "no assumption has this key")])
def test_an_unusable_value_is_dropped_with_the_note_and_never_clamped(wh, client, raw, why):
    ko = val.company_inputs(wh, "KO")
    p = ad.read(ko, f"?ticker=KO&{raw}&m=0.3")
    # The good key beside it is used; the bad one leaves its default.
    d = list(ad.default_position(ko).dcf)
    d[1] = 30.0
    assert list(p.dcf) == d and p.switches == ad.default_position(ko).switches
    assert len(p.dropped) == 1 and why in p.dropped[0]
    assert ad.query(ko, p) == "m=0.3"
    # Visible in the Company view and on the printable summary.
    assert why in str(ad.note(ko, f"?ticker=KO&{raw}&m=0.3"))
    page = client.get(f"/summary/KO?{raw}&m=0.3").get_data(as_text=True)
    assert why in read_page(page).figures["dropped"]


def test_the_ends_of_a_range_are_allowed_and_a_note_needs_a_reason(wh):
    ko, jpm = val.company_inputs(wh, "KO"), val.company_inputs(wh, "JPM")
    for i, keys, specs in ((ko, ad.DCF_KEYS, val.SPECS_BY_KEY), (jpm, ad.RI_KEYS, val.RI_SPECS_BY_KEY)):
        for k, name in keys.items():
            for end in (specs[name].low, specs[name].high):
                assert ad.read(i, f"?{k}={end:g}").dropped == (), (k, end)
    assert ad.note(ko, "?ticker=KO&g=0.04") is None and ad.note(ko, "?ticker=KO&trends=q") is None
    assert ad.note(ko, "?ticker=PM&g=9") is None        # another company's address
    assert "JPM is valued by residual income" in ad.read(jpm, "?g=0.04").dropped[0]


def test_the_note_does_not_run_markup_from_the_address(client):
    page = client.get("/summary/KO?g=<b>x</b>").get_data(as_text=True)
    assert "<b>x" not in page and "&lt;b&gt;x" in page


# ---------------------------------------------------------------- through the app's callbacks

def controls(dcf, switches):
    return ([{"id": {"type": "dcf", "key": s.key}, "property": "value", "value": v}
             for s, v in zip(val.SPECS, dcf)],
            [{"id": s.element, "property": "value", "value": v} for s, v in zip(ad.SWITCHES, switches)])


OFF = [s.default for s in ad.SWITCHES]


def restore(client, ticker, search, dcf, switches=OFF, changed="valuation-address.data"):
    """The callback that sets the DCF sliders and switches: the values it
    leaves on screen."""
    sliders, sw = controls(dcf, switches)
    out = "..{\"key\":[\"ALL\"],\"type\":\"dcf\"}.value"
    app_key = next(k for k in client.application_callbacks if k.startswith(out))
    r = client.post("/_dash-update-component", json={
        "output": app_key,
        "outputs": [[{"id": s["id"], "property": "value"} for s in sliders],
                    [{"id": {"type": "dcf-how", "key": s.key}, "property": "children"} for s in val.SPECS],
                    *({"id": s["id"], "property": "value"} for s in sw)],
        "changedPropIds": [changed],
        "inputs": [{"id": "ticker", "property": "value", "value": ticker}, sw[3], sw[4],
                   {"id": "valuation-address", "property": "data", "value": search}],
        "state": [sliders, [{"id": {"type": "dcf-how", "key": s.key}, "property": "children", "value": ""}
                            for s in val.SPECS], *sw]})
    assert r.status_code in (200, 204), r.get_data(as_text=True)
    got = r.get_json()["response"] if r.status_code == 200 else {}
    new = [got.get('{"key":"%s","type":"dcf"}' % s.key, {}).get("value", v)
           for s, v in zip(val.SPECS, dcf)]
    return new, [got.get(s.element, {}).get("value", v) for s, v in zip(ad.SWITCHES, switches)]


@pytest.fixture(scope="module", autouse=True)
def _callback_ids(client):
    client.application_callbacks = [c["output"] for c in client.get("/_dash-dependencies").get_json()]


def write(client, ticker, dcf, search, switches=OFF, ri=None, mode="fy"):
    sliders, sw = controls(dcf, switches)
    r = client.post("/_dash-update-component", json={
        "output": "valuation-query.data", "outputs": {"id": "valuation-query", "property": "data"},
        "changedPropIds": ["ticker.value"],
        "inputs": [{"id": "ticker", "property": "value", "value": ticker}, sliders,
                   [{"id": {"type": "ri", "key": s.key}, "property": "value", "value": v}
                    for s, v in zip(val.RI_SPECS, ri or [None] * 4)], *sw],
        "state": [{"id": "url", "property": "search", "value": search},
                  {"id": "trends-mode", "property": "value", "value": mode}]})
    return r.get_json()["response"]["valuation-query"]["data"]


def test_load_move_back_and_a_new_company_through_the_app(wh, client):
    ko = val.company_inputs(wh, "KO")
    default = list(ad.default_position(ko).dcf)
    # A page load (empty sliders) of an address with a slider and a switch.
    at, sw = restore(client, "KO", "?ticker=KO&g=0.04&mid=1", [None] * 11, [None] * 6)
    assert at == [4.0, *default[1:]] and sw == [True, True, False, False, False, True]
    # On screen as the address says: nothing to write.
    assert write(client, "KO", at, "?ticker=KO&g=0.04&mid=1", sw) == {"query": "g=0.04&mid=1", "search": None}
    # Move the margin: the address follows, the Trends mode stays in it.
    at[1] = 30.0
    out = write(client, "KO", at, "?ticker=KO&trends=q&g=0.04&mid=1", sw, mode="q")
    assert out["search"] == "?ticker=KO&trends=q&g=0.04&m=0.3&mid=1"
    # Back to the entry before, and to the plain company: the defaults.
    assert restore(client, "KO", "?ticker=KO&g=0.04&mid=1", at, sw) == ([4.0, *default[1:]], sw)
    assert restore(client, "KO", "?ticker=KO", at, sw) == (default, OFF)
    # Every slider back at its default clears the keys.
    assert write(client, "KO", default, "?ticker=KO&g=0.04")["search"] == "?ticker=KO"
    # On the bare address the first move names the company.
    assert write(client, "KO", [4.0, *default[1:]], "")["search"] == "?ticker=KO&g=0.04"
    # Another company starts at its own defaults, not at KO's sliders.
    pm = list(ad.default_position(val.company_inputs(wh, "PM")).dcf)
    assert restore(client, "PM", "?ticker=KO&g=0.04", at, sw, "ticker.value") == (pm, OFF)
    # A Compare address leaves a loaded card alone.
    assert restore(client, "KO", "?compare=KO,PM", at, sw) == (at, sw)
    # A dropped value does not rewrite the address, so its note stays.
    assert write(client, "KO", default, "?ticker=KO&g=9")["search"] is None


def test_a_beta_switch_moves_only_beta_and_a_restored_one_brings_its_default(wh, client):
    ko = val.company_inputs(wh, "KO")
    at = [4.0, *ad.default_position(ko).dcf[1:]]
    blume = round(val.switched_beta_default(ko, True).value, 4)
    on = [False, True, False, True, False, True]
    got, _ = restore(client, "KO", "?ticker=KO&g=0.04", at, on, "dcf-blume.value")
    assert got == [*at[:5], blume, *at[6:]]
    assert write(client, "KO", got, "?ticker=KO&g=0.04", on)["query"] == "g=0.04&blume=1"
    assert restore(client, "KO", "?ticker=KO&g=0.04&blume=1", at) == (got, on)


def test_navigation_keeps_the_keys_with_their_company_and_redraws_nothing_twice():
    known = {"KO", "WMT"}
    here = "?ticker=KO&g=0.04&mid=1"
    # The sliders' own write opens no tab: the reader may have left the Company
    # view since the last move. The same address from a link or Back does.
    assert open_from_link("url", here, None, "fy", "KO", known, None, here) == (no_update,) * 5
    assert open_from_link("url", here, None, "fy", "KO", known, None, "?ticker=KO&g=0.05")[1] == "company"
    # The same company and mode are not sent again.
    assert open_from_link("url", here, None, "fy", "KO", known) == \
        (no_update, "company", no_update, no_update, no_update)
    assert open_from_link("trends-mode", here, None, "q", "KO", known)[3] == \
        "?ticker=KO&trends=q&g=0.04&mid=1"
    assert open_from_link("ticker", here, None, "fy", "WMT", known)[3] == "?ticker=WMT"
    assert open_from_link("nav-pick", here, None, "fy", "KO", known, {"ticker": "WMT"})[3] == "?ticker=WMT"


# ---------------------------------------------------------------- the summary and the workbook

def company_view_value(client, i: val.Inputs, p: ad.Position) -> float:
    """The value per share the Company view announces at these sliders."""
    kind, specs, values = (("ri", val.RI_SPECS, p.ri) if i.is_financial else ("dcf", val.SPECS, p.dcf))
    inputs = [{"id": "ticker", "property": "value", "value": i.ticker},
              [{"id": {"type": kind, "key": s.key}, "property": "value", "value": v}
               for s, v in zip(specs, values)]]
    if kind == "dcf":
        inputs += [{"id": s.element, "property": "value", "value": p.switches[s.name]}
                   for s in ad.SWITCHES[:3]]
    r = client.post("/_dash-update-component", json={
        "output": f"..{kind}-result.children...{kind}-live.children..",
        "outputs": [{"id": f"{kind}-{x}", "property": "children"} for x in ("result", "live")],
        "changedPropIds": ["ticker.value"], "inputs": inputs})
    text = r.get_json()["response"][f"{kind}-live"]["children"]
    assert text == (ri_live_text if i.is_financial else dcf_live_text)(i, ad.overrides(i, p))
    return float(re.search(r"value \$(-?[\d,]+\.\d\d) per share", text).group(1).replace(",", ""))


def workbook_from_the_button(client, i: val.Inputs, p: ad.Position) -> bytes:
    kind, specs, values = (("ri", val.RI_SPECS, p.ri) if i.is_financial else ("dcf", val.SPECS, p.dcf))
    state = [{"id": "ticker", "property": "value", "value": i.ticker},
             [{"id": {"type": kind, "key": s.key}, "property": "value", "value": v}
              for s, v in zip(specs, values)]]
    if kind == "dcf":
        state += [{"id": s.element, "property": "value", "value": p.switches[s.name]} for s in ad.SWITCHES]
    r = client.post("/_dash-update-component", json={
        "output": f"..{kind}-download.data...{kind}-download-note.children..",
        "outputs": [{"id": f"{kind}-download", "property": "data"},
                    {"id": f"{kind}-download-note", "property": "children"}],
        "changedPropIds": [f"{kind}-download-btn.n_clicks"],
        "inputs": [{"id": f"{kind}-download-btn", "property": "n_clicks", "value": 1}], "state": state})
    return base64.b64decode(r.get_json()["response"][f"{kind}-download"]["data"]["content"])


@pytest.mark.parametrize("ticker, query, line", [
    ("KO", "g=0.04&m=0.3&wacc_erp=0.055&mid=1",
     "Changed from the defaults: Revenue growth per year 4.00% (default 3.69%); Operating margin "
     "30.00% (default 24.91%); Equity risk premium 5.50% (default 5.00%); Mid-year discounting on "
     "(default off)."),
    ("PG", "wacc_debt=0.2&tg=0.02&sbc_cost=0&synth=1&blume=1&tr=1", None),
    ("JPM", "roe=0.15&fade=0.1", None)])
def test_summary_and_workbook_equal_the_company_view_at_moved_sliders(wh, client, tmp_path, ticker,
                                                                      query, line):
    i = val.company_inputs(wh, ticker)
    p = ad.read(i, f"?ticker={ticker}&{query}")
    assert p.dropped == () and ad.query(i, p) == query
    want = company_view_value(client, i, p)
    assert want != company_view_value(client, i, ad.default_position(i))

    page = client.get(f"/summary/{ticker}?theme=dark&{query}").get_data(as_text=True)
    f = read_page(page).figures
    shown = f["ri" if i.is_financial else "dcf"]
    assert float(shown.replace("$", "").replace(",", "")) == want
    text = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "", page)))
    found = ad.changes(i, p)
    assert ad.changed_line(found) in text and (line is None or ad.changed_line(found) == line)
    assert "Valuation at the changed assumptions" in text and "dropped" not in f
    # The page's own links keep the sliders.
    links = [html_lib.unescape(h) for h in re.findall(r'<a href="([^"]+)"', page)]
    assert links == [f"/?ticker={ticker}&{query}", f"?theme=light&{query}"]

    data = workbook_from_the_button(client, i, p)
    assert openpyxl.load_workbook(io.BytesIO(data))["Inputs"]["A3"].value == ad.changed_line(found)
    assert recalc(data, tmp_path).get("ValuePerShare") == pytest.approx(want, abs=0.005)


def test_the_summary_equals_the_company_view_for_every_company_at_random_sliders(wh, companies):
    from equity_desk import summary as sm
    rng = random.Random(1770)
    done = 0
    for t, i in companies.items():
        p = moved(i, rng, 0.5)
        want = value(i, p)
        v = sm.valuation(i, ad.overrides(i, p))
        got = v.ri if i.is_financial else v.dcf
        if isinstance(want, str):           # the WACC at or below terminal growth, say
            assert got is None and (v.ri_reason if i.is_financial else v.dcf_reason), t
        else:
            assert got == want, t
            done += 1
    assert done > 50


def test_an_untouched_card_writes_no_changed_line_on_paper(client):
    page = client.get("/summary/KO").get_data(as_text=True)
    assert "sum-changed\"" not in page and "Valuation at the default assumptions" in page
    assert '<a href="/?ticker=KO">' in page and '<a href="?theme=dark">' in page
