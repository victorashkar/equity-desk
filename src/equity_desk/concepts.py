"""The concept dictionary: which us-gaap XBRL tags feed each financial concept.

Companies report the same idea under different tags (Apple used SalesRevenueNet
until 2018, then RevenueFromContractWithCustomerExcludingAssessedTax). Each
concept lists its candidate tags in priority order. For every fiscal year the
first tag that has a value for that year wins, and the chosen tag is kept so the
app can show it as the source.

A few concepts also have a derivation: an accounting identity or a sum of
reported lines that is used only when the company does not tag the concept
itself (for example total liabilities = total liabilities and equity - total
equity). A derived figure is marked as derived and its source shows the formula
and tags used. If the inputs are not all reported, the concept stays missing.
It is never estimated or filled with zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

# value(tag) -> that tag's chosen value for the year, or None if not tagged
Lookup = Callable[[str], "float | None"]


@dataclass(frozen=True)
class Derivation:
    """A rule that computes a concept from other reported tags.

    `compute` returns (value, tags used, formula text) or None when an input
    that the rule needs is not reported."""
    inputs: tuple[str, ...]     # every tag the rule may read (the fetch keeps these)
    rule: str                   # plain-English statement of the rule
    compute: Callable[[Lookup], "tuple[float, tuple[str, ...], str] | None"]


def _first(v: Lookup, tags: tuple[str, ...]) -> tuple[str, float] | tuple[None, None]:
    for tag in tags:
        if v(tag) is not None:
            return tag, v(tag)
    return None, None


TOTAL_EQUITY_WITH_NCI = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
# Redeemable ("temporary" or "mezzanine") equity sits between liabilities and
# equity on the balance sheet. It is neither, so it is taken out as well.
TEMPORARY_EQUITY = ("TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
                    "RedeemableNoncontrollingInterestEquityCarryingAmount",
                    "TemporaryEquityCarryingAmountAttributableToParent")


def _total_liabilities(v: Lookup):
    """Balance sheet identity: liabilities = (liabilities + equity) - equity - temporary equity."""
    total = v("LiabilitiesAndStockholdersEquity")
    if total is None:
        return None
    if v(TOTAL_EQUITY_WITH_NCI) is not None:
        equity_tags = (TOTAL_EQUITY_WITH_NCI,)
    elif v("StockholdersEquity") is not None:
        # No total-equity tag: parent equity plus noncontrolling interests if any are reported.
        equity_tags = ("StockholdersEquity",) + (("MinorityInterest",) if v("MinorityInterest") is not None else ())
    else:
        return None
    temp_tag, _ = _first(v, TEMPORARY_EQUITY)
    minus = equity_tags + ((temp_tag,) if temp_tag else ())
    value = total - sum(v(t) for t in minus)
    return value, ("LiabilitiesAndStockholdersEquity",) + minus, \
        "LiabilitiesAndStockholdersEquity - " + " - ".join(minus)


def _sga(v: Lookup):
    """Companies that report selling and marketing and G&A as two lines."""
    sm, ga = v("SellingAndMarketingExpense"), v("GeneralAndAdministrativeExpense")
    if sm is None or ga is None:
        return None
    return sm + ga, ("SellingAndMarketingExpense", "GeneralAndAdministrativeExpense"), \
        "SellingAndMarketingExpense + GeneralAndAdministrativeExpense"


CURRENT_LTD = ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent")
# ShortTermBorrowings normally includes commercial paper. Only when it is not
# tagged are its parts used: commercial paper plus other short-term borrowings
# (Coca-Cola's "Loans and notes payable" line is exactly these two).
SHORT_BORROWINGS_PARTS = ("CommercialPaper", "OtherShortTermBorrowings")


def _short_term_debt(v: Lookup):
    """Current debt = current part of long-term debt + short-term borrowings."""
    parts = [t for t in (_first(v, CURRENT_LTD)[0],) if t]
    if v("ShortTermBorrowings") is not None:
        parts.append("ShortTermBorrowings")
    else:
        parts += [t for t in SHORT_BORROWINGS_PARTS if v(t) is not None]
    if not parts:
        return None
    return sum(v(t) for t in parts), tuple(parts), " + ".join(parts)


@dataclass(frozen=True)
class Concept:
    key: str
    label: str
    statement: str      # income, balance, cashflow, per_share
    kind: str           # "duration" (flow over the year) or "instant" (balance at year end)
    unit: str           # XBRL unit: USD, shares, USD/shares
    tags: tuple[str, ...]
    explain: str        # one plain-English line shown next to the figure
    derivation: Derivation | None = field(default=None, compare=False)


CONCEPTS: tuple[Concept, ...] = (
    # Income statement
    Concept("revenue", "Revenue", "income", "duration", "USD",
            ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
             "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
             "SalesRevenueGoodsNet"),
            "Money the company earned from selling its products and services in the year."),
    Concept("cost_of_revenue", "Cost of revenue", "income", "duration", "USD",
            ("CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold",
             "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"),
            "Direct cost of making or buying what was sold."),
    Concept("gross_profit", "Gross profit", "income", "duration", "USD",
            ("GrossProfit",),
            "Revenue minus cost of revenue: what is left to pay for everything else."),
    Concept("rnd", "Research and development", "income", "duration", "USD",
            ("ResearchAndDevelopmentExpense",
             "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
            "Spending on new products and technology, expensed as incurred."),
    Concept("sga", "Selling, general and administrative", "income", "duration", "USD",
            ("SellingGeneralAndAdministrativeExpense",),
            "Overheads: sales, marketing, head office and administration.",
            Derivation(("SellingAndMarketingExpense", "GeneralAndAdministrativeExpense"),
                       "selling and marketing plus general and administrative, when both are "
                       "reported and SG&A is not", _sga)),
    Concept("operating_income", "Operating income", "income", "duration", "USD",
            ("OperatingIncomeLoss",),
            "Profit from the core business before interest and taxes."),
    Concept("interest_expense", "Interest expense", "income", "duration", "USD",
            ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
             "InterestAndDebtExpense"),
            "Cost of the company's borrowings in the year."),
    Concept("pretax_income", "Income before tax", "income", "duration", "USD",
            ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
             "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
             "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"),
            "Profit after all operating and financing items but before income tax."),
    Concept("income_tax", "Income tax expense", "income", "duration", "USD",
            ("IncomeTaxExpenseBenefit",),
            "Tax charged on the year's profit (current plus deferred)."),
    Concept("net_income", "Net income", "income", "duration", "USD",
            ("NetIncomeLoss", "ProfitLoss"),
            "Bottom-line profit attributable to shareholders after all costs and taxes."),
    Concept("depreciation", "Depreciation and amortization", "cashflow", "duration", "USD",
            ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
             "DepreciationAndAmortization", "DepreciationAmortizationAndOther"),
            "Non-cash charge that spreads the cost of long-lived assets over their life."),
    # Per share
    Concept("eps_diluted", "Diluted EPS", "per_share", "duration", "USD/shares",
            ("EarningsPerShareDiluted",),
            "Net income divided by the average share count including options and convertibles."),
    Concept("shares_diluted", "Diluted weighted shares", "per_share", "duration", "shares",
            ("WeightedAverageNumberOfDilutedSharesOutstanding",),
            "Average number of shares in the year, counting options that would be exercised."),
    # Cash flow statement
    Concept("operating_cash_flow", "Operating cash flow", "cashflow", "duration", "USD",
            ("NetCashProvidedByUsedInOperatingActivities",
             "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
            "Cash generated by day-to-day operations after paying suppliers, staff and taxes."),
    Concept("capex", "Capital expenditure", "cashflow", "duration", "USD",
            ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
            "Cash spent on buildings, equipment and other long-lived assets."),
    Concept("dividends_paid", "Dividends paid", "cashflow", "duration", "USD",
            ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "PaymentsOfOrdinaryDividends"),
            "Cash returned to shareholders as dividends."),
    Concept("buybacks", "Share repurchases", "cashflow", "duration", "USD",
            ("PaymentsForRepurchaseOfCommonStock",),
            "Cash spent buying back the company's own shares."),
    # Balance sheet
    Concept("cash", "Cash and equivalents", "balance", "instant", "USD",
            ("CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
            "Cash in the bank and very short-term deposits."),
    Concept("current_assets", "Current assets", "balance", "instant", "USD",
            ("AssetsCurrent",),
            "Assets expected to turn into cash within a year."),
    Concept("total_assets", "Total assets", "balance", "instant", "USD",
            ("Assets",),
            "Everything the company owns or controls."),
    Concept("current_liabilities", "Current liabilities", "balance", "instant", "USD",
            ("LiabilitiesCurrent",),
            "Obligations due within a year."),
    Concept("total_liabilities", "Total liabilities", "balance", "instant", "USD",
            ("Liabilities",),
            "Everything the company owes.",
            Derivation(("LiabilitiesAndStockholdersEquity", TOTAL_EQUITY_WITH_NCI, "StockholdersEquity",
                        "MinorityInterest") + TEMPORARY_EQUITY,
                       "total liabilities and equity minus total equity (including "
                       "noncontrolling interests) minus redeemable equity, when total "
                       "liabilities is not tagged", _total_liabilities)),
    Concept("long_term_debt", "Long-term debt", "balance", "instant", "USD",
            ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
             "LongTermDebt"),
            "Borrowings due after more than a year."),
    Concept("short_term_debt", "Short-term debt", "balance", "instant", "USD",
            ("DebtCurrent",),
            "Borrowings due within a year, including the current part of long-term debt.",
            Derivation(CURRENT_LTD + ("ShortTermBorrowings",) + SHORT_BORROWINGS_PARTS,
                       "current part of long-term debt plus short-term borrowings (or, if those "
                       "are not tagged, commercial paper plus other short-term borrowings), when "
                       "total current debt is not tagged", _short_term_debt)),
    Concept("equity", "Shareholders' equity", "balance", "instant", "USD",
            ("StockholdersEquity",
             "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
            "Assets minus liabilities: the book value belonging to shareholders."),
)

CONCEPTS_BY_KEY = {c.key: c for c in CONCEPTS}
ALL_TAGS = frozenset(
    [tag for c in CONCEPTS for tag in c.tags]
    + [tag for c in CONCEPTS if c.derivation for tag in c.derivation.inputs]
)
