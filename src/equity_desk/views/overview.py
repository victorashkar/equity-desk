"""The overview at the top of the Company view: who the company is, its last
close, and six figures a reader looks at first, each a link to the card it
comes from.

    industrial company           finance filer (SIC 60 to 67)
    revenue and its growth       the same
    operating margin             net interest margin where the ratio table has
                                 that row (a bank), else operating margin
    ROIC against the WACC        return on equity (the ROIC card excludes it)
    free cash flow               the same
    P/E in its own history       the same
    DCF value against the close  residual income value against the close

Nothing is computed here: every figure is read from the function that fills
the card the tile links to and printed with that card's own format, and
view_trace.check_overview holds the two texts together for every company. A
missing figure reads 'not available' with the reason. The value tile follows
the sliders and says when one has moved from its default.

A trend is the figure's stored history as a small line (bars for free cash
flow), a CSS mask painted in a design token, so it follows the theme switch
without a callback; a missing year is a gap, never a zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote as url_quote

from dash import ALL, ClientsideFunction, Input, Output, clientside_callback, html

from .. import dupont as dp
from .. import economic_profit as ep
from .. import multiples_history as mh
from .. import queries
from .. import trends as tr
from .. import valuation as val
from .. import watchlist as wl
from ..queries import NOT_AVAILABLE, fmt
from .common import pct, per_share, signed_pct
from .dcf import DCF_IN, overrides_from_sliders
from .history import ordinal, times
from .residual import overrides_from_ri_sliders

SPARK_W, SPARK_H, SPARK_PAD = 100.0, 28.0, 2.0


# ---------------------------------------------------------------- the small trends

def spark_paths(values: list[float | None], low: float, high: float, bars: bool = False) -> str:
    """SVG path data of a trend in a SPARK_W by SPARK_H box, `low` at the
    bottom and `high` at the top. A line breaks where a value is missing (a
    lone point is a short dash); a bar runs from zero."""
    n, span = len(values), (high - low) or 1.0

    def y(v: float) -> float:
        return SPARK_PAD + (high - v) / span * (SPARK_H - 2 * SPARK_PAD)

    if bars:
        slot = SPARK_W / max(n, 1)
        return "".join(f"M{i * slot + slot * 0.15:.2f} {y(0.0):.2f}V{y(v):.2f}h{slot * 0.7:.2f}"
                       f"V{y(0.0):.2f}z" for i, v in enumerate(values) if v is not None)
    step = SPARK_W / max(n - 1, 1)
    out, pen = "", False
    for i, v in enumerate(values):
        if v is None:
            pen = False
            continue
        alone = not pen and (i + 1 == n or values[i + 1] is None)
        out += f"{'L' if pen else 'M'}{i * step:.2f} {y(v):.2f}" + ("h2" if alone else "")
        pen = True
    return out


@dataclass(frozen=True)
class Trend:
    """The history drawn in a tile: (period, value) pairs, oldest first."""
    points: tuple[tuple[str, float | None], ...]
    kind: str                      # the fmt() kind its ends are printed in
    bars: bool = False
    against: tuple[float | None, ...] = ()      # a second, dashed line (the WACC)

    @property
    def stored(self) -> list[tuple[str, float]]:
        return [(p, v) for p, v in self.points if v is not None]

    def text(self) -> str:
        """The first and last stored points, for the tile's hover."""
        (p0, v0), (p1, v1) = self.stored[0], self.stored[-1]
        show = times if self.kind == "times" else lambda v: fmt(v, self.kind)
        return f"Trend: {p0} {show(v0)} to {p1} {show(v1)}."


def _mask(path: str, bars: bool, dashed: bool) -> str:
    paint = ("fill='currentColor'" if bars else "fill='none' stroke='currentColor' stroke-width='2' "
             "stroke-linejoin='round' vector-effect='non-scaling-stroke'"
             + (" stroke-dasharray='4 3'" if dashed else ""))
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {SPARK_W:g} {SPARK_H:g}' "
           f"preserveAspectRatio='none'><path d='{path}' {paint}/></svg>")
    return f'url("data:image/svg+xml,{url_quote(svg)}")'


def spark(t: Trend | None, tone: str = "") -> html.Span:
    """The trend as decoration: its ends are in the tile's hover and every
    value is in the card. An empty box of the same height when there is none."""
    if t is None or len(t.stored) < 2:
        return html.Span(className="ed-spark", **{"aria-hidden": "true"})
    values = [v for _, v in t.points]
    everything = [v for v in (*values, *t.against) if v is not None] + ([0.0] if t.bars else [])
    low, high = min(everything), max(everything)
    layers = [(values, "ed-spark-line " + tone, False)]
    if t.against:
        layers.append((list(t.against), "ed-spark-line ed-spark-against", True))
    out = []
    for vs, cls, dashed in layers:
        mask = _mask(spark_paths(vs, low, high, t.bars), t.bars, dashed)
        out.append(html.Span(className=cls.strip(), style={"maskImage": mask, "WebkitMaskImage": mask}))
    return html.Span(out, className="ed-spark", **{"aria-hidden": "true"})


# ---------------------------------------------------------------- the tiles

@dataclass(frozen=True)
class Tile:
    key: str
    label: str
    value: str                     # as the card prints it, or 'not available'
    note: str                      # the comparison under it, or the reason
    target: str                    # id of the section the tile moves to
    card: str                      # that section's name, for the hover
    source: str                    # where the figure comes from
    trend: Trend | None = None
    changed: bool = False          # the value tile, with an assumption moved

    @property
    def hover(self) -> str:
        parts = [self.source.rstrip(".") + "."] if self.source else []
        if self.trend is not None and len(self.trend.stored) >= 2:
            parts.append(self.trend.text())
        return " ".join([*parts, f"Go to {self.card}."])


def tile(t: Tile) -> html.A:
    """One tile: a link (assets/sections.js moves the page and the focus to
    its section) whose hover is the source."""
    missing = t.value == NOT_AVAILABLE
    return html.A([
        html.Span([t.label, *([html.Span("Changed", className="ed-tile-changed")] if t.changed else [])],
                  className="ed-tile-label"),
        html.Span(t.value, className="ed-tile-value" + (" na-value" if missing else "")),
        html.Span(t.note, className="ed-tile-note"),
        spark(t.trend),
    ], href=f"#{t.target}", title=t.hover,
        className="ed-jump ed-tile" + (" ed-tile-moved" if t.changed else ""),
        **{"data-target": t.target, "data-tile": t.key})


def _filed(p: tr.Point) -> str:
    """Tag and accession of a Trends point, and its formula when derived."""
    if not p.available:
        return p.note
    return (f"XBRL tag {p.tag.replace(' ; ', ', ')}, 10-K {p.accession.replace(' ; ', ', ')}"
            + (f"; {p.note}" if p.derived and p.note else ""))


def _latest(points: list[tr.Point]) -> tuple[tr.Point, tuple]:
    """The latest fiscal year's point, and every fiscal year for the trend."""
    years = [p for p in points if p.period != "TTM"]
    return years[-1], tuple((p.period, p.value) for p in years)


def revenue_tile(con, ticker: str, t: tr.Trends) -> Tile:
    p, points = _latest(t.flows["revenue"])
    year = int(p.period[2:])
    row = con.execute("SELECT value FROM mart.ratios WHERE ticker = ? AND ratio = 'revenue_growth' "
                      "AND fiscal_year = ?", [ticker, year]).fetchone()
    growth = row[0] if row else None
    note = (f"growth {pct(growth)} on FY{year - 1}" if growth is not None else
            f"growth {NOT_AVAILABLE}: needs revenue in FY{year} and FY{year - 1}")
    return Tile("revenue", f"Revenue, {p.period}", fmt(p.value, "usd"),
                note if p.available else p.note, "statements-section", "Statements", _filed(p),
                Trend(points, "usd"))


def margin_tile(con, ticker: str, t: tr.Trends, financial: bool) -> Tile:
    """Operating margin; a finance filer whose ratio table has the net
    interest margin row shows that instead."""
    key, label = "operating_margin", "Operating margin"
    if financial:
        years = [int(p[2:]) for p in t.periods if p != "TTM"][-3:]
        if any(r["ratio"] == tr.NIM[0] for r in queries.ratios(con, ticker, years)):
            key, label = tr.NIM
    points = t.margins.get(key)
    if points is None:           # a bank whose average balance table was not read
        latest = [p for p in t.periods if p != "TTM"][-1]
        return Tile("margin", f"{label}, {latest}", NOT_AVAILABLE,
                    "no average interest-earning assets are stored from its 10-Ks",
                    "ratios-section", "Ratios", "")
    p, series = _latest(points)
    base = "of average interest-earning assets" if key == tr.NIM[0] else "of revenue"
    return Tile("margin", f"{label}, {p.period}", fmt(p.value, "pct"),
                base if p.available else p.note, "ratios-section", "Ratios", _filed(p),
                Trend(series, "pct"))


def return_tile(con, ticker: str, financial: bool) -> Tile:
    """ROIC against the WACC, or the return on equity of a finance filer."""
    if financial:
        rows = [r for r in dp.rows(con, ticker) if r["period_type"] == "fiscal_year"]
        r, key = rows[-1], "roe_three_step"
        v = r[key]
        return Tile("return", f"Return on equity, {r['period']}", dp.fmt(v, "pct"),
                    "net income over average equity" if v is not None else r[f"{key}_reason"],
                    "dupont-card", "DuPont", r[f"{key}_formula"] or "",
                    Trend(tuple((x["period"], x[key]) for x in rows), "pct"))
    rows = ep.rows(con, ticker)
    r = rows[-1]
    fy = f"FY{r['fiscal_year']}"
    against = (f"against a WACC of {pct(r['wacc'])}" if r["wacc"] is not None else
               f"WACC {NOT_AVAILABLE}: {r['wacc_reason']}")
    note = against if r["roic"] is not None else f"{r['roic_reason']}; {against}"
    return Tile("return", f"ROIC and WACC, {fy}", pct(r["roic"]), note, "ep-card", "Return on capital",
                f"Fiscal year ended {r['period_end']}: after-tax operating profit over average "
                "invested capital, from the 10-K lines in the card",
                Trend(tuple((f"FY{x['fiscal_year']}", x["roic"]) for x in rows), "pct",
                      against=tuple(x["wacc"] for x in rows)))


def cash_tile(t: tr.Trends) -> Tile:
    p, points = _latest(t.flows["free_cash_flow"])
    return Tile("fcf", f"Free cash flow, {p.period}", fmt(p.value, "usd"),
                "operating cash flow less capital expenditure" if p.available else p.note,
                "ratios-section", "Ratios", _filed(p), Trend(points, "usd", bars=True))


def multiple_tile(con, ticker: str) -> Tile:
    """The history card's P/E at the latest close and its percentile in the
    company's own month ends."""
    where = ("history-card", "Valuation history")
    rows = mh.history(con, ticker)
    if not rows:
        return Tile("pe", "P/E", NOT_AVAILABLE, "no daily price is stored for this company", *where, "")
    s, last = mh.summarise(rows, "pe"), rows[-1]
    label = f"P/E, {last['basis']}" if last["basis"] else "P/E"
    trend = Trend(tuple((r["month_end"].strftime("%b %Y"), r["pe"]) for r in rows), "times")
    if s.latest is None:
        return Tile("pe", label, NOT_AVAILABLE, s.latest_reason or "", *where, "", trend)
    note = (f"{ordinal(round(s.percentile * 100))} percentile of its own {s.n} month ends"
            if s.percentile is not None else
            f"{s.n} month ends with a value, too few to rank it in its own history")
    return Tile("pe", label, times(s.latest), note, *where,
                f"Close of {last['month_end'].isoformat()} over the net income of the "
                f"{last['basis']} to {last['period_end'].isoformat()}", trend)


def value_per_share(inputs: val.Inputs, overrides: dict) -> tuple[float | None, str]:
    """(value per share, "") from the model of the company's own card at these
    assumptions, or (None, why not)."""
    try:
        if inputs.is_financial:
            if inputs.ri_missing:
                return None, "; ".join(inputs.ri_missing)
            a = inputs.ri_assumptions(overrides)
            if a is None:
                need = [s.label.lower() for s in val.RI_SPECS if overrides.get(s.key) is None
                        and inputs.ri_defaults[s.key].value is None]
                return None, "no default for " + " and ".join(need) + "; set it on the slider"
            return val.residual_income(inputs.book_equity, inputs.shares, a).per_share, ""
        if inputs.risk_free is None:
            return None, "no 10-year Treasury yield is stored"
        if inputs.base is None:
            return None, ("the latest filing lacks "
                          + ", ".join(m.replace("_", " ") for m in inputs.missing_base))
        a = inputs.assumptions(overrides)
        if a is None:
            need = [s.label.lower() for s in inputs.missing_assumptions(overrides)]
            return None, "no default for " + " and ".join(need) + "; set it on the slider"
        return val.dcf(inputs.base, a).per_share, ""
    except ValueError as e:
        return None, str(e)


def moved(overrides: dict) -> bool:
    """Whether any slider or switch behind the value is off its default."""
    switches = {val.MID_YEAR: False, val.COUNT_SBC: True, val.SYNTHETIC_DEBT: False}
    return any(v != switches[k] if k in switches else v is not None for k, v in overrides.items())


def value_tile(inputs: val.Inputs, overrides: dict) -> Tile:
    """The DCF (or residual income) value at the sliders against the close,
    with the default beside it once an assumption has moved."""
    value, reason = value_per_share(inputs, overrides)
    changed = moved(overrides)
    label, target, card = (("Residual income value", "ri-card", "Residual income")
                           if inputs.is_financial else ("DCF value per share", "dcf-card", "DCF"))
    if value is None:
        note = reason
    elif inputs.price is None:
        note = f"close {NOT_AVAILABLE}: no daily price is stored"
    else:
        note = f"{signed_pct(value / inputs.price - 1)} from the ${inputs.price:,.2f} close"
    if changed:
        note += f"; default {per_share(value_per_share(inputs, {})[0])}"
    close = f", against the close of {inputs.price_date}" if inputs.price is not None else ""
    return Tile("value", label, per_share(value), note, target, card,
                ("At your sliders" if changed else "At the default assumptions")
                + f" of the {card} card, from the FY{inputs.fiscal_year} 10-K{close}",
                changed=changed)


def stored_tiles(con, ticker: str) -> list[Tile]:
    """The five tiles that follow the company only."""
    financial = val.company_inputs(con, ticker).is_financial
    t = tr.trends(con, ticker)
    return [revenue_tile(con, ticker, t), margin_tile(con, ticker, t, financial),
            return_tile(con, ticker, financial), cash_tile(t), multiple_tile(con, ticker)]


# ---------------------------------------------------------------- the head

def head(con, company: dict) -> list:
    """Name, industry and fiscal year, and the last close with its 1-year
    change and line, a link to the price chart."""
    ticker = company["ticker"]
    rows = ep.rows(con, ticker)
    year = (f"Fiscal year {rows[-1]['fiscal_year']}, ended {rows[-1]['period_end']}" if rows
            else "No fiscal year is stored")
    who = html.Div([html.H2(company["name"], className="ed-overview-name"),
                    html.P([html.Span(company["sic_description"]), html.Span(year)],
                           className="ed-overview-meta")])
    q = wl.quote(con, ticker)
    if q is None:
        body = [html.Span([html.Span(NOT_AVAILABLE, className="ed-close-value na-value"),
                           html.Span("no daily price is stored for this company", className="ed-tile-note")],
                          className="ed-close-text")]
        title = "Go to Price."
    else:
        ch = q.changes["1y"]
        tone = "" if ch is None or ch.pct == 0 else "text-success" if ch.pct > 0 else "text-danger"
        year_text = (html.Span([html.Span(signed_pct(ch.pct), className=tone), " in 1 year"])
                     if ch else html.Span(f"1-year change {NOT_AVAILABLE}"))
        body = [html.Span([html.Span(f"${q.last_close:,.2f}", className="ed-close-value"),
                           html.Span([f"close {q.last_date}, ", year_text], className="ed-tile-note")],
                          className="ed-close-text"),
                spark(Trend(tuple((str(d), c) for d, c in zip(q.spark_dates, q.spark_closes)),
                            "usd_per_share"),
                      {"text-success": "ed-spark-up", "text-danger": "ed-spark-down"}.get(tone, ""))]
        title = ("Yahoo daily closes"
                 + (f"; ${ch.base_close:,.2f} on {ch.base_date}, one year earlier" if ch else
                    "; the stored history does not reach back one year") + ". Go to Price.")
    close = html.A(body, href="#price-section", title=title, className="ed-jump ed-close",
                   **{"data-target": "price-section", "data-tile": "close"})
    return [who, close]


def overview_section() -> html.Section:
    """The frame; two callbacks fill it, so a slider redraws one tile."""
    return html.Section(id="overview", className="ed-section ed-overview",
                        **{"aria-label": "Overview"}, children=[
        html.Div(id="overview-head", className="ed-overview-head"),
        html.Div(className="ed-tiles", children=[
            html.Div(id="overview-tiles", className="ed-tiles-part"),
            html.Div(id="overview-value", className="ed-tiles-part"),
        ]),
    ])


def register(app, db, companies: list[dict]) -> None:
    by_ticker = {c["ticker"]: c for c in companies}
    # Every section shows its skeleton until its own figures are in.
    clientside_callback(ClientsideFunction("loading", "start"), Input("ticker", "value"))

    @app.callback(Output("overview-head", "children"), Output("overview-tiles", "children"),
                  Input("ticker", "value"))
    def _overview(ticker):
        con = db.cursor()
        return head(con, by_ticker[ticker]), [tile(t) for t in stored_tiles(con, ticker)]

    @app.callback(Output("overview-value", "children"), Input("ticker", "value"), *DCF_IN,
                  Input({"type": "ri", "key": ALL}, "value"))
    def _value(ticker, values, mid, sbc, synth, ri_values):
        inputs = val.company_inputs(db.cursor(), ticker)
        over = (overrides_from_ri_sliders(ri_values, inputs) if inputs.is_financial
                else overrides_from_sliders(values, mid, sbc, inputs, synth))
        return tile(value_tile(inputs, over))
