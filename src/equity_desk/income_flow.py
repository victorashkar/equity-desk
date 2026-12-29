"""The income statement as a flow, from revenue to net income (issue 164).

`income_flow(con, ticker, period)` builds the nodes and links of a Sankey
diagram for one fiscal year ("FY2025") or the trailing twelve months ("TTM"),
for the Trends card (views/income_flow.py draws it). Nothing here draws.

The statement is read as a chain of totals, each split into what it went to:

  an industrial or service company
    revenue          -> cost of revenue, gross profit
    gross profit     -> R&D, SG&A, other operating costs, operating income
    operating income -> interest expense, income tax, other income and
                        expense, net income
  a bank (a finance filer, SIC 60 to 67, that tags net interest income)
    net interest income + noninterest income -> revenue
    revenue          -> provision for credit losses, noninterest expense and
                        other, income before tax
    income before tax -> income tax, other, net income

Every node is a stored figure (its XBRL tag and accession in the hover)
except the 'other' node of each step, which is derived as the difference so
the flows add up, and is marked derived with its formula. A subtotal the
company does not tag (gross profit, operating income, a bank's income before
tax) is skipped: the lines on both sides of it then sit in one step. A line
that is not tagged is folded into that step's 'other' node and named in its
formula, never drawn as zero. The step from revenue to gross profit has no
'other' node when cost of revenue and gross profit are both tagged: if the two
do not add up to revenue within $1m, the flow gets that reason instead of a
chart. A step whose 'other' is negative (an other-income gain), or a line
filed negative (a tax benefit, a release of credit loss reserves), is an
inflow: a node of its own, in the positive colour, that flows into the step.

Inside a step the sources (the total coming in, then any inflow) are matched
to the uses (each cost in order, then the next total) by the north-west
corner rule: the first source fills the first use, the remainder goes to the
next use, and so on. Every link is non-negative and every node's inflows equal
its outflows; tests/test_income_flow.py checks that on every company.

A flow cannot split a loss: when gross profit, operating income, income
before tax or net income is zero or below, the reason is given instead of a
chart, as it is when revenue or net income is not tagged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import queries
from . import trends as tr

TOLERANCE = 1e6            # $1m: the lines must add up to revenue within this
ZERO = 0.5e6               # a figure that rounds to $0m is not drawn
FINANCE_SIC = tuple(str(n) for n in range(60, 68))

CONCEPTS = ("revenue", "cost_of_revenue", "gross_profit", "rnd", "sga", "operating_income",
            "interest_expense", "pretax_income", "income_tax", "net_income",
            "net_interest_income", "provision_for_credit_losses")
LABELS = {"revenue": "Revenue", "cost_of_revenue": "Cost of revenue",
          "gross_profit": "Gross profit", "rnd": "R&D", "sga": "SG&A",
          "operating_income": "Operating income", "interest_expense": "Interest expense",
          "pretax_income": "Income before tax", "income_tax": "Income tax",
          "net_income": "Net income", "net_interest_income": "Net interest income",
          "provision_for_credit_losses": "Provision for credit losses"}
# The label of a line filed negative, drawn as an inflow.
INFLOW_LABELS = {"income_tax": "Income tax benefit", "interest_expense": "Interest expense (filed negative)",
                 "provision_for_credit_losses": "Credit loss reserve release",
                 "rnd": "R&D (filed negative)", "sga": "SG&A (filed negative)",
                 "cost_of_revenue": "Cost of revenue (filed negative)"}

# The chain of totals and the tagged lines that sit after each one.
CHAIN = (("revenue", ("cost_of_revenue",)), ("gross_profit", ("rnd", "sga")),
         ("operating_income", ("interest_expense", "income_tax")), ("net_income", ()))
BANK_CHAIN = (("revenue", ("provision_for_credit_losses",)), ("pretax_income", ("income_tax",)),
              ("net_income", ()))
# The 'other' node of a step from one total to the next: its name as a cost
# and as an inflow, and what it holds.
OTHER = {
    ("gross_profit", "operating_income"): ("Other operating costs", "Other operating income",
                                           "operating costs and income the tagged lines leave"),
    ("revenue", "operating_income"): ("Other operating costs", "Other operating income",
                                      "operating costs and income the tagged lines leave"),
    ("operating_income", "net_income"): ("Other expense, net", "Other income, net",
                                         "non-operating income and expense, equity-method "
                                         "income, noncontrolling interests and discontinued "
                                         "operations"),
    ("gross_profit", "net_income"): ("Other costs, net", "Other income, net",
                                     "every cost and income the tagged lines leave "
                                     "(operating income is not tagged)"),
    ("revenue", "net_income"): ("Other costs, net", "Other income, net",
                                "every cost and income the tagged lines leave"),
    ("revenue", "gross_profit"): ("Cost of revenue", "Negative cost of revenue",
                                  "the cost of revenue, as the difference"),
    ("revenue", "pretax_income"): ("Noninterest expense and other", "Other income",
                                   "noninterest expense and every other line between revenue "
                                   "and income before tax"),
    ("pretax_income", "net_income"): ("Other, net", "Other income, net",
                                      "noncontrolling interests, discontinued operations and "
                                      "anything else between income before tax and net income"),
}
BANK_NONINTEREST = "Noninterest income"


@dataclass(frozen=True)
class Node:
    """One box of the diagram. `value` is the size drawn (positive); `signed`
    is the figure as filed or derived (a tax benefit is negative)."""
    key: str
    label: str
    value: float
    signed: float
    role: str              # "total", "income" (a bank's revenue part), "cost" or "inflow"
    column: int
    point: tr.Point        # tag, accession, or the formula when derived
    parts: tuple = ()      # derived: (concept, sign) pairs of the formula, for the trace

    @property
    def derived(self) -> bool:
        return self.point.derived


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    value: float


@dataclass
class Flow:
    ticker: str
    period: str
    bank: bool
    nodes: list[Node] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    reason: str = ""                  # why there is no chart, when there is none
    notes: list[str] = field(default_factory=list)   # lines folded, skipped or drawn as inflows

    @property
    def drawn(self) -> bool:
        return not self.reason and bool(self.links)

    def node(self, key: str) -> Node:
        return next(n for n in self.nodes if n.key == key)

    def inflow(self, key: str) -> float:
        return sum(lk.value for lk in self.links if lk.target == key)

    def outflow(self, key: str) -> float:
        return sum(lk.value for lk in self.links if lk.source == key)

    def imbalance(self) -> float:
        """The largest gap between a node's inflows and outflows (a node at
        either end of the diagram: between its links and its own value)."""
        worst = 0.0
        for n in self.nodes:
            i, o = self.inflow(n.key), self.outflow(n.key)
            gaps = [abs(i - o)] if i and o else [abs((i or o) - n.value)]
            worst = max(worst, *gaps)
        return worst


def _money(v: float) -> str:
    return queries.fmt(v, "usd")


# ---------------------------------------------------------------- reading the figures

def is_bank(con, ticker: str) -> bool:
    """A finance filer (SIC 60 to 67) that tags net interest income in any
    stored fiscal year: its revenue is drawn as net interest income plus
    noninterest income."""
    sic = con.execute("SELECT sic FROM raw.companies WHERE ticker=?", [ticker]).fetchone()
    if not sic or not (sic[0] or "").startswith(FINANCE_SIC):
        return False
    return con.execute("SELECT count(*) FROM staging.fundamentals WHERE ticker=? AND "
                       "concept='net_interest_income' AND value IS NOT NULL",
                       [ticker]).fetchone()[0] > 0


def points(con, ticker: str, period: str) -> dict[str, tr.Point]:
    """Each concept of the flow for the period as a trends.Point (value,
    tag, accession; 'not available' with the reason when not tagged)."""
    if period == "TTM":
        tt = tr._ttm(con, ticker)
        if tt is None:
            raise ValueError(f"no TTM stored for {ticker}")
        return {c: tr._ttm_point(c, tt, LABELS[c]) for c in CONCEPTS}
    year = int(period.removeprefix("FY"))
    rows = con.execute(
        "SELECT concept, value, tag, accession, derived FROM staging.fundamentals "
        "WHERE ticker=? AND fiscal_year=? AND concept IN (SELECT unnest(?))",
        [ticker, year, list(CONCEPTS)]).fetchall()
    got = {c: (v, t, a, bool(d)) for c, v, t, a, d in rows if v is not None}
    return {c: tr._fact_point(c, period, got.get(c), LABELS[c]) for c in CONCEPTS}


def income_flow(con, ticker: str, period: str) -> Flow:
    """The flow of one company for one period, from the warehouse."""
    return build(ticker, period, points(con, ticker, period), is_bank(con, ticker))


# ---------------------------------------------------------------- building the flow

def build(ticker: str, period: str, pts: dict[str, tr.Point], bank: bool) -> Flow:
    """The flow from the period's points: the steps of the chain, each split
    by the north-west corner rule, or the reason there is no chart."""
    flow = Flow(ticker, period, bank)
    chain = BANK_CHAIN if bank else CHAIN
    for key in ("revenue", "net_income"):
        if pts[key].value is None:
            flow.reason = (f"{LABELS[key]} is not tagged for {period} ({pts[key].note}), so there "
                           "is no flow to draw.")
            return flow
    # The totals the company tags, in chain order, with the lines after each.
    totals: list[tuple[str, list[str]]] = []
    for key, lines in chain:
        if pts[key].value is None:
            totals[-1][1].extend(lines)
            flow.notes.append(f"{LABELS[key]} is not tagged, so the lines on both sides of it "
                              "are one step.")
            continue
        totals.append((key, list(lines)))
    for key, _ in totals[1:]:
        v = pts[key].value
        if v <= 0:
            what = "a loss of " + _money(-v) if v < 0 else "zero"
            flow.reason = (f"{LABELS[key]} is {what} in {period}: a flow splits each total into "
                           "what it went to, and a loss leaves nothing to split, so the flow is "
                           "not drawn. The statements table lists every line.")
            return flow
    col = 0
    if bank:
        col = _bank_revenue(flow, pts)
    flow.nodes.append(_node(pts["revenue"], "total", col))
    for (a, lines), (b, _) in zip(totals, totals[1:]):
        reason = _step(flow, pts, a, b, lines, col)
        if reason:
            flow.nodes, flow.links, flow.reason = [], [], reason
            return flow
        col += 1
    return flow


def _node(p: tr.Point, role: str, column: int, label: str | None = None) -> Node:
    return Node(p.key, label or p.label, abs(p.value), p.value, role, column, p)


def _derived(key: str, label: str, period: str, value: float, parts: list[tuple[tr.Point, int]],
             formula: str, folded: list[tr.Point]) -> tr.Point:
    used = [p for p, _ in parts if p.value is not None]
    note = formula + (f"; includes {', '.join(p.label for p in folded)} (not tagged)"
                      if folded else "")
    return tr._combine(key, label, period, value, used, note)


def _bank_revenue(flow: Flow, pts: dict[str, tr.Point]) -> int:
    """Net interest income and noninterest income (revenue - net interest
    income, derived) into revenue. Returns revenue's column."""
    nii, rev = pts["net_interest_income"], pts["revenue"]
    if nii.value is None:
        flow.notes.append(f"Net interest income is not tagged for {flow.period} ({nii.note}), "
                          "so revenue is drawn without its split.")
        return 0
    rest = rev.value - nii.value
    formula = (f"revenue - net interest income = {_money(rev.value)} - {_money(nii.value)}")
    other = _derived("noninterest_income", BANK_NONINTEREST, flow.period, rest,
                     [(rev, 1), (nii, -1)], formula, [])
    sources, uses = [], [("revenue", rev.value)]
    flow.nodes.append(_node(nii, "income", 0))
    if nii.value > 0:
        sources.append(("net_interest_income", nii.value))
    else:
        uses.append(("net_interest_income", -nii.value))
    if abs(rest) >= ZERO:
        flow.nodes.append(Node("noninterest_income", BANK_NONINTEREST, abs(rest), rest,
                               "income", 0, other,
                               (("revenue", 1), ("net_interest_income", -1))))
        (sources if rest > 0 else uses).append(("noninterest_income", abs(rest)))
    flow.links.extend(northwest(sources, uses))
    return 1


def _step(flow: Flow, pts: dict[str, tr.Point], a: str, b: str, lines: list[str],
          col: int) -> str:
    """One step from total `a` to total `b`: the tagged lines, the derived
    'other' and the next total, linked. Returns a reason when the step from
    revenue to gross profit does not add up within $1m."""
    pa, pb = pts[a], pts[b]
    tagged = [pts[k] for k in lines if pts[k].value is not None]
    folded = [pts[k] for k in lines if pts[k].value is None]
    rest = pa.value - sum(p.value for p in tagged) - pb.value
    sources: list[tuple[str, float]] = [(a, pa.value)]
    uses: list[tuple[str, float]] = []
    for p in tagged:
        if abs(p.value) < ZERO:
            flow.notes.append(f"{p.label} is {_money(p.value)} as filed, too small to draw.")
            continue
        if p.value > 0:
            flow.nodes.append(_node(p, "cost", col + 1))
            uses.append((p.key, p.value))
        else:
            flow.nodes.append(_node(p, "inflow", col, INFLOW_LABELS.get(p.key, p.label)))
            sources.append((p.key, -p.value))
            flow.notes.append(f"{p.label} is filed as {_money(p.value)}, so it is drawn as an "
                              "inflow.")
    for p in folded:
        flow.notes.append(f"{p.label} is not tagged ({p.note}), so it is folded into the 'other' "
                          f"node between {pa.label.lower()} and {pb.label.lower()}.")
    if (a, b) == ("revenue", "gross_profit") and tagged:
        if abs(rest) > TOLERANCE:
            return (f"The lines do not add up: cost of revenue {_money(pts['cost_of_revenue'].value)}"
                    f" plus gross profit {_money(pb.value)} is "
                    f"{_money(pts['cost_of_revenue'].value + pb.value)}, against revenue "
                    f"{_money(pa.value)} as tagged, more than $1m apart, so the flow is not drawn.")
        rest = 0.0
    if abs(rest) >= ZERO:
        cost_name, gain_name, holds = OTHER[(a, b)]
        name = cost_name if rest > 0 else gain_name
        formula = (f"{pa.label} - " + "".join(f"{p.label} - " for p in tagged) + pb.label
                   + f" = {_money(pa.value)} - " + "".join(f"{_money(p.value)} - " for p in tagged)
                   + _money(pb.value) + f": {holds}")
        key = f"other_{a}_{b}"
        point = _derived(key, name, flow.period, rest,
                         [(pa, 1)] + [(p, -1) for p in tagged] + [(pb, -1)], formula, folded)
        parts = ((a, 1),) + tuple((p.key, -1) for p in tagged) + ((b, -1),)
        if rest > 0:
            flow.nodes.append(Node(key, name, rest, rest, "cost", col + 1, point, parts))
            uses.append((key, rest))
        else:
            flow.nodes.append(Node(key, name, -rest, rest, "inflow", col, point, parts))
            sources.append((key, -rest))
    flow.nodes.append(_node(pb, "total", col + 1))
    uses.append((b, pb.value))
    flow.links.extend(northwest(sources, uses))
    return ""


def northwest(sources: list[tuple[str, float]], uses: list[tuple[str, float]]) -> list[Link]:
    """Match sources to uses in order (the north-west corner rule): each link
    takes as much as both its source has left and its use still needs. The
    two sides add up within $1m (by construction); what is left over below
    $0.5m is not drawn."""
    links: list[Link] = []
    left = [v for _, v in sources]
    i = 0
    for target, need in uses:
        while need >= ZERO and i < len(sources):
            take = min(left[i], need)
            if take >= ZERO:
                links.append(Link(sources[i][0], target, take))
            left[i] -= take
            need -= take
            if left[i] < ZERO:
                i += 1
    return links
