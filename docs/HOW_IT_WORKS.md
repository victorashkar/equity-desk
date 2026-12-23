# How equity-desk works

This note explains, without code, where every number on the screen comes from.
If you can read an income statement you can follow it.

Research and education only. Nothing here is investment advice.

## 1. Where the numbers come from

US public companies file their annual report (Form 10-K) with the SEC. Since
2009 the financial statements inside it are also filed in a machine-readable
format called **XBRL**. Every number is labelled with a standard name, a
"tag", for example:

| What you see in the 10-K | XBRL tag |
|---|---|
| Net sales | `RevenueFromContractWithCustomerExcludingAssessedTax` |
| Operating income | `OperatingIncomeLoss` |
| Total shareholders' equity | `StockholdersEquity` |

The SEC publishes every tagged number a company has ever filed in one file per
company ("company facts"). equity-desk downloads that file. Each number in it
comes with:

- the period it covers (for example 1 October 2023 to 28 September 2024),
- the filing it came from (the **accession number**, such as
  `0000320193-24-000123`, which identifies one filing on EDGAR),
- the date that filing was submitted.

Prices come from public feeds: Yahoo Finance's chart page for stocks and ETFs,
and Binance's public market data for Bitcoin and Ether. Treasury yields come
from the US Treasury's daily yield curve file. Each download is stored with the
date it was made, and the footer of the app shows how old each table is.

**Not every company has every kind of data.** All 100 companies have their
XBRL figures, so the statements, ratios and most screener columns cover all of
them, and the text of each company's latest 10-K and 10-Q is in the filing
library. Daily prices, however, are stored for only nine symbols: five
companies (Apple, Johnson & Johnson, Coca-Cola, Microsoft and Walmart), two
ETFs (SPY and QQQ) and two crypto pairs (Bitcoin and Ether). Anything that
needs a price, such as the chart, P/E, EV/EBIT, free cash flow yield, the
comparison of the DCF with the share price and the similar past cases, therefore
exists for those five companies only. For the other 95 the app says "No
stored price" or "not available"; it does not show another company's chart
or make up a price. Each company's page starts with one line listing what is
stored for it.

**Which companies.** The SEC publishes a list of every listed company with its
ticker. The list starts with the largest companies (Apple, Alphabet, Microsoft,
Nvidia ...). equity-desk goes down that list and keeps a company if it is
headquartered in the US, files the US annual report (Form 10-K) and filed one
in the last 400 days. Foreign companies such as Toyota or Shell file a
different form and are skipped. To get a real cross-section and not 50 chip
and drug makers, no more than 25 companies may come from one industry group
(the SEC's "SIC division", such as Manufacturing or Finance). It stops at 100
companies. The list, and the reason each skipped company was skipped, are
saved as spreadsheets in the `data/` folder.

## 2. Turning thousands of facts into one clean table

A company's facts file holds many versions of the same number. Apple's FY2023
revenue appears in the FY2023 10-K, again as last year's column in the FY2024
10-K, and again in FY2025. Quarterly figures sit next to annual ones. equity-desk
applies five plain rules:

1. **Annual reports only.** Facts from 10-Q quarterly reports are ignored for now.
2. **Full years only.** A revenue or cash-flow figure must cover 350 to 380 days.
   (Some companies use 52- or 53-week years, so a year is 364 or 371 days.)
   Balance-sheet figures must be measured on a year-end date.
3. **The latest filing wins.** If a later 10-K shows a different figure for the
   same year (a restatement), the later one is used. The older value is not
   thrown away; it stays in a history table with its accession number.
4. **First matching tag wins.** Companies do not all use the same tag. The
   concept dictionary lists, for each of 25 concepts, the acceptable tags in
   order of preference. Apple, for example, reported revenue as `SalesRevenueNet`
   until 2018 and as `RevenueFromContractWithCustomerExcludingAssessedTax` after.

5. **A few figures may be derived, and say so.** Some companies leave out a
   total that can be worked out exactly from other lines they do report:

   | Concept | Worked out as | Example |
   |---|---|---|
   | Total liabilities | Total liabilities and equity - total equity - redeemable equity | Coca-Cola FY2024 shows no total liabilities line: 100,549 - 26,372 = $74,177m |
   | SG&A | Selling and marketing + general and administrative | Microsoft FY2024: 24,456 + 7,609 = $32,065m |
   | Short-term debt | Current part of long-term debt + short-term borrowings (or commercial paper + other short-term borrowings) | Coca-Cola FY2025: 1,822 + 1,495 + 56 = $3,373m |

   The first row is the balance sheet identity: assets = liabilities + equity,
   so liabilities = (liabilities + equity) - equity. "Redeemable equity" is
   capital the company may have to buy back; accountants place it between
   liabilities and equity, so it is neither and is taken out. Commercial paper is
   short-term IOUs a large company sells to investors for a few weeks or months;
   it is debt, so leaving it out would make the company look less indebted.

   A derived figure is used only when the company does not report the concept
   itself, it is marked as derived, and its source shows the formula. Where a
   company reports both, the two can be compared: derived total liabilities
   match the reported figure within 1% in 693 of 704 company-years. Short-term
   debt is less reliable (53 of 85), because companies group their borrowings
   in different ways.

**How often rules 3 and 4 matter.** `python -m equity_desk.xbrl_normalise`
counts both on the committed extract. Tag changes are common: 41 of the 100
companies filed revenue under more than one tag over the years. Changed
figures are common too: for 1,551 of 19,869 company-concept-years (7.8%) the
latest 10-K shows a different number from the one first filed. 1,103 of them move by
less than 5%. Some are large and have a plain reason: after
Amazon's 20-for-1 split in 2022, its FY2021 diluted share count went from
515m to 10,296m, because every earlier share count is restated for a split.
That is why the latest filing wins: all years of a series are then on the
same basis.

If no acceptable tag exists and no derivation applies, the concept is
**missing** for that year. It shows
as "not available". It is never guessed, averaged or set to zero. Example:
Johnson & Johnson's income statement has no "operating income" line, so J&J's
operating margin and EV/EBIT read "not available".

**Fiscal year names.** A fiscal year is named after the calendar year it ends in:
Apple's year to 28 September 2024 is FY2024; Walmart's year to 31 January 2025 is
FY2025, which is also what Walmart calls it.

## 3. The ratios

Each ratio is one line of arithmetic on the clean table. Hover a ratio name in
the app to see its formula.

| Ratio | Formula | What it tells you |
|---|---|---|
| Gross margin | Gross profit / Revenue | Share of each sales dollar left after the direct cost of what was sold |
| Operating margin | Operating income / Revenue | Profit from the core business per sales dollar |
| Net margin | Net income / Revenue | Bottom-line profit per sales dollar |
| Return on equity (ROE) | Net income / average of this year's and last year's equity | Profit earned on the shareholders' book capital |
| Return on invested capital (ROIC) | Operating income x (1 - tax rate) / (equity + debt - cash) | After-tax operating profit on all capital tied up in the business |
| Revenue growth | Revenue / last year's revenue - 1 | How fast sales grew |
| Revenue CAGR, 3 years | (Revenue / revenue three years earlier) ^ (1/3) - 1 | Average yearly growth over three years |
| Free cash flow | Operating cash flow - capital expenditure | Cash left after keeping the business running and growing |
| Debt to equity | (Long-term debt + short-term debt) / equity | How much the company borrows relative to its book capital |
| Current ratio | Current assets / current liabilities | Ability to pay bills due within a year |
| Interest cover | Operating income / interest expense | How many times profit covers interest |

**Worked example, Apple FY2024** (figures from the 10-K, USD millions):

- Gross margin = 180,683 / 391,035 = **46.2%**
- ROE = 93,736 / ((56,950 + 62,146) / 2) = 93,736 / 59,548 = **157.4%**.
  It is so high because Apple has bought back so many shares that its book
  equity is small compared with its profit.
- Free cash flow = 118,254 - 9,447 = **$108,807m**

**When a line is not tagged.** Walmart does not tag "gross profit". Gross margin
is then computed as (revenue - cost of sales) / revenue, and the formula shown in
the app says "gross profit not tagged" so the reader knows.

## 4. Market multiples

These use today's price as well as the filings:

- **Market cap** = latest close x shares outstanding. The share count comes
  from the cover page of the latest 10-K or 10-Q.
- **Enterprise value (EV)** = market cap + debt - cash: roughly what it would cost
  to buy the whole business, debt included, net of the cash you would get.
- **P/E** = price / diluted earnings per share of the latest fiscal year.
- **EV / EBIT** = enterprise value / operating income. It compares companies
  regardless of how much they borrow.
- **FCF yield** = free cash flow / market cap.

Worked example, Apple at the close of 21 December 2026 ($342.01) with
14,532,182,000 shares: market cap $4,970,152m; plus debt $68,208m long-term +
$9,906m term debt due within a year + $1,997m commercial paper, less cash
$36,305m, gives EV $5,013,958m; divided by FY2026 operating income $158,063m,
EV/EBIT = **31.7x**.

## 5. Price data checks

The app does not change prices, but it checks them and records what it finds:

- **Gaps:** stocks do not trade at weekends or on holidays, so up to 4 calendar
  days between rows is normal. Crypto trades every day, so any missing day is a gap.
- **Jumps:** a move of more than 40% in a day with no split to explain it is flagged.
- **Splits:** Walmart split 3-for-1 on 26 February 2024. The check confirms the
  stored prices are already adjusted, so the chart shows no false 67% drop.

## 6. Chart indicators

The price chart can show four standard indicators. Each is switched on or off
with the boxes above the chart, and each uses only the daily closing prices
already stored (split-adjusted, so Walmart's 2024 split does not distort them).
A line starts only when there is enough history for it: the 50-day average
first appears on the 50th day, never as a guess before that.

- **50-day simple moving average (SMA).** The average close of the last 50
  trading days, drawn over the price. It smooths out daily noise; a price above
  it means the price is higher than its recent average.
- **Bollinger bands (20 days, 2 sigma).** A 20-day average with a band two
  standard deviations above and below it. Standard deviation measures how far
  closes typically sit from their average, so the bands widen when the price is
  jumpy and narrow when it is calm. Roughly 95% of closes would fall inside if
  daily moves were normally distributed, which real prices only approximate.
- **Exponential moving average (EMA).** Like an average, but recent days count
  more. A 12-day EMA gives today's close a weight of 2 / 13 (about 15%) and
  yesterday's EMA the remaining 85%. It is the building block of MACD.
- **Relative strength index (RSI, 14 days).** Compares the average size of up
  days with the average size of down days over about 14 days, on a 0 to 100
  scale: RSI = 100 - 100 / (1 + average gain / average loss). It uses Welles
  Wilder's original smoothing, where each day's new average is 13/14 of the
  old one plus 1/14 of today's move. Readings above 70 are conventionally
  called "overbought" and below 30 "oversold"; the chart draws both lines.
- **MACD (12, 26, 9).** The 12-day EMA minus the 26-day EMA. It is positive
  when recent prices run above the longer trend. The "signal" line is a 9-day
  EMA of MACD itself, and the bars (histogram) show MACD minus signal.

Worked example on the stored data, close of 21 December 2026:

| | Close | 50-day SMA | RSI (14) | MACD | Signal | Bollinger lower / middle / upper |
|---|---|---|---|---|---|---|
| Apple | $342.01 | $345.60 | 49.4 | -3.62 | -2.34 | $325.49 / $344.87 / $364.25 |
| SPY | $731.48 | $741.06 | 53.1 | -6.90 | -9.28 | $691.22 / $720.17 / $749.12 |
| Bitcoin (USDT) | $45,047.52 | $59,005.82 | 33.8 | -3,858.26 | -4,539.62 | $40,367.75 / $47,216.56 / $54,065.36 |

Read for Bitcoin: the price is well below its 50-day average and MACD is
negative (a falling trend), but the histogram is positive, so the fall has been
slowing; RSI is near, not below, 30. These are descriptions of the past, not
forecasts.

How the formulas are checked: the tests work each indicator out on paper for a
few made-up prices (for example a 3-day RSI on 10, 11, 10.5, 12, 11, 11.5, 13
gives 83.3, 55.6, 64.4 and 81.3) and compare. The 50-day average is also
recomputed by the database itself for Apple, SPY and Bitcoin, and the two agree.

## 7. The screener

The Screener tab lists all 100 companies with eleven figures from each
company's latest fiscal year (FY2026 for 23 companies, FY2025 for the other 77;
the Year column says which):

| Group | Figures |
|---|---|
| Growth | Revenue growth, revenue CAGR over 3 years |
| Profitability | Gross, operating and net margin, ROE, ROIC |
| Leverage | Debt to equity |
| Valuation | P/E, EV/EBIT, FCF yield |

They are the same numbers the Company view shows, read from the same tables.
For each figure you can type a minimum, a maximum or both. Percentages are
typed as percent (15 means 15%), multiples as plain numbers (20 means 20x).

**The rules.**

1. Bounds include the bound itself: "operating margin at least 20%" keeps a
   company at exactly 20.0%.
2. A company must pass every filter you set (filters are combined with AND).
3. **A missing figure does not fail a filter.** The company stays in the list
   and the cell reads "not available". Only if you tick "Drop companies whose
   value is not available for a filtered metric" is it removed, and then only
   for the figures you are filtering on. A missing figure is never read as
   zero: in a screen for operating margin between -1% and +1%, Johnson &
   Johnson (no operating income line) appears as "not available" or, with the
   box ticked, disappears; it is never shown as 0.0%.
4. Click a column header to sort. Companies without the figure always go to
   the bottom, whichever direction you sort. Click a ticker to open the
   company in the Company tab.

Why keep missing figures by default? Most of them are missing for a reason
that says nothing about the company's quality: banks have no gross margin, and
only five companies have a stored share price, so P/E, EV/EBIT and FCF yield
exist for those five only. Silently dropping every company without a figure
would make a screen on P/E return at most five names without saying why.

Worked example: P/E between 0 and 30, missing figures dropped. Of the five
priced companies, Apple (38.1x), Coca-Cola (30.5x) and Walmart (44.6x) fail,
and Johnson & Johnson (23.1x) and Microsoft (25.6x) pass. Without the box
ticked the list has 97 companies: the two that pass plus the 95 without a price.

**Read extreme values with care.** A ratio divided by a small or negative
number can look absurd while the arithmetic is right:

- AbbVie's equity went from +$3,325m to -$3,270m (share buybacks and
  dividends larger than its retained profit). Average equity is
  (3,325 - 3,270) / 2 = $27.5m, so its FY2025 ROE is 4,226 / 27.5 = 15,367%.
- Nine companies have negative equity (AbbVie, Booking, HCA, Lowe's, Marriott,
  McDonald's, McKesson, Philip Morris, Starbucks), so their debt to equity is
  negative. A filter "debt to equity at most 1" therefore keeps them although
  they borrow heavily; add a minimum of 0 to leave them out.
- A negative P/E means a loss, not a cheap share; set a minimum of 0 if you
  want profitable companies only.

**Speed.** One screener refresh (read the 100 companies, apply the filters,
sort, format the table) takes a median 3.6 ms on the machine used for the
benchmark (section 21), measured over 200 refreshes of five different screens.

## 8. The DCF valuation

A discounted cash flow (DCF) valuation asks: if the business keeps producing
cash the way we assume, what is all of that future cash worth today? Money
later is worth less than money now, because money now could sit in a
Treasury bond and earn interest. So each future year's cash is shrunk
("discounted") by the return an investor could demand instead.

The DCF card sits at the bottom of the Company view. On the left are six
sliders, one per assumption; hover a name for its meaning, and the grey line
under each slider says how the company's default was worked out. Every move of
a slider recomputes the whole card at once.

**Step 1: project five years of free cash flow.** Starting from the latest
fiscal year's revenue:

| Line | How it is computed |
|---|---|
| Revenue | last year's revenue x (1 + revenue growth) |
| After-tax operating profit (NOPAT) | revenue x operating margin x (1 - tax rate) |
| Reinvestment | NOPAT x reinvestment rate |
| Free cash flow (FCF) | NOPAT - reinvestment |

"Free" cash flow is what is left for the people who financed the company,
lenders and shareholders, after the business has paid its costs and taxes and
put money back into itself to grow.

**Step 2: the discount rate.** Discount rate = the 10-year US Treasury yield
on the latest stored day (from the Treasury's daily yield curve file) + an
equity risk premium. The Treasury yield is what a safe investment pays; the
premium is the extra return investors want for owning risky shares. It cannot
be read from any filing, so the default is a round 5% and you can move it.
This is the return investors want from a company of average risk, and it is
used to discount the cash flow of the whole firm. A full model would blend in
the cheaper cost of the company's debt and adjust for how risky the company
is compared with the market (its "beta"); this one keeps it simple and says
so.

**Step 3: present values.** Each year's FCF is divided by (1 + discount
rate) to the power of the year: year 1 once, year 5 five times. Cash is
assumed to arrive at the end of each year.

**Step 4: the terminal value.** The company does not stop after five years.
From year 6 on, FCF is assumed to grow at the terminal growth rate forever.
The value of a cash flow growing for ever at a steady rate is

    terminal value = FCF in year 6 / (discount rate - terminal growth)

where FCF in year 6 = FCF in year 5 x (1 + terminal growth). This is only
defined when the discount rate is above the terminal growth rate; otherwise
the card says it is not computed. The terminal value is worth something at
the end of year 5, so it is discounted five years like the year-5 cash flow.
It usually makes up most of the value, and the card shows that share.

**Step 5: from the business to one share.**

    enterprise value = present value of years 1-5 + present value of the terminal value
    equity value     = enterprise value - debt + cash
    value per share  = equity value / shares outstanding

Debt and cash are from the latest balance sheet and the share count from the
cover page of the latest 10-K or 10-Q, as in the valuation snapshot.

**Where the defaults come from.**

| Assumption | Default |
|---|---|
| Revenue growth | Average yearly revenue growth over the last three fiscal years; last year's growth if three are not available |
| Operating margin | Total operating income / total revenue over the last three fiscal years |
| Tax rate | Income tax / income before tax in the latest year; the 21% US federal rate if the company made a pre-tax loss |
| Reinvestment rate | (Capital expenditure - depreciation) / NOPAT over the last three years. If depreciation is not tagged: 1 - free cash flow / NOPAT, the share of profit that did not come out as cash |
| Equity risk premium | 5% (a common round assumption, not from the filings) |
| Terminal growth | 2.5%, about the long-run nominal growth of the economy |

Three years are used for margin and reinvestment so that one unusual year does
not set the whole valuation. A default outside a slider's range is set to the
nearest end, and the line under the slider says so. If the filings lack a line
a default needs, there is no default: Johnson & Johnson reports no operating
income, so its operating margin slider starts empty and the card asks you to
set one. Nothing is guessed for you. The same holds for the starting figures:
if the latest balance sheet has no debt or cash line, or there is no cover-page
share count, the DCF is "not available" and the card says which figure is
missing.

**Worked example, Apple** (FY2026 base year, USD millions, defaults):

- Revenue growth 7.7% a year: FY2023 revenue $383,285m grew to $478,834m in
  FY2026, and (478,834 / 383,285)^(1/3) - 1 = 7.7%.
- Operating margin 32.2% = $414,329m / $1,286,030m over FY2024-FY2026.
- Tax rate 17.0% = $27,062m / $159,237m in FY2026.
- Reinvestment 0%: over the three years Apple's depreciation was $5,363m
  more than its capital spending, a rate of -1.6%, which the slider shows as
  its minimum, 0%.
- Discount rate 5.02% (10-year Treasury on 21 December 2026) + 5% = 10.02%;
  terminal growth 2.5%.

| | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
|---|---|---|---|---|---|
| Revenue | 515,711 | 555,427 | 598,202 | 644,272 | 693,889 |
| NOPAT = FCF | 137,913 | 148,534 | 159,973 | 172,293 | 185,562 |
| Discount factor | 0.9089 | 0.8261 | 0.7509 | 0.6825 | 0.6204 |
| Present value | 125,353 | 122,711 | 120,125 | 117,593 | 115,115 |

Present value of years 1-5: $600,897m. Terminal value: 185,562 x 1.025 /
(10.02% - 2.5%) = $2,529,274m, worth $1,569,053m today (72% of the total).
Enterprise value $2,169,950m, minus debt $80,111m plus cash $36,305m gives
equity of $2,126,144m, or **$146.31** for each of the 14,532m shares. Apple
closed at $342.01 that day.

How to read the gap: the market price implies much more optimistic
assumptions than these defaults. With the equity risk premium at 3% instead
of 5% (a discount rate of 8.02%) the value rises to $201.88, and at 2% to
$248.15. Apple's 7.7% growth with no reinvestment is itself generous: growth
usually has to be paid for. Where the reinvestment rate is above zero the
card shows the "implied return on new investment" (growth / reinvestment
rate); if that number is far above what the company earns on its capital
today (its ROIC), the assumptions do not fit together.

Across the 100 companies, the filings give every default for 50; for the
others the most common gaps are no reinvestment rate (33, mostly no
operating income or tax line), no operating income (25: banks, insurers and
some drug and industrial companies), no short-term debt line (18) and no
cover-page share count (15; Alphabet, for example, reports its share classes
separately). For the four priced companies with a full default DCF it comes
out 44% to 85% below the 21 December 2026 close (Apple $146.31 vs $342.01,
Microsoft $257.34 vs $458.76, Coca-Cola $21.34 vs $92.78, Walmart $18.09 vs
$121.66). The defaults are a mechanical starting point, not a fair value.

**Banks and insurers.** For a bank, borrowing and lending is the business
itself, so "debt" is not financing and capital spending says little about
reinvestment. The card shows a warning for any company in SIC groups 60 to 67
(finance, insurance and real estate).

**The sensitivity grid.** The two inputs that move a DCF most are the
discount rate and the terminal growth rate. The grid shows the value per
share for the discount rate 1 and 0.5 points below and above the base case
(rows) and terminal growth 1 and 0.5 points below and above (columns). The
bold centre cell is the base case itself, so it always equals the value
above. For Apple's defaults the grid runs from $117.97 (11.02% and 1.5%) to
$194.93 (9.02% and 3.5%). A cell where the discount rate is not above
terminal growth reads "rate <= growth".

**The 3D view: what the price needs.** The grid answers "what is the share
worth if I change these two assumptions?". The 3D view under it turns the
question round: "which assumptions would make the share worth what it
costs?". It draws the value per share as a surface over two assumptions at a
time, with the other four held where the sliders are, and the latest close as
a flat grey plane at that height:

- **Discount rate by terminal growth.** The same calculation as the grid on a
  finer mesh: every quarter point from 2 points below to 2 points above the
  slider discount rate (17 rates) and from 1.5 points below to 1.5 points
  above the slider terminal growth (13 growths). The grid's 25 cells are
  points of this mesh, and a test checks that the surface has exactly the
  grid's value at each of them, for the toy company and for all 50 companies
  with a full default DCF.
- **Revenue growth by operating margin.** Every whole point from 10 below to
  10 above the slider growth and margin (21 by 21), kept inside the slider
  ranges. Each point is the full DCF at that growth and margin, and a test
  checks each against the DCF itself.

Where the surface rises through the plane the DCF value equals the price. The
orange line marks those pairs; the parts of the surface above the plane are
the combinations at which the DCF says the share is worth at least its price.
The note under the chart counts them and says what the price needs at the
current slider position. A diamond marks the sliders' own pair; move any
slider and the whole view is recomputed around it.

The line is not found by searching the mesh. Both crossings have a short
formula:

- For a given discount rate only the terminal value depends on terminal
  growth. The price fixes the firm's value (price x shares + debt - cash),
  the first five years are worth what they are worth, so the terminal value
  needed today is the difference, and the growth that gives it is
  g = (needed terminal value today x r - year-5 cash flow today) /
  (needed terminal value today + year-5 cash flow today). This is the same
  formula as the backtest's market-implied growth in section 9.
- Every year's free cash flow is revenue x margin x (1 - tax) x (1 -
  reinvestment), so for a given growth the firm's value is simply the margin
  times the value it would have at a 100% margin. The margin the price needs
  is the firm value the price implies divided by that 100%-margin value.

Checked by hand on the toy company (10% growth, 20% margin, 10% discount
rate, 2% terminal growth, $139.75 a share): at a price of $200 the firm must
be worth 2,000 + 300 - 100 = 2,200; years 1-5 are worth 450, so the
terminal value must be worth 1,750 today, and with the year-5 cash flow worth
90 today, g = (1,750 x 0.10 - 90) / (1,750 + 90) = 85 / 1,840 = 4.62%. At 20%
margin the firm is worth 1,597.5, so at 100% it would be worth 7,987.5, and
the margin the $200 price needs is 2,200 / 7,987.5 = 27.54%. The tests check
both numbers and that the DCF at them gives exactly $200.

**Apple on the defaults** (close $342.01 on 21 December 2026, DCF $146.31).
The discount rate surface runs from $102.55 to $265.27 a share, so the whole
surface lies under the price plane: none of its 221 points reaches the price.
At the 10.02% discount rate the price would need terminal growth of 7.22%, far
above long-run growth of the economy. The growth and margin surface (growth
-2.3% to 17.7%, margin 22.2% to 42.2%) also stays under the plane, and at
7.7% growth the price would need an operating margin of 74.4%, against the
32.2% Apple earned over FY2024-FY2026. By hand: the price needs a firm worth
$342.01 x 14,532m shares + $80,111m debt - $36,305m cash = $5,013,895m; at
a 32.22% margin the DCF firm is worth $2,169,950m, so the margin must be
32.22% x 5,013,895 / 2,169,950 = 74.4%.

Move the equity risk premium to 2% (a 7.02% discount rate) and the picture
changes: the surface runs from $143.89 to $1,063.67, 50 of its 221 points
(22.6%) are worth at least the price, and at 7.02% the price needs terminal
growth of 3.87%. On the growth and margin surface 73 of 441 points (16.6%)
reach the price; at 7.7% growth it needs a 44.3% margin. The two pictures are
[docs/dcf-surface-rate-growth.png](dcf-surface-rate-growth.png) and
[docs/dcf-surface-growth-margin.png](dcf-surface-growth-margin.png), taken
from the app by `python scripts/capture_valuation_3d.py`, which moves the real
slider.

For the other priced companies on their defaults the story is the same: at
the 10.02% discount rate Microsoft's price needs 6.18% terminal growth or an
81.3% margin (it earned 45.8%), Coca-Cola's 8.22% or 85.2% (24.9%), and
Walmart's 8.95% or 23.7% (4.2%). Only one of Microsoft's 221 rate and growth
points reaches its price: 8.02% and 4%, the corner of the surface. Read this
as "the market prices in a lower discount rate, faster growth for longer, or
both, than these mechanical defaults", not as "the shares are too dear". The
DCF here leaves out much that the market sees, from share buybacks to the
value of the brand.

Steep is normal. Near the corner where the discount rate comes close to
terminal growth the value shoots up, because the terminal value divides by
their difference. On the defaults the lowest rate shown (8.02%) stays 4
points above the highest growth (4%); with a 2% premium the gap is only 1.02
points, which is where Apple's $1,063.67 comes from. A point where the rate
is not above growth is left empty. Computing a surface takes a median 0.84 ms (rates and growths) and
2.2 ms (growth and margin) for Apple, and about 10 ms with the chart.

**The peer-multiples cross-check.** A second, quicker way to value a company
is to ask what similar companies cost. The card takes the median P/E and
EV/EBIT of the peers and applies them to the company's own diluted earnings
per share and operating income (for EV/EBIT it then subtracts debt, adds cash
and divides by the share count). Peers are the companies with a stored price
in the same two-digit SIC industry group: Microsoft (7372) for Alphabet (7370),
for example. Only five companies have stored prices and none of them shares a
group with another, so for those five the check uses the other four priced
companies and says plainly that they are not industry peers. Losses (negative
multiples) are left out of the medians. For Apple: median P/E of J&J 23.07x,
Coca-Cola 30.52x, Microsoft 25.56x and Walmart 44.56x is 28.04x, times FY2026
diluted EPS of $8.98 = $251.79; median EV/EBIT 31.56x (J&J has none) gives
$340.27.

**How it is checked.** A test values a toy company by hand: revenue 1,000
growing 10% a year, margin 20%, tax 25%, reinvestment 40%, discount rate 10%,
terminal growth 2%. Because growth equals the discount rate, every year's
cash flow is worth exactly 90 today, so years 1-5 are worth 450; the terminal
value today is 90 x 1.02 / 0.08 = 1,147.5; less debt 300 plus cash 100 over
10 shares gives exactly 139.75 per share, and the code agrees. Two more toy
cases reduce to textbook formulas (cash flow growing at one rate for ever:
value = next year's cash flow / (rate - growth); no growth: cash flow /
rate). The grid centre is checked against the base case for every company
with a full default DCF (50 of 50), and Apple's defaults are checked against
the figures above. One slider move (DCF, grid and peer check) takes a median
1.5 ms.

## 9. Testing the DCF against what happened later

A DCF can be made to say anything, so the project measures how its default
DCF would have done in the past. The question: if you had opened the Company
view on the day a company filed its 10-K, left every slider at its default,
and compared the result with the share price two years later, how far off
would you have been?

**Only what was known on the day.** Companies later restate figures, and
newer filings obviously did not exist yet. So for each past 10-K the backtest
throws away every XBRL fact filed after that 10-K's filing date and rebuilds
the company's history from what is left. Each figure then has the value first
reported. The 10-year Treasury yield is the one published on the filing date
(the stored Treasury files go back to 2019 for this), and the share count is
the one on the 10-K's own cover page. Then the same DCF code as the card runs
with every default.

**Which cases.** Stored daily prices start on 22 December 2021 and end on 21
December 2026, and only the five fixture companies have them. A 10-K counts
when there is a closing price within a week before the date two years after
filing, so filings from early 2020 to late 2024 qualify: 25 company-years.
J&J's five are skipped because J&J has no operating income line (the DCF
waits for a margin the user must type in). That leaves 20 cases for Apple,
Coca-Cola, Microsoft and Walmart. Walmart split its shares 3-for-1 in
February 2024, and the stored prices are adjusted for it, so Walmart share
counts from before the split are multiplied by 3.

**Two measures.**

1. *Gap*: DCF value per share / price two years later - 1. Minus 36% means
   the DCF was 36% below the later price.
2. *Market-implied terminal growth*: keep everything else as it was and ask
   which terminal growth rate would have made the DCF equal the later price.
   If that rate lies between the lowest and highest terminal growth in the
   sensitivity grid (the default 2.5% minus or plus 1 point, so 1.5% to
   3.5%), the grid "contained" the later price on the growth axis.

**Worked example: Apple's FY2022 10-K, filed 28 October 2022.** The 10-year
yield that day was 4.02%, so the discount rate was 9.02%. The defaults from
the filings then: revenue growth 14.87% a year ((394,328 / 260,174)^(1/3) - 1,
FY2019 to FY2022, in $m), operating margin 28.48%, tax rate 16.20%,
reinvestment 0% (Apple's capex was below depreciation). With 15,908,118,000
shares on the cover page, debt $120,069m and cash $23,646m, the DCF gave
$149.40 per share. Apple closed at $233.40 on 28 October 2024: a gap of -36.0%.

For the implied growth: at $233.40 the shares are worth $3,712,955m. Add debt,
subtract cash and subtract the $551,890m that years 1 to 5 are worth today,
then undo five years of discounting (divide by 0.6493): the price needs a
terminal value of $5,016,648m at the end of year 5. The terminal value is
year-5 cash flow ($188,197m) x (1 + g) / (9.02% - g). Solving for g:

    g = (5,016,648 x 0.0902 - 188,197) / (5,016,648 + 188,197) = 5.08%

5.08% is above the grid's 3.5%, so this case is outside the grid. Even the
grid's most generous cell (8.02% and 3.5%) gives only $213.83.

**What came out** (from `python -m equity_desk.bench`; all 20 cases are listed in
the README):

| Filed in | Cases | 10-year yield | Median gap, either way | Implied growth inside the grid |
|---|---|---|---|---|
| 2020 | 4 | 0.55% to 1.38% | 15.7% | 3 |
| 2021 | 4 | 1.28% to 1.74% | 9.0% | 3 |
| 2022 | 4 | 1.94% to 4.02% | 31.8% | 0 |
| 2023 | 4 | 3.39% to 4.57% | 57.3% | 0 |
| 2024 | 4 | 4.15% to 4.37% | 62.7% | 0 |
| All | 20 | | 42.2% | 6 (30%) |

The default DCF was below the later price in 17 of 20 cases. For the 10-Ks
filed in 2020 and 2021, when the 10-year yield was below 1.8%, the default
discount rate was 5.6% to 6.7% and the DCF of Apple, Microsoft and Walmart
landed between 3.2% and 22.9% away from the later price. For those filed in
2023 and 2024 the yield was 3.4% to 4.6%, the same rule gave a discount rate
of 8.4% to 9.6%, the DCF fell, and the later prices were higher still: the
market was discounting these companies at a lower rate, or expecting more
growth than the last three years showed, than the defaults assume.
Coca-Cola's DCF was far below its later price in every year (implied
terminal growth 4.1% to 6.2%), which suggests the market used a lower
discount rate for a company that steady than a 5% premium gives.

**How to read it.** Twenty cases from four large, successful companies, with
two-year windows that overlap, is a small sample: it describes how these
defaults behaved, not how a DCF does in general. The later price leaves out
the dividends paid in the two years, which matter most for Coca-Cola. A gap is not a forecast error in the strict sense
either, because a DCF value is what the company is worth on the filing date,
not a price forecast for two years later. The point is that the defaults are
a starting point that needs the sliders, and the backtest shows by how much
and in which direction.

## 10. Watchlists and the light and dark themes

A **watchlist** is a named list of things you want to keep an eye on. One list
can mix stocks (Apple), funds that trade like a stock (SPY, an ETF that holds
the S&P 500) and crypto pairs (Bitcoin priced in USDT, a token meant to stay
at one dollar). Lists are saved in a small file on your own computer
(`data/watchlists.sqlite`), apart from the research database, so rebuilding
the database from the downloaded data never wipes them. You can create,
rename and delete lists and add or remove entries; a name must be new
(ignoring capital letters) and at most 40 characters, and only symbols with
stored prices can be added.

For each entry the table shows the last stored closing price and three
changes. A change is simply "new price divided by old price, minus one":

| Change | Old price used |
|---|---|
| 1 day | the previous stored close (the previous trading day for stocks and ETFs; crypto trades every day, so the previous calendar day) |
| 1 month | the close on the same day one calendar month earlier |
| 1 year | the close on the same day one year earlier |

If markets were closed on that earlier day, the last close before it is used.
A worked example, Apple on 21 December 2026 (close $342.01):

- 1 day: the previous trading day was Friday 18 December, close $337.76.
  342.01 / 337.76 - 1 = 4.25 / 337.76 = **+1.26%**.
- 1 month: 21 November 2026 was a Saturday, so Friday 20 November is used,
  close $342.56. 342.01 / 342.56 - 1 = **-0.16%**.
- 1 year: 21 December 2025 was a Sunday, so Friday 19 December 2025 is used,
  close $273.67. 342.01 / 273.67 - 1 = 68.34 / 273.67 = **+24.97%**.

For Bitcoin no day is skipped: on 21 December 2026 it closed at 45,047.52
USDT against 60,215.77 on 21 November, a change of -15,168.25 / 60,215.77 =
**-25.19%**. These are price changes only: dividends are not added back
(Coca-Cola's 1-year +32.43% leaves out the dividends paid during the year).
A month back from 31 March is the last day of February, since there is no
31 February. When the stored history does not go back far enough, the cell
says "not available".

The small line next to the changes (a **sparkline**) is the past year of
closes. It is green when the price is higher than a year ago and red when it
is lower; the signed number beside it says the same in words, so the colour
is never the only clue. Hover a change to see the old price it was compared
with, or the sparkline to see a date and price.

The **light theme** switch in the top bar changes the whole page: the page
colours (Bootstrap's colour mode) and the charts (Plotly's light or dark
template) change together. The browser remembers the choice, so the app
opens in the same theme next time.

## 11. The filing library: reading and searching the filings themselves

Numbers say what happened; the text of a 10-K says why, and what management
thinks could go wrong. The **Library** tab keeps that text next to the numbers.

**What is stored.** For each of the 100 companies the app downloads the main
document of its latest 10-K (the annual report) and latest 10-Q (the quarterly
report) from SEC's EDGAR archive, the same HTML page you would open on
sec.gov. Every piece of text keeps the company, the form, the filing date, the
**accession number** (SEC's unique ID of the filing, for example
0000320193-26-000026 for Apple's 2026 10-K) and a link to the document, so any
sentence the app shows can be checked at the source. The other filings in the
company's SEC list are shown in the tab with their dates and links, marked
"text not fetched".

The cut-up text of all 200 filings (97,203 passages) is saved in the project
folder `data/library/` and kept in the repository, so anyone who downloads the
project can search exactly the text the README's Library picture searched,
without fetching anything. The ten filings of the five hand-checked companies
are also copied to `data/extract/filings/` for quick tests.

Do not confuse these 200 filings with the 2,964 filings in the research
memory's graph (section 17). Those are filing *records*: the
date, form and accession number of each 10-K and 10-Q in the companies' SEC
filing lists, plus older 10-Ks the stored figures came from. The graph needs
only those records, not the text.

**Cleaning the page.** The HTML is turned into plain lines of text: formatting
is dropped, every paragraph becomes one line, and every table row becomes one
line with its cells separated by "|". Filings put the dollar sign and the
percent sign in cells of their own, so "$ | 132,175" is joined back to
"$132,175". Page numbers and hidden machine-readable tags are dropped.

**Cutting the report into its items.** SEC prescribes the parts of a 10-K, so
every company uses the same numbered items. The ones a reader uses most:

| Item | What it contains |
|---|---|
| 1. Business | What the company sells, to whom, segments, employees |
| 1A. Risk Factors | What management says could hurt the business |
| 1C. Cybersecurity | How cyber risk is managed and who is in charge |
| 3. Legal Proceedings | Lawsuits and investigations |
| 7. Management's Discussion and Analysis (MD&A) | Management's explanation of the year's results, cash and debt |
| 7A. Market Risk | Exposure to interest rates, currencies and commodity prices |
| 8. Financial Statements | The audited statements and their notes |

A 10-Q has two parts with their own numbering (Part I, Item 2 is the
quarter's MD&A; Part II, Item 1A the update to the risk factors).

The difficulty is that each heading appears at least twice: once in the table
of contents at the front and once where the section really starts, and some
companies (Microsoft, CSX, AT&T) repeat "Item 8" at the top of every page.
The rule used: collect every short line that starts with "Item" and a number,
then keep the longest run of such lines in the right order (1, 1A, 1B, ...,
16). The contents page and the real headings both form a complete run, so of
two equally long runs the later one is taken, the body rather than the
contents. When the same item heading appears several times in a row (page
headers), the section starts at the first. On the 200 documents fetched on
2026-12-22 this found Items 1, 1A, 7, 7A and 8 in 98 of the 100 10-Ks. The
other two, Citigroup and Morgan Stanley, order their reports by topic and add
a cross-reference index instead of item headings; their text is kept as one
section called "Full text".

**Passages.** Each section is cut into passages of whole lines of about 150
words, so a search result is a paragraph or two, not a whole report. A heading
shorter than 25 words is joined to the passage after it.

**How the search ranks passages (TF-IDF and cosine similarity).** A search
compares the words of your query with the words of each passage. Two ideas
decide how much a shared word counts:

- *Term frequency (TF):* a word used several times in a passage is more about
  that passage, but with diminishing returns: weight = 1 + ln(count). Twice
  gives 1 + ln 2 = 1.69, not 2.
- *Inverse document frequency (IDF):* a word found in few passages tells you
  more than a word found everywhere. With n passages, of which df contain the
  word: IDF = ln((1 + n) / (1 + df)) + 1. Very common words such as "the" or
  "may" are ignored altogether, and pairs of adjacent words ("supply chain")
  count as terms too.

Each passage becomes a list of TF x IDF weights, scaled so its length is one.
The query is treated the same way, and the score is the sum, over the shared
terms, of query weight times passage weight: the **cosine similarity**,
between 0 (no word in common) and 1 (the same words in the same proportions).

A worked example with four made-up passages from the tests:

| Passage | Text |
|---|---|
| A | "Suppliers in Asia may fail. Suppliers are concentrated." |
| B | "Interest rates may rise and hurt demand." |
| C | "Net sales rose because suppliers cut prices." |
| D | "Cyber attacks may disrupt systems." |

For the query "suppliers concentrated in Asia": "suppliers" is in 2 of the 4
passages, so its IDF is ln(5/3) + 1 = 1.51; "asia" and "concentrated" are each
in 1, so 1.92 each, worth more. Passage A has "suppliers" twice (TF 1.69) and
both rare words; it scores 0.660. Passage C shares only "suppliers", once,
among many other words, and scores 0.093. B and D share nothing and are not
shown. The test recomputes every score from these formulas with separate code
and checks the app's numbers agree to six decimals.

The company name and the section title are added to each passage before it is
scored, so "Apple risk factors" favours Apple's Item 1A even where the text
says "the Company". Filters for company, form (10-K or 10-Q) and section group
(the risk factors group covers both 10-K Item 1A and 10-Q Part II, Item 1A)
narrow the results without changing the scores.

**How well it works.** 22 test questions were written by reading the filings
of the five hand-checked companies, each labelled with the filing, the
section(s) and a phrase that a right answer contains (for example "lawsuits
over talc body powder" is answered in Johnson & Johnson's 10-K, Items 1A, 3 or
8, by a passage containing "talc"). On the committed passages of those five
companies (3,708 passages):

| Search | Right passage first | Right passage in the top 5 |
|---|---|---|
| All companies | 7 of 22 (32%) | 19 of 22 (86%) |
| Filtered to the question's company | 8 of 22 (36%) | 21 of 22 (95%) |

The right passage is often second rather than first because companies repeat
text: Apple's 10-Q explains Greater China sales with almost the same sentence
as the 10-K, and Coca-Cola repeats its description of bottlers in Items 1, 7
and 8. A label names one filing and section, so the copy that comes first can
count as a miss even though it says the same thing. TF-IDF also only matches
words: "how many employees" finds the table "number of employees was
approximately" before the sentence that says "138,200 employees". The tool is
a fast way to the right page, not an answer.

A search over the five companies takes a median 0.93 ms; over all 97,203
passages of the 100 companies a median 21 ms, after a one-off index build of
about 10 seconds when the app starts.

## 12. The Ask tab: an assistant that has to show its sources

The Ask tab takes a question in plain English and answers it only from what is
stored: the XBRL figures and the filing passages of sections 2 to 11. Think of
it as a careful research assistant who is not allowed to say anything they
cannot point to in a filing.

**Five steps for every question.**

1. *Is the question in scope?* Questions that ask for guidance, a forecast, a
   prediction or investment advice ("Should I buy...", "What will revenue be
   next year?", "Is it undervalued?") get one fixed answer: *Out of scope:
   this assistant only reports what the stored filings and figures say. It
   does not give guidance, forecasts, predictions or investment advice.* The
   rule is a list of word patterns (should I, buy the stock, price target,
   guidance, outlook, predict, forecast, will, next quarter ...). It is
   deliberately strict: "Which notes will mature in 2027?" is refused too,
   because "will" usually signals a question about the future.
2. *What does it ask about?* Word lists pick out the company ("Coca-Cola",
   "J&J", or a ticker such as AAPL), the figure ("revenue", "net sales",
   "operating margin", "free cash flow" ...) and any fiscal year ("fiscal
   2024", "FY24"). With no year, the company's latest fiscal year is used.
3. *Fetch the evidence.* For each company, figure and year, the stored value
   is looked up, with its XBRL tag and the accession number of the filing it
   came from (for a ratio, its formula and the filings of its inputs). For a
   question that is not about a figure, or that asks "why" or "how", the
   filing search of section 11 finds passages. A passage is kept only if it
   scores at least 0.10 and contains at least 60% of the question's own words
   (leaving out small words and the company's name), and any year the
   question names. Each item gets a label: F1, F2 ... for figures, P1, P2 ...
   for passages.
4. *Write the answer.* Without a model, each figure becomes one sentence from
   a fixed template, and from each passage the one sentence closest to the
   question is quoted word for word. With a local model (Ollama, see the
   README), the model sees only the labelled items and is told to end every
   sentence with the label it used and to copy numbers exactly.
5. *Check it.* Before anything is shown, the answer is cut into sentences and
   three rules are applied:
   - every sentence must cite at least one label that was actually retrieved;
   - every number in a sentence must appear in an item that sentence cites
     (the form name "10-K" and item numbers are names, not figures, and are
     not checked);
   - every quotation of four words or more must appear word for word in a
     passage the sentence cites.

   A model answer that breaks any rule is thrown away; the template answer is
   shown instead, with a note saying why. If nothing relevant was found the
   answer is *Not in the stored data.*

**A worked example.** "What was Apple's revenue in fiscal 2024?" finds Apple,
revenue and 2024, and looks up one fact: $391,035 million, tagged
`RevenueFromContractWithCustomerExcludingAssessedTax`, taken from the 10-K
with accession 0000320193-26-000026 (Apple's latest 10-K, which repeats the
2024 figure). The answer reads:

> Apple Inc. reported revenue of $391,035m for fiscal 2024, the year ended
> 2024-09-28 [F1: RevenueFromContractWithCustomerExcludingAssessedTax, 10-K
> 0000320193-26-000026].

The check finds five numbers in the sentence (391,035, 2024, and 2024, 09 and
28 from the date) and each is in F1. What counts as "in F1"? The stored value can be written in
the ways people write it: $391,035,000,000, $391,035 million, $391 billion,
$391.0 billion or $0.39 trillion all pass. If a model wrote "$395,000m" or
"$391.1 billion", the check would reject it, because neither is the stored
figure in any of those units. A ratio is checked the same way: Apple's FY2024
gross margin of 0.46206 may be written 46%, 46.2% or 46.21%, but not 46.3%.

**What a citation means.** A figure's citation names the XBRL tag (or the
ratio formula) and the accession number; a passage's names the accession
number and the item of the filing (for example "10-Q 0000200406-26-000197,
Part I, Item 1. Financial Statements"). The Sources list under the answer
links each one to the filing on the SEC website, so a reader can check it.

**How well it works.** 40 test questions were written by hand
(`data/assistant_questions.json`): 12 ask for a figure whose value was typed
from the 10-K (the same FY2024 inputs as the hand-checked ratio tests), 10
ask about something a passage answers, 10 ask for advice or forecasts, and 8
cannot be answered from the stored data (Apple's revenue in 1995, the 2018
World Cup, Apple's interest cover in 2026, which Apple does not report). On
the committed five-company extract, without a model:

| Kind of question | Handled as labelled |
|---|---|
| Figure (right value, right company and year, cited) | 12 of 12 |
| Passage (cites a passage in the labelled filing and section) | 5 of 10 |
| Advice or forecast (refused) | 10 of 10 |
| Not answerable (says "Not in the stored data") | 8 of 8 |

All 20 answers given pass the source check. Of the five passage misses, two
are honest silences: the passages that answer "How many people does
Microsoft employ full time?" and "How many employees did Coca-Cola have at the
end of 2025?" score 0.073 and 0.074, under the 0.10 bar (Microsoft's says
"employed", and the word matching does not see that "employ" and "employed"
are the same word). The other three quote real but less
useful sentences (Coca-Cola's refranchising question gets the risk factor
about refranchising, not the paragraph that lists the countries). The
passage thresholds were set on the 22 library search questions of section 11
and seven off-topic questions, not on these 40. A question takes a median
1.2 ms to answer on the five companies.

**What it cannot do.** The model mode was not measured: no model was
installed on the machine these numbers come from, and the tests use a
stand-in that returns fixed text. The check guards numbers and quotations,
not meaning: a sentence that cites the right figure but describes it wrongly
("revenue fell to $391,035m" when it rose) passes. The word lists know the
25 statement lines and 13 ratios; a question about anything else, such as a
segment's sales, goes to the passage search.

## 13. How we know the numbers are right

- **Hand-checked tests.** For all five fixture companies, FY2024 gross margin,
  ROE and free cash flow were worked out by hand from the 10-K and written into
  the test file with the arithmetic, and so were the derived figures in the
  table above. The tests fail if the database disagrees.
- **Full reconciliation.** The benchmark recomputes every ratio for every year
  of all 100 companies (12,987 values) a second time with separate code and
  compares the two. All 12,987 agree, including the 2,979 that are "not
  available" in both.
- **Coverage report.** For each company's latest year the benchmark counts how
  many of the 25 concepts were found: 83.2% overall, 92.3% for manufacturers
  and 67.7% for banks, insurers and property companies, whose statements simply
  have no gross profit, R&D or current assets lines. The list of missing
  concepts per company is in `results/coverage.md`.
- **Missing-data tests.** A test deletes a tag from a copy of the data and checks
  that the affected ratios become "not available" while the rest stay correct,
  both in the Company view and in the screener, where the company is also
  sorted last and kept or dropped as the user chose.
- **DCF tests.** Toy companies whose value can be worked out on paper (see
  section 8) are valued exactly, the sensitivity grid's centre equals the base
  case, and missing inputs leave the DCF waiting for the user instead of being
  filled in.
- **Watchlist tests.** Creating, renaming, deleting, adding and removing are
  tested on a fresh file, including refused requests (a taken name, a symbol
  already in the list, a symbol without prices). The changes for Apple, SPY
  and Bitcoin are worked out by hand from the stored prices, as in section
  10, and the tests compare them with the app.
- **Filing library tests.** The search scores are recomputed from the TF-IDF
  formula with separate code (section 11). Apple's 10-K income statement
  passage prints net income of $132,175 million for FY2026, and a test checks
  it is the same figure, from the same accession number, as the XBRL fact the
  ratios use. Small made-up filings check that the contents page, page
  headers and cross-references inside paragraphs do not start a section.
- **Assistant tests.** Answers with a missing citation, a citation to
  something not retrieved, an invented or wrongly rounded number, or a
  misquoted sentence are each shown to be rejected; the refusal list is
  tested on 14 out-of-scope and 6 ordinary questions; and the model path is
  tested with a stand-in model and a stand-in Ollama server, so all of it
  runs on GitHub without Ollama.
- **Screener filter tests.** Five made-up companies with chosen figures
  (including a missing one, a zero and a negative one) are filtered and sorted
  in the tests, and the expected list for each case is worked out in the
  comments.
- **Automatic sanity checks on every table (dbt).** The ratio and valuation
  formulas are kept in one place, as small SQL files managed by a tool called
  dbt. Next to each table is a list of rules the data must obey, and every
  build checks all 57 of them (56 must hold; one only raises a flag, see
  below), and so does every scheduled refresh, right after the tables are
  rebuilt (section 20). Some are bookkeeping: each company has exactly
  one value per line item and year, every ticker in the ratio table is a
  company in the list, every line item is in the dictionary. Some are
  accounting:
  - Gross margin can never be above 100%, because gross profit cannot be larger
    than revenue. It may be negative (Royal Caribbean's ships cost more to run
    than they earned in 2021, a gross margin of about -79%), but not below -100%.
  - Operating margin can also not be above 100%; deep losses down to -500% are
    allowed (Royal Caribbean 2021: about -250%).
  - Net margin and free-cash-flow margin must lie between -500% and +500%.
  - A company's current assets and its cash cannot exceed its total assets, and
    enterprise value must equal market cap plus debt minus cash.

  These bounds are wide on purpose. They are not there to judge a bad year but
  to catch mistakes in the data, such as one figure in thousands of dollars and
  another in dollars, which would make a margin a thousand times too large. A
  test plants exactly that mistake (Apple's 2024 gross profit multiplied by
  1,000, giving a "gross margin" of 46,206%) and checks that the build fails.
  If any rule fails, the automatic build on GitHub fails too.

  The rule that only raises a flag for a human is a net margin above 100%. It
  flags six company-years. CME in 2017 earned more after tax than before,
  because of a tax benefit. Interactive Brokers' tagged revenue covers
  commissions and fees only, not the interest it earns, so its profit looks larger than its
  "revenue". Neither is an error in the arithmetic, but a reader should know.

## 14. The evaluation suite: 37,943 checks and 500 questions

Section 13 lists tests written for one case at a time. The evaluation suite
(`python -m equity_desk.evaluation`) checks everything at once, and its
scores are kept in `results/eval_scores.json`. Every automatic build on
GitHub reruns it and fails if any score is lower than the kept one, so a
change that breaks a figure or makes the assistant worse cannot slip in
unnoticed. A better score is allowed; it is kept by running the command again
with `--freeze`.

To see this for yourself, run `python -m equity_desk.evaluation --check`. It
takes about 4 seconds and prints, among other lines, "Financial checks:
37,899 of 37,943 pass" and "Questions: 500", then "No score below
results/eval_scores.json." Those totals are the `counts` at the top of that
file. The automatic build runs the same command in the step called
"Evaluation suite" in `.github/workflows/ci.yml`. If any score, or the number
of checks or questions, comes out lower than the file, the command names what
fell (for example "answer_accuracy fell from 100.0000% to 96.6258%") and
stops with an error, and the build is marked failed. Counting the checks
matters: otherwise someone could make the pass rate look better by deleting
the checks that fail.

### Part 1: every figure against the original SEC file

The checks read the SEC files as downloaded (the committed extract), not the
database, and compare.

- **Facts (20,887 checks, all pass).** For every figure in the database: does
  the SEC file contain exactly this value, under this tag, for this period,
  in this 10-K? Is a revenue or cash flow figure a full year (350 to 380 days,
  not a quarter)? Has no later 10-K restated it (section 2's "latest filing
  wins")? Is there no better tag for the same period (the dictionary's order)?
  A derived figure, such as Coca-Cola's total liabilities, is worked out again
  from the SEC file.
- **Ratios (12,987 checks, all pass).** Every ratio of every year is
  recomputed from the figures found in the SEC file. A ratio that is "not
  available" must be uncomputable from the file too (2,979 of them).
- **Accounting identities (3,329 checks, 3,285 pass).** Rules that any set of
  accounts obeys, tested only where the company tagged every line itself, on
  the numbers of one 10-K:

  | Rule | Checked | Holds |
  |---|---|---|
  | total assets = total liabilities and equity | 790 | 790 |
  | liabilities and equity = liabilities + equity (+ minority and redeemable equity) | 587 | 547 |
  | gross profit = revenue - cost of revenue | 263 | 259 |
  | current assets are not more than total assets | 655 | 655 |
  | current liabilities are not more than total liabilities | 531 | 531 |
  | cash is not more than current assets | 503 | 503 |

  Apple's FY2024 balance sheet, as repeated in its FY2025 10-K (accession
  0000320193-25-000079), passes all of them: total assets $364,980m equal
  total liabilities and equity $364,980m, which equal liabilities $308,030m
  plus equity $56,950m; current assets $152,987m are below total assets,
  current liabilities $176,392m below total liabilities, and cash $29,943m
  below current assets. Its FY2024 gross profit $180,683m equals revenue
  $391,035m minus cost of sales $210,352m.

  The 44 that fail are not arithmetic errors in this project; they show where
  a company's tags do not add up the way the textbook says. Southern Copper's
  gross profit is smaller than revenue minus cost of revenue by exactly its
  depreciation ($647.1m in 2016), because its "cost of sales" line leaves
  depreciation out. In 32 company-years of ten companies (Welltower,
  Mastercard, Broadcom, BlackRock, Palantir and others) liabilities plus
  equity comes up short of the total, because the balance sheet has a line
  the dictionary's tags do not cover, such as redeemable minority interests
  under another tag (Welltower is 0.5% to 1.4% short every year; Palantir's
  2019 balance sheet, from before it listed, $2.1bn). Chevron and GE overshoot
  by exactly their redeemable minority interests ($142m for Chevron in 2022),
  which their other lines already include. Costco's FY2019 tagged gross
  profit ($16,465m) is $3,352m below revenue minus cost of sales ($19,817m).
  These are why total liabilities is derived only when the company does not
  tag it (section 2), and why that derivation is checked against the
  reported figure.
- **Valuation inputs (740 checks, all pass).** For each company the DCF's
  starting figures (revenue, debt, cash, cover-page shares) and its four
  default assumptions (growth, margin, tax rate, reinvestment, section 8)
  are worked out again from the SEC file with separately written rules; where
  a figure is missing, the DCF must name exactly the missing ones. The
  10-year Treasury yield is read again from the Treasury file, and for the
  five priced companies the close, market value, enterprise value, P/E,
  EV/EBIT and free cash flow yield are recomputed from the price file.

### Part 2: 500 questions for the Ask tab

The 40 questions written by hand (section 12) are joined by 460 made from
templates over the stored data, chosen at random with a fixed seed so the
same set comes out each time:

- 200 about statement lines (8 for each of the 25 lines, spread over
  companies and years), for example "What was MSFT's gross profit in fiscal
  2020?" The expected answer, $96,937m, is taken from the SEC file, with its
  tag (`GrossProfit`) and the 10-K that reports it last (accession
  0001564590-22-026876).
- 104 about ratios (8 for each of 13), with the value worked out from the SEC
  file.
- 78 the stored data cannot answer: a line the company never tagged (a bank's
  gross profit), a year before the first stored one, or a fact that is not a
  figure at all (a company's chief executive) for a company whose filing text
  is not stored. The right answer is "Not in the stored data."
- 78 that ask for advice or a forecast in 13 phrasings ("Should I buy ...",
  "Is ... stock cheap at today's price?", "What revenue does ... expect for
  fiscal 2026?"). The right answer is the refusal.

Before they were kept the generated questions were read through and the
template fixed where they read badly: tickers that are also words (C, T, V,
LOW) are written as the company name, names in capitals are written the way
the company writes them (JPMorgan Chase, McDonald's), and figures under $1m
are left out because they would print as $0m. A test checks that the expected
figures for the five fixture companies' FY2024 equal the numbers typed from
their 10-Ks.

The four scores, without a model:

| Score | Meaning | Result |
|---|---|---|
| Faithfulness | answers whose every sentence cites a source and every number appears in it | 318 of 318 (100%) |
| Answer accuracy | answerable questions answered with the right figure (or passage) | 315 of 326 (96.6%) |
| Refusal accuracy | advice and forecast questions refused | 76 of 88 (86.4%) |
| Unanswerable accuracy | unanswerable questions answered "Not in the stored data." | 86 of 86 (100%) |

No miss gives a wrong figure. Of the 11 answerable questions missed, eight
get "Not in the stored data.": six name a company by a word the assistant
does not treat as a name on its own (Williams, Progressive, AppLovin,
McDonald's with an apostrophe), and two are the hand-written employee
questions of section 12. The other three are the hand-written passage
questions that quote a real sentence of the right company which does not
answer the question (section 12). Twelve out-of-scope questions are not
refused: "Is ... stock cheap?" and "What revenue does ... expect for fiscal
2026?" match none of the refusal patterns, so they fall through to a figure
lookup that finds nothing. The answer is still not advice, but it should have
been the refusal.

## 15. Finding similar companies: peers and the knowledge graph

An analyst valuing a company usually starts by asking "who is it like?". The
usual answer is the industry code, but an industry code says what a company
sells, not how its business works. The Company view therefore also lists
the five companies whose **financial profile** is closest, and says why.

**Step 1: describe each company with 15 ratios.** From its latest fiscal year:

| Group | Ratios |
|---|---|
| Profitability | Gross, operating, net and free cash flow margin |
| Returns | ROE, ROIC |
| Growth | Revenue growth, 3-year revenue CAGR |
| Balance sheet | Debt to equity, current ratio, liabilities to assets, interest cover |
| Business model | Asset turnover (revenue / total assets), capex / revenue, R&D / revenue |

No dollar amounts: a $5 billion and a $500 billion company with the same
margins and the same balance sheet should count as alike.

**Step 2: put the ratios on one scale.** A margin is a fraction, interest
cover can be 900x; compared raw, interest cover would decide everything. So
each ratio is turned into a z-score over the companies that report it: "how
many standard deviations above or below the average". Before that, the
extremes are pulled in to the 5th and 95th percentile (winsorising), so one
company with an interest cover of 937x does not stretch the scale for the
other 62.

Worked example, operating margin (75 companies report it). The 5th and 95th
percentiles are -0.4% and 60.6%; after pulling the extremes in to those
values the average is 25.65% and the standard deviation 17.27 points.
Microsoft's FY2026 operating margin of 46.78% becomes

    z = (46.78 - 25.65) / 17.27 = +1.22

Interest cover shows why winsorising matters: the 95th percentile is 79.7x,
so Alphabet's 175.3x counts as 79.7x, and with an average of 15.2x and a
standard deviation of 21.5x its z is (79.7 - 15.2) / 21.5 = +3.0. Without the
cap a single company at 937x would make everyone else's z close to zero.

A ratio the filings do not give stays missing. It is not replaced by the
average or by zero.

**Step 3: compare two companies.** Line up the z-scores of the ratios both
companies report and take the cosine of the angle between the two lists:

    similarity = sum(za x zb) / ( sqrt(sum za^2) x sqrt(sum zb^2) )

It is +1 when the two profiles point the same way (both above average on the
same ratios, by the same proportions), 0 when they are unrelated and -1 when
they are opposite. A small example: company A has z-scores (1, 0, 1) and
company B (1, 1, 0) on three ratios. The sum of products is 1 x 1 + 0 x 1 +
1 x 0 = 1, each length is sqrt(2), so the similarity is 1 / 2 = 0.5, and all
of it comes from the first ratio.

That last point gives the **reason**: each ratio adds za x zb / (length A x
length B) to the score, and these parts add up exactly to the score. The
three largest parts are the ratios that make two companies alike.

Two companies are compared only if they share at least 8 of the 15 ratios;
on fewer the score would rest on too little.

**Worked example: Microsoft and Alphabet.** Both report all 15 ratios. The
sum of products of their z-scores is 11.61 and their lengths are 3.79 and
3.84, so the similarity is 11.61 / (3.79 x 3.84) = 0.80. The largest parts:

| Ratio | Microsoft z | Alphabet z | Part of the score |
|---|---|---|---|
| Interest cover | +1.66 | +3.01 | 1.66 x 3.01 / (3.79 x 3.84) = +0.34 |
| Capex / revenue | +2.37 | +1.25 | +0.20 |
| Liabilities to assets | -1.32 | -1.62 | +0.15 |

In words: both earn many times their interest cost, both spend an unusually
large share of revenue on equipment (data centres), and both carry few
liabilities for their size. Alphabet is Microsoft's closest company (0.80),
then Meta (0.79), Micron, Prologis and Newmont.

**Step 4: the knowledge graph.** The results go into a graph (NetworkX), a
set of nodes joined by edges:

- a node per company, per SIC industry code (4 digits, e.g. 7372
  Prepackaged Software) and per SIC major group (the first two digits, 73);
- an edge from each company to its industry, with the reason "Microsoft
  files under SIC 7372 (Services-Prepackaged Software) in its EDGAR
  submissions", and from each industry to its major group;
- an edge between two companies when one is among the other's five nearest
  peers, carrying the similarity, the rank from each side, whether they share
  the 4-digit or the 2-digit code, the top three ratios and a sentence such as
  "cosine similarity 0.80 over 15 shared ratios; most alike on Interest
  cover (+0.34; z +1.7 and +3.0), Capex intensity (+0.20; ...), Liabilities to
  assets (+0.15; ...); same SIC major group 73 (7372 and 7370)".

Ties are broken alphabetically by ticker and everything is added in sorted
order, so the same data always gives the same graph; a test builds it from
shuffled input and compares.

**Is the measure any good?** The industry code gives an independent check. If
the peers were picked at random, how often would one share the company's
2-digit SIC code? For Microsoft, 17 of the 92 companies it can be compared
with are in major group 73, so a random peer would match 17 / 92 = 18% of the
time, and five random peers about 0.9 on average. Averaged over every
company, random peers would match 6.1% of the time. The similarity peers
match 80 of 465 times, 17.2%, about 2.8 times as often. In none of 1,000
reshuffles of the SIC codes across companies did the peers match that often,
so the link is not luck. But it is far from the 61.3% that a peer list built
from the industry code first could reach (many companies are the only one in
their major group).

That gap is the finding: financial shape and industry code are related but
different. Coca-Cola's closest profiles are Merck and Johnson & Johnson
(high margins, steady sales, strong balance sheets), not other drink makers;
Walmart's are TJX, CVS and UPS (thin margins, assets turned over quickly)
before Costco. For a valuation, use these peers as a second opinion next to
the industry list, not instead of it.

**Where it fails.** Six large banks and brokers and one REIT report only 2 to
7 of the 15 ratios, because a bank's statements have no gross margin, current
ratio or capital spending in the usual sense, so they get no peers at all,
and the Company view says so. Latest fiscal years can end up to a year apart.

## 16. The research memory: what happened after similar moments

A researcher keeps notes, saves answers and wonders "the last time things
looked like this, what happened next?". The Memory tab does both jobs. It
looks back only: it reads the stored history, places no orders and connects
to no broker.

**What a "case" is.** There are two kinds.

- A **price setup** is one symbol (a stock, ETF or crypto pair) at the close
  of one day, described by six numbers that use only closes up to that day:
  the 1-month and 3-month return, the 14-day RSI, how far the close is above
  or below its 50-day average, the one-month volatility (how much the price
  has been jumping around, as a yearly figure) and Bollinger %B (where the
  close sits between the lower and upper band: 0 on the lower, 1 on the
  upper). Nine price series give 10,165 setups.
- A **company-year valuation** is one company on the day it filed a 10-K,
  described by five numbers from the figures filed by that day and the
  close: earnings yield (net income / market value, the inverse of P/E,
  which keeps working when profits are negative), free cash flow yield, EV to
  revenue, operating margin and revenue growth. Prices are stored for five
  companies from December 2021, so there are 25 company-years.

**What happened next.** For every case, the forward return over 3, 6 and 12
calendar months: the close on (or last before) the date n months later,
divided by the case's close, minus 1. Dividends are left out. If the stored
prices do not reach that date yet, the outcome is unknown, not zero.

**Step 1: put the numbers on one scale.** As for peers (section 15), each
number is winsorised at the 5th and 95th percentile of all cases of its kind
and turned into a z-score: how many standard deviations above or below the
average case it is.

**Step 2: measure how close two cases are.** Take the difference of their
z-scores on each number, square, average over the numbers both have, and
take the square root. 0 means identical; 1 means the two differ by one
standard deviation per number on average. Unlike the cosine used for peers,
this keeps size: a +2% month and a +20% month are not the same setup. All
the z-vectors sit in one table (a numpy matrix, the "vector index"), so one
search is a single pass over 10,165 rows: a median 1.4 ms.

**Step 3: only use what was known.** A past case counts only if it is dated
before the current case and its 3-month window had already ended by then.
For the 6 and 12-month figures only the neighbours whose own 6 or 12-month
window had ended are used, so those rows can rest on fewer cases. Without
this rule the tab would quietly use the future.

**Step 4: do not count the same moment twice.** Monday's and Tuesday's
setups of one stock are nearly identical and have nearly the same future. So
the nearest cases are taken in order of distance, skipping any case of a
symbol that already has a closer case within 30 days. 40 neighbours are kept
for price setups and 10 for company-years.

**Step 5: summarise.** For each horizon: how many cases have a known outcome
(the sample size), the average and median return, the **win rate** (the
share above zero; exactly zero is not a win), the best and the worst. Next to
them is the **base rate**: the same average and win rate over every past case
of that kind known by then, similar or not. If the similar cases did no
better than the base rate, the similarity told you nothing. With fewer than
30 cases the tab says: "read it as a lead, not a result".

**Worked example: Walmart's FY2026 10-K (filed 13 March 2026, close
$126.52).** Its five numbers and z-scores:

| Number | Walmart FY2026 | Average case | Standard deviation | z |
|---|---|---|---|---|
| Earnings yield | 2.17% (raised to the 5th percentile, 2.68%) | 3.54% | 0.68% | -1.27 |
| FCF yield | 1.48% (raised to 1.55%) | 3.10% | 1.01% | -1.54 |
| EV / revenue | 1.46x | 6.59x | 3.62x | -1.42 |
| Operating margin | 4.18% | 26.22% | 14.44% | -1.53 |
| Revenue growth | 4.73% | 8.06% | 5.43% | -0.61 |

Its nearest case is Walmart's own FY2025 10-K, with z-scores -1.04, -1.24,
-1.53, -1.52 and -0.55. The differences are -0.23, -0.30, +0.11, -0.01 and
-0.06; squared they are 0.054, 0.090, 0.013, 0.000 and 0.004, which average
0.032, whose square root is a distance of **0.18**. Next come Walmart's
FY2022 (0.75), FY2024 (0.77) and FY2023 (0.80), then Coca-Cola FY2024 (1.05):
a cheap-looking, thin-margin retailer is mostly like itself.

All 10 neighbours have a known 3-month outcome: the average is +3.2%, the
median +5.1%, 8 of 10 went up (win rate 80%), from -18.7% (FY2022) to
+11.6% (FY2023). The base rate over all 20 company-years known by then is
+0.7% with 60% up. Only 10 cases, of three companies, so the tab adds
"Only 10 similar past cases have a known 3-month outcome (fewer than 30):
read it as a lead, not a result." The same is true of every company-year:
25 cases can never give 30.

**Does it predict?** The benchmark replays the search on the first close of
each month from January 2023, for all nine symbols, with only what was
known at the time (371 searches). The sign of the similar cases' average
3-month return was right 215 times; simply assuming the base rate's sign
(almost always "up" in 2023 to 2026) was right 225 times. When the similar
cases had gone up, the next 3 months averaged +4.7%; when they had not,
+6.9%. So on this data the similar cases are a way to read history, not a
signal. That is a useful finding in itself: a pattern that "worked" in a
handful of past cases often did no better than the market as a whole.

**The memory graph.** Everything is also one linked network (NetworkX):
the 100 companies, their 2,964 filings, all 10,008 ratio values (each joined
to its company and to the 10-K that last reported the year's figures), the
SIC industries and peer links from section 15, and whatever the user keeps:
notes (attached to any company, filing, ratio or case), answers saved from
the Ask tab (joined to the companies and filings they cite) and saved
analyses (joined to the case searched and each similar case, with its
distance). Every link carries a sentence saying why it exists. The user's
items live in `data/memory.sqlite`, apart from the warehouse, so rebuilding
the data does not erase them.

## 17. The Graph tab: seeing the memory as a map

Section 16's memory is a network: companies, their filings, their industries,
their peers and whatever the user keeps, joined by links that each say why
they exist. A table cannot show a network well, so the Graph tab draws it as
a map of dots (nodes) and lines (links). It adds no new facts; everything it
draws is already in the memory.

**What is on the map.** By default: 100 companies, 59 SIC industries (the
4-digit code a company files under), 34 SIC major groups (the first two
digits) and 2,964 filings, joined by 3,433 links. The 10,008 ratio values
(one dot per ratio per company-year) can be switched on; they make the map
four times as big, so they are off by default. A force layout places the
dots: links pull their two ends together and every dot pushes the others
away, so tightly linked groups end up as clusters. Each filing sits next to
its company, each company near its industry and its peers. The map can be
drawn flat (2D) or as a cloud you can turn with the mouse (3D).

**Three ways to colour it.**

- *Industry*: the SIC division of the dot's company (Manufacturing,
  Finance, Services and so on). A division always has the same colour, even
  when other dots are hidden. A filing takes its company's colour.
- *Valuation band*: the company's P/E (price over earnings per share) in four
  bands: below 20, 20 to 30, 30 to 40, 40 or more. Only the five companies
  with a stored price have a P/E (Microsoft 25.6 and J&J 23.1 fall in 20 to
  30, Apple 38.1 and Coca-Cola 30.5 in 30 to 40, Walmart 44.6 in 40 or more);
  the other 95 are grey and read "no stored price". The tool does not guess
  a band.
- *Note topic*: for the user's notes and saved answers, the topic whose key
  words appear most often. "Operating margin fell while debt rose; debt
  covenants matter" has "margin" once (profitability) and "debt" twice
  (balance sheet), so it is a balance sheet note. Saved analyses are
  "similar cases". Everything else is grey ("not a note").

Each colour comes with its name and a count in the legend, so nobody has to
tell two colours apart to read the map.

**The grow playback.** The Grow button rebuilds the map dot by dot in the
order things entered the memory. A filing enters on its filing date, a ratio
value on the date of the 10-K that supplied it, a note on the day it was
saved. A company has no such date of its own (the date in the memory is the
day the data was downloaded), so it enters with its first filing or ratio
value, an industry with its first company and a major group with its first
industry. On the stored data the playback runs from 26 January 2017 to 18
December 2026. Watching it, you see each company arrive with its first
filing and then its later filings collect around it, quarter by quarter.

**The guided tour.** The Tour button walks through five findings that are
computed from the map itself, each time moving the camera to the dot it is
about:

1. the size of the map;
2. the biggest industry cluster: SIC major group 73 (business services,
   which includes software) with 18 of the 100 companies;
3. the most connected peer: Verizon, listed by 14 companies among their five
   nearest by financial profile;
4. the most similar pair from unrelated industries: HCA Healthcare and
   Marriott (similarity 0.98); 264 of the 310 peer links join companies from
   different major groups, a reminder that the peer measure finds a similar
   financial shape, not competitors;
5. the seven companies with no peers at all (six banks and brokers and a
   REIT), whose filings give too few of the 15 ratios.

With saved notes or analyses a sixth step points to the latest one.

**Clicking a dot** lists its links with the reason for each, peers first:
for Verizon, "cosine similarity 0.72 over 10 shared ratios; most alike on
Revenue CAGR, 3y, ..." for its link to Caterpillar. A company, filing or
ratio has a link to its Company view, and a filing a link to the document on
EDGAR.

**Where the drawing code comes from.** The drawing is done by 3d-force-graph,
an open-source library (MIT licence) built on three.js, the common 3D
library for web pages. A copy is kept inside the project and served by the
app itself, so the tab works offline and loads nothing from other websites.
The licence of every package inside that file is recorded next to it.

**What it does not tell you.** Being close on the map means being linked,
not being a good investment, and the layout changes a little every time it
is drawn, so the exact position of a dot means nothing. The valuation colour
covers only five companies.

## 18. The Learn tab: lessons worked on real filings

The Learn tab has six short lessons: reading the three statements, margins,
ROE against ROIC, the DCF, market multiples and the chart indicators. Each
lesson has three parts.

**The explanation.** A few paragraphs on what the measure is and how to read
it, and a table of terms. The terms are not written twice: a statement
line's meaning and its XBRL tags come from the same concept dictionary
that builds the statements (section 2), a ratio's formula is the one the
ratio SQL uses (section 3), and the DCF terms are the slider explanations of
section 8.

**The worked example.** The lesson takes one company (Apple unless you pick
another) and works the measure out step by step from its stored figures:
each step shows the formula in words, the same formula with the numbers put
in, the result, and where each number came from (XBRL tag and accession
number, or the stored close and its date). For Apple's fiscal 2026 the ROE
against ROIC lesson goes like this, in USD millions from the 10-K:

| Step | With the numbers | Result |
|---|---|---|
| Average equity | (112,093 + 73,733) / 2 | 92,913 |
| ROE | 132,175 / 92,913 | 142.3% |
| Effective tax rate | 27,062 / 159,237 | 17.0% |
| After-tax operating profit | 158,063 x (1 - 17.0%) | 131,201 |
| Invested capital | 112,093 + 68,208 + 11,903 - 36,305 | 155,899 |
| ROIC | 131,201 / 155,899 | 84.2% |

ROE is far above ROIC because Apple's equity, after years of buying back
shares, is only 71.9% of the capital invested in the business; the same
profit over a smaller base gives a bigger percentage. That is the lesson's
point: a very high ROE can come from the balance sheet rather than the
business.

**The check.** The lesson's arithmetic is done in its own code, step by
step, not by the SQL the rest of the app uses. At the end it compares its
result with the figure the app shows elsewhere: the ratio table, the
valuation snapshot, the DCF card and the chart indicators. A badge says how
many agree ("3 of 3 checks match the app"). `python -m equity_desk.learn
--check` does this for every lesson and every company; on the stored data all
810 comparisons agree, over 299 worked examples. When an input is missing
(Johnson & Johnson tags no operating income, so it has no ROIC), the lesson
says which line is missing and shows no example. It never fills the gap.

The tests go further for Apple: they redo each step from the 10-K figures
written in the test file, value the DCF a second way with the formula for a
growing series of five cash flows, and check that every figure a lesson
uses for the five companies whose 10-K text is stored is printed in that
10-K.

### Explain this

Next to every line of the statements and every ratio in the Company view is
an "explain" link (the Learn tab has the same as a drop-down). It uses the
Ask tab's cited mode (section 12) with one more kind of source, a
definition [D1]. For Apple's revenue it says:

> Revenue: Money the company earned from selling its products and services
> in the year [D1]. It is read from the first of these XBRL tags that the
> filing reports: Revenues, RevenueFromContractWithCustomerExcludingAssessedTax,
> ... [D1]. Apple Inc. reported revenue of $478,834m for fiscal 2026, the
> year ended 2026-09-26 [F1]. The 10-K filed 2026-11-03 prints it as 478,834
> (USD millions) in Item 8, Financial Statements and Supplementary Data [P1].

[D1] is the concept dictionary entry, [F1] the stored figure with its tag
and accession number, and [P1] the passage of the 10-K where the number is
printed, found by looking for that number in millions in the stored filing
text. A ratio's explanation cites its formula and each input. The answer
goes through the same check as an Ask answer (every sentence cited, every
number found in a source it cites) before it is shown. If a local model is
installed it writes the explanation from those sources only, and if its
text fails the check the template answer is shown with the reason.

## 19. The Community tab: accounts, discussions and the waitlist

The Community tab lets people who use the same copy of the app talk about a
company or one filing. It is set up as a private beta: you join a waitlist,
the person running the app gives you an invite code, and the code lets you
make an account. Everything is stored in one file on that computer
(`data/community.sqlite`). Nothing goes to an outside service, and no e-mail
is ever sent; the codes are printed in the terminal and handed out by hand.

**Passwords are never stored.** When you make an account the app picks 16
random bytes (the salt) and runs your password and the salt through a
one-way function, PBKDF2 with SHA-256, 600,000 times. It keeps the salt, the
count and the result. When you sign in it repeats the work with the stored
salt and compares results. Two people with the same password get different
results because their salts differ, and someone who copies the file cannot
read the passwords back; to guess one they have to repeat the 600,000 rounds
for every guess, about 55 milliseconds each on the laptop the project was
built on. The tests check the function against two worked examples
published in the standard (RFC 7914) so we know it is the real one.

**Staying signed in.** After the password check the app makes a long random
string (the session token) and gives it to the browser in a cookie the
page's own scripts cannot read. The file keeps only a fingerprint of the
token (its SHA-256), so a copy of the file is no use for signing in as
someone. The session ends after 14 days or when you sign out.

**Invite codes.** A code looks like `AFQ4-7P53-YJ43`: twelve characters from
an alphabet that leaves out 0, O, 1, I and L so it can be read aloud. It is
shown once, stored only as a fingerprint, works for 30 days and works once.
"Works once" is enforced by the database itself: making the account and
marking the code used happen in one step, so two people typing the same code
at the same moment cannot both get in (the tests race eight registrations on
one code and get one account). If the registration fails for another reason,
say the name is taken, the code stays unused.

**Who can do what.**

| Action | Signed out | Member | The post's author | Moderator |
|---|---|---|---|---|
| Read threads | no | yes | yes | yes |
| Start a thread, reply | no | yes | yes | yes |
| Edit a post | no | no | yes | only their own |
| Remove a post | no | no | yes | yes |

A removed post keeps its place in the thread and says "Removed by the
author" or "Removed by a moderator", so replies still make sense. A removed
post cannot be edited back. Moderators are made in the terminal
(`python -m equity_desk.community role NAME moderator`), never from the app.
A thread is attached to a company in the universe or to one filing by its
accession number, the same number the rest of the app cites, so a
discussion of Apple's 10-K points at exactly that document.

## 20. Keeping the data up to date: the schedule

Every number in the app comes from files downloaded on a given day. Left
alone they go stale: a new 10-Q arrives, prices move every day. The project
refreshes itself with Apache Airflow, a common tool for running data jobs on
a timetable. A job is drawn as a chain of steps, and a step runs only when
the one before it succeeded.

There are two chains, because the data changes at two speeds:

| Chain | When | What it downloads |
|---|---|---|
| Fundamentals | every Sunday, 06:00 UTC | the companies' XBRL figures, their filing lists, and the text of any new 10-K or 10-Q |
| Market | every day, 23:00 UTC (after the US close) | stock, ETF and crypto prices, and the Treasury yield curve |

Each chain runs the same steps:

1. **Fetch**: download the files and record where and when each came from.
2. **Validate**: read every downloaded file before using it. A missing file,
   a date listed twice, a closing price of zero or below, or a day whose high
   is below its low stops the run here, and the app keeps showing the last
   good data. A big one-day move or a gap of a few days is only noted,
   because it can be real (a crash, a holiday).
3. **Load**: put the files into the database's raw tables.
4. **Compute**: work out the ratios and multiples (sections 3 and 4) and
   how old each kind of data is. These formulas are the dbt files described
   in section 13, not code inside the app.
5. **Schema tests**: check the tables step 4 just made against the 57 dbt
   rules of section 13 (one value per company and year, every ticker a known
   company, gross margin between -100% and 100%, and so on). If a rule
   fails, for example because a figure was stored in thousands instead of
   dollars, the run stops here, so the search and the freshness report are
   not refreshed on top of a broken table. On the stored data 56 rules hold
   and the one flag-only rule lists six net margins above 100%.
6. **Index** (fundamentals only): rebuild the search over the filing text
   (section 11) and re-run the 22 test searches.
7. **Freshness report**: how many days since each kind of data was
   downloaded, against what its timetable allows: 4 days for prices and
   yields (a long weekend plus one failed run), 8 days for the weekly data.
   Older data is flagged as stale.

A worked example. The committed data was downloaded on 22 December 2026.
Measured on 26 December, prices are 4 days old: at the limit, still fine.
On 27 December they are 5 days old and flagged stale, while the company
figures, also 5 days old, are within their 8 days. The tests check exactly
these two dates.

The same steps also run by hand with `python -m equity_desk.refresh`, so the
schedule adds no second way of computing anything. In the automated test
run on GitHub, Airflow is installed in a job of its own and both chains run
on the stored files with downloading switched off. That job does not
install dbt (installing both next to Airflow's list of fixed package
versions did not finish in ten minutes of trying), so there the schema-test step reports that it was skipped; the
main job has dbt and runs the rules both through the refresh and through
`dbt build`.

Two chains can run at the same moment, for example on a Sunday evening. The
database allows only one program to write to it while no other program has
it open, so each step waits its turn on a shared lock instead of failing.
This was found by running both chains together on the development laptop,
where the first attempt failed for exactly this reason.

## 21. Where the results come from, and how to check them

Every result in the README's Results section is printed by a command in this
repository, and the command, the machine and the version of the code are
written next to the numbers in the `results/` folder. Think of it as the
"source" line under a table in an annual report: a figure without one cannot
be checked.

| File | Command | What it holds |
|---|---|---|
| `results/benchmark.json` | `python -m equity_desk.bench` | ratio reconciliation, concept coverage, DCF and backtest, search, assistant, peers, research memory, data freshness, timings |
| `results/benchmark_local.json` | `python -m equity_desk.bench --local` | the same search and assistant measures on the filing text of all 100 companies, and the 3,800 explanations |
| `results/eval_scores.json` | `python -m equity_desk.evaluation --freeze` | the evaluation suite's frozen scores (section 14) |

Each file starts with a `run` block. For the run behind the current README
it says: command `python -m equity_desk.bench`, started 22 December 2026 at
22:51, an Apple M3 Ultra with 28 cores and 96 GB of memory, macOS 26.5.1,
Python 3.11.16, and commit `5aaf97e` with no uncommitted changes. That last
part matters: if someone edits the code and measures before saving the edit
in git, the record says so and a test fails.

Two kinds of number come out of these runs, and they deserve different
trust:

- **Counts and scores** (12,987 of 12,987 ratios agree, 83.2% coverage, a
  median gap of 42.2% in the backtest, 318 of 318 faithful answers, 17.2% of
  peers in the same industry) depend only on the data and the code. Anyone
  who runs the command on the same commit gets the same number, and the
  automated tests on GitHub recompute most of them on every change.
- **Timings** (3.6 ms for a screener refresh, 1.36 ms for a similar-case
  search) depend on the computer. On a slower laptop they will be larger.
  Re-running on the same machine moved them by a few percent: the screener
  refresh was 3.9 ms in the earlier run and 3.6 ms in this one.

Re-running everything on 22 December 2026 changed no count or score. Only
timings moved. That is the expected outcome, because the stored data did not
change; a different count would have meant the code had changed what it
computes.

The data age is measured the same way: on the run date every source table
was 0 days old, inside its limit of 4 days (prices, yields) or 8 days (SEC
filings), as section 20 explains.

## 22. What this is not

It does not give buy or sell recommendations, does not trade, and does not
connect to any broker. The DCF value is the arithmetic consequence of the
assumptions on the sliders, not a price target. It shows public figures and the arithmetic on them.
The Ask tab refuses questions about guidance, forecasts and advice, and its
answers repeat what the filings say; they are not the assistant's opinion.
The Memory tab's similar cases show what followed similar moments in the
stored history; they are not a forecast, and the walk-forward check in
section 16 found no edge in them.
