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

Most concepts are "core": every company's statements have a place for them,
so a missing one is a gap and counts against coverage. Three bank lines (net
interest income, the provision for credit losses and loans) are not core: an
industrial company has no such line, so they are shown only where a filing
reports them and are counted apart. The six lines of the bridge from
enterprise value to equity value (short-term investments, operating lease
liabilities and their cost, preferred stock and both kinds of noncontrolling
interests; bridge.py) are not core either: most companies issue no preferred
stock and hold no minority stakes, so an untagged one is not a gap. Stock-based compensation is not core either: a company may pay
no one in shares (Berkshire Hathaway tags none), and the DCF reads it only
as an assumption whose default says 'not available' when it is untagged.

The bank tags were chosen by scanning the full company facts cached in
data/raw for the 24 finance, insurance and real-estate companies of the
universe, not guessed from the taxonomy:

- RevenuesNetOfInterestExpense ("total net revenues") is how Goldman Sachs,
  Morgan Stanley, Wells Fargo, American Express and Interactive Brokers tag
  their top line; JPMorgan tags it next to Revenues with the same value.
- InterestIncomeExpenseNet is the only net interest income tag any of them
  uses, in every year the extract holds. InterestIncomeExpenseNonoperatingNet is a
  different line (an industrial company's interest below operating income)
  and is left out.
- The provision for credit losses is read by one rule (_provision, below):
  the total where the company tags one, otherwise the sum of its reported
  parts. The scan found the total under ProvisionForLoanLeaseAndOtherLosses
  (JPMorgan, Wells Fargo, Goldman Sachs, BNY) and the parts under four kinds
  of tag: loans, unfunded lending commitments, held-to-maturity securities
  and other assets. American Express and Capital One tag their whole
  provision under the loans tag ProvisionForLoanLossesExpensed; Citigroup
  tags only its loans line there and prints four parts, one of them (other
  assets) under its own extension tag, which the SEC company facts leave out
  and which is read from the inline XBRL of its 10-Ks (xbrl_instance.py):
  the latest and, back to 2019, the earlier ones (fetch._fetch_extensions).
- Loans (at amortised cost, before the allowance) are tagged
  FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss
  since the credit loss standard of 2020 (JPMorgan, Bank of America, Morgan
  Stanley, Citigroup, Schwab, Capital One, BNY), NotesReceivableGross by
  Goldman Sachs, and LoansAndLeasesReceivableNetOfDeferredIncome before 2020.
  Wells Fargo (since fiscal 2022) and American Express tag their loans only
  by portfolio (with a dimension), so those loan totals are not in the
  company facts. Wells Fargo's 2024 and 2025 totals are read instead from
  the balance sheet its 10-K prints in Exhibit 13 (average_balances.py) and
  used only for the ratios and the statement line, marked as printed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

# value(tag) -> that tag's chosen value for the year, or None if not tagged
Lookup = Callable[[str], "float | None"]
# The derivation inputs the company tags in any fiscal year (a rule may need
# to know that a part is reported in other years but missing in this one).
Tagged = frozenset


@dataclass(frozen=True)
class Derivation:
    """A rule that computes a concept from other reported tags.

    `compute(value, tagged)` returns (value, tags used, formula text) or None
    when an input that the rule needs is not reported; `tagged` holds the
    inputs the company reports in any fiscal year."""
    inputs: tuple[str, ...]     # every tag the rule may read (the fetch keeps these)
    rule: str                   # plain-English statement of the rule
    compute: Callable[[Lookup, Tagged], "tuple[float, tuple[str, ...], str] | None"]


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


def _total_liabilities(v: Lookup, tagged: Tagged = frozenset()):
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


def _sga(v: Lookup, tagged: Tagged = frozenset()):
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


def _short_term_debt(v: Lookup, tagged: Tagged = frozenset()):
    """Current debt = current part of long-term debt + short-term borrowings."""
    parts = [t for t in (_first(v, CURRENT_LTD)[0],) if t]
    if v("ShortTermBorrowings") is not None:
        parts.append("ShortTermBorrowings")
    else:
        parts += [t for t in SHORT_BORROWINGS_PARTS if v(t) is not None]
    if not parts:
        return None
    return sum(v(t) for t in parts), tuple(parts), " + ".join(parts)


TOTAL_PROVISION = "ProvisionForLoanLeaseAndOtherLosses"
LOAN_CREDIT_LOSS = "FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal"
COMMITMENT_CREDIT_LOSS = "OffBalanceSheetCreditLossLiabilityCreditLossExpenseReversal"
# Citigroup's "Provision for credit losses on other assets" is tagged only with
# its own extension element. Extension tags keep their filer's prefix, so this
# one can only match Citigroup; it is read from the inline XBRL of the 10-K
# (xbrl_instance.parse_inline), the only place it is published.
CITI_OTHER_ASSETS = "c:FinancingReceivableOtherAssetsCreditLossExpenseReversal"
# The parts of a provision for credit losses, by kind. Within a kind the first
# tag with a value is the part (two tags of one kind name the same line:
# Citigroup tags its loans figure under both loan tags with the same value).
PROVISION_PARTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("loans", (LOAN_CREDIT_LOSS, "ProvisionForLoanLossesExpensed", "ProvisionForLoanAndLeaseLosses")),
    ("lending commitments", (COMMITMENT_CREDIT_LOSS,)),
    ("securities", ("DebtSecuritiesHeldToMaturityExcludingAccruedInterestCreditLossExpenseReversal",
                    "DebtSecuritiesHeldToMaturityCreditLossExpenseReversal")),
    ("other", ("ProvisionForOtherCreditLosses", CITI_OTHER_ASSETS)),
)
PROVISION_PART_TAGS = tuple(t for _, tags in PROVISION_PARTS for t in tags)
EXTENSION_TAGS = tuple(t for t in PROVISION_PART_TAGS if ":" in t)


def _provision(v: Lookup, tagged: Tagged = frozenset()):
    """Provision for credit losses = the sum of its reported parts.

    Used only when no total is tagged. Each kind (loans, lending commitments,
    securities, other) adds its first tag with a value. A kind the company
    reports in some other year but not in this one makes the year not
    available, because the sum would leave that part out. Citigroup's
    other-assets part is read from its 10-Ks' inline XBRL, each year from the
    newest 10-K that prints it (FY2021 to FY2025 10-Ks for 2019 to 2025);
    without the earlier 10-Ks its 2019 to 2022 provision would be not
    available rather than understated.

    Morgan Stanley's FY2025 income statement prints a provision for credit
    losses of $349m and tags only its parts, $230m on loans and $119m on
    lending commitments; Citigroup's prints four parts that add up to
    $10,178m (loans 9,497, HTM securities 12, other assets 467, unfunded
    lending commitments 202)."""
    used = []
    for _, tags in PROVISION_PARTS:
        tag = next((t for t in tags if v(t) is not None), None)
        if tag is not None:
            used.append(tag)
        elif any(t in tagged for t in tags):
            return None
    if not used:
        return None
    return sum(v(t) for t in used), tuple(used), " + ".join(used)


# Short-term investments: Coca-Cola tags its balance sheet line under
# OtherShortTermInvestments ($3,602m at 31 December 2025, the figure in its
# printed subtotal "Total Cash, Cash Equivalents and Short-Term Investments"
# of $13,872m). Its current "Marketable securities" ($1,934m) are tagged
# MarketableSecurities, which other filers use for long-term holdings too,
# so that tag is left out.
# Operating lease liabilities: the total where the company tags one, otherwise
# the current part plus the noncurrent part (Disney's FY2026 balance sheet
# prints the two apart and tags no total). Both parts are needed: a sum of one
# would understate the liability.
LEASE_PARTS = ("OperatingLeaseLiabilityCurrent", "OperatingLeaseLiabilityNoncurrent")


def _lease_liability(v: Lookup, tagged: Tagged = frozenset()):
    """Operating lease liabilities = current part + noncurrent part."""
    if any(v(t) is None for t in LEASE_PARTS):
        return None
    return sum(v(t) for t in LEASE_PARTS), LEASE_PARTS, " + ".join(LEASE_PARTS)


# Net debt issued (issue 152): the cash raised by borrowing less the cash
# spent repaying debt in the year, read from the financing section of the cash
# flow statement and from the tagged lines only (never from the change in the
# balance sheet's debt). No single tag holds it: companies print between one
# and six debt lines, under tags that overlap. The rules come from a scan of
# the 100 companies' full company facts cached in data/raw and the cash flow
# statements printed in the stored 10-Ks (data/library):
# - Each "kind" is one printed line, and within a kind the first tag with a
#   non-zero value is used (a tag with 0 is used only when no other tag of the
#   kind has a value). Convertible notes are a kind of their own: Cisco's
#   fiscal 2024 statement prints "Repayments of debt" ($9,826m, tagged
#   RepaymentsOfOtherLongTermDebt) and "Repayments of Splunk convertible debt"
#   ($3,140m) as two lines.
# - Long-term proceeds and repayments: the generic tags, in the order below.
#   Disney tags ProceedsFromIssuanceOfLongTermDebt ($5,075m, its printed
#   "Borrowings") and a larger ProceedsFromIssuanceOfDebt; Verizon tags its
#   long-term and asset-backed borrowings together ($27,600m =
#   $18,268m + $9,338m as printed) under ProceedsFromIssuanceOfLongTermDebt
#   and its repayments together ($19,800m) under
#   RepaymentsOfDebtAndCapitalLeaseObligations; Micron's printed "Repayments
#   of debt" ($9,255m in fiscal 2026) is RepaymentsOfDebt, beside a larger
#   RepaymentsOfLongTermDebtAndCapitalSecurities. Only where no generic tag has
#   a value are the unsecured and secured lines added (Goldman Sachs prints
#   them as two lines, Welltower and Capital One too).
# - Commercial paper: the net line where tagged (Apple's "Proceeds
#   from/(Repayments of) commercial paper, net", $(2,032)m in fiscal 2025),
#   otherwise issuances less repayments. Apple also tags the note's split of
#   that net line by maturity (90 days or less, $(5,820)m, and more than 90
#   days, $5,836m less $2,048m); those maturity tags are therefore left out
#   whenever the commercial paper net line is tagged.
# - Other short-term borrowings: the net line ProceedsFromRepaymentsOfShortTermDebt
#   where tagged (Walmart's "Net change in short-term borrowings", Chevron's
#   "Net borrowings (repayments) of short-term obligations", whose note splits
#   it again by maturity); otherwise the three-months-or-less net line plus
#   the more-than-three-months proceeds less repayments (Procter & Gamble
#   prints these three), and the short-term and other short-term proceeds
#   less repayments (Johnson & Johnson prints the first pair; AbbVie prints
#   its proceeds under the first tag and its repayments under the second).
# - Lines of credit: the net line, or the draws less the repayments.
# A line the company prints under its own extension tag is not in the
# company facts and stays out; the capital allocation mart's residual line
# holds it. Finance lease principal payments are not debt here.
DEBT_KINDS: tuple[tuple[str, int, tuple[str, ...]], ...] = (
    # (kind, sign, tags in priority order)
    ("long-term proceeds", 1, ("ProceedsFromIssuanceOfLongTermDebt", "ProceedsFromIssuanceOfDebt",
                               "ProceedsFromIssuanceOfLongTermDebtAndCapitalSecuritiesNet",
                               "ProceedsFromIssuanceOfSeniorLongTermDebt",
                               "ProceedsFromDebtNetOfIssuanceCosts",
                               "ProceedsFromIssuanceOfMediumTermNotes",
                               "ProceedsFromIssuanceOfOtherLongTermDebt")),
    ("long-term repayments", -1, ("RepaymentsOfLongTermDebt",
                                  "RepaymentsOfDebtAndCapitalLeaseObligations", "RepaymentsOfDebt",
                                  "RepaymentsOfLongTermDebtAndCapitalSecurities",
                                  "RepaymentsOfSeniorDebt", "RepaymentsOfOtherLongTermDebt",
                                  "RepaymentsOfOtherDebt")),
    ("convertible proceeds", 1, ("ProceedsFromConvertibleDebt",)),
    ("convertible repayments", -1, ("RepaymentsOfConvertibleDebt",)),
    ("commercial paper, net", 1, ("ProceedsFromRepaymentsOfCommercialPaper",)),
    ("commercial paper issued", 1, ("ProceedsFromIssuanceOfCommercialPaper",)),
    ("commercial paper repaid", -1, ("RepaymentsOfCommercialPaper",)),
    ("short-term, net", 1, ("ProceedsFromRepaymentsOfShortTermDebt",)),
    ("short-term, 3 months or less, net", 1,
     ("ProceedsFromRepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess",)),
    ("short-term, over 3 months, net", 1,
     ("ProceedsFromRepaymentsOfShortTermDebtMaturingInMoreThanThreeMonths",)),
    ("short-term, over 3 months, proceeds", 1, ("ProceedsFromShortTermDebtMaturingInMoreThanThreeMonths",)),
    ("short-term, over 3 months, repayments", -1,
     ("RepaymentsOfShortTermDebtMaturingInMoreThanThreeMonths",)),
    ("short-term proceeds", 1, ("ProceedsFromShortTermDebt",)),
    ("short-term repayments", -1, ("RepaymentsOfShortTermDebt",)),
    ("other short-term proceeds", 1, ("ProceedsFromOtherShortTermDebt",)),
    ("other short-term repayments", -1, ("RepaymentsOfOtherShortTermDebt",)),
    ("lines of credit, net", 1, ("ProceedsFromRepaymentsOfLinesOfCredit",)),
    ("lines of credit drawn", 1, ("ProceedsFromLinesOfCredit", "ProceedsFromLongTermLinesOfCredit")),
    ("lines of credit repaid", -1, ("RepaymentsOfLinesOfCredit", "RepaymentsOfLongTermLinesOfCredit")),
    ("unsecured proceeds", 1, ("ProceedsFromIssuanceOfUnsecuredDebt",)),
    ("unsecured repayments", -1, ("RepaymentsOfUnsecuredDebt",)),
    ("secured proceeds", 1, ("ProceedsFromIssuanceOfSecuredDebt",)),
    ("secured repayments", -1, ("RepaymentsOfSecuredDebt",)),
)
DEBT_TAGS = tuple(t for _, _, tags in DEBT_KINDS for t in tags)
_MATURITY_SPLIT = ("short-term, 3 months or less, net", "short-term, over 3 months, net",
                   "short-term, over 3 months, proceeds", "short-term, over 3 months, repayments")


def _kind_tag(v: Lookup, tags: tuple[str, ...]) -> str | None:
    """The first tag of a kind with a non-zero value, else the first with a zero."""
    with_value = [t for t in tags if v(t) is not None]
    return next((t for t in with_value if v(t) != 0), with_value[0] if with_value else None)


def _net_debt_issued(v: Lookup, tagged: Tagged = frozenset()):
    """Net debt issued = the debt proceeds less the debt repayments the cash
    flow statement tags (DEBT_KINDS, rules above); None when the year tags no
    debt line at all."""
    picked = {kind: (sign, _kind_tag(v, tags)) for kind, sign, tags in DEBT_KINDS}
    skip = set()
    if picked["commercial paper, net"][1]:
        skip |= {"commercial paper issued", "commercial paper repaid", *_MATURITY_SPLIT}
    if picked["short-term, net"][1]:
        skip |= {*_MATURITY_SPLIT, "short-term proceeds", "short-term repayments",
                 "other short-term proceeds", "other short-term repayments"}
    if picked["short-term, over 3 months, net"][1]:
        skip |= {"short-term, over 3 months, proceeds", "short-term, over 3 months, repayments"}
    if picked["lines of credit, net"][1]:
        skip |= {"lines of credit drawn", "lines of credit repaid"}
    if picked["long-term proceeds"][1]:
        skip |= {"unsecured proceeds", "secured proceeds"}
    if picked["long-term repayments"][1]:
        skip |= {"unsecured repayments", "secured repayments"}
    used = [(sign, tag) for kind, (sign, tag) in picked.items() if tag and kind not in skip]
    if not used:
        return None
    value = sum(sign * v(tag) for sign, tag in used)
    formula = " ".join(("+ " if sign > 0 else "- ") + tag for sign, tag in used).removeprefix("+ ")
    return value, tuple(tag for _, tag in used), formula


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
    core: bool = True   # False: a bank or bridge line, shown only where reported, not in coverage


CONCEPTS: tuple[Concept, ...] = (
    # Income statement
    # RevenuesNetOfInterestExpense comes before the customer-contract tags:
    # American Express and Interactive Brokers tag both, and there the
    # customer-contract figure is only part of their fee income.
    Concept("revenue", "Revenue", "income", "duration", "USD",
            ("Revenues", "RevenuesNetOfInterestExpense",
             "RevenueFromContractWithCustomerExcludingAssessedTax",
             "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
             "SalesRevenueGoodsNet"),
            "Money the company earned from selling its products and services in the year (for a "
            "bank or broker, net revenue: fees plus interest earned minus interest paid)."),
    Concept("net_interest_income", "Net interest income", "income", "duration", "USD",
            ("InterestIncomeExpenseNet",),
            "Interest earned on loans and securities minus interest paid on deposits and "
            "borrowings, part of revenue for a bank and a small line below operating income "
            "for other companies.", core=False),
    Concept("provision_for_credit_losses", "Provision for credit losses", "income", "duration",
            "USD", (TOTAL_PROVISION,),
            "What the company set aside in the year for loans and receivables it expects not "
            "to be repaid, negative when it releases reserves.",
            Derivation(PROVISION_PART_TAGS,
                       "the sum of the reported parts (loans, unfunded lending commitments, "
                       "held-to-maturity securities, other assets), when no total provision is "
                       "tagged; not available in a year that lacks a part the company reports in "
                       "other years", _provision),
            core=False),
    # CostOfRevenue before CostOfGoodsAndServicesSold: of the 100 companies
    # only two tag both for one fiscal year with different values, and in both
    # CostOfRevenue is the income statement's line: Caterpillar's "Cost of
    # goods sold" ($40,199m in 2024, against $33m under the other tag from
    # 2022 on, which made its gross margin 99.9%) and CVS's 2016 and 2017
    # "Cost of revenues" (the other tag holds its cost of products sold).
    # Days inventory and payables outstanding divide by this line.
    Concept("cost_of_revenue", "Cost of revenue", "income", "duration", "USD",
            ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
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
    # Interest income (issue 178): the rate the projection (projection.py)
    # earns on its opening cash. The tags and their order come from a scan of
    # the company facts cached in data/raw (annual reports, fiscal 2023 and
    # later) for the companies with a default DCF: InvestmentIncomeInterest
    # (Coca-Cola, Amazon, NVIDIA), InterestIncomeOther (Alphabet, Broadcom,
    # AT&T) and InvestmentIncomeInterestAndDividend (Cisco, AbbVie, Home Depot)
    # name the line; InvestmentIncomeNet (Microsoft's "Interest and dividends
    # income", Mastercard) and InvestmentIncomeNonoperating (ICE) are the same
    # line under a wider tag, and InterestAndOtherIncome (Costco, Starbucks,
    # Royal Caribbean) also holds small other items. Left out: the net tags
    # (InterestIncomeExpenseNonoperatingNet, InterestIncomeExpenseNet), which
    # mix it with interest expense, and InterestIncomeOperating, a lender's
    # tag. Not core: many companies fold it into other income (Apple since
    # fiscal 2024).
    Concept("interest_income", "Interest income", "income", "duration", "USD",
            ("InvestmentIncomeInterest", "InterestIncomeOther",
             "InvestmentIncomeInterestAndDividend", "InvestmentIncomeNet",
             "InvestmentIncomeNonoperating", "InterestAndOtherIncome"),
            "What the company earned on its cash and securities: below operating income for most "
            "companies, so the operating margin leaves it out, and in revenue for an insurer.",
            core=False),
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
    Concept("operating_lease_cost", "Operating lease cost", "income", "duration", "USD",
            ("OperatingLeaseCost",),
            "Rent on operating leases for the year, from the lease note: already inside "
            "operating expenses, so operating income and EBITDA are after it.", core=False),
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
    # The add-back on the cash flow statement first: it is the figure free
    # cash flow leaves in, and the one the 10-K prints among the operating
    # adjustments. The expense recognised in the stock compensation note
    # (AllocatedShareBasedCompensationExpense) is the fallback; it can differ
    # by the part capitalised into inventory or software.
    Concept("share_based_compensation", "Stock-based compensation", "cashflow", "duration", "USD",
            ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"),
            "Pay to employees in shares and options: no cash leaves, so operating cash flow adds "
            "it back, but the new shares dilute the owners, so the DCF counts it as a cost.",
            core=False),
    Concept("capex", "Capital expenditure", "cashflow", "duration", "USD",
            ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
            "Cash spent on buildings, equipment and other long-lived assets."),
    Concept("dividends_paid", "Dividends paid", "cashflow", "duration", "USD",
            ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "PaymentsOfOrdinaryDividends"),
            "Cash returned to shareholders as dividends."),
    Concept("buybacks", "Share repurchases", "cashflow", "duration", "USD",
            ("PaymentsForRepurchaseOfCommonStock",),
            "Cash spent buying back the company's own shares."),
    # Where the cash went (issue 152, mart.capital_allocation). Not core:
    # a company that buys no business, issues no shares or has no debt prints
    # no such line. The tags come from the same scan as DEBT_KINDS:
    # - Acquisitions: PaymentsToAcquireBusinessesNetOfCashAcquired for 66 of
    #   the 100 companies since fiscal 2023, PaymentsToAcquireBusinessesGross
    #   for Johnson & Johnson, Marsh and Southern, and
    #   PaymentsToAcquireBusinessesAndInterestInAffiliates for RTX. Purchases
    #   of equity-method stakes and other investments are left out (they are
    #   investments, not businesses bought), and so is Coca-Cola's
    #   "Acquisitions of businesses, equity method investments and
    #   nonmarketable securities", which it tags with its own extension, as
    #   Microsoft does its "Acquisition of companies, net of cash acquired and
    #   divestitures, and purchases of intangible and other assets" ($69,132m
    #   in fiscal 2024, the year it bought Activision Blizzard): both land in
    #   the capital allocation's residual, never in Acquisitions.
    # - Shares issued: the cash received for new shares, mostly from options
    #   exercised and employee purchase plans, under six tags; the first with
    #   a value is used.
    # - Change in cash: the cash flow statement's last line, including the
    #   effect of exchange rates (95 companies) and, where a company tags only
    #   the change before that effect (5), that one.
    Concept("acquisitions", "Acquisitions", "cashflow", "duration", "USD",
            ("PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesGross",
             "PaymentsToAcquireBusinessesAndInterestInAffiliates"),
            "Cash paid to buy other businesses, after the cash those businesses held.",
            core=False),
    Concept("net_debt_issued", "Net debt issued", "cashflow", "duration", "USD", (),
            "Cash raised by borrowing less cash spent repaying debt: negative when the company "
            "paid down more than it borrowed.",
            Derivation(DEBT_TAGS, "the debt proceeds less the debt repayments tagged on the cash "
                       "flow statement, one tag per printed line (concepts.DEBT_KINDS)",
                       _net_debt_issued),
            core=False),
    Concept("shares_issued", "Shares issued", "cashflow", "duration", "USD",
            ("ProceedsFromIssuanceOfCommonStock", "ProceedsFromStockOptionsExercised",
             "ProceedsFromIssuanceOfSharesUnderIncentiveAndShareBasedCompensationPlansIncludingStockOptions",
             "ProceedsFromStockPlans",
             "ProceedsFromIssuanceOfSharesUnderIncentiveAndShareBasedCompensationPlans",
             "ProceedsFromIssuanceOrSaleOfEquity"),
            "Cash received for new shares, mostly from employees exercising options: it offsets "
            "the cash returned through buybacks.", core=False),
    Concept("cash_change", "Change in cash", "cashflow", "duration", "USD",
            ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseExcludingExchangeRateEffect",
             "CashAndCashEquivalentsPeriodIncreaseDecrease"),
            "How much the cash balance rose (or fell) over the year: the last line of the cash "
            "flow statement.", core=False),
    # Balance sheet
    Concept("cash", "Cash and equivalents", "balance", "instant", "USD",
            ("CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
            "Cash in the bank and very short-term deposits."),
    Concept("short_term_investments", "Short-term investments", "balance", "instant", "USD",
            ("ShortTermInvestments", "OtherShortTermInvestments", "MarketableSecuritiesCurrent",
             "AvailableForSaleSecuritiesDebtSecuritiesCurrent"),
            "Deposits and securities that can be sold within a year, held apart from cash: "
            "added to cash in the bridge from enterprise value to equity value.", core=False),
    Concept("current_assets", "Current assets", "balance", "instant", "USD",
            ("AssetsCurrent",),
            "Assets expected to turn into cash within a year."),
    Concept("total_assets", "Total assets", "balance", "instant", "USD",
            ("Assets",),
            "Everything the company owns or controls."),
    # Net property, plant and equipment: the balance the three-statement
    # projection (projection.py) rolls forward by capex less depreciation.
    # Since the lease standard of 2019 some companies tag it together with
    # finance lease right-of-use assets (Amazon, Tesla, Union Pacific); that
    # total is the second choice. Not core: a bank or broker may print none.
    Concept("ppe_net", "Property, plant and equipment (net)", "balance", "instant", "USD",
            ("PropertyPlantAndEquipmentNet",
             "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"),
            "Buildings, machines and other long-lived physical assets at cost less the "
            "depreciation charged so far: grows with capex and shrinks with depreciation.",
            core=False),
    Concept("loans", "Loans and financing receivables", "balance", "instant", "USD",
            ("FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss",
             "NotesReceivableGross", "LoansAndLeasesReceivableNetOfDeferredIncome",
             "LoansAndLeasesReceivableGrossCarryingAmount"),
            "Loans and other financing receivables at amortised cost, before the allowance for "
            "credit losses: the book the provision for credit losses is set aside against.",
            core=False),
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
    Concept("operating_lease_liability", "Operating lease liabilities", "balance", "instant", "USD",
            ("OperatingLeaseLiability",),
            "Present value of the rent still to be paid on operating leases (stores, offices, "
            "aircraft), current and noncurrent parts together: a debt-like claim.",
            Derivation(LEASE_PARTS,
                       "current plus noncurrent operating lease liabilities, when no total "
                       "is tagged and both parts are", _lease_liability),
            core=False),
    Concept("preferred_stock", "Preferred stock", "balance", "instant", "USD",
            ("PreferredStockValue", "PreferredStockValueOutstanding",
             "PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount",
             "PreferredStockIncludingAdditionalPaidInCapital"),
            "Carrying amount of preferred shares: paid before common shareholders, so a "
            "claim deducted on the way from enterprise value to common equity.", core=False),
    Concept("redeemable_noncontrolling_interests", "Redeemable noncontrolling interests",
            "balance", "instant", "USD",
            ("RedeemableNoncontrollingInterestEquityCarryingAmount",),
            "Minority stakes in subsidiaries that their holders can make the company buy back, "
            "shown between liabilities and equity.", core=False),
    # Retained earnings: Altman's Z-score (quality.py, mart.quality_scores)
    # divides it by total assets as a measure of the profits a company has
    # kept over its life. 99 of the 100 companies tag the first tag; BlackRock
    # tags the second. Not core: the statements and ratios do not read it.
    Concept("retained_earnings", "Retained earnings", "balance", "instant", "USD",
            ("RetainedEarningsAccumulatedDeficit", "RetainedEarningsUnappropriated"),
            "Profits kept in the business since it began, less losses and dividends paid: "
            "negative (an accumulated deficit) when losses or payouts have been larger.",
            core=False),
    # The working capital cycle (issue 151, mart.working_capital). The tags
    # and their order come from a scan of the full company facts cached in
    # data/raw for all 100 companies (annual reports, balances at fiscal 2024
    # and later), not from the taxonomy:
    # - Receivables: AccountsReceivableNetCurrent is the trade receivables
    #   line of 64 companies. 11 tag the balance sheet's "Receivables, net"
    #   only as ReceivablesNetCurrent (Walmart, Costco, GE, RTX, Disney,
    #   Lowe's, McKesson, Cadence, Royal Caribbean, Williams, Marsh), Verizon,
    #   McDonald's and Marriott their "accounts and notes receivable" line as
    #   AccountsNotesAndLoansReceivableNetCurrent, Booking and Duke Energy as
    #   AccountsAndOtherReceivablesNetCurrent. Left out: AccountsReceivableNet,
    #   an unclassified tag the banks, brokers and REITs use and Walmart puts
    #   on a $4,900m part of its $11,172m line; AccountsReceivableGrossCurrent,
    #   the note's figure before the allowance; ReceivablesFromCustomers, a
    #   broker's margin loans.
    # - Inventory: InventoryNet for 53 companies; Duke Energy tags its
    #   balance sheet's "Inventory" as PublicUtilitiesInventory. A company
    #   that tags only parts (Southern's fuel and supplies) has none here.
    # - Payables: AccountsPayableCurrent for 69 companies, the trade payables
    #   tag for the 7 that tag no other (Meta, Micron, Coca-Cola, T-Mobile,
    #   Marriott, CVS, Quanta), and AccountsPayableCurrentAndNoncurrent for
    #   NextEra, American Express and Welltower, whose balance sheet is
    #   unclassified. AccountsPayableAndAccruedLiabilitiesCurrent is left out:
    #   it adds accrued expenses (Coca-Cola's $14,813m against $5,649m of trade
    #   payables at 31 December 2025), which would inflate the days payable.
    # Not core: a bank, an insurer or a software company may have no such line.
    Concept("receivables", "Accounts receivable", "balance", "instant", "USD",
            ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent",
             "AccountsNotesAndLoansReceivableNetCurrent", "AccountsAndOtherReceivablesNetCurrent"),
            "Money customers owe for goods and services already delivered, after the allowance "
            "for amounts not expected to be collected.", core=False),
    Concept("inventory", "Inventory", "balance", "instant", "USD",
            ("InventoryNet", "PublicUtilitiesInventory"),
            "Goods bought or made and not yet sold (raw materials, work in progress and finished "
            "goods), at cost or less.", core=False),
    Concept("payables", "Accounts payable", "balance", "instant", "USD",
            ("AccountsPayableCurrent", "AccountsPayableTradeCurrent",
             "AccountsPayableCurrentAndNoncurrent"),
            "Money the company owes its suppliers for goods and services already received.",
            core=False),
    Concept("equity", "Shareholders' equity", "balance", "instant", "USD",
            ("StockholdersEquity",
             "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
            "Assets minus liabilities: the book value belonging to shareholders."),
    Concept("noncontrolling_interests", "Noncontrolling interests", "balance", "instant", "USD",
            ("MinorityInterest",),
            "The part of consolidated subsidiaries' equity owned by outside shareholders: the "
            "group's cash flows include their share, so it is deducted from enterprise value.",
            core=False),
)

# The lines of the bridge from enterprise value to equity value (bridge.py)
# beyond debt and cash, and the lease cost the lease-adjusted EV/EBITDA adds
# back. They are not in the evaluation question set, which stays frozen.
BRIDGE_CONCEPTS = ("short_term_investments", "operating_lease_liability", "preferred_stock",
                   "noncontrolling_interests", "redeemable_noncontrolling_interests",
                   "operating_lease_cost")

# Lines read only by the DCF's assumptions (stock-based compensation, issue
# 103) and the three-statement projection (net PP&E, issue 104; interest
# income, issue 178). Like the bridge lines they came after the evaluation
# question set was frozen, so they are traced by the fact family, not asked
# about.
DCF_CONCEPTS = ("share_based_compensation", "ppe_net", "interest_income")

# Lines read only by the quality scores (issue 138): retained earnings for
# Altman's Z-score. Traced by the fact family, not asked about.
QUALITY_CONCEPTS = ("retained_earnings",)

# Lines read only by the working capital cycle (issue 151): receivables,
# inventory and payables for days sales, inventory and payables outstanding.
# Traced by the fact family, not asked about.
WORKING_CAPITAL_CONCEPTS = ("receivables", "inventory", "payables")

# Lines read only by the capital allocation split and the shareholder yield
# (issue 152). Traced by the fact family, not asked about.
CAPITAL_ALLOCATION_CONCEPTS = ("acquisitions", "net_debt_issued", "shares_issued", "cash_change")

CONCEPTS_BY_KEY = {c.key: c for c in CONCEPTS}
CORE_CONCEPTS = tuple(c for c in CONCEPTS if c.core)
ALL_TAGS = frozenset(
    [tag for c in CONCEPTS for tag in c.tags]
    + [tag for c in CONCEPTS if c.derivation for tag in c.derivation.inputs]
)

# The concepts read from 10-Q filings for trailing twelve-month (TTM) figures
# (quarterly.py): the flows that add up over four quarters, and the balance
# sheet lines a TTM ratio divides by, taken at the latest quarter end. EPS and
# share counts are left out: a year's EPS is not the sum of its quarters' EPS.
QUARTERLY_FLOWS = ("revenue", "cost_of_revenue", "gross_profit", "operating_income",
                   "pretax_income", "income_tax", "net_income", "operating_cash_flow", "capex")
QUARTERLY_BALANCES = ("cash", "current_assets", "total_assets", "current_liabilities",
                      "long_term_debt", "short_term_debt", "equity")
QUARTERLY_CONCEPTS = tuple(c for c in CONCEPTS if c.key in QUARTERLY_FLOWS + QUARTERLY_BALANCES)
QUARTERLY_TAGS = frozenset(
    [tag for c in QUARTERLY_CONCEPTS for tag in c.tags]
    + [tag for c in QUARTERLY_CONCEPTS if c.derivation for tag in c.derivation.inputs]
)
