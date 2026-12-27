"""The dark and light theme, read from the page's design tokens.

assets/tokens.css is the only place a colour is written. The browser reads it
as CSS custom properties; this module parses the same file and builds one
Plotly template per theme from it, so the price chart, the sparklines, the DCF
surface and the empty figures use the page's surface, text, border and accent
colours instead of Plotly's own plotly_dark and plotly_white.

One switch sets both halves: the data-bs-theme attribute on <html> (set in the
browser by a clientside callback, which picks the CSS block) and the template
of every figure (set on the server from the same switch).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import dash_bootstrap_components as dbc
import plotly.graph_objects as go

TOKENS_CSS = Path(__file__).resolve().parents[1] / "assets" / "tokens.css"
THEME_NAMES = ("dark", "light")
DEFAULT_THEME = "dark"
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
    # persistence_type="local" keeps the choice in the browser's localStorage,
    # so the app opens in the theme the user picked last time.
    return dbc.Switch(id="theme-light", label="Light theme", value=DEFAULT_THEME == "light",
                      persistence=True, persistence_type="local",
                      className="mb-0 small text-nowrap", labelClassName="text-body-secondary")
