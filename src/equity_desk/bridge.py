"""The bridge from enterprise value to equity value, used by the DCF
(valuation.py), the peer multiples (multiples.py) and, as the same formula in
SQL, the valuation snapshot mart (mart.valuation_snapshot).

Enterprise value is what the whole business is worth to everyone who funds
it. The common shareholders own what is left after every other claim is paid,
plus the cash and near-cash the business does not need to operate:

    equity value = enterprise value
                   - debt (long-term + short-term)
                   - operating lease liabilities   (only where the lease rule says so)
                   - preferred stock
                   - noncontrolling interests (redeemable ones too)
                   + cash and equivalents
                   + short-term investments

The lease rule. Under US GAAP (ASC 842) the whole cost of an operating lease
is an operating expense, so operating income (EBIT), EBITDA as this project
derives it (operating income + depreciation and amortisation) and free cash
flow are all already after the rent. Deducting the lease liability as well
would count the leases twice. So:

  * the DCF and EV/Revenue and EV/EBIT leave the lease liability out of the
    bridge; the DCF card still shows it, marked as not deducted;
  * EV/EBITDA is lease-adjusted for a company that tags both its operating
    lease liability and its operating lease cost: the lease liability is
    added to enterprise value and the lease cost to EBITDA (EBITDA before
    rent), so both sides of the multiple include the leases. A company that
    tags only one of the two keeps the plain EV/EBITDA, with no lease line.

Debt and cash are required: without them there is no bridge and the
valuation says why. The other lines are counted only where the latest 10-K
tags them; an untagged line is shown as 'not available' and nothing is
deducted for it (most companies issue no preferred stock and tag none), which
the card states next to the line. Nothing is estimated.
"""

from __future__ import annotations

from dataclasses import dataclass

NOT_AVAILABLE = "not available"


@dataclass(frozen=True)
class Spec:
    key: str             # concept key in the warehouse, or "debt"
    label: str
    sign: int            # -1: a claim deducted, +1: an asset added
    required: bool = False
    lease: bool = False  # counted only in the lease-adjusted EV/EBITDA


LINES: tuple[Spec, ...] = (
    Spec("debt", "Debt (long-term + short-term)", -1, required=True),
    Spec("operating_lease_liability", "Operating lease liabilities", -1, lease=True),
    Spec("preferred_stock", "Preferred stock", -1),
    Spec("noncontrolling_interests", "Noncontrolling interests", -1),
    Spec("redeemable_noncontrolling_interests", "Redeemable noncontrolling interests", -1),
    Spec("cash", "Cash and equivalents", +1, required=True),
    Spec("short_term_investments", "Short-term investments", +1),
)
LINES_BY_KEY = {s.key: s for s in LINES}
# The concepts each line reads; debt is long-term plus short-term debt.
CONCEPTS = {"debt": ("long_term_debt", "short_term_debt")}
OPTIONAL = tuple(s.key for s in LINES if not s.required and not s.lease)


def line_value(values: dict, key: str) -> float | None:
    """One line's amount from a row of concept values, or None if not tagged."""
    parts = CONCEPTS.get(key, (key,))
    got = [values.get(p) for p in parts]
    return None if any(g is None for g in got) else sum(got)


def claims(values: dict, leases: bool = False) -> float | None:
    """Enterprise value - equity value: debt + preferred + noncontrolling
    interests (+ lease liabilities when `leases`) - cash - short-term
    investments. None when debt or cash is not tagged; any other untagged
    line counts as nothing."""
    total = 0.0
    for s in LINES:
        if s.lease and not leases:
            continue
        v = line_value(values, s.key)
        if v is None:
            if s.required:
                return None
            continue
        total -= s.sign * v
    return total


def equity_value(enterprise_value: float, values: dict, leases: bool = False) -> float | None:
    c = claims(values, leases)
    return None if c is None else enterprise_value - c


def lease_adjusted(values: dict) -> bool:
    """The lease rule: EV/EBITDA counts the leases only when both the operating
    lease liability and the operating lease cost are tagged."""
    return values.get("operating_lease_liability") is not None and \
        values.get("operating_lease_cost") is not None


# ---------------------------------------------------------------- the lines as shown, with sources

@dataclass(frozen=True)
class Line:
    key: str
    label: str
    sign: int
    value: float | None
    source: str              # the tag, or the formula of a derived or summed line
    accession: str | None    # None for a line not tagged; "a, b" when two filings
    counted: bool            # False: shown but not in this bridge
    note: str = ""

    @property
    def signed(self) -> float:
        return self.sign * self.value if self.counted and self.value is not None else 0.0


_SOURCE_SQL = """
SELECT concept, value, tag, accession, derived FROM staging.fundamentals
WHERE ticker = ? AND fiscal_year = ? AND concept IN (SELECT unnest(?))
"""


def facts_for(con, ticker: str, fiscal_year: int) -> dict[str, tuple[float, str, str, bool]]:
    """{concept: (value, tag or formula, accession, derived)} of the bridge
    concepts in one fiscal year, from staging.fundamentals."""
    keys = [c for s in LINES for c in CONCEPTS.get(s.key, (s.key,))] + ["operating_lease_cost"]
    return {c: (v, t, a, d) for c, v, t, a, d in
            con.execute(_SOURCE_SQL, [ticker, fiscal_year, keys]).fetchall()}


def lines(facts: dict[str, tuple], leases: bool = False) -> list[Line]:
    """Every bridge line with its value, tag and accession, or 'not available'.
    `facts` is facts_for(); `leases` says whether this bridge counts leases."""
    out = []
    for s in LINES:
        parts = CONCEPTS.get(s.key, (s.key,))
        got = [facts.get(p) for p in parts]
        if any(g is None for g in got):
            gone = [p.replace("_", " ") for p, g in zip(parts, got) if g is None]
            note = (f"{NOT_AVAILABLE}: {' and '.join(gone)} not tagged in the latest 10-K"
                    + ("; the valuation needs it" if s.required else "; nothing deducted"
                       if s.sign < 0 else "; nothing added"))
            out.append(Line(s.key, s.label, s.sign, None, "", None, False, note))
            continue
        value = sum(g[0] for g in got)
        source = " + ".join(g[1] for g in got)        # a derived fact's tag is "derived: <formula>"
        accession = ", ".join(dict.fromkeys(g[2] for g in got))
        counted, note = True, ""
        if s.lease and not leases:
            counted = False
            note = ("shown, not deducted: operating income and free cash flow are already "
                    "after the lease cost (US GAAP, ASC 842)")
        out.append(Line(s.key, s.label, s.sign, value, source, accession, counted, note))
    return out
