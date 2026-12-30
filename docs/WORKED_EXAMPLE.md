# Worked example: Coca-Cola, fiscal 2025, by hand

This page follows one company from the numbers in its annual report to every
figure equity-desk shows for it: the ratios, the market multiples, the
weighted average cost of capital (WACC), the default DCF value per share,
the EV/EBIT range of the football field, the bear, base and bull scenarios
and the tornado; step 12 then values a bank, JPMorgan Chase, by residual
income, step 13 works the first year of the three statements projected
behind Coca-Cola's DCF, step 14 checks its terminal value, step 15 splits
its return on equity into its DuPont parts, step 16 works its working
capital cycle and step 17 sets its return on capital against its cost and
checks the DCF's growth against it. You need only a calculator (or a spreadsheet) and the filing. [HOW_IT_WORKS.md](HOW_IT_WORKS.md) explains the method in
general; this page is the same method applied once, with nothing left out.

Each number below was produced by this project's code on the committed data
extract (retrieved 22 December 2026), and
[tests/test_worked_example.py](../tests/test_worked_example.py) checks it
three ways: each input against the original SEC file, each step's arithmetic
against the app's own result, and each printed figure on this page against
the code. Run it with `pytest tests/test_worked_example.py`; step 12 is
checked the same way by
[tests/test_residual_income.py](../tests/test_residual_income.py).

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
| Stock-based compensation | `ShareBasedCompensation` | 254 | 286 | 279 |
| Diluted weighted shares (millions) | `WeightedAverageNumberOfDilutedSharesOutstanding` | | | 4,313 |
| Shareholders' equity | `StockholdersEquity` | | 24,856 | 32,169 |
| Cash | `CashAndCashEquivalentsAtCarryingValue` | 9,366 | 10,828 | 10,270 |
| Long-term debt | `LongTermDebtAndCapitalLeaseObligations` | | 42,375 | 42,119 |
| Short-term investments | `OtherShortTermInvestments` | | | 3,602 |
| Noncontrolling interests | `MinorityInterest` | | | 2,106 |
| Operating lease liabilities | `OperatingLeaseLiability` | | | 1,722 |
| Current assets | `AssetsCurrent` | 26,732 | 25,997 | 31,044 |
| Current liabilities | `LiabilitiesCurrent` | 23,571 | 25,249 | 21,281 |

Plus fiscal 2022 revenue (`Revenues`): 43,004. The balance sheet shows only
two year-ends, so the FY2023 current assets and current liabilities come
from the 2025 10-K (`0000021344-25-000011`), the latest one that shows
them; every other FY2023 and FY2024 figure in the table is in the 2026 10-K.

**Short-term debt** has no single line. Coca-Cola reports its parts, and
equity-desk adds them (rule 5 in HOW_IT_WORKS section 2):

                                     FY2023   FY2024   FY2025
    current part of long-term debt    1,960      648    1,822   (LongTermDebtAndCapitalLeaseObligationsCurrent)
    + commercial paper                4,209    1,139    1,495   (CommercialPaper)
    + other short-term borrowings       348      360       56   (OtherShortTermBorrowings)
    = short-term debt                 6,517    2,147    3,373

    total debt FY2025 = long-term 42,119 + short-term 3,373 = 45,492
    total debt FY2024 = long-term 42,375 + short-term 2,147 = 44,522

The FY2023 parts are from the 2025 10-K.

**From outside the 10-K:**

- Shares outstanding: 4,301,902,335, from the cover page of the latest 10-Q
  (`0001628280-26-067844`, as of 26 October 2026).
- Closing price on 21 December 2026, the latest stored day: $92.78.
- 10-year US Treasury yield on 21 December 2026: 5.02%.
- The last stored close of each month from December 2021 to December 2026
  for Coca-Cola and for SPY (an S&P 500 fund), 61 of each, for the beta. They
  are in [tests/fixtures/ko_spy_month_end_closes.csv](../tests/fixtures/ko_spy_month_end_closes.csv);
  the first two are KO $59.21 and $61.01, SPY $474.96 and $449.91.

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
    enterprise value = 399,130.5 + debt 45,492 + noncontrolling interests 2,106
                       - cash 10,270 - short-term investments 3,602 = $432,856.5m
    EV / EBIT        = 432,856.5 / operating income 13,762 = 31.5x
    P / E            = 92.78 / diluted EPS 3.04 = 30.5x
    FCF yield        = free cash flow 5,296 / 399,130.5 = 1.33%

## Step 4. The default DCF assumptions

Each default comes from the filings or the stored prices by the rule in
HOW_IT_WORKS section 8.

| Assumption | Arithmetic | Default |
|---|---|---|
| Revenue growth | (47,941 / 43,004) ^ (1/3) - 1, as in step 2 | 3.69% |
| Operating margin | (11,311 + 9,992 + 13,762) / (45,754 + 47,061 + 47,941) = 35,065 / 140,756 | 24.91% |
| Tax rate | 2,861 / 15,998 (fiscal 2025 only) | 17.88% |
| Reinvestment rate | (capex - depreciation) / NOPAT over 2023-2025 = 2,775 / 28,779 | 9.64% |
| Working capital to revenue | non-cash working capital / revenue over 2023-2025 = -4,755 / 140,756 | -3.38% |
| Beta | 60 monthly returns of KO on SPY: covariance / variance = 0.000482 / 0.002024 | 0.24 |
| Equity risk premium | a round 5%, not from the filings | 5% |
| Cost of debt (before tax) | interest expense 1,654 / average debt (44,522 + 45,492) / 2 = 1,654 / 45,007 | 3.67% |
| Debt weight | debt 45,492 / (45,492 + market value of equity 399,130.5) | 10.23% |
| Terminal growth | a round 2.5%, not from the filings | 2.5% |
| Stock-based compensation to revenue | (254 + 286 + 279) / (45,754 + 47,061 + 47,941) = 819 / 140,756 | 0.58% |

**Stock-based compensation** is pay in shares and options instead of cash.
The cash flow statement in Item 8 of the 10-K adds it back to net income
among the "Adjustments to reconcile consolidated net income to net cash
provided by operating activities" (Stock-based compensation expense | 279 |
286 | 254 for 2025, 2024 and 2023), because no cash left the company. It is
still a cost to the shareholders: the staff are paid in new shares, and each
new share takes a slice of the company. Its three-year share of revenue is
819 / 140,756 = 0.5819%, rounded 0.58%.

The cost must be counted once, and for Coca-Cola it already is. Item 8 of
the same 10-K says where the expense sits: "Stock-based compensation expense
in 2025 and 2024 was recorded in the line item selling, general and
administrative expenses in our consolidated statements of income" (and the
2023 expense of $254 million in the same line). So operating income (13,762
in 2025), and the 24.91% margin built from it, is already after it. The reinvestment rate
comes from capex and depreciation, which do not touch stock pay. So with the
switch "Count stock-based compensation as a cost" on, the DCF adds no
separate stock pay line. With the switch off it adds 0.58% of revenue back,
as the cash flow statement does; for Coca-Cola that is worth $2.07 a share
(step 7), little because it pays only 0.58 cents of every sales dollar in
stock. For a software company it is far more: Microsoft's three-year share
is 4.09% (12,405 + 11,974 + 10,734 = 35,113 over its revenue), Salesforce's
8.29%.

Until issue #113 the switch on also subtracted the 0.58%, so the expense
was charged twice: once inside the margin and once as a line. That gave
$56.28 a share instead of the $58.35 below.

The reinvestment rate needs each year's NOPAT at that year's own tax rate:

| | FY2023 | FY2024 | FY2025 | Total |
|---|---|---|---|---|
| Capex - depreciation | 1,852 - 1,128 = 724 | 2,064 - 1,075 = 989 | 2,112 - 1,050 = 1,062 | 2,775 |
| Tax rate | 2,249 / 12,952 = 17.36% | 2,437 / 13,086 = 18.62% | 17.88% | |
| NOPAT | 11,311 x (1 - 17.36%) = 9,347 | 9,992 x (1 - 18.62%) = 8,131 | 11,301 | 28,779 |

**Working capital** is the money tied up in running the business: stock and
unpaid customer bills, less unpaid supplier bills and the other short-term
obligations. Cash and borrowing are left out because they are financing,
counted in the last step instead:

    non-cash working capital = (current assets - cash) - (current liabilities - short-term debt)

| | FY2023 | FY2024 | FY2025 | Total |
|---|---|---|---|---|
| Current assets - cash | 26,732 - 9,366 = 17,366 | 25,997 - 10,828 = 15,169 | 31,044 - 10,270 = 20,774 | |
| Current liabilities - short-term debt | 23,571 - 6,517 = 17,054 | 25,249 - 2,147 = 23,102 | 21,281 - 3,373 = 17,908 | |
| Non-cash working capital | 312 | -7,933 | 2,866 | -4,755 |

Over the three years Coca-Cola's suppliers and other short-term creditors
financed $4,755m more than its stock and receivables tied up, -3.38% of
revenue. So when its sales grow, it gets 3.38 cents of each extra dollar of
sales as cash instead of having to put money in. One year can swing a lot
(FY2024 alone is -7,933), which is why three years are pooled.

**Beta** measures how much Coca-Cola's share price moved with the market.
Take the last close of each month, so 61 closes give 60 monthly returns
(the first: KO 61.01 / 59.21 - 1 = +3.04%, SPY 449.91 / 474.96 - 1 =
-5.27%). Then, over the 60 months:

    mean return                      KO 0.8502%, SPY 0.8218%
    sum of (KO - its mean) x (SPY - its mean) = 0.028425
    sum of (SPY - its mean) squared           = 0.119418
    covariance = 0.028425 / 59 = 0.000482
    variance   = 0.119418 / 59 = 0.002024
    beta       = 0.000482 / 0.002024 = 0.24

A spreadsheet's SLOPE(KO returns, SPY returns) gives the same number. A beta
of 0.24 says that over these five years Coca-Cola's price moved about a
quarter as much as the market's: a defensive share by this measure. The
returns are price returns without dividends.

## Step 5. The discount rate: the weighted average cost of capital

The free cash flow of step 6 belongs to everyone who financed the company,
lenders and shareholders, so it is discounted at the return they ask for
together, each weighted by how much of the money they provide.

    cost of equity           = Treasury 5.02% + beta 0.24 x premium 5% = 6.21%
    cost of debt after tax   = 3.67% x (1 - 17.88%) = 3.02%
    weights                  = equity 399,130.5 and debt 45,492 of 444,622.5:
                               equity 89.77%, debt 10.23%
    WACC                     = 89.77% x 6.21% + 10.23% x 3.02% = 5.88%

The interest is multiplied by (1 - tax rate) because interest is paid before
tax: each dollar of interest lowers the tax bill by 17.88 cents. The weights
use the market value of the shares (what buying all of them would cost on 21
December 2026) and the book value of the debt.

Before this WACC the app discounted at Treasury + 5% = 10.02% for every
company, as if each had average market risk (beta 1) and no debt. For
Coca-Cola the low beta and the cheap debt bring the rate down by 4.14
points, which matters far more than any other input below.

## Step 6. Five years of free cash flow

Start from fiscal 2025 revenue of 47,941 and apply, year by year:

    revenue           = last year's revenue x 1.0369
    NOPAT             = revenue x 24.91% x (1 - 17.88%)
    capex beyond depreciation = NOPAT x 9.64%
    working capital   = -3.38% x (revenue - last year's revenue)
    FCF               = NOPAT - capex beyond depreciation - working capital
    discount factor   = 1 / 1.0588 ^ year

There is no stock-based compensation line: NOPAT starts from the 24.91%
margin, which is already after the stock pay expense (step 4).
    present value     = FCF x discount factor

| | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
|---|---|---|---|---|---|
| Revenue | 49,710 | 51,543 | 53,445 | 55,416 | 57,461 |
| NOPAT | 10,169 | 10,544 | 10,933 | 11,336 | 11,755 |
| Capex beyond depreciation | 981 | 1,017 | 1,054 | 1,093 | 1,133 |
| Working capital | -60 | -62 | -64 | -67 | -69 |
| Free cash flow | 9,248 | 9,589 | 9,943 | 10,310 | 10,690 |
| Discount factor | 0.9444 | 0.8920 | 0.8424 | 0.7956 | 0.7514 |
| Present value | 8,734 | 8,553 | 8,376 | 8,202 | 8,032 |

The working capital line is negative: growth releases a little cash, so free
cash flow is slightly above NOPAT less capex.

Present value of years 1 to 5: 41,898.

## Step 7. From the business to one share

From year 6 on, revenue grows at the terminal 2.5%, and so does working
capital:

    year 6 cash flow  = 11,755 x (1 - 9.64%) x 1.025
                        - (-3.38% x 57,461) x 2.5%
                      = 10,887 + 49 = 10,935
    terminal value      = 10,935 / (5.88% - 2.5%) = 323,193   (at the end of year 5)
    its value today     = 323,193 x 0.7514 = 242,841   (85.3% of the total)
    enterprise value    = 41,898 + 242,841 = 284,739
    equity value        = 284,739 - debt 45,492 - noncontrolling interests 2,106
                          + cash 10,270 + short-term investments 3,602 = 251,013
    value per share     = 251,013m / 4,301,902,335 shares = $58.35

With the stock pay switch off the same steps add 0.58% of revenue back to
every year's free cash flow (289 in year 1, 0.58% x 49,710) and give $60.42:
treating the shares Coca-Cola pays its staff as free adds $2.07 a share.
Under the double count of issue #113 the switch on gave $56.28, $2.07 a
share below the value now: the same 0.58% subtracted a second time. The share count is the cover page's, the shares in
issue on 26 October 2026. The 10-K's diluted weighted average count for
2025 is 4,313m (`WeightedAverageNumberOfDilutedSharesOutstanding`), 0.3%
more: the options and unvested stock already granted, and buybacks or
issues since. The DCF card shows that gap in a note: 251,013m / 4,313m =
$58.20 a share on the diluted count. For Salesforce the same note reads
20.1% more, since its cover page is dated after a year of buybacks.

The step from enterprise value to equity value is the bridge of
HOW_IT_WORKS section 8. Coca-Cola's 10-K balance sheet prints each line:
long-term debt 42,119, current maturities 1,822 and loans and notes payable
1,551 (debt 45,492); equity attributable to noncontrolling interests 2,106,
the outside owners' share of bottlers Coca-Cola consolidates, which the
free cash flow includes but its shareholders do not own; cash 10,270 and
short-term investments 3,602 (its own subtotal, "Total Cash, Cash
Equivalents and Short-Term Investments", is 13,872). It has no preferred
stock. Note 10 gives operating lease liabilities of 1,722: they are listed
but not deducted, because operating income, and so the free cash flow, is
already after the 405 of operating lease cost. With debt and cash only the
value would be $55.93; the minority interests take off $0.49 a share and
the short-term investments add $0.84.

The close that day was $92.78, so this default value is 37% below the
market price. Before the WACC (and with stock pay added back) the same
defaults gave $21.34 at a 10.02% discount rate. The WACC is much closer, but the market still expects more
than these mechanical defaults (3.69% growth and the last three years'
24.91% margin); it is not a fair value.

## Step 8. The sensitivity grid

The DCF card's grid reruns steps 6 and 7 with the WACC and the terminal
growth moved by half a point and a full point. The centre cell is the base
case above.

| WACC \ terminal growth | 1.5% | 2.0% | 2.5% | 3.0% | 3.5% |
|---|---|---|---|---|---|
| 4.88% | 60.69 | 71.24 | 86.20 | 109.12 | 148.60 |
| 5.38% | 51.82 | 59.51 | 69.86 | 84.56 | 107.06 |
| 5.88% | 44.97 | 50.80 | **58.35** | 68.52 | 82.95 |
| 6.38% | 39.53 | 44.08 | 49.80 | 57.22 | 67.20 |
| 6.88% | 35.09 | 38.73 | 43.20 | 48.83 | 56.11 |

To check a cell, change only the WACC (in the discount factors and the
terminal value) or only the terminal growth (in the year 6 cash flow and the
terminal value) and repeat step 7. With the WACC this close to terminal
growth the value is very sensitive: one point less WACC and one point more
growth gives $148.60, 2.5 times the base case.

## Step 9. The football field: Coca-Cola on its peers' EV/EBIT

The football field under the DCF also values Coca-Cola at the multiples its
five nearest peers by financial profile trade at. Those peers are Merck,
Johnson & Johnson, Union Pacific, IBM and Verizon (the Nearest peers card
gives the reason for each). For EV/EBIT only two count: Merck, J&J and IBM
tag no operating income in their latest 10-K, so they are left out of the
range and named in the chart's hover instead of being guessed.

Each peer's enterprise value uses its close on 21 December 2026 (the day of
Coca-Cola's own close), its cover-page share count and the debt, cash and
operating income of its fiscal 2025 10-K:

| | Union Pacific | Verizon |
|---|---|---|
| 10-K (fiscal 2025) | `0000100885-26-000037` | `0000732712-26-000007` |
| Cover-page shares (10-Q) | 594,250,416 (`0000100885-26-000321`) | 4,144,598,336 (`0000732712-26-000052`) |
| Close | $282.65 | $50.18 |
| Long-term debt | 30,294 | 139,532 |
| Short-term debt | 1,520 (current portion of long-term debt + commercial paper 0) | 18,618 (`DebtCurrent`) |
| Cash | 1,266 | 19,048 |
| Operating income (EBIT) | 9,846 | 29,259 |

    Union Pacific  market cap = 282.65 x 594,250,416 = $167,964.9m
                   EV         = 167,964.9 + 30,294 + 1,520 - 1,266 = $198,512.9m
                   EV / EBIT  = 198,512.9 / 9,846 = 20.162x
    Verizon        market cap = 50.18 x 4,144,598,336 = $207,975.9m
                   EV         = 207,975.9 + 139,532 + 18,618 + noncontrolling
                                interests 1,281 - 19,048 = $348,358.9m
                   EV / EBIT  = 348,358.9 / 29,259 = 11.906x
    median of two  = (20.162 + 11.906) / 2 = 16.034x

Union Pacific tags no preferred stock, minority interest or short-term
investments, so its bridge is debt minus cash; Verizon's minority interest
(1,281, `MinorityInterest`) is part of its enterprise value. Leases stay out
of both, as EBIT is after the rent.

Each multiple times Coca-Cola's own operating income of 13,762 gives an
enterprise value, and the same bridge as step 7 gives a value per share:

| | Multiple | Implied EV | Less net claims 33,726 (step 7) | Per share (/ 4,301,902,335) |
|---|---|---|---|---|
| Low (Verizon) | 11.906x | 163,851.0 | 130,125.0 | $30.25 |
| Median | 16.034x | 220,658.7 | 186,932.7 | $43.45 |
| High (Union Pacific) | 20.162x | 277,466.4 | 243,740.4 | $56.66 |

So the EV/EBIT bar runs from $30.25 to $56.66 with a tick at $43.45. The
whole range sits below the $92.78 close and around the $58.35 DCF: at 31.5x
(step 3) Coca-Cola trades at a higher multiple of its operating income than
either peer. Two peers make a thin range; the chart shows it as computed
and the hover says which peers are missing and why.

## Step 10. Bear, base and bull from Coca-Cola's own years

The defaults of step 4 use the last three years. The scenarios ask a wider
question: what if the next five years look like a weak, a typical or a
strong year from Coca-Cola's own filed history? The rule (HOW_IT_WORKS
section 8) takes revenue growth and operating margin at the 25th, 50th and
75th percentile of every stored fiscal year and keeps the other nine
assumptions at the sliders (here the defaults of step 4).

The stored years run from fiscal 2016 to 2025. Fiscal 2016 to 2022 each come
from the latest 10-K that still shows them (`Revenues` and
`OperatingIncomeLoss`, period ending 31 December):

| Fiscal year | 10-K accession | Revenue | Operating income | Growth on the year before | Operating margin |
|---|---|---|---|---|---|
| 2016 | `0000021344-19-000014` | 41,863 | 8,657 | | 20.68% |
| 2017 | `0000021344-20-000006` | 36,212 | 7,755 | -13.50% | 21.42% |
| 2018 | `0000021344-21-000008` | 34,300 | 9,152 | -5.28% | 26.68% |
| 2019 | `0000021344-22-000009` | 37,266 | 10,086 | 8.65% | 27.06% |
| 2020 | `0000021344-23-000011` | 33,014 | 8,997 | -11.41% | 27.25% |
| 2021 | `0000021344-24-000009` | 38,655 | 10,308 | 17.09% | 26.67% |
| 2022 | `0000021344-25-000011` | 43,004 | 10,909 | 11.25% | 25.37% |
| 2023 | `0001628280-26-010047` | 45,754 | 11,311 | 6.39% | 24.72% |
| 2024 | `0001628280-26-010047` | 47,061 | 9,992 | 2.86% | 21.23% |
| 2025 | `0001628280-26-010047` | 47,941 | 13,762 | 1.87% | 28.71% |

Growth is revenue over the year before, minus 1 (2017: 36,212 / 41,863 - 1
= -13.50%); the margin is operating income over revenue (2016: 8,657 /
41,863 = 20.68%). That gives 9 growth rates and 10 margins, both at least
the 5 the rule needs.

A percentile here is the spreadsheet's PERCENTILE.INC: sort the values,
count positions from 0, go to position (n - 1) x p and draw a straight line
between the two values either side.

    growth, sorted (n = 9):  -13.50  -11.41  -5.28  1.87  2.86  6.39  8.65  11.25  17.09
      25th: position 8 x 0.25 = 2  -> -5.28%   (2018)
      50th: position 8 x 0.50 = 4  ->  2.86%   (2024)
      75th: position 8 x 0.75 = 6  ->  8.65%   (2019)

    margin, sorted (n = 10): 20.68  21.23  21.42  24.72  25.37  26.67  26.68  27.06  27.25  28.71
      25th: position 9 x 0.25 = 2.25 -> 21.42 + 0.25 x (24.72 - 21.42) = 22.24%
      50th: position 9 x 0.50 = 4.5  -> 25.37 + 0.5 x (26.67 - 25.37)  = 26.02%
      75th: position 9 x 0.75 = 6.75 -> 26.68 + 0.75 x (27.06 - 26.68) = 26.97%

(With full precision the margins are 22.2420%, 26.0170% and 26.9692%.)
Each pair then goes through steps 6 and 7 with every other input unchanged:

| Scenario | Revenue growth | Operating margin | Value per share | Gap to the $92.78 close |
|---|---|---|---|---|
| Bear (25th) | -5.28% | 22.24% | $30.83 | -66.8% |
| Base (50th) | 2.86% | 26.02% | $58.69 | -36.7% |
| Bull (75th) | 8.65% | 26.97% | $81.54 | -12.1% |

The median year gives almost the same value as the default ($58.69 against
$58.35): lower growth than the three-year 3.69% but a higher margin. The
bear case is weak because three of the nine years shrank: 2017 and 2018
are the years Coca-Cola sold its company-owned bottlers to franchisees,
which cut revenue more than profit, and 2020 is the pandemic year. A
refranchising is not a weak year in the usual sense, so read the bear case
as "the history includes years like these", not as a forecast. Even the
bull case stays below the close.

## Step 11. The tornado: which assumption matters most here

The tornado moves one assumption at a time by a stated step either side of
its slider value, kept inside the slider's range, and reruns steps 5 to 7
with the other ten unchanged. Sorted by the swing, the gap between the two
values:

| Assumption | Low input | High input | Value at low | Value at high | Swing |
|---|---|---|---|---|---|
| Beta (+-0.2) | 0.04 | 0.44 | $82.33 | $44.43 | $37.90 |
| Terminal growth (+-0.5 point) | 2.00% | 3.00% | $50.80 | $68.52 | $17.72 |
| Revenue growth (+-2 points) | 1.69% | 5.69% | $52.54 | $64.61 | $12.07 |
| Operating margin (+-2 points) | 22.91% | 26.91% | $53.06 | $63.64 | $10.58 |
| Equity risk premium (+-1 point) | 4.00% | 6.00% | $62.82 | $54.41 | $8.42 |
| Reinvestment rate (+-5 points) | 4.64% | 14.64% | $61.99 | $54.70 | $7.29 |
| Debt weight (+-5 points) | 5.23% | 15.23% | $55.36 | $61.64 | $6.28 |
| Cost of debt (+-1 point) | 2.67% | 4.67% | $60.04 | $56.74 | $3.30 |
| Tax rate (+-2 points) | 15.88% | 19.88% | $59.80 | $56.89 | $2.91 |
| Working capital (+-2 points) | -5.38% | -1.38% | $58.53 | $58.16 | $0.37 |
| Stock-based compensation (+-1 point) | 0.00% | 1.58% | $58.35 | $58.35 | $0.00 |

Two checks by hand. The terminal growth row is the middle row of the grid
in step 8 (WACC 5.88%): $48.96 at 2.0% and $66.13 at 3.0%. And the beta row:
at beta 0.44 the cost of equity is 5.02% + 0.44 x 5% = 7.21% (to two
decimals), the WACC 89.77% x 7.21% + 10.23% x 3.02% = 6.78%, and steps 6 and
7 at that rate give $44.43. The stock-based compensation row has no swing:
with the switch on the stock pay is counted once inside the operating
margin, so its share of revenue does not enter the free cash flow, and the
chart says so beside the row. (Under the double count it swung $5.64; with
the switch off it would swing the value up as more is added back.)

Every bar starts at the base DCF of $58.35. The bridge adds the same
$0.35 a share to every bar, so the swings are as they were before it. For Coca-Cola the discount rate
matters most: beta alone swings the value by $37.90, more than the bear to
bull range of growth and margin together ($50.71). A beta of 0.24 is
unusually low, and 0.2 either side is a large move in relative terms; that is
why the first thing to question in this DCF is the beta, not the sales
forecast. The debt weight row rises with more debt only because the model
keeps the cost of debt and the cost of equity fixed as the weight changes;
in practice more debt makes both dearer. The steps are round amounts, not
equally likely moves, so a long bar means "worth getting right", not "most
uncertain".

## Step 12. A bank: JPMorgan Chase, fiscal 2025, by residual income

Steps 4 to 11 do not work for a bank. JPMorgan's deposits and borrowings are
the raw material of its business, not the way it is financed, so "debt",
"free cash flow" and "working capital" have no clear meaning on its balance
sheet. For banks, insurers and the other finance filers (SIC 60 to 67) the
app replaces the DCF card with a residual income card. The idea: the
shareholders own the book equity, and the bank is worth more than that only
by what it earns above the return they ask for on it.

**The filing.** JPMorgan's 10-K for 2025 was filed on 13 February 2026 under
`0001628280-26-008131`
(https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm).
It shows 2023 to 2025; the older years come from the latest 10-K that still
shows them (2016 from `0000019617-19-000054`, 2017 from `0000019617-20-000257`,
2018 from `0000019617-21-000236`, 2019 from `0000019617-22-000272`, 2020 from
`0000019617-23-000231`, 2021 from `0000019617-24-000225`, 2022 from
`0000019617-25-000270`).

**The inputs, as filed** (USD millions, every one checked against the SEC
company facts file by the test):

| Fiscal year | Shareholders' equity (`StockholdersEquity`) | Net income (`NetIncomeLoss`) | ROE = net income / average equity |
|---|---|---|---|
| 2016 | 254,190 | | |
| 2017 | 255,693 | 24,441 | 9.59% |
| 2018 | 256,515 | 32,474 | 12.68% |
| 2019 | 261,330 | 36,431 | 14.07% |
| 2020 | 279,354 | 29,131 | 10.78% |
| 2021 | 294,127 | 48,334 | 16.86% |
| 2022 | 292,332 | 37,676 | 12.85% |
| 2023 | 327,878 | 49,552 | 15.98% |
| 2024 | 344,758 | 58,471 | 17.39% |
| 2025 | 362,438 | 57,048 | 16.13% |

Dividends paid (`PaymentsOfDividends`): 13,463 in 2023, 14,783 in 2024 and
16,625 in 2025. Share buybacks (`PaymentsForRepurchaseOfCommonStock`): 9,824,
18,830 and 31,591. The cover of the 10-Q for the quarter to 30 September 2026
(`0001628280-26-069523`) gives 2,655,609,509 shares. The stored close is
$308.99 on 23 December 2026 and the 10-year Treasury yield 5.02% on
21 December 2026.

**The four assumptions.**

1. ROE: the median of the nine yearly ROEs above. Sorted, they run 9.59%,
   10.78%, 12.68%, 12.85%, 14.07%, 15.98%, 16.13%, 16.86%, 17.39%; the fifth
   of nine is 2019's 14.07% = 36,431 / ((256,515 + 261,330) / 2). The median
   keeps 2017 (the tax reform charge) and 2020 (the pandemic's loan loss
   provisions) from pulling the default down the way an average would; the
   latest year alone would give 16.13%.
2. Payout ratio: dividends over net income for the last three years,
   (13,463 + 14,783 + 16,625) / (49,552 + 58,471 + 57,048) = 44,871 / 165,071
   = 27.18%. JPMorgan returned much more through buybacks: with them,
   (44,871 + 60,245) / 165,071 = 63.7%. The default counts dividends only,
   as the model's book equity grows by what is not paid out; the slider lets
   you count buybacks too.
3. Cost of equity: 5.02% + beta 1.04 x 5% = 10.23%. The beta is the slope of
   JPMorgan's 60 monthly returns on SPY, January 2022 to December 2026, as
   in step 5.
4. Fade: 20% a year, a round assumption, not from the filing.

**Five years.** Book equity grows at the part of ROE that is kept:
g = 14.07% x (1 - 27.18%) = 10.25% a year. Each year's residual income is the
spread, 14.07% - 10.23% = 3.84 points, times the book equity at the start of
the year, discounted at the cost of equity:

| | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
|---|---|---|---|---|---|
| Opening book equity | 362,438 | 399,572 | 440,510 | 485,643 | 535,399 |
| Net income = 14.07% x opening book | 50,996 | 56,221 | 61,981 | 68,331 | 75,332 |
| Dividends = 27.18% x net income | 13,862 | 15,282 | 16,848 | 18,574 | 20,477 |
| Residual income = 3.84 points x opening book | 13,929 | 15,357 | 16,930 | 18,665 | 20,577 |
| Discount factor 1 / 1.1023^t | 0.9072 | 0.8230 | 0.7467 | 0.6774 | 0.6146 |
| Present value | 12,637 | 12,639 | 12,641 | 12,644 | 12,646 |

Each closing book is the opening book plus net income less dividends
(year 1: 362,438 + 50,996 - 13,862 = 399,572). The present values barely
change from year to year because book equity grows at 10.25%, almost exactly
the 10.23% it is discounted at. Together they are 63,207.

**After year five.** The spread closes by 20% a year while book equity keeps
growing at 10.25%, so residual income changes by (1 + 10.25%) x (1 - 20%) =
0.8820 a year. The terminal value at the end of year 5 is the sum of that
shrinking series: 20,577 x 0.8820 / (1.1023 - 0.8820) = 82,377, worth
82,377 x 0.6146 = 50,625 today.

**From book equity to one share.**

| | USD millions |
|---|---|
| Book equity at 31 December 2025 | 362,438 |
| + present value of residual income, years 1-5 | 63,207 |
| + present value of the terminal value | 50,625 |
| = equity value | 476,270 |
| / 2,655.6 million shares | $179.34 a share |

Book equity per share is 362,438 / 2,655.6 = $136.48, so the model's value
is 1.31x book (the implied price-to-book). The close of $308.99 is 2.26x
book: the value is -42.0% from the price.

**The sensitivity grid** (cost of equity in rows, ROE in columns; the centre
is the base case above):

| Cost of equity \ ROE | 12.07% | 13.07% | 14.07% | 15.07% | 16.07% |
|---|---|---|---|---|---|
| 9.23% | $167.81 | $180.29 | $193.65 | $207.95 | $223.29 |
| 9.73% | $161.61 | $173.54 | $186.30 | $199.94 | $214.56 |
| 10.23% | $155.72 | $167.15 | **$179.34** | $192.38 | $206.31 |
| 10.73% | $150.14 | $161.09 | $172.76 | $185.22 | $198.52 |
| 11.23% | $144.84 | $155.33 | $166.51 | $178.43 | $191.15 |

Even the top right corner, a 9.23% cost of equity and a 16.07% ROE (about
the latest year's 16.13%), gives $223.29, below the close. The market prices
JPMorgan as if it will keep earning well above its 2017 to 2025 median for a
long time, or as if its cost of equity is lower than beta and a 5% premium
say. Two things in the model also hold the value down. The book equity
includes JPMorgan's preferred stock, which belongs to preferred holders, not
to the common shares the value is divided by; that overstates book per
share, but ROE is computed on the same total, so the two partly cancel.
And the share count is from September 2026, after nine months of buybacks
the December 2025 book equity does not yet reflect. These are starting
points to argue with, not a fair value.

## Step 13. The three statements behind the DCF: fiscal 2026, the first projected year

The DCF of steps 6 and 7 shows only free cash flow. The Projection card
under it turns the same assumptions into an income statement, a cash flow
statement and a balance sheet (HOW_IT_WORKS section 8, "The three
statements behind the DCF"). This step works its first column by hand.

**The starting balance sheet (FY2025, 10-K `0001628280-26-010047`).** Net
property, plant and equipment is `PropertyPlantAndEquipmentNet`, 9,613; the
rest is in step 1:

    cash                                   10,270
    working capital = (31,044 - 10,270) - (21,281 - 3,373) = 20,774 - 17,908 = 2,866
    net PP&E                                9,613
    debt                                   45,492
    shareholders' equity                   32,169
    other assets less other liabilities = 32,169 + 45,492 - 10,270 - 2,866 - 9,613 = 54,912

The last line is everything else on the balance sheet (goodwill, trademarks,
equity-method stakes in bottlers, deferred taxes, the noncontrolling
interests of step 7), held at its FY2025 amount.

**Six rules from the filings**, beside the step 4 sliders. The first three:

    depreciation to revenue = (1,128 + 1,075 + 1,050) / (45,754 + 47,061 + 47,941)
                            = 3,253 / 140,756 = 2.31%
    payout ratio            = dividends paid (7,952 + 8,359 + 8,779) / net income
                              (10,714 + 10,631 + 13,107) = 25,090 / 34,452 = 72.83%
    debt to revenue         = 45,492 / 47,941 = 94.89%, held

(`PaymentsOfDividends` and `NetIncomeLoss`, FY2023 to FY2025, all from the
same 10-K.)

The other three read what happens below operating income and to the shares.
Interest income is `InvestmentIncomeInterest`; cash here means cash plus
short-term investments (9,519 + 1,043 at the end of FY2022, 9,366 + 2,997,
10,828 + 2,020 and 10,270 + 3,602 after it):

    interest rate on cash   = the middle one of
        FY2023   907 / average(10,562, 12,363) = 907 / 11,462 = 7.91%
        FY2024   988 / average(12,363, 12,848) = 988 / 12,606 = 7.84%
        FY2025   786 / average(12,848, 13,872) = 786 / 13,360 = 5.88%      -> 7.84%
    other income to revenue = income before tax - operating income
                              + interest expense - interest income
        FY2023   12,952 - 11,311 + 1,527 - 907 = 2,261
        FY2024   13,086 -  9,992 + 1,656 - 988 = 3,762
        FY2025   15,998 - 13,762 + 1,654 - 786 = 3,104
                 9,127 / 140,756                                           = 6.48%
    buybacks to net income  = (2,289 + 1,795 + 746) / 34,452
                            = 4,830 / 34,452                               = 14.02%

**Income statement, FY2026:**

    revenue             = 47,941 x 1.0369             = 49,710   (step 6)
    operating income    = 49,710 x 24.91%             = 12,384
    interest income     = 7.84% x opening cash and short-term investments
                          (10,270 + 3,602 = 13,872)   =  1,087
    interest            = 3.67% x opening debt 45,492 =  1,672
    other income        = 6.48% x 49,710              =  3,223
    income before tax   = 12,384 + 1,087 - 1,672 + 3,223 = 15,022
    income tax          = 17.88% x 15,022             =  2,687
    net income          = 15,022 - 2,687              = 12,336   (12,335.8)

**Cash flow statement, FY2026:**

    depreciation        = 2.31% x 49,710              =  1,149
    capex               = 1,149 + 981 (step 6's capex beyond depreciation) = 2,129
    working capital     = -3.38% x (49,710 - 47,941)  =    -60   (released)
    operating cash flow = 12,336 + 1,149 - (-60)      = 13,544
    investing cash flow = -2,129
    new debt            = 94.89% x 49,710 - 45,492 = 47,170 - 45,492 = 1,678
    dividends           = 72.83% x 12,336             =  8,984
    buybacks            = 14.02% x 12,336 = 1,729, less the 289 of stock pay
                          (0.58% x 49,710) the margin already charges = 1,440
    financing cash flow = 1,678 - 8,984 - 1,440       = -8,746
    change in cash      = 13,544 - 2,129 - 8,746      =  2,669

**Balance sheet, end of FY2026:**

    cash                = 10,270 + 2,669              = 12,939
    working capital     = 2,866 - 60                  =  2,806
    net PP&E            = 9,613 + 2,129 - 1,149       = 10,594   (9,613 + 980.5)
    other, held                                       = 54,912
    net assets          = 12,939 + 2,806 + 10,594 + 54,912 = 81,251

    debt                                              = 47,170
    equity              = 32,169 + 12,336 - 8,984 - 1,440 = 34,081
    debt + equity       = 47,170 + 34,081             = 81,251

The two sides agree; the app's gap is $0.00. Nothing forced them to: cash
came only from the cash flow statement.

**Per share, FY2026** (share count 4,301.9m from the cover page, close
$92.78 on 21 December 2026, cost of equity 6.21% from step 5):

    dividend a share    = 8,984 / 4,301.9             = $2.09
    projected price     = 92.78 x 1.0621 - 2.09       = $96.45
    shares              = 4,301.9 - 1,440 / 96.45     = 4,287.0m
    earnings per share  = 12,336 / average(4,301.9, 4,287.0) = $2.87   ($3.04 filed for FY2025)

    enterprise value    = 284,739 x 1.05883 - 9,248   = 292,243
    equity value        = 292,243 - 47,170 - 2,106 (minority interests)
                          + 12,939 + 3,602            = 259,509   (259,508.5)
    DCF value per share = 259,509 / 4,287.0           = $60.53   ($58.35 today)

The enterprise value line rolls step 7's forward: a year later every future
cash flow is a year closer (x 1 + WACC) and the first one has been received.

**The link to the DCF.** Unlevered free cash flow = NOPAT 10,169 - capex
beyond depreciation 981 - working capital (-60) = 9,248, step 6's year 1
free cash flow. The new lines sit below operating income or in financing, so
it did not move, and neither did the $58.35. Net income differs from NOPAT by
the interest and other income after tax, so

    change in cash = 9,248 + (1,087 + 3,223 - 1,672) x (1 - 17.88%) + 1,678 - 8,984 - 1,440
                   = 9,248 + 2,167 + 1,678 - 8,984 - 1,440 = 2,669

**What the projection says about the assumptions.** Net income of 12,336
follows on from FY2025's 13,107. Other income is a large part of it: of
FY2025's 3,104, 2,031 is Coca-Cola's share of the profits of the bottlers it
partly owns (`IncomeLossFromEquityMethodInvestments`). Before issue #178 the
projection stopped at operating income less interest and showed 8,796, as if
the bottlers paid nothing. FY2026 is lower than FY2025 because the margin
(24.91%, three years) is below FY2025's 28.7%. Return on opening equity is
12,336 / 32,169 = 38.3%. Cash still piles up: with debt growing with revenue
and 72.83% + 14.02% of profit paid out, it reaches 24,830 by FY2030, 43.2% of
revenue, from 21.4% in FY2025. The DCF value does not depend on that, since
it is the free cash flow that is valued, but the statements show the
defaults leave that cash idle.

There is no stock pay line. Coca-Cola's operating margin of 24.91% is
already after its stock pay expense (279 in FY2025), so with the switch on
stock pay is counted once, inside operating income, as if the shares given
to staff were bought back with cash. That is why the buyback line takes 289
off: those shares only replace the ones issued, and paying for them again
would count stock pay twice. With the switch off the card adds 289 back to
operating cash flow (0.58% x 49,710), buys back the whole 1,729 and issues
289 of shares to staff; cash, equity and the share count end where they do
with it on.

## Step 14. The terminal value against an exit multiple

The terminal value of step 7 is 85.3% of Coca-Cola's enterprise value, so it
deserves a check of its own: what multiple of earnings does "2.5% growth
forever at a 5.88% WACC" pay for the business at the end of year 5? The DCF
card answers under the football field.

**The multiple the perpetuity growth value implies.** Year-5 EBIT and EBITDA
follow the DCF's own assumptions. EBITDA adds back depreciation and
amortisation at its share of revenue over the last three years (step 1):

    D&A share   = (1,128 + 1,075 + 1,050) / (45,754 + 47,061 + 47,941)
                = 3,253 / 140,756 = 2.311%
    EBIT_5      = revenue_5 x operating margin = 57,461 x 24.912% = 14,315
    EBITDA_5    = 14,315 + 2.311% x 57,461 = 14,315 + 1,328 = 15,643
    EV/EBITDA   = terminal value / EBITDA_5 = 323,193 / 15,643 = 20.7x
    EV/EBIT     = 323,193 / 14,315 = 22.6x

So the default terminal growth prices Coca-Cola in five years at 20.7 times
that year's EBITDA.

**The terminal value at the peers' multiple.** The exit multiple is the
median EV/EBITDA of the five peers of step 9. Only Verizon has one: Merck and
IBM tag neither operating income nor depreciation in their latest 10-K,
Johnson & Johnson no operating income and Union Pacific no depreciation.
Verizon's `DepreciationAndAmortization` in its fiscal 2025 10-K
(`0000732712-26-000007`) is 18,349, so with the enterprise value of step 9:

    Verizon EBITDA    = 29,259 + 18,349 = 47,608
    EV/EBITDA         = 348,358.9 / 47,608 = 7.317x

This is the plain multiple. The football field's EV/EBITDA row counts
Verizon's leases on both sides (HOW_IT_WORKS section 8); the DCF's free cash
flow is after the rent and its enterprise value has no lease liability, so
the matching exit multiple leaves the leases out.

    exit terminal value = 7.317 x 15,643 = 114,460   (at the end of year 5)

**The terminal growth that multiple implies.** Step 7 wrote the terminal
value as TV = FCF_6 / (r - g), with FCF_6 = C x (1 + g) - W x g, where C is
the year-5 cash before working capital and W the year-5 working capital:

    C = NOPAT_5 x (1 - reinvestment rate) = 11,755 x (1 - 9.64%) = 10,621
    W = working capital share x revenue_5 = -3.38% x 57,461 = -1,941

(10,622 and -1,942 from the rounded figures; the unrounded ones give
10,621 and -1,941.)

Multiply out TV x (r - g) = C + (C - W) x g and solve for g:

    g = (TV x r - C) / (TV + C - W)
      = (114,460 x 5.8835% - 10,621) / (114,460 + 10,621 + 1,941)
      = (6,734 - 10,621) / 127,022 = -3.06%

Fed back as the terminal growth, -3.06% gives year-6 cash of
10,621 x (1 - 3.06%) - (-1,941) x (-3.06%) = 10,296 - 59 = 10,237 and a
terminal value of 10,237 / (5.8835% + 3.0600%) = 114,463 from these rounded
figures, 114,460 in the app to the cent (tests/test_terminal_check.py feeds
every implied growth back the same way).

**Side by side.**

    exit terminal value today = 114,460 x 0.75138 = 86,003   (67.2% of the total)
    enterprise value          = 41,898 + 86,003 = 127,901
    equity value              = 127,901 - 33,726 = 94,175
    value per share           = 94,175m / 4,301,902,335 shares = $21.89

| End of year 5 | Perpetuity growth | Exit multiple |
|---|---|---|
| Terminal value | 323,193 | 114,460 |
| Terminal growth | 2.50% | -3.06% (implied) |
| EV/EBITDA | 20.7x (implied) | 7.317x (Verizon) |
| Share of enterprise value | 85.3% | 67.2% |
| Value per share | $58.35 | $21.89 |

The exit terminal value is 114,460 / 323,193 - 1 = 64.6% below the
perpetuity one, far outside the card's 20% band, so the card says the two
differ. Neither is right by construction: one telecom peer at 7.3x is a thin
and unlike comparison for a beverage brand, and Coca-Cola itself trades at
31.5x EBIT (step 3). What the check shows is that 2.5% growth at this WACC
already pays about 21 times EBITDA, and that a typical industrial multiple
would mean the business shrinks 3% a year forever. The card's grid reruns
the exit value for the WACC 4.88% to 6.88% and the multiple from 0.8 to 1.2
times 7.317x ($16.89 to $27.33 a share).

## Step 15. Where the 46.0% return on equity comes from (DuPont)

Step 2 gives Coca-Cola's return on equity as one number, 46.0%. The DuPont
split writes it as a product of parts, each a ratio of step 1's figures,
plus the total assets on the balance sheet of the same 10-K (`Assets`:
104,816 at 31 December 2025 and 100,549 at 31 December 2024). Assets and
equity are averaged over the two year ends, as for the ROE of step 2:

    average assets = (104,816 + 100,549) / 2 = 102,682.5
    average equity = (32,169 + 24,856) / 2   =  28,512.5

Three steps:

    net margin        = net income / revenue           = 13,107 / 47,941       = 27.3%
    asset turnover    = revenue / average assets       = 47,941 / 102,682.5    = 0.47x
    equity multiplier = average assets / average equity = 102,682.5 / 28,512.5 = 3.60x
    ROE = 27.34% x 0.4669 x 3.6013 = 46.0%

Five steps, the net margin opened into three:

    tax burden        = net income / income before tax       = 13,107 / 15,998 = 0.819
    interest burden   = income before tax / operating income = 15,998 / 13,762 = 1.162
    operating margin  = operating income / revenue           = 13,762 / 47,941 = 28.7%
    0.819 x 1.162 x 28.7% = 27.3%, the net margin
    ROE = 0.819 x 1.162 x 28.7% x 0.47 x 3.60 = 46.0%

Revenue, income before tax, operating income and assets each appear once
above and once below a fraction line, so both products come back to
13,107 / 28,512.5 = 46.0%, step 2's ROE. The interest burden is above 1
because the items between operating income and income before tax add 2,236
(15,998 - 13,762: interest and equity income less interest expense) rather
than taking it away. The tax burden says 82 cents of each pre-tax dollar
reach the shareholders.

What it shows: a high margin on a slow-turning asset base (47 cents of sales
a year per dollar of assets), multiplied 3.6 times by debt. On its assets
alone Coca-Cola earns 27.3% x 0.47 = 12.8%.

**What moved it since 2017.** The earliest year with an opening balance is
FY2017, when net income was 1,248 on income before tax of 6,890 (the
one-off charge of the US tax reform), a tax burden of 0.181 and an ROE of
6.2%. The log of each part's ratio FY2025 / FY2017:

    tax burden        ln(0.819 / 0.181)   = +1.509
    operating margin  ln(28.7% / 21.4%)   = +0.293
    interest burden   ln(1.162 / 0.888)   = +0.269
    equity multiplier ln(3.60 / 4.36)     = -0.192
    asset turnover    ln(0.47 / 0.41)     = +0.122
    sum                                   = +2.000 = ln(46.0% / 6.2%)

The tax burden moved ROE most; leverage fell. The DuPont card prints the
same line, and its table holds the FY2025 parts above beside the TTM's and
calendar 2025's (the same as FY2025 for a December year end).

## Step 16. The working capital cycle: 5.7 days

How long Coca-Cola's cash is tied up between paying its suppliers and being
paid by its customers. Three more lines from the same 10-K's balance sheet,
at both year ends, with step 1's revenue (47,941) and cost of goods sold
(18,397):

| Line | 31 Dec 2025 | 31 Dec 2024 | Average | XBRL tag |
|---|---|---|---|---|
| Trade accounts receivable, less allowances | 3,038 | 3,569 | 3,303.5 | `AccountsReceivableNetCurrent` |
| Inventories | 4,425 | 4,728 | 4,576.5 | `InventoryNet` |
| Accounts payable | 5,649 | 5,468 | 5,558.5 | `AccountsPayableTradeCurrent` |

The balance sheet prints "Accounts payable and accrued expenses" of 14,813;
the note under it splits that line, and only its "Accounts payable" of
5,649 is owed to suppliers. The rest (accrued marketing, compensation and
other expenses) is not trade credit, so it is left out.

    days sales outstanding     DSO = 3,303.5 / 47,941 x 365 =  25.2 days
    days inventory outstanding DIO = 4,576.5 / 18,397 x 365 =  90.8 days
    days payables outstanding  DPO = 5,558.5 / 18,397 x 365 = 110.3 days
    cash conversion cycle = DSO + DIO - DPO = 25.15 + 90.80 - 110.28 = 5.7 days

Receivables are measured against revenue (they are sales not yet
collected), inventory and payables against cost of goods sold (both are
carried at what the goods cost). Read in words: Coca-Cola's bottlers pay in
about 25 days, its concentrate and packaging wait about three months to be
sold, and it pays its own suppliers after about 110 days, so the cycle is
under a week. With the combined payables line of 14,813 (and 21,712 a year
earlier) the DPO would be 362.3 days and the cycle -246.4 days, a picture
of supplier credit that the trade payables do not support.

For comparison, Walmart's fiscal 2025 (HOW_IT_WORKS.md): 5.0 + 39.7 - 41.2 =
3.6 days. The ratio table on the Company view prints these four rows under
the ratios, each cell with the formula and the tag and accession of every
line behind it, and the Working capital card draws them for every stored
year.

## Step 17. Return on capital against its cost: economic profit of $7,705m

Does Coca-Cola earn more on the money invested in it than that money costs?
The return comes from step 1's lines; the cost is step 5's WACC, but worked
on what was known on 31 December 2025, the fiscal year end, not on the
DCF's date a year later.

**The return.** After-tax operating profit (NOPAT) at the year's own tax
rate, over the money invested in the business, averaged over the two year
ends:

    NOPAT = operating income x (1 - income tax / income before tax)
          = 13,762 x (1 - 2,861 / 15,998) = 13,762 x 0.82116 = 11,300.9
    invested capital = equity + long-term debt + short-term debt - cash
          31 Dec 2025: 32,169 + 42,119 + 3,373 - 10,270 = 67,391
          31 Dec 2024: 24,856 + 42,375 + 2,147 - 10,828 = 58,550
          average = (67,391 + 58,550) / 2 = 62,970.5
    ROIC = 11,300.9 / 62,970.5 = 17.95%

The ratio table's ROIC (step 2) divides the same NOPAT by the year-end
capital only, 11,300.9 / 67,391 = 16.77%. The average is fairer here because
the capital grew by $8.8 billion during the year and earned for only part
of it.

**The cost, as the DCF would have set it on 31 December 2025.** Every
market input is the one dated on or before that day:

    10-year Treasury, 31 Dec 2025            4.18%
    beta, 60 monthly returns on SPY,
      January 2021 to December 2025          0.39 (0.3877)
    cost of equity = 4.18% + 0.3877 x 5%  =  6.12%
    cost of debt   = 1,654 / 45,007       =  3.67%, after tax x (1 - 17.88%) = 3.02%
    market value of equity = close $69.91 on 31 Dec 2025
                             x 4,301.6m shares (10-Q filed 23 Oct 2025) = 300,725
    debt weight    = 45,492 / (45,492 + 300,725) = 13.14%
    WACC           = 86.86% x 6.12% + 13.14% x 3.02% = 5.71%

Step 5's 5.88% is the same rule a year later: a Treasury of 5.02% and a beta
of 0.24 on December 2026's data. The share count is the last one filed by
the year end, not the 10-K's cover page of February 2026, which no one had
on 31 December.

**Economic profit.**

    economic profit = (ROIC - WACC) x average invested capital
                    = (17.9463% - 5.7111%) x 62,970.5 = 12.2352% x 62,970.5 = 7,705
                    = NOPAT 11,300.9 - 5.71% x 62,970.5 (3,596.3) = 7,705

Coca-Cola earned $7.7 billion more in fiscal 2025 than lenders and
shareholders asked of the capital it used. In eight of the nine years with
both figures ROIC was above the WACC; the exception is fiscal 2017, when the
one-off charge of the US tax reform took 81% of pre-tax income and ROIC fell
to 2.44% against a WACC of 6.17%.

**What the DCF's sliders ask of new capital.** Step 4's defaults grow
revenue 3.69% a year at an operating margin of 24.91% and a tax rate of
17.88%, so NOPAT is 24.91% x (1 - 17.88%) = 20.46% of revenue and grows
3.69% too. Each year the DCF reinvests 9.64% of NOPAT (capex beyond
depreciation) and releases working capital of 3.38% of the extra revenue:

    working capital share = -3.38% x 3.69% / (1.0369 x 20.46%) = -0.59% of NOPAT
    reinvested share R    = 9.64% - 0.59% = 9.05% of NOPAT
    return on new capital = growth / R = 3.69% / 9.05% = 40.7%

That is the identity growth = reinvestment rate x return on new capital,
solved for the return: each dollar the DCF puts back must add 40.7 cents of
NOPAT a year for growth to reach 3.69%. Coca-Cola's median ROIC over its nine
fiscal years 2017 to 2025 is 14.61% (fiscal 2021), and 40.7% / 14.61% = 2.79,
more than twice, so the card warns that the sliders ask for growth the
company's own returns cannot fund. At 14.61% the 9.05% reinvestment funds
only 9.05% x 14.61% = 1.32% growth; 3.69% growth needs 3.69% / 14.61% = 25.3%
of NOPAT reinvested. Either the growth slider is high or the reinvestment
slider low: raising reinvestment to about 25% or lowering growth to about
1.3% makes the two agree.

## Where to see the same figures in the app

Build the warehouse with `python -m equity_desk.refresh --offline`, run
`python -m equity_desk.app` and pick Coca-Cola in the Company view: the
statements and ratios show steps 1 and 2 with each line's tag and accession
number, the valuation snapshot shows step 3, and the DCF card at the bottom
starts on the defaults of step 4, spells out the WACC of step 5 above its
table, shows the grid of step 8 and, under it, the football field with the
EV/EBIT row of step 9 in its bridge table, the terminal value cross-check of
step 14 under it, then the scenario table of step
10 and the tornado of step 11 next to it, then the Projection card with the
FY2026 column of step 13. The DuPont card under the ratios shows step 15,
the last four rows of the ratio table and the Working capital card step
16, and the Return on capital card step 17, whose last paragraph is the
growth check under the DCF's result.
Pick JPMorgan Chase and the
residual income card takes the DCF card's place: its sliders start on the
four assumptions of step 12, the table shows the five years, and the grid
and the price-to-book against the close sit below it.
