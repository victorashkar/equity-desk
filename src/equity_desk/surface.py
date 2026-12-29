"""DCF value surfaces for the 3D view in the DCF card, and the combinations the
market price implies.

Two surfaces, each the value per share over a mesh of two inputs while the
other assumptions stay where the sliders put them:

1. WACC by terminal growth. This is the sensitivity grid of valuation.py on
   a finer mesh: every 0.25 point from 2 points below to 2 points above the
   WACC the sliders give, and from 1.5 points below to
   1.5 points above the base terminal growth. The grid's 25 cells (steps of
   0.5 and 1 point) are points of this mesh, and the surface is computed by
   the same function, so its values there are the grid's values.
2. Revenue growth by operating margin: every point from 10 points below to
   10 points above the base growth and margin, kept inside the slider ranges.

The price is drawn as a flat plane at the latest close. Where the surface
crosses the plane lie the assumption pairs at which the DCF equals the price.
Both crossings have a closed form:

* For each WACC r, only the terminal value depends on terminal growth, so
  the growth the price implies is the backtest's g*:
      TV* = (price x shares + debt - cash - PV of years 1-5) x (1 + r)^5
      g*  = (TV* x r - C) / (TV* + C - W)
  with C = NOPAT_5 x (1 - reinvestment) and W = working capital share x
  revenue_5 (backtest.py); under the RONIC rule g* = (TV* x r - P) / (TV* + Q)
  with P = NOPAT_6 and Q = -NOPAT_6 / RONIC. A row whose WACC equals RONIC
  has no g*: there terminal growth does not move the value. With the fade on,
  years 6-10 are held as the sliders fade them.
* For each revenue growth, every free cash flow is revenue x margin x
  (1 - tax) x (1 - reinvestment) less the working capital, which does not
  depend on the margin. So enterprise value is a straight line in the margin:
  EV(m) = EV_0 + m x (EV_1 - EV_0), with EV_0 and EV_1 the enterprise value at
  a 0% and a 100% margin, and the margin the price implies is
      m* = (price x shares + debt - cash - EV_0) / (EV_1 - EV_0)
  which is (price x shares + debt - cash) / EV_1 when the working capital
  share is 0.

A pair with no solution (the price below the value of the first five years,
or a free cash flow that is not positive) gives None. Nothing here is a fair
value: it shows what the price needs, given the other four assumptions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import valuation as val
from .backtest import implied_terminal_growth

MESH_STEP = 0.0025
RATE_OFFSETS = tuple(round(i * MESH_STEP, 4) for i in range(-8, 9))       # -2 to +2 points
TERMINAL_OFFSETS = tuple(round(i * MESH_STEP, 4) for i in range(-6, 7))   # -1.5 to +1.5 points
DRIVER_OFFSETS = tuple(round(i * 0.01, 2) for i in range(-10, 11))        # -10 to +10 points

VIEWS = {
    "rate_growth": ("WACC", "Terminal growth"),
    "growth_margin": ("Revenue growth", "Operating margin"),
}


@dataclass(frozen=True)
class Surface:
    view: str
    x_label: str
    y_label: str
    xs: list[float]                     # first assumption (rows of values)
    ys: list[float]                     # second assumption (columns of values)
    values: list[list[float | None]]    # values[i][j] at xs[i], ys[j]; None where not defined
    base_x: float
    base_y: float
    base_value: float
    price: float | None
    implied: list[float | None]         # per xs[i]: the y at which the value equals the price

    def cells(self) -> list[float]:
        return [v for row in self.values for v in row if v is not None]

    @property
    def share_above_price(self) -> float | None:
        """Share of the defined mesh points worth at least the price."""
        cells = self.cells()
        if self.price is None or not cells:
            return None
        return sum(v >= self.price for v in cells) / len(cells)


def _axis(centre: float, offsets, spec: val.Spec | None = None) -> list[float]:
    """centre + each offset, kept inside the slider range when a spec is given.
    Rounded to 1e-10 so that mesh points equal the grid's points exactly."""
    pts = [round(centre + o, 10) for o in offsets]
    if spec is not None:
        pts = [p for p in pts if spec.low - 1e-12 <= p <= spec.high + 1e-12]
    return pts


def _equity_needed(base: val.Base, price: float) -> float:
    """Enterprise value the price implies: price x shares + the bridge's net
    claims (debt + preferred + noncontrolling interests - cash - short-term
    investments)."""
    return price * base.shares + base.net_claims


def implied_margin(base: val.Base, a: val.Assumptions, price: float) -> float | None:
    """Operating margin at which the value per share equals `price`, the other
    assumptions held (closed form, see the module docstring)."""
    if a.discount_rate <= a.terminal_growth:
        return None
    ev_at_zero = val.dcf(base, replace(a, operating_margin=0.0)).enterprise_value
    ev_at_one = val.dcf(base, replace(a, operating_margin=1.0)).enterprise_value
    if ev_at_one - ev_at_zero <= 0:
        return None
    return (_equity_needed(base, price) - ev_at_zero) / (ev_at_one - ev_at_zero)


def rate_growth(base: val.Base, a: val.Assumptions, price: float | None = None) -> Surface:
    """Value per share over WACC (rows) and terminal growth (columns)."""
    grid = val.sensitivity(base, a, rate_steps=RATE_OFFSETS, growth_steps=TERMINAL_OFFSETS)
    # The grid's own rates and growths: RATE_OFFSETS and TERMINAL_OFFSETS hold
    # the grid's steps as the same floats, so its 25 cells are mesh points exactly.
    rates = list(grid.rates)
    implied = []
    for r in rates:
        g = None
        if price is not None and r > 0:
            # FCF_5 and the PV of years 1-5 do not depend on terminal growth, so
            # any growth below r gives the same inputs to the closed form.
            res = val.dcf(base, a, discount_rate=r, terminal_growth=min(0.0, r - 0.01),
                          fade_growth=a.terminal_growth)
            g = implied_terminal_growth(res, base, price)
            if g is not None and g >= r:
                g = None
        implied.append(g)
    return Surface("rate_growth", *VIEWS["rate_growth"], rates,
                   list(grid.growths), grid.values,
                   a.discount_rate, a.terminal_growth, grid.centre, price, implied)


def growth_margin(base: val.Base, a: val.Assumptions, price: float | None = None) -> Surface:
    """Value per share over revenue growth (rows) and operating margin (columns)."""
    gs = _axis(a.revenue_growth, DRIVER_OFFSETS, val.SPECS_BY_KEY["revenue_growth"])
    ms = _axis(a.operating_margin, DRIVER_OFFSETS, val.SPECS_BY_KEY["operating_margin"])
    if a.discount_rate <= a.terminal_growth:
        values = [[None] * len(ms) for _ in gs]
        return Surface("growth_margin", *VIEWS["growth_margin"], gs, ms, values,
                       a.revenue_growth, a.operating_margin, float("nan"), price, [None] * len(gs))
    values = [[val.dcf(base, replace(a, revenue_growth=g, operating_margin=m)).per_share
               for m in ms] for g in gs]
    implied = [implied_margin(base, replace(a, revenue_growth=g), price) if price is not None
               else None for g in gs]
    return Surface("growth_margin", *VIEWS["growth_margin"], gs, ms, values,
                   a.revenue_growth, a.operating_margin, val.dcf(base, a).per_share, price, implied)


def build(view: str, base: val.Base, a: val.Assumptions, price: float | None = None) -> Surface:
    if view == "rate_growth":
        return rate_growth(base, a, price)
    if view == "growth_margin":
        return growth_margin(base, a, price)
    raise ValueError(f"unknown view {view!r}; expected one of {sorted(VIEWS)}")
