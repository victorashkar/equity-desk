"""The band at the top of the Company view: who the company is, its latest
close and the six key figures (headline.py), before anything is scrolled."""

from __future__ import annotations

from dash import html

from .. import headline as hd
from .. import queries

BAND_ID = "company-head"


def period_text(f: hd.Figure) -> str:
    """What stands under a figure: its period, for the valuation its distance
    from the close as well, or why there is no figure."""
    if f.value is None:
        return f.reason[0].upper() + f.reason[1:]
    if f.gap is None:
        return f.period
    return f"{abs(f.gap) * 100:.1f}% {'above' if f.gap >= 0 else 'below'} the close, {f.period}"


def hover(f: hd.Figure) -> str:
    """The tile's tooltip: the period and the source, or the reason."""
    if f.value is None:
        return f"{f.label}: not available, {f.reason}."
    return f"{f.label}, {f.period}. {f.source}."


def tile(f: hd.Figure) -> html.Div:
    missing = f.value is None
    return html.Div([
        html.Dt(f.label),
        html.Dd(f.text, className="ed-kpi-value" + (" na-value" if missing else "")),
        html.Dd(period_text(f), className="ed-kpi-period"),
    ], className="ed-kpi", title=hover(f), **{"data-figure": f.key})


def price_block(h: hd.Headline) -> html.Div:
    if h.close is None:
        return html.Div([html.Div(queries.NOT_AVAILABLE, className="ed-band-close na-value"),
                         html.Div("No price is stored for this company", className="ed-band-note")],
                        className="ed-band-price", id="company-close")
    tone = "" if not h.change else " text-success" if h.change > 0 else " text-danger"
    change = (html.Span(queries.NOT_AVAILABLE, className="na-value", title="Only one close is stored")
              if h.change is None else
              html.Span(f"{h.change * 100:+.2f}%", className="ed-band-change" + tone,
                        title=f"Against the close of ${h.previous_close:,.2f} on {h.previous_date}"))
    return html.Div([
        html.Div([html.Span(f"${h.close:,.2f}", className="ed-band-close"), " ", change]),
        html.Div(f"Close of {h.close_date}, 1-day change", className="ed-band-note")],
        className="ed-band-price", id="company-close")


def band(h: hd.Headline) -> list:
    """The band's children: name, ticker, SIC line and close, then the tiles."""
    sic = f"SIC {h.sic} {h.sic_description}" if h.sic else "SIC code not available"
    return [
        html.Div([
            html.Div([html.H2([h.name, " ", html.Span(h.ticker, className="ed-chip")],
                              className="ed-band-name"),
                      html.Div(sic, className="ed-band-note", id="company-sic")]),
            price_block(h),
        ], className="ed-band-top"),
        html.Dl([tile(f) for f in h.figures], className="ed-kpis", id="company-kpis"),
    ]
