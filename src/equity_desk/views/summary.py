"""The printable one-page Summary view of a company (summary.py gathers the
figures): a standalone HTML page at /summary/<TICKER>, served by the app's
own web server, that prints on one A4 or Letter page and reads on a 375,
768 or 1280 px screen.

At the sliders: the Company view's link carries every moved slider and switch
(?g=0.04&m=0.3, views/address.py); the page then values the company there and
lists each changed assumption against its default. A value it cannot use is
left out and named.

The page is plain HTML so that it can be printed, saved or filed as it is:
its styles (the design tokens, summary.css and the print block below) are
inlined, and its two charts are inline SVG drawn here, so they print as
vectors at the printer's own resolution rather than as a screenshot.

Every number on the page sits in an element with a data-figure attribute
naming what it is (tests/test_summary.py reads each one back and checks it
against the marts and the valuation module). A missing figure prints
"not available".

Print: the light theme's tokens replace whichever theme is on screen (the
print block is generated from tokens.css, so no colour is written here), the
controls are hidden, a card is never split across a page break, and
backgrounds print as they show.
"""

from __future__ import annotations

from functools import lru_cache
from html import escape
from pathlib import Path

from .. import summary as sm
from .. import valuation as val
from ..percentiles import as_percent_rank
from ..queries import NOT_AVAILABLE, fmt
from . import address, theme

SUMMARY_CSS = Path(__file__).with_name("summary.css")
THEMES = ("light", "dark")
DEFAULT_THEME = "light"          # a summary is a document; the app's link passes its own theme
NOTICE = ("Research and education only. Not investment advice. Every figure is a stored figure "
          "from SEC filings, the US Treasury or public price feeds, as of the dates under Data "
          "age and sources; a figure the warehouse does not hold reads not available.")


# ---------------------------------------------------------------- styles

def print_tokens_css() -> str:
    """The print block: under @media print every theme takes the light
    theme's colour tokens, read from tokens.css."""
    decls = " ".join(f"--ed-{k}: {v};" for k, v in theme.tokens()["light"].items())
    return f"@media print {{ [data-bs-theme] {{ {decls} }} }}"


@lru_cache(maxsize=1)
def stylesheet() -> str:
    return "\n".join([theme.TOKENS_CSS.read_text(encoding="utf-8"),
                      SUMMARY_CSS.read_text(encoding="utf-8"), print_tokens_css()])


# ---------------------------------------------------------------- small pieces

def fig(key: str, text: str, tag: str = "span", cls: str = "") -> str:
    """One printed figure, tagged with what it is; 'not available' styled as such."""
    classes = " ".join(c for c in (cls, "na" if text == NOT_AVAILABLE else "") if c)
    attr = f' class="{classes}"' if classes else ""
    return f'<{tag} data-figure="{escape(key)}"{attr}>{escape(text)}</{tag}>'


def _usd(x): return fmt(x, "usd")
def _pct(x, digits: int = 1): return NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"
def _ps(x): return NOT_AVAILABLE if x is None else f"${x:,.2f}"


def _implied(im) -> str:
    """A reverse DCF value: the solved growth or margin, 'no solution in
    range', or not available without a close."""
    if im is None:
        return NOT_AVAILABLE
    return _pct(im.value) if im.solved else NO_SOLUTION


NO_SOLUTION = "no solution in range"


def _multiple(x: float | None, reason: str | None) -> str:
    """A multiple to one decimal, or 'not meaningful' with the reason."""
    return f"{x:,.1f}x" if x is not None else f"not meaningful: {reason}"


def _date(key: str, d: str | None) -> str:
    return fig(key, d or NOT_AVAILABLE)


# ---------------------------------------------------------------- charts (inline SVG)

def history_chart(s: sm.Summary) -> str:
    """Revenue and free cash flow by fiscal year as bars from a zero line; a
    year without the figure has no bar (the table above says not available).
    Coordinates are percentages of the width, so the bars stretch with the
    card while the year labels keep their size."""
    years = s.years
    if not years:
        return ""
    rev, fcf = s.history["revenue"], s.history["free_cash_flow"]
    values = [v for d in (rev, fcf) for v in d.values() if v is not None]
    if not values:
        return '<p class="sum-note">No revenue or free cash flow is stored, so there is no chart.</p>'
    top, bottom, height = 6, 96, 116
    hi, lo = max(0.0, *values), min(0.0, *values)
    span = (hi - lo) or 1.0

    def y(v: float) -> float:
        return top + (hi - v) / span * (bottom - top)

    zero = y(0.0)
    n = len(years)
    slot = 100 / n
    bar = slot * 0.32
    parts = []
    for i, yr in enumerate(years):
        centre = (i + 0.5) * slot
        for value, x, cls in ((rev[yr], centre - bar - 0.5, "bar-revenue"),
                              (fcf[yr], centre + 0.5, "bar-fcf")):
            if value is None:
                continue
            y0, y1 = sorted((y(value), zero))
            parts.append(f'<rect class="{cls}" x="{x:.2f}%" width="{bar:.2f}%" y="{y0:.1f}" '
                         f'height="{max(y1 - y0, 0.5):.1f}"/>')
        parts.append(f'<text class="axis" x="{centre:.2f}%" y="{height - 4}" text-anchor="middle">'
                     f'{fig(f"chart-year:{yr}", f"FY{yr}", "tspan")}</text>')
    parts.append(f'<line class="zero" x1="0" x2="100%" y1="{zero:.1f}" y2="{zero:.1f}"/>')
    label = (f"Bar chart of revenue and free cash flow, fiscal {years[0]} to {years[-1]}; "
             "the values are in the table above.")
    return (f'<svg class="sum-chart" width="100%" height="{height}" role="img" '
            f'aria-label="{escape(label)}">{"".join(parts)}</svg>')


def _scale(rows: tuple, extra: list[float | None]) -> tuple[float, float]:
    xs = [x for r in rows for x in (r.low, r.high) if x is not None]
    xs += [x for x in extra if x is not None]
    if not xs:
        return 0.0, 1.0
    lo, hi = min(xs), max(xs)
    pad = (hi - lo) * 0.04 or abs(hi) * 0.1 or 1.0
    return lo - pad, hi + pad


def football(s: sm.Summary) -> str:
    """One row per method: its name and range in text, then a bar from low to
    high with the median (base case for the DCF) as a tick. The dashed line
    is the DCF at the page's assumptions, the solid one the latest close."""
    v = s.valuation
    lo, hi = _scale(s.football, [v.dcf, v.price])

    def pos(x: float) -> float:
        return (x - lo) / (hi - lo) * 100

    lines = ""
    if v.dcf is not None:
        lines += (f'<line class="ff-dcf" x1="{pos(v.dcf):.2f}%" x2="{pos(v.dcf):.2f}%" '
                  'y1="0" y2="100%"/>')
    if v.price is not None:
        lines += (f'<line class="ff-close" x1="{pos(v.price):.2f}%" x2="{pos(v.price):.2f}%" '
                  'y1="0" y2="100%"/>')
    rows = []
    for r in s.football:
        key = f"ff:{r.label}"
        if r.low is None:
            text = (f'<span class="ff-name">{escape(r.label)}</span> '
                    f'{fig(key + ":low", NOT_AVAILABLE)}'
                    + (f' <span class="sum-note">({escape(r.reason.removeprefix("not available: "))})</span>'
                       if r.reason and r.reason.removeprefix("not available") else ""))
            bar = ""
        else:
            mid_name = "base" if r.kind == "dcf" else "median"
            text = (f'<span class="ff-name">{escape(r.label)}</span> '
                    f'{fig(key + ":low", _ps(r.low))} to {fig(key + ":high", _ps(r.high))}'
                    + (f', {mid_name} {fig(key + ":mid", _ps(r.mid))}' if r.mid is not None
                       and r.low != r.high else ""))
            x0, x1 = pos(r.low), pos(r.high)
            bar = (f'<rect class="ff-{r.kind}" x="{x0:.2f}%" width="{max(x1 - x0, 0.6):.2f}%" '
                   'y="3" height="10" rx="2"/>')
            if r.mid is not None and r.low != r.high:
                bar += (f'<line class="ff-mid" x1="{pos(r.mid):.2f}%" x2="{pos(r.mid):.2f}%" '
                        'y1="0" y2="16"/>')
        rows.append(f'<div class="ff-row"><div class="ff-text">{text}</div>'
                    f'<svg class="ff-bar" width="100%" height="16" aria-hidden="true">'
                    f'{bar}{lines}</svg></div>')
    legend = []
    if v.dcf is not None:
        legend.append(f'<span class="key key-dcf"></span>Dashed line: DCF {fig("ff-dcf", _ps(v.dcf))}')
    if v.price is not None:
        legend.append(f'<span class="key key-close"></span>Solid line: close '
                      f'{fig("ff-close", _ps(v.price))} on {_date("ff-close-date", v.price_date)}')
    peers = (f'Peers: {fig("peers", ", ".join(s.peers))}, closes on or before '
             f'{_date("peers-as-of", s.peers_as_of)}.' if s.peers else
             "No peers: the filings give too few ratios to compare this company.")
    label = "Football field: value per share by method; each range is written beside its bar."
    return (f'<div class="sum-ff" role="img" aria-label="{escape(label)}">{"".join(rows)}</div>'
            f'<p class="sum-note">{" &middot; ".join(legend)}</p><p class="sum-note">{peers}</p>')


# ---------------------------------------------------------------- cards

def header(s: sm.Summary, theme_name: str, query: str = "") -> str:
    more = escape("&" + query) if query else ""
    c, v = s.company, s.valuation
    other = "dark" if theme_name == "light" else "light"
    division = (f' &middot; SIC division <span class="sum-strong">{escape(c.division_name)}</span>'
                if c.division_name else "")
    close = (f'Close {fig("close", _ps(v.price))} on {_date("close-date", v.price_date)}'
             if v.price is not None else f'Close {fig("close", NOT_AVAILABLE)}')
    return f"""
<header class="sum-head">
  <nav class="sum-controls" aria-label="Summary controls">
    <a href="/?ticker={escape(c.ticker)}{more}">Back to the app</a>
    <button type="button" onclick="window.print()">Print or save as PDF</button>
    <a href="?theme={other}{more}">{other.capitalize()} theme</a>
  </nav>
  <h1>{escape(c.name)} <span class="sum-ticker">{escape(c.ticker)}</span></h1>
  <p class="sum-line">Business line (SEC SIC code): {fig("sic", c.sic)}
    <span class="sum-strong">{escape(c.sic_description or NOT_AVAILABLE)}</span>{division}
    &middot; CIK {fig("cik", str(c.cik))} &middot; {close}</p>
</header>"""


def assumptions_line(found: tuple[address.Change, ...], dropped: tuple[str, ...]) -> str:
    """Each changed assumption against its default, and what the address asked
    for and did not get; nothing at the defaults."""
    out = ""
    if found:
        items = "; ".join(f'{escape(c.label)} {fig(f"changed:{c.key}", c.value)} '
                          f'(default {fig(f"changed-default:{c.key}", c.default)})' for c in found)
        out += f'<p class="sum-changed"><span class="sum-strong">Changed from the defaults:</span> {items}.</p>'
    if dropped:
        out += f'<p class="sum-dropped" role="note">{fig("dropped", address.dropped_line(dropped))}</p>'
    return out


def history_card(s: sm.Summary) -> str:
    head = "".join(f'<th scope="col" class="num">{fig(f"year:{y}", f"FY{y}")}</th>' for y in s.years)
    body = []
    for key, label, unit in sm.HISTORY_ROWS:
        cells = "".join(fig(f"{key}:{y}", fmt(s.history[key][y], unit), "td", "num")
                        for y in s.years)
        body.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    table = (f'<div class="sum-scroll" role="region" aria-label="Five fiscal years, table" tabindex="0">'
             f'<table class="sum-table"><thead><tr><th scope="col">US dollars, fiscal year</th>'
             f'{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
             if s.years else f'<p>{fig("years", NOT_AVAILABLE)}</p>')
    return f"""
<section class="sum-card" id="sum-history" aria-labelledby="h-history">
  <h2 id="h-history">Five fiscal years</h2>
  {table}
  <p class="sum-note"><span class="key key-revenue"></span>Revenue
    <span class="key key-fcf"></span>Free cash flow (operating cash flow less capital expenditure)</p>
  {history_chart(s)}
</section>"""


def ratios_card(s: sm.Summary) -> str:
    rows = []
    for r in s.ratios:
        if r.reason:
            where = fig(f"pct:{r.ratio}", "not ranked" if r.value is not None else NOT_AVAILABLE)
        elif r.percentile is None:
            where = fig(f"pct:{r.ratio}", "only one ranked")
        else:
            where = (f'{fig(f"pct:{r.ratio}", as_percent_rank(r.percentile))} of '
                     f'{fig(f"ranked:{r.ratio}", str(r.ranked))}')
        rows.append(f'<tr><th scope="row">{escape(r.label)}</th>'
                    f'{fig(f"ratio:{r.ratio}", fmt(r.value, r.unit), "td", "num")}'
                    f'<td class="num">{where}</td>'
                    f'{fig(f"median:{r.ratio}", fmt(r.median, r.unit), "td", "num")}</tr>')
    period = next((r.period for r in s.ratios if r.period), None)
    return f"""
<section class="sum-card" id="sum-ratios" aria-labelledby="h-ratios">
  <h2 id="h-ratios">Key ratios, {fig("ratio-period", period or NOT_AVAILABLE)}, in the SIC division</h2>
  <div class="sum-scroll" role="region" aria-label="Key ratios, table" tabindex="0">
  <table class="sum-table"><thead><tr><th scope="col">Ratio</th><th scope="col" class="num">Value</th>
  <th scope="col" class="num">Percentile</th><th scope="col" class="num">Median</th></tr></thead>
  <tbody>{"".join(rows)}</tbody></table></div>
  <p class="sum-note">Percentile within the company's SIC division: 0 the lowest value, 100 the
    highest, with the division median beside it; a high percentile is a high value, not a
    good one.</p>
</section>"""


def valuation_card(s: sm.Summary, changed: bool = False) -> str:
    v = s.valuation
    which = "changed" if changed else "default"
    items = [("DCF value per share", fig("dcf", _ps(v.dcf)))]
    if v.dcf is not None:
        items += [("Sensitivity grid", f'{fig("grid-low", _ps(v.grid_low))} to '
                                       f'{fig("grid-high", _ps(v.grid_high))}'),
                  ("Gap to close", fig("gap", _pct(v.gap))),
                  ("WACC; terminal growth", f'{fig("wacc", _pct(v.wacc, 2))}; '
                                            f'{fig("terminal-growth", _pct(v.terminal_growth, 2))}'),
                  ("Revenue growth; operating margin", f'{fig("growth", _pct(v.revenue_growth, 2))}; '
                                                       f'{fig("margin", _pct(v.operating_margin, 2))}'),
                  ("Close implies (reverse DCF): growth; margin",
                   f'{fig("implied-growth", _implied(v.implied_growth))}; '
                   f'{fig("implied-margin", _implied(v.implied_margin))}'),
                  ("Terminal value implies: EV/EBITDA; EV/EBIT",
                   f'{fig("implied-ev-ebitda", _multiple(v.implied_ev_ebitda, v.implied_multiple_reason))}; '
                   f'{fig("implied-ev-ebit", _multiple(v.implied_ev_ebit, "EBIT in year five is not positive"))}'),
                  ("Own last three years: growth; margin",
                   f'{fig("own-growth", _pct(v.own_growth))}; {fig("own-margin", _pct(v.own_margin))}')]
    dl = "".join(f"<dt>{k}</dt><dd>{val}</dd>" for k, val in items)
    why = (f'<p class="sum-note">DCF not available: {escape(v.dcf_reason)}.</p>'
           if v.dcf_reason else "")
    rows = []
    for r in v.scenarios:
        k = f"scenario:{r.name}"
        rows.append(f'<tr><th scope="row">{r.name} ({fig(k + ":pct", f"{r.percentile * 100:.0f}th")})</th>'
                    f'{fig(k + ":growth", _pct(r.revenue_growth, 2), "td", "num")}'
                    f'{fig(k + ":margin", _pct(r.operating_margin, 2), "td", "num")}'
                    f'{fig(k + ":value", _ps(r.per_share), "td", "num")}</tr>')
    if not rows:
        for name in ("Bear", "Base", "Bull"):
            rows.append(f'<tr><th scope="row">{name}</th><td></td><td></td>'
                        f'{fig(f"scenario:{name}:value", NOT_AVAILABLE, "td", "num")}</tr>')
    scen_note = (f'Scenarios not available: {escape(v.scenarios_reason)}.' if v.scenarios_reason
                 else "Bear, base and bull take revenue growth and operating margin at the 25th, "
                      "50th and 75th percentile of the company's own filed years; the other "
                      "assumptions as above.")
    ri = ""
    if v.is_financial:
        ri_items = [("Residual income value per share", fig("ri", _ps(v.ri)))]
        if v.ri is not None:
            ri_items += [("Sensitivity grid", f'{fig("ri-grid-low", _ps(v.ri_grid_low))} to '
                                              f'{fig("ri-grid-high", _ps(v.ri_grid_high))}'),
                         ("Cost of equity; return on equity", f'{fig("coe", _pct(v.cost_of_equity, 2))}; '
                                                              f'{fig("roe", _pct(v.roe, 2))}')]
        ri = ('<dl class="sum-dl">' + "".join(f"<dt>{k}</dt><dd>{x}</dd>" for k, x in ri_items)
              + "</dl>" + (f'<p class="sum-note">Residual income not available: '
                           f'{escape(v.ri_reason)}.</p>' if v.ri_reason else
                           '<p class="sum-note">A finance filer: the Company view values it by '
                           'residual income on book equity instead of free cash flow.'
                           + (" The changed assumptions are the residual income model's; the "
                              "DCF stays at its defaults." if changed else "") + '</p>'))
    return f"""
<section class="sum-card" id="sum-valuation" aria-labelledby="h-valuation">
  <h2 id="h-valuation">Valuation at the {which} assumptions,
    {fig("valuation-fy", f"FY{v.fiscal_year}" if v.fiscal_year else NOT_AVAILABLE)}</h2>
  <dl class="sum-dl">{dl}</dl>{why}
  <div class="sum-scroll" role="region" aria-label="Scenarios, table" tabindex="0">
  <table class="sum-table"><thead><tr><th scope="col">Scenario</th><th scope="col" class="num">Revenue growth</th>
  <th scope="col" class="num">Operating margin</th><th scope="col" class="num">Per share</th></tr></thead>
  <tbody>{"".join(rows)}</tbody></table></div>
  <p class="sum-note">{scen_note}</p>{ri}
</section>"""


def football_card(s: sm.Summary) -> str:
    return f"""
<section class="sum-card" id="sum-football" aria-labelledby="h-football">
  <h2 id="h-football">Football field, value per share</h2>
  {football(s)}
</section>"""


def sources_card(s: sm.Summary) -> str:
    v = s.valuation
    filings = "".join(
        f'<li>{fig(f"form:{f.accession}", f.form)} {fig(f"accession:{f.accession}", f.accession)}, '
        f'filed {fig(f"filed:{f.accession}", f.filed)}: '
        + ", ".join(fig(f"filing-year:{f.accession}:{y}", f"FY{y}") for y in f.fiscal_years)
        + "</li>" for f in s.filings) or f"<li>{fig('filings', NOT_AVAILABLE)}</li>"
    fresh = "".join(
        f'<tr><th scope="row">{escape(f.table)}</th>'
        f'{fig(f"rows:{f.table}", f"{f.rows:,}", "td", "num")}'
        f'{fig(f"retrieved:{f.table}", f.retrieved, "td", "num")}'
        f'{fig(f"age:{f.table}", str(f.age_days), "td", "num")}</tr>' for f in s.freshness)
    rf = (f'10-year Treasury par yield {fig("risk-free", _pct(v.risk_free, 2))} on '
          f'{_date("risk-free-date", v.risk_free_date)}' if v.risk_free is not None
          else f'Treasury yield {fig("risk-free", NOT_AVAILABLE)}')
    return f"""
<section class="sum-card" id="sum-sources" aria-labelledby="h-sources">
  <h2 id="h-sources">Data age and sources</h2>
  <p class="sum-note">SEC EDGAR XBRL company facts; filings behind the five years (the latest
    filing of each figure wins):</p>
  <ul class="sum-list">{filings}</ul>
  <p class="sum-note">Prices: Yahoo Finance daily closes. Risk-free rate: {rf}.</p>
  <div class="sum-scroll" role="region" aria-label="Data age, table" tabindex="0">
  <table class="sum-table"><thead><tr><th scope="col">Stored table</th><th scope="col" class="num">Rows</th>
  <th scope="col" class="num">Retrieved</th><th scope="col" class="num">Age, days</th></tr></thead>
  <tbody>{fresh}</tbody></table></div>
</section>"""


def page(s: sm.Summary, theme_name: str = DEFAULT_THEME, found: tuple[address.Change, ...] = (),
         dropped: tuple[str, ...] = (), query: str = "") -> str:
    """The whole page as one HTML document; `found`, `dropped` and `query` are
    the changed assumptions, the unusable ones and the keys its links carry."""
    if theme_name not in THEMES:
        theme_name = DEFAULT_THEME
    c = s.company
    return f"""<!doctype html>
<html lang="en" data-bs-theme="{theme_name}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(c.ticker)} summary - equity-desk</title>
<style>
{stylesheet()}
</style>
</head>
<body class="summary-page">
<div class="sum-wrap">
{header(s, theme_name, query)}
{assumptions_line(found, dropped)}
<main class="sum-grid">
{history_card(s)}
<div class="sum-col">{ratios_card(s)}{sources_card(s)}</div>
<div class="sum-col">{valuation_card(s, bool(found))}{football_card(s)}</div>
</main>
<footer class="sum-foot">{escape(NOTICE)}</footer>
</div>
</body>
</html>"""


def not_found(ticker: str) -> str:
    return (f'<!doctype html><html lang="en" data-bs-theme="{DEFAULT_THEME}"><head>'
            f'<meta charset="utf-8"><title>Not stored - equity-desk</title><style>{stylesheet()}'
            f'</style></head><body class="summary-page"><main class="sum-wrap"><h1>Not stored</h1>'
            f'<p>No company with the ticker {escape(ticker)} is stored. '
            f'<a href="/">Back to the app</a></p></main></body></html>')


def link_href(ticker: str, light: bool | None, written: dict | None = None) -> str:
    """The Company view's link to the summary, in the theme on screen and at
    the sliders on screen (`written`: address.written)."""
    query = (written or {}).get("query")
    return f"/summary/{ticker}?theme={theme.theme_name(light)}" + (f"&{query}" if query else "")


def register(app, db, peer_tickers) -> None:
    """GET /summary/<TICKER>?theme=light|dark&<slider keys> on the app's
    server, and the callback that points the Company view's link at the chosen
    company and its sliders.
    peer_tickers(ticker) gives the nearest peers (the app's fitted model)."""
    from dash import Input, Output
    from flask import request

    app.callback(Output("summary-link", "href"), Input("ticker", "value"),
                 Input("theme-light", "value"), Input("valuation-query", "data"))(link_href)

    @app.server.route("/summary/<ticker>")
    def _summary(ticker: str):
        ticker = ticker.upper()
        con = db.cursor()
        if sm.company(con, ticker) is None:
            return not_found(ticker), 404, {"Content-Type": "text/html; charset=utf-8"}
        inputs = val.company_inputs(con, ticker)
        p = address.read(inputs, request.query_string.decode("utf-8", "replace"))
        s = sm.build(con, ticker, peer_tickers(ticker), address.overrides(inputs, p))
        return (page(s, request.args.get("theme", DEFAULT_THEME), address.changes(inputs, p),
                     p.dropped, address.query(inputs, p)), 200,
                {"Content-Type": "text/html; charset=utf-8"})
