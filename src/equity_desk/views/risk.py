"""The Watchlist tab's Risk card (risk.py): a table of each symbol's
volatility, maximum drawdown and 1-year beta to SPY; a heatmap of the
pairwise correlations on the diverging tokens (grey at zero), every cell
labelled in whichever ink reaches 4.5:1 on its fill; and the drawdown of a
chosen symbol with its worst stretch shaded. Both charts carry the design
system's transition (none under reduced motion), hover with dates and
values, and a 'Show data' table (chart_data.py).

Descriptive statistics of past prices only: no signal, forecast or advice.
"""

from __future__ import annotations

from datetime import timedelta

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html
from plotly.subplots import make_subplots

from .. import risk as rk
from ..queries import NOT_AVAILABLE
from . import theme
from .chart_data import graph_with_data
from .common import FIN_TABLE, field_label, none_figure
from .compare import transition
from .terminal import cell_ink

GROUND = "raised"            # the charts sit in a card
DRAWDOWN_HEIGHT = 420
CELL_PX = 56                 # the heatmap's height per symbol
CONFIG = {"displaylogo": False}

NOTICE = ("Descriptive statistics of past daily closes only. They say how the prices moved, "
          "not how they will move, and are not a signal or advice.")


def _pct(x: float | None, digits: int = 1) -> str:
    return NOT_AVAILABLE if x is None else f"{x * 100:.{digits}f}%"


def _class_label(asset_class: str) -> str:
    return asset_class.upper() if asset_class == "etf" else asset_class.capitalize()


# ------------------------------------------------------------------ the table

RISK_HEADERS = ["Symbol", "Class", "Returns", "Volatility, a year", "Max drawdown",
                "Peak", "Trough", "Recovered", "Beta, SPY 1y"]


def _na(reason: str) -> html.Td:
    return html.Td(NOT_AVAILABLE, className="text-end na-value", title=reason)


def risk_table(r: rk.Risk) -> dbc.Table:
    body = []
    for s in r.rows:
        v, dd, b = s.volatility, s.drawdown, s.beta
        span = f"{v.first} to {v.last}" if v.returns else "none"
        cells = [html.Th(s.symbol, scope="row"), html.Td(_class_label(s.asset_class)),
                 html.Td(f"{v.returns:,}", className="text-end text-nowrap",
                         title=f"Daily returns {span}")]
        if v.value is None:
            cells.append(html.Td([NOT_AVAILABLE, html.Div(v.reason, className="small")],
                                 className="na-value", colSpan=5))
        else:
            cells.append(html.Td(_pct(v.value), className="text-end",
                                 title=f"Daily standard deviation {v.daily_sd * 100:.3f}% "
                                       f"{rk.annualising_rule(s.asset_class)}"))
            if dd is None or dd.peak_date is None:
                cells += [html.Td("0.0%", className="text-end", title="Never below its running "
                                  "high in the window"), html.Td("none"), html.Td("none"),
                          html.Td("none")]
            else:
                cells += [html.Td(_pct(dd.depth), className="text-end text-danger",
                                  title=f"Total return index {dd.peak_index:.4f} on {dd.peak_date} "
                                        f"to {dd.trough_index:.4f} on {dd.trough_date}"),
                          html.Td(str(dd.peak_date), className="text-nowrap"),
                          html.Td(str(dd.trough_date), className="text-nowrap",
                                  title=f"{dd.days_to_trough} days after the peak"),
                          html.Td(str(dd.recovery_date) if dd.recovery_date else
                                  "not yet", className="text-nowrap",
                                  title=(f"{dd.days_to_recover} days after the trough"
                                         if dd.recovery_date else "Still below the peak at the "
                                         f"last close, {dd.last_date}"))]
        if b is None or b.value is None:
            cells.append(_na(b.reason if b else "not available"))
        else:
            cells.append(html.Td(f"{b.value:.2f}", className="text-end",
                                 title=f"Slope on SPY's of {b.returns} daily returns on the "
                                       f"dates both trade, {b.first} to {b.last}"))
        body.append(html.Tr(cells))
    head = html.Thead(html.Tr([html.Th(h, scope="col",
                                       className="text-end" if i in (2, 3, 4, 8) else None)
                               for i, h in enumerate(RISK_HEADERS)]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="wl-risk-table")


def pairs_table(r: rk.Risk) -> dbc.Table:
    """Every pair once: its correlation, the count of common daily returns
    and their dates; sorted from the most to the least correlated."""
    seen, pairs = set(), []
    for (a, b), p in r.pairs.items():
        if (b, a) in seen:
            continue
        seen.add((a, b))
        pairs.append(p)
    pairs.sort(key=lambda p: (p.correlation is None, -(p.correlation or 0), p.a, p.b))
    body = [html.Tr([html.Th(f"{p.a} and {p.b}", scope="row"),
                     html.Td(f"{p.correlation:+.2f}" if p.correlation is not None else
                             NOT_AVAILABLE, className="text-end" + (
                                 " na-value" if p.correlation is None else ""),
                             title=p.reason or ""),
                     html.Td(f"{p.returns:,}", className="text-end",
                             title=f"{p.first} to {p.last}" if p.returns else "none")])
            for p in pairs]
    head = html.Thead(html.Tr([html.Th("Pair", scope="col"),
                               html.Th("Correlation", scope="col", className="text-end"),
                               html.Th("Common returns", scope="col", className="text-end")]))
    return dbc.Table([head, html.Tbody(body)], **{**FIN_TABLE, "hover": False}, id="wl-risk-pairs")


# ------------------------------------------------------------------ the heatmap

def correlation_grid(r: rk.Risk) -> tuple[list[str], list[list[float | None]], list[list[str]]]:
    """Symbols, the correlation matrix (1 on the diagonal for a symbol with
    enough returns, None where not available) and each cell's hover text."""
    syms = r.symbols
    z, hover = [], []
    by_symbol = {s.symbol: s for s in r.rows}
    for a in syms:
        zrow, hrow = [], []
        for b in syms:
            if a == b:
                v = by_symbol[a].volatility
                ok = v.value is not None
                zrow.append(1.0 if ok else None)
                hrow.append(f"<b>{a}</b> with itself: 1 by definition<br>{v.returns} daily returns"
                            if ok else f"<b>{a}</b>: {v.reason}")
                continue
            p = r.pair(a, b)
            if p is None:
                zrow.append(None)
                hrow.append(f"<b>{a} and {b}</b>: not available: no date on which both trade")
                continue
            zrow.append(p.correlation)
            dates = f"{p.first} to {p.last}" if p.returns else "no common returns"
            hrow.append(f"<b>{a} and {b}</b>: correlation "
                        + (f"{p.correlation:+.2f}" if p.correlation is not None else NOT_AVAILABLE)
                        + f"<br>{p.returns} common daily returns, {dates}"
                        + (f"<br>{p.reason}" if p.reason else ""))
        z.append(zrow)
        hover.append(hrow)
    return syms, z, hover


def heatmap_figure(r: rk.Risk, dark: bool = True, reduced: bool = False) -> go.Figure:
    syms, z, hover = correlation_grid(r)
    if len(syms) < 2:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    stops = theme.diverging(name)
    size = theme.px(t["text-xs"])
    fig = go.Figure(go.Heatmap(
        x=syms, y=syms, z=z, zmin=-1, zmax=1, zmid=0, colorscale=stops, xgap=2, ygap=2,
        name="Pearson correlation", customdata=hover, hoverongaps=True,
        colorbar=dict(orientation="h", thickness=8, len=0.7, x=0.5, xanchor="center",
                      y=-0.04, yanchor="top", tickvals=[-1, -0.5, 0, 0.5, 1],
                      tickfont=dict(size=size, color=t["muted"]), outlinewidth=0),
        hovertemplate="%{customdata}<extra></extra>"))
    for i, row in enumerate(z):
        for j, v in enumerate(row):
            if v is None:
                fig.add_annotation(x=syms[j], y=syms[i], text="n/a", showarrow=False,
                                   font=dict(color=t["na"], size=size))
            else:
                fig.add_annotation(x=syms[j], y=syms[i], text=f"{v:.2f}", showarrow=False,
                                   font=dict(color=cell_ink(stops, (v + 1) / 2), size=size))
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), plot_bgcolor=t[GROUND],
        height=120 + CELL_PX * len(syms), margin=dict(l=8, r=8, t=8, b=8),
        transition=transition(reduced), hoverlabel=dict(align="left", font_size=size),
        xaxis=dict(type="category", side="top", showgrid=False, fixedrange=True,
                   title=dict(text="Symbol")),
        yaxis=dict(type="category", autorange="reversed", showgrid=False, fixedrange=True,
                   automargin=True, title=dict(text="Symbol")))
    return fig


# ------------------------------------------------------------------ the drawdown chart

def drawdown_figure(points: list[rk.DrawdownPoint], dd: rk.Drawdown | None, symbol: str,
                    dark: bool = True, reduced: bool = False) -> go.Figure:
    """Top, the total return index rebased to 100 at the window's first close
    with its running high; below, the drawdown from that high. The worst
    stretch, peak to recovery (or to the last close), is shaded."""
    if not points:
        return none_figure(dark, GROUND)
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    base = points[0].index
    xs = [str(p.date) for p in points]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        row_heights=[0.5, 0.5])
    fig.add_trace(go.Scatter(
        x=xs, y=[round(p.index / base * 100, 4) for p in points], mode="lines",
        name=f"{symbol} total return index", line=dict(color=t["accent"], width=2),
        hovertemplate="Index %{y:.2f}<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=xs, y=[round(p.running_max / base * 100, 4) for p in points], mode="lines",
        name="Running high", line=dict(color=t["chart-band"], width=1.5, dash="dot"),
        hovertemplate="Running high %{y:.2f}<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=xs, y=[round(p.drawdown * 100, 4) for p in points], mode="lines",
        name="Drawdown from the running high", fill="tozeroy",
        line=dict(color=t["negative"], width=1.5), fillcolor=theme.rgba(t["negative"], 0.18),
        hovertemplate="Drawdown %{y:.2f}%<extra></extra>"), row=2, col=1)
    if dd is not None and dd.peak_date is not None:
        end = dd.stretch_end + timedelta(days=1)
        fig.add_vrect(x0=str(dd.peak_date), x1=str(end), fillcolor=theme.rgba(t["negative"], 0.10),
                      line_width=0, layer="below", row="all", col=1)
        recovered = (f"recovered {dd.recovery_date}" if dd.recovery_date
                     else f"not recovered by {dd.last_date}")
        fig.add_annotation(x=str(dd.trough_date), y=dd.depth * 100, xref="x2", yref="y2",
                           ax=40, ay=24, showarrow=True, arrowcolor=t["text"],
                           text=f"Worst {dd.depth * 100:.1f}%<br>{dd.peak_date} to "
                                f"{dd.trough_date}<br>{recovered}",
                           font=dict(color=t["text"], size=theme.px(t["text-xs"])),
                           bgcolor=t[GROUND], bordercolor=t["border"], align="left")
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=DRAWDOWN_HEIGHT,
        margin=dict(l=8, r=8, t=8, b=8), hovermode="x unified", transition=transition(reduced),
        hoverlabel=dict(font_size=theme.px(t["text-xs"])),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_yaxes(title_text="Index (first close = 100)", automargin=True, row=1, col=1)
    fig.update_yaxes(title_text="Drawdown (%)", ticksuffix="%", automargin=True, rangemode="tozero",
                     row=2, col=1)
    fig.update_xaxes(automargin=True)
    fig.update_xaxes(title_text="Date", title_standoff=8, row=2, col=1)
    return fig


def drawdown_sentence(symbol: str, dd: rk.Drawdown | None, w: rk.Window) -> str:
    if dd is None:
        return f"{symbol}: no drawdown is drawn: too few returns in the window."
    if dd.peak_date is None:
        return f"{symbol} never closed below its running high in the window."
    rec = (f"and was back at the peak on {dd.recovery_date}, {dd.days_to_recover} days after "
           f"the trough" if dd.recovery_date else
           f"and had not regained the peak by the last close on {dd.last_date}")
    return (f"{symbol}'s total return index fell {abs(dd.depth) * 100:.1f}% from its high on "
            f"{dd.peak_date} to {dd.trough_date} ({dd.days_to_trough} days), {rec}. Shaded: that "
            f"stretch. Window: {w.label.lower()}"
            + (f", returns after {w.start} to {w.end}." if w.start else f", to {w.end}."))


# ------------------------------------------------------------------ the card

def window_text(r: rk.Risk) -> str:
    w = r.window
    span = (f"daily returns dated after {w.start} up to {w.end}, the list's latest close"
            if w.start else f"every stored close up to {w.end}")
    return (f"Window: {w.label.lower()}, {span}. All figures are on total returns (dividends "
            f"reinvested at the ex-date close). Volatility is the standard deviation of daily "
            f"log returns x sqrt(252) for stocks and ETFs, x sqrt(365) for crypto, which trades "
            f"every day. Beta is always over the last year. A statistic needs at least "
            f"{rk.MIN_RETURNS} returns.")


def risk_block(con, symbols: list[str], window_key: str, chosen: str | None,
               dark: bool = True, reduced: bool = False):
    """The text and risk table, the heatmap, the drawdown options, the
    symbol drawn, the drawdown figure, its sentence and the pairs table."""
    if not symbols:
        msg = html.P("Add symbols to the list to see how they have behaved.",
                     className="small text-muted mb-0")
        return ([msg], none_figure(dark, GROUND), [], None, none_figure(dark, GROUND), "",
                html.P("A correlation needs two symbols with stored closes.",
                       className="small text-muted mb-0"))
    r = rk.risk(con, symbols, window_key)
    pairs = (pairs_table(r) if len(r.rows) > 1 else
             html.P("A correlation needs two symbols with stored closes.",
                    className="small text-muted mb-0"))
    parts = [html.P(window_text(r), className="small text-muted mb-2", id="wl-risk-window-note"),
             risk_table(r),
             html.P("Returns: daily returns in the window; hover a count for their dates, a figure for how it was found. "
                    "'Not yet': still below the peak at the last close.",
                    className="small text-muted mb-0")]
    if r.missing:
        parts.append(html.P(f"No stored closes, so not in the card: {', '.join(r.missing)}.",
                            className="small na-value"))
    usable = [s.symbol for s in r.rows if s.available]
    options = [{"label": s, "value": s} for s in usable]
    pick = chosen if chosen in usable else (usable[0] if usable else None)
    if pick is None:
        return (parts, heatmap_figure(r, dark, reduced), options, None,
                none_figure(dark, GROUND), "No symbol has enough returns for a drawdown.", pairs)
    row = next(s for s in r.rows if s.symbol == pick)
    points = rk.drawdown_series(con, pick, r.window)
    return (parts, heatmap_figure(r, dark, reduced), options, pick,
            drawdown_figure(points, row.drawdown, pick, dark, reduced),
            drawdown_sentence(pick, row.drawdown, r.window), pairs)


def risk_card() -> html.Section:
    """The card's fixed layout; the callback in register() fills it."""
    return html.Section([
        html.H2("Risk: how the list has behaved", className="h5", id="wl-risk-title"),
        html.P(NOTICE, className="small text-muted mb-2"),
        field_label("Window", "wl-risk-window"),
        dbc.RadioItems(id="wl-risk-window", value=rk.DEFAULT_WINDOW, inline=True,
                       className="small mb-2",
                       options=[{"label": label, "value": k} for k, label, _ in rk.WINDOWS]),
        html.Div(id="wl-risk-box", className="small"),
        dbc.Row([
            dbc.Col([
                html.H3("Correlation of daily returns", className="h6 mt-3"),
                html.P("Each cell is the correlation of two symbols' daily log returns on the "
                       "dates both trade (a crypto pair's weekends dropped, its Monday return "
                       "from Friday). Grey is no relation, blue moving together, red moving "
                       "apart. Hover a cell for the count of common days.",
                       className="small text-muted mb-1"),
                # No toolbar: it would sit over the top axis of a small grid.
                graph_with_data("wl-corr", {"displayModeBar": False}),
                html.Div(id="wl-risk-pairs-box", className="small mt-2"),
            ], xl=6, className="ed-section"),
            dbc.Col([
                html.H3("Drawdown", className="h6 mt-3"),
                field_label("Symbol drawn", "wl-risk-symbol"),
                dcc.Dropdown(id="wl-risk-symbol", clearable=False, placeholder="Symbol"),
                graph_with_data("wl-drawdown", CONFIG),
                html.P(id="wl-drawdown-note", className="small mt-1"),
            ], xl=6, className="ed-section"),
        ]),
    ], id="wl-risk", className="card ed-card mt-3 p-3", **{"aria-labelledby": "wl-risk-title"})


def register(app, db, store) -> None:
    from dash import Input, Output

    from .theme import theme_name

    @app.callback(Output("wl-risk-box", "children"), Output("wl-corr", "figure"),
                  Output("wl-risk-symbol", "options"), Output("wl-risk-symbol", "value"),
                  Output("wl-drawdown", "figure"), Output("wl-drawdown-note", "children"),
                  Output("wl-risk-pairs-box", "children"),
                  Input("wl-select", "value"), Input("wl-version", "data"),
                  Input("wl-risk-window", "value"), Input("wl-risk-symbol", "value"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _risk(selected, _version, window_key, chosen, light, reduced):
        names = store.names()
        symbols = store.symbols(selected) if selected in names else []
        return risk_block(db.cursor(), symbols, window_key or rk.DEFAULT_WINDOW, chosen,
                          theme_name(light) == "dark", bool(reduced))
