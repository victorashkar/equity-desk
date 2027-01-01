"""The Countries block of the DCF card's Rates section: what the other G10
currencies pay to borrow for 3 months and 10 years, against the United States.

Two bars per currency, in percentage points above (or below) the US rate of
the same month, from the newest month of mart.macro_monthly (macro.py). The
hover gives both rates, the month they are about, the series and how old it
is; the sentences below name every stand-in series and everything that is not
available, and say why there is no 2-year bar. The block does not depend on
the company or the sliders.
"""

from __future__ import annotations

from datetime import date

import plotly.graph_objects as go
from dash import html

from .. import macro
from . import theme
from .common import none_figure
from .compare import transition

GROUND = "raised"
HEIGHT = 380
TENORS = (("rate_3m", "3-month"), ("yield_10y", "10-year"))
OTHERS = [c for c in macro.CURRENCIES if c != "USD"]

NO_TWO_YEAR = ("There is no 2-year bar: FRED has a current 2-year government yield for the United "
               "States only (DGS2, checked on 1 January 2027), so the countries are compared at 3 "
               "months and 10 years.")


def month_name(day: str) -> str:
    return f"{date.fromisoformat(day):%B %Y}"


def spread(cell: macro.Reading, us: macro.Reading) -> float | None:
    """Percentage points above the US rate; None when either is missing or
    the two are about different months."""
    if cell.value is None or us.value is None or cell.period_end != us.period_end:
        return None
    return cell.value - us.value


def source_text(cell: macro.Reading) -> str:
    """'FRED IR3TIB01JPM156N, known since 15 December 2026, 1 month old'."""
    if cell.value is None:
        return f"not available: {cell.reason}"
    known = date.fromisoformat(cell.known_on)
    how = "" if cell.known_basis == "vintage date" else " (by the stated publication lag)"
    return (f"{cell.provider} {cell.series_id}, known since {known.day} {known:%B %Y}{how}, "
            f"{cell.age_months} month{'' if cell.age_months == 1 else 's'} old")


def figure(cells: dict, dark: bool = True, reduced: bool = False) -> go.Figure:
    name = theme.figure_theme(dark)
    t = theme.theme_tokens(name)
    fig = go.Figure()
    for (concept, label), colour in zip(TENORS, (t["series-2"], t["accent"])):
        us = cells["USD", concept]
        rows = [cells[c, concept] for c in OTHERS]
        fig.add_trace(go.Bar(
            x=[f"{macro.CURRENCIES[c]} ({c})" for c in OTHERS],
            y=[spread(r, us) for r in rows], name=f"{label} rate minus the US rate",
            marker=dict(color=colour),
            customdata=[["not available" if r.value is None else f"{r.value:.2f}%",
                         "not available" if us.value is None else f"{us.value:.2f}%",
                         "not available" if r.value is None else month_name(r.period_end),
                         source_text(r)] for r in rows],
            hovertemplate=(f"<b>%{{x}}, {label}</b><br>%{{y:+.2f}} points against the US<br>"
                           "%{customdata[0]} against %{customdata[1]}, average of %{customdata[2]}"
                           "<br>%{customdata[3]}<extra></extra>")))
    fig.update_layout(
        template=theme.plotly_template(name, GROUND), height=HEIGHT, barmode="group",
        margin=dict(l=8, r=8, t=8, b=8), hovermode="closest", transition=transition(reduced),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
        xaxis=dict(automargin=True, tickvals=[f"{macro.CURRENCIES[c]} ({c})" for c in OTHERS],
                   ticktext=OTHERS),
        yaxis=dict(title=dict(text="Points above the US rate"), zeroline=True,
                   zerolinecolor=t["border-strong"], automargin=True))
    return fig


def us_sentence(cells: dict, month_end: str) -> str:
    parts = [f"{label} {cells['USD', c].value:.2f}% ({month_name(cells['USD', c].period_end)})"
             if cells["USD", c].value is not None else f"{label} not available"
             for c, label in TENORS]
    day = date.fromisoformat(month_end)
    return (f"What was known on {day.day} {day:%B %Y}. United States: {' and '.join(parts)}. "
            "A bar above zero means the country pays more than the United States. Each rate is "
            "the average of a month.")


def missing_sentences(cells: dict) -> list[str]:
    """One sentence per bar that is not drawn, with the reason."""
    out = []
    for concept, label in TENORS:
        us = cells["USD", concept]
        for c in OTHERS:
            r = cells[c, concept]
            if spread(r, us) is None:
                why = (r.reason or us.reason or f"its newest month is {month_name(r.period_end)}, "
                       f"the US one {month_name(us.period_end)}")
                out.append(f"{macro.CURRENCIES[c]}, {label}: not available, {why}.")
    return out


def stand_ins(con, cells: dict) -> list[str]:
    """One sentence per drawn series that replaces another, in the words of
    the written table (data/reference/macro_series.csv)."""
    notes = {(c, k, s): n for c, k, s, n in con.execute(
        "SELECT currency, concept, series_id, note FROM raw.macro_series "
        "WHERE note IS NOT NULL").fetchall()}
    return [f"{macro.CURRENCIES[c]}, {label}: {notes[c, concept, cells[c, concept].series_id]}."
            for concept, label in TENORS for c in OTHERS
            if (c, concept, cells[c, concept].series_id) in notes]


def block(con, dark: bool = True, reduced: bool = False) -> tuple[list, go.Figure]:
    """The sentences and the figure."""
    month = macro.latest_month(con)
    if month is None:
        return ([html.P("No macro series is stored, so there are no countries to compare.",
                        className="small", id="countries-reason")], none_figure(dark, GROUND))
    cells = macro.readings(con, month)
    small = "small text-muted mb-1"
    return ([
        html.P(us_sentence(cells, month), className="small mb-1", id="countries-us"),
        *[html.P(s, className="small mb-1 countries-missing") for s in missing_sentences(cells)],
        *[html.P(s, className=f"{small} countries-stand-in") for s in stand_ins(con, cells)],
        html.P(NO_TWO_YEAR, className=small, id="countries-two-year"),
        html.P(f"Sources: OECD and national statistics via FRED, and the OECD data API. "
               f"{macro.FRED_NOTICE}", className=small, id="countries-source"),
    ], figure(cells, dark, reduced))


def section() -> list:
    from .chart_data import graph_with_data
    return [
        html.H6("Countries: 3-month and 10-year rates against the United States", className="mt-3"),
        html.P("Two bars per currency: how many percentage points more (or less) its banks pay for "
               "3 months and its government for 10 years. Hover a bar for both rates, the "
               "series and its age.", className="small text-muted mb-1"),
        graph_with_data("countries-chart", {"displaylogo": False}),
        html.Div(id="countries-box", className="small"),
    ]


def register(app, db) -> None:
    """Drawn once, and again for the theme and the reduced-motion setting."""
    from dash import Input, Output

    from .theme import theme_name

    @app.callback(Output("countries-box", "children"), Output("countries-chart", "figure"),
                  Input("theme-light", "value"), Input("reduced-motion", "data"))
    def _countries(light, reduced):
        return block(db.cursor(), dark=theme_name(light) == "dark", reduced=bool(reduced))
