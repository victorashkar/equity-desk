"""The printable one-page summary (summary.py, views/summary.py).

The page is fetched from the app's own server, and every number printed on it
is read back from the HTML and checked against the warehouse: the five years
against mart.fundamentals_wide and mart.ratios, the key ratios against
mart.ratio_percentiles, the DCF, scenarios and residual income against the
valuation module, the football field against multiples.py, the data age
against mart.freshness. The queries here are written out again rather than
taken from summary.py, so a wrong query there cannot check itself.

"Every number" is enforced: each figure sits in an element with a
data-figure attribute, the check below fails on a key it does not know, and
outside those elements the page's text may hold no digit other than in a
short list of fixed words ("52-week", "10-K", "10-year") and three fixed
phrases of definitions (STATIC_PHRASES).
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from equity_desk import multiples as mu
from equity_desk import peers as pr
from equity_desk import valuation as val
from equity_desk.views import summary as sv
from equity_desk.views import theme

NA = "not available"
STATIC_WITH_DIGITS = {"52-week", "10-K", "10-year"}
# Fixed wording of definitions, not figures: a ratio's name, how a percentile
# reads, and the rule of the scenarios.
STATIC_PHRASES = ("Revenue CAGR, 3 years", "0 the lowest value, 100 the highest",
                  "25th, 50th and 75th percentile")


class Figures(HTMLParser):
    """data-figure key -> printed text, and the page's other visible text."""

    SKIP = {"style", "script", "title"}

    def __init__(self):
        super().__init__()
        self.figures: dict[str, str] = {}
        self.outside: list[str] = []
        self._key = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP:
            self._skip += 1
        if "data-figure" in a:
            assert self._key is None, f"nested figure {a['data-figure']}"
            key = a["data-figure"]
            assert key not in self.figures, f"figure {key} printed twice"
            self._key, self.figures[key] = key, ""

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip -= 1
        elif self._key is not None:
            self._key = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._key is not None:
            self.figures[self._key] += data
        else:
            self.outside.append(data)


def read(html: str) -> Figures:
    p = Figures()
    p.feed(html)
    return p


# ---------------------------------------------------------------- reading printed numbers back

def money_m(text: str) -> float:
    """'$47,941m' or '-$1,234m' -> dollars."""
    m = re.fullmatch(r"(-?)\$([\d,]+)m", text)
    assert m, text
    return (-1 if m.group(1) else 1) * int(m.group(2).replace(",", "")) * 1e6


def per_share(text: str) -> float:
    m = re.fullmatch(r"(-?)\$([\d,]+\.\d\d)", text)
    assert m, text
    return (-1 if m.group(1) else 1) * float(m.group(2).replace(",", ""))


def percent(text: str) -> tuple[float, float]:
    """'61.6%' -> (0.616, half the last printed digit)."""
    m = re.fullmatch(r"(-?\d+)\.(\d+)%", text)
    assert m, text
    return float(text[:-1]) / 100, 0.5 * 10 ** -len(m.group(2)) / 100


def times(text: str) -> float:
    m = re.fullmatch(r"(-?\d+\.\d\d)x", text)
    assert m, text
    return float(m.group(1))


def same(text: str, expected: float | None, unit: str) -> None:
    """The printed text is the expected value at the printed precision, or
    'not available' exactly when the source has none."""
    if expected is None:
        assert text == NA, (text, expected)
        return
    if unit == "usd":
        assert abs(money_m(text) - expected) <= 0.5e6 + 1e-6, (text, expected)
    elif unit == "pct":
        got, tol = percent(text)
        assert abs(got - expected) <= tol + 1e-12, (text, expected)
    elif unit == "x":
        assert abs(times(text) - expected) <= 0.005 + 1e-12, (text, expected)
    elif unit == "ps":
        assert abs(per_share(text) - expected) <= 0.005 + 1e-9, (text, expected)
    else:
        raise AssertionError(unit)


def check_implied(text: str, inputs: val.Inputs, a: val.Assumptions, key: str,
                  close: float | None) -> None:
    """A printed reverse DCF value, checked by plugging it back: the DCF value
    at the two ends of its rounding interval lies either side of the close, so
    the exact solution rounds to what is printed. 'No solution in range' is
    checked the same way at the two ends of the searched range."""
    def value(x: float) -> float:
        from dataclasses import replace
        return val.dcf(inputs.base, replace(a, **{key: x})).per_share - close
    if close is None:
        assert text == NA
        return
    if text == sv.NO_SOLUTION:
        lo, hi, _ = val.REVERSE_RANGES[key]
        assert (value(lo) < 0) == (value(hi) < 0)
        return
    got, tol = percent(text)
    assert (value(got - tol) < 0) != (value(got + tol) < 0), (key, text)


# ---------------------------------------------------------------- the check of every figure

def check_every_figure(con, ticker: str, figs: dict[str, str], peers: list[str]) -> set[str]:
    """Check each printed figure against its source; return the keys checked
    (a key this function does not know fails the test)."""
    checked = set()
    name, cik, sic = con.execute("SELECT name, cik, sic FROM raw.companies WHERE ticker = ?",
                                 [ticker]).fetchone()
    years = sorted(r[0] for r in con.execute(
        "SELECT fiscal_year FROM mart.fundamentals_wide WHERE ticker = ? "
        "ORDER BY fiscal_year DESC LIMIT 5", [ticker]).fetchall())
    revenue = dict(con.execute("SELECT fiscal_year, revenue FROM mart.fundamentals_wide "
                               "WHERE ticker = ?", [ticker]).fetchall())
    ratios = {(r, y): v for r, y, v in con.execute(
        "SELECT ratio, fiscal_year, value FROM mart.ratios WHERE ticker = ?", [ticker]).fetchall()}
    pctl = {r[0]: r[1:] for r in con.execute(
        "SELECT ratio, period, value, division_percentile, division_ranked, division_median, "
        "unranked_reason FROM mart.ratio_percentiles WHERE ticker = ? AND basis = 'fy'",
        [ticker]).fetchall()}
    units = {"gross_margin": "pct", "operating_margin": "pct", "net_margin": "pct", "roe": "pct",
             "roic": "pct", "revenue_growth": "pct", "revenue_cagr_3y": "pct", "fcf_margin": "pct",
             "debt_to_equity": "x", "current_ratio": "x", "interest_cover": "x",
             "net_interest_margin": "pct", "nii_to_average_assets": "pct",
             "provision_to_average_loans": "pct", "free_cash_flow": "usd"}
    fresh = {t: (n, str(r)[:10], a) for t, n, r, a in con.execute(
        "SELECT table_name, row_count, retrieved_at, age_days FROM mart.freshness").fetchall()}
    close, close_date = con.execute("SELECT arg_max(close, date), max(date) FROM raw.prices "
                                    "WHERE symbol = ? AND asset_class = 'stock'", [ticker]).fetchone()
    rf, rf_date = con.execute("SELECT arg_max(yield_pct, date), max(date) FROM raw.treasury_yields "
                              "WHERE tenor = '10 Yr'").fetchone()

    inputs = val.company_inputs(con, ticker)
    a = inputs.assumptions({})
    dcf = grid = scen = None
    if inputs.base is not None and a is not None:
        dcf = val.dcf(inputs.base, a).per_share
        grid = [v for row in val.sensitivity(inputs.base, a).values for v in row if v is not None]
        scen = val.scenarios(inputs.history, inputs.base, a, inputs.price)
    ri = ri_grid = ra = None
    if inputs.is_financial and not inputs.ri_missing:
        ra = inputs.ri_assumptions({})
        ri = val.residual_income(inputs.book_equity, inputs.shares, ra).per_share
        ri_grid = [v for row in val.ri_sensitivity(inputs.book_equity, inputs.shares, ra).values
                   for v in row if v is not None]
    m = mu.value(con, ticker, peers) if peers else None
    bars = {b.method.label: b for b in m.bars} if m else {}
    traded = mu.traded_range(con, ticker)

    for key, text in figs.items():
        parts = key.split(":")
        head = parts[0]
        if key == "sic":
            assert text == sic
        elif key == "cik":
            assert int(text) == cik
        elif key in ("close", "ff-close"):
            same(text, close, "ps")
        elif key in ("close-date", "ff-close-date"):
            assert text == str(close_date)
        elif key == "risk-free":
            same(text, rf / 100, "pct")
        elif key == "risk-free-date":
            assert text == str(rf_date)
        elif head in ("year", "chart-year"):
            assert text == f"FY{parts[1]}" and int(parts[1]) in years
        elif head == "revenue":
            same(text, revenue.get(int(parts[1])), "usd")
        elif head in ("gross_margin", "operating_margin", "net_margin", "free_cash_flow",
                      "fcf_margin") and len(parts) == 2:
            same(text, ratios.get((head, int(parts[1]))), units[head])
        elif key == "ratio-period":
            assert text == next(p[0] for p in pctl.values() if p[0])
        elif head == "ratio":
            same(text, pctl[parts[1]][1], units[parts[1]])
        elif head == "pct":
            period, value, p, ranked, median, reason = pctl[parts[1]]
            if reason:
                assert text == ("not ranked" if value is not None else NA)
            else:
                assert text == f"{round(p * 100)}" + text[-2:] and text[-2:] in ("st", "nd", "rd", "th")
        elif head == "ranked":
            assert int(text) == pctl[parts[1]][3]
        elif head == "median":
            same(text, pctl[parts[1]][4], units[parts[1]])
        elif key == "valuation-fy":
            assert text == f"FY{inputs.fiscal_year}"
        elif key in ("dcf", "ff-dcf"):
            same(text, dcf, "ps")
        elif key == "grid-low":
            same(text, min(grid), "ps")
        elif key == "grid-high":
            same(text, max(grid), "ps")
        elif key == "gap":
            same(text, dcf / close - 1, "pct")
        elif key == "wacc":
            same(text, a.wacc, "pct")
        elif key == "terminal-growth":
            same(text, a.terminal_growth, "pct")
        elif key == "growth":
            same(text, a.revenue_growth, "pct")
        elif key == "margin":
            same(text, a.operating_margin, "pct")
        elif key in ("implied-growth", "implied-margin"):
            check_implied(text, inputs, a, "revenue_growth" if key == "implied-growth"
                          else "operating_margin", close)
        elif key in ("implied-ev-ebitda", "implied-ev-ebit"):
            tc = val.terminal_check(inputs.base, a, inputs.da_share, None)
            want = tc.implied_ev_ebitda if key == "implied-ev-ebitda" else tc.implied_ev_ebit
            if want is None:
                assert text.startswith("not meaningful: ")
            else:
                assert text == f"{want:,.1f}x"
        elif key == "own-growth":
            same(text, ratios.get(("revenue_cagr_3y", max(revenue))), "pct")
        elif key == "own-margin":
            fy = max(revenue)
            got = con.execute("SELECT count(*), sum(operating_income), sum(revenue) FROM "
                              "mart.fundamentals_wide WHERE ticker = ? AND fiscal_year > ? AND "
                              "operating_income IS NOT NULL AND revenue IS NOT NULL",
                              [ticker, fy - 3]).fetchone()
            same(text, got[1] / got[2] if got[0] == 3 else None, "pct")
        elif head == "scenario":
            row = next((r for r in scen.rows if r.name == parts[1]), None) if scen else None
            if row is None:
                assert text == NA and parts[2] == "value"
            elif parts[2] == "pct":
                assert text == f"{row.percentile * 100:.0f}th"
            else:
                same(text, {"growth": row.revenue_growth, "margin": row.operating_margin,
                            "value": row.per_share}[parts[2]], "pct" if parts[2] != "value" else "ps")
        elif key == "ri":
            same(text, ri, "ps")
        elif key == "ri-grid-low":
            same(text, min(ri_grid), "ps")
        elif key == "ri-grid-high":
            same(text, max(ri_grid), "ps")
        elif key == "coe":
            same(text, ra.cost_of_equity, "pct")
        elif key == "roe":
            same(text, ra.roe, "pct")
        elif head == "ff":
            label, end = parts[1], parts[2]
            if label == "DCF (sensitivity grid)":
                want = {"low": min(grid), "high": max(grid), "mid": dcf} if grid else None
            elif label == "Residual income (sensitivity grid)":
                want = {"low": min(ri_grid), "high": max(ri_grid), "mid": ri} if ri_grid else None
            elif label == "52-week traded range":
                want = {"low": traded[0], "high": traded[1]} if traded else None
            else:
                b = bars.get(label)
                want = ({"low": b.low.per_share, "high": b.high.per_share,
                         "mid": b.median.per_share} if b is not None and b.plotted else None)
            same(text, want[end] if want else None, "ps")
        elif key == "peers":
            assert text == ", ".join(peers)
        elif key == "peers-as-of":
            assert text == m.as_of
        elif head in ("form", "accession", "filed"):
            acc = parts[1]
            form, filed = con.execute("SELECT any_value(form), max(filed) FROM staging.fundamentals "
                                      "WHERE ticker = ? AND accession = ?", [ticker, acc]).fetchone()
            assert text == {"form": form, "accession": acc, "filed": str(filed)}[head]
        elif head == "filing-year":
            acc, fy = parts[1], int(parts[2])
            assert text == f"FY{fy}"
            assert con.execute("SELECT count(*) FROM staging.fundamentals WHERE ticker = ? "
                               "AND accession = ? AND fiscal_year = ?", [ticker, acc, fy]).fetchone()[0]
        elif head == "rows":
            assert int(text.replace(",", "")) == fresh[parts[1]][0]
        elif head == "retrieved":
            assert text == fresh[parts[1]][1]
        elif head == "age":
            assert int(text) == fresh[parts[1]][2]
        else:
            raise AssertionError(f"no check for figure {key!r}")
        checked.add(key)
    assert name  # the company is stored
    return checked


@pytest.fixture(scope="module")
def client(wh):
    from equity_desk.app import create_app
    return create_app(wh, llm=None).server.test_client()


@pytest.fixture(scope="module")
def peer_model(wh):
    return pr.load(wh)


def fetch(client, ticker: str, theme_name: str = "light") -> str:
    r = client.get(f"/summary/{ticker}?theme={theme_name}")
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith("text/html")
    return r.get_data(as_text=True)


@pytest.mark.parametrize("ticker", ["KO", "JPM"])
def test_every_printed_number_matches_the_marts_and_the_valuation_module(wh, client, peer_model,
                                                                         ticker):
    page = read(fetch(client, ticker))
    peers = [p.ticker for p in peer_model.peers.get(ticker, [])]
    checked = check_every_figure(wh, ticker, page.figures, peers)
    assert checked == set(page.figures)
    # Nothing numeric is printed outside a checked figure.
    text = re.sub(r"\s+", " ", " ".join(page.outside))
    for phrase in STATIC_PHRASES:
        text = text.replace(phrase, "")
    stray = [w for w in re.findall(r"\S*\d\S*", text)
             if w.strip(".,:;()") not in STATIC_WITH_DIGITS]
    assert stray == []
    # The sections the issue lists are all there.
    for section in ("Five fiscal years", "Key ratios", "Valuation at the default assumptions",
                    "Football field", "Data age and sources", "Business line (SEC SIC code)"):
        assert section in " ".join(page.outside), section


def test_coca_cola_figures_checked_by_hand(client):
    # From the FY2025 10-K (accession 0001628280-26-010047) as stored:
    #   revenue 47,941m; operating cash flow 7,408m; capital expenditure 2,112m
    #   free cash flow = 7,408 - 2,112 = 5,296m; its margin 5,296 / 47,941 = 11.05% -> 11.0%
    # Revenue FY2021 to FY2024: 38,655m, 43,004m, 45,754m, 47,061m.
    f = read(fetch(client, "KO")).figures
    assert [f[f"revenue:{y}"] for y in range(2021, 2026)] == [
        "$38,655m", "$43,004m", "$45,754m", "$47,061m", "$47,941m"]
    assert f["free_cash_flow:2025"] == "$5,296m"
    assert f["fcf_margin:2025"] == "11.0%"
    assert f["sic"] == "2080" and f["cik"] == "21344"
    # The terminal value $323,204m over year-5 EBITDA $15,643m (WORKED_EXAMPLE).
    assert f["implied-ev-ebitda"] == "20.7x" and f["implied-ev-ebit"] == "22.6x"
    # Five years printed, the DCF and all three scenarios have a value.
    assert [k for k in f if k.startswith("year:")] == [f"year:{y}" for y in range(2021, 2026)]
    for k in ("dcf", "scenario:Bear:value", "scenario:Base:value", "scenario:Bull:value"):
        assert f[k].startswith("$"), k
    assert per_share(f["scenario:Bear:value"]) < per_share(f["scenario:Base:value"]) \
        < per_share(f["scenario:Bull:value"])


def test_jpmorgan_prints_not_available_where_the_figures_are_missing(client):
    # A bank: no gross profit, operating income or capital expenditure lines,
    # and no long-term debt line, so the DCF cannot start; residual income can.
    f = read(fetch(client, "JPM")).figures
    for y in range(2021, 2026):
        assert f[f"gross_margin:{y}"] == NA and f[f"free_cash_flow:{y}"] == NA
    for k in ("dcf", "scenario:Bear:value", "scenario:Base:value", "scenario:Bull:value",
              "ff:DCF (sensitivity grid):low", "ratio:gross_margin"):
        assert f[k] == NA, k
    assert f["ri"].startswith("$") and f["revenue:2025"].startswith("$")
    html = fetch(client, "JPM")
    assert "DCF not available: the latest 10-K lacks long term debt." in html
    assert html.count('na">not available<') >= 30   # styled as missing (class na)


def test_a_removed_tag_prints_not_available(extract_copy):
    # Coca-Cola without OperatingIncomeLoss: the operating margins and the
    # ratios built on operating income read 'not available', not zero.
    from conftest import FIXED_TODAY
    from equity_desk import summary as sm
    from equity_desk.warehouse import build
    from test_missing_data import drop_tag

    drop_tag(extract_copy, "KO", "OperatingIncomeLoss")
    con = build(":memory:", extract_copy, today=FIXED_TODAY)
    s = sm.build(con, "KO", [p.ticker for p in pr.load(con).peers.get("KO", [])])
    f = read(sv.page(s)).figures
    for y in s.years:
        assert f[f"operating_margin:{y}"] == NA
    assert f["ratio:operating_margin"] == NA and f["ratio:interest_cover"] == NA
    assert f["revenue:2025"] == "$47,941m"


def test_unknown_ticker_is_a_404(client):
    r = client.get("/summary/NOPE")
    assert r.status_code == 404 and "No company with the ticker NOPE" in r.get_data(as_text=True)


def test_theme_follows_the_query_and_defaults_to_light(client):
    assert 'data-bs-theme="dark"' in fetch(client, "KO", "dark")
    assert 'data-bs-theme="light"' in fetch(client, "KO", "light")
    assert 'data-bs-theme="light"' in client.get("/summary/KO?theme=pink").get_data(as_text=True)


# ---------------------------------------------------------------- print stylesheet

def test_print_block_gives_every_theme_the_light_tokens(client):
    page = fetch(client, "KO", "dark")
    m = re.search(r"@media print \{ \[data-bs-theme\] \{ ([^}]*) \} \}", page)
    assert m, "no print block"
    decl = dict(re.findall(r"--ed-([\w-]+):\s*([^;]+);", m.group(1)))
    assert decl == theme.tokens()["light"]
    # It comes after tokens.css, so it wins over the dark block on paper.
    assert page.index('[data-bs-theme="dark"]') < m.start()


def test_print_rules_hide_controls_and_keep_cards_whole():
    css = sv.SUMMARY_CSS.read_text(encoding="utf-8")
    assert re.search(r"\.sum-card \{[^}]*break-inside: avoid", css)
    printed = css[css.index("@media print"):]
    assert re.search(r"\.sum-controls \{ display: none; \}", printed)
    assert "print-color-adjust: exact" in css
    assert re.search(r"@page \{ margin: 10mm; \}", css)
    # 190 mm is the width A4 (210 mm) and Letter (215.9 mm) both leave
    # inside 10 mm margins.
    assert "width: 190mm" in printed


def test_charts_are_inline_svg_with_a_text_alternative(client):
    html = fetch(client, "KO")
    assert html.count('<svg class="sum-chart"') == 1
    assert 'role="img" aria-label="Bar chart of revenue and free cash flow' in html
    assert 'class="sum-ff" role="img"' in html
    assert "<script" not in html and "<img" not in html   # nothing to load before printing


def test_company_view_links_to_the_summary_in_the_current_theme(wh):
    from equity_desk.app import create_app
    app = create_app(wh, llm=None)
    cb = next(v for k, v in app.callback_map.items() if k.startswith("summary-link.href"))
    fn = cb["callback"].__wrapped__
    assert fn("KO", True) == "/summary/KO?theme=light"
    assert fn("JPM", False) == "/summary/JPM?theme=dark"


def test_pdf_page_counter_on_hand_made_files():
    # scripts/print_summaries.py counts the pages of each printed summary.
    # A two-page file whose root page tree says /Count 2 (the kids are
    # objects 3 and 4), and a nested tree whose inner node must not count.
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from print_summaries import pdf_page_count

    two = (b"%PDF-1.4\n1 0 obj\n<</Type /Catalog /Pages 2 0 R>>\nendobj\n"
           b"2 0 obj\n<</Type /Pages /Kids [3 0 R 4 0 R] /Count 2>>\nendobj\n"
           b"3 0 obj\n<</Type /Page /Parent 2 0 R>>\nendobj\n"
           b"4 0 obj\n<</Type /Page /Parent 2 0 R>>\nendobj\n%%EOF")
    nested = (b"%PDF-1.4\n1 0 obj\n<</Type /Pages /Kids [2 0 R 5 0 R] /Count 3>>\nendobj\n"
              b"2 0 obj\n<</Type /Pages /Parent 1 0 R /Kids [3 0 R 4 0 R] /Count 2>>\nendobj\n"
              b"3 0 obj\n<</Type /Page /Parent 2 0 R>>\nendobj\n"
              b"4 0 obj\n<</Type /Page /Parent 2 0 R>>\nendobj\n"
              b"5 0 obj\n<</Type /Page /Parent 1 0 R>>\nendobj\n%%EOF")
    no_tree = b"1 0 obj\n<</Type /Page>>\nendobj\n"
    assert pdf_page_count(two) == 2
    assert pdf_page_count(nested) == 3
    assert pdf_page_count(no_tree) == 1



def test_print_report_says_one_page_for_every_company():
    # results/summary_print.json is written by scripts/print_summaries.py
    # (run in CI's accessibility job, which fails on any page count above 1).
    import json
    from pathlib import Path
    report = json.loads((Path(__file__).resolve().parents[1] / "results" /
                         "summary_print.json").read_text())
    assert report["passed"] is True and report["faults"] == []
    assert len(report["pages"]) == report["run"]["companies"] == 100
    # At the defaults, and with every slider and switch moved, when the page
    # also carries the longest line of changed assumptions.
    for key in ("pages", "pages_at_sliders"):
        assert len(report[key]) == 100
        assert {n for c in report[key].values() for n in c.values()} == {1}
        assert set(next(iter(report[key].values()))) == {"A4", "Letter"}
