# Worked example: Coca-Cola, fiscal 2025, by hand

This page follows one company from the numbers in its annual report to every
figure equity-desk shows for it: the ratios, the market multiples and the
default DCF value per share. You need only a calculator (or a spreadsheet)
and the filing. [HOW_IT_WORKS.md](HOW_IT_WORKS.md) explains the method in
general; this page is the same method applied once, with nothing left out.

Each number below was produced by this project's code on the committed data
extract (retrieved 22 December 2026), and
[tests/test_worked_example.py](../tests/test_worked_example.py) checks it
three ways: each input against the original SEC file, each step's arithmetic
against the app's own result, and each printed figure on this page against
the code. Run it with `pytest tests/test_worked_example.py`.

All amounts are in millions of US dollars unless they say otherwise. The
app keeps full precision between steps; if you round in between, the last
digit of a result can differ by one.

Research and education only. Nothing here is investment advice.

## Step 0. The filing

Coca-Cola's fiscal year is the calendar year. Its 10-K for the year ended
31 December 2025 was filed on 20 February 2026 under accession number
`0001628280-26-010047`. You can read it at
https://www.sec.gov/Archives/edgar/data/21344/000162828026010047/ko-20251231.htm.

The same 10-K also shows the two years before (2024 and 2023) for the income
statement and the cash flow statement. Because the latest filing wins (rule 3
in HOW_IT_WORKS section 2), equity-desk takes those older years from this
10-K too. Fiscal 2023 revenue of $45,754m, for example, was filed three
times, in the 10-Ks of 2024, 2025 and 2026; the app uses the 2026 one.
Only fiscal 2022 revenue comes from the 2025 10-K (`0000021344-25-000011`),
the latest one that still shows it.

## Step 1. The inputs, as filed

| Line | XBRL tag | FY2023 | FY2024 | FY2025 |
|---|---|---|---|---|
| Revenue | `Revenues` | 45,754 | 47,061 | 47,941 |
| Gross profit | `GrossProfit` | | | 29,544 |
| Operating income | `OperatingIncomeLoss` | 11,311 | 9,992 | 13,762 |
| Income before tax | `IncomeLossFromContinuingOperationsBeforeIncomeTaxes...` | 12,952 | 13,086 | 15,998 |
| Income tax | `IncomeTaxExpenseBenefit` | 2,249 | 2,437 | 2,861 |
| Net income | `NetIncomeLoss` | | | 13,107 |
| Interest expense | `InterestExpense` | | | 1,654 |
| Diluted EPS (dollars) | `EarningsPerShareDiluted` | | | 3.04 |
| Operating cash flow | `NetCashProvidedByUsedInOperatingActivities` | | | 7,408 |
| Capital expenditure | `PaymentsToAcquirePropertyPlantAndEquipment` | 1,852 | 2,064 | 2,112 |
| Depreciation and amortisation | `DepreciationDepletionAndAmortization` | 1,128 | 1,075 | 1,050 |
| Shareholders' equity | `StockholdersEquity` | | 24,856 | 32,169 |
| Cash | `CashAndCashEquivalentsAtCarryingValue` | | | 10,270 |
| Long-term debt | `LongTermDebtAndCapitalLeaseObligations` | | | 42,119 |
| Current assets | `AssetsCurrent` | | | 31,044 |
| Current liabilities | `LiabilitiesCurrent` | | | 21,281 |

Plus fiscal 2022 revenue (`Revenues`): 43,004.

**Short-term debt** has no single line. Coca-Cola reports its parts, and
equity-desk adds them (rule 5 in HOW_IT_WORKS section 2):

    current part of long-term debt   1,822   (LongTermDebtAndCapitalLeaseObligationsCurrent)
    + commercial paper               1,495   (CommercialPaper)
    + other short-term borrowings       56   (OtherShortTermBorrowings)
    = short-term debt                3,373

    total debt = long-term 42,119 + short-term 3,373 = 45,492

**From outside the 10-K:**

- Shares outstanding: 4,301,902,335, from the cover page of the latest 10-Q
  (`0001628280-26-067844`, as of 26 October 2026).
- Closing price on 21 December 2026, the latest stored day: $92.78.
- 10-year US Treasury yield on 21 December 2026: 5.02%.

## Step 2. The ratios for fiscal 2025

| Ratio | Arithmetic | Result |
|---|---|---|
| Gross margin | 29,544 / 47,941 | 61.6% |
| Operating margin | 13,762 / 47,941 | 28.7% |
| Net margin | 13,107 / 47,941 | 27.3% |
| Revenue growth | 47,941 / 47,061 - 1 | 1.9% |
| Revenue growth per year, 3 years | (47,941 / 43,004) ^ (1/3) - 1 | 3.69% |
| Return on equity | 13,107 / ((32,169 + 24,856) / 2) = 13,107 / 28,512.5 | 46.0% |
| Return on invested capital | 11,301 / 67,391 (see below) | 16.8% |
| Free cash flow | 7,408 - 2,112 | 5,296 |
| Free cash flow margin | 5,296 / 47,941 | 11.0% |
| Debt to equity | 45,492 / 32,169 | 1.41 |
| Current ratio | 31,044 / 21,281 | 1.46 |
| Interest cover | 13,762 / 1,654 | 8.3 |

Return on invested capital in two steps:

    tax rate                 = 2,861 / 15,998 = 17.88%
    after-tax operating profit (NOPAT) = 13,762 x (1 - 17.88%) = 11,301
    invested capital         = equity 32,169 + debt 45,492 - cash 10,270 = 67,391
    ROIC                     = 11,301 / 67,391 = 16.8%

Return on equity (46.0%) is almost three times ROIC (16.8%) because
Coca-Cola finances much of its business with debt: debt is 1.41 times its
book equity, so the profit is spread over a small equity base.

## Step 3. Market multiples on 21 December 2026

    market cap       = 92.78 x 4,301,902,335 shares = $399,130.5m
    enterprise value = 399,130.5 + debt 45,492 - cash 10,270 = $434,352.5m
    EV / EBIT        = 434,352.5 / operating income 13,762 = 31.6x
    P / E            = 92.78 / diluted EPS 3.04 = 30.5x
    FCF yield        = free cash flow 5,296 / 399,130.5 = 1.33%

## Step 4. The default DCF assumptions

Each default comes from the filings by the rule in HOW_IT_WORKS section 8.

| Assumption | Arithmetic | Default |
|---|---|---|
| Revenue growth | (47,941 / 43,004) ^ (1/3) - 1, as in step 2 | 3.69% |
| Operating margin | (11,311 + 9,992 + 13,762) / (45,754 + 47,061 + 47,941) = 35,065 / 140,756 | 24.91% |
| Tax rate | 2,861 / 15,998 (fiscal 2025 only) | 17.88% |
| Reinvestment rate | (capex - depreciation) / NOPAT over 2023-2025 = 2,775 / 28,779 | 9.64% |
| Discount rate | Treasury 5.02% + equity risk premium 5% | 10.02% |
| Terminal growth | a round 2.5%, not from the filings | 2.5% |

The reinvestment rate needs each year's NOPAT at that year's own tax rate:

| | FY2023 | FY2024 | FY2025 | Total |
|---|---|---|---|---|
| Capex - depreciation | 1,852 - 1,128 = 724 | 2,064 - 1,075 = 989 | 2,112 - 1,050 = 1,062 | 2,775 |
| Tax rate | 2,249 / 12,952 = 17.36% | 2,437 / 13,086 = 18.62% | 17.88% | |
| NOPAT | 11,311 x (1 - 17.36%) = 9,347 | 9,992 x (1 - 18.62%) = 8,131 | 11,301 | 28,779 |

## Step 5. Five years of free cash flow

Start from fiscal 2025 revenue of 47,941 and apply, year by year:

    revenue        = last year's revenue x 1.0369
    NOPAT          = revenue x 24.91% x (1 - 17.88%)
    reinvestment   = NOPAT x 9.64%
    FCF            = NOPAT - reinvestment
    discount factor = 1 / 1.1002 ^ year
    present value  = FCF x discount factor

| | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
|---|---|---|---|---|---|
| Revenue | 49,710 | 51,543 | 53,445 | 55,416 | 57,461 |
| NOPAT | 10,169 | 10,544 | 10,933 | 11,336 | 11,755 |
| Reinvestment | 981 | 1,017 | 1,054 | 1,093 | 1,133 |
| Free cash flow | 9,188 | 9,527 | 9,879 | 10,243 | 10,621 |
| Discount factor | 0.9089 | 0.8261 | 0.7509 | 0.6825 | 0.6204 |
| Present value | 8,352 | 7,871 | 7,418 | 6,991 | 6,589 |

Present value of years 1 to 5: 37,221.

## Step 6. From the business to one share

    terminal value      = 10,621 x 1.025 / (10.02% - 2.5%) = 144,770   (at the end of year 5)
    its value today     = 144,770 x 0.6204 = 89,809   (70.7% of the total)
    enterprise value    = 37,221 + 89,809 = 127,030
    equity value        = 127,030 - debt 45,492 + cash 10,270 = 91,808
    value per share     = 91,808m / 4,301,902,335 shares = $21.34

The close that day was $92.78, so this default value is 77% below the
market price. That gap says the market expects far more than these
mechanical defaults (3.69% growth, the last three years' 24.91% margin and
a 10.02% discount rate); it is not a fair value.

## Step 7. The sensitivity grid

The DCF card's grid reruns steps 5 and 6 with the discount rate and the
terminal growth moved by half a point and a full point. The centre cell is
the base case above.

| Discount rate \ terminal growth | 1.5% | 2.0% | 2.5% | 3.0% | 3.5% |
|---|---|---|---|---|---|
| 9.02% | 22.33 | 23.99 | 25.90 | 28.13 | 30.76 |
| 9.52% | 20.41 | 21.83 | 23.46 | 25.33 | 27.52 |
| 10.02% | 18.71 | 19.94 | **21.34** | 22.94 | 24.78 |
| 10.52% | 17.20 | 18.28 | 19.49 | 20.86 | 22.43 |
| 11.02% | 15.85 | 16.80 | 17.85 | 19.04 | 20.39 |

To check a cell, change only the discount rate (in the discount factors and
the terminal value) or only the terminal growth (in the terminal value) and
repeat step 6. Even the most generous corner, $30.76, is a third of the close.

## Where to see the same figures in the app

Build the warehouse with `python -m equity_desk.refresh --offline`, run
`python -m equity_desk.app` and pick Coca-Cola in the Company view: the
statements and ratios show steps 1 and 2 with each line's tag and accession
number, the valuation snapshot shows step 3, and the DCF card at the bottom
starts on the defaults of step 4 with the grid of step 7.
