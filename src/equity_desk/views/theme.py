"""The dark and light theme, read from the page's design tokens.

assets/tokens.css is the only place a colour is written. The browser reads it
as CSS custom properties; this module parses the same file and builds one
Plotly template per theme from it, so the price chart, the sparklines, the DCF
surface and the empty figures use the page's surface, text, border and accent
colours instead of Plotly's own plotly_dark and plotly_white.

One switch sets both halves: the data-bs-theme attribute on <html> (set in the
browser by a clientside callback, which picks the CSS block) and the template
of every figure (set on the server from the same switch).

Which theme a page opens in is decided before anything is drawn, by
THEME_HEAD_SCRIPT in the page's <head> (app.py puts it there, ahead of the
stylesheets): the theme the user last chose with the switch, kept in the
browser's localStorage under THEME_STORAGE_KEY; failing that, one chosen
with the switch before this key existed (Dash's own persistence record);
failing that, the system's prefers-color-scheme. Without JavaScript the
page stays in DEFAULT_THEME. The switch is then set to match (app.py), and
only a change made with the switch is stored, so a first visit keeps
following the system until the switch is used.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import Input, Output, State, clientside_callback

TOKENS_CSS = Path(__file__).resolve().parents[1] / "assets" / "tokens.css"
THEME_NAMES = ("dark", "light")
DEFAULT_THEME = "dark"          # without JavaScript, and in the server-side default of the switch
THEME_STORAGE_KEY = "ed-theme"
# Where Dash kept the switch's value while it used Dash persistence
# (persistence=True on #theme-light): [newValue, originalValue].
LEGACY_STORAGE_KEY = "_dash_persistence.theme-light.value.true"

THEME_HEAD_SCRIPT = """(function () {
  var theme = null, d = document.documentElement;
  try {
    theme = localStorage.getItem("%(key)s");
    if (theme !== "light" && theme !== "dark") {
      var old = JSON.parse(localStorage.getItem("%(legacy)s") || "null");
      theme = old ? (old[0] ? "light" : "dark") : null;
    }
  } catch (e) { theme = null; }
  var source = theme ? "saved" : "system";
  if (!theme) {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
      ? "light" : "dark";
  }
  d.setAttribute("data-bs-theme", theme);
  d.setAttribute("data-ed-theme-source", source);
})();""" % {"key": THEME_STORAGE_KEY, "legacy": LEGACY_STORAGE_KEY}

# Browser side of the switch (app.py registers both as clientside callbacks).
# On load: set the switch to the theme the head script chose; until then the
# second callback leaves the page alone, so the switch's server default
# (dark) never overrides it.
# Returning the value it already has would still rerun every figure that
# follows the switch, so an unchanged switch is left alone.
SYNC_SWITCH_JS = """function(_, light) {
    var d = document.documentElement;
    d.setAttribute('data-ed-theme-ready', '1');
    var want = d.getAttribute('data-bs-theme') === 'light';
    return want === !!light ? window.dash_clientside.no_update : want;
}"""
# On a change of the switch: a value that differs from the page's theme is
# the user's choice; apply it and remember it.
APPLY_SWITCH_JS = """function(light) {
    var d = document.documentElement;
    if (d.getAttribute('data-ed-theme-ready') !== '1') return window.dash_clientside.no_update;
    var theme = light ? 'light' : 'dark';
    if (d.getAttribute('data-bs-theme') !== theme) {
        d.setAttribute('data-bs-theme', theme);
        d.setAttribute('data-ed-theme-source', 'saved');
        try { localStorage.setItem('%s', theme); } catch (e) {}
    }
    return window.dash_clientside.no_update;
}""" % THEME_STORAGE_KEY
# Charts sit on the page (surface) or inside a card (raised); the figure's
# background is the colour of what it sits on, so it has no visible box.
GROUNDS = ("surface", "raised")

_BLOCK = re.compile(r"([^{}]+)\{([^{}]*)\}")
_DECL = re.compile(r"--ed-([a-z0-9-]+)\s*:\s*([^;]+);")
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")


def parse_tokens(css: str) -> dict[str, dict[str, str]]:
    """{"root": {...}, "dark": {...}, "light": {...}}: the --ed-* custom
    properties of the :root block and of each [data-bs-theme] block, by name
    without the --ed- prefix."""
    out: dict[str, dict[str, str]] = {}
    for selector, body in _BLOCK.findall(_COMMENT.sub("", css)):
        selector = selector.strip()
        m = re.fullmatch(r'\[data-bs-theme="(\w+)"\]', selector)
        key = m.group(1) if m else "root" if selector == ":root" else None
        if key is None:
            continue
        out.setdefault(key, {}).update((k, v.strip()) for k, v in _DECL.findall(body))
    return out


@lru_cache(maxsize=1)
def tokens() -> dict[str, dict[str, str]]:
    return parse_tokens(TOKENS_CSS.read_text(encoding="utf-8"))


def theme_tokens(theme: str) -> dict[str, str]:
    """Every token in effect under one theme (the shared ones plus its colours)."""
    t = tokens()
    return {**t["root"], **t[theme]}


def colour(theme: str, name: str) -> str:
    return tokens()[theme][name]


def rgba(hex_colour: str, alpha: float) -> str:
    """A token colour made see-through, for fills drawn over the chart
    (Bollinger band). Derived from the token, not a new colour."""
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def px(rem: str) -> int:
    """A type-scale step in px (1rem = 16px), for Plotly font sizes."""
    assert rem.endswith("rem"), rem
    return round(float(rem[:-3]) * 16)


def theme_name(light: bool | None) -> str:
    return "light" if light else "dark"


def figure_theme(dark: bool) -> str:
    return "dark" if dark else "light"


def _axis(t: dict[str, str]) -> dict:
    return dict(gridcolor=t["chart-grid"], linecolor=t["border"], zerolinecolor=t["border"],
                tickcolor=t["border"], tickfont=dict(color=t["muted"], size=px(t["text-xs"])),
                title=dict(font=dict(color=t["muted"], size=px(t["text-sm"]))))


@lru_cache(maxsize=None)
def plotly_template(theme: str, ground: str = "surface") -> go.layout.Template:
    """The Plotly template of one theme, its background the colour of the
    ground the figure sits on (the page or a card)."""
    if ground not in GROUNDS:
        raise ValueError(f"ground must be one of {GROUNDS}")
    t = theme_tokens(theme)
    axis = _axis(t)
    scene_axis = {**axis, "backgroundcolor": t[ground], "showbackground": True}
    layout = go.Layout(
        paper_bgcolor=t[ground], plot_bgcolor=t[ground],
        font=dict(family=t["font-sans"], color=t["text"], size=px(t["text-sm"])),
        colorway=[t[f"chart-{i}"] for i in (1, 2, 3, 4)],
        xaxis=axis, yaxis=axis,
        scene=dict(xaxis=scene_axis, yaxis=scene_axis, zaxis=scene_axis),
        hoverlabel=dict(bgcolor=t["raised"], bordercolor=t["border"],
                        font=dict(color=t["text"], family=t["font-sans"])),
        legend=dict(font=dict(color=t["text"]), bgcolor=t[ground]),
        annotationdefaults=dict(font=dict(color=t["muted"])),
        colorscale=dict(sequential=scale(theme)),
    )
    data = dict(
        candlestick=[go.Candlestick(increasing=dict(line=dict(color=t["positive"]),
                                                    fillcolor=t["positive"]),
                                    decreasing=dict(line=dict(color=t["negative"]),
                                                    fillcolor=t["negative"]))],
        surface=[go.Surface(colorbar=dict(tickfont=dict(color=t["muted"]),
                                          title=dict(font=dict(color=t["text"]))))],
    )
    return go.layout.Template(layout=layout, data=data)


def scale(theme: str) -> list[list]:
    """The sequential scale of the DCF surface: light is low, dark is high."""
    t = tokens()[theme]
    return [[0.0, t["scale-low"]], [0.5, t["scale-mid"]], [1.0, t["scale-high"]]]


def diverging(theme: str) -> list[list]:
    """The diverging scale (growth against a year earlier): the decline pole,
    a neutral grey at zero and the growth pole, each a token."""
    t = tokens()[theme]
    return [[0.0, t["div-neg"]], [0.5, t["div-mid"]], [1.0, t["div-pos"]]]


def theme_switch() -> dbc.Switch:
    # The choice is remembered by APPLY_SWITCH_JS under THEME_STORAGE_KEY, not
    # by Dash persistence: Dash drops a stored value whose starting value
    # differs from the layout's, which is what a switch set from the system
    # theme on load would have.
    return dbc.Switch(id="theme-light", label="Light theme", value=DEFAULT_THEME == "light",
                      className="mb-0 small text-nowrap", labelClassName="text-body-secondary")


def index_string(page: str) -> str:
    """Dash's page template with the theme decided before the stylesheets
    load: lang and DEFAULT_THEME on <html> (what a browser without
    JavaScript keeps), and THEME_HEAD_SCRIPT first in <head>, which sets the
    saved or the system theme, so the first paint is in the right colours."""
    return page.replace("<html>", f'<html lang="en" data-bs-theme="{DEFAULT_THEME}">').replace(
        "<head>", f"<head>\n        <script>{THEME_HEAD_SCRIPT}</script>", 1)


def register(app) -> None:
    """The Bootstrap colour mode on <html>, which also picks the token block
    of tokens.css, run in the browser with no round trip: the first callback
    sets the switch to the theme the page opened in, the second applies and
    remembers a change made with it."""
    clientside_callback(SYNC_SWITCH_JS, Output("theme-light", "value"), Input("url", "pathname"),
                        State("theme-light", "value"))
    clientside_callback(APPLY_SWITCH_JS, Output("theme-light", "id"), Input("theme-light", "value"))
