"""The design system: one token file, the charts on the same values, readable
text in both themes, and no motion for users who ask for none.

The tokens are parsed here with this file's own regular expressions, not with
views/theme.py, so a parsing slip in theme.py cannot hide itself.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from equity_desk import queries
from equity_desk import surface as sf
from equity_desk import trends as tr
from equity_desk import valuation as val
from equity_desk import watchlist as wl
from equity_desk.views import theme
from equity_desk.views.common import none_figure
from equity_desk.views.company import price_figure
from equity_desk.views.dcf import surface_figure
from equity_desk.views.scenarios import tornado_figure
from equity_desk.views.trends import bridge_figure, flow_figure, margin_figure
from equity_desk.views.watchlist import sparkline

SRC = Path(__file__).resolve().parents[1] / "src" / "equity_desk"
ASSETS = SRC / "assets"
TOKENS = (ASSETS / "tokens.css").read_text(encoding="utf-8")
STYLE = (ASSETS / "style.css").read_text(encoding="utf-8")

COLOURS = ("surface", "raised", "border", "border-strong", "text", "muted", "accent",
           "on-accent", "positive", "negative", "na", "hover", "shadow", "skeleton", "focus",
           "chart-grid", "chart-1", "chart-2", "chart-3", "chart-4", "chart-band",
           "chart-plane", "chart-implied", "chart-marker", "chart-gross", "chart-operating",
           "chart-net", "chart-nim", "chart-alloc-1", "chart-alloc-2", "chart-alloc-3",
           "chart-alloc-4", "chart-alloc-5", "chart-alloc-6", "scale-low", "scale-mid", "scale-high", "scale-ink-dark",
           "scale-ink-light",
           "series-1", "series-2", "series-3", "series-4", "div-neg", "div-mid", "div-pos",
           *(f"division-{d}" for d in "bcdefghi"))
TEXT_COLOURS = ("text", "muted", "accent", "positive", "negative", "na")
SURFACES = ("surface", "raised")


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def block(css: str, selector: str) -> dict[str, str]:
    """The --ed-* declarations of the one rule with this selector."""
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", strip_comments(css))
    assert m, selector
    return {k: v.strip() for k, v in re.findall(r"--ed-([\w-]+)\s*:\s*([^;]+);", m.group(1))}


ROOT_TOKENS = block(TOKENS, ":root")
THEME_TOKENS = {t: block(TOKENS, f'[data-bs-theme="{t}"]') for t in ("dark", "light")}


# ---------------------------------------------------------------- the token file

def test_both_themes_define_the_same_colour_tokens():
    for name, toks in THEME_TOKENS.items():
        assert sorted(toks) == sorted(COLOURS), name
        for k, v in toks.items():
            assert re.fullmatch(r"#[0-9a-f]{6}([0-9a-f]{2})?", v), (name, k, v)
    for step in ("text-xs", "text-sm", "text-md", "text-base", "text-lg", "text-xl",
                 "space-1", "space-6", "radius-sm", "radius-md", "radius-lg",
                 "duration-fast", "duration", "ease", "font-sans"):
        assert step in ROOT_TOKENS, step


def test_theme_module_reads_the_same_values():
    assert theme.tokens()["dark"] == THEME_TOKENS["dark"]
    assert theme.tokens()["light"] == THEME_TOKENS["light"]
    assert theme.tokens()["root"] == ROOT_TOKENS


COLOUR_LITERAL = re.compile(
    r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\b|#[0-9a-fA-F]{3}\b|\b(?:rgba?|hsla?)\(\s*\d"
    r"|[\"'](?:gray|grey|white|black|red|green|blue|orange|purple|transparent)[\"']")


def test_the_token_file_is_the_only_place_a_colour_is_written():
    offenders = []
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".py", ".css") or path.name == "tokens.css" or "dbt" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".css":
            text = strip_comments(text)
        for m in COLOUR_LITERAL.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            offenders.append(f"{path.relative_to(SRC)}:{line}: {m.group(0)}")
    assert offenders == []


def test_the_pattern_catches_the_colours_it_should():
    # The scan above would be empty for a bad pattern too; check it on the
    # kinds of colour the old stylesheet and views wrote.
    for s in ('"#26a69a"', "background: #0f1419;", '"rgba(150,150,150,0.8)"', "rgb(17,17,17)",
              'color="gray"', "#fff;"):
        assert COLOUR_LITERAL.search(s), s
    for s in ('color="secondary"', "var(--ed-muted)", 'f"rgba({r},{g},{b},{alpha})"', "S#1"):
        assert not COLOUR_LITERAL.search(s), s


# A font size, margin, padding or gap is built from the token steps, zero,
# auto, inherit or a hairline of 1 to 3 px; anything else is a size of its own.
SPACED = re.compile(r"(?:^|;)\s*(font-size|(?:margin|padding)(?:-\w+)*|(?:row-|column-)?gap)\s*:\s*([^;}]+)")
STEP = re.compile(r"var\(--ed-(?:text|space|touch)-[\w-]+\)")


def off_the_scale(css: str) -> list[str]:
    """Every font size and spacing in the rules that is not on the tokens."""
    found = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", strip_comments(css)):
        if selector.strip().startswith("@page"):           # the printed sheet's edge
            continue
        for prop, value in SPACED.findall(body):
            rest = STEP.sub("", value.replace("!important", ""))
            rest = re.sub(r"(?<![\w.])-?[1-3]px\b|\b(?:calc|auto|inherit)\b", "", rest)
            if re.search(r"[a-z%]", rest):
                found.append(f"{selector.strip()}: {prop}: {value.strip()}")
    return found


def test_no_font_size_or_spacing_is_written_outside_the_tokens():
    # The page's stylesheet and the printed summary's.
    assert off_the_scale(STYLE) == []
    # Styles in Python: a size there is a token (a chart's through theme.px),
    # never a number.
    size = re.compile(r"[\"'](?:fontSize|(?:padding|margin)(?:Top|Right|Bottom|Left)?|gap)\"\s*:\s*\"(?!var\(--ed-)"
                      r"|\b(?:\w+_)?font_size\s*=\s*\d|font=dict\([^)]*size=\d")
    offenders = [f"{p.relative_to(SRC)}: {m.group(0)}" for p in sorted(SRC.rglob("*.py"))
                 for m in size.finditer(p.read_text(encoding="utf-8"))]
    assert offenders == []
    # Bootstrap's spacing classes 0 to 4 are 0, 0.25, 0.5, 1 and 1.5rem, the
    # tokens' own steps; its class 5 (3rem) is not one.
    big = [f"{p.name}: {m}" for p in SRC.rglob("*.py")
           for m in re.findall(r"\b[mpg][tbsexy]?-5\b", p.read_text(encoding="utf-8"))]
    assert big == []
    assert [ROOT_TOKENS[f"space-{n}"] for n in (1, 2, 4, 5)] == ["0.25rem", "0.5rem", "1rem", "1.5rem"]


def test_the_spacing_check_catches_what_it_should():
    bad = (".a { margin: 5px 0; } .b { padding-left: 0.4rem; } .c { font-size: 15px; } "
           ".d { gap: calc(var(--ed-space-2) + 7px); } .e { font-size: 90%; }")
    assert len(off_the_scale(bad)) == 5
    good = (".a { margin: 0 auto var(--ed-space-1); padding: calc(-1 * var(--ed-space-2)) 1px; } "
            ".b { font-size: var(--ed-text-sm); gap: 0; border-top-width: 9px; }")
    assert off_the_scale(good) == []


def test_every_token_used_is_defined():
    used = set(re.findall(r"var\(--ed-([\w-]+)\)", STYLE))
    for path in SRC.rglob("*.py"):
        used |= set(re.findall(r"var\(--ed-([\w-]+)\)", path.read_text(encoding="utf-8")))
    defined = set(ROOT_TOKENS) | set(COLOURS)
    assert used and sorted(used - defined) == []


# ---------------------------------------------------------------- charts on the page's colours

@pytest.mark.parametrize("name", ["dark", "light"])
def test_plotly_templates_use_the_token_values(name):
    t = THEME_TOKENS[name]
    for ground in ("surface", "raised"):
        lay = theme.plotly_template(name, ground).layout
        assert lay.paper_bgcolor == lay.plot_bgcolor == t[ground]
        assert lay.scene.xaxis.backgroundcolor == t[ground]
    tpl = theme.plotly_template(name)
    lay = tpl.layout
    assert lay.font.color == t["text"]
    assert lay.font.size == 13                    # --ed-text-sm 0.8125rem x 16 px
    assert lay.font.family == ROOT_TOKENS["font-sans"]
    assert list(lay.colorway) == [t["chart-1"], t["chart-2"], t["chart-3"], t["chart-4"]]
    assert lay.xaxis.gridcolor == lay.yaxis.gridcolor == t["chart-grid"]
    assert lay.xaxis.linecolor == t["border"]
    assert lay.xaxis.tickfont.color == t["muted"] and lay.xaxis.tickfont.size == 12
    assert lay.hoverlabel.bgcolor == t["raised"] and lay.hoverlabel.font.color == t["text"]
    assert lay.annotationdefaults.font.color == t["muted"]
    candle = tpl.data.candlestick[0]
    assert candle.increasing.line.color == t["positive"]
    assert candle.decreasing.line.color == t["negative"]
    assert [c[1] for c in lay.colorscale.sequential] == [t["scale-low"], t["scale-mid"],
                                                         t["scale-high"]]


def _colours(obj) -> set[str]:
    """Every colour string anywhere in a figure's JSON."""
    found: set[str] = set()
    if isinstance(obj, dict):
        for v in obj.values():
            found |= _colours(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            found |= _colours(v)
    elif isinstance(obj, str) and (obj.startswith("#") or obj.startswith("rgb")):
        found.add(obj)
    return found


def _allowed(name: str) -> set[str]:
    t = THEME_TOKENS[name]
    # A token colour, or a token made see-through (theme.rgba): the Bollinger fill
    # at 0.12 and the scatter's confidence band at 0.25.
    see_through = set()
    for v in t.values():
        r, g, b = (int(v[i:i + 2], 16) for i in (1, 3, 5))
        see_through |= {f"rgba({r},{g},{b},{alpha})" for alpha in (0.12, 0.25)}
    return set(t.values()) | see_through


@pytest.mark.parametrize("name", ["dark", "light"])
def test_every_colour_in_the_figures_comes_from_the_tokens(wh, name):
    dark = name == "dark"
    figs = {
        "price": price_figure(queries.price_history(wh, "AAPL"), "AAPL", dark=dark,
                              show=["sma", "bollinger", "rsi", "macd"]),
        "sparkline": sparkline(wl.quote(wh, "BTCUSDT"), name),
        "none": none_figure(dark),
    }
    inputs = val.company_inputs(wh, "AAPL")
    a = inputs.assumptions({})
    figs["surface"] = surface_figure(sf.build("rate_growth", inputs.base, a, inputs.price),
                                     inputs.price_date, dark=dark)
    figs["tornado"] = tornado_figure(val.tornado(inputs.base, a), dark=dark)
    # The Trends card: Coca-Cola has a TTM point, J&J a missing operating income.
    for ticker in ("KO", "JNJ"):
        t = tr.trends(wh, ticker)
        figs[f"revenue {ticker}"] = flow_figure(t, "revenue", dark)
        figs[f"operating income {ticker}"] = flow_figure(t, "operating_income", dark)
        figs[f"margins {ticker}"] = margin_figure(t, dark)
        figs[f"bridge {ticker}"] = bridge_figure(tr.bridge(wh, ticker, "FY2025"), dark)
    # The Compare tab: four companies, J&J with missing margins, PM with
    # returns left out.
    from equity_desk.views.compare import COMPARE_FIGURES, compare_panel
    out = compare_panel(wh, ["KO", "PM", "MRK", "JNJ"], {}, dark=dark)
    figs.update(zip(COMPARE_FIGURES, out[-len(COMPARE_FIGURES):]))
    # The Screener's scatter: one token colour per SIC division.
    from equity_desk import screener as scr
    from equity_desk.views.scatter import scatter_panel
    n = len(scr.METRICS)
    figs["scatter"] = scatter_panel(wh, None, None, [], dark, False, [None] * n, [None] * n, [])[0]
    # The Rates card: three curves, the 10-year marker and its label, and the
    # yields, spread and value with the inverted stretches shaded.
    from equity_desk.views.rates import rates_block
    _, figs["rates curve"], figs["rates history"] = rates_block(wh, inputs, {}, 1, dark=dark)
    # The rule test's two charts, with the drawdown limit reached.
    from equity_desk.rules_backtest import Settings
    from equity_desk.views.rules_backtest import rule_test_panel
    figs["rule equity"], figs["rule drawdown"] = rule_test_panel(
        wh, "KO", settings=Settings(drawdown_pct=5), dark=dark)[2:4]
    # The random rules' Sharpe ratios, the bars on both sides of the rule.
    from equity_desk.views.chance import chance_panel
    figs["chance"] = chance_panel(wh, "KO", dark=dark)[2]
    allowed = _allowed(name)
    for key, fig in figs.items():
        used = _colours(fig.to_plotly_json())
        assert used, key
        assert sorted(used - allowed) == [], key
    # The DCF surface sits in a card, the others on the page.
    t = THEME_TOKENS[name]
    assert figs["surface"].layout.template.layout.paper_bgcolor == t["raised"]
    assert figs["price"].layout.template.layout.paper_bgcolor == t["surface"]
    assert figs["none"].layout.template.layout.paper_bgcolor == t["surface"]
    assert figs["bridge KO"].layout.template.layout.paper_bgcolor == t["raised"]
    assert figs["tornado"].layout.template.layout.paper_bgcolor == t["raised"]
    assert [d.marker.color for d in figs["tornado"].data] == [t["chart-3"], t["chart-4"]]


# ---------------------------------------------------------------- contrast
#
# WCAG 2 contrast ratio. Each sRGB channel c (0-255) is scaled to c/255 and
# made linear: c/12.92 if c/255 <= 0.04045, else ((c/255 + 0.055) / 1.055)^2.4.
# Relative luminance L = 0.2126 R + 0.7152 G + 0.0722 B. The ratio of two
# colours is (L_lighter + 0.05) / (L_darker + 0.05); body text needs 4.5:1.
#
# Worked by hand: dark-theme muted text #8b9bab on the page surface #0f1419.
#   #8b9bab = (139, 155, 171) -> 0.5451, 0.6078, 0.6706
#     -> linear 0.25818, 0.32778, 0.40724
#     L = 0.2126 x 0.25818 + 0.7152 x 0.32778 + 0.0722 x 0.40724
#       = 0.05489 + 0.23443 + 0.02940 = 0.31872
#   #0f1419 = (15, 20, 25) -> 0.0588, 0.0784, 0.0980
#     -> linear 0.00478, 0.00700, 0.00972
#     L = 0.00102 + 0.00501 + 0.00070 = 0.00672
#   ratio = (0.31872 + 0.05) / (0.00672 + 0.05) = 0.36872 / 0.05672 = 6.50


def linear(c: int) -> float:
    s = c / 255
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_formula_on_the_hand_worked_pair_and_the_extremes():
    assert luminance("#8b9bab") == pytest.approx(0.31872, abs=5e-6)
    assert luminance("#0f1419") == pytest.approx(0.00672, abs=5e-6)
    assert contrast("#8b9bab", "#0f1419") == pytest.approx(6.50, abs=0.005)
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#777777") == 1.0


@pytest.mark.parametrize("name", ["dark", "light"])
def test_every_text_colour_is_readable_on_both_surfaces(name):
    t = THEME_TOKENS[name]
    pairs = [(fg, bg) for fg in TEXT_COLOURS for bg in SURFACES]
    # Text on a filled button or badge: primary button, success and failure badges.
    pairs += [("on-accent", "accent"), ("on-accent", "positive"), ("on-accent", "negative")]
    ratios = {(fg, bg): contrast(t[fg], t[bg]) for fg, bg in pairs}
    low = {p: round(r, 2) for p, r in ratios.items() if r < 4.5}
    assert low == {}
    assert len(ratios) == 15


# ---------------------------------------------------------------- keyboard focus
#
# The focus ring is a 2 px outline 2 px outside the element, so it sits on the
# page or card colour; WCAG 2.2 (1.4.11 non-text contrast, 2.4.13 focus
# appearance) asks for 3:1 against what is next to it.
#
# Worked by hand: light-theme focus #b54708 on the raised surface #f5f7f9.
#   #b54708 = (181, 71, 8) -> 0.7098, 0.2784, 0.0314
#     -> linear 0.46208, 0.06301, 0.00243 (the blue channel is under 0.04045,
#        so 0.0314 / 12.92)
#     L = 0.2126 x 0.46208 + 0.7152 x 0.06301 + 0.0722 x 0.00243
#       = 0.09824 + 0.04506 + 0.00018 = 0.14348
#   #f5f7f9 = (245, 247, 249) -> linear 0.91310, 0.93011, 0.94731
#     L = 0.19413 + 0.66521 + 0.06840 = 0.92774
#   ratio = (0.92774 + 0.05) / (0.14348 + 0.05) = 0.97774 / 0.19348 = 5.05


def test_focus_ring_contrast_on_both_surfaces():
    assert luminance("#b54708") == pytest.approx(0.14348, abs=5e-6)
    assert luminance("#f5f7f9") == pytest.approx(0.92774, abs=5e-6)
    assert THEME_TOKENS["light"]["focus"] == "#b54708"
    ratios = {(name, bg): round(contrast(t["focus"], t[bg]), 2)
              for name, t in THEME_TOKENS.items() for bg in SURFACES}
    assert min(ratios.values()) >= 3.0
    assert min(ratios, key=ratios.get) == ("light", "raised") and ratios["light", "raised"] == 5.05
    # The ring is not the accent, so a focused link or tab does not look
    # merely selected.
    for t in THEME_TOKENS.values():
        assert t["focus"] != t["accent"]


def test_every_focusable_element_shows_the_focus_token():
    rules = _rules(STYLE)
    ring = [b for s, b in rules if s.endswith(":focus-visible") and s.startswith("[data-bs-theme]")]
    assert any(re.search(r"outline:\s*2px solid var\(--ed-focus\)", b) for b in ring)
    # Bootstrap's own focus glow is switched off where the ring shows.
    assert any("box-shadow: none !important" in b for b in ring)
    # The skip link is off screen until it has focus.
    skip = dict(rules)
    assert "top: calc(-4 * var(--ed-space-6))" in skip[".skip-link"]
    assert "top: var(--ed-space-2)" in skip[".skip-link:focus"]


# ---------------------------------------------------------------- motion

def _rules(css: str) -> list[tuple[str, str]]:
    """(selector, body) of every innermost rule, with the @media wrapper kept
    in front of the selector."""
    css = strip_comments(css)
    out, i = [], 0
    for m in re.finditer(r"@media([^{]*)\{((?:[^{}]*\{[^{}]*\})*)\s*\}", css):
        out += [(f"@media{m.group(1).strip()} {s.strip()}", b)
                for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", m.group(2))]
        i = m.end()
    rest = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*\s*\}", "", css)
    rest = re.sub(r"@keyframes[^{]*\{(?:[^{}]*\{[^{}]*\})*\s*\}", "", rest)
    out += [(s.strip(), b) for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", rest)]
    return out


def test_reduced_motion_switches_off_every_transition_and_animation():
    rules = _rules(STYLE)
    moving = [(s, b) for s, b in rules if not s.startswith("@media")
              and re.search(r"(^|;|\s)(transition|animation)\s*:", b)]
    # The theme change, tab change, card hover and explain panel all move.
    selectors = " ".join(s for s, _ in moving)
    for part in (".card", ".ed-view", ".explain-panel", "body"):
        assert part in selectors, part
    for _, body in moving:                       # durations come from the tokens
        assert not re.search(r"\d+m?s\b", body), body
    reduced = [(s, b) for s, b in rules if s.startswith("@media(prefers-reduced-motion: reduce)")]
    assert reduced, "no reduced-motion rule"
    sel, body = reduced[0]
    assert {x.strip() for x in sel.split(")", 1)[1].split(",")} == {"*", "*::before", "*::after"}
    decl = {k.strip(): v.strip() for k, v in re.findall(r"([\w-]+)\s*:\s*([^;]+);", body)}
    assert decl["transition"] == "none !important"
    assert decl["animation"] == "none !important"
    # No motion hides elsewhere: none in tokens.css, and none in a media query
    # other than the reduced-motion one.
    assert not [r for r in _rules(TOKENS) if re.search(r"(transition|animation)\s*:", r[1])]
    assert not [s for s, b in rules if s.startswith("@media") and "reduced-motion" not in s
                and re.search(r"(transition|animation)\s*:", b)]


def test_motion_rule_parser_on_a_small_example():
    css = ("a { transition: color 1s; }\n@media (max-width: 10px) { b { color: x; } }\n"
           "@keyframes k { from { opacity: 0; } }\n"
           "@media (prefers-reduced-motion: reduce) { *, *::before { transition: none !important; } }")
    rules = _rules(css)
    assert ("a", " transition: color 1s; ") in rules
    assert any(s.startswith("@media(max-width: 10px) b") for s, _ in rules)
    assert any(s.startswith("@media(prefers-reduced-motion: reduce) *") for s, _ in rules)
    assert not any("from" in s for s, _ in rules)


# ---------------------------------------------------------------- responsive

def test_tables_scroll_sideways_with_a_sticky_first_column(wh):
    from equity_desk.app import create_app
    from test_app import _find
    from equity_desk.views.company import ratio_table, statement_table
    years = queries.fiscal_years(wh, "AAPL")
    for table in (statement_table(queries.statement(wh, "AAPL", "income", years), years),
                  ratio_table(queries.ratios(wh, "AAPL", years), years)):
        assert table.responsive is True and "fin-table" in table.className
    assert re.search(r"\.fin-table th:first-child,\s*\.fin-table td:first-child\s*\{[^}]*"
                     r"position:\s*sticky;\s*left:\s*0", STYLE)
    assert re.search(r"#scr-table [^{]*td:first-child\s*\{[^}]*position:\s*sticky", STYLE)
    assert _find(create_app(wh).layout, "scr-table").style_table == {"overflowX": "auto"}
    assert re.search(r"\.nav-tabs\s*\{[^}]*overflow-x:\s*auto", STYLE)


def test_lowest_contrast_is_the_one_the_docs_state():
    pairs = [(fg, bg) for fg in TEXT_COLOURS for bg in SURFACES]
    pairs += [("on-accent", "accent"), ("on-accent", "positive"), ("on-accent", "negative")]
    lowest = min((contrast(t[fg], t[bg]), name, fg, bg)
                 for name, t in THEME_TOKENS.items() for fg, bg in pairs)
    assert (round(lowest[0], 2),) + lowest[1:] == (5.03, "light", "positive", "raised")
    how = (SRC.parents[1] / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    assert "the weakest pair is 5.03:1" in how


# ---------------------------------------------------------------- the printable summary
#
# On paper the summary page takes the light theme's tokens whichever theme is
# on screen (views/summary.print_tokens_css), so the print colours are the
# light values. Every text colour summary.css sets must reach 4.5:1 on both
# grounds it can sit on, and every chart mark (an SVG fill or stroke, or a
# legend key) 3:1 on the card (WCAG 2.2, 1.4.11 non-text contrast), in print
# and in both screen themes.
#
# Worked by hand: the free cash flow bars, chart-operating #e0640f, on the
# light card #f5f7f9.
#   #e0640f = (224, 100, 15) -> 0.8784, 0.3922, 0.0588
#     -> linear 0.74540, 0.12744, 0.00478
#     L = 0.2126 x 0.74540 + 0.7152 x 0.12744 + 0.0722 x 0.00478
#       = 0.15847 + 0.09114 + 0.00034 = 0.24996
#   #f5f7f9: L = 0.92774 (worked above)
#   ratio = (0.92774 + 0.05) / (0.24996 + 0.05) = 0.97774 / 0.29996 = 3.26

SUMMARY = (SRC / "views" / "summary.css").read_text(encoding="utf-8")


def _summary_colours(pattern: str) -> set[str]:
    return set(re.findall(pattern, strip_comments(SUMMARY)))


def test_summary_print_colours_are_the_light_tokens():
    from equity_desk.views.summary import print_tokens_css
    css = print_tokens_css()
    assert css.startswith("@media print { [data-bs-theme] {")
    assert dict(re.findall(r"--ed-([\w-]+):\s*([^;]+);", css)) == THEME_TOKENS["light"]


def test_summary_text_and_marks_are_readable_in_print_and_on_screen():
    assert luminance("#e0640f") == pytest.approx(0.24996, abs=5e-6)
    assert round(contrast("#e0640f", "#f5f7f9"), 2) == 3.26
    text = _summary_colours(r"(?<![-\w])color:\s*var\(--ed-([\w-]+)\)")
    marks = (_summary_colours(r"(?:fill|stroke):\s*var\(--ed-([\w-]+)\)")
             | _summary_colours(r"\.key-[\w-]+ \{[^}]*?(?:background|border-top):[^;]*var\(--ed-([\w-]+)\)"))
    assert {"text", "muted", "na", "accent", "on-accent"} <= text
    assert {"accent", "chart-operating", "chart-1", "chart-band", "text"} <= marks
    low = {}
    for name in ("light", "dark"):          # light is also the print theme
        t = THEME_TOKENS[name]
        for fg in text - {"on-accent"}:
            for bg in SURFACES:
                if contrast(t[fg], t[bg]) < 4.5:
                    low[name, fg, bg] = round(contrast(t[fg], t[bg]), 2)
        if contrast(t["on-accent"], t["accent"]) < 4.5:      # the Print button
            low[name, "on-accent", "accent"] = round(contrast(t["on-accent"], t["accent"]), 2)
        for fg in marks - {"border-strong"}:                 # the zero line is not a mark
            if contrast(t[fg], t["raised"]) < 3.0:
                low[name, fg, "raised"] = round(contrast(t[fg], t["raised"]), 2)
    assert low == {}
    lowest = min(contrast(THEME_TOKENS["light"][fg], THEME_TOKENS["light"]["raised"])
                 for fg in marks - {"border-strong"})
    assert round(lowest, 2) == 3.17            # chart-1, the peer-multiple bars


def test_summary_css_uses_only_defined_tokens():
    used = set(re.findall(r"var\(--ed-([\w-]+)\)", SUMMARY))
    assert used and sorted(used - (set(ROOT_TOKENS) | set(COLOURS))) == []
